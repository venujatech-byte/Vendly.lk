"""Only the real public checkout/order/link surfaces expose bank display text."""
from copy import deepcopy
from datetime import datetime, timezone

import pytest

from app.core import auth
from app.services import private_payment_reply, public_chat_service, whatsapp_service
from scripts.replay_lk_storefront import offline_sockets
from test_private_bank_replies import BASE, BUSINESS, CUSTOMER, ORDER, PATH, TOKEN, bank_app
from test_whatsapp_pilot import PAYMENT, SETTINGS, pilot


DISPLAY = {
    "bankName": "Fictional Bank",
    "branch": "Colombo Fixture Branch ",
    "accountName": "  Fictional Shop Company",
    "accountNumber": "0000-512-641",
    "instructions": "Fictional transfer note, line 1.\nKeep this note exact.",
}
LEGACY = {
    **DISPLAY, "internalNote": "FICTIONAL-PRIVATE-BANK-NOTE",
    "metadata": {"department": "FICTIONAL-INTERNAL-DEPARTMENT"},
    "payoutCredentials": {"staffAccess": "FICTIONAL-PRIVATE-STAFF-CODE"},
}


@pytest.mark.parametrize("raw", [None, True, 8011, "legacy scalar", ["not a bank object"]])
def test_bank_projection_fails_closed_for_legacy_non_maps(raw):
    assert private_payment_reply.bank_details_for_display(raw) == {}


def test_projection_preserves_only_known_nonblank_strings_and_never_edits_input():
    value = {**LEGACY, "accountNumber": 123456, "accountName": ["not text"], "branch": "   ",
             "instructions": {"notes": "FICTIONAL-NESTED-NOTE"}}
    before = deepcopy(value)
    assert private_payment_reply.bank_details_for_display(value) == {"bankName": DISPLAY["bankName"]}
    assert private_payment_reply.confirmed_bank_transfer_text(value, "FIXTURE-ORDER", 3501,
                                                             deposit=False, locale="en") == ""
    assert value == before


def test_authorized_checkout_keeps_exact_display_fields_without_old_merchant_map(bank_app):
    client, store, _, provider, create_order = bank_app
    business_path = f"businesses/{BUSINESS}"
    store.put(business_path, {**store.documents[business_path], "bankDetails": LEGACY})
    merchant_before = deepcopy(store.documents[business_path])
    merchant_version = store.versions[business_path]
    payload = {"customer": CUSTOMER, "paymentMethod": "paid", "courierId": "fixture-courier"}

    store.put("publicChatSessions/other-bank-fixture", {
        **store.documents[PATH], "tokenHash": public_chat_service.token_hash("other-fictitious-session-token"),
    })
    denied = client.post(BASE + "/orders", json=payload,
                         headers={"X-Chat-Session-Token": "other-fictitious-session-token"})
    assert denied.status_code == 401 and "0000-512-641" not in denied.get_data(as_text=True)
    create_order.assert_not_called()
    provider.assert_not_called()

    placed = client.post(BASE + "/orders", json=payload, headers={"X-Chat-Session-Token": TOKEN})
    assert placed.status_code == 201 and placed.headers["Cache-Control"] == "no-store"
    confirmed = placed.get_json()["order"]
    assert confirmed["bankDetails"] == DISPLAY and confirmed["paymentPending"] is True
    assert all(value in confirmed["paymentRequest"]["message"] for value in DISPLAY.values())
    assert "FICTIONAL-PRIVATE-BANK-NOTE" not in placed.get_data(as_text=True)
    assert store.documents[business_path] == merchant_before
    assert store.versions[business_path] == merchant_version
    provider.assert_not_called()
    create_order.assert_called_once()


def test_missing_typed_account_leaves_payment_pending_without_instructions(bank_app):
    client, store, _, provider, _ = bank_app
    business_path = f"businesses/{BUSINESS}"
    bad = {**LEGACY, "accountNumber": 1000123, "instructions": {"notes": "FICTIONAL-NESTED-NOTE"}}
    store.put(business_path, {**store.documents[business_path], "bankDetails": bad})
    response = client.post(BASE + "/orders", headers={"X-Chat-Session-Token": TOKEN},
                           json={"customer": CUSTOMER, "paymentMethod": "deposit", "courierId": "fixture-courier"})
    assert response.status_code == 201
    result = response.get_json()["order"]
    assert result["paymentPending"] is True and "paymentRequest" not in result
    assert result["bankDetails"] == {key: DISPLAY[key] for key in ("bankName", "branch", "accountName")}
    assert store.documents[business_path]["bankDetails"] == bad
    provider.assert_not_called()


