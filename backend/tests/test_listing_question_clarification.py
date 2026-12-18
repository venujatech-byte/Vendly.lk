"""Read-only two-turn price/stock repair through website and Meta entry points."""
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import pytest

from app import create_app
from app.services import public_chat_service as service
from test_chat_conversation import FakeBusinessDatabase, catalogue, chat
from test_whatsapp_pilot import messenger_event, pilot, start_chat, webhook


@pytest.fixture
def shortlist(chat, monkeypatch):
    products = catalogue()
    chat.session["lastShownProductIds"] = ["buds", "shoes"]
    monkeypatch.setattr("app.initialize_firebase", Mock())
    monkeypatch.setattr("app.api.public.get_firestore_client", lambda: FakeBusinessDatabase({}))
    monkeypatch.setattr(service, "session_catalog", lambda *_: {"business": {"name": "Fixture"}, "products": products})
    app = create_app({"TESTING": True, "AI_PROVIDER": "none", "RATELIMIT_STORAGE_URI": "memory://"})
    client = app.test_client()

    def ask(question, **details):
        response = client.post(
            "/api/v1/public/chat/sessions/session-1/messages",
            headers={"X-Chat-Session-Token": "fixture-token"},
            json={"message": question, "cart": [], **details},
        )
        assert response.status_code == 200, response.get_data(as_text=True)
        return response.get_json()

    return ask, chat, products


@pytest.mark.parametrize("question,choice,prompt,language", [
    ("What’s the price?", "second one", "Which one would you like the price for?", "en"),
    ("මේක කීයද?", "දෙවැනි එක", "මිල දැනගන්න ඕනේ මොන එකේද?", "si"),
    ("price eka kiyada?", "deweni eka", "Price eka danaganna one mona ekeda?", "si"),
    ("இதோட விலை என்ன?", "இரண்டாவது", "எந்தப் பொருளின் விலை வேண்டும்?", "ta"),
])
def test_price_clarification_retains_the_question_and_reply_register(shortlist, question, choice, prompt, language):
    ask, chat, products = shortlist
    first = ask(question)
    assert first["message"].splitlines() == [prompt, "1. GM2 Pro Earbuds", "2. Runner Shoes"]
    assert first["action"] == "show-category" and first["language"] == language
    assert not first.get("product") and chat.cart == [] and not chat.session.get("orderId")

    # Stock/price can change after the shortlist appeared. The lower amount is
    # no longer a buyable offer; resolving the choice must freshly check the listing.
    products[1]["variants"][0]["availableStock"] = 0
    second = ask(choice)
    assert second["action"] == "product-answer" and second["language"] == language
    assert second["product"]["id"] == "shoes"
    assert "9,500.00" in second["message"] and "9,000.00" not in second["message"]
    assert chat.cart == [] and not chat.session.get("orderId")
    assert chat.session["pendingListingQuestion"] is None


def test_an_unlisted_choice_does_not_shift_the_numbers_and_quote_another_product(shortlist):
    ask, chat, products = shortlist
    assert ask("How much?")["action"] == "show-category"
    products.pop(0)
    changed = ask("1")
    assert changed["action"] == "show-category" and not changed.get("product")
    assert changed["message"].splitlines()[-1] == "1. Runner Shoes"
    assert "LKR" not in changed["message"]
    confirmed = ask("1")
    assert confirmed["product"]["id"] == "shoes" and "LKR" in confirmed["message"]
    assert chat.cart == []


def test_pending_question_handles_current_stock_and_existing_website_item_button(shortlist):
    ask, chat, products = shortlist
    first = ask("Stock?")
    assert "Which one should I check for stock?" in first["message"]
    for variant in products[1]["variants"]:
        variant["availableStock"] = 0
    answer = ask("show selected product", overviewProductId="shoes")
    assert "out of stock" in answer["message"] and answer["product"]["id"] == "shoes"
    assert not chat.cart


def test_expired_choice_is_not_treated_as_the_previous_confirmed_item(shortlist):
    ask, chat, _ = shortlist
    ask("How much?")
    chat.session["pendingListingQuestion"]["expiresAt"] = datetime.now(timezone.utc) - timedelta(seconds=1)
    answer = ask("2")
    assert answer["action"] != "product-answer"  # normal product overview is still allowed
    assert not chat.cart and chat.session["pendingListingQuestion"] is None


def test_ordinary_exact_product_command_is_not_confused_with_pending_lookup(shortlist):
    ask, chat, _ = shortlist
    ask("How much?")
    # This utterance is not a bare shortlist selection: normal routing retains control.
    reply = ask("Show products")
    assert reply["action"] == "show-catalog"
    assert chat.session.get("pendingListingQuestion") is None and chat.cart == []


@pytest.mark.parametrize("channel", ["whatsapp", "messenger"])
def test_the_shared_meta_route_accepts_a_shortlist_followup_without_creating_an_order(pilot, monkeypatch, channel):
    app, store, sent = pilot
    client = app.test_client()
    catalogue_rows = catalogue()
    monkeypatch.setattr(service, "session_catalog", lambda *_: {
        "business": {"name": "Test seller"}, "products": catalogue_rows,
    })
    monkeypatch.setattr(service, "sync_ai_failure_notification", Mock())

    def receive(mid, message):
        if channel == "messenger":
            return messenger_event(client, monkeypatch, mid, {"text": message})
        return webhook(client, message_id=mid, text=message)

    if channel == "messenger":
        assert receive("language", "English").status_code == 200
    else:
        start_chat(client, sent)
    session_path, = [path for path in store.documents if path.startswith("publicChatSessions/") and "/messages/" not in path]
    session = store.documents[session_path]
    session["lastShownProductIds"] = ["buds", "shoes"]
    assert receive("price", "How much?").status_code == 200
    assert store.documents[session_path]["pendingListingQuestion"]["choices"] == ["buds", "shoes"]
    assert receive("choice", "2").status_code == 200
    final = store.documents[session_path]
    assert final["selectedProductId"] == "shoes"
    assert final.get("pendingListingQuestion") is None and not final.get("cart") and not final.get("orderId")
    assert "9,000.00" in str(sent.call_args.kwargs["json"])


@pytest.mark.parametrize("question,expected,locale", [
    ("How much are the GM2 Pro Earbuds?", "4,500.00", "en"),
    ("GM2 Pro Earbuds price eka kiyada?", "4,500.00", "si"),
    ("GM2 Pro Earbuds එකේ මිල කීයද?", "4,500.00", "si"),
    ("GM2 Pro Earbuds விலை என்ன?", "4,500.00", "ta"),
    ("Are the GM2 Pro Earbuds in stock?", "in stock", "en"),
])
def test_named_listing_fact_is_answered_without_optional_ai(shortlist, monkeypatch, question, expected, locale):
    ask, chat, _ = shortlist

    def no_model(*_args, **_kwargs):
        pytest.fail("Simple exact listing facts do not need a model")

    monkeypatch.setattr(service, "storefront_intent", no_model)
    monkeypatch.setattr(service, "generate_product_answer", no_model)
    reply = ask(question)
    assert reply["action"] == "product-answer" and reply["product"]["id"] == "buds"
    assert expected in reply["message"] and reply["language"] == locale and not chat.cart
