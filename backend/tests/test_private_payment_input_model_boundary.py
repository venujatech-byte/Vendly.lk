"""Private payment input uses the normal authorized transcript, never model context."""

from copy import deepcopy
import json
from unittest.mock import Mock, patch

import pytest

from app.services import ai_service, public_chat_service
from app.services.shopping_private_history import has_private_payment_value
from scripts.replay_lk_storefront import Replay, SESSION_DOC, SESSION_ID, SESSION_TOKEN
from test_meta_read_only_guards import _linked_session, channel_chat  # noqa: F401 (offline route fixture)
from test_whatsapp_pilot import pilot  # noqa: F401 (offline route fixture)


_REAL_REQUEST = ai_service.request_ai_text
_REAL_FINISH = public_chat_service.finish_chat_receipt
_NOTE = "My transfer receipt ref is FENCE-MINT-K9Q. Delivery after payment, please."
_REF = "FENCE-MINT-K9Q"
_ORDER_NUMBER = "VD-71133"
_ORDER_PATH = "businesses/pilot/orders/owned-current"


@pytest.mark.parametrize("text", [
    _NOTE,
    "Bank: Fictional Willow. Branch: Sample Hill. A/C: PC12345. Delivery, please.",
    "Account holder: Fictional Willow.",
    "Payment reference: HX-4P36",
    "The bank slip: SLIP-Q482.",
    "ගෙවීම් යොමුව: MINT-42",
    "பரிவர்த்தனை குறிப்பு: MINT-42",
    "Payment ref eka MINT-42.",
])
def test_labeled_values_are_private(text):
    assert has_private_payment_value(text)


@pytest.mark.parametrize("text", [
    "Can I pay by bank transfer?",
    "Is a payment reference required?",
    "Payment reference is required.",
    "Is the receipt number shown in the invoice?",
    "Do I upload the bank slip?",
    "I’m looking for a SLIP-Q482 case.",
    "Does the Power Bank hold a charge?",
    "Can you confirm payment for my latest order?",
])
def test_ordinary_payment_and_product_questions_are_not_private_values(text):
    assert not has_private_payment_value(text)


def _transport(prompt, *_args, **_kwargs):
    if "Classify one message from a customer shopping" in prompt:
        return json.dumps({"intent": "unknown", "language": "en"})
    if "Identify the language" in prompt:
        return "en"
    return None


def _enable_provider(application):
    application.config.update(AI_PROVIDER="groq", AI_API_KEY="synthetic-fixture-only", AI_MODEL="synthetic-fixture-only",
                              AI_FAST_MODEL="synthetic-fixture-only")


def _posted(replay, message):
    result = replay.client.post(f"/api/v1/public/chat/sessions/{SESSION_ID}/messages",
                                headers={"X-Chat-Session-Token": SESSION_TOKEN}, json={"message": message})
    assert result.status_code == 200 and result.headers["Cache-Control"] == "no-store", result.get_json()
    return result.get_json()


def _transcript_contains(store, session_path, original):
    return any(
        row.get("role") == "customer" and row.get("message") == original
        for path, row in store.documents.items() if path.startswith(f"{session_path}/messages/")
    )


def _receipt(order_id, reference):
    return {"orderId": order_id, "orderNumber": reference, "receipt": {"id": "fixture-receipt"}}


def _completed_web_fixture(replay):
    order = {"orderNumber": _ORDER_NUMBER, "fulfilmentStatus": "confirmed", "paymentMethod": "deposit",
             "paymentStatus": "partially-paid", "totalAmountMinor": 230000,
             "paidAmountMinor": 100000, "balanceAmountMinor": 130000}
    fixture = {"business": {"name": "Fictional shop"}, "products": [], "sessionState": "completed",
               "orderId": "owned-payment", "orders": {"owned-payment": order}}
    case = {"id": "linked-payment", "fixture": "fictional", "question": "What's my remaining balance?",
            "locale": "en", "intent": "order_payment_read",
            "expect": {"outcome": "order_read_only", "facts": [], "mutation": "none"}}
    assert replay.case(case, fixture)["passed"]


