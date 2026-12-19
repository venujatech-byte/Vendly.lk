"""Check persisted COD money through the ordinary authenticated seller routes."""

from copy import deepcopy
from datetime import datetime, timezone
from unittest.mock import Mock

import pytest

from app import create_app
from firestore_memory import MemoryFirestore
from scripts.replay_lk_storefront import offline_sockets


TENANT = "businesses/cod-fixture"
ORDERS = f"{TENANT}/orders"
SETTLEMENTS = f"{TENANT}/codSettlements"
REPORT = f"/api/v1/{TENANT}/analytics/cod-reconciliation"
AUTH = {"Authorization": "Bearer local-fixture-token"}
TOTAL, DEPOSIT, DUE, FEE, RECEIPT = 100508, 33003, 67505, 1201, 66304
# Local 00:15 on December 1; later payment edits cannot move the delivery day.
DELIVERED = datetime(2026, 11, 30, 18, 45, tzinfo=timezone.utc)


def _order(**changes):
    return {
        "orderNumber": "VD-000999", "paymentMethod": "deposit", "paymentStatus": "partially-paid",
        "fulfilmentStatus": "delivered", "totalAmountMinor": TOTAL, "paidAmountMinor": DEPOSIT,
        "balanceAmountMinor": DUE, "statusHistory": [{"to": "delivered", "changedAt": DELIVERED}],
        "updatedAt": datetime(2026, 12, 2, 1, tzinfo=timezone.utc),
        **changes,
    }


@pytest.fixture
def seller(monkeypatch):
    store = MemoryFirestore()
    store.put(TENANT, {"name": "Fictional courier shop"})
    store.put(f"{TENANT}/members/fixture-seller", {"role": "owner", "status": "active", "permissions": []})
    store.put(f"{ORDERS}/partial", _order())
    monkeypatch.setattr("app.initialize_firebase", Mock())
    monkeypatch.setattr("app.core.config.load_dotenv", Mock())
    monkeypatch.setattr("app.core.auth.firebase_auth.verify_id_token", Mock(return_value={"uid": "fixture-seller"}))
    for module in ("app.core.authorization", "app.api.analytics", "app.api.orders"):
        monkeypatch.setattr(f"{module}.get_firestore_client", lambda: store.client)
    notify = Mock()
    monkeypatch.setattr("app.services.order_service.send_payment_recorded_chat_message", notify)
    network = Mock()
    with offline_sockets(network):
        app = create_app({"TESTING": True, "AI_PROVIDER": "none", "RATELIMIT_STORAGE_URI": "memory://"})
        yield app.test_client(), store, notify
    network.assert_not_called()


def _read(client):
    response = client.get(REPORT, headers=AUTH)
    assert response.status_code == 200
    return response.get_json()["reconciliation"]


def _save(client, fields, order_id="partial"):
    return client.patch(f"{REPORT}/{order_id}", headers=AUTH, json=fields)


def _pay(client, amount=TOTAL, order_id="partial"):
    return client.patch(f"/api/v1/{ORDERS}/{order_id}/payment", headers=AUTH, json={"paidAmountMinor": amount})


def _bulk(client, fields):
    return client.post(f"{REPORT}/bulk", headers=AUTH, json={"settlements": fields})


def test_saved_partial_deposit_receipt_remains_in_report_after_mark_as_paid(seller):
    client, store, notify = seller
    receipt_path = f"{SETTLEMENTS}/partial"
    before_order = deepcopy(store.documents[f"{ORDERS}/partial"])
    assert _save(client, {"courierChargeMinor": FEE, "note": "fee entered", "openingCollectionMinor": 1}).status_code == 200
    assert "openingCollectionMinor" not in store.documents[receipt_path]

    saved = _save(client, {"receivedSettlementMinor": RECEIPT, "settlementDate": "2026-12-01",
                           "settlementReference": "FIX-RECEIPT", "openingCollectionMinor": 1})
    assert saved.status_code == 200
    before = saved.get_json()["reconciliation"]
    entry, = before["entries"]
    assert entry["status"] == "reconciled" and not entry["isHistorical"]
    assert (entry["expectedCollectionMinor"], entry["courierChargeMinor"], entry["expectedSettlementMinor"],
            entry["receivedSettlementMinor"], entry["varianceMinor"]) == (DUE, FEE, RECEIPT, RECEIPT, 0)
    assert store.documents[receipt_path]["openingCollectionMinor"] == DUE
    assert store.documents[f"{ORDERS}/partial"] == before_order
    notify.assert_not_called()

    paid = _pay(client)
    assert paid.status_code == 200
    order = paid.get_json()["order"]
    assert (order["paidAmountMinor"], order["balanceAmountMinor"], order["paymentStatus"], order["paymentMethod"]) == (
        TOTAL, 0, "paid", "deposit",
    )
    snapshot = deepcopy(store.documents)
    report = _read(client)
    assert _read(client) == report and store.documents == snapshot
    saved_row, = report["entries"]
    assert saved_row["isHistorical"] and not saved_row["historicalBasisUnknown"]
    assert saved_row["amountCollectedMinor"] is None  # only the receipt was entered
    assert saved_row["status"] == "reconciled" and not saved_row["isOverdue"]
    assert report["summary"] == before["summary"]
    assert saved_row["settlementDate"] == "2026-12-01" and saved_row["settlementReference"] == "FIX-RECEIPT"
    assert saved_row["deliveredAt"] == DELIVERED.isoformat()
    assert _save(client, {"receivedSettlementMinor": 0}).status_code == 422
    assert _bulk(client, [{"orderId": "partial", "autoFullSettlement": True}]).status_code == 200
    assert store.documents == snapshot
    notify.assert_called_once()


