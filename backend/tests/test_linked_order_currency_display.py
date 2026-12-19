"""Only money proven to be in Vendly's LKR ledger reaches linked status replies."""
from copy import deepcopy
from unittest.mock import Mock, patch

from google.api_core.exceptions import ServiceUnavailable
import pytest

from app.services import ai_service, public_chat_service as service
from scripts.replay_lk_storefront import BUSINESS_DOC, Replay, SESSION_DOC
from test_linked_payment_verification_wording import _begin, _post
from test_meta_read_only_guards import _linked_session, channel_chat  # noqa: F401
from test_public_order_payment_read import ORDER
from test_whatsapp_pilot import pilot  # noqa: F401


STATUS = "What is the status of my order?"
BALANCE = "What is the remaining balance on my order?"
PROTECTED = ("state", "status", "cart", "customerDraft", "orderId", "orderIds", "paymentReceiptDraft",
             "recentTurns", "replyLocale", "checkoutQuote", "confirmedAmounts", "pendingCancelOrderId")
PRIVATE_PAYLOAD = ("fake-private-account", "fake-private-address")


def _order(**fields):
    return {
        **ORDER, "fulfilmentStatus": "packed", "paymentStatus": "partially-paid",
        "totalAmountMinor": 807061, "paidAmountMinor": 219441, "balanceAmountMinor": 587620,
        "courierSnapshot": {"name": "Fictional regular courier"}, "waybillNumber": "TEST-92631",
        "bankDetails": {"accountNumber": PRIVATE_PAYLOAD[0]}, "deliveryAddress": {"line1": PRIVATE_PAYLOAD[1]},
        **fields,
    }


def _read_currency(phrase, order, *, seller_currency=None):
    with Replay() as replay:
        _begin(replay, order)
        if seller_currency is not None:
            replay.store.put(BUSINESS_DOC, {**replay.store.documents[BUSINESS_DOC], "currency": seller_currency})
        initial = deepcopy(replay.store.documents[SESSION_DOC])
        versions = dict(replay.store.versions)
        doc_type = type(replay.store.client.collection("businesses").document("fictional-store"))
        get = doc_type.get
        reads = []

        def trace(reference, *args, **kwargs):
            if reference.path == BUSINESS_DOC:
                reads.append(kwargs.get("field_paths"))
            return get(reference, *args, **kwargs)

        deny = Mock(side_effect=AssertionError("Existing linked displays do not need any model, catalogue, or seller handoff"))
        with patch.object(doc_type, "get", trace), patch.object(ai_service, "request_ai_text", deny), \
                patch.object(service, "session_catalog", deny), patch.object(service, "notify_seller_attention", deny):
            result = _post(replay, phrase)
        deny.assert_not_called()
        assert (result["action"], result["state"]) == ("show-order-info", "completed")
        assert not any(secret in result["message"] for secret in PRIVATE_PAYLOAD)
        assert all(replay.store.documents[SESSION_DOC].get(key) == initial.get(key) for key in PROTECTED)
        assert all(n == versions.get(path) for path, n in replay.store.versions.items()
                   if path != SESSION_DOC and not path.startswith(SESSION_DOC + "/messages/"))
        assert not replay.domain_attempts and not replay.network_attempts
        return result["message"], reads


@pytest.mark.parametrize(("question", "status"), [
    (STATUS, "has been packed"),
    ("என் ஆர்டரின் நிலை என்ன?", "பொதி செய்யப்பட்டுள்ளது"),
    ("මගේ ඇණවුමේ තත්ත්වය මොකක්ද?", "ඇසුරුම් කරලා තියෙනවා"),
    ("Mage order eka courier ekata dunna da?", "order eka pack karala thiyenawa"),
])
@pytest.mark.parametrize(("order_fields", "seller_currency", "reads"), [
    ({"currency": "USD"}, "LKR", []),
    ({"currency": "LKR"}, "USD", [("currency",)]),
    ({}, "USD", [("currency",)]),
])
def test_status_keeps_fulfilment_courier_and_waybill_but_not_an_unverified_total(
    question, status, order_fields, seller_currency, reads,
):
    text, actual = _read_currency(question, _order(**order_fields), seller_currency=seller_currency)
    assert status in text and "Fictional regular courier" in text and "TEST-92631" in text
    assert "LKR" not in text and "USD" not in text and "8,070.61" not in text
    assert actual == reads


@pytest.mark.parametrize(("fields", "seller_currency"), [({}, None), ({"currency": "LKR"}, "LKR")])
@pytest.mark.parametrize(("question", "expected"), [
    (STATUS, "Your order VD-21345 has been packed. Order total: LKR 8,070.61. "
             "Courier: Fictional regular courier. Waybill number: TEST-92631."),
    (BALANCE, "The seller recorded a partial payment. Recorded payment: LKR 2,194.41. "
              "Remaining balance to pay on delivery: LKR 5,876.20."),
])
def test_valid_lkr_messages_are_unchanged_and_use_one_currency_field_read(fields, seller_currency, question, expected):
    result, reads = _read_currency(question, _order(**fields), seller_currency=seller_currency)
    assert result == expected and reads == [("currency",)]


@pytest.mark.parametrize(("question", "status", "uncertainty"), [
    (BALANCE, "recorded a partial payment", "can’t confirm the currency"),
    ("මගේ ඇණවුමේ ගෙවන්න ඉතිරි මුදල කීයද?", "මුදලෙන් කොටසක් ලැබුණු", "මුදල් ඒකකය තහවුරු කරන්න බැරි"),
    ("என் ஆர்டரில் செலுத்த வேண்டிய மீதித் தொகை என்ன?", "பகுதிப் பணம் கிடைத்ததாக", "நாணயத்தை உறுதிசெய்ய முடியவில்லை"),
])
def test_balance_keeps_ledger_status_without_reinterpreting_the_paid_or_owed_values(question, status, uncertainty):
    reply, reads = _read_currency(question, _order(currency="LKR"), seller_currency="USD")
    assert status in reply and uncertainty in reply
    assert all(label not in reply for label in ("LKR", "USD", "2,194.41", "5,876.20"))
    assert reads == [("currency",)]


