from datetime import datetime, timedelta, timezone

from firebase_admin import firestore
from google.cloud.firestore_v1.base_query import FieldFilter

from app.core.errors import ApiError
from app.core.serialization import serialize_snapshot
from app.services.analytics_service import as_datetime, stream_report_snapshots
from app.services.numbers import non_negative_integer


SETTLEMENT_AMOUNTS = ("amountCollectedMinor", "courierChargeMinor", "receivedSettlementMinor")


def _settlement_amount_changes(payload):
    try:
        return {
            field: non_negative_integer(payload[field], "Settlement amount")
            for field in SETTLEMENT_AMOUNTS if field in payload
        }
    except ValueError as error:
        raise ApiError("validation_error", str(error), 422) from error


def _minor(value):
    try:
        return max(int(value or 0), 0)
    except (TypeError, ValueError):
        return 0


def _cod_balance(order):
    total = _minor(order.get("totalAmountMinor"))
    paid = _minor(order.get("paidAmountMinor"))
    saved_balance = order.get("balanceAmountMinor")
    return _minor(saved_balance) if saved_balance is not None else max(total - paid, 0)


def build_cod_reconciliation(orders, settlements=None, now=None, overdue_days=7):
    """Combine delivered COD orders with their independently saved settlements."""
    now = now or datetime.now(timezone.utc)
    settlements = settlements or []
    settlements_by_order = {
        item.get("orderId") or item.get("id"): item for item in settlements
    }
    rows = []

    for order in orders:
        balance = _cod_balance(order)
        if (
            order.get("fulfilmentStatus") != "delivered"
            or order.get("paymentMethod") not in {"cod", "deposit"}
            or balance <= 0
        ):
            continue

        order_id = order.get("id", "")
        settlement = settlements_by_order.get(order_id, {})
        collected = (
            _minor(settlement.get("amountCollectedMinor"))
            if "amountCollectedMinor" in settlement
            else balance
        )
        courier_charge = _minor(settlement.get("courierChargeMinor"))
        received = _minor(settlement.get("receivedSettlementMinor"))
        expected = max(collected - courier_charge, 0)
        delivered_at = (
            as_datetime(order.get("deliveredAt"))
            or as_datetime(order.get("updatedAt"))
            or as_datetime(order.get("createdAt"))
        )
        is_disputed = bool(settlement.get("isDisputed"))
        if is_disputed:
            status = "disputed"
        elif not settlement:
            status = "unreconciled"
        elif received == 0:
            status = "pending"
        elif received < expected:
            status = "partial"
        else:
            status = "reconciled"
        overdue = bool(
            delivered_at
            and delivered_at < now - timedelta(days=overdue_days)
            and status not in {"reconciled", "disputed"}
        )
        customer = order.get("customerSnapshot") or {}
        courier = order.get("courierSnapshot") or {}
        rows.append({
            "orderId": order_id,
            "orderNumber": order.get("orderNumber") or order_id,
            "customerName": customer.get("name") or order.get("customerName") or "Customer",
            "courierId": order.get("courierId") or courier.get("id") or "",
            "courierName": courier.get("name") or order.get("courierName") or "Unassigned",
            "deliveredAt": delivered_at.isoformat() if delivered_at else None,
            "expectedCollectionMinor": balance,
            "amountCollectedMinor": collected,
            "courierChargeMinor": courier_charge,
            "expectedSettlementMinor": expected,
            "receivedSettlementMinor": received,
            "varianceMinor": received - expected,
            "settlementDate": settlement.get("settlementDate"),
            "settlementReference": settlement.get("settlementReference", ""),
            "note": settlement.get("note", ""),
            "isDisputed": is_disputed,
            "status": status,
            "isOverdue": overdue,
        })

    rows.sort(key=lambda item: (item["isOverdue"], item["deliveredAt"] or ""), reverse=True)
    return {
        "summary": {
            "orderCount": len(rows),
            "expectedCollectionMinor": sum(item["expectedCollectionMinor"] for item in rows),
            "courierChargesMinor": sum(item["courierChargeMinor"] for item in rows),
            "expectedSettlementMinor": sum(item["expectedSettlementMinor"] for item in rows),
            "receivedSettlementMinor": sum(item["receivedSettlementMinor"] for item in rows),
            "varianceMinor": sum(item["varianceMinor"] for item in rows),
            "unreconciledCount": sum(item["status"] == "unreconciled" for item in rows),
            "overdueCount": sum(item["isOverdue"] for item in rows),
        },
        "entries": rows,
    }


