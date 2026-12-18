import pytest

from app.services import public_chat_service as service
from test_chat_conversation import chat


@pytest.mark.parametrize(("message", "amount", "ceiling"), [
    ("under LKR 2,000.99", 200099, 200098),
    ("within LKR 2,000.99", 200099, 200099),
    ("1999.50 or less", 199950, 199950),
    ("under 2.5k", 250000, 249999),
    ("2.5k or less", 250000, 250000),
    ("2000ට අඩු", 200000, 199999),
    ("2000க்கு கீழ்", 200000, 199999),
])
def test_chat_budget_keeps_the_whole_number_and_uses_cents(message, amount, ceiling):
    match = service.SHOPPING_BUDGET.search(message) or service.PRICE_SUFFIX.search(message)
    assert service.budget_minor_amount(match) == amount
    assert service.budget_ceiling(match) == ceiling


@pytest.mark.parametrize("message", ["under 2.0001", "1,23 or less", "20k mAh", "under 20k mAh"])
def test_invalid_budget_or_capacity_is_not_partly_read_as_money(message):
    assert service.SHOPPING_BUDGET.search(message) is None
    assert service.PRICE_SUFFIX.search(message) is None


def test_live_chat_budget_cards_use_available_variant_prices(chat, monkeypatch):
    def variant(key, price, stock=10):
        return {"id": key, "sellingPriceMinor": price, "availableStock": stock}

    def item(key, base, variants):
        return {"id": key, "name": key, "categoryName": "Earbuds", "sellingPriceMinor": base,
                "availableStock": 10, "variants": variants}

    products = [
        item("Misleading Base", 170000, [variant("expensive", 230000), variant("out", 150000, 0)]),
        item("Affordable Option", 240000, [variant("valid", 199950), variant("other", 250000)]),
        item("Exact Limit", 150000, [variant("equal", 200099)]),
    ]
    monkeypatch.setattr(service, "session_catalog", lambda *_: {"business": {"name": "Shop"}, "products": products})
    strict = chat.say("show earbuds under LKR 2000.99")
    assert [(item["id"], item["sellingPriceMinor"]) for item in strict["products"]] == [("Affordable Option", 199950)]
    assert [v["id"] for v in strict["products"][0]["variants"]] == ["valid"]
    inclusive = chat.say("show earbuds up to LKR 2000.99")
    assert {item["id"] for item in inclusive["products"]} == {"Affordable Option", "Exact Limit"}
    assert products[1]["sellingPriceMinor"] == 240000
    assert len(products[1]["variants"]) == 2


@pytest.mark.parametrize("message", ["1.5", "100", "1,000", "-2"])
def test_chat_reasks_for_an_invalid_quantity_instead_of_truncating_it(chat, message):
    chat.say("I want GM2 Pro Earbuds", intent="start_order", productQuery="GM2 pro")
    reply = chat.say(message, intent="set_quantity", quantity=1)
    assert reply["state"] == "awaiting-item-quantity"
    assert chat.cart == []


def test_cart_does_not_silently_clip_a_total_or_add_to_its_line_limit():
    cart = [{"variantId": "v", "quantity": 98}]
    assert service.set_variant_quantity(cart, "v", 2, 100, "add") == (cart, None)
    assert service.set_variant_quantity(cart, "v", 100, 100) == (cart, None)
    assert service.set_variant_quantity(cart, "v", 1, 100, "add") == ([{"variantId": "v", "quantity": 99}], 99)