def test_existing_legacy_receipts_keep_known_money_but_not_an_invented_opening_basis(seller):
    client, store, _ = seller
    closed = _order(paymentStatus="paid", paidAmountMinor=TOTAL, balanceAmountMinor=0)
    for key in ("old", "zero", "collection-only", "note-only", "prepaid", "returned"):
        store.put(f"{ORDERS}/{key}", {
            **closed, **({"paymentMethod": "paid"} if key == "prepaid" else {}),
            **({"fulfilmentStatus": "returned"} if key == "returned" else {}),
        })
    # Explicit cents, including zero, are real values. Unset facts are not.
    store.put(f"{SETTLEMENTS}/old", {"receivedSettlementMinor": 66299, "courierChargeMinor": 1201,
                                    "settlementDate": "2026-12-01"})
    store.put(f"{SETTLEMENTS}/zero", {"amountCollectedMinor": 0, "receivedSettlementMinor": 0})
    store.put(f"{SETTLEMENTS}/collection-only", {"amountCollectedMinor": 300})
    store.put(f"{SETTLEMENTS}/note-only", {"note": "No money recorded"})
    store.put(f"{SETTLEMENTS}/prepaid", {"receivedSettlementMinor": 600})
    store.put(f"{SETTLEMENTS}/returned", {"receivedSettlementMinor": 700})
    unchanged = deepcopy(store.documents)
    report = _read(client)
    assert report["summary"]["receivedSettlementMinor"] == 66299
    assert report["summary"]["historicalUnknownBasisCount"] == 3
    rows = {row["orderId"]: row for row in report["entries"]}
    assert set(rows) == {"partial", "old", "zero", "collection-only"}
    for key in ("old", "zero", "collection-only"):
        row = rows[key]
        assert row["isHistorical"] and row["historicalBasisUnknown"] and row["status"] == "historical"
        assert (row["expectedCollectionMinor"], row["expectedSettlementMinor"], row["varianceMinor"]) == (None, None, None)
        assert not row["isOverdue"]
    assert rows["old"]["receivedSettlementMinor"] == 66299 and rows["old"]["courierChargeMinor"] == 1201
    assert rows["old"]["amountCollectedMinor"] is None and rows["zero"]["amountCollectedMinor"] == 0
    assert rows["zero"]["receivedSettlementMinor"] == 0 and rows["collection-only"]["receivedSettlementMinor"] is None
    assert store.documents == unchanged


def test_bulk_preserves_first_opening_basis_and_distinguishes_zero_from_missing_receipt(seller):
    client, store, _ = seller
    receipt_path = f"{SETTLEMENTS}/partial"
    first = _bulk(client, [{"orderId": "partial", "amountCollectedMinor": 0, "courierChargeMinor": 0}])
    assert first.status_code == 200 and store.documents[receipt_path]["openingCollectionMinor"] == DUE
    assert "receivedSettlementMinor" not in store.documents[receipt_path]
    assert _pay(client, TOTAL - 10000).status_code == 200
    updated = _bulk(client, [{"orderId": "partial", "receivedSettlementMinor": 0, "openingCollectionMinor": 1,
                              "settlementDate": "2026-12-01"}])
    assert updated.status_code == 200
    row, = updated.get_json()["reconciliation"]["entries"]
    assert row["expectedCollectionMinor"] == DUE and row["expectedSettlementMinor"] == 0 and row["status"] == "reconciled"
    assert store.documents[receipt_path]["openingCollectionMinor"] == DUE
    assert _pay(client).status_code == 200
    row, = _read(client)["entries"]
    assert row["isHistorical"] and row["amountCollectedMinor"] == row["receivedSettlementMinor"] == 0


