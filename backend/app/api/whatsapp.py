import hashlib
import hmac

from flask import Blueprint, g, jsonify, request

from app.core.errors import ApiError
from app.core.auth import require_firebase_user
from app.core.authorization import require_business_member
from app.core.firebase import get_firestore_client
from app.core.rate_limit import business_user_key, limiter
from app.core.requests import get_json_object
from app.services.messenger_service import handle_messenger_event
from app.services.public_catalog_service import resolve_short_link
from app.services.whatsapp_service import handle_meta_message_event, pilot_config, whatsapp_payment
from app.services.whatsapp_connection_service import (
    connection_status, remove_connection, save_connection, seller_connection_config, seller_whatsapp_config,
)


whatsapp_blueprint = Blueprint("whatsapp", __name__, url_prefix="/api/v1")
WEBHOOK = "/webhooks/whatsapp"


def _objects_in(container, key):
    values = container.get(key)
    if isinstance(values, list):
        yield from (value for value in values if isinstance(value, dict))


@whatsapp_blueprint.get(WEBHOOK)
@whatsapp_blueprint.get(WEBHOOK + "/<business_id>", defaults={"channel": "whatsapp"})
@whatsapp_blueprint.get("/webhooks/messenger/<business_id>", defaults={"channel": "messenger"})
def verify_whatsapp(business_id=None, channel="whatsapp"):
    settings = seller_connection_config(get_firestore_client(), business_id, channel=channel) if business_id else pilot_config()
    # Meta verifies the callback using a separately configured shared token.
    token = request.args.get("hub.verify_token", "")
    challenge = request.args.get("hub.challenge", "")
    if (request.args.get("hub.mode") != "subscribe" or not challenge.isascii() or not challenge.isdecimal()
            or len(challenge) > 100 or not hmac.compare_digest(token.encode(), settings["VERIFY_TOKEN"].encode())):
        raise ApiError(f"{channel}_verification_failed", "Webhook verification failed.", 403)
    return challenge, 200, {"Content-Type": "text/plain"}


@whatsapp_blueprint.post(WEBHOOK)
@whatsapp_blueprint.post(WEBHOOK + "/<business_id>", defaults={"channel": "whatsapp"})
@whatsapp_blueprint.post("/webhooks/messenger/<business_id>", defaults={"channel": "messenger"})
def receive_whatsapp(business_id=None, channel="whatsapp"):
    database = get_firestore_client()
    settings = seller_connection_config(database, business_id, channel=channel) if business_id else pilot_config()
    # Authenticate the exact body before parsing or processing any customer message.
    request.max_content_length = 256 * 1024
    expected = hmac.new(settings["APP_SECRET"].encode(), request.get_data(), hashlib.sha256).hexdigest()
    supplied = request.headers.get("X-Hub-Signature-256", "")
    if not hmac.compare_digest(supplied.encode(), f"sha256={expected}".encode()):
        raise ApiError(f"{channel}_signature_invalid", "Webhook signature is invalid.", 403)

    payload = get_json_object()
    g.whatsapp_pilot = True
    if channel == "messenger":
        if payload.get("object") == "page":
            for entry in _objects_in(payload, "entry"):
                if entry.get("id") == settings["PHONE_NUMBER_ID"]:
                    for event in _objects_in(entry, "messaging"):
                        handle_messenger_event(database, settings, business_id, event)
        return "", 200

    if payload.get("object") != "whatsapp_business_account":
        return "", 200

    # Bad entries and status-only changes must not stop valid messages in the batch.
    # Even a valid signature must refer to the number configured for this store.
    for entry in _objects_in(payload, "entry"):
        for change in _objects_in(entry, "changes"):
            value = change.get("value")
            if change.get("field") != "messages" or not isinstance(value, dict):
                continue
            metadata = value.get("metadata")
            if not isinstance(metadata, dict) or metadata.get("phone_number_id") != settings["PHONE_NUMBER_ID"]:
                continue
            for message in _objects_in(value, "messages"):
                if business_id is None:
                    business_id = resolve_short_link(database, settings["STORE_CODE"], "store")["businessId"]
                handle_meta_message_event(database, settings, message, business_id)
    return "", 200


@whatsapp_blueprint.route("/public/whatsapp/payment", methods=["GET", "POST"])
@limiter.limit("30 per minute")
def public_whatsapp_payment():
    # This header carries a purpose-limited payment token. Keep it out of URLs and caches.
    token = request.headers.get("X-Chat-Session-Token", "")
    if not token or len(token) > 500:
        raise ApiError("payment_link_invalid", "Ask for a new payment link in your conversation.", 404)
    database = get_firestore_client()
    business_id, separator, signed = token.partition("~")
    if separator and business_id.startswith("messenger:"):
        settings = seller_connection_config(database, business_id.removeprefix("messenger:"), channel="messenger")
    else:
        settings = seller_whatsapp_config(database, business_id) if separator else pilot_config()
    g.whatsapp_pilot = True
    request.max_content_length = 256 * 1024
    body = get_json_object() if request.method == "POST" else None
    response = jsonify(whatsapp_payment(database, settings, signed if separator else token, body))
    response.headers["Cache-Control"] = "no-store"
    return response


@whatsapp_blueprint.route("/businesses/<business_id>/whatsapp", methods=["GET", "PUT", "DELETE"], defaults={"channel": "whatsapp"})
@whatsapp_blueprint.route("/businesses/<business_id>/messenger", methods=["GET", "PUT", "DELETE"], defaults={"channel": "messenger"})
@require_firebase_user
@require_business_member("owner")
@limiter.limit("20 per minute", key_func=business_user_key)
def business_whatsapp_settings(business_id, channel="whatsapp"):
    request.max_content_length = 16 * 1024
    database = get_firestore_client()
    if request.method == "PUT":
        result = save_connection(database, business_id, get_json_object(), channel=channel)
    elif request.method == "DELETE":
        result = remove_connection(database, business_id, channel=channel)
    else:
        result = connection_status(database, business_id, channel=channel)
    response = jsonify(result)
    response.headers["Cache-Control"] = "no-store"
    return response
