"""Real read-only storefront and signed-channel replies for a customer's own delivery."""

from copy import deepcopy
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, patch

import pytest

from app.services import ai_service, public_chat_service as service, whatsapp_service
from app.services.local_order_status import linked_delivery_status_question, recorded_order_status_text
from scripts.replay_lk_storefront import Replay, SESSION_DOC, SESSION_ID, SESSION_TOKEN
from test_local_linked_order_status import _case, _fixture, _ORDER, _PRIVATE_FIELDS, _provider_config, _REAL_REQUEST, _REF, _WAYBILL
from test_meta_read_only_guards import _linked_session, _reply_text, channel_chat  # noqa: F401
from test_whatsapp_pilot import pilot  # noqa: F401


_READS = [
    ("මගේ ඇණවුම කවද්ද එන්නේ?", "si", "යවලා තියෙනවා", "එන දවස හරියටම", "වැඩ කරන දවස් 3ක්"),
    ("ඕඩර් එක අද එයිද?", "si", "යවලා තියෙනවා", "එන දවස හරියටම", "වැඩ කරන දවස් 3ක්"),
    ("මගේ පාර්සලය තාම කුරියර් එකට දීලාද?", "si", "යවලා තියෙනවා", None, None),
    ("මගේ ඇණවුමේ ට්‍රැකින් අංකය කියන්න.", "si", "වේබිල් අංකය", None, None),
    ("Mage order eka kawadda enne?", "si", "Oyage", "Enna dawasa hariyatama", "working days 3k"),
    ("Order eka ada enawada?", "si", "Oyage", "Enna dawasa hariyatama", "working days 3k"),
    ("Mage parcel eka courier ekata dunna da?", "si", "Oyage", None, None),
    ("Mage parcel eke tracking number eka denna.", "si", "Waybill number eka", None, None),
    ("என் ஆர்டர் எப்போது வரும்?", "ta", "அனுப்பப்பட்டுள்ளது", "எந்த நாளில் வரும்", "3 வேலை நாட்கள்"),
    ("என் பார்சல் எப்போ வரும்?", "ta", "அனுப்பப்பட்டுள்ளது", "எந்த நாளில் வரும்", "3 வேலை நாட்கள்"),
    ("எனது ஆர்டரின் கண்காணிப்பு எண்ணைச் சொல்லுங்கள்.", "ta", "Waybill எண்", None, None),
    ("என் ஆர்டரை கூரியருக்கு கொடுத்து விட்டார்களா?", "ta", "அனுப்பப்பட்டுள்ளது", None, None),
    ("When will my order arrive?", "en", "has been dispatched", "confirmed arrival date", "3 working days"),
    ("Has my parcel been handed to the courier?", "en", "has been dispatched", None, None),
]
_DRAFT = {"orderNumber": _REF, "receipt": {"id": "fictional-receipt-attachment"}}


def _post(replay, query):
    response = replay.client.post(f"/api/v1/public/chat/sessions/{SESSION_ID}/messages",
        headers={"X-Chat-Session-Token": SESSION_TOKEN}, json={"message": query})
    assert response.status_code == 200 and response.headers.get("Cache-Control") == "no-store"
    return response.get_json()


def _assert_reply(text, status, uncertainty, estimate):
    assert all(value in text for value in (_REF, _WAYBILL, status))
    for marker in (*_PRIVATE_FIELDS, "Enter the amount", "will deliver tomorrow", "will contact you"):
        assert marker not in text
    if uncertainty:
        assert uncertainty in text and estimate in text
    else:
        assert not any(phrase in text for phrase in (
            "confirmed arrival date", "එන දවස හරියටම", "Enna dawasa hariyatama", "எந்த நாளில் வரும்",
        ))


@pytest.mark.parametrize(("question", "locale", "status", "uncertainty", "estimate"), _READS)
@pytest.mark.parametrize("receipt_draft", [False, True])
def test_local_linked_web_read_preserves_existing_receipt_and_uses_appropriate_register(
    question, locale, status, uncertainty, estimate, receipt_draft,
):
    provider, notify = Mock(), Mock()
    with Replay() as r, patch.object(ai_service, "request_ai_text", _REAL_REQUEST), \
            patch.object(ai_service, "generate_openai_compatible_answer", provider), \
            patch.object(service, "notify_seller_attention", notify):
        _provider_config(r.app)
        r.case(_case("What's my order status?"), _fixture())
        if receipt_draft:
            r.store.put(SESSION_DOC, {**r.store.documents[SESSION_DOC], "paymentReceiptDraft": {**_DRAFT, "orderId": "own"}})
        initial = deepcopy(r.store.documents[SESSION_DOC])
        versions = dict(r.store.versions)
        reply = _post(r, question)
        assert (reply["action"], reply["state"], reply["language"]) == ("show-order-info", "completed", locale)
        assert bool(reply.get("readOnlyMenu")) is receipt_draft
        _assert_reply(reply["message"], status, uncertainty, estimate)
        current = r.store.documents[SESSION_DOC]
        for key in ("orderId", "orderIds", "cart", "customerDraft", "paymentReceiptDraft", "recentTurns",
                    "pendingCancelOrderId", "confirmedAmounts"):
            assert current.get(key) == initial.get(key)
        assert not [path for path, version in r.store.versions.items()
                    if version != versions.get(path) and path != SESSION_DOC and not path.startswith(SESSION_DOC + "/messages/")]
        assert not r.domain_attempts and not r.network_attempts
        provider.assert_not_called()
        notify.assert_not_called()


