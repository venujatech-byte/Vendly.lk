import base64
import hashlib
import hmac
import re
import secrets
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

import httpx
from flask import current_app
from google.api_core.exceptions import GoogleAPICallError, RetryError
from google.cloud import firestore
from itsdangerous import BadData, URLSafeTimedSerializer

from app.core.errors import ApiError
from app.services.ai_service import shopping_reply_language
from app.services.chat_event_service import notify_seller_attention
from app.services.media_service import MAX_IMAGE_BYTES
from app.services.speech_service import ALLOWED_AUDIO_TYPES, transcribe_business_assistant_audio
from app.services.order_service import can_report_chat_transfer
from app.services.private_payment_reply import bank_details_for_display
from app.services.public_catalog_service import resolve_short_link
from app.services.public_chat_service import (
    answer_public_message, attach_public_chat_image, create_public_chat_session,
    save_chat_message, submit_chat_payment,
)
from app.services.shopper_language import coarse_language, parse_reply_request
from app.services.queued_stock_offer import STOCK_WATCH_CLAIM, clear_stock_watch, queued_stock_offer_current
from app.services.stock_watch_advice import stock_watch_stop_locale
from app.services.whatsapp_connection_service import seller_whatsapp_config
from app.services.whatsapp_messages import (
    GREETINGS, LANGUAGES, _buttons, conversation_text, format_reply, language_prompt,
    order_receipts, render_comparison_image, render_order_receipt, selected_action,
)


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
        salt=f"vendly-{settings.get('CHANNEL', 'whatsapp')}-payment:{settings['PHONE_NUMBER_ID']}:{settings['STORE_CODE']}",
        signer_kwargs={"digest_method": hashlib.sha256},
    )


def _payment_url(settings, session_id, order_id):
    token = _payment_signer(settings).dumps([session_id, order_id])
    if settings.get("businessId"):
        prefix = "messenger:" if settings.get("CHANNEL") == "messenger" else ""
        token = f"{prefix}{settings['businessId']}~{token}"
    return f"{_store_url(settings)}/payment#{token}"


def _payment_order(database, reference, order_id, business_id, channel="whatsapp"):
    session = reference.get().to_dict() or {}
    if (session.get("channel") != channel or session.get("businessId") != business_id
            or session.get("orderId") != order_id or session.get("state") != "completed"):
        raise ApiError("payment_link_invalid", "Ask for a new payment link in your conversation.", 404)
    business_ref = database.collection("businesses").document(business_id)
    order = business_ref.collection("orders").document(order_id).get().to_dict() or {}
    return session, order, business_ref


def whatsapp_payment(database, settings, token, upload=None):
    # The link can view bank instructions and send a receipt for one order only.
    try:
        session_id, order_id = _payment_signer(settings).loads(token, max_age=3600)
    except (BadData, ValueError, TypeError) as error:
        raise ApiError("payment_link_invalid", "This payment link expired or is invalid. Ask for a new link in your conversation.", 404) from error
    store_link = resolve_short_link(database, settings["STORE_CODE"], "store")
    reference = database.collection("publicChatSessions").document(session_id)
    session, order, business_ref = _payment_order(database, reference, order_id, store_link["businessId"], settings.get("CHANNEL", "whatsapp"))
    if upload is not None:
        submit_chat_payment(database, reference, session, str(upload.get("image") or "").strip(), {
            "orderId": order_id, "submissionId": upload.get("submissionId"), "amount": upload.get("amount"),
        })
        return {"submitted": True}

    if not can_report_chat_transfer(order):
        raise ApiError("payment_closed", "This order no longer accepts bank transfer receipts.", 409)
    bank = bank_details_for_display((business_ref.get().to_dict() or {}).get("bankDetails"))
    if not bank.get("accountNumber"):
        raise ApiError("payment_closed", "Bank details are unavailable. Contact the shop in your conversation.", 409)

    return {
        "orderId": order_id, "orderNumber": order["orderNumber"],
        "language": session.get("language", "en"),
        "paymentMethod": order.get("paymentMethod"), "balanceAmountMinor": order.get("balanceAmountMinor", 0),
        "bankDetails": bank,
    }


