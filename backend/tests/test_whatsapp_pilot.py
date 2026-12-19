"""Verify the WhatsApp pilot without contacting Meta, Firebase, Cloudinary or AI."""

import hashlib
import hmac
from io import BytesIO
import json
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import httpx
import pytest

from app import create_app
from app.services import ai_service, public_chat_service, whatsapp_service
from firestore_memory import MemoryFirestore
from PIL import Image
from app.services.whatsapp_messages import comparison_grid, render_comparison_image


WEBHOOK = "/api/v1/webhooks/whatsapp"
PAYMENT = "/api/v1/public/whatsapp/payment"
SETTINGS = {
    "STORE_CODE": "pilot-store", "PHONE_NUMBER_ID": "12345678", "GRAPH_VERSION": "v27.0",
    "APP_SECRET": "synthetic-app-secret", "VERIFY_TOKEN": "synthetic-verification",
    "ACCESS_TOKEN": "synthetic-access-token",
}
MESSAGE = "wamid.test-message"


@pytest.fixture
def pilot(monkeypatch):
    store = MemoryFirestore()
    store.put("shortLinks/pilot-store", {"businessId": "pilot", "status": "active", "type": "store"})
    store.put("businesses/pilot", {"bankDetails": {"accountNumber": "00000001", "accountName": "Test seller"}})
    monkeypatch.setattr("app.initialize_firebase", Mock())
    monkeypatch.setattr("app.api.whatsapp.get_firestore_client", lambda: store.client)
    monkeypatch.setattr(public_chat_service, "get_rtdb_reference", lambda _: None)
    monkeypatch.setattr(public_chat_service, "notify_seller_attention", Mock())
    monkeypatch.setattr(public_chat_service.realtime_access_service, "sync_chat_access", Mock())
    monkeypatch.setattr(public_chat_service, "get_public_store", lambda *_: {
        "business": {"id": "pilot", "name": "Test seller"},
    })
    sent = Mock(return_value=httpx.Response(200, request=httpx.Request("POST", "https://example.test")))
    monkeypatch.setattr(whatsapp_service.httpx, "post", sent)
    application = create_app({
        "TESTING": True, "AI_PROVIDER": "none", "WHATSAPP_PILOT": SETTINGS, "FRONTEND_PUBLIC_URL": "https://shop.example.test",
    })
    return application, store, sent


def webhook(client, *, message_id=MESSAGE, phone_id=SETTINGS["PHONE_NUMBER_ID"], sender="94710000000",
            text="Hi", signature=None, timestamp=None, path=WEBHOOK, app_secret=SETTINGS["APP_SECRET"],
            interactive=None, image=None, audio=None):
    # Match the signed raw payload Meta posts to the webhook.
    message = {"from": sender, "id": message_id, "type": "text", "text": {"body": text},
               "timestamp": timestamp or str(int(datetime.now(timezone.utc).timestamp()))}
    if interactive:
        message.update(type="interactive", interactive=interactive)
    if image:
        message.update(type="image", image=image)
    if audio:
        message.update(type="audio", audio=audio)
    data = json.dumps({"object": "whatsapp_business_account", "entry": [{"changes": [
        {"field": "messages", "value": {"metadata": {"phone_number_id": phone_id}, "messages": [message]}},
    ]}]}).encode()
    signature = signature or "sha256=" + hmac.new(app_secret.encode(), data, hashlib.sha256).hexdigest()
    return client.post(path, data=data, content_type="application/json", headers={"X-Hub-Signature-256": signature})


def start_chat(client, sent, **route):
    assert webhook(client, message_id="select-english", text="English", **route).status_code == 200
    sent.reset_mock()


def test_comparison_image_is_a_small_png_with_seller_feature_rows():
    products = [
        {"id": "a", "name": "Basic Buds", "sellingPriceMinor": 200000,
         "description": "Bluetooth 5.0. Battery life up to 4 hours."},
        {"id": "b", "name": "Pro Buds", "sellingPriceMinor": 300000,
         "description": "Bluetooth 5.3. Battery life up to 8 hours."},
    ]
    data = render_comparison_image(
        products,
        "| Spec | Basic Buds | Pro Buds |\n| --- | --- | --- |\n| Bluetooth | 5.0 | 5.3 |",
        "en",
    )

    image = Image.open(BytesIO(data))
    assert image.format == "PNG"
    assert image.width >= 1000
    assert len(data) < 500_000

    tamil_table = "| அம்சம் | Basic Buds | Pro Buds |\n| --- | --- | --- |\n| இணைப்பு | 5.0 | 5.3 |"
    assert ["இணைப்பு", "5.0", "5.3"] in comparison_grid(products, tamil_table)
    assert ["Bluetooth connectivity", "Bluetooth 5.0", "Bluetooth 5.3"] in comparison_grid(products, "")
    rows = comparison_grid(
        products,
        "| Spec | Basic Buds | Pro Buds |\n| --- | --- | --- |\n"
        "| Bluetooth Version | 5.0 | 5.3 |\n| Stock | 16 | 8 |\n| Price | Free | Free |",
    )
    assert [row[0] for row in rows] == ["Price", "Warranty", "Bluetooth Version", "Battery life"]
    assert rows[0] == ["Price", "LKR 2,000.00", "LKR 3,000.00"]


def test_whatsapp_comparison_uploads_and_sends_the_image(pilot, monkeypatch):
    application, _store, sent = pilot
    client = application.test_client()

    def fake_post(url, **kwargs):
        request = httpx.Request("POST", url)
        if url.endswith("/media"):
            assert kwargs["data"] == {"messaging_product": "whatsapp", "type": "image/png"}
            return httpx.Response(200, json={"id": "comparison-media-1"}, request=request)
        return httpx.Response(200, request=request)

    sent.side_effect = fake_post
    start_chat(client, sent)
    products = [
        {"id": "a", "name": "Basic Buds", "sellingPriceMinor": 200000,
         "description": "Bluetooth 5.0 and four hours of battery life."},
        {"id": "b", "name": "Pro Buds", "sellingPriceMinor": 300000,
         "description": "Bluetooth 5.3 and eight hours of battery life."},
    ]
    monkeypatch.setattr(whatsapp_service, "answer_public_message", Mock(return_value={
        "message": "Here is the comparison.", "action": "show-category", "state": "browsing",
        "language": "en", "products": products, "comparison": True,
        "comparisonMarkdown": "| Spec | Basic Buds | Pro Buds |\n| --- | --- | --- |\n| Battery life | 4 hours | 8 hours |",
    }))

    assert webhook(client, message_id="compare-image", text="compare these").status_code == 200
    media_uploads = [call for call in sent.call_args_list if call.args[0].endswith("/media")]
    image_messages = [call.kwargs["json"] for call in sent.call_args_list
                      if call.kwargs.get("json", {}).get("type") == "image"]
    assert len(media_uploads) == 1
    assert image_messages == [{"messaging_product": "whatsapp", "to": "94710000000",
                               "type": "image", "image": {"id": "comparison-media-1"}}]



def test_callback_verification_and_pilot_scope(pilot, monkeypatch):
    application, store, sent = pilot
    client = application.test_client()
    params = {"hub.mode": "subscribe", "hub.verify_token": SETTINGS["VERIFY_TOKEN"], "hub.challenge": "12345"}
    assert client.get(WEBHOOK, query_string=params).data == b"12345"
    assert client.get(WEBHOOK, query_string={**params, "hub.verify_token": "wrong"}).status_code == 403
    assert webhook(client, signature="sha256=invalid").status_code == 403
    assert webhook(client, phone_id="87654321").status_code == 200
    assert webhook(client, timestamp="1000").status_code == 200
    sent.assert_not_called()
    assert len(store.documents) == 2
    monkeypatch.setitem(application.config, "WHATSAPP_PILOT", {})
    assert client.get(WEBHOOK, query_string=params).status_code == 404


def test_delivery_retry_can_reuse_reply_without_rerunning_order_turn(pilot, monkeypatch):
    application, store, sent = pilot
    client = application.test_client()
    answer = Mock(return_value={"message": "Your order is placed."})
    monkeypatch.setattr(whatsapp_service, "answer_public_message", answer)
    start_chat(client, sent)
    sent.side_effect = [httpx.ReadTimeout("offline"), sent.return_value]
    assert webhook(client).status_code == 503
    assert webhook(client).status_code == 200
    assert webhook(client).status_code == 200
    answer.assert_called_once()
    assert sent.call_count == 2
    assert sent.call_args.kwargs["json"]["text"]["body"] == "Your order is placed."
    assert len([path for path in store.documents if path.startswith("publicChatSessions/")]) == 1


