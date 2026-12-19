"""Public list price rank from exact shown product IDs, not search or checkout."""

from copy import deepcopy
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest

from app.services import public_chat_service, whatsapp_service
from app.services.shown_price_rank import has_current_rank_only, shown_price_direction
from scripts import replay_lk_storefront as route
from test_meta_read_only_guards import _orders, _reply_text, channel_chat  # noqa: F401
from test_whatsapp_pilot import pilot  # noqa: F401


def _item(key, name, price, category="Headsets", *, stock=41, options=()):
    return {"id": key, "name": name, "sellingPriceMinor": price, "categoryName": category,
            "availableStock": stock, "variants": list(options)}


def _variant(key, price, stock=2):
    return {"id": key, "sellingPriceMinor": price, "availableStock": stock}


ITEMS = [
    _item("a", "Nava Quiet", 99001, options=[_variant("a0", 99001, 0), _variant("a1", 127553)]),
    _item("b", "Nava Talk", 110309, options=[_variant("b1", 110309), _variant("b2", 140909)]),
    _item("c", "Jun Clip", 78772, "Cables"),
    _item("elsewhere", "Ola Other", 200, "Headsets"),
]


class RankReplay(route.Replay):
    def __enter__(self):
        super().__enter__()
        self.external = []
        for name in (
            "storefront_intent", "generate_catalogue_answer", "conversation_language", "translate_chat_message",
            "sync_ai_failure_notification", "notify_seller_attention",
        ):
            def unexpected(*_args, method=name, **_kwargs):
                self.external.append(method)
                raise AssertionError(f"public price rank must not call {method}")
            self.stack.enter_context(patch.object(self.service, name, unexpected))
        return self


def _check(question, required, *, products=None, shown=None, locale="en", currency="LKR", faq="", supported=True):
    shown = ["a", "b", "c"] if shown is None else shown
    fixture = {
        "business": {"name": "Fictional Rank Shop", "currency": currency, "storefrontFaq": faq},
        "products": deepcopy(ITEMS if products is None else products),
        "shownProductIds": shown, "previousShownProductIds": ["elsewhere"],
        "selectedProductId": "a", "detailProductId": "a",
        "cart": [{"variantId": "a1", "quantity": 2}], "customerDraft": {"deliveryNote": "local saved note"},
    }
    case = {"id": "shown-price-rank", "locale": locale, "intent": "shown-price-rank", "question": question,
            "fixture": "rank", "expect": {"outcome": "supported", "facts": [], "mutation": "none",
                                         "actions": ["product-answer" if supported else "conversation"],
                                         "currentProductId": "a", "productIds": [],
                                         "allText": list(required), "noneText": ["Ola Other", "41 in stock", "local saved note"]}}
    with RankReplay() as replay:
        result = replay.case(case, fixture)
        session = replay.store.documents[route.SESSION_DOC]
        assert session["lastShownProductIds"] == shown
        assert session["previousShownProductIds"] == ["elsewhere"]
        assert not session.get("recentTurns")
        assert not replay.external
    assert result["passed"], (result["failures"], result["reply"], result.get("detail"))
    assert result["replyLanguage"] == ("si" if locale == "si-Latn" else locale)
    assert all(value in result["reply"] for value in required), result
    return result["reply"]


@pytest.mark.parametrize(("question", "text", "locale"), [
    ("Which of these Headsets is the cheapest before delivery?", ("Nava Talk", "LKR 1,103.09"), "en"),
    ("උඩින් පෙන්නපු Headsets දෙකෙන් delivery නැතුව අඩුම මිල තියෙන එක මොකක්ද?",
     ("Nava Talk", "LKR 1,103.09", "අඩුම"), "si"),
    ("Uda pennapu Headsets deken wadima gaana kochchara da, delivery eka nathuwa?",
     ("Nava Quiet", "LKR 1,275.53", "wadima"), "si-Latn"),
    ("நீங்கள் காட்டிய Headsets இவற்றில் அதிக விலை எது? விநியோகக் கட்டணம் தவிர்த்து.",
     ("Nava Quiet", "LKR 1,275.53", "அதிக"), "ta"),
    ("දැන් පෙන්නපු Headsets දෙකෙන් වැඩිම ගාණ තියෙන්නේ මොන එකටද?",
     ("Nava Quiet", "LKR 1,275.53", "වැඩිම"), "si"),
    ("Of the options you showed which has the lowest starting price?", ("Jun Clip", "LKR 787.72"), "en"),
    ("Which of these two Headsets has the lowest starting price?", ("Nava Talk", "LKR 1,103.09"), "en"),
    ("Which of the shown Headsets options has the highest starting price before shipping?",
     ("Nava Quiet", "LKR 1,275.53"), "en"),
    ("Of these Headsets what is the most expensive? Reply in Tamil.",
     ("Nava Quiet", "LKR 1,275.53", "அதிக"), "ta"),
])
def test_actual_storefront_ranks_current_buyable_starting_price_and_keeps_flow(question, text, locale):
    reply = _check(question, text, locale=locale)
    assert "LKR 990.01" not in reply and "LKR 1,409.09" not in reply


