"""A current Standard single-option card can have a read-only item price."""

from copy import deepcopy
from unittest.mock import Mock, patch

import pytest

from app.services import ai_service, public_chat_service as service
from app.services.shopping_item_quote import item_quote_question, item_quote_text
from scripts.replay_lk_storefront import Replay, SESSION_DOC


_PRODUCT = {
    "id": "mint-fan", "name": "MintLatch R24", "categoryName": "Desk Fans", "hasSizes": False,
    "sellingPriceMinor": 819_900, "weightGrams": 650, "availableStock": 8,
    "variants": [{"id": "mint-r24", "size": "Standard", "sku": "MLR24", "sellingPriceMinor": 353_725,
                  "weightGrams": 650, "availableStock": 8}],
}
_DECOY = {
    "id": "maple-fan", "name": "Maple Lantern E2", "categoryName": "Desk Fans", "hasSizes": False,
    "sellingPriceMinor": 418_000, "weightGrams": 620, "availableStock": 5,
    "variants": [{"id": "maple-e2", "size": "", "sellingPriceMinor": 418_000, "weightGrams": 620,
                  "availableStock": 5}],
}
_ORDINAL = "What is the price without shipping of the second card on this list?"
_SPLIT = "Reply in Tamil: How much is Mint Latch R‑24 without shipping?"
_PRICE = "LKR 3,537.25"


def run(question, *, product=None, locale="en", strict_local=True, existing_cart=False):
    fixture = {
        "business": {"name": "Fictional Upstairs Fans", "currency": "LKR"},
        "products": [deepcopy(_PRODUCT if product is None else product), deepcopy(_DECOY)],
        "shownProductIds": ["retired-fan", "mint-fan", "maple-fan"],
        "previousShownProductIds": ["retired-fan", "mint-fan", "maple-fan"],
        "selectedProductId": "maple-fan",
        "cart": [{"variantId": "maple-e2", "quantity": 1}] if existing_cart else [],
        "customerDraft": {"deliveryNote": "fixture draft unchanged"},
        "couriers": [{"id": "hill-fixture", "name": "Fictional Hill Courier", "firstKgPriceMinor": 48800,
                      "extraKgPriceMinor": 12500, "districtFirstKgPricesMinor": {"kandy": 38375},
                      "averageDeliveryDays": 2, "waybillStart": 41, "waybillEnd": 98}],
    }
    with Replay() as replay:
        provider, courier = Mock(return_value=None), Mock(wraps=service.delivery_quote)
        with patch.object(ai_service, "request_ai_text", provider), patch.object(service, "delivery_quote", courier):
            result = replay.case({
                "id": "standard-fixture", "intent": "item_money", "locale": locale, "question": question,
                "fixture": "local-fixture", "expect": {"outcome": "supported", "facts": [], "mutation": "none"},
            }, fixture)
        assert result["http"] == 200 and not replay.domain_attempts and not replay.network_attempts, result
        assert replay.store.documents[SESSION_DOC]["cart"] == fixture["cart"]
        assert not replay.store.documents[SESSION_DOC].get("orderId")
        if strict_local:
            assert replay.store.documents[SESSION_DOC]["customerDraft"] == fixture["customerDraft"]
            provider.assert_not_called()
            courier.assert_not_called()
        return result


@pytest.mark.parametrize(("question", "locale", "exclusion"), [
    (_ORDINAL, "en", "excluding shipping"),
    (_SPLIT, "ta", "கட்டணம் சேர்க்கப்படவில்லை"),
])
def test_legacy_bound_default_quotes_one_current_standard_row(question, locale, exclusion):
    result = run(question, locale=locale)
    assert result["action"] == "product-answer" and result["state"] == "browsing"
    assert result["replyLanguage"] == locale and "MintLatch R24" in result["reply"]
    assert _PRICE in result["reply"] and exclusion in result["reply"]
    assert not any(wrong in result["reply"] for wrong in ("8,199.00", "4,180.00", "8 in stock"))


@pytest.mark.parametrize("changes", [
    {"hasSizes": True},
    {"availableStock": 0, "rowStock": 0},
    {"status": "archived"},
    {"status": "active", "rowStatus": "draft"},
    {"colourName": "Blue"},
    {"rowCurrency": "USD"},
    {"rowPrice": 0},
    {"anotherRow": True},
])
def test_ordinal_does_not_offer_an_ineligible_or_ambiguous_standard(changes):
    product = deepcopy(_PRODUCT)
    row = product["variants"][0]
    updates = {key: value for key, value in changes.items() if not key.startswith("row") and key != "anotherRow"}
    product.update(updates)
    for fixture_key, row_key in {"rowStock": "availableStock", "rowStatus": "status",
                                 "rowCurrency": "currency", "rowPrice": "sellingPriceMinor"}.items():
        if fixture_key in changes:
            row[row_key] = changes[fixture_key]
    if changes.get("anotherRow"):
        product["variants"].append({**row, "id": "mint-other", "size": "L", "sku": "MLR24-L"})
    result = run(_ORDINAL, product=product)
    assert _PRICE not in result["reply"] and "4,180.00" not in result["reply"], result


@pytest.mark.parametrize("question", [
    "What's the price without shipping of the first card from the earlier list?",
    "What is the price without shipping of the second card, SKU MLR25?",
    "What is the price without shipping of the second card, SKU MLR24, blue colour?",
    "What is the price without shipping of the second card, Standard option, size Large?",
    "What is the price without shipping of the second card, Standard option, SKU WRONG25?",
    "What is the price without shipping of the blue second card on this list?",
    "What is the price without shipping of the second card in Large?",
    "What is the price in American dollars without shipping of the second card on this list?",
    "Reply in Tamil: How much is Mint Latch R-24 in US$ without shipping?",
])
def test_legacy_standard_never_replaces_stale_named_conflicting_or_foreign_selection(question):
    result = run(question, locale="ta" if "Tamil" in question else "en")
    assert _PRICE not in result["reply"] and "4,180.00" not in result["reply"], result


def test_pure_known_sku_and_standard_option_can_both_name_the_same_existing_row():
    result = run("What is the price without shipping of the second card, Standard option, SKU MLR24?")
    assert result["action"] == "product-answer"
    assert "MintLatch R24 · Standard" in result["reply"] and _PRICE in result["reply"]


def test_implicit_legacy_default_does_not_bypass_an_existing_cart_gate():
    result = run(_ORDINAL, existing_cart=True)
    assert result["state"] == "browsing" and _PRICE not in result["reply"]


@pytest.mark.parametrize("question", [
    "How much is MintLatch R24 including delivery to Kandy?",
    "Which desk fans are under LKR 4,100 including delivery to Kandy?",
])
def test_true_delivered_and_budget_questions_never_use_this_item_quote(question):
    assert item_quote_question(question) is None
    result = run(question, strict_local=False)
    assert "excluding shipping" not in result["reply"] and _PRICE not in result["reply"]


@pytest.mark.parametrize("amount", [float("nan"), float("inf"), 125.5, -1, True])
def test_non_exact_or_non_positive_amount_never_unlocks_implicit_standard_quote(amount):
    product = deepcopy(_PRODUCT)
    product["variants"][0]["sellingPriceMinor"] = amount
    request = item_quote_question(_ORDINAL)
    assert item_quote_text(product, request, 99, bound_reference="ordinal")[0] != "item-quote-price"