def get_cod_reconciliation(database, business_id):
    reference = database.collection("businesses").document(business_id)
    # Match orders and settlements at one server read time while exhausting both bounded scans.
    read_time = reference.get().read_time
    # Only delivered orders can contribute; exclude other statuses before paying to read their documents.
    query = reference.collection("orders").where(filter=FieldFilter("fulfilmentStatus", "==", "delivered"))
    orders = [serialize_snapshot(item) for item in stream_report_snapshots(query, read_time)]
    settlements = [serialize_snapshot(item) for item in stream_report_snapshots(reference.collection("codSettlements"), read_time)]
    return build_cod_reconciliation(orders, settlements)


def update_cod_settlement(database, business_id, order_id, payload, user_id):
    reference = database.collection("businesses").document(business_id)
    order_snapshot = reference.collection("orders").document(order_id).get()
    if not order_snapshot.exists:
        raise ApiError("order_not_found", "Order not found.", 404)
    order = {"id": order_snapshot.id, **order_snapshot.to_dict()}
    if order.get("fulfilmentStatus") != "delivered" or _cod_balance(order) <= 0:
        raise ApiError("invalid_cod_settlement", "Only a delivered order with a COD balance can be reconciled.", 422)

    changes = _settlement_amount_changes(payload)
    for field, limit in (("settlementDate", 20), ("settlementReference", 120), ("note", 500)):
        if field in payload:
            changes[field] = str(payload[field] or "").strip()[:limit]
    if "isDisputed" in payload:
        changes["isDisputed"] = bool(payload["isDisputed"])
    changes.update({
        "orderId": order_id,
        "updatedAt": firestore.SERVER_TIMESTAMP,
        "updatedBy": user_id,
    })
    settlement_reference = reference.collection("codSettlements").document(order_id)
    if not settlement_reference.get().exists:
        changes["createdAt"] = firestore.SERVER_TIMESTAMP
    settlement_reference.set(changes, merge=True)
    return get_cod_reconciliation(database, business_id)


def update_bulk_cod_settlements(database, business_id, payload, user_id):
    """Update multiple COD settlements in batch."""
    reference = database.collection("businesses").document(business_id)
    raw_settlements = payload.get("settlements")
    order_ids = payload.get("orderIds")
    shared_data = payload.get("settlementData") or payload

    settlements_to_apply = []
    if isinstance(raw_settlements, list) and len(raw_settlements) > 0:
        settlements_to_apply = raw_settlements
    elif isinstance(order_ids, list) and len(order_ids) > 0:
        if not isinstance(shared_data, dict):
            raise ApiError("validation_error", "Enter valid settlement data.", 422)
        for oid in order_ids:
            item = dict(shared_data)
            item["orderId"] = oid
            settlements_to_apply.append(item)
    else:
        raise ApiError("validation_error", "No orders specified for bulk settlement.", 422)

    # Validate every amount before committing the first chunk.
    prepared = []
    for item in settlements_to_apply:
        if not isinstance(item, dict):
            raise ApiError("validation_error", "Enter valid settlement data.", 422)
        prepared.append((item, _settlement_amount_changes(item)))

    # Process settlements in batches of 400
    chunk_size = 400
    for i in range(0, len(prepared), chunk_size):
        chunk = prepared[i : i + chunk_size]
        batch = database.batch()

        for item, amounts in chunk:
            order_id = item.get("orderId")
            if not order_id:
                continue

            order_snapshot = reference.collection("orders").document(order_id).get()
            if not order_snapshot.exists:
                continue
            order = {"id": order_snapshot.id, **order_snapshot.to_dict()}
            if order.get("fulfilmentStatus") != "delivered":
                continue
            balance = _cod_balance(order)
            if balance <= 0:
                continue

            changes = {
                **amounts,
                "orderId": order_id,
                "updatedAt": firestore.SERVER_TIMESTAMP,
                "updatedBy": user_id,
            }

            # Manual edits keep omitted amounts unchanged. Only explicit full
            # settlement records receipt of the difference automatically.
            if item.get("autoFullSettlement") is True or item.get("fullSettlement") is True:
                collected = changes.setdefault("amountCollectedMinor", balance)
                courier_charge = changes.setdefault("courierChargeMinor", 0)
                changes.setdefault("receivedSettlementMinor", max(collected - courier_charge, 0))

            for field, limit in (("settlementDate", 20), ("settlementReference", 120), ("note", 500)):
                if field in item:
                    changes[field] = str(item[field] or "").strip()[:limit]
            if "isDisputed" in item:
                changes["isDisputed"] = bool(item["isDisputed"])

            settlement_ref = reference.collection("codSettlements").document(order_id)
            batch.set(settlement_ref, changes, merge=True)

        batch.commit()

    return get_cod_reconciliation(database, business_id)

