import hashlib
import hmac
import re
import secrets
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

import httpx
from flask import current_app
from google.cloud import firestore
from itsdangerous import BadData, URLSafeTimedSerializer

from app.core.errors import ApiError
from app.services.chat_event_service import notify_seller_attention
from app.services.order_service import can_report_chat_transfer
from app.services.public_catalog_service import resolve_short_link
from app.services.public_chat_service import (
    answer_public_message, create_public_chat_session, save_chat_message, submit_chat_payment,
)
from app.services.whatsapp_messages import format_reply, selected_action


def pilot_config():
    # Fail closed if the pilot is disabled, partially configured or using an unsafe link origin.
    settings = current_app.config["WHATSAPP_PILOT"]
    origin = urlsplit(current_app.config["FRONTEND_PUBLIC_URL"])
    if (not settings or not all(settings.values()) or not re.fullmatch(r"[0-9]+", settings["PHONE_NUMBER_ID"])
            or not re.fullmatch(r"v[0-9]+\.[0-9]+", settings["GRAPH_VERSION"])
            or not re.fullmatch(r"[A-Za-z0-9_-]+", settings["STORE_CODE"])
            or origin.scheme != "https" or not origin.hostname or origin.username or origin.password
            or origin.path not in {"", "/"} or origin.query or origin.fragment):
        raise ApiError("whatsapp_unavailable", "WhatsApp pilot is unavailable.", 404)
    return settings


def _digest(settings, value):
    key = settings.get("SESSION_SECRET") or settings["APP_SECRET"]
    return hmac.new(key.encode(), value.encode(), hashlib.sha256).hexdigest()


def _store_url(settings):
    return f"{current_app.config['FRONTEND_PUBLIC_URL'].rstrip('/')}/s/{settings['STORE_CODE']}"


def _payment_signer(settings):
    # Scope payment links to the configured channel and purpose. They carry no chat credential.
    return URLSafeTimedSerializer(
        settings.get("SESSION_SECRET") or settings["APP_SECRET"],
        salt=f"vendly-whatsapp-payment:{settings['PHONE_NUMBER_ID']}:{settings['STORE_CODE']}",
        signer_kwargs={"digest_method": hashlib.sha256},
    )


def _payment_url(settings, session_id, order_id):
    token = _payment_signer(settings).dumps([session_id, order_id])
    if settings.get("businessId"):
        token = f"{settings['businessId']}~{token}"
    return f"{_store_url(settings)}/payment#{token}"


def _payment_order(database, reference, order_id, business_id):
    session = reference.get().to_dict() or {}
    if (session.get("channel") != "whatsapp" or session.get("businessId") != business_id
            or session.get("orderId") != order_id or session.get("state") != "completed"):
        raise ApiError("payment_link_invalid", "Ask for a new payment link in WhatsApp.", 404)
    business_ref = database.collection("businesses").document(business_id)
    order = business_ref.collection("orders").document(order_id).get().to_dict() or {}
    return session, order, business_ref


def whatsapp_payment(database, settings, token, upload=None):
    # The link can view bank instructions and send a receipt for one order only.
    try:
        session_id, order_id = _payment_signer(settings).loads(token, max_age=3600)
    except (BadData, ValueError, TypeError) as error:
        raise ApiError("payment_link_invalid", "This payment link expired or is invalid. Ask for a new link in WhatsApp.", 404) from error
    store_link = resolve_short_link(database, settings["STORE_CODE"], "store")
    reference = database.collection("publicChatSessions").document(session_id)
    session, order, business_ref = _payment_order(database, reference, order_id, store_link["businessId"])
    if upload is not None:
        submit_chat_payment(database, reference, session, str(upload.get("image") or "").strip(), {
            "orderId": order_id, "submissionId": upload.get("submissionId"), "amount": upload.get("amount"),
        })
        return {"submitted": True}

    if not can_report_chat_transfer(order):
        raise ApiError("payment_closed", "This order no longer accepts bank transfer receipts.", 409)
    bank = (business_ref.get().to_dict() or {}).get("bankDetails") or {}
    if not bank.get("accountNumber"):
        raise ApiError("payment_closed", "Bank details are unavailable. Contact the seller in WhatsApp.", 409)

    return {
        "orderId": order_id, "orderNumber": order["orderNumber"],
        "language": session.get("language", "en"),
        "paymentMethod": order.get("paymentMethod"), "balanceAmountMinor": order.get("balanceAmountMinor", 0),
        "bankDetails": {key: bank[key] for key in ("bankName", "accountName", "accountNumber", "branch", "instructions") if bank.get(key)},
    }