def test_verified_sender_gets_their_own_chat_and_support_link(pilot, monkeypatch):
    application, _, sent = pilot
    client = application.test_client()
    external_ai = Mock(side_effect=AssertionError("WhatsApp must not send data to AI"))
    monkeypatch.setattr(ai_service, "provider_credentials", external_ai)

    def reply(_database, session_id, _token, _payload, *, channel_stock_queue):
        assert channel_stock_queue is True
        assert ai_service.request_ai_text("synthetic") is None
        return {"message": "Products available", "state": "browsing",
                "products": [{"id": "mug", "name": "Test Mug"}]}

    answer = Mock(side_effect=reply)
    monkeypatch.setattr(whatsapp_service, "answer_public_message", answer)
    start_chat(client, sent)
    assert webhook(client).status_code == 200
    assert sent.call_args.kwargs["json"]["interactive"]["action"]["sections"][0]["rows"][0]["title"] == "Test Mug"
    assert webhook(client, message_id="second").status_code == 200
    start_chat(client, sent, sender="94720000000")
    assert webhook(client, message_id="another", sender="94720000000").status_code == 200
    first, second, other = (call.args[1] for call in answer.call_args_list)
    assert first == second
    assert other != first
    assert webhook(client, message_id="help", text="help").status_code == 200
    assert sent.call_args.kwargs["json"]["text"]["body"].endswith("/s/pilot-store#contact")


def test_payment_link_is_scoped_and_receipt_stays_pending_for_the_seller(pilot, monkeypatch):
    application, store, sent = pilot
    client = application.test_client()
    order_path = "businesses/pilot/orders/order-1"
    order = {"orderNumber": "VD-TEST", "paymentMethod": "deposit", "totalAmountMinor": 500000,
             "paidAmountMinor": 0, "balanceAmountMinor": 500000, "fulfilmentStatus": "needs-confirmation"}
    store.put(order_path, order)

    def answer(_database, session_id, _token, _payload, *, channel_stock_queue):
        assert channel_stock_queue is True
        store.client.document(f"publicChatSessions/{session_id}").update({"state": "completed", "orderId": "order-1"})
        return {"message": "Order VD-TEST was placed.", "order": {
            "id": "order-1", "paymentRequest": {"message": "Private bank account 00000001"},
        }}

    monkeypatch.setattr(whatsapp_service, "answer_public_message", answer)
    start_chat(client, sent)
    assert webhook(client, text="confirm order").status_code == 200
    message = sent.call_args.kwargs["json"]["text"]["body"]
    assert "00000001" not in message
    token = message.split("/s/pilot-store/payment#", 1)[1]
    headers = {"X-Chat-Session-Token": token}
    assert client.get(PAYMENT).status_code == 404
    assert client.get(PAYMENT, headers={"X-Chat-Session-Token": token + "x"}).status_code == 404
    page = client.get(PAYMENT, headers=headers)
    assert page.status_code == 200
    assert page.headers["Cache-Control"] == "no-store"
    assert page.json["bankDetails"]["accountNumber"] == "00000001"
    assert set(page.json) == {"orderId", "orderNumber", "language", "paymentMethod", "balanceAmountMinor", "bankDetails"}
    session_path, = [name for name in store.documents if name.startswith("publicChatSessions/")]
    session = store.documents[session_path]
    upload = Mock(return_value={"id": "a" * 32, "format": "jpg"})
    monkeypatch.setattr(public_chat_service, "upload_chat_data_url", upload)
    payload = {"image": "synthetic", "amount": "2,500.00", "orderId": "attempted-other-order", "submissionId": "b" * 32}
    assert client.post(PAYMENT, headers=headers, json=payload).json == {"submitted": True}
    assert upload.call_args.kwargs["review_photo"] is False
    assert store.documents[order_path]["paidAmountMinor"] == 0
    report = store.documents[f"{session_path}/paymentReports/{'b' * 32}"]
    assert report["orderId"] == "order-1"
    assert report["reportedAmountMinor"] == 250000

    # The link can be renewed by its sender while that order is current.
    assert webhook(client, message_id="renewal", text="payment link").status_code == 200
    assert "/s/pilot-store/payment#" in sent.call_args.kwargs["json"]["text"]["body"]
    store.put(session_path, {**session, "orderId": "order-2"})
    assert client.get(PAYMENT, headers=headers).status_code == 404
    assert client.post(PAYMENT, headers=headers, json=payload).status_code == 404
    assert upload.call_count == 1


def test_owner_can_connect_own_store_with_encrypted_secrets(pilot, monkeypatch):
    from cryptography.fernet import Fernet
    from app.services import whatsapp_connection_service as connections

    application, store, sent = pilot
    application.config.update(
        BACKEND_PUBLIC_URL="https://api.example.test",
        WHATSAPP_CREDENTIAL_KEY=Fernet.generate_key().decode(),
    )
    for business_id in ("first", "second"):
        store.put(f"businesses/{business_id}", {"shortCode": business_id, "status": "active"})
        store.put(f"shortLinks/{business_id}", {"businessId": business_id, "type": "store", "status": "active"})
        store.put(f"businesses/{business_id}/members/{business_id}-owner", {"role": "owner", "status": "active"})
    store.put("businesses/first/members/first-admin", {"role": "admin", "status": "active"})
    monkeypatch.setattr("app.core.authorization.get_firestore_client", lambda: store.client)
    monkeypatch.setattr("app.core.auth.firebase_auth.verify_id_token", lambda token, **_: {"uid": token})

    meta = Mock(side_effect=lambda url, **_: httpx.Response(
        200, json={"id": url.rsplit("/", 1)[1]}, request=httpx.Request("GET", "https://example.test"),
    ))
    monkeypatch.setattr(connections.httpx, "get", meta)
    client = application.test_client()
    route = "/api/v1/businesses/first/whatsapp"
    other_route = "/api/v1/businesses/second/whatsapp"
    owner = {"Authorization": "Bearer first-owner"}
    other = {"Authorization": "Bearer second-owner"}
    payload = {"phoneNumberId": "51312456", "appSecret": "a" * 32,
               "verifyToken": "synthetic-verify-value", "accessToken": "synthetic-access-value"}

    assert client.get(route).status_code == 401
    assert client.get(route, headers=other).status_code == 403
    assert client.put(route, json=payload, headers={"Authorization": "Bearer first-admin"}).status_code == 403
    assert client.delete(route, headers=other).status_code == 403
    saved = client.put(route, headers=owner, json=payload)
    assert saved.json == {"configured": True, "phoneNumberId": payload["phoneNumberId"],
                          "callbackUrl": "https://api.example.test/api/v1/webhooks/whatsapp/first"}
    assert saved.headers["Cache-Control"] == "no-store"
    assert client.get(route, headers=owner).json == saved.json
    encrypted_record = store.documents["whatsappSellerConnections/first"]
    for secret in ("appSecret", "verifyToken", "accessToken"):
        assert payload[secret] not in json.dumps(store.documents)
        assert payload[secret] not in saved.get_data(as_text=True)

    assert client.put(other_route, headers=other, json=payload).status_code == 409
    assert client.put(other_route, headers=other, json={**payload, "phoneNumberId": "61312456"}).status_code == 409
    other_payload = {**payload, "phoneNumberId": "61312456", "appSecret": "b" * 32,
                     "verifyToken": "other-synthetic-verify", "accessToken": "other-synthetic-token"}
    assert client.put(other_route, headers=other, json=other_payload).status_code == 200

    callback = f"{WEBHOOK}/first"
    query = {"hub.mode": "subscribe", "hub.verify_token": payload["verifyToken"], "hub.challenge": "12345"}
    assert client.get(callback, query_string=query).data == b"12345"
    assert client.get(f"{WEBHOOK}/second", query_string=query).status_code == 403

    # Meta credentials alone cannot mint Vendly payment links or sign another store's events.
    with application.app_context():
        config = connections.seller_whatsapp_config(store.client, "first")
        assert config["SESSION_SECRET"] != config["APP_SECRET"]
        payment_token = whatsapp_service._payment_signer(
            {**config, "SESSION_SECRET": payload["appSecret"]},
        ).dumps(["synthetic-chat", "synthetic-order"])
    response = client.get(PAYMENT, headers={"X-Chat-Session-Token": f"first~{payment_token}"})
    assert response.json["error"]["code"] == "payment_link_invalid"
    assert webhook(client, path=f"{WEBHOOK}/second", app_secret=payload["appSecret"],
                   phone_id=other_payload["phoneNumberId"]).status_code == 403
    assert webhook(client, path=callback, app_secret=payload["appSecret"],
                   phone_id=other_payload["phoneNumberId"]).status_code == 200
    sent.assert_not_called()

    monkeypatch.setattr(public_chat_service, "get_public_store", lambda _, code: {
        "business": {"id": code, "name": f"Test shop {code}"},
    })
    answer = Mock(return_value={"message": "Store reply"})
    monkeypatch.setattr(whatsapp_service, "answer_public_message", answer)
    start_chat(client, sent, path=callback, app_secret=payload["appSecret"], phone_id=payload["phoneNumberId"])
    start_chat(client, sent, path=f"{WEBHOOK}/second", app_secret=other_payload["appSecret"],
               phone_id=other_payload["phoneNumberId"])
    assert webhook(client, path=callback, app_secret=payload["appSecret"],
                   phone_id=payload["phoneNumberId"]).status_code == 200
    assert webhook(client, path=f"{WEBHOOK}/second", app_secret=other_payload["appSecret"],
                   phone_id=other_payload["phoneNumberId"]).status_code == 200
    assert [call.kwargs["headers"]["Authorization"] for call in sent.call_args_list] == [
        f"Bearer {payload['accessToken']}", f"Bearer {other_payload['accessToken']}",
    ]
    assert {doc["businessId"] for path, doc in store.documents.items() if path.startswith("publicChatSessions/")} == {
        "first", "second",
    }

    # Copying ciphertext across seller documents fails the encrypted business binding.
    second_record = store.documents["whatsappSellerConnections/second"]
    store.put("whatsappSellerConnections/second", encrypted_record)
    assert client.get(f"{WEBHOOK}/second", query_string=query).status_code == 503
    store.put("whatsappSellerConnections/second", second_record)
    assert client.delete(route, headers=owner).json == {"configured": False}
    assert client.get(callback, query_string=query).status_code == 404
    assert client.put(other_route, headers=other, json=payload).status_code == 200