def _claim_event(database, sender_ref, event_ref, lease):
    now = datetime.now(timezone.utc)

    @firestore.transactional
    def claim(transaction):
        event = event_ref.get(transaction=transaction).to_dict() or {}
        if event.get("state") in {"sent", "superseded-category-menu"}:
            return "sent", "", None, False, False, None
        sender = sender_ref.get(transaction=transaction).to_dict() or {}
        if sender.get("leaseUntil") and sender["leaseUntil"] > now:
            raise ApiError("messaging_busy", "Please retry this messaging event.", 503)
        # An interrupted checkout may already have written an order. Never run that turn twice.
        state = event.get("state", "new")
        transaction.set(sender_ref, {"lease": lease, "leaseUntil": now + timedelta(minutes=3)}, merge=True)
        if state == "new":
            transaction.set(event_ref, {"state": "processing", "expiresAt": now + timedelta(days=7)})
        # Event records from before replySessionId was introduced still use the current session.
        session_id = event.get("replySessionId", sender.get("sessionId")) if state == "ready" else sender.get("sessionId")
        stock_notice = _stock_notice(event.get("categoryStockNotice"))
        return (state, event.get("reply", ""), session_id,
                event.get("categoryBrowseMenu") is True or bool(stock_notice),
                event.get("categoryMenuRejected") is True, stock_notice)

    return claim(database.transaction())


def _checkpoint_reply(database, sender_ref, event_ref, lease, reply, session_id):
    @firestore.transactional
    def checkpoint(transaction):
        sender = sender_ref.get(transaction=transaction).to_dict() or {}
        if sender.get("lease") != lease:
            raise ApiError("messaging_busy", "Please retry this messaging event.", 503)
        # Bind an unsent reply to the exact conversation that produced it.
        pending = {"state": "ready", "reply": reply, "replySessionId": session_id}
        if isinstance(reply, dict):
            if reply.get("categoryBrowseMenu") is True:
                pending["categoryBrowseMenu"] = True
            if reply.get("categoryStockNotice"):
                pending["categoryStockNotice"] = reply["categoryStockNotice"]
        transaction.update(event_ref, pending)
        if sender.get("sessionId") != session_id or isinstance(reply, dict) and reply.get("preserveMenu"):
            return
        menu = reply.get("menu", {}) if isinstance(reply, dict) else {}
        minutes = 2 if any(choice.get("voicePreview") for choice in menu.values()) else 20
        transaction.update(sender_ref, {"menu": menu, "menuProviderAccepted": False,
                                        "menuExpiresAt": datetime.now(timezone.utc) + timedelta(minutes=minutes) if menu else None})

    checkpoint(database.transaction())


def _release_event(database, sender_ref, lease, *, session_id=None, accepted_menu=None):
    @firestore.transactional
    def release(transaction):
        sender = sender_ref.get(transaction=transaction).to_dict() or {}
        if sender.get("lease") == lease:
            updates = {"lease": None, "leaseUntil": None}
            if accepted_menu and sender.get("sessionId") == session_id and accepted_menu == set(sender.get("menu") or {}):
                # A provider 2xx for these exact controls, not a buyer delivery receipt.
                updates["menuProviderAccepted"] = True
            transaction.update(sender_ref, updates)

    release(database.transaction())


def _conversation(database, settings, sender_ref, business_id, sender_number, received_at):
    sender = sender_ref.get().to_dict() or {}
    seed = sender.get("seed") or secrets.token_hex(16)
    token = _digest(settings, f"chat:{sender_ref.id}:{seed}")
    session_id = sender.get("sessionId")
    reference = database.collection("publicChatSessions").document(session_id) if session_id else None
    session = reference.get().to_dict() if reference else None
    now = datetime.now(timezone.utc)
    channel = settings.get("CHANNEL", "whatsapp")
    last_inbound = f"{channel}LastInboundAt"
    channel_details = {"channel": channel, **({
        "messengerSenderId": sender_number,
        "messengerPageId": settings["PHONE_NUMBER_ID"],
    } if channel == "messenger" else {
        "whatsappNumber": sender_number,
        "whatsappPhoneNumberId": settings["PHONE_NUMBER_ID"],
        "whatsappSellerConnection": bool(settings.get("SESSION_SECRET")),
    }), last_inbound: received_at}
    if session and session.get("businessId") == business_id and session.get("channel") == channel:
        if session.get("status") in {"active", "completed"}:
            updates = {}
            # The verified sender can continue their own chat after its browser-token lifetime.
            if session.get("expiresAt") and session["expiresAt"] <= now:
                updates["expiresAt"] = now + timedelta(hours=24)
            # Only a verified inbound message can bind a reply recipient or open the reply window.
            if not session.get(last_inbound) or received_at > session[last_inbound]:
                updates.update(channel_details)
            elif channel == "whatsapp" and not session.get("whatsappNumber"):
                updates["whatsappNumber"] = sender_number
            if updates:
                reference.update(updates)
            return session_id, token, session
        seed = secrets.token_hex(16)
        token = _digest(settings, f"chat:{sender_ref.id}:{seed}")
    session = create_public_chat_session(database, {"storeCode": settings["STORE_CODE"]},
                                         channel_token=token, channel_details=channel_details)
    if session["business"]["id"] != business_id:
        raise ApiError("whatsapp_store_unavailable", "The configured store changed. Please retry.", 503)
    sender_ref.set({"seed": seed, "sessionId": session["sessionId"]}, merge=True)
    return session["sessionId"], token, {"newWhatsAppChat": True, "state": "browsing"}


