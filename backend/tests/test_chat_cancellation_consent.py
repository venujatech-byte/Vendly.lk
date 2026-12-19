"""Exercise ordinary cancellation consent with synthetic local transports only."""

from unittest.mock import Mock, patch

import pytest

from app.core.errors import ApiError
from app.services import public_chat_service as service
from scripts.replay_lk_storefront import Replay, SESSION_DOC, SESSION_ID
from test_browsing_handoff_consent import _delivered_text
from test_meta_read_only_guards import channel_chat  # noqa: F401
from test_private_order_edit_merge_context import _ORDER, _ORDER_ID, _initial_web, _post, _set_flow
from test_whatsapp_pilot import pilot  # noqa: F401


def _start(replay):
    _initial_web(replay)
    _set_flow(replay.store, SESSION_DOC, "completed", locale="en")
    reply = _post(replay, "Please cancel my order.")
    assert reply["state"] == "confirming-cancel"
    assert "yes cancel" in reply["message"]
    assert replay.store.documents[SESSION_DOC]["pendingCancelOrderId"] == _ORDER_ID
    return reply


@pytest.mark.parametrize("message", [
    "No, don’t cancel it.", "Please keep the order. Don’t cancel.", "yes", "cancel",
    "Yes cancel?", "I typed 'yes cancel' accidentally.", "Yes cancel, but only if it is free.",
    "Cancel karanna epa.", "අවලංගු කරන්න එපා", "ரத்து செய்யாதீர்கள்",
])
def test_web_refusal_or_ambiguity_never_updates_stock_or_calls_the_seller(message):
    with Replay() as replay, patch.object(service, "update_order_status", Mock()) as update, \
            patch.object(service, "notify_seller_attention", Mock()) as notify:
        _start(replay)
        before = replay.store.documents[SESSION_DOC].copy()
        with patch.object(service, "translate_chat_message", side_effect=AssertionError("Consent is local")), \
                patch.object(service, "storefront_intent", side_effect=AssertionError("Consent is local")):
            reply = _post(replay, message)
        after = replay.store.documents[SESSION_DOC]
        assert reply["state"] == "completed"
        for key in ("cart", "customerDraft", "orderId", "recentTurns"):
            assert after.get(key) == before.get(key)
        assert not after["pendingCancelOrderId"]
        update.assert_not_called()
        notify.assert_not_called()
        assert replay.network_attempts == 0


@pytest.mark.parametrize(("message", "expected"), [
    ("Yes, cancel!", "has been cancelled"),
    ("Ow cancel karanna", "order eka cancel kala"),
    ("ඔව් අවලංගු කරන්න", "ඇණවුම අවලංගු කළා"),
    ("ஆம் ரத்து செய்யுங்கள்", "ஆர்டர் ரத்து செய்யப்பட்டது"),
])
def test_only_the_active_order_is_cancelled_with_a_local_exact_positive(message, expected):
    with Replay() as replay, patch.object(service, "update_order_status", Mock()) as update, \
            patch.object(service, "notify_seller_attention", Mock()) as notify:
        _start(replay)
        reply = _post(replay, message)
        assert reply["state"] == "completed"
        assert expected in reply["message"]
        assert _ORDER["orderNumber"] in reply["message"]
        update.assert_called_once()
        assert update.call_args.args[2] == _ORDER_ID
        assert update.call_args.args[-1]["status"] == "cancelled"
        notify.assert_called_once()
        assert not replay.store.documents[SESSION_DOC]["pendingCancelOrderId"]
        assert replay.network_attempts == 0


@pytest.mark.parametrize("change", [
    {"pendingCancelOrderId": None}, {"pendingCancelOrderId": "old-order"},
    {"orderId": "another-order"}, {"pendingCancelOrderId": {"orderId": _ORDER_ID}},
])
def test_a_missing_or_changed_confirmation_binding_never_notifies_or_updates(change):
    with Replay() as replay, patch.object(service, "update_order_status", Mock()) as update, \
            patch.object(service, "notify_seller_attention", Mock()) as notify:
        _start(replay)
        stored = replay.store.documents[SESSION_DOC]
        replay.store.put(SESSION_DOC, {**stored, **change})
        reply = _post(replay, "Yes cancel")
        assert "no longer active" in reply["message"]
        assert reply["state"] == "completed"
        update.assert_not_called()
        notify.assert_not_called()


