"""Stop only the current fictional phone verification across genuine app entry points."""
from copy import deepcopy
from unittest.mock import Mock

import pytest
from google.api_core.datetime_helpers import DatetimeWithNanoseconds
from google.protobuf.timestamp_pb2 import Timestamp
from proto.datetime_helpers import DatetimeWithNanoseconds as ProtoDatetimeWithNanoseconds

from app.services import ai_service, public_chat_service as chat
from app.services.pending_order_verification_consent import pending_phone_opt_out_locale, pending_phone_opt_out_text
from test_guest_checkout_courier_availability import (
    SESSION_DOC as QUOTE_SESSION, checkout, checkout_preview, business_state, say)
from test_meta_category_menu_retry import NEW, _payload_menu, signed_local
from test_meta_saved_stock_notice import _sent_texts
from test_private_bank_replies import BASE, PATH, TOKEN, bank_app
from test_whatsapp_pilot import pilot  # the signed mock fixture is public test infrastructure

REFERENCE = "VD-814723"
START = f"Order status for {REFERENCE}?"
FICTIONAL_ANSWER = "0700000817"
FIXTURE_ORDER = {"id":"fictional-confirmed-owner", "orderNumber":REFERENCE,
                 "fulfilmentStatus":"packed", "currency":"LKR", "totalAmountMinor":261714}
QUESTIONS = {
    "explicit-en":"Please stop verifying my order. I won’t share my phone number.",
    "passive-en":"I’d rather not share my phone number.",
    "explicit-si":"මගේ ඇණවුම තහවුරු කිරීම නවත්වන්න. මම මගේ ජංගම දුරකථන අංකය දෙන්නේ නැහැ.",
    "explicit-si-latn":"Mage order eka verify karana eka nawaththanna. Mage mobile number eka denna ba.",
    "explicit-ta":"என் ஆர்டரைச் சரிபார்ப்பதை நிறுத்துங்கள். என் மொபைல் எண்ணைத் தர விரும்பவில்லை.",
    "no-order-cancel":"Don’t cancel my order.",
    "reported-not-consent":"The seller wrote ‘stop verifying my order’; I’m still happy to verify.",
    "seller-said-confirmed":"The seller told me my order is confirmed.",
    "valid-own-contrast":FICTIONAL_ANSWER,
    "no-prefix-en":"No, I won’t share my phone number.",
    "no-unpunctuated-en":"No I won’t share my phone number.",
    "stop-asking-en":"Please stop asking for my phone number.",
    "please-tail-en":"Stop verifying my order, please.",
    "prefer-not-en":"I’d prefer not to share my mobile number.",
    "ask-me-en":"Don’t ask me for my phone number.",
    "stop-for-en":"Stop verification for my order.",
    "cant-share-en":"I can’t share my phone number.",
    "cant-share-si":"මගේ දුරකථන අංකය දෙන්න බැහැ.",
    "dont-ask-si":"කරුණාකර මගේ ජංගම දුරකථන අංකය අහන්න එපා.",
    "cant-share-si-latn":"Na, mage mobile number eka denna baha.",
    "dont-ask-si-latn":"Please mage phone number eka ahanna epa.",
    "cant-share-ta":"இல்லை, என் மொபைல் எண்ணைத் தர முடியாது.",
    "dont-ask-ta":"தயவுசெய்து என் மொபைல் எண்ணைக் கேட்க வேண்டாம்.",
    "prefer-not-give-en":"I prefer not to give my mobile number.",
    "dont-want-verify-en":"I don’t want to verify my order.",
    "cant-share-colloquial-si":"මගේ ෆෝන් නම්බර් එක දෙන්න බැහැ.",
    "dont-want-share-si-latn":"Mage phone number eka denna kamathi na.",
    "dont-want-share-ta":"என் தொலைபேசி எண்ணைக் கொடுக்க விரும்பவில்லை.",
}
CORE = ("status","cart","customerDraft","checkoutQuote","paymentReceiptDraft","orderIds",
        "paymentStatus","pendingCancelOrderId","availabilityWatch","availabilityOffer","aiPaused","recentTurns")
MENU = ("menu","menuExpiresAt","menuProviderAccepted")


