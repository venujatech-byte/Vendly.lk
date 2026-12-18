"""Ordinary shopper contact and order references stay out of optional AI requests."""
from unittest.mock import Mock

import pytest

from app import create_app
from app.services import ai_service, public_chat_service as service
from test_chat_conversation import FakeBusinessDatabase, REAL_STOREFRONT_INTENT, chat


@pytest.fixture
def website(chat, monkeypatch):
    monkeypatch.setattr("app.initialize_firebase", Mock())
    monkeypatch.setattr("app.api.public.get_firestore_client", lambda: FakeBusinessDatabase({}))
    monkeypatch.setattr(service, "storefront_intent", REAL_STOREFRONT_INTENT)
    monkeypatch.setattr(service, "generate_product_answer", ai_service.generate_product_answer)
    messages = Mock()
    monkeypatch.setattr(service, "save_chat_message", messages)
    provider = Mock(return_value='{"intent":"product_question","productQuery":"GM2 Pro","language":"en"}')
    monkeypatch.setattr(ai_service, "generate_openai_compatible_answer", provider)
    app = create_app({
        "TESTING": True, "AI_PROVIDER": "groq", "AI_API_KEY": "synthetic", "AI_MODEL": "test",
        "AI_MODEL_FAST": "test", "RATELIMIT_STORAGE_URI": "memory://", "WHATSAPP_PILOT": {},
    })
    client = app.test_client()
    chat.session["selectedProductId"] = "buds"

    def ask(message):
        reply = client.post(
            "/api/v1/public/chat/sessions/session-1/messages",
            headers={"X-Chat-Session-Token": "fixture-token"},
            json={"message": message},
        )
        assert reply.status_code == 200, reply.get_data(as_text=True)
        return reply.get_json()

    return ask, chat, messages, provider


@pytest.mark.parametrize("question", [
    "Do these buds have ANC? My email is buyer@example.invalid.",
    "How long does the battery last? Please call me on +94 71 000 0000.",
    "Can I track order VD-012345?",
])
def test_ordinary_private_text_is_saved_for_the_chat_but_not_for_the_provider(website, question):
    ask, chat, messages, provider = website
    ask(question)
    provider.assert_not_called()
    customer_save = next(call for call in messages.call_args_list if call.args[1] == "customer")
    assert customer_save.args[2] == question
    assert not customer_save.kwargs["remember_for_ai"]
    assert chat.cart == []


def test_non_private_product_question_still_enters_optional_provider(website):
    ask, _, messages, provider = website
    ask("Do the GM2 Pro earbuds have ANC?")
    assert provider.call_count
    assert messages.call_args_list[0].kwargs["remember_for_ai"]
