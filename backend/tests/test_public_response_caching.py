"""Check HTTP cache policy at the actual storefront routes with offline services."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app import create_app
from app.api import public


CHAT = "/chat/sessions/chat-a"
STORE = "/stores/store-a"
SESSION = {"X-Chat-Session-Token": "synthetic-session"}
ACCOUNT = {"Authorization": "Bearer synthetic-account"}
RECORD = {"id": "fixture-record"}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr("app.initialize_firebase", Mock())
    monkeypatch.setattr(public, "get_firestore_client", lambda: object())

    def verify(token, *, check_revoked):
        assert check_revoked
        if token == "synthetic-guest":
            return {"uid": "guest-a", "firebase": {"sign_in_provider": "anonymous"}}
        assert token == "synthetic-account"
        return {"uid": "customer-a", "email_verified": True, "firebase": {"sign_in_provider": "password"}}

    monkeypatch.setattr(public.firebase_auth, "verify_id_token", verify)
    return create_app({"TESTING": True}).test_client()


@pytest.mark.parametrize("method,path,service,headers,status,wrapper", [
    ("POST", "/chat/sessions", "create_public_chat_session", {}, 201, None),
    ("POST", f"{CHAT}/messages", "answer_public_message", SESSION, 200, None),
    ("POST", f"{CHAT}/images", "attach_public_chat_image", SESSION, 201, None),
    ("GET", f"{CHAT}/messages", "get_public_chat_messages", SESSION, 200, None),
    ("GET", f"{CHAT}/messages", "get_public_chat_messages", ACCOUNT, 200, None),
    ("HEAD", f"{CHAT}/messages", "get_public_chat_messages", SESSION, 200, None),
    ("POST", f"{CHAT}/orders", "create_public_chat_order", SESSION, 201, "order"),
    ("POST", f"{CHAT}/claim", "claim_public_chat_session", ACCOUNT | SESSION, 200, None),
    ("POST", f"{CHAT}/resume", "resume_public_chat_session", ACCOUNT, 200, None),
    ("GET", f"{STORE}/customer/orders", "list_customer_orders", ACCOUNT, 200, "orders"),
    ("POST", f"{STORE}/customer/claim-guest-orders", "claim_guest_customer_orders", ACCOUNT, 200, None),
    ("GET", f"{STORE}/customer/orders/order-a", "get_customer_order", ACCOUNT, 200, "order"),
    ("GET", f"{STORE}/customer/chats", "list_customer_chats", ACCOUNT, 200, "chats"),
    ("POST", f"{STORE}/orders/order-a/email", "update_order_guest_email", SESSION, 200, None),
])
def test_private_storefront_response_is_not_stored(client, monkeypatch, method, path, service, headers, status, wrapper):
    handler = Mock(return_value=RECORD)
    monkeypatch.setattr(public, service, handler)
    body = {"guestIdToken": "synthetic-guest"} if service == "claim_guest_customer_orders" else {}
    response = client.open(f"/api/v1/public{path}", method=method, headers=headers, json=body)
    assert response.status_code == status
    assert response.headers.getlist("Cache-Control") == ["no-store"]
    handler.assert_called_once()
    if method == "HEAD":
        assert not response.data
    else:
        assert response.get_json() == ({wrapper: RECORD} if wrapper else RECORD)


def test_private_attachment_keeps_its_no_store_policy(client, monkeypatch):
    monkeypatch.setattr(
        public, "authorize_public_chat_session",
        Mock(return_value=(SimpleNamespace(id="chat-a"), {"businessId": "business-a"})),
    )
    monkeypatch.setattr(public, "chat_attachment_download_url", Mock(return_value="https://example.test/image"))
    response = client.get(f"/api/v1/public{CHAT}/attachments/image-a/jpg", headers=SESSION)
    assert response.status_code == 200
    assert response.get_json() == {"url": "https://example.test/image"}
    assert response.headers.getlist("Cache-Control") == ["no-store"]


@pytest.mark.parametrize("path,service", [(STORE, "get_public_store_page"), ("/products/product-a", "get_public_product")])
def test_catalogue_http_cache_behavior_is_unchanged(client, monkeypatch, path, service):
    monkeypatch.setattr(public, service, Mock(return_value=RECORD))
    response = client.get(f"/api/v1/public{path}")
    assert response.status_code == 200
    assert response.get_json() == RECORD
    assert "Cache-Control" not in response.headers