def fields(row, names):
    return {key:deepcopy(row.get(key)) for key in names}


def web_post(client, message):
    response=client.post(BASE+"/messages", headers={"X-Chat-Session-Token":TOKEN}, json={"message":message})
    assert response.status_code==200, response.get_json()
    assert response.headers["Cache-Control"]=="no-store"
    return response.get_json()


def install_safe_spies(monkeypatch):
    fake_lookup = Mock(side_effect=lambda _db,_shop,ref,answer:
        deepcopy(FIXTURE_ORDER) if (ref,answer)==(REFERENCE,FICTIONAL_ANSWER) else None)
    monkeypatch.setattr(chat,"find_order_by_number",fake_lookup)
    deny=Mock(side_effect=AssertionError("No actual provider, seller contact, placement, or cancellation"))
    for name in ("notify_seller_attention","create_public_chat_order","update_order_status","update_order",
                 "finish_chat_receipt","stage_chat_receipt","translate_chat_message"):
        monkeypatch.setattr(chat,name,deny)
    monkeypatch.setattr(ai_service,"request_ai_text",deny)
    return fake_lookup,deny


OPTOUT_LOCALES = {
    "explicit-en": "en", "passive-en": "en", "explicit-si": "si",
    "explicit-si-latn": "si-Latn", "explicit-ta": "ta",
    "no-prefix-en": "en", "no-unpunctuated-en": "en", "stop-asking-en": "en", "please-tail-en": "en",
    "prefer-not-en": "en", "ask-me-en": "en", "stop-for-en": "en", "cant-share-en": "en",
    "cant-share-si": "si", "dont-ask-si": "si", "cant-share-si-latn": "si-Latn",
    "dont-ask-si-latn": "si-Latn", "cant-share-ta": "ta", "dont-ask-ta": "ta",
    "prefer-not-give-en": "en", "dont-want-verify-en": "en", "cant-share-colloquial-si": "si",
    "dont-want-share-si-latn": "si-Latn", "dont-want-share-ta": "ta",
}
VERIFICATION_KEYS = ("pendingOrderNumber", "orderVerificationAttempts", "orderVerificationLocale")


def assert_stopped(row, locale, response):
    assert not any(row.get(key) for key in VERIFICATION_KEYS)
    assert row["state"] == "browsing"
    assert response["message"] == pending_phone_opt_out_text("stopped", locale)
    assert REFERENCE not in response["message"] and FICTIONAL_ANSWER not in response["message"]


@pytest.mark.parametrize("label",list(QUESTIONS))
def test_web_normal_pending_behavior(bank_app,monkeypatch,label):
    client,store,_,_provider,order_creator=bank_app
    store.put(PATH,{**store.documents[PATH],"cart":[{"variantId":"v-buds","quantity":2}],
                    "customerDraft":{"deliveryNote":"Fictional saved instructions"}})
    fake_lookup,deny=install_safe_spies(monkeypatch)
    initial=web_post(client,START)
    assert initial["action"]=="collect-order-phone" and "mobile" in initial["message"]
    before=deepcopy(store.documents[PATH])
    assert before["state"]=="verifying-order" and before["pendingOrderNumber"]==REFERENCE
    fake_lookup.assert_not_called()
    result=web_post(client,QUESTIONS[label]); after=store.documents[PATH]
    assert fields(before,CORE) == fields(after,CORE)
    if locale := OPTOUT_LOCALES.get(label):
        assert (result["action"], result["state"]) == ("conversation", "browsing") and result["readOnlyMenu"] is True
        assert_stopped(after, locale, result)
        fake_lookup.assert_not_called()
        assert not after.get("orderId")
    elif label == "valid-own-contrast":
        assert (result["action"], after["state"]) == ("show-order-info", "completed")
        assert after["orderId"] == FIXTURE_ORDER["id"] and not after["pendingOrderNumber"]
        assert fake_lookup.call_count == 1 and fake_lookup.call_args.args[-2] == REFERENCE
    else:
        assert (result["action"], after["state"]) == ("collect-order-phone", "verifying-order")
        assert after["orderVerificationAttempts"] == 1 and after["pendingOrderNumber"] == REFERENCE
        assert not after.get("orderId")
        assert fake_lookup.call_count == 1 and fake_lookup.call_args.args[-2] == REFERENCE
    order_creator.assert_not_called(); deny.assert_not_called()


