import hashlib
import hmac
import json
import re
import secrets
from urllib.parse import urlsplit

import httpx
from cryptography.fernet import Fernet, InvalidToken
from flask import current_app
from google.cloud import firestore

from app.core.errors import ApiError
from app.services.public_catalog_service import resolve_short_link


def _connection(database, business_id, channel):
    return database.collection(f"{channel}SellerConnections").document(business_id)


def _cipher():
    # The encryption key lives in the Flask environment, outside Firestore.
    try:
        return Fernet(current_app.config.get("WHATSAPP_CREDENTIAL_KEY", "").encode())
    except (ValueError, TypeError) as error:
        raise ApiError("whatsapp_key_unavailable", "Meta credential storage is unavailable.", 503) from error


def _origin(key):
    value = current_app.config[key].rstrip("/")
    origin = urlsplit(value)
    if (origin.scheme != "https" or not origin.hostname or origin.username or origin.password
            or origin.path or origin.query or origin.fragment):
        raise ApiError("whatsapp_domain_unavailable", "Meta messaging requires configured HTTPS frontend and API hosts.", 503)
    return value


def connection_status(database, business_id, *, channel="whatsapp"):
    record = _connection(database, business_id, channel).get().to_dict()
    if not record:
        return {"configured": False}
    # Only share the routing ID and callback. Saved secrets are write-only.
    return {
        "configured": True,
        "pageId" if channel == "messenger" else "phoneNumberId": record["phoneNumberId"],
        "callbackUrl": f"{_origin('BACKEND_PUBLIC_URL')}/api/v1/webhooks/{channel}/{business_id}",
    }


def _decode(cipher, business_id, record):
    try:
        envelope = json.loads(cipher.decrypt(record["credentials"].encode()))
        if envelope["businessId"] != business_id or envelope["PHONE_NUMBER_ID"] != record["phoneNumberId"]:
            raise ValueError("Credential scope mismatch")
        return envelope
    except (InvalidToken, KeyError, ValueError, TypeError, AttributeError) as error:
        raise ApiError("whatsapp_credentials_unavailable", "WhatsApp credentials are unavailable.", 503) from error


def seller_whatsapp_config(database, business_id):
    return seller_connection_config(database, business_id, channel="whatsapp")


def seller_connection_config(database, business_id, *, channel):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", business_id):
        raise ApiError(f"{channel}_unavailable", "Meta connection is unavailable.", 404)
    record = _connection(database, business_id, channel).get().to_dict()
    if not record:
        raise ApiError(f"{channel}_unavailable", "Meta connection is unavailable.", 404)
    _origin("FRONTEND_PUBLIC_URL")
    settings = _decode(_cipher(), business_id, record)
    link = resolve_short_link(database, settings["STORE_CODE"], "store")
    if link["businessId"] != business_id or settings.get("CHANNEL", "whatsapp") != channel:
        raise ApiError(f"{channel}_unavailable", "Meta connection is unavailable.", 404)
    return settings


def _verify_phone(settings):
    # Check ownership against Meta before reserving a phone number ID.
    proof = hmac.new(settings["APP_SECRET"].encode(), settings["ACCESS_TOKEN"].encode(), hashlib.sha256).hexdigest()
    try:
        is_messenger = settings.get("CHANNEL") == "messenger"
        identity = "me" if is_messenger else settings["PHONE_NUMBER_ID"]
        response = httpx.get(
            f"https://graph.facebook.com/{settings['GRAPH_VERSION']}/{identity}",
            headers={"Authorization": f"Bearer {settings['ACCESS_TOKEN']}"},
            params={"fields": "id", "appsecret_proof": proof},
            timeout=8,
        )
        response.raise_for_status()
        if response.json().get("id") != settings["PHONE_NUMBER_ID"]:
            raise ValueError("Phone number mismatch")
    except httpx.RequestError:
        raise ApiError("whatsapp_meta_unavailable", "Meta could not be reached. Try again.", 503) from None
    except (httpx.HTTPStatusError, ValueError, AttributeError):
        label = "Facebook Page" if is_messenger else "phone number"
        raise ApiError("whatsapp_credentials_invalid", f"Meta could not verify these credentials for this {label}.", 422) from None


