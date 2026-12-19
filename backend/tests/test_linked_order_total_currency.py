"""Linked total FX wording must not relabel the amount or reach other payment lanes."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import pytest

from app.services import public_chat_service as service
from app.services.local_order_total import linked_order_total_reply_request
from scripts.replay_lk_storefront import Replay, SESSION_DOC
from test_linked_order_total import PROTECTED, _authorized_order, _secure_read
from test_linked_payment_verification_wording import _begin, _post
from test_meta_read_only_guards import _linked_session, _reply_text, channel_chat  # noqa: F401
from test_whatsapp_pilot import pilot  # noqa: F401


FOREIGN = [
    ("en", "What is my order total in American dollars?", "I can’t quote the order total in that currency or convert it."),
    ("si", "මගේ ඇණවුමේ මුළු මුදල ඇමරිකානු ඩොලර්වලින් කීයද?", "ඉල්ලපු මුදල් ඒකකයෙන්"),
    ("si-Latn", "Mage order eke total eka kiyada, USD walin?", "Oya ahapu currency eken"),
    ("ta", "என் ஆர்டரின் மொத்தத் தொகை எவ்வளவு, அமெரிக்க டாலரில்?", "நீங்கள் கேட்ட நாணயத்தில்"),
]
LOCAL = [
    ("en", "What is my order total in LKR?", "Recorded order total:"),
    ("si", "මගේ ඇණවුමේ මුළු මුදල LKR වලින් කීයද?", "ඇණවුමේ සටහන් වෙලා තියෙන එකතුව:"),
    ("si-Latn", "Mage order eke total eka LKR walin kiyada?", "Order eke record karapu total eka:"),
    ("ta", "என் ஆர்டரின் மொத்தத் தொகை எவ்வளவு, இலங்கை ரூபாயில்?", "ஆர்டரில் பதிவான மொத்தம்:"),
]


@pytest.mark.parametrize(("locale", "question", "expected"), FOREIGN)
@pytest.mark.parametrize("currency", ["LKR", "USD"])
def test_explicit_foreign_request_never_shows_the_recorded_amount_even_if_the_currency_matches(
    locale, question, expected, currency,
):
    assert linked_order_total_reply_request(question) == (locale, False, False)
    reply = _secure_read(question, locale, _authorized_order(currency=currency), seller_currency=currency)
    assert reply.startswith(expected)
    assert "4,750.25" not in reply and "LKR" not in reply and "USD" not in reply


@pytest.mark.parametrize(("locale", "question", "prefix"), LOCAL)
def test_supported_explicit_local_currency_still_requires_both_documented_denominations(locale, question, prefix):
    assert linked_order_total_reply_request(question) == (locale, False, True)
    assert _secure_read(question, locale, _authorized_order(currency="LKR"), seller_currency="LKR") == (
        f"{prefix} LKR 4,750.25."
    )


@pytest.mark.parametrize(("order_currency", "seller_currency"), [("USD", "LKR"), ("LKR", "USD"), ("USD", "USD")])
def test_explicit_lkr_request_cannot_override_non_lkr_order_or_seller(order_currency, seller_currency):
    reply = _secure_read(LOCAL[0][1], "en", _authorized_order(currency=order_currency),
                         seller_currency=seller_currency)
    assert reply == "I can’t confirm the total from this order’s record."


@pytest.mark.parametrize("qualifier", [
    "USD", "U.S. dollars", "United States dollars", "Canadian dollars", "Japanese yen", "EUR",
    "another currency", "a foreign currency", "international currency", "dollars", "rupees", "MXN", "$", "XXX",
])
def test_known_foreign_or_ambiguous_terminal_units_are_local_and_never_inferred(qualifier):
    question = f"What is my order total in {qualifier}?"
    assert linked_order_total_reply_request(question) == ("en", False, False)


@pytest.mark.parametrize("question", [
    "What is my order total in USD and how much do I owe?",
    "How do I pay my order total in USD?",
    "What is the exchange rate for my order total in USD?",
    "What is my order total in LKR or USD?",
    "What is my order total in the app?",
    "What is the return refund for my order in USD?",
    "What is the total for two Trail mugs in LKR?",
    "What is the total for both of my orders in USD?",
    "What is the total for order VD-21345 and VD-21346 in USD?",
    "What is the order total in USD if I add a mug?",
    "Mage order eke balance eka kiyada USD walin?",
    "என் ஆர்டரின் மீதித் தொகை USD-ல் எவ்வளவு?",
    "මේ ඇණවුමේ අත්තිකාරම USD වලින් කීයද?",
])
def test_mixed_and_non_total_utterances_gain_no_new_routing_authority(question):
    assert linked_order_total_reply_request(question) is None


def test_currency_qualified_historical_read_does_not_invent_original_or_sneak_in_foreign_amount():
    current = _secure_read("What was my order total before it was changed in LKR?", "en", _authorized_order())
    assert current == "I can’t confirm the original total from this order’s record. Current recorded total: LKR 4,750.25."
    refused = _secure_read("What was my order total before it was changed in USD?", "en", _authorized_order())
    assert refused == "I can’t quote the order total in that currency or convert it."


def test_unlinked_reference_does_not_reuse_the_current_order_for_a_qualified_total():
    with Replay() as replay:
        _begin(replay, _authorized_order())
        result = _post(replay, "What is the total for order VD-51345 in LKR?")
        assert result["message"] == "I can only check the total for an order linked to this chat."
        assert replay.store.documents[SESSION_DOC]["orderId"] == "own-order"
        assert not replay.domain_attempts and not replay.network_attempts


@pytest.mark.parametrize("currency", ["LKR", "USD"])
def test_signed_qualified_order_total_leaves_active_menu_and_private_order_state_untouched(
    channel_chat, monkeypatch, currency,
):
    channel, store, sent, receive, path = channel_chat
    _linked_session(store, path)
    order_path = "businesses/pilot/orders/owned-current"
    record = _authorized_order(currency=currency)
    store.put(order_path, record)
    conversation, = (name for name in store.documents
                     if name.startswith(f"{channel}Conversations/") and name.count("/") == 1)
    menu = {"existing-order-action": {"text": "payment link"}}
    expires = datetime.now(timezone.utc) + timedelta(minutes=5)
    store.put(conversation, {**store.documents[conversation], "menu": menu, "menuExpiresAt": expires})
    before = deepcopy(store.documents[path])
    deny = Mock(side_effect=AssertionError("A total question is not a seller action"))
    monkeypatch.setattr(service, "notify_seller_attention", deny)
    prompts = LOCAL if currency == "LKR" else FOREIGN
    _, phrase, expected = prompts[2 if channel == "whatsapp" else 3]
    receive("synthetic-qualified-total-request", phrase)
    text = _reply_text(channel, sent)
    if currency == "LKR":
        assert text == f"{expected} LKR 4,750.25."
    else:
        assert text.startswith(expected) and "4,750.25" not in text and "USD" not in text and "LKR" not in text
    assert all(store.documents[path].get(key) == before.get(key) for key in PROTECTED)
    assert store.documents[order_path] == record
    assert store.documents[conversation]["menu"] == menu and store.documents[conversation]["menuExpiresAt"] == expires
    deny.assert_not_called()


@pytest.mark.parametrize("state", ["completed", "browsing"])
@pytest.mark.parametrize("currency", ["LKR", "USD"])
def test_qualified_total_cannot_reset_a_separate_cart_draft_or_state(state, currency):
    cart = [{"variantId": "v-buds", "quantity": 1}]
    with Replay() as replay:
        _begin(replay, _authorized_order(currency="LKR"))
        before = deepcopy(replay.store.documents[SESSION_DOC])
        before.update(cart=cart, state=state, status="completed" if state == "completed" else "active",
                      customerDraft={"name": "Fictional new buyer", "district": "Colombo"},
                      checkoutQuote={"revision": "fictional-stale-quote"},
                      confirmedAmounts={"subtotalMinor": 303000},
                      recentTurns=[{"role": "customer", "text": "Show earbuds", "aiHistoryVersion": 1}])
        replay.store.put(SESSION_DOC, before)
        question = LOCAL[0][1] if currency == "LKR" else FOREIGN[0][1]
        result = _post(replay, question)
        assert (result["action"], result["state"], result["cart"]) == ("show-order-info", state, cart)
        assert result["readOnlyMenu"] is True
        expected = "Recorded order total: LKR 4,750.25." if currency == "LKR" else FOREIGN[0][2]
        assert result["message"] == expected
        assert all(replay.store.documents[SESSION_DOC].get(k) == before.get(k) for k in PROTECTED)
        assert not replay.domain_attempts and not replay.network_attempts


def test_only_the_qualified_form_is_newly_accepted_while_browsing():
    assert linked_order_total_reply_request("What is my order total?", allow_unqualified=False) is None
    assert linked_order_total_reply_request(LOCAL[0][1], allow_unqualified=False) == ("en", False, True)


def test_active_receipt_amount_handling_stays_as_before():
    from unittest.mock import patch

    from test_public_order_payment_read import ORDER

    with Replay() as replay:
        _begin(replay, _authorized_order())
        receipt_draft = {"orderId": "own-order", "orderNumber": ORDER["orderNumber"],
                         "receipt": {"id": "fictional-active-receipt"}}
        replay.store.put(SESSION_DOC, {**replay.store.documents[SESSION_DOC], "paymentReceiptDraft": receipt_draft})
        with patch.object(service, "_answer_chat_receipt_amount", wraps=service._answer_chat_receipt_amount) as receipt:
            result = _post(replay, LOCAL[2][1])
        receipt.assert_called_once()
        assert result.get("readOnlyMenu") is not True
        assert replay.store.documents[SESSION_DOC]["paymentReceiptDraft"] == receipt_draft
