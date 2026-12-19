"""No ordinary shop enquiry may notify a seller or promise a future response."""

from pathlib import Path
from runpy import run_path
from unittest.mock import Mock, patch

import pytest
from google.api_core.exceptions import ServiceUnavailable

from app.services import public_chat_service, whatsapp_service
from scripts.replay_lk_storefront import Replay
from test_whatsapp_pilot import messenger_event, pilot, webhook  # noqa: F401 (shared offline fixture)


_HOLDOUT = run_path(str(Path(__file__).parent / "data/lk_acceptance/vendly_scale_holdout.py"))
_CASES = {case["id"]: case for case in _HOLDOUT["cases"]()}
_FIXTURES = _HOLDOUT["fixtures"]()


@pytest.mark.parametrize("key,required", [
    ("language-manual-solo.en-directive-and-real-question", "without batteries"),
    ("language-manual-solo.tamil-explicit-reply", "indicator lamp is blue"),
    ("mint-app-language.human-language-unknown", "விவரம்"),
    ("indigo-seller-gap.handoff-consent-not-issued", "sadahan wela na"),
])
def test_real_website_fallback_uses_evidence_without_sending_to_seller(key, required):
    case = _CASES[f"holdout.{key}"]
    with Replay() as replay, patch.object(replay.service, "notify_seller_attention", return_value=False) as notify:
        result = replay.case(case, _FIXTURES[case["fixture"]])
        assert result["http"] == 200, result
        assert required in result["reply"]
        assert not any(claim in result["reply"] for claim in (
            "get back to you", "I’ll check that for you", "இங்கேயே சொல்கிறேன்", "E gana mama balala kiyannam",
        ))
        assert not any("\u0e00" <= char <= "\u0e7f" for char in result["reply"])
        notify.assert_not_called()
        assert replay.network_attempts == 0


def test_unavailable_stock_does_not_offer_unsolicited_alert_or_notify_merchant():
    case = {
        "id": "unavailable-stock", "locale": "si-Latn", "intent": "stock_guard", "fixture": "fictional-shop",
        "signature": "unavailable-stock-conditional-visit", "question": "SIM danna puluwan smartwatch thiyenawada?",
        "expect": {"outcome": "supported", "facts": ["wearable"], "mutation": "none"},
    }
    fixture = {
        "business": {"name": "Test shop"},
        "facts": {"wearable": "Only a smartwatch without a SIM slot is published."},
        "products": [{"id": "simple-watch", "name": "Simple Watch", "categoryName": "Smartwatch",
                      "description": "No SIM slot.", "availableStock": 4, "sellingPriceMinor": 270000,
                      "variants": [{"id": "simple-watch-standard", "availableStock": 4, "sellingPriceMinor": 270000}]}],
    }
    with Replay() as replay, patch.object(replay.service, "notify_seller_attention", return_value=False) as notify:
        result = replay.case(case, fixture)
        assert result["http"] == 200, result
        assert "Awoth man oyata danwannam" not in result["reply"]
        notify.assert_not_called()
        assert replay.network_attempts == 0


def _incoming(client, monkeypatch, channel, message_id, text):
    if channel == "messenger":
        return messenger_event(client, monkeypatch, message_id, {"text": text})
    return webhook(client, message_id=message_id, text=text)


def _delivered_text(send, channel):
    payload = send.call_args.kwargs["json"]
    if channel == "messenger":
        return payload["message"]["text"]
    if payload["type"] == "interactive":
        return payload["interactive"]["body"]["text"]
    return payload["text"]["body"]


def _shop_and_mocks(pilot, monkeypatch, notification):
    app, store, send = pilot
    monkeypatch.setattr(public_chat_service, "session_catalog", lambda *_: {
        "business": {"name": "Fictional seller"}, "products": [],
    })
    monkeypatch.setattr(public_chat_service, "sync_ai_failure_notification", Mock())
    auto = Mock(side_effect=AssertionError("Browsing must not notify the seller automatically"))
    monkeypatch.setattr(public_chat_service, "notify_seller_attention", auto)
    monkeypatch.setattr(whatsapp_service, "notify_seller_attention", notification)
    return app, store, send, auto


@pytest.mark.parametrize("channel", ["whatsapp", "messenger"])
@pytest.mark.parametrize("ambiguous", [False, True])
def test_signed_meta_handoff_is_opt_in_and_never_claims_false_inbox_delivery(pilot, monkeypatch, channel, ambiguous):
    if ambiguous:
        notification = Mock(side_effect=ServiceUnavailable("synthetic ambiguous transaction result"))
    else:
        notification = Mock(return_value=False)
    app, _, send, auto = _shop_and_mocks(pilot, monkeypatch, notification)
    client = app.test_client()
    question = "Can you engrave a logo on my order?"
    assert _incoming(client, monkeypatch, channel, "question", question).status_code == 200
    assert "Send this question to the seller?" in _delivered_text(send, channel)
    notification.assert_not_called()
    auto.assert_not_called()

    assert _incoming(client, monkeypatch, channel, "consent", "ask the seller").status_code == 200
    notification.assert_called_once()
    assert notification.call_args.args[3] == question
    assert "couldn’t confirm" in _delivered_text(send, channel)
    assert "already" not in _delivered_text(send, channel)
    assert "get back" not in _delivered_text(send, channel)


