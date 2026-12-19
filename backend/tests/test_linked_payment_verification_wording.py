"""Seller-record verification questions use local wording, not new payment actions."""

from copy import deepcopy
from unittest.mock import Mock, patch

import pytest

from app.services import ai_service, public_chat_service as service
from app.services.public_order_payment_read import order_payment_message, payment_verification_locale
from scripts.replay_lk_storefront import Replay, SESSION_DOC, SESSION_ID, SESSION_TOKEN
from test_meta_read_only_guards import _linked_session, _reply_text, channel_chat  # noqa: F401
from test_public_order_payment_read import _fixture, ORDER
from test_whatsapp_pilot import pilot  # noqa: F401


_REQUESTS = [
    ("Has the seller verified my bank transfer?", "en", "awaiting payment verification", "paid in full", "partial payment"),
    ("මගේ බැංකු ගෙවීම කඩෙන් තහවුරු කරලාද?", "si", "තවම තහවුරු කරලා නැහැ", "සම්පූර්ණ මුදල ගෙවා", "මුදලෙන් කොටසක් ලැබුණු"),
    ("Mage bank transfer eka seller verify karalada?", "si-Latn", "thawama confirm karala na", "sampurna mudala gewapu",
     "Salli walin kotasak labuna"),
    ("என் வங்கி பரிமாற்றத்தை விற்பனையாளர் சரிபார்த்தாரா?", "ta", "இன்னும் உறுதிப்படுத்தவில்லை", "முழுத் தொகையும் செலுத்தப்பட்டதாக",
     "பகுதிப் பணம் கிடைத்ததாக"),
]
_TOTAL = ORDER["totalAmountMinor"]


def canonical(status):
    paid = {"pending-payment": 0, "paid": _TOTAL, "partially-paid": 125000}[status]
    return {**ORDER, "paymentMethod": "deposit" if status == "partially-paid" else "paid",
            "fulfilmentStatus": "needs-confirmation" if status == "pending-payment" else "confirmed",
            "paymentStatus": status, "paymentPending": status == "pending-payment",
            "totalAmountMinor": _TOTAL, "paidAmountMinor": paid, "balanceAmountMinor": _TOTAL - paid}


def _begin(replay, order):
    fixture = _fixture()
    fixture["orders"]["own-order"] = order
    original = {"id": "seed", "locale": "en", "intent": "linked_payment", "fixture": "fictional",
                "question": "How much do I still owe?",
                "expect": {"outcome": "order_read_only", "facts": [], "mutation": "none"}}
    assert replay.case(original, fixture)["http"] == 200


def _post(replay, question):
    response = replay.client.post(f"/api/v1/public/chat/sessions/{SESSION_ID}/messages",
        headers={"X-Chat-Session-Token": SESSION_TOKEN}, json={"message": question})
    assert response.status_code == 200 and response.headers.get("Cache-Control") == "no-store"
    return response.get_json()


def _wording(reply, expected):
    assert expected in reply
    assert not any(token in reply for token in ("LKR", "bank account", "payment link", "20 minutes", "uploaded",
                                               "will contact", "will verify"))


@pytest.mark.parametrize(("question", "locale", "pending", "paid", "partial"), _REQUESTS)
@pytest.mark.parametrize("status", ["pending-payment", "paid", "partially-paid"])
def test_linked_verification_uses_canonical_seller_record_and_matched_register(question, locale, pending, paid, partial, status):
    expected = {"pending-payment": pending, "paid": paid, "partially-paid": partial}[status]
    assert payment_verification_locale(question) == locale
    model = Mock(side_effect=AssertionError("A private verification read must stay local"))
    notify = Mock(side_effect=AssertionError("A private verification read cannot notify a seller"))
    with Replay() as r, patch.object(ai_service, "request_ai_text", model), \
            patch.object(service, "notify_seller_attention", notify):
        _begin(r, canonical(status))
        start = deepcopy(r.store.documents[SESSION_DOC])
        versions = dict(r.store.versions)
        reply = _post(r, question)
        assert (reply["action"], reply["state"], reply["language"]) == (
            "show-order-info", "completed", "si" if locale == "si-Latn" else locale)
        _wording(reply["message"], expected)
        if status != "pending-payment":
            assert {
                "en": "whether this payment was separately verified",
                "si": "ගෙවීම වෙනම තහවුරු කළාද කියලා කියන්න බැහැ",
                "si-Latn": "gewima wenama verify karalada kiyanna ba",
                "ta": "கட்டணம் தனியாகச் சரிபார்க்கப்பட்டதா என்று சொல்ல முடியாது",
            }[locale] in reply["message"]
        assert not {"paymentRequest", "order", "offerSeller", "readOnlyMenu"} & reply.keys()
        current = r.store.documents[SESSION_DOC]
        for key in ("state", "orderId", "orderIds", "cart", "customerDraft", "recentTurns", "paymentReceiptDraft",
                    "confirmedAmounts", "pendingCancelOrderId"):
            assert current.get(key) == start.get(key)
        assert not any(version != versions.get(path) for path, version in r.store.versions.items()
                       if path != SESSION_DOC and not path.startswith(SESSION_DOC + "/messages/"))
        assert not r.domain_attempts and not r.network_attempts
        model.assert_not_called()
        notify.assert_not_called()


