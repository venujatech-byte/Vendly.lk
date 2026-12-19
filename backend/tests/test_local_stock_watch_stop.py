"""Only complete localized stock-alert opt-outs revoke a saved or queued watch."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import pytest

from app.services import public_chat_service as service, whatsapp_service
from app.services.queued_stock_offer import STOCK_WATCH_CLAIM
from app.services.stock_watch_advice import stock_watch_stop_locale
from test_chat_conversation import catalogue
from test_meta_category_menu_retry import NEW, _accepted, _event, _payload_menu, _payloads, _rate_limited, _text, signed_local
from test_meta_saved_stock_notice import NOTICE, _outbound_text, _sent_texts, _watch
from test_whatsapp_pilot import pilot


COMMANDS = [
    ("දැනුම්දීම් නවත්වන්න", "si", "තොග දැනුම්දීම් නතර කළා."),
    ("அறிவிப்புகளை நிறுத்துங்கள்", "ta", "கையிருப்பு அறிவிப்புகள் நிறுத்தப்பட்டன."),
    ("alerts nawaththanna", "si-Latn", "Stock alerts nawaththuwa."),
]
NEAR_MISSES = [
    "දැනුම්දීම් නවත්වන්න එපා", "அறிவிப்புகளை நிறுத்த வேண்டாம்", "alerts nawaththanna epa",
    "දැනුම්දීම් නවත්වන්න?", "‘அறிவிப்புகளை நிறுத்துங்கள்’", "\"alerts nawaththanna\"",
    "Can you show me a watch that supports alerts?", "don't stop alerts", "cancel my order",
]
PROTECTED = ("state", "status", "cart", "customerDraft", "paymentReceiptDraft", "orderId", "orderIds",
             "pendingCancelOrderId", "checkoutQuote", "confirmedAmounts", "recentTurns")


def _protected(store, session):
    return {key: deepcopy(store.documents[session].get(key)) for key in PROTECTED}


def _only_local_stop(monkeypatch, *, paused=False):
    def unexpected(*_args, **_kwargs):
        pytest.fail("An exact stop must not use a catalogue/provider or execute an order")
    for name in ("session_catalog", "storefront_intent", "detect_chat_language", "translate_chat_message",
                 "generate_catalogue_answer", "claim_availability_alert", "_answer_chat_receipt_amount",
                 "create_public_chat_order", "update_order_status"):
        monkeypatch.setattr(service, name, unexpected)
    if not paused:
        monkeypatch.setattr(service, "notify_seller_attention", unexpected)
        monkeypatch.setattr(whatsapp_service, "notify_seller_attention", unexpected)


def _leave_notice_pending(signed_local):
    channel, store, sent, receive, _answer, sender, session = signed_local
    _watch(store, session)
    pending = "synthetic-local-stock-stop-old"
    def reject_notice(*_args, **kwargs):
        return _rate_limited() if NOTICE in _outbound_text(kwargs["json"]) else _accepted()
    sent.side_effect = reject_notice
    assert receive(pending, NEW).status_code == 503
    assert _payload_menu(sent) and len(store.documents[session][STOCK_WATCH_CLAIM]["claimId"]) == 32
    assert store.documents[session]["availabilityWatch"] is None
    assert _event(store, sender, channel, pending)["state"] == "ready"
    sent.side_effect = None
    sent.return_value = _accepted()
    sent.reset_mock()
    return pending


@pytest.mark.parametrize("command,locale,ack", COMMANDS)
def test_signed_local_stop_revokes_an_already_claimed_notice_but_keeps_current_menu(signed_local, monkeypatch, command, locale, ack):
    channel, store, sent, receive, answer, sender, session = signed_local
    pending = _leave_notice_pending(signed_local)
    domain = _protected(store, session)
    saved_menu = deepcopy(store.documents[sender])
    _only_local_stop(monkeypatch)
    assert receive("synthetic-local-stop", command).status_code == 200
    assert _sent_texts(sent) == [ack] and not _payload_menu(sent)
    assert all(store.documents[session].get(field) is None for field in ("availabilityWatch", "availabilityOffer", STOCK_WATCH_CLAIM))
    assert _protected(store, session) == domain
    for key in ("menu", "menuExpiresAt", "menuProviderAccepted"):
        assert store.documents[sender][key] == saved_menu[key]
    assert "claimId" not in str(_payloads(sent)) and not store.documents[session].get("whatsappPendingHandoff")
    sent.reset_mock()
    assert receive(pending, NEW).status_code == 200
    sent.assert_not_called()
    assert _event(store, sender, channel, pending)["state"] == "sent"
    assert _text(answer) == [NEW, command]


@pytest.mark.parametrize("command,locale,ack", COMMANDS)
def test_signed_paused_stop_clears_marker_without_an_automated_acknowledgement(signed_local, monkeypatch, command, locale, ack):
    _channel, store, sent, receive, answer, _sender, session = signed_local
    pending = _leave_notice_pending(signed_local)
    store.put(session, {**store.documents[session], "aiPaused": True})
    protected = _protected(store, session)
    inbox = Mock(return_value=True)
    monkeypatch.setattr(whatsapp_service, "notify_seller_attention", inbox)
    _only_local_stop(monkeypatch, paused=True)
    assert receive("synthetic-local-paused-stop", command).status_code == 200
    assert store.documents[session][STOCK_WATCH_CLAIM] is None
    assert _protected(store, session) == protected
    sent.assert_not_called()
    assert inbox.call_count == 1 and inbox.call_args.kwargs["reason"] == "ai-paused"
    store.put(session, {**store.documents[session], "aiPaused": False})
    assert receive(pending, NEW).status_code == 200
    sent.assert_not_called()
    assert _text(answer) == [NEW]


@pytest.mark.parametrize("text", NEAR_MISSES[:-1])
def test_signed_negative_question_quotes_and_product_words_do_not_revoke_notice(signed_local, text):
    _channel, store, sent, receive, answer, _sender, session = signed_local
    pending = _leave_notice_pending(signed_local)
    claim = deepcopy(store.documents[session][STOCK_WATCH_CLAIM])
    assert receive("synthetic-stock-no-consent", text).status_code == 200
    assert _text(answer) == [NEW, text]
    assert store.documents[session][STOCK_WATCH_CLAIM] == claim
    sent.reset_mock()
    assert receive(pending, NEW).status_code == 200
    assert _sent_texts(sent) == [NOTICE] and not _payload_menu(sent)


@pytest.fixture
def public_stop(pilot, monkeypatch):
    app, store, sent = pilot
    monkeypatch.setattr("app.api.public.get_firestore_client", lambda: store.client)
    monkeypatch.setattr(service, "session_catalog", lambda *_: {"business": {"name": "Fictional shop"}, "products": catalogue()})
    sid, token = "public-stock-optout", "fictional-local-opt-out-token"
    path = f"publicChatSessions/{sid}"
    store.put(path, {"businessId": "pilot", "channel": "website", "status": "active", "state": "browsing", "language": "en",
                     "tokenHash": service.token_hash(token), "expiresAt": datetime.now(timezone.utc) + timedelta(hours=1),
                     "cart": [{"variantId": "v-buds", "quantity": 1}], "customerDraft": {"deliveryNote": "Fictional note"},
                     "recentTurns": [{"role": "customer", "text": "Fictional earlier question"}]})
    watch = _watch(store, path, terms=("fictional-no-such-feature",))
    store.put(path, {**store.documents[path], "availabilityOffer": watch})
    client = app.test_client()

    def ask(text, **fields):
        response = client.post(f"/api/v1/public/chat/sessions/{sid}/messages", headers={"X-Chat-Session-Token": token},
                               json={"message": text, **fields})
        assert response.status_code == 200 and response.headers.getlist("Cache-Control") == ["no-store"]
        return response.get_json()

    yield ask, store, path
    sent.assert_not_called()


@pytest.mark.parametrize("command,locale,ack", COMMANDS)
@pytest.mark.parametrize("state", ["browsing", "awaiting-confirmation", "receipt amount pending"])
def test_public_local_stock_stop_is_not_a_checkout_or_receipt_turn(public_stop, monkeypatch, command, locale, ack, state):
    ask, store, path = public_stop
    stored = store.documents[path]
    if state == "receipt amount pending":
        store.put(path, {**stored, "state": "completed", "status": "completed", "orderId": "fictional-linked",
                         "paymentReceiptDraft": {"orderId": "fictional-linked", "imageId": "fixture-only"}})
    elif state == "awaiting-confirmation":
        store.put(path, {**stored, "state": state, "checkoutQuote": {"fixture": "already displayed"}})
    domain = _protected(store, path)
    _only_local_stop(monkeypatch)
    response = ask(command)
    assert response["message"] == ack and response["state"] == domain["state"]
    assert response["language"] == ("si" if locale == "si-Latn" else locale)
    assert response["readOnlyMenu"] and "stockNotice" not in response and "claimId" not in str(response)
    assert _protected(store, path) == domain
    assert all(store.documents[path].get(field) is None for field in ("availabilityWatch", "availabilityOffer", STOCK_WATCH_CLAIM))


@pytest.mark.parametrize("command,locale,ack", COMMANDS)
def test_paused_public_opt_out_is_silent_and_records_only_existing_inbox_handling(public_stop, monkeypatch, command, locale, ack):
    ask, store, path = public_stop
    store.put(path, {**store.documents[path], "aiPaused": True})
    domain = _protected(store, path)
    inbox = Mock(return_value=True)
    monkeypatch.setattr(service, "notify_seller_attention", inbox)
    _only_local_stop(monkeypatch, paused=True)
    response = ask(command)
    assert response == {"message": "", "action": "waiting-for-seller", "state": "browsing", "aiPaused": True}
    assert store.documents[path]["availabilityWatch"] is None and _protected(store, path) == domain
    assert inbox.call_count == 1 and inbox.call_args.kwargs["reason"] == "ai-paused"


@pytest.mark.parametrize("text", NEAR_MISSES)
def test_near_matches_are_never_complete_opt_out_aliases(text):
    assert stock_watch_stop_locale(text) is None


def test_existing_english_label_remains_a_complete_control():
    assert stock_watch_stop_locale("  STOP ALERTS  ") == "en"
    assert stock_watch_stop_locale("Stop alerts?") is None


def test_ordinary_signed_order_cancel_still_requires_confirmation_and_does_not_revoke_notice(signed_local):
    _channel, store, sent, receive, answer, _sender, session = signed_local
    _leave_notice_pending(signed_local)
    claim = deepcopy(store.documents[session][STOCK_WATCH_CLAIM])
    identifier = "synthetic-current-order"
    order_path = f"businesses/pilot/orders/{identifier}"
    order = {"orderNumber": "VD-51021", "fulfilmentStatus": "needs-confirmation", "paymentStatus": "unpaid"}
    store.put(order_path, order)
    signed_browsing_fixture = deepcopy(store.documents[session])
    store.put(session, {**signed_browsing_fixture, "state": "completed", "status": "completed",
                        "orderId": identifier, "orderIds": [identifier]})
    try:
        assert receive("synthetic-order-cancel-intent", "cancel my order").status_code == 200
        assert store.documents[session]["state"] == "confirming-cancel"
        assert store.documents[session]["pendingCancelOrderId"] == identifier
        assert store.documents[order_path] == order
        assert store.documents[session][STOCK_WATCH_CLAIM] == claim
        assert _text(answer) == [NEW, "cancel my order"]
    finally:
        # Restore the deliberately linked fixture for signed_local's ordinary
        # browsing teardown, after checking the actual confirmation boundary.
        store.put(session, signed_browsing_fixture)


def test_public_local_stop_is_scoped_to_the_authorized_conversation(public_stop):
    ask, store, path = public_stop
    other_path = "publicChatSessions/different-fictional-opt-out-session"
    original = deepcopy(store.documents[path])
    store.put(other_path, {**original, "tokenHash": service.token_hash("other-fictional-token")})
    untouched = deepcopy(store.documents[other_path])
    assert ask("alerts nawaththanna")["message"] == "Stock alerts nawaththuwa."
    assert not store.documents[path].get("availabilityWatch")
    assert store.documents[other_path] == untouched


def test_paused_inbox_truncation_does_not_turn_a_long_negative_into_a_stop(signed_local, monkeypatch):
    _channel, store, sent, receive, _answer, _sender, session = signed_local
    pending = _leave_notice_pending(signed_local)
    claim = deepcopy(store.documents[session][STOCK_WATCH_CLAIM])
    store.put(session, {**store.documents[session], "aiPaused": True})
    inbox = Mock(return_value=True)
    monkeypatch.setattr(whatsapp_service, "notify_seller_attention", inbox)
    assert receive("synthetic-paused-long-negative", "alerts nawaththanna" + " " * 2000 + "epa").status_code == 200
    assert store.documents[session][STOCK_WATCH_CLAIM] == claim
    sent.assert_not_called()
    store.put(session, {**store.documents[session], "aiPaused": False})
    assert receive(pending, NEW).status_code == 200
    assert _sent_texts(sent) == [NOTICE]
