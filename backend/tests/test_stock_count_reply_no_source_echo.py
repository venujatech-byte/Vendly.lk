"""Old retailer display copy must not be repeated in a private-count reply."""
from copy import deepcopy
import json
from unittest.mock import Mock

import pytest

from app.services import public_catalog_service as catalog, public_chat_service as chat
from app.services.product_service import create_product
from test_meta_category_menu_retry import _payload_menu, signed_local
from test_meta_saved_stock_notice import _sent_texts
from test_whatsapp_pilot import pilot  # fixture dependency


REAL_CATALOG = chat.session_catalog
REAL_STORE = catalog.get_public_store
SELLER = "businesses/pilot"
LINK = "pilot-store"
PRODUCT = "Fictional Published Lamp"
VARIANT = "Plus"
OLD_PROMO = "Only 7 units in stock — LKR 4,000"
ASK = "SKU DEMO-LAMP-47: what is the exact stock count?"
LOCAL_REPLY = "I can’t share exact stock counts, but I can help with availability questions."


def real_catalogue(shop, session, monkeypatch, old_copy):
    shop.put(SELLER, {**shop.documents[SELLER], "name": "Fictional published shop",
                      "status": "active", "shortCode": LINK, "currency": "LKR"})
    shop.put(f"{SELLER}/categories/lights", {"name": "Lighting", "status": "active"})
    name = f"{PRODUCT} · {OLD_PROMO}" if old_copy == "title" else PRODUCT
    size = f"{VARIANT} · {OLD_PROMO}" if old_copy == "variant" else VARIANT
    chosen = create_product(shop.client, "pilot", "fictional-merchant", {
        "name": name, "hasSizes": True, "categoryId": "lights", "description": "A lamp.",
        "weightKg": "0.30", "costPrice": "1000.00", "sellingPrice": "3500.00",
        "variants": [{"size": size, "sku": "DEMO-LAMP-47", "barcode": "FAKE-LAMP", "stock": 12}],
    })
    monkeypatch.setattr(chat, "session_catalog", REAL_CATALOG)
    monkeypatch.setattr(chat, "get_public_store", REAL_STORE)
    monkeypatch.setattr(catalog, "_STORE_CACHE", {})
    actual = REAL_CATALOG(shop.client, shop.documents[session])
    display, = (p for p in actual["products"] if p["id"] == chosen["id"])
    assert display["name"] == name and display["variants"][0]["size"] == size
    assert display["availableStock"] == 12 and display["variants"][0]["availableStock"] == 12
    return display


def deny_optional_actions(monkeypatch):
    block = Mock(side_effect=AssertionError("Private-count information may not call providers or sellers"))
    for name in ("session_catalog", "storefront_intent", "generate_catalogue_answer", "conversation_language",
                 "translate_chat_message", "notify_seller_attention", "claim_availability_alert"):
        monkeypatch.setattr(chat, name, block)
    return block


def check_reply(reply):
    assert reply == LOCAL_REPLY
    assert not any(value in reply for value in ("Only", "7 units", "12 units", "LKR", "4,000", PRODUCT, VARIANT))


@pytest.mark.parametrize("old_copy", ["title", "variant"])
def test_signed_stock_count_never_repeats_published_display_claims(signed_local, monkeypatch, old_copy):
    channel, shop, sent, receive, _answer, sender, session = signed_local
    real_catalogue(shop, session, monkeypatch, old_copy)
    block = deny_optional_actions(monkeypatch)
    initial = deepcopy(shop.documents[session])
    old_menu = deepcopy(shop.documents.get(sender, {}).get("menu"))
    assert receive(f"synthetic-signed-display-{old_copy}", ASK).status_code == 200
    message, = _sent_texts(sent)
    check_reply(message)
    assert not _payload_menu(sent) and shop.documents[sender].get("menu") == old_menu
    for key in ("recentTurns", "state", "cart", "customerDraft", "availabilityWatch", "availabilityAlertClaimId"):
        assert shop.documents[session].get(key) == initial.get(key)
    reply_rows = [r for path, r in shop.documents.items() if path.startswith(f"{session}/messages/")
                  and r.get("role") == "assistant"]
    assert len(reply_rows) == 1
    check_reply(reply_rows[0]["message"])
    print(json.dumps({"channel": channel, "sourceField": old_copy, "post": message,
                      "assistantSaved": reply_rows[0]["message"], "oldMenuRetained": True, "modelCalls": block.call_count}))
    block.assert_not_called()


@pytest.mark.parametrize("old_copy", ["title", "variant"])
def test_website_stock_count_never_repeats_published_display_claims(pilot, monkeypatch, old_copy):
    app, shop, _sent = pilot
    sid, token = "private-display-buyers", "fictional-stock-count-session-token"
    path = f"publicChatSessions/{sid}"
    shop.put(path, {"businessId": "pilot", "channel": "website", "status": "active", "state": "browsing",
                    "language": "en", "cart": [], "tokenHash": chat.token_hash(token)})
    real_catalogue(shop, path, monkeypatch, old_copy)
    monkeypatch.setattr("app.api.public.get_firestore_client", lambda: shop.client)
    block = deny_optional_actions(monkeypatch)
    client = app.test_client()
    reply = client.post(f"/api/v1/public/chat/sessions/{sid}/messages",
                        headers={"X-Chat-Session-Token": token}, json={"message": ASK})
    assert reply.status_code == 200 and reply.headers["Cache-Control"] == "no-store"
    got = reply.get_json()
    check_reply(got["message"])
    assert got["action"] == "conversation" and got["readOnlyMenu"] is True
    assert "product" not in got and not shop.documents[path].get("recentTurns")
    print(json.dumps({"channel": "website", "sourceField": old_copy, "message": got["message"], "modelCalls": block.call_count}))
    block.assert_not_called()