def test_messenger_connects_page_and_reuses_chat_inbox_and_private_payment(pilot, monkeypatch):
    from cryptography.fernet import Fernet

    from app.services import message_service, whatsapp_connection_service as connections

    application, store, sent = pilot
    application.config.update(BACKEND_PUBLIC_URL="https://api.example.test", AI_PROVIDER="none",
                              WHATSAPP_CREDENTIAL_KEY=Fernet.generate_key().decode())
    store.put("businesses/pilot", {"shortCode": "pilot-store", "status": "active",
                                  "bankDetails": {"accountNumber": "00000001"}})
    store.put("businesses/pilot/members/owner", {"role": "owner", "status": "active"})
    store.put("businesses/pilot/members/admin", {"role": "admin", "status": "active"})
    monkeypatch.setattr("app.core.authorization.get_firestore_client", lambda: store.client)
    monkeypatch.setattr("app.core.auth.firebase_auth.verify_id_token", lambda token, **_: {"uid": token})
    monkeypatch.setattr(message_service, "get_rtdb_reference", lambda _: None)
    credentials = {"pageId": "88664422", "appSecret": "b" * 32,
                   "verifyToken": "messenger-verify-value", "accessToken": "messenger-access-value"}
    meta = Mock(return_value=httpx.Response(200, json={"id": credentials["pageId"]},
                                           request=httpx.Request("GET", "https://example.test")))
    monkeypatch.setattr(connections.httpx, "get", meta)
    client = application.test_client()
    route = "/api/v1/businesses/pilot/messenger"
    owner = {"Authorization": "Bearer owner"}
    assert client.get(route, headers={"Authorization": "Bearer admin"}).status_code == 403
    saved = client.put(route, headers=owner, json=credentials)
    callback = "/api/v1/webhooks/messenger/pilot"
    assert saved.json == {"configured": True, "pageId": credentials["pageId"],
                          "callbackUrl": f"https://api.example.test{callback}"}
    assert meta.call_args.args[0].endswith("/me")
    assert credentials["accessToken"] not in json.dumps(store.documents)
    query = {"hub.mode": "subscribe", "hub.verify_token": credentials["verifyToken"], "hub.challenge": "12345"}
    assert client.get(callback, query_string=query).data == b"12345"

    def message(mid, text, *, choice=None, page=credentials["pageId"], recipient=None, echo=False, sign=True,
                sender="987654321", postback=None):
        event = {"sender": {"id": sender}, "recipient": {"id": recipient or page},
                 "timestamp": int(datetime.now(timezone.utc).timestamp() * 1000),
                 "message": {"mid": mid, "text": text, "is_echo": echo}}
        if choice:
            event["message"]["quick_reply"] = {"payload": choice}
        if postback:
            del event["message"]
            event["postback"] = {"mid": mid, "payload": postback}
        body = json.dumps({"object": "page", "entry": [{"id": page, "messaging": [event]}]}).encode()
        signature = hmac.new(credentials["appSecret"].encode(), body, hashlib.sha256).hexdigest() if sign else "invalid"
        return client.post(callback, data=body, content_type="application/json",
                           headers={"X-Hub-Signature-256": f"sha256={signature}"})

    assert message("invalid", "Hi", sign=False).status_code == 403
    assert message("wrong-page", "Hi", page="55555555").status_code == 200
    assert message("wrong-recipient", "Hi", recipient="55555555").status_code == 200
    assert message("echo", "Hi", echo=True).status_code == 200
    sent.assert_not_called()
    assert message("hello", "", postback="GET_STARTED").status_code == 200
    outgoing = sent.call_args.kwargs["json"]
    assert outgoing["recipient"] == {"id": "987654321"}
    assert outgoing["messaging_type"] == "RESPONSE"
    english = outgoing["message"]["quick_replies"][0]["payload"]
    assert message("language", "Ignored client title", choice=english).status_code == 200
    assert "reply in English" in sent.call_args.kwargs["json"]["message"]["text"]

    monkeypatch.setattr(public_chat_service, "session_catalog", lambda *_: {
        "business": {"name": "Test shop", "storefrontPolicyAnswers": {"warrantyClaim": "Send us your order number."}},
        "products": [{"id": "mug", "name": "Mug", "sellingPriceMinor": 125000, "description": "Ceramic mug", "variants": []}],
    })
    assert message("catalogue", "Show products").status_code == 200
    catalogue_reply = sent.call_args.kwargs["json"]["message"]
    assert "1. Mug · LKR 1,250.00" in catalogue_reply["text"]
    mug = catalogue_reply["quick_replies"][0]["payload"]
    monkeypatch.setattr(public_chat_service, "list_public_product_reviews", lambda *_: [])
    assert message("select-mug", "Ignored client title", choice=mug).status_code == 200
    assert "Mug" in sent.call_args.kwargs["json"]["message"]["text"]
    assert message("faq", "Warranty claim karanne kohomada?").status_code == 200
    assert sent.call_args.kwargs["json"]["message"]["text"] == "Send us your order number."
    calls = sent.call_count
    assert message("faq", "Warranty claim karanne kohomada?").status_code == 200
    assert sent.call_count == calls

    session_path, = (path for path in store.documents if path.startswith("publicChatSessions/") and path.count("/") == 1)
    session_id = session_path.rsplit("/", 1)[1]
    session = store.documents[session_path]
    assert session["channel"] == "messenger" and "whatsappNumber" not in session
    store.put(session_path, {**session, "aiPaused": True})
    assert message("paused", "Can you help?").status_code == 200
    assert sent.call_count == calls
    with application.app_context():
        message_service.send_seller_message(store.client, "pilot", session_id, "owner", {"message": "Happy to help."})
    assert sent.call_args.kwargs["json"]["message"]["text"] == "Happy to help."

    store.put(session_path, {**session, "state": "completed", "orderId": "order-1"})
    store.put("businesses/pilot/orders/order-1", {"orderNumber": "VD-000001", "paymentMethod": "paid",
                                                 "fulfilmentStatus": "confirmed", "totalAmountMinor": 2500,
                                                 "balanceAmountMinor": 2500})
    assert message("payment", "payment link").status_code == 200
    token = sent.call_args.kwargs["json"]["message"]["text"].split("#", 1)[1]
    assert token.startswith("messenger:pilot~")
    result = client.get(PAYMENT, headers={"X-Chat-Session-Token": token})
    assert result.status_code == 200
    assert result.json["bankDetails"]["accountNumber"] == "00000001"
    assert message("first-question", "Warranty claim karanne kohomada?", sender="123456789").status_code == 200
    assert sent.call_args.kwargs["json"]["message"]["text"] == "Send us your order number."

    application.config.update(AI_PROVIDER="groq", AI_API_KEY="synthetic")
    monkeypatch.setattr(public_chat_service, "sync_ai_failure_notification", Mock())

    def model(prompt, **kwargs):
        if "microwave" in prompt:
            if "CUSTOMER MESSAGE:" in prompt:
                return '{"intent":"product_question","language":"si"}'
            return '{"answer":"","evidence":[],"missing":true}'
        if "CUSTOMER MESSAGE:" in prompt:
            return '{"intent":"general_question","language":"en"}'
        if "PRODUCT FACTS:" not in prompt:
            return "Mugs are usually made from porcelain."
        assert "Ceramic mug" in prompt and "WhatsApp" not in prompt
        return json.dumps({"answer": "Our mug is ceramic.", "evidence": ["Ceramic mug"], "missing": False})

    monkeypatch.setattr(ai_service, "request_ai_text", model)
    assert message("material", "What material is the Mug made of?", sender="123456780").status_code == 200
    assert sent.call_args.kwargs["json"]["message"]["text"] == "Our mug is ceramic."

    question = "Meke microwave use karanna puluwanda?"
    notify = Mock(return_value=True)
    monkeypatch.setattr(whatsapp_service, "notify_seller_attention", notify)
    assert message("microwave", question, sender="123456780").status_code == 200
    assert "Me prashne seller ta yawannada?" in sent.call_args.kwargs["json"]["message"]["text"]
    notify.assert_not_called()
    assert message("confirm", "ask the seller", sender="123456780").status_code == 200
    assert notify.call_args.args[3] == question
    assert "seller ge inbox ekata damma" in sent.call_args.kwargs["json"]["message"]["text"]


