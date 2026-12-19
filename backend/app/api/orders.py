from flask import Blueprint, current_app, g, jsonify, request

from app.core.auth import require_firebase_user
from app.core.authorization import require_business_member
from app.core.errors import ApiError, api_error_payload
from app.core.firebase import get_firestore_client
from app.core.requests import get_json_object
from app.services.media_service import payment_receipt_download_url, upload_review_data_url
from app.services.order_service import (
    create_order,
    get_order,
    list_orders_page,
    attach_order_payment_receipt,
    record_order_payment,
    update_order_status,
    update_order,
)
from app.services.cache_revision_service import get_cache_revision
from app.services.analytics_service import bump_analytics_version
from app.services.staff_order_payment_review import ORDER_MANAGEMENT_ROLES, invalid_staff_payment_review


orders_blueprint = Blueprint("orders", __name__, url_prefix="/api/v1")


def _receipt_cloudinary_config():
    # Keep receipt upload and download credentials on the server.
    return {
        "cloud_name": current_app.config.get("CLOUDINARY_CLOUD_NAME"),
        "api_key": current_app.config.get("CLOUDINARY_API_KEY"),
        "api_secret": current_app.config.get("CLOUDINARY_API_SECRET"),
    }


@orders_blueprint.get("/businesses/<business_id>/orders")
@require_firebase_user
@require_business_member(permission="orders:read")
def get_orders(business_id):
    # Bound each response while retaining the same tenant and read-permission checks on every page.
    result = list_orders_page(
        get_firestore_client(),
        business_id,
        after=request.args.get("after"),
        status=request.args.get("status"),
        search=request.args.get("search"),
        date_from=request.args.get("dateFrom"),
        date_to=request.args.get("dateTo"),
        courier_id=request.args.get("courierId"),
    )
    return jsonify(result)


# Recheck current order-read permission before allowing browser-cached order reuse.
@orders_blueprint.get("/businesses/<business_id>/orders/cache/version")
@require_firebase_user
@require_business_member(permission="orders:read")
def orders_version(business_id):
    return jsonify({"revision": get_cache_revision(get_firestore_client(), business_id, "orders")})


def _private_staff_order_outcome(body, status):
    response = jsonify(body)
    response.headers["Cache-Control"] = "no-store"
    return response, status


def _unknown_staff_order_outcome():
    return _private_staff_order_outcome({"error": {
        "code": "staff_order_unconfirmed",
        "message": "Couldn’t confirm whether the order was saved. Check Orders before creating it again.",
    }}, 502)


@orders_blueprint.post("/businesses/<business_id>/orders")
@require_firebase_user
@require_business_member(*ORDER_MANAGEMENT_ROLES, permission="orders:manage")
def add_order(business_id):
    return _add_order(business_id)


@orders_blueprint.post("/businesses/<business_id>/orders/reviewed-payment")
@require_firebase_user
@require_business_member(*ORDER_MANAGEMENT_ROLES, permission="orders:manage")
def add_reviewed_payment_order(business_id):
    # A separate endpoint cannot fall through to an old deployment's
    # unguarded create route if the frontend is upgraded first.
    return _add_order(business_id, require_payment_review=True)


def _add_order(business_id, *, require_payment_review=False):
    payload = dict(get_json_object())
    receipt = payload.pop("receiptImage", "")
    staff_outcome = payload.pop("staffOrderOutcome", None) == "receipt-v1" or require_payment_review
    payment_review = payload.pop("staffPaymentReview", None) if require_payment_review else None
    committed = False

    def mark_committed():
        nonlocal committed
        committed = True

    try:
        if require_payment_review and not isinstance(payment_review, dict):
            raise invalid_staff_payment_review()
        order = create_order(
            get_firestore_client(),
            business_id,
            g.current_user["uid"],
            payload,
            **({"on_committed": mark_committed} if staff_outcome else {}),
            **({"staff_payment_review": payment_review} if require_payment_review else {}),
        )
    except Exception as error:
        if not staff_outcome:
            raise
        # Domain rejections before commit are safe to correct. The service's
        # post-commit read is not: the route doesn't know the saved order ID.
        if not committed and isinstance(error, ApiError) and (
            error.status_code in {400, 404, 409, 422}
            or (require_payment_review and error.status_code == 403 and error.code == "permission_denied")
        ):
            body = api_error_payload(error)
            body["error"]["details"] = {
                **(error.details if isinstance(error.details, dict) else {}),
                "staffOrderRejected": True,
            }
            return _private_staff_order_outcome(body, error.status_code)
        current_app.logger.warning("Seller order outcome is unconfirmed (%s).", type(error).__name__)
        return _unknown_staff_order_outcome()

    if staff_outcome and not (isinstance(order, dict) and isinstance(order.get("id"), str) and order["id"]):
        return _unknown_staff_order_outcome()

    bump_analytics_version(get_firestore_client(), business_id)
    receipt_status = "not-requested"
    paid_amount_minor = order.get("paidAmountMinor")
    if receipt and type(paid_amount_minor) is int and paid_amount_minor > 0:
        try:
            asset = upload_review_data_url(
                receipt,
                business_id,
                order["id"],
                _receipt_cloudinary_config(),
                folder="payment-receipts", authenticated=True,
            )
        except Exception as error:
            if not staff_outcome:
                raise
            # This specific slip never reached the attachment call. The
            # provider may still have accepted bytes before a timeout.
            current_app.logger.warning("Saved order slip was not attached (%s).", type(error).__name__)
            receipt_status = "not-attached"
        else:
            try:
                attached_order = attach_order_payment_receipt(
                    get_firestore_client(),
                    business_id,
                    order["id"],
                    g.current_user["uid"],
                    "",
                    paid_amount_minor,
                    receipt_asset=asset,
                )
            except Exception as error:
                if not staff_outcome:
                    raise
                # Attachment may have committed before its post-read failed.
                current_app.logger.warning("Saved order slip outcome is unconfirmed (%s).", type(error).__name__)
                receipt_status = "unconfirmed"
            else:
                if staff_outcome and not (isinstance(attached_order, dict) and attached_order.get("id") == order["id"]):
                    receipt_status = "unconfirmed"
                else:
                    order = attached_order
                    receipt_status = "attached"

    if staff_outcome:
        return _private_staff_order_outcome({"order": order, "receiptAttachment": {"status": receipt_status}}, 201)
    return jsonify({"order": order}), 201

