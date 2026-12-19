"""The real signed routes preserve an opted-in stock notice and ordinary controls."""
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from test_chat_conversation import catalogue
from test_meta_category_menu_retry import (
    OLD, NEW, _accepted, _choices, _event, _payload_menu, _payloads, _rate_limited, _text,
    signed_local,  # fixture for both signed channels
)
from test_whatsapp_pilot import pilot  # fixture dependency


MATCH = "GM2 Pro Earbuds · LKR 4,500.00"
NOTICE = f"Now available: {MATCH}"


def _seed_public_offers(store):
    shop = "businesses/pilot"
    seller = store.documents[shop]
    store.put(shop, {**seller, "status": seller.get("status", "active"), "currency": seller.get("currency", "LKR"),
                     "shortCode": seller.get("shortCode", "pilot-store")})
    for item in catalogue():
        product = f"{shop}/products/{item['id']}"
        if product not in store.documents:
            store.put(product, {**item, "status": "active", "stockStatus": "in-stock", "costPriceMinor": 12345})
        for variant in item["variants"]:
            path = f"{shop}/productVariants/{variant['id']}"
            if path not in store.documents:
                store.put(path, {**variant, "productId": item["id"], "status": "active", "stockStatus": "in-stock",
                                 "stockAvailable": variant["availableStock"], "costPriceMinor": 4321,
                                 "stockReserved": 82, "inventoryBatches": [{"quantity": 99}]})


def _watch(store, session, *, terms=("wireless",), language="en", active=True):
    _seed_public_offers(store)
    watch = {
        "businessId": "pilot", "terms": list(terms), "category": "Earbuds", "language": language,
        "proactive": True, "ceilingMinor": 500000,
        "expiresAt": datetime.now(timezone.utc) + timedelta(days=5 if active else -1),
    }
    store.put(session, {**store.documents[session], "availabilityWatch": watch})
    return watch


def _outbound_text(payload):
    if "message" in payload:
        return payload["message"].get("text", "")
    if payload.get("type") == "interactive":
        return payload["interactive"]["body"].get("text", "")
    return (payload.get("text") or {}).get("body", "")


def _sent_texts(sent):
    return [_outbound_text(payload) for payload in _payloads(sent)]


@pytest.mark.parametrize("question,controls", [
    ("Runner Shoes", True), ("Hi", True), (NEW, True), ("Do Runner Shoes have a wide fit?", False),
])
def test_stock_notice_survives_card_or_plain_reply_and_is_sent_once(signed_local, question, controls):
    channel, store, sent, receive, answer, sender, session = signed_local
    _watch(store, session, language="ta" if question == "Hi" else "en")
    notice = f"இப்போது கிடைக்கிறது: {MATCH}" if question == "Hi" else NOTICE
    assert receive("synthetic-watch-return", question).status_code == 200
    assert sum(text.count(notice) for text in _sent_texts(sent)) == 1
    assert bool(_payload_menu(sent)) is controls
    assert set(store.documents[sender].get("menu") or {}) == _payload_menu(sent)
    if question == "Runner Shoes":
        assert any("Running shoes." in text for text in _sent_texts(sent))
    transcript = [doc["message"] for path, doc in store.documents.items()
                  if path.startswith(session + "/messages/") and doc["role"] == "assistant"]
    assert sum(text.count(notice) for text in transcript) == 1
    assert store.documents[session]["availabilityWatch"] is None
    assert _text(answer) == [question]
    post_count = sent.call_count
    assert receive("synthetic-watch-return", question).status_code == 200
    assert sent.call_count == post_count and _text(answer) == [question]


@pytest.mark.parametrize("active", [True, False])
def test_unmatched_or_expired_watch_does_not_create_notice(signed_local, active):
    _channel, store, sent, receive, answer, _sender, session = signed_local
    watch = _watch(store, session, active=active, terms=("fixture-no-such-feature",) if active else ("wireless",))
    assert receive("synthetic-watch-not-eligible", "Runner Shoes").status_code == 200
    assert _payload_menu(sent)
    assert not any(MATCH in text for text in _sent_texts(sent))
    assert store.documents[session]["availabilityWatch"] == watch
    assert _text(answer) == ["Runner Shoes"]


def test_format_fallback_keeps_the_notice_exactly_once(signed_local):
    _channel, store, sent, receive, answer, _sender, session = signed_local
    _watch(store, session)
    delivered = []

    def provider(*_args, **kwargs):
        payload = kwargs["json"]
        if _choices(payload):
            return httpx.Response(400, json={"error": {"code": 100}},
                                  request=httpx.Request("POST", "https://example.test"))
        delivered.append(_outbound_text(payload))
        return _accepted()

    sent.side_effect = provider
    assert receive("synthetic-watch-format-fallback", "Runner Shoes").status_code == 200
    assert sum(text.count(NOTICE) for text in delivered) == 1
    assert any("Runner Shoes" in text for text in delivered)
    assert _text(answer) == ["Runner Shoes"]
    assert store.documents[session]["availabilityWatch"] is None


