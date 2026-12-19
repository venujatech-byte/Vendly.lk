import hashlib
import hmac
import json
import re
from datetime import datetime, timedelta, timezone

import httpx

from app.core.errors import ApiError
from app.services.whatsapp_connection_service import seller_connection_config
from app.services.whatsapp_service import (
    _stock_notice, confirmed_category_throttle, graph_bad_request_error, handle_meta_message_event,
)
from app.services.whatsapp_messages import render_order_receipt


def handle_messenger_event(database, settings, business_id, event):
    if not isinstance(event, dict):
        return
    page_id = settings["PHONE_NUMBER_ID"]
    sender = event.get("sender")
    recipient = event.get("recipient")
    if not isinstance(sender, dict) or not isinstance(recipient, dict):
        return
    sender = sender.get("id")
    if not isinstance(sender, str) or sender == page_id or recipient.get("id") != page_id:
        return
    timestamp = event.get("timestamp")
    if type(timestamp) is not int or timestamp < 0:
        return
    message = event.get("message") or {}
    postback = event.get("postback") or {}
    if not isinstance(message, dict) or not isinstance(postback, dict) or message.get("is_echo") or not (message or postback):
        return
    if "quick_reply" in message:
        quick_reply = message["quick_reply"]
        if (not isinstance(quick_reply, dict)
                or not isinstance(quick_reply.get("payload"), str) or not quick_reply["payload"]):
            # The button title is not a free-text instruction.
            return
        choice = quick_reply["payload"]
    else:
        choice = postback.get("payload")
    message_id = message.get("mid") or postback.get("mid")
    if not message_id and postback and isinstance(choice, str):
        message_id = hashlib.sha256(f"{sender}:{timestamp}:{choice}".encode()).hexdigest()
    inbound = {"from": sender, "id": message_id, "timestamp": str(timestamp // 1000)}
    if postback and choice == "GET_STARTED":
        inbound.update(type="text", text={"body": "Hi"})
    elif isinstance(choice, str):
        inbound.update(type="interactive", interactive={"type": "button_reply", "button_reply": {"id": choice}})
    elif isinstance(message.get("attachments"), list) and message["attachments"]:
        media = {}
        for item in message["attachments"]:
            if not isinstance(item, dict) or item.get("type") not in ("image", "audio"):
                continue
            payload = item.get("payload")
            url = payload.get("url") if isinstance(payload, dict) else None
            if isinstance(url, str) and url:
                media.setdefault(item["type"], url)
        if "audio" in media:
            inbound.update(type="audio", audio={"url": media["audio"]})
        elif "image" in media:
            inbound.update(type="image", image={"url": media["image"], "caption": message.get("text", "")})
        elif isinstance(message.get("text"), str):
            inbound.update(type="text", text={"body": message["text"]})
        else:
            inbound["type"] = "unsupported"
    elif isinstance(message.get("text"), str):
        inbound.update(type="text", text={"body": message["text"]})
    else:
        return
    handle_meta_message_event(database, settings, inbound, business_id)


def _post_message(settings, recipient, message):
    token = settings["ACCESS_TOKEN"]
    proof = hmac.new(settings["APP_SECRET"].encode(), token.encode(), hashlib.sha256).hexdigest()
    payload = {"json": {"recipient": {"id": recipient}, "messaging_type": "RESPONSE", "message": message}}
    if "receipt" in message or "comparisonPng" in message:
        png = render_order_receipt(message["receipt"]) if "receipt" in message else message["comparisonPng"]
        payload = {
            "data": {"recipient": json.dumps({"id": recipient}), "messaging_type": "RESPONSE",
                     "message": json.dumps({"attachment": {"type": "image", "payload": {}}})},
            "files": {"filedata": ("vendly.png", png, "image/png")},
        }
    return httpx.post(
        f"https://graph.facebook.com/{settings['GRAPH_VERSION']}/{settings['PHONE_NUMBER_ID']}/messages",
        headers={"Authorization": f"Bearer {token}"},
        params={"appsecret_proof": proof},
        **payload,
        timeout=8,
    )


def _text_messages(text):
    messages = []
    while len(text) > 2000:
        cut = max(text.rfind("\n", 0, 2000), text.rfind(" ", 0, 2000))
        cut = cut + 1 if cut > 0 else 2000
        messages.append({"text": text[:cut]})
        text = text[cut:]
    if text:
        messages.append({"text": text})
    return messages


def _reply_messages(reply):
    if isinstance(reply, str):
        return _text_messages(reply)
    if "messengerMessages" in reply:
        return reply["messengerMessages"]
    interactive = reply.get("interactive") or {}
    action = interactive.get("action") or {}
    choices = [button["reply"] for button in action.get("buttons", [])]
    rows = [row for section in action.get("sections", []) for row in section["rows"]]
    text = (interactive.get("body") or {}).get("text") or reply.get("fallback", "")
    if any(row.get("description") for row in rows):
        items = []
        for index, row in enumerate(rows, 1):
            title = f"{index}. {row['title']}"
            items.append(f"{title} · {row['description']}" if row.get("description") else title)
            choices.append({"id": row["id"], "title": title})
        text += "\n\n" + "\n".join(items)
    else:
        choices.extend(rows)
    photos = (interactive.get("header") or {}).get("image") or {}
    followups = [{"photo": photos["link"]}] if photos.get("link") else []
    followups.extend(reply.get("followups") or [{"photo": photo} for photo in reply.get("photos", [])])
    messages = []
    stock_notice = _stock_notice(reply.get("categoryStockNotice"))
    for item in followups:
        if stock_notice and item == {"stockNotice": stock_notice}:
            # Match WhatsApp order for this explicit two-part queue: controls
            # precede the independent stock notice, including when retried.
            continue
        notice = _stock_notice(item.get("stockNotice"))
        if notice:
            messages.extend({"stockNotice": {**notice, **part}} for part in _text_messages(notice["text"]))
        elif item.get("photo"):
            messages.append({"attachment": {"type": "image", "payload": {"url": item["photo"]}}})
        elif item.get("text"):
            messages.extend(_text_messages(item["text"]))
    if text:
        messages.extend(_text_messages(text))
        if choices:
            messages[-1]["quick_replies"] = [
                {"content_type": "text", "title": choice["title"][:20], "payload": choice["id"]}
                for choice in choices[:13]
            ]
    messages.extend(item for item in followups if "receipt" in item or "comparisonPng" in item)
    if stock_notice:
        messages.append({"stockNotice": stock_notice})
    return messages


def send_messenger_reply(settings, recipient, reply, event_ref, *, category_menu=False, category_stock_notice=None,
                         stock_notice_current=None):
    messages = _reply_messages(reply)
    accepted_menu = set()
    try:
        for index, message in enumerate(messages):
            pending = {"reply": {"messengerMessages": messages[index:]}}
            expected_text = [{"stockNotice": category_stock_notice}] if category_stock_notice else []
            menu_send = (category_menu and index == 0 and messages[1:] == expected_text
                         and set(message) == {"text", "quick_replies"})
            if menu_send:
                pending["categoryMenuRejected"] = False
            event_ref.update(pending)
            if "stockNotice" in message:
                notice = _stock_notice(message["stockNotice"])
                if not notice or not stock_notice_current or not stock_notice_current(notice["claimId"]):
                    continue
                message = {"text": notice["text"]}
            response = _post_message(settings, recipient, message)
            if menu_send and confirmed_category_throttle(response):
                event_ref.update({"categoryMenuRejected": True})
            error = graph_bad_request_error(response)
            fallback = None
            if error.get("code") == 100 and not error.get("error_subcode"):
                # A plain invalid-parameter rejection can be a rich formatting limit.
                # Account, policy and recipient failures are not fixed by changing formatting.
                if "attachment" in message:
                    fallback = {"text": message["attachment"]["payload"]["url"]}
                elif "quick_replies" in message:
                    fallback = {"text": message["text"]}
            if fallback:
                event_ref.update({"reply": {"messengerMessages": [fallback, *messages[index + 1:]]}})
                response = _post_message(settings, recipient, fallback)
            response.raise_for_status()
            if not fallback:
                accepted_menu.update(choice["payload"] for choice in message.get("quick_replies", []))
    except (httpx.HTTPError, OSError, ValueError):
        raise ApiError("messenger_delivery_failed", "Messenger could not confirm the reply. Check the conversation before retrying.", 503) from None
    return accepted_menu


def send_messenger_seller_message(database, business_id, session, message):
    recipient = session.get("messengerSenderId", "")
    last_inbound = session.get("messengerLastInboundAt")
    if not isinstance(recipient, str) or not re.fullmatch(r"[0-9]{6,30}", recipient) or not last_inbound:
        raise ApiError("messenger_recipient_unavailable", "Ask the customer to message your Page before replying.", 409)
    if last_inbound <= datetime.now(timezone.utc) - timedelta(hours=24):
        raise ApiError("messenger_window_closed", "The Messenger reply window has closed. The customer needs to message you again.", 409)
    settings = seller_connection_config(database, business_id, channel="messenger")
    if settings["PHONE_NUMBER_ID"] != session.get("messengerPageId"):
        raise ApiError("messenger_connection_changed", "The connected Page has changed. Ask the customer to message the new Page.", 409)
    try:
        _post_message(settings, recipient, {"text": message}).raise_for_status()
    except httpx.RequestError:
        raise ApiError("messenger_delivery_unknown", "Messenger did not confirm the send. Check the conversation before trying again.", 503) from None
    except httpx.HTTPStatusError:
        raise ApiError("messenger_delivery_failed", "Messenger rejected the reply. Check the connection and try again.", 503) from None