def test_bare_yes_after_another_reply_is_not_consent_to_old_handoff_offer(pilot, monkeypatch):
    notification = Mock(return_value=True)
    app, _, send, auto = _shop_and_mocks(pilot, monkeypatch, notification)
    client = app.test_client()
    assert webhook(client, message_id="question", text="Can you engrave a logo on my order?").status_code == 200
    assert "Send this question" in _delivered_text(send, "whatsapp")
    assert webhook(client, message_id="checkout-help", text="How do I place an order?").status_code == 200
    assert "Choose the item" in _delivered_text(send, "whatsapp")
    assert webhook(client, message_id="not-consent", text="yes").status_code == 200
    auto.assert_not_called()
    notification.assert_not_called()


def test_meta_offer_button_cannot_send_a_different_question(pilot, monkeypatch):
    notification = Mock(return_value=True)
    app, store, send, auto = _shop_and_mocks(pilot, monkeypatch, notification)
    client = app.test_client()
    assert webhook(client, message_id="question", text="Can you engrave a logo on my order?").status_code == 200
    button = send.call_args.kwargs["json"]["interactive"]["action"]["buttons"][0]["reply"]["id"]
    path, = (key for key in store.documents if key.startswith("publicChatSessions/") and key.count("/") == 1)
    session = store.documents[path]
    store.put(path, {**session, "whatsappPendingHandoff": {
        **session["whatsappPendingHandoff"], "offerId": "different-offer", "question": "Private alternate request",
    }})
    clicked = {"type": "button_reply", "button_reply": {"id": button}}
    assert webhook(client, message_id="stale-button", interactive=clicked).status_code == 200
    assert "That offer has expired" in _delivered_text(send, "whatsapp")
    auto.assert_not_called()
    notification.assert_not_called()


@pytest.mark.parametrize("channel", ["whatsapp", "messenger"])
def test_new_explicit_contact_does_not_share_old_question_after_intervening_reply(pilot, monkeypatch, channel):
    notification = Mock(return_value=True)
    app, _, send, auto = _shop_and_mocks(pilot, monkeypatch, notification)
    client = app.test_client()
    original = "Can you engrave a logo on my order?"
    assert _incoming(client, monkeypatch, channel, "question", original).status_code == 200
    assert "Send this question" in _delivered_text(send, channel)
    # Selecting a reply language is handled directly by Meta, with no
    # transcript write, but still invalidates consent to the old question.
    assert _incoming(client, monkeypatch, channel, "language-choice", "English").status_code == 200
    assert "reply in English" in _delivered_text(send, channel)
    assert _incoming(client, monkeypatch, channel, "contact-seller", "ask the seller").status_code == 200
    notification.assert_called_once()
    assert original not in notification.call_args.args[3]
    assert notification.call_args.args[3] == f"Customer asked to speak with the seller in {channel.title()}."
    assert "added your request" in _delivered_text(send, channel)
    auto.assert_not_called()


def test_bare_yes_confirms_latest_standalone_offer(pilot, monkeypatch):
    notification = Mock(return_value=True)
    app, _, send, auto = _shop_and_mocks(pilot, monkeypatch, notification)
    client = app.test_client()
    question = "Can you engrave a logo on my order?"
    assert webhook(client, message_id="question", text=question).status_code == 200
    assert "Send this question" in _delivered_text(send, "whatsapp")
    assert webhook(client, message_id="consent", text="yes").status_code == 200
    notification.assert_called_once()
    assert notification.call_args.args[3] == question
    assert "added your request" in _delivered_text(send, "whatsapp")
    auto.assert_not_called()


def test_bare_yes_cannot_choose_seller_or_order_from_multi_action_product_card(pilot, monkeypatch):
    from test_chat_conversation import catalogue

    notification = Mock(return_value=True)
    app, store, send, auto = _shop_and_mocks(pilot, monkeypatch, notification)
    product = catalogue()[0]
    monkeypatch.setattr(public_chat_service, "session_catalog", lambda *_: {
        "business": {"name": "Fictional seller"}, "products": [product],
    })
    client = app.test_client()
    question = "Can the GM2 Pro Earbuds be used in a microwave?"
    assert webhook(client, message_id="question", text=question).status_code == 200
    card = send.call_args.kwargs["json"]["interactive"]
    assert "Send this question" in card["body"]["text"]
    titles = [row["title"] for row in card["action"]["sections"][0]["rows"]]
    assert "Order this" in titles and "Ask seller" in titles

    assert webhook(client, message_id="only-yes", text="yes").status_code == 200
    assert "type ‘ask the seller’" in _delivered_text(send, "whatsapp")
    notification.assert_not_called()
    auto.assert_not_called()
    session, = [data for path, data in store.documents.items()
                if path.startswith("publicChatSessions/") and path.count("/") == 1]
    assert session["state"] == "browsing" and not session["cart"]
    assert not session.get("orderId")
