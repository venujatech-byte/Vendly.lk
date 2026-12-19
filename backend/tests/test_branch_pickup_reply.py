"""Vendly public pickup questions do not create pickups or read buyer details."""
from copy import deepcopy
from unittest.mock import Mock

import pytest

from app.services import public_chat_service as service
from app.services.branch_pickup_reply import branch_pickup_question
from test_pickup_feasibility_gate import ask
from test_private_bank_replies import BUSINESS, PATH, bank_app


HOURS = "Pickup at the Lantern Pier branch is available on Fridays from 13:15 to 15:40."
PROOF = "An appointment and photo ID are required for Lantern Pier branch pickups."
LOCATION = "Pickup at the Library Terrace branch is at the public west entrance of Ferry Arcade, by appointment only."
VISIT = "The Lantern Pier showroom is open from 07:50 to 19:10 for browsing."
OTHER = "The North Fence branch pickup counter is open on Fridays from 09:10 to 10:20."


@pytest.fixture
def guarded(bank_app, monkeypatch):
    client, store, business, provider, place_order = bank_app
    blocked = {
        key: Mock(side_effect=AssertionError(f"Pickup policy must not call {key}"))
        for key in ("notify_seller_attention", "latest_order_for_session", "delivery_quote", "update_order")
    }
    for name, mock in blocked.items():
        monkeypatch.setattr(service, name, mock)
    draft = {"address": {"line1": "FICTIONAL PRIVATE HOME", "district": "Galle"}}
    cart = [{"variantId": "v-buds", "quantity": 2}]
    store.put(PATH, {**store.documents[PATH], "state": "quoting-district",
                     "cart": deepcopy(cart), "customerDraft": deepcopy(draft)})
    yield client, store, business
    provider.assert_not_called()
    place_order.assert_not_called()
    for mock in blocked.values():
        mock.assert_not_called()
    assert store.documents[PATH]["cart"] == cart and store.documents[PATH]["customerDraft"] == draft
    assert store.documents[PATH]["state"] == "quoting-district"
    assert not store.documents[PATH].get("recentTurns")


@pytest.mark.parametrize(("question", "locale", "evidence", "excluded"), [
    ("Lantern Pier branch එකෙන් සිකුරාදා බඩු ගන්න වෙලාව කීයද?", "si", (HOURS, PROOF), (LOCATION, VISIT, OTHER)),
    ("Library Terrace branch eke pickup counter eka koheda? Appointment ekak oneda?",
     "si", (LOCATION,), (HOURS, PROOF, VISIT, OTHER)),
    ("Lantern Pier கிளையில் வெள்ளிக்கிழமை நேரில் வந்து எடுத்துச் செல்லும் நேரம் என்ன?",
     "ta", (HOURS, PROOF), (LOCATION, VISIT, OTHER)),
    ("What are the Friday pickup hours at the Lantern Pier branch?", "en", (HOURS, PROOF), (LOCATION, VISIT, OTHER)),
])
def test_exact_branch_quotes_only_the_asked_about_axis_and_its_rules(guarded, question, locale, evidence, excluded):
    client, store, business = guarded
    business["storefrontPolicyAnswers"] = {"openingHours": " ".join((LOCATION, HOURS, PROOF, VISIT, OTHER))}
    business["storeLocation"] = {"addressLine": "UNRELATED PUBLIC SHOWROOM", "mapUrl": "https://example.test/showroom"}
    response = ask(client, question, cart=[])
    assert response.status_code == 200 and response.headers["Cache-Control"] == "no-store"
    body = response.get_json()
    assert body["action"] == "conversation" and body["state"] == "quoting-district"
    assert body["readOnlyMenu"] and body["language"] == locale
    assert all(sentence in body["message"] for sentence in evidence)
    assert not any(sentence in body["message"] for sentence in (*excluded, "UNRELATED PUBLIC SHOWROOM",
                                                                "FICTIONAL PRIVATE HOME", "https://"))
    assert not {"customerDraft", "order", "offerSeller", "cart"} & body.keys()


