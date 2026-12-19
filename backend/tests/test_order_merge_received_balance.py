"""A changed freight quote must not produce a negative collection after merge."""
from copy import deepcopy

import pytest

from app.api import couriers
from app.services import email_service, operations_service
from test_guest_checkout_courier_availability import ADDRESS, BUSINESS, SESSION_DOC, checkout, say
from test_seller_create_order_receipt_scope import ACTOR, HEADERS, URL, fake_seller

from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

from app.api import orders as seller_orders
from app.core.errors import ApiError
from app.services import courier_service, order_service, public_chat_service as chat
from app.services.checkout_quote_revision import new_checkout_quote
from app.services.product_service import create_product
from test_meta_read_only_guards import channel_chat, _reply_text  # noqa: F401
from test_whatsapp_pilot import pilot  # noqa: F401


AMOUNTS = (
    "subtotalMinor", "discountTotalMinor", "deliveryFeeMinor", "totalAmountMinor",
    "paidAmountMinor", "balanceAmountMinor", "depositAmountMinor", "totalWeightGrams",
)


def quote_now(client, courier, grams):
    response = client.post(f"/api/v1/{BUSINESS}/couriers/recommend", headers=HEADERS, json={
        "totalWeightGrams": grams, "district": "Colombo",
    })
    assert response.status_code == 200, response.json
    return next(row["deliveryFeeMinor"] for row in response.json["recommendations"] if row["courier"]["id"] == courier)


def change_rate(client, courier, amount):
    response = client.patch(f"/api/v1/{BUSINESS}/couriers/{courier}", headers=HEADERS, json={
        "districtFirstKgPrices": {"Colombo": amount, "Kandy": "205.90"},
    })
    assert response.status_code == 200, response.json
    assert response.json["courier"]["status"] == "active"


def make_order(client, store, variant, courier, *, method, paid, fee, guarded=True, business=BUSINESS):
    data = {"customerId": "buyer", "courierId": courier, "deliveryAddress": ADDRESS,
            "items": [{"variantId": variant, "quantity": 1}], "paymentMethod": method, "paymentPending": False}
    if paid and guarded:
        store.put(business, {**store.documents[business], "currency": "LKR"})
        current = store.documents[f"{business}/productVariants/{variant}"]
        data["staffPaymentReview"] = {
            "currency": "LKR", "district": "Colombo", "courierId": courier,
            "lines": [{"variantId": variant, "productId": current["productId"], "quantity": 1,
                       "unitPriceMinor": 7551, "unitWeightGrams": 600}],
            "subtotalMinor": 7551, "discountMinor": 1337, "deliveryFeeMinor": fee,
            "taxMinor": 0, "totalMinor": 7551 - 1337 + fee, "receivedMinor": paid,
        }
    else:
        data["discountAmount"] = "13.37"
        if method == "deposit":
            data["depositAmount"] = f"{paid // 100}.{paid % 100:02d}"
    url = f"/api/v1/{business}/orders"
    response = client.post(f"{url}/reviewed-payment" if paid and guarded else url, headers=HEADERS, json=data)
    assert response.status_code == 201, response.json
    return response.json["order"]


def stored_order(client, order_id):
    response = client.get(f"{URL}/{order_id}", headers=HEADERS)
    assert response.status_code == 200, response.json
    return response.json["order"]


def actual_merge_offer(client, store, order_id, variant):
    store.put(SESSION_DOC, {**store.documents[SESSION_DOC], "orderId": order_id,
        "orderIds": [order_id], "state": "browsing", "customerDraft": {},
        "cart": [{"variantId": variant, "quantity": 1}]})
    response, offer = say(client, "that is everything")
    assert (response, offer["action"], offer["state"]) == (200, "choose-order-merge", "choosing-order-merge"), offer
    return offer


