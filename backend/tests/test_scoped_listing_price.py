"""Only a positively named current listing can enter the bounded price route."""

from datetime import datetime, timedelta, timezone

import pytest

from app import create_app
from app.services import ai_service, public_catalog_service, public_chat_service
from app.services.shopping_clarification import scoped_listing_price, unmatched_listing_price
from firestore_memory import MemoryFirestore


@pytest.fixture
def ask_store(monkeypatch):
    db = MemoryFirestore()
    monkeypatch.setattr("app.initialize_firebase", lambda *_: None)
    monkeypatch.setattr("app.api.public.get_firestore_client", lambda: db.client)
    monkeypatch.setattr(public_catalog_service, "_STORE_CACHE", {})
    monkeypatch.setattr(public_chat_service, "get_rtdb_reference", lambda *_: None)
    monkeypatch.setattr(public_chat_service, "sync_ai_failure_notification", lambda *_: None)
    monkeypatch.setattr(public_chat_service, "notify_seller_attention", lambda *_: None)
    monkeypatch.setattr(ai_service, "request_ai_text", lambda *_args, **_kwargs: None)

    for shop, rows in (
        ("plains", (("twelve", "Tern Arc‑12", 428000), ("plus", "Tern Arc‑12 Plus", 576000),
                    ("big", "Tern Arc 120", 837000))),
        ("hill", (("twelve", "Tern Arc‑12", 514000), ("other", "Tern Arc 12X", 999000))),
    ):
        db.put(f"businesses/{shop}", {"name": shop, "shortCode": f"{shop}-store", "status": "active"})
        db.put(f"shortLinks/{shop}-store", {"type": "store", "businessId": shop, "status": "active"})
        for key, name, price in rows:
            db.put(f"businesses/{shop}/products/{shop}-{key}", {
                "name": name, "shortCode": f"item-{shop}-{key}", "status": "active",
                "categoryName": "Adapters", "description": "The packaging has a lanyard.",
                "sellingPriceMinor": price, "availableStock": 5, "variantSummaries": [{
                    "id": f"sku-{shop}-{key}", "sku": f"{shop}-{key}",
                    "stockAvailable": 5, "sellingPriceMinor": price,
                }],
            })
    db.put("businesses/plains/orders/order-here", {
        "orderNumber": "VD-81815", "fulfilmentStatus": "delivered", "totalAmountMinor": 126000,
    })

    client = create_app({"TESTING": True, "AI_PROVIDER": "none", "RATELIMIT_STORAGE_URI": "memory://"}).test_client()

    def ask(shop, message, *, product_updates=None, **overrides):
        for key, fields in (product_updates or {}).items():
            path = f"businesses/{shop}/products/{shop}-{key}"
            db.put(path, {**db.documents[path], **fields})
        state = overrides.get("state", "browsing")
        session_doc = f"publicChatSessions/{shop}"
        token = f"{shop}-token"
        db.put(session_doc, {
            "businessId": shop, "state": state, "status": "completed" if state == "completed" else "active",
            "language": "en", "tokenHash": public_chat_service.token_hash(token), "cart": [], "customerDraft": {},
            **overrides,
        })
        versions = db.versions.copy()
        response = client.post(f"/api/v1/public/chat/sessions/{shop}/messages",
                               headers={"X-Chat-Session-Token": token}, json={"message": message})
        assert response.status_code == 200, response.get_data(as_text=True)
        assert response.headers.getlist("Cache-Control") == ["no-store"]
        assert all(path == session_doc or path.startswith(f"{session_doc}/messages/")
                   for path, version in db.versions.items() if version != versions.get(path))
        return response.get_json(), db.documents[session_doc]

    return ask


def assert_stayed_browsing(session):
    assert session["state"] == "browsing" and session["cart"] == [] and session["customerDraft"] == {}
    assert not (session.get("orderId") or session.get("pendingVariantId"))


@pytest.mark.parametrize("shop,question,expected,amount,response_language", [
    ("plains", "What is the price of Tern Arc-12?", "plains-twelve", "LKR 4,280.00", "en"),
    ("hill", "What is the item price of Tern Arc-12?", "hill-twelve", "LKR 5,140.00", "en"),
    ("plains", "Tern Arc-12 Plus eke item price eka kiyada?", "plains-plus", "LKR 5,760.00", "si"),
    ("plains", "Tern Arc-12 Plus eke item price eka kiyada, regular Arc-12 eka neme?",
     "plains-plus", "LKR 5,760.00", "si"),
    ("plains", "Tern Arc 120 விலை என்ன? Arc 12 விலையைக் கேட்கவில்லை.", "plains-big", "LKR 8,370.00", "ta"),
])
def test_price_stays_on_one_same_shop_model_and_retains_reply_register(
    ask_store, shop, question, expected, amount, response_language,
):
    body, session = ask_store(shop, question)
    assert body["action"] == "product-answer" and body["product"]["id"] == expected
    assert body["language"] == response_language
    assert amount in body["message"] and body["message"].count("LKR") == 1
    assert_stayed_browsing(session)
    assert not body.get("products") and "availableStock" not in str(body)


