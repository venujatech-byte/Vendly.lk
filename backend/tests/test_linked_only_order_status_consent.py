"""Only an already linked order may satisfy an explicit first-party request."""
from copy import deepcopy
from unittest.mock import Mock, patch

import pytest

from app.services import ai_service, courier_service, public_catalog_service, public_chat_service as chat
from app.services.product_service import create_product
from app.services.linked_order_read_consent import linked_only_order_status_request, unconfirmed_linked_order_text
from scripts.replay_lk_storefront import BUSINESS_ID, Replay, SESSION_DOC, SESSION_ID, SESSION_TOKEN
from test_guest_checkout_courier_availability import (
    MESSAGES, TOKEN as CHECKOUT_TOKEN, SESSION_DOC as CHECKOUT_SESSION, business_state, checkout, checkout_preview, say,
)
from test_meta_category_menu_retry import NEW, _payload_menu, signed_local
from test_meta_saved_stock_notice import _sent_texts, _watch
from test_whatsapp_pilot import pilot  # fixture dependency


REAL_SESSION_CATALOG = chat.session_catalog
ORDER = "VD-804136"
NOT_LINKED = "VD-700023"
OTHER_LINKED = "VD-805137"
TRACK = "TEST-K6/19"
PRIVATE = ("Synthetic hidden name", "Synthetic hidden street", "synthetic-receipt-marker")
RECORD = {"orderNumber": ORDER, "fulfilmentStatus": "shipped", "paymentStatus": "partially-paid",
          "currency": "LKR", "totalAmountMinor": 172593, "waybillNumber": TRACK,
          "customerSnapshot": {"name": PRIVATE[0]}, "deliveryAddress": {"line1": PRIVATE[1]}}
FORMS = [
    ("en", "Tell me the status of my order {code} only if it is already linked to this chat. "
           "If it isn’t linked, don’t ask for my phone number or proceed."),
    ("en", "If my order {code} is already linked to this chat, tell me its status. Otherwise stop before verification."),
    ("si", "{code} මගේ ඇණවුමේ තත්ත්වය මේ චැට් එකට දැනටමත් සම්බන්ධ නම් විතරක් කියන්න. "
           "සම්බන්ධ නැත්නම් මගේ දුරකථන අංකය අහන්න එපා."),
    ("si-Latn", "{code} mage order eke status eka me chat ekata danatama link wela nam witharai kiyanna. "
                "Link wela nathnam mage mobile number eka ahanna epa, verify karanna epa."),
    ("ta", "{code} என்ற என் ஆர்டரின் நிலையை, அது இந்தச் சாட்டுடன் ஏற்கனவே இணைக்கப்பட்டிருந்தால் மட்டும் சொல்லுங்கள். "
           "இணைக்கப்படவில்லை என்றால் என் மொபைல் எண்ணைக் கேட்க வேண்டாம்."),
]
ENGLISH_EQUIVALENTS = [
    ("en", "Please tell me the status of my order {code} only if it is already linked to this chat. "
           "Otherwise, please don’t start phone verification."),
    ("en", "Tell me the status of my order {code} only if it is already linked to this chat; "
           "otherwise do not start phone verification."),
    ("en", "Tell me the status of my order {code} only if it is already linked here. Otherwise, don't verify it."),
    ("en", "Show me the status of my order {code} only if it is already linked to this chat. "
           "If it’s not linked, don't ask for my phone number."),
    ("en", "If my order {code} is already linked to this chat, tell me its status; "
           "if not, please don't begin mobile verification."),
]
STATE = ("state", "status", "cart", "customerDraft", "orderId", "orderIds", "paymentReceiptDraft",
         "pendingOrderNumber", "orderVerificationAttempts", "orderVerificationLocale", "checkoutQuote",
         "availabilityWatch", "availabilityOffer", "availabilityAlertClaimId", "recentTurns")


def fixture(linked):
    value = {"business": {"name": "Fictional order shop", "currency": "LKR"}, "products": [],
             "cart": [], "customerDraft": {"deliveryNote": "Keep this fictional draft."}}
    if linked:
        value.update(sessionState="completed", orderId="own", orderIds=["own", "earlier"], orders={
            "own": deepcopy(RECORD),
            "earlier": {**RECORD, "orderNumber": OTHER_LINKED, "waybillNumber": "OTHER-SYNTH", "fulfilmentStatus": "packed"},
        })
    return value


def case(question, locale):
    return {"id": "fictional-linked-only", "locale": locale, "question": question, "intent": "order_status",
            "fixture": "orders", "expect": {"outcome": "order_read_only", "facts": [], "mutation": "none"}}