def _reply(database, settings, sender_ref, business_id, message, conversation):
    storefront = _store_url(settings)
    channel = settings.get("CHANNEL", "whatsapp")
    kind = message.get("type")
    session_id, token, session = conversation
    pending = session.get("whatsappPendingHandoff") or {}
    if pending:
        # Only this first subsequent inbound can use the offer. Some early
        # replies (language acknowledgement, help, attachments) do not write
        # a bot turn, so matching the last stored preview alone is insufficient.
        database.collection("publicChatSessions").document(session_id).update({"whatsappPendingHandoff": None})
    if session.get("aiPaused"):
        # A seller taking over should still see customer messages, with no automated response.
        content = message.get("text") or {}
        raw_text = content.get("body") if kind == "text" else ""
        text = str(raw_text or "Customer sent an attachment or selected a button.")[:2000]
        reference = database.collection("publicChatSessions").document(session_id)
        # New local aliases need the complete inbound body, not the truncated
        # inbox copy, which might lose a trailing negative clause.
        local_stop = (isinstance(raw_text, str) and len(raw_text) <= 2000
                      and stock_watch_stop_locale(raw_text) not in {None, "en"})
        if stock_watch_stop_locale(text) == "en" or local_stop:
            clear_stock_watch(reference)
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
        if action.get("discardVoice"):
            return "Voice preview discarded. You can type your question or record it again."
        if action.get("voicePreview"):
            if not current_app.config.get("SHOPPING_VOICE_ENABLED") or session.get("state") != "browsing":
                return "Please type your question after checkout."
            raw_body = action["text"]
            action = {}
        else:
            raw_body = action["text"]
    elif kind == "text":
        raw_body = (message.get("text") or {}).get("body")
    elif kind == "audio":
        if not current_app.config.get("SHOPPING_VOICE_ENABLED") or session.get("state") != "browsing":
            return "Please type your product question."
        media = message.get("audio") or {}
        try:
            mime, data = (_read_photo(media.get("url"), messenger=True, audio=True)
                          if channel == "messenger" else _download_image(settings, media.get("id"), audio=True))
            transcript = transcribe_business_assistant_audio(
                data, filename="question." + mime.split("/")[-1], content_type=mime,
            )["text"].strip()
        except (ApiError, ValueError, TypeError, httpx.HTTPError):
            return "I couldn’t transcribe that voice note. Please type your product question."
        if not transcript or len(transcript) > 500:
            return "Please send a shorter product question."
        return _buttons(f"I heard “{transcript}”. Send this message?", [
            ("Send message", {"text": transcript, "voicePreview": True}),
            ("Discard", {"discardVoice": True}),
        ], fallback="Please type your product question.")
    elif kind == "image":
        if session.get("state") == "completed" and session.get("orderId"):
            _, order, _ = _payment_order(database, database.collection("publicChatSessions").document(session_id),
                                         session["orderId"], business_id, channel)
            if can_report_chat_transfer(order):
                return f"Upload the receipt and enter the amount on Vendly: {_payment_url(settings, session_id, order['id'])}"
        media = message.get("image") or {}
        if channel == "messenger":
            try:
                image = _read_photo(media.get("url"), messenger=True)
            except (httpx.HTTPError, ValueError, TypeError):
                return f"I couldn’t open that photo. Please upload it in the store chat: {storefront}"
        else:
            image = _download_image(settings, media.get("id"))
        attached = attach_public_chat_image(database, session_id, token, {
            "image": image,
            "caption": str(media.get("caption") or "")[:300],
        })
        if attached.get("photoSearch"):
            return format_reply(attached, attached["message"], "photo search", storefront)
        return attached["message"]
    else:
        return language_prompt() if session.get("newWhatsAppChat") else (
            "Please send a text message or photo. For bank details or receipt uploads, reply 'payment link'."
        )
    body = raw_body.strip() if isinstance(raw_body, str) else ""
    if not body or len(body) > 2000:
        return "Please send a text message of up to 2,000 characters."

    # A language choice is a preference, never a name, address or checkout instruction.
    # An inline "answer in Tamil" must reach the storefront with the
    # customer's actual product question. Only the entire choice is an action.
    reply_request = parse_reply_request(body)
    choice_locale = action.get("language") or (reply_request.locale if not reply_request.question else None)
    language = coarse_language(choice_locale)
    if language in LANGUAGES:
        database.collection("publicChatSessions").document(session_id).update({"language": language})
        return {
            "fallback": {
                "en": "I’ll reply in English. Ask me about a product or type 'Show products'.",
                "si": "මම සිංහලෙන් පිළිතුරු දෙන්නම්. ඔබට අවශ්‍ය නිෂ්පාදනය ගැන අහන්න.",
                "si-Latn": "Me parata Singlish walin kiyannam. Oyata ona product eka gana ahanna.",
                "ta": "நான் தமிழில் பதிலளிப்பேன். உங்களுக்குத் தேவையான பொருளைப் பற்றி கேளுங்கள்.",
            }[choice_locale],
            "preserveMenu": not action.get("language"),
        }
    if session.get("newWhatsAppChat") and body.casefold().strip(" !.?") in GREETINGS:
        return language_prompt()

    # A button names an exact, current offer. A plain yes/no is meaningful
    # only when that offer was the latest assistant turn, outside checkout.
    pending_valid = bool(
        pending.get("offerId") and pending.get("question")
        and pending.get("expiresAt") and pending["expiresAt"] > datetime.now(timezone.utc)
        and session.get("state") == "browsing"
    )
    text_key = body.casefold().rstrip(" !.؟?")
    language = session.get("language", "en")
    offer_locale = (
        pending.get("replyLocale") or shopping_reply_language(language, pending["question"])
        if pending_valid else language
    )
    latest = session.get("lastMessage")
    latest_offer = (
        pending_valid and session.get("lastMessageRole") == "assistant" and isinstance(latest, str)
        and hashlib.sha256(latest.encode()).hexdigest() == pending.get("promptDigest")
    )
    pressed = action.get("sellerHandoff")
    if pressed and (not pending_valid or pressed != pending["offerId"]):
        return {"fallback": conversation_text("seller-handoff-expired", language), "preserveMenu": True}
    if latest_offer and not action and text_key in {"no", "no thanks", "epa", "එපා", "வேண்டாம்"}:
        return conversation_text("declined", offer_locale)
    requested = not action and text_key in {
        "ask the seller", "ask seller", "seller", "human", "sellerගෙන් අහන්න", "விற்பவரிடம் கேள்",
    }
    confirmed = latest_offer and not action and text_key in {
        "yes", "yes please", "ඔව්", "හරි", "ஆம்", "சரி", "ow", "hari", "aam",
    }
    if confirmed and not pending.get("allowPlainConfirmation"):
        # A product card may also have Order or variant actions; a bare yes
        # does not unambiguously choose its seller handoff option.
        return {"fallback": conversation_text("seller-handoff-explicit", offer_locale), "preserveMenu": True}
    if pressed or requested or confirmed:
        reference = database.collection("publicChatSessions").document(session_id)
        save_chat_message(reference, "customer", body, session=session, remember_for_ai=False)
        attach_offer = bool(pressed or latest_offer)
        question = pending["question"] if attach_offer else f"Customer asked to speak with the seller in {channel.title()}."
        try:
            notified = notify_seller_attention(database, reference, business_id, question, reason="customer-requested")
        except (GoogleAPICallError, RetryError):
            # A failed/ambiguous write does not prove this exact question was queued.
            notified = False
        return conversation_text("sent-to-seller" if notified else "seller-handoff-unconfirmed",
                                 offer_locale if attach_offer else language)

    if text_key == "help":
        return f"Contact the seller directly through the store: {storefront}#contact"

    if body.casefold() == "payment link":
        if session.get("orderId") and session.get("state") == "completed":
            reference = database.collection("publicChatSessions").document(session_id)
            _, order, _ = _payment_order(database, reference, session["orderId"], business_id, channel)
            if can_report_chat_transfer(order):
                return f"Open your private Vendly payment page: {_payment_url(settings, session_id, session['orderId'])}"
        return "There is no active order in this chat awaiting a bank transfer."

    product_choice = {"whatsapp_product_id": action["productId"]} if action.get("productId") else {}
    if action:
        product_choice["whatsapp_button"] = True
    response = answer_public_message(database, session_id, token, {"message": body},
                                     channel_stock_queue=True, **product_choice)
    if response.get("aiPaused"):
        return None
    text = response.get("message") or "Ask for a product by name, or reply 'seller' for help."
    stock_notice = _stock_notice(response.get("stockNotice"))
    if stock_notice:
        # The transcript and website keep the complete text. The card formatter
        # may replace the lead text entirely, so carry the claimed notice apart.
        text = text.removesuffix(f"\n\n{stock_notice['text']}")
    order = response.get("order") or {}
    if order.get("paymentRequest"):
        reply = f"{text}\n\nPay or upload your receipt on Vendly: {_payment_url(settings, session_id, order['id'])}"
    elif response.get("readOnlyCheckoutHelp") or response.get("readOnlyMenu"):
        # An informational reply does not replace a draft's active menu or
        # introduce any new action buttons.
        reply = {"fallback": text, "preserveMenu": True}
    else:
        # Only card presentation uses the one-turn script; stored/API language stays "si".
        card_response = (
            {**response, "language": "si-Latn"}
            if not action and reply_request.locale == "si-Latn" and response.get("language") == "si"
            else response
        )
        reply = format_reply(card_response, text, body, storefront, action)
    if stock_notice:
        if isinstance(reply, str):
            reply = {"fallback": reply}
        # A typed part stays identifiable after either adapter checkpoints its
        # unsent suffix. Never infer revocation by inspecting reply text.
        followups = reply.get("followups") or [{"photo": url} for url in reply.get("photos", [])]
        reply["followups"] = [*followups, {"stockNotice": stock_notice}]
    if response.get("action") == "order-confirmed" and order.get("items"):
        if isinstance(reply, str):
            reply = {"fallback": reply}
        reply["followups"] = order_receipts(order, response.get("shopName"))
    if response.get("comparison"):
        try:
            image_bytes = render_comparison_image(
                response.get("products"), response.get("comparisonMarkdown"), response.get("language", "en"),
            )
            if image_bytes and channel == "messenger":
                if isinstance(reply, str):
                    reply = {"fallback": reply}
                # Limit the size of the retry record stored with this event.
                if len(image_bytes) < 750_000:
                    reply.setdefault("followups", []).append({"comparisonPng": image_bytes})
                return reply
            media_id = _upload_whatsapp_image(settings, image_bytes) if image_bytes else None
        except Exception as error:
            current_app.logger.warning("WhatsApp comparison image preparation failed (%s).", type(error).__name__)
            media_id = None
        if media_id:
            if isinstance(reply, str):
                reply = {"fallback": reply}
            reply["followups"] = [
                *(reply.get("followups") or []),
                {"comparisonMediaId": media_id},
            ]
    # Only an ordinary unadorned category chooser is supersedable. A single
    # locally claimed stock notice can outlive that chooser, never other content.
    if (not action and response.get("state") == "browsing" and response.get("action") == "show-category"
            and not (order or response.get("handoffOfferId") or response.get("comparison"))
            and isinstance(reply, dict) and (reply.get("interactive") or {}).get("type") == "list"
            and reply.get("menu") and not reply.get("photos")):
        if not reply.get("followups"):
            reply["categoryBrowseMenu"] = True
        elif (stock_notice and len(stock_notice["text"]) <= 2000
              and reply["followups"] == [{"stockNotice": stock_notice}]):
            reply["categoryStockNotice"] = stock_notice
    return reply


