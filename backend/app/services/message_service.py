from datetime import datetime, timedelta, timezone
import re

from firebase_admin import firestore
from google.cloud.firestore_v1.base_query import FieldFilter
from flask import current_app

from app.core.errors import ApiError
from app.core.firebase import get_rtdb_reference
from app.core.serialization import serialize_snapshot
from app.services.ai_service import translate_chat_message
from app.services.chat_payment_service import chat_payment_report_reference
from app.services.media_service import chat_attachment_download_url
from app.services.text import required_text
from app.services import realtime_access_service


def _session_reference(database, business_id, session_id, *, include_hidden=False, sync_access=True):
    reference = database.collection("publicChatSessions").document(session_id)
    snapshot = reference.get()
    session = snapshot.to_dict() or {}
    if session.get("businessId") != business_id or (session.get("hiddenFromSellerInbox") and not include_hidden):
        raise ApiError("chat_session_not_found", "Chat conversation not found.", 404)
    # Repair legacy metadata only after verifying the session's tenant.
    if sync_access and not include_hidden:
        realtime_access_service.sync_chat_access(snapshot)
    return reference, session


def get_chat_attachment_url(database, business_id, session_id, asset_id, image_format):
    # Reuse inbox visibility checks without writing to RTDB for every preview.
    reference, _ = _session_reference(database, business_id, session_id, sync_access=False)
    return chat_attachment_download_url(business_id, reference.id, asset_id, image_format)


def get_chat_payment_report_reference(database, business_id, session_id, report_id):
    reference, _ = _session_reference(database, business_id, session_id, sync_access=False)
    return chat_payment_report_reference(reference, report_id)


def _message_rows(reference, limit=10, before=None):
    # The SDK accepts paths as child arguments. A cursor must identify one message.
    if before and (re.search(r"[./\\#$\[\]%?\x00-\x1f\x7f]", before) or len(before.encode("utf-8")) > 768):
        raise ApiError("invalid_chat_cursor", "The chat cursor is invalid. Reload the conversation.", 422)

    session_id = reference.id
    rtdb_ref = get_rtdb_reference(f"chatMessages/{session_id}")
    if rtdb_ref is not None:
        try:
            # Keys are the existing push-ID cursors; never issue a whole-conversation read.
            cursor_exists = bool(before and rtdb_ref.child(before).get() is not None)
            boundary = before if cursor_exists else None
            found_source = cursor_exists
            entries = []
            while len(entries) <= limit:
                query = rtdb_ref.order_by_key()
                if boundary:
                    query = query.end_at(boundary)
                window_size = limit + (2 if boundary else 1)
                data = query.limit_to_last(window_size).get()
                if not isinstance(data, dict) or not data:
                    break
                found_source = True
                window = [(key, value) for key, value in data.items() if key != boundary]
                # Skip malformed legacy children in bounded windows without hiding valid older messages.
                entries = [(key, value) for key, value in window if isinstance(value, dict)] + entries
                if not window or len(data) < window_size:
                    break
                boundary = window[0][0]
            if found_source:
                has_more = len(entries) > limit
                entries = entries[-limit:]
                next_cursor = entries[0][0] if has_more else None
                rows = [{"id": key, **value} for key, value in entries]
                rows.sort(key=lambda item: str(item.get("createdAt") or item.get("id") or ""))
                return rows, has_more, next_cursor
        except Exception as err:
            current_app.logger.warning("Failed to fetch messages from RTDB: %s", err)

    query = reference.collection("messages").order_by(
        "createdAt", direction="DESCENDING"
    )
    if before:
        cursor = reference.collection("messages").document(before).get()
        if cursor.exists:
            query = query.start_after(cursor)
    snapshots = list(query.limit(limit + 1).stream())
    has_more = len(snapshots) > limit
    rows = snapshots[:limit]
    next_cursor = rows[-1].id if has_more and rows else None
    rows.reverse()
    return [serialize_snapshot(item) for item in rows], has_more, next_cursor


