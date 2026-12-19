"""FIFO inventory batch tracking for accurate Cost of Goods Sold (COGS) and profit calculations."""
import re
from datetime import datetime, timezone


_ARRIVAL_ISO = re.compile(
    r"(?P<second>[0-9]{4}-[0-9]{2}-[0-9]{2}[T ][0-9]{2}:[0-9]{2}:[0-9]{2})"
    r"(?:[.,](?P<fraction>[0-9]{1,9}))?(?P<offset>Z|[+-][0-9]{2}:[0-9]{2})?"
)


def normalize_batches(batches, fallback_quantity=0, fallback_cost_minor=0):
    """Ensure batches list has valid structure and non-empty items."""
    if not batches:
        if fallback_quantity > 0:
            return [
                {
                    "batchId": "initial",
                    "quantity": int(fallback_quantity),
                    "initialQuantity": int(fallback_quantity),
                    "unitCostMinor": int(fallback_cost_minor or 0),
                    "createdAt": datetime.now(timezone.utc).isoformat(),
                }
            ]
        return []

    result = []
    for b in batches:
        if not isinstance(b, dict):
            continue
        qty = int(b.get("quantity", 0) or 0)
        if qty > 0:
            result.append({
                "batchId": str(b.get("batchId") or "batch"),
                "quantity": qty,
                "initialQuantity": int(b.get("initialQuantity", qty) or qty),
                "unitCostMinor": int(b.get("unitCostMinor", fallback_cost_minor) or 0),
                "createdAt": b.get("createdAt") or datetime.now(timezone.utc).isoformat(),
                **({"fifoOrder": b["fifoOrder"]} if "fifoOrder" in b else {}),
                **({"estimatedCost": True} if b.get("estimatedCost") is True else {}),
            })
    return result


def get_active_unit_cost(batches, default_unit_cost_minor=0):
    """Return the unit cost of the oldest active batch with remaining stock."""
    active = [b for b in batches if int(b.get("quantity", 0) or 0) > 0]
    if active:
        return int(active[0].get("unitCostMinor", default_unit_cost_minor) or 0)
    return int(default_unit_cost_minor or 0)


def add_fifo_batch(batches, quantity_added, unit_cost_minor, timestamp=None, batch_id=None):
    """Add a new stock arrival batch to the variant's batch list."""
    current = normalize_batches(batches)
    if quantity_added <= 0:
        return current

    created_iso = (
        timestamp.isoformat()
        if isinstance(timestamp, datetime)
        else str(timestamp or datetime.now(timezone.utc).isoformat())
    )

    new_batch = {
        "batchId": batch_id or f"batch_{int(datetime.now(timezone.utc).timestamp() * 1000)}",
        "quantity": int(quantity_added),
        "initialQuantity": int(quantity_added),
        "unitCostMinor": int(unit_cost_minor or 0),
        "createdAt": created_iso,
    }
    # Retain arrival order for reversals when batches share an arrival timestamp.
    if any("fifoOrder" in batch for batch in current):
        new_batch["fifoOrder"] = max(batch.get("fifoOrder", -1) for batch in current) + 1
    current.append(new_batch)
    return current


def consume_fifo_batches(batches, quantity_to_consume, default_unit_cost_minor=0, *, consumed_batches=None):
    """
    Consume items from FIFO batches in order of arrival.
    
    Returns:
        tuple of (
            updated_batches: list of remaining batches with positive quantity,
            total_cost_minor: total cost for the consumed units,
            weighted_unit_cost_minor: average unit cost for this sale,
            active_unit_cost_minor: unit cost of next available batch
        )
    """
    qty_needed = int(quantity_to_consume)
    if qty_needed <= 0:
        norm = normalize_batches(batches)
        active_cost = get_active_unit_cost(norm, default_unit_cost_minor)
        return norm, 0, active_cost, active_cost

    available_batches = normalize_batches(batches, fallback_quantity=qty_needed, fallback_cost_minor=default_unit_cost_minor)
    total_cost_minor = 0
    remaining_needed = qty_needed

    for batch in available_batches:
        if remaining_needed <= 0:
            break
        b_qty = batch["quantity"]
        b_cost = batch["unitCostMinor"]
        taken = min(b_qty, remaining_needed)
        # Keep original batch details when the caller needs to reverse this consumption later.
        if consumed_batches is not None:
            consumed_batches.append({**batch, "quantity": taken})
        batch["quantity"] = b_qty - taken
        total_cost_minor += taken * b_cost
        remaining_needed -= taken

    # If oversold beyond recorded batches, cost remaining at the latest known cost
    if remaining_needed > 0:
        fallback_cost = (
            available_batches[-1]["unitCostMinor"]
            if available_batches
            else int(default_unit_cost_minor or 0)
        )
        total_cost_minor += remaining_needed * fallback_cost
        # Preserve the same fallback cost used for stock without recorded batch coverage.
        if consumed_batches is not None:
            consumed_batches.extend(normalize_batches([], remaining_needed, fallback_cost))

    remaining_batches = [b for b in available_batches if b["quantity"] > 0]
    weighted_unit_cost_minor = (
        total_cost_minor // qty_needed if qty_needed > 0 else int(default_unit_cost_minor or 0)
    )
    active_unit_cost_minor = get_active_unit_cost(remaining_batches, default_unit_cost_minor)

    return remaining_batches, total_cost_minor, weighted_unit_cost_minor, active_unit_cost_minor


def _restored_arrival_key(batch):
    """Sort arrivals without replacing either stored timestamp representation."""
    value = batch.get("createdAt")
    ordinal = batch.get("fifoOrder", 0)
    ordinal = ordinal if type(ordinal) is int else 0
    # Unparseable stored times keep a stable tie order after dated arrivals.
    unknown = (1, 0, 0, 0, ordinal)
    try:
        if isinstance(value, datetime):
            # Firestore datetimes may retain precision beyond Python microseconds.
            nanoseconds = getattr(value, "nanosecond", 0) or value.microsecond * 1000
            second = value.replace(microsecond=0)
        elif isinstance(value, str) and (match := _ARRIVAL_ISO.fullmatch(value.strip())):
            offset = match["offset"]
            offset = "+00:00" if offset in (None, "Z") else offset
            second = datetime.fromisoformat(match["second"] + offset)
            nanoseconds = int((match["fraction"] or "0").ljust(9, "0"))
        else:
            return unknown
        # The app writes UTC; treat a legacy offset-free timestamp as UTC too.
        utc = (second.replace(tzinfo=timezone.utc) if second.utcoffset() is None
               else second.astimezone(timezone.utc))
    except (OverflowError, TypeError, ValueError):
        return unknown
    return (0, utc.toordinal(), utc.hour * 3600 + utc.minute * 60 + utc.second, nanoseconds, ordinal)


def restore_fifo_batches(batches, consumed_batches):
    """Restore consumed quantities at their original arrival dates and unit costs."""
    restored = normalize_batches(consumed_batches)
    for allocation in normalize_batches(batches):
        # A partially consumed batch must regain its units rather than become a duplicate batch.
        existing = next((batch for batch in restored if all(
            batch[key] == allocation[key] for key in ("batchId", "unitCostMinor", "createdAt")
        )), None)
        if existing is None:
            restored.append(allocation)
        else:
            existing["quantity"] += allocation["quantity"]
    # Reversals can occur out of sale order; original arrival dates retain FIFO costing.
    restored.sort(key=_restored_arrival_key)
    return restored
