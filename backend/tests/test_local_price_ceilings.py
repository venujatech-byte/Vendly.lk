"""Exact local SKU ceilings through actual read-only Flask shopping replies."""
from unittest.mock import patch

import pytest

from app.services.private_payment_reply import bank_transfer_question
from app.services.shopping_local_budget import local_budget_question
from scripts import replay_lk_storefront as harness


def variant(variant_id, price, stock):
    return {"id": variant_id, "sellingPriceMinor": price, "availableStock": stock}


def listing(item_id, base, variants=(), *, category="PowerBanks", stock=1):
    return {"id": item_id, "name": f"Fictional Model {item_id}", "categoryName": category,
            "sellingPriceMinor": base, "availableStock": stock, "variants": list(variants)}


CATALOGUE = [
    listing("twin", 250000, [
        variant("sold-out-bait", 120000, 0), variant("one-cent-under", 199999, 5),
        variant("exact-major", 200000, 1), variant("next-cent", 200051, 2),
    ]),
    listing("exact", 200000),
    listing("decimal", 200050, [variant("exact-decimal", 200050, 1)]),
    listing("above", 200051),
    listing("sold-out", 100000, [variant("not-available", 140000, 0)]),
    listing("other", 85000, category="Cables"),
]


class LocalBudgetReplay(harness.Replay):
    def __enter__(self):
        super().__enter__()
        self.external = []
        self.payload = None

        @self.app.after_request
        def capture(response):
            self.payload = response.get_json(silent=True)
            return response

        for name in ("storefront_intent", "generate_catalogue_answer", "conversation_language",
                     "translate_chat_message", "sync_ai_failure_notification", "notify_seller_attention"):
            def unexpected(*_args, method=name, **_kwargs):
                self.external.append(method)
                raise AssertionError(f"{method} must not run for this exact budget")
            self.stack.enter_context(patch.object(self.service, name, unexpected))
        return self


def replay_case(replay, question, locale, ids, *, shown=None):
    fixture = {
        "business": {"name": "Fictional Budget Shop"}, "products": CATALOGUE,
        "facts": {"only-buyable": "Exact public SKU prices are in fixture catalogue."},
        "shownProductIds": shown or [], "previousShownProductIds": ["other", "decimal"],
        "cart": [{"variantId": "exact-decimal", "quantity": 1}],
        "customerDraft": {"deliveryNote": "unchanged fictional draft"},
    }
    case = {"id": "local-budget", "locale": locale, "intent": "budget", "question": question,
            "fixture": "local-budget", "signature": "local-budget", "expect": {
                "outcome": "supported", "facts": ["only-buyable"], "mutation": "none",
                "actions": ["show-category" if ids else "conversation"], "productIds": ids,
            }}
    result = replay.case(case, fixture)
    assert result["passed"], result
    assert replay.external == []
    session = replay.store.documents[harness.SESSION_DOC]
    assert session["cart"] == fixture["cart"] and session["customerDraft"] == fixture["customerDraft"]
    assert session["lastShownProductIds"] == fixture["shownProductIds"]
    assert session["previousShownProductIds"] == fixture["previousShownProductIds"]
    assert not any(key in session for key in ("whatsappPreferences", "availabilityOffer", "whatsappPendingHandoff"))
    return result


