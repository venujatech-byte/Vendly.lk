"""Exercise provider payloads through Flask with synthetic credentials and offline mocks."""

import hashlib
import hmac
import json
from datetime import datetime, timezone
from unittest.mock import Mock

import pytest

from app.services import whatsapp_service
from test_whatsapp_pilot import SETTINGS, WEBHOOK, pilot  # noqa: F401  (shared offline fixture)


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
    from test_whatsapp_pilot import messenger_event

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
