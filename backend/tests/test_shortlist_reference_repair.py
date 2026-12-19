"""Read-only shortlist disambiguation at the public storefront POST."""

import pytest

from app.services.shopping_clarification import shortlist_question
from test_chat_conversation import chat
from test_listing_question_clarification import shortlist


@pytest.mark.parametrize("question,language,notice", [
    ("Is the first card from the earlier list still available?", "en", "no longer available"),
    ("කලින් පෙන්නපු list එකේ පළවෙනි එක තාම තියෙනවද?", "si", "දැන් නැහැ"),
    ("Kalin pennapu list eke palaweni eka dan thiyenawada?", "si", "dan naha"),
    ("முன்பு காட்டிய பட்டியலில் முதலாவது இப்போது கிடைக்குமா?", "ta", "கிடைக்கவில்லை"),
    ("முந்தைய பட்டியலில் முதல் மாடல் இன்னமும் கிடைக்குமா?", "ta", "கிடைக்கவில்லை"),
])
def test_missing_original_slot_is_not_treated_as_the_surviving_card(shortlist, question, language, notice):
    ask, chat, products = shortlist
    products.pop(0)
    chat.session.update({
        "selectedProductId": "buds",
        "lastShownProductIds": ["shoes"],
        "previousShownProductIds": ["buds", "shoes"],
    })

    body = ask(question)

    assert body["action"] == "conversation" and body["language"] == language
    assert notice in body["message"] and body["message"].count("?") == 1
    assert "LKR" not in body["message"] and not body.get("product") and not body.get("products")
    assert chat.state == "browsing" and not chat.cart and not chat.session.get("orderId")


@pytest.mark.parametrize("question,language,prompt", [
    ("I did not select a model. What is the price for this?", "en", "Which model"),
    ("Earbuds එකේ price එක කියන්නකෝ, model එක මොකක්ද කියලා මට මතක නෑ?", "si", "මොන model"),
    ("Me list eke model eka select kare na, mekata gaana kiyada?", "si", "Koi eka"),
    ("இந்தப் பொருளின் விலை என்ன? மாடல் எது ஞாபகம் இல்லை.", "ta", "எந்த மாடலை"),
])
def test_ambiguous_model_needs_one_question_not_a_guessed_price(shortlist, question, language, prompt):
    ask, chat, _products = shortlist
    chat.session["lastShownProductIds"] = []

    body = ask(question)

    assert body["action"] == "conversation" and body["language"] == language
    assert prompt in body["message"] and body["message"].count("?") == 1
    assert "LKR" not in body["message"] and not body.get("product")
    assert chat.state == "browsing" and not chat.cart and not chat.session.get("selectedProductId")


def test_live_second_slot_price_survives_removed_first_without_reindexing(shortlist):
    ask, chat, products = shortlist
    products.pop(0)

    body = ask("What’s the price of the second card on this list?")

    assert body["action"] == "product-answer" and body["product"]["id"] == "shoes"
    assert "LKR 9,000.00" in body["message"] and not chat.cart


def test_selected_product_removed_without_a_shortlist_is_not_replaced(shortlist):
    ask, chat, products = shortlist
    products.pop(0)
    chat.session.update({"lastShownProductIds": [], "selectedProductId": "buds"})

    body = ask("මේකේ මිල කීයද?")

    assert body["action"] == "conversation" and body["language"] == "si"
    assert "දැන් නැහැ" in body["message"] and "LKR" not in body["message"]
    assert not body.get("product") and not chat.cart


def test_known_stale_selection_is_not_substituted_when_older_slots_are_unavailable(shortlist):
    ask, chat, products = shortlist
    products.pop(0)
    chat.session.update({"lastShownProductIds": ["shoes"], "selectedProductId": "buds"})

    body = ask("What was the price of the first card from the earlier list?")

    assert body["action"] == "conversation" and "Which model" in body["message"]
    assert not body.get("product") and "LKR" not in body["message"] and not chat.cart


def test_ordinary_explicit_product_and_direct_card_tap_take_precedence(shortlist):
    ask, chat, _products = shortlist
    body = ask("GM2 Pro Earbuds එකේ මිල කීයද?")
    assert body["product"]["id"] == "buds" and "LKR 4,500.00" in body["message"]

    body = ask("show selected product", overviewProductId="shoes")
    assert body["action"] == "show-product" and body["product"]["id"] == "shoes"
    assert not chat.cart


def test_shipping_exclusion_cannot_price_a_different_model_for_a_stale_card(shortlist):
    ask, chat, products = shortlist
    products.pop(0)
    chat.session["selectedProductId"] = "shoes"

    body = ask("This first card from the earlier list: what is the price without shipping?")

    assert body["action"] == "conversation" and "no longer available" in body["message"]
    assert not body.get("product") and "LKR" not in body["message"] and not chat.cart


def test_valid_ordinal_item_only_quote_uses_grounded_original_slot(shortlist):
    ask, chat, products = shortlist
    products[1]["variants"] = [{**products[1]["variants"][0], "size": ""}]

    body = ask("What is the price without shipping of the second card on this list?")

    assert body["action"] == "product-answer" and body["product"]["id"] == "shoes"
    assert "LKR 9,000.00" in body["message"] and "excluding shipping" in body["message"]
    assert not chat.cart


@pytest.mark.parametrize("currency", ["US$", "American dollars"])
def test_foreign_ordinal_item_only_quote_never_uses_the_old_local_amount(shortlist, currency):
    ask, chat, products = shortlist
    products[1]["variants"] = [{**products[1]["variants"][0], "size": ""}]
    body = ask(f"What is the price in {currency} without shipping of the second card on this list?")
    assert body["action"] == "conversation" and "USD" in body["message"] and "conversion" in body["message"]
    assert not body.get("product") and "LKR" not in body["message"] and "9,000" not in body["message"]
    assert not chat.cart and not chat.session.get("orderId")


def test_currency_mismatched_original_slot_never_becomes_an_lkr_offer(shortlist):
    ask, chat, products = shortlist
    products[1]["variants"] = [{**products[1]["variants"][0], "size": "", "currency": "USD"}]
    body = ask("What is the price without shipping of the second card on this list?")
    assert body["product"]["id"] == "shoes"
    assert "price" in body["message"].casefold()
    assert "LKR" not in body["message"] and "9,000" not in body["message"]
    assert not chat.cart and not chat.session.get("orderId")


def test_whole_set_shipping_and_cart_instructions_do_not_become_single_card_questions():
    assert shortlist_question("What are the prices of all the cards on this list?") is None
    assert shortlist_question("What is the delivery fee for the first card on this list?") is None
    assert shortlist_question("Add the first card on this list to my cart.") is None
    assert shortlist_question("I did not select a model. Show me the catalogue.") is None
