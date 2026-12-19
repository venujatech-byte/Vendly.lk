"""Compare what staff reviewed with the authoritative order transaction."""
from app.core.authorization import membership_has_permission
from app.core.errors import ApiError
from app.services.courier_service import normalize_district

ORDER_MANAGEMENT_ROLES = ("owner", "admin", "order_manager")
AMOUNT_KEYS = ("subtotalMinor", "deliveryFeeMinor", "courierId")
_MAX_REVIEW_INTEGER = 2**53 - 1  # The dashboard uses exact JavaScript integers.
_TOTAL_KEYS = ("subtotalMinor", "deliveryFeeMinor", "discountMinor", "taxMinor", "totalMinor")
_LINE_KEYS = {"productId", "variantId", "quantity", "unitPriceMinor", "unitWeightGrams"}
_REVIEW_KEYS = {*_TOTAL_KEYS, "currency", "district", "courierId", "lines", "receivedMinor"}


def _whole(value, minimum=0):
    return type(value) is int and minimum <= value <= _MAX_REVIEW_INTEGER


def _label(value, max_length=120):
    return isinstance(value, str) and 0 < len(value) <= max_length and value == value.strip()


def _id(value):
    return _label(value) and "/" not in value and value not in {".", ".."}


def _valid_terms(terms):
    lines = terms.get("lines")
    if (
        terms.get("currency") != "LKR"
        or not _label(terms.get("district"), 100)
        or not _id(terms.get("courierId"))
        or not all(_whole(terms.get(key)) for key in _TOTAL_KEYS)
        or not isinstance(lines, list) or not 1 <= len(lines) <= 50
        or not all(
            isinstance(line, dict) and line.keys() == _LINE_KEYS
            and _id(line["productId"]) and _id(line["variantId"])
            and _whole(line["quantity"], 1) and _whole(line["unitPriceMinor"])
            and _whole(line["unitWeightGrams"])
            for line in lines
        )
    ):
        return False
    return (
        len({line["variantId"] for line in lines}) == len(lines)
        and 0 < sum(line["quantity"] * line["unitWeightGrams"] for line in lines) <= _MAX_REVIEW_INTEGER
        and sum(line["quantity"] * line["unitPriceMinor"] for line in lines) == terms["subtotalMinor"]
        and terms["discountMinor"] <= terms["subtotalMinor"]
        and terms["totalMinor"] == terms["subtotalMinor"] - terms["discountMinor"]
        + terms["deliveryFeeMinor"] + terms["taxMinor"]
    )


def validate_staff_payment_review(review, request_data, raw_payload):
    """Exact integer cents declared by staff; never a source for item or fee prices."""
    if not isinstance(review, dict) or review.keys() != _REVIEW_KEYS or not _valid_terms(review):
        raise invalid_staff_payment_review()
    received = review["receivedMinor"]
    method = request_data["paymentMethod"]
    if (
        not _whole(received, 1)
        or method not in {"paid", "deposit"}
        or raw_payload.get("paymentPending") is not False
        # Each reviewed amount has one exact source, not a duplicate decimal.
        or "depositAmount" in raw_payload or "discountAmount" in raw_payload
        or (method == "paid" and received != review["totalMinor"])
        or (method == "deposit" and received >= review["totalMinor"])
        or review["courierId"] != request_data["courierId"]
        # This staff review is for an explicit destination, never an older
        # customer default fetched before the canonical transaction.
        or not isinstance(request_data["deliveryAddress"], dict)
        or not request_data["deliveryAddress"]
        or not _id(request_data["customerId"])
        or request_data["items"] != [
            {"variantId": line["variantId"], "quantity": line["quantity"]} for line in review["lines"]
        ]
    ):
        raise invalid_staff_payment_review()
    return {key: value for key, value in review.items() if key != "receivedMinor"}, received


def invalid_staff_payment_review():
    return ApiError("invalid_staff_payment_review", "Check the order total and the amount received, then review again.", 422)


def staff_payment_review_unavailable():
    return ApiError("staff_payment_review_unavailable", "The current order cannot be reviewed for payment.", 422)


def require_staff_variant_amounts(variant):
    if not _whole(variant.get("sellingPriceMinor")) or not _whole(variant.get("weightGrams")):
        raise staff_payment_review_unavailable()


def require_staff_courier_price(courier, district, weight):
    district_rates = courier.get("districtFirstKgPricesMinor", {})
    if (
        weight <= 0 or not isinstance(district_rates, dict)
        or not _whole(district_rates.get(normalize_district(district), courier.get("firstKgPriceMinor")))
        or (weight > 1000 and not _whole(courier.get("extraKgPriceMinor")))
    ):
        raise staff_payment_review_unavailable()


def require_current_staff_order_member(snapshot):
    member = (snapshot.to_dict() or {}) if snapshot.exists else {}
    if (
        member.get("status") != "active"
        or member.get("role") not in ORDER_MANAGEMENT_ROLES
        or not membership_has_permission(member, "orders:manage")
    ):
        raise ApiError("permission_denied", "You do not have permission to complete this action.", 403)


def compare_staff_payment_review(expected, current_amounts, items, request_data, business, delivery_address,
                                 *, tax_minor, total_minor, amounts_changed):
    current = {
        **current_amounts,
        "currency": business.get("currency"),
        "district": delivery_address["district"],
        "discountMinor": request_data["discountMinor"],
        "taxMinor": tax_minor,
        "totalMinor": total_minor,
        "lines": [{key: item[key] for key in _LINE_KEYS} for item in items],
    }
    if not _valid_terms(current):
        raise staff_payment_review_unavailable()
    if amounts_changed or current != expected:
        # No buyer details, raw receipt, order or payment returned by an unsuccessful review.
        raise ApiError(
            "staff_payment_review_changed",
            "The order was not saved. Review the updated amounts before creating it.",
            409,
            details={"currentReview": current},
        )
