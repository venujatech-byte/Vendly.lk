"""The seller's defective-item reporting period is not an approval or an action."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest

from app.services import public_chat_service, whatsapp_service
from app.services.public_defect_reporting import defective_reporting_fact, defective_reporting_locale
from scripts import replay_lk_storefront as route
from test_meta_read_only_guards import _orders, _reply_text, channel_chat  # noqa: F401
from test_whatsapp_pilot import pilot  # noqa: F401


EN = "How many days do I have to report an item that arrived defective?"
SI = "දෝෂයක් ගැන කඩේට කියන්න තියෙන දවස් ගණන් කරන්නේ භාණ්ඩය ලැබුණු දවසේ ඉඳන්ද?"
LATN = "Faulty item report deadline eka bill eka labuna dawase indanda, item eka labuna dawase indanda?"
TA = "பழுதான பொருள் வந்து சேர்ந்த பிறகு எத்தனை நாளுக்குள் தெரிவிக்க வேண்டும்?"
RULE = "Report defective items within 9 calendar days of delivery. Include the original receipt."
RECEIVED = "Report defective items within 6 calendar days of receiving the item. Include the original purchase receipt."
ITEM = {"id": "fictional-device", "name": "Fictional Test Device", "categoryName": "Test Goods",
        "availableStock": 9, "sellingPriceMinor": 289922, "variants": [
            {"id": "fictional-sku", "availableStock": 9, "sellingPriceMinor": 289922},
        ]}


class ReadOnlyReplay(route.Replay):
    def __enter__(self):
        super().__enter__()
        self.calls = []
        @self.app.after_request
        def capture(response):
            self.payload = response.get_json(silent=True)
            return response
        for name in ("storefront_intent", "generate_catalogue_answer", "conversation_language", "translate_chat_message",
                     "notify_seller_attention", "sync_ai_failure_notification", "model_conversation_history",
                     "cheapest_courier_quote"):
            def unexpected(*_args, method=name, **_kwargs):
                self.calls.append(method)
                raise AssertionError(f"reporting policy called {method}")
            self.stack.enter_context(patch.object(self.service, name, unexpected))
        return self


def _post(question, locale="en", source=RULE):
    fixture = {"business": {"name": "Fictional Reporting Shop", "storefrontPolicyAnswers": {"returns": source}},
               "products": [deepcopy(ITEM)], "shownProductIds": ["fictional-device"],
               "selectedProductId": "fictional-device", "detailProductId": "fictional-device",
               "cart": [{"variantId": "fictional-sku", "quantity": 1}],
               "customerDraft": {"deliveryNote": "Fictional unchanged draft"}}
    case = {"id": "reported-defect", "locale": locale, "intent": "seller_defect_reporting", "question": question,
            "fixture": "fictional", "expect": {"outcome": "supported", "facts": [], "mutation": "none",
                                             "actions": ["conversation"], "currentProductId": "fictional-device",
                                             "productIds": []}}
    with ReadOnlyReplay() as replay:
        result = replay.case(case, fixture)
        assert result["passed"], result
        assert replay.payload["readOnlyMenu"] and not replay.calls
        state = replay.store.documents[route.SESSION_DOC]
        for field in ("cart", "customerDraft", "selectedProductId", "detailProductId"):
            assert state[field] == fixture[field]
        assert state["lastShownProductIds"] == fixture["shownProductIds"] and not state.get("recentTurns")
        assert not replay.domain_attempts and not replay.network_attempts
    return result["reply"]


@pytest.mark.parametrize(("question", "locale", "source", "required"), [
    (EN, "en", RULE, ("9 calendar days of delivery", "include the original receipt")),
    (SI, "si", RULE, ("ඩිලිවරි දවසේ", "කැලැන්ඩර් දවස් 9", "මුල් බිල්පත")),
    (LATN, "si-Latn", RECEIVED, ("item eka labuna", "calendar days 6", "original purchase receipt")),
    (TA, "ta", RULE, ("விநியோகத்திலிருந்து", "9 நாள்", "காலண்டர்", "அசல் ரசீது")),
    (EN + " Reply in Sinhala.", "si", RULE, ("ඩිලිවරි දවසේ", "කැලැන්ඩර් දවස් 9")),
])
def test_exact_storefront_policy_preserves_calendar_count_event_and_published_proof(question, locale, source, required):
    text = _post(question, locale, source)
    assert all(word in text for word in required), text
    assert "refund" not in text.casefold() and "approved" not in text.casefold()


@pytest.mark.parametrize("source", [
    "",
    "Report defective items within 6 calendar days. Include the original receipt.",
    "Report defective items within 6 calendar days of receipt. Include the original receipt.",
    "Report defective items within 6 calendar days of the order date. Include the original receipt.",
    "Report defective items within 6 calendar days of purchase. Include the original receipt.",
    "Report defective items within 6 working days of delivery. Include the original receipt.",
    "Report defective items within 0 calendar days of delivery. Include the original receipt.",
    "Report defective items within 1 calendar days of delivery. Include the original receipt.",
    "Report defective items within 6 calendar days of delivery.",
    "Report defective items within 6 calendar days of delivery. Include the bank account number.",
    "Unopened items may be returned within 9 days of delivery.",
    RULE + " Except for outlet items.",
    RULE + " Report defective items within 3 calendar days of purchase.",
])
def test_no_default_clock_and_no_partial_or_conflicting_seller_terms(source):
    assert defective_reporting_fact(source) is None
    reply = _post(EN, source=source)
    assert "can’t confirm" in reply and not any(char.isdigit() for char in reply)


@pytest.mark.parametrize("message", [
    "Does the seven-day period start when I order or when the parcel arrives?",
    "Seven days from delivery ஆ, order date ஆ?",
    "Can I return a custom lamp if its box is unopened?",
    "How many days do I have to report the defective Fictional Test Device?",
    EN + " Please open my return and give me a refund.",
    "I already sent the receipt; has my refund been approved?",
    "How long can unused items be returned after delivery?",
    "How long are defective items eligible to be returned under the law?",
])
def test_nonreporting_model_specific_compound_or_legal_questions_are_not_this_route(message):
    assert defective_reporting_locale(message) is None


def test_signed_channels_keep_existing_menu_cart_and_draft(channel_chat, pilot, monkeypatch):
    channel, store, sent, receive, session = channel_chat
    stamp = f"{channel}LastInboundAt"
    row = store.documents[session]
    store.put(session, {**row, stamp: datetime.now(timezone.utc)-timedelta(seconds=30), "state": "browsing",
                        "cart": [{"variantId": "fictional-sku", "quantity": 1}],
                        "customerDraft": {"deliveryNote": "Fictional saved draft"}})
    before = deepcopy(store.documents[session])
    sender, = (p for p in store.documents if p.startswith(f"{channel}Conversations/") and p.count("/") == 1)
    menu = {"existing": {"text": "show products"}}
    expiry = datetime.now(timezone.utc)+timedelta(minutes=5)
    store.put(sender, {**store.documents[sender], "menu": menu, "menuExpiresAt": expiry})
    monkeypatch.setattr(public_chat_service, "session_catalog", lambda *_: {
        "business": {"storefrontPolicyAnswers": {"returns": RECEIVED}}, "products": [deepcopy(ITEM)],
    })
    receive("defect-reporting-signed", LATN)
    assert "item eka labuna" in _reply_text(channel, sent) and "calendar days 6" in _reply_text(channel, sent)
    current = store.documents[session]
    assert current[stamp] > before[stamp]
    envelopes = {stamp, "lastMessage", "lastMessageRole", "hiddenFromSellerInbox"}
    assert {k: v for k, v in current.items() if k not in envelopes} == {
        k: v for k, v in before.items() if k not in envelopes
    }
    assert (store.documents[sender]["menu"], store.documents[sender]["menuExpiresAt"]) == (menu, expiry)
    assert not _orders(store)
    whatsapp_service.notify_seller_attention.assert_not_called()