def _download_image(settings, media_id, *, audio=False):
    # Bind the lookup to this seller's number and send the bearer token only to Meta.
    if not isinstance(media_id, str) or not re.fullmatch(r"[0-9]{1,30}", media_id):
        raise ApiError("whatsapp_image_invalid", "This WhatsApp image could not be opened.", 422)
    headers = {"Authorization": f"Bearer {settings['ACCESS_TOKEN']}"}
    try:
        lookup = httpx.get(
            f"https://graph.facebook.com/{settings['GRAPH_VERSION']}/{media_id}",
            headers=headers, params={"phone_number_id": settings["PHONE_NUMBER_ID"]}, timeout=5,
        )
        lookup.raise_for_status()
        url = lookup.json()["url"]
        return _read_photo(url, headers=headers, audio=audio)
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as error:
        raise ApiError("whatsapp_image_invalid", "This WhatsApp image could not be opened.", 422) from error


def _read_photo(url, *, headers=None, messenger=False, audio=False):
    # Messenger supplies signed CDN links. Never forward a Page token or follow a redirect.
    if not isinstance(url, str) or len(url) > 8192:
        raise ValueError("Invalid media URL")
    parts = urlsplit(url)
    if parts.scheme != "https" or not (
        parts.netloc == "lookaside.fbsbx.com" or
        messenger and re.fullmatch(r"[a-z0-9.-]+\.fbcdn\.net", parts.netloc)
    ):
        raise ValueError("Unexpected media host")
    with httpx.stream("GET", url, headers=headers, timeout=8, follow_redirects=False) as response:
        response.raise_for_status()
        mime = response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
        if mime not in (ALLOWED_AUDIO_TYPES if audio else {"image/jpeg", "image/png", "image/webp"}):
            raise ValueError("Unsupported media type")
        data = bytearray()
        for chunk in response.iter_bytes(chunk_size=65536):
            data.extend(chunk)
            if len(data) > MAX_IMAGE_BYTES:
                raise ValueError("Image too large")
    if audio:
        return mime, bytes(data)
    return f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"


