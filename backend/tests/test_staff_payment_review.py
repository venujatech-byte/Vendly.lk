"""Attempt only normal seller orders in real local Flask with synthetic stored data."""
from copy import deepcopy

import pytest

from app.api import couriers, customers, orders, products
from app.core.errors import ApiError
from app.services import email_service, operations_service, order_service
from app.services.product_service import create_product
from test_guest_checkout_courier_availability import BUSINESS, SHOP, ADDRESS, checkout  # noqa: F401
from test_seller_create_order_receipt_scope import ACTOR, HEADERS, IMAGE, URL, fake_seller  # noqa: F401

REVIEW_URL = f"{URL}/reviewed-payment"


@pytest.fixture
def reviewed(fake_seller, monkeypatch):
    client, store, variant_id, courier, upload = fake_seller
    store.put(BUSINESS, {**store.documents[BUSINESS], "currency": "LKR"})
    for module in (couriers, customers, products):
        monkeypatch.setattr(module, "get_firestore_client", lambda: store.client)
    monkeypatch.setattr(products, "bump_analytics_version", lambda *_: None)
    variant = store.documents[f"{BUSINESS}/productVariants/{variant_id}"]
    reply = client.post(f"/api/v1/{BUSINESS}/couriers/recommend", headers=HEADERS,
                        json={"totalWeightGrams": 1200, "district": "Colombo"})
    assert reply.status_code == 200, reply.json
    fee = next(x["deliveryFeeMinor"] for x in reply.json["recommendations"] if x["courier"]["id"] == courier)
    assert fee == 12560
    review = {
        "currency": "LKR", "district": "Colombo", "courierId": courier,
        "lines": [{"variantId": variant_id, "productId": variant["productId"], "quantity": 2,
                   "unitPriceMinor": 7551, "unitWeightGrams": 600}],
        "subtotalMinor": 15102, "deliveryFeeMinor": fee,
        "discountMinor": 113, "taxMinor": 0, "totalMinor": 27549, "receivedMinor": 27549,
    }
    body = {"staffOrderOutcome": "receipt-v1", "customerId": "buyer", "deliveryAddress": ADDRESS,
            "courierId": courier, "paymentMethod": "paid", "paymentPending": False,
            "items": [{"variantId": variant_id, "quantity": 2}], "staffPaymentReview": review,
            "source": "dashboard", "receiptImage": IMAGE}
    return client, store, upload, body


def assert_no_sale(store, upload, before, versions, commits):
    assert store.documents == before and store.versions == versions and store.commits == commits
    upload.assert_not_called()
    orders.bump_analytics_version.assert_not_called()
    operations_service.dispatch_notification.assert_not_called()
    email_service.send_order_confirmation_email.assert_not_called()


def state(store):
    return deepcopy(store.documents), deepcopy(store.versions), store.commits


def increase_rate(client, courier):
    result = client.patch(f"/api/v1/{BUSINESS}/couriers/{courier}", headers=HEADERS, json={
        "districtFirstKgPrices": {"Colombo": "110.26", "Kandy": "205.90"},
    })
    assert result.status_code == 200, result.json


def test_rate_drift_is_read_only_and_only_a_fresh_explicit_review_records_exact_cents(reviewed):
    client, store, upload, body = reviewed
    increase_rate(client, body["courierId"])
    before = state(store)
    reply = client.post(REVIEW_URL, headers=HEADERS, json=body)
    assert reply.status_code == 409 and reply.headers["Cache-Control"] == "no-store", reply.json
    error = reply.json["error"]
    assert error["code"] == "staff_payment_review_changed"
    details = error["details"]
    assert details["staffOrderRejected"] is True
    review = details["currentReview"]
    assert (review["deliveryFeeMinor"], review["totalMinor"]) == (13561, 28550)
    assert "receivedMinor" not in review and "customerId" not in review and IMAGE not in reply.get_data(as_text=True)
    assert_no_sale(store, upload, *before)
    # A new explicit review can declare the old 275.49 as a deposit, not 285.50 paid.
    second = client.post(REVIEW_URL, headers=HEADERS, json={
        **body, "paymentMethod": "deposit",
        "staffPaymentReview": {**review, "receivedMinor": 27549},
    })
    assert second.status_code == 201, second.json
    assert second.json["receiptAttachment"] == {"status": "attached"}
    order = second.json["order"]
    assert (order["totalAmountMinor"], order["paidAmountMinor"], order["depositAmountMinor"],
            order["balanceAmountMinor"], order["paymentReceipts"][0]["amountMinor"]) == (28550, 27549, 27549, 1001, 27549)
    assert len([p for p in store.documents if p.startswith(f"{BUSINESS}/orders/") and p.count("/") == 3]) == 1
    upload.assert_called_once()
    operations_service.dispatch_notification.assert_called_once()


