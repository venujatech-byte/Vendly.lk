from collections import defaultdict
import logging
from datetime import datetime, timedelta, timezone

from firebase_admin import auth as firebase_auth, firestore
from google.api_core.exceptions import FailedPrecondition
from google.cloud import firestore as google_firestore
from google.cloud.firestore_v1.base_query import FieldFilter

from app.core.errors import ApiError
from app.core.serialization import serialize_snapshot
from app.services.courier_service import (
    available_waybill_sequence,
    calculate_delivery_fee,
    get_courier,
    recommend_couriers,
)
from app.services.checkout_quote_revision import require_checkout_quote, stale_checkout_quote
from app.services.customer_service import (
    customer_phone_record, get_customer, new_customer_record, require_unused_customer_phone, validate_address,
)
from app.services.fraud_service import (
    global_fraud_reference,
    global_fraud_summary,
    global_registry_increment,
)
from app.services.chat_event_service import (
    send_order_status_chat_message,
    send_payment_recorded_chat_message,
)
from app.services.inventory_batches import consume_fifo_batches
from app.services.analytics_service import stream_report_snapshots
from app.services.cache_revision_service import mark_cache_changed
from app.services.numbers import money_to_minor_units, non_negative_integer
from app.services.product_service import stock_status
from app.services.staff_order_payment_review import (
    AMOUNT_KEYS,
    compare_staff_payment_review,
    require_current_staff_order_member,
    require_staff_courier_price,
    require_staff_variant_amounts,
    validate_staff_payment_review,
)
from app.services.text import optional_text, required_text
from app.services.warranty import warranty_snapshot


LOGGER = logging.getLogger(__name__)
# Sri Lanka (Asia/Colombo) is permanently UTC+05:30 and has no daylight-saving
# time. A fixed offset avoids requiring the optional `tzdata` package on
# Windows development machines.
SRI_LANKA_TIMEZONE = timezone(timedelta(hours=5, minutes=30), name="Asia/Colombo")


ALLOWED_PAYMENT_METHODS = {"cod", "paid", "deposit"}
ALLOWED_ORDER_SOURCES = {
    "dashboard",
    "chatbot",
    "whatsapp",
    "facebook",
    "phone",
    "mini-store",
}

# A customer can cancel only before the seller confirms. The transactional
# write must recheck this narrower window even if the chat already checked.
CUSTOMER_CANCELLABLE_STATUSES = {"needs-confirmation"}

STATUS_TRANSITIONS = {
    "needs-confirmation": {"confirmed", "cancelled"},
    "confirmed": {"packed", "cancelled"},
    "packed": {"shipped", "cancelled"},
    "shipped": {"delivered", "returned"},
    "delivered": set(),
    "returned": set(),
    "cancelled": set(),
}
ORDER_PAGE_SIZE = 200


def returned_customer_risk(returned_order_count):
    """Choose the customer risk level and tag after a returned order."""
    if returned_order_count >= 3:
        return "high", "high-return-rate"

    return "medium", "returned-order"


def validate_order_request(payload):
    try:
        customer_id = required_text(payload.get("customerId"), "Customer", 120)
        private_note = optional_text(payload.get("privateNote"), 2000)
        # The customer's own words, kept as their own field. Buried inside the
        # seller's private note they could not be shown as the customer's
        # instruction, and the notification had nothing to quote.
        customer_note = optional_text(payload.get("customerNote"), 500)
        source = optional_text(payload.get("source"), 40) or "dashboard"
        payment_method = optional_text(payload.get("paymentMethod"), 40) or "cod"
        # The customer chose a bank transfer and has not sent it yet. Recorded
        # as an intention, never as money: an order marked paid on a promise is
        # a parcel shipped for free if the transfer never arrives.
        payment_pending = payload.get("paymentPending") is True
        discount_minor = money_to_minor_units(
            payload.get("discountAmount", 0),
            "Discount",
        )
        deposit_minor = money_to_minor_units(
            payload.get("depositAmount", 0),
            "Deposit amount",
        )
        secondary_phone = optional_text(payload.get("secondaryPhoneNumber"), 30)
        customer_email = optional_text(
            payload.get("customerEmail") or payload.get("email"),
            254,
        )
    except ValueError as error:
        raise ApiError("validation_error", str(error), 422) from error

    if source not in ALLOWED_ORDER_SOURCES:
        raise ApiError("validation_error", "Choose a valid order source.", 422)
    if payment_method not in ALLOWED_PAYMENT_METHODS:
        raise ApiError("validation_error", "Choose a valid payment method.", 422)

    raw_items = payload.get("items")

    if not isinstance(raw_items, list) or not raw_items:
        raise ApiError("validation_error", "Add at least one order item.", 422)
    if len(raw_items) > 50:
        raise ApiError(
            "too_many_order_items",
            "An order can contain no more than 50 item rows.",
            422,
        )

    quantities_by_variant = defaultdict(int)

    for index, item in enumerate(raw_items, start=1):
        if not isinstance(item, dict):
            raise ApiError(
                "validation_error",
                f"Order item {index} must be an object.",
                422,
            )

        try:
            variant_id = required_text(
                item.get("variantId"),
                f"Variant in item {index}",
                120,
            )
            quantity = non_negative_integer(
                item.get("quantity"),
                f"Quantity in item {index}",
            )
        except ValueError as error:
            raise ApiError("validation_error", str(error), 422) from error

        if quantity == 0:
            raise ApiError(
                "validation_error",
                f"Quantity in item {index} must be greater than zero.",
                422,
            )

        quantities_by_variant[variant_id] += quantity

    return {
        "customerId": customer_id,
        "items": [
            {"variantId": variant_id, "quantity": quantity}
            for variant_id, quantity in quantities_by_variant.items()
        ],
        "courierId": optional_text(payload.get("courierId"), 120),
        "deliveryAddress": payload.get("deliveryAddress"),
        "discountMinor": discount_minor,
        "depositMinor": deposit_minor,
        "secondaryPhoneNumber": secondary_phone,
        "paymentMethod": payment_method,
        "paymentPending": payment_pending,
        "source": source,
        "privateNote": private_note,
        "customerNote": customer_note,
        "assignedStaffUid": optional_text(payload.get("assignedStaffUid"), 120),
        "customerUid": optional_text(payload.get("customerUid"), 128),
        "customerEmail": customer_email,
    }


def filter_orders(
    orders,
    status=None,
    search=None,
    date_from=None,
    date_to=None,
    courier_id=None,
):
    if status:
        orders = [order for order in orders if order.get("fulfilmentStatus") == status]
    if courier_id:
        orders = [order for order in orders if order.get("courierId") == courier_id]
    # Firestore timestamps are stored in UTC. Sellers choose dates in Sri
    # Lanka, so compare the calendar date after converting to Asia/Colombo.
    # Without this conversion, orders placed between midnight and 5:30 AM
    # local time appear under the previous UTC day.
    def local_order_date(order):
        value = order.get("createdAt")
        if isinstance(value, datetime):
            timestamp = value
        else:
            try:
                timestamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            except (TypeError, ValueError):
                return str(value or "")[:10]

        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=timezone.utc)
        return timestamp.astimezone(SRI_LANKA_TIMEZONE).date().isoformat()

    if date_from:
        orders = [
            order
            for order in orders
            if local_order_date(order) >= date_from
        ]
    if date_to:
        orders = [
            order
            for order in orders
            if local_order_date(order) <= date_to
        ]
    if search:
        search_text = search.strip().casefold()
        orders = [
            order
            for order in orders
            if search_text in order.get("orderNumber", "").casefold()
            or search_text
            in order.get("customerSnapshot", {}).get("name", "").casefold()
            or search_text
            in order.get("customerSnapshot", {}).get("normalizedPhone", "")
            or search_text in order.get("waybillNumber", "").casefold()
            or any(
                search_text in item.get("name", "").casefold()
                or search_text in item.get("sku", "").casefold()
                or search_text in item.get("barcode", "").casefold()
                for item in order.get("items", [])
            )
        ]

    return orders


def stream_orders(database, business_id):
    collection = (
        database.collection("businesses")
        .document(business_id)
        .collection("orders")
    )
    # Keep server ordering and one read time while callers stop after enough matches.
    for snapshot in stream_report_snapshots(
        collection.order_by("createdAt", direction="DESCENDING"),
        collection.parent.get().read_time,
    ):
        yield serialize_snapshot(snapshot)


def list_orders(
    database,
    business_id,
    status=None,
    search=None,
    date_from=None,
    date_to=None,
    courier_id=None,
):
    orders = list(stream_orders(database, business_id))

    return filter_orders(
        orders,
        status=status,
        search=search,
        date_from=date_from,
        date_to=date_to,
        courier_id=courier_id,
    )


