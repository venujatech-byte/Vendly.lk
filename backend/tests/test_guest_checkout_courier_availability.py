"""Guest chat confirmation via Flask and the real SDK transaction on fake storage."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import pytest

from app import create_app
from app.api import public
from app.services import ai_service, courier_service, order_service, public_catalog_service
from app.services import public_chat_service as chat
from app.services.product_service import create_product, update_product
from app.services.whatsapp_messages import format_reply
from test_chat_conversation import catalogue
from test_whatsapp_pilot import messenger_event, pilot, webhook  # noqa: F401
from firestore_memory import MemoryFirestore
from scripts.replay_lk_storefront import offline_sockets


SHOP = "fixture-courier-shop"
BUSINESS = f"businesses/{SHOP}"
SESSION = "fixture-courier-guest-chat"
SESSION_DOC = f"publicChatSessions/{SESSION}"
TOKEN = "fixture-courier-session-token"
MESSAGES = f"/api/v1/public/chat/sessions/{SESSION}/messages"
ADDRESS = {"line1": "Synthetic guest address", "city": "Colombo", "district": "Colombo"}
CONTACT = {"name": "Synthetic Guest", "phoneNumber": "0700001234", "address": ADDRESS}


@pytest.fixture
def checkout(monkeypatch):
    store = MemoryFirestore()
    store.put(BUSINESS, {"name": "Synthetic Store", "shortCode": SHOP, "status": "active"})
    store.put(f"shortLinks/{SHOP}", {"type": "store", "businessId": SHOP, "status": "active"})
    store.put(f"{BUSINESS}/customers/buyer", {"name": CONTACT["name"], "status": "active",
              "normalizedPhone": "94700001234", "defaultAddress": ADDRESS})
    product = create_product(store.client, SHOP, "synthetic-seller", {
        "name": "Synthetic Parcel", "costPrice": "40.00", "sellingPrice": "75.51", "weightKg": "0.600",
        "variants": [{"sku": "SYNTHETIC-REVIEW-SKU", "barcode": "SYNTHETIC-REVIEW-BAR", "stock": 12}],
    })
    variant = product["variantSummaries"][0]["id"]

    def courier(name, slug, local_fee, extra_fee, end):
        return courier_service.create_courier(store.client, SHOP, {
            "name": name, "code": slug, "waybillPrefix": slug, "waybillStart": 1, "waybillEnd": end,
            "districtFirstKgPrices": {"Colombo": local_fee, "Kandy": "205.90"},
            "extraKgPrice": extra_fee,
        })["id"]

    cheaper = courier("Synthetic First Courier", "first", "100.25", "25.35", 1)
    fallback = courier("Synthetic Second Courier", "second", "105.10", "40.15", 10)
    store.put(SESSION_DOC, {
        "businessId": SHOP, "status": "active", "state": "choosing-payment", "language": "en",
        "tokenHash": chat.token_hash(TOKEN), "cart": [{"variantId": variant, "quantity": 2}],
        "customerDraft": CONTACT,
    })
    monkeypatch.setattr("app.initialize_firebase", Mock())
    monkeypatch.setattr("app.core.config.load_dotenv", Mock())
    monkeypatch.setattr(public, "get_firestore_client", lambda: store.client)
    monkeypatch.setattr(chat, "get_rtdb_reference", Mock(return_value=None))
    monkeypatch.setattr(chat, "sync_ai_failure_notification", Mock())
    monkeypatch.setattr(chat, "notify_seller_attention", Mock())
    monkeypatch.setattr(public_catalog_service, "_STORE_CACHE", {})
    monkeypatch.setattr("app.services.operations_service.dispatch_notification", Mock())
    monkeypatch.setattr("app.services.email_service.send_order_confirmation_email", Mock())
    monkeypatch.setattr("app.services.whatsapp_service.httpx.post", Mock(side_effect=AssertionError("Meta called")))
    provider = Mock(return_value=None)
    monkeypatch.setattr(ai_service, "request_ai_text", provider)
    sockets = Mock()
    with offline_sockets(sockets):
        app = create_app({"TESTING": True, "AI_PROVIDER": "none", "RATELIMIT_STORAGE_URI": "memory://"})
        yield app.test_client(), store, variant, cheaper, fallback
    sockets.assert_not_called()
    # The English payment choice may be sent through the existing classifier;
    # provider transport is mocked and no checkout identity/address can reach it.
    assert all(secret not in repr(provider.call_args_list) for secret in (
        CONTACT["name"], CONTACT["phoneNumber"], ADDRESS["line1"], "94700001234",
    ))


def say(client, message, **details):
    response = client.post(MESSAGES, headers={"X-Chat-Session-Token": TOKEN}, json={"message": message, **details})
    if response.status_code == 200:
        assert response.headers["Cache-Control"] == "no-store"
    return response.status_code, response.get_json()


def checkout_preview(client, store, courier):
    code, preview = say(client, "cash on delivery")
    assert (code, preview["action"], preview["state"]) == (200, "confirm-order", "awaiting-confirmation")
    assert "Synthetic First Courier: LKR 125.60" in preview["message"]
    assert "Total: LKR 276.62" in preview["message"]
    assert store.documents[SESSION_DOC]["customerDraft"]["confirmedAmounts"] == {
        "subtotalMinor": 15102, "deliveryFeeMinor": 12560, "courierId": courier,
    }
    return preview


def business_state(store):
    return deepcopy({key: document for key, document in store.documents.items() if key.startswith(BUSINESS)})


def assert_exact_order(store, order, courier, delivery, subtotal=15102, weight=1200):
    persisted = store.documents[f"{BUSINESS}/orders/{order['id']}"]
    assert persisted["courierId"] == courier
    assert persisted["totalWeightGrams"] == weight and persisted["taxTotalMinor"] == 0
    assert persisted["discountTotalMinor"] == 0
    assert persisted["customerSnapshot"]["name"] == CONTACT["name"]
    assert persisted["deliveryAddress"]["line1"] == ADDRESS["line1"]
    for source in (order, persisted):
        assert (source["subtotalMinor"], source["deliveryFeeMinor"], source["totalAmountMinor"]) == (
            subtotal, delivery, subtotal + delivery,
        )


def test_same_catalogue_quote_commits_exact_district_cents(checkout):
    client, store, variant, cheaper, _ = checkout
    checkout_preview(client, store, cheaper)
    code, done = say(client, "confirm order")
    assert (code, done["action"], done["state"]) == (200, "order-confirmed", "completed")
    assert "total: lkr 276.62" in done["message"].casefold()
    assert_exact_order(store, done["order"], cheaper, 12560)
    assert store.documents[f"{BUSINESS}/productVariants/{variant}"]["stockAvailable"] == 10


def test_courier_one_cent_rate_update_reprompts_before_any_checkout_writes(checkout):
    client, store, _, cheaper, _ = checkout
    checkout_preview(client, store, cheaper)
    courier_service.update_courier(store.client, SHOP, cheaper, {
        "districtFirstKgPrices": {"Colombo": "100.26", "Kandy": "205.90"},
    })
    before = business_state(store)
    code, changed = say(client, "confirm order")
    assert (code, changed["action"], changed["state"]) == (200, "confirm-order", "awaiting-confirmation")
    assert "Delivery: LKR 125.61" in changed["message"] and "Total: LKR 276.63" in changed["message"]
    assert business_state(store) == before
    code, done = say(client, "confirm order")
    assert (code, done["action"]) == (200, "order-confirmed")
    assert_exact_order(store, done["order"], cheaper, 12561)


def consume_waybill(store, variant, courier):
    # Normal seller order creation consumes the configured waybill at commit.
    return order_service.create_order(store.client, SHOP, "synthetic-seller", {
        "customerId": "buyer", "courierId": courier, "items": [{"variantId": variant, "quantity": 1}],
    })


def test_last_waybill_consumed_before_confirm_requotes_available_courier(checkout):
    client, store, variant, cheaper, fallback = checkout
    checkout_preview(client, store, cheaper)
    consume_waybill(store, variant, cheaper)
    assert store.documents[f"{BUSINESS}/couriers/{cheaper}"]["nextWaybillSequence"] == 2
    before = business_state(store)
    code, changed = say(client, "confirm order")
    assert (code, changed.get("action"), changed.get("state")) == (
        200, "confirm-order", "awaiting-confirmation",
    ), changed
    assert "Delivery: LKR 145.25" in changed["message"] and "Total: LKR 296.27" in changed["message"]
    assert "Courier: Synthetic Second Courier" in changed["message"]
    assert business_state(store) == before
    code, done = say(client, "confirm order")
    assert (code, done["action"]) == (200, "order-confirmed")
    assert_exact_order(store, done["order"], fallback, 14525)
    assert store.documents[f"{BUSINESS}/couriers/{cheaper}"]["nextWaybillSequence"] == 2
    assert store.documents[f"{BUSINESS}/productVariants/{variant}"]["stockAvailable"] == 9


def test_same_fee_alternate_courier_still_requires_explicit_confirmation(checkout):
    client, store, variant, cheaper, fallback = checkout
    checkout_preview(client, store, cheaper)
    courier_service.update_courier(store.client, SHOP, fallback, {
        "districtFirstKgPrices": {"Colombo": "100.25", "Kandy": "205.90"}, "extraKgPrice": "25.35",
    })
    consume_waybill(store, variant, cheaper)
    before = business_state(store)
    code, changed = say(client, "confirm order")
    assert (code, changed.get("action"), changed.get("state")) == (200, "confirm-order", "awaiting-confirmation")
    assert "Courier: Synthetic Second Courier" in changed["message"]
    assert "Total: LKR 276.62" in changed["message"]
    assert "order" not in changed
    assert business_state(store) == before
    assert store.documents[SESSION_DOC]["customerDraft"]["confirmedAmounts"] == {
        "subtotalMinor": 15102, "deliveryFeeMinor": 12560, "courierId": fallback,
    }
    code, ambiguous = say(client, "yes")
    assert (code, ambiguous["state"]) == (200, "awaiting-confirmation")
    assert business_state(store) == before
    code, done = say(client, "confirm order")
    assert (code, done["action"]) == (200, "order-confirmed")
    assert_exact_order(store, done["order"], fallback, 12560)


def test_existing_pre_upgrade_confirmation_refreshes_the_original_carrier(checkout):
    client, store, _, cheaper, _ = checkout
    checkout_preview(client, store, cheaper)
    session = deepcopy(store.documents[SESSION_DOC])
    del session["customerDraft"]["confirmedAmounts"]["courierId"]
    store.put(SESSION_DOC, session)
    before = business_state(store)
    code, refreshed = say(client, "confirm order")
    assert (code, refreshed.get("action"), refreshed.get("state")) == (200, "confirm-order", "awaiting-confirmation")
    assert "Courier: Synthetic First Courier" in refreshed["message"]
    assert "Total: LKR 276.62" in refreshed["message"]
    assert business_state(store) == before
    code, done = say(client, "confirm order")
    assert (code, done["action"]) == (200, "order-confirmed")
    assert_exact_order(store, done["order"], cheaper, 12560)


def exhaust_available_couriers(store, variant, cheaper, fallback):
    courier_service.update_courier(store.client, SHOP, fallback, {"waybillEnd": 1})
    consume_waybill(store, variant, cheaper)
    consume_waybill(store, variant, fallback)


@pytest.mark.parametrize("make_first_quote", [False, True])
def test_all_ranges_exhausted_leaves_cart_and_draft_unchanged(checkout, make_first_quote):
    client, store, variant, cheaper, fallback = checkout
    if make_first_quote:
        checkout_preview(client, store, cheaper)
    exhaust_available_couriers(store, variant, cheaper, fallback)
    before = business_state(store)
    prior_session = deepcopy(store.documents[SESSION_DOC])
    code, blocked = say(client, "confirm order" if make_first_quote else "cash on delivery")
    assert (code, blocked["state"]) == (200, prior_session["state"])
    assert blocked["action"] == "checkout-delivery-unavailable" and blocked["suggestions"] == []
    assert "customerDraft" not in blocked and "cart" not in blocked
    # A failed recheck is plain text in both checkout surfaces, not a new
    # Confirm/Pay card or menu where no quotable courier exists.
    assert format_reply(blocked, blocked["message"], "", "https://synthetic.example") == blocked["message"]
    assert "no order was placed" in blocked["message"].casefold()
    assert "LKR" not in blocked["message"] and "order" not in blocked
    assert business_state(store) == before
    saved = store.documents[SESSION_DOC]
    assert saved["cart"] == prior_session["cart"] and saved["customerDraft"] == prior_session["customerDraft"]
    assert "orderId" not in saved and "paymentReceiptDraft" not in saved


def place_form(client, variant, **extra):
    return client.post(MESSAGES.rsplit("/", 1)[0] + "/orders", headers={"X-Chat-Session-Token": TOKEN},
                       json={"customer": CONTACT, "items": [{"variantId": variant, "quantity": 2}], **extra})


@pytest.mark.parametrize(("condition", "status", "error"), [
    ("missing", 404, "courier_not_found"),
    ("inactive", 422, "invalid_courier"),
    ("exhausted", 409, "waybill_range_exhausted"),
])
def test_explicit_ineligible_carrier_is_never_silently_replaced(checkout, condition, status, error):
    client, store, variant, cheaper, _ = checkout
    chosen = cheaper
    if condition == "missing":
        chosen = "fictional-missing-courier"
    elif condition == "inactive":
        courier_service.update_courier(store.client, SHOP, cheaper, {"status": "inactive"})
    else:
        consume_waybill(store, variant, cheaper)
    before = business_state(store)
    response = place_form(client, variant, courierId=chosen)
    assert response.status_code == status, response.get_json()
    assert response.get_json()["error"]["code"] == error
    assert business_state(store) == before
    assert "orderId" not in store.documents[SESSION_DOC]


def test_direct_checkout_does_not_create_new_contact_when_all_ranges_exhausted(checkout):
    client, store, variant, cheaper, fallback = checkout
    exhaust_available_couriers(store, variant, cheaper, fallback)
    before = business_state(store)
    response = place_form(client, variant, customer={**CONTACT, "phoneNumber": "0700005678"})
    assert response.status_code == 422 and response.get_json()["error"]["code"] == "courier_required"
    assert "No order was placed" in response.get_json()["error"]["message"]
    assert business_state(store) == before
    assert "orderId" not in store.documents[SESSION_DOC]


@pytest.mark.parametrize("change", ["guest-quantity", "seller-weight"])
def test_ordinary_quantity_and_weight_changes_refresh_the_exact_weight_band(checkout, change):
    client, store, variant, cheaper, _ = checkout
    checkout_preview(client, store, cheaper)
    details = {}
    if change == "guest-quantity":
        details = {"cart": [{"variantId": variant, "quantity": 1}]}
        subtotal, weight, total_text = 7551, 600, "175.76"
    else:
        product_id = store.documents[f"{BUSINESS}/productVariants/{variant}"]["productId"]
        update_product(store.client, SHOP, product_id, {"weightKg": "0.500"})
        subtotal, weight, total_text = 15102, 1000, "251.27"
    before = business_state(store)
    code, changed = say(client, "confirm order", **details)
    assert (code, changed.get("action"), changed.get("state")) == (200, "confirm-order", "awaiting-confirmation")
    assert "Delivery: LKR 100.25" in changed["message"] and f"Total: LKR {total_text}" in changed["message"]
    assert business_state(store) == before
    code, done = say(client, "confirm order")
    assert (code, done["action"]) == (200, "order-confirmed")
    assert_exact_order(store, done["order"], cheaper, 10025, subtotal=subtotal, weight=weight)


def test_explicit_available_courier_is_not_overridden_by_the_cheaper_one(checkout):
    client, store, variant, _, fallback = checkout
    reply = place_form(client, variant, courierId=fallback)
    assert reply.status_code == 201
    assert_exact_order(store, reply.get_json()["order"], fallback, 14525)


def test_transaction_rechecks_last_waybill_race_without_creating_a_partial_order(checkout):
    client, store, _, cheaper, fallback = checkout
    checkout_preview(client, store, cheaper)
    courier_doc = f"{BUSINESS}/couriers/{cheaper}"
    rpc = store.client._firestore_api_internal
    normal_commit = rpc.commit.side_effect
    fired = []

    def commit(request, **kwargs):
        if (request["transaction"] and not fired
                and any(f"/documents/{BUSINESS}/orders/" in write.update.name for write in request["writes"])):
            fired.append(True)
            # Another transaction has just used the sole waybill. Force the
            # real SDK retry to observe the advanced pointer and abort safely.
            store.before_commit = lambda db: db.put(
                courier_doc, {**db.documents[courier_doc], "nextWaybillSequence": 2},
            )
        return normal_commit(request, **kwargs)

    rpc.commit.side_effect = commit
    before = business_state(store)
    prior_draft = deepcopy(store.documents[SESSION_DOC]["customerDraft"])
    code, blocked = say(client, "confirm order")
    assert fired and (code, blocked["state"]) == (200, "awaiting-confirmation")
    assert "No order was placed." in blocked["message"]
    after = business_state(store)
    assert after.pop(courier_doc)["nextWaybillSequence"] == 2
    before.pop(courier_doc)
    assert before == after
    assert store.documents[SESSION_DOC]["customerDraft"] == prior_draft
    code, changed = say(client, "confirm order")
    assert (code, changed["state"]) == (200, "awaiting-confirmation")
    assert "Synthetic Second Courier" in changed["message"]
    code, done = say(client, "confirm order")
    assert (code, done["action"]) == (200, "order-confirmed")
    assert_exact_order(store, done["order"], fallback, 14525)


@pytest.mark.parametrize("channel", ["whatsapp", "messenger"])
def test_signed_exhausted_quote_reply_supersedes_the_old_confirmation_menu(pilot, monkeypatch, channel):
    app, store, sent = pilot
    client = app.test_client()
    monkeypatch.setattr(chat, "session_catalog", lambda *_: {
        "business": {"name": "Synthetic Meta Store"}, "products": catalogue(),
    })
    monkeypatch.setattr(chat, "recommend_couriers", lambda *_: [{
        "courier": {"id": "fictional-exhausted", "nextWaybillSequence": 2, "waybillEnd": 1},
        "deliveryFeeMinor": 12560, "score": 90.0,
    }])
    provider = Mock(return_value=None)
    monkeypatch.setattr(ai_service, "request_ai_text", provider)

    def receive(key, text, *, tap=None):
        if channel == "messenger":
            body = {"text": text}
            if tap:
                body["quick_reply"] = {"payload": tap}
            return messenger_event(client, monkeypatch, key, body)
        interactive = {"type": "button_reply", "button_reply": {"id": tap, "title": text}} if tap else None
        return webhook(client, message_id=key, text=text, interactive=interactive)

    sockets = Mock()
    with offline_sockets(sockets):
        assert receive("fictional-signed-en-choice", "English").status_code == 200
        sender, = [path for path in store.documents
                   if path.startswith(f"{channel}Conversations/") and path.count("/") == 1]
        sender_data = store.documents[sender]
        path = f"publicChatSessions/{sender_data['sessionId']}"
        draft = {**CONTACT, "paymentChoice": "cod",
                 "confirmedAmounts": {"subtotalMinor": 450000, "deliveryFeeMinor": 12560,
                                      "courierId": "fictional-exhausted"}}
        cart = [{"variantId": "v-buds", "quantity": 1}]
        store.put(path, {**store.documents[path], "state": "awaiting-confirmation", "cart": cart,
                         "customerDraft": draft})
        store.put(sender, {**sender_data, "menu": {"stale-confirm": {"text": "confirm order"}},
                           "menuExpiresAt": datetime.now(timezone.utc) + timedelta(minutes=10)})
        before = deepcopy({key: row for key, row in store.documents.items() if key.startswith("businesses/")})
        sent.reset_mock()
        reply = receive("fictional-signed-exhausted", "Confirm order", tap="stale-confirm")
        assert reply.status_code == 200
        payload = sent.call_args.kwargs["json"]
        if channel == "messenger":
            assert "quick_replies" not in payload["message"]
            text = payload["message"]["text"]
        else:
            assert payload["type"] == "text" and "interactive" not in payload
            text = payload["text"]["body"]
        assert "No order was placed." in text and "LKR" not in text
        assert store.documents[sender]["menu"] == {} and store.documents[sender]["menuExpiresAt"] is None
        retained = store.documents[path]
        assert retained["state"] == "awaiting-confirmation" and retained["cart"] == cart
        assert retained["customerDraft"] == draft and not retained.get("orderId")
        assert {key: row for key, row in store.documents.items() if key.startswith("businesses/")} == before
    sockets.assert_not_called()
    assert all(secret not in repr(provider.call_args_list) for secret in (
        CONTACT["name"], CONTACT["phoneNumber"], ADDRESS["line1"],
    ))
