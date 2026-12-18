"""Provider-independent product replies through the shared storefront router."""
from app.services import public_chat_service
from test_chat_conversation import chat


def configure_listing(monkeypatch, chat, description, *, variants=None):
    item = {
        "id": "pocket-pro", "name": "Pocket Pro", "description": description,
        "sellingPriceMinor": 220000, "availableStock": 2, "variants": variants or [],
    }
    chat.session["selectedProductId"] = item["id"]
    monkeypatch.setattr(public_chat_service, "session_catalog", lambda *_args: {
        "products": [item], "business": {"name": "Sample Shop"},
    })


def test_runtime_question_answers_directly_without_dumping_battery_capacity(chat, monkeypatch):
    runtime = "Playback up to 8 hours with ANC off."
    configure_listing(monkeypatch, chat, f"{runtime}\nBattery capacity: 400 mAh.")

    result = chat.say("How long is playback?")

    assert result["action"] == "product-answer"
    assert result["message"] == runtime
    assert not chat.cart


def test_capacity_does_not_become_runtime_when_playback_is_unlisted(chat, monkeypatch):
    configure_listing(monkeypatch, chat, "Battery capacity: 400 mAh.")

    result = chat.say("How long is playback?")

    assert result["action"] == "product-answer"
    assert "400 mAh" in result["message"]
    assert "don’t see that detail" in result["message"]
    assert "hours" not in result["message"]
    assert not chat.cart


def test_product_level_stock_is_used_when_listing_has_no_variants(chat, monkeypatch):
    configure_listing(monkeypatch, chat, "Black earbuds.")

    result = chat.say("Is it in stock?")

    assert result["action"] == "product-answer"
    assert result["message"] == "Pocket Pro is in stock."
    assert not chat.cart