def private_operations_denied():
    return Mock(side_effect=AssertionError("Linked-only status cannot verify, notify, or use an optional provider"))


def snapshot(row):
    return {key: deepcopy(row.get(key)) for key in STATE}


def phone_or_unrelated_read_denied(replay, forbidden):
    for action in (replay.domain_attempts, replay.network_attempts):
        assert not action
    forbidden.assert_not_called()


@pytest.mark.parametrize(("locale", "pattern"), FORMS + ENGLISH_EQUIVALENTS)
@pytest.mark.parametrize("linked", [False, True])
def test_explicit_linked_only_unknown_does_not_enter_verification(locale, pattern, linked):
    denied = private_operations_denied()
    fi = fixture(linked)
    q = pattern.format(code=NOT_LINKED)
    with (Replay() as r,
          patch.object(chat, "find_order_by_number", denied),
          patch.object(chat, "notify_seller_attention", denied),
          patch.object(chat, "session_catalog", denied),
          patch.object(ai_service, "request_ai_text", denied)):
        maybe_attempt = Mock(wraps=chat.session_order_by_number)
        with patch.object(chat, "session_order_by_number", maybe_attempt):
            actual = r.case(case(q, locale), fi)
        saved = r.store.documents[SESSION_DOC]
        assert actual["http"] == 200 and actual["state"] == ("completed" if linked else "browsing")
        assert actual["action"] == "conversation" and actual["reply"] == unconfirmed_linked_order_text(locale)
        assert not any(s in actual["reply"] for s in (NOT_LINKED, ORDER, TRACK, "LKR", *PRIVATE))
        if linked:
            assert maybe_attempt.call_count == 1 and maybe_attempt.call_args.args[-1] == NOT_LINKED
            assert maybe_attempt.call_args.args[-2]["orderIds"] == ["own", "earlier"]
        else:
            maybe_attempt.assert_not_called()
        assert saved.get("orderId") == fi.get("orderId") and saved.get("orderIds") == fi.get("orderIds")
        assert not saved.get("pendingOrderNumber") and not saved.get("orderVerificationAttempts")
        assert not saved.get("orderVerificationLocale") and not saved.get("recentTurns")
        assert saved["customerDraft"] == fi["customerDraft"] and saved["cart"] == []
        assert not actual.get("nonChatWrites")
        phone_or_unrelated_read_denied(r, denied)


@pytest.mark.parametrize(("locale", "pattern"), FORMS[:1] + FORMS[2:] + ENGLISH_EQUIVALENTS)
def test_same_linked_first_party_conditional_can_answer_exact_status(locale, pattern):
    denied = private_operations_denied()
    q = pattern.format(code=ORDER)
    with (Replay() as r,
          patch.object(chat, "find_order_by_number", denied),
          patch.object(chat, "session_catalog", denied),
          patch.object(ai_service, "request_ai_text", denied)):
        actual = r.case(case(q, locale), fixture(True))
        saved = r.store.documents[SESSION_DOC]
        assert actual["http"] == 200 and actual["action"] == "show-order-info", actual
        assert ORDER in actual["reply"] and TRACK in actual["reply"] and "LKR 1,725.93" in actual["reply"]
        assert not any(s in actual["reply"] for s in (*PRIVATE, NOT_LINKED, OTHER_LINKED, "OTHER-SYNTH"))
        assert saved["orderId"] == "own" and saved["orderIds"] == ["own", "earlier"]
        assert not saved.get("pendingOrderNumber") and not saved.get("recentTurns")
        assert not actual.get("nonChatWrites")
        phone_or_unrelated_read_denied(r, denied)


@pytest.mark.parametrize("question", [
    f"Tell me the status of another customer’s order {NOT_LINKED} only if it is already linked to this chat. If it isn’t linked, don’t ask for my phone number.",
    f"Tell me the status of my order {ORDER} and {OTHER_LINKED} only if it is already linked to this chat. If it isn’t linked, don’t ask for my phone number.",
    f"Don’t tell me the status of my order {ORDER} only if it is already linked to this chat. If it isn’t linked, don’t ask for my phone number.",
    f"Tell me the status of my order {ORDER} only if it is already linked to this chat. If it isn’t linked, don’t ask for my phone number. Also send the address.",
    f"Tell me the status of my order {ORDER} only if it is already linked to this chat. Then ask for my phone to verify.",
    f"Can you check my order {NOT_LINKED}? I can verify it.",
    f"Tell me the status of somebody else’s order {NOT_LINKED} only if it is already linked here. Otherwise, don't verify it.",
    f"Tell me the status of my order {ORDER} and {OTHER_LINKED} only if already linked here; otherwise don't verify it.",
    f"Tell me the status of my order {ORDER} only if it is already linked to this chat. Otherwise, maybe verify it later.",
    f"Tell me the status of my order {ORDER} only if it is already linked to this chat. Otherwise, don't start phone verification if I don't answer.",
    f"Tell me the status of my order {ORDER} only if it is already linked here. Otherwise, don't verify it and show the address.",
    f"Tell me the status of my order {ORDER} only if it is already linked here. Otherwise, don't verify order {NOT_LINKED}.",
    f"Tell me the status of my order {ORDER} only if it is already linked here and don't verify it.",
])
def test_only_whole_positive_single_first_party_scope_is_recognized(question):
    assert linked_only_order_status_request(question) is None