def test_messenger_keeps_answer_text_if_meta_rejects_quick_replies(monkeypatch):
    from app.services import messenger_service

    request = httpx.Request("POST", "https://example.test")
    send = Mock(side_effect=[
        httpx.Response(400, json={"error": {"code": 100}}, request=request),
        httpx.Response(200, request=request),
    ])
    monkeypatch.setattr(messenger_service, "_post_message", send)
    reply = {"messengerMessages": [{"text": "This fits the Pro model.", "quick_replies": [{"title": "Order"}]}]}
    messenger_service.send_messenger_reply(SETTINGS, "987654321", reply, Mock())
    assert send.call_args.args[-1] == {"text": "This fits the Pro model."}


def test_store_product_list_photo_card_and_taps_use_vendly_actions(pilot, monkeypatch):
    application, _, sent = pilot
    client = application.test_client()
    product = {
        "id": "mug", "shortCode": "mug-code", "name": "Test Mug", "sellingPriceMinor": 125000,
        "description": "Ceramic mug", "media": [{"type": "image", "url": "https://images.example.test/mug.jpg"}],
        "variants": [{"id": "mug-variant", "sellingPriceMinor": 125000}],
    }
    answer = Mock(side_effect=[
        {"message": "Long greeting", "state": "browsing", "products": [product]},
        {"message": "Here are the details for Test Mug.", "state": "browsing",
         "action": "show-product", "product": product},
        {"message": "How many?", "state": "awaiting-item-quantity", "product": product},
        {"message": "Review your order", "state": "awaiting-confirmation", "action": "confirm-order"},
        {"message": "Your order was placed.", "state": "completed"},
    ])
    monkeypatch.setattr(whatsapp_service, "answer_public_message", answer)

    def message():
        return next(call.kwargs["json"]["interactive"] for call in reversed(sent.call_args_list)
                    if "interactive" in call.kwargs["json"])

    def tap(event_id, kind, choice_id, **kwargs):
        return webhook(client, message_id=event_id, interactive={
            "type": kind, kind: {"id": choice_id, "title": "Injected display title"},
        }, **kwargs)

    start_chat(client, sent)
    assert webhook(client).status_code == 200
    row = message()["action"]["sections"][0]["rows"][0]
    assert row["title"] == "Test Mug"
    assert row["description"] == "LKR 1,250.00"
    assert tap("other-sender", "list_reply", row["id"], sender="94720000000").status_code == 200
    assert "expired" in sent.call_args.kwargs["json"]["text"]["body"]
    assert tap("product", "list_reply", row["id"]).status_code == 200
    assert answer.call_args.args[3] == {"message": "show selected product"}
    assert answer.call_args.kwargs["whatsapp_product_id"] == "mug"
    assert message()["header"]["image"]["link"] == "https://images.example.test/mug.jpg"
    assert sent.call_args.kwargs["json"]["text"]["body"] == "Ceramic mug"
    order = message()["action"]["buttons"][0]["reply"]
    assert order["title"] == "Order this"
    assert tap("stale-list", "list_reply", row["id"]).status_code == 200
    assert answer.call_count == 2
    assert tap("order", "button_reply", order["id"]).status_code == 200
    assert answer.call_args.args[3] == {"message": "I want to order"}
    quantity = message()["action"]["sections"][0]["rows"][1]
    assert tap("quantity", "list_reply", quantity["id"]).status_code == 200
    assert answer.call_args.args[3] == {"message": "2"}
    confirm = message()["action"]["buttons"][0]["reply"]
    assert tap("confirm", "button_reply", confirm["id"]).status_code == 200
    assert answer.call_args.args[3] == {"message": "confirm order"}
    assert tap("duplicate-confirm", "button_reply", confirm["id"]).status_code == 200
    assert answer.call_count == 5


def test_rejected_photo_card_falls_back_without_repeating_the_bot_turn(pilot, monkeypatch):
    application, _, sent = pilot
    client = application.test_client()
    answer = Mock(return_value={
        "action": "show-product", "state": "browsing", "message": "The mug has a lid.",
        "product": {"id": "mug", "name": "Test Mug", "description": "Ceramic mug",
                    "media": [{"url": "https://images.example.test/mug.jpg"}]},
    })
    monkeypatch.setattr(whatsapp_service, "answer_public_message", answer)
    start_chat(client, sent)
    sent.side_effect = [httpx.Response(400, json={"error": {"code": 131009}}), sent.return_value, sent.return_value]

    assert webhook(client, text="Does it have a lid?").status_code == 200
    answer.assert_called_once()
    assert sent.call_args_list[0].kwargs["json"]["type"] == "interactive"
    assert sent.call_args.kwargs["json"]["text"]["body"] == "Ceramic mug"


