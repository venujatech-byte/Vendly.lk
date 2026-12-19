"""An optional model can route advisory fee intent, not choose the buyer's district."""

import json
from unittest.mock import Mock

import pytest

from app.services import ai_service, courier_service, public_chat_service as chat
from scripts.replay_lk_storefront import money_minor
from test_guest_checkout_courier_availability import BUSINESS, SESSION_DOC, SHOP, checkout, say
from test_meta_read_only_guards import channel_chat
from test_meta_saved_stock_notice import _sent_texts
from test_whatsapp_pilot import pilot


FEE = "How much would shipping cost there?"
NAMED_MATARA = "What is the delivery fee to Matara?"
SAVED_FEE = "What is the current delivery fee for my address?"
AMOUNTS = {"Matara": "390.21", "Colombo": "100.25", "Kandy": "205.90", "Kegalle": "513.11", "Galle": "610.01"}


def mock_classifier(monkeypatch, district, language="en"):
    reply = {"intent": "delivery_quote", "language": language}
    if district:
        reply["district"] = district
    # Exercise the real provider-output parser; replace only transport.
    def synthetic_provider(_prompt, *, task, **_kwargs):
        return json.dumps(reply) if task == "classify" and district is not None else None

    mocked = Mock(side_effect=synthetic_provider)
    monkeypatch.setattr(ai_service, "request_ai_text", mocked)
    return mocked


def was_classified(mocked):
    return any(call.kwargs["task"] == "classify" for call in mocked.call_args_list)


def saved_district(store, path):
    return (store.documents[path]["customerDraft"].get("address") or {}).get("district")


@pytest.fixture
def fresh_guest(checkout, monkeypatch):
    client, store, _, first, fallback = checkout
    courier_service.update_courier(store.client, SHOP, first, {"districtFirstKgPrices": AMOUNTS})
    courier_service.update_courier(store.client, SHOP, fallback, {
        "districtFirstKgPrices": dict.fromkeys(AMOUNTS, "990.01"),
    })
    capability = client.post("/api/v1/public/chat/sessions", json={"storeCode": SHOP, "language": "en"})
    assert capability.status_code == 201
    sid, token = (capability.get_json()[key] for key in ("sessionId", "sessionToken"))
    path = f"publicChatSessions/{sid}"
    assert not store.documents[path]["customerDraft"]
    quote = Mock(wraps=chat.delivery_quote)
    monkeypatch.setattr(chat, "delivery_quote", quote)

    def send(text):
        reply = client.post(f"/api/v1/public/chat/sessions/{sid}/messages",
                            headers={"X-Chat-Session-Token": token}, json={"message": text})
        assert reply.status_code == 200 and reply.headers["Cache-Control"] == "no-store"
        assert not any(key.startswith(BUSINESS + "/orders/") for key in store.documents)
        assert not store.documents[path]["cart"]
        return reply.get_json()

    return send, store, path, quote


@pytest.mark.parametrize("district_hint", [None, "", "Colombo"])
@pytest.mark.parametrize("message", [FEE, "What is the delivery fee if you send it there?"])
def test_read_only_fee_without_a_district_never_quotes_the_classifier_hint(fresh_guest, monkeypatch, district_hint, message):
    send, store, path, quote = fresh_guest
    # A previous public reply can mention Matara without saving it as the
    # buyer's delivery destination, and isn't authority for a later fee.
    ref = store.client.collection("publicChatSessions").document(path.rsplit("/", 1)[-1])
    session = store.documents[path]
    chat.save_chat_message(ref, "customer", "How long does shipping to Matara take?", session=session,
                           remember_for_ai=False)
    chat.save_chat_message(ref, "assistant", "I can’t confirm the seller’s delivery timing for Matara.",
                           {"action": "conversation", "state": "browsing", "language": "en"},
                           session=session, remember_for_ai=False)
    assert not session.get("recentTurns") and saved_district(store, path) is None

    model = mock_classifier(monkeypatch, district_hint)
    reply = send(message)
    assert reply["action"] == "collect-quote-district"
    assert "district" in reply["message"] and not money_minor(reply["message"])
    assert was_classified(model) and saved_district(store, path) is None
    quote.assert_not_called()


@pytest.mark.parametrize("district_hint", [None, "", "Colombo"])
def test_existing_draft_destination_cannot_be_overridden_by_classifier(fresh_guest, monkeypatch, district_hint):
    send, store, path, quote = fresh_guest
    mock_classifier(monkeypatch, None)
    assert send(NAMED_MATARA)["action"] == "show-delivery-quote"
    assert saved_district(store, path) == "Matara"
    quote.reset_mock()

    model = mock_classifier(monkeypatch, district_hint)
    reply = send(SAVED_FEE)
    assert was_classified(model)
    assert reply["action"] == "show-delivery-quote"
    assert quote.call_count == 1 and quote.call_args.args[2].casefold() == "matara"
    assert set(money_minor(reply["message"])) == {39021, 2535}
    assert saved_district(store, path) == "Matara"


