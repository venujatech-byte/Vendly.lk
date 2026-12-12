"""Scan a single shop for consented, one-time alerts. Defaults to dry run."""
import argparse
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from google.cloud.firestore_v1.base_query import FieldFilter

from app import create_app
from app.core.errors import ApiError
from app.core.firebase import get_firestore_client
from app.services.messenger_service import send_messenger_seller_message
from app.services.public_catalog_service import public_product
from app.services.public_chat_service import (
    availability_match, claim_availability_alert, conversation_text, money_text, save_chat_message,
)
from app.services.whatsapp_service import send_whatsapp_seller_message


def process_alert(database, snapshot, business_id, *, send=False):
    session = snapshot.to_dict()
    watch = session.get("availabilityWatch") or {}
    channel = session.get("channel") or "website"
    now = datetime.now(timezone.utc)
    if (session.get("businessId") != business_id or not watch.get("proactive")
            or watch.get("expiresAt", now) <= now or session.get("aiPaused")
            or session.get("state") != "browsing" or session.get("status") != "active"):
        return "skipped"
    senders = {"whatsapp": send_whatsapp_seller_message, "messenger": send_messenger_seller_message}
    if channel in senders:
        last = session.get(channel + "LastInboundAt")
        if not last or last <= now - timedelta(hours=24):
            return "deferred"
    elif channel != "website" or session.get("expiresAt", now) <= now:
        return "deferred"
    shop = database.collection("businesses").document(business_id)
    if (shop.get().to_dict() or {}).get("status") != "active":
        return "skipped"
    products = shop.collection("products").where(filter=FieldFilter("status", "==", "active")).stream()
    item = availability_match(watch, [public_product({**doc.to_dict(), "id": doc.id}) for doc in products])
    if not item:
        return "waiting"
    if not send:
        return "eligible"
    if not claim_availability_alert(database, snapshot.reference, watch):
        return "skipped"
    text = conversation_text("stock-found", watch["language"], product=item["name"],
                             price=money_text(item["sellingPriceMinor"]))
    if channel in senders:
        try:
            senders[channel](database, business_id, session, text)
        except ApiError:
            # A provider timeout may have delivered the message. Never retry blindly.
            snapshot.reference.update({"needsSellerAttention": True, "attentionReason": "stock-alert-unconfirmed"})
            return "unconfirmed"
    save_chat_message(snapshot.reference, "assistant", text, remember_for_ai=False)
    return "sent"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("business_id")
    parser.add_argument("--send", action="store_true")
    args = parser.parse_args()
    if not args.business_id or "/" in args.business_id:
        parser.error("Invalid shop ID")
    with create_app().app_context():
        database = get_firestore_client()
        sessions = database.collection("publicChatSessions").where(
            filter=FieldFilter("businessId", "==", args.business_id)
        ).where(filter=FieldFilter("availabilityWatch.proactive", "==", True))
        counts = {}
        for snapshot in sessions.stream():
            status = process_alert(database, snapshot, args.business_id, send=args.send)
            counts[status] = counts.get(status, 0) + 1
        print(counts)


if __name__ == "__main__":
    main()