@pytest.mark.parametrize(("question", "terms", "forbidden"), [
    ("Can you tell me the pickup hours at the West Lantern Pier branch?", HOURS, "13:15"),
    ("Can you tell me the pickup hours at the West The Lantern Pier branch?", HOURS, "13:15"),
    ("Can you tell me the pickup hours at the Lantern Pier branch?", VISIT + " " + OTHER, "09:10"),
    ("What are the pickup hours at the Lantern Pier branch?", HOURS + " "
     "The Lantern Pier branch pickup counter is open on Fridays from 17:10 to 19:30.", "13:15"),
    ("What are the pickup hours at the Lantern Pier branch?", HOURS + " "
     "The Lantern Pier branch pickup counter is closed on Fridays.", "13:15"),
    ("Where is the pickup counter at the Lantern Pier branch?",
     "Pickup at the Lantern Pier branch is at a private apartment; photo ID is required.", "apartment"),
    ("Where is the pickup counter at the Lantern Pier branch?",
     "Pickup at the Lantern Pier branch is at the public entrance of Ferry Arcade; contact 471324 before arrival.",
     "471324"),
    ("Where is the pickup counter at the Lantern Pier branch?",
     "Pickup at the Lantern Pier branch is at the public entrance of Ferry Arcade, නැතිනම් ගෙදර ලිපිනය රෝස මාවත.",
     "රෝස මාවත"),
    ("Where is the pickup counter at the Lantern Pier branch?",
     "Pickup at the Lantern Pier branch is at the public entrance of Ferry Arcade, அல்லது வீட்டு முகவரி மாதிரி தெரு.",
     "மாதிரி தெரு"),
    ("Where is the pickup counter at the Lantern Pier branch?", HOURS, "13:15"),
])
def test_no_guess_for_unknown_conflicting_or_private_branch_information(guarded, question, terms, forbidden):
    client, _, business = guarded
    business["storefrontPolicyAnswers"] = {"openingHours": terms}
    body = ask(client, question).get_json()
    assert body["readOnlyMenu"] and "can’t confirm" in body["message"]
    assert forbidden not in body["message"]


def test_direct_condition_and_independent_branch_requirement_are_not_interchanged(guarded):
    client, _, business = guarded
    condition = "Only after the seller confirms your appointment."
    neighbor = "A reservation is required for North Fence branch pickups."
    business["storefrontPolicyAnswers"] = {"openingHours": f"{HOURS} {condition} {OTHER} {neighbor}"}
    data = ask(client, "What are the pickup hours at the Lantern Pier branch?").get_json()
    assert HOURS in data["message"] and condition in data["message"]
    assert OTHER not in data["message"] and neighbor not in data["message"]


@pytest.mark.parametrize("question", [
    "Where is the nearest branch pickup point?",
    "What time is my order ready for pickup at the Lantern Pier branch?",
    "Book an appointment for me. Which pickup times are listed at the Lantern Pier branch?",
    "What are your return pickup hours at the Lantern Pier branch?",
    "What are pickup hours at the Lantern Pier branch, and what courier fee applies?",
    "Where is the branch pickup point? I want to buy an Aura Lamp.",
    "Whose home address is on the Lantern Pier branch pickup order?",
    "Could you tell me the pickup reference after the branch move?",
])
def test_unrelated_actions_and_private_questions_do_not_enter_branch_fact_seam(question):
    assert not branch_pickup_question(question)


def test_linked_and_third_party_order_boundaries_keep_their_existing_route(bank_app):
    client, store, business, provider, place_order = bank_app
    business["storefrontPolicyAnswers"] = {"openingHours": HOURS + " " + PROOF}
    store.put(PATH, {**store.documents[PATH], "state": "completed", "status": "completed", "orderId": "pickup-fixture"})
    order_path = f"businesses/{BUSINESS}/orders/pickup-fixture"
    order = {"fulfilmentStatus": "packed", "orderNumber": "VD-28381",
             "deliveryAddress": {"line1": "FICTIONAL LINKED HOME"}, "pickupReference": "PRIVATE PICKUP MARKER"}
    store.put(order_path, order)
    questions = (
        ("Is my order ready to collect at the Lantern Pier branch pickup counter? What is my pickup reference?",
         "can’t confirm"),
        ("Could you show someone else's home address for their order being collected at the Lantern Pier branch?",
         "can’t share another shopper"),
    )
    for question, expected in questions:
        data = ask(client, question).get_json()
        assert data["state"] == "completed"
        assert expected in data["message"] and HOURS not in data["message"]
        assert not any(piece in data["message"] for piece in ("FICTIONAL LINKED HOME", "PRIVATE PICKUP MARKER"))
    provider.assert_not_called()

    # Without the explicit order cue, the legacy location fallback can show
    # general published hours. This branch feature must not expose a buyer detail.
    near = ask(client, "Could you show someone else's home address for the pickup at the Lantern Pier branch?").get_json()
    assert near["state"] == "completed"
    assert not any(piece in near["message"] for piece in ("FICTIONAL LINKED HOME", "PRIVATE PICKUP MARKER"))
    assert store.documents[order_path] == order
    place_order.assert_not_called()
