"""The seller's real ledger route records exact minor units, without cloud traffic."""

from unittest.mock import Mock

import pytest

from app import create_app
from app.services.numbers import MAX_INTEGER
from firestore_memory import MemoryFirestore


@pytest.fixture
def ledger_entry(monkeypatch):
    db = MemoryFirestore()
    business = "businesses/fixture-shop"
    db.put(business, {})
    db.put(f"{business}/members/seller", {"role": "owner", "status": "active"})
    monkeypatch.setattr("app.initialize_firebase", Mock())
    monkeypatch.setattr("app.core.auth.firebase_auth.verify_id_token", Mock(return_value={"uid": "seller"}))
    monkeypatch.setattr("app.core.authorization.get_firestore_client", lambda: db.client)
    monkeypatch.setattr("app.api.analytics.get_firestore_client", lambda: db.client)
    client = create_app({"TESTING": True}).test_client()

    def submit(amount_fields):
        return client.post("/api/v1/businesses/fixture-shop/analytics/ledger/entries",
                           headers={"Authorization": "Bearer fixture"},
                           json={"description": "Synthetic supplier receipt", **amount_fields})

    return submit, db


@pytest.mark.parametrize(("fields", "expected"), [
    ({"amount": "1.005"}, 101),
    ({"amount": "1899.50"}, 189950),
    ({"amount": "92233720368547758.07"}, MAX_INTEGER),
    ({"amountMinor": "190027"}, 190027),
    ({"amountMinor": 202, "amount": "2.03"}, 202),  # Legacy clients can supply both.
])
def test_ledger_keeps_exact_decimal_and_existing_whole_minor_units(ledger_entry, fields, expected):
    post, db = ledger_entry
    response = post(fields)
    assert response.status_code == 201, response.get_json()
    entry = response.get_json()["entry"]
    assert entry["amountMinor"] == expected and entry["createdBy"] == "seller"
    assert db.documents[f"businesses/fixture-shop/ledgerEntries/{entry['id']}"]["amountMinor"] == expected


@pytest.mark.parametrize("fields", [
    {"amountMinor": 110.75},
    {"amountMinor": True},
    {"amountMinor": str(MAX_INTEGER + 1)},
    {"amount": "0.004"},
    {"amount": "92233720368547758.08"},
    {"amount": "NaN"},
    {"amount": "Infinity"},
    {"amount": "-1.00"},
    {},
])
def test_invalid_amount_does_not_create_a_ledger_entry(ledger_entry, fields):
    post, db = ledger_entry
    response = post(fields)
    assert response.status_code == 422, response.get_json()
    assert not any("/ledgerEntries/" in path for path in db.documents)
    assert db.commits == 0
