"""Split printed model names through two genuinely separate public store routes."""
import pytest

from app import create_app
from app.services import ai_service, public_catalog_service, public_chat_service
from app.services.shopping_split_names import split_name_reference
from firestore_memory import MemoryFirestore


@pytest.fixture
def stores(monkeypatch):
    store = MemoryFirestore()
    monkeypatch.setattr("app.initialize_firebase", lambda *_: None)
    monkeypatch.setattr("app.api.public.get_firestore_client", lambda: store.client)
    monkeypatch.setattr(public_catalog_service, "_STORE_CACHE", {})
    monkeypatch.setattr(public_chat_service, "get_rtdb_reference", lambda *_: None)
    monkeypatch.setattr(public_chat_service, "sync_ai_failure_notification", lambda *_: None)
    monkeypatch.setattr(public_chat_service, "notify_seller_attention", lambda *_: None)
    monkeypatch.setattr(ai_service, "request_ai_text", lambda *_args, **_kwargs: None)

    def seed(shop, items):
        store.put(f"businesses/{shop}", {"name": f"Fixture {shop}", "shortCode": f"{shop}-link", "status": "active"})
        store.put(f"shortLinks/{shop}-link", {"type": "store", "businessId": shop, "status": "active"})
        store.put(f"publicChatSessions/{shop}", {
            "businessId": shop, "language": "en", "state": "browsing", "status": "active",
            "tokenHash": public_chat_service.token_hash(f"token-{shop}"), "cart": [], "customerDraft": {},
        })
        for ident, name, price, stock, status in items:
            store.put(f"businesses/{shop}/products/{ident}", {
                "name": name, "shortCode": f"listing-{ident}", "status": status, "categoryName": "Tools",
                "sellingPriceMinor": price, "availableStock": stock, "variantSummaries": [{
                    "id": f"variant-{ident}", "sellingPriceMinor": price, "stockAvailable": stock,
                }],
            })

    seed("lake", [
        ("local-x12", "AeroSeal X12", 649000, 3, "active"),
        ("local-x12s", "AeroSeal X12S", 829000, 0, "active"),
        ("collision-one", "Kiri Duo K-14", 399000, 1, "active"),
        ("collision-two", "KiriDuo K14", 559000, 2, "active"),
        ("long-vowel", "නීල NovaX12", 318000, 1, "active"),
        ("short-vowel", "නිල NovaX12", 479000, 1, "active"),
        ("removed", "SandDock Z21", 999000, 2, "archived"),
    ])
    seed("hills", [
        ("other-x12", "AeroSeal X12", 890000, 1, "active"),
        ("live-z21", "SandDock Z21", 1110000, 4, "active"),
    ])
    client = create_app({"TESTING": True, "AI_PROVIDER": "none"}).test_client()

    def ask(shop, message):
        response = client.post(f"/api/v1/public/chat/sessions/{shop}/messages",
                               headers={"X-Chat-Session-Token": f"token-{shop}"}, json={"message": message})
        assert response.status_code == 200, response.get_data(as_text=True)
        session = store.documents[f"publicChatSessions/{shop}"]
        assert session["state"] == "browsing" and not session["cart"] and not session.get("orderId")
        assert not session.get("pendingVariantId")
        return response.get_json()

    return ask


@pytest.mark.parametrize("shop,question,expected,amount", [
    ("lake", "AeroSeal X12 එකේ මිල කීයද?", "local-x12", "LKR 6,490.00"),
    ("lake", "Aero Seal X‑12 එකේ මිල කීයද?", "local-x12", "LKR 6,490.00"),
    ("hills", "How much is the Aero Seal X-12?", "other-x12", "LKR 8,900.00"),
    ("lake", "How much is the Aero Seal X-12S?", "local-x12s", "out of stock"),
    ("lake", "Aero Seal X-12S price eka kiyada?", "local-x12s", "dan stock na"),
    ("lake", "Aero Seal X-12 விலை என்ன?", "local-x12", "LKR 6,490.00"),
    ("lake", "නීල Nova X-12 එකේ මිල කීයද?", "long-vowel", "LKR 3,180.00"),
    ("lake", "නිල Nova X-12 එකේ මිල කීයද?", "short-vowel", "LKR 4,790.00"),
])
def test_local_read_only_price_resolves_exact_printed_model_without_changing_cart(stores, shop, question, expected, amount):
    body = stores(shop, question)
    assert body["action"] == "product-answer" and body["product"]["id"] == expected
    assert amount in body["message"]
    assert not any(product["id"] in {"other-x12", "live-z21"} for product in body.get("products", []))