def _customer_details(database, session):
    # Completed orders keep a stable customer summary on the conversation.
    # Prefer it over the in-progress draft so the seller inbox immediately
    # changes from "Guest customer" to the submitted customer name.
    summary = session.get("customerSummary") or {}
    draft = session.get("customerDraft") or {}
    details = {**draft, **summary}
    if not details.get("name") and session.get("orderId"):
        order_snapshot = (
            database.collection("businesses")
            .document(session.get("businessId", ""))
            .collection("orders")
            .document(session["orderId"])
            .get()
        )
        if order_snapshot.exists:
            order = order_snapshot.to_dict()
            customer = order.get("customerSnapshot") or {}
            details = {
                **details,
                "name": customer.get("name", ""),
                "phoneNumber": customer.get("normalizedPhone", ""),
                "secondaryPhoneNumber": customer.get("normalizedSecondaryPhone", ""),
                "email": customer.get("email", ""),
                "address": order.get("deliveryAddress") or {},
            }
    address = details.get("address") or {}
    account = {}
    if session.get("customerUid"):
        account_snapshot = (
            database.collection("users").document(session["customerUid"]).get()
        )
        account = account_snapshot.to_dict() if account_snapshot.exists else {}
    return {
        "uid": session.get("customerUid"),
        "name": details.get("name") or account.get("displayName") or "Guest customer",
        "phoneNumber": details.get("phoneNumber") or "",
        **({"whatsappNumber": session.get("whatsappNumber") or ""} if session.get("channel") == "whatsapp" else {}),
        "secondaryPhoneNumber": details.get("secondaryPhoneNumber") or "",
        "email": details.get("email") or account.get("email") or "",
        "address": address,
    }


def chat_day():
    return datetime.now(timezone(timedelta(hours=5, minutes=30))).date().isoformat()


def chat_analytics(database, business_id):
    # Project only reporting fields. Opening analytics should not read customer
    # profiles, mark conversations read or synchronise realtime access.
    limit = 300
    query = (database.collection("publicChatSessions")
             .where(filter=FieldFilter("businessId", "==", business_id))
             .order_by("updatedAt", direction="DESCENDING")
             .select(["channel", "hiddenFromSellerInbox", "shoppingMetrics", "shoppingDaily",
                      "listingGaps", "listingGap", "datedListingGaps", "needsSellerAttention"])
             .limit(limit + 1))
    snapshots = list(query.stream())
    rows = []
    for snapshot in snapshots[:limit]:
        data = snapshot.to_dict()
        if data.get("hiddenFromSellerInbox"):
            continue
        channel = data.get("channel")
        rows.append({
            "id": snapshot.id,
            "channel": channel if channel in {"whatsapp", "messenger"} else "website",
            "metrics": data.get("shoppingMetrics"),
            "daily": data.get("shoppingDaily") or {},
            "gaps": data.get("listingGaps") or ([data["listingGap"]] if data.get("listingGap") else []),
            "datedGaps": data.get("datedListingGaps") or [],
            "needsHelp": bool(data.get("needsSellerAttention")),
        })
    return {"today": chat_day(), "sessions": rows, "truncated": len(snapshots) > limit, "limit": limit}


def list_chat_sessions(database, business_id, limit=10, before=None):
    # Keep the paginated conversation query scoped to this business.
    query = (
        database.collection("publicChatSessions")
        .where(filter=FieldFilter("businessId", "==", business_id))
        .order_by("updatedAt", direction="DESCENDING")
    )
    if before:
        cursor = database.collection("publicChatSessions").document(before).get()
        if cursor.exists:
            query = query.start_after(cursor)
    snapshots = list(query.limit(limit + 1).stream())
    has_more = len(snapshots) > limit
    snapshots = snapshots[:limit]
    sessions = []
    for snapshot in snapshots:
        session = serialize_snapshot(snapshot)
        # Keep the Firestore page cursor even when some rows are hidden from the inbox.
        if session.get("hiddenFromSellerInbox"):
            continue
        # Seed private read ownership before the inbox subscribes to this page of chats.
        realtime_access_service.sync_chat_access(snapshot)
        last_message = {}
        if not session.get("lastMessage"):
            # Compatibility for chats created before parent summaries existed.
            legacy_messages, _, _ = _message_rows(snapshot.reference, limit=1)
            if not legacy_messages:
                continue
            last_message = legacy_messages[-1]
        sessions.append(
            {
                "id": snapshot.id,
                "customer": _customer_details(database, session),
                "state": session.get("state", "browsing"),
                "status": session.get("status", "active"),
                "orderId": session.get("orderId"),
                "listingGap": session.get("listingGap"),
                "listingGaps": session.get("listingGaps", []),
                "shoppingMetrics": session.get("shoppingMetrics"),
                "lastMessage": session.get("lastMessage") or last_message.get("message", ""),
                "lastMessageRole": session.get("lastMessageRole") or last_message.get("role", ""),
                "lastMessageAt": session.get("updatedAt") or last_message.get("createdAt"),
                "unreadCount": int(session.get("unreadBySeller") or 0),
                "aiPaused": bool(session.get("aiPaused", False)),
                "channel": session.get("channel", ""),
                "needsSellerAttention": bool(
                    session.get("needsSellerAttention", False)
                ),
            }
        )
    return {
        "sessions": sessions,
        "nextCursor": snapshots[-1].id if has_more and snapshots else None,
        "hasMore": has_more,
    }