def test_pending_order_never_formats_a_fake_lkr_zero():
    order = _order(fulfilmentStatus="needs-confirmation", paymentStatus="pending-payment",
                   paidAmountMinor=0, balanceAmountMinor=807061, currency="USD")
    reply, reads = _read_currency(BALANCE, order, seller_currency="LKR")
    assert reply == ("The order is awaiting payment verification by the seller. "
                     "I can’t confirm the currency on this order, so I can’t give an amount.")
    assert reads == []


@pytest.mark.parametrize(("question", "fields", "expected"), [
    ("Has the seller verified my payment?", {}, "That status alone doesn’t show whether this payment was separately verified."),
    ("Which payment method did I choose for this order?", {"paymentMethod": "cod"},
     "The order lists cash on delivery (COD)."),
    ("What is my order total in USD?", {}, "I can’t quote the order total in that currency or convert it."),
    (BALANCE, {"fulfilmentStatus": "cancelled"}, "This order is cancelled or returned."),
    (BALANCE, {"paidAmountMinor": "not-an-int"}, "I can’t confirm the balance from this order’s payment record."),
    (STATUS, {"totalAmountMinor": True}, "Your order VD-21345 has been packed."),
])
def test_non_amount_paths_and_invalid_ledgers_do_not_read_seller_currency(question, fields, expected):
    reply, reads = _read_currency(question, _order(**fields), seller_currency="USD")
    assert expected in reply and reads == []
    assert " LKR " not in reply


@pytest.mark.parametrize(("question", "wording"), [
    (STATUS, "has been packed"),
    (BALANCE, "The seller recorded a partial payment. I can’t confirm the currency on this order"),
])
def test_failed_denomination_read_does_not_hide_successfully_read_order_status(question, wording):
    with Replay() as replay:
        _begin(replay, _order(currency="LKR"))
        doc_type = type(replay.store.client.collection("businesses").document("fictional-store"))
        get = doc_type.get

        def cannot_read_currency(reference, *args, **kwargs):
            if reference.path == BUSINESS_DOC:
                assert kwargs.get("field_paths") == ("currency",)
                raise ServiceUnavailable("synthetic seller currency backend failure")
            return get(reference, *args, **kwargs)

        with patch.object(doc_type, "get", cannot_read_currency):
            result = _post(replay, question)
        assert result["action"] == "show-order-info"
        assert wording in result["message"] and "LKR" not in result["message"]
        assert not replay.domain_attempts and not replay.network_attempts


def test_secondary_owned_order_status_uses_that_orders_provenance_not_the_latest_orders_currency():
    with Replay() as replay:
        _begin(replay, _order(currency="LKR"))
        previous_id = "fictional-previous"
        replay.store.put(f"{BUSINESS_DOC}/orders/{previous_id}",
                         _order(orderNumber="VD-21791", fulfilmentStatus="delivered", currency="USD"))
        replay.store.put(SESSION_DOC, {**replay.store.documents[SESSION_DOC], "orderIds": ["own-order", previous_id]})
        result = _post(replay, "Can you pull up VD-21791?")
        assert result["action"] == "show-order-info"
        assert "VD-21791 is marked as delivered" in result["message"]
        assert "LKR" not in result["message"] and "8,070.61" not in result["message"]
        assert replay.store.documents[SESSION_DOC]["orderId"] == "own-order"
        assert not replay.domain_attempts and not replay.network_attempts


@pytest.mark.parametrize(("question", "markers"), [
    (STATUS, ("has been packed",)),
    ("என் ஆர்டரில் செலுத்த வேண்டிய மீதித் தொகை என்ன?", ("பகுதிப் பணம் கிடைத்ததாக", "நாணயத்தை உறுதிசெய்ய முடியவில்லை")),
])
def test_ordinary_signed_channels_do_not_label_an_explicit_conflict_as_lkr(channel_chat, monkeypatch, question, markers):
    channel, store, sent, receive, path = channel_chat
    _linked_session(store, path)
    shop = "businesses/pilot"
    order_path = f"{shop}/orders/owned-current"
    if channel == "whatsapp":
        store.put(shop, {**store.documents[shop], "currency": "LKR"})
        order = _order(currency="USD", orderNumber="VD-12001")
    else:
        store.put(shop, {**store.documents[shop], "currency": "USD"})
        order = _order(orderNumber="VD-12001")
    store.put(order_path, order)
    before = deepcopy(store.documents[path])
    notifier = Mock(side_effect=AssertionError("Read-only does not notify a seller"))
    monkeypatch.setattr(service, "notify_seller_attention", notifier)
    receive("synthetic-currency-status-check", question)
    sent.assert_called_once()
    response = sent.call_args.kwargs["json"]
    if channel == "whatsapp":
        text = response.get("text", {}).get("body") or response["interactive"]["body"]["text"]
    else:
        text = response["message"]["text"]
    assert all(phrase in text for phrase in markers)
    assert not any(x in text for x in (*PRIVATE_PAYLOAD, "LKR", "USD", "8,070.61", "2,194.41", "5,876.20"))
    assert store.documents[order_path] == order
    assert all(store.documents[path].get(key) == before.get(key) for key in PROTECTED)
    notifier.assert_not_called()