def list_orders_page(
    database, business_id, *, after=None, status=None, search=None,
    date_from=None, date_to=None, courier_id=None,
):
    """Return one bounded scan page; clients continue even when its filter matches are empty."""
    collection = database.collection("businesses").document(business_id).collection("orders")
    query = collection.order_by("createdAt", direction="DESCENDING")
    if after:
        # Cursors identify only a document inside this authenticated tenant, never a caller-supplied path.
        if (
            not isinstance(after, str) or "/" in after or len(after.encode("utf-8")) > 1500
            or after in {".", ".."} or (after.startswith("__") and after.endswith("__"))
        ):
            raise ApiError("invalid_order_cursor", "The order cursor is invalid. Reload the orders list.", 422)
        cursor = collection.document(after).get()
        if not cursor.exists or "createdAt" not in (cursor.to_dict() or {}):
            raise ApiError("invalid_order_cursor", "The order cursor is no longer available. Reload the orders list.", 422)
        query = query.start_after(cursor)
    snapshots = list(query.limit(ORDER_PAGE_SIZE).stream())
    has_more = len(snapshots) == ORDER_PAGE_SIZE
    return {
        "orders": filter_orders(
            [serialize_snapshot(snapshot) for snapshot in snapshots],
            status=status, search=search, date_from=date_from, date_to=date_to, courier_id=courier_id,
        ),
        "hasMore": has_more,
        # Advance using scanned rows, so sparse searches do not stop at an empty matching page.
        "nextCursor": snapshots[-1].id if has_more else None,
    }


def get_order(database, business_id, order_id):
    snapshot = (
        database.collection("businesses")
        .document(business_id)
        .collection("orders")
        .document(order_id)
        .get()
    )

    if not snapshot.exists:
        raise ApiError("order_not_found", "Order not found.", 404)

    return serialize_snapshot(snapshot)


def choose_courier(database, business_id, courier_id, weight_grams, district):
    if courier_id:
        courier = get_courier(database, business_id, courier_id)

        if courier.get("status") != "active":
            raise ApiError("invalid_courier", "Choose an active courier.", 422)

        return courier

    recommendations = recommend_couriers(
        database,
        business_id,
        weight_grams,
        district,
    )

    if not recommendations:
        raise ApiError(
            "courier_required",
            "Add an active courier before creating an order.",
            422,
        )

    return recommendations[0]["courier"]