def get_chat_messages(database, business_id, session_id, limit=20, before=None):
    reference, session = _session_reference(database, business_id, session_id)
    messages, has_more, next_cursor = _message_rows(reference, limit=limit, before=before)
    return {
        "session": {
            "id": session_id,
            "customer": _customer_details(database, session),
            "orderId": session.get("orderId"),
            "state": session.get("state", "browsing"),
            "status": session.get("status", "active"),
            "aiPaused": bool(session.get("aiPaused", False)),
            "channel": session.get("channel", ""),
            "needsSellerAttention": bool(
                session.get("needsSellerAttention", False)
            ),
        },
        "messages": messages,
        "nextCursor": next_cursor,
        "hasMore": has_more,
    }


def delete_chat_session(database, business_id, session_id):
    """Hide a conversation from the seller inbox until the customer writes again."""
    reference, _session = _session_reference(database, business_id, session_id, include_hidden=True)
    # Keep the session and both message stores available to the storefront.
    reference.update({"hiddenFromSellerInbox": True})
    return {"sessionId": session_id, "deleted": True}


def send_seller_message(database, business_id, session_id, seller_uid, payload):
    try:
        message = required_text(payload.get("message"), "Message", 2000)
    except ValueError as error:
        raise ApiError("validation_error", str(error), 422) from error

    reference, session = _session_reference(database, business_id, session_id)

    # The whole conversation may have been in Sinhala or Tamil, and a human
    # steps in precisely when the question was hard. Handing that customer a
    # sudden English reply is where the language guarantee used to break.
    #
    # This runs whatever the seller typed: if they already wrote in the
    # customer's language it is close to a no-op, and if they typed English in
    # a hurry the customer still reads their own language.
    language = session.get("language", "en")
    if session.get("channel") == "whatsapp":
        from app.services.whatsapp_service import send_whatsapp_seller_message

        # Only record a WhatsApp reply as sent after Meta accepts the seller's exact text.
        send_whatsapp_seller_message(database, business_id, session, message)
        customer_message = message
    elif session.get("channel") == "messenger":
        from app.services.messenger_service import send_messenger_seller_message

        send_messenger_seller_message(database, business_id, session, message)
        customer_message = message
    else:
        customer_message = translate_chat_message(message, language)
    was_translated = customer_message != message

    now_iso = datetime.now(timezone.utc).isoformat()
    msg_data = {
        "role": "seller",
        # What the customer reads.
        "message": customer_message,
        # What the seller typed, so their own inbox shows their words back.
        "sellerMessage": message,
        "metadata": {
            "sellerUid": seller_uid,
            "language": language,
            "translated": was_translated,
        },
        "createdAt": now_iso,
    }

    message_id = None
    rtdb_ref = get_rtdb_reference(f"chatMessages/{session_id}")
    if rtdb_ref is not None:
        try:
            pushed = rtdb_ref.push(msg_data)
            message_id = pushed.key
        except Exception as err:
            current_app.logger.warning("Failed to write seller message to RTDB: %s", err)

    if not message_id:
        # Fallback to Firestore subcollection if RTDB is unavailable
        message_reference = reference.collection("messages").document()
        message_reference.set(
            {
                **msg_data,
                "createdAt": firestore.SERVER_TIMESTAMP,
            }
        )
        message_id = getattr(message_reference, "id", None)
        if not message_id:
            try:
                message_id = message_reference.get().id
            except Exception:
                message_id = "message-id"

    reference.set(
        {
            "lastMessage": customer_message,
            "lastMessageRole": "seller",
            "updatedAt": firestore.SERVER_TIMESTAMP,
        },
        merge=True,
    )

    try:
        act_ref = get_rtdb_reference(f"businessChatActivity/{business_id}")
        if act_ref is not None:
            act_ref.set({
                "lastUpdated": now_iso,
                "sessionId": session_id,
                "lastMessage": str(customer_message or "")[:120],
                "role": "seller",
            })
    except Exception:
        pass

    return {
        "id": message_id,
        **msg_data,
    }


def mark_chat_read(database, business_id, session_id):
    reference, _session = _session_reference(database, business_id, session_id)
    reference.set(
        {
            "unreadBySeller": 0,
            "needsSellerAttention": False,
            "sellerLastReadAt": firestore.SERVER_TIMESTAMP,
        },
        merge=True,
    )
    return {"sessionId": session_id, "unreadCount": 0}


def set_chat_ai_paused(database, business_id, session_id, is_paused):
    """Enable or pause automated replies for one customer conversation."""
    reference, _session = _session_reference(database, business_id, session_id)
    reference.set(
        {
            "aiPaused": bool(is_paused),
            "aiPausedAt": (
                firestore.SERVER_TIMESTAMP if is_paused else None
            ),
            "updatedAt": firestore.SERVER_TIMESTAMP,
        },
        merge=True,
    )
    return {"sessionId": session_id, "aiPaused": bool(is_paused)}