def test_rate_changed_during_first_commit_is_rechecked_on_authentic_sdk_retry(reviewed):
    client, store, upload, body = reviewed
    committed = {}
    before_attempts = store.attempts

    def competing_rate_change(_):
        increase_rate(client, body["courierId"])
        committed["state"] = state(store)

    store.before_commit = competing_rate_change
    reply = client.post(REVIEW_URL, headers=HEADERS, json=body)
    assert (reply.status_code, reply.json["error"]["code"]) == (409, "staff_payment_review_changed"), reply.json
    assert store.attempts >= before_attempts + 2
    assert_no_sale(store, upload, *committed["state"])


@pytest.mark.parametrize("mode", ["paid", "deposit"])
@pytest.mark.parametrize("receipt", ["attached", "not-attached", "unconfirmed", "not-requested"])
def test_reviewed_route_keeps_positive_exact_cents_and_same_private_receipt_outcomes(reviewed, monkeypatch, mode, receipt):
    client, store, upload, body = reviewed
    received = 27549 if mode == "paid" else 3737
    body["paymentMethod"] = mode
    body["staffPaymentReview"]["receivedMinor"] = received
    if receipt == "not-attached":
        body["receiptImage"] = "synthetic invalid image"
    elif receipt == "not-requested":
        body.pop("receiptImage")
    elif receipt == "unconfirmed":
        monkeypatch.setattr(orders, "attach_order_payment_receipt",
                            lambda *_a, **_kw: (_ for _ in ()).throw(ApiError("unknown_attachment", "unavailable", 503)))
    response = client.post(REVIEW_URL, headers=HEADERS, json=body)
    assert response.status_code == 201 and response.headers["Cache-Control"] == "no-store", response.json
    order = response.json["order"]
    saved = store.documents[f"{BUSINESS}/orders/{order['id']}"]
    assert response.json["receiptAttachment"] == {"status": receipt}
    assert saved["paidAmountMinor"] == received and saved["totalAmountMinor"] == 27549
    assert saved["balanceAmountMinor"] == 27549 - received
    assert saved["depositAmountMinor"] == (received if mode == "deposit" else 0)
    assert IMAGE not in response.get_data(as_text=True)
    assert upload.call_count == (1 if receipt in {"attached", "unconfirmed"} else 0)


@pytest.mark.parametrize(("field", "value"), [
    ("receivedMinor", 0), ("receivedMinor", True), ("receivedMinor", 0.5), ("receivedMinor", "27549"),
    ("receivedMinor", 27548), ("receivedMinor", 27550), ("receivedMinor", 2**53),
    ("totalMinor", 27550), ("discountMinor", -1), ("deliveryFeeMinor", 12560.5),
    ("courierId", "other-same-rate-courier"), ("currency", "USD"),
])
def test_malformed_or_disagreeing_expected_cents_never_apply_payment(reviewed, field, value):
    client, store, upload, body = reviewed
    body["staffPaymentReview"][field] = value
    before = state(store)
    reply = client.post(REVIEW_URL, headers=HEADERS, json=body)
    assert (reply.status_code, reply.json["error"]["code"]) == (422, "invalid_staff_payment_review"), reply.json
    assert reply.json["error"]["details"]["staffOrderRejected"]
    assert_no_sale(store, upload, *before)


@pytest.mark.parametrize(("field", "value"), [
    ("staffPaymentReview", None), ("paymentMethod", "cod"), ("paymentMethod", "deposit"),
    ("paymentPending", True), ("depositAmount", 275.49), ("discountAmount", 1.13),
])
def test_new_route_never_falls_back_or_uses_a_second_decimal_amount(reviewed, field, value):
    client, store, upload, body = reviewed
    body[field] = value
    before = state(store)
    reply = client.post(REVIEW_URL, headers=HEADERS, json=body)
    assert (reply.status_code, reply.json["error"]["code"]) == (422, "invalid_staff_payment_review"), reply.json
    assert_no_sale(store, upload, *before)