def test_product_card_sends_full_details_gallery_and_reviews_with_tappable_actions(pilot, monkeypatch):
    application, _, sent = pilot
    client = application.test_client()
    cover = "https://images.example.test/cover.jpg"
    second = "https://images.example.test/angle.jpg"
    variant_photo = "https://images.example.test/variant.jpg"
    product = {
        "id": "mug", "name": "Test Mug", "sellingPriceMinor": 125000, "warrantyPeriodMonths": 1,
        "description": "✨ Marketing title. Product Overview: Ceramic mug. Second sentence. Key Highlights: Extra copy.",
        "media": [{"url": cover}, {"url": "http://insecure.example.test/file.jpg"}, {"url": second}, {"url": cover}],
        "variants": [{"id": "variant", "imageUrl": variant_photo}],
    }
    detail = {"action": "show-product", "state": "browsing", "message": "Here are the details for Test Mug.",
              "product": product}
    review = {"action": "show-reviews", "state": "browsing", "message": "Verified reviews for Test Mug.",
              "product": product, "reviewSummary": {"averageRating": 5, "reviewCount": 1},
              "reviews": [{"rating": 5, "reviewText": "Good size", "customerName": "Private test reviewer"}]}
    detail.update(reviews=review["reviews"], reviewSummary=review["reviewSummary"])
    answer = Mock(side_effect=[detail, detail, detail, detail, review])
    monkeypatch.setattr(whatsapp_service, "answer_public_message", answer)

    def card():
        return next(call.kwargs["json"]["interactive"] for call in reversed(sent.call_args_list)
                    if "interactive" in call.kwargs["json"])

    def button(title):
        return next(item["reply"]["id"] for item in card()["action"]["buttons"] if item["reply"]["title"] == title)

    def tap(event, kind, identifier):
        assert webhook(client, message_id=event, interactive={
            "type": kind, kind: {"id": identifier},
        }).status_code == 200

    start_chat(client, sent)
    assert webhook(client, text="Test Mug").status_code == 200
    assert card()["header"]["image"]["link"] == cover
    assert card()["body"]["text"] == "*Test Mug*\n*LKR 1,250.00*\nIn stock · Warranty: 1 month"
    overview = [call.kwargs["json"] for call in sent.call_args_list]
    assert overview[1]["text"]["body"] == product["description"]
    assert [item["image"]["link"] for item in overview[2:4]] == [second, variant_photo]
    assert "Good size" in overview[-1]["text"]["body"]
    assert "Private test reviewer" not in overview[-1]["text"]["body"]
    gallery = button("More photos")
    options = button("More options")
    before_gallery = sent.call_count
    tap("gallery", "button_reply", gallery)
    assert [call.kwargs["json"]["image"]["link"] for call in sent.call_args_list[before_gallery:]] == [
        cover, second, variant_photo,
    ]

    # A redelivery resumes at the failed photo without re-running the bot or repeating the cover.
    sent.side_effect = [sent.return_value, httpx.ReadTimeout("synthetic timeout"), sent.return_value, sent.return_value]
    gallery_action = {"type": "button_reply", "button_reply": {"id": gallery}}
    assert webhook(client, message_id="retry-gallery", interactive=gallery_action).status_code == 503
    tap("retry-gallery", "button_reply", gallery)
    assert [call.kwargs["json"]["image"]["link"] for call in sent.call_args_list[-4:]] == [
        cover, second, second, variant_photo,
    ]
    assert answer.call_count == 3
    sent.side_effect = None

    tap("options", "button_reply", options)
    rows = {row["title"]: row["id"] for row in card()["action"]["sections"][0]["rows"]}
    assert {"Show similar", "Compare similar", "Reviews", "Delivery fee?"} <= rows.keys()
    tap("reviews", "list_reply", rows["Reviews"])
    assert answer.call_args.args[3] == {"message": "show product reviews"}
    assert answer.call_args.kwargs["whatsapp_product_id"] == "mug"
    assert "Good size" in sent.call_args.kwargs["json"]["text"]["body"]
    assert "Private test reviewer" not in sent.call_args.kwargs["json"]["text"]["body"]


def test_seller_ai_switch_silences_whatsapp_but_keeps_number_and_messages(pilot, monkeypatch):
    from app.services import message_service

    application, store, sent = pilot
    client = application.test_client()
    answer = Mock(return_value={"message": "A normal bot response."})
    monkeypatch.setattr(whatsapp_service, "answer_public_message", answer)
    notify = Mock()
    monkeypatch.setattr(whatsapp_service, "notify_seller_attention", notify)
    monkeypatch.setattr(message_service, "get_rtdb_reference", lambda _: None)
    monkeypatch.setattr("app.api.messages.get_firestore_client", lambda: store.client)
    monkeypatch.setattr("app.core.authorization.get_firestore_client", lambda: store.client)
    monkeypatch.setattr("app.core.auth.firebase_auth.verify_id_token", lambda token, **_: {"uid": token})
    store.put("businesses/pilot/members/owner", {"role": "owner", "status": "active"})
    owner = {"Authorization": "Bearer owner"}

    start_chat(client, sent)
    assert webhook(client).status_code == 200
    session_path, = [path for path in store.documents if path.startswith("publicChatSessions/")]
    assert store.documents[session_path]["whatsappNumber"] == "94710000000"
    session_id = session_path.rsplit("/", 1)[-1]
    chat_url = f"/api/v1/businesses/pilot/chat-sessions/{session_id}"

    # An old chat recovers the sender from the next signed message without using the shipping phone.
    session = {**store.documents[session_path], "customerDraft": {"phoneNumber": "94720000000"}}
    del session["whatsappNumber"]
    store.put(session_path, session)
    assert client.patch(f"{chat_url}/ai", json={"paused": True}, headers=owner).json["aiPaused"]
    assert webhook(client, message_id="while-paused", text="help").status_code == 200
    assert webhook(client, message_id="while-paused", text="help").status_code == 200
    answer.assert_called_once()
    sent.assert_called_once()
    notify.assert_called_once()

    # The in-memory transport leaves Firestore's server timestamp transform unset.
    message_path, = [path for path in store.documents if path.startswith(f"{session_path}/messages/")]
    assert store.documents[message_path]["message"] == "help"
    store.put(message_path, {**store.documents[message_path], "createdAt": datetime.now(timezone.utc)})
    history = client.get(f"{chat_url}/messages", headers=owner)
    assert history.status_code == 200
    assert history.json["session"]["channel"] == "whatsapp"
    assert history.json["session"]["customer"]["whatsappNumber"] == "94710000000"
    assert history.json["session"]["customer"]["phoneNumber"] == "94720000000"
    assert [message["message"] for message in history.json["messages"]] == ["help"]
    assert client.get(f"{chat_url}/messages", headers={"Authorization": "Bearer outsider"}).status_code == 403

    assert not client.patch(f"{chat_url}/ai", json={"paused": False}, headers=owner).json["aiPaused"]
    assert webhook(client, message_id="resumed").status_code == 200
    assert answer.call_count == sent.call_count == 2

    # An automatic reply queued before the pause must not be delivered on retry.
    sent.side_effect = httpx.ReadTimeout("synthetic timeout")
    assert webhook(client, message_id="pending-reply").status_code == 503
    assert client.patch(f"{chat_url}/ai", json={"paused": True}, headers=owner).json["aiPaused"]
    assert webhook(client, message_id="pending-reply").status_code == 200
    assert answer.call_count == sent.call_count == 3


def test_whatsapp_language_preference_does_not_discard_shopper_question(pilot, monkeypatch):
    app, store, sent = pilot
    client = app.test_client()
    answer = Mock(return_value={"message": "Synthetic answer", "action": "conversation", "language": "ta"})
    monkeypatch.setattr(whatsapp_service, "answer_public_message", answer)

    assert webhook(client, message_id="full-preference", text="Could you reply in Tamil please?").status_code == 200
    assert "தமிழில்" in sent.call_args.kwargs["json"]["text"]["body"]
    answer.assert_not_called()
    session_path, = [p for p in store.documents if p.startswith("publicChatSessions/")]
    assert store.documents[session_path]["language"] == "ta"

    question = "Do you have Tamil books? Reply in English."
    assert webhook(client, message_id="product-with-preference", text=question).status_code == 200
    assert answer.call_args.args[3]["message"] == question
    assert sent.call_args.kwargs["json"]["text"]["body"] == "Synthetic answer"


def test_whatsapp_language_choice_and_romanized_followup_use_storefront_answer(pilot, monkeypatch):
    application, store, sent = pilot
    client = application.test_client()
    application.config.update(WHATSAPP_SHOPPING_AI_ENABLED=True, AI_PROVIDER="groq", AI_API_KEY="synthetic")
    mug = {
        "id": "mug", "name": "Test Mug", "categoryName": "Mugs", "sellingPriceMinor": 125000,
        "description": "Capacity: 300 mL.", "variants": [],
    }
    monkeypatch.setattr(public_chat_service, "session_catalog", lambda *_: {
        "products": [mug], "business": {"name": "Test seller"},
    })
    monkeypatch.setattr(public_chat_service, "list_public_product_reviews", lambda *_: [])
    monkeypatch.setattr(public_chat_service, "sync_ai_failure_notification", Mock())

    def model(prompt, *_args, **kwargs):
        if "CUSTOMER MESSAGE:\nWhat is ANC?" in prompt:
            return '{"intent":"general_question","language":"en"}'
        if "CUSTOMER QUESTION:\nWhat is ANC?" in prompt:
            assert "Capacity: 300 mL." not in prompt
            return "ANC stands for active noise cancellation."
        if "CUSTOMER QUESTION:" in prompt:
            assert "Capacity: 300 mL." in prompt
            assert '"selected": "Test Mug"' in prompt
            return json.dumps({"answer": "Meke 300 mL allanawa.", "evidence": ["Capacity: 300 mL."], "missing": False})
        if "CUSTOMER MESSAGE:" in prompt and "meke" in prompt:
            assert kwargs["history"] is not None
            assert any("Test Mug" in turn["text"] for turn in kwargs["history"])
            return '{"intent":"product_question","language":"si","productQuery":""}'
        return ""

    generate = Mock(side_effect=model)
    monkeypatch.setattr(ai_service, "generate_openai_compatible_answer", generate)

    assert webhook(client).status_code == 200
    buttons = sent.call_args.kwargs["json"]["interactive"]["action"]["buttons"]
    assert [item["reply"]["title"] for item in buttons] == ["English", "සිංහල", "தமிழ்"]
    generate.assert_not_called()
    assert webhook(client, message_id="language", interactive={
        "type": "button_reply", "button_reply": {"id": buttons[2]["reply"]["id"]},
    }).status_code == 200
    assert "தமிழில்" in sent.call_args.kwargs["json"]["text"]["body"]
    assert webhook(client, message_id="mug", text="Test Mug").status_code == 200
    assert webhook(client, message_id="question", text="meke capacity eka kohomada").status_code == 200
    result = sent.call_args.kwargs["json"]["interactive"]
    assert result["body"]["text"] == "Meke 300 mL allanawa."
    assert {"සමාලෝචන", "බෙදාහැරීමේ ගාස්තු"} <= {
        item["title"] for item in result["action"]["sections"][0]["rows"]
    }
    session_path, = (path for path in store.documents if path.startswith("publicChatSessions/")
                     and "/messages/" not in path)
    assert store.documents[session_path]["language"] == "si"
    assert webhook(client, message_id="phone", text="my phone number is 077 123 4567").status_code == 200
    assert all("077 123 4567" not in call.args[0] for call in generate.call_args_list)
    assert webhook(client, message_id="general-question", text="What is ANC?").status_code == 200
    assert sent.call_args.kwargs["json"]["text"]["body"] == "ANC stands for active noise cancellation."
    assert store.documents[session_path]["language"] == "en"
    assert all(
        "077 123 4567" not in turn.get("text", "")
        for call in generate.call_args_list
        for turn in (call.kwargs.get("history") or [])
    )