@pytest.mark.parametrize("label",["channel-locale","channel-unshared","passive-en","no-prefix-en","stop-asking-en",
                                 "no-order-cancel","reported-not-consent","valid-own-contrast"])
def test_signed_normal_pending_behavior(signed_local,monkeypatch,label):
    channel,store,sent,receive,answer,sender,session=signed_local
    assert receive("fictional-category-before-verification",NEW).status_code==200
    assert _payload_menu(sent)
    menu_before_initial=fields(store.documents[sender],MENU)
    fake_lookup,deny=install_safe_spies(monkeypatch)
    sent.reset_mock(); answer.reset_mock()
    assert receive("fictional-request-verification",START).status_code==200
    assert "mobile number" in " ".join(_sent_texts(sent)).casefold()
    before=deepcopy(store.documents[session])
    assert before["state"]=="verifying-order" and before["pendingOrderNumber"]==REFERENCE
    fake_lookup.assert_not_called()
    reference_before = before.get("orderId")
    if label == "channel-locale":
        label = "explicit-si-latn" if channel == "whatsapp" else "explicit-ta"
    elif label == "channel-unshared":
        label = "cant-share-si-latn" if channel == "whatsapp" else "cant-share-ta"
    locale = OPTOUT_LOCALES.get(label)
    if locale:
        # The actual accepted category menu came from the signed adapter.
        # Model a concurrently persisted unrelated menu after the phone prompt.
        store.put(sender, {**store.documents[sender], **menu_before_initial})
    menu_during = fields(store.documents[sender], MENU)
    try:
        sent.reset_mock()
        assert receive("fictional-reply-during-verification",QUESTIONS[label]).status_code==200
        after = store.documents[session]
        text = " ".join(_sent_texts(sent))
        assert fields(before,CORE) == fields(after,CORE)
        if locale:
            assert_stopped(after, locale, {"message": text})
            assert after.get("orderId") == reference_before
            assert fields(store.documents[sender], MENU) == menu_during and not _payload_menu(sent)
            fake_lookup.assert_not_called()
        elif label == "valid-own-contrast":
            assert after["state"] == "completed" and after["orderId"] == FIXTURE_ORDER["id"]
            assert not after["pendingOrderNumber"] and REFERENCE in text
            assert fake_lookup.call_count == 1 and fake_lookup.call_args.args[-2] == REFERENCE
        else:
            assert after["state"] == "verifying-order" and after["orderVerificationAttempts"] == 1
            assert after["pendingOrderNumber"] == REFERENCE and after.get("orderId") == reference_before
            assert fake_lookup.call_count == 1 and fake_lookup.call_args.args[-2] == REFERENCE
        # A real accepted transport duplicate must not submit a second attempt.
        sent.reset_mock(); fake_lookup.reset_mock()
        assert receive("fictional-reply-during-verification",QUESTIONS[label]).status_code==200
        sent.assert_not_called(); fake_lookup.assert_not_called(); deny.assert_not_called()
    finally:
        # Preserve the signed fixture's original baseline; only this
        # synthetic successful authorization may have changed this key.
        if label=="valid-own-contrast":
            row={**store.documents[session]}
            if "orderId" in before: row["orderId"]=reference_before
            else: row.pop("orderId",None)
            store.put(session,row)


