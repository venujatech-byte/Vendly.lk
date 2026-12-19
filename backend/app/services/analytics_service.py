from collections import defaultdict
import hashlib
import json
import logging
from datetime import datetime, timedelta, timezone

from firebase_admin import firestore
from app.services.ledger_calendar import ledger_statement_fields
from app.services.numbers import money_to_minor_units, non_negative_integer
from app.services.cache_revision_service import cache_revision_reference

LOGGER = logging.getLogger(__name__)
REPORT_BATCH_SIZE = 500
ANALYTICS_OVERVIEW_PROJECTION = 2


def stream_report_snapshots(query, read_time):
    """Read every report document in bounded pages at one consistent server read time."""
    query = query.limit(REPORT_BATCH_SIZE)
    while True:
        snapshots = list(query.stream(read_time=read_time))
        yield from snapshots
        if len(snapshots) < REPORT_BATCH_SIZE:
            return
        # Snapshot cursors include the document name, preserving rows with equal ordered values.
        query = query.start_after(snapshots[-1])


def bump_analytics_version(database, business_id):
    """Mark cached analytics stale after a successful analytics-relevant write."""
    try:
        database.collection("businesses").document(business_id).update({
            "analyticsVersion": firestore.Increment(1),
            "analyticsUpdatedAt": firestore.SERVER_TIMESTAMP,
        })
    except Exception:
        # This marker only invalidates a browser cache. Never turn a completed
        # order/product/sale write into a failed business operation.
        LOGGER.exception("Could not invalidate analytics cache for %s", business_id)


def get_analytics_version(database, business_id):
    snapshot = database.collection("businesses").document(business_id).get()
    data = snapshot.to_dict() or {}
    return data.get("analyticsVersion", 0)


def get_analytics_cache_revision(database, business_id):
    # Bind legacy invalidations and existing source markers to one read time without scanning report data.
    snapshot = database.collection("businesses").document(business_id).get()
    version = (snapshot.to_dict() or {}).get("analyticsVersion", 0)
    revisions = dict.fromkeys(("orders", "products", "customers"), "0")
    references = [cache_revision_reference(database, business_id, collection) for collection in revisions]
    for marker in database.get_all(references, read_time=snapshot.read_time):
        revisions[marker.id] = (marker.to_dict() or {}).get("revision", "0")
    revisions["analyticsVersion"] = version
    # Invalidate cached responses when overview arithmetic changes without a data write.
    revisions["overviewProjection"] = ANALYTICS_OVERVIEW_PROJECTION
    revision = hashlib.sha256(json.dumps(revisions, sort_keys=True).encode()).hexdigest()
    return {"analyticsVersion": version, "analyticsRevision": revision}


from app.core.errors import ApiError
from app.core.serialization import serialize_snapshot


ORDER_STATUSES = (
    "needs-confirmation",
    "confirmed",
    "packed",
    "shipped",
    "delivered",
    "returned",
    "cancelled",
)


def as_datetime(value):
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
        except ValueError:
            return None
    return None


def month_key(year, month):
    return f"{year:04d}-{month:02d}"


def recent_months(now, count=12):
    months = []
    year = now.year
    month = now.month

    for offset in range(count - 1, -1, -1):
        absolute_month = (year * 12 + month - 1) - offset
        selected_year, selected_month_index = divmod(absolute_month, 12)
        months.append(month_key(selected_year, selected_month_index + 1))

    return months


def delivered_financials(order):
    product_revenue = max(
        order.get("subtotalMinor", 0) - order.get("discountTotalMinor", 0),
        0,
    )
    cost_of_goods = sum(
        item.get("unitCostMinor", 0) * item.get("quantity", 0)
        for item in order.get("items", [])
    )
    return product_revenue, cost_of_goods, product_revenue - cost_of_goods