@pytest.mark.parametrize("message", [
    "What is the delivery fee to Kandy?",
    "මහනුවරට ඩිලිවරි ගාස්තුව කීයද?",
    "கண்டிக்கான டெலிவரி கட்டணம் எவ்வளவு?",
])
def test_explicit_current_district_still_takes_precedence(fresh_guest, monkeypatch, message):
    send, store, path, quote = fresh_guest
    mock_classifier(monkeypatch, None)
    assert send(NAMED_MATARA)["action"] == "show-delivery-quote"
    quote.reset_mock()

    model = mock_classifier(monkeypatch, "Colombo")
    reply = send(message)
    assert was_classified(model)
    assert reply["action"] == "show-delivery-quote" and saved_district(store, path) == "Kandy"
    assert quote.call_count == 1 and quote.call_args.args[2] == "kandy"
    assert set(money_minor(reply["message"])) == {20590, 2535}


def test_pending_whole_district_label_remains_authoritative(fresh_guest, monkeypatch):
    send, store, path, quote = fresh_guest
    mock_classifier(monkeypatch, None)
    assert send(FEE)["state"] == "quoting-district"
    quote.assert_not_called()

    model = mock_classifier(monkeypatch, "Colombo")
    reply = send("Kegalle.")
    assert reply["action"] == "show-delivery-quote" and saved_district(store, path) == "Kegalle"
    assert quote.call_count == 1 and quote.call_args.args[2] == "kegalle"
    assert set(money_minor(reply["message"])) == {51311, 2535}
    assert not was_classified(model)


@pytest.mark.parametrize(("message", "locale", "district_word"), [
    ("How much would sending it there set me back?", "en", "district"),
    ("එහෙට ගෙනත් දෙන්න කීයක් ගන්නවද?", "si", "ගාස්තුව"),
])
def test_optional_model_can_still_classify_intent_and_language(fresh_guest, monkeypatch, message, locale, district_word):
    send, store, path, quote = fresh_guest
    assert not chat.is_delivery_fee_question(message) and not chat.is_delivery_time_question(message)
    model = mock_classifier(monkeypatch, "Colombo", locale)
    reply = send(message)
    assert reply["action"] == "collect-quote-district" and district_word in reply["message"]
    assert reply["language"] == locale and not money_minor(reply["message"])
    assert was_classified(model) and saved_district(store, path) is None
    quote.assert_not_called()


def test_checkout_preview_uses_shopper_address_independently(checkout, monkeypatch):
    client, store, _, _, _ = checkout
    mock_classifier(monkeypatch, "Kandy")
    quote = Mock(wraps=chat.delivery_quote)
    monkeypatch.setattr(chat, "delivery_quote", quote)
    status, reply = say(client, "cash on delivery")

    assert (status, reply["action"], reply["state"]) == (200, "confirm-order", "awaiting-confirmation")
    assert quote.call_count == 1 and quote.call_args.args[2] == "Colombo"
    assert store.documents[SESSION_DOC]["customerDraft"]["confirmedAmounts"]["deliveryFeeMinor"] == 12560
    assert not any(key.startswith(BUSINESS + "/orders/") for key in store.documents)


def test_signed_channels_only_quote_shopper_bound_districts(channel_chat, monkeypatch):
    channel, store, sent, receive, path = channel_chat
    courier_service.create_courier(store.client, "pilot", {
        "name": "Synthetic District Courier", "code": "fixture-geo", "waybillPrefix": "FDG",
        "waybillStart": 1, "waybillEnd": 20, "districtFirstKgPrices": AMOUNTS,
        "extraKgPrice": "25.35", "averageDeliveryDays": 4,
    })
    quote = Mock(wraps=chat.delivery_quote)
    monkeypatch.setattr(chat, "delivery_quote", quote)
    model = mock_classifier(monkeypatch, "Colombo")

    receive("synthetic-advisory-no-geo", FEE)
    reply, = _sent_texts(sent)
    assert "district" in reply and not money_minor(reply)
    assert was_classified(model) and saved_district(store, path) is None
    assert store.documents[path]["state"] == "quoting-district"
    quote.assert_not_called()

    sent.reset_mock()
    receive("synthetic-advisory-named-geo", "Matara")
    text = " ".join(_sent_texts(sent))
    assert "Matara" in text and set(money_minor(text)) == {39021}
    assert quote.call_count == 1 and quote.call_args.args[2] == "matara"
    assert saved_district(store, path) == "Matara"

    sent.reset_mock()
    model.reset_mock()
    quote.reset_mock()
    receive("synthetic-advisory-saved-geo", SAVED_FEE)
    text = " ".join(_sent_texts(sent))
    assert "Matara" in text and set(money_minor(text)) == {39021}
    assert was_classified(model) and saved_district(store, path) == "Matara"
    assert quote.call_count == 1 and quote.call_args.args[2].casefold() == "matara"
    assert not store.documents[path]["cart"] and not store.documents[path].get("orderId")
    assert not any(key.startswith("businesses/pilot/orders/") for key in store.documents)
    print(f"{channel}: no inferred fee; quoted and retained actual Matara at LKR 390.21.")
