"""Separate checkout policy, carrier collection, and the seller's pickup counter."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import pytest

from app.services import ai_service, public_chat_service as service, whatsapp_service
from app.services.shop_pickup_feasibility import pickup_request_kind
from app.services.storefront_policies import is_cod_collection_question, is_payment_methods_question
from test_private_bank_replies import BASE, PATH, TOKEN, bank_app
from test_whatsapp_pilot import messenger_event, pilot, webhook


@pytest.mark.parametrize(("question", "language"), [
    ("If I choose delivery, can the shop collect at my doorstep?", "en"),
    ("Can you enable cash collection just for my purchase?", "en"),
    ("Can you switch the shop to cash collection just for this delivery?", "en"),
    ("Could the delivery driver collect the payment at my door?", "en"),
    ("ගෙදරට ගෙනාවම මුදල් අය කරන්න පුළුවන්ද?", "si"),
    ("Gedarata awama cash collect karanna puluwanda?", "si"),
    ("வாசலில் பணம் வசூலிக்க முடியுமா?", "ta"),
])
def test_non_cod_policy_replies_without_pickup_or_purchase(bank_app, monkeypatch, question, language):
    client, store, business, provider, order = bank_app
    business["storefrontPolicyAnswers"]["paymentMethods"] = (
        "Cash on delivery is not available. Bank transfer is accepted after checkout."
    )
    business["storeLocation"] = {"isOnlineOnly": True}
    state = {"cart": [{"variantId": "v-buds", "quantity": 1}],
             "customerDraft": {"deliveryQuestion": "time"}, "state": "quoting-district"}
    store.put(PATH, {**store.documents[PATH], **deepcopy(state)})
    def never(*_args, **_kwargs):
        pytest.fail("A payment-policy read must not quote, notify or look up an order")
    for f in ("delivery_quote", "latest_order_for_session", "notify_seller_attention"):
        monkeypatch.setattr(service, f, never)
    response = client.post(BASE + "/messages", json={"message": question, "cart": []},
                           headers={"X-Chat-Session-Token": TOKEN})
    assert response.status_code == 200 and response.headers["Cache-Control"] == "no-store"
    assert is_cod_collection_question(question) and is_payment_methods_question(question)
    assert pickup_request_kind(question) is None
    data = response.get_json()
    assert data["action"] == "conversation" and data["language"] == language
    assert "Cash on delivery is not available." in data["message"]
    assert data["state"] == state["state"] and "pickup" not in data["message"].casefold()
    assert all(store.documents[PATH][key] == value for key, value in state.items())
    assert not store.documents[PATH].get("recentTurns")
    provider.assert_not_called()
    order.assert_not_called()


@pytest.mark.parametrize("message", [
    "Can I collect the lamp from your shop counter and pay cash?",
    "Can the courier collect a returned parcel from my shop?",
    "Can we collect this chair from the counter instead of paying a delivery fee?",
    "cash on delivery",
    "Can you change payment on my order?",
    "Will the courier take my parcel to the shop?",
    "Can the courier collect at my doorstep?",
])
def test_item_collection_courier_pickup_and_checkout_choices_are_not_the_new_payment_cue(message):
    assert not is_cod_collection_question(message)


def test_stored_seller_payment_terms_are_required(bank_app):
    client, _, _, provider, order = bank_app
    response = client.post(BASE + "/messages", json={"message": "If I choose delivery, could the store collect at my doorstep?"},
                           headers={"X-Chat-Session-Token": TOKEN})
    assert response.status_code == 200
    text = response.get_json()["message"]
    assert "hasn’t listed its payment options" in text
    assert "pickup" not in text.casefold() and "available" not in text.casefold()
    provider.assert_not_called()
    order.assert_not_called()


@pytest.mark.parametrize("message", [
    "Can the courier collect this parcel from the seller's shop counter on Friday?",
    "Can I collect the parcel at the courier’s depot instead of your shop counter?",
])
def test_carrier_collection_does_not_quote_the_sellers_counter_hours(bank_app, message):
    client, store, business, provider, order = bank_app
    business["storefrontFaq"] = "Pickup: Riverbend counter open Tuesdays, seller confirmation required."
    response = client.post(BASE + "/messages", json={"message": message}, headers={"X-Chat-Session-Token": TOKEN})
    assert response.status_code == 200
    data = response.get_json()
    assert data["action"] == "conversation" and data["state"] == "browsing" and data["readOnlyMenu"] is True
    assert "can’t confirm courier collection arrangements" in data["message"]
    assert "Riverbend" not in data["message"] and not store.documents[PATH].get("recentTurns")
    provider.assert_not_called()
    order.assert_not_called()


@pytest.mark.parametrize("channel", ["whatsapp", "messenger"])
def test_signed_payment_policy_reply_preserves_the_existing_menu(pilot, monkeypatch, channel):
    application, store, sent = pilot
    client = application.test_client()
    monkeypatch.setattr(service, "session_catalog", lambda *_: {"products": [], "business": {
        "name": "Fictional courier shop", "storefrontPolicyAnswers": {"paymentMethods": "Cash on delivery is not available."},
    }})
    provider, seller = Mock(), Mock()
    monkeypatch.setattr(ai_service, "request_ai_text", provider)
    monkeypatch.setattr(whatsapp_service, "notify_seller_attention", seller)

    def receive(key, text):
        if channel == "messenger":
            return messenger_event(client, monkeypatch, key, {"text": text})
        return webhook(client, message_id=key, text=text)

    assert receive("select-english", "English").status_code == 200
    sender_path, = [key for key in store.documents
                    if key.startswith(f"{channel}Conversations/") and key.count("/") == 1]
    expiry = datetime.now(timezone.utc) + timedelta(minutes=10)
    menu = {"fixture-action": {"text": "show selected product", "productId": "fixture-lamp"}}
    store.put(sender_path, {**store.documents[sender_path], "menu": deepcopy(menu), "menuExpiresAt": expiry})
    sent.reset_mock()
    assert receive("courier-cash-info", "Can you offer cash collection for this delivery?").status_code == 200
    assert store.documents[sender_path]["menu"] == menu and store.documents[sender_path]["menuExpiresAt"] == expiry
    payload = sent.call_args.kwargs["json"]
    if channel == "messenger":
        assert "quick_replies" not in payload["message"]
        body = payload["message"]["text"]
    else:
        assert payload["type"] == "text"
        body = payload["text"]["body"]
    assert "Cash on delivery is not available." in body
    provider.assert_not_called()
    seller.assert_not_called()
