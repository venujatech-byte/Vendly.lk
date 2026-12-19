"""Recognize the Tamil cash conjunction only in public split-tender timing."""

import pytest

from app.services import public_chat_service as service
from app.services.refund_policy_reply import refund_policy_topic
from test_refund_policy_reply import ask_refund
from test_scoped_listing_price import ask_store


TIMING = "Split-tender refunds may take up to 9 calendar days after seller approval."
OTHER = "The shop lists no pickup window. An unused product may be returned within four days."
TAMIL = "ஒரு பகுதி ரொக்கமும் மற்ற பகுதி அட்டையுமாகச் செலுத்தினால் பணத்தைத் திருப்பித் தர எப்போது முடியும்?"


@pytest.mark.parametrize("question", [
    TAMIL,
    "ஒரு பகுதியை ரொக்கமாகவும், மீதியை அட்டையிலும் செலுத்தினால், பணத்தைத் திருப்பித் தர எப்போது முடியும்?",
    "ஒரு பகுதி ரொக்கத்திலும் மற்ற பகுதி அட்டையிலும் செலுத்தப்பட்டது. பணம் திரும்ப எப்போது கிடைக்கும்? Refund நேரம் குறிப்பிட்டுள்ளதா?",
])
def test_tamil_cash_conjunction_identifies_split_tender_and_can_say_unknown(ask_refund, question):
    assert refund_policy_topic(question) == "split-timing"
    body = ask_refund("counter-no-timing", question, OTHER)
    assert body["language"] == "ta" and "உறுதிப்படுத்த முடியவில்லை" in body["message"]
    assert "four days" not in body["message"] and "9 calendar days" not in body["message"]


@pytest.mark.parametrize("question,language", [
    ("How long can a refund take if I paid partly in cash and partly by card?", "en"),
    ("කොටසක් කාඩ් එකෙන් සහ කොටසක් මුදලින් ගෙව්වා නම් refund එකට දවස් කීයක් යනවද?", "si"),
    ("Card tikak cash tikak payment kale. Refund timing eke dawas kochchara yanawada?", "si"),
    (TAMIL, "ta"),
])
def test_exact_published_timing_keeps_calendar_days_and_approval_condition(ask_refund, question, language):
    answer = ask_refund("north-counter", question, TIMING)
    assert answer["language"] == language and TIMING in answer["message"]
    assert "guaranteed" not in answer["message"] and "your refund is approved" not in answer["message"]


def test_second_merchant_does_not_inherit_a_split_tender_timeline(ask_refund):
    confirmed = ask_refund("east-counter", TAMIL, TIMING)
    missing = ask_refund("west-counter", TAMIL, OTHER)
    assert TIMING in confirmed["message"]
    assert "9 calendar days" not in missing["message"] and "உறுதிப்படுத்த முடியவில்லை" in missing["message"]


@pytest.mark.parametrize("question", [
    "அட்டையால் மட்டும் செலுத்தினேன், ரொக்கமும் செலுத்தவில்லை. பணத்தைத் திருப்பித் தர எப்போது முடியும்?",
    "ஒரு பகுதி ரொக்கமும் செலுத்தினால், பணத்தைத் திருப்பித் தர எப்போது முடியும்?",
    "ஒரு பகுதி ரொக்கமும் மற்ற பகுதி அட்டையுமாகச் செலுத்தினேன். இப்போது என் refund status என்ன?",
])
def test_tamil_cash_form_is_not_an_unconditional_split_tender_cue(question):
    assert refund_policy_topic(question) != "split-timing"


def test_real_linked_order_does_not_enter_the_unlinked_refund_policy(ask_store, monkeypatch):
    def unexpected(*_args, **_kwargs):
        pytest.fail("A genuine named linked status question should not enter split-tender policy advice")

    monkeypatch.setattr(service, "refund_policy_topic", unexpected)
    body, session = ask_store("plains", "What happened to order VD-81815? Has it been delivered?",
                              state="completed", orderId="order-here", orderIds=["order-here"])
    assert "delivered" in body["message"].casefold() and session["orderId"] == "order-here"