@pytest.mark.parametrize(("scenario", "mode", "paid", "first_rate", "new_rate", "original", "final_fee", "final_total", "expected_balance"), [
    ("cod-rising-rate", "cod", 0, "100.25", "110.26", 16239, 13561, 27326, 27326),
    ("deposit-rising-rate", "deposit", 3717, "100.25", "110.26", 16239, 13561, 27326, 23609),
    ("deposit-rate-fall-remains-partly-due", "deposit", 3717, "220.45", "22.23", 28259, 4758, 18523, 14806),
    ("deposit-one-cent-still-due", "deposit", 18522, "220.45", "22.23", 28259, 4758, 18523, 1),
    ("deposit-exactly-covers-new-total", "deposit", 18523, "220.45", "22.23", 28259, 4758, 18523, 0),
])
def test_ordinary_merge_keeps_positive_or_exact_zero_payment_arithmetic(fake_seller, monkeypatch, scenario, mode, paid, first_rate, new_rate,
                                         original, final_fee, final_total, expected_balance):
    client, store, variant, courier, asset_upload = fake_seller
    monkeypatch.setattr(couriers, "get_firestore_client", lambda: store.client)
    change_rate(client, courier, first_rate)
    fee_before = quote_now(client, courier, 600)
    order = make_order(client, store, variant, courier, method=mode, paid=paid, fee=fee_before)
    assert tuple(order[k] for k in AMOUNTS) == (7551, 1337, fee_before, original, paid, original - paid, paid, 600)
    actual_merge_offer(client, store, order["id"], variant)
    change_rate(client, courier, new_rate)
    assert quote_now(client, courier, 1200) == final_fee
    initial_dispatch = operations_service.dispatch_notification.call_count
    initial_email = email_service.send_order_confirmation_email.call_count
    initial_customer = deepcopy(store.documents[f"{BUSINESS}/customers/buyer"])
    initial_orders = {key for key in store.documents if key.startswith(f"{BUSINESS}/orders/") and key.count("/") == 3}
    code, merged = say(client, "add to my order")
    assert (code, merged["action"], merged["state"]) == (200, "show-order-info", "completed"), merged
    saved = stored_order(client, order["id"])
    assert tuple(saved[k] for k in AMOUNTS) == (15102, 1337, final_fee, final_total, paid, expected_balance, paid, 1200)
    assert saved["paymentStatus"] == ("paid" if expected_balance <= 0 else "partially-paid" if paid else "unpaid")
    assert saved["paymentMethod"] == mode and saved["courierId"] == courier
    assert saved["waybillNumber"] == order["waybillNumber"] and saved["fulfilmentStatus"] == "needs-confirmation"
    assert saved["items"][0]["quantity"] == 2 and saved["taxTotalMinor"] == 0
    assert (saved.get("paymentReceipts") or []) == (order.get("paymentReceipts") or [])
    assert store.documents[f"{BUSINESS}/customers/buyer"] == initial_customer
    assert {key for key in store.documents if key.startswith(f"{BUSINESS}/orders/") and key.count("/") == 3} == initial_orders
    impact = store.documents[f"{BUSINESS}/productVariants/{variant}"]
    assert (impact["stockAvailable"], impact["stockReserved"]) == (10, 2)
    assert operations_service.dispatch_notification.call_count == initial_dispatch
    assert email_service.send_order_confirmation_email.call_count == initial_email
    asset_upload.assert_not_called()
def test_terminal_record_keeps_total_and_no_merge_after_ordinary_delivery(fake_seller, monkeypatch):
    client, store, variant, courier, upload = fake_seller
    monkeypatch.setattr(couriers, "get_firestore_client", lambda: store.client)
    order = make_order(client, store, variant, courier, method="cod", paid=0, fee=10025)
    actual_merge_offer(client, store, order["id"], variant)
    for status in ("confirmed", "packed", "shipped", "delivered"):
        update = client.patch(f"{URL}/{order['id']}/status", headers=HEADERS, json={"status": status})
        assert update.status_code == 200, update.json
    change_rate(client, courier, "22.23")
    before = stored_order(client, order["id"])
    inventory = deepcopy(store.documents[f"{BUSINESS}/productVariants/{variant}"])
    code, declined = say(client, "add to my order")
    assert (code, declined["action"], declined["state"]) == (200, "collect-name", "collecting-name")
    assert before == stored_order(client, order["id"])
    assert inventory == store.documents[f"{BUSINESS}/productVariants/{variant}"]
    upload.assert_not_called()


PROTECTED_CHECKOUT = (
    "state", "status", "cart", "customerDraft", "checkoutQuote", "orderId", "orderIds",
    "paymentReceiptDraft", "confirmedAmounts", "replyLocale", "recentTurns", "whatsappPendingHandoff",
)


def checkout_fields(store, path):
    current = store.documents[path]
    return {key: deepcopy(current.get(key)) for key in PROTECTED_CHECKOUT}


def business_fields(store, business=BUSINESS):
    return (
        {key: deepcopy(row) for key, row in store.documents.items() if key.startswith(f"{business}/")},
        {key: version for key, version in store.versions.items() if key.startswith(f"{business}/")},
    )