def test_web_real_quote_is_not_restored_or_modified_when_phone_check_stops(checkout,monkeypatch):
    client,store,_variant,courier,_fallback=checkout
    checkout_preview(client,store,courier)
    quote=deepcopy(store.documents[QUOTE_SESSION])
    assert quote["checkoutQuote"]["revision"]
    merchant_before=business_state(store)
    fake_lookup,deny=install_safe_spies(monkeypatch)
    code,initial=say(client,START)
    assert (code,initial["action"],initial["state"])==(200,"collect-order-phone","verifying-order")
    assert initial["checkoutQuoteInvalidated"]
    before=deepcopy(store.documents[QUOTE_SESSION])
    assert before.get("checkoutQuote") is None
    assert before["cart"]==quote["cart"] and before["customerDraft"]==quote["customerDraft"]
    code,body=say(client,QUESTIONS["explicit-en"]); after=store.documents[QUOTE_SESSION]
    assert code == 200 and body["action"] == "conversation"
    assert_stopped(after, "en", body)
    assert fields(before, CORE) == fields(after, CORE)
    assert after.get("checkoutQuote") is None and business_state(store) == merchant_before
    assert "checkoutQuoteRevision" not in body and "checkoutQuoteInvalidated" not in body
    fake_lookup.assert_not_called()
    deny.assert_not_called()


@pytest.mark.parametrize("protected", [
    {"checkoutQuote": {"revision":"fictional-active-quote", "cart":{"v-buds":1}}},
    {"paymentReceiptDraft": {"orderId":"fictional-linked-earlier", "receipt":{"id":"fixture"}}},
], ids=["outstanding-quote","outstanding-receipt"])
def test_unexpected_protected_verification_does_not_clear_any_other_step(bank_app, monkeypatch, protected):
    client, store, _, _, order_creator = bank_app
    fake_lookup, deny = install_safe_spies(monkeypatch)
    assert web_post(client, START)["state"] == "verifying-order"
    seeded = {**store.documents[PATH], "orderId":"fictional-linked-earlier",
              "orderIds":["fictional-linked-earlier"], **protected}
    store.put(PATH, seeded)
    response = web_post(client, QUESTIONS["explicit-en"])
    after = store.documents[PATH]
    assert (response["action"], response["state"]) == ("conversation", "verifying-order")
    assert response["message"] == pending_phone_opt_out_text("protected", "en")
    assert fields(after, (*CORE, "state", "orderId", *VERIFICATION_KEYS)) == fields(
        seeded, (*CORE, "state", "orderId", *VERIFICATION_KEYS))
    assert response["readOnlyMenu"] is True and "checkoutQuoteInvalidated" not in response
    fake_lookup.assert_not_called()
    deny.assert_not_called()
    order_creator.assert_not_called()


@pytest.mark.parametrize(("competing", "wording"), [
    ({"state":"completed", "status":"completed", "orderId":"fictional-competing-verified",
      "orderIds":["fictional-competing-verified"], "pendingOrderNumber":"",
      "orderVerificationAttempts":0, "orderVerificationLocale":""}, "stale"),
    ({"state":"verifying-order", "pendingOrderNumber":"VD-907100",
      "orderVerificationAttempts":2, "orderVerificationLocale":"ta"}, "stale"),
    ({"state":"awaiting-confirmation", "checkoutQuote":{"revision":"fictional-new-quote", "cart":{}}}, "stale"),
    ({"state":"verifying-order", "aiPaused":True}, "protected"),
], ids=["verified-before-clear","different-pending-order","new-quote-before-clear","paused-before-clear"])
def test_active_scope_is_rechecked_after_a_competing_commit(bank_app, monkeypatch, competing, wording):
    client, store, _, _, order_creator = bank_app
    fake_lookup, deny = install_safe_spies(monkeypatch)
    assert web_post(client, START)["state"] == "verifying-order"
    seeded = {**store.documents[PATH], **competing}
    transactions = store.attempts
    store.before_commit = lambda db: db.put(PATH, seeded)
    response = web_post(client, QUESTIONS["passive-en"])
    assert store.attempts >= transactions + 2  # real SDK retry after an intervening commit
    assert (response["action"], response["state"]) == ("conversation", competing["state"])
    assert response["message"] == pending_phone_opt_out_text(wording, "en")
    assert response["readOnlyMenu"] is True
    assert fields(store.documents[PATH], (*CORE, "state", "orderId", *VERIFICATION_KEYS)) == fields(
        seeded, (*CORE, "state", "orderId", *VERIFICATION_KEYS))
    assert REFERENCE not in response["message"] and "VD-907100" not in response["message"]
    fake_lookup.assert_not_called()
    deny.assert_not_called()
    order_creator.assert_not_called()


