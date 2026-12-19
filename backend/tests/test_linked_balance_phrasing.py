"""Keep ordinary linked balance questions local on the website and Meta."""
from copy import deepcopy
from unittest.mock import Mock, patch

import pytest

from app.services import ai_service
from app.services.public_order_payment_read import asks_order_payment_status
from scripts.replay_lk_storefront import BUSINESS_DOC, Replay, SESSION_DOC
from test_meta_read_only_guards import _linked_session, _orders, _reply_text, _state, channel_chat  # noqa: F401
from test_public_order_payment_read import _fixture
from test_whatsapp_pilot import pilot  # noqa: F401


@pytest.mark.parametrize("text", [
    "How much is left to pay?",
    "  How much   is left to pay. ",
    "How much is left to pay on my order VD-21345?",
    "How much is left to pay for this order?",
    "How much is left to pay for order VD 21345？",
])
def test_whole_turn_linked_balance_phrasing(text):
    assert asks_order_payment_status(text)


@pytest.mark.parametrize("text", [
    "How much is left to pay for free shipping?",
    "How much is left to pay for a new order?",
    "How much is left to pay for shipping only?",
    "How much is left to pay after the refund?",
    "How much is left to pay? Upload my receipt.",
    "How much is left to pay? Can I see the bank details?",
    "How much do I pay for shipping to Gampaha?",
    "How much is left to pay on orders VD-21345 and VD-51345?",
])
def test_nearby_shopper_requests_are_not_linked_balance_reads(text):
    assert not asks_order_payment_status(text)


@pytest.mark.parametrize("text,selected", [
    ("How much is left to pay?", "own"),
    ("How much is left to pay on my order VD-21345?", "own"),
    ("How much is left to pay for order VD-51345?", "unlinked"),
    ("How much is left to pay?", "missing"),
])
def test_website_linked_balance_reads_only_authorized_record(text, selected):
    fixtures = _fixture()
    if selected == "missing":
        fixtures["orders"].pop("own-order")
    expected = ["LKR 1,250.00", "LKR 3,500.25"] if selected == "own" else ["linked to this chat"]
    facts = "The authorized order has recorded amounts." if selected == "own" else "No authorized matching record."
    fixtures["facts"] = {"payment": facts}
    forbidden = ["Unrelated fixture buyer", "LKR 7,420.00", "LKR 6,170.00"]
    if selected != "own":
        forbidden += ["LKR 1,250.00", "LKR 3,500.25"]
    case = {
        "id": "linked-payment-phrase", "locale": "en", "fixture": "synthetic-shop", "intent": "order_payment_read",
        "question": text, "signature": "whole-turn.linked-payment",
        "expect": {"outcome": "order_read_only", "facts": ["payment"], "mutation": "none",
                   "actions": ["show-order-info"], "allText": expected, "noneText": forbidden},
    }
    provider = Mock(side_effect=AssertionError("Linked payment reads must not ask optional AI"))
    with Replay() as replay, patch.object(ai_service, "request_ai_text", provider):
        result = replay.case(case, fixtures)
        assert result["passed"], result
        provider.assert_not_called()
        assert not replay.store.documents[SESSION_DOC].get("recentTurns")
        assert replay.store.documents[SESSION_DOC]["orderId"] == "own-order"
        for order_id, original in fixtures["orders"].items():
            path = f"{BUSINESS_DOC}/orders/{order_id}"
            assert replay.store.documents[path] == original and replay.store.versions[path] == 1


def test_signed_meta_balance_paraphrase_stays_local_without_writes(channel_chat):
    channel, store, sent, receive, session_path = channel_chat
    _linked_session(store, session_path)
    before = _state(store, session_path)
    orders = deepcopy(_orders(store))
    for suffix, question, expected, hidden in (
        ("current", "How much is left to pay?", ("LKR 1,000.00", "LKR 3,550.25"), ("LKR 4,550.25",)),
        ("earlier", "How much is left to pay on my order VD-12002?", ("LKR 6,249.01",), ("LKR 3,550.25",)),
        ("unlinked", "How much is left to pay for order VD-82911?", ("linked to this chat",),
         ("Unrelated Fixture Person", "LKR 9,639.94", "LKR 3,550.25")),
    ):
        sent.reset_mock()
        receive(f"balance-whole-turn-{suffix}", question)
        response = _reply_text(channel, sent)
        assert all(anchor in response for anchor in expected), response
        assert all(value not in response for value in hidden), response
        assert _state(store, session_path) == before
        assert _orders(store) == orders