@pytest.mark.parametrize(("question", "locale", "inclusive", "ids"), [
    ("Show me power banks strictly under LKR 2,000, not ones that cost exactly that.", "en", False, ["twin"]),
    ("Which power banks cost less than 2,000 before shipping?", "en", False, ["twin"]),
    ("Which power banks cost LKR 2,000.50 or less?", "en", True, ["twin", "exact", "decimal"]),
    ("Which power banks cost at or below Rs 2,000 before the courier charge?", "en", True, ["twin", "exact"]),
    ("பவர் பேங்குக்கு ரூ. 2,000 க்குக் குறைவாகத்தான் செலவிட முடியும்; என்ன இருக்கிறது?", "ta", False, ["twin"]),
    ("பவர் பேங்குகளை ரூ 2,000.50 வரை காட்டுங்கள்.", "ta", True, ["twin", "exact", "decimal"]),
    ("பவர் பேங்க் 2000 ரூபாய்க்கு மேல் வேண்டாம்.", "ta", True, ["twin", "exact"]),
    ("පවර් බෑන්ක් රු 2,000ට වඩා අඩු පෙන්වන්න.", "si", False, ["twin"]),
    ("පවර් බැංකු රුපියල් 2000 දක්වා පෙන්නන්න.", "si", True, ["twin", "exact"]),
    ("Power banks Rs. 2,000ta wada aduwen pennanna.", "si-Latn", False, ["twin"]),
])
def test_exact_numeric_filter_does_not_change_checkout_or_expand_scope(question, locale, inclusive, ids):
    parsed = local_budget_question(question, ["PowerBanks", "Cables"])
    assert parsed and parsed.inclusive is inclusive
    with LocalBudgetReplay() as replay:
        result = replay_case(replay, question, locale, ids)
        products = {item["id"]: item for item in replay.payload["products"]}
        assert products["twin"]["sellingPriceMinor"] == 199999
        expected_variants = ["one-cent-under", "exact-major"] if inclusive else ["one-cent-under"]
        assert [item["id"] for item in products["twin"]["variants"]] == expected_variants
        assert all(not item.get("availableStock") or isinstance(item["availableStock"], bool)
                   for item in products["twin"]["variants"])
    assert result["replyLanguage"] == {"si-Latn": "si"}.get(locale, locale)


def test_most_recent_shown_only_never_scans_other_in_stock_options():
    with LocalBudgetReplay() as replay:
        replay_case(replay, "Only among the options you just showed, which power bank is under Rs 2,000?",
                    "en", [], shown=["deleted-id", "exact", "above"])
        replay_case(replay, "Only among the options you just showed, which power bank is under Rs 2,000?",
                    "en", ["twin"], shown=["other", "twin", "above"])


def test_quoted_bound_is_exact_and_no_match_does_not_offer_a_seller_or_checkout():
    with LocalBudgetReplay() as replay:
        result = replay_case(replay, "Show power banks strictly under LKR 0.01.", "en", [])
        assert "no in-stock options below LKR 0.01" in result["reply"]
        assert "seller" not in result["reply"]


@pytest.mark.parametrize("question", [
    "Show USB-C power banks strictly under LKR 2,000.",
    "Show ZenCell power banks strictly under LKR 2,000.",
    "Show power banks and cables under LKR 2,000.",
    "Show power banks under USD 20.",
    "Show power banks under $20.",
    "Show power banks under Rs. 20,00.",
    "Show power banks under Rs. 2000.501.",
    "What are the power banks under 2000 mAh?",
    "What are the power banks under LKR 2000 and under LKR 1000?",
    "Show two power banks below LKR 2,000.",
    "Add power banks under LKR 2,000 to my cart.",
    "Show power banks under LKR 2,000 and add one to my cart.",
    "Show power banks under LKR 2,000 including shipping.",
    "Show power banks less than LKR 2,000, and what's the courier fee for Galle?",
    "Show power banks under LKR 2,000 including exactly that.",
    "Show power banks up to LKR 2,000, excluding the exact limit.",
    "Show power banks not under LKR 2,000.",
    "Show power banks less than two thousand rupees.",
    "Show everything costing less than Rs 2,000.",
    "Show power banks for my budget of LKR -2000.",
    "Show power banks for my budget of LKR 0.001.",
    "இந்தப் பவர் பேங்குகளை ரூ 2000க்கு கீழே என் கூடையில் சேர்க்கவும்.",
])
def test_unconsumed_features_ambiguous_amounts_and_independent_actions_not_ignored(question):
    assert local_budget_question(question, ["PowerBanks", "Cables"]) is None


def test_competing_catalogue_aliases_are_not_broken_arbitrarily():
    assert local_budget_question("Show power banks under LKR 2,000.", ["PowerBanks", "Power Banks"]) is None


def test_sinhala_power_bank_noun_does_not_hide_separate_banking_request():
    assert not bank_transfer_question("පවර් බැංකු රුපියල් 2000 දක්වා පෙන්නන්න.")
    assert bank_transfer_question("පවර් බැංකු ගන්න බැංකු ගිණුම් විස්තර දෙන්න.")
    assert local_budget_question("පවර් බැංකු රුපියල් 2000 දක්වා; බැංකු ගිණුම් විස්තර දෙන්න.", ["PowerBanks"]) is None
