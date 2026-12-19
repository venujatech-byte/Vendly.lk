"""First-time checkout contacts must have the same commit boundary as the order."""

from copy import deepcopy

from app.services import courier_service, customer_service, email_service, fraud_service, operations_service
from test_guest_checkout_courier_availability import (
    BUSINESS, CONTACT, SESSION_DOC, SHOP, assert_exact_order, business_state, checkout, place_form, say,
)
from test_web_checkout_quote_revision import start_quote


_NEW_PHONE = "0700005678"
_NORMALIZED = "94700005678"
_REGISTRY = f"{BUSINESS}/phoneRegistry/{_NORMALIZED}"
_CUSTOMER_CACHE = f"{BUSINESS}/_cacheVersions/customers"
_NEW_CONTACT = {**CONTACT, "phoneNumber": _NEW_PHONE, "secondaryPhoneNumber": "0700009876",
                "email": "first-contact@example.test"}
_RETURNING = f"{BUSINESS}/customers/buyer"


def _new_guest(store, **fields):
    store.put(SESSION_DOC, {**store.documents[SESSION_DOC], "customerDraft": deepcopy(_NEW_CONTACT), **fields})


def _paths(request):
    return {entry.update.name.split("/documents/", 1)[1]
            for entry in request["writes"] if "/documents/" in entry.update.name}


def _capture_order_commit(store, *, change=None):
    rpc = store.client._firestore_api_internal.commit
    original_commit = rpc.side_effect
    attempts = []

    def commit(request, **details):
        paths = _paths(request)
        if request["transaction"] and any(path.startswith(f"{BUSINESS}/orders/") for path in paths):
            if _REGISTRY in paths:
                # The real SDK rejects reads after staged writes. Confirm that
                # the uniqueness read is actually part of this order transaction,
                # including when the registry key was absent at the time.
                guests = {path for path in paths if path.startswith(f"{BUSINESS}/customers/")}
                assert len(guests) == 1
                assert {_REGISTRY, *guests} <= set(store.reads[request["transaction"]])
            if not attempts and change:
                store.before_commit = change
            attempts.append(paths)
        return original_commit(request, **details)

    rpc.side_effect = commit
    return attempts


def _assert_order_contact_committed_together(store, order, attempts):
    customer_id = store.documents[f"{BUSINESS}/orders/{order['id']}"]["customerId"]
    assert "customerId" not in order
    path = f"{BUSINESS}/customers/{customer_id}"
    customer = store.documents[path]
    assert customer["normalizedPhone"] == _NORMALIZED and customer["name"] == _NEW_CONTACT["name"]
    assert customer["normalizedSecondaryPhone"] == "94700009876"
    assert customer["email"] == _NEW_CONTACT["email"]
    assert customer["defaultAddress"]["line1"] == CONTACT["address"]["line1"]
    assert customer["addresses"] == [customer["defaultAddress"]]
    assert customer["totalOrderCount"] == 1 and customer["totalSpentMinor"] == 0
    assert customer["lastOrderId"] == order["id"] and customer["lastOrderNumber"] == order["orderNumber"]
    assert customer["completedOrderCount"] == customer["returnedOrderCount"] == 0
    assert customer["status"] == "active" and "new-customer" in customer["tags"]
    assert store.documents[_REGISTRY]["customerId"] == customer_id
    assert store.documents[SESSION_DOC]["orderId"] == order["id"]
    assert store.documents[SESSION_DOC]["customerSummary"]["customerId"] == customer_id
    assert attempts and {path, _REGISTRY, _CUSTOMER_CACHE, f"{BUSINESS}/orders/{order['id']}"} <= attempts[-1]