def _text_messages(text):
    # WhatsApp caps each text message. Prefer existing line breaks for long descriptions.
    while len(text) > 4096:
        boundary = text.rfind("\n", 1, 4096)
        cut = boundary + 1 if boundary >= 2048 else 4096
        yield {"text": text[:cut]}
        text = text[cut:]
    if text:
        yield {"text": text}


def _post_message(settings, recipient, payload):
    return httpx.post(
        f"https://graph.facebook.com/{settings['GRAPH_VERSION']}/{settings['PHONE_NUMBER_ID']}/messages",
        headers={"Authorization": f"Bearer {settings['ACCESS_TOKEN']}"},
        params={"appsecret_proof": hmac.new(settings["APP_SECRET"].encode(), settings["ACCESS_TOKEN"].encode(),
                                           hashlib.sha256).hexdigest()},
        json={"messaging_product": "whatsapp", "to": recipient, **payload},
        timeout=8,
    )


def _upload_whatsapp_image(settings, image_bytes, filename="vendly-comparison.png"):
    proof = hmac.new(
        settings["APP_SECRET"].encode(), settings["ACCESS_TOKEN"].encode(), hashlib.sha256,
    ).hexdigest()
    response = httpx.post(
        f"https://graph.facebook.com/{settings['GRAPH_VERSION']}/{settings['PHONE_NUMBER_ID']}/media",
        headers={"Authorization": f"Bearer {settings['ACCESS_TOKEN']}"},
        params={"appsecret_proof": proof},
        data={"messaging_product": "whatsapp", "type": "image/png"},
        files={"file": (filename, image_bytes, "image/png")},
        timeout=8,
    )
    response.raise_for_status()
    payload = response.json()
    media_id = payload.get("id") if isinstance(payload, dict) else None
    if not isinstance(media_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,256}", media_id):
        raise ValueError("WhatsApp did not return a media ID")
    return media_id


