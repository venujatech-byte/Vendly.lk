"""Only an explicit blocked request with a verified inbox write gets an acknowledgment."""

from unittest.mock import Mock, patch

import pytest
from google.api_core.exceptions import ServiceUnavailable

from app.services import public_chat_service as service
from scripts.replay_lk_storefront import Replay, SESSION_DOC
from test_browsing_handoff_consent import _delivered_text
from test_meta_read_only_guards import channel_chat  # noqa: F401
from test_private_order_edit_merge_context import _initial_web, _ORDER, _ORDER_ID, _post, _set_flow
from test_whatsapp_pilot import pilot  # noqa: F401


_ORDER_WORDING = _ORDER["orderNumber"]
_PUBLISHED_PHONE = "077 123 4567"
_QUEUED_EN = "I added your request to the seller’s inbox."


def _completed(replay, *, state="completed", locale="en", status="confirmed"):
    _initial_web(replay)
    _set_flow(replay.store, SESSION_DOC, state, locale=locale)
    replay.fixture["business"]["phone"] = _PUBLISHED_PHONE
    order_key = next(key for key in replay.store.documents if key.endswith("/orders/" + _ORDER_ID))
    replay.store.put(order_key, {**_ORDER, "fulfilmentStatus": status})


def _notification(result):
    if result == "ambiguous":
        return Mock(side_effect=ServiceUnavailable("synthetic uncertainty"))
    return Mock(return_value=result)


def _check_no_promise(reply):
    normalized = reply.casefold()
    for promise in ("will contact", "get back to you", "reply shortly", "call you", "as soon as possible"):
        assert promise not in normalized


@pytest.mark.parametrize(("prompt", "verb"), [
    ("Please cancel my order.", "cancel"),
    ("change order", "change confirmed"),
    ("Can you update my delivery address?", "change confirmed"),
])
@pytest.mark.parametrize("written", [True, False, None, 1, "ambiguous"])
def test_blocked_authorized_web_uses_an_exact_local_inbox_receipt(prompt, verb, written):
    notify = _notification(written)
    with Replay() as replay, patch.object(service, "notify_seller_attention", notify):
        _completed(replay)
        reply = _post(replay, prompt)
        assert reply["state"] == "completed"
        assert _ORDER_WORDING in reply["message"] and _PUBLISHED_PHONE in reply["message"]
        assert (_QUEUED_EN in reply["message"]) is (written is True)
        _check_no_promise(reply["message"])
        notify.assert_called_once()
        assert notify.call_args.args[-1] == f"Customer asked to {verb} order {_ORDER_WORDING}"
        assert not replay.domain_attempts and not replay.network_attempts
        assert _ORDER_WORDING not in repr(replay.store.documents[SESSION_DOC].get("recentTurns"))


@pytest.mark.parametrize(("prompt", "intent"), [
    ("I don’t want to change order. How can I contact the seller?", "change_order"),
    ("Please do not edit my order.", "change_order"),
    ("How do I change my delivery address?", "change_order"),
    ("Can I change order after payment?", "change_order"),
    ("I’m not asking you to cancel my order.", "cancel_order"),
    ("If I cancel my order, do I pay delivery?", "cancel_order"),
    ("Cancel my order? Just asking.", "cancel_order"),
    ("Please change my order, actually don’t.", "change_order"),
    ("Could you cancel my order? No thanks.", "cancel_order"),
    ("Order eka cancel karanna epa.", "cancel_order"),
    ("ඇණවුම අවලංගු කරන්න එපා.", "cancel_order"),
    ("என் ஆர்டரை ரத்து செய்ய வேண்டாம்.", "cancel_order"),
    ("ஆர்டரை எப்படி ரத்து செய்வது?", "cancel_order"),
])
@pytest.mark.parametrize("state", ["completed", "editing-order"])
def test_refusals_and_information_do_not_escalate_even_with_a_wrong_model_label(prompt, intent, state):
    with Replay() as replay, patch.object(service, "notify_seller_attention", Mock()) as notify:
        _completed(replay, state=state)
        before = replay.store.documents[SESSION_DOC].copy()
        with patch.object(service, "storefront_intent", return_value={"intent": intent, "language": "en"}):
            reply = _post(replay, prompt)
        after = replay.store.documents[SESSION_DOC]
        assert after["state"] == state
        for key in ("orderId", "orderIds", "cart", "customerDraft", "pendingCancelOrderId"):
            assert after.get(key) == before.get(key)
        assert _QUEUED_EN not in reply["message"]
        _check_no_promise(reply["message"])
        notify.assert_not_called()
        assert not replay.domain_attempts and not replay.network_attempts