def create_order(database, business_id, uid, payload, *, customer_contact=None, confirmed_amounts=None,
                 checkout_quote_binding=None, register_checkout_customer=False, on_committed=None,
                 staff_payment_review=None):
    request_data = validate_order_request(payload)
    expected_staff_review = None
    reviewed_received_minor = None
    if staff_payment_review is not None:
        if confirmed_amounts is not None or checkout_quote_binding is not None or customer_contact is not None:
            raise ValueError("Staff payment review cannot be combined with a public checkout")
        expected_staff_review, reviewed_received_minor = validate_staff_payment_review(
            staff_payment_review, request_data, payload,
        )
        confirmed_amounts = {key: expected_staff_review[key] for key in AMOUNT_KEYS}
        request_data["discountMinor"] = expected_staff_review["discountMinor"]
        if request_data["paymentMethod"] == "deposit":
            request_data["depositMinor"] = reviewed_received_minor
    business_reference = database.collection("businesses").document(business_id)
    customer_reference = business_reference.collection("customers").document(
        request_data["customerId"],
    )
    phone_reference = None
    if register_checkout_customer:
        # This opt-in is internal; seller and public JSON payloads cannot set it.
        if customer_contact is None or not uid.startswith("public-chat:"):
            raise ValueError("New checkout registration requires a validated checkout contact")
        customer = new_customer_record(customer_contact)
        phone_reference = business_reference.collection("phoneRegistry").document(customer["normalizedPhone"])
    else:
        customer = get_customer(database, business_id, request_data["customerId"])

    try:
        delivery_address = validate_address(
            customer_contact["address"] if customer_contact is not None
            else request_data["deliveryAddress"] or customer.get("defaultAddress"),
        )
    except ValueError as error:
        raise ApiError("validation_error", str(error), 422) from error

    variant_collection = business_reference.collection("productVariants")
    preliminary_variants = []
    preliminary_weight = 0

    for item in request_data["items"]:
        snapshot = variant_collection.document(item["variantId"]).get()

        if not snapshot.exists:
            raise ApiError("variant_not_found", "A selected product is unavailable.", 404)

        variant = snapshot.to_dict()
        if expected_staff_review is not None:
            require_staff_variant_amounts(variant)
        preliminary_variants.append(variant)
        preliminary_weight += variant.get("weightGrams", 0) * item["quantity"]

    courier = choose_courier(
        database,
        business_id,
        request_data["courierId"],
        preliminary_weight,
        delivery_address["district"],
    )
    courier_reference = business_reference.collection("couriers").document(courier["id"])
    order_reference = business_reference.collection("orders").document()
    waybill_reference = business_reference.collection("waybills").document(order_reference.id)
    notification_reference = business_reference.collection("notifications").document()
    fraud_notification_reference = business_reference.collection("notifications").document()
    registry_reference = global_fraud_reference(
        database,
        customer.get("normalizedPhone", ""),
    )
    # Status changes can contend when several orders contain the same variant.
    # Firestore retries optimistic transactions, but the default five attempts
    # is too small for a busy dashboard batch update.
    transaction = database.transaction(max_attempts=10)

    @google_firestore.transactional
    def create_in_transaction(current_transaction):
        if checkout_quote_binding is not None:
            chat_reference, revision = checkout_quote_binding
            bound_session = chat_reference.get(transaction=current_transaction).to_dict() or {}
            if bound_session.get("businessId") != business_id:
                raise stale_checkout_quote()
            require_checkout_quote(bound_session, revision)

        if expected_staff_review is not None:
            require_current_staff_order_member(
                business_reference.collection("members").document(uid).get(transaction=current_transaction),
            )
        business_snapshot = business_reference.get(transaction=current_transaction)
        customer_snapshot = customer_reference.get(transaction=current_transaction)
        courier_snapshot = courier_reference.get(transaction=current_transaction)
        registry_snapshot = registry_reference.get(transaction=current_transaction)

        if not business_snapshot.exists:
            raise ApiError("business_not_found", "Business not found.", 404)
        if register_checkout_customer:
            require_unused_customer_phone(phone_reference.get(transaction=current_transaction))
            if customer_snapshot.exists:
                raise ApiError("checkout_customer_conflict", "Please retry this checkout.", 409)
            customer_data = customer
        else:
            if not customer_snapshot.exists:
                raise ApiError("customer_not_found", "Customer not found.", 404)
            customer_data = customer_snapshot.to_dict()
            if customer_data.get("status") != "active":
                raise ApiError("customer_blocked", "This customer is not active.", 409)
        if not courier_snapshot.exists or courier_snapshot.to_dict().get("status") != "active":
            raise ApiError("invalid_courier", "Choose an active courier.", 422)

        variant_snapshots = {}
        product_snapshots = {}

        for item in request_data["items"]:
            variant_reference = variant_collection.document(item["variantId"])
            variant_snapshot = variant_reference.get(transaction=current_transaction)

            if not variant_snapshot.exists:
                raise ApiError(
                    "variant_not_found",
                    "A selected product is unavailable.",
                    404,
                )

            variant = variant_snapshot.to_dict()

            if variant.get("status") != "active":
                raise ApiError("inactive_variant", "A selected product is inactive.", 409)
            if variant.get("stockAvailable", 0) < item["quantity"]:
                raise ApiError(
                    "insufficient_stock",
                    f"Only {variant.get('stockAvailable', 0)} unit(s) are available for SKU {variant.get('sku')}.",
                    409,
                )

            variant_snapshots[item["variantId"]] = variant_snapshot
            product_id = variant.get("productId")

            if product_id not in product_snapshots:
                product_snapshot = business_reference.collection("products").document(
                    product_id,
                ).get(transaction=current_transaction)

                if not product_snapshot.exists or product_snapshot.to_dict().get("status") != "active":
                    raise ApiError(
                        "inactive_product",
                        "A selected product is unavailable.",
                        409,
                    )

                product_snapshots[product_id] = product_snapshot

        business = business_snapshot.to_dict()
        courier_data = courier_snapshot.to_dict()
        registry_summary = global_fraud_summary(
            registry_snapshot.to_dict() if registry_snapshot.exists else {},
        )
        has_global_fraud_warning = registry_summary["score"] > 0
        sequence = business.get("nextOrderSequence", 1)
        order_prefix = business.get("orderPrefix", "VD")
        order_number = f"{order_prefix}-{sequence:06d}"
        waybill_sequence = available_waybill_sequence(courier_data)
        if waybill_sequence is None:
            raise ApiError(
                "waybill_range_exhausted",
                "This courier's waybill range is exhausted. Add a new range before creating the order.",
                409,
            )
        waybill_number = (
            f"{courier_data.get('waybillPrefix', 'VWB')}-{waybill_sequence:08d}"
        )
        items = []
        warranty_started_at = datetime.now(timezone.utc)
        subtotal_minor = 0
        total_weight_grams = 0
        quantities_by_product = defaultdict(int)
        consumed_variant_batches = {}

        for requested_item in request_data["items"]:
            variant_snapshot = variant_snapshots[requested_item["variantId"]]
            variant = variant_snapshot.to_dict()
            product = product_snapshots[variant["productId"]].to_dict()
            quantity = requested_item["quantity"]
            if expected_staff_review is not None:
                require_staff_variant_amounts(variant)
            unit_price_minor = variant.get("sellingPriceMinor", 0)
            line_total_minor = unit_price_minor * quantity
            line_weight_grams = variant.get("weightGrams", 0) * quantity
            media = product.get("media", [])

            # FIFO batch consumption for accurate cost of goods sold
            existing_batches = variant.get("inventoryBatches")
            updated_batches, line_cost, weighted_unit_cost, active_cost = consume_fifo_batches(
                existing_batches,
                quantity,
                variant.get("costPriceMinor", product.get("costPriceMinor", 0)),
            )
            consumed_variant_batches[variant_snapshot.id] = {
                "batches": updated_batches,
                "activeCost": active_cost,
            }

            items.append(
                {
                    "productId": variant["productId"],
                    "variantId": variant_snapshot.id,
                    "name": product.get("name", "Product"),
                    "size": variant.get("size", ""),
                    "sku": variant.get("sku", ""),
                    "barcode": variant.get("barcode", ""),
                    "quantity": quantity,
                    "unitPriceMinor": unit_price_minor,
                    "unitCostMinor": weighted_unit_cost,
                    "unitWeightGrams": variant.get("weightGrams", 0),
                    "lineTotalMinor": line_total_minor,
                    "mediaUrl": media[0].get("url", "") if media else "",
                    # These terms are frozen at the time of sale.
                    **warranty_snapshot(product, warranty_started_at),
                },
            )
            subtotal_minor += line_total_minor
            total_weight_grams += line_weight_grams
            quantities_by_product[variant["productId"]] += quantity

        if request_data["discountMinor"] > subtotal_minor:
            raise ApiError(
                "invalid_discount",
                "Discount cannot be greater than the item subtotal.",
                422,
            )

        if expected_staff_review is not None:
            require_staff_courier_price(courier_data, delivery_address["district"], total_weight_grams)
        delivery_fee_minor = calculate_delivery_fee(
            courier_data,
            total_weight_grams,
            delivery_address["district"],
        )
        tax_minor = 0
        total_minor = (
            subtotal_minor
            - request_data["discountMinor"]
            + delivery_fee_minor
            + tax_minor
        )
        # Compare against the customer's quote before committing stock or order
        # writes. A different courier may require consent even at the same fee.
        if confirmed_amounts is not None:
            current_amounts = {
                "subtotalMinor": subtotal_minor,
                "deliveryFeeMinor": delivery_fee_minor,
            }
            if "courierId" in confirmed_amounts:
                current_amounts["courierId"] = courier_snapshot.id
            if expected_staff_review is not None:
                compare_staff_payment_review(
                    expected_staff_review, current_amounts, items, request_data, business, delivery_address,
                    tax_minor=tax_minor, total_minor=total_minor, amounts_changed=current_amounts != confirmed_amounts,
                )
            elif current_amounts != confirmed_amounts:
                raise ApiError(
                    "checkout_quote_changed",
                    "The order price needs your confirmation.",
                    409,
                    details={
                        **current_amounts,
                        "courierId": courier_snapshot.id,
                        "courierName": courier_data.get("name", ""),
                        "unitPricesMinor": {item["variantId"]: item["unitPriceMinor"] for item in items},
                    },
                )
        timestamp = firestore.SERVER_TIMESTAMP

        for requested_item in request_data["items"]:
            variant_snapshot = variant_snapshots[requested_item["variantId"]]
            variant = variant_snapshot.to_dict()
            quantity = requested_item["quantity"]
            available_before = variant.get("stockAvailable", 0)
            available_after = available_before - quantity
            reserved_after = variant.get("stockReserved", 0) + quantity
            product = product_snapshots[variant["productId"]].to_dict()
            threshold = product.get("lowStockThreshold", 0)
            batch_info = consumed_variant_batches.get(variant_snapshot.id, {})

            variant_updates = {
                "stockReserved": reserved_after,
                "stockAvailable": available_after,
                "stockStatus": stock_status(available_after, threshold),
                "updatedAt": timestamp,
            }
            if "batches" in batch_info:
                variant_updates["inventoryBatches"] = batch_info["batches"]
                variant_updates["costPriceMinor"] = batch_info["activeCost"]

            current_transaction.update(
                variant_snapshot.reference,
                variant_updates,
            )
            current_transaction.set(
                business_reference.collection("inventoryTransactions").document(),
                {
                    "productId": variant["productId"],
                    "variantId": variant_snapshot.id,
                    "type": "reserve",
                    "quantity": quantity,
                    "stockBefore": available_before,
                    "stockAfter": available_after,
                    "orderId": order_reference.id,
                    "reference": order_number,
                    "reason": "Order created",
                    "performedBy": uid,
                    "createdAt": timestamp,
                },
            )

        for product_id, reserved_quantity in quantities_by_product.items():
            product_snapshot = product_snapshots[product_id]
            product = product_snapshot.to_dict()
            variant_updates = {
                item["variantId"]: item["quantity"]
                for item in request_data["items"]
                if variant_snapshots[item["variantId"]].to_dict().get("productId")
                == product_id
            }
            summaries = []

            for summary in product.get("variantSummaries", []):
                quantity = variant_updates.get(summary.get("id"), 0)
                batch_info = consumed_variant_batches.get(summary.get("id"), {})

                if quantity:
                    available = summary.get("stockAvailable", 0) - quantity
                    updated_summary = {
                        **summary,
                        "stockReserved": summary.get("stockReserved", 0) + quantity,
                        "stockAvailable": available,
                        "stockStatus": stock_status(
                            available,
                            product.get("lowStockThreshold", 0),
                        ),
                    }
                    if "activeCost" in batch_info:
                        updated_summary["costPriceMinor"] = batch_info["activeCost"]
                        updated_summary["inventoryBatches"] = batch_info["batches"]
                    summaries.append(updated_summary)
                else:
                    summaries.append(summary)

            available_product_stock = product.get("availableStock", 0) - reserved_quantity
            product_updates = {
                "reservedStock": product.get("reservedStock", 0) + reserved_quantity,
                "availableStock": available_product_stock,
                "stockStatus": stock_status(
                    available_product_stock,
                    product.get("lowStockThreshold", 0),
                ),
                "variantSummaries": summaries,
                "updatedAt": timestamp,
            }
            # If single variant, sync active cost price
            if (not product.get("hasSizes") or len(summaries) <= 1) and summaries:
                product_updates["costPriceMinor"] = summaries[0].get("costPriceMinor", product.get("costPriceMinor", 0))

            current_transaction.update(
                product_snapshot.reference,
                product_updates,
            )

        # Order reservations also change cached inventory, including orders placed by the mobile app.
        mark_cache_changed(database, business_id, "products", current_transaction)

        if request_data["depositMinor"] > total_minor:
            raise ApiError("invalid_deposit", "Deposit cannot exceed the order total.", 422)

        paid_amount_minor = (
            reviewed_received_minor
            if reviewed_received_minor is not None
            else 0
            if request_data["paymentPending"]
            else total_minor
            if request_data["paymentMethod"] == "paid"
            else request_data["depositMinor"]
            if request_data["paymentMethod"] == "deposit"
            else 0
        )
        payment_status = (
            # Distinct from "unpaid", which is a cash-on-delivery order behaving
            # normally. This one is waiting on a transfer and must not ship.
            "pending-payment"
            if request_data["paymentPending"]
            else "paid" if paid_amount_minor == total_minor
            else "partially-paid" if paid_amount_minor > 0
            else "unpaid"
        )
        # Phone matching remains internal; guest order contacts never inherit the matched profile.
        contact = customer_contact if customer_contact is not None else customer_data
        resolved_customer_email = (
            customer_contact["email"] if customer_contact is not None
            else request_data.get("customerEmail") or customer_data.get("email", "")
        )
        if customer_contact is None and not resolved_customer_email and request_data.get("customerUid"):
            try:
                user_rec = firebase_auth.get_user(request_data["customerUid"])
                resolved_customer_email = (user_rec.email or "").strip()
            except Exception:
                pass

        current_transaction.set(
            order_reference,
            {
                "orderNumber": order_number,
                "customerId": customer_snapshot.id,
                "customerSnapshot": {
                    "name": contact.get("name", ""),
                    "normalizedPhone": contact.get("normalizedPhone", ""),
                    "email": resolved_customer_email,
                    "secondaryPhoneNumber": request_data["secondaryPhoneNumber"] or contact.get("normalizedSecondaryPhone", ""),
                    "riskLevel": customer_data.get("riskLevel", "low"),
                },
                "items": items,
                "itemCount": sum(item["quantity"] for item in items),
                "subtotalMinor": subtotal_minor,
                "discountTotalMinor": request_data["discountMinor"],
                "deliveryFeeMinor": delivery_fee_minor,
                "taxTotalMinor": tax_minor,
                "totalAmountMinor": total_minor,
                "paidAmountMinor": paid_amount_minor,
                "depositAmountMinor": request_data["depositMinor"],
                "balanceAmountMinor": total_minor - paid_amount_minor,
                "paymentMethod": request_data["paymentMethod"],
                "paymentStatus": payment_status,
                "fulfilmentStatus": "needs-confirmation",
                "deliveryAddress": delivery_address,
                "district": delivery_address["district"],
                "courierId": courier_snapshot.id,
                "courierSnapshot": {
                    "name": courier_data.get("name", ""),
                    "code": courier_data.get("code", ""),
                    "averageDeliveryDays": courier_data.get(
                        "averageDeliveryDays",
                        0,
                    ),
                },
                "totalWeightGrams": total_weight_grams,
                "source": request_data["source"],
                "privateNote": request_data["privateNote"],
                "customerNote": request_data["customerNote"],
                "assignedStaffUid": request_data["assignedStaffUid"] or uid,
                "waybillNumber": waybill_number,
                "stockReservationStatus": "reserved",
                "createdBy": uid,
                "customerUid": request_data["customerUid"],
                # Record provenance so old copied contacts can be distinguished from submitted details.
                **({"customerContactSource": "checkout"} if customer_contact is not None else {}),
                "fraudRiskSnapshot": {
                    **registry_summary,
                    "matched": has_global_fraud_warning,
                    "checkedAt": datetime.now(timezone.utc),
                },
                "createdAt": timestamp,
                "updatedAt": timestamp,
            },
        )
        current_transaction.update(
            business_reference,
            {
                "nextOrderSequence": sequence + 1,
                "updatedAt": timestamp,
            },
        )
        customer_changes = {
            "totalOrderCount": customer_data.get("totalOrderCount", 0) + 1,
            "lastOrderId": order_reference.id,
            "lastOrderNumber": order_number,
            "lastOrderDate": datetime.now(timezone.utc),
            "updatedAt": timestamp,
        }
        # Only authenticated seller-created orders may fill a matched customer's contact record.
        if customer_contact is None and resolved_customer_email and not customer_data.get("email"):
            customer_changes["email"] = resolved_customer_email
        if has_global_fraud_warning:
            customer_changes.update(
                {
                    "globalFraudWarning": {
                        **registry_summary,
                        "matched": True,
                        "checkedAt": datetime.now(timezone.utc),
                    },
                    "fraudScore": max(
                        int(customer_data.get("fraudScore") or 0),
                        registry_summary["score"],
                    ),
                    "riskLevel": registry_summary["riskLevel"],
                    "tags": ([*customer_data["tags"], "global-fraud-warning"] if register_checkout_customer
                             else firestore.ArrayUnion(["global-fraud-warning"])),
                },
            )
        if register_checkout_customer:
            # The profile, phone reservation and cache publication are staged
            # only alongside the approved order; a failed quote leaves none.
            current_transaction.set(customer_reference, {**customer_data, **customer_changes})
            current_transaction.set(
                phone_reference, customer_phone_record(customer_reference.id, customer_data["normalizedPhone"]),
            )
        else:
            current_transaction.update(customer_reference, customer_changes)
        mark_cache_changed(database, business_id, "customers", current_transaction)
        current_transaction.update(
            courier_reference,
            {
                "nextWaybillSequence": waybill_sequence + 1,
                "updatedAt": timestamp,
            },
        )
        current_transaction.set(
            waybill_reference,
            {
                "waybillNumber": waybill_number,
                "orderId": order_reference.id,
                "orderNumber": order_number,
                "courierId": courier_snapshot.id,
                "courierSnapshot": {
                    "name": courier_data.get("name", ""),
                    "code": courier_data.get("code", ""),
                },
                "customerSnapshot": {
                    "name": contact.get("name", ""),
                    "normalizedPhone": contact.get("normalizedPhone", ""),
                },
                "deliveryAddress": delivery_address,
                "totalWeightGrams": total_weight_grams,
                "generatedBy": uid,
                "createdAt": timestamp,
            },
        )
        current_transaction.set(
            notification_reference,
            {
                "type": "new-order",
                "title": f"New order {order_number}",
                # A note is an instruction about this delivery - a landmark, a
                # time to call, a gift wrap. It is worth nothing if the seller
                # only finds it after opening the order.
                "message": (
                    f"{customer_data.get('name', 'Customer')} placed an order."
                    + (
                        f' Note: "{request_data["customerNote"]}"'
                        if request_data["customerNote"]
                        else ""
                    )
                ),
                "hasCustomerNote": bool(request_data["customerNote"]),
                "orderId": order_reference.id,
                "orderNumber": order_number,
                "isRead": False,
                "createdAt": timestamp,
            },
        )
        if has_global_fraud_warning:
            current_transaction.set(
                fraud_notification_reference,
                {
                    "type": "fraud-warning",
                    "title": f"Fraud warning for {order_number}",
                    "message": (
                        f"{customer_data.get('name', 'Customer')} matches the global "
                        f"fraud registry ({registry_summary['reportCount']} report(s), "
                        f"{registry_summary['returnedOrderCount']} return(s))."
                    ),
                    "orderId": order_reference.id,
                    "orderNumber": order_number,
                    "customerId": customer_snapshot.id,
                    "riskLevel": registry_summary["riskLevel"],
                    "fraudScore": registry_summary["score"],
                    "isRead": False,
                    "createdAt": timestamp,
                },
            )

        if checkout_quote_binding is not None:
            # Stock, the order and the one-use authorization commit together.
            current_transaction.update(chat_reference, {"checkoutQuote": None})
        mark_cache_changed(database, business_id, "orders", current_transaction)

    create_in_transaction(transaction)
    if on_committed is not None:
        on_committed()
    created_order = get_order(database, business_id, order_reference.id)

    try:
        from app.services.operations_service import dispatch_notification
        from app.services.email_service import send_order_confirmation_email

        order_num = created_order.get("orderNumber") or order_reference.id
        cust_snapshot = created_order.get("customerSnapshot") or {}
        cust_name = cust_snapshot.get("name") or customer.get("name") or "Customer"
        fraud_snapshot = created_order.get("fraudRiskSnapshot") or {}
        has_fraud_warning = bool(fraud_snapshot.get("matched"))

        dispatch_notification(
            database,
            business_id,
            notification_reference.id,
            {
                "id": notification_reference.id,
                "type": "new-order",
                "title": f"New order {order_num}",
                "message": (
                    f"{cust_name} placed an order."
                    + (
                        f' Note: "{request_data["customerNote"]}"'
                        if request_data.get("customerNote")
                        else ""
                    )
                ),
                "hasCustomerNote": bool(request_data.get("customerNote")),
                "orderId": order_reference.id,
                "orderNumber": order_num,
                "isRead": False,
            },
            send_email=True,
        )

        if has_fraud_warning:
            dispatch_notification(
                database,
                business_id,
                fraud_notification_reference.id,
                {
                    "id": fraud_notification_reference.id,
                    "type": "fraud-warning",
                    "title": f"Fraud warning for {order_num}",
                    "message": (
                        f"{cust_name} matches the global "
                        f"fraud registry ({fraud_snapshot.get('reportCount', 0)} report(s), "
                        f"{fraud_snapshot.get('returnedOrderCount', 0)} return(s))."
                    ),
                    "orderId": order_reference.id,
                    "orderNumber": order_num,
                    "customerId": created_order.get("customerId"),
                    "riskLevel": fraud_snapshot.get("riskLevel", "low"),
                    "fraudScore": fraud_snapshot.get("fraudScore") or fraud_snapshot.get("score") or 0,
                    "isRead": False,
                },
                send_email=True,
            )

        customer_email = cust_snapshot.get("email") or (customer.get("email") if customer_contact is None else "")
        if customer_email:
            b_snap = business_reference.get()
            b_dict = b_snap.to_dict() if b_snap.exists else {}
            send_order_confirmation_email(created_order, b_dict, recipient_email=customer_email)
    except Exception as notif_err:
        LOGGER.warning("Could not dispatch post-order notifications or email: %s", notif_err)

    return created_order


