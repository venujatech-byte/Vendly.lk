"""A known waybill status is a local read of linked orders, not an order-number lookup."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, patch

import pytest

from app.services import ai_service, public_chat_service as service, whatsapp_service
from app.services.local_waybill_status import linked_waybill_status_request
from scripts.replay_lk_storefront import BUSINESS_DOC, Replay, SESSION_DOC
from test_linked_payment_verification_wording import _begin, _post
from test_meta_read_only_guards import _linked_session, _reply_text, channel_chat  # noqa: F401
from test_whatsapp_pilot import pilot  # noqa: F401


CODE = "VWB-00002281"
QUESTION = f"What is the dispatch status for waybill {CODE}?"
UNKNOWN = "I can’t confirm the status for that waybill from the orders linked to this chat."
LOCALES = [
    ("en", QUESTION, "Your order is marked as delivered."),
    ("si", f"{CODE} වේබිල් අංකයට අදාළ පාර්සලය යවලාද?", "ඔබේ ඇණවුම ලබා දී ඇති බව සටහන් වෙලා තියෙනවා."),
    ("si-Latn", f"{CODE} waybill eke parcel eka dispatch kalada?", "Oyage order eka deliver karala kiyala record eke thiyenawa."),
    ("ta", f"{CODE} வேபில் எண்ணுக்கான பார்சல் அனுப்பப்பட்டதா?", "உங்கள் ஆர்டர் வழங்கப்பட்டதாகப் பதிவாகியுள்ளது."),
]
PRIVATE = ("Synthetic bank only", "Synthetic private address", "Synthetic private note",
           "Fictional courier", "VD-028603", "VD-028617", "LKR", "working days")
PROTECTED = ("state", "status", "orderId", "orderIds", "cart", "customerDraft", "paymentReceiptDraft",
             "recentTurns", "orderVerificationNumber", "orderVerificationAttempts", "pendingCancelOrderId",
             "confirmedAmounts", "pendingVerifyOrderNumber", "checkoutQuote")
FIELDS = {"waybillNumber", "fulfilmentStatus", "paymentStatus"}


def _order(waybill, state, order_number):
    return {"orderNumber": order_number, "fulfilmentStatus": state, "waybillNumber": waybill,
            "totalAmountMinor": 228701, "paidAmountMinor": 125000, "balanceAmountMinor": 103701,
            "paymentStatus": "partially-paid", "courierSnapshot": {"name": PRIVATE[3], "averageDeliveryDays": 3},
            "bankDetails": {"accountNumber": PRIVATE[0]}, "deliveryAddress": {"line1": PRIVATE[1]},
            "privateNote": PRIVATE[2]}


def _seed(replay, *, older_code=CODE, old_state="delivered", newest_code="VWB-00002282", receipt_draft=False):
    _begin(replay, _order(newest_code, "shipped", "VD-028617"))
    replay.store.put(f"{BUSINESS_DOC}/orders/own-older", _order(older_code, old_state, "VD-028603"))
    replay.store.put(f"{BUSINESS_DOC}/orders/unlinked", _order("VWB-00002283", "confirmed", "VD-028619"))
    row = {**replay.store.documents[SESSION_DOC], "orderId": "own-order",
           "orderIds": ["own-order", "own-older", "own-older"],
           "cart": [{"variantId": "fictional-basket", "quantity": 2}],
           "customerDraft": {"name": "Synthetic unplaced basket"},
           "recentTurns": [{"role": "customer", "text": "Show lamps", "aiHistoryVersion": 1}]}
    if receipt_draft:
        row["paymentReceiptDraft"] = {"orderId": "own-order", "receipt": {"id": "synthetic-receipt"}}
    replay.store.put(SESSION_DOC, row)


def _read_local(replay, phrase, locale):
    before = deepcopy(replay.store.documents[SESSION_DOC])
    versions = dict(replay.store.versions)
    sdk = replay.store.client._firestore_api_internal
    sdk.batch_get_documents.reset_mock()
    sdk.run_query.reset_mock()
    deny = Mock(side_effect=AssertionError("A known-waybill status is a local, read-only lookup"))
    with patch.object(ai_service, "request_ai_text", deny), patch.object(service, "notify_seller_attention", deny), \
            patch.object(service, "session_catalog", deny):
        reply = _post(replay, phrase)
    deny.assert_not_called()
    assert (reply["action"], reply["state"], reply["language"]) == (
        "show-order-info", "completed", "si" if locale == "si-Latn" else locale)
    assert reply["readOnlyMenu"] and not {"order", "suggestions", "paymentRequest", "offerSeller"} & reply.keys()
    assert all(value not in reply["message"] for value in PRIVATE)
    current = replay.store.documents[SESSION_DOC]
    assert all(current.get(k) == before.get(k) for k in PROTECTED)
    assert not [path for path, n in replay.store.versions.items() if n != versions.get(path)
                and path != SESSION_DOC and not path.startswith(SESSION_DOC + "/messages/")]
    sdk.run_query.assert_not_called()
    assert not replay.domain_attempts and not replay.network_attempts

    requests = [entry.kwargs["request"] for entry in sdk.batch_get_documents.call_args_list]
    order_reads = [request for request in requests if any("/orders/" in path for path in request["documents"])]
    assert len(order_reads) == 1
    order_read = order_reads[0]
    assert {path.split("/documents/", 1)[-1] for path in order_read["documents"]} == {
        f"{BUSINESS_DOC}/orders/own-order", f"{BUSINESS_DOC}/orders/own-older",
    }
    mask = order_read["mask"]
    assert set(mask.field_paths if hasattr(mask, "field_paths") else mask["field_paths"]) == FIELDS
    assert not any(name.endswith(f"/documents/{BUSINESS_DOC}") for req in requests for name in req["documents"])
    return reply["message"]


@pytest.mark.parametrize(("locale", "phrase", "expected"), LOCALES)
def test_exact_known_older_waybill_is_an_authorized_status_only_read_in_four_locales(locale, phrase, expected):
    assert linked_waybill_status_request(phrase) == (locale, CODE)
    with Replay() as replay:
        _seed(replay)
        assert _read_local(replay, phrase, locale) == expected


def test_known_custom_prefix_is_only_an_exact_saved_match_not_newest_fallback():
    with Replay() as replay:
        _seed(replay, older_code="Lime Road-00002280", old_state="packed")
        assert _read_local(replay, "What's the current status for waybill lime road-00002280?", "en") == (
            "Your order has been packed.")
        assert _read_local(replay, "What's the current status for waybill Lime Road-2280?", "en") == UNKNOWN


def test_exact_current_waybill_returns_dispatch_status_without_the_stored_courier_estimate():
    with Replay() as replay:
        _seed(replay)
        assert _read_local(replay, "Track waybill VWB-00002282.", "en") == "Your order has been dispatched."


@pytest.mark.parametrize(("newest", "phrase"), [
    (CODE.lower(), QUESTION),
    ("VWB-00002282", "What is the current status for waybill VWB-00002283?"),
    ("VWB-00002282", "What is the current status for waybill UNKNOWN-00002284?"),
])
def test_distinct_duplicate_links_or_unlinked_codes_abstain_without_echo_or_owner_lookup(newest, phrase):
    with Replay() as replay:
        _seed(replay, newest_code=newest)
        assert _read_local(replay, phrase, "en") == UNKNOWN


def test_matched_legacy_status_conflict_stays_uncertain_and_unrequested_order_details_stay_out():
    with Replay() as replay:
        _seed(replay)
        path = f"{BUSINESS_DOC}/orders/own-older"
        replay.store.put(path, {**replay.store.documents[path], "fulfilmentStatus": "shipped",
                                "paymentStatus": "pending-payment"})
        assert _read_local(replay, QUESTION, "en") == (
            "The saved information for Your order is inconsistent, so I can’t confirm its current status.")


def test_explicit_locale_override_remains_available_for_a_status_only_read():
    with Replay() as replay:
        _seed(replay)
        assert _read_local(replay, QUESTION + " Reply in Tamil.", "ta") == LOCALES[3][2]


@pytest.mark.parametrize("question", [
    "Can I see delivery history?", "Which courier has it?", "What is my order’s tracking number?",
    "Has my parcel been handed to the courier?", "When will my parcel arrive?",
    "What is the status of order VD-028603?", "What is the courier charge to Kandy?",
    "Track waybill VWB-00002281 and cancel it.", "Change waybill VWB-00002281.",
    "What is the balance for waybill VWB-00002281?", "Upload my receipt.", "LKR 2,500.00",
])
def test_ordinary_other_delivery_and_non_delivery_intents_keep_their_original_routing(question):
    assert linked_waybill_status_request(question) is None


@pytest.mark.parametrize("matched", [True, False])
def test_signed_waybill_read_retains_active_menu_and_in_progress_receipt(channel_chat, monkeypatch, matched):
    channel, store, sent, receive, path = channel_chat
    _linked_session(store, path)
    order_path = "businesses/pilot/orders/owned-old"
    order = _order(CODE, "delivered", "VD-028603")
    store.put(order_path, order)
    store.put(path, {**store.documents[path], "paymentReceiptDraft": {
        "orderId": "owned-current", "receipt": {"id": "synthetic-existing-receipt"},
    }})
    seller_prompt = Mock(side_effect=AssertionError("This status read is not permission to send anything"))
    monkeypatch.setattr(service, "notify_seller_attention", seller_prompt)
    monkeypatch.setattr(whatsapp_service, "notify_seller_attention", seller_prompt)
    sender, = (p for p in store.documents if p.startswith(f"{channel}Conversations/") and p.count("/") == 1)
    menu = {"existing-receipt-control": {"text": "skip"}}
    expiry = datetime.now(timezone.utc) + timedelta(minutes=5)
    store.put(sender, {**store.documents[sender], "menu": menu, "menuExpiresAt": expiry})
    before = deepcopy(store.documents[path])
    locale, phrase, expected = LOCALES[1 if channel == "whatsapp" else 3]
    if not matched:
        phrase = phrase.replace(CODE, "VWB-00002283")
        expected = ("මේ කතාබහට සම්බන්ධ ඇණවුම්වලින් ඒ වේබිල් අංකයේ තත්ත්වය තහවුරු කරන්න බැහැ."
                    if locale == "si" else
                    "இந்த உரையாடலுடன் இணைக்கப்பட்ட ஆர்டர்களிலிருந்து அந்த வேபில் எண்ணின் நிலையை உறுதிசெய்ய முடியவில்லை.")
    receive("synthetic-known-waybill-read", phrase)
    reply = _reply_text(channel, sent)
    assert reply == expected and CODE not in reply and "VWB-00002283" not in reply
    assert store.documents[order_path] == order and all(store.documents[path].get(k) == before.get(k) for k in PROTECTED)
    assert store.documents[sender]["menu"] == menu and store.documents[sender]["menuExpiresAt"] == expiry
    seller_prompt.assert_not_called()
