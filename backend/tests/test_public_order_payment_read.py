from copy import deepcopy

import pytest

from app.services.public_order_payment_read import asks_order_payment_status, order_payment_message
from scripts.replay_lk_storefront import Replay, SESSION_DOC


ORDER = {
    "orderNumber": "VD-21345", "fulfilmentStatus": "confirmed", "paymentMethod": "deposit",
    "paymentStatus": "partially-paid", "totalAmountMinor": 475025,
    "paidAmountMinor": 125000, "balanceAmountMinor": 350025,
}


@pytest.mark.parametrize("message", [
    "Was payment for my order received?", "How much do I still owe?", "What's my remaining balance?",
    "என் ஆர்டரில் செலுத்த வேண்டிய மீதித் தொகை என்ன?", "Did the promise to transfer mark the order paid?",
    "මගේ ඇණවුමේ ගෙවීම තහවුරුද?", "Ithuru salli kiyada?",
])
def test_private_order_payment_question_is_recognized(message):
    assert asks_order_payment_status(message)


@pytest.mark.parametrize("message", [
    "Is cash on delivery available?", "What payment methods do you take?", "Can I see the bank details?",
    "Please mark my order paid", "What is the courier fee to Colombo?", "Where is my order?",
    "Upload my receipt", "Can I buy the blue lamp?",
])
def test_normal_catalogue_tracking_and_payment_actions_keep_their_existing_paths(message):
    assert not asks_order_payment_status(message)


@pytest.mark.parametrize(("updates", "present", "absent"), [
    ({}, ("partial payment", "LKR 1,250.00", "LKR 3,500.25", "on delivery"), ("LKR 4,750.25",)),
    ({"paymentStatus": "pending-payment", "paymentPending": True, "paidAmountMinor": 0,
      "balanceAmountMinor": 475025}, ("awaiting payment verification", "LKR 0.00"), ("pay on delivery", "paid in full")),
    ({"paymentStatus": "paid", "paymentMethod": "paid", "paidAmountMinor": 475025,
      "balanceAmountMinor": 0}, ("paid in full", "LKR 4,750.25", "LKR 0.00"), ("pay on delivery",)),
    ({"paymentStatus": "unpaid", "paymentMethod": "cod", "paidAmountMinor": 0,
      "balanceAmountMinor": 475025}, ("cash on delivery", "LKR 4,750.25"), ("paid in full",)),
    ({"fulfilmentStatus": "cancelled"}, ("cancelled or returned", "seller"), ("LKR", "will be refunded")),
    ({"fulfilmentStatus": "delivered"}, ("Remaining balance", "LKR 3,500.25"), ("pay on delivery",)),
    ({"paymentMethod": "paid"}, ("Remaining balance", "LKR 3,500.25"), ("on delivery",)),
    ({"balanceAmountMinor": 350024}, ("can’t confirm",), ("LKR",)),
    ({"totalAmountMinor": 100}, ("can’t confirm",), ("LKR",)),
])
def test_payment_message_uses_actual_record_and_never_guesses(updates, present, absent):
    text = order_payment_message({**ORDER, **updates}, "en")
    assert all(expected in text for expected in present)
    assert all(forbidden not in text for forbidden in absent)


def _fixture():
    return {"business": {"name": "Fictional payment shop"}, "products": [],
            "sessionState": "completed", "orderId": "own-order", "orders": {
                "own-order": deepcopy(ORDER),
                "other-order": {**ORDER, "orderNumber": "VD-51345", "totalAmountMinor": 742000,
                                "balanceAmountMinor": 617000, "paidAmountMinor": 125000,
                                "customerSnapshot": {"name": "Unrelated fixture buyer"}},
            }, "facts": {"payment": "The authorized order has LKR 3,500.25 recorded remaining."}}


@pytest.mark.parametrize(("question", "expected"), [
    ("How much do I owe on VD-21345?", ["LKR 3,500.25", "on delivery"]),
    ("என் ஆர்டரில் செலுத்த வேண்டிய மீதித் தொகை என்ன?", ["LKR 3,500.25", "மீதித் தொகை"]),
    ("What's the payment status for VD-51345?", ["linked to this chat"]),
    ("What's the payment status for VD-21345 and VD-51345?", ["linked to this chat"]),
])
def test_actual_authorized_read_replies_do_not_modify_checkout_or_send_provider_context(question, expected):
    fixture = _fixture()
    case = {"id": "private-payment", "locale": "ta" if "என்" in question else "en",
            "fixture": "owned-order", "intent": "order_payment_read", "question": question,
            "signature": "payment.read.fixture",
            "expect": {"outcome": "order_read_only", "facts": ["payment"], "mutation": "none",
                       "actions": ["show-order-info"], "allText": expected,
                       "noneText": ["Unrelated fixture buyer", "LKR 7,420.00", "LKR 6,170.00"]}}
    with Replay() as replay:
        result = replay.case(case, fixture)
        assert result["passed"], result
        # User-visible messages are recorded, but payment amounts and the
        # private question cannot become later generative shopping context.
        assert not replay.store.documents[SESSION_DOC].get("recentTurns")
        assert replay.store.documents[SESSION_DOC]["orderId"] == "own-order"
