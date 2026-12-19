"""Fee prerequisites for a named item do not supply a delivery address."""
from unittest.mock import patch

import pytest

from app.services.delivery_fee_prerequisites import fee_prerequisite_question
from scripts.replay_lk_storefront import Replay, SESSION_DOC, SESSION_ID, SESSION_TOKEN, money_minor


def _product(pid, name):
    return {"id": pid, "name": name, "availableStock": 4, "sellingPriceMinor": 182500,
            "variants": [{"id": f"{pid}-option", "availableStock": 4, "weightGrams": 638,
                          "sellingPriceMinor": 182500}]}


ITEM = _product("tray", "Gampaha Parcel Tray")
ACTIVE = [ITEM, _product("tote", "Nuwara Eliya Willow Tote"), _product("box", "Tote to Galle")]


@pytest.mark.parametrize("message", [
    "What info do you need to check the courier fee for the Gampaha Parcel Tray?",
    "What can I give you to estimate the delivery cost for Nuwara Eliya Willow Tote?",
    "What details do you need from me to quote the shipping fee? The listing is Gampaha Parcel Tray.",
    "Gampaha Parcel Tray එක කුරියර් ගාස්තුව ගණන් කරන්න මොන විස්තර ද ඕනේ?",
    "Gampaha Parcel Tray eka delivery fee eka hadanna mata mona visthara oneda?",
    "Gampaha Parcel Tray பொருளுக்கான கூரியர் கட்டணம் சொல்ல என்ன தகவல் வேண்டும்?",
])
def test_explicit_prerequisite_frame_has_no_destination(message):
    request = fee_prerequisite_question(message)
    assert request and request.matches_catalogue(ACTIVE)


@pytest.mark.parametrize("message", [
    "What info do you need to check the courier fee for Gampaha Parcel Tray to Galle?",
    "What info do you need to check the courier fee for Gampaha Parcel Tray to the same district?",
    "What info do you need to check the courier fee for the Gampaha Parcel Tray? Destination: Galle.",
    "What info do you need to check the courier fee for Gampaha Parcel Tray and Nuwara Eliya Willow Tote?",
    "What information should I send to place an order for Gampaha Parcel Tray?",
    "What info do you need to check the courier fee for the Gampaha Parcel Tray if I live in Ella?",
    "What info do you need to check the courier fee for the Gampaha Parcel Tray? Please also reserve one.",
    "What info do you need to check the courier fee for the Tote to Galle?",
    "What info do you need to check the courier fee for the Gampaha?",
    "What info do you need to check the courier fee for the Gampaha Backpack?",
    "How much is the courier fee for Gampaha Parcel Tray?",
    "How many days will delivery of Gampaha Parcel Tray take?",
])
def test_other_intents_and_unresolved_exact_identity_leave_the_existing_route(message):
    request = fee_prerequisite_question(message)
    assert not request or not request.matches_catalogue(ACTIVE)


def test_live_title_identity_must_be_unique_and_not_a_shortcode():
    message = "What info do you need to check the courier fee for the Gampaha Parcel Tray?"
    request = fee_prerequisite_question(message)
    assert not request.matches_catalogue([{**ITEM, "status": "inactive"}])
    assert not request.matches_catalogue([ITEM, _product("duplicate", ITEM["name"])])
    assert not request.matches_catalogue([
        {**ITEM, "name": "Satin Parcel Tray", "shortCode": ITEM["name"]},
    ])