def _order_status_changes(current_status, new_status, uid, note):
    # Keep manual and payment-triggered confirmations consistent in history.
    return {
        "fulfilmentStatus": new_status,
        "updatedAt": firestore.SERVER_TIMESTAMP,
        "statusHistory": firestore.ArrayUnion([
            {
                "from": current_status,
                "to": new_status,
                "note": note,
                "changedBy": uid,
                "changedAt": datetime.now(timezone.utc),
            },
        ]),
    }


def update_order_status(database, business_id, order_id, uid, payload):
    try:
        new_status = required_text(payload.get("status"), "Order status", 40)
        note = optional_text(payload.get("note"), 500)
    except ValueError as error:
        raise ApiError("validation_error", str(error), 422) from error

    order_reference = (
        database.collection("businesses")
        .document(business_id)
        .collection("orders")
        .document(order_id)
    )
    business_reference = database.collection("businesses").document(business_id)
    chat_cancel_reference = None
    if new_status == "cancelled" and str(uid).startswith("public-chat:"):
        chat_cancel_reference = database.collection("publicChatSessions").document(uid.split(":", 1)[1])
    # Allocated outside the transaction, as create_order does: a document
    # reference must not be created during a retry.
    status_notification_reference = business_reference.collection(
        "notifications",
    ).document()
    transaction = database.transaction()

    @google_firestore.transactional
    def update_in_transaction(current_transaction):
        order_snapshot = order_reference.get(transaction=current_transaction)
        if chat_cancel_reference is not None:
            chat_snapshot = chat_cancel_reference.get(transaction=current_transaction)
            chat = chat_snapshot.to_dict() if chat_snapshot.exists else {}
            if (chat.get("businessId") != business_id or chat.get("state") != "confirming-cancel"
                    or chat.get("orderId") != order_id or chat.get("pendingCancelOrderId") != order_id
                    or chat.get("aiPaused")):
                raise ApiError("chat_cancellation_mismatch", "Cancellation confirmation is no longer active.", 409)

        if not order_snapshot.exists:
            raise ApiError("order_not_found", "Order not found.", 404)

        order = order_snapshot.to_dict()
        current_status = order.get("fulfilmentStatus")
        if chat_cancel_reference is not None and current_status not in CUSTOMER_CANCELLABLE_STATUSES:
            raise ApiError("chat_cancellation_advanced", "The order is no longer awaiting confirmation.", 409)
        allowed_next_statuses = STATUS_TRANSITIONS.get(current_status, set())

        if new_status not in allowed_next_statuses:
            raise ApiError(
                "invalid_status_transition",
                f"Order cannot move from {current_status} to {new_status}.",
                409,
                {"allowedStatuses": sorted(allowed_next_statuses)},
            )

        # A bank transfer that has not arrived yet. Confirming starts the shop
        # picking and packing against money nobody has received, which is the
        # whole risk the customer chose bank transfer to avoid for the seller.
        # Cancelling stays available - an order that never gets paid has to be
        # closable.
        if (
            new_status == "confirmed"
            and order.get("paymentStatus") == "pending-payment"
        ):
            raise ApiError(
                "payment_not_received",
                "This order is waiting on a bank transfer. Record the payment "
                "before confirming it.",
                409,
            )

        stock_action = None

        if new_status in {"cancelled", "returned"}:
            stock_action = "release"
        elif new_status == "delivered":
            stock_action = "sell"

        variant_snapshots = {}
        product_snapshots = {}
        customer_snapshot = None
        courier_snapshot = None

        if stock_action:
            customer_reference = business_reference.collection("customers").document(
                order["customerId"],
            )
            courier_reference = business_reference.collection("couriers").document(
                order["courierId"],
            )
            customer_snapshot = customer_reference.get(transaction=current_transaction)
            courier_snapshot = courier_reference.get(transaction=current_transaction)

            for item in order.get("items", []):
                variant_reference = business_reference.collection(
                    "productVariants",
                ).document(item["variantId"])
                variant_snapshot = variant_reference.get(transaction=current_transaction)

                if not variant_snapshot.exists:
                    raise ApiError(
                        "variant_not_found",
                        "A reserved product size/SKU no longer exists.",
                        409,
                    )

                variant_snapshots[item["variantId"]] = variant_snapshot
                product_id = item["productId"]

                if product_id not in product_snapshots:
                    product_snapshot = business_reference.collection("products").document(
                        product_id,
                    ).get(transaction=current_transaction)

                    if not product_snapshot.exists:
                        raise ApiError(
                            "product_not_found",
                            "A product in this order no longer exists.",
                            409,
                        )

                    product_snapshots[product_id] = product_snapshot

        timestamp = firestore.SERVER_TIMESTAMP

        if stock_action:
            quantities_by_product = defaultdict(int)

            for item in order.get("items", []):
                quantity = item["quantity"]
                variant_snapshot = variant_snapshots[item["variantId"]]
                variant = variant_snapshot.to_dict()
                product = product_snapshots[item["productId"]].to_dict()
                reserved_before = variant.get("stockReserved", 0)

                if reserved_before < quantity:
                    raise ApiError(
                        "invalid_stock_reservation",
                        "The order stock reservation is incomplete.",
                        409,
                    )

                reserved_after = reserved_before - quantity
                available_before = variant.get("stockAvailable", 0)
                on_hand_before = variant.get("stockOnHand", 0)

                if stock_action == "release":
                    available_after = available_before + quantity
                    on_hand_after = on_hand_before
                else:
                    available_after = available_before
                    on_hand_after = on_hand_before - quantity

                current_transaction.update(
                    variant_snapshot.reference,
                    {
                        "stockOnHand": on_hand_after,
                        "stockReserved": reserved_after,
                        "stockAvailable": available_after,
                        "stockStatus": stock_status(
                            available_after,
                            product.get("lowStockThreshold", 0),
                        ),
                        "updatedAt": timestamp,
                    },
                )
                current_transaction.set(
                    business_reference.collection("inventoryTransactions").document(),
                    {
                        "productId": item["productId"],
                        "variantId": item["variantId"],
                        "type": stock_action,
                        "quantity": quantity,
                        "stockBefore": (
                            available_before
                            if stock_action == "release"
                            else on_hand_before
                        ),
                        "stockAfter": (
                            available_after
                            if stock_action == "release"
                            else on_hand_after
                        ),
                        "orderId": order_id,
                        "reference": order.get("orderNumber", ""),
                        "reason": f"Order marked {new_status}",
                        "performedBy": uid,
                        "createdAt": timestamp,
                    },
                )
                quantities_by_product[item["productId"]] += quantity

            for product_id, quantity in quantities_by_product.items():
                product_snapshot = product_snapshots[product_id]
                product = product_snapshot.to_dict()
                item_quantities = {
                    item["variantId"]: item["quantity"]
                    for item in order.get("items", [])
                    if item["productId"] == product_id
                }
                summaries = []

                for summary in product.get("variantSummaries", []):
                    item_quantity = item_quantities.get(summary.get("id"), 0)

                    if not item_quantity:
                        summaries.append(summary)
                        continue

                    available = summary.get("stockAvailable", 0)
                    on_hand = summary.get("stockOnHand", 0)

                    if stock_action == "release":
                        available += item_quantity
                    else:
                        on_hand -= item_quantity

                    summaries.append(
                        {
                            **summary,
                            "stockOnHand": on_hand,
                            "stockReserved": summary.get("stockReserved", 0)
                            - item_quantity,
                            "stockAvailable": available,
                            "stockStatus": stock_status(
                                available,
                                product.get("lowStockThreshold", 0),
                            ),
                        },
                    )

                available_product_stock = product.get("availableStock", 0)
                total_product_stock = product.get("totalStock", 0)

                if stock_action == "release":
                    available_product_stock += quantity
                else:
                    total_product_stock -= quantity

                current_transaction.update(
                    product_snapshot.reference,
                    {
                        "totalStock": total_product_stock,
                        "reservedStock": product.get("reservedStock", 0) - quantity,
                        "availableStock": available_product_stock,
                        "stockStatus": stock_status(
                            available_product_stock,
                            product.get("lowStockThreshold", 0),
                        ),
                        "variantSummaries": summaries,
                        "updatedAt": timestamp,
                    },
                )

        # Only stock-changing transitions affect the product cache.
        if product_snapshots:
            mark_cache_changed(database, business_id, "products", current_transaction)

        order_changes = _order_status_changes(current_status, new_status, uid, note)

        if stock_action == "release":
            order_changes["stockReservationStatus"] = "released"
        elif stock_action == "sell":
            order_changes["stockReservationStatus"] = "sold"

        current_transaction.update(order_reference, order_changes)
        if chat_cancel_reference is not None:
            current_transaction.update(chat_cancel_reference, {"pendingCancelOrderId": None})
        mark_cache_changed(database, business_id, "orders", current_transaction)

        # A customer cancelling is news to the seller: stock has just been
        # released, anything already picked has to be put back, and a courier
        # may have been booked. A seller cancelling their own order is not -
        # they were the one who did it.
        if new_status == "cancelled" and str(uid).startswith("public-chat:"):
            customer_name = (order.get("customerSnapshot") or {}).get(
                "name",
                "The customer",
            )
            current_transaction.set(
                status_notification_reference,
                {
                    "type": "order-cancelled",
                    "title": f"Order {order.get('orderNumber', '')} cancelled",
                    "message": (
                        f"{customer_name} cancelled this order from the chat."
                        + (f" Reason: {note}" if note else "")
                        + " The reserved stock has been released."
                    ),
                    "orderId": order_reference.id,
                    "orderNumber": order.get("orderNumber", ""),
                    "isRead": False,
                    "createdAt": timestamp,
                },
            )

        if new_status == "delivered" and customer_snapshot and customer_snapshot.exists:
            customer = customer_snapshot.to_dict()
            current_transaction.update(
                customer_snapshot.reference,
                {
                    "completedOrderCount": customer.get("completedOrderCount", 0) + 1,
                    "totalSpentMinor": customer.get("totalSpentMinor", 0)
                    + order.get("totalAmountMinor", 0),
                    "tags": firestore.ArrayUnion(["repeat-customer"]),
                    "updatedAt": timestamp,
                },
            )

        if new_status == "returned" and customer_snapshot and customer_snapshot.exists:
            customer = customer_snapshot.to_dict()
            returned_count = customer.get("returnedOrderCount", 0) + 1
            risk_level, return_tag = returned_customer_risk(returned_count)
            customer_phone = order.get("customerSnapshot", {}).get(
                "normalizedPhone",
                "",
            )
            current_transaction.update(
                customer_snapshot.reference,
                {
                    "returnedOrderCount": returned_count,
                    "riskLevel": risk_level,
                    "lastReturnedOrderDate": datetime.now(timezone.utc),
                    "lastReturnReason": note or "returned-order",
                    "tags": firestore.ArrayUnion([return_tag]),
                    "updatedAt": timestamp,
                },
            )
            if customer_phone:
                current_transaction.set(
                    global_fraud_reference(database, customer_phone),
                    global_registry_increment(returned_count=1),
                    merge=True,
                )

        # Customer totals and return risk change only on these terminal transitions.
        if new_status in {"delivered", "returned"} and customer_snapshot and customer_snapshot.exists:
            mark_cache_changed(database, business_id, "customers", current_transaction)

        if courier_snapshot and courier_snapshot.exists and new_status in {"delivered", "returned"}:
            courier = courier_snapshot.to_dict()
            delivered_count = courier.get("deliveredOrderCount", 0)
            returned_count = courier.get("returnedOrderCount", 0)

            if new_status == "delivered":
                delivered_count += 1
            else:
                returned_count += 1

            completed_count = delivered_count + returned_count
            current_transaction.update(
                courier_snapshot.reference,
                {
                    "deliveredOrderCount": delivered_count,
                    "returnedOrderCount": returned_count,
                    "successRate": delivered_count / completed_count,
                    "returnRate": returned_count / completed_count,
                    "updatedAt": timestamp,
                },
            )

    try:
        update_in_transaction(transaction)
    except ValueError as error:
        if "Failed to commit transaction" in str(error):
            raise ApiError(
                "order_update_busy",
                "This order or one of its stock items is being updated at the same time. Please try again.",
                409,
            ) from error
        raise
    cancellation_notification_id = (
        status_notification_reference.id
        if new_status == "cancelled" and str(uid).startswith("public-chat:")
        else None
    )
    _publish_order_status_change(database, business_reference, order_reference, new_status, note, cancellation_notification_id)
    return get_order(database, business_id, order_id)