def test_old_stop_does_not_clear_a_new_check_for_the_same_reference(bank_app, monkeypatch):
    client, store, _, _, order_creator = bank_app
    lookup, deny = install_safe_spies(monkeypatch)
    assert web_post(client, START)["state"] == "verifying-order"
    original = store.documents[PATH]
    inner_responses = []

    def rerequest_same_check(_db):
        first = web_post(client, QUESTIONS["explicit-en"])
        assert_stopped(store.documents[PATH], "en", first)
        second = web_post(client, START)
        assert (second["action"], second["state"]) == ("collect-order-phone", "verifying-order")
        inner_responses.extend([first, second])

    store.before_commit = rerequest_same_check
    outer = web_post(client, QUESTIONS["passive-en"])
    after = store.documents[PATH]
    assert len(inner_responses) == 2
    assert (outer["action"], outer["state"]) == ("conversation", "verifying-order")
    assert outer["message"] == pending_phone_opt_out_text("changed", "en")
    assert outer["readOnlyMenu"] is True
    assert fields(original, ("state", "orderId", *CORE, *VERIFICATION_KEYS)) == fields(
        after, ("state", "orderId", *CORE, *VERIFICATION_KEYS))
    assert after["pendingOrderNumber"] == REFERENCE and after["orderVerificationAttempts"] == 0
    lookup.assert_not_called()
    deny.assert_not_called()
    order_creator.assert_not_called()


def test_same_reference_unrelated_intervening_write_fails_closed_but_fresh_stop_works(bank_app, monkeypatch):
    client, store, _, _, order_creator = bank_app
    lookup, deny = install_safe_spies(monkeypatch)
    assert web_post(client, START)["state"] == "verifying-order"
    seeded = {**store.documents[PATH], "hiddenFromSellerInbox": False, "fixtureLatestUpdate": True}
    store.before_commit = lambda db: db.put(PATH, seeded)
    older = web_post(client, QUESTIONS["passive-en"])
    assert older["message"] == pending_phone_opt_out_text("changed", "en")
    assert store.documents[PATH]["pendingOrderNumber"] == REFERENCE
    assert store.documents[PATH]["fixtureLatestUpdate"] is True
    renewed = web_post(client, QUESTIONS["passive-en"])
    assert_stopped(store.documents[PATH], "en", renewed)
    assert store.documents[PATH]["fixtureLatestUpdate"] is True
    lookup.assert_not_called()
    deny.assert_not_called()
    order_creator.assert_not_called()


@pytest.mark.parametrize("missing_where", ["at-entry", "in-transaction"])
def test_unavailable_snapshot_version_never_clears_pending_check(bank_app, monkeypatch, missing_where):
    client, store, _, _, order_creator = bank_app
    lookup, deny = install_safe_spies(monkeypatch)
    assert web_post(client, START)["state"] == "verifying-order"
    ordinary_auth = chat.authorize_public_chat_session

    def mock_unavailable_version(*args, **kwargs):
        snapshot, row = ordinary_auth(*args, **kwargs)
        if (kwargs.get("transaction") is not None) == (missing_where == "in-transaction"):
            snapshot.update_time = None
        return snapshot, row

    monkeypatch.setattr(chat, "authorize_public_chat_session", mock_unavailable_version)
    result = web_post(client, QUESTIONS["explicit-en"])
    assert result["message"] == pending_phone_opt_out_text("changed", "en")
    assert result["state"] == "verifying-order"
    assert store.documents[PATH]["pendingOrderNumber"] == REFERENCE
    assert store.documents[PATH]["orderVerificationAttempts"] == 0
    lookup.assert_not_called()
    deny.assert_not_called()
    order_creator.assert_not_called()


@pytest.mark.parametrize("native_type", [DatetimeWithNanoseconds, ProtoDatetimeWithNanoseconds],
                         ids=["api-core", "firestore-proto"])