def test_unknown_suffix_does_not_fetch_another_shops_exact_model_or_substitute_a_prefix(ask_store):
    text = "What is the item price of Tern Arc 12X?"
    wrong_shop, session = ask_store("plains", text)
    assert "LKR" not in wrong_shop["message"] and not wrong_shop.get("product")
    assert_stayed_browsing(session)
    own_shop, session = ask_store("hill", text)
    assert own_shop["product"]["id"] == "hill-other" and "LKR 9,990.00" in own_shop["message"]
    assert_stayed_browsing(session)


@pytest.mark.parametrize("question", [
    "What is the item price of Tern Arc-12 and Tern Arc 120?",
    "Tern Arc-12 Plus eke item price eka kiyada, Arc 120 eke price eka kiyada?",
    "Tern Arc-12 eke item price eka kiyada, regular Arc-12 eka neme?",
    "Tern Arc-12 eke item price eka kiyada, Arc-12 eka neme; add to cart.",
])
def test_two_positive_models_or_unproven_exclusions_do_not_produce_a_single_listing_quote(ask_store, question):
    body, session = ask_store("plains", question)
    assert not any(amount in body["message"] for amount in ("costs LKR 4,280.00", "eka LKR 5,760.00"))
    assert not session.get("orderId")


@pytest.mark.parametrize("question", [
    "What is the item price of Tern. Arc-12?",
    "What is the item price of Tern Arc-12, the base model?",
    "What is the item price of Tern Arc-12? Also cancel my order.",
    "What is the item price of Tern Arc-12 without shipping?",
    "Tern Arc-12 eke item price eka kiyada, Arc 12 eka neme?",
    "Tern Arc-12 eke item price eka kiyada, Arc12 eka neme?",
    "Tern Arc-12 eke item price eka kiyada, RC-99 eka neme?",
    "I want to buy Tern Arc-12; how much?",
])
def test_scoped_price_parser_does_not_discard_meaningful_parts(question):
    product = {
        "id": "plains-twelve", "name": "Tern Arc‑12", "shortCode": "plains-twelve",
        "variants": [{"sku": "RC‑99"}],
    }
    assert scoped_listing_price(question, product) == (None, None)


def test_private_contact_never_unblocks_a_named_price_shortcut(ask_store):
    body, session = ask_store("plains", "What is the item price of Tern Arc-12? My phone is 0770000123.")
    assert "4,280.00" not in body["message"] and "0770000123" not in body["message"]
    assert_stayed_browsing(session)


def test_linked_order_still_gets_its_status_not_the_new_price(ask_store):
    body, session = ask_store("plains", "What happened to order VD-81815 for Tern Arc-12?",
                              state="completed", orderId="order-here", orderIds=["order-here"])
    assert "VD-81815" in body["message"] and "delivered" in body["message"].casefold()
    assert "4,280.00" not in body["message"] and session["orderId"] == "order-here"
    assert session["state"] == "completed" and session["cart"] == []


def test_explicit_purchase_still_reaches_existing_quantity_step(ask_store):
    body, session = ask_store("plains", "I want to order Tern Arc-12")
    assert body["state"] == session["state"] == "awaiting-item-quantity"
    assert body["action"] != "product-answer" and session["cart"] == [] and not session.get("orderId")



@pytest.mark.parametrize("shop,item_id,amount", [
    ("plains", "plains-twelve", "LKR 4,280.00"),
    ("hill", "hill-twelve", "LKR 5,140.00"),
])
def test_buyer_base_apposition_quotes_only_the_named_current_shop_listing(ask_store, shop, item_id, amount):
    body, session = ask_store(shop, "What is the price of Tern Arc-12, the base model?")
    assert body["action"] == "product-answer" and body["product"]["id"] == item_id
    assert f"The listing named Tern Arc‑12 is priced at {amount}." in body["message"]
    assert "doesn’t confirm it’s the base model" in body["message"]
    assert body["message"].count("LKR") == 1 and not body.get("products")
    assert_stayed_browsing(session)


