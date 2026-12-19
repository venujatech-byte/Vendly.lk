from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

import pytest

from app.core.errors import ApiError
from app.services.cod_reconciliation_service import (
    build_cod_reconciliation, update_bulk_cod_settlements, update_cod_settlement,
)
from firestore_memory import MemoryFirestore


def test_cod_reconciliation_calculates_partial_settlement_and_skips_ineligible_orders():
    now = datetime(2026, 8, 30, 12, tzinfo=timezone.utc)
    result = build_cod_reconciliation(
        [
            {
                "id": "o1", "orderNumber": "VD-1", "fulfilmentStatus": "delivered",
                "paymentMethod": "cod", "totalAmountMinor": 100000,
                "paidAmountMinor": 0, "updatedAt": now - timedelta(days=2),
                "customerSnapshot": {"name": "Nimal"},
                "courierSnapshot": {"name": "Koombiyo"},
            },
            {"id": "o2", "fulfilmentStatus": "packed", "paymentMethod": "cod", "totalAmountMinor": 50000},
            {"id": "o3", "fulfilmentStatus": "delivered", "paymentMethod": "paid", "totalAmountMinor": 50000},
        ],
        [{"orderId": "o1", "amountCollectedMinor": 100000, "courierChargeMinor": 10000, "receivedSettlementMinor": 60000}],
        now=now,
    )
    assert result["summary"]["orderCount"] == 1
    assert result["summary"]["expectedSettlementMinor"] == 90000
    assert result["summary"]["varianceMinor"] == -30000
    assert result["entries"][0]["status"] == "partial"


def test_cod_reconciliation_marks_old_unrecorded_orders_overdue():
    now = datetime(2026, 8, 30, 12, tzinfo=timezone.utc)
    result = build_cod_reconciliation([{
        "id": "o1", "fulfilmentStatus": "delivered", "paymentMethod": "deposit",
        "totalAmountMinor": 120000, "paidAmountMinor": 20000,
        "updatedAt": now - timedelta(days=10),
    }], now=now)
    assert result["entries"][0]["expectedCollectionMinor"] == 100000
    assert result["entries"][0]["expectedSettlementMinor"] == 100000
    assert result["entries"][0]["status"] == "unreconciled"
    assert result["entries"][0]["isOverdue"] is True
    assert result["summary"]["overdueCount"] == 1


def test_update_bulk_cod_settlements_records_multiple_orders():
    store = MemoryFirestore()
    for order_id, total in (("o1", 500000), ("o2", 300000)):
        store.put(f"businesses/biz_1/orders/{order_id}", {
            "orderNumber": order_id, "fulfilmentStatus": "delivered", "paymentMethod": "cod",
            "totalAmountMinor": total, "paidAmountMinor": 0, "balanceAmountMinor": total,
        })
    result = update_bulk_cod_settlements(
        store.client, "biz_1", {
            "orderIds": ["o1", "o2"],
            "settlementData": {
                "settlementDate": "2026-09-13", "settlementReference": "BATCH-001",
                "autoFullSettlement": True, "courierChargeMinor": 35000,
            },
        }, "user_1",
    )
    assert store.commits == 1 and "summary" in result
    for order_id, basis, received in (("o1", 500000, 465000), ("o2", 300000, 265000)):
        saved = store.documents[f"businesses/biz_1/codSettlements/{order_id}"]
        assert saved["openingCollectionMinor"] == basis
        assert saved["receivedSettlementMinor"] == received
        assert saved["settlementDate"] == "2026-09-13"


@pytest.fixture
def cod_store():
    store = MemoryFirestore()
    store.put("businesses/biz/orders/o1", {
        "fulfilmentStatus": "delivered", "paymentMethod": "cod", "totalAmountMinor": 500000,
    })
    store.put("businesses/biz/codSettlements/o1", {
        "orderId": "o1", "amountCollectedMinor": 490000,
        "courierChargeMinor": 25000, "receivedSettlementMinor": 400000,
    })
    return store


def test_bulk_manual_note_does_not_overwrite_amounts_or_infer_cash(cod_store):
    result = update_bulk_cod_settlements(cod_store.client, "biz", {"settlements": [{
        "orderId": "o1", "note": "Bank entry checked", "courierChargeMinor": 30000,
    }]}, "seller")
    assert result["entries"][0]["receivedSettlementMinor"] == 400000
    assert result["entries"][0]["status"] == "partial"
    settlement = cod_store.documents["businesses/biz/codSettlements/o1"]
    assert settlement["note"] == "Bank entry checked"
    assert settlement["amountCollectedMinor"] == 490000
    assert settlement["courierChargeMinor"] == 30000


def test_bulk_manual_expected_amount_does_not_record_received_money(cod_store):
    cod_store.put("businesses/biz/orders/o2", {
        "fulfilmentStatus": "delivered", "paymentMethod": "deposit",
        "totalAmountMinor": 500000, "paidAmountMinor": 100000,
    })
    result = update_bulk_cod_settlements(cod_store.client, "biz", {"settlements": [{
        "orderId": "o2", "amountCollectedMinor": 400000, "courierChargeMinor": 25000,
    }]}, "seller")
    entry = next(row for row in result["entries"] if row["orderId"] == "o2")
    assert entry["expectedSettlementMinor"] == 375000
    assert entry["receivedSettlementMinor"] == 0
    assert entry["status"] == "pending"


def test_bulk_amount_validation_runs_before_any_batch_is_started():
    database = MagicMock()
    settlements = [{"orderId": f"o{number}", "receivedSettlementMinor": 200000} for number in range(400)]
    settlements.append({"orderId": "last", "receivedSettlementMinor": 2000.5})
    with pytest.raises(ApiError, match="whole number"):
        update_bulk_cod_settlements(database, "biz", {"settlements": settlements}, "seller")
    database.batch.assert_not_called()
    database.transaction.assert_not_called()


def test_single_cod_settlement_rejects_fractional_minor_units(cod_store):
    with pytest.raises(ApiError, match="whole number"):
        update_cod_settlement(cod_store.client, "biz", "o1", {"courierChargeMinor": 25000.5}, "seller")
    assert cod_store.commits == 0