@orders_blueprint.get("/businesses/<business_id>/orders/<order_id>")
@require_firebase_user
@require_business_member(permission="orders:read")
def get_order_by_id(business_id, order_id):
    order = get_order(get_firestore_client(), business_id, order_id)
    return jsonify({"order": order})


@orders_blueprint.get("/businesses/<business_id>/orders/<order_id>/payment-receipts/links")
@require_firebase_user
@require_business_member(permission="orders:read")
def get_payment_receipt_links(business_id, order_id):
    # Sign only receipts attached to this order after the current membership check.
    order = get_order(get_firestore_client(), business_id, order_id)
    config = _receipt_cloudinary_config()
    links = {
        asset["id"]: payment_receipt_download_url(business_id, order_id, asset, config)
        for receipt in order.get("paymentReceipts") or []
        if (asset := receipt.get("privateAsset"))
    }
    response = jsonify({"links": links})
    response.headers["Cache-Control"] = "no-store"
    return response


@orders_blueprint.patch(
    "/businesses/<business_id>/orders/<order_id>/payment",
)
@require_firebase_user
@require_business_member("owner", "admin", "order_manager", permission="orders:manage")
def record_payment(business_id, order_id):
    """Record money received against an order, with the receipt."""
    payload = dict(get_json_object())
    receipt = payload.pop("receiptImage", "")

    # Reuse image validation while requesting authenticated delivery for the receipt.
    asset = upload_review_data_url(
        receipt, business_id, order_id, _receipt_cloudinary_config(),
        folder="payment-receipts", authenticated=True,
    ) if receipt else None

    order = record_order_payment(
        get_firestore_client(),
        business_id,
        order_id,
        g.current_user["uid"],
        payload,
        receipt_asset=asset,
    )
    bump_analytics_version(get_firestore_client(), business_id)
    return jsonify({"order": order})


@orders_blueprint.patch(
    "/businesses/<business_id>/orders/<order_id>/status",
)
@require_firebase_user
@require_business_member("owner", "admin", "order_manager", permission="orders:manage")
def change_order_status(business_id, order_id):
    order = update_order_status(
        get_firestore_client(),
        business_id,
        order_id,
        g.current_user["uid"],
        get_json_object(),
    )
    bump_analytics_version(get_firestore_client(), business_id)
    return jsonify({"order": order})


@orders_blueprint.patch("/businesses/<business_id>/orders/<order_id>")
@require_firebase_user
@require_business_member("owner", "admin", "order_manager", permission="orders:manage")
def edit_order(business_id, order_id):
    order = update_order(
        get_firestore_client(), business_id, order_id,
        g.current_user["uid"], get_json_object(),
    )
    bump_analytics_version(get_firestore_client(), business_id)
    return jsonify({"order": order})


@orders_blueprint.delete("/businesses/<business_id>/orders/<order_id>")
@require_firebase_user
@require_business_member("owner", "admin", "order_manager", permission="orders:manage")
def remove_order(business_id, order_id):
    order = update_order_status(
        get_firestore_client(),
        business_id,
        order_id,
        g.current_user["uid"],
        {"status": "cancelled", "note": "Removed by seller"},
    )
    bump_analytics_version(get_firestore_client(), business_id)
    return jsonify({"order": order})