def save_connection(database, business_id, payload, *, channel="whatsapp"):
    _origin("FRONTEND_PUBLIC_URL")
    _origin("BACKEND_PUBLIC_URL")
    cipher = _cipher()
    business = database.collection("businesses").document(business_id).get().to_dict() or {}
    store_code = business.get("shortCode", "")
    if business.get("status") != "active" or not re.fullmatch(r"[A-Za-z0-9_-]+", store_code):
        raise ApiError("whatsapp_store_unavailable", "An active Vendly storefront is required.", 422)
    if resolve_short_link(database, store_code, "store")["businessId"] != business_id:
        raise ApiError("whatsapp_store_unavailable", "An active Vendly storefront is required.", 422)

    settings = {"businessId": business_id, "STORE_CODE": store_code,
                "GRAPH_VERSION": current_app.config["WHATSAPP_PILOT"].get("GRAPH_VERSION") or "v27.0"}
    is_messenger = channel == "messenger"
    if is_messenger:
        settings["CHANNEL"] = channel
    if not re.fullmatch(r"v[0-9]+\.[0-9]+", settings["GRAPH_VERSION"]):
        raise ApiError("whatsapp_version_unavailable", "The WhatsApp API version is unavailable.", 503)
    for key, field, pattern in (
        ("PHONE_NUMBER_ID", "pageId" if is_messenger else "phoneNumberId", r"[0-9]{5,30}"),
        ("ACCESS_TOKEN", "accessToken", r"[A-Za-z0-9._~-]{10,4096}"),
        ("APP_SECRET", "appSecret", r"[0-9a-fA-F]{32}"),
        ("VERIFY_TOKEN", "verifyToken", r"[A-Za-z0-9_-]{16,128}"),
    ):
        value = payload.get(field)
        if not isinstance(value, str) or not re.fullmatch(pattern, value.strip()):
            label = "Page ID, Page access token" if is_messenger else "Phone Number ID, access token"
            raise ApiError("whatsapp_credentials_invalid",
                           f"Enter the {label}, App Secret, and a verify token of 16–128 letters, numbers, hyphens or underscores.", 422)
        settings[key] = value.strip()

    phone = settings["PHONE_NUMBER_ID"]
    pilot = current_app.config["WHATSAPP_PILOT"]
    pilot_shares_app = pilot.get("APP_SECRET") == settings["APP_SECRET"]
    same_pilot_store = is_messenger and pilot.get("STORE_CODE") == store_code
    if (not is_messenger and pilot.get("PHONE_NUMBER_ID") == phone) or (pilot_shares_app and not same_pilot_store):
        raise ApiError("whatsapp_phone_reserved", "This number or Meta app is already assigned to the server pilot.", 409)
    _verify_phone(settings)

    reference = _connection(database, business_id, channel)
    numbers = database.collection("messengerPageOwners" if is_messenger else "whatsappPhoneOwners")
    owner = numbers.document(phone)
    # Each store needs a different webhook signing secret to preserve isolation.
    fingerprint = hmac.new(current_app.config["WHATSAPP_CREDENTIAL_KEY"].encode(),
                           settings["APP_SECRET"].encode(), hashlib.sha256).hexdigest()
    apps = database.collection(f"{channel}AppOwners")
    app_owner = apps.document(fingerprint)
    other_app_owner = database.collection(f"{'whatsapp' if is_messenger else 'messenger'}AppOwners").document(fingerprint)

    @firestore.transactional
    def save(transaction):
        # Reserve each number for one business, including during concurrent writes.
        existing = reference.get(transaction=transaction).to_dict() or {}
        reservation = owner.get(transaction=transaction).to_dict()
        app_reservation = app_owner.get(transaction=transaction).to_dict()
        other_app_reservation = other_app_owner.get(transaction=transaction).to_dict()
        if reservation and reservation.get("businessId") != business_id:
            label = "Facebook Page" if is_messenger else "phone number"
            code = "messenger_page_reserved" if is_messenger else "whatsapp_phone_reserved"
            raise ApiError(code, f"This {label} already belongs to another Vendly store.", 409)
        if any(record and record.get("businessId") != business_id for record in (app_reservation, other_app_reservation)):
            raise ApiError("whatsapp_app_reserved", "This Meta app already belongs to another Vendly store.", 409)
        previous_phone = existing.get("phoneNumberId")
        if previous_phone == phone:
            secret = _decode(cipher, business_id, existing)["SESSION_SECRET"]
        else:
            secret = secrets.token_urlsafe(32)
            if previous_phone:
                transaction.delete(numbers.document(previous_phone))
        previous_app = existing.get("appFingerprint")
        if previous_app and previous_app != fingerprint:
            transaction.delete(apps.document(previous_app))
        encrypted = cipher.encrypt(json.dumps({**settings, "SESSION_SECRET": secret}).encode()).decode()
        transaction.set(owner, {"businessId": business_id})
        transaction.set(app_owner, {"businessId": business_id})
        transaction.set(reference, {"phoneNumberId": phone, "appFingerprint": fingerprint, "credentials": encrypted})

    save(database.transaction())
    return connection_status(database, business_id, channel=channel)


def remove_connection(database, business_id, *, channel="whatsapp"):
    reference = _connection(database, business_id, channel)

    @firestore.transactional
    def remove(transaction):
        # Revoke routing and release the phone number in the same write.
        existing = reference.get(transaction=transaction).to_dict()
        if existing:
            owner = database.collection("messengerPageOwners" if channel == "messenger" else "whatsappPhoneOwners").document(existing["phoneNumberId"])
            transaction.delete(owner)
            transaction.delete(database.collection(f"{channel}AppOwners").document(existing["appFingerprint"]))
            transaction.delete(reference)

    remove(database.transaction())
    return {"configured": False}
