"""Authorized local seller create-order; all people, files and storage fake."""
import base64
import json
from unittest.mock import Mock

import httpx
import pytest

from app.services import media_service
from test_guest_checkout_courier_availability import ADDRESS, BUSINESS, SHOP, checkout


URL = f"/api/v1/businesses/{SHOP}/orders"
ACTOR = "fictional-authorized-seller"
HEADERS = {"Authorization": f"Bearer {ACTOR}"}
IMAGE = "data:image/jpeg;base64," + base64.b64encode(b"\xff\xd8\xfffictional-receipt-probe-only").decode()


@pytest.fixture
def fake_seller(checkout, monkeypatch):
    client, store, variant, courier, _ = checkout
    client.application.config.update(CLOUDINARY_CLOUD_NAME="synthetic-only",
        CLOUDINARY_API_KEY="synthetic-test-key", CLOUDINARY_API_SECRET="synthetic-test-secret")
    store.put(f"{BUSINESS}/members/{ACTOR}", {"role":"owner","status":"active"})
    monkeypatch.setattr("app.core.auth.firebase_auth.verify_id_token", lambda token, **_kw: {"uid":token})
    monkeypatch.setattr("app.core.authorization.get_firestore_client", lambda:store.client)
    monkeypatch.setattr("app.api.orders.get_firestore_client", lambda:store.client)
    monkeypatch.setattr("app.api.orders.bump_analytics_version", Mock())

    def fake_private_upload(_url, *, data, timeout):
        assert data["file"] == IMAGE
        return httpx.Response(200, json={"type":data["type"], "public_id":data["public_id"],
            "format":"jpg","secure_url":"https://example.test/unused-fake-private-asset"})

    upload=Mock(side_effect=fake_private_upload)
    monkeypatch.setattr(media_service.httpx, "post", upload)
    return client, store, variant, courier, upload


@pytest.mark.parametrize(("method","pending","deposit","provided","expect_paid"), [
    ("cod",False,0,True,0),
    ("paid",True,0,True,0),
    ("deposit",False,30,True,3000),
    ("paid",False,0,True,"full"),
    ("paid",False,0,False,"full"),
])
def test_real_authorized_order_flows_and_fake_receipt_storage(fake_seller, method, pending, deposit, provided, expect_paid):
    client, store, variant, courier, upload=fake_seller
    body={"customerId":"buyer","items":[{"variantId":variant,"quantity":2}],"deliveryAddress":ADDRESS,
          "courierId":courier,"source":"dashboard","paymentMethod":method,"paymentPending":pending,
          "depositAmount":deposit,"discountAmount":0}
    if provided: body["receiptImage"]=IMAGE
    response=client.post(URL, headers=HEADERS, json=body)
    assert response.status_code==201, response.get_json()
    order=response.get_json()["order"]
    saved=store.documents[f"{BUSINESS}/orders/{order['id']}"]
    paid=order["totalAmountMinor"] if expect_paid=="full" else expect_paid
    receipts=saved.get("paymentReceipts") or []
    assert order["paymentMethod"]==method and order["paidAmountMinor"]==saved["paidAmountMinor"]==paid
    should_store = provided and paid > 0
    assert bool(upload.call_count) is should_store and bool(receipts) is should_store
    assert not any(url in response.get_data(as_text=True) for url in (IMAGE,"unused-fake-private-asset"))
    if should_store:
        assert uploaded_to_private_store(upload) and receipts[0]["amountMinor"]==paid
        assert set(receipts[0]["privateAsset"]) >= {"id","format"}
    print(json.dumps({"sellerRoute":"authorized create","method":method,"paymentPending":pending,
        "paidAmountMinor":paid,"syntheticUploadCount":upload.call_count,
        "attachedReceiptAmountMinor":receipts[0]["amountMinor"] if receipts else None}))


def uploaded_to_private_store(upload):
    return upload.call_args.kwargs["data"]["type"]=="authenticated"


def test_unauthorized_seller_never_reaches_order_receipt_storage(fake_seller):
    client,_store,variant,courier,upload=fake_seller
    body={"customerId":"buyer","items":[{"variantId":variant,"quantity":2}],"deliveryAddress":ADDRESS,
          "courierId":courier,"source":"dashboard","paymentMethod":"cod","receiptImage":IMAGE}
    response=client.post(URL,headers={"Authorization":"Bearer fictional-not-in-shop"},json=body)
    assert response.status_code in (401,403)
    upload.assert_not_called()


@pytest.mark.parametrize(("method","pending"), [("cod",False), ("paid",True)])
def test_invalid_stale_image_does_not_fail_zero_payment_after_order_commit(fake_seller,method,pending):
    client,store,variant,courier,upload=fake_seller
    body={"customerId":"buyer","items":[{"variantId":variant,"quantity":2}],"deliveryAddress":ADDRESS,
          "courierId":courier,"source":"dashboard","paymentMethod":method,"paymentPending":pending,
          "receiptImage":"fictional-invalid-image"}
    response=client.post(URL,headers=HEADERS,json=body)
    assert response.status_code==201
    order=response.get_json()["order"]
    assert not order["paidAmountMinor"]
    assert store.documents[f"{BUSINESS}/orders/{order['id']}"]["paymentMethod"]==method
    assert not store.documents[f"{BUSINESS}/orders/{order['id']}"].get("paymentReceipts")
    upload.assert_not_called()