def test_a_tie_and_fractional_money_use_exact_cents_and_list_both():
    options = [_item("a", "Nava Quiet", 9_007_199_254_740_993),
               _item("b", "Nava Talk", 9_007_199_254_740_993)]
    _check("Which of these has the highest price?", ("Nava Quiet / Nava Talk", "USD 90,071,992,547,409.93"),
           products=options, shown=["a", "b"], currency="USD")


@pytest.mark.parametrize(("products", "shown", "word"), [
    (ITEMS, ["a", "b", "retired"], "no longer available"),
    (ITEMS, ["a", "b", "b"], "enough of those options"),
    (ITEMS, [], "enough of those options"),
    ([_item("a", "Unknown A", 0), ITEMS[1]], ["a", "b"], "aren’t listed"),
    ([_item("a", "Unavailable A", 200, stock=0), ITEMS[1]], ["a", "b"], "no longer available"),
])
def test_missing_stale_or_unavailable_list_does_not_claim_a_winner(products, shown, word):
    reply = _check("Which of these has the highest price?", (word,),
                   products=products, shown=shown, supported=False)
    assert "Nava Talk" not in reply and "LKR" not in reply


@pytest.mark.parametrize("products,faq", [
    ([ITEMS[0], {**ITEMS[1], "currency": "EUR"}], ""),
    ([ITEMS[0], {**ITEMS[1], "variants": [{**ITEMS[1]["variants"][0], "currency": "USD"}]}], ""),
    (ITEMS, "This shop lists prices in EUR."),
])
def test_rank_does_not_mix_currency_or_relabel_conflicting_prices(products, faq):
    reply = _check("Which of these has the lowest price?", ("aren’t listed",),
                   products=products, shown=["a", "b"], faq=faq, supported=False)
    assert not any(label in reply for label in ("LKR", "EUR", "USD", "Nava Quiet", "Nava Talk"))


def test_explicit_number_of_members_must_match_the_scoped_current_cards():
    reply = _check("Uda pennapu deken aduma gaana mokakda?", ("Compare karanna tharam",),
                   locale="si-Latn", shown=["a", "b", "c"], supported=False)
    assert "LKR" not in reply
    reply = _check("Which of these two has the lowest price?", ("enough of those options",),
                   shown=["a", "b", "c"], supported=False)
    assert "LKR" not in reply


def test_two_separate_positive_questions_do_not_collapse_to_one_rank():
    question = "Which of these Headsets is cheapest? Which of these Cables is cheapest?"
    assert not has_current_rank_only(question, {"Headsets", "Cables"})
    assert not has_current_rank_only("Which of these Headsets is the cheapest; show the options", {"Headsets"})
    assert not has_current_rank_only("Which of these Headsets is the cheapest ₹?", {"Headsets"})
    assert not has_current_rank_only("Which of those Headsets has the lowest price?", {"Headsets"})


@pytest.mark.parametrize("question", [
    "What is the most expensive model anywhere in the store?",
    "Of these which is cheapest including delivery?",
    "Of these what is the cheapest USD price?",
    "Of these Headsets which has the lowest price in American dollars?",
    "Of these Headsets which has the lowest price in US$?",
    "Of these Headsets which has the lowest price under LKR 1,500?",
    "Which of these Headsets has the lowest delivered price before shipping?",
    "Which of these has the lowest price after voucher?",
    "Of these which has the highest and lowest price?",
    "Of these which is the cheapest blue colour?",
    "පෙන්නපු Headsets දෙකෙන් රතු පාට එකෙන් අඩුම මිල තියෙන්නේ මොන එකද?",
    "Of these I don't want the cheapest model.",
    "Which of these is the cheapest? Add the item to my cart.",
    "You showed two Studio Headsets shortlists. In the first one, which was cheapest?",
    "Of those earlier Headsets you showed me which is cheapest?",
    "Among those Outdoor Backpacks you showed earlier which was the most expensive?",
    "Of these, not the Studio Headsets, which is cheapest?",
    "Which has the lowest price in each category shown?",
    "Of those shown which is cheapest at my doorstep in Colombo?",
    "Of these Headsets which is cheapest in euros?",
    "Of the options you showed just before these, which was cheapest?",
    "Which of these is cheapest other than Studio Headsets?",
    "Of these Headsets which is cheapest all-in?",
    "Of these Headsets which is cheapest in Indian rupees?",
    "Which of these is cheapest?",

    "කලින් පෙන්නපු Headsets දෙකෙන් අඩුම මිල මොකක්ද?",
    "நீங்கள் முன்பு காட்டிய Headsets இவற்றில் குறைந்த விலை எது?",

])
def test_broader_or_transactional_questions_are_not_a_local_rank(question):
    assert shown_price_direction(question) is None


