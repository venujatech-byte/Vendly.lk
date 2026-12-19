"""Read an existing order's payment method, without asking the buyer to pay."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, patch

import httpx
import pytest

from app.services import ai_service, courier_service, email_service, operations_service, order_service
from app.services import public_chat_service as service
from app.services.product_service import create_product
from app.services.public_catalog_service import public_product
from app.services.public_order_payment_read import order_payment_method_locale
from scripts.replay_lk_storefront import Replay, SESSION_DOC
from test_guest_checkout_courier_availability import (  # noqa: F401
    BUSINESS, CONTACT, SHOP, business_state, checkout, place_form, say,
)
from test_linked_payment_verification_wording import _begin, _post
from test_meta_read_only_guards import _linked_session, _reply_text, channel_chat  # noqa: F401
from test_public_order_payment_read import ORDER
from test_whatsapp_pilot import pilot  # noqa: F401


_REAL_CREATE_PUBLIC_CHAT_ORDER = service.create_public_chat_order


QUESTIONS = [
    ("en", "Which payment method did I choose for this order?", {
        "cod": "cash on delivery (COD)", "full": "bank transfer for the full payment",
        "deposit": "bank transfer for the deposit", "missing": "doesn’t show a clear payment method",
    }),
    ("si", "මේ ඇණවුමට මම තෝරපු ගෙවීමේ ක්‍රමය මොකක්ද?", {
        "cod": "බඩු ලැබුණාම මුදල් ගෙවන ක්‍රමය (COD)", "full": "මුළු මුදලම බැංකු මාරුවකින්",
        "deposit": "අත්තිකාරම බැංකු මාරුවකින්", "missing": "පැහැදිලිව සටහන් වෙලා නැහැ",
    }),
    ("si-Latn", "Me order ekata mama thorapu payment method eka mokakda?", {
        "cod": "cash on delivery (COD)", "full": "sampurna mudalama bank transfer",
        "deposit": "deposit eka bank transfer", "missing": "hariyata record karala na",
    }),
    ("ta", "இந்த ஆர்டருக்கு நான் தேர்வு செய்த கட்டண முறை என்ன?", {
        "cod": "பொருள் கிடைக்கும்போது பணம் செலுத்தும் முறை (COD)", "full": "முழுத் தொகையையும் வங்கிப் பரிமாற்றம்",
        "deposit": "முன்பணத்தை வங்கிப் பரிமாற்றம்", "missing": "கட்டண முறை தெளிவாகக் குறிப்பிடப்படவில்லை",
    }),
]
PROTECTED = (
    "state", "status", "cart", "customerDraft", "orderId", "orderIds", "paymentReceiptDraft",
    "recentTurns", "replyLocale", "checkoutQuote", "confirmedAmounts", "pendingCancelOrderId",
)
NO_ACTION = {"order", "paymentRequest", "suggestions", "offerSeller", "checkout"}
FORBIDDEN_TEXT = (
    "LKR", "fixture-account-number", "fixture-bank-name", "https://", "payment link",
    "payment instructions", "paid in full", "will contact", "upload your receipt",
)


def _order(kind, **overrides):
    is_pending = kind in {"full", "deposit"}
    total = ORDER["totalAmountMinor"]
    order = {
        **ORDER, "fulfilmentStatus": "needs-confirmation" if is_pending else "confirmed",
        "paymentMethod": {"cod": "cod", "full": "paid", "deposit": "deposit", "missing": None}[kind],
        "paymentStatus": "pending-payment" if is_pending else "unpaid",
        "paidAmountMinor": 0, "balanceAmountMinor": total,
        "source": "chatbot", "customerContactSource": "checkout",
        "bankDetails": {"bankName": "fixture-bank-name", "accountNumber": "fixture-account-number"},
        **overrides,
    }
    if kind == "missing":
        order.pop("paymentMethod")
    return order


def _private_message(phrase, locale, *, expected):
    with Replay() as replay:
        _begin(replay, expected)
        start = deepcopy(replay.store.documents[SESSION_DOC])
        start.update(customerDraft={"deliveryNote": "Fictional protected draft"},
                     cart=[{"variantId": "fictional-cart-item", "quantity": 2}],
                     recentTurns=[{"role": "customer", "text": "Any hats?", "aiHistoryVersion": 1}])
        replay.store.put(SESSION_DOC, start)
        versions = dict(replay.store.versions)
        blocked = Mock(side_effect=AssertionError("A payment-method lookup must stay local and read-only"))
        with patch.object(ai_service, "request_ai_text", blocked), patch.object(service, "session_catalog", blocked), \
                patch.object(service, "notify_seller_attention", blocked):
            result = _post(replay, phrase)
        blocked.assert_not_called()
        assert (result["action"], result["state"], result["language"]) == (
            "show-order-info", "completed", "si" if locale == "si-Latn" else locale)
        assert result["readOnlyMenu"] is True
        assert not NO_ACTION & result.keys()
        assert not any(text in result["message"] for text in FORBIDDEN_TEXT)
        current = replay.store.documents[SESSION_DOC]
        assert all(current.get(key) == start.get(key) for key in PROTECTED)
        changed = {path for path, version in replay.store.versions.items() if version != versions.get(path)}
        messages = {path for path in changed if path.startswith(SESSION_DOC + "/messages/")}
        assert len(messages) == 2 and not changed - messages - {SESSION_DOC}
        assert not replay.domain_attempts and not replay.network_attempts
        return result["message"]


@pytest.mark.parametrize(("locale", "phrase", "expected"), QUESTIONS)
@pytest.mark.parametrize("kind", ["cod", "full", "deposit", "missing"])
def test_linked_method_is_localized_from_committed_fields_not_public_options(locale, phrase, expected, kind):
    assert order_payment_method_locale(phrase) == locale
    assert expected[kind] in _private_message(phrase, locale, expected=_order(kind))


@pytest.mark.parametrize(("method", "expected"), [
    ("cod", "cash on delivery (COD)"),
    ("paid", "bank transfer for the full payment"),
    ("deposit", "bank transfer for the deposit"),
])
def test_real_fictional_checkout_then_immediate_read_uses_the_persisted_order(checkout, method, expected):
    client, store, variant, courier, _ = checkout
    placed = place_form(client, variant, courierId=courier, paymentMethod=method)
    assert placed.status_code == 201, placed.get_json()
    order_id = placed.get_json()["order"]["id"]
    saved = store.documents[f"{BUSINESS}/orders/{order_id}"]
    assert (saved["source"], saved["customerContactSource"]) == ("chatbot", "checkout")
    assert saved["paymentMethod"] == method and "paymentPending" not in saved
    assert saved["paymentStatus"] == ("unpaid" if method == "cod" else "pending-payment")
    before = business_state(store)
    operations_service.dispatch_notification.reset_mock()
    email_service.send_order_confirmation_email.reset_mock()
    with patch.object(ai_service, "request_ai_text", side_effect=AssertionError("Keep the read local")) as model:
        code, reply = say(client, QUESTIONS[0][1])
    assert (code, reply["action"], reply["state"]) == (200, "show-order-info", "completed")
    assert expected in reply["message"] and not (NO_ACTION & reply.keys())
    assert not any(text in reply["message"] for text in FORBIDDEN_TEXT)
    assert business_state(store) == before
    operations_service.dispatch_notification.assert_not_called()
    email_service.send_order_confirmation_email.assert_not_called()
    model.assert_not_called()


def test_seller_payment_mode_edit_during_pending_checkout_reads_current_not_original_choice(checkout):
    client, store, variant, courier, _ = checkout
    placed = place_form(client, variant, courierId=courier, paymentMethod="paid")
    assert placed.status_code == 201
    order_id = placed.get_json()["order"]["id"]
    updated = order_service.update_order(store.client, SHOP, order_id, "fictional-seller", {"paymentMethod": "deposit"})
    assert updated["paymentStatus"] == "pending-payment" and updated["paymentMethod"] == "deposit"
    before = business_state(store)
    code, result = say(client, QUESTIONS[0][1])
    assert code == 200 and result["message"] == "The order lists bank transfer for the deposit."
    assert "you chose" not in result["message"]
    assert business_state(store) == before


@pytest.mark.parametrize(("phrase", "locale"), [
    ("Which payment method is recorded for my order?", "en"),
    ("මගේ ඇණවුමේ ගෙවීමේ ක්‍රමය මොකද්ද?", "si"),
    ("Mage order eke gewana widiya mokadda?", "si-Latn"),
    ("என் ஆர்டரில் பதிவு செய்யப்பட்ட கட்டண முறை என்ன?", "ta"),
])
def test_plain_localized_variants(phrase, locale):
    assert order_payment_method_locale(phrase) == locale


def test_explicit_cod_or_bank_question_uses_the_order_not_the_two_shop_options():
    question = "Did I choose COD or a bank transfer for this order?"
    assert _private_message(question, "en", expected=_order("cod")) == "The order lists cash on delivery (COD)."


@pytest.mark.parametrize("overrides", [
    {"paymentMethod": "paid", "paymentStatus": "paid", "paidAmountMinor": ORDER["totalAmountMinor"],
     "balanceAmountMinor": 0, "source": "dashboard"},
    {"paymentMethod": "paid", "paymentStatus": "paid", "paidAmountMinor": ORDER["totalAmountMinor"],
     "balanceAmountMinor": 0, "source": "chatbot", "paymentVerifiedBy": "fictional-manual-recorder"},
    {"paymentMethod": "deposit", "paymentStatus": "partially-paid", "source": "dashboard"},
    {"paymentMethod": "deposit", "paymentStatus": "pending-review", "paymentPending": True},
    {"paymentMethod": "cod", "paymentStatus": "pending-payment", "paymentPending": True},
    {"paymentMethod": "paid", "paymentStatus": "pending-payment", "paymentPending": False},
    {"paymentMethod": "paid", "paymentStatus": "pending-payment", "paymentPending": "true"},
    {"paymentMethod": "deposit", "paymentStatus": "pending-payment", "paymentPending": None},
    {"paymentMethod": "card"},
])
def test_legacy_or_contradictory_fields_do_not_imply_a_bank_transfer_or_cod(overrides):
    reply = _private_message(QUESTIONS[0][1], "en", expected=_order("cod", **overrides))
    assert "doesn’t show a clear payment method" in reply
    assert "bank transfer" not in reply and "cash on delivery" not in reply


@pytest.mark.parametrize(("source", "contact_source"), [("dashboard", None), ("chatbot", None), (None, "checkout")])
def test_canonical_pending_status_without_checkout_provenance_is_not_a_specific_rail(source, contact_source):
    reply = _private_message(QUESTIONS[0][1], "en",
                            expected=_order("deposit", source=source, customerContactSource=contact_source))
    assert reply == "The order shows a pending payment, but the record doesn’t specify a payment method."


@pytest.mark.parametrize("status", ["cancelled", "returned"])
def test_closed_order_does_not_advertise_an_active_payment_method(status):
    reply = _private_message(QUESTIONS[0][1], "en", expected=_order("full", fulfilmentStatus=status))
    assert "can’t confirm an active payment method" in reply
    assert "bank transfer" not in reply


def test_older_named_linked_order_and_explicit_reply_locale_use_only_that_order():
    old_id = "own-previous"
    old_number = "VD-21791"
    with Replay() as replay:
        _begin(replay, _order("cod"))
        replay.store.put(f"businesses/{replay.store.documents[SESSION_DOC]['businessId']}/orders/{old_id}",
                         _order("deposit", orderNumber=old_number))
        replay.store.put(SESSION_DOC, {**replay.store.documents[SESSION_DOC], "orderIds": ["own-order", old_id]})
        result = _post(replay, "What’s the recorded payment method for order VD-21791? Reply in Tamil.")
        assert (result["action"], result["language"]) == ("show-order-info", "ta")
        assert "முன்பணத்தை வங்கிப் பரிமாற்றம்" in result["message"]
        assert "COD" not in result["message"]
        assert old_number not in result["message"]
        assert replay.store.documents[SESSION_DOC]["orderId"] == "own-order"


def test_unlinked_reference_is_not_used_instead_of_the_current_order():
    with Replay() as replay:
        _begin(replay, _order("cod"))
        result = _post(replay, "Which payment method did I choose for order VD-51345?")
        assert "linked to this chat" in result["message"]
        assert "cash on delivery" not in result["message"] and "bank transfer" not in result["message"]
        assert replay.store.documents[SESSION_DOC]["orderId"] == "own-order"


@pytest.mark.parametrize("phrase", [
    "What payment methods do you accept?", "Can I use cash on delivery for my order?",
    "Can I change my order to cash on delivery?", "Did I choose COD for my next order?",
    "How much is left to pay for this order?", "Has the seller verified my bank transfer?",
    "Did I pay by bank transfer for this order?", "Which bank do I send payment to for this order?",
    "Which payment method did I choose for this order? Send me the account number.",
    "Which payment method did I choose for this order and how much do I still owe?",
    "ඔයාලා ගන්න ගෙවීම් ක්‍රම මොනවද?", "Enata COD puluwanda?", "இந்தக் கடையில் கட்டண முறைகள் என்ன?",
])
def test_other_payment_intents_are_not_swallowed_by_whole_linked_method_match(phrase):
    assert order_payment_method_locale(phrase) is None


def test_ordinary_shop_policy_on_linked_chat_keeps_its_published_options():
    with Replay() as replay:
        _begin(replay, _order("full"))
        policy = "This shop offers cash on delivery and bank transfer."
        replay.fixture["business"]["storefrontPolicyAnswers"] = {"paymentMethods": policy}
        result = _post(replay, "What payment methods do you accept?")
        assert result["action"] == "conversation"
        assert policy in result["message"]


def test_existing_receipt_draft_keeps_its_legacy_route_and_is_not_changed():
    draft = {"orderId": "own-order", "orderNumber": ORDER["orderNumber"],
             "receipt": {"id": "fixture-receipt-only"}}
    with Replay() as replay, patch.object(service, "_answer_chat_receipt_amount", wraps=service._answer_chat_receipt_amount) as amount:
        _begin(replay, _order("full"))
        replay.store.put(SESSION_DOC, {**replay.store.documents[SESSION_DOC], "paymentReceiptDraft": draft})
        result = _post(replay, "Me order ekata mama thorapu payment method eka mokakda?")
        assert result.get("readOnlyMenu") is not True
        assert "deposit eka bank transfer" not in result["message"]
        assert replay.store.documents[SESSION_DOC]["paymentReceiptDraft"] == draft
        assert not replay.domain_attempts and not replay.network_attempts
        amount.assert_called_once()


def test_signed_meta_read_leaves_current_actions_available(channel_chat, monkeypatch):
    channel, store, sent, receive, path = channel_chat
    _linked_session(store, path)
    order_path = "businesses/pilot/orders/owned-current"
    kind = "deposit" if channel == "whatsapp" else "full"
    order = _order(kind)
    store.put(order_path, order)
    conversation, = (path for path in store.documents
                     if path.startswith(f"{channel}Conversations/") and path.count("/") == 1)
    menu = {"existing-order-action": {"text": "payment link"}}
    expires = datetime.now(timezone.utc) + timedelta(minutes=5)
    store.put(conversation, {**store.documents[conversation], "menu": menu, "menuExpiresAt": expires})
    before = deepcopy(store.documents[path])
    blocked = Mock(side_effect=AssertionError("A question cannot ask the seller to act"))
    monkeypatch.setattr(service, "notify_seller_attention", blocked)
    _, phrase, labels = QUESTIONS[2 if channel == "whatsapp" else 3]
    receive("synthetic-linked-method-request", phrase)
    summoned = _reply_text(channel, sent)
    assert labels[kind] in summoned
    assert not any(text in summoned for text in FORBIDDEN_TEXT)
    assert all(store.documents[path].get(key) == before.get(key) for key in PROTECTED)
    assert store.documents[order_path] == order
    assert store.documents[conversation]["menu"] == menu and store.documents[conversation]["menuExpiresAt"] == expires
    blocked.assert_not_called()


def test_normal_signed_confirm_then_method_lookup_use_real_persisted_checkout(channel_chat, monkeypatch):
    channel, store, sent, receive, path = channel_chat
    if channel == "whatsapp":
        # Ordinary order confirmation also renders and uploads its existing receipt.
        sent.return_value = httpx.Response(200, json={"id": "fictional-receipt-media"},
                                          request=httpx.Request("POST", "https://example.test"))
    store.put("businesses/pilot", {"name": "Fictional Store", "shortCode": "pilot-store", "status": "active"})
    product = create_product(store.client, "pilot", "fictional-seller", {
        "name": "Fictional Parcel", "costPrice": "50.00", "sellingPrice": "120.00", "weightKg": "0.200",
        "variants": [{"sku": "FICTIONAL-PARCEL", "barcode": "FICTIONAL-CODE", "stock": 9}],
    })
    courier = courier_service.create_courier(store.client, "pilot", {
        "name": "Fictional Courier", "code": "fictional", "waybillPrefix": "fictional",
        "waybillStart": 1, "waybillEnd": 9, "districtFirstKgPrices": {"Colombo": "80.00"},
        "extraKgPrice": "10.00",
    })["id"]
    kind = "deposit" if channel == "whatsapp" else "full"
    choice = "bank-half" if kind == "deposit" else "bank-full"
    cart = [{"variantId": product["variantSummaries"][0]["id"], "quantity": 1}]
    store.put(path, {**store.documents[path], "state": "awaiting-confirmation", "cart": cart,
                     "customerDraft": {**CONTACT, "paymentChoice": choice, "explicitConfirmationRequired": True,
                                       "confirmedAmounts": {"subtotalMinor": 12000, "deliveryFeeMinor": 8000,
                                                            "courierId": courier}}})
    monkeypatch.setattr(service, "session_catalog", lambda *_: {
        "business": {"name": "Fictional Store"}, "products": [public_product(product)],
    })
    monkeypatch.setattr(operations_service, "dispatch_notification", Mock())
    monkeypatch.setattr(email_service, "send_order_confirmation_email", Mock())
    with monkeypatch.context() as order_setup:
        order_setup.setattr(service, "create_public_chat_order", _REAL_CREATE_PUBLIC_CHAT_ORDER)
        order_setup.setattr(service, "create_order", order_service.create_order)
        receive("synthetic-checkout-accepted", "confirm order")
    assert store.documents[path]["state"] == "completed"
    order_id = store.documents[path]["orderId"]
    order_path = f"businesses/pilot/orders/{order_id}"
    order = deepcopy(store.documents[order_path])
    assert (order["source"], order["customerContactSource"]) == ("chatbot", "checkout")
    assert "paymentPending" not in order and order["paymentStatus"] == "pending-payment"
    assert order["paymentMethod"] == ("deposit" if kind == "deposit" else "paid")
    sent.reset_mock()
    operations_service.dispatch_notification.reset_mock()
    email_service.send_order_confirmation_email.reset_mock()
    _, phrase, labels = QUESTIONS[2 if channel == "whatsapp" else 3]
    receive("synthetic-buyer-current-method", phrase)
    sent_text = _reply_text(channel, sent)
    assert labels[kind] in sent_text and all(term not in sent_text for term in FORBIDDEN_TEXT)
    assert store.documents[order_path] == order
    operations_service.dispatch_notification.assert_not_called()
    email_service.send_order_confirmation_email.assert_not_called()
