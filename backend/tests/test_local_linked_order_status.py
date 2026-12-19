"""Linked order status uses authorized records and fixed local templates."""

from copy import deepcopy
from unittest.mock import Mock, patch

import pytest

from app.services import ai_service
from app.services.local_order_status import is_linked_status_question, recorded_order_status_text
from scripts.replay_lk_storefront import Replay, SESSION_DOC, SESSION_ID, SESSION_TOKEN
from test_browsing_handoff_consent import _delivered_text
from test_meta_read_only_guards import _linked_session, _reply_text, channel_chat  # noqa: F401
from test_whatsapp_pilot import pilot  # noqa: F401


_REAL_REQUEST = ai_service.request_ai_text
_REF = "VD-81323"
_EARLIER_REF = "VD-81321"
_FOREIGN_REF = "VD-92921"
_WAYBILL = "BAND-Q2/18"
_PRIVATE_FIELDS = ("PRIVATE FIXTURE PERSON", "PRIVATE FIXTURE ADDRESS", "PRIVATE FIXTURE NOTE")
_ORDER = {
    "orderNumber": _REF, "fulfilmentStatus": "shipped", "paymentStatus": "partially-paid",
    "totalAmountMinor": 125001, "waybillNumber": _WAYBILL,
    "courierSnapshot": {"name": "Fictional Courier", "averageDeliveryDays": 3},
    "customerSnapshot": {"name": _PRIVATE_FIELDS[0]}, "deliveryAddress": {"line1": _PRIVATE_FIELDS[1]},
    "internalNotes": _PRIVATE_FIELDS[2],
}
_LANGUAGES = [
    ("What’s my order status?", "en", "has been dispatched"),
    ("status", "en", "has been dispatched"),
    ("මගේ ඇණවුමේ තත්ත්වය මොකක්ද?", "si", "යවලා තියෙනවා"),
    ("Mage order eka dan mona status ekeda?", "si", "dispatched kiyala record eke thiyenawa"),
    ("என் ஆர்டரின் நிலை என்ன?", "ta", "அனுப்பப்பட்டுள்ளது"),
    ("Tamil walin reply karanna. Where is my order?", "ta", "அனுப்பப்பட்டுள்ளது"),
]


def _provider_config(application):
    application.config.update(AI_PROVIDER="groq", AI_API_KEY="fictional-only", AI_MODEL="fixture-only",
                              AI_FAST_MODEL="fixture-only")


def _fixture(order=None, **updates):
    return {"business": {"name": "Fictional shop"}, "products": [], "sessionState": "completed",
            "orderId": "own", "orderIds": ["earlier", "own"], "orders": {
                "own": deepcopy(_ORDER if order is None else order),
                "earlier": {**_ORDER, "orderNumber": _EARLIER_REF, "fulfilmentStatus": "delivered",
                            "waybillNumber": "OLDER-Z/4"},
                "foreign": {**_ORDER, "orderNumber": _FOREIGN_REF, "waybillNumber": "FOREIGN-PIN-2"},
            }, **updates}


def _case(wording, **checks):
    return {"id": "synthetic-linked-status", "locale": "en", "intent": "order_status", "fixture": "fictional",
            "question": wording, "expect": {"outcome": "order_read_only", "facts": [], "mutation": "none",
                                           "actions": ["show-order-info"], **checks}}


@pytest.mark.parametrize(("question", "language", "wanted"), _LANGUAGES)
def test_authorized_local_web_status_copies_only_authorized_facts(question, language, wanted):
    with Replay() as replay, patch.object(ai_service, "request_ai_text", _REAL_REQUEST), \
            patch.object(ai_service, "generate_openai_compatible_answer") as provider:
        _provider_config(replay.app)
        result = replay.case(_case(question, allText=[_REF, _WAYBILL, wanted, "LKR 1,250.01"],
                                   noneText=list(_PRIVATE_FIELDS)), _fixture())
        assert result["passed"], result
        assert result["replyLanguage"] == language
        assert "tomorrow" not in result["reply"]
        assert not result.get("nonChatWrites") and not replay.domain_attempts and replay.network_attempts == 0
        assert not replay.store.documents[SESSION_DOC].get("recentTurns")
        provider.assert_not_called()


