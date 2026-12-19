"""Exercise provider payloads through Flask with synthetic credentials and offline mocks."""

import hashlib
import hmac
import json
from datetime import datetime, timezone
from unittest.mock import Mock

import httpx
import pytest

from app.core.errors import ApiError
from app.services import messenger_service, whatsapp_service
from test_whatsapp_pilot import SETTINGS, WEBHOOK, messenger_event, pilot  # noqa: F401  (shared offline fixture)


def _signed_post(client, path, payload):
    body = json.dumps(payload).encode()
    signature = hmac.new(SETTINGS["APP_SECRET"].encode(), body, hashlib.sha256).hexdigest()
    return client.post(path, data=body, content_type="application/json",
                       headers={"X-Hub-Signature-256": f"sha256={signature}"})


def _wa_message(mid, kind="text", **data):
    return {
        "from": "94710000000", "id": mid, "type": kind,
        "timestamp": str(int(datetime.now(timezone.utc).timestamp())), **data,
    }


def _wa_change(messages, phone_id=SETTINGS["PHONE_NUMBER_ID"]):
    return {"field": "messages", "value": {"metadata": {"phone_number_id": phone_id}, "messages": messages}}


def _inbound_question(client, monkeypatch, channel, mid="same-event"):
    question = "Does this phone support quick charging?"
    if channel == "messenger":
        return messenger_event(client, monkeypatch, mid, {"text": question})
    payload = {"object": "whatsapp_business_account", "entry": [
        {"changes": [_wa_change([_wa_message(mid, text={"body": question})])]},
    ]}
    return _signed_post(client, WEBHOOK, payload)


def test_whatsapp_accepts_valid_siblings_in_a_signed_mixed_batch(pilot, monkeypatch):
    app, store, send = pilot
    answer = Mock(return_value={"message": "Product answer"})
    monkeypatch.setattr(whatsapp_service, "answer_public_message", answer)
    valid = _wa_message("wamid.valid", text={"body": "Does this model support fast charging?"})
    payload = {
        "object": "whatsapp_business_account",
        "entry": [
            42, {"changes": {"not": "a list"}},
            {"changes": [
                None, {"field": "messages", "value": "wrong shape"},
                {"field": "messages", "value": {"metadata": "wrong shape"}},
                _wa_change({"not": "a list"}),
                _wa_change([valid], phone_id="87654321"),
                {"field": "messages", "value": {
                    "metadata": {"phone_number_id": SETTINGS["PHONE_NUMBER_ID"]},
                    "statuses": [{"id": "wamid.sent", "status": "delivered"}],
                }},
                _wa_change([
                    None, _wa_message("bad-text", text=[]),
                    _wa_message("bad-interactive", "interactive", interactive={"type": "button_reply", "button_reply": []}),
                    _wa_message("bad-image", "image", image=True), valid,
                ]),
            ]},
        ],
    }
    with app.test_client() as client:
        assert _signed_post(client, WEBHOOK, payload).status_code == 200
        assert _signed_post(client, WEBHOOK, payload).status_code == 200
    answer.assert_called_once()
    send.assert_called_once()
    assert send.call_args.kwargs["json"]["text"]["body"] == "Product answer"
    assert len([path for path in store.documents if "/whatsappEvents/" in path]) == 1


@pytest.mark.parametrize("entry", [1, {}, "not an array", None])
def test_whatsapp_ignores_unusable_top_level_entry(pilot, entry):
    app, _, send = pilot
    payload = {"object": "whatsapp_business_account", "entry": entry}
    assert _signed_post(app.test_client(), WEBHOOK, payload).status_code == 200
    send.assert_not_called()


def test_messenger_batches_drop_malformed_quick_replies_without_using_button_title_as_text(pilot, monkeypatch):
    app, store, send = pilot
    page_id = SETTINGS["PHONE_NUMBER_ID"]
    settings = {**SETTINGS, "CHANNEL": "messenger", "businessId": "pilot"}
    monkeypatch.setattr("app.api.whatsapp.seller_connection_config", lambda *args, **kwargs: settings)
    answer = Mock(return_value={"message": "Product answer"})
    monkeypatch.setattr(whatsapp_service, "answer_public_message", answer)

    def event(mid, text, **kwargs):
        return {
            "sender": {"id": "987654321"}, "recipient": {"id": page_id},
            "timestamp": int(datetime.now(timezone.utc).timestamp() * 1000),
            "message": {"mid": mid, "text": text, **kwargs},
        }

    payload = {"object": "page", "entry": [
        {"id": page_id, "messaging": "wrong shape"},
        {"id": page_id, "messaging": [
            1, event("echo", "Echo", is_echo=True),
            event("malformed", "Confirm order", quick_reply={"payload": []}),
            event("empty", "Confirm order", quick_reply={}),
            event("valid", "Does this model support fast charging?"),
        ]},
    ]}
    assert _signed_post(app.test_client(), "/api/v1/webhooks/messenger/pilot", payload).status_code == 200
    answer.assert_called_once()
    send.assert_called_once()
    assert send.call_args.kwargs["json"]["message"] == {"text": "Product answer"}
    assert len([path for path in store.documents if "/messengerEvents/" in path]) == 1