def test_known_own_reference_and_requested_reply_language_stay_local():
    with Replay() as r:
        _begin(r, canonical("paid"))
        result = _post(r, "Has the seller verified my bank transfer for order VD-21345? Reply in Tamil.")
        assert (result["action"], result["language"]) == ("show-order-info", "ta")
        _wording(result["message"], "முழுத் தொகையும் செலுத்தப்பட்டதாக")


@pytest.mark.parametrize("order", [
    {**ORDER, "paymentStatus": "pending-review", "paymentPending": True},
    {**canonical("paid"), "paymentPending": True},
    {**canonical("pending-payment"), "paymentPending": False},
    {**canonical("paid"), "paidAmountMinor": 0},
])
def test_untracked_or_contradictory_status_is_unknown_not_an_approval_or_pending_sla(order):
    text = order_payment_message(order, "en", verification_only=True)
    _wording(text, "I can’t confirm from this order’s record whether the seller has verified the payment")
    assert "awaiting payment verification" not in text and "paid in full" not in text


@pytest.mark.parametrize("question", [
    "Can you verify my transfer now?", "Please mark my order paid.", "Upload my receipt.",
    "How much do I owe on my order?", "What is the order total?", "What payment type did I choose?",
    "Did the bank charge a fee?", "Will the seller verify in 20 minutes?",
    "Has the seller verified my payment? Send the slip.", "How do I pay by bank transfer?",
    "Mage payment eka verify karanna", "என் கட்டணத்தைச் சரிபார்க்கவும்",
    "මගේ ගෙවීම තහවුරු කරන්න",
])
def test_verification_reply_does_not_take_over_payment_actions_other_reads_or_sla_questions(question):
    assert payment_verification_locale(question) is None


def test_receipt_draft_keeps_existing_read_behavior_and_the_stored_draft():
    with Replay() as r:
        _begin(r, canonical("pending-payment"))
        draft = {"orderId": "own-order", "orderNumber": ORDER["orderNumber"], "receipt": {"id": "fixture-only"}}
        r.store.put(SESSION_DOC, {**r.store.documents[SESSION_DOC], "paymentReceiptDraft": draft})
        reply = _post(r, _REQUESTS[0][0])
        assert "Recorded payment: LKR 0.00" in reply["message"]
        assert r.store.documents[SESSION_DOC]["paymentReceiptDraft"] == draft
        assert not r.domain_attempts


@pytest.mark.parametrize(("status", "prompt", "wanted"), [
    ("pending-payment", _REQUESTS[2][0], _REQUESTS[2][2]),
    ("paid", _REQUESTS[3][0], _REQUESTS[3][3]),
])
def test_signed_meta_verification_returns_the_same_status_only_answer_without_domain_changes(
    channel_chat, monkeypatch, status, prompt, wanted,
):
    channel, store, sent, receive, path = channel_chat
    _linked_session(store, path)
    order_path = "businesses/pilot/orders/owned-current"
    original = canonical(status)
    store.put(order_path, original)
    snapshot = deepcopy(store.documents[path])
    notify = Mock(side_effect=AssertionError("Just checking payment never contacts seller"))
    monkeypatch.setattr(service, "notify_seller_attention", notify)
    receive("synthetic-payment-verification-request", prompt)
    _wording(_reply_text(channel, sent), wanted)
    current = store.documents[path]
    for key in ("state", "orderId", "orderIds", "paymentReceiptDraft", "confirmedAmounts",
                "checkoutQuote", "customerDraft", "recentTurns"):
        assert current.get(key) == snapshot.get(key)
    assert store.documents[order_path] == original
    notify.assert_not_called()



@pytest.mark.parametrize(("method", "extra"), [
    ("cod", {}),
    ("paid", {"paymentVerifiedAt": "fictional-ledger-time", "paymentVerifiedBy": "fictional-manual-entry"}),
])
def test_paid_cod_and_manual_ledger_marker_are_not_authority_for_this_bank_transfer(method, extra):
    with Replay() as r:
        _begin(r, {**canonical("paid"), "paymentMethod": method, **extra})
        reply = _post(r, "Has the seller verified my payment?")
        assert reply["action"] == "show-order-info"
        assert reply["message"] == (
            "The seller’s record shows this order is paid in full. "
            "That status alone doesn’t show whether this payment was separately verified."
        )
        assert not r.domain_attempts and not r.network_attempts