def test_positive_payment_image_validation_remains_existing_post_commit_contract(fake_seller):
    client,store,variant,courier,upload=fake_seller
    body={"customerId":"buyer","items":[{"variantId":variant,"quantity":2}],"deliveryAddress":ADDRESS,
          "courierId":courier,"source":"dashboard","paymentMethod":"paid","receiptImage":"fictional-invalid-image"}
    response=client.post(URL,headers=HEADERS,json=body)
    assert response.status_code==422
    saved=[record for path,record in store.documents.items() if path.startswith(f"{BUSINESS}/orders/")
           and len(path.split("/"))==4]
    assert len(saved)==1
    assert saved[0]["paidAmountMinor"]==27662
    assert not saved[0].get("paymentReceipts")
    upload.assert_not_called()


@pytest.mark.parametrize(("branch","expected_receipt","expected_uploads"), [
    ("bad-image","not-attached",0),
    ("storage-timeout","not-attached",1),
    ("attach-read","unconfirmed",1),
    ("valid","attached",1),
])
def test_opted_in_saved_order_id_and_proof_status_through_real_staff_route(fake_seller,monkeypatch,branch,expected_receipt,expected_uploads):
    from app.core.errors import ApiError
    from app.services import order_service
    client,store,variant,courier,upload=fake_seller
    receipt=IMAGE
    if branch=="bad-image":
        receipt="fictional-invalid-image"
    elif branch=="storage-timeout":
        upload.side_effect=httpx.ReadTimeout("synthetic private storage timeout")
    elif branch=="attach-read":
        real=order_service.get_order
        def read(database,business_id,order_id):
            if store.documents[f"{BUSINESS}/orders/{order_id}"].get("paymentReceipts"):
                raise ApiError("fake_read_unavailable","Synthetic unavailable.",503)
            return real(database,business_id,order_id)
        monkeypatch.setattr(order_service,"get_order",read)
    body={"staffOrderOutcome":"receipt-v1","customerId":"buyer","items":[{"variantId":variant,"quantity":2}],
          "deliveryAddress":ADDRESS,"courierId":courier,"paymentMethod":"deposit",
          "depositAmount":"30.00","receiptImage":receipt}
    response=client.post(URL,headers=HEADERS,json=body)
    assert response.status_code==201,response.json
    assert response.headers["Cache-Control"]=="no-store"
    order=response.json["order"]
    assert response.json["receiptAttachment"]=={"status":expected_receipt}
    path,=[p for p in store.documents if p.startswith(f"{BUSINESS}/orders/") and len(p.split("/"))==4]
    assert order["id"]==path.rsplit("/",1)[-1]
    saved=store.documents[path]
    assert saved["paidAmountMinor"]==order["paidAmountMinor"]==3000
    assert bool(saved.get("paymentReceipts")) is (branch in {"valid","attach-read"})
    assert upload.call_count==expected_uploads and receipt not in response.get_data(as_text=True)
    assert client.get(f"{URL}/{order['id']}",headers=HEADERS).json["order"]["id"]==order["id"]


def test_positive_postcreate_read_error_even_422_has_unknown_not_correctable_outcome(fake_seller,monkeypatch):
    from app.core.errors import ApiError
    from app.services import order_service
    client,store,variant,courier,upload=fake_seller
    def cant_read(_db,_business,order_id):
        assert f"{BUSINESS}/orders/{order_id}" in store.documents
        raise ApiError("validation_error","Synthetic post-commit read failed.",422)
    monkeypatch.setattr(order_service,"get_order",cant_read)
    response=client.post(URL,headers=HEADERS,json={
        "staffOrderOutcome":"receipt-v1","customerId":"buyer","items":[{"variantId":variant,"quantity":2}],
        "deliveryAddress":ADDRESS,"courierId":courier,"paymentMethod":"paid","receiptImage":IMAGE,
    })
    assert response.status_code==502 and response.headers["Cache-Control"]=="no-store"
    path,=[p for p in store.documents if p.startswith(f"{BUSINESS}/orders/") and len(p.split("/"))==4]
    assert store.documents[path]["paidAmountMinor"]==27662
    assert path.rsplit("/",1)[-1] not in response.get_data(as_text=True)
    assert response.json["error"]["code"]=="staff_order_unconfirmed"
    assert "details" not in response.json["error"]
    upload.assert_not_called()


def test_staff_opt_in_precommit_validation_is_explicit_and_keeps_draft_correctable(fake_seller):
    client,store,variant,courier,upload=fake_seller
    before=dict(store.documents)
    response=client.post(URL,headers=HEADERS,json={
        "staffOrderOutcome":"receipt-v1","customerId":"buyer","items":[{"variantId":variant,"quantity":2}],
        "deliveryAddress":ADDRESS,"courierId":courier,"paymentMethod":"deposit",
        "depositAmount":"1000.00","receiptImage":IMAGE,
    })
    assert response.status_code==422,response.json
    assert response.headers["Cache-Control"]=="no-store"
    assert response.json["error"]["code"]=="invalid_deposit"
    assert response.json["error"]["details"]["staffOrderRejected"] is True
    assert store.documents==before
    upload.assert_not_called()


def test_staff_opt_in_requires_the_same_tenant_order_permission(fake_seller):
    client,store,variant,courier,upload=fake_seller
    before=dict(store.documents)
    data={"staffOrderOutcome":"receipt-v1","customerId":"buyer","items":[{"variantId":variant,"quantity":2}],
          "deliveryAddress":ADDRESS,"courierId":courier,"paymentMethod":"paid","receiptImage":IMAGE}
    forbidden=client.post(URL,headers={"Authorization":"Bearer fictional-not-in-shop"},json=data)
    assert forbidden.status_code==403 and "order" not in forbidden.json and "receiptAttachment" not in forbidden.json
    foreign=client.post("/api/v1/businesses/fictional-other-owned-scope/orders",headers=HEADERS,json=data)
    assert foreign.status_code==403 and "order" not in foreign.json and "receiptAttachment" not in foreign.json
    assert store.documents==before
    upload.assert_not_called()