@pytest.mark.parametrize("bulk", [False, True])
def test_payment_race_cannot_record_new_receipt_against_a_closed_order(seller, bulk):
    client, store, _ = seller

    def close(current):
        path = f"{ORDERS}/partial"
        current.put(path, {**current.documents[path], "paymentStatus": "paid", "paidAmountMinor": TOTAL,
                           "balanceAmountMinor": 0})

    store.before_commit = close
    fields = {"orderId": "partial", "receivedSettlementMinor": RECEIPT, "courierChargeMinor": FEE}
    response = _bulk(client, [fields]) if bulk else _save(client, fields)
    assert response.status_code == (200 if bulk else 422)
    assert f"{SETTLEMENTS}/partial" not in store.documents
    assert not _read(client)["entries"]


def test_competing_receipt_keeps_first_basis_when_balance_changes(seller):
    client, store, _ = seller
    receipt_path = f"{SETTLEMENTS}/partial"

    def first_writer(current):
        current.put(receipt_path, {"orderId": "partial", "openingCollectionMinor": DUE,
                                   "receivedSettlementMinor": RECEIPT, "courierChargeMinor": FEE})
        path = f"{ORDERS}/partial"
        current.put(path, {**current.documents[path], "paidAmountMinor": DEPOSIT + 1000,
                           "balanceAmountMinor": DUE - 1000})

    store.before_commit = first_writer
    response = _save(client, {"amountCollectedMinor": DUE, "note": "Collected figure checked"})
    assert response.status_code == 200
    saved = store.documents[receipt_path]
    assert (saved["openingCollectionMinor"], saved["receivedSettlementMinor"], saved["courierChargeMinor"]) == (
        DUE, RECEIPT, FEE,
    )
    assert saved["note"] == "Collected figure checked"
    assert store.documents[f"{ORDERS}/partial"]["balanceAmountMinor"] == DUE - 1000


@pytest.mark.parametrize("close_before_edit", [False, True])
def test_editing_payment_label_keeps_only_recorded_courier_cash_without_live_expectations(seller, close_before_edit):
    client, store, notify = seller
    receipt_path = f"{SETTLEMENTS}/partial"
    order_path = f"{ORDERS}/partial"
    store.put(order_path, {**store.documents[order_path], "courierId": "initial-courier",
                           "courierSnapshot": {"name": "Fictional initial courier"}})
    store.put(f"{TENANT}/couriers/editable-courier", {"name": "Fictional replacement courier", "status": "active"})
    posted = _save(client, {"receivedSettlementMinor": RECEIPT - 100, "courierChargeMinor": FEE,
                            "settlementDate": "2026-12-01", "settlementReference": "FIX-PARTIAL"})
    assert posted.status_code == 200
    if close_before_edit:
        assert _pay(client).status_code == 200
    before = _read(client)
    old, = before["entries"]
    saved_receipt = deepcopy(store.documents[receipt_path])
    assert old["expectedSettlementMinor"] == RECEIPT and old["varianceMinor"] == -100
    assert old["courierName"] == "Fictional initial courier"
    assert saved_receipt["openingCollectionMinor"] == DUE
    order = deepcopy(store.documents[order_path])
    assert client.patch(f"/api/v1/{order_path}", headers=AUTH,
                        json={"paymentMethod": "paid", "courierId": "editable-courier"}).status_code == 200
    assert store.documents[receipt_path] == saved_receipt
    assert all(store.documents[order_path][name] == order[name] for name in (
        "totalAmountMinor", "paidAmountMinor", "balanceAmountMinor", "paymentStatus",
    ))

    unchanged = deepcopy(store.documents)
    report = _read(client)
    new, = report["entries"]
    assert new["status"] == "historical" and new["isHistorical"] and not new["isOverdue"]
    assert not new["historicalBasisUnknown"]
    assert new["receivedSettlementMinor"] == old["receivedSettlementMinor"] == RECEIPT - 100
    assert new["courierChargeMinor"] == FEE and new["amountCollectedMinor"] is None
    assert (new["courierId"], new["courierName"]) == ("", "Courier not recorded")
    assert (new["expectedCollectionMinor"], new["expectedSettlementMinor"], new["varianceMinor"]) == (None, None, None)
    assert (new["deliveredAt"], new["settlementDate"], new["settlementReference"]) == (
        old["deliveredAt"], "2026-12-01", "FIX-PARTIAL",
    )
    assert report["summary"] == {
        "orderCount": 1, "expectedCollectionMinor": 0, "courierChargesMinor": FEE,
        "expectedSettlementMinor": 0, "receivedSettlementMinor": RECEIPT - 100, "varianceMinor": 0,
        "historicalUnknownBasisCount": 0, "unreconciledCount": 0, "overdueCount": 0,
    }
    assert _read(client) == report and store.documents == unchanged
    assert _save(client, {"receivedSettlementMinor": 1}).status_code == 422
    assert _bulk(client, [{"orderId": "partial", "autoFullSettlement": True,
                           "receivedSettlementMinor": 1}]).status_code == 200
    assert _read(client) == report and store.documents == unchanged
    assert notify.call_count == int(close_before_edit)