@pytest.mark.parametrize("change", ["other-district", "weight-with-same-fee", "offsetting-line-prices"])
def test_matching_aggregate_does_not_authorize_a_changed_shown_cart_or_district(reviewed, change):
    client, store, upload, body = reviewed
    review = body["staffPaymentReview"]
    line = review["lines"][0]
    if change == "other-district":
        # The previously displayed financial numbers are possible in both places.
        result = client.patch(f"/api/v1/{BUSINESS}/couriers/{body['courierId']}", headers=HEADERS, json={
            "districtFirstKgPrices": {"Colombo": "100.25", "Kandy": "100.25"},
        })
        assert result.status_code == 200, result.json
        body["deliveryAddress"] = {**ADDRESS, "district": "Kandy"}
    elif change == "weight-with-same-fee":
        result = client.patch(f"/api/v1/{BUSINESS}/products/{line['productId']}", headers=HEADERS, json={"weightKg": "0.601"})
        assert result.status_code == 200, result.json
    else:
        other = create_product(store.client, SHOP, ACTOR, {"name": "Fictional padded parcel",
            "sellingPrice": "36.60", "costPrice": "23.30", "weightKg": "0.600",
            "variants": [{"sku": "FIXTURE-DIFFERENT", "barcode": "FIXTURE-DIFFERENT", "stock": 8}],
        })
        other_variant = other["variantSummaries"][0]["id"]
        line["quantity"] = 1
        other_line = {**line, "productId": other["id"], "variantId": other_variant, "unitPriceMinor": 3660}
        review["lines"].append(other_line)
        body["items"] = [{"variantId": row["variantId"], "quantity": 1} for row in review["lines"]]
        review["subtotalMinor"] = 11211
        review["totalMinor"] = review["receivedMinor"] = 23658
        for pid, price in ((line["productId"], "75.52"), (other["id"], "36.59")):
            result = client.patch(f"/api/v1/{BUSINESS}/products/{pid}", headers=HEADERS, json={"sellingPrice": price})
            assert result.status_code == 200, result.json
    before = state(store)
    reply = client.post(REVIEW_URL, headers=HEADERS, json=body)
    assert (reply.status_code, reply.json["error"]["code"]) == (409, "staff_payment_review_changed"), reply.json
    current = reply.json["error"]["details"]["currentReview"]
    assert current["totalMinor"] == review["totalMinor"]
    assert current["deliveryFeeMinor"] == review["deliveryFeeMinor"]
    assert_no_sale(store, upload, *before)


@pytest.mark.parametrize("actor", ["outsider", "read-only", "member-revoked-during-commit"])
def test_staff_authority_stays_scoped_to_current_own_tenant(reviewed, actor):
    client, store, upload, body = reviewed
    headers = HEADERS if actor == "member-revoked-during-commit" else {"Authorization": f"Bearer {actor}"}
    if actor == "read-only":
        store.put(f"{BUSINESS}/members/{actor}", {"role": "order_manager", "permissions": ["orders:read"], "status": "active"})
    before = {"state": state(store)}
    if actor == "member-revoked-during-commit":
        def change(_):
            store.put(f"{BUSINESS}/members/{ACTOR}", {"role": "owner", "status": "inactive"})
            before["state"] = state(store)
        store.before_commit = change
    reply = client.post(REVIEW_URL, headers=headers, json=body)
    assert reply.status_code == 403, reply.json
    assert "currentReview" not in reply.get_data(as_text=True)
    assert_no_sale(store, upload, *before["state"])


def test_paid_legacy_direct_route_still_uses_final_total_and_original_response(reviewed):
    client, store, upload, body = reviewed
    increase_rate(client, body["courierId"])
    del body["staffPaymentReview"], body["staffOrderOutcome"]
    body["discountAmount"] = "1.13"
    response = client.post(URL, headers=HEADERS, json=body)
    assert response.status_code == 201 and "receiptAttachment" not in response.json, response.json
    assert response.json["order"]["paidAmountMinor"] == 28550
    upload.assert_called_once()


