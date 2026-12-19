"""Guest button consent all the way from Flask to the in-memory transaction."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import pytest

from app.services import courier_service, public_chat_service as chat
from test_guest_checkout_courier_availability import (
    BUSINESS, MESSAGES, SESSION_DOC, SHOP, TOKEN, assert_exact_order, business_state,
    checkout, consume_waybill, exhaust_available_couriers, say,
)


def start_quote(client, store):
    code, result = say(client, "cash on delivery")
    assert (code, result["action"], result["state"]) == (200, "confirm-order", "awaiting-confirmation")
    revision = result["checkoutQuoteRevision"]
    assert isinstance(revision, str) and revision
    assert store.documents[SESSION_DOC]["checkoutQuote"]["revision"] == revision
    return revision


def assert_stale(client, store, revision, message="confirm order", **kwargs):
    before = deepcopy(store.documents)
    code, error = say(client, message, checkoutQuoteRevision=revision, **kwargs)
    assert (code, error["error"]["code"]) == (409, "checkout_quote_stale")
    assert "Load the latest quote" in error["error"]["message"]
    assert store.documents == before


def test_old_web_card_cannot_submit_or_edit_even_after_an_identical_price_carrier_switch(checkout):
    client, store, variant, cheaper, fallback = checkout
    old = start_quote(client, store)
    code, neutral = say(client, "show my cart")
    assert (code, neutral["state"], neutral["action"]) == (200, "awaiting-confirmation", "show-cart")
    assert "checkoutQuoteRevision" not in neutral and not neutral.get("checkoutQuoteInvalidated")
    assert store.documents[SESSION_DOC]["checkoutQuote"]["revision"] == old
    courier_service.update_courier(store.client, SHOP, fallback, {
        "districtFirstKgPrices": {"Colombo": "100.25", "Kandy": "205.90"}, "extraKgPrice": "25.35",
    })
    consume_waybill(store, variant, cheaper)
    before = business_state(store)
    code, changed = say(client, "confirm order", checkoutQuoteRevision=old)
    assert (code, changed["state"], changed["action"]) == (200, "awaiting-confirmation", "confirm-order")
    assert "Synthetic Second Courier" in changed["message"] and "LKR 276.62" in changed["message"]
    current = changed["checkoutQuoteRevision"]
    assert current != old
    assert business_state(store) == before
    assert_stale(client, store, old)
    assert_stale(client, store, old, "change order")
    code, done = say(client, "confirm order", checkoutQuoteRevision=current)
    assert (code, done["action"]) == (200, "order-confirmed")
    assert_exact_order(store, done["order"], fallback, 12560)
    assert store.documents[SESSION_DOC].get("checkoutQuote") is None
    assert_stale(client, store, current)


def test_price_quote_is_authorized_history_and_current_revision_does_not_allow_a_different_cart(checkout):
    client, store, variant, cheaper, _ = checkout
    old = start_quote(client, store)
    courier_service.update_courier(store.client, SHOP, cheaper, {
        "districtFirstKgPrices": {"Colombo": "100.26", "Kandy": "205.90"},
    })
    before = business_state(store)
    code, updated = say(client, "confirm order", checkoutQuoteRevision=old)
    assert (code, updated["action"]) == (200, "confirm-order")
    assert "LKR 276.63" in updated["message"]
    new = updated["checkoutQuoteRevision"]
    assert new != old and business_state(store) == before
    assert_stale(client, store, old)
    assert_stale(client, store, [new])
    assert_stale(client, store, new, cart=[{"variantId": variant, "quantity": 1}])
    # The in-memory SDK does not apply server-timestamp transforms. Populate
    # those fields for the real descending Firestore history query.
    for ordinal, (path, row) in enumerate(list(store.documents.items())):
        if path.startswith(f"{SESSION_DOC}/messages/") and "createdAt" not in row:
            store.put(path, {**row, "createdAt": datetime(2026, 12, 1, tzinfo=timezone.utc)
                             + timedelta(seconds=ordinal)})
    response = client.get(MESSAGES, headers={"X-Chat-Session-Token": TOKEN})
    assert response.status_code == 200 and response.headers["Cache-Control"] == "no-store"
    approvals = {row["metadata"]["checkoutQuoteRevision"] for row in response.get_json()["messages"]
                 if "checkoutQuoteRevision" in row.get("metadata", {})}
    assert approvals == {old, new}
    # Legacy clients / deliberately typed confirmation remain supported.
    code, done = say(client, "confirm order")
    assert (code, done["action"]) == (200, "order-confirmed")
    assert_exact_order(store, done["order"], cheaper, 12561)


def test_unavailable_delivery_revokes_button_without_erasing_checkout_draft(checkout):
    client, store, variant, cheaper, fallback = checkout
    old = start_quote(client, store)
    exhaust_available_couriers(store, variant, cheaper, fallback)
    prior_draft = deepcopy(store.documents[SESSION_DOC]["customerDraft"])
    code, blocked = say(client, "confirm order", checkoutQuoteRevision=old)
    assert (code, blocked["action"], blocked["state"]) == (200, "checkout-delivery-unavailable", "awaiting-confirmation")
    assert blocked["checkoutQuoteInvalidated"] is True and "checkoutQuoteRevision" not in blocked
    assert blocked["invalidatedCheckoutQuoteRevision"] == old
    assert store.documents[SESSION_DOC]["customerDraft"] == prior_draft
    assert_stale(client, store, old)


def test_versioned_change_button_clears_only_the_current_authorization(checkout):
    client, store, _, _, _ = checkout
    revision = start_quote(client, store)
    before = business_state(store)
    code, editing = say(client, "change order", checkoutQuoteRevision=revision)
    assert (code, editing["action"], editing["state"]) == (200, "collect-name", "collecting-name")
    assert editing["checkoutQuoteInvalidated"] is True
    assert store.documents[SESSION_DOC].get("checkoutQuote") is None
    assert business_state(store) == before
    assert_stale(client, store, revision)


def test_revision_replaced_inside_order_transaction_cannot_commit_stock_or_an_order(checkout):
    client, store, _, _, _ = checkout
    revision = start_quote(client, store)
    before = business_state(store)
    rpc = store.client._firestore_api_internal
    real_commit = rpc.commit.side_effect
    fired = []

    def rpc_commit(request, **supplied):
        if (request["transaction"] and not fired
                and any(f"/documents/{BUSINESS}/orders/" in write.update.name for write in request["writes"])):
            fired.append(True)
            store.before_commit = lambda db: db.put(SESSION_DOC, {
                **db.documents[SESSION_DOC],
                "checkoutQuote": {**db.documents[SESSION_DOC]["checkoutQuote"], "revision": "newer-visible-card"},
            })
        return real_commit(request, **supplied)

    rpc.commit.side_effect = rpc_commit
    status, error = say(client, "confirm order", checkoutQuoteRevision=revision)
    assert fired
    assert (status, error["error"]["code"]) == (409, "checkout_quote_stale")
    assert store.documents[SESSION_DOC]["checkoutQuote"]["revision"] == "newer-visible-card"
    assert business_state(store) == before and not store.documents[SESSION_DOC].get("orderId")


def test_authenticated_old_card_cannot_claim_an_already_completed_order(checkout, monkeypatch):
    client, store, _, _, _ = checkout
    revision = start_quote(client, store)
    _, done = say(client, "confirm order")
    assert done["state"] == "completed"
    before = deepcopy(store.documents)
    monkeypatch.setattr("app.core.auth.firebase_auth.verify_id_token",
                        Mock(return_value={"uid": "fixture-owner", "email": "owner@example.test"}))
    sync = Mock(side_effect=AssertionError("ownership update on stale button"))
    monkeypatch.setattr(chat.realtime_access_service, "sync_chat_access", sync)
    resp = client.post(MESSAGES, headers={"Authorization": "Bearer fixture-token", "X-Chat-Session-Token": TOKEN},
                       json={"message": "confirm order", "checkoutQuoteRevision": revision})
    assert (resp.status_code, resp.get_json()["error"]["code"]) == (409, "checkout_quote_stale")
    assert store.documents == before
    sync.assert_not_called()


def test_an_in_flight_stale_requote_cannot_publish_over_a_newer_revision(checkout, monkeypatch):
    client, store, _, cheaper, _ = checkout
    old = start_quote(client, store)
    courier_service.update_courier(store.client, SHOP, cheaper, {
        "districtFirstKgPrices": {"Colombo": "100.26", "Kandy": "205.90"},
    })
    original = chat.checkout_requote_text
    drafts = deepcopy(store.documents[SESSION_DOC]["customerDraft"])

    def winner_came_first(*args, **kwargs):
        saved = store.documents[SESSION_DOC]
        store.put(SESSION_DOC, {**saved, "checkoutQuote": {**saved["checkoutQuote"], "revision": "won-elsewhere"}})
        return original(*args, **kwargs)

    monkeypatch.setattr(chat, "checkout_requote_text", winner_came_first)
    before = business_state(store)
    code, stale = say(client, "confirm order", checkoutQuoteRevision=old)
    assert (code, stale["error"]["code"]) == (409, "checkout_quote_stale")
    session = store.documents[SESSION_DOC]
    assert session["checkoutQuote"]["revision"] == "won-elsewhere" and session["customerDraft"] == drafts
    assert business_state(store) == before
    assert {row["metadata"]["checkoutQuoteRevision"] for path, row in store.documents.items()
            if path.startswith(f"{SESSION_DOC}/messages/") and "checkoutQuoteRevision" in row.get("metadata", {})} == {old}


@pytest.mark.parametrize("malformed", [
    "legacy-unstructured",
    ["unexpected"],
    {"revision": "invalid-සිංහල", "cart": {}},
    {"revision": "fixture-token", "cart": ["legacy-cart"]},
])
def test_malformed_saved_quote_is_rejected_without_writes_and_normal_chat_can_resume(checkout, malformed):
    client, store, _, _, _ = checkout
    revision = start_quote(client, store)
    store.put(SESSION_DOC, {**store.documents[SESSION_DOC], "checkoutQuote": malformed})
    assert_stale(client, store, revision)
    assert_stale(client, store, "non-ascii-සිංහල")
    before = business_state(store)
    code, ordinary = say(client, "show my cart")
    assert (code, ordinary["action"], ordinary["state"]) == (200, "show-cart", "awaiting-confirmation")
    assert ordinary["checkoutQuoteInvalidated"] is True
    assert store.documents[SESSION_DOC]["checkoutQuote"] is None
    assert business_state(store) == before