def test_seller_reply_uses_verified_whatsapp_recipient_while_bot_is_paused(pilot, monkeypatch):
    application, store, sent = pilot
    client = application.test_client()
    monkeypatch.setattr(whatsapp_service, "answer_public_message", Mock(return_value={"message": "Welcome"}))
    monkeypatch.setattr("app.services.message_service.get_rtdb_reference", lambda _: None)
    monkeypatch.setattr("app.api.messages.get_firestore_client", lambda: store.client)
    monkeypatch.setattr("app.core.authorization.get_firestore_client", lambda: store.client)
    monkeypatch.setattr("app.core.auth.firebase_auth.verify_id_token", lambda token, **_: {"uid": token})
    store.put("businesses/pilot/members/owner", {"role": "owner", "status": "active"})
    start_chat(client, sent)
    session_path, = (path for path in store.documents if path.startswith("publicChatSessions/"))
    session = {**store.documents[session_path], "aiPaused": True, "customerDraft": {"phoneNumber": "94720000000"}}
    store.put(session_path, session)
    route = f"/api/v1/businesses/pilot/chat-sessions/{session_path.split('/')[-1]}/messages"
    payload = {"message": "How can I help?", "to": "94720000000"}
    assert client.post(route, json=payload, headers={"Authorization": "Bearer outsider"}).status_code == 403
    sent.assert_not_called()

    owner = {"Authorization": "Bearer owner"}
    response = client.post(route, json=payload, headers=owner)
    assert response.status_code == 201
    assert response.json["message"]["message"] == payload["message"]
    assert sent.call_args.args[0].endswith(f"/{SETTINGS['PHONE_NUMBER_ID']}/messages")
    assert sent.call_args.kwargs["json"] == {
        "messaging_product": "whatsapp", "to": "94710000000",
        "type": "text", "text": {"body": payload["message"], "preview_url": False},
    }
    assert store.documents[session_path]["aiPaused"] is True
    assert sum(path.startswith(f"{session_path}/messages/") for path in store.documents) == 1

    sent.reset_mock()
    store.put(session_path, {**session, "whatsappLastInboundAt": datetime.now(timezone.utc) - timedelta(hours=25)})
    expired = client.post(route, json=payload, headers=owner)
    assert expired.json["error"]["code"] == "whatsapp_window_closed"
    sent.assert_not_called()


def test_signed_whatsapp_review_photo_uses_storefront_attachment_flow(pilot, monkeypatch):
    application, store, sent = pilot
    client = application.test_client()
    start_chat(client, sent)
    ready = Mock(return_value={"message": "Added to your review."})
    monkeypatch.setattr(whatsapp_service, "attach_public_chat_image", ready)
    download = Mock(return_value="data:image/png;base64,dGVzdA==")
    monkeypatch.setattr(whatsapp_service, "_download_image", download)
    assert webhook(client, image={"id": "123", "caption": "Customer photo"}).status_code == 200
    download.assert_called_once()
    assert ready.call_args.args[-1] == {"image": download.return_value, "caption": "Customer photo"}
    assert sent.call_args.kwargs["json"]["text"]["body"] == "Added to your review."


def test_built_in_rules_continue_budget_and_checkout_when_ai_fails(pilot, monkeypatch):
    application, store, sent = pilot
    application.config.update(WHATSAPP_SHOPPING_AI_ENABLED=True, AI_PROVIDER="groq", AI_API_KEY="synthetic")
    monkeypatch.setattr(
        ai_service, "generate_openai_compatible_answer",
        Mock(side_effect=httpx.ConnectError("synthetic outage")),
    )
    monkeypatch.setattr(public_chat_service, "sync_ai_failure_notification", Mock())
    products = [
        {"id": item, "name": name, "categoryName": "Earbuds", "sellingPriceMinor": price,
         "description": "Battery capacity: 300 mAh.", "variants": [
             {"id": item + "-variant", "availableStock": 5, "sellingPriceMinor": price, "size": ""},
         ]}
        for item, name, price in [("a", "Basic Buds", 200000), ("b", "Plus Buds", 300000), ("c", "Pro Buds", 500000)]
    ]
    monkeypatch.setattr(public_chat_service, "session_catalog", lambda *_: {
        "products": products, "business": {"name": "Test seller"},
    })
    monkeypatch.setattr(public_chat_service, "list_public_product_reviews", lambda *_: [])
    client = application.test_client()
    start_chat(client, sent)

    assert webhook(client, text="I need cheap earbuds").status_code == 200
    assert sent.call_args.kwargs["json"]["text"]["body"] == "What’s your budget in LKR?"
    assert webhook(client, message_id="budget", text="3500").status_code == 200
    listing = sent.call_args.kwargs["json"]["interactive"]
    assert [row["title"] for row in listing["action"]["sections"][0]["rows"]] == ["Basic Buds", "Plus Buds"]
    assert webhook(client, message_id="choice", text="the cheaper one").status_code == 200
    session_path, = (path for path in store.documents if path.startswith("publicChatSessions/")
                     and "/messages/" not in path)
    session = store.documents[session_path]
    assert session["selectedProductId"] == "a"
    assert session["whatsappPreferences"]["budget"] == 3500

    assert webhook(client, message_id="followup", text="meke battery life eka kohomada").status_code == 200
    answer = sent.call_args.kwargs["json"]["interactive"]["body"]["text"]
    assert "Battery capacity: 300 mAh." in answer
    assert "Me prashne seller ta yawannada?" in answer

    store.put(session_path, {**store.documents[session_path],
                            "state": "collecting-address", "cart": [{"variantId": "a-variant", "quantity": 1}],
                            "customerDraft": {"name": "Test buyer"}})
    assert webhook(client, message_id="edit-cart", text="make it two").status_code == 200
    session = store.documents[session_path]
    assert session["cart"] == [{"variantId": "a-variant", "quantity": 2}]
    assert session["state"] == "collecting-address"
    assert session["customerDraft"] == {"name": "Test buyer"}
    assert "ලිපිනය" in sent.call_args.kwargs["json"]["text"]["body"]

    assert webhook(client, message_id="remove-cart", text="cancel this item").status_code == 200
    assert not store.documents[session_path]["cart"]
    assert store.documents[session_path]["state"] == "browsing"

    quote = Mock(return_value={"district": "Gampaha", "deliveryFeeMinor": 45000, "isEstimate": True})
    monkeypatch.setattr(public_chat_service, "delivery_quote", quote)
    assert webhook(client, message_id="delivery", text="delivery eka kiyada").status_code == 200
    assert sent.call_args.kwargs["json"]["text"]["body"] == "Mona district ekatada delivery one?"
    quote.assert_not_called()
    assert webhook(client, message_id="district", text="Gampaha").status_code == 200
    quote.assert_called_once()
    assert sent.call_args.kwargs["json"]["text"]["body"] == "Gampaha walata delivery eka 1 kg ekata LKR 450.00 idan."


