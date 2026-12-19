"""Delivery wording through the public Flask storefront, with no live provider."""

import pytest

from app import create_app
from app.services import public_chat_service as service
from app.services.courier_service import calculate_delivery_fee, normalize_district
from test_chat_conversation import FakeBusinessDatabase, REAL_SAVE_CHAT_MESSAGE, chat


@pytest.fixture
def quote_route(chat, monkeypatch):
    courier = {
        "id": "fixture-delivery",
        "name": "Fixture Courier",
        "districtFirstKgPricesMinor": {"gampaha": 37025},
        "extraKgPriceMinor": 12105,
        "averageDeliveryDays": 3,
    }
    calls = []
    translations = []
    monkeypatch.setattr("app.initialize_firebase", lambda _settings: None)
    monkeypatch.setattr("app.api.public.get_firestore_client", lambda: FakeBusinessDatabase(chat.bank))
    monkeypatch.setattr(service, "save_chat_message", REAL_SAVE_CHAT_MESSAGE)
    monkeypatch.setattr(service, "translate_chat_message", lambda text, language: translations.append((text, language)) or text)

    def quote(_database, _business, weight, district):
        calls.append((normalize_district(district), weight))
        return [{"courier": courier, "deliveryFeeMinor": calculate_delivery_fee(courier, weight, district), "score": 11}]

    monkeypatch.setattr(service, "recommend_couriers", quote)
    client = create_app({"TESTING": True, "AI_PROVIDER": "none"}).test_client()

    def send(message):
        response = client.post(
            "/api/v1/public/chat/sessions/session-1/messages", json={"message": message},
            headers={"X-Chat-Session-Token": "token"},
        )
        assert response.status_code == 200
        return response.get_json()

    return send, calls, courier, translations


@pytest.mark.parametrize("question,language,expected", [
    ("What is the delivery fee to Gampaha?", "en", "for the first 1 kg"),
    ("ගම්පහට delivery ගාස්තුව කීයද?", "si", "පළමු 1 kg එකට"),
    ("Gampaha walata delivery fee eka kiyada?", "si", "palaweni 1 kg ekata"),
    ("கம்பஹாவுக்கு டெலிவரி கட்டணம் எவ்வளவு?", "ta", "முதல் 1 கிலோவுக்கு"),
])
def test_estimated_quote_keeps_district_currency_and_weight_band(quote_route, chat, question, language, expected):
    send, calls, _courier, translations = quote_route
    chat.session["language"] = language

    body = send(question)

    assert body["action"] == "show-delivery-quote" and body["language"] == language
    assert all(part in body["message"] for part in ("Gampaha", "LKR 370.25", "LKR 121.05", expected))
    assert calls == [("gampaha", 1000)]
    assert chat.session["customerDraft"]["address"]["district"] == "Gampaha"
    assert chat.state == "browsing" and not chat.cart
    if language != "en":
        assert not translations
    if question.startswith("Gampaha"):
        assert not any("඀" <= char <= "෿" for char in body["message"])


def test_sinhala_cart_quote_keeps_exact_selected_weight_and_amount(quote_route, chat):
    send, calls, _courier, translations = quote_route
    chat.session["cart"] = [{"variantId": "v-buds", "quantity": 5}]

    body = send("ගම්පහට delivery ගාස්තුව කොච්චරද?")

    assert body["action"] == "show-delivery-quote"
    assert body["message"].startswith("ඔයාගේ cart එක Gampaha")
    assert all(part in body["message"] for part in ("LKR 491.30", "LKR 370.25", "LKR 121.05"))
    assert calls == [("gampaha", 1500)]
    assert not translations
    assert chat.cart == [{"variantId": "v-buds", "quantity": 5}]


def test_sinhala_time_question_retains_its_script_after_latin_district_reply(quote_route, chat):
    send, calls, _courier, translations = quote_route
    first = send("Delivery එක එන්න දවස් කීයක් යනවද?")
    assert first["action"] == "collect-quote-district"
    assert not calls
    translations.clear()

    body = send("Gampaha")

    assert body["action"] == "show-delivery-quote" and body["language"] == "si"
    assert body["message"].startswith("සාමාන්‍යයෙන් වැඩ කරන දවස් 3")
    assert "Gampaha" in body["message"] and "LKR 370.25" in body["message"]
    assert calls == [("gampaha", 1000)]
    assert not translations


def test_missing_delivery_time_is_not_invented(quote_route):
    send, calls, courier, translations = quote_route
    courier["averageDeliveryDays"] = 0

    body = send("ගම්පහට delivery එක එන්න දවස් කීයක් යනවද?")

    assert body["action"] == "show-delivery-quote"
    assert "තහවුරු කරලා නැහැ" in body["message"]
    assert "LKR 370.25" in body["message"]
    assert calls == [("gampaha", 1000)]
    assert not translations


def test_missing_courier_rate_remains_unknown_in_sinhala(quote_route, monkeypatch):
    send, _calls, _courier, translations = quote_route
    monkeypatch.setattr(service, "recommend_couriers", lambda *_args: [])

    body = send("ගම්පහට delivery ගාස්තුව කීයද?")

    assert body["action"] == "show-delivery-quote"
    assert "Gampaha" in body["message"] and "ගාස්තුව" in body["message"]
    assert "LKR" not in body["message"]
    assert not translations


@pytest.mark.parametrize("question,language,topic,district_word,topic_word", [
    ("What would shipping cost to my area?", "en", "fee", "district", "delivery fee"),
    ("Delivery ගාස්තුව කීයද?", "si", "fee", "district", "ගාස්තුව"),
    ("Delivery fee eka kochcharada?", "si", "fee", "district", "fee"),
    ("டெலிவரி கட்டணம் எவ்வளவு?", "ta", "fee", "மாவட்டம்", "கட்டண"),
    ("How long does delivery usually take?", "en", "time", "district", "delivery time"),
    ("Delivery එක එන්න දවස් කීයක් යනවද?", "si", "time", "දිස්ත්‍රික්කය", "දවස්"),
    ("Delivery yanna kochchara kalak yanawada?", "si", "time", "district", "dawas"),
    ("பொருள் வர எத்தனை நாட்கள் ஆகும்?", "ta", "time", "மாவட்டம்", "நாட்கள்"),
])
def test_missing_district_asks_one_localized_question_without_quoting(
    quote_route, chat, question, language, topic, district_word, topic_word,
):
    send, calls, _courier, translations = quote_route
    # The requested district alone is sufficient for this stage. A shopper's
    # existing cart must not turn the question into checkout or an order.
    chat.session["cart"] = [{"variantId": "v-buds", "quantity": 1}]

    body = send(question)

    assert body["action"] == "collect-quote-district" and body["language"] == language
    assert district_word in body["message"].lower() and topic_word in body["message"].lower()
    assert body["message"].count("?") == 1 and not any(c.isdigit() for c in body["message"])
    assert not calls and not translations
    assert chat.state == "quoting-district" and chat.cart == [{"variantId": "v-buds", "quantity": 1}]
    assert chat.session["customerDraft"] == {"deliveryQuestion": topic}
    assert not chat.session.get("orderId") and not body.get("checkoutQuoteRevision")
    if language == "si":
        assert any("඀" <= char <= "෿" for char in body["message"]) == any(
            "඀" <= char <= "෿" for char in question
        )
