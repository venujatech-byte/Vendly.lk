"""Only a current opted-in claim can generate a queued Meta stock notice."""
from datetime import datetime, timedelta, timezone
import json
from unittest.mock import Mock

import httpx
import pytest

from app.services import whatsapp_service
from app.services.public_chat_service import STOCK_WATCH_CLAIM
from test_meta_category_menu_retry import (
    OLD, NEW, _accepted, _event, _payload_menu, _payloads, _rate_limited, _text, signed_local,
)
from test_meta_saved_stock_notice import NOTICE, _outbound_text, _sent_texts, _watch
from test_whatsapp_pilot import pilot  # fixture dependency


def _provider_result_after(symbol):
    def provider(*args, **kwargs):
        if symbol in _outbound_text(kwargs["json"]):
            return _rate_limited()
        return _accepted()
    return provider


def _claimed(store, session):
    claim = store.documents[session][STOCK_WATCH_CLAIM]["claimId"]
    assert isinstance(claim, str) and len(claim) == 32
    assert store.documents[session]["availabilityWatch"] is None
    return claim


@pytest.mark.parametrize("failure", ["notice declined", "notice unknown", "controls declined", "controls unknown"])
def test_verified_stop_only_withholds_obsolete_notice(signed_local, failure):
    channel, store, sent, receive, answer, sender, session = signed_local
    _watch(store, session)
    old_id = "synthetic-stop-older"
    if failure == "notice declined":
        sent.side_effect = _provider_result_after(NOTICE)
    elif failure == "notice unknown":
        def provider(*args, **kwargs):
            if NOTICE in _outbound_text(kwargs["json"]):
                raise httpx.ReadTimeout("fictional unknown notice outcome")
            return _accepted()
        sent.side_effect = provider
    elif failure == "controls unknown":
        sent.side_effect = httpx.ReadTimeout("fictional unknown control outcome")
    else:
        sent.return_value = _rate_limited()
    assert receive(old_id, NEW).status_code == 503
    old_controls = _payload_menu(sent)
    assert old_controls
    claim = _claimed(store, session)
    assert claim not in json.dumps(_payloads(sent))
    assert _event(store, sender, channel, old_id)["state"] == "ready"
    sent.side_effect = None
    sent.return_value = _accepted()
    sent.reset_mock()
    assert receive("synthetic-stop-command", "stop alerts").status_code == 200
    assert _sent_texts(sent) == ["Alerts are off."]
    assert store.documents[session][STOCK_WATCH_CLAIM] is None
    assert receive("synthetic-post-stop-menu", OLD).status_code == 200
    active = dict(store.documents[sender]["menu"])
    assert active and set(active).isdisjoint(old_controls)
    sent.reset_mock()
    assert receive(old_id, NEW).status_code == 200
    assert not any(NOTICE in text for text in _sent_texts(sent))
    # Existing unknown-control retry remains; certain superseded or accepted controls are not resent.
    assert _payload_menu(sent) == (old_controls if failure == "controls unknown" else set())
    if failure != "controls unknown":
        sent.assert_not_called()
    assert _event(store, sender, channel, old_id)["state"] == "sent"
    assert store.documents[sender]["menu"] == active
    assert _text(answer) == [NEW, "stop alerts", OLD]


def test_stop_before_pending_product_text_does_not_drop_non_notice_reply(signed_local):
    channel, store, sent, receive, answer, sender, session = signed_local
    _watch(store, session)
    sent.side_effect = _provider_result_after("Running shoes.")
    assert receive("synthetic-stock-mixed", "Runner Shoes").status_code == 503
    _claimed(store, session)
    sent.side_effect = None
    sent.return_value = _accepted()
    assert receive("synthetic-stock-mixed-stop", "stop alerts").status_code == 200
    assert store.documents[session][STOCK_WATCH_CLAIM] is None
    sent.reset_mock()
    assert receive("synthetic-stock-mixed", "Runner Shoes").status_code == 200
    assert "Running shoes." in _sent_texts(sent)
    assert not any(NOTICE in text for text in _sent_texts(sent))
    assert _event(store, sender, channel, "synthetic-stock-mixed")["state"] == "sent"
    assert _text(answer) == ["Runner Shoes", "stop alerts"]