def _publish_order_status_change(database, business_reference, order_reference, new_status, note, cancellation_notification_id=None):
    business_id = business_reference.id
    order_id = order_reference.id
    # The order update is already committed; chat delivery is a separate
    # best-effort event so a temporary chat problem cannot roll back stock.
    try:
        send_order_status_chat_message(
            database,
            business_id,
            order_id,
            order_reference.get().to_dict() or {},
            new_status,
            note,
        )
    except Exception:
        # Status and inventory changes must remain successful even if the
        # optional customer chat channel is temporarily unavailable.
        LOGGER.exception("Order status chat update could not be delivered.")

    try:
        from app.core.firebase import get_rtdb_reference
        from app.services.operations_service import dispatch_notification
        from app.services.email_service import send_customer_order_status_email
        import time

        biz_snap = business_reference.get()
        biz_data = biz_snap.to_dict() if biz_snap.exists else {}
        short_code = biz_data.get("shortCode", "")
        updated_order = get_order(database, business_id, order_id)

        # 1. Customer cancellation notification to seller
        if cancellation_notification_id:
            dispatch_notification(
                database,
                business_id,
                cancellation_notification_id,
                {
                    "id": cancellation_notification_id,
                    "type": "order-cancelled",
                    "title": f"Order {updated_order.get('orderNumber', '')} cancelled",
                    "message": (
                        f"Order {updated_order.get('orderNumber', '')} was cancelled by customer."
                        + (f" Reason: {note}" if note else "")
                    ),
                    "orderId": order_id,
                    "orderNumber": updated_order.get("orderNumber", ""),
                    "isRead": False,
                },
                send_email=True,
            )

        # 2. Push real-time status update to RTDB for customer storefront
        if short_code:
            status_payload = {
                "orderId": order_id,
                "orderNumber": updated_order.get("orderNumber", ""),
                "fulfilmentStatus": new_status,
                "note": note or "",
                "updatedAt": int(time.time() * 1000),
            }
            customer_uid = updated_order.get("customerUid")
            customer_id = updated_order.get("customerId")
            if customer_uid:
                ref_uid = get_rtdb_reference(f"customerOrderUpdates/{short_code}/{customer_uid}/{order_id}")
                if ref_uid:
                    ref_uid.set(status_payload)
            if customer_id:
                ref_cid = get_rtdb_reference(f"customerOrderUpdates/{short_code}/{customer_id}/{order_id}")
                if ref_cid:
                    ref_cid.set(status_payload)
            ref_order = get_rtdb_reference(f"customerOrderUpdates/{short_code}/{order_id}")
            if ref_order:
                ref_order.set(status_payload)

        # 3. Customer email via Brevo
        cust_email = (updated_order.get("customerSnapshot") or {}).get("email")
        if not cust_email and updated_order.get("customerId"):
            c_doc = business_reference.collection("customers").document(updated_order["customerId"]).get()
            if c_doc.exists:
                cust_email = c_doc.to_dict().get("email")
        if cust_email:
            send_customer_order_status_email(
                order=updated_order,
                business=biz_data,
                new_status=new_status,
                note=note,
                recipient_email=cust_email,
            )
    except Exception as status_sync_err:
        LOGGER.warning("Could not sync order status to RTDB or email: %s", status_sync_err)


