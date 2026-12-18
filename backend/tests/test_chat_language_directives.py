"""Validate buyer-language questions vs reply-language instructions."""
import pytest

import app
from app.api import public as public_api
from app.services import public_chat_service as chat_service
from test_chat_conversation import FakeBusinessDatabase, chat


@pytest.mark.parametrize(
    ("message", "language"),
    [
        ("English please.", "en"),
        ("in tamil please", "ta"),
        ("සිංහලෙන් කියන්න", "si"),
        ("தமிழில் பதில் சொல்லுங்கள்", "ta"),
        ("Singlish walin kiyanna!", "si"),
        ("Could you reply in Romanized Sinhala?", "si"),
    ],
)
def test_standalone_language_choices(message, language):
    assert chat_service.language_selection(message) == language
    assert chat_service.requested_language(message) == language


@pytest.mark.parametrize(
    ("message", "language"),
    [
        ("Reply in Tamil: Is this size in stock?", "ta"),
        ("මේක තාම තියෙනවද? Please reply in English.", "en"),
        ("Can I collect it? Answer in Sinhala, please.", "si"),
    ],
)
def test_inline_instruction_changes_language_without_consuming_question(message, language):
    assert chat_service.requested_language(message) == language
    assert chat_service.language_selection(message) is None


@pytest.mark.parametrize(
    ("message", "language"),
    [
        ("Is the product manual in Tamil?", "en"),
        ("இந்த headset manual in English கிடைக்குமா?", "ta"),
        ("මේ product එකේ guide in Tamil තියෙනවද?", "si"),
        ("Can this phone reply in Sinhala through voice commands?", "en"),
        ("Is the subtitle option set to தமிழ் by default?", None),
    ],
)
def test_product_language_question_is_not_a_reply_preference(message, language):
    assert chat_service.requested_language(message) is None
    if language is not None:
        assert chat_service.conversation_language(message, "en", allow_ai=False) == language


@pytest.mark.parametrize(
    ("question", "language"),
    [
        ("GM2 Pro Earbuds: இந்த manual in English கிடைக்குமா?", "ta"),
        ("GM2 Pro Earbuds: is the printed manual in Tamil?", "en"),
        ("Reply in Tamil: show me GM2 Pro Earbuds", "ta"),
    ],
)
def test_http_storefront_questions_keep_reply_language(question, language, chat, monkeypatch):
    # The actual Flask endpoint and chat router run. Only the configured
    # provider, account initialization and Firestore are fixture boundaries.
    monkeypatch.setattr(app, "initialize_firebase", lambda _settings: None)
    monkeypatch.setattr(public_api, "get_firestore_client", lambda: FakeBusinessDatabase({}))
    client = app.create_app({"TESTING": True}).test_client()
    response = client.post(
        "/api/v1/public/chat/sessions/session-1/messages",
        json={"message": question},
        headers={"X-Chat-Session-Token": "token"},
    )
    assert response.status_code == 200, response.get_data(as_text=True)
    assert response.json["language"] == language
    assert chat.session.get("cart", []) == []
