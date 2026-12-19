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


def _recorded_minor(settlement, field):
    """Keep explicitly recorded zero separate from an absent or unusable amount."""
    try:
        return non_negative_integer(settlement.get(field), "Settlement amount")
    except ValueError:
        return None


def _collection_basis(settlement):
    return _recorded_minor(settlement, "openingCollectionMinor") or None


def _eligible_balance(order):
    if order.get("fulfilmentStatus") == "delivered" and order.get("paymentMethod") in {"cod", "deposit"}:
        return _cod_balance(order)
    return None


def _delivered_at(order):
    if delivered_at := as_datetime(order.get("deliveredAt")):
        return delivered_at
    # The ordinary status transition writes history, not deliveredAt. Later
    # payment postings move updatedAt without changing the delivery day.
    history = order.get("statusHistory")
    for event in reversed(history if isinstance(history, list) else []):
        if isinstance(event, dict) and event.get("to") == "delivered":
            if delivered_at := as_datetime(event.get("changedAt")):
                return delivered_at
    return as_datetime(order.get("updatedAt")) or as_datetime(order.get("createdAt"))


def _settlement_changes(order_id, balance, item, amounts, settlement, user_id, *, allow_automatic=False):
    changes = dict(amounts)
    basis = _collection_basis(settlement)
    if allow_automatic and (item.get("autoFullSettlement") is True or item.get("fullSettlement") is True):
        prior_collection = _recorded_minor(settlement, "amountCollectedMinor")
        collected = changes.setdefault(
            "amountCollectedMinor", prior_collection if prior_collection is not None else basis or balance,
        )
        fee = changes.setdefault("courierChargeMinor", _recorded_minor(settlement, "courierChargeMinor") or 0)
        changes.setdefault("receivedSettlementMinor", max(collected - fee, 0))
    # Reading a report, saving a note, or adding a fee doesn't establish that
    # any collection or receipt was actually recorded.
    if basis is None and {"amountCollectedMinor", "receivedSettlementMinor"} & changes.keys():
        changes["openingCollectionMinor"] = balance
    for field, limit in (("settlementDate", 20), ("settlementReference", 120), ("note", 500)):
        if field in item:
            changes[field] = str(item[field] or "").strip()[:limit]
    if "isDisputed" in item:
        changes["isDisputed"] = bool(item["isDisputed"])
    changes.update({"orderId": order_id, "updatedAt": firestore.SERVER_TIMESTAMP, "updatedBy": user_id})
    return changes