def update_order(database, business_id, order_id, uid, payload, editable_statuses=None):
    """Update seller-editable order fields without changing reserved items."""
    order_reference = (
        database.collection("businesses").document(business_id)
        .collection("orders").document(order_id)
    )
    snapshot = order_reference.get()
    if not snapshot.exists:
        raise ApiError("order_not_found", "Order not found.", 404)

    changes = {"updatedAt": firestore.SERVER_TIMESTAMP, "updatedBy": uid}
    current_order = snapshot.to_dict()
    if editable_statuses is not None and current_order.get("fulfilmentStatus") not in editable_statuses:
        raise ApiError(
            "order_not_editable",
            "That order has already been confirmed and can no longer be changed by the customer.",
            409,
        )
    customer_snapshot = dict(current_order.get("customerSnapshot") or {})
    if "customerName" in payload:
        customer_snapshot["name"] = required_text(payload.get("customerName"), "Customer name", 160)
    if "phoneNumber" in payload:
        phone = required_text(payload.get("phoneNumber"), "Phone number", 40)
        customer_snapshot["normalizedPhone"] = phone
        customer_snapshot["phoneNumber"] = phone
    if "secondaryPhoneNumber" in payload:
        secondary_phone = optional_text(payload.get("secondaryPhoneNumber"), 40)
        customer_snapshot["secondaryPhoneNumber"] = secondary_phone
        customer_snapshot["normalizedSecondaryPhone"] = secondary_phone
    if "email" in payload:
        customer_snapshot["email"] = optional_text(payload.get("email"), 160)
    if any(
        field in payload
        for field in ("customerName", "phoneNumber", "secondaryPhoneNumber", "email")
    ):
        changes["customerSnapshot"] = customer_snapshot
    if "deliveryAddress" in payload:
        address = payload.get("deliveryAddress")
        if not isinstance(address, dict):
            raise ApiError("validation_error", "Delivery address must be an object.", 422)
        changes["deliveryAddress"] = address
    if "privateNote" in payload:
        changes["privateNote"] = optional_text(payload.get("privateNote"), 2000)
    if "assignedStaffUid" in payload:
        changes["assignedStaffUid"] = optional_text(payload.get("assignedStaffUid"), 120)
    if "paymentMethod" in payload:
        payment_method = optional_text(payload.get("paymentMethod"), 40)
        if payment_method not in ALLOWED_PAYMENT_METHODS:
            raise ApiError("validation_error", "Choose a valid payment method.", 422)
        changes["paymentMethod"] = payment_method

    if "waybillNumber" in payload:
        waybill_number = optional_text(payload.get("waybillNumber"), 120).upper()

        if waybill_number:
            duplicate_orders = (
                order_reference.parent
                .where(filter=FieldFilter("waybillNumber", "==", waybill_number))
                .limit(2)
                .stream()
            )
            if any(order.id != order_id for order in duplicate_orders):
                raise ApiError(
                    "duplicate_waybill_number",
                    "This waybill number is already assigned to another order.",
                    409,
                )

        changes["waybillNumber"] = waybill_number

    if "courierId" in payload:
        courier_id = optional_text(payload.get("courierId"), 120)
        if courier_id:
            courier_snapshot = (
                database.collection("businesses").document(business_id)
                .collection("couriers").document(courier_id).get()
            )
            if not courier_snapshot.exists:
                raise ApiError("courier_not_found", "Choose an active courier.", 422)
            changes["courierId"] = courier_id
            changes["courierSnapshot"] = {"id": courier_snapshot.id, **courier_snapshot.to_dict()}
        else:
            changes["courierId"] = ""
            changes["courierSnapshot"] = {}

    # Reject edits based on an outdated order instead of overwriting another edit or confirmation.
    batch = database.batch()
    batch.update(order_reference, changes, option=database.write_option(last_update_time=snapshot.update_time))
    mark_cache_changed(database, business_id, "orders", batch)

    if "waybillNumber" in changes and changes["waybillNumber"]:
        # The waybill must contain the edited values and commit atomically with the order.
        edited_order = {**current_order, **changes}
        waybill_reference = (
            database.collection("businesses").document(business_id)
            .collection("waybills").document(order_id)
        )
        waybill_changes = {
            "waybillNumber": changes["waybillNumber"],
            "orderId": order_id,
            "orderNumber": edited_order.get("orderNumber", ""),
            "courierId": edited_order.get("courierId", ""),
            "courierSnapshot": edited_order.get("courierSnapshot", {}),
            "customerSnapshot": edited_order.get("customerSnapshot", {}),
            "deliveryAddress": edited_order.get("deliveryAddress", {}),
            "totalWeightGrams": edited_order.get("totalWeightGrams", 0),
            "updatedBy": uid,
            "updatedAt": firestore.SERVER_TIMESTAMP,
        }
        # Replace complete snapshot maps while preserving unrelated top-level waybill metadata.
        batch.set(waybill_reference, waybill_changes, merge=list(waybill_changes))
    try:
        batch.commit()
    except FailedPrecondition:
        raise ApiError("order_changed", "Order changed. Please reload and try again.", 409) from None
    return get_order(database, business_id, order_id)


# Only an order the seller has not begun working on. Once it is confirmed,
# picked or dispatched, the packed contents no longer match the record, and a
# customer must not be able to change what is already on its way.
MERGEABLE_ORDER_STATUSES = {"needs-confirmation"}
ORDER_MERGE_TOTAL_BELOW_PAID = "order_merge_total_below_paid"


def order_accepts_more_items(order):
    return (order or {}).get("fulfilmentStatus") in MERGEABLE_ORDER_STATUSES