def _text_payload(text):
    return {"type": "text", "text": {"body": text, "preview_url": False}}


def send_whatsapp_seller_message(database, business_id, session, message):
    # The browser cannot choose the recipient or the sending account.
    recipient = session.get("whatsappNumber") or ""
    phone_id = session.get("whatsappPhoneNumberId")
    last_inbound = session.get("whatsappLastInboundAt")
    if not phone_id or not isinstance(recipient, str) or not re.fullmatch(r"[0-9]{6,20}", recipient) or not last_inbound:
        raise ApiError("whatsapp_recipient_unavailable", "Ask the customer to send a new WhatsApp message before replying.", 409)
    if last_inbound <= datetime.now(timezone.utc) - timedelta(hours=24):
        raise ApiError("whatsapp_window_closed", "The WhatsApp reply window has closed. The customer needs to message you again.", 409)
    if session.get("whatsappSellerConnection"):
        settings = seller_whatsapp_config(database, business_id)
    else:
        settings = pilot_config()
        if resolve_short_link(database, settings["STORE_CODE"], "store")["businessId"] != business_id:
            raise ApiError("whatsapp_unavailable", "WhatsApp connection is unavailable.", 404)
    if settings["PHONE_NUMBER_ID"] != phone_id:
        raise ApiError("whatsapp_connection_changed", "The connected WhatsApp number has changed. Ask the customer to message the new number.", 409)

    try:
        response = _post_message(settings, recipient, _text_payload(message))
        response.raise_for_status()
    except httpx.RequestError:
        raise ApiError("whatsapp_delivery_unknown", "WhatsApp did not confirm the send. Check the conversation before trying again.", 503) from None
    except httpx.HTTPStatusError:
        raise ApiError("whatsapp_delivery_failed", "WhatsApp rejected the reply. Check the connection and try again.", 503) from None


def graph_bad_request_error(response):
    """Only parse structured Graph HTTP 400 errors, not transport failures."""
    if response.status_code != 400:
        return {}
    try:
        body = response.json()
    except ValueError:
        return {}
    error = body.get("error") if isinstance(body, dict) else None
    return error if isinstance(error, dict) else {}


def confirmed_category_throttle(response):
    # Only a received, structured Graph throttle rejection qualifies. A
    # timeout, a 5xx, an unreadable response or a format fallback does not.
    if response.status_code != 429:
        return False
    try:
        data = response.json()
    except ValueError:
        return False
    error = data.get("error") if isinstance(data, dict) else None
    return isinstance(error, dict) and type(error.get("code")) is int and error["code"] == 4


def _stock_notice(value):
    if not isinstance(value, dict):
        return None
    claim_id, text = value.get("claimId"), value.get("text")
    if isinstance(claim_id, str) and re.fullmatch(r"[0-9a-f]{32}", claim_id) and isinstance(text, str) and text:
        return {"claimId": claim_id, "text": text}
    return None