def test_unrecognized_english_refinements_do_not_get_a_misleading_price_rank():
    assert has_current_rank_only("Which of these Headsets is the cheapest before delivery?", {"Headsets"})
    assert not has_current_rank_only("Which of these Headsets is the cheapest in the smaller configuration?", {"Headsets"})
    assert not has_current_rank_only("Which of these Headsets has the highest price for the premium warranty?", {"Headsets"})
    assert not has_current_rank_only("Which of these headphones is the cheapest?", {"Headsets"})
    assert not has_current_rank_only("Which of these Headsets is cheapest in €?", {"Headsets"})


@pytest.mark.parametrize("question", [
    "Uda pennapu Studio Headsets deken aduma gaana mokakda when it gets here?",
    "ඔයා පෙන්නපු Studio Headsets දෙකෙන් ගෙදරට ගෙනත් දුන්නම අඩුම මිල මොකක්ද?",
    "நீங்கள் காட்டிய Studio Headsets இவற்றில் வீட்டுக்கு கொண்டு வந்ததும் குறைந்த விலை எது?",
    "මේ දෙකට ඉස්සෙල්ලා ඔයා පෙන්නපු Studio Headsets දෙකෙන් අඩුම මිල මොකක්ද?",
    "පාට පැන්සල් එක්ක ගෙනියන්න බලපු Studio Headsets ටිකෙන් වැඩිම ගාණ තියෙන්නේ මොන එකටද?",
])
def test_native_rank_also_requires_positive_current_list_scope_without_extra_conditions(question):
    assert not has_current_rank_only(question, {"Studio Headsets"})


def test_signed_chat_keeps_existing_menu_and_does_not_select_or_order(channel_chat, pilot, monkeypatch):
    channel, store, sent, receive, session = channel_chat
    row = store.documents[session]
    stamp = f"{channel}LastInboundAt"
    # Deliberately separate the two inbound event times so both signed
    # transports must advance their normal reply-window timestamp.
    earlier = datetime.now(timezone.utc) - timedelta(seconds=30)
    store.put(session, {**row, stamp: earlier, "state": "browsing", "status": "active",
                        "lastShownProductIds": ["a", "b"], "selectedProductId": "a",
                        "cart": [{"variantId": "b1", "quantity": 1}]})
    before = deepcopy(store.documents[session])
    sender, = (path for path in store.documents
               if path.startswith(f"{channel}Conversations/") and path.count("/") == 1)
    menu = {"existing-option": {"text": "show products"}}
    menu_expires = datetime.now(timezone.utc) + timedelta(minutes=5)
    store.put(sender, {**store.documents[sender], "menu": menu, "menuExpiresAt": menu_expires})
    monkeypatch.setattr(public_chat_service, "session_catalog", lambda *_args: {
        "business": {"name": "Fictional Rank Shop", "currency": "LKR"}, "products": deepcopy(ITEMS),
    })
    receive("signed-fixture-shown-rank", "Which of these Headsets is cheapest?")
    sent.assert_called_once()
    content = _reply_text(channel, sent)
    assert "Nava Talk" in content and "LKR 1,103.09" in content
    assert store.documents[session][stamp] > before[stamp]
    chat_log_fields = {"lastMessage", "lastMessageRole", "hiddenFromSellerInbox", stamp}
    assert {key: value for key, value in store.documents[session].items() if key not in chat_log_fields} == {
        key: value for key, value in before.items() if key not in chat_log_fields
    }
    assert not _orders(store)
    assert store.documents[sender]["menu"] == menu
    assert store.documents[sender]["menuExpiresAt"] == menu_expires
    whatsapp_service.notify_seller_attention.assert_not_called()