def test_unknown_question_is_forwarded_once_after_customer_agrees(pilot, monkeypatch):
    application, _, sent = pilot
    monkeypatch.setattr(public_chat_service, "session_catalog", lambda *_: {
        "products": [], "business": {"name": "Test seller"},
    })
    monkeypatch.setattr(public_chat_service, "sync_ai_failure_notification", Mock())
    auto_notify = Mock()
    seller_notify = Mock(return_value=True)
    monkeypatch.setattr(public_chat_service, "notify_seller_attention", auto_notify)
    monkeypatch.setattr(whatsapp_service, "notify_seller_attention", seller_notify)
    client = application.test_client()
    start_chat(client, sent)

    question = "Can you engrave a logo on my order?"
    assert webhook(client, text=question).status_code == 200
    reply = sent.call_args.kwargs["json"]["interactive"]
    assert reply["body"]["text"].endswith("Send this question to the seller?")
    assert reply["action"]["buttons"][0]["reply"]["title"] == "Ask seller"
    auto_notify.assert_not_called()
    seller_notify.assert_not_called()
    button = reply["action"]["buttons"][0]["reply"]["id"]
    action = {"type": "button_reply", "button_reply": {"id": button}}
    for _ in range(2):
        assert webhook(client, message_id="consent", interactive=action).status_code == 200
    seller_notify.assert_called_once()
    assert seller_notify.call_args.args[3] == question
    assert "added your request to the seller’s inbox" in sent.call_args.kwargs["json"]["text"]["body"]


@pytest.mark.parametrize("ai_enabled", [True, False])
def test_whatsapp_reads_seller_specs_for_anc_enc_and_battery(pilot, monkeypatch, ai_enabled):
    application, _, sent = pilot
    application.config.update(WHATSAPP_SHOPPING_AI_ENABLED=ai_enabled, AI_PROVIDER="groq", AI_API_KEY="synthetic")
    earbuds = [
        {"id": "lite", "name": "Buds Lite", "categoryName": "Earbuds", "sellingPriceMinor": 300000,
         "description": "No ANC, ENC for clear calls.\nANC is not supported.\n"
                        "Battery Capacity (Earbuds): ≈40 mAh per earbud.",
         "aiDescription": "Playback: up to 5 hours on a charge.", "variants": []},
        {"id": "pro", "name": "Buds Pro", "categoryName": "Earbuds", "sellingPriceMinor": 600000,
         "description": "Compact earbuds with a charging case. " * 16 + "\nActive noise cancellation (ANC) included. Water resistant.",
         "variants": []},
    ]
    monkeypatch.setattr(public_chat_service, "session_catalog", lambda *_: {
        "products": [
            *earbuds,
            {"id": "bank", "name": "Travel Power Bank", "categoryName": "PowerBanks",
             "sellingPriceMinor": 400000, "variants": []},
        ], "business": {"name": "Test seller"},
    })
    monkeypatch.setattr(public_chat_service, "list_public_product_reviews", lambda *_: [])
    monkeypatch.setattr(public_chat_service, "sync_ai_failure_notification", Mock())

    category_questions = [
        "Oyalalaga anc thiyena earbud monada",
        "Oyalage anc thiyena earbuds monada",
        "mata anc thiyena earbuds ewanavada",
    ]

    def model(prompt, *_args, **kwargs):
        assert kwargs["history"] is not None
        if "CUSTOMER QUESTION:\nEnc thiyenawada" in prompt:
            assert "ENC for clear calls" in prompt
            return json.dumps({"answer": "Calls walata ENC thiyenawa.", "evidence": ["ENC for clear calls"], "missing": False})
        if any(f"CUSTOMER QUESTION:\n{question}" in prompt for question in category_questions):
            assert "Active noise cancellation (ANC) included." in prompt
            assert '"name": "Buds Lite"' not in prompt
            return f"Buds Pro එකේ ANC තියෙනවා. {ai_service.ANSWERED_MARKER}"
        if "CUSTOMER QUESTION:\nMeke anc thiyenawada" in prompt:
            return json.dumps({"answer": "ANC thiyenawa.", "evidence": ["ANC is supported."], "missing": False})
        if "CUSTOMER QUESTION:\nMeke battery eka kohomada" in prompt:
            assert "≈40 mAh" in prompt and "up to 5 hours" in prompt
            return json.dumps({"answer": "", "evidence": [], "missing": True})
        return ""

    generate = Mock(side_effect=model)
    monkeypatch.setattr(ai_service, "generate_openai_compatible_answer", generate)
    client = application.test_client()
    start_chat(client, sent)
    assert webhook(client, message_id="overview", text="Buds Lite").status_code == 200

    def ask(event, question):
        assert webhook(client, message_id=event, text=question).status_code == 200
        return sent.call_args.kwargs["json"]["interactive"]

    anc = ask("anc", "Meke anc thiyenawada")
    assert "No ANC" in anc["body"]["text"]
    assert "ANC තියෙනවා." not in anc["body"]["text"]
    assert "sellerගෙන්" not in anc["body"]["text"]
    enc = ask("enc", "Enc thiyenawada")
    assert ("Calls walata ENC thiyenawa." if ai_enabled else "ENC for clear calls") in enc["body"]["text"]
    assert "sellerගෙන්" not in enc["body"]["text"]

    battery = ask("battery", "Meke battery eka kohomada")
    assert "≈40 mAh" in battery["body"]["text"] and "up to 5 hours" in battery["body"]["text"]
    assert "sellerගෙන්" not in battery["body"]["text"]

    for index, question in enumerate(category_questions):
        category = ask(f"category-{index}", question)
        rows = category["action"]["sections"][0]["rows"]
        assert [row["title"] for row in rows] == ["Buds Pro"]
        assert "oyala" not in category["body"]["text"].casefold()
        assert "තියෙනවා" in category["body"]["text"]
    corrected = ask("category-correction", "powerbanks neme mata earbuds vala visthara dana ganna ona.")
    rows = corrected["action"]["sections"][0]["rows"]
    assert [row["title"] for row in rows] == ["Buds Lite", "Buds Pro"]
    assert "මෙන්න" in corrected["body"]["text"]
    followup = ask("shown-water-resistance", "mavagen water resistant thiyenne monavalada")
    assert [row["title"] for row in followup["action"]["sections"][0]["rows"]] == ["Buds Pro"]
    assert bool(generate.call_count) is ai_enabled


def test_whatsapp_retrieves_specs_for_an_unlisted_code_mixed_question(pilot, monkeypatch):
    application, _, sent = pilot
    application.config.update(WHATSAPP_SHOPPING_AI_ENABLED=True, AI_PROVIDER="groq", AI_API_KEY="synthetic")
    product = {
        "id": "hub", "name": "Travel Hub", "categoryName": "Adapters", "sellingPriceMinor": 750000,
        "description": "Brushed aluminium shell. " * 160 + "DisplayPort Alt Mode is required.",
        "aiDescription": "HDMI output supports 4K at 30 Hz.", "variants": [],
    }
    monkeypatch.setattr(public_chat_service, "session_catalog", lambda *_: {
        "products": [product], "business": {"name": "Test seller"},
    })
    monkeypatch.setattr(public_chat_service, "sync_ai_failure_notification", Mock())
    question = "Travel Hub eken phone eka monitor ekata gahanna puluwanda"
    reply = "Phone eka DisplayPort Alt Mode support karanawanam HDMI monitor ekata connect karanna puluwan."

    def model(prompt, *_args, **kwargs):
        assert kwargs["history"] is not None
        if f"CUSTOMER MESSAGE:\n{question}" in prompt:
            return ('{"intent":"product_question","productQuery":"Travel Hub",'
                    '"language":"si","searchTerms":"monitor HDMI video DisplayPort"}')
        if f"CUSTOMER QUESTION:\n{question}" in prompt:
            assert "DisplayPort Alt Mode is required." in prompt
            assert "HDMI output supports 4K at 30 Hz." in prompt
            assert "Brushed aluminium shell." not in prompt
            return json.dumps({"answer": reply, "evidence": [
                "DisplayPort Alt Mode is required.", "HDMI output supports 4K at 30 Hz.",
            ], "missing": False})
        return ""

    monkeypatch.setattr(ai_service, "generate_openai_compatible_answer", model)
    client = application.test_client()
    assert webhook(client, message_id="monitor", text=question).status_code == 200
    assert sent.call_args.kwargs["json"]["interactive"]["body"]["text"] == reply