def test_exact_name_wins_while_compact_collision_asks_without_price(stores):
    ambiguous = stores("lake", "What is the price of Kiri Duo K14?")
    assert ambiguous["action"] == "conversation" and "product link" in ambiguous["message"]
    assert "LKR" not in ambiguous["message"] and not ambiguous.get("product") and not ambiguous.get("products")

    exact = stores("lake", "What is the price of KiriDuo K14?")
    assert exact["product"]["id"] == "collision-two" and "LKR 5,590.00" in exact["message"]


def test_wrong_shop_and_local_archived_product_are_never_compact_candidates(stores):
    current = stores("lake", "What is the price of Sand Dock Z-21?")
    response_ids = [p["id"] for p in [current.get("product"), *current.get("products", [])] if p]
    assert not {"removed", "live-z21"}.intersection(response_ids)
    assert "LKR 9,990.00" not in current["message"] and "LKR 11,100.00" not in current["message"]

    other = stores("hills", "What is the price of Sand Dock Z-21?")
    assert other["product"]["id"] == "live-z21" and "LKR 11,100.00" in other["message"]


def test_item_only_split_price_remains_read_only(stores):
    body = stores("lake", "How much is Aero Seal X-12 without shipping?")
    assert body["product"]["id"] == "local-x12" and "LKR 6,490.00" in body["message"]
    assert "excluding shipping" in body["message"]


def test_split_stock_question_does_not_report_the_sellers_exact_count(stores):
    body = stores("lake", "Is the Aero Seal X-12 in stock?")
    assert body["product"]["id"] == "local-x12"
    assert "is in stock" in body["message"] and "3 in stock" not in body["message"]
    assert "LKR" not in body["message"] and "availableStock" not in body["product"]


def test_ai_query_cannot_supply_the_split_buyer_span(stores, monkeypatch):
    monkeypatch.setattr(public_chat_service, "storefront_intent", lambda *_: {
        "intent": "product_question", "productQuery": "Aero Seal X-12", "language": "en",
    })
    body = stores("lake", "That missing model: what is the price?")
    assert not body.get("product") and "LKR 6,490.00" not in body["message"]


def test_nonjoinable_punctuation_and_adjacent_models_are_not_split_aliases():
    products = [{"id": "a", "name": "AeroSeal X12"}, {"id": "b", "name": "AeroSeal X13"}]
    assert split_name_reference("Aero. Seal X-12", products) is None
    assert split_name_reference("Aero Seal X-12 / Aero Seal X-13", products) is None
    assert split_name_reference("Aero Seal X-12S", products) is None



def test_split_name_clarifier_and_item_quote_honor_explicit_reply_language(stores):
    ambiguous = stores("lake", "Reply in Tamil: What is the price of Kiri Duo K14?")
    assert ambiguous["action"] == "conversation" and ambiguous["language"] == "ta"
    assert "இணைப்பை" in ambiguous["message"] and "LKR" not in ambiguous["message"]

    quote = stores("lake", "Reply in Tamil: How much is Aero Seal X-12 without shipping?")
    assert quote["product"]["id"] == "local-x12" and quote["language"] == "ta"
    assert "LKR 6,490.00" in quote["message"] and "கட்டணம் சேர்க்கப்படவில்லை" in quote["message"]


def test_item_only_split_model_foreign_request_declines_without_printing_the_lkr_amount(stores):
    quote = stores("lake", "Reply in Tamil: How much is Aero Seal X-12 in US$ without shipping?")
    assert quote["action"] == "conversation" and quote["language"] == "ta"
    assert "USD" in quote["message"] and "உறுதிப்படுத்த முடியவில்லை" in quote["message"]
    assert "LKR" not in quote["message"] and "6,490.00" not in quote["message"]
    assert not quote.get("product") and not quote.get("products")