def test_messenger_uses_an_available_photo_when_another_attachment_cannot_be_opened(pilot, monkeypatch):
    app, _, send = pilot

    read = Mock(return_value="data:image/png;base64,dGVzdA==")
    monkeypatch.setattr(whatsapp_service, "_read_photo", read)
    save = Mock(return_value={"message": "I received your photo."})
    monkeypatch.setattr(whatsapp_service, "attach_public_chat_image", save)
    attachments = [
        {"type": "audio", "payload": {"url": None}},
        {"type": "image", "payload": {}},
        {"type": "image", "payload": {"url": "https://scontent.example.test/photo"}},
    ]
    response = messenger_event(app.test_client(), monkeypatch, "photo", {"attachments": attachments})
    assert response.status_code == 200
    read.assert_called_once_with("https://scontent.example.test/photo", messenger=True)
    save.assert_called_once()
    assert send.call_args.kwargs["json"]["message"]["text"] == "I received your photo."


@pytest.mark.parametrize("provider_error", [
    {"error": {"code": 190}},
    {"error": {"code": 200}},
    {"error": {"code": 551}},
    {"error": {"code": 100, "error_subcode": 42}},
    {"error": ["unstructured"]},
])
def test_messenger_does_not_replace_a_non_format_rejection_with_another_send(pilot, monkeypatch, provider_error):
    app, _, send = pilot
    send.return_value = httpx.Response(
        400, json=provider_error, request=httpx.Request("POST", "https://example.test"),
    )
    response = messenger_event(app.test_client(), monkeypatch, "greeting", {"text": "Hi"})
    assert response.status_code == 503
    send.assert_called_once()
    assert "quick_replies" in send.call_args.kwargs["json"]["message"]


@pytest.mark.parametrize("channel", ["whatsapp", "messenger"])
def test_rejected_photo_falls_back_to_text_without_replaying_photo_or_order_turn(pilot, monkeypatch, channel):
    app, _, send = pilot
    photo = "https://shop.example.test/product.png"
    answer = Mock(return_value={"message": "The answer."})
    monkeypatch.setattr(whatsapp_service, "answer_public_message", answer)
    monkeypatch.setattr(whatsapp_service, "format_reply", lambda *args: {
        "fallback": "The answer.", "followups": [{"photo": photo}, {"text": "More details."}],
    })
    outgoing = []

    def send_response(url, *, json, **kwargs):
        request = httpx.Request("POST", url)
        message = json["message"] if channel == "messenger" else json
        is_image = "attachment" in message if channel == "messenger" else message["type"] == "image"
        if is_image:
            outgoing.append("image")
            return httpx.Response(400, json={"error": {"code": 100}}, request=request)
        body = message["text"] if channel == "messenger" else message["text"]["body"]
        outgoing.append(body)
        if body == photo and outgoing.count(photo) == 1:
            raise httpx.ReadTimeout("synthetic ambiguous response")
        return httpx.Response(200, request=request)

    send.side_effect = send_response
    client = app.test_client()
    assert _inbound_question(client, monkeypatch, channel).status_code == 503
    assert _inbound_question(client, monkeypatch, channel).status_code == 200
    assert _inbound_question(client, monkeypatch, channel).status_code == 200
    answer.assert_called_once()
    if channel == "whatsapp":
        assert outgoing == ["The answer.", "image", photo, photo, "More details."]
    else:
        assert outgoing == ["image", photo, photo, "More details.", "The answer."]


@pytest.mark.parametrize("ambiguous", [True, False])
def test_manual_messenger_reply_distinguishes_unknown_delivery_from_rejection(pilot, monkeypatch, ambiguous):
    _, store, send = pilot
    page_id = SETTINGS["PHONE_NUMBER_ID"]
    monkeypatch.setattr(messenger_service, "seller_connection_config", lambda *a, **kw: SETTINGS)
    if ambiguous:
        send.side_effect = httpx.ReadTimeout("synthetic timeout")
    else:
        send.return_value = httpx.Response(400, request=httpx.Request("POST", "https://example.test"))
    session = {"messengerSenderId": "987654321", "messengerPageId": page_id,
               "messengerLastInboundAt": datetime.now(timezone.utc)}
    with pytest.raises(ApiError) as error:
        messenger_service.send_messenger_seller_message(store.client, "pilot", session, "Hi")
    expected = "messenger_delivery_unknown" if ambiguous else "messenger_delivery_failed"
    assert error.value.code == expected
    send.assert_called_once()


@pytest.mark.parametrize("channel", ["whatsapp", "messenger"])
def test_seller_pause_during_first_question_suppresses_the_automated_reply(pilot, monkeypatch, channel):
    app, store, send = pilot

    def pause_while_preparing_reply(database, session_id, token, payload, *, channel_stock_queue):
        assert channel_stock_queue is True
        path = f"publicChatSessions/{session_id}"
        store.put(path, {**store.documents[path], "aiPaused": True})
        return {"message": "This reply is no longer wanted."}

    answer = Mock(side_effect=pause_while_preparing_reply)
    monkeypatch.setattr(whatsapp_service, "answer_public_message", answer)
    client = app.test_client()
    assert _inbound_question(client, monkeypatch, channel).status_code == 200
    assert _inbound_question(client, monkeypatch, channel).status_code == 200
    answer.assert_called_once()
    send.assert_not_called()