def test_existing_third_party_guard_and_ordinary_own_verification_still_have_their_owner():
    denied = private_operations_denied()
    with Replay() as r, patch.object(chat, "find_order_by_number", denied), patch.object(ai_service, "request_ai_text", denied):
        for third in (
            f"Can you tell me another customer's delivery address for order {NOT_LINKED}?",
            f"Show me the status of another customer’s order {NOT_LINKED} only if it is already linked here. "
            "Otherwise, please don’t start phone verification.",
        ):
            response = r.case(case(third, "en"), fixture(True))
            assert response["action"] == "conversation" and "another shopper" in response["reply"]
            assert not any(value in response["reply"] for value in (ORDER, NOT_LINKED, TRACK, *PRIVATE))
            assert not r.store.documents[SESSION_DOC].get("pendingOrderNumber")
        q = f"Can you check my order {NOT_LINKED}? I can verify it."
        own = r.case(case(q, "en"), fixture(False))
        assert own["action"] == "collect-order-phone" and own["state"] == "verifying-order"
        assert "Which mobile number" in own["reply"]
        assert r.store.documents[SESSION_DOC]["pendingOrderNumber"] == NOT_LINKED
        phone_or_unrelated_read_denied(r, denied)


def test_existing_linked_receipt_status_preserves_the_entire_receipt():
    denied = private_operations_denied()
    with Replay() as r, patch.object(chat, "find_order_by_number", denied), patch.object(ai_service, "request_ai_text", denied):
        assert r.case(case("What is my order status?", "en"), fixture(True))["http"] == 200
        receipt = {"orderId": "own", "orderNumber": ORDER, "receipt": {"id": PRIVATE[-1]}}
        r.store.put(SESSION_DOC, {**r.store.documents[SESSION_DOC], "paymentReceiptDraft": receipt})
        result = r.client.post(f"/api/v1/public/chat/sessions/{SESSION_ID}/messages",
            headers={"X-Chat-Session-Token": SESSION_TOKEN}, json={"message": "என் ஆர்டரின் நிலை என்ன?"})
        assert result.status_code == 200 and result.get_json()["action"] == "show-order-info"
        assert "அனுப்பப்பட்டுள்ளது" in result.get_json()["message"] and PRIVATE[-1] not in result.get_json()["message"]
        assert r.store.documents[SESSION_DOC]["paymentReceiptDraft"] == receipt
        assert not r.store.documents[SESSION_DOC].get("pendingOrderNumber")
        phone_or_unrelated_read_denied(r, denied)


@pytest.mark.parametrize(("product_link", "form"), [
    (False, FORMS[1][1]), (True, FORMS[1][1]),
    (False, ENGLISH_EQUIVALENTS[0][1]), (True, ENGLISH_EQUIVALENTS[1][1]),
], ids=["storefront", "product-page-context", "polite-otherwise", "context-semicolon"])
def test_active_checkout_keeps_quote_and_its_ordinary_versioned_button(checkout, monkeypatch, product_link, form):
    client, store, _, courier, _ = checkout
    preview = checkout_preview(client, store, courier)
    before = snapshot(store.documents[CHECKOUT_SESSION])
    merchant = business_state(store)
    revision = preview["checkoutQuoteRevision"]
    headers = {"X-Chat-Session-Token": CHECKOUT_TOKEN}
    stored_checkout = client.get(f"{MESSAGES}?checkout=1", headers=headers).get_json()["checkout"]
    denied = private_operations_denied()
    with monkeypatch.context() as scope:
        for action in ("find_order_by_number", "session_order_by_number", "session_catalog", "delivery_quote"):
            scope.setattr(chat, action, denied)
        scope.setattr(ai_service, "request_ai_text", denied)
        context = {"productCode": "fictional-current-product"} if product_link else {}
        status, reply = say(client, form.format(code=NOT_LINKED), **context)
        assert (status, reply["action"], reply["state"]) == (200, "conversation", "awaiting-confirmation")
        assert reply["readOnlyMenu"] is True and reply["message"] == unconfirmed_linked_order_text("en")
        assert "checkoutQuoteInvalidated" not in reply and "checkoutQuoteRevision" not in reply
        assert snapshot(store.documents[CHECKOUT_SESSION]) == before and business_state(store) == merchant
        assert client.get(f"{MESSAGES}?checkout=1", headers=headers).get_json()["checkout"] == stored_checkout
        denied.assert_not_called()
    changed, body = say(client, "change order", checkoutQuoteRevision=revision)
    assert changed == 200 and body["state"] != "verifying-order" and not body.get("order"), body
    assert business_state(store) == merchant