@pytest.mark.parametrize(("updates", "expected", "forbidden"), [
    ({"fulfilmentStatus": "needs-confirmation"}, "awaiting confirmation from the seller", "has been dispatched"),
    ({"fulfilmentStatus": "confirmed", "paymentStatus": "pending-payment"}, "inconsistent", "currently confirmed"),
    ({"fulfilmentStatus": None}, "can’t confirm the status", "awaiting confirmation"),
    ({"fulfilmentStatus": "unpublished status"}, "can’t confirm the status", "unpublished status"),
    ({"fulfilmentStatus": ["unexpected"]}, "can’t confirm the status", "has been dispatched"),
    ({"fulfilmentStatus": "returned"}, "marked as returned", "Expected delivery"),
    ({"fulfilmentStatus": "cancelled"}, "is cancelled", "currently confirmed"),
])
def test_fixed_templates_distinguish_pending_conflict_unknown_and_recorded_state(updates, expected, forbidden):
    text = recorded_order_status_text({**_ORDER, **updates}, "en")
    assert expected in text and forbidden not in text
    assert all(value not in text for value in (*_PRIVATE_FIELDS, "working days"))


def test_corrupt_or_missing_optional_fields_are_omitted_not_invented():
    text = recorded_order_status_text({"fulfilmentStatus": "confirmed", "totalAmountMinor": "150000",
                                       "waybillNumber": "WAYBILL\nHIDDEN DETAIL",
                                       "courierSnapshot": {"name": ["bad"]}}, "en")
    assert text == "Your order is currently confirmed."


@pytest.mark.parametrize("wording", [
    "Please cancel my order.",
    "Change my order details.",
    "Can I pay by bank transfer?",
    "What's your delivery fee to Galle?",
])
def test_read_detector_does_not_claim_existing_mutation_or_public_policy(wording):
    assert not is_linked_status_question(wording)


@pytest.mark.parametrize(("question", "wanted", "forbidden"), [
    (f"What is the order status for {_EARLIER_REF}?", _EARLIER_REF, _REF),
    (f"Order status for {_EARLIER_REF} and {_REF}?", "one linked order at a time", _REF),
    (f"Order status for {_EARLIER_REF}, not {_REF}.", _EARLIER_REF, _REF),
    (f"{_EARLIER_REF} එකේ status එක සහ ගාණ කියන්න. අලුත් {_REF} එක ගැන අහන්නේ නෑ.", _EARLIER_REF, _REF),
])
def test_order_conflict_and_named_prior_read_keep_active_order_unchanged(question, wanted, forbidden):
    with Replay() as replay, patch.object(ai_service, "request_ai_text", _REAL_REQUEST), \
            patch.object(ai_service, "generate_openai_compatible_answer") as provider:
        _provider_config(replay.app)
        result = replay.case(_case(question, allText=[wanted], noneText=[forbidden, "FOREIGN-PIN-2"]), _fixture())
        assert result["passed"], result
        assert replay.store.documents[SESSION_DOC]["orderId"] == "own"
        assert not replay.store.documents[SESSION_DOC].get("pendingOrderNumber")
        provider.assert_not_called()


def test_unlinked_reference_keeps_phone_verification_with_no_other_order_fields():
    with Replay() as replay, patch.object(ai_service, "request_ai_text", _REAL_REQUEST), \
            patch.object(ai_service, "generate_openai_compatible_answer") as provider:
        _provider_config(replay.app)
        result = replay.case(_case(f"Order status for {_FOREIGN_REF}?"), _fixture())
        assert result["http"] == 200 and result["action"] == "collect-order-phone", result
        assert result["readOnlyWorkflow"] == "unlinked_order_verification_prompt"
        assert replay.store.documents[SESSION_DOC]["pendingOrderNumber"] == _FOREIGN_REF
        assert all(secret not in result["reply"] for secret in ("FOREIGN-PIN-2", _WAYBILL, *_PRIVATE_FIELDS, "LKR"))
        assert not result.get("nonChatWrites")
        provider.assert_not_called()


