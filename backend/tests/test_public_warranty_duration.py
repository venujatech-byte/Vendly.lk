"""Ordinary same-model listing duration, not a checkout, policy or order claim."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest

from app.services import public_chat_service, whatsapp_service
from app.services.public_warranty_duration import public_warranty_duration_question
from scripts import replay_lk_storefront as route
from test_meta_read_only_guards import _orders, _reply_text, channel_chat  # noqa: F401
from test_whatsapp_pilot import pilot  # noqa: F401


MODEL = "Fictional Bright Lamp"
SI = f"{MODEL} එකට shop warranty එක මාස කීයකටද? කඩෙන් දෙන එක ගැන අහන්නේ?"
LATN = f"{MODEL} eke shop warranty eka maasa keeyada?"
TA = f"{MODEL} மாடலுக்கு கடை வெளியிட்ட உத்தரவாதம் எத்தனை மாதங்கள்?"
EN = f"How many months is the seller warranty on {MODEL}?"
OTHER_ID = "fictional-used-item"


def listing(id, name, months, description=""):
    return {"id": id, "name": name, "categoryName": "Desk Lamps", "sellingPriceMinor": 270018,
            "availableStock": 4, "description": description, "warrantyPeriodMonths": months, "variants": [
                {"id": f"{id}-standard", "availableStock": 4, "sellingPriceMinor": 270018},
            ]}


MAIN = listing("bright", MODEL, 6, "Seller warranty: 6 months. The lamp has a round base.")
OTHER = listing(OTHER_ID, "Fictional Ember Lamp", 24, "Seller warranty: 24 months.")


class ReadOnlyReplay(route.Replay):
    def __enter__(self):
        super().__enter__()
        self.calls = []
        @self.app.after_request
        def capture(response):
            self.payload = response.get_json(silent=True)
            return response
        for name in ("storefront_intent", "generate_catalogue_answer", "conversation_language", "translate_chat_message",
                     "notify_seller_attention", "sync_ai_failure_notification", "model_conversation_history"):
            def unexpected(*_args, method=name, **_kwargs):
                self.calls.append(method)
                raise AssertionError(f"duration advice called {method}")
            self.stack.enter_context(patch.object(self.service, name, unexpected))
        return self


def _public(question, locale, *, items=(MAIN, OTHER), supplier_policy=None):
    fx = {
        "business": {"name": "Fictional Shop", "storefrontPolicyAnswers": {"warrantyClaim": supplier_policy or ""}},
        "products": deepcopy(items), "shownProductIds": [OTHER_ID], "previousShownProductIds": ["bright"],
        "selectedProductId": OTHER_ID, "detailProductId": OTHER_ID,
        "cart": [{"variantId": f"{OTHER_ID}-standard", "quantity": 1}],
        "customerDraft": {"deliveryNote": "Fictional keep draft"},
    }
    case = {"id": "listed-period", "locale": locale, "intent": "warranty_duration", "question": question,
            "fixture": "synthetic", "expect": {"outcome": "supported", "facts": [], "mutation": "none",
                "currentProductId": OTHER_ID, "productIds": [], "actions": ["conversation"]}}
    with ReadOnlyReplay() as replay:
        result = replay.case(case, fx)
        assert result["passed"], result
        assert replay.payload["readOnlyMenu"] is True
        assert not replay.calls and not replay.domain_attempts and not replay.network_attempts
        state = replay.store.documents[route.SESSION_DOC]
        for field in ("cart", "customerDraft", "selectedProductId", "detailProductId", "previousShownProductIds"):
            assert state[field] == fx[field]
        assert state["lastShownProductIds"] == fx["shownProductIds"] and not state.get("recentTurns")
    return result["reply"]


@pytest.mark.parametrize("question,locale,fragment", [
    (SI, "si", "මාස 6"),
    (LATN, "si-Latn", "maasa 6"),
    (TA, "ta", "6 மாதங்கள்"),
    (EN, "en", "6 months"),
    (f"What’s the warranty period shown on {MODEL}’s own listing?", "en", "6 months"),
    (f"{EN[:-1]}? Reply in Tamil.", "ta", "6 மாதங்கள்"),
])
def test_routes_exact_listed_period_without_selecting_or_promising_coverage(question, locale, fragment):
    reply = _public(question, locale)
    assert MODEL in reply and fragment in reply
    assert "24" not in reply and "Fictional Ember Lamp" not in reply
    assert "replacement" not in reply.casefold() and "certified" not in reply.casefold()
    if question == EN:
        assert "not confirmation of who provides" in reply


@pytest.mark.parametrize("months,description", [
    (0, ""),
    (False, "Seller warranty: 6 months."),
    ("6", "Seller warranty: 6 months."),
    (6, "Seller warranty: 12 months."),
    (6, "No warranty is included."),
    (6, "No warranty."),
    (6, "Seller warranty: 6 months. Only applies to the Blue option."),
    (6, "Shop warranty: 26 weeks."),
    (6, "Warranty: up to 6 months."),
    (6, "Manufacturer warranty only: 6 months."),
    (6, "Manufacturer warranty: 6 months."),
])
def test_no_amount_from_unpublished_conflicting_or_different_scope(months, description):
    reply = _public(LATN, "si-Latn", items=(listing("bright", MODEL, months, description), OTHER))
    assert "thahawuru karanna ba" in reply and not any(c.isdigit() for c in reply)


def test_named_public_policy_conflicts_but_other_items_or_generic_default_do_not_supply_duration():
    reply = _public(EN, "en", supplier_policy=f"{MODEL} seller warranty: 12 months.")
    assert "can’t confirm" in reply and "months" not in reply
    reply = _public(EN, "en", supplier_policy="Fictional Ember Lamp seller warranty: 24 months. Shop warranty: 18 months.")
    assert "6 months" in reply and "24 months" not in reply and "18 months" not in reply


def test_unlisted_duplicate_and_buyer_saved_selection_cannot_supply_a_period():
    unknown = "How many months is the seller warranty on Fictional Unlisted Lamp?"
    assert "can’t find that exact model" in _public(unknown, "en")
    duplicate = (MAIN, OTHER, listing("other-bright", MODEL, 18))
    assert "More than one listing" in _public(EN, "en", items=duplicate)


@pytest.mark.parametrize("question", [
    f"Does {MODEL} have USB input, and how many months is the warranty?",
    f"How long is the warranty on {MODEL}? Add it to my cart.",
    f"Which warranty period is longer, {MODEL} or Fictional Ember Lamp?",
    f"Can I submit a warranty claim using a receipt for {MODEL}?",
    f"Can {MODEL} be repaired or returned under the seller warranty?",
    "How many months is the warranty on my order?",
    f"{MODEL} எத்தனை நாட்களில் பழுது பார்த்துத் தரப்படும்?",
    f"{MODEL} එකට වතුර වැටුණාම වගකීමෙන් අලුත් එකක් දෙනවද?",
])
def test_other_warranty_workflows_are_not_duration_frames(question):
    assert public_warranty_duration_question(question) is None


def test_signed_channel_keeps_existing_menu_and_draft(channel_chat, pilot, monkeypatch):
    channel, store, sent, receive, session = channel_chat
    stamp=f"{channel}LastInboundAt"
    old=store.documents[session]
    store.put(session,{**old,stamp:datetime.now(timezone.utc)-timedelta(seconds=30),
                      "state":"browsing","selectedProductId":OTHER_ID,
                      "cart":[{"variantId":f"{OTHER_ID}-standard","quantity":1}],
                      "customerDraft":{"deliveryNote":"Fictional draft stays"}})
    before=deepcopy(store.documents[session])
    sender,=(p for p in store.documents if p.startswith(f"{channel}Conversations/") and p.count("/")==1)
    menu={"warranty-probe":{"text":"show products"}}
    expires=datetime.now(timezone.utc)+timedelta(minutes=5)
    store.put(sender,{**store.documents[sender],"menu":menu,"menuExpiresAt":expires})
    monkeypatch.setattr(public_chat_service,"session_catalog",lambda *_: {
        "business":{"name":"Fictional Shop"},"products":deepcopy([MAIN,OTHER])})
    receive("fresh-signed-duration", LATN)
    assert "maasa 6" in _reply_text(channel,sent)
    current=store.documents[session]
    assert current[stamp]>before[stamp]
    envelope={stamp,"lastMessage","lastMessageRole","hiddenFromSellerInbox"}
    assert {k:v for k,v in current.items() if k not in envelope}=={
        k:v for k,v in before.items() if k not in envelope}
    assert (store.documents[sender]["menu"],store.documents[sender]["menuExpiresAt"])==(menu,expires)
    assert not _orders(store)
    whatsapp_service.notify_seller_attention.assert_not_called()