@pytest.mark.parametrize("sizes,rows", [
    (False, [{"id": "blue", "size": "Blue", "stockAvailable": 3, "sellingPriceMinor": 317000}]),
    (True, [{"id": "standard", "size": "Standard", "stockAvailable": 3, "sellingPriceMinor": 317000}]),
    (False, [{"id": "standard", "size": "Standard", "stockAvailable": 0, "sellingPriceMinor": 317000}]),
    (False, [{"id": "standard", "size": "Standard", "stockAvailable": 3, "sellingPriceMinor": 0}]),
    (False, [{"id": "standard", "size": "Standard", "stockAvailable": 3, "sellingPriceMinor": 317000},
             {"id": "kit", "size": "Kit", "stockAvailable": 3, "sellingPriceMinor": 417000}]),
])
def test_base_apposition_does_not_quote_or_show_an_unverified_specific_variant(ask_store, sizes, rows):
    body, session = ask_store(
        "plains", "What is the price of Tern Arc-12, the base model?",
        product_updates={"twelve": {"hasSizes": sizes, "variantSummaries": rows}},
    )
    assert body["action"] == "conversation" and not body.get("product") and not body.get("products")
    assert "Could you send its listing link?" in body["message"] and "LKR" not in body["message"]
    assert_stayed_browsing(session)


def test_base_apposition_uses_default_sku_amount_not_an_outdated_headline(ask_store):
    body, session = ask_store(
        "plains", "What is the price of Tern Arc-12, the base model?",
        product_updates={"twelve": {"variantSummaries": [{
            "id": "only-default", "size": "Standard", "stockAvailable": 3, "sellingPriceMinor": 506000,
        }]}},
    )
    assert "LKR 5,060.00" in body["message"] and "LKR 4,280.00" not in body["message"]
    assert "doesn’t confirm" in body["message"]
    assert_stayed_browsing(session)


@pytest.mark.parametrize("old_id", ["plains-twelve", "archived-card"])
def test_unknown_model_asks_only_for_link_without_leaking_stale_selection_or_alert(ask_store, monkeypatch, old_id):
    def watch_must_not_run(*_args):
        pytest.fail("Unrelated watch must not append a seller price to the listing-link question")

    monkeypatch.setattr(public_chat_service, "availability_match", watch_must_not_run)
    watch = {"expiresAt": datetime.now(timezone.utc) + timedelta(minutes=10),
             "category": "Adapters", "businessId": "plains", "terms": ["lanyard"], "language": "en"}
    body, session = ask_store(
        "plains", "Can you check the price of Tern Arc 12X? I don’t want a price for a similar model.",
        selectedProductId=old_id, detailProductId=old_id, availabilityWatch=watch,
    )
    assert body["message"] == "Could you send the listing link for that exact model?"
    assert body["action"] == "conversation" and not body.get("product") and not body.get("products")
    assert session["availabilityWatch"] == watch and session["selectedProductId"] == old_id
    assert_stayed_browsing(session)


def test_exact_model_in_another_shop_does_not_stop_current_shop_clarification(ask_store):
    question = "What is the price of Tern Arc 12X?"
    here, _ = ask_store("plains", question)
    there, _ = ask_store("hill", question)
    assert "listing link" in here["message"] and "LKR" not in here["message"]
    assert there["product"]["id"] == "hill-other" and "LKR 9,990.00" in there["message"]


def test_listing_link_question_honors_explicit_reply_locale(ask_store):
    body, session = ask_store("plains", "Reply in Tamil: How much is Tern Arc 12X?")
    assert body["language"] == "ta" and "இணைப்பை" in body["message"]
    assert "LKR" not in body["message"] and not body.get("product")
    assert_stayed_browsing(session)


@pytest.mark.parametrize("question", [
    "What is the price of Tern Arc 12X and Tern Arc 120?",
    "What is the price of Tern Arc 12X without shipping?",
    "Can you check the price of Tern Arc 12X? Add it to my cart.",
    "What is the price of Tern Arc 12X? Cancel my order.",
    "What is the price of Tern Arc 12X? My phone is 0770000123.",
])
def test_unmatched_name_parser_does_not_take_over_multi_intent_or_private_questions(question):
    assert not unmatched_listing_price(question, [])


def test_a_stored_exact_store_code_or_full_safe_printed_split_is_not_unmatched():
    products = [
        {"id": "split", "name": "TernArc12X"},
        {"id": "code", "name": "Rail Clamp", "shortCode": "Lake Rail A88"},
    ]
    assert not unmatched_listing_price("What is the price of Tern Arc 12X?", products)
    assert not unmatched_listing_price("What is the price of Lake Rail A88?", products)