@pytest.mark.parametrize("question", ["Don't stop alerts.", "If I type Stop Alerts, will it cancel the order?"])
def test_negative_or_advisory_question_does_not_revoke_current_notice(signed_local, question):
    channel, store, sent, receive, answer, sender, session = signed_local
    _watch(store, session)
    sent.side_effect = _provider_result_after(NOTICE)
    assert receive("synthetic-stock-keep", NEW).status_code == 503
    claim = _claimed(store, session)
    sent.side_effect = None
    sent.return_value = _accepted()
    assert receive("synthetic-stock-not-stop", question).status_code == 200
    assert store.documents[session][STOCK_WATCH_CLAIM]["claimId"] == claim
    sent.reset_mock()
    assert receive("synthetic-stock-keep", NEW).status_code == 200
    assert _sent_texts(sent) == [NOTICE] and not _payload_menu(sent)
    assert _event(store, sender, channel, "synthetic-stock-keep")["state"] == "sent"
    assert _text(answer) == [NEW, question]


def test_renewed_opt_in_invalidates_old_notice_but_allows_new_claim(signed_local):
    _channel, store, sent, receive, answer, _sender, session = signed_local
    _watch(store, session)
    sent.side_effect = _provider_result_after(NOTICE)
    assert receive("synthetic-stock-before-renewal", NEW).status_code == 503
    previous = _claimed(store, session)
    offer = {"businessId": "pilot", "category": "Shoes", "terms": ["running"], "language": "en",
             "ceilingMinor": 1000000, "expiresAt": datetime.now(timezone.utc) + timedelta(minutes=10)}
    store.put(session, {**store.documents[session], "availabilityOffer": offer})
    sent.side_effect = None
    sent.return_value = _accepted()
    sent.reset_mock()
    assert receive("synthetic-stock-renew", "notify me").status_code == 200
    assert any("Saved for 30 days" in text for text in _sent_texts(sent))
    assert store.documents[session][STOCK_WATCH_CLAIM] is None
    watch = store.documents[session]["availabilityWatch"]
    assert watch["terms"] == ["running"]
    sent.reset_mock()
    assert receive("synthetic-stock-before-renewal", NEW).status_code == 200
    sent.assert_not_called()
    assert store.documents[session]["availabilityWatch"] == watch
    assert receive("synthetic-stock-new-claim", "Hi").status_code == 200
    assert "Now available: Runner Shoes · LKR 9,000.00" in _sent_texts(sent)
    assert not any(NOTICE in text for text in _sent_texts(sent))
    assert _claimed(store, session) != previous
    assert _text(answer) == [NEW, "notify me", "Hi"]


def test_verified_stop_while_paused_retires_notice_even_if_later_resumed(signed_local, monkeypatch):
    _channel, store, sent, receive, answer, _sender, session = signed_local
    _watch(store, session)
    sent.side_effect = _provider_result_after(NOTICE)
    assert receive("synthetic-stock-before-pause", NEW).status_code == 503
    _claimed(store, session)
    store.put(session, {**store.documents[session], "aiPaused": True})
    seller_inbox = Mock(return_value=True)
    monkeypatch.setattr(whatsapp_service, "notify_seller_attention", seller_inbox)
    sent.side_effect = None
    sent.return_value = _accepted()
    sent.reset_mock()
    assert receive("synthetic-paused-stop", "stop alerts").status_code == 200
    sent.assert_not_called()
    assert store.documents[session][STOCK_WATCH_CLAIM] is None
    assert seller_inbox.call_count == 1  # existing paused inbox handling, mock only
    store.put(session, {**store.documents[session], "aiPaused": False})
    assert receive("synthetic-stock-before-pause", NEW).status_code == 200
    sent.assert_not_called()
    assert _text(answer) == [NEW]