def test_separately_created_customer_is_not_rolled_back_or_rewritten_by_stale_order(reviewed):
    client, store, upload, body = reviewed
    buyer = client.post(f"/api/v1/{BUSINESS}/customers", headers=HEADERS, json={
       "name": "Fictional separate buyer", "phoneNumber": "0700000987", "address": ADDRESS,
    })
    assert buyer.status_code == 201, buyer.json
    body["customerId"] = buyer.json["customer"]["id"]
    increase_rate(client, body["courierId"])
    before = state(store)
    reply = client.post(REVIEW_URL, headers=HEADERS, json=body)
    assert reply.status_code == 409, reply.json
    assert_no_sale(store, upload, *before)
    assert f"{BUSINESS}/customers/{body['customerId']}" in store.documents


def test_positive_reviewed_order_manager_in_same_business_is_allowed(reviewed):
    client, store, upload, body = reviewed
    store.put(f"{BUSINESS}/members/ordinary-fixture-manager", {
        "role": "order_manager", "permissions": ["orders:manage"], "status": "active",
    })
    response = client.post(REVIEW_URL, headers={"Authorization": "Bearer ordinary-fixture-manager"}, json=body)
    assert response.status_code == 201 and response.json["order"]["paidAmountMinor"] == 27549, response.json
    upload.assert_called_once()


@pytest.mark.parametrize("currency", [None, "USD"])
def test_reviewed_lkr_does_not_report_money_if_current_shop_currency_is_not_confirmed(reviewed, currency):
    client, store, upload, body = reviewed
    store.put(BUSINESS, {**store.documents[BUSINESS], "currency": currency})
    before = state(store)
    response = client.post(REVIEW_URL, headers=HEADERS, json=body)
    assert (response.status_code, response.json["error"]["code"]) == (422, "staff_payment_review_unavailable"), response.json
    assert_no_sale(store, upload, *before)


def test_failed_paid_order_read_after_real_commit_keeps_unknown_semantics_and_does_not_upload(reviewed, monkeypatch):
    client, store, upload, body = reviewed

    def lost_read(*_args):
        raise ApiError("fictional_order_read_unavailable", "Fixture order read failed", 503)

    monkeypatch.setattr(order_service, "get_order", lost_read)
    response = client.post(REVIEW_URL, headers=HEADERS, json=body)
    assert response.status_code == 502 and response.headers["Cache-Control"] == "no-store", response.json
    assert response.json["error"]["code"] == "staff_order_unconfirmed"
    assert "id" not in response.json and "receiptAttachment" not in response.json
    saved, = (entry for path, entry in store.documents.items()
              if path.startswith(f"{BUSINESS}/orders/") and path.count("/") == 3)
    assert saved["paidAmountMinor"] == 27549 and not saved.get("paymentReceipts")
    upload.assert_not_called()
    orders.bump_analytics_version.assert_not_called()


@pytest.mark.parametrize("shape", ["omitted", "empty-object", "partial"])
def test_reviewed_address_cannot_inherit_the_mutable_saved_buyer_default(reviewed, shape):
    client, store, upload, body = reviewed
    body.pop("deliveryAddress")
    if shape == "empty-object":
        body["deliveryAddress"] = {}
    elif shape == "partial":
        body["deliveryAddress"] = {"district": "Colombo"}
    before = state(store)
    reply = client.post(REVIEW_URL, headers=HEADERS, json=body)
    assert reply.status_code == 422 and reply.json["error"]["details"]["staffOrderRejected"], reply.json
    assert_no_sale(store, upload, *before)


def test_explicit_staff_delivery_destination_is_not_overwritten_by_current_buyer_default(reviewed):
    client, store, upload, body = reviewed
    changed = client.patch(f"/api/v1/{BUSINESS}/customers/{body['customerId']}", headers=HEADERS,
                           json={"address": {**ADDRESS, "line1": "New synthetic address", "city": "Kandy", "district": "Kandy"}})
    assert changed.status_code == 200, changed.json
    order = client.post(REVIEW_URL, headers=HEADERS, json=body)
    assert order.status_code == 201, order.json
    assert order.json["order"]["district"] == "Colombo" and order.json["order"]["paidAmountMinor"] == 27549
    assert store.documents[f"{BUSINESS}/customers/{body['customerId']}"]["defaultAddress"]["district"] == "Kandy"
    upload.assert_called_once()