def test_wrong_web_session_proof_cannot_consume_a_real_active_prompt():
    with Replay() as replay, patch.object(service, "update_order_status", Mock()) as update, \
            patch.object(service, "notify_seller_attention", Mock()) as notify:
        _start(replay)
        endpoint = f"/api/v1/public/chat/sessions/{SESSION_ID}/messages"
        wrong = replay.client.post(endpoint, headers={"X-Chat-Session-Token": "synthetic-wrong-proof"},
                                   json={"message": "Yes cancel"})
        assert wrong.status_code in {401, 403}
        assert replay.store.documents[SESSION_DOC]["pendingCancelOrderId"] == _ORDER_ID
        update.assert_not_called()
        notify.assert_not_called()


@pytest.mark.parametrize(("code", "wording", "notifications"), [
    ("chat_cancellation_mismatch", "no longer active", 0),
    ("chat_cancellation_advanced", "already moved on", 1),
    ("order_update_busy", "couldn’t confirm cancellation", 0),
])
def test_a_changed_order_or_session_is_not_reported_as_cancelled(code, wording, notifications):
    with Replay() as replay, patch.object(service, "update_order_status", side_effect=ApiError(code, "fixture", 409)), \
            patch.object(service, "notify_seller_attention", return_value=False) as notify:
        _start(replay)
        reply = _post(replay, "Yes cancel")
        assert wording in reply["message"]
        assert "will contact" not in reply["message"]
        assert notify.call_count == notifications


@pytest.mark.parametrize(("message", "allowed"), [
    ("No, don’t cancel it.", False), ("Yes cancel", True), ("Yes please", False),
])
def test_real_signed_meta_channels_use_the_same_explicit_consent(channel_chat, monkeypatch, message, allowed):
    channel, store, sent, receive, path = channel_chat
    store.put(path, {**store.documents[path], "state": "completed", "status": "completed",
                     "orderId": _ORDER_ID, "orderIds": [_ORDER_ID]})
    store.put(f"businesses/pilot/orders/{_ORDER_ID}", _ORDER)
    update, notify = Mock(), Mock(return_value=True)
    monkeypatch.setattr(service, "update_order_status", update)
    monkeypatch.setattr(service, "notify_seller_attention", notify)
    # The legacy path may classify the initial request. Stub it only for
    # setup; the signed confirmation must run without any provider access.
    with monkeypatch.context() as setup:
        setup.setattr(service, "storefront_intent", lambda *_args, **_kwargs: {})
        setup.setattr(service, "detect_chat_language", lambda *_: "en")
        receive("open-cancellation", "Please cancel my order.")
    assert "yes cancel" in _delivered_text(sent, channel)
    assert store.documents[path]["pendingCancelOrderId"] == _ORDER_ID
    update.assert_not_called()
    notify.assert_not_called()
    sent.reset_mock()
    receive("answer-cancellation", message)
    result = _delivered_text(sent, channel)
    assert ("has been cancelled" if allowed else "has not been cancelled") in result
    assert update.call_count == notify.call_count == int(allowed)
    if allowed:
        assert update.call_args.args[2] == _ORDER_ID
    assert store.documents[path]["state"] == "completed"
    assert not store.documents[path]["pendingCancelOrderId"]



def test_exact_confirmation_without_a_prompt_never_escalates_an_existing_order():
    with Replay() as replay, patch.object(service, "update_order_status", Mock()) as update, \
            patch.object(service, "notify_seller_attention", Mock()) as notify:
        _initial_web(replay)
        _set_flow(replay.store, SESSION_DOC, "completed", locale="en")
        body = _post(replay, "Yes, cancel my order.")
        assert body["state"] == "completed"
        assert "no longer active" in body["message"]
        update.assert_not_called()
        notify.assert_not_called()
