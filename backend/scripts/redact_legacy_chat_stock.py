"""Remove exact inventory counts from saved chat history without deleting messages."""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from firebase_admin import firestore

from app.core.config import Settings
from app.core.firebase import get_firestore_client, get_rtdb_reference, initialize_firebase
from app.services.public_catalog_service import customer_catalogue

PAGE_SIZE = 100


def redact_realtime(root, apply=False):
    # Include histories even when the original Firestore session has expired.
    count = 0
    for session_id in root.get(shallow=True) or {}:
        thread = root.child(session_id)
        cursor = None
        while True:
            query = thread.order_by_key()
            if cursor is not None:
                query = query.start_at(cursor)
            page = query.limit_to_first(PAGE_SIZE + 1).get() or {}
            for key, message in page.items():
                if key == cursor or not isinstance(message, dict):
                    continue
                if customer_catalogue(message) != message:
                    if apply:
                        thread.child(key).transaction(customer_catalogue)
                    count += 1
            if len(page) <= PAGE_SIZE:
                break
            cursor = next(reversed(page))
    return count


def redact_firestore(database, apply=False):
    # Firestore also keeps messages that were saved during an RTDB outage.
    count = 0
    query = database.collection_group("messages").order_by("__name__").limit(PAGE_SIZE)
    while True:
        page = list(query.stream())
        for snapshot in page:
            parent = snapshot.reference.parent.parent
            if parent is None or parent.parent.id != "publicChatSessions":
                continue
            original = snapshot.to_dict()
            updated = customer_catalogue(original)
            if updated != original:
                if apply:
                    changes = {key: value for key, value in updated.items() if key not in original or original[key] != value}
                    changes.update({key: firestore.DELETE_FIELD for key in original.keys() - updated.keys()})
                    snapshot.reference.update(changes, option=database.write_option(last_update_time=snapshot.update_time))
                count += 1
        if len(page) < PAGE_SIZE:
            return count
        query = query.start_after(page[-1])


def main():
    # Require an explicit project and database so the operator can verify the target.
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True)
    parser.add_argument("--database-url", required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    settings = Settings.from_environment()
    if settings.firebase_project_id != args.project or settings.firebase_database_url != args.database_url:
        parser.error("The requested project and database must match the configured Firebase targets.")
    try:
        initialize_firebase(settings)
        root = get_rtdb_reference("chatMessages")
        if root is None:
            raise RuntimeError("Realtime Database is not configured.")
        counts = {
            "realtimeMessages": redact_realtime(root, apply=args.apply),
            "firestoreMessages": redact_firestore(get_firestore_client(), apply=args.apply),
        }
    except Exception:
        print("History cleanup stopped. Rerun the dry run to check what remains.", file=sys.stderr)
        return 1
    print(json.dumps({"mode": "apply" if args.apply else "dry-run", **counts}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
