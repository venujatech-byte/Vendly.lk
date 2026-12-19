"""Signed synthetic WhatsApp and Messenger request → captured buyer reply."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import socket
from unittest.mock import Mock

import httpx
import pytest
from cryptography.fernet import Fernet

from app.services import ai_service, public_chat_service, whatsapp_service
from app.services.whatsapp_connection_service import save_connection
from test_whatsapp_pilot import pilot, webhook


ORDER_ROOT = "businesses/pilot/orders/"
SENDER = {"whatsapp": "94710000000", "messenger": "987654321"}
INVARIANTS = ("state", "status", "cart", "customerDraft", "pendingVariantId", "confirmedAmounts",
              "orderId", "orderIds", "paymentReceiptDraft", "aiPaused", "recentTurns")


@pytest.fixture(params=["whatsapp", "messenger"])
def channel_chat(pilot, monkeypatch, request):
    application, store, sent = pilot
    channel = request.param
    client = application.test_client()

    def reject_network(*_args, **_kwargs):
        pytest.fail("The synthetic webhook test must not use live transport.")

    for operation in ("connect", "connect_ex", "sendto", "sendmsg"):
        if hasattr(socket.socket, operation):
            monkeypatch.setattr(socket.socket, operation, reject_network)
    monkeypatch.setattr(socket, "getaddrinfo", reject_network)
    monkeypatch.setattr(ai_service, "request_ai_text", reject_network)
    monkeypatch.setattr(whatsapp_service, "notify_seller_attention", Mock())
    monkeypatch.setattr(public_chat_service, "sync_ai_failure_notification", Mock())
    monkeypatch.setattr(public_chat_service, "session_catalog", lambda *_: {
        "business": {"name": "Synthetic channel guard shop"}, "products": [],
    })

    if channel == "messenger":
        # Use normal persisted connection setup and app configuration. Only the
        # synthetic Graph identity response and outbound network are mocked.
        application.config.update(BACKEND_PUBLIC_URL="https://api.example.test",
                                  WHATSAPP_CREDENTIAL_KEY=Fernet.generate_key().decode())
        store.put("businesses/pilot", {"shortCode": "pilot-store", "status": "active"})
        credentials = {"pageId": "88664422", "appSecret": "b" * 32,
                       "verifyToken": "messenger-verify-value", "accessToken": "messenger-access-value"}
        meta = Mock(return_value=httpx.Response(200, json={"id": credentials["pageId"]},
                                               request=httpx.Request("GET", "https://example.test")))
        monkeypatch.setattr(httpx, "get", meta)
        with application.app_context():
            save_connection(store.client, "pilot", credentials, channel="messenger")
        meta.assert_called_once()

    def receive(message_id, text):
        if channel == "whatsapp":
            response = webhook(client, message_id=message_id, text=text)
        else:
            page = credentials["pageId"]
            body = json.dumps({"object": "page", "entry": [{"id": page, "messaging": [{
                "sender": {"id": SENDER[channel]}, "recipient": {"id": page},
                "timestamp": int(datetime.now(timezone.utc).timestamp() * 1000),
                "message": {"mid": message_id, "text": text},
            }]}]}).encode()
            digest = hmac.new(credentials["appSecret"].encode(), body, hashlib.sha256).hexdigest()
            response = client.post("/api/v1/webhooks/messenger/pilot", data=body, content_type="application/json",
                                   headers={"X-Hub-Signature-256": f"sha256={digest}"})
        assert response.status_code == 200, response.get_json(silent=True)

    receive("synthetic-start", "English")
    session_path, = (path for path in store.documents if path.startswith("publicChatSessions/") and path.count("/") == 1)
    assert store.documents[session_path]["channel"] == channel
    sent.reset_mock()
    for name in ("create_order", "create_customer", "create_public_chat_order", "add_items_to_order", "update_order",
                 "update_order_status", "stage_chat_receipt", "finish_chat_receipt"):
        monkeypatch.setattr(public_chat_service, name, reject_network)
    return channel, store, sent, receive, session_path


def _reply_text(channel, sent):
    sent.assert_called_once()
    payload = sent.call_args.kwargs["json"]
    if channel == "whatsapp":
        assert payload["to"] == SENDER[channel]
        assert payload["type"] == "text"
        return payload["text"]["body"]
    assert payload["recipient"] == {"id": SENDER[channel]}
    assert "quick_replies" not in payload["message"]
    return payload["message"]["text"]


def _state(store, session_path):
    return {key: deepcopy(store.documents[session_path].get(key)) for key in INVARIANTS}


def _orders(store):
    return {key: deepcopy(value) for key, value in store.documents.items() if key.startswith(ORDER_ROOT)}


def _order(number, total, paid):
    return {"orderNumber": number, "fulfilmentStatus": "confirmed", "paymentMethod": "deposit",
            "paymentStatus": "partially-paid", "totalAmountMinor": total, "paidAmountMinor": paid,
            "balanceAmountMinor": total - paid}


def _linked_session(store, session_path):
    store.put(session_path, {**store.documents[session_path], "state": "completed", "status": "completed",
                             "orderId": "owned-current", "orderIds": ["owned-old", "owned-current"]})
    store.put(ORDER_ROOT + "owned-current", _order("VD-12001", 455025, 100000))
    store.put(ORDER_ROOT + "owned-old", _order("VD-12002", 800000, 175099))
    store.put(ORDER_ROOT + "foreign", {**_order("VD-82911", 992094, 28100),
                                    "customerSnapshot": {"name": "Unrelated Fixture Person"}})


def test_signed_text_returns_only_authorized_order_amounts_without_writes(channel_chat):
    channel, store, sent, receive, session_path = channel_chat
    _linked_session(store, session_path)
    before, orders = _state(store, session_path), _orders(store)
    if channel == "whatsapp":
        question, localized = "என் ஆர்டரின் மீதித் தொகை என்ன?", "மீதித் தொகை"
    else:
        question, localized = "මගේ ඇණවුමේ ගෙවන්න ඉතිරි මුදල කීයද?", "ඉතිරි මුදල"
    for index, (text, anchors, forbidden) in enumerate([
        (question, (localized, "LKR 1,000.00", "LKR 3,550.25"), ("LKR 4,550.25",)),
        ("How much do I still owe for VD-12002?", ("LKR 6,249.01",), ("LKR 3,550.25",)),
        ("What is the remaining balance on VD-82911?", ("linked to this chat",),
         ("Unrelated Fixture Person", "LKR 9,639.94", "LKR 3,550.25")),
        ("Check the payment status of VD-12001 and VD-12002.", ("linked to this chat",),
         ("LKR 6,249.01", "LKR 3,550.25")),
        ("Check the payment status of VD-12001 and VD-82911.", ("linked to this chat",),
         ("Unrelated Fixture Person", "LKR 9,639.94", "LKR 3,550.25")),
    ]):
        sent.reset_mock()
        receive(f"synthetic-order-{index}", text)
        reply = _reply_text(channel, sent)
        assert all(anchor in reply for anchor in anchors), reply
        assert all(hidden not in reply for hidden in forbidden), reply
        assert _state(store, session_path) == before
        assert _orders(store) == orders


@pytest.mark.parametrize("state", ["browsing", "awaiting-item-quantity", "choosing-payment", "awaiting-confirmation"])
def test_signed_checkout_help_does_not_advance_draft_or_offer_new_checkout_actions(channel_chat, state):
    channel, store, sent, receive, session_path = channel_chat
    store.put(session_path, {**store.documents[session_path], "state": state,
                             "cart": [{"variantId": "existing-line", "quantity": 2}],
                             "customerDraft": {"name": "Saved synthetic shopper"}, "pendingVariantId": "existing-line",
                             "confirmedAmounts": {"subtotalMinor": 50000, "deliveryFeeMinor": 12000}})
    sender_path, = (path for path in store.documents if path.startswith(f"{channel}Conversations/") and path.count("/") == 1)
    previous_menu = {"existing-quantity-action": {"text": "1"}}
    expiry = datetime.now(timezone.utc) + timedelta(minutes=5)
    store.put(sender_path, {**store.documents[sender_path], "menu": previous_menu, "menuExpiresAt": expiry})
    before, orders = _state(store, session_path), _orders(store)
    if channel == "whatsapp":
        question, anchors = ("வாங்கும் படிகள் என்ன? இப்போது ஆர்டர் போட வேண்டாம்.", ("இறுதி ஒப்புதல்", "கூடையை மாற்றவில்லை"))
    else:
        question, anchors = ("Order ekak danne kohomada? Dan order ekak epa.", ("order eka confirm", "cart eka wenas kale na"))
    receive(f"synthetic-checkout-help-{state}", question)
    reply = _reply_text(channel, sent)
    assert all(anchor in reply for anchor in anchors), reply
    assert _state(store, session_path) == before
    assert _orders(store) == orders
    assert store.documents[sender_path]["menu"] == previous_menu
    assert store.documents[sender_path]["menuExpiresAt"] == expiry


def test_signed_messages_remain_silent_during_seller_pause(channel_chat):
    _channel, store, sent, receive, session_path = channel_chat
    _linked_session(store, session_path)
    store.put(session_path, {**store.documents[session_path], "aiPaused": True})
    before, orders = _state(store, session_path), _orders(store)
    messages = ["How much do I still owe?", "Explain checkout steps but do not add anything to the basket."]
    for index, message in enumerate(messages):
        receive(f"synthetic-paused-{index}", message)
    sent.assert_not_called()
    assert _state(store, session_path) == before
    assert _orders(store) == orders
    saved = {row["message"] for key, row in store.documents.items()
             if key.startswith(f"{session_path}/messages/") and row.get("role") == "customer"}
    assert set(messages) <= saved