def test_authorized_portal_detail_and_list_do_not_expose_old_order_map_to_any_customer(bank_app, monkeypatch):
    client, store, _, provider, create_order = bank_app
    portal = "/api/v1/public/stores/fixture-bank-store/customer/orders"
    order_path = f"businesses/{BUSINESS}/orders/{ORDER['id']}"
    store.put("shortLinks/fixture-bank-store", {"businessId": BUSINESS, "type": "store", "status": "active"})
    store.put(order_path, {**ORDER, "customerUid": "fixture-own-uid", "bankDetails": LEGACY})
    saved = deepcopy(store.documents[order_path])
    version = store.versions[order_path]
    identities = {"fixture-owner-token": "fixture-own-uid", "fixture-other-token": "fixture-other-uid"}
    monkeypatch.setattr(auth.firebase_auth, "verify_id_token", lambda token, **_: {"uid": identities[token]})

    owner = {"Authorization": "Bearer fixture-owner-token"}
    detail = client.get(f"{portal}/{ORDER['id']}", headers=owner)
    assert detail.status_code == 200 and detail.headers["Cache-Control"] == "no-store"
    assert detail.get_json()["order"]["bankDetails"] == DISPLAY
    listed = client.get(portal, headers=owner)
    assert listed.status_code == 200 and listed.get_json()["orders"][0]["bankDetails"] == DISPLAY

    another_customer = {"Authorization": "Bearer fixture-other-token"}
    denied = client.get(f"{portal}/{ORDER['id']}", headers=another_customer)
    assert denied.status_code == 404 and "0000-512-641" not in denied.get_data(as_text=True)
    assert client.get(portal, headers=another_customer).get_json()["orders"] == []
    assert store.documents[order_path] == saved and store.versions[order_path] == version
    provider.assert_not_called()
    create_order.assert_not_called()


def test_legacy_order_timestamp_is_not_coerced_to_an_account_number(bank_app, monkeypatch):
    client, store, _, provider, _ = bank_app
    portal = "/api/v1/public/stores/fixture-bank-store/customer/orders"
    old_bank = {**LEGACY, "accountNumber": datetime(2025, 2, 3, tzinfo=timezone.utc)}
    created = datetime(2025, 4, 6, tzinfo=timezone.utc)
    order_path = f"businesses/{BUSINESS}/orders/{ORDER['id']}"
    store.put("shortLinks/fixture-bank-store", {"businessId": BUSINESS, "type": "store", "status": "active"})
    store.put(order_path, {**ORDER, "customerUid": "fixture-own-uid", "bankDetails": old_bank,
                          "createdAt": created})
    monkeypatch.setattr(auth.firebase_auth, "verify_id_token", lambda *_args, **_kwargs: {"uid": "fixture-own-uid"})
    headers = {"Authorization": "Bearer fixture-owner-token"}
    for route in (portal, f"{portal}/{ORDER['id']}"):
        reply = client.get(route, headers=headers)
        assert reply.status_code == 200
        body = reply.get_json()
        order = body["order"] if "order" in body else body["orders"][0]
        assert order["bankDetails"] == {key: value for key, value in DISPLAY.items() if key != "accountNumber"}
        assert order["createdAt"] == created.isoformat()
    assert store.documents[order_path]["bankDetails"] == old_bank
    provider.assert_not_called()


def test_meta_private_link_reuses_the_same_projection_and_keeps_the_existing_order_scope(pilot):
    application, store, sent = pilot
    store.put("businesses/pilot", {"bankDetails": LEGACY})
    session_id = "fictional-meta-payment-session"
    session_path = f"publicChatSessions/{session_id}"
    store.put(session_path, {"businessId": "pilot", "channel": "whatsapp", "state": "completed",
                             "orderId": "fixture-meta-order"})
    store.put("businesses/pilot/orders/fixture-meta-order", {
        "orderNumber": "VD-SYNTHETIC-01", "paymentMethod": "deposit",
        "paidAmountMinor": 0, "totalAmountMinor": 45002, "balanceAmountMinor": 45002,
        "fulfilmentStatus": "needs-confirmation",
    })
    with application.app_context():
        link = whatsapp_service._payment_url(SETTINGS, session_id, "fixture-meta-order")
    headers = {"X-Chat-Session-Token": link.rsplit("#", 1)[1]}
    with offline_sockets():
        client = application.test_client()
        reply = client.get(PAYMENT, headers=headers)
        assert reply.status_code == 200 and reply.headers["Cache-Control"] == "no-store"
        assert reply.get_json()["bankDetails"] == DISPLAY
        assert reply.get_json()["balanceAmountMinor"] == 45002
        store.put(session_path, {**store.documents[session_path], "orderId": "different-order"})
        refused = client.get(PAYMENT, headers=headers)
        assert refused.status_code == 404 and "0000-512-641" not in refused.get_data(as_text=True)
    assert store.documents["businesses/pilot"]["bankDetails"] == LEGACY
    sent.assert_not_called()