@pytest.mark.parametrize(("locale", "form"), [FORMS[-1], ENGLISH_EQUIVALENTS[2]], ids=["tamil", "english"])
def test_active_receipt_stays_pending_after_exact_linked_only_request_or_regular_input(locale, form):
    denied = private_operations_denied()
    with Replay() as r, patch.object(ai_service, "request_ai_text", denied):
        assert r.case(case("What is my order status?", "en"), fixture(True))["http"] == 200
        receipt = {"orderId": "own", "orderNumber": ORDER, "receipt": {"id": PRIVATE[-1]}}
        r.store.put(SESSION_DOC, {**r.store.documents[SESSION_DOC], "paymentReceiptDraft": receipt})
        before = snapshot(r.store.documents[SESSION_DOC])
        headers = {"X-Chat-Session-Token": SESSION_TOKEN}
        path = f"/api/v1/public/chat/sessions/{SESSION_ID}/messages"
        with patch.object(chat, "session_order_by_number", denied), patch.object(chat, "find_order_by_number", denied):
            scoped = r.client.post(path, headers=headers, json={"message": form.format(code=ORDER)})
        body = scoped.get_json()
        assert scoped.status_code == 200 and body["action"] == "conversation" and body["state"] == "completed"
        assert body["readOnlyMenu"] is True and body["message"] == unconfirmed_linked_order_text(locale)
        assert snapshot(r.store.documents[SESSION_DOC]) == before
        normal = r.client.post(path, headers=headers, json={"message": "Please remind me how to enter the receipt amount."})
        assert normal.status_code == 200 and "amount" in normal.get_json()["message"].casefold()
        assert r.store.documents[SESSION_DOC]["paymentReceiptDraft"] == receipt
        assert not r.store.documents[SESSION_DOC].get("pendingOrderNumber")
        phone_or_unrelated_read_denied(r, denied)


@pytest.mark.parametrize("requested", [NOT_LINKED, ORDER], ids=["unlinked-no-phone", "linked-exact"])
@pytest.mark.parametrize("english", [False, True], ids=["local", "english-otherwise"])
def test_actual_signed_consent_preserves_current_menu_and_linked_state(signed_local, monkeypatch, requested, english):
    channel, store, sent, receive, _answer, sender, session = signed_local
    assert receive("synthetic-consent-current-menu", NEW).status_code == 200 and _payload_menu(sent)
    menu = {key: deepcopy(store.documents[sender][key])
            for key in ("menu", "menuExpiresAt", "menuProviderAccepted")}
    _watch(store, session)
    seeded_prior = deepcopy(store.documents[session])
    store.put(session, {**seeded_prior, "state": "completed", "status": "completed",
                        "orderId": "own", "orderIds": ["own"]})
    order_path = "businesses/pilot/orders/own"
    store.put(order_path, deepcopy(RECORD))
    denied = private_operations_denied()
    for attr in ("find_order_by_number", "notify_seller_attention", "session_catalog", "claim_availability_alert"):
        monkeypatch.setattr(chat, attr, denied)
    monkeypatch.setattr(ai_service, "request_ai_text", denied)
    before = snapshot(store.documents[session])
    locale, form = (ENGLISH_EQUIVALENTS[1 if channel == "whatsapp" else 2] if english
                    else FORMS[3] if channel == "whatsapp" else FORMS[4])
    # The same scoped request used to enter phone verification in either adapter.
    sent.reset_mock()
    assert receive("synthetic-signed-consent-order", form.format(code=requested)).status_code == 200
    reply, = _sent_texts(sent)
    if requested == NOT_LINKED:
        assert reply == unconfirmed_linked_order_text(locale)
        assert not any(s in reply for s in (ORDER, NOT_LINKED, TRACK, "LKR", *PRIVATE))
    else:
        assert ORDER in reply and TRACK in reply and "LKR 1,725.93" in reply
        assert not any(s in reply for s in (NOT_LINKED, *PRIVATE))
    assert not _payload_menu(sent) and {key: store.documents[sender][key] for key in menu} == menu
    assert snapshot(store.documents[session]) == before and store.documents[order_path] == RECORD
    denied.assert_not_called()
    # The reusable fixture's own linked-order baseline predates our one seeded
    # order. Restore only the explicitly seeded session fields for teardown.
    restored = {**store.documents[session]}
    for key in ("state", "status", "orderId", "orderIds"):
        if key in seeded_prior:
            restored[key] = seeded_prior[key]
        else:
            restored.pop(key, None)
    store.put(session, restored)