def test_reclassified_non_cod_order_needs_real_persisted_remit_and_matching_provenance(seller):
    client, store, _ = seller
    paid = _order(paymentMethod="paid", paymentStatus="paid", paidAmountMinor=TOTAL, balanceAmountMinor=0)
    proof = {"receivedSettlementMinor": RECEIPT, "openingCollectionMinor": DUE}
    for key, fields in {
        "notes-only": {"note": "Not evidence", "openingCollectionMinor": DUE},
        "fee-only": {"courierChargeMinor": FEE, "openingCollectionMinor": DUE},
        "collection-only": {"amountCollectedMinor": DUE, "openingCollectionMinor": DUE},
        "zero-receipt": {**proof, "receivedSettlementMinor": 0},
        "zero-opening": {**proof, "openingCollectionMinor": 0},
        "missing-provenance": {"receivedSettlementMinor": RECEIPT},
        "floating-provenance": {**proof, "openingCollectionMinor": float(DUE)},
        "text-provenance": {**proof, "openingCollectionMinor": str(DUE)},
        "floating-receipt": {**proof, "receivedSettlementMinor": float(RECEIPT)},
        "boolean-receipt": {**proof, "receivedSettlementMinor": True},
        "negative-receipt": {**proof, "receivedSettlementMinor": -1},
        "wrong-order-link": {**proof, "orderId": "a-different-order"},
        "mismatched-document": {**proof, "id": "mismatched-document", "orderId": "mismatched-document"},
        "not-delivered": proof,
        "returned": proof,
        "unrecognized-method": proof,
        "other-tenant-only": {},
        "generic-bank-receipt": {},
    }.items():
        status = {"not-delivered": "shipped", "returned": "returned"}.get(key, "delivered")
        method = "unexpected-method" if key == "unrecognized-method" else "paid"
        store.put(f"{ORDERS}/{key}", {**paid, "fulfilmentStatus": status, "paymentMethod": method,
                                      "paymentReceipts": [{"amountMinor": RECEIPT, "url": "https://example.test"}]})
        if key == "mismatched-document":
            store.put(f"{SETTLEMENTS}/different-id", {"orderId": key, **fields})
        elif fields:
            store.put(f"{SETTLEMENTS}/{key}", {"orderId": key, **fields})
    store.put("businesses/unrelated-fixture/codSettlements/other-tenant-only",
              {"orderId": "other-tenant-only", **proof})
    unchanged = deepcopy(store.documents)
    report = _read(client)
    assert [row["orderId"] for row in report["entries"]] == ["partial"]
    assert report["summary"]["receivedSettlementMinor"] == 0 and store.documents == unchanged


def test_restored_remittance_never_derives_a_courier_fee_or_replaces_other_rows(seller):
    client, store, _ = seller
    assert _save(client, {"receivedSettlementMinor": RECEIPT}).status_code == 200
    assert _save(client, {"note": "existing receipt"}, order_id="partial").status_code == 200
    assert client.patch(f"/api/v1/{ORDERS}/partial", headers=AUTH, json={"paymentMethod": "paid"}).status_code == 200
    store.put(f"{ORDERS}/still-live", _order(paymentMethod="cod"))
    report = _read(client)
    by_order = {row["orderId"]: row for row in report["entries"]}
    assert by_order["partial"]["courierChargeMinor"] is None
    assert by_order["partial"]["expectedSettlementMinor"] is None
    assert by_order["still-live"]["expectedSettlementMinor"] == DUE
    assert report["summary"]["expectedSettlementMinor"] == DUE
    assert report["summary"]["receivedSettlementMinor"] == RECEIPT