def _claim_event(database, sender_ref, event_ref, lease):
    now = datetime.now(timezone.utc)

    @firestore.transactional
    def claim(transaction):
        event = event_ref.get(transaction=transaction).to_dict() or {}
        if event.get("state") == "sent":
            return "sent", "", None
        sender = sender_ref.get(transaction=transaction).to_dict() or {}
        if sender.get("leaseUntil") and sender["leaseUntil"] > now:
            raise ApiError("whatsapp_busy", "Please retry this WhatsApp event.", 503)
        # An interrupted checkout may already have written an order. Never run that turn twice.
        state = event.get("state", "new")
        transaction.set(sender_ref, {"lease": lease, "leaseUntil": now + timedelta(minutes=3)}, merge=True)
        if state == "new":
            transaction.set(event_ref, {"state": "processing", "expiresAt": now + timedelta(days=7)})
        return state, event.get("reply", ""), sender.get("sessionId")

    return claim(database.transaction())


def _release_event(database, sender_ref, lease):
    @firestore.transactional
    def release(transaction):
        sender = sender_ref.get(transaction=transaction).to_dict() or {}
        if sender.get("lease") == lease:
            transaction.update(sender_ref, {"lease": None, "leaseUntil": None})

    release(database.transaction())


def _conversation(database, settings, sender_ref, business_id, sender_number):
    sender = sender_ref.get().to_dict() or {}
    seed = sender.get("seed") or secrets.token_hex(16)
    token = _digest(settings, f"chat:{sender_ref.id}:{seed}")
    session_id = sender.get("sessionId")
    reference = database.collection("publicChatSessions").document(session_id) if session_id else None
    session = reference.get().to_dict() if reference else None
    now = datetime.now(timezone.utc)
    if session and session.get("businessId") == business_id and session.get("channel") == "whatsapp":
        if session.get("status") in {"active", "completed"}:
            updates = {}
            # The verified sender can continue their own chat after its browser-token lifetime.
            if session.get("expiresAt") and session["expiresAt"] <= now:
                updates["expiresAt"] = now + timedelta(hours=24)
            # Older sessions were keyed by a hash. Recover the number from the next signed event.
            if not session.get("whatsappNumber"):
                updates["whatsappNumber"] = sender_number
            if updates:
                reference.update(updates)
            return session_id, token, session
        seed = secrets.token_hex(16)
        token = _digest(settings, f"chat:{sender_ref.id}:{seed}")
    session = create_public_chat_session(database, {"storeCode": settings["STORE_CODE"]},
                                         whatsapp_token=token, whatsapp_number=sender_number)
    if session["business"]["id"] != business_id:
        raise ApiError("whatsapp_store_unavailable", "The configured store changed. Please retry.", 503)
    sender_ref.set({"seed": seed, "sessionId": session["sessionId"]}, merge=True)
    return session["sessionId"], token, {}


def _reply(database, settings, sender_ref, business_id, message):
    storefront = _store_url(settings)
    kind = message.get("type")
    session_id, token, session = _conversation(database, settings, sender_ref, business_id, message["from"])
    if session.get("aiPaused"):
        # A seller taking over should still see customer messages, with no automated response.
        content = message.get("text") or {}
        text = content.get("body") if kind == "text" else ""
        text = str(text or "Customer sent a WhatsApp attachment or selected a button.")[:2000]
        reference = database.collection("publicChatSessions").document(session_id)
        save_chat_message(reference, "customer", text, session=session, remember_for_ai=False)
        notify_seller_attention(database, reference, business_id, text, reason="ai-paused")
        return None
    action = {}
    if kind == "interactive":
        sender = sender_ref.get().to_dict() or {}
        menu = sender.get("menu") or {}
        expires_at = sender.get("menuExpiresAt")
        action = selected_action(message, menu) if expires_at and expires_at > datetime.now(timezone.utc) else None
        if not action:
            return {"fallback": "That choice has expired. Use your latest options or type what you would like.",
                    "preserveMenu": True}
        raw_body = action["text"]
    elif kind == "text":
        raw_body = (message.get("text") or {}).get("body")
    else:
        return "Please send a text message. For bank details or receipt uploads, reply 'payment link'."
    body = raw_body.strip() if isinstance(raw_body, str) else ""
    if not body or len(body) > 2000:
        return "Please send a text message of up to 2,000 characters."
    if body.casefold() in {"help", "seller", "human"}:
        return f"Contact the seller directly through the store: {storefront}#contact"

    if body.casefold() == "payment link":
        if session.get("orderId") and session.get("state") == "completed":
            reference = database.collection("publicChatSessions").document(session_id)
            _, order, _ = _payment_order(database, reference, session["orderId"], business_id)
            if can_report_chat_transfer(order):
                return f"Open your private Vendly payment page: {_payment_url(settings, session_id, session['orderId'])}"
        return "There is no active order in this chat awaiting a bank transfer."

    product_choice = {"whatsapp_product_id": action["productId"]} if action.get("productId") else {}
    response = answer_public_message(database, session_id, token, {"message": body}, **product_choice)
    if response.get("aiPaused"):
        return None
    text = response.get("message") or "Ask for a product by name, or reply 'seller' for help."
    order = response.get("order") or {}
    if order.get("paymentRequest"):
        return f"{text}\n\nPay or upload your receipt on Vendly: {_payment_url(settings, session_id, order['id'])}"

    return format_reply(response, text, body, storefront, action)


