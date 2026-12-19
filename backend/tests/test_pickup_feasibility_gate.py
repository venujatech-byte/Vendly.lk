"""Focused local Flask coverage for reading pickup policy without changing state."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import pytest

from app.services import ai_service, public_chat_service as service, whatsapp_service
from app.services.shop_pickup_feasibility import pickup_request_kind
from test_private_bank_replies import BASE, PATH, TOKEN, bank_app
from test_whatsapp_pilot import messenger_event, pilot, webhook


def ask(client, question, **extra):
    return client.post(BASE + "/messages", headers={"X-Chat-Session-Token": TOKEN},
                       json={"message": question, **extra})


@pytest.mark.parametrize(("question", "expected", "locale"), [
    ("Can I collect my lamp from a shop counter instead of paying the courier fee?",
     "online-only, so there’s no pickup counter.", "en"),
    ("කුරියර් ගාස්තුවක් ගෙවන්නේ නැතුව කඩෙන් මේක ඇවිත් ගන්න පුළුවන්ද?",
     "online විතරයි. ඇවිත් භාණ්ඩ ගන්න බැහැ.", "si"),
    ("Courier charge nathuwa counter ekata awilla ganna puluwanda?",
     "online store ekak witharai. Awilla ganna ba.", "si"),
    ("கூரியர் கட்டணம் செலுத்தாமல் கடைக்கு வந்து இதை எடுத்துக்கொள்ளலாமா?",
     "நேரில் வந்து பொருளைப் பெற முடியாது.", "ta"),
])
def test_online_only_pickup_question_skips_courier_provider_and_checkout(
    bank_app, monkeypatch, question, expected, locale,
):
    client, store, business, provider, order = bank_app
    business["storeLocation"] = {"isOnlineOnly": True}
    cart = [{"variantId": "v-buds", "quantity": 8}]
    draft = {"address": {"line1": "FICTIONAL PRIVATE HOME", "district": "Galle"}, "deliveryQuestion": "time"}
    store.put(PATH, {**store.documents[PATH], "state": "quoting-district", "cart": deepcopy(cart),
                     "customerDraft": deepcopy(draft), "pendingVariantId": "not-a-pickup-booking"})
    def never_call(*_args, **_kwargs):
        pytest.fail("Pickup feasibility cannot quote a courier or read a customer order")

    for name in ("delivery_quote", "latest_order_for_session", "notify_seller_attention"):
        monkeypatch.setattr(service, name, never_call)
    response = ask(client, question, cart=[])
    assert response.status_code == 200 and response.headers["Cache-Control"] == "no-store"
    result = response.get_json()
    assert expected in result["message"] and result["language"] == locale
    assert result["action"] == "show-store-location" and result["state"] == "quoting-district"
    assert "FICTIONAL PRIVATE HOME" not in response.get_data(as_text=True) and "LKR" not in result["message"]
    assert not {"cart", "cartSummary", "customerDraft", "offerSeller"} & result.keys()
    assert store.documents[PATH]["cart"] == cart and store.documents[PATH]["customerDraft"] == draft
    assert store.documents[PATH]["pendingVariantId"] == "not-a-pickup-booking"
    assert not store.documents[PATH].get("recentTurns")
    provider.assert_not_called()
    order.assert_not_called()


def test_exact_public_pickup_policy_preserves_conditions_and_no_booking(bank_app):
    client, _, business, provider, order = bank_app
    # A pickup counter can exist even for a shop without a public showroom.
    business["storeLocation"] = {"isOnlineOnly": True}
    note = "Pickup at the Borella service counter Saturdays 10:00–12:00, after the seller confirms by message."
    business["storefrontPolicyAnswers"] = {"openingHours": note}
    result = ask(client, "Can I pick up the box in person? Reply in Singlish.").get_json()
    assert result["message"] == f"Pickup gana shop eken dala thiyenne: {note}"
    assert result["state"] == "browsing"
    assert "booked" not in result["message"] and not result.get("offerSeller")
    provider.assert_not_called()
    order.assert_not_called()


def test_public_shop_address_and_hours_do_not_establish_pickup(bank_app):
    client, store, business, provider, order = bank_app
    business["storeLocation"] = {
        "isOnlineOnly": False, "addressLine": "21 Fictional Public Avenue", "openingHours": "10:00–18:00",
    }
    result = ask(client, "Do you offer pickup for this dock?").get_json()
    assert result["message"] == "I can’t confirm pickup. Please check with the seller before travelling."
    assert "Fictional Public Avenue" not in result["message"] and "18:00" not in result["message"]
    assert not store.documents[PATH].get("customerDraft")
    provider.assert_not_called()
    order.assert_not_called()


@pytest.mark.parametrize("question", [
    "Please book a pickup slot for Saturday.",
    "Can you reserve the lamp for pickup?",
    "Can you notify me when pickup is available?",
])
def test_actual_pickup_action_is_not_taken_or_reported_as_policy(bank_app, monkeypatch, question):
    client, store, business, provider, order = bank_app
    business["storefrontFaq"] = "Pickup: Fictional public counter Saturdays."
    sink = []
    monkeypatch.setattr(service, "notify_seller_attention", lambda *_a, **_kw: sink.append(True))
    reply = ask(client, question).get_json()
    assert reply["state"] == "browsing" and reply["action"] == "conversation"
    assert "I haven’t booked or arranged pickup." in reply["message"]
    assert not sink and not reply.get("offerSeller") and not store.documents[PATH].get("availabilityWatch")
    provider.assert_not_called()
    order.assert_not_called()


def test_order_readiness_is_not_inferred_from_public_pickup_policy(bank_app, monkeypatch):
    client, store, business, provider, order = bank_app
    store.put(PATH, {**store.documents[PATH], "state": "completed", "status": "completed",
                     "orderId": "fictional-existing-order"})
    business["storefrontFaq"] = "Pickup: Fictional public counter Saturdays."
    lookup = []
    monkeypatch.setattr(service, "latest_order_for_session", lambda *_: lookup.append(True))
    result = ask(client, "Is my order ready to collect?").get_json()
    assert "can’t confirm that your order is ready" in result["message"]
    assert not lookup and result["state"] == "completed"
    assert store.documents[PATH]["orderId"] == "fictional-existing-order"
    provider.assert_not_called()
    order.assert_not_called()


@pytest.mark.parametrize("question", ["How much is the courier fee?", "Do you offer pickup? What is the courier fee?"])
def test_genuine_or_independent_courier_question_still_uses_its_existing_route(bank_app, question):
    client, store, _, _, _ = bank_app
    assert pickup_request_kind(question) is None
    result = ask(client, question).get_json()
    assert result["action"] == "collect-quote-district"
    assert store.documents[PATH]["state"] == "quoting-district"


def test_pickup_component_is_not_a_shopping_collection_question():
    assert pickup_request_kind("Does the Aura Guitar have a magnetic pickup?") is None


def test_explicit_singlish_reservation_opt_out_still_gets_the_exact_hours(bank_app):
    client, store, business, provider, order = bank_app
    note = "Pickup at Kotte counter on Thursdays 11:15–13:45, only after seller confirmation."
    business["storefrontFaq"] = f"Pickup: {note}"
    result = ask(client, "Pickup karanna mona welawata enna puluwanda? Reserve karanna epa.").get_json()
    assert result["message"].endswith(note) and result["state"] == "browsing"
    assert "book" not in result["message"] and not store.documents[PATH].get("availabilityWatch")
    provider.assert_not_called()
    order.assert_not_called()


def test_payment_at_the_counter_is_not_a_pickup_feasibility_question(bank_app):
    client, store, business, provider, order = bank_app
    actual = "At the counter we take cash. COD is only for courier deliveries in Colombo."
    business["storefrontPolicyAnswers"] = {"paymentMethods": actual}
    result = ask(client, "මේක කවුන්ටරයට ඇවිත් ගන්නවා. එතන මුදල් ගෙවන්න පුළුවන්ද, COD ද?").get_json()
    assert result["action"] == "conversation" and result["message"].endswith(actual)
    assert not store.documents[PATH].get("customerDraft")
    provider.assert_not_called()
    order.assert_not_called()


def test_neutral_pickup_question_keeps_the_previous_reply_register(bank_app):
    client, store, business, provider, order = bank_app
    business["storeLocation"] = {"isOnlineOnly": True}
    store.put(PATH, {**store.documents[PATH], "language": "si", "replyLocale": "si-Latn"})
    result = ask(client, "Is pickup available?").get_json()
    assert result["message"] == "Me shop eka online store ekak witharai. Awilla ganna ba."
    assert ask(client, "Is pickup available? Reply in Tamil.").get_json()["language"] == "ta"
    provider.assert_not_called()
    order.assert_not_called()


def test_request_to_ask_the_seller_does_not_use_pickup_action_or_policy_path():
    assert pickup_request_kind("Could you ask the seller whether pickup at the counter is available?") is None


@pytest.mark.parametrize("channel", ["whatsapp", "messenger"])
def test_signed_meta_pickup_reply_preserves_active_menu_without_new_actions(pilot, monkeypatch, channel):
    application, store, sent = pilot
    client = application.test_client()
    monkeypatch.setattr(service, "session_catalog", lambda *_: {
        "business": {"name": "Fictional Meta Shop", "storeLocation": {"isOnlineOnly": True}}, "products": [],
    })
    provider = Mock()
    notify = Mock()
    monkeypatch.setattr(ai_service, "request_ai_text", provider)
    monkeypatch.setattr(whatsapp_service, "notify_seller_attention", notify)

    def receive(message_id, text):
        if channel == "messenger":
            return messenger_event(client, monkeypatch, message_id, {"text": text})
        return webhook(client, message_id=message_id, text=text)

    assert receive("fictional-language", "English").status_code == 200
    sender_path, = [name for name in store.documents
                    if name.startswith(f"{channel}Conversations/") and name.count("/") == 1]
    expiry = datetime.now(timezone.utc) + timedelta(minutes=10)
    menu = {"fixture-product-action": {"text": "show selected product", "productId": "fixture-lamp"}}
    store.put(sender_path, {**store.documents[sender_path], "menu": deepcopy(menu), "menuExpiresAt": expiry})
    sent.reset_mock()
    response = receive("fictional-pickup", "Can I pick this up instead of paying the courier fee?")
    assert response.status_code == 200
    assert store.documents[sender_path]["menu"] == menu and store.documents[sender_path]["menuExpiresAt"] == expiry
    payload = sent.call_args.kwargs["json"]
    if channel == "messenger":
        assert "quick_replies" not in payload["message"]
        text = payload["message"]["text"]
    else:
        assert payload["type"] == "text"
        text = payload["text"]["body"]
    assert "no pickup counter" in text
    provider.assert_not_called()
    notify.assert_not_called()
