"""The real storefront POST distinguishes read-only item quotes from delivery."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone

import pytest

from app.services import public_chat_service as service
from app.services.shopping_item_quote import item_quote_question
from test_chat_conversation import chat
from test_listing_question_clarification import shortlist


@pytest.mark.parametrize(("question", "amount", "language"), [
    ("Runner Shoes XL eke gaana kiyada? delivery nathuwa", "9,500.00", "si"),
    ("Runner Shoes S 2kata items subtotal eka kiyada? delivery nathuwa", "18,000.00", "si"),
    ("Runner Shoes S 2k ganna nam parcel charge dala nathuwa item tika kiyada?", "18,000.00", "si"),
    ("Runner Shoes S Qty 2, delivery nogaha total eke gana kiyanna", "18,000.00", "si"),
    ("What is the subtotal for 2 Runner Shoes S units, excluding shipping charges?", "18,000.00", "en"),
    ("GM2 Pro Earbuds Qty 3, total without the delivery fee?", "13,500.00", "en"),
    ("How much are 2 Runner Shoes S excluding shipping?", "18,000.00", "en"),
    ("How much are 2 × Runner Shoes S excluding shipping?", "18,000.00", "en"),
    ("Runner Shoes XL එකේ මිල කීයද? delivery නැතුව", "9,500.00", "si"),
    ("Runner Shoes XL விலை எவ்வளவு? டெலிவரி இல்லாமல்", "9,500.00", "ta"),
])
def test_item_only_quote_uses_the_current_variant_without_ai(shortlist, monkeypatch, question, amount, language):
    ask, chat, _ = shortlist

    def unexpected(*_args, **_kwargs):
        pytest.fail("The bounded item quote must not use AI or quote a courier")

    monkeypatch.setattr(service, "storefront_intent", unexpected)
    monkeypatch.setattr(service, "delivery_quote", unexpected)
    reply = ask(question)
    assert reply["action"] == "product-answer" and reply["state"] == "browsing"
    assert f"LKR {amount}" in reply["message"] and reply["language"] == language
    assert "availableStock" not in reply["product"]
    assert "cartSummary" not in reply and chat.cart == [] and not chat.session.get("orderId")


def test_item_quote_preserves_even_a_stale_cart_and_existing_delivery_question(shortlist):
    ask, chat, _ = shortlist
    stored = [{"variantId": "v-xl", "quantity": 2}]  # New stock: only one is available.
    draft = {"address": {"district": "Galle"}, "deliveryQuestion": "time"}
    pending = {"choices": ["buds", "shoes"], "locale": "en", "topic": "price",
               "expiresAt": datetime.now(timezone.utc) + timedelta(minutes=8)}
    chat.session.update(state="quoting-district", cart=deepcopy(stored), customerDraft=deepcopy(draft),
                        pendingVariantId="v-xl", selectedProductId="shoes", pendingListingQuestion=deepcopy(pending))

    reply = ask("GM2 Pro Earbuds 2kata items total eka kiyada? delivery nogaha",
                cart=[{"variantId": "v-buds", "quantity": 2}])
    assert reply["state"] == "quoting-district" and "9,000.00" in reply["message"]
    assert not {"cart", "cartSummary", "customerDraft"} & reply.keys()
    assert chat.session["cart"] == stored and chat.session["customerDraft"] == draft
    assert chat.session["pendingVariantId"] == "v-xl" and chat.session["selectedProductId"] == "shoes"
    assert chat.session["pendingListingQuestion"] == pending


@pytest.mark.parametrize("quantity", ["0", "-2", "2.5", "100", "2; 3 items"])
def test_invalid_or_conflicting_counts_request_a_whole_quantity(shortlist, quantity):
    ask, chat, _ = shortlist
    reply = ask(f"Runner Shoes S Qty {quantity}, what is the total without shipping?")
    assert "whole number" in reply["message"] and "LKR" not in reply["message"]
    assert reply["state"] == "browsing" and not chat.cart


def test_insufficient_stock_does_not_reveal_stock_count_or_quote_wrong_variant(shortlist):
    ask, chat, products = shortlist
    reply = ask("Runner Shoes XL 3kata items subtotal eka kiyada? delivery nathuwa")
    assert "quantity" in reply["message"] and "stock confirm karanna ba" in reply["message"]
    assert "LKR" not in reply["message"] and "1 in stock" not in reply["message"]

    original = products[1]["variants"].pop()  # XL drops out of the public listing.
    assert original["size"] == "XL"
    reply = ask("Runner Shoes XL gaana kiyada? delivery nathuwa")
    assert "stock confirm karanna ba" in reply["message"] and "LKR" not in reply["message"]
    assert not chat.cart and not chat.session.get("orderId")


def test_item_money_is_exact_at_the_sellers_supported_integer_precision(shortlist):
    ask, _, products = shortlist
    products[0]["variants"][0]["sellingPriceMinor"] = 9007199254740993
    reply = ask("How much are 2 GM2 Pro Earbuds without shipping?")
    assert "LKR 180,143,985,094,819.86" in reply["message"]


def test_explicit_unknown_item_does_not_fall_back_to_previously_selected_model(shortlist):
    ask, chat, _ = shortlist
    chat.session["selectedProductId"] = "shoes"
    reply = ask("Unknown Model XL Qty 2, subtotal without delivery?")
    assert reply["message"] == "Which product should I price without shipping?"
    assert reply["product"] is None and chat.session["selectedProductId"] == "shoes"


@pytest.mark.parametrize("question", [
    "Runner Shoes delivery eka kiyada?",
    "How much is shipping?",
    "Runner Shoes XL price without shipping, and what is the courier charge?",
])
def test_genuine_shipping_keeps_ordinary_district_routing(shortlist, question):
    ask, chat, _ = shortlist
    assert item_quote_question(question) is None
    assert service.is_delivery_fee_question(question)
    reply = ask(question)
    assert reply["action"] == "collect-quote-district"
    assert reply["state"] == "quoting-district"


@pytest.mark.parametrize("question", [
    "Place my order for Runner Shoes, what is the total without shipping?",
    "Runner Shoes subtotal without shipping, and a COD question",
    "Tracking my order: what is the total without shipping?",
])
def test_explicit_non_quote_intents_are_not_taken_over(question):
    assert item_quote_question(question) is None
