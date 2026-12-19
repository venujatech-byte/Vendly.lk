"""A made-up parcel weight estimates one courier tariff, never a draft charge."""
from copy import deepcopy
from unittest.mock import Mock

import pytest

from app.services import courier_service
from app.services import public_chat_service as service
from app.services.shopping_parcel_estimate import parcel_estimate_request
from test_chat_conversation import chat
from test_listing_question_clarification import shortlist


@pytest.fixture
def estimate_store(shortlist, monkeypatch):
    rates = [
        {"id": "costlier", "name": "Costlier courier", "firstKgPriceMinor": 63000,
         "extraKgPriceMinor": 30000, "districtFirstKgPricesMinor": {}},
        {"id": "available", "name": "Fixture courier", "firstKgPriceMinor": 39031,
         "extraKgPriceMinor": 18003, "districtFirstKgPricesMinor": {
             "gampaha": 42000, "kegalle": 48007, "galle": 65000,
         }},
    ]
    list_couriers = Mock(return_value=rates)
    monkeypatch.setattr(courier_service, "list_couriers", list_couriers)
    monkeypatch.setattr(service, "recommend_couriers", courier_service.recommend_couriers)
    return (*shortlist, list_couriers)


@pytest.mark.parametrize(("question", "district", "weight", "fee", "lang"), [
    ("Nila Study Lamp pack weight eka 1.001kg kiyala hithanna: Gampaha courier charge kiyada okkoma?",
     "Gampaha", "1.001 kg", "600.03", "si"),
    ("Kavi Office Backpack parcel eka 1.25kg nam Gampahata total delivery kochchara da?",
     "Gampaha", "1.25 kg", "600.03", "si"),
    ("Kegalle courier ekata 2.001 kg parcel ekak. Item price epa, shipping total eka witharak",
     "Kegalle", "2.001 kg", "840.13", "si"),
    ("How much is shipping to Kegalle if the parcel weighs 1 kg?",
     "Kegalle", "1 kg", "480.07", "en"),
    ("Shipping to Kegalle for a 999 g parcel, how much?",
     "Kegalle", "0.999 kg", "480.07", "en"),
    ("Assuming a 1001 grams parcel, what is the shipping fee to Kegalle?",
     "Kegalle", "1.001 kg", "660.10", "en"),
    ("Assuming a 2 kg parcel, how much is shipping to Kegalle?",
     "Kegalle", "2 kg", "660.10", "en"),
    ("Assuming a parcel of 1kg, ගම්පහට delivery ගාස්තුව කීයද?",
     "Gampaha", "1 kg", "420.00", "si"),
    ("டெலிவரி கட்டணம் எவ்வளவு? Assuming a 1.001 kg parcel, to கம்பஹாவுக்கு",
     "Gampaha", "1.001 kg", "600.03", "ta"),
])
def test_website_uses_existing_tariff_with_exact_weight_cents_and_destination(
    estimate_store, monkeypatch, question, district, weight, fee, lang,
):
    ask, chat, _, rate_reads = estimate_store

    def provider(*_args, **_kwargs):
        pytest.fail("Hypothetical estimate must not use the AI provider")

    monkeypatch.setattr(service, "storefront_intent", provider)
    monkeypatch.setattr(service, "detect_chat_language", provider)
    reply = ask(question)
    assert reply["action"] == "show-delivery-quote" and reply["state"] == "browsing"
    assert all(text in reply["message"] for text in (district, weight, f"LKR {fee}"))
    assert ("Assuming" in reply["message"] if lang == "en" else True)
    assert "checkout" in reply["message"].casefold()
    assert reply["language"] == lang
    rate_reads.assert_called_once()
    assert not {"cart", "cartSummary", "customerDraft"} & reply.keys()
    assert not chat.cart and not chat.session.get("orderId")


@pytest.mark.parametrize("weight", ["0kg", "200kg", "1/2 kg", "1,000 kg", "1 250 g",
                                     "0.0005kg", "-100g", "2 x 500g", "1 kg or 2 kg"])
def test_malformed_ambiguous_or_out_of_scope_weight_never_produces_money(estimate_store, weight):
    ask, _, _, rate_reads = estimate_store
    reply = ask(f"Assume the parcel weighs {weight}. What is the shipping charge to Gampaha?")
    assert "What packed weight" in reply["message"] and "LKR" not in reply["message"]
    rate_reads.assert_not_called()


@pytest.mark.parametrize("destination", ["", " to Galle or Kegalle"])
def test_hypothesis_without_one_district_asks_without_saving_the_weight(estimate_store, destination):
    ask, chat, _, rate_reads = estimate_store
    chat.session["customerDraft"] = {"address": {"district": "Matale"}}
    reply = ask(f"Assume a 1.001 kg parcel. What is the courier fee{destination}?")
    assert "one district" in reply["message"] and "1.001 kg" in reply["message"]
    assert "LKR" not in reply["message"] and reply["state"] == "browsing"
    assert chat.session["customerDraft"] == {"address": {"district": "Matale"}}
    rate_reads.assert_not_called()


def test_no_configured_rate_never_manufactures_a_shipping_amount(estimate_store):
    ask, _, _, rate_reads = estimate_store
    rate_reads.return_value = []
    reply = ask("Assume 1.001kg, what is the courier charge to Gampaha?")
    assert "can’t confirm" in reply["message"] and "Gampaha" in reply["message"]
    assert "LKR" not in reply["message"]


def test_assumption_leaves_cart_draft_previous_quote_and_ai_history_untouched(estimate_store, monkeypatch):
    ask, chat, _, _ = estimate_store
    message_save = Mock()
    monkeypatch.setattr(service, "save_chat_message", message_save)
    cart = [{"variantId": "v-xl", "quantity": 2}]
    draft = {"address": {"district": "Galle"}, "deliveryQuestion": "time"}
    chat.session.update(state="quoting-district", cart=deepcopy(cart), customerDraft=deepcopy(draft),
                        pendingVariantId="v-xl", selectedProductId="shoes")
    response = ask("Assume the parcel is 1.001 kg. How much is shipping to Gampaha?",
                   cart=[{"variantId": "v-buds", "quantity": 1}])
    assert "LKR 600.03" in response["message"] and response["state"] == "quoting-district"
    assert chat.session["cart"] == cart and chat.session["customerDraft"] == draft
    assert chat.session["pendingVariantId"] == "v-xl" and chat.session["selectedProductId"] == "shoes"
    assert [call.kwargs["remember_for_ai"] for call in message_save.call_args_list] == [False, False]


@pytest.mark.parametrize("question", [
    "How much is the first 1 kg delivery to Galle and the price per extra kg?",
    "Assuming delivery to Gampaha, what's the courier charge?",
    "How much does an advertised 1 kg barbell cost to ship?",
    "The parcel weighs 1 kg; how long will delivery take?",
    "Assume 1kg to Galle, and cancel my order; what was the delivery fee?",
    "Assume 1kg. Is COD delivery to Gampaha accepted and what is the courier charge?",
])
def test_routine_tariffs_product_weight_transit_and_order_asks_are_not_captured(question):
    assert parcel_estimate_request(question) is None


def test_normal_delivery_without_a_hypothesis_keeps_the_existing_district_prompt(estimate_store):
    ask, _, _, rate_reads = estimate_store
    response = ask("Delivery eka kiyada?")
    assert response["action"] == "collect-quote-district"
    assert response["state"] == "quoting-district"
    rate_reads.assert_not_called()