def build_cod_reconciliation(orders, settlements=None, now=None, overdue_days=7):
    """Combine delivered COD orders with their independently saved settlements."""
    now = now or datetime.now(timezone.utc)
    settlements = settlements or []
    settlements_by_order = {
        item.get("orderId") or item.get("id"): item for item in settlements
    }
    # Preserve legacy lookups for eligible orders, but a reclassified order
    # requires the exact server-owned settlement document and explicit link.
    linked_settlements = {item["id"]: item for item in settlements
                          if item.get("id") and item.get("orderId") == item["id"]}
    rows = []

    for order in orders:
        order_id = order.get("id", "")
        balance = _eligible_balance(order)
        reclassified = balance is None
        if reclassified and not (order.get("fulfilmentStatus") == "delivered"
                                 and order.get("paymentMethod") == "paid"):
            continue
        settlement = (linked_settlements if reclassified else settlements_by_order).get(order_id, {})
        recorded_collection = _recorded_minor(settlement, "amountCollectedMinor")
        recorded_fee = _recorded_minor(settlement, "courierChargeMinor")
        recorded_receipt = _recorded_minor(settlement, "receivedSettlementMinor")
        basis = _collection_basis(settlement) or balance or None
        if reclassified and not (basis and recorded_receipt
                                 and type(settlement.get("openingCollectionMinor")) is int
                                 and type(settlement.get("receivedSettlementMinor")) is int):
            # The opening basis is captured only while delivered COD was
            # eligible. A generic payment or an expected collection isn't
            # evidence that the courier actually remitted money.
            continue
        if reclassified:
            # The archive exposes saved facts only, not legacy coercions or
            # the current courier label on an independently editable order.
            recorded_collection = recorded_collection if type(settlement.get("amountCollectedMinor")) is int else None
            recorded_fee = recorded_fee if type(settlement.get("courierChargeMinor")) is int else None
        historical = reclassified or balance == 0
        if historical and recorded_collection is None and recorded_receipt is None:
            continue
        applicable_basis = None if reclassified else basis
        # A legacy receipt can prove received cash and fees without proving
        # what the courier was originally supposed to collect.
        collection_for_expected = recorded_collection if recorded_collection is not None else basis
        fee = recorded_fee or 0
        expected = max(collection_for_expected - fee, 0) if applicable_basis is not None else None
        received = recorded_receipt or 0
        delivered_at = _delivered_at(order)
        is_disputed = bool(settlement.get("isDisputed"))
        if reclassified:
            status = "historical"
        elif is_disputed:
            status = "disputed"
        elif basis is None:
            status = "historical"
        elif not settlement:
            status = "unreconciled"
        elif recorded_receipt is None or (received == 0 and expected > 0):
            status = "pending"
        elif received < expected:
            status = "partial"
        else:
            status = "reconciled"
        overdue = bool(
            delivered_at
            and delivered_at < now - timedelta(days=overdue_days)
            and status not in {"reconciled", "disputed", "historical"}
        )
        customer = order.get("customerSnapshot") or {}
        courier = order.get("courierSnapshot") or {}
        rows.append({
            "orderId": order_id,
            "orderNumber": order.get("orderNumber") or order_id,
            "customerName": customer.get("name") or order.get("customerName") or "Customer",
            "courierId": "" if reclassified else (order.get("courierId") or courier.get("id") or ""),
            "courierName": ("Courier not recorded" if reclassified
                            else (courier.get("name") or order.get("courierName") or "Unassigned")),
            "deliveredAt": delivered_at.isoformat() if delivered_at else None,
            "expectedCollectionMinor": applicable_basis,
            "amountCollectedMinor": recorded_collection if historical else collection_for_expected,
            "courierChargeMinor": recorded_fee if historical else fee,
            "expectedSettlementMinor": expected,
            "receivedSettlementMinor": recorded_receipt if historical else received,
            "varianceMinor": (received - expected
                              if expected is not None and (not historical or recorded_receipt is not None) else None),
            "isHistorical": historical,
            "historicalBasisUnknown": historical and basis is None,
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
            "expectedCollectionMinor": sum(item["expectedCollectionMinor"] or 0 for item in rows),
            "courierChargesMinor": sum(item["courierChargeMinor"] or 0 for item in rows),
            "expectedSettlementMinor": sum(item["expectedSettlementMinor"] or 0 for item in rows),
            "receivedSettlementMinor": sum(item["receivedSettlementMinor"] or 0 for item in rows),
            "varianceMinor": sum(item["varianceMinor"] or 0 for item in rows),
            "historicalUnknownBasisCount": sum(item["historicalBasisUnknown"] for item in rows),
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
    settlements = [{**serialize_snapshot(item), "id": item.id}
                   for item in stream_report_snapshots(reference.collection("codSettlements"), read_time)]
    return build_cod_reconciliation(orders, settlements)


def update_cod_settlement(database, business_id, order_id, payload, user_id):
    reference = database.collection("businesses").document(business_id)
    amounts = _settlement_amount_changes(payload)
    order_reference = reference.collection("orders").document(order_id)
    settlement_reference = reference.collection("codSettlements").document(order_id)

    @firestore.transactional
    def update(transaction):
        order_snapshot = order_reference.get(transaction=transaction)
        if not order_snapshot.exists:
            raise ApiError("order_not_found", "Order not found.", 404)
        balance = _eligible_balance(order_snapshot.to_dict())
        if not balance:
            raise ApiError("invalid_cod_settlement", "Only a delivered order with a COD balance can be reconciled.", 422)
        settlement_snapshot = settlement_reference.get(transaction=transaction)
        changes = _settlement_changes(order_id, balance, payload, amounts, settlement_snapshot.to_dict() or {}, user_id)
        if not settlement_snapshot.exists:
            changes["createdAt"] = firestore.SERVER_TIMESTAMP
        transaction.set(settlement_reference, changes, merge=True)

    update(database.transaction())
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

    @firestore.transactional
    def apply_chunk(transaction, chunk):
        # Read both sources before staging any writes. A racing payment or
        # settlement retries against the current due and any saved basis.
        order_ids = {item["orderId"] for item, _ in chunk if item.get("orderId")}
        if not order_ids:
            return
        orders = reference.collection("orders")
        settlements = reference.collection("codSettlements")
        balances = {
            snapshot.id: _eligible_balance(snapshot.to_dict())
            for snapshot in database.get_all(
                [orders.document(order_id) for order_id in order_ids], transaction=transaction,
            )
            if snapshot.exists
        }
        targets = {order_id: settlements.document(order_id) for order_id, balance in balances.items() if balance}
        if not targets:
            return
        previous = {
            snapshot.id: snapshot.to_dict()
            for snapshot in database.get_all(list(targets.values()), transaction=transaction)
            if snapshot.exists
        }
        # Repeated rows in one batch retain their order and cannot replace an
        # opening collection basis staged by an earlier row.
        for item, amounts in chunk:
            order_id = item.get("orderId")
            if order_id not in targets:
                continue
            settlement = previous.get(order_id, {})
            changes = _settlement_changes(
                order_id, balances[order_id], item, amounts, settlement, user_id, allow_automatic=True,
            )
            previous[order_id] = {**settlement, **changes}
            transaction.set(targets[order_id], changes, merge=True)

    for index in range(0, len(prepared), 400):
        apply_chunk(database.transaction(), prepared[index:index + 400])
    return get_cod_reconciliation(database, business_id)

