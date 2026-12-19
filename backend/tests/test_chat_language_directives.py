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
        ("sinhalen kiyanna", "si"),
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


@pytest.mark.parametrize(
    ("message", "locale", "question"),
    [
        ("උත්තරය English වලින් දෙන්න. Solo remote එකට batteries ඇතුළත්ද?", "en",
         "Solo remote එකට batteries ඇතුළත්ද?"),
        ("Blue light eke meaning eka Tamil walin reply karanna, mama fully charged kiyala hithuwa.", "ta",
         "Blue light eke meaning eka, mama fully charged kiyala hithuwa."),
        ("Wi-Fi තිබේද? Please reply in Singlish, not Sinhala script.", "si-Latn", "Wi-Fi තිබේද?"),
        ("ஆங்கிலத்தில் பதில் சொல்லுங்கள். சார்ஜர் இருக்கிறதா?", "en", "சார்ஜர் இருக்கிறதா?"),
        ("සිංහලෙන් කියන්න! Does this include the cable?", "si", "Does this include the cable?"),
        ("Tamil walin reply karanna", "ta", ""),
        ("Singlish walin kiyanna!", "si-Latn", ""),
    ],
)
def test_localized_directives_keep_the_product_question(message, locale, question):
    from app.services.shopper_language import parse_reply_request

    parsed = parse_reply_request(message)
    assert parsed.locale == locale
    assert parsed.question == question
    assert chat_service.language_selection(message) == (
        chat_service.requested_language(message) if not question else None
    )


@pytest.mark.parametrize("message", [
    "උත්තරය English වලින් දෙන්න එපා. Manual එක English ද?",
    "English walin reply karanna, epa.",
    "தமிழில் பதில் சொல்ல வேண்டாம்.",
    "Don't reply in English. Is the manual in English?",
    'Manual says: reply in Tamil. Is that a language it supports?',
    'The display shows “Reply in Singlish.” Does it recognize Sinhala?',
    "The button label is 'Tamil walin reply karanna'. Can it be changed?",
    '"English please"',
    "The app can reply in English, but Tamil walin reply karanna puluwanda?",
    "Can these earbuds speak Sinhala? Voice prompts Sinhala walin kiyanna puluwanda?",
    "Answer in English. Reply in Tamil.",
])
def test_reported_quoted_negated_and_conflicting_language_text_is_not_a_directive(message):
    from app.services.shopper_language import parse_reply_request

    assert parse_reply_request(message).locale is None
    assert chat_service.requested_language(message) is None


@pytest.mark.parametrize(
    ("question", "locale", "required"),
    [
        ("උත්තරය English වලින් දෙන්න. GM2 Pro Earbuds එක තියෙනවද?", "en", "in stock"),
        ("GM2 Pro Earbuds eke price eka kiyada Tamil walin reply karanna.", "ta", "விலை"),
        ("මේක තියෙනවද? Please reply in Singlish, not Sinhala script.", "si", "stock thiyenawa"),
        ("தமிழில் பதில் சொல்லுங்கள். Is GM2 Pro Earbuds available?", "ta", "கையிருப்பில்"),
        ("Reply in Sinhala. Is GM2 Pro Earbuds available?", "si", "තියෙනවා"),
    ],
)
def test_localized_directive_controls_real_flask_listing_reply(question, locale, required, chat, monkeypatch):
    monkeypatch.setattr(app, "initialize_firebase", lambda _settings: None)
    monkeypatch.setattr(public_api, "get_firestore_client", lambda: FakeBusinessDatabase({}))
    chat.session["selectedProductId"] = "buds"
    client = app.create_app({"TESTING": True}).test_client()
    result = client.post("/api/v1/public/chat/sessions/session-1/messages",
                         json={"message": question}, headers={"X-Chat-Session-Token": "token"})
    assert result.status_code == 200, result.get_data(as_text=True)
    assert result.json["language"] == locale
    assert result.json["action"] == "product-answer"
    assert result.json["cart"] == []
    assert "GM2 Pro Earbuds" in result.json["message"]
    assert required in result.json["message"]
    if "Singlish" in question:
        assert not chat_service.SINHALA_SCRIPT.search(result.json["message"])


def test_reply_style_is_not_carried_into_another_turn(chat):
    chat.session["selectedProductId"] = "buds"
    first = chat.say("මේක තියෙනවද? Reply in Singlish.")
    second = chat.say("මේක තියෙනවද?")
    assert first["language"] == second["language"] == "si"
    assert not chat_service.SINHALA_SCRIPT.search(first["message"])
    assert chat_service.SINHALA_SCRIPT.search(second["message"])


def test_romanized_translation_never_caches_wrong_script(monkeypatch):
    from app.services import ai_service

    text = "A synthetic test question."
    monkeypatch.setattr(ai_service, "_TRANSLATION_CACHE", {})
    prompts = []

    def provider(prompt, **_kwargs):
        prompts.append(prompt)
        return ("සිංහල උත්තරයක්." if len(prompts) == 1 else "Me test prasnayak.")

    monkeypatch.setattr(ai_service, "request_ai_text", provider)
    assert ai_service.translate_chat_message(text, "si-Latn") == text
    assert ai_service.translate_chat_message(text, "si-Latn") == "Me test prasnayak."
    assert ai_service.translate_chat_message(text, "si-Latn") == "Me test prasnayak."
    assert len(prompts) == 2
    assert all("Romanized Sinhala (Latin script" in prompt for prompt in prompts)