def add_items_to_order(database, business_id, order_id, uid, items):
    """Append items to an order the seller has not confirmed yet.

    A customer who orders again minutes later usually means one delivery, not
    two. `update_order` deliberately never touches reserved items, so this is
    the one path that adds them: it reserves the new stock exactly as
    `create_order` does, then reprices the order - subtotal, weight, delivery
    for the new weight, and total.

    The order keeps its number, its customer and its courier. Only the lines,
    the weight and the money change.
    """
    if not items:
        raise ApiError("validation_error", "No items to add.", 422)

    business_reference = database.collection("businesses").document(business_id)
    order_reference = business_reference.collection("orders").document(order_id)

    @firestore.transactional
    def apply(current_transaction):
        order_snapshot = order_reference.get(transaction=current_transaction)

        if not order_snapshot.exists:
            raise ApiError("order_not_found", "Order not found.", 404)

        order = order_snapshot.to_dict()

        # Re-checked inside the transaction: the seller may have confirmed the
        # order in the seconds between the customer being offered this and
        # choosing it.
        if not order_accepts_more_items(order):
            raise ApiError(
                "order_not_editable",
                "That order is already being prepared, so it can no longer be "
                "changed.",
                409,
            )

        courier_snapshot = business_reference.collection("couriers").document(
            order.get("courierId", ""),
        ).get(transaction=current_transaction)

        if not courier_snapshot.exists:
            raise ApiError("courier_not_found", "Courier not found.", 404)

        variant_snapshots = {}
        product_snapshots = {}

        for item in items:
            variant_reference = business_reference.collection(
                "productVariants",
            ).document(item["variantId"])
            variant_snapshot = variant_reference.get(transaction=current_transaction)

            if not variant_snapshot.exists:
                raise ApiError(
                    "variant_not_found",
                    "A selected item no longer exists.",
                    404,
                )

            variant = variant_snapshot.to_dict()

            if variant.get("stockAvailable", 0) < item["quantity"]:
                raise ApiError(
                    "insufficient_stock",
                    "Only {0} unit(s) are available for SKU {1}.".format(
                        variant.get("stockAvailable", 0),
                        variant.get("sku"),
                    ),
                    409,
                )

            variant_snapshots[item["variantId"]] = variant_snapshot
            product_id = variant.get("productId")

            if product_id not in product_snapshots:
                product_snapshot = business_reference.collection("products").document(
                    product_id,
                ).get(transaction=current_transaction)

                if not product_snapshot.exists:
                    raise ApiError(
                        "inactive_product",
                        "A selected product is unavailable.",
                        409,
                    )

                product_snapshots[product_id] = product_snapshot

        timestamp = firestore.SERVER_TIMESTAMP
        existing_items = [dict(line) for line in (order.get("items") or [])]
        quantities_by_product = defaultdict(int)
        warranty_started_at = datetime.now(timezone.utc)

        for item in items:
            variant_snapshot = variant_snapshots[item["variantId"]]
            variant = variant_snapshot.to_dict()
            product = product_snapshots[variant["productId"]].to_dict()
            quantity = item["quantity"]
            unit_price_minor = variant.get("sellingPriceMinor", 0)
            media = product.get("media", [])
            existing_line = next(
                (
                    line
                    for line in existing_items
                    if line.get("variantId") == variant_snapshot.id
                ),
                None,
            )

            # Ordering the same item twice is one line of three, not two lines
            # the picker has to notice are the same product.
            if existing_line:
                existing_line["quantity"] += quantity
                existing_line["lineTotalMinor"] = (
                    existing_line["unitPriceMinor"] * existing_line["quantity"]
                )
            else:
                existing_items.append(
                    {
                        "productId": variant["productId"],
                        "variantId": variant_snapshot.id,
                        "name": product.get("name", "Product"),
                        "size": variant.get("size", ""),
                        "sku": variant.get("sku", ""),
                        "barcode": variant.get("barcode", ""),
                        "quantity": quantity,
                        "unitPriceMinor": unit_price_minor,
                        "unitCostMinor": variant.get("costPriceMinor", 0),
                        "unitWeightGrams": variant.get("weightGrams", 0),
                        "lineTotalMinor": unit_price_minor * quantity,
                        "mediaUrl": media[0].get("url", "") if media else "",
                        **warranty_snapshot(product, warranty_started_at),
                    },
                )


        subtotal_minor = sum(line["lineTotalMinor"] for line in existing_items)
        total_weight_grams = sum(
            line.get("unitWeightGrams", 0) * line["quantity"]
            for line in existing_items
        )
        # Delivery is charged on the whole parcel. Keeping the old fee would
        # undercharge the seller on the extra weight.
        delivery_fee_minor = calculate_delivery_fee(
            courier_snapshot.to_dict(),
            total_weight_grams,
            order.get("district", ""),
        )
        discount_minor = order.get("discountTotalMinor", 0)
        total_minor = (
            subtotal_minor
            - discount_minor
            + delivery_fee_minor
            + order.get("taxTotalMinor", 0)
        )
        paid_amount_minor = order.get("paidAmountMinor", 0)
        if paid_amount_minor > total_minor:
            # As for ordinary payment recording, there must not be a negative
            # amount to collect. Keep the earlier order and recorded money as-is.
            raise ApiError(
                ORDER_MERGE_TOTAL_BELOW_PAID,
                "The updated order total would be below the amount already received.",
                409,
            )

        for item in items:
            variant_snapshot = variant_snapshots[item["variantId"]]
            variant = variant_snapshot.to_dict()
            product = product_snapshots[variant["productId"]].to_dict()
            quantity = item["quantity"]
            quantities_by_product[variant["productId"]] += quantity
            available_before = variant.get("stockAvailable", 0)
            available_after = available_before - quantity
            current_transaction.update(
                variant_snapshot.reference,
                {
                    "stockReserved": variant.get("stockReserved", 0) + quantity,
                    "stockAvailable": available_after,
                    "stockStatus": stock_status(
                        available_after,
                        product.get("lowStockThreshold", 0),
                    ),
                    "updatedAt": timestamp,
                },
            )
            current_transaction.set(
                business_reference.collection("inventoryTransactions").document(),
                {
                    "productId": variant["productId"],
                    "variantId": variant_snapshot.id,
                    "type": "reserve",
                    "quantity": quantity,
                    "stockBefore": available_before,
                    "stockAfter": available_after,
                    "orderId": order_reference.id,
                    "reference": order.get("orderNumber", ""),
                    "reason": "Items added to existing order",
                    "performedBy": uid,
                    "createdAt": timestamp,
                },
            )

        for product_id, reserved_quantity in quantities_by_product.items():
            product_snapshot = product_snapshots[product_id]
            product = product_snapshot.to_dict()
            added_by_variant = defaultdict(int)

            for item in items:
                variant = variant_snapshots[item["variantId"]].to_dict()

                if variant.get("productId") == product_id:
                    added_by_variant[item["variantId"]] += item["quantity"]

            summaries = []

            for summary in product.get("variantSummaries", []):
                quantity = added_by_variant.get(summary.get("id"), 0)

                if quantity:
                    available = summary.get("stockAvailable", 0) - quantity
                    summaries.append(
                        {
                            **summary,
                            "stockReserved": summary.get("stockReserved", 0) + quantity,
                            "stockAvailable": available,
                            "stockStatus": stock_status(
                                available,
                                product.get("lowStockThreshold", 0),
                            ),
                        },
                    )
                else:
                    summaries.append(summary)

            available_product_stock = (
                product.get("availableStock", 0) - reserved_quantity
            )
            current_transaction.update(
                product_snapshot.reference,
                {
                    "reservedStock": product.get("reservedStock", 0) + reserved_quantity,
                    "availableStock": available_product_stock,
                    "stockStatus": stock_status(
                        available_product_stock,
                        product.get("lowStockThreshold", 0),
                    ),
                    "variantSummaries": summaries,
                    "updatedAt": timestamp,
                },
            )

        mark_cache_changed(database, business_id, "products", current_transaction)
        added_quantity = sum(item["quantity"] for item in items)
        current_transaction.update(
            order_reference,
            {
                "items": existing_items,
                "itemCount": sum(line["quantity"] for line in existing_items),
                "subtotalMinor": subtotal_minor,
                "deliveryFeeMinor": delivery_fee_minor,
                "totalAmountMinor": total_minor,
                "balanceAmountMinor": total_minor - paid_amount_minor,
                # A deposit that covered the old total may not cover the new
                # one, so the status is recomputed rather than carried over.
                "paymentStatus": (
                    "paid" if paid_amount_minor >= total_minor
                    else "partially-paid" if paid_amount_minor > 0
                    else "unpaid"
                ),
                "totalWeightGrams": total_weight_grams,
                "updatedAt": timestamp,
                "updatedBy": uid,
            },
        )
        current_transaction.set(
            order_reference.collection("events").document(),
            {
                "status": order.get("fulfilmentStatus", "needs-confirmation"),
                "message": (
                    "Customer added {0} item(s) to this order before "
                    "confirmation.".format(added_quantity)
                ),
                "performedBy": uid,
                "createdAt": timestamp,
            },
        )

        mark_cache_changed(database, business_id, "orders", current_transaction)

    apply(database.transaction())
    return get_order(database, business_id, order_id)


def _notify_payment_recorded(database, business_id, order_id, order, paid_minor, balance_minor):
    # Payment is committed; a failed chat must not invite another payment submission.
    try:
        send_payment_recorded_chat_message(
            database, business_id, order_id, order, paid_minor, balance_minor,
        )
    except Exception:
        # shortcut: Failed chat delivery is logged once; add a durable outbox if retries are required.
        LOGGER.warning("Payment saved, but its customer chat notification could not be delivered.")