@pytest.mark.parametrize(("message", "locale", "phrase"), [
    ("What details do you need to quote the shipping fee for Gampaha Parcel Tray?", "en", "destination district"),
    ("Gampaha Parcel Tray එක delivery ගාස්තුව ගණන් කරන්න මොන විස්තරද ඕනේ?", "si", "දිස්ත්‍රික්කය"),
    ("Gampaha Parcel Tray eka delivery charge eka hadanna mata mona visthara one?", "si-Latn", "district eka"),
    ("Gampaha Parcel Tray பொருளுக்கான டெலிவரி கட்டணம் கணக்கிட என்ன தகவல் வேண்டும்?", "ta", "மாவட்டம்"),
])
def test_actual_flask_explains_prerequisites_preserving_saved_draft_and_cart(message, locale, phrase):
    cart = [{"variantId": "tray-option", "quantity": 1}]
    fixture = {
        "business": {"name": "Fictional merchant", "currency": "LKR", "status": "active"},
        "products": ACTIVE,
        "sessionState": "browsing", "sessionLanguage": "si" if locale == "si-Latn" else locale,
        "customerDraft": {"deliveryQuestion": "fee", "deliveryNote": "Fictional packaging",
                          "address": {"district": "Jaffna", "line1": "Fictional unsent street"}},
        "cart": cart,
        "couriers": [{"id": "sample-courier", "name": "Synthetic Courier", "firstKgPriceMinor": 23857,
                      "extraKgPriceMinor": 8705, "averageDeliveryDays": 4}],
    }
    case = {"id": "actual-prerequisites", "locale": locale, "question": message,
            "intent": "synthetic_fee_prerequisites", "fixture": "fictional",
            "expect": {"outcome": "clarify", "facts": [], "mutation": "none"}}
    with Replay() as replay:
        with patch.object(replay.service, "delivery_quote", wraps=replay.service.delivery_quote) as quote, \
                patch.object(replay.service, "storefront_intent",
                             return_value={"intent": "delivery_quote", "district": "Matara"}) as model, \
                patch.object(replay.service, "model_conversation_history") as history:
            reply = replay.case(case, fixture)
        quote.assert_not_called()
        model.assert_not_called()
        history.assert_not_called()
        assert (reply["http"], reply["action"], reply["state"]) == (200, "conversation", "browsing")
        assert phrase in reply["reply"] and "Fictional unsent street" not in reply["reply"]
        qualified_weight = {"en": "can also affect", "si": "වෙනස් වෙන්න පුළුවන්",
                            "si-Latn": "wenas wenna puluwan", "ta": "மாறலாம்"}[locale]
        assert qualified_weight in reply["reply"] and "?" not in reply["reply"]
        assert not money_minor(reply["reply"]) and not replay.domain_attempts and not replay.network_attempts
        assert not reply.get("nonChatWrites")
        stored = replay.store.documents[SESSION_DOC]
        assert stored["cart"] == cart and stored["customerDraft"] == fixture["customerDraft"]
        assert not stored.get("orderId") and not stored.get("paymentReceiptDraft") and not stored.get("recentTurns")
        assert len([path for path in replay.store.documents if path.startswith(SESSION_DOC + "/messages/")]) == 2


def test_two_turn_prerequisites_do_not_quote_a_stale_selected_item_on_bare_district():
    tote = _product("tote", "Galle Travel Tote")
    pen = _product("pen", "Fictional Fountain Pen")
    tote["variants"][0]["weightGrams"], pen["variants"][0]["weightGrams"] = 2900, 635
    fixture = {
        "business": {"name": "Fictional seller", "status": "active", "currency": "LKR"},
        "products": [tote, pen], "selectedProductId": "pen", "detailProductId": "pen",
        "sessionState": "browsing", "cart": [],
        "couriers": [{"id": "sample", "name": "Fictional Courier", "firstKgPriceMinor": 22719,
                      "extraKgPriceMinor": 10511, "averageDeliveryDays": 3,
                      "districtFirstKgPricesMinor": {"galle": 32612, "kegalle": 45490}}],
    }
    case = {"id": "actual-two-turn-prerequisites", "locale": "en",
            "question": "What details do you need to quote the delivery fee for Galle Travel Tote?",
            "intent": "synthetic_fee_prerequisites", "fixture": "fictional",
            "expect": {"outcome": "supported", "facts": [], "mutation": "none"}}
    with Replay() as replay:
        with patch.object(replay.service, "delivery_quote", wraps=replay.service.delivery_quote) as quote:
            first = replay.case(case, fixture)
            second = replay.client.post(
                f"/api/v1/public/chat/sessions/{SESSION_ID}/messages",
                headers={"X-Chat-Session-Token": SESSION_TOKEN}, json={"message": "Kegalle"},
            )
        assert first["action"] == "conversation" and first["state"] == "browsing"
        assert second.status_code == 200 and second.get_json()["action"] != "show-delivery-quote"
        assert not money_minor(second.get_json()["message"])
        assert not replay.domain_attempts and not replay.network_attempts
        quote.assert_not_called()
        stored = replay.store.documents[SESSION_DOC]
        assert stored["selectedProductId"] == stored["detailProductId"] == "pen"
        assert not stored.get("customerDraft")