@pytest.mark.parametrize("channel", ["whatsapp", "messenger"])
@pytest.mark.parametrize("replace_session", [False, True])
def test_retry_never_replays_reply_after_seller_pause_or_conversation_replacement(
    pilot, monkeypatch, channel, replace_session,
):
    app, store, send = pilot
    answer = Mock(return_value={"message": "The reply to the original conversation."})
    monkeypatch.setattr(whatsapp_service, "answer_public_message", answer)
    send.side_effect = httpx.ReadTimeout("synthetic")
    client = app.test_client()
    assert _inbound_question(client, monkeypatch, channel).status_code == 503
    sender_path, = (path for path in store.documents if path.startswith(f"{channel}Conversations/") and path.count("/") == 1)
    sender = store.documents[sender_path]
    session_path = f"publicChatSessions/{sender['sessionId']}"
    if replace_session:
        store.put("publicChatSessions/replacement", {**store.documents[session_path], "aiPaused": False})
        store.put(sender_path, {**sender, "sessionId": "replacement"})
    else:
        store.put(session_path, {**store.documents[session_path], "aiPaused": True})

    send.side_effect = None
    assert _inbound_question(client, monkeypatch, channel).status_code == 200
    assert _inbound_question(client, monkeypatch, channel).status_code == 200
    answer.assert_called_once()
    send.assert_called_once()


def test_worker_with_superseded_sender_lease_cannot_checkpoint_or_send(pilot, monkeypatch):
    app, store, send = pilot

    def replace_lease(database, session_id, token, payload, *, channel_stock_queue):
        assert channel_stock_queue is True
        path, = (key for key in store.documents if key.startswith("whatsappConversations/") and key.count("/") == 1)
        store.put(path, {**store.documents[path], "lease": "new-worker"})
        return {"message": "The expired worker no longer owns the reply."}

    answer = Mock(side_effect=replace_lease)
    monkeypatch.setattr(whatsapp_service, "answer_public_message", answer)
    assert _inbound_question(app.test_client(), monkeypatch, "whatsapp").status_code == 503
    answer.assert_called_once()
    send.assert_not_called()
    event, = (data for path, data in store.documents.items() if "/whatsappEvents/" in path)
    assert event["state"] == "processing"


@pytest.mark.parametrize("channel", ["whatsapp", "messenger"])
def test_channel_reply_language_does_not_consume_inline_shopping_question(pilot, monkeypatch, channel):
    from app.services import public_chat_service
    from test_chat_conversation import catalogue

    app, _, send = pilot
    monkeypatch.setattr(public_chat_service, "session_catalog", lambda *_: {
        "business": {"name": "Synthetic seller"}, "products": catalogue(),
    })
    question = "GM2 Pro Earbuds eka stock thiyenawada? Singlish walin reply karanna."
    client = app.test_client()
    if channel == "messenger":
        result = messenger_event(client, monkeypatch, "reply-language-inline", {"text": question})
        text = send.call_args.kwargs["json"]["message"]["text"]
    else:
        result = _signed_post(client, WEBHOOK, {"object": "whatsapp_business_account", "entry": [
            {"changes": [_wa_change([_wa_message("reply-language-inline", text={"body": question})])]},
        ]})
        text = send.call_args.kwargs["json"]["interactive"]["body"]["text"]
    assert result.status_code == 200
    assert "GM2 Pro Earbuds" in text and "stock thiyenawa" in text
    assert not public_chat_service.SINHALA_SCRIPT.search(text)


def test_singlish_directive_cannot_change_the_next_message_in_the_same_meta_batch(pilot, monkeypatch):
    from app.services import public_chat_service
    from test_chat_conversation import catalogue

    app, store, send = pilot
    monkeypatch.setattr(public_chat_service, "session_catalog", lambda *_: {
        "business": {"name": "Synthetic seller"}, "products": catalogue(),
    })
    messages = [
        _wa_message("style-1", text={"body": "GM2 Pro Earbuds eka stock thiyenawada? Reply in Singlish."}),
        _wa_message("style-2", text={"body": "GM2 Pro Earbuds එක තියෙනවද?"}),
    ]
    result = _signed_post(app.test_client(), WEBHOOK, {"object": "whatsapp_business_account", "entry": [
        {"changes": [_wa_change(messages)]},
    ]})
    assert result.status_code == 200
    first, second = [call.kwargs["json"]["interactive"]["body"]["text"] for call in send.call_args_list]
    assert "stock thiyenawa" in first
    assert "තියෙනවා" in second
    session, = [data for path, data in store.documents.items()
                if path.startswith("publicChatSessions/") and path.count("/") == 1]
    assert session["language"] == "si"
