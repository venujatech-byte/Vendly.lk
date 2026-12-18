"""Check chat and order ownership with the existing offline Firestore adapter."""

from copy import deepcopy
from datetime import datetime, timedelta, timezone

import pytest
from google.api_core.exceptions import PermissionDenied

from app.core.errors import ApiError
from app.services import public_chat_service as chat
from firestore_memory import MemoryFirestore


SESSION = "publicChatSessions/session-a"
ORDER = "businesses/business-a/orders/order-a"
OTHER_TENANT_ORDER = "businesses/business-b/orders/order-a"
REVISION = "businesses/business-a/_cacheVersions/orders"
TOKEN = "synthetic-chat-credential"


@pytest.fixture
def store():
    database = MemoryFirestore()
    database.put(SESSION, {
        "businessId": "business-a",
        "orderId": "order-a",
        "status": "active",
        "tokenHash": chat.token_hash(TOKEN),
        "expiresAt": datetime.now(timezone.utc) + timedelta(hours=1),
    })
    database.put(ORDER, {"orderNumber": "order-a", "customerUid": ""})
    database.put(OTHER_TENANT_ORDER, {"orderNumber": "another-order", "customerUid": ""})
    return database


def claim(store, uid="account-a"):
    return chat.claim_public_chat_session(
        store.client, "session-a", TOKEN, uid, "buyer@example.test",
    )


def test_claim_updates_conversation_order_and_revision_in_one_transaction(store):
    result = claim(store)

    assert result == {"sessionId": "session-a", "claimed": True}
    assert store.documents[SESSION]["customerUid"] == "account-a"
    assert store.documents[ORDER]["customerUid"] == "account-a"
    assert store.documents[ORDER]["customerEmail"] == "buyer@example.test"
    assert store.documents[OTHER_TENANT_ORDER]["customerUid"] == ""
    assert REVISION in store.documents
    assert store.attempts == 1
    assert store.commits == 1
    assert set(next(iter(store.reads.values()))) == {SESSION, ORDER}
    published = chat.realtime_access_service.sync_chat_access.call_args.args[0]
    assert published.to_dict()["customerUid"] == "account-a"


def test_existing_owner_may_repeat_the_same_claim(store):
    claim(store)
    assert claim(store)["claimed"] is True
    assert store.documents[SESSION]["customerUid"] == "account-a"
    assert store.documents[ORDER]["customerUid"] == "account-a"


@pytest.mark.parametrize("already_owned_path", [SESSION, ORDER])
def test_claim_leaves_existing_account_ownership_unchanged(store, already_owned_path):
    store.put(already_owned_path, {
        **store.documents[already_owned_path], "customerUid": "account-b",
    })
    before = deepcopy(store.documents)

    with pytest.raises(ApiError) as rejected:
        claim(store)

    assert rejected.value.code == "chat_session_owner_mismatch"
    assert store.documents == before
    assert store.commits == 0
    chat.realtime_access_service.sync_chat_access.assert_not_called()


def test_claim_without_an_account_leaves_ownership_unassigned(store):
    before = deepcopy(store.documents)

    with pytest.raises(ApiError) as rejected:
        claim(store, uid=None)

    assert rejected.value.status_code == 401
    assert store.documents == before
    chat.realtime_access_service.sync_chat_access.assert_not_called()


def test_failed_commit_does_not_leave_partial_claim(store):
    before = deepcopy(store.documents)

    def deny_commit(_store):
        raise PermissionDenied("Fixture commit unavailable")

    store.before_commit = deny_commit
    with pytest.raises(PermissionDenied):
        claim(store)

    assert store.documents == before
    chat.realtime_access_service.sync_chat_access.assert_not_called()