@pytest.mark.parametrize(("question", "locale", "status", "uncertainty", "estimate"), [_READS[0], _READS[6], _READS[9]])
def test_signed_linked_reads_do_not_treat_multilingual_delivery_as_receipt_amount(
    channel_chat, monkeypatch, question, locale, status, uncertainty, estimate,
):
    channel, store, sent, receive, path = channel_chat
    _linked_session(store, path)
    store.put("businesses/pilot/orders/owned-current", _ORDER)
    store.put(path, {**store.documents[path], "paymentReceiptDraft": {**_DRAFT, "orderId": "owned-current"}})
    sender_path, = (p for p in store.documents if p.startswith(f"{channel}Conversations/") and p.count("/") == 1)
    previous_menu = {"synthetic-receipt-option": {"text": "skip"}}
    expiry = datetime.now(timezone.utc) + timedelta(minutes=5)
    store.put(sender_path, {**store.documents[sender_path], "menu": previous_menu, "menuExpiresAt": expiry})
    initial = deepcopy(store.documents[path])
    notify = Mock(side_effect=AssertionError("A status read must not contact the seller"))
    monkeypatch.setattr(whatsapp_service, "notify_seller_attention", notify)
    monkeypatch.setattr(service, "notify_seller_attention", notify)
    receive("synthetic-multilingual-delivery-read", question)
    _assert_reply(_reply_text(channel, sent), status, uncertainty, estimate)
    assert store.documents[sender_path]["menu"] == previous_menu
    assert store.documents[sender_path]["menuExpiresAt"] == expiry
    current = store.documents[path]
    for key in ("state", "orderId", "orderIds", "paymentReceiptDraft", "pendingCancelOrderId", "checkoutQuote",
                "customerDraft", "recentTurns"):
        assert current.get(key) == initial.get(key)
    assert store.documents["businesses/pilot/orders/owned-current"] == _ORDER
    notify.assert_not_called()


@pytest.mark.parametrize("question", [
    "How will my parcel arrive?", "When do your deliveries arrive in Galle?", "What delivery fee applies to my order?",
    "Is a parcel bag in stock?", "ඇණවුම අවලංගු කරන්න", "Mage order eka cancel karanna",
    "என் ஆர்டரை ரத்து செய்யுங்கள்", "How do I pay for my order?", "LKR 2,500.00",
    "Will my parcel arrive today? Please cancel it.",
    "Order eka ada enawada? pay karanne kohomada?",
])
def test_new_reader_does_not_treat_fees_stock_payment_or_mutation_as_a_delivery_status(question):
    assert linked_delivery_status_question(question) is None


@pytest.mark.parametrize(("state", "courier", "uncertain"), [
    ("shipped", {"name": "Fictional Courier"}, True),
    ("packed", {"name": "Fictional Courier", "averageDeliveryDays": 3}, True),
    ("delivered", {"name": "Fictional Courier", "averageDeliveryDays": 3}, False),
    ("returned", {}, False),
    ("cancelled", {}, False),
])
def test_arrival_words_never_turn_missing_record_or_closed_delivery_into_a_promise(state, courier, uncertain):
    text = recorded_order_status_text({**_ORDER, "fulfilmentStatus": state, "courierSnapshot": courier},
                                      "en", arrival_requested=True)
    assert ("confirmed arrival date" in text) is uncertain
    assert "working days" not in text
    assert not any(claim in text for claim in ("today", "tomorrow", "will arrive"))


def test_confirmed_reply_language_takes_precedence_over_the_delivery_question_language():
    with Replay() as r:
        r.case(_case("Order status?"), _fixture())
        result = _post(r, "Mage order eka kawadda enne? Reply in Tamil.")
        assert (result["action"], result["language"]) == ("show-order-info", "ta")
        assert "எந்த நாளில் வரும்" in result["message"]