def messenger_event(client, monkeypatch, mid, payload):
    settings = {**SETTINGS, "CHANNEL": "messenger", "businessId": "pilot"}
    monkeypatch.setattr("app.api.whatsapp.seller_connection_config", lambda *a, **k: settings)
    event = {"sender": {"id": "987654321"}, "recipient": {"id": settings["PHONE_NUMBER_ID"]},
             "timestamp": int(datetime.now(timezone.utc).timestamp() * 1000), "message": {"mid": mid, **payload}}
    data = json.dumps({"object": "page", "entry": [{"id": settings["PHONE_NUMBER_ID"], "messaging": [event]}]}).encode()
    signature = hmac.new(settings["APP_SECRET"].encode(), data, hashlib.sha256).hexdigest()
    return client.post("/api/v1/webhooks/messenger/pilot", data=data, content_type="application/json",
                       headers={"X-Hub-Signature-256": f"sha256={signature}"})


@pytest.mark.parametrize("channel", ["messenger", "whatsapp"])
@pytest.mark.parametrize("method", ["cod", "deposit", "paid"])
def test_receipt_image_retries_without_repeating_checkout(pilot, monkeypatch, channel, method):
    application, store, sent = pilot
    client = application.test_client()
    order = {"id": "1", "orderNumber": "VD-100", "paymentMethod": method, "customerName": "PRIVATE NAME",
             "bankDetails": {"accountNumber": "PRIVATE NUMBER"}, "subtotalMinor": 250000,
             "totalAmountMinor": 295000, "deliveryFeeMinor": 45000, "items": [
                 {"name": "Test Mug", "quantity": 2, "unitPriceMinor": 125000, "lineTotalMinor": 250000},
             ]}
    if method != "cod":
        order["paymentRequest"] = {"message": "PRIVATE NUMBER"}
    answer = Mock(return_value={"message": "Order VD-100 placed", "order": order, "shopName": "Test Shop",
                                "action": "order-confirmed", "state": "completed", "suggestions": ["order-status"]})
    monkeypatch.setattr(whatsapp_service, "answer_public_message", answer)
    images = []

    def send(url, **kwargs):
        if "files" in kwargs:
            filename, png, mime = next(iter(kwargs["files"].values()))
            assert mime == "image/png" and filename.endswith(".png")
            assert Image.open(BytesIO(png)).width == 1080
            images.append(png)
            if channel == "messenger":
                assert json.loads(kwargs["data"]["recipient"]) == {"id": "987654321"}
                assert "filedata" in kwargs["files"]
            if len(images) == 1:
                raise httpx.ReadTimeout("interrupted upload")
        return httpx.Response(200, json={"id": "uploaded"}, request=httpx.Request("POST", url))

    sent.side_effect = send

    def confirm():
        if channel == "messenger":
            return messenger_event(client, monkeypatch, "placed", {"text": "confirm order"})
        return webhook(client, text="confirm order")

    assert confirm().status_code == 503
    queued, = [doc["reply"] for doc in store.documents.values() if doc.get("state") == "ready"]
    assert "PRIVATE" not in str(queued) and "VD-100" in str(queued)
    assert confirm().status_code == 200
    assert confirm().status_code == 200
    answer.assert_called_once()
    assert len(images) == 2 and images[0] == images[1]
    first = str(sent.call_args_list[0].kwargs["json"])
    assert "PRIVATE" not in first and "VD-100" in first
    assert ("/payment#" in first) == (method != "cod")
    if channel == "whatsapp":
        assert sent.call_args.kwargs["json"]["image"] == {"id": "uploaded"}


def test_messenger_comparison_image_and_product_choices(pilot, monkeypatch):
    application, _, sent = pilot
    client = application.test_client()
    products = [{"id": name, "name": name, "sellingPriceMinor": 250000} for name in ["Blue", "Gold"]]
    answer = Mock(side_effect=[
        {"action": "show-category", "state": "browsing", "message": "Compare", "comparison": True,
         "products": products},
        {"action": "show-product", "state": "browsing", "message": "Gold", "product": {
            **products[1], "media": [{"url": "https://example.test/1.jpg"}, {"url": "https://example.test/2.jpg"}],
        }},
    ])
    monkeypatch.setattr(whatsapp_service, "answer_public_message", answer)
    assert messenger_event(client, monkeypatch, "compare", {"text": "Compare Blue vs Gold"}).status_code == 200
    choices = sent.call_args_list[0].kwargs["json"]["message"]["quick_replies"]
    assert [item["title"] for item in choices] == ["1. Blue", "2. Gold"]
    assert Image.open(BytesIO(sent.call_args.kwargs["files"]["filedata"][1])).format == "PNG"
    sent.reset_mock()
    assert messenger_event(client, monkeypatch, "choose", {
        "quick_reply": {"payload": choices[1]["payload"]}, "text": "ignored",
    }).status_code == 200
    assert answer.call_args.kwargs["whatsapp_product_id"] == "Gold"
    photos = [call.kwargs["json"]["message"]["attachment"]["payload"]["url"] for call in sent.call_args_list[:2]]
    assert photos == ["https://example.test/1.jpg", "https://example.test/2.jpg"]
    assert sent.call_args.kwargs["json"]["message"]["quick_replies"]


def test_messenger_incoming_photo_only_downloads_from_meta(pilot, monkeypatch):
    application, _, _ = pilot
    client = application.test_client()
    photo = Mock(return_value={"message": "Image received."})
    monkeypatch.setattr(whatsapp_service, "attach_public_chat_image", photo)
    stream = Mock(return_value=httpx.Response(200, headers={"Content-Type": "image/png"}, content=b"test",
                                              request=httpx.Request("GET", "https://example.test")))
    from contextlib import nullcontext
    monkeypatch.setattr(httpx, "stream", lambda *a, **kw: nullcontext(stream(*a, **kw)))
    for mid, url in [("bad", "https://example.test/image"), ("good", "https://scontent.xx.fbcdn.net/image")]:
        assert messenger_event(client, monkeypatch, mid, {
            "attachments": [{"type": "image", "payload": {"url": url}}], "text": "Photo",
        }).status_code == 200
    stream.assert_called_once_with("GET", "https://scontent.xx.fbcdn.net/image", headers=None, timeout=8, follow_redirects=False)
    photo.assert_called_once()
    assert photo.call_args.args[-1] == {"image": "data:image/png;base64,dGVzdA==", "caption": "Photo"}


@pytest.mark.parametrize("channel", ["whatsapp", "messenger"])
def test_voice_notes_preview_before_any_action(pilot, monkeypatch, channel):
    application, store, sent = pilot
    application.config["SHOPPING_VOICE_ENABLED"] = True
    client = application.test_client()
    router = Mock()
    monkeypatch.setattr(whatsapp_service, "answer_public_message", router)
    monkeypatch.setattr(whatsapp_service, "_download_image", lambda *a, **kw: ("audio/ogg", b"OggS"))
    monkeypatch.setattr(whatsapp_service, "_read_photo", lambda *a, **kw: ("audio/mp4", b"data"))
    transcribe = Mock(return_value={"text": "confirm order"})
    monkeypatch.setattr(whatsapp_service, "transcribe_business_assistant_audio", transcribe)
    if channel == "messenger":
        result = messenger_event(client, monkeypatch, "voice", {
            "attachments": [{"type": "audio", "payload": {"url": "https://scontent.xx.fbcdn.net/a"}}],
        })
    else:
        result = webhook(client, audio={"id": "123"})
    assert result.status_code == 200
    transcribe.assert_called_once()
    assert "Send message" in str(sent.call_args.kwargs["json"])
    router.assert_not_called()


def test_discard_voice_preview_never_reaches_checkout(pilot, monkeypatch):
    app, store, sent = pilot
    app.config["SHOPPING_VOICE_ENABLED"] = True
    router = Mock()
    monkeypatch.setattr(whatsapp_service, "answer_public_message", router)
    monkeypatch.setattr(whatsapp_service, "_download_image", lambda *a, **kw: ("audio/ogg", b"OggS"))
    monkeypatch.setattr(whatsapp_service, "transcribe_business_assistant_audio", lambda *a, **kw: {"text": "order 2"})
    client = app.test_client()
    assert webhook(client, audio={"id": "123"}).status_code == 200
    buttons = sent.call_args.kwargs["json"]["interactive"]["action"]["buttons"]
    discard = next(b["reply"] for b in buttons if b["reply"]["title"] == "Discard")
    assert webhook(client, message_id="discard", interactive={"type": "button_reply", "button_reply": discard}).status_code == 200
    assert "discarded" in str(sent.call_args.kwargs["json"])
    router.assert_not_called()