def test_definitively_unaccepted_notice_remains_owed_when_a_newer_menu_is_shown(signed_local):
    channel, store, sent, receive, answer, sender, session = signed_local
    _watch(store, session)
    declined = "synthetic-watch-declined"
    sent.return_value = _rate_limited()
    assert receive(declined, NEW).status_code == 503
    old_menu = _payload_menu(sent)
    assert old_menu and sent.call_count == 1
    pending = _event(store, sender, channel, declined)
    assert pending["state"] == "ready" and pending["categoryMenuRejected"] is True
    assert not pending.get("categoryBrowseMenu")
    assert pending["categoryStockNotice"] == {"text": NOTICE, "claimId": store.documents[session]["availabilityAlertClaimId"]["claimId"]}
    assert store.documents[session]["availabilityWatch"] is None
    sent.reset_mock()
    sent.return_value = _accepted()
    assert receive("synthetic-stock-following-menu", OLD).status_code == 200
    fresh_menu = _payload_menu(sent)
    assert fresh_menu and fresh_menu.isdisjoint(old_menu)
    assert not any(NOTICE in text for text in _sent_texts(sent))
    menu_state = tuple(store.documents[sender][key] for key in ("menu", "menuExpiresAt", "menuProviderAccepted"))
    sent.reset_mock()
    assert receive(declined, NEW).status_code == 200
    assert _sent_texts(sent) == [NOTICE] and not _payload_menu(sent)
    assert _event(store, sender, channel, declined)["state"] == "sent"
    assert tuple(store.documents[sender][key] for key in ("menu", "menuExpiresAt", "menuProviderAccepted")) == menu_state
    assert _text(answer) == [NEW, OLD]
    posts = sent.call_count
    assert receive(declined, NEW).status_code == 200
    assert sent.call_count == posts


@pytest.mark.parametrize("first_outcome", ["unknown-controls", "accepted-controls", "definite-and-text-unknown"])
def test_stock_notice_recovery_distinguishes_the_pending_part(signed_local, first_outcome):
    channel, store, sent, receive, answer, sender, session = signed_local
    _watch(store, session)
    older = "synthetic-stock-status-older"
    exception = httpx.ReadTimeout("fictional outcome not observed")
    sent.side_effect = {
        "unknown-controls": [exception], "accepted-controls": [_accepted(), exception],
        "definite-and-text-unknown": [_rate_limited()],
    }[first_outcome]
    assert receive(older, NEW).status_code == 503
    old_controls = _payload_menu(sent)
    assert old_controls
    old_event = _event(store, sender, channel, older)
    assert old_event["state"] == "ready"
    assert old_event["categoryMenuRejected"] == (first_outcome == "definite-and-text-unknown")
    sent.side_effect = None
    sent.return_value = _accepted()
    sent.reset_mock()
    assert receive("synthetic-stock-status-newer", OLD).status_code == 200
    fresh_controls = _payload_menu(sent)
    assert fresh_controls and old_controls.isdisjoint(fresh_controls)
    menu = tuple(store.documents[sender][key] for key in ("menu", "menuExpiresAt", "menuProviderAccepted"))
    sent.reset_mock()
    if first_outcome == "definite-and-text-unknown":
        sent.side_effect = exception
        assert receive(older, NEW).status_code == 503
        assert _sent_texts(sent) == [NOTICE] and not _payload_menu(sent)
        state = _event(store, sender, channel, older)
        assert state["state"] == "ready" and not state["categoryMenuRejected"]
        assert not state.get("categoryStockNotice")
        sent.side_effect = None
        sent.reset_mock()
    assert receive(older, NEW).status_code == 200
    assert sum(text.count(NOTICE) for text in _sent_texts(sent)) == 1
    assert _payload_menu(sent) == (old_controls if first_outcome == "unknown-controls" else set())
    assert tuple(store.documents[sender][key] for key in ("menu", "menuExpiresAt", "menuProviderAccepted")) == menu
    assert _text(answer) == [NEW, OLD]


def test_definitive_stock_reply_retry_without_newer_controls_still_uses_current_menu(signed_local):
    _channel, store, sent, receive, answer, sender, session = signed_local
    _watch(store, session)
    mid = "synthetic-stock-current-controls"
    sent.return_value = _rate_limited()
    assert receive(mid, NEW).status_code == 503
    controls = _payload_menu(sent)
    assert controls and controls == set(store.documents[sender]["menu"])
    sent.return_value = _accepted()
    sent.reset_mock()
    assert receive(mid, NEW).status_code == 200
    assert _payload_menu(sent) == controls and _text(answer) == [NEW]
    assert sum(text.count(NOTICE) for text in _sent_texts(sent)) == 1