def _send_reply(settings, recipient, reply, event_ref):
    def send(payload):
        return httpx.post(
            f"https://graph.facebook.com/{settings['GRAPH_VERSION']}/{settings['PHONE_NUMBER_ID']}/messages",
            headers={"Authorization": f"Bearer {settings['ACCESS_TOKEN']}"},
            params={"appsecret_proof": hmac.new(settings["APP_SECRET"].encode(), settings["ACCESS_TOKEN"].encode(),
                                               hashlib.sha256).hexdigest()},
            json={"messaging_product": "whatsapp", "to": recipient, **payload},
            timeout=8,
        )

    def send_text(text):
        return send({"type": "text", "text": {"body": text[:4096], "preview_url": False}})

    def rejected_format(response):
        if response.status_code != 400:
            return False
        try:
            return response.json().get("error", {}).get("code") in {100, 131009, 131051, 131053}
        except (ValueError, AttributeError):
            return False

    try:
        if isinstance(reply, str):
            response = send_text(reply)
        elif "photos" in reply:
            photos = reply["photos"]
            for index, photo in enumerate(photos):
                response = send({"type": "image", "image": {"link": photo}})
                if rejected_format(response):
                    response = send_text(photo)
                response.raise_for_status()
                # Resume after the last accepted photo if Meta retries the webhook.
                event_ref.update({"reply": {**reply, "photos": photos[index + 1:]}})
            return
        elif not reply.get("interactive"):
            response = send_text(reply["fallback"])
        else:
            response = send({"type": "interactive", "interactive": reply["interactive"]})
            if rejected_format(response):
                # A rejected card can fall back to text without repeating the checkout turn.
                response = send_text(reply["fallback"])
        response.raise_for_status()
    except httpx.HTTPError as error:
        # Avoid logging provider bodies, customer messages or access tokens.
        raise ApiError("whatsapp_delivery_failed", "WhatsApp reply could not be delivered.", 503) from error


def handle_whatsapp_event(database, settings, message, business_id):
    sender, message_id = message.get("from"), message.get("id")
    if not isinstance(sender, str) or not re.fullmatch(r"[0-9]{6,20}", sender):
        return
    if not isinstance(message_id, str) or not 1 <= len(message_id) <= 256:
        return
    timestamp = message.get("timestamp")
    if not isinstance(timestamp, str) or not re.fullmatch(r"[0-9]{1,12}", timestamp):
        return
    age = datetime.now(timezone.utc).timestamp() - int(timestamp)
    if not -300 <= age < 24 * 3600:
        return

    key = _digest(settings, f"sender:{business_id}:{settings['PHONE_NUMBER_ID']}:{sender}")
    sender_ref = database.collection("whatsappConversations").document(key)
    event_ref = sender_ref.collection("whatsappEvents").document(hashlib.sha256(message_id.encode()).hexdigest())
    lease = secrets.token_hex(16)
    state, reply, session_id = _claim_event(database, sender_ref, event_ref, lease)
    if state == "sent":
        return

    try:
        if state != "ready":
            if state == "processing":
                reply = "That message was interrupted. Ask for your order status before submitting an order again."
            else:
                try:
                    reply = _reply(database, settings, sender_ref, business_id, message)
                except ApiError:
                    reply = "Vendly could not finish that message. Ask for your order status or reply 'seller' for help."
            # Persist the reply and its controls together. A later turn supersedes the menu.
            batch = database.batch()
            batch.update(event_ref, {"state": "ready", "reply": reply})
            if not isinstance(reply, dict) or not reply.get("preserveMenu"):
                menu = reply.get("menu", {}) if isinstance(reply, dict) else {}
                batch.update(sender_ref, {"menu": menu,
                                          "menuExpiresAt": datetime.now(timezone.utc) + timedelta(minutes=20) if menu else None})
            batch.commit()
        if reply is not None:
            # A seller may pause the conversation while a reply is being prepared or retried.
            active_session = (
                database.collection("publicChatSessions").document(session_id).get().to_dict()
                if session_id else None
            )
            if not (active_session or {}).get("aiPaused"):
                _send_reply(settings, sender, reply, event_ref)
        event_ref.update({"state": "sent", "reply": None})
    finally:
        _release_event(database, sender_ref, lease)