@pytest.mark.parametrize(("mode", "paid", "guarded"), [
    ("deposit", 24074, True), ("deposit", 18524, True),
    ("deposit", 24074, False), ("paid", 28259, False),
])
def test_web_rejects_a_negative_collection_without_order_checkout_or_payment_writes(fake_seller, monkeypatch, mode, paid, guarded):
    client, store, variant, courier, upload = fake_seller
    monkeypatch.setattr(couriers, "get_firestore_client", lambda: store.client)
    change_rate(client, courier, "220.45")
    order = make_order(client, store, variant, courier, method=mode, paid=paid, fee=22045, guarded=guarded)
    actual_merge_offer(client, store, order["id"], variant)
    existing = store.documents[SESSION_DOC]
    store.put(SESSION_DOC, {**existing, "checkoutQuote": new_checkout_quote(existing["cart"]),
        "customerDraft": {"name": "Synthetic existing draft"},
        "paymentReceiptDraft": {"orderId": order["id"], "fixtureOnly": True},
        "whatsappPendingHandoff": {"fixtureOnly": "do not clear"}})
    change_rate(client, courier, "22.23")
    before = business_fields(store)
    state = checkout_fields(store, SESSION_DOC)
    handoff = Mock()
    monkeypatch.setattr(chat, "notify_seller_attention", handoff)
    prior_dispatch = operations_service.dispatch_notification.call_count
    prior_email = email_service.send_order_confirmation_email.call_count
    status, response = say(client, "add to my order")
    assert (status, response["action"], response["state"], response["readOnlyMenu"]) == (
        200, "conversation", "choosing-order-merge", True,
    )
    assert "original order hasn’t changed" in response["message"] and "check with the seller" in response["message"]
    assert not ({"order", "offerSeller", "handoffOfferId", "checkoutQuoteInvalidated",
                 "cart", "customerDraft"} & response.keys())
    for private_word in (order["orderNumber"], order["waybillNumber"], "LKR", "Synthetic existing draft"):
        assert private_word not in response["message"]
    assert checkout_fields(store, SESSION_DOC) == state
    assert business_fields(store) == before
    assert stored_order(client, order["id"]) == order
    assert operations_service.dispatch_notification.call_count == prior_dispatch
    assert email_service.send_order_confirmation_email.call_count == prior_email
    handoff.assert_not_called()
    upload.assert_not_called()


def test_retry_recomputes_the_current_rate_before_committing_any_merge_updates(fake_seller, monkeypatch):
    client, store, variant, courier, upload = fake_seller
    monkeypatch.setattr(couriers, "get_firestore_client", lambda: store.client)
    change_rate(client, courier, "220.45")
    order = make_order(client, store, variant, courier, method="deposit", paid=24074, fee=22045)
    before_attempt = store.attempts
    competitor = {}

    def later_authorized_rate_change(_db):
        change_rate(client, courier, "22.23")
        competitor["storage"] = business_fields(store)
        competitor["commits"] = store.commits

    store.before_commit = later_authorized_rate_change
    with pytest.raises(ApiError) as refused:
        order_service.add_items_to_order(store.client, BUSINESS.split("/")[-1], order["id"], ACTOR,
                                        [{"variantId": variant, "quantity": 1}])
    assert refused.value.code == order_service.ORDER_MERGE_TOTAL_BELOW_PAID
    assert refused.value.status_code == 409
    assert store.attempts >= before_attempt + 2
    assert competitor["storage"] == business_fields(store) and competitor["commits"] == store.commits
    assert stored_order(client, order["id"]) == order
    upload.assert_not_called()