def _superseded_category_menu(reply, sender, *, stock_notice=None):
    active = sender.get("menu") or {}
    expiry = sender.get("menuExpiresAt")
    if (sender.get("menuProviderAccepted") is not True or not active or not isinstance(expiry, datetime)
            or expiry <= datetime.now(timezone.utc) or not isinstance(reply, dict)):
        return False
    if "messengerMessages" in reply:
        pending = reply["messengerMessages"]
        expected_text = [{"stockNotice": stock_notice}] if stock_notice else []
        if (not isinstance(pending, list) or len(pending) != 1 + len(expected_text)
                or pending[1:] != expected_text or not isinstance(pending[0], dict)
                or set(pending[0]) != {"text", "quick_replies"} or not isinstance(pending[0]["quick_replies"], list)):
            return False
        old_choices = {choice.get("payload") for choice in pending[0]["quick_replies"] if isinstance(choice, dict)}
    else:
        expected_text = [{"stockNotice": stock_notice}] if stock_notice else []
        if ((reply.get("interactive") or {}).get("type") != "list"
                or (reply.get("followups") or []) != expected_text or reply.get("photos")):
            return False
        old_choices = set(reply.get("menu") or {})
    return bool(old_choices and old_choices.isdisjoint(active))


def _send_reply(settings, recipient, reply, event_ref, *, category_menu=False, stock_notice_current=None):
    def rejected_format(response):
        code = graph_bad_request_error(response).get("code")
        return type(code) is int and code in {100, 131009, 131051, 131053}

    accepted_menu = set()
    try:
        # Older queued galleries still use the photos field. New replies can mix text and photos.
        if isinstance(reply, str):
            reply = {"fallback": reply}
        followups = reply.get("followups") or [{"photo": photo} for photo in reply.get("photos", [])]
        fallback = reply.get("fallback", "")
        if reply.get("interactive"):
            if category_menu:
                # Clear earlier definite evidence before a new, potentially
                # unknown attempt; keep existing retry behavior for timeouts.
                event_ref.update({"categoryMenuRejected": False})
            response = _post_message(settings, recipient, {"type": "interactive", "interactive": reply["interactive"]})
            if category_menu and confirmed_category_throttle(response):
                event_ref.update({"categoryMenuRejected": True})
            if fallback and rejected_format(response):
                followups = [{"text": fallback}, *followups]
            else:
                response.raise_for_status()
                accepted_menu = set(reply.get("menu") or {})
        elif fallback:
            followups = [{"text": fallback}, *followups]
        messages = []
        for item in followups:
            if "stockNotice" in item:
                notice = _stock_notice(item["stockNotice"])
                if notice:
                    messages.extend({"stockNotice": {**notice, **part}} for part in _text_messages(notice["text"]))
            else:
                messages.extend(_text_messages(item["text"]) if "text" in item else [item])
        for index, item in enumerate(messages):
            # Checkpoint before each send so retries skip the accepted card and earlier messages.
            if index or reply.get("interactive"):
                event_ref.update({"reply": {"followups": messages[index:]}})
            if "stockNotice" in item:
                notice = item["stockNotice"]
                if not stock_notice_current or not stock_notice_current(notice["claimId"]):
                    continue
                response = _post_message(settings, recipient, _text_payload(notice["text"]))
            elif "receipt" in item:
                media = _upload_whatsapp_image(settings, render_order_receipt(item["receipt"]), "vendly-order.png")
                response = _post_message(settings, recipient, {"type": "image", "image": {"id": media}})
            elif "comparisonMediaId" in item:
                try:
                    response = _post_message(settings, recipient, {
                        "type": "image", "image": {"id": item["comparisonMediaId"]},
                    })
                    response.raise_for_status()
                except (httpx.HTTPError, ValueError, TypeError, KeyError) as error:
                    current_app.logger.warning(
                        "WhatsApp comparison image delivery failed (%s).", type(error).__name__,
                    )
                    continue
            elif "photo" in item:
                response = _post_message(settings, recipient, {"type": "image", "image": {"link": item["photo"]}})
                if rejected_format(response):
                    # Retry the fallback itself if its outcome is uncertain, not the rejected image.
                    event_ref.update({"reply": {"followups": [{"text": item["photo"]}, *messages[index + 1:]]}})
                    response = _post_message(settings, recipient, _text_payload(item["photo"]))
            else:
                response = _post_message(settings, recipient, _text_payload(item["text"]))
            response.raise_for_status()
    except (httpx.HTTPError, ValueError, OSError) as error:
        # Avoid logging provider bodies, customer messages or access tokens.
        raise ApiError("whatsapp_delivery_failed", "WhatsApp reply could not be delivered.", 503) from error
    return accepted_menu


