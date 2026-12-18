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
    question = "Does this phone support quick charging?"
    client = app.test_client()

    def inbound():
        if channel == "messenger":
            return messenger_event(client, monkeypatch, "same-event", {"text": question})
        payload = {"object": "whatsapp_business_account", "entry": [
            {"changes": [_wa_change([_wa_message("same-event", text={"body": question})])]},
        ]}
        return _signed_post(client, WEBHOOK, payload)

    assert inbound().status_code == 503
    assert inbound().status_code == 200
    assert inbound().status_code == 200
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