def test_sdk_versions_different_below_a_microsecond_cannot_clear_current_check(bank_app, monkeypatch, native_type):
    client, store, _, _, order_creator = bank_app
    lookup, deny = install_safe_spies(monkeypatch)
    assert web_post(client, START)["state"] == "verifying-order"
    first, latest = (native_type.from_timestamp_pb(Timestamp(seconds=700, nanos=nanos))
                     for nanos in (81100111, 81100999))
    assert first == latest  # datetime equality drops those nanoseconds
    ordinary_auth = chat.authorize_public_chat_session

    def observe_native_versions(*args, **kwargs):
        snapshot, row = ordinary_auth(*args, **kwargs)
        snapshot.update_time = latest if kwargs.get("transaction") is not None else first
        return snapshot, row

    monkeypatch.setattr(chat, "authorize_public_chat_session", observe_native_versions)
    answer = web_post(client, QUESTIONS["passive-en"])
    assert answer["state"] == "verifying-order"
    assert answer["message"] == pending_phone_opt_out_text("changed", "en")
    assert store.documents[PATH]["pendingOrderNumber"] == REFERENCE
    assert store.documents[PATH]["orderVerificationAttempts"] == 0
    lookup.assert_not_called()
    deny.assert_not_called()
    order_creator.assert_not_called()


def test_token_rotation_before_clear_uses_normal_fresh_authorization(bank_app, monkeypatch):
    client, store, _, _, order_creator = bank_app
    fake_lookup, deny = install_safe_spies(monkeypatch)
    assert web_post(client, START)["state"] == "verifying-order"
    turns = {key for key in store.documents if key.startswith(PATH + "/messages/")}
    before = store.documents[PATH]
    seeded = {**before, "tokenHash": chat.token_hash("fictional-replacement-token")}
    store.before_commit = lambda db: db.put(PATH, seeded)
    response = client.post(BASE + "/messages", headers={"X-Chat-Session-Token": TOKEN},
                           json={"message": QUESTIONS["explicit-en"]})
    assert response.status_code == 401
    assert store.documents[PATH] == seeded
    assert {key for key in store.documents if key.startswith(PATH + "/messages/")} == turns
    fake_lookup.assert_not_called()
    deny.assert_not_called()
    order_creator.assert_not_called()


def test_stopping_checks_is_not_cancelling_an_order_or_disabling_later_own_verification(bank_app, monkeypatch):
    client, store, _, _, order_creator = bank_app
    fake_lookup, deny = install_safe_spies(monkeypatch)
    assert web_post(client, START)["state"] == "verifying-order"
    before = {**store.documents[PATH], "orderId":"fictional-linked-already",
              "orderIds":["fictional-linked-already"], "orderVerificationAttempts":3}
    store.put(PATH, before)
    reply = web_post(client, "Stop verifying the order.")
    after = store.documents[PATH]
    assert_stopped(after, "en", reply)
    assert after["orderId"] == before["orderId"] and after["orderIds"] == before["orderIds"]
    fake_lookup.assert_not_called()
    assert web_post(client, START)["action"] == "collect-order-phone"
    assert store.documents[PATH]["orderVerificationAttempts"] == 0
    assert web_post(client, FICTIONAL_ANSWER)["state"] == "completed"
    fake_lookup.assert_called_once()
    deny.assert_not_called()
    order_creator.assert_not_called()


@pytest.mark.parametrize("question", [
    "Don't stop verifying my order.",
    "Please don't cancel my order.",
    "Can I stop verifying my order?",
    "I won’t share my phone number here, but call me tomorrow.",
    "‘Please stop verifying my order.’",
    "The seller says stop verifying my order.",
    "Stop my order.",
    "Stop alerts.",
    "Please stop verifying my other order, not this one.",
    "Can I order two units and avoid sharing my phone number?",
    "No.",
    "No, I won’t cancel my order.",
    "No, I won’t share my phone number until you tell me the delivery charge.",
    "The seller said ‘Don’t ask me for my phone number.’",
    "I can’t share my phone number, but please keep trying to verify.",
    "Please stop asking for my phone number and place my order.",
    "My brother says he can’t share his mobile number.",
    "Na, mage phone number eka denna baha, order eka cancel karanna.",
    "என் மொபைல் எண்ணைத் தர முடியாது என்று கடைக்காரர் சொன்னார்.",
])
def test_opt_out_grammar_is_a_complete_first_party_refusal_not_an_action_request(question):
    assert pending_phone_opt_out_locale(question) is None