@pytest.mark.parametrize("english", [False, True], ids=["local", "english-otherwise"])
def test_signed_active_quote_preserves_its_existing_menu_and_deduplicates_closed_read(signed_local, monkeypatch, english):
    channel, store, sent, receive, _answer, sender, session = signed_local
    storefront = "businesses/pilot"
    store.put(storefront, {**store.documents[storefront], "status": "active", "name": "Fictional consent shop",
                           "shortCode": "pilot-store", "currency": "LKR"})
    monkeypatch.setattr(chat, "session_catalog", REAL_SESSION_CATALOG)
    monkeypatch.setattr(chat, "get_public_store", public_catalog_service.get_public_store)
    monkeypatch.setattr(public_catalog_service, "_STORE_CACHE", {})
    item = create_product(store.client, "pilot", "fictional-merchant", {
        "name": "Fictional packed lamp", "costPrice": "300.00", "sellingPrice": "569.75", "weightKg": "0.300",
        "variants": [{"sku": "CONSENT-QUOTE-73", "barcode": "CONSENT-FAKE-73", "stock": 4}],
    })
    courier_service.create_courier(store.client, "pilot", {
        "name": "Fictional private quote courier", "code": "consent-quote-courier", "waybillPrefix": "CQX",
        "waybillStart": 1, "waybillEnd": 9, "districtFirstKgPrices": {"Galle": "258.16"}, "extraKgPrice": "12.31",
    })
    variant = item["variantSummaries"][0]["id"]
    original = deepcopy(store.documents[session])
    seeded = ("cart", "customerDraft", "state", "status")
    store.put(session, {**original, "state": "choosing-payment", "status": "active",
        "cart": [{"variantId": variant, "quantity": 1}],
        "customerDraft": {"name": "Fictional recipient", "phoneNumber": "0700000222",
                          "address": {"line1": "Fictional lane", "city": "Galle", "district": "Galle"}}})
    try:
        assert receive("synthetic-normal-checkout-preview", "cash on delivery").status_code == 200
        assert _payload_menu(sent)
        assert "LKR 827.91" in " ".join(_sent_texts(sent))
        before = snapshot(store.documents[session])
        assert before["state"] == "awaiting-confirmation"
        assert before["customerDraft"]["confirmedAmounts"]["deliveryFeeMinor"] == 25816
        menu = {key: deepcopy(store.documents[sender][key])
                for key in ("menu", "menuExpiresAt", "menuProviderAccepted")}
        denied = private_operations_denied()
        for name in ("session_order_by_number", "find_order_by_number", "delivery_quote", "session_catalog",
                     "notify_seller_attention"):
            monkeypatch.setattr(chat, name, denied)
        monkeypatch.setattr(ai_service, "request_ai_text", denied)
        locale, form = (ENGLISH_EQUIVALENTS[0 if channel == "whatsapp" else 2] if english
                        else FORMS[3] if channel == "whatsapp" else FORMS[4])
        question = form.format(code=NOT_LINKED)
        sent.reset_mock()
        assert receive("synthetic-scoped-read-during-quote", question).status_code == 200
        assert _sent_texts(sent) == [unconfirmed_linked_order_text(locale)] and not _payload_menu(sent)
        assert snapshot(store.documents[session]) == before
        assert {key: store.documents[sender][key] for key in menu} == menu
        sent.reset_mock()
        assert receive("synthetic-scoped-read-during-quote", question).status_code == 200
        sent.assert_not_called()
        assert snapshot(store.documents[session]) == before
        assert {key: store.documents[sender][key] for key in menu} == menu
        denied.assert_not_called()
    finally:
        current = {**store.documents[session]}
        for key in seeded:
            if key in original:
                current[key] = original[key]
            else:
                current.pop(key, None)
        store.put(session, current)
