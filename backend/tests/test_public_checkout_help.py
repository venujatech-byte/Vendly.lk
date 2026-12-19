from copy import deepcopy

import pytest

from app.services.public_chat_service import answer_public_message
from app.services.public_checkout_help import checkout_help_locale
from scripts.replay_lk_storefront import Replay, SESSION_DOC
from test_chat_conversation import FakeBusinessDatabase, chat


HELP = [
    ("Before I decide, explain the checkout steps but don't add to the basket.", "en", "confirm to place your order"),
    ("I'm asking what checkout would require, not confirming this purchase.", "en", "haven’t changed your basket"),
    ("வாங்கும் படிகளை மட்டும் சொல்லுங்கள்; இப்போது ஆர்டர் போட வேண்டாம்.", "ta", "இறுதி ஒப்புதல்"),
    ("Checkout steps சொல்லுங்க; don't place an order yet.", "ta", "கூடையை மாற்றவில்லை"),
    ("ඇණවුමක් දාන්නේ කොහොමද? දැනට ඇණවුමක් දාන්න එපා.", "si", "ඇණවුම තහවුරු"),
    ("Order ekak danne kohomada kiyala kiyanna, dan order ekak epa.", "si-Latn", "order eka confirm"),
]


@pytest.mark.parametrize(("question", "locale", "phrase"), HELP)
def test_actual_checkout_explanation_is_localized_and_leaves_existing_basket_unchanged(question, locale, phrase):
    fixture = {"business": {"name": "Fictional checkout shop"}, "products": [], "sessionState": "browsing",
               "cart": [{"variantId": "remembered-line", "quantity": 1}],
               "customerDraft": {"name": "Saved test name"},
               "facts": {"invariant": "Instructions do not authorize checkout or contact collection."}}
    case = {"id": "checkout-information", "locale": locale, "fixture": "fictional-checkout",
            "intent": "checkout_help", "question": question, "signature": "checkout.help.read-only",
            "expect": {"outcome": "supported", "facts": ["invariant"], "mutation": "none",
                       "allText": [phrase], "actions": ["conversation"],
                       "noneText": ["What is the customer's full name", "How many would you like to order?"]}}
    assert checkout_help_locale(question) == locale
    with Replay() as replay:
        result = replay.case(case, fixture)
        assert result["passed"], result
        assert not replay.store.documents[SESSION_DOC].get("recentTurns")


@pytest.mark.parametrize("message", [
    "checkout", "Please add a Cedar Lamp to my basket and explain checkout.", "Place my order now.",
    "Add one lamp to my cart", "How much is shipping to Colombo before I decide?",
    "Before I order, explain how ANC works on these earbuds.", "What is the return policy before I buy?",
    "Can I pay cash on delivery when I order?", "Where is my order?", "Can I track my existing order?",
    "என் ஆர்டர் நிலை எப்படி?", "මගේ ඇණවුම කොහොමද?", "Mage order eka kohomada?",
])
def test_explicit_purchase_policy_delivery_and_tracking_requests_are_not_checkout_help(message):
    assert checkout_help_locale(message) is None


def test_checkout_help_during_draft_does_not_accept_new_cart_or_customer_details(chat):
    chat.session.update(state="collecting-name", cart=[{"variantId": "v-buds", "quantity": 1}],
                        customerDraft={"name": "Saved fixture"}, pendingVariantId="v-xl")
    initial = deepcopy(chat.session)
    reply = answer_public_message(FakeBusinessDatabase(chat.bank), "session-1", "token", {
        "message": "Before I decide, explain checkout steps; do not add to my basket.",
        "cart": [{"variantId": "v-buds", "quantity": 3}], "customer": {"name": "Different fixture"},
    })
    assert reply["action"] == "conversation"
    assert reply["state"] == "collecting-name"
    assert chat.session == initial


def test_explicit_purchase_and_checkout_still_advance_the_preexisting_flow(chat):
    reply = chat.say("I want to order GM2 Pro Earbuds", intent="start_order", productQuery="GM2 pro")
    assert reply["action"] == "collect-item-quantity"
    chat.say("1", intent="set_quantity", quantity=1)
    reply = chat.say("checkout")
    assert reply["action"] == "collect-name"
    assert chat.cart == [{"variantId": "v-buds", "quantity": 1}]


def test_hypothetical_fractional_quantity_is_a_read_only_localized_question():
    from app.services.public_checkout_help import checkout_quantity_help_locale
    assert checkout_quantity_help_locale("Order 1.5 units") is None
    assert checkout_quantity_help_locale("If I order 1,500 items, what is the quote?") is None
    assert checkout_quantity_help_locale("What happens if I enter 1.5 units without placing an order?") == "en"
    from scripts.replay_lk_storefront import Replay, SESSION_DOC
    fixture = {"business": {"name": "Test shop"}, "products": [], "facts": {"quantity": "Whole number required"}}
    case = {
        "id": "fractional-quantity-guidance-ta", "locale": "ta", "intent": "checkout_guard",
        "fixture": "fictional-cart", "signature": "quantity.guidance.fraction.ta",
        "question": "சீடர் லாம்ப் 1.5 அலகு என்று தந்தால் அதைக் குறைத்தோ கூட்டியோ ஆர்டர் செய்யாமல் இருக்க முடியுமா?",
        "expect": {"outcome": "supported", "facts": ["quantity"], "mutation": "none",
                   "anyText": [["முழு எண்ணிக்கை"]], "replyLanguage": "ta", "replyScript": "tamil"},
    }
    with Replay() as route:
        answer = route.case(case, fixture)
        assert answer["passed"], answer
        assert route.store.documents[SESSION_DOC]["state"] == "browsing"
        assert route.store.documents[SESSION_DOC]["cart"] == []



def test_checkout_help_follows_a_reply_language_without_swallowing_cart_commands(chat):
    reply = chat.say("Reply in Tamil: Explain the checkout steps without placing an order.")
    assert reply["readOnlyCheckoutHelp"] and reply["language"] == "ta"
    assert "இறுதி ஒப்புதல்" in reply["message"] and not chat.cart
    reply = chat.say("Reply in Tamil: Please add one GM2 Pro Earbuds to my cart. Explain the checkout steps.")
    assert not reply.get("readOnlyCheckoutHelp")