def can_report_chat_transfer(order):
    return (
        order.get("paymentMethod") in {"paid", "deposit"}
        and order.get("fulfilmentStatus") in {"needs-confirmation", "confirmed", "packed", "shipped", "delivered"}
        and order.get("paidAmountMinor", 0) < order.get("totalAmountMinor", 0)
    )


def record_order_payment(
    database, business_id, order_id, uid, payload, *, receipt_asset=None, chat_report_reference=None,
):
    """Record money the seller has actually received against an order.

    The order-page amount is the cumulative total. A chat report records one
    additional transfer and is consumed in the same transaction.
    Anything still outstanding becomes the cash-on-delivery amount, so a half
    transfer and a full transfer are the same operation with different numbers
    rather than two code paths that can disagree.
    """
    # The transfer never came, or the customer changed their mind at the door.
    # Rather than leaving the order stuck as unconfirmable, the seller moves the
    # whole amount to cash on delivery and carries on.
    if payload.get("convertToCashOnDelivery") is True:
        return convert_order_to_cash_on_delivery(
            database,
            business_id,
            order_id,
            uid,
        )

    try:
        amount = payload.get("paidAmountMinor")
        received_minor = non_negative_integer(0 if amount is None else amount, "Paid amount")
    except ValueError as error:
        raise ApiError(
            "validation_error",
            str(error),
            422,
        ) from error

    if received_minor <= 0:
        raise ApiError(
            "validation_error",
            "Enter the amount you received.",
            422,
        )

    receipt_url = optional_text(payload.get("receiptUrl"), 2000)
    note = optional_text(payload.get("note"), 500)
    business_reference = database.collection("businesses").document(business_id)
    order_reference = business_reference.collection("orders").document(order_id)
    event_reference = order_reference.collection("events").document()
    confirmation_note = "Confirmed after the seller recorded the bank transfer."

    # Re-read payment state on conflicts and commit the amount, receipts and audit event together.
    @google_firestore.transactional
    def record_in_transaction(current_transaction):
        snapshot = order_reference.get(transaction=current_transaction)

        if not snapshot.exists:
            raise ApiError("order_not_found", "Order not found.", 404)

        order = snapshot.to_dict()
        total_minor = order.get("totalAmountMinor", 0)
        paid_amount_minor = received_minor
        verified_receipt = receipt_asset

        if chat_report_reference is not None:
            # Resolve one server-owned receipt once, even if two staff members act at the same time.
            report = chat_report_reference.get(transaction=current_transaction).to_dict() or {}
            if report.get("orderId") != order_id:
                raise ApiError("payment_report_not_found", "Payment report not found.", 404)
            if report.get("verifiedAmountMinor") is not None:
                return None
            if not can_report_chat_transfer(order):
                raise ApiError("payment_report_closed", "This order no longer accepts a bank transfer.", 409)
            paid_amount_minor += order.get("paidAmountMinor", 0)
            verified_receipt = {
                **report["receipt"],
                "chatSessionId": chat_report_reference.parent.parent.id,
            }

        # Overpayment is a data-entry slip, and silently accepting it would show a
        # negative balance to collect on the courier's sheet.
        if paid_amount_minor > total_minor:
            raise ApiError(
                "invalid_payment",
                "The amount received cannot be more than the order total.",
                422,
            )

        balance_minor = total_minor - paid_amount_minor
        payment_status = "paid" if balance_minor == 0 else "partially-paid"
        receipts = list(order.get("paymentReceipts") or [])

        if verified_receipt or receipt_url:
            receipts.append(
                {
                    **({"privateAsset": verified_receipt} if verified_receipt else {"url": receipt_url}),
                    "amountMinor": received_minor,
                    "recordedBy": uid,
                    "recordedAt": datetime.now(timezone.utc),
                },
            )

        changes = {
            "paidAmountMinor": paid_amount_minor,
            "balanceAmountMinor": balance_minor,
            "paymentStatus": payment_status,
            # A verified partial transfer leaves the balance for collection on delivery.
            "paymentPending": False,
            "paymentReceipts": receipts,
            "paymentVerifiedBy": uid,
            "paymentVerifiedAt": firestore.SERVER_TIMESTAMP,
            "updatedAt": firestore.SERVER_TIMESTAMP,
        }
        # Confirm a pending bank-transfer order in the same transaction as its payment.
        confirmed = (
            order.get("fulfilmentStatus") == "needs-confirmation"
            and order.get("paymentStatus") == "pending-payment"
        )
        if confirmed:
            changes.update(_order_status_changes("needs-confirmation", "confirmed", uid, confirmation_note))
        current_transaction.update(order_reference, changes)
        if chat_report_reference is not None:
            current_transaction.update(chat_report_reference, {
                "verifiedAmountMinor": received_minor,
                "verifiedBy": uid,
                "verifiedAt": firestore.SERVER_TIMESTAMP,
            })
        current_transaction.set(
            event_reference,
            {
                "status": changes.get("fulfilmentStatus", order.get("fulfilmentStatus", "needs-confirmation")),
                "message": (
                    f"Payment of {received_minor / 100:,.2f} recorded."
                    + (
                        f" Balance {balance_minor / 100:,.2f} to collect on delivery."
                        if balance_minor
                        else " Order fully paid."
                    )
                    + (f" {note}" if note else "")
                ),
                "performedBy": uid,
                "createdAt": firestore.SERVER_TIMESTAMP,
            },
        )
        mark_cache_changed(database, business_id, "orders", current_transaction)
        return order, balance_minor, confirmed

    recorded = record_in_transaction(database.transaction())
    if recorded is not None:
        order, balance_minor, confirmed = recorded
        _notify_payment_recorded(database, business_id, order_id, order, received_minor, balance_minor)
        if confirmed:
            _publish_order_status_change(database, business_reference, order_reference, "confirmed", confirmation_note)
    return get_order(database, business_id, order_id)


def convert_order_to_cash_on_delivery(database, business_id, order_id, uid):
    """Drop a promised transfer and collect the whole amount on delivery.

    A pending transfer blocks confirmation, which is right while the money is
    still expected and wrong once it is not. This is the way out that does not
    involve cancelling an order the customer still wants.
    """
    order_reference = (
        database.collection("businesses").document(business_id)
        .collection("orders").document(order_id)
    )
    event_reference = order_reference.collection("events").document()

    # A concurrent payment must prevent conversion rather than be reset to zero.
    @google_firestore.transactional
    def convert_in_transaction(current_transaction):
        snapshot = order_reference.get(transaction=current_transaction)

        if not snapshot.exists:
            raise ApiError("order_not_found", "Order not found.", 404)

        order = snapshot.to_dict()
        total_minor = order.get("totalAmountMinor", 0)
        already_paid = order.get("paidAmountMinor", 0)

        # Money already banked cannot be turned into cash the courier collects.
        if already_paid:
            raise ApiError(
                "payment_already_recorded",
                "Part of this order is already paid, so it cannot be moved to cash "
                "on delivery. Record the rest of the payment instead.",
                409,
            )

        current_transaction.update(
            order_reference,
            {
                "paymentMethod": "cod",
                "paymentPending": False,
                "paymentStatus": "unpaid",
                "paidAmountMinor": 0,
                "depositAmountMinor": 0,
                "balanceAmountMinor": total_minor,
                "updatedAt": firestore.SERVER_TIMESTAMP,
                "updatedBy": uid,
            },
        )
        current_transaction.set(
            event_reference,
            {
                "status": order.get("fulfilmentStatus", "needs-confirmation"),
                "message": (
                    "Changed to cash on delivery. The courier collects "
                    f"{total_minor / 100:,.2f} in full."
                ),
                "performedBy": uid,
                "createdAt": firestore.SERVER_TIMESTAMP,
            },
        )
        mark_cache_changed(database, business_id, "orders", current_transaction)
        return order, total_minor

    order, total_minor = convert_in_transaction(database.transaction())
    _notify_payment_recorded(database, business_id, order_id, order, 0, total_minor)
    return get_order(database, business_id, order_id)


def attach_order_payment_receipt(
    database,
    business_id,
    order_id,
    uid,
    receipt_url,
    paid_amount_minor,
    *,
    receipt_asset=None,
):
    """Store a receipt against an order whose payment is already recorded.

    Used when the seller enters the payment while creating the order: the
    amount is set by `create_order`, so this only files the proof of it. The
    same list the Record payment popup writes to, so both routes leave the
    seller looking in one place.
    """
    order_reference = (
        database.collection("businesses").document(business_id)
        .collection("orders").document(order_id)
    )
    # Retry receipt-list changes so attaching proof never drops another seller's receipt.
    @google_firestore.transactional
    def attach_in_transaction(current_transaction):
        snapshot = order_reference.get(transaction=current_transaction)

        if not snapshot.exists:
            raise ApiError("order_not_found", "Order not found.", 404)

        receipts = list((snapshot.to_dict() or {}).get("paymentReceipts") or [])
        receipts.append(
            {
                **({"privateAsset": receipt_asset} if receipt_asset else {"url": receipt_url}),
                "amountMinor": paid_amount_minor,
                "recordedBy": uid,
                "recordedAt": datetime.now(timezone.utc),
            },
        )
        current_transaction.update(
            order_reference,
            {
                "paymentReceipts": receipts,
                "updatedAt": firestore.SERVER_TIMESTAMP,
            },
        )

        mark_cache_changed(database, business_id, "orders", current_transaction)

    attach_in_transaction(database.transaction())
    return get_order(database, business_id, order_id)