@pytest.mark.parametrize(("draft", "message", "marker"), [
    (True, _NOTE, _REF),
    (True, f"{_REF}; delivery after the transfer.", _REF),  # guard by draft, not label
    (False, _NOTE, _REF),
    (False, "Bank: Fictional Willow. Branch: Sample Hill. A/C: PC12345. Delivery, please.", "PC12345"),
    (False, "Account holder: Fictional Willow. Delivery, please.", "Fictional Willow"),
])
def test_authorized_website_keeps_payment_input_in_transcript_but_out_of_model_and_memory(draft, message, marker):
    provider = Mock(side_effect=_transport)
    local_translation = Mock(wraps=public_chat_service.translate_chat_message)
    with Replay() as replay, patch.object(ai_service, "request_ai_text", _REAL_REQUEST), \
            patch.object(ai_service, "generate_openai_compatible_answer", provider), \
            patch.object(public_chat_service, "translate_chat_message", local_translation):
        _enable_provider(replay.app)
        _completed_web_fixture(replay)
        session = replay.store.documents[SESSION_DOC]
        # A translated English order-status template used to be another provider path.
        replay.store.put(SESSION_DOC, {**session, "language": "ta",
                                      **({"paymentReceiptDraft": _receipt("owned-payment", _ORDER_NUMBER)} if draft else {})})
        provider.reset_mock()
        local_translation.reset_mock()
        reply = _posted(replay, message)
        assert reply["action"] == "show-order-info" and _ORDER_NUMBER in reply["message"]
        assert marker not in reply["message"]
        assert replay.store.documents[SESSION_DOC].get("orderId") == "owned-payment"
        assert bool(replay.store.documents[SESSION_DOC].get("paymentReceiptDraft")) == draft
        assert _transcript_contains(replay.store, SESSION_DOC, message)
        assert marker not in str(replay.store.documents[SESSION_DOC].get("recentTurns", []))
        assert not replay.domain_attempts and replay.network_attempts == 0
        local_translation.assert_not_called()
        provider.assert_not_called()


@pytest.mark.parametrize("pending_draft", [False, True])
def test_signed_meta_never_saves_payment_note_for_later_model_context(channel_chat, pilot, monkeypatch, pending_draft):
    _, store, _, receive, session_path = channel_chat
    application, *_ = pilot
    _enable_provider(application)
    _linked_session(store, session_path)
    if pending_draft:
        store.put(session_path, {**store.documents[session_path],
                                 "paymentReceiptDraft": _receipt("owned-current", "VD-12001")})
    original_order = deepcopy(store.documents[_ORDER_PATH])
    provider = Mock(side_effect=_transport)
    monkeypatch.setattr(ai_service, "request_ai_text", _REAL_REQUEST)
    monkeypatch.setattr(ai_service, "generate_openai_compatible_answer", provider)
    receive("synthetic-payment-note", _NOTE)
    provider.assert_not_called()
    assert _transcript_contains(store, session_path, _NOTE)
    assert _REF not in str(store.documents[session_path].get("recentTurns", []))

    if pending_draft:
        # Exercise the real local-only skip against a synthetic draft.
        monkeypatch.setattr(public_chat_service, "finish_chat_receipt", _REAL_FINISH)
        receive("synthetic-skip", "skip")
        assert not store.documents[session_path].get("paymentReceiptDraft")
    receive("synthetic-reopen-shopping", "another order")
    assert store.documents[session_path]["state"] == "browsing"
    provider.reset_mock()
    receive("synthetic-shopping-question", "What do you sell here?")
    assert provider.called
    assert _REF not in str(provider.call_args_list)
    assert _transcript_contains(store, session_path, _NOTE)
    assert store.documents[_ORDER_PATH] == original_order


def test_older_labeled_payment_refs_are_removed_before_public_provider_history_copy():
    public_turn = {"role": "customer", "text": "Do you sell a blue pouch?", "aiHistoryVersion": 1}
    private_turn = {**public_turn, "text": _NOTE}
    assert public_chat_service.model_conversation_history({"recentTurns": [public_turn, private_turn]}) == [public_turn]