def signed_order_fixture(channel_chat, pilot, monkeypatch, *, paid, linked=True, locale="en"):
    channel, store, sent, receive, session_path = channel_chat
    application, *_ = pilot
    business = "businesses/pilot"
    store.put(business, {**store.documents[business], "currency": "LKR", "status": "active"})
    store.put(f"{business}/members/{ACTOR}", {"role": "owner", "status": "active"})
    store.put(f"{business}/customers/buyer", {"name": "Synthetic Meta buyer", "normalizedPhone": "94700005555",
        "defaultAddress": ADDRESS, "status": "active"})
    for module in (couriers, seller_orders):
        monkeypatch.setattr(module, "get_firestore_client", lambda:store.client)
    monkeypatch.setattr("app.core.authorization.get_firestore_client", lambda:store.client)
    monkeypatch.setattr("app.core.auth.firebase_auth.verify_id_token", lambda *_a, **_kw:{"uid":ACTOR})
    monkeypatch.setattr(seller_orders, "bump_analytics_version", Mock())
    notify, email, handoff = Mock(), Mock(), Mock()
    monkeypatch.setattr(operations_service, "dispatch_notification", notify)
    monkeypatch.setattr(email_service, "send_order_confirmation_email", email)
    monkeypatch.setattr(chat, "notify_seller_attention", handoff)
    client = application.test_client()
    product = create_product(store.client, "pilot", ACTOR, {"name":"Fictional request parcel",
        "sellingPrice":"75.51", "costPrice":"36.20", "weightKg":"0.600",
        "variants":[{"sku":"SYNTH-MERGE-PARCEL", "barcode":"SYNTH-MERGE-PARCEL", "stock":10}]})
    variant = product["variantSummaries"][0]["id"]
    courier = courier_service.create_courier(store.client, "pilot", {
        "name":"Fictional service", "code":"FIC", "districtFirstKgPrices":{"Colombo":"220.45"},
        "extraKgPrice":"25.35", "waybillStart":1, "waybillEnd":12,
    })["id"]
    order = make_order(client, store, variant, courier, method="deposit", paid=paid, fee=22045,
                       guarded=False, business=business)
    change = client.patch(f"/api/v1/{business}/couriers/{courier}", headers=HEADERS, json={
        "districtFirstKgPrices": {"Colombo":"22.23"}})
    assert change.status_code == 200, change.json
    monkeypatch.setattr(chat, "add_items_to_order", order_service.add_items_to_order)
    monkeypatch.setattr(chat, "session_catalog", lambda *_:{
        "business":{"name":"Fictional Meta shop", "currency":"LKR"},
        "products":[{"id":product["id"], "name":"Fictional request parcel", "sellingPriceMinor":7551,
                     "availableStock":9, "weightGrams":600, "variants":[{"id":variant, "availableStock":9,
                     "sellingPriceMinor":7551, "weightGrams":600, "size":""}]}],
    })
    store.put(session_path, {**store.documents[session_path], "status":"active", "state":"choosing-order-merge",
        "language":locale, "replyLocale":locale, "orderId":order["id"] if linked else "",
        "orderIds":[order["id"]] if linked else [], "recentTurns": [],
        "cart":[{"variantId":variant,"quantity":1}], "customerDraft":{"name":"Existing fictional draft"}})
    sender_path, = [p for p in store.documents if p.startswith(f"{channel}Conversations/") and p.count("/") == 1]
    menu = {"fixture-current-merge-button":{"text":"add to my order"}}
    expiry = datetime.now(timezone.utc) + timedelta(minutes=5)
    store.put(sender_path, {**store.documents[sender_path], "menu":menu, "menuExpiresAt":expiry})
    notify.reset_mock()
    email.reset_mock()
    sent.reset_mock()
    return channel, store, sent, receive, session_path, sender_path, menu, expiry, order, (notify, email, handoff)


@pytest.mark.parametrize(("locale", "unchanged"), [
    ("en", "original order hasn’t changed"),
    ("si", "මුල් ඇණවුම වෙනස් කරලා නැහැ"),
    ("si-Latn", "mul order eka wenas wela na"),
    ("ta", "அசல் ஆர்டர் மாறவில்லை"),
])
def test_signed_shopper_refusal_is_local_and_preserves_active_menu_and_order(channel_chat, pilot, monkeypatch, locale, unchanged):
    channel, store, sent, receive, path, sender, menu, expiry, order, notifications = signed_order_fixture(
        channel_chat, pilot, monkeypatch, paid=24074, locale=locale)
    before, session = business_fields(store, "businesses/pilot"), checkout_fields(store, path)
    receive("fictional-confirm-overpaid-merge", "add to my order")
    reply = _reply_text(channel, sent)
    assert unchanged in reply
    assert all(word not in reply for word in (order["orderNumber"], order["waybillNumber"], "LKR", "Existing fictional draft"))
    assert checkout_fields(store, path) == session
    assert business_fields(store, "businesses/pilot") == before
    assert store.documents[sender]["menu"] == menu and store.documents[sender]["menuExpiresAt"] == expiry
    for notification in notifications:
        notification.assert_not_called()


def test_signed_existing_deposit_may_merge_to_exactly_paid(channel_chat, pilot, monkeypatch):
    channel, store, sent, receive, path, _, _, _, order, notifications = signed_order_fixture(
        channel_chat, pilot, monkeypatch, paid=18523)
    receive("fictional-confirm-zero-balance-merge", "add to my order")
    saved = store.documents[f"businesses/pilot/orders/{order['id']}"]
    assert (saved["totalAmountMinor"], saved["paidAmountMinor"], saved["balanceAmountMinor"], saved["paymentStatus"]) == (
        18523, 18523, 0, "paid",
    )
    assert store.documents[path]["state"] == "completed"
    assert saved["items"][0]["quantity"] == 2 and sent.call_count >= 1
    for notification in notifications:
        notification.assert_not_called()


def test_signed_unlinked_shopper_cannot_receive_another_orders_balance_or_change_it(channel_chat, pilot, monkeypatch):
    channel, store, sent, receive, _, _, _, _, other, notifications = signed_order_fixture(
        channel_chat, pilot, monkeypatch, paid=24074, linked=False)
    before = business_fields(store, "businesses/pilot")
    receive("fictional-unlinked-normal-request", "add to my order")
    reply = _reply_text(channel, sent)
    assert not any(secret in reply for secret in ("original order hasn’t changed", other["orderNumber"],
                                                  other["waybillNumber"], "LKR", "240.74", "55.51"))
    assert business_fields(store, "businesses/pilot") == before
    for notification in notifications:
        notification.assert_not_called()
