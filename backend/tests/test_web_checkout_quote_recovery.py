"""Read-only authority for reopened/stale storefront checkout cards."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

from app.services import public_chat_service as chat
from test_guest_checkout_courier_availability import (
    MESSAGES, SESSION_DOC, TOKEN, assert_exact_order, checkout, say,
)
from test_web_checkout_quote_revision import start_quote


def get_history(client, store, *, token=TOKEN, signed=False):
    # Firestore's timestamp transform isn't simulated by the fixture.
    for ordinal, (path, row) in enumerate(list(store.documents.items())):
        if path.startswith(f"{SESSION_DOC}/messages/") and "createdAt" not in row:
            store.put(path, {**row, "createdAt": datetime(2026, 12, 1, tzinfo=timezone.utc)
                             + timedelta(seconds=ordinal)})
    headers = {"X-Chat-Session-Token": token}
    if signed:
        headers["Authorization"] = "Bearer synthetic"
    before = deepcopy(store.documents)
    reply = client.get(MESSAGES + "?checkout=1&limit=25", headers=headers)
    assert store.documents == before  # No new draft, provider turn, or order.
    return reply


def test_first_guest_checkout_can_recover_its_current_quote_without_editing_or_repeating_checkout(checkout):
    client, store, variant, cheaper, _ = checkout
    revision = start_quote(client, store)
    assert "orderId" not in store.documents[SESSION_DOC]  # No past order can seed local restore.
    reply = get_history(client, store)
    assert reply.status_code == 200 and reply.headers["Cache-Control"] == "no-store"
    body = reply.get_json()
    assert body["checkout"] == {"state": "awaiting-confirmation", "quoteRevision": revision, "basket": {variant: 2}}
    card, = [row for row in body["messages"] if row.get("metadata", {}).get("checkoutQuoteRevision") == revision]
    assert card["metadata"]["action"] == "confirm-order" and card["role"] == "assistant"
    assert card["metadata"]["cartSummary"][0]["variantId"] == variant
    assert card["metadata"]["cartSummary"][0]["quantity"] == 2
    assert "customerDraft" not in card["metadata"]
    # A changed browser cart is not authorized just because it has the revision.
    snapshot = deepcopy(store.documents)
    for command in ("confirm order", "change order"):
        code, stale = say(client, command, checkoutQuoteRevision=revision, cart=[])
        assert code == 409 and stale["error"]["code"] == "checkout_quote_stale"
        assert "Load the latest quote" in stale["error"]["message"]
        assert "change order" not in stale["error"]["message"]
        assert store.documents == snapshot
        assert get_history(client, store).get_json()["checkout"] == {
            "state": "awaiting-confirmation", "quoteRevision": revision, "basket": {variant: 2},
        }
    # A newly opened, untouched browser does not upload its empty local cart.
    code, done = say(client, "confirm order", checkoutQuoteRevision=revision)
    assert code == 200 and done["action"] == "order-confirmed"
    assert_exact_order(store, done["order"], cheaper, 12560)


def test_reopening_completed_chat_cannot_restore_button_from_old_private_history(checkout, monkeypatch):
    client, store, _, _, _ = checkout
    revision = start_quote(client, store)
    code, done = say(client, "confirm order", checkoutQuoteRevision=revision)
    assert code == 200 and done["state"] == "completed"
    monkeypatch.setattr("app.core.auth.firebase_auth.verify_id_token",
                        Mock(return_value={"uid": "fictional-customer", "email": "fixture@example.test"}))
    no_contact = Mock(side_effect=AssertionError("read-only history contacted seller"))
    monkeypatch.setattr(chat, "notify_seller_attention", no_contact)
    response = get_history(client, store, signed=True)
    assert response.status_code == 200
    body = response.get_json()
    assert body["checkout"] == {"state": "completed", "quoteRevision": None, "basket": None}
    assert any(row.get("metadata", {}).get("checkoutQuoteRevision") == revision for row in body["messages"])
    assert get_history(client, store, token="invalid").status_code == 401
    no_contact.assert_not_called()