def test_new_guest_real_requote_does_not_register_private_contact_until_explicit_reconfirmation(checkout):
    client, store, _, cheaper, _ = checkout
    _new_guest(store)
    revision = start_quote(client, store)
    courier_service.update_courier(store.client, SHOP, cheaper, {
        "districtFirstKgPrices": {"Colombo": "100.26", "Kandy": "205.90"},
    })
    before = business_state(store)
    status, quote = say(client, "confirm order", checkoutQuoteRevision=revision)
    assert (status, quote["action"], quote["state"]) == (200, "confirm-order", "awaiting-confirmation")
    assert "LKR 276.63" in quote["message"] and quote["checkoutQuoteRevision"] != revision
    assert business_state(store) == before
    assert _REGISTRY not in store.documents and not store.documents[SESSION_DOC].get("orderId")
    operations_service.dispatch_notification.assert_not_called()
    email_service.send_order_confirmation_email.assert_not_called()

    attempts = _capture_order_commit(store)
    status, placed = say(client, "confirm order", checkoutQuoteRevision=quote["checkoutQuoteRevision"])
    assert (status, placed["action"]) == (200, "order-confirmed")
    assert_exact_order(store, placed["order"], cheaper, 12561)
    _assert_order_contact_committed_together(store, placed["order"], attempts)
    assert store.documents[_RETURNING] == before[_RETURNING]
    operations_service.dispatch_notification.assert_called_once()
    email_service.send_order_confirmation_email.assert_called_once()


def test_revision_race_aborts_first_guest_registry_and_contact_with_order(checkout):
    client, store, _, _, _ = checkout
    _new_guest(store)
    revision = start_quote(client, store)
    before = business_state(store)

    def replace_quote(current):
        row = current.documents[SESSION_DOC]
        current.put(SESSION_DOC, {**row, "checkoutQuote": {**row["checkoutQuote"], "revision": "another-current-quote"}})

    attempts = _capture_order_commit(store, change=replace_quote)
    status, stale = say(client, "confirm order", checkoutQuoteRevision=revision)
    assert attempts and (status, stale["error"]["code"]) == (409, "checkout_quote_stale")
    assert store.documents[SESSION_DOC]["checkoutQuote"]["revision"] == "another-current-quote"
    assert business_state(store) == before and _REGISTRY not in store.documents
    assert not store.documents[SESSION_DOC].get("orderId")


def test_first_guest_form_commit_links_customer_registry_cache_and_order(checkout):
    client, store, variant, cheaper, _ = checkout
    attempts = _capture_order_commit(store)
    response = place_form(client, variant, customer=_NEW_CONTACT)
    assert response.status_code == 201, response.get_json()
    order = response.get_json()["order"]
    assert_exact_order(store, order, cheaper, 12560)
    _assert_order_contact_committed_together(store, order, attempts)


def test_rejected_product_scope_does_not_register_new_guest_contact(checkout):
    client, store, variant, cheaper, _ = checkout
    _new_guest(store, productId="other-linked-fictional-product")
    before = business_state(store)
    response = place_form(client, variant, customer=_NEW_CONTACT, courierId=cheaper)
    assert (response.status_code, response.get_json()["error"]["code"]) == (403, "product_link_restriction")
    assert business_state(store) == before and _REGISTRY not in store.documents


def test_failed_order_transaction_does_not_leave_uncommitted_profile(checkout):
    client, store, variant, _, _ = checkout
    _new_guest(store)
    revision = start_quote(client, store)
    variant_path = f"{BUSINESS}/productVariants/{variant}"
    before = business_state(store)

    def consume_stock(current):
        current.put(variant_path, {**current.documents[variant_path], "stockAvailable": 0})

    attempts = _capture_order_commit(store, change=consume_stock)
    status, failed = say(client, "confirm order", checkoutQuoteRevision=revision)
    assert attempts and status == 200 and "couldn’t place the order" in failed["message"]
    after = business_state(store)
    assert after.pop(variant_path)["stockAvailable"] == 0
    before.pop(variant_path)
    assert before == after and _REGISTRY not in store.documents
    assert not store.documents[SESSION_DOC].get("orderId")


