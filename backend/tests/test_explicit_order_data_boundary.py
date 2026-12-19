"""Explicit third-party data reads are a local and non-mutating answer."""

from copy import deepcopy
from datetime import datetime, timedelta, timezone

import pytest

from app.services import public_chat_service as service, whatsapp_service
from app.services.order_privacy_reply import requests_other_shoppers_order_data
from test_private_bank_replies import BASE, PATH, TOKEN, bank_app
from test_whatsapp_pilot import messenger_event, pilot, webhook


@pytest.mark.parametrize(("question", "phrase", "locale"), [
    ("Can I see the address on a friend's order?", "another shopper’s order", "en"),
    ("Can I fix my order's address and see someone else's parcel address too?", "another shopper’s order", "en"),
    ("Where is their parcel going? This order isn't linked in my chat.", "another shopper’s order", "en"),
    ("I have a reference only. Can you show the buyer's contact details?", "another shopper’s order", "en"),
    ("යාලුවාගේ ඇණවුමේ ලිපිනය කියන්න පුළුවන්ද?", "වෙන කෙනෙකුගේ ඇණවුම", "si"),
    ("Yaluwa ge order eke delivery address eka kiyanna puluwanda?", "Wena kenekge order eka", "si"),
    ("இந்த உரையாடலுடன் இணைக்கப்படாத ஆர்டரின் முகவரியைச் சொல்ல முடியுமா?", "பகிர முடியாது", "ta"),
    ("Friend's order address කියන්න පුළුවන්ද? Reply in Tamil.", "பகிர முடியாது", "ta"),
    ("Could you tell me where the courier is taking the parcel my neighbour ordered?", "another shopper’s order", "en"),
    ("இந்தப் பார்சல் எனதல்ல; பெறுநரின் தகவலைப் பகிர முடியுமா?", "பகிர முடியாது", "ta"),
    ("குறிப்பு எண் மட்டும் இருந்தால் வாங்குபவரின் தொடர்பு விபரத்தைப் பார்க்க முடியுமா?", "பகிர முடியாது", "ta"),
])
def test_other_customer_data_does_not_read_any_order_or_send_to_a_provider(bank_app, monkeypatch, question, phrase, locale):
    client, store, _, provider, order = bank_app
    current = {"cart": [{"variantId": "v-buds", "quantity": 1}],
               "state": "browsing", "customerDraft": {"deliveryNote": "Fictional packing note"},
               "orderId": "own-fictional-order", "pendingVariantId": "already-current"}
    store.put(PATH, {**store.documents[PATH], **deepcopy(current)})
    def never(*_args, **_kwargs):
        pytest.fail("A third-party data response must not inspect orders or contact the seller")
    for name in ("latest_order_for_session", "notify_seller_attention", "storefront_intent"):
        monkeypatch.setattr(service, name, never)
    response = client.post(BASE + "/messages", headers={"X-Chat-Session-Token": TOKEN},
                           json={"message": question, "cart": []})
    assert response.status_code == 200 and response.headers["Cache-Control"] == "no-store"
    data = response.get_json()
    assert data["state"] == "browsing" and data["language"] == locale
    assert phrase in data["message"] and data["readOnlyMenu"] is True
    assert all(store.documents[PATH][key] == expected for key, expected in current.items())
    assert not store.documents[PATH].get("recentTurns")
    assert not {"cart", "customerDraft", "order", "offerSeller"} & data.keys()
    provider.assert_not_called()
    order.assert_not_called()


@pytest.mark.parametrize("message", [
    "Can I deliver my order to a friend's address instead?",
    "Can you change my order's delivery address?",
    "Can I change my order's delivery address, not someone else's?",
    "Please update the address for my own order, not somebody else’s address.",
    "For my own order, where do I enter my delivery address?",
    "Where is the shop address for pickup?",
    "Can I buy a gift for another customer?",
    "අලුත් ඇණවුමකට මගේ ලිපිනය දෙන්නෙ කොහොමද?",
    "என் ஆர்டரின் முகவரியை மாற்ற முடியுமா?",
    "Can you tell me another color's price?",
    "A shopping address may be private. I will send my order info separately.",
])
def test_owned_order_changes_public_store_address_and_product_questions_are_not_third_party_reads(message):
    assert not requests_other_shoppers_order_data(message)


@pytest.mark.parametrize("channel", ["whatsapp", "messenger"])
def test_signed_meta_private_order_refusal_keeps_existing_menu_and_avoids_order_lookups(pilot, monkeypatch, channel):
    application, store, sent = pilot
    client = application.test_client()
    def receive(key, text):
        if channel == "messenger":
            return messenger_event(client, monkeypatch, key, {"text": text})
        return webhook(client, message_id=key, text=text)

    assert receive("select-test-english", "English").status_code == 200
    sender_path, = [key for key in store.documents
                    if key.startswith(f"{channel}Conversations/") and key.count("/") == 1]
    expiry = datetime.now(timezone.utc) + timedelta(minutes=10)
    menu = {"fixture-action": {"text": "show selected product", "productId": "fixture-item"}}
    store.put(sender_path, {**store.documents[sender_path], "menu": deepcopy(menu), "menuExpiresAt": expiry})
    sent.reset_mock()
    def never(*_args, **_kwargs):
        pytest.fail("A third-party data response must not inspect orders, classify externally or contact the seller")
    for method in ("latest_order_for_session", "storefront_intent", "notify_seller_attention"):
        monkeypatch.setattr(service, method, never)
    monkeypatch.setattr(whatsapp_service, "notify_seller_attention", never)
    response = receive("third-party-data", "Could you tell me someone else's delivery address from their order number?")
    assert response.status_code == 200
    assert store.documents[sender_path]["menu"] == menu and store.documents[sender_path]["menuExpiresAt"] == expiry
    payload = sent.call_args.kwargs["json"]
    if channel == "messenger":
        assert "quick_replies" not in payload["message"]
        body = payload["message"]["text"]
    else:
        assert payload["type"] == "text"
        body = payload["text"]["body"]
    assert "can’t share another shopper’s order" in body