@pytest.mark.parametrize(("message", "should_notify"), [("done", False), ("Which colours are available?", False), ("address", True)])
def test_editing_flow_only_escalates_a_real_field_selection(message, should_notify):
    with Replay() as replay, patch.object(service, "notify_seller_attention", return_value=True) as notify:
        _completed(replay, state="editing-order")
        reply = _post(replay, message)
        assert notify.call_count == int(should_notify)
        assert (_QUEUED_EN in reply["message"]) is should_notify
        _check_no_promise(reply["message"])
        assert not replay.domain_attempts


@pytest.mark.parametrize(("locale", "prompt", "receipt"), [
    ("si", "මගේ ඇණවුම අවලංගු කරන්න", "inbox එකට එකතු කළා"),
    ("si-Latn", "mage order eka cancel karanna", "inbox ekata add kala"),
    ("ta", "என் ஆர்டரை ரத்து செய்யுங்கள்", "இன்பாக்ஸில் சேர்த்தேன்"),
])
def test_translated_blocked_cancellation_receipts_are_local_and_proven(locale, prompt, receipt):
    with Replay() as replay, patch.object(service, "notify_seller_attention", return_value=True) as notify:
        _completed(replay, locale=locale)
        with patch.object(service, "translate_chat_message", side_effect=AssertionError("Private receipt must stay local")):
            reply = _post(replay, prompt)
        assert receipt in reply["message"]
        assert _ORDER_WORDING in reply["message"]
        notify.assert_called_once()


def test_an_eligible_order_still_asks_for_confirmation_without_sending_to_seller():
    with Replay() as replay, patch.object(service, "notify_seller_attention", Mock()) as notify:
        _completed(replay, status="needs-confirmation")
        reply = _post(replay, "Please cancel my order.")
        assert reply["state"] == "confirming-cancel" and "yes cancel" in reply["message"]
        assert replay.store.documents[SESSION_DOC]["pendingCancelOrderId"] == _ORDER_ID
        notify.assert_not_called()
        assert not replay.domain_attempts


@pytest.mark.parametrize(("prompt", "written", "calls"), [
    ("Please cancel my order.", True, 1),
    ("Please change my order.", False, 1),
    ("I don’t want to change order. How can I contact the seller?", True, 0),
    ("How do I cancel my order?", True, 0),
])
def test_signed_channels_never_turn_information_into_a_seller_contact(channel_chat, monkeypatch, prompt, written, calls):
    channel, store, sent, receive, path = channel_chat
    store.put(path, {**store.documents[path], "state": "completed", "status": "completed",
                     "orderId": _ORDER_ID, "orderIds": [_ORDER_ID]})
    store.put(f"businesses/pilot/orders/{_ORDER_ID}", {**_ORDER, "fulfilmentStatus": "confirmed"})
    notify = Mock(return_value=written)
    monkeypatch.setattr(service, "notify_seller_attention", notify)
    # Explicit positive detection and negative guards are evaluated locally;
    # leave the stock's original disabled-provider setup unchanged.
    monkeypatch.setattr(service, "storefront_intent", lambda *_: {"language": "en"})
    monkeypatch.setattr(service, "detect_chat_language", lambda *_: "en")
    receive("synthetic-blocked-order", prompt)
    reply = _delivered_text(sent, channel)
    assert notify.call_count == calls
    assert (_QUEUED_EN in reply) is bool(written and calls)
    _check_no_promise(reply)
    assert store.documents[path]["state"] == "completed"
