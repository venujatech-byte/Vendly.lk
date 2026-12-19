"""Read a linked, stored total without exposing adjacent payment/order fields."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, patch

import pytest

from app.services import ai_service, order_service
from app.services import public_chat_service as service
from app.services.local_order_total import linked_order_total_request
from scripts.replay_lk_storefront import BUSINESS_DOC, Replay, SESSION_DOC
from test_guest_checkout_courier_availability import (  # noqa: F401
    BUSINESS, SHOP, business_state, checkout, place_form, say,
)
from test_linked_payment_verification_wording import _begin, _post
from test_meta_read_only_guards import _linked_session, _reply_text, channel_chat  # noqa: F401
from test_public_order_payment_read import ORDER
from test_whatsapp_pilot import pilot  # noqa: F401


ORDINARY = [
    ("en", "What is my order total?", "Recorded order total:"),
    ("si", "මගේ ඇණවුමේ මුළු මුදල කීයද?", "ඇණවුමේ සටහන් වෙලා තියෙන එකතුව:"),
    ("si-Latn", "Mage order eke total eka kiyada?", "Order eke record karapu total eka:"),
    ("ta", "என் ஆர்டரின் மொத்தத் தொகை எவ்வளவு?", "ஆர்டரில் பதிவான மொத்தம்:"),
]
HISTORICAL = [
    ("en", "What was my order total before it was changed?", "can’t confirm the original total", "Current recorded total:"),
    ("si", "මගේ ඇණවුමේ මුල් එකතුව කීයද?", "මුල් එකතුව වාර්තාවෙන් තහවුරු කරන්න බැහැ", "දැනට සටහන් වෙලා තියෙන එකතුව:"),
    ("si-Latn", "Mage order eke original total eka kiyada?", "original total eka record eken thahawuru karanna ba",
     "Dan record eke thiyena total eka:"),
    ("ta", "என் ஆர்டரின் அசல் மொத்தம் என்ன?", "அசல் மொத்தத்தைப் பதிவிலிருந்து உறுதிசெய்ய முடியவில்லை",
     "தற்போது பதிவாகியுள்ள மொத்தம்:"),
]
EXCLUSIONS = [
    ("en", "What is the total for this order, not the deposit?"),
    ("si", "මේ ඇණවුමේ මුළු එකතුව කීයද, ඉතිරි මුදල නෙවෙයි?"),
    ("si-Latn", "Mage order eke full total eka kiyada, deposit eka nemei?"),
    ("ta", "இந்த ஆர்டரின் மொத்தம் எவ்வளவு, முன்பணம் அல்ல?"),
]
PROTECTED = ("state", "status", "cart", "customerDraft", "orderId", "orderIds", "paymentReceiptDraft",
             "recentTurns", "replyLocale", "checkoutQuote", "confirmedAmounts", "pendingCancelOrderId")
NOT_REPLY = ("LKR 1,250.00", "LKR 3,500.25", "fixture-account-name", "fixture-account-number",
             "fixture-courier-name", "fixture-waybill-ref", "payment link", "payment instructions", "pay now")
NO_INTENT = {"order", "paymentRequest", "suggestions", "offerSeller", "checkout"}
DEFAULT = object()


def _authorized_order(**fields):
    return {**ORDER, "bankDetails": {"accountName": "fixture-account-name", "accountNumber": "fixture-account-number"},
            "courierSnapshot": {"name": "fixture-courier-name"}, "waybillNumber": "fixture-waybill-ref", **fields}


def _secure_read(phrase, locale, order, *, seller_currency=DEFAULT, missing_seller=False):
    with Replay() as replay:
        _begin(replay, order)
        before = deepcopy(replay.store.documents[SESSION_DOC])
        before["recentTurns"] = [{"role": "customer", "text": "Any hats?", "aiHistoryVersion": 1}]
        before["cart"] = [{"variantId": "fictional-cart-item", "quantity": 2}]
        before["customerDraft"] = {"deliveryNote": "Fictional draft to retain"}
        replay.store.put(SESSION_DOC, before)
        if missing_seller:
            replay.store.client.collection("businesses").document(before["businessId"]).delete()
        elif seller_currency is not DEFAULT:
            replay.store.put(BUSINESS_DOC, {**replay.store.documents[BUSINESS_DOC], "currency": seller_currency})
        versions = dict(replay.store.versions)
        deny = Mock(side_effect=AssertionError("A recorded order total needs no model, catalogue, or handoff"))
        with patch.object(ai_service, "request_ai_text", deny), patch.object(service, "session_catalog", deny), \
                patch.object(service, "notify_seller_attention", deny):
            result = _post(replay, phrase)
        deny.assert_not_called()
        assert (result["action"], result["state"], result["language"]) == (
            "show-order-info", "completed", "si" if locale == "si-Latn" else locale)
        assert result["readOnlyMenu"] is True and not NO_INTENT & result.keys()
        assert all(text not in result["message"] for text in NOT_REPLY)
        assert all(replay.store.documents[SESSION_DOC].get(key) == before.get(key) for key in PROTECTED)
        writes = {p for p, n in replay.store.versions.items() if n != versions.get(p)}
        messages = {p for p in writes if p.startswith(SESSION_DOC + "/messages/")}
        assert len(messages) == 2 and not writes - messages - {SESSION_DOC}
        assert not replay.domain_attempts and not replay.network_attempts
        return result["message"]


@pytest.mark.parametrize(("locale", "phrase", "start"), ORDINARY)
def test_total_routes_before_balance_or_order_status_without_other_private_details(locale, phrase, start):
    assert linked_order_total_request(phrase) == (locale, False)
    assert _secure_read(phrase, locale, _authorized_order()) == f"{start} LKR 4,750.25."


@pytest.mark.parametrize(("locale", "phrase", "unknown", "current"), HISTORICAL)
def test_no_historical_amount_is_invented(locale, phrase, unknown, current):
    assert linked_order_total_request(phrase) == (locale, True)
    reply = _secure_read(phrase, locale, _authorized_order())
    assert unknown in reply and reply.endswith(f"{current} LKR 4,750.25.")


@pytest.mark.parametrize(("locale", "phrase"), EXCLUSIONS)
def test_explicit_deposit_balance_exclusions_still_give_total(locale, phrase):
    assert linked_order_total_request(phrase) == (locale, False)
    assert " LKR 4,750.25." in _secure_read(phrase, locale, _authorized_order())


@pytest.mark.parametrize("question", [
    "What is the remaining balance on my order?", "What deposit does this order need?",
    "How do I pay the order total?", "What is the total for two Trail mugs?",
    "What is my order total and will it be refunded?", "What is my order total and send me the payment link?",
    "What is the total after I add two mugs to my order?", "Please charge my order total.",
    "What is my order total in USD?", "What are the totals for my orders VD-21345 and VD-21346?",
    "Calculate the total for both orders", "What is the total for my cart?",
    "How much of my order total did I pay?", "What is the shipping fee on my order?",
    "මගේ ඇණවුමට ගෙවන්න ඉතිරි මුදල කීයද?", "Mage order eke deposit eka kiyada?",
    "என் ஆர்டரின் மீதித் தொகை என்ன?",
])
def test_every_other_amount_or_mutation_stays_out_of_this_reader(question):
    assert linked_order_total_request(question) is None


@pytest.mark.parametrize("minor", [None, True, -1, 475025.0, "475025"])
def test_non_integer_or_negative_totals_are_not_printed(minor):
    reply = _secure_read(ORDINARY[0][1], "en", _authorized_order(totalAmountMinor=minor))
    assert reply == "I can’t confirm the total from this order’s record."


@pytest.mark.parametrize(("minor", "expected"), [(0, "LKR 0.00"), (9007199254740993, "LKR 90,071,992,547,409.93")])
def test_exact_decimal_rendering_at_zero_and_above_float_precision(minor, expected):
    assert _secure_read(ORDINARY[0][1], "en", _authorized_order(totalAmountMinor=minor)).endswith(f"{expected}.")


@pytest.mark.parametrize(("order_currency", "seller_currency", "missing_seller"), [
    (DEFAULT, "USD", False), ("LKR", "USD", False), ("USD", "LKR", False),
    (None, "LKR", False), ("LKR", None, False), (DEFAULT, DEFAULT, True),
])
def test_conflicting_or_unconfirmed_seller_or_order_denomination_is_not_assumed(order_currency, seller_currency, missing_seller):
    order = _authorized_order(**({} if order_currency is DEFAULT else {"currency": order_currency}))
    reply = _secure_read(ORDINARY[0][1], "en", order, seller_currency=seller_currency, missing_seller=missing_seller)
    assert reply == "I can’t confirm the total from this order’s record."


def test_an_explicit_conflict_also_omits_an_untrustworthy_current_comparison():
    reply = _secure_read(HISTORICAL[0][1], "en", _authorized_order(currency="USD"))
    assert reply == "I can’t confirm the original total from this order’s record."


def test_cancelled_order_total_is_a_recorded_amount_not_a_debt_or_refund():
    reply = _secure_read(ORDINARY[0][1], "en", _authorized_order(fulfilmentStatus="cancelled"))
    assert reply == "Recorded order total: LKR 4,750.25."


def test_linked_older_exact_reference_not_latest_and_explicit_reply_language():
    with Replay() as replay:
        _begin(replay, _authorized_order())
        other = "owned-previous"
        replay.store.put(f"{BUSINESS_DOC}/orders/{other}",
                         _authorized_order(orderNumber="VD-21791", totalAmountMinor=615099))
        replay.store.put(SESSION_DOC, {**replay.store.documents[SESSION_DOC], "orderIds": ["own-order", other]})
        result = _post(replay, "What is the total for order VD-21791? Reply in Tamil.")
        assert (result["language"], result["message"]) == ("ta", "ஆர்டரில் பதிவான மொத்தம்: LKR 6,150.99.")
        assert replay.store.documents[SESSION_DOC]["orderId"] == "own-order"


def test_unknown_order_reference_cannot_be_substituted_with_the_current_order_total():
    with Replay() as replay:
        _begin(replay, _authorized_order())
        result = _post(replay, "What is the total for order VD-51345?")
        assert result["message"] == "I can only check the total for an order linked to this chat."
        assert replay.store.documents[SESSION_DOC]["orderId"] == "own-order"
        assert not replay.domain_attempts and not replay.network_attempts


def test_existing_balance_method_and_receipt_routes_stay_separate_with_their_current_state():
    with Replay() as replay:
        _begin(replay, _authorized_order(paymentMethod="cod"))
        balance = _post(replay, "What is the remaining balance on my order?")
        assert "LKR 3,500.25" in balance["message"] and "LKR 4,750.25" not in balance["message"]
        method = _post(replay, "Which payment method did I choose for this order?")
        assert method["message"] == "The order lists cash on delivery (COD)."
        receipt_draft = {"orderId": "own-order", "orderNumber": ORDER["orderNumber"],
                         "receipt": {"id": "fictional-receipt-for-test"}}
        replay.store.put(SESSION_DOC, {**replay.store.documents[SESSION_DOC], "paymentReceiptDraft": receipt_draft})
        with patch.object(service, "_answer_chat_receipt_amount", wraps=service._answer_chat_receipt_amount) as receipt:
            result = _post(replay, ORDINARY[2][1])
        receipt.assert_called_once()
        assert result.get("readOnlyMenu") is not True
        assert replay.store.documents[SESSION_DOC]["paymentReceiptDraft"] == receipt_draft
        assert not replay.domain_attempts


def test_actual_checkout_total_and_later_item_merge_never_present_current_as_earlier(checkout):
    client, store, variant, courier, _ = checkout
    placed = place_form(client, variant, courierId=courier, paymentMethod="cod")
    assert placed.status_code == 201
    order_id = placed.get_json()["order"]["id"]
    path = f"{BUSINESS}/orders/{order_id}"
    assert store.documents[path]["totalAmountMinor"] == 27662 and "currency" not in store.documents[path]
    code, response = say(client, ORDINARY[0][1])
    assert code == 200 and response["message"] == "Recorded order total: LKR 276.62."
    order_service.add_items_to_order(store.client, SHOP, order_id, "fictional-seller",
                                     [{"variantId": variant, "quantity": 1}])
    assert store.documents[path]["totalAmountMinor"] == 35213
    before = business_state(store)
    code, response = say(client, HISTORICAL[0][1])
    assert code == 200 and response["message"] == (
        "I can’t confirm the original total from this order’s record. Current recorded total: LKR 352.13.")
    assert business_state(store) == before


def test_signed_meta_total_keeps_existing_menu_and_omits_balance_fulfilment_and_payment_actions(channel_chat, monkeypatch):
    channel, store, sent, receive, path = channel_chat
    _linked_session(store, path)
    order_path = "businesses/pilot/orders/owned-current"
    order = _authorized_order()
    store.put(order_path, order)
    conversation, = (name for name in store.documents
                     if name.startswith(f"{channel}Conversations/") and name.count("/") == 1)
    menu = {"existing-order-action": {"text": "payment link"}}
    expires = datetime.now(timezone.utc) + timedelta(minutes=5)
    store.put(conversation, {**store.documents[conversation], "menu": menu, "menuExpiresAt": expires})
    before = deepcopy(store.documents[path])
    denied = Mock(side_effect=AssertionError("This question is not a seller action"))
    monkeypatch.setattr(service, "notify_seller_attention", denied)
    _, phrase, prefix = ORDINARY[2 if channel == "whatsapp" else 3]
    receive("synthetic-linked-order-total-request", phrase)
    assert _reply_text(channel, sent) == f"{prefix} LKR 4,750.25."
    assert all(store.documents[path].get(key) == before.get(key) for key in PROTECTED)
    assert store.documents[order_path] == order
    assert store.documents[conversation]["menu"] == menu and store.documents[conversation]["menuExpiresAt"] == expires
    denied.assert_not_called()
