from flask import Blueprint, g, jsonify, request

from app.core.auth import require_firebase_user
from app.core.authorization import membership_has_permission, require_business_member
from app.core.errors import ApiError
from app.core.firebase import get_firestore_client
from app.core.requests import get_json_object
from app.services.chat_payment_service import get_chat_payment_report, verify_chat_payment_report
from app.services.message_service import (
    chat_analytics,
    get_chat_attachment_url,
    get_chat_messages,
    get_chat_payment_report_reference,
    delete_chat_session,
    list_chat_sessions,
    mark_chat_read,
    set_chat_ai_paused,
    send_seller_message,
)

messages_blueprint = Blueprint("messages", __name__, url_prefix="/api/v1")
PAYMENT_RECORDING_ROLES = ("owner", "admin", "order_manager")


@messages_blueprint.delete("/businesses/<business_id>/chat-sessions/<session_id>")
@require_firebase_user
@require_business_member(permission="customers:manage")
def delete_business_chat_session(business_id, session_id):
    return jsonify(delete_chat_session(get_firestore_client(), business_id, session_id))


@messages_blueprint.get("/businesses/<business_id>/chat-analytics")
@require_firebase_user
@require_business_member(permission="customers:read")
def get_business_chat_analytics(business_id):
    return jsonify(chat_analytics(get_firestore_client(), business_id))


@messages_blueprint.get("/businesses/<business_id>/chat-sessions")
@require_firebase_user
@require_business_member(permission="customers:read")
def get_business_chat_sessions(business_id):
    result = list_chat_sessions(
        get_firestore_client(), business_id,
        limit=min(max(request.args.get("limit", 10, type=int), 1), 50),
        before=request.args.get("before"),
    )
    result["canVerifyPaymentReports"] = (
        g.membership.get("role") in PAYMENT_RECORDING_ROLES
        and membership_has_permission(g.membership, "orders:manage")
    )
    return jsonify(result)


@messages_blueprint.get("/businesses/<business_id>/chat-sessions/<session_id>/messages")
@require_firebase_user
@require_business_member(permission="customers:read")
def get_business_chat_messages(business_id, session_id):
    return jsonify(get_chat_messages(
        get_firestore_client(), business_id, session_id,
        limit=min(max(request.args.get("limit", 20, type=int), 1), 50),
        before=request.args.get("before"),
    ))


@messages_blueprint.get("/businesses/<business_id>/chat-sessions/<session_id>/attachments/<asset_id>/<image_format>")
@require_firebase_user
@require_business_member(permission="customers:read")
def get_business_chat_attachment(business_id, session_id, asset_id, image_format):
    url = get_chat_attachment_url(get_firestore_client(), business_id, session_id, asset_id, image_format)
    return jsonify({"url": url}), 200, {"Cache-Control": "no-store"}


@messages_blueprint.route(
    "/businesses/<business_id>/chat-sessions/<session_id>/payment-reports/<report_id>", methods=["GET", "POST"],
)
@require_firebase_user
@require_business_member(*PAYMENT_RECORDING_ROLES, permission="orders:manage")
def business_chat_payment_report(business_id, session_id, report_id):
    # Require the same order permission as the Orders page and access to the inbox.
    if not membership_has_permission(g.membership, "customers:read"):
        raise ApiError("permission_denied", "You do not have permission to read this conversation.", 403)
    database = get_firestore_client()
    reference = get_chat_payment_report_reference(database, business_id, session_id, report_id)
    if request.method == "POST":
        verify_chat_payment_report(database, business_id, reference, g.current_user["uid"], get_json_object())
    return jsonify({"report": get_chat_payment_report(reference)}), 200, {"Cache-Control": "no-store"}


@messages_blueprint.post("/businesses/<business_id>/chat-sessions/<session_id>/messages")
@require_firebase_user
@require_business_member(permission="customers:manage")
def add_business_chat_message(business_id, session_id):
    message = send_seller_message(
        get_firestore_client(),
        business_id,
        session_id,
        g.current_user["uid"],
        get_json_object(),
    )
    return jsonify({"message": message}), 201


@messages_blueprint.patch("/businesses/<business_id>/chat-sessions/<session_id>/read")
@require_firebase_user
@require_business_member(permission="customers:read")
def read_business_chat(business_id, session_id):
    return jsonify(mark_chat_read(get_firestore_client(), business_id, session_id))


@messages_blueprint.patch(
    "/businesses/<business_id>/chat-sessions/<session_id>/ai",
)
@require_firebase_user
@require_business_member(permission="customers:manage")
def update_business_chat_ai(business_id, session_id):
    payload = get_json_object()
    if not isinstance(payload.get("paused"), bool):
        return jsonify(
            {
                "error": {
                    "code": "validation_error",
                    "message": "Paused must be true or false.",
                }
            }
        ), 422
    return jsonify(
        set_chat_ai_paused(
            get_firestore_client(),
            business_id,
            session_id,
            payload["paused"],
        )
    )