def test_linked_status_query_can_use_read_only_branch_without_consuming_receipt_draft():
    with Replay() as replay, patch.object(ai_service, "request_ai_text", _REAL_REQUEST), \
            patch.object(ai_service, "generate_openai_compatible_answer") as provider:
        _provider_config(replay.app)
        replay.case(_case("Order status?"), _fixture())
        draft = {"orderId": "own", "orderNumber": _REF, "receipt": {"id": "synthetic-receipt"}}
        replay.store.put(SESSION_DOC, {**replay.store.documents[SESSION_DOC], "paymentReceiptDraft": draft})
        response = replay.client.post(f"/api/v1/public/chat/sessions/{SESSION_ID}/messages",
            headers={"X-Chat-Session-Token": SESSION_TOKEN}, json={"message": "என் ஆர்டரின் நிலை என்ன?"})
        assert response.status_code == 200
        assert "அனுப்பப்பட்டுள்ளது" in response.get_json()["message"]
        assert replay.store.documents[SESSION_DOC]["paymentReceiptDraft"] == draft
        assert not replay.domain_attempts
        provider.assert_not_called()


@pytest.mark.parametrize(("question", "language", "wanted"), _LANGUAGES[2:5])
def test_signed_meta_status_uses_local_records_without_model_or_checkout(channel_chat, pilot, monkeypatch,
                                                                     question, language, wanted):
    channel, store, sent, receive, session_path = channel_chat
    _linked_session(store, session_path)
    app, *_ = pilot
    _provider_config(app)
    monkeypatch.setattr(ai_service, "request_ai_text", _REAL_REQUEST)
    provider = Mock()
    monkeypatch.setattr(ai_service, "generate_openai_compatible_answer", provider)
    store.put("businesses/pilot/orders/owned-current", _ORDER)
    before = deepcopy(store.documents[session_path])
    receive("signed-linked-local-status", question)
    sent.assert_called_once()
    reply = _delivered_text(sent, channel)
    payload = sent.call_args.kwargs["json"]
    choices = (payload["interactive"]["action"]["buttons"] if channel == "whatsapp"
               else payload["message"]["quick_replies"])
    assert len(choices) == 3
    assert wanted in reply and _REF in reply and _WAYBILL in reply
    assert all(value not in reply for value in (*_PRIVATE_FIELDS, "tomorrow"))
    after = store.documents[session_path]
    assert before.get("recentTurns") == after.get("recentTurns")
    assert before["orderId"] == after["orderId"]
    assert store.documents["businesses/pilot/orders/owned-current"] == _ORDER
    provider.assert_not_called()


def test_bad_web_token_never_reaches_the_authorized_local_status_reader():
    with (
        Replay() as replay,
        patch.object(ai_service, "request_ai_text", _REAL_REQUEST),
        patch.object(ai_service, "generate_openai_compatible_answer") as provider,
    ):
        _provider_config(replay.app)
        replay.case(_case("Order status?"), _fixture())
        response = replay.client.post(
            f"/api/v1/public/chat/sessions/{SESSION_ID}/messages",
            headers={"X-Chat-Session-Token": "other-fictional-token"},
            json={"message": "What is my order status?"},
        )
        assert response.status_code == 401
        assert _REF not in response.get_data(as_text=True)
        provider.assert_not_called()


def test_signed_wrong_reference_never_receives_someone_elses_order_status(channel_chat, pilot, monkeypatch):
    channel, store, sent, receive, session_path = channel_chat
    _linked_session(store, session_path)
    app, *_ = pilot
    _provider_config(app)
    monkeypatch.setattr(ai_service, "request_ai_text", _REAL_REQUEST)
    provider = Mock()
    monkeypatch.setattr(ai_service, "generate_openai_compatible_answer", provider)
    receive("signed-wrong-linked-status", "Order status for VD-82911?")
    reply = _reply_text(channel, sent)
    assert "mobile" in reply.lower()
    assert all(value not in reply for value in ("VD-12001", "LKR", "Unrelated Fixture Person"))
    assert store.documents[session_path]["orderId"] == "owned-current"
    assert store.documents[session_path]["pendingOrderNumber"] == "VD-82911"
    provider.assert_not_called()


def test_legacy_dispatch_and_only_its_saved_relative_estimate_are_reported():
    legacy = {**_ORDER, "fulfilmentStatus": "dispatched"}
    text = recorded_order_status_text(legacy, "en")
    assert "has been dispatched" in text
    assert "recorded estimate is about 3 working days from dispatch" in text
    assert "tomorrow" not in text
    assert "estimate" not in recorded_order_status_text({**legacy, "courierSnapshot": {"name": "Fictional Courier"}}, "en")
    assert "estimate" not in recorded_order_status_text({**legacy, "fulfilmentStatus": "delivered"}, "en")