def handle_meta_message_event(database, settings, message, business_id):
    if not isinstance(message, dict):
        return
    kind = message.get("type")
    if not isinstance(kind, str) or not kind:
        return
    if kind in {"text", "interactive", "image", "audio"}:
        content = message.get(kind)
        if not isinstance(content, dict):
            return
        if kind == "text" and not isinstance(content.get("body"), str):
            return
        if kind == "interactive":
            choice = content.get("type")
            if not isinstance(choice, str):
                return
            if choice in {"button_reply", "list_reply"}:
                selection = content.get(choice)
                if not isinstance(selection, dict) or not isinstance(selection.get("id"), str):
                    return

    sender, message_id = message.get("from"), message.get("id")
    channel = settings.get("CHANNEL", "whatsapp")
    sender_limit = 30 if channel == "messenger" else 20
    if not isinstance(sender, str) or not re.fullmatch(rf"[0-9]{{6,{sender_limit}}}", sender):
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
    sender_ref = database.collection(f"{channel}Conversations").document(key)
    event_ref = sender_ref.collection(f"{channel}Events").document(hashlib.sha256(message_id.encode()).hexdigest())
    lease = secrets.token_hex(16)
    state, reply, session_id, category_menu, category_rejected, stock_notice = _claim_event(
        database, sender_ref, event_ref, lease,
    )
    if state == "sent":
        return

    accepted_menu = None
    try:
        if state != "ready":
            if state == "processing":
                reply = "That message was interrupted. Ask for your order status before submitting an order again."
            else:
                try:
                    conversation = _conversation(
                        database, settings, sender_ref, business_id, sender,
                        datetime.fromtimestamp(int(timestamp), timezone.utc),
                    )
                    session_id = conversation[0]
                    reply = _reply(database, settings, sender_ref, business_id, message, conversation)
                except ApiError as error:
                    reply = (str(error) if error.code == "whatsapp_image_invalid" else
                             "Vendly could not finish that message. Ask for your order status or reply 'seller' for help.")
            _checkpoint_reply(database, sender_ref, event_ref, lease, reply, session_id)
            if isinstance(reply, dict):
                stock_notice = _stock_notice(reply.get("categoryStockNotice"))
                category_menu = reply.get("categoryBrowseMenu") is True or bool(stock_notice)
        if reply is not None:
            # A seller may pause the conversation while a reply is being prepared or retried.
            current_sender = sender_ref.get().to_dict() or {}
            if current_sender.get("lease") != lease:
                raise ApiError("messaging_busy", "Please retry this messaging event.", 503)
            active_session = (
                database.collection("publicChatSessions").document(session_id).get().to_dict()
                if session_id and current_sender.get("sessionId") == session_id else None
            )
            if current_sender.get("sessionId") == session_id and (
                not session_id or active_session and not active_session.get("aiPaused")
            ):
                if (state == "ready" and category_menu and category_rejected
                        and _superseded_category_menu(reply, current_sender, stock_notice=stock_notice)):
                    if not stock_notice:
                        # Do not report a retired chooser as sent.
                        event_ref.update({"state": "superseded-category-menu", "reply": None, "replySessionId": None})
                        return
                    # The provider explicitly declined these obsolete controls,
                    # and the separate notice has not been attempted. Checkpoint
                    # its plain retry before sending; keep the newer menu intact.
                    reply = {"followups": [{"stockNotice": stock_notice}]}
                    stock_notice = None
                    category_menu = False
                    event_ref.update({"reply": reply, "categoryMenuRejected": False, "categoryStockNotice": None})
                def stock_notice_current(claim_id):
                    if not session_id:
                        return False
                    try:
                        owner = sender_ref.get(field_paths=("lease", "sessionId")).to_dict() or {}
                        if owner.get("lease") != lease:
                            raise ApiError("messaging_busy", "Please retry this messaging event.", 503)
                        if owner.get("sessionId") != session_id:
                            return False
                        current = database.collection("publicChatSessions").document(session_id).get(
                            field_paths=("businessId", "status", "aiPaused", STOCK_WATCH_CLAIM),
                        ).to_dict() or {}
                    except (GoogleAPICallError, RetryError):
                        return False
                    claim = current.get(STOCK_WATCH_CLAIM)
                    return (current.get("businessId") == business_id and current.get("status") in {"active", "completed"}
                            and not current.get("aiPaused") and isinstance(claim, dict) and claim.get("claimId") == claim_id
                            and queued_stock_offer_current(database, business_id, claim))

                if channel == "messenger":
                    from app.services.messenger_service import send_messenger_reply

                    accepted_menu = send_messenger_reply(
                        settings, sender, reply, event_ref, category_menu=category_menu,
                        category_stock_notice=stock_notice, stock_notice_current=stock_notice_current,
                    )
                else:
                    accepted_menu = _send_reply(settings, sender, reply, event_ref, category_menu=category_menu,
                                                stock_notice_current=stock_notice_current)
        terminal = {"state": "sent", "reply": None, "replySessionId": None}
        if stock_notice:
            terminal["categoryStockNotice"] = None
        event_ref.update(terminal)
    finally:
        _release_event(database, sender_ref, lease, session_id=session_id, accepted_menu=accepted_menu)
