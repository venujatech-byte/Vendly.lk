"""Focused replies use the current listing without sacrificing shop voice."""
import json

import pytest

from app import create_app
from app.services import ai_service, public_chat_service
from test_chat_conversation import FakeBusinessDatabase, chat


RUNTIME = "Playback up to 8 hours with ANC off."
OTHER_MODE = "Playback up to 4 hours with ANC on."


def listing(description=RUNTIME, notes=""):
    return {
        "id": "harbor-pocket",
        "name": "Harbor Pocket",
        "categoryName": "Earbuds",
        "description": description,
        "aiDescription": notes,
        "sellingPriceMinor": 200000,
        "availableStock": 2,
        "variants": [{"id": "black", "sellingPriceMinor": 200000, "availableStock": 2}],
    }


def model_answer(monkeypatch, answer, evidence, *, missing=False):
    def generate(_prompt, **_kwargs):
        return json.dumps({"answer": answer, "evidence": evidence, "missing": missing})

    monkeypatch.setattr(ai_service, "request_ai_text", generate)


@pytest.mark.parametrize("answer,evidence", [
    ("8 hours with ANC off.", ["8 hours with ANC off."]),
    ("Up to 8 hours with ANC on.", ["8 hours", OTHER_MODE]),
    ("Up to 8 hours with ANC on; up to 4 hours with ANC off.", [RUNTIME, OTHER_MODE]),
])
def test_runtime_requires_the_listed_limit_and_its_own_operating_mode(monkeypatch, answer, evidence):
    model_answer(monkeypatch, answer, evidence)
    assert ai_service.generate_product_answer("How long is playback?", listing(f"{RUNTIME}\n{OTHER_MODE}")) is None


def test_number_in_a_warranty_cannot_be_reused_as_hours(monkeypatch):
    fact = "Warranty lasts 12 months."
    model_answer(monkeypatch, "Up to 12 hours.", [fact])
    assert ai_service.generate_product_answer("How long is playback?", listing(fact)) is None


@pytest.mark.parametrize("description,notes,question,answer,evidence", [
    ("Bluetooth calling. No SIM slot.", "", "Does it take a SIM?", "Yes, it does.", ["Bluetooth calling."]),
    ("It does not support SIM.", "", "Does it take a SIM?", "Yes, it supports SIM.", ["support SIM."]),
    ("No SIM slot.", "Nano SIM slot.", "Does it take a SIM?", "Yes, it takes a nano SIM.", ["Nano SIM slot."]),
    ("Black earbuds.", "", "Does it have ANC?", "Yes, it has ANC.", ["Black earbuds."]),
    ("Nano SIM card supported.", "", "Does it have ANC?", "No, ANC is not supported.", ["Nano SIM card supported."]),
    ("IPX4 water resistance.", "", "Is it waterproof?", "Yes, it is waterproof.", ["IPX4 water resistance."]),
])
def test_capability_claim_requires_relevant_current_listing_evidence(
    monkeypatch, description, notes, question, answer, evidence,
):
    model_answer(monkeypatch, answer, evidence)
    assert ai_service.generate_product_answer(question, listing(description, notes)) is None


@pytest.mark.parametrize("question,answer", [
    ("Does it take a SIM?", "No, it doesn’t take a SIM."),
    ("SIM danna puluwanda?", "Na, SIM danna ba."),
    ("SIM දාන්න පුළුවන්ද?", "නෑ, SIM එකක් දාන්න බැහැ."),
    ("SIM போட முடியுமா?", "இல்லை, SIM போட முடியாது."),
])
def test_explicit_listing_denial_is_a_natural_answer(monkeypatch, question, answer):
    language = "en" if question.startswith("Does") else "ta" if "போட" in question else "si"
    model_answer(monkeypatch, answer, ["No SIM slot."])
    assert ai_service.generate_product_answer(question, listing("No SIM slot."), language) == f"{answer} [ANSWERED]"


def test_exact_structured_price_evidence_is_still_accepted(monkeypatch):
    model_answer(monkeypatch, "It’s LKR 2,000.00.", ['"priceText": "LKR 2,000.00"'])
    assert ai_service.generate_product_answer("How much is it?", listing()) == "It’s LKR 2,000.00. [ANSWERED]"


def test_connector_prerequisite_cannot_be_removed_from_an_answer(monkeypatch):
    fact = "HDMI output requires DisplayPort Alt Mode."
    model_answer(monkeypatch, "Yes, you can use an HDMI monitor.", [fact])
    assert ai_service.generate_product_answer("Can I connect an HDMI monitor?", listing(fact)) is None


def test_a_removed_feature_cannot_be_resurrected_by_chat_history(monkeypatch):
    old = "Nano SIM slot."
    history = [{"role": "assistant", "text": old}]
    model_answer(monkeypatch, "Yes, it takes a nano SIM.", [old])
    assert ai_service.generate_product_answer("Does it still take a SIM?", listing("Bluetooth calling."), history=history) is None


@pytest.mark.parametrize("model_text,expected", [(" si\n", "si"), ("TA", "ta"), ("en", "en"), ("en or si", None)])
def test_language_detection_accepts_only_one_real_code(monkeypatch, model_text, expected):
    monkeypatch.setattr(ai_service, "request_ai_text", lambda *_args, **_kwargs: model_text)
    assert ai_service.detect_chat_language("meka use karanne kohomada?") == expected


def test_explicit_sinhala_request_defaults_to_sinhala_script():
    prompt = ai_service.product_prompt("What’s the price? Sinhala please.", listing(), "si")
    assert "Reply only in Sinhala" in prompt


@pytest.mark.parametrize("question,language,answer", [
    ("How long do Harbor Pocket earbuds last?", "en", "Up to 8 hours with ANC off."),
    ("Harbor Pocket eke playback eka kochchara da?", "si", "ANC off unama up to 8 hours playback thiyenawa."),
    ("Harbor Pocket එකේ playback කොච්චරද?", "si", "ANC off නම් උපරිම පැය 8ක් playback තියෙනවා."),
    ("Harbor Pocket பேட்டரி எவ்வளவு நேரம் நீடிக்கும்?", "ta", "ANC ஆஃப் நிலையில் 8 மணி நேரம் வரை கேட்கலாம்."),
])
def test_grounded_reply_through_public_chat_route(chat, monkeypatch, question, language, answer):
    current = listing(RUNTIME, OTHER_MODE)
    monkeypatch.setattr("app.initialize_firebase", lambda *_args: None)
    monkeypatch.setattr("app.api.public.get_firestore_client", lambda: FakeBusinessDatabase(chat.bank))
    monkeypatch.setattr(public_chat_service, "session_catalog", lambda *_args: {
        "business": {"name": "Example Shop"}, "products": [current],
    })
    monkeypatch.setattr(public_chat_service, "generate_product_answer", ai_service.generate_product_answer)
    chat.intent_holder["value"] = {"intent": "product_question", "language": language}
    model_answer(monkeypatch, answer, [RUNTIME])
    client = create_app({"TESTING": True}).test_client()
    result = client.post(
        "/api/v1/public/chat/sessions/session-1/messages",
        json={"message": question},
        headers={"X-Chat-Session-Token": "token"},
    )
    assert result.status_code == 200
    body = result.get_json()
    assert body["action"] == "product-answer" and body["product"]["id"] == current["id"]
    assert body["language"] == language and body["message"] == answer
    assert chat.state == "browsing" and not chat.cart