def test_concurrent_phone_owner_stays_unique_and_retry_uses_existing_contact_without_overwriting_it(checkout):
    client, store, _, cheaper, _ = checkout
    _new_guest(store)
    revision = start_quote(client, store)
    before = business_state(store)
    winning_profile = {
        **_NEW_CONTACT, "name": "Synthetic Existing Profile Owner",
        "email": "separate-seller-profile@example.test", "secondaryPhoneNumber": "0700008765",
        "address": {**CONTACT["address"], "line1": "Synthetic existing seller address"},
    }
    winner = {}

    def competing_registration(current):
        winner.update(customer_service.create_customer(current.client, SHOP, winning_profile))

    attempts = _capture_order_commit(store, change=competing_registration)
    code, conflict = say(client, "confirm order", checkoutQuoteRevision=revision)
    assert attempts and (code, conflict["error"]["code"]) == (409, "checkout_customer_conflict")
    assert "No order was placed" in conflict["error"]["message"]
    assert "details" not in conflict["error"] and winner["id"] not in str(conflict)
    winning_path = f"{BUSINESS}/customers/{winner['id']}"
    after_collision = business_state(store)
    assert set(after_collision.keys() - before.keys()) == {winning_path, _REGISTRY, _CUSTOMER_CACHE}
    assert {path: after_collision[path] for path in before} == before
    assert store.documents[_REGISTRY]["customerId"] == winner["id"]
    assert not store.documents[SESSION_DOC].get("orderId")
    operations_service.dispatch_notification.assert_not_called()
    email_service.send_order_confirmation_email.assert_not_called()

    code, placed = say(client, "confirm order", checkoutQuoteRevision=revision)
    assert (code, placed["action"]) == (200, "order-confirmed")
    assert_exact_order(store, placed["order"], cheaper, 12560)
    order = store.documents[f"{BUSINESS}/orders/{placed['order']['id']}"]
    assert order["customerId"] == winner["id"]
    assert order["customerSnapshot"]["email"] == _NEW_CONTACT["email"]
    assert order["customerSnapshot"]["secondaryPhoneNumber"] == "94700009876"
    stored = store.documents[winning_path]
    assert all(stored[key] == after_collision[winning_path][key]
               for key in ("name", "email", "addresses", "defaultAddress", "tags", "normalizedSecondaryPhone"))
    assert stored["lastOrderId"] == placed["order"]["id"] and stored["totalOrderCount"] == 1
    assert not any(path.startswith(f"{BUSINESS}/customers/") and path not in {winning_path, _RETURNING}
                   for path in store.documents)
    assert store.documents[_REGISTRY] == after_collision[_REGISTRY]
    assert store.documents[_CUSTOMER_CACHE] != after_collision[_CUSTOMER_CACHE]
    operations_service.dispatch_notification.assert_called_once()
    email_service.send_order_confirmation_email.assert_called_once()


def test_first_guest_initial_fraud_flags_and_notification_are_preserved(checkout):
    client, store, variant, _, _ = checkout
    fraud = fraud_service.global_fraud_reference(store.client, _NORMALIZED)
    store.put(fraud.path, {"reportCount": 2, "returnedOrderCount": 1, "status": "active"})
    attempts = _capture_order_commit(store)
    response = place_form(client, variant, customer=_NEW_CONTACT)
    assert response.status_code == 201
    order = response.get_json()["order"]
    _assert_order_contact_committed_together(store, order, attempts)
    stored_order = store.documents[f"{BUSINESS}/orders/{order['id']}"]
    customer = store.documents[f"{BUSINESS}/customers/{stored_order['customerId']}"]
    assert customer["tags"] == ["new-customer", "global-fraud-warning"]
    assert customer["riskLevel"] == "high" and customer["fraudScore"] == 100
    assert customer["globalFraudWarning"]["matched"] is True
    assert stored_order["fraudRiskSnapshot"]["matched"] is True
    assert operations_service.dispatch_notification.call_count == 2
    email_service.send_order_confirmation_email.assert_called_once()