def delivered_item_financials(order):
    """Allocate an order discount across its items and return integer totals.

    Allocate the remainder from the last item backwards, only where the
    line still has revenue. A free line cannot absorb an order discount.
    """
    items = order.get("items", [])
    line_totals = [max(int(item.get("lineTotalMinor", 0) or 0), 0) for item in items]
    subtotal = sum(line_totals)
    discount = min(max(int(order.get("discountTotalMinor", 0) or 0), 0), subtotal)
    allocations = [discount * total // subtotal if subtotal else 0 for total in line_totals]
    remainder = discount - sum(allocations)
    for index in range(len(line_totals) - 1, -1, -1):
        if remainder == 0:
            break
        extra = min(remainder, line_totals[index] - allocations[index])
        allocations[index] += extra
        remainder -= extra

    results = []
    for item, line_total, item_discount in zip(items, line_totals, allocations):
        quantity = max(int(item.get("quantity", 0) or 0), 0)
        cost = max(int(item.get("unitCostMinor", 0) or 0), 0) * quantity
        revenue = max(line_total - item_discount, 0)
        results.append({
            "item": item,
            "quantity": quantity,
            "revenueMinor": revenue,
            "costOfGoodsMinor": cost,
            "grossProfitMinor": revenue - cost,
        })

    return results


def percentage(part, whole):
    """Return a dashboard-friendly percentage without risking division by zero."""
    return round((part / whole) * 100, 1) if whole else 0


def month_over_month_percent(current, previous):
    """Return a comparable month-over-month change, or zero without a baseline."""
    if not previous:
        return 0
    return round(((current - previous) / previous) * 100, 1)


def recent_order_summary(order):
    """Keep the Overview payload small while retaining useful order context."""
    customer = order.get("customerSnapshot", {})
    return {
        "id": order.get("id", ""),
        "orderNumber": order.get("orderNumber", "Order"),
        "customerName": customer.get("name") or "Customer",
        "itemCount": order.get("itemCount") or sum(
            item.get("quantity", 0) for item in order.get("items", [])
        ),
        "totalAmountMinor": order.get("totalAmountMinor", 0),
        "fulfilmentStatus": order.get(
            "fulfilmentStatus",
            "needs-confirmation",
        ),
        "createdAt": order.get("createdAt"),
    }


def _product_unit_cost(product):
    """Return the current weighted unit cost for a product's available stock."""
    variants = product.get("variantSummaries") or []
    stocked_variants = [
        variant for variant in variants
        if max(int(variant.get("stockAvailable", 0) or 0), 0) > 0
    ]
    if not stocked_variants:
        return max(int(product.get("costPriceMinor", 0) or 0), 0)

    stocked_units = sum(
        max(int(variant.get("stockAvailable", 0) or 0), 0)
        for variant in stocked_variants
    )
    stocked_cost = sum(
        max(int(variant.get("stockAvailable", 0) or 0), 0)
        * max(int(variant.get("costPriceMinor", 0) or 0), 0)
        for variant in stocked_variants
    )
    return stocked_cost // stocked_units if stocked_units else 0


def build_dead_stock_report(products, orders, now=None, stale_days=60):
    """Find stocked products that have never sold or have been idle too long.

    Only delivered orders count as sales. Returned, cancelled and incomplete
    orders must not make an inactive product appear healthy.
    """
    now = now or datetime.now(timezone.utc)
    recent_cutoff = now - timedelta(days=90)
    last_sales = {}
    recent_units = defaultdict(int)

    for order in orders:
        if order.get("fulfilmentStatus") != "delivered":
            continue
        sold_at = as_datetime(order.get("createdAt"))
        if not sold_at:
            continue
        for item in order.get("items", []):
            product_id = item.get("productId")
            if not product_id:
                continue
            if product_id not in last_sales or sold_at > last_sales[product_id]:
                last_sales[product_id] = sold_at
            if sold_at >= recent_cutoff:
                recent_units[product_id] += max(int(item.get("quantity", 0) or 0), 0)

    rows = []
    for product in products:
        if product.get("status", "active") != "active":
            continue
        product_id = product.get("id")
        stock = max(int(product.get("availableStock", 0) or 0), 0)
        if not product_id or stock <= 0:
            continue

        last_sold_at = last_sales.get(product_id)
        days_since_sale = (now - last_sold_at).days if last_sold_at else None
        if last_sold_at and days_since_sale < stale_days:
            continue

        unit_cost = _product_unit_cost(product)
        selling_price = max(int(product.get("sellingPriceMinor", 0) or 0), 0)
        margin = percentage(selling_price - unit_cost, selling_price)
        media = product.get("media") or []
        image_url = next(
            (item.get("url") or item.get("path") for item in media
             if item.get("type", "image") == "image"),
            "",
        )
        if not image_url:
            image_url = next(
                (variant.get("imageUrl", "") for variant in
                 product.get("variantSummaries", []) if variant.get("imageUrl")),
                "",
            )

        if last_sold_at is None:
            state = "never-sold"
            recommendation = "Launch a promotion or bundle"
        elif days_since_sale >= 120:
            state = "critical"
            recommendation = "Discount or clear this stock"
        else:
            state = "stale"
            recommendation = "Promote to recent customers"

        rows.append({
            "id": product_id,
            "name": product.get("name") or "Product",
            "sku": product.get("skuPrefix") or "—",
            "categoryName": product.get("categoryName") or "Uncategorized",
            "imageUrl": image_url,
            "availableStock": stock,
            "unitCostMinor": unit_cost,
            "sellingPriceMinor": selling_price,
            "tiedUpCostMinor": stock * unit_cost,
            "grossMarginPercent": margin,
            "lastSoldAt": last_sold_at,
            "daysSinceLastSale": days_since_sale,
            "unitsSoldLast90Days": recent_units[product_id],
            "state": state,
            "recommendation": recommendation,
        })

    rows.sort(
        key=lambda row: (
            row["state"] == "never-sold",
            row["daysSinceLastSale"] or 999999,
            row["tiedUpCostMinor"],
        ),
        reverse=True,
    )
    return {
        "summary": {
            "productCount": len(rows),
            "stockUnits": sum(row["availableStock"] for row in rows),
            "tiedUpCostMinor": sum(row["tiedUpCostMinor"] for row in rows),
            "neverSoldCount": sum(row["state"] == "never-sold" for row in rows),
        },
        "staleAfterDays": stale_days,
        "products": rows,
    }


def build_customer_profitability_report(customers, orders):
    """Summarize delivered revenue, product cost and returns by customer.

    Revenue and cost come only from delivered orders. Returned orders are
    tracked as a customer-risk signal, but are never counted as sales. This
    mirrors the main analytics totals and prevents pending or cancelled orders
    from making a customer's lifetime value look larger than it is.
    """
    rows = {}

    def customer_row(customer_id, customer=None, snapshot=None):
        customer = customer or {}
        snapshot = snapshot or {}
        name = customer.get("name") or snapshot.get("name") or "Customer"
        phone = (
            customer.get("normalizedPhone")
            or snapshot.get("normalizedPhone")
            or ""
        )
        email = customer.get("email") or snapshot.get("email") or ""
        return {
            "id": customer_id,
            "name": name,
            "phoneNumber": phone,
            "email": email,
            "orderCount": 0,
            "deliveredOrderCount": 0,
            "returnedOrderCount": 0,
            "productRevenueMinor": 0,
            "discountTotalMinor": 0,
            "costOfGoodsMinor": 0,
            "grossProfitMinor": 0,
            "lastOrderAt": None,
        }

    customer_lookup = {}
    for customer in customers:
        customer_id = customer.get("id")
        if not customer_id:
            continue
        customer_lookup[customer_id] = customer
        rows[customer_id] = customer_row(customer_id, customer=customer)

    for order in orders:
        status = order.get("fulfilmentStatus", "needs-confirmation")
        if status == "cancelled":
            continue

        snapshot = order.get("customerSnapshot") or {}
        customer_id = order.get("customerId")
        if not customer_id:
            customer_id = (
                f"phone:{snapshot.get('normalizedPhone')}"
                if snapshot.get("normalizedPhone")
                else f"order:{order.get('id') or len(rows)}"
            )
        if customer_id not in rows:
            rows[customer_id] = customer_row(
                customer_id,
                customer=customer_lookup.get(customer_id),
                snapshot=snapshot,
            )

        row = rows[customer_id]
        # Fill older customer records from the order snapshot where useful.
        if row["name"] == "Customer" and snapshot.get("name"):
            row["name"] = snapshot["name"]
        if not row["phoneNumber"]:
            row["phoneNumber"] = snapshot.get("normalizedPhone", "")
        if not row["email"]:
            row["email"] = snapshot.get("email", "")

        row["orderCount"] += 1
        created_at = as_datetime(order.get("createdAt"))
        if created_at and (
            not row["lastOrderAt"] or created_at > row["lastOrderAt"]
        ):
            row["lastOrderAt"] = created_at

        if status == "returned":
            row["returnedOrderCount"] += 1
            continue
        if status != "delivered":
            continue

        revenue, cost, profit = delivered_financials(order)
        row["deliveredOrderCount"] += 1
        row["productRevenueMinor"] += revenue
        row["discountTotalMinor"] += max(
            int(order.get("discountTotalMinor", 0) or 0),
            0,
        )
        row["costOfGoodsMinor"] += cost
        row["grossProfitMinor"] += profit

    report_rows = []
    for row in rows.values():
        completed_outcomes = (
            row["deliveredOrderCount"] + row["returnedOrderCount"]
        )
        margin = percentage(
            row["grossProfitMinor"],
            row["productRevenueMinor"],
        )
        return_rate = percentage(
            row["returnedOrderCount"],
            completed_outcomes,
        )
        if not row["deliveredOrderCount"]:
            profitability_state = "no-sales"
        elif row["grossProfitMinor"] < 0:
            profitability_state = "loss"
        elif margin < 15:
            profitability_state = "low-margin"
        else:
            profitability_state = "profitable"

        report_rows.append({
            **row,
            "averageOrderValueMinor": (
                row["productRevenueMinor"] // row["deliveredOrderCount"]
                if row["deliveredOrderCount"] else 0
            ),
            "grossMarginPercent": margin,
            "returnRatePercent": return_rate,
            "isHighReturn": bool(
                row["returnedOrderCount"] and return_rate >= 30
            ),
            "profitabilityState": profitability_state,
        })

    report_rows.sort(
        key=lambda row: (
            row["grossProfitMinor"],
            row["productRevenueMinor"],
            row["orderCount"],
        ),
        reverse=True,
    )
    return {
        "summary": {
            "customerCount": len(report_rows),
            "productRevenueMinor": sum(
                row["productRevenueMinor"] for row in report_rows
            ),
            "grossProfitMinor": sum(
                row["grossProfitMinor"] for row in report_rows
            ),
            "profitableCustomerCount": sum(
                row["profitabilityState"] == "profitable"
                for row in report_rows
            ),
            "highReturnCustomerCount": sum(
                row["isHighReturn"] for row in report_rows
            ),
        },
        "customers": report_rows,
    }


def build_sales_channel_report(orders, shop_sales, now=None):
    """Compare recognized online and physical-shop sales on equal terms."""
    now = now or datetime.now(timezone.utc)
    selected_months = recent_months(now, count=6)

    def empty_channel(channel_id, label):
        return {
            "id": channel_id,
            "label": label,
            "saleCount": 0,
            "unitsSold": 0,
            "productRevenueMinor": 0,
            "discountTotalMinor": 0,
            "costOfGoodsMinor": 0,
            "grossProfitMinor": 0,
            "averageSaleValueMinor": 0,
            "grossMarginPercent": 0,
            "monthlyRevenue": {key: 0 for key in selected_months},
        }

    channels = {
        "online": empty_channel("online", "Online orders"),
        "shop": empty_channel("shop", "Physical shop"),
    }

    def add_sale(channel, sale):
        revenue, cost, profit = delivered_financials(sale)
        channel["saleCount"] += 1
        channel["unitsSold"] += sum(
            max(int(item.get("quantity", 0) or 0), 0)
            for item in sale.get("items", [])
        )
        channel["productRevenueMinor"] += revenue
        channel["discountTotalMinor"] += max(
            int(sale.get("discountTotalMinor", 0) or 0),
            0,
        )
        channel["costOfGoodsMinor"] += cost
        channel["grossProfitMinor"] += profit
        created_at = as_datetime(sale.get("createdAt"))
        if created_at:
            key = month_key(created_at.year, created_at.month)
            if key in channel["monthlyRevenue"]:
                channel["monthlyRevenue"][key] += revenue

    for order in orders:
        if order.get("fulfilmentStatus") == "delivered":
            add_sale(channels["online"], order)
    for sale in shop_sales:
        if sale.get("status", "completed") == "completed":
            add_sale(channels["shop"], sale)

    channel_rows = []
    for channel in channels.values():
        channel["averageSaleValueMinor"] = (
            channel["productRevenueMinor"] // channel["saleCount"]
            if channel["saleCount"] else 0
        )
        channel["grossMarginPercent"] = percentage(
            channel["grossProfitMinor"],
            channel["productRevenueMinor"],
        )
        channel["monthlyRevenue"] = [
            {"month": key, "revenueMinor": channel["monthlyRevenue"][key]}
            for key in selected_months
        ]
        channel_rows.append(channel)

    total_revenue = sum(row["productRevenueMinor"] for row in channel_rows)
    total_profit = sum(row["grossProfitMinor"] for row in channel_rows)
    strongest = max(
        channel_rows,
        key=lambda row: (row["productRevenueMinor"], row["saleCount"]),
    )
    return {
        "summary": {
            "saleCount": sum(row["saleCount"] for row in channel_rows),
            "unitsSold": sum(row["unitsSold"] for row in channel_rows),
            "productRevenueMinor": total_revenue,
            "grossProfitMinor": total_profit,
            "grossMarginPercent": percentage(total_profit, total_revenue),
            "strongestChannel": strongest["label"] if total_revenue else "No sales yet",
        },
        "channels": channel_rows,
    }


def build_sales_forecast_report(
    orders,
    shop_sales,
    now=None,
    monthly_target_minor=None,
):
    """Build a transparent revenue forecast from recognized sales history.

    Delivered online orders and completed shop sales are combined. The next
    month estimate is a three-month weighted average, favouring recent months.
    This keeps the result explainable and avoids presenting an AI guess as fact.
    """
    now = now or datetime.now(timezone.utc)
    history_keys = recent_months(now, count=7)
    monthly_revenue = {key: 0 for key in history_keys}
    monthly_sales = {key: 0 for key in history_keys}

    def recognize_sale(sale):
        created_at = as_datetime(sale.get("createdAt"))
        if not created_at:
            return
        key = month_key(created_at.year, created_at.month)
        if key not in monthly_revenue:
            return
        revenue, _cost, _profit = delivered_financials(sale)
        monthly_revenue[key] += revenue
        monthly_sales[key] += 1

    for order in orders:
        if order.get("fulfilmentStatus") == "delivered":
            recognize_sale(order)
    for sale in shop_sales:
        if sale.get("status", "completed") == "completed":
            recognize_sale(sale)

    current_key = month_key(now.year, now.month)
    completed_keys = [key for key in history_keys if key != current_key]
    forecast_base_keys = completed_keys[-3:]
    weights = list(range(1, len(forecast_base_keys) + 1))
    weighted_total = sum(
        monthly_revenue[key] * weight
        for key, weight in zip(forecast_base_keys, weights)
    )
    next_month_forecast = weighted_total // sum(weights) if weights else 0

    previous_revenue = monthly_revenue[completed_keys[-2]] if len(completed_keys) >= 2 else 0
    latest_revenue = monthly_revenue[completed_keys[-1]] if completed_keys else 0
    trend_percent = round(((latest_revenue - previous_revenue) / previous_revenue) * 100, 1) if previous_revenue else 0

    elapsed_days = max(now.day, 1)
    next_month_start = (now.replace(day=28) + timedelta(days=4)).replace(day=1)
    days_in_month = (next_month_start - now.replace(day=1)).days
    current_revenue = monthly_revenue.get(current_key, 0)
    current_run_rate = current_revenue * days_in_month // elapsed_days
    months_with_sales = sum(monthly_revenue[key] > 0 for key in completed_keys)
    confidence = "high" if months_with_sales >= 4 else "medium" if months_with_sales >= 2 else "low"
    suggested_target = (next_month_forecast * 110 + 99) // 100
    saved_target = max(int(monthly_target_minor or 0), 0)
    active_target = saved_target or suggested_target

    return {
        "summary": {
            "nextMonthForecastMinor": next_month_forecast,
            "suggestedTargetMinor": suggested_target,
            "currentMonthRevenueMinor": current_revenue,
            "currentMonthRunRateMinor": current_run_rate,
            "trendPercent": trend_percent,
            "confidence": confidence,
            "historyMonthsUsed": len(forecast_base_keys),
            "monthlyTargetMinor": saved_target,
            "activeTargetMinor": active_target,
            "targetSource": "seller" if saved_target else "suggested",
            "targetProgressPercent": percentage(current_revenue, active_target),
            "targetGapMinor": max(active_target - current_revenue, 0),
        },
        "history": [
            {
                "month": key,
                "revenueMinor": monthly_revenue[key],
                "saleCount": monthly_sales[key],
                "isCurrentMonth": key == current_key,
            }
            for key in history_keys
        ],
        "method": "Weighted average of the last three completed months, with more weight given to recent sales.",
    }


def calculate_analytics(
    orders,
    products,
    customers=None,
    unread_notification_count=0,
    now=None,
    warranty_claims=None,
    shop_sales=None,
    monthly_target_minor=None,
):
    now = now or datetime.now(timezone.utc)
    customers = customers or []
    warranty_claims = warranty_claims or []
    shop_sales = shop_sales or []
    status_counts = {status: 0 for status in ORDER_STATUSES}
    product_revenue_minor = 0
    cost_of_goods_minor = 0
    gross_profit_minor = 0
    online_claims = [claim for claim in warranty_claims
                     if claim.get("status") != "cancelled" and claim.get("sourceType") == "online-order"]
    claim_order_ids = {claim["sourceId"] for claim in online_claims
                       if isinstance(claim.get("sourceId"), str) and claim["sourceId"]}
    delivered_claim_products = {}
    complete_product_attribution = True
    top_products = defaultdict(
        lambda: {
            "name": "Product",
            "quantity": 0,
            "revenueMinor": 0,
            "costOfGoodsMinor": 0,
            "grossProfitMinor": 0,
            "warrantyDeductionsMinor": 0,
        },
    )
    day_keys = [
        (now.date() - timedelta(days=offset)).isoformat()
        for offset in range(6, -1, -1)
    ]
    daily_counts = {key: 0 for key in day_keys}
    selected_months = recent_months(now)
    monthly_revenue = {key: 0 for key in selected_months}
    current_month_key = month_key(now.year, now.month)
    previous_month_date = now.replace(day=1) - timedelta(days=1)
    previous_month_key = month_key(previous_month_date.year, previous_month_date.month)
    monthly_order_counts = {current_month_key: 0, previous_month_key: 0}
    monthly_delivered_counts = {current_month_key: 0, previous_month_key: 0}
    monthly_completed_counts = {current_month_key: 0, previous_month_key: 0}

    for order in orders:
        status = order.get("fulfilmentStatus", "needs-confirmation")
        if status in status_counts:
            status_counts[status] += 1

        created_at = as_datetime(order.get("createdAt"))
        if created_at and created_at.date().isoformat() in daily_counts:
            daily_counts[created_at.date().isoformat()] += 1

        order_month = month_key(created_at.year, created_at.month) if created_at else None
        if order_month in monthly_order_counts:
            monthly_order_counts[order_month] += 1
            if status == "delivered":
                monthly_delivered_counts[order_month] += 1
            if status in ("delivered", "returned"):
                monthly_completed_counts[order_month] += 1

        if status != "delivered":
            continue

        revenue, cost, profit = delivered_financials(order)
        product_revenue_minor += revenue
        cost_of_goods_minor += cost
        gross_profit_minor += profit

        if created_at:
            key = month_key(created_at.year, created_at.month)
            if key in monthly_revenue:
                monthly_revenue[key] += revenue

        allocated_items = delivered_item_financials(order)
        order_id = order.get("id")
        if isinstance(order_id, str) and order_id in claim_order_ids:
            delivered_claim_products[order_id] = {
                row["item"]["productId"] for row in allocated_items
                if isinstance(row["item"].get("productId"), str) and row["item"]["productId"].strip()
            }
        # Older invoices may have money without complete product lines.
        # Preserve their aggregate amounts rather than invent the missing attribution.
        if complete_product_attribution and (
            sum(row["revenueMinor"] for row in allocated_items) != revenue
            or any(not isinstance(row["item"].get("productId"), str) or not row["item"]["productId"].strip()
                   for row in allocated_items)
        ):
            complete_product_attribution = False
        for item_financials in allocated_items:
            item = item_financials["item"]
            product_id = item.get("productId", "unknown")
            summary = top_products[product_id]
            summary["id"] = product_id
            summary["name"] = item.get("name", "Product")
            summary["quantity"] += item_financials["quantity"]
            summary["revenueMinor"] += item_financials["revenueMinor"]
            summary["costOfGoodsMinor"] += item_financials["costOfGoodsMinor"]
            summary["grossProfitMinor"] += item_financials["grossProfitMinor"]

    monthly_customer_counts = {current_month_key: 0, previous_month_key: 0}
    for customer in customers:
        created_at = as_datetime(customer.get("createdAt"))
        customer_month = month_key(created_at.year, created_at.month) if created_at else None
        if customer_month in monthly_customer_counts:
            monthly_customer_counts[customer_month] += 1

    current_conversion_rate = percentage(
        monthly_delivered_counts[current_month_key],
        monthly_completed_counts[current_month_key],
    )
    previous_conversion_rate = percentage(
        monthly_delivered_counts[previous_month_key],
        monthly_completed_counts[previous_month_key],
    )
    month_over_month = {
        "revenuePercent": month_over_month_percent(
            monthly_revenue.get(current_month_key, 0),
            monthly_revenue.get(previous_month_key, 0),
        ),
        "ordersPercent": month_over_month_percent(
            monthly_order_counts[current_month_key],
            monthly_order_counts[previous_month_key],
        ),
        "customersPercent": month_over_month_percent(
            monthly_customer_counts[current_month_key],
            monthly_customer_counts[previous_month_key],
        ),
        "conversionRatePercent": month_over_month_percent(
            current_conversion_rate,
            previous_conversion_rate,
        ),
    }

    active_orders = [
        order
        for order in orders
        if order.get("fulfilmentStatus") != "cancelled"
    ]
    total_order_value = sum(
        order.get("totalAmountMinor", 0) for order in active_orders
    )
    low_stock_count = sum(
        product.get("stockStatus") == "low-stock" for product in products
    )
    out_of_stock_count = sum(
        product.get("stockStatus") == "out-of-stock" for product in products
    )
    completed_orders = status_counts["delivered"] + status_counts["returned"]
    seven_days_ago = now - timedelta(days=7)
    fourteen_days_ago = now - timedelta(days=14)
    current_week_orders = 0
    previous_week_orders = 0

    for order in orders:
        created_at = as_datetime(order.get("createdAt"))
        if not created_at:
            continue
        if created_at >= seven_days_ago:
            current_week_orders += 1
        elif created_at >= fourteen_days_ago:
            previous_week_orders += 1

    weekly_order_change = (
        percentage(current_week_orders - previous_week_orders, previous_week_orders)
        if previous_week_orders
        else (100 if current_week_orders else 0)
    )
    recent_orders = sorted(
        orders,
        key=lambda order: as_datetime(order.get("createdAt"))
        or datetime.min.replace(tzinfo=timezone.utc),
        reverse=True,
    )[:5]

    # Keep all saved online warranty expenses in gross profit. Physical-shop
    # claims are accounted for in the Shop Orders report, not this online total.
    warranty_deductions_minor = sum(claim.get("revenueImpactMinor", 0) for claim in online_claims)
    gross_profit_minor -= warranty_deductions_minor

    for claim in online_claims:
        raw_impact = claim.get("revenueImpactMinor", 0)
        impact = max(int(raw_impact or 0), 0)
        item = claim.get("item") or {}
        product_id = item.get("productId")
        source_id = claim.get("sourceId")
        if raw_impact and (
            type(raw_impact) is not int or raw_impact < 0
            or not isinstance(source_id, str) or not isinstance(product_id, str)
            or product_id not in delivered_claim_products.get(source_id, ())
        ):
            complete_product_attribution = False
        if not product_id or not impact:
            continue
        summary = top_products[product_id]
        summary["id"] = product_id
        summary["name"] = item.get("name") or summary["name"]
        summary["warrantyDeductionsMinor"] += impact
        summary["revenueMinor"] = max(summary["revenueMinor"] - impact, 0)
        summary["grossProfitMinor"] -= impact

    # A linked expense can exhaust its own product's revenue, not other
    # products' revenue. Include all rows, not just the top-five preview.
    product_revenue_minor = (
        sum(summary["revenueMinor"] for summary in top_products.values()) if complete_product_attribution
        else max(product_revenue_minor - warranty_deductions_minor, 0)
    )

    product_map = {p.get("id"): p for p in products if p.get("id")}
    for product_id, summary in top_products.items():
        prod = product_map.get(product_id) or {}
        if not summary.get("name") or summary["name"] == "Product":
            summary["name"] = prod.get("name") or summary["name"]
        
        img = prod.get("imageUrl")
        if not img and isinstance(prod.get("images"), list) and prod.get("images"):
            img = prod["images"][0]
        if not img and isinstance(prod.get("media"), list) and prod.get("media"):
            first_media = prod["media"][0]
            img = first_media.get("url") if isinstance(first_media, dict) else first_media
        if not img and isinstance(prod.get("variants"), list):
            for v in prod["variants"]:
                if isinstance(v, dict) and v.get("imageUrl"):
                    img = v["imageUrl"]
                    break
        summary["imageUrl"] = img or ""
        summary["categoryName"] = prod.get("categoryName") or prod.get("category") or "General"

    product_profitability = []
    for summary in top_products.values():
        product_profitability.append({
            "id": summary.get("id"),
            "name": summary.get("name"),
            "quantity": summary["quantity"],
            "revenueMinor": summary["revenueMinor"],
            "costOfGoodsMinor": summary["costOfGoodsMinor"],
            "grossProfitMinor": summary["grossProfitMinor"],
            "warrantyDeductionsMinor": summary["warrantyDeductionsMinor"],
            "grossMarginPercent": percentage(
                summary["grossProfitMinor"],
                summary["revenueMinor"],
            ),
        })

    return {
        "orderCounts": {"all": len(orders), **status_counts},
        "inventory": {
            "productCount": len(products),
            "totalUnits": sum(product.get("availableStock", 0) for product in products),
            "lowStockCount": low_stock_count,
            "outOfStockCount": out_of_stock_count,
        },
        "customers": {"total": len(customers)},
        "financials": {
            "productRevenueMinor": product_revenue_minor,
            "warrantyDeductionsMinor": warranty_deductions_minor,
            "costOfGoodsMinor": cost_of_goods_minor,
            "grossProfitMinor": gross_profit_minor,
            "averageOrderValueMinor": (
                total_order_value // len(active_orders) if active_orders else 0
            ),
        },
        "performance": {
            "ordersToday": daily_counts[now.date().isoformat()],
            "currentWeekOrders": current_week_orders,
            "weeklyOrderChangePercent": weekly_order_change,
            "deliverySuccessPercent": percentage(
                status_counts["delivered"],
                completed_orders,
            ),
            "returnRatePercent": percentage(
                status_counts["returned"],
                completed_orders,
            ),
            "grossMarginPercent": percentage(
                gross_profit_minor,
                product_revenue_minor,
            ),
            "monthOverMonth": month_over_month,
        },
        "dailyOrders": [
            {"date": key, "count": daily_counts[key]} for key in day_keys
        ],
        "monthlyRevenue": [
            {"month": key, "revenueMinor": monthly_revenue[key]}
            for key in selected_months
        ],
        "topProducts": sorted(
            top_products.values(),
            key=lambda item: (item["quantity"], item["revenueMinor"]),
            reverse=True,
        )[:5],
        "productProfitability": sorted(
            product_profitability,
            key=lambda item: (item["grossProfitMinor"], item["revenueMinor"]),
            reverse=True,
        )[:5],
        "deadStock": build_dead_stock_report(products, orders, now=now),
        "customerProfitability": build_customer_profitability_report(
            customers,
            orders,
        ),
        "salesChannels": build_sales_channel_report(
            orders,
            shop_sales,
            now=now,
        ),
        "salesForecast": build_sales_forecast_report(
            orders,
            shop_sales,
            now=now,
            monthly_target_minor=monthly_target_minor,
        ),
        "recentOrders": [
            recent_order_summary(order) for order in recent_orders
        ],
        "workCentre": {
            "needsConfirmation": status_counts["needs-confirmation"],
            "needsPacking": status_counts["confirmed"],
            "lowStockProducts": low_stock_count,
            "outOfStockProducts": out_of_stock_count,
            "unreadNotifications": unread_notification_count,
        },
    }


def get_business_analytics(database, business_id):
    business_reference = database.collection("businesses").document(business_id)
    # Pin all financial inputs to the business read so concurrent writes cannot move between pages.
    business_snapshot = business_reference.get()
    business = business_snapshot.to_dict() or {}
    read_time = business_snapshot.read_time
    orders = [
        serialize_snapshot(snapshot)
        for snapshot in stream_report_snapshots(
            business_reference.collection("orders").order_by("createdAt", direction="DESCENDING"), read_time,
        )
    ]
    products = [
        serialize_snapshot(snapshot)
        for snapshot in stream_report_snapshots(business_reference.collection("products"), read_time)
    ]
    customers = [
        serialize_snapshot(snapshot)
        for snapshot in stream_report_snapshots(business_reference.collection("customers"), read_time)
    ]
    notifications = [
        snapshot.to_dict()
        for snapshot in business_reference.collection("notifications").limit(100).stream()
    ]
    warranty_claims = [
        serialize_snapshot(snapshot)
        for snapshot in stream_report_snapshots(business_reference.collection("warrantyClaims"), read_time)
    ]
    shop_sales = [
        serialize_snapshot(snapshot)
        for snapshot in stream_report_snapshots(business_reference.collection("shopSales"), read_time)
    ]
    return calculate_analytics(
        orders,
        products,
        customers,
        unread_notification_count=sum(
            not notification.get("isRead") for notification in notifications
        ),
        warranty_claims=warranty_claims,
        shop_sales=shop_sales,
        monthly_target_minor=business.get("monthlyRevenueTargetMinor"),
    )


def update_monthly_revenue_target(database, business_id, payload):
    """Persist a seller-defined monthly target without changing sales history."""
    target = payload.get("monthlyTargetMinor")
    if isinstance(target, bool) or not isinstance(target, int):
        raise ApiError(
            "validation_error",
            "Monthly target must be provided as an integer number of cents.",
            422,
        )
    if target < 0 or target > 10_000_000_000:
        raise ApiError(
            "validation_error",
            "Monthly target must be between LKR 0 and LKR 100,000,000.",
            422,
        )

    business_reference = database.collection("businesses").document(business_id)
    # Save the target and cache version together so other clients refresh the forecast after this change.
    business_reference.update({
        "monthlyRevenueTargetMinor": target,
        "updatedAt": firestore.SERVER_TIMESTAMP,
        "analyticsVersion": firestore.Increment(1),
        "analyticsUpdatedAt": firestore.SERVER_TIMESTAMP,
    })
    return target


def _minor_units(value):
    """Coerce saved money values without allowing malformed data to break analytics."""
    try:
        return max(int(value or 0), 0)
    except (TypeError, ValueError, OverflowError):
        return 0


def _customer_name(record):
    customer = record.get("customerSnapshot") or {}
    return customer.get("name") or record.get("customerName") or "Walk-in customer"


def _item_names(record):
    names = [item.get("name") for item in record.get("items", []) if item.get("name")]
    return ", ".join(dict.fromkeys(names)) or "Sale"


def _latest_status_time(record, status):
    history = record.get("statusHistory") or []
    matching = [entry for entry in history if entry.get("to") == status]
    if matching:
        recorded = matching[-1].get("changedAt")
        return recorded or record.get("updatedAt"), bool(recorded)
    return record.get("updatedAt") or record.get("createdAt"), False


def build_transaction_ledger(
    orders,
    shop_sales,
    warranty_claims,
    inventory_transactions=None,
    manual_entries=None,
):
    """Build a sales & expense ledger from source documents and manual records."""
    entries = []

    def add_entry(*, statement_time_recorded=True, **entry):
        entry["amountMinor"] = _minor_units(entry.get("amountMinor"))
        entry["createdAt"] = entry.get("createdAt")
        # Preserve the recorded (or existing sort fallback) timestamp. An
        # undated reversal still counts all-time, but has no statement day.
        entry.update(ledger_statement_fields(entry["createdAt"] if statement_time_recorded else None))
        entries.append(entry)

    for order in orders:
        total_minor = _minor_units(order.get("totalAmountMinor"))
        status = order.get("fulfilmentStatus", "needs-confirmation")
        reference = order.get("orderNumber") or order.get("id") or "Order"
        shared = {
            "sourceId": order.get("id", ""),
            "sourceType": "online-order",
            "reference": reference,
            "customerName": _customer_name(order),
            "description": _item_names(order),
            "paymentMethod": order.get("paymentMethod", "cod"),
            "paymentStatus": order.get("paymentStatus", "unpaid"),
        }
        add_entry(
            **shared,
            id=f"order:{order.get('id') or reference}:sale",
            transactionType="online-order",
            label="Online order",
            direction="credit",
            amountMinor=total_minor,
            status=status,
            createdAt=order.get("createdAt"),
        )
        if status in {"returned", "cancelled"}:
            reversal_time, time_recorded = _latest_status_time(order, status)
            add_entry(
                **shared,
                id=f"order:{order.get('id') or reference}:{status}",
                transactionType=status,
                label="Order return" if status == "returned" else "Order cancellation",
                direction="debit",
                amountMinor=total_minor,
                status=status,
                createdAt=reversal_time,
                statement_time_recorded=time_recorded,
            )

    for sale in shop_sales:
        total_minor = _minor_units(sale.get("totalAmountMinor"))
        status = sale.get("status", "completed")
        reference = sale.get("saleNumber") or sale.get("id") or "Shop sale"
        shared = {
            "sourceId": sale.get("id", ""),
            "sourceType": "shop-sale",
            "reference": reference,
            "customerName": _customer_name(sale),
            "description": _item_names(sale),
            "paymentMethod": sale.get("paymentMethod", "cash"),
            "paymentStatus": "paid" if status != "voided" else "voided",
        }
        add_entry(
            **shared,
            id=f"shop-sale:{sale.get('id') or reference}:sale",
            transactionType="shop-sale",
            label="Shop sale",
            direction="credit",
            amountMinor=total_minor,
            status=status,
            createdAt=sale.get("createdAt"),
        )
        if status == "voided":
            add_entry(
                **shared,
                id=f"shop-sale:{sale.get('id') or reference}:voided",
                transactionType="voided-sale",
                label="Voided shop sale",
                direction="debit",
                amountMinor=total_minor,
                status="voided",
                createdAt=sale.get("voidedAt") or sale.get("updatedAt"),
                statement_time_recorded=bool(sale.get("voidedAt")),
            )

    for claim in warranty_claims:
        impact_minor = _minor_units(
            claim.get("revenueImpactMinor")
            if "revenueImpactMinor" in claim
            else (claim.get("totalExpensesMinor") or 0)
        )
        if impact_minor == 0 and claim.get("otherExpensesMinor"):
            impact_minor = _minor_units(claim.get("otherExpensesMinor"))

        item_name = (claim.get("item") or {}).get("name") or "Warranty claim"
        desc_parts = [item_name]
        if claim.get("reason"):
            desc_parts.append(claim.get("reason"))
        other_exp = _minor_units(claim.get("otherExpensesMinor"))
        if other_exp > 0 and claim.get("otherExpensesNotes"):
            desc_parts.append(f"Expenses: {claim.get('otherExpensesNotes')} (LKR {other_exp / 100:,.2f})")
        elif other_exp > 0:
            desc_parts.append(f"Other expenses: LKR {other_exp / 100:,.2f}")

        add_entry(
            id=f"warranty:{claim.get('id') or claim.get('claimNumber', '')}",
            sourceId=claim.get("id", ""),
            sourceType=claim.get("sourceType", "warranty-claim"),
            reference=claim.get("claimNumber") or claim.get("sourceNumber") or "Warranty",
            customerName=claim.get("customerName") or "Customer",
            description=" · ".join(desc_parts),
            paymentMethod="adjustment",
            paymentStatus=claim.get("status", "open"),
            transactionType="warranty-adjustment",
            label="Warranty expense" if impact_minor > 0 else "Warranty claim",
            direction="debit",
            amountMinor=impact_minor,
            status=claim.get("status", "open"),
            createdAt=claim.get("createdAt"),
        )


    for stock_entry in inventory_transactions or []:
        quantity = int(stock_entry.get("quantity") or 0)
        total_cost_minor = _minor_units(stock_entry.get("totalCostMinor"))
        unit_cost_minor = _minor_units(stock_entry.get("unitCostMinor"))
        ledger_impact = stock_entry.get("ledgerImpact")
        if (
            total_cost_minor <= 0
            or ledger_impact not in {"inventory-debit", "inventory-credit"}
        ):
            continue

        product_name = stock_entry.get("productName") or "Inventory item"
        sku = stock_entry.get("variantSku") or ""
        reference = stock_entry.get("reference") or product_name
        abs_qty = abs(quantity)
        cost_str = f" @ LKR {unit_cost_minor / 100:,.2f}" if unit_cost_minor > 0 else ""

        if ledger_impact == "inventory-credit":
            direction = "credit"
            label = "Supplier refund"
            transaction_type = "supplier-refund"
            status = "completed"
        elif quantity < 0:
            direction = "debit"
            label = "Stock write-off"
            transaction_type = "inventory-purchase"
            status = "written-off"
        else:
            direction = "debit"
            label = "Inventory purchase"
            transaction_type = "inventory-purchase"
            status = "received"

        add_entry(
            id=f"inventory:{stock_entry.get('id') or stock_entry.get('variantId', '')}",
            sourceId=stock_entry.get("id", ""),
            sourceType="inventory-transaction",
            reference=reference,
            customerName="Inventory",
            description=(
                f"{product_name} · {sku} · {abs_qty} unit(s)"
                if sku
                else f"{product_name} · {abs_qty} unit(s)"
            ),
            paymentMethod="inventory-purchase" if direction == "debit" else "supplier-refund",
            paymentStatus="recorded",
            transactionType=transaction_type,
            label=label,
            direction=direction,
            amountMinor=total_cost_minor,
            status=status,
            createdAt=stock_entry.get("createdAt"),
        )

    for manual in manual_entries or []:
        direction = manual.get("direction") or ("debit" if manual.get("type") == "expense" else "credit")
        transaction_type = manual.get("transactionType") or ("expense" if direction == "debit" else "income")
        total_minor = _minor_units(manual.get("amountMinor"))
        if total_minor <= 0:
            continue
        manual_id = str(manual.get("id") or "")
        reference = manual.get("reference") or (f"EXP-{manual_id[:6].upper()}" if direction == "debit" else f"INC-{manual_id[:6].upper()}")
        label = manual.get("category") or manual.get("label") or ("Expense" if direction == "debit" else "Income")
        customer_name = manual.get("customerName") or manual.get("payee") or ("Expense" if direction == "debit" else "Income")
        description = manual.get("description") or manual.get("title") or label
        status = manual.get("status", "completed")
        add_entry(
            id=f"manual:{manual_id}",
            sourceId=manual_id,
            sourceType="manual-entry",
            reference=reference,
            customerName=customer_name,
            description=description,
            paymentMethod=manual.get("paymentMethod", "cash"),
            paymentStatus=manual.get("paymentStatus", "paid"),
            transactionType=transaction_type,
            label=label,
            direction=direction,
            amountMinor=total_minor,
            status=status,
            createdAt=manual.get("createdAt"),
        )

    entries.sort(
        key=lambda entry: as_datetime(entry.get("createdAt"))
        or datetime.min.replace(tzinfo=timezone.utc),
    )
    running_balance = 0
    for entry in entries:
        if entry["direction"] == "credit":
            running_balance += entry["amountMinor"]
        else:
            running_balance -= entry["amountMinor"]
        entry["balanceMinor"] = running_balance

    total_credit = sum(
        entry["amountMinor"] for entry in entries if entry["direction"] == "credit"
    )
    total_debit = sum(
        entry["amountMinor"] for entry in entries if entry["direction"] == "debit"
    )
    entries.reverse()
    return {
        "summary": {
            "transactionCount": len(entries),
            "creditMinor": total_credit,
            "debitMinor": total_debit,
            "netMinor": total_credit - total_debit,
        },
        "entries": entries,
    }


def get_business_ledger(database, business_id):
    business_reference = database.collection("businesses").document(business_id)
    # Use one server snapshot across every collection contributing to the ledger balance.
    read_time = business_reference.get().read_time
    orders = [
        serialize_snapshot(snapshot)
        for snapshot in stream_report_snapshots(business_reference.collection("orders"), read_time)
    ]
    shop_sales = [
        serialize_snapshot(snapshot)
        for snapshot in stream_report_snapshots(business_reference.collection("shopSales"), read_time)
    ]
    warranty_claims = [
        serialize_snapshot(snapshot)
        for snapshot in stream_report_snapshots(business_reference.collection("warrantyClaims"), read_time)
    ]
    inventory_transactions = [
        serialize_snapshot(snapshot)
        for snapshot in stream_report_snapshots(business_reference.collection("inventoryTransactions"), read_time)
    ]
    manual_entries = [
        serialize_snapshot(snapshot)
        for snapshot in stream_report_snapshots(business_reference.collection("ledgerEntries"), read_time)
    ]
    return build_transaction_ledger(
        orders,
        shop_sales,
        warranty_claims,
        inventory_transactions,
        manual_entries=manual_entries,
    )


def record_ledger_entry(database, business_id, payload, user_id=None):
    if not isinstance(payload, dict):
        raise ApiError("validation_error", "Request payload must be a JSON object.", 422)

    entry_type = str(payload.get("type") or payload.get("direction") or "expense").strip().lower()
    if entry_type in {"expense", "debit"}:
        direction = "debit"
        transaction_type = "expense"
    elif entry_type in {"income", "credit"}:
        direction = "credit"
        transaction_type = "income"
    else:
        raise ApiError("validation_error", "Transaction type must be 'expense' or 'income'.", 422)

    raw_minor = payload.get("amountMinor")
    try:
        # Retain the legacy integer field's precedence when old clients send
        # both. Validation for writes is strict; report readers can tolerate
        # malformed historical fields without using that coercion on input.
        amount_minor = (
            non_negative_integer(raw_minor, "Amount in minor units")
            if raw_minor is not None else money_to_minor_units(payload.get("amount"), "Amount")
        )
    except ValueError as error:
        raise ApiError("validation_error", str(error), 422) from error
    if amount_minor <= 0:
        raise ApiError("validation_error", "Amount must be greater than 0.", 422)

    description = str(payload.get("description") or payload.get("title") or "").strip()
    if not description:
        raise ApiError("validation_error", "Description is required.", 422)

    category = str(payload.get("category") or payload.get("label") or ("Expense" if direction == "debit" else "Income")).strip()
    reference = str(payload.get("reference") or "").strip()
    payee = str(payload.get("payee") or payload.get("customerName") or "").strip()
    payment_method = str(payload.get("paymentMethod") or "cash").strip()
    payment_status = str(payload.get("paymentStatus") or "paid").strip()
    notes = str(payload.get("notes") or "").strip()

    custom_date = payload.get("date") or payload.get("createdAt")
    if custom_date:
        if isinstance(custom_date, str):
            try:
                if len(custom_date) == 10:
                    created_at = datetime.strptime(custom_date, "%Y-%m-%d").replace(tzinfo=timezone.utc)
                else:
                    created_at = datetime.fromisoformat(custom_date.replace("Z", "+00:00"))
            except ValueError:
                created_at = datetime.now(timezone.utc)
        elif isinstance(custom_date, datetime):
            created_at = custom_date
        else:
            created_at = datetime.now(timezone.utc)
    else:
        created_at = datetime.now(timezone.utc)

    doc_ref = (
        database.collection("businesses")
        .document(business_id)
        .collection("ledgerEntries")
        .document()
    )

    doc_data = {
        "id": doc_ref.id,
        "type": transaction_type,
        "direction": direction,
        "transactionType": transaction_type,
        "amountMinor": amount_minor,
        "description": description,
        "category": category,
        "label": category,
        "reference": reference or (f"EXP-{doc_ref.id[:6].upper()}" if direction == "debit" else f"INC-{doc_ref.id[:6].upper()}"),
        "customerName": payee or ("Expense" if direction == "debit" else "Income"),
        "payee": payee,
        "paymentMethod": payment_method,
        "paymentStatus": payment_status,
        "notes": notes,
        "createdBy": user_id,
        "status": "completed",
        "createdAt": created_at,
        "updatedAt": firestore.SERVER_TIMESTAMP,
    }

    doc_ref.set(doc_data)
    bump_analytics_version(database, business_id)
    return serialize_snapshot(doc_ref.get())


def delete_ledger_entry(database, business_id, entry_id):
    clean_id = entry_id.replace("manual:", "") if entry_id.startswith("manual:") else entry_id
    doc_ref = (
        database.collection("businesses")
        .document(business_id)
        .collection("ledgerEntries")
        .document(clean_id)
    )
    snapshot = doc_ref.get()
    if not snapshot.exists:
        raise ApiError("not_found", "Ledger entry not found.", 404)
    doc_ref.delete()
    bump_analytics_version(database, business_id)
    return {"id": clean_id, "deleted": True}
