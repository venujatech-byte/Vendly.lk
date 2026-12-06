from firebase_admin import firestore
from google.cloud import firestore as google_firestore
from google.cloud.firestore_v1.base_query import FieldFilter

from app.services.ai_service import translate_chat_message


ORDER_STATUS_LABELS = {
    "needs-confirmation": "needs confirmation",
    "confirmed": "confirmed",
    "packed": "packed and ready for dispatch",
    "shipped": "shipped",
    "delivered": "delivered",
    "returned": "returned",
    "cancelled": "cancelled",
}


def notify_seller_attention(
    database,
    session_reference,
    business_id,
    customer_message,
    reason="ai-unanswered",
):
    """Create one open seller-attention notification per conversation."""
    notification_reference = (
        database.collection("businesses")
        .document(business_id)
        .collection("notifications")
        .document()
    )
    transaction = database.transaction()

    @google_firestore.transactional
    def create_in_transaction(current_transaction):
        session_snapshot = session_reference.get(transaction=current_transaction)
        if not session_snapshot.exists:
            return False
        session = session_snapshot.to_dict()
        if session.get("needsSellerAttention"):
            return False

        draft = session.get("customerDraft") or {}
        customer_name = draft.get("name") or "A storefront customer"
        current_transaction.set(
            notification_reference,
            {
                "type": "chat-needs-attention",
                "title": "Customer question needs your help",
                "message": f"{customer_name}: {customer_message[:180]}",
                "chatSessionId": session_reference.id,
                "customerUid": session.get("customerUid"),
                "reason": reason,
                "isRead": False,
                "createdAt": firestore.SERVER_TIMESTAMP,
            },
        )
        current_transaction.set(
            session_reference,
            {
                "needsSellerAttention": True,
                "attentionReason": reason,
                "attentionRequestedAt": firestore.SERVER_TIMESTAMP,
            },
            merge=True,
        )
        return True

    created = create_in_transaction(transaction)
    if created:
        try:
            from app.services.operations_service import push_rtdb_business_notification, get_business_owner_email
            from app.services.email_service import send_notification_email
            from flask import current_app

            notif_data = {
                "id": notification_reference.id,
                "type": "chat-needs-attention",
                "title": "Customer question needs your help",
                "message": f"Customer: {customer_message[:180]}",
                "chatSessionId": session_reference.id,
                "isRead": False,
            }
            push_rtdb_business_notification(business_id, notification_reference.id, notif_data)

            email, name = get_business_owner_email(database, business_id)
            if email:
                frontend_url = current_app.config.get("FRONTEND_PUBLIC_URL", "http://localhost:5173").rstrip("/")
                send_notification_email(
                    recipient_email=email,
                    recipient_name=name or "Vendly Seller",
                    notification_type="chat-needs-attention",
                    title="Customer question needs your help",
                    message=f"A customer asked: {customer_message[:180]}",
                    action_url=f"{frontend_url}/dashboard",
                )
        except Exception:
            pass
    return created


def send_chat_message_to_order_sessions(
    database,
    business_id,
    order_id,
    message,
    metadata,
    session_changes=None,
):
    """Write one automated message into every chat that produced this order.

    Two queries, because a session holds a list of every order it produced AND
    a single `orderId` for its most recent one. The list is the correct source;
    the single field is how sessions written before the list existed are still
    reachable. Deduplicated by document id, since a recent order matches both.
    """
    # Import at call time because the storefront service also uses these event helpers.
    from app.services.public_chat_service import save_chat_message

    session_collection = database.collection("publicChatSessions")
    snapshots = {}

    for snapshot in session_collection.where(
        filter=FieldFilter("orderIds", "array_contains", order_id),
    ).stream():
        snapshots[snapshot.id] = snapshot

    for snapshot in session_collection.where(
        filter=FieldFilter("orderId", "==", order_id),
    ).stream():
        snapshots.setdefault(snapshot.id, snapshot)

    for snapshot in snapshots.values():
        session = snapshot.to_dict()

        if session.get("businessId") != business_id:
            continue

        # The customer reads this one, so it follows the language the rest of
        # the conversation settled on rather than always arriving in English.
        session_message = translate_chat_message(
            message,
            session.get("language", "en"),
        )
        # Use the live chat transport while preserving delivery-review state and metadata.
        save_chat_message(
            snapshot.reference,
            "seller",
            session_message,
            {"automated": True, **metadata},
            session=session,
            session_updates=session_changes,
        )


def send_payment_recorded_chat_message(
    database,
    business_id,
    order_id,
    order,
    paid_amount_minor,
    balance_minor,
):
    """Tell the customer their transfer was received, in their own chat.

    The customer sent a receipt and then heard nothing. Confirming it closes
    the loop they started, and tells them what the courier will still collect.
    """
    order_number = order.get("orderNumber", "your order")

    # Nothing was banked: the order moved to cash on delivery. Announcing a
    # payment of zero would read as a mistake, or worse as a refund.
    if not paid_amount_minor:
        message = (
            f"Order {order_number} has been changed to cash on delivery. "
            f"Please have LKR {balance_minor / 100:,.2f} ready for the courier."
        )
    else:
        message = (
            f"Payment received for order {order_number}: LKR "
            f"{paid_amount_minor / 100:,.2f}."
        )
        message += (
            f" The courier will collect the remaining LKR "
            f"{balance_minor / 100:,.2f} on delivery."
            if balance_minor
            else " Your order is paid in full and nothing is due on delivery."
        )
    send_chat_message_to_order_sessions(
        database,
        business_id,
        order_id,
        message,
        {
            "action": "payment-recorded", "orderId": order_id,
            # A fully paid order or one switched to cash no longer accepts receipts.
            "paymentRequestClosed": not paid_amount_minor or not balance_minor,
        },
    )


def send_order_status_chat_message(database, business_id, order_id, order, status, note=""):
    """Append an automated order update to its originating storefront chat."""
    label = ORDER_STATUS_LABELS.get(status, status.replace("-", " "))
    order_number = order.get("orderNumber", "Your order")
    message = f"Order {order_number} status update: {label}."

    if note:
        message = f"{message} Note: {note}"

    # Delivery is the one moment a review can be asked for: the customer has
    # the item in hand and the chat is already open. Asking here costs nothing
    # and needs no email. The state parks the conversation in the review flow;
    # "skip" leaves it at any step.
    session_changes = None

    if status == "delivered":
        items = order.get("items", [])
        message += (
            " How would you rate it out of 5? Say skip if you would rather not."
            if len(items) < 2
            else " Which item would you like to review? "
            + ", ".join(
                f"{position}. {item.get('productName', 'item')}"
                for position, item in enumerate(items, start=1)
            )
            + ". Say skip if you would rather not."
        )
        session_changes = {
            "state": (
                "collecting-review-rating"
                if len(items) < 2
                else "collecting-review-product"
            ),
            "reviewDraft": {
                "orderId": order_id,
                "productId": items[0].get("productId", "") if items else "",
                "media": [],
            },
        }

    send_chat_message_to_order_sessions(
        database,
        business_id,
        order_id,
        message,
        {"action": "order-status-update", "orderId": order_id, "status": status},
        session_changes,
    )

