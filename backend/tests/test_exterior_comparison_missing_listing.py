"""An explicit third model is not a license to add a different public listing."""
from copy import deepcopy
from unittest.mock import patch

import pytest

from app.services.shopping_exterior_span import exterior_three_model_names, exterior_unresolved_third
from scripts import replay_lk_storefront as route
from test_exterior_span_comparison import listing

CEDAR = listing("copper", "Cedar Flat Pan", "Outside width is 31.2 cm.")
MANGO = listing("rim", "Mango Rim Cooker", "Outside diameter is 287 mm including the rim.")
MIRTH = listing("older", "Mirth Soup Pot", "Outside width is 89.6 cm.")
LUMA = listing("luma", "Luma Soup Pot", "Outside width is 41.9 cm.")
PRODUCTS = [CEDAR, MANGO, MIRTH]
CURRENT = ["copper", "rim"]
ENGLISH = "Compare the outside widths of Cedar Flat Pan, Mango Rim Cooker and Luma Soup Pot."
ENGLISH_ASK = "What’s its exact listing name or code?"


def _replay_case(question, locale, products=PRODUCTS):
    fixture = {
        "business": {"name": "Fictional household shop", "currency": "LKR"},
        "products": products, "selectedProductId": "older", "detailProductId": "older",
        "shownProductIds": CURRENT, "previousShownProductIds": ["older"],
        "cart": [{"variantId": "older-v", "quantity": 1}],
        "customerDraft": {"deliveryNote": "do not replace this draft"},
        "sessionLanguage": "si" if locale == "si-Latn" else locale,
    }
    case = {
        "id": "exterior-third-model", "locale": locale, "question": question,
        "intent": "comparison_scope", "fixture": "synthetic-shop",
        "expect": {"outcome": "supported", "mutation": "none", "facts": ["same-shop catalogue"]},
    }
    return case, deepcopy(fixture)


@pytest.mark.parametrize(("locale", "question", "expected"), [
    ("en", ENGLISH, ENGLISH_ASK),
    ("si", "Cedar Flat Pan, Mango Rim Cooker සහ Luma Soup Pot කියන තුනේ පිටත පළල සසඳන්න.",
     "හරි නම හෝ කේතය"),
    ("si-Latn", "Cedar Flat Pan, Mango Rim Cooker saha Luma Soup Pot thuna pita palala sasandanna.",
     "anith model eke hari listing name eka"),
    ("ta", "Cedar Flat Pan, Mango Rim Cooker மற்றும் Luma Soup Pot ஆகியவற்றின் வெளிப்புற அகலத்தை ஒப்பிடுங்கள்.",
     "சரியான பட்டியல் பெயர் அல்லது குறியீட்டை"),
    ("en", "Compare the outside widths of Cedar Flat Pan, Mango Rim Cooker and Luma Serving Bowl.",
     ENGLISH_ASK),
    ("en", "Compare the outside widths of Cedar Flat Pan, luma soup pot, and Mango Rim Cooker.",
     ENGLISH_ASK),
    ("ta", "Cedar Flat Pan, Mango Rim Cooker மற்றும் நிலா சூப் பாத்திரம் ஆகியவற்றின் வெளிப்புற அகலத்தை ஒப்பிடுங்கள்.",
     "சரியான பட்டியல் பெயர் அல்லது குறியீட்டை"),
])
def test_explicit_unresolved_listing_gets_one_local_read_only_clarification(locale, question, expected):
    case, fixture = _replay_case(question, locale)
    case["expect"].update(
        outcome="clarify", actions=["conversation"], productIds=[], currentProductId="older",
        replyLanguage=locale, replyScript={"en": "latin", "si": "sinhala", "si-Latn": "latin", "ta": "tamil"}[locale],
        noneText=["Cedar Flat Pan", "Mango Rim Cooker", "Mirth Soup Pot", "Luma", "நிலா", "31.2", "287", "89.6", "LKR"],
    )
    with route.Replay() as replay:
        for method in ("storefront_intent", "generate_comparison_answer", "generate_product_answer",
                       "translate_chat_message", "notify_seller_attention"):
            replay.stack.enter_context(patch.object(replay.service, method, side_effect=AssertionError(method)))
        with patch("app.services.ai_service.request_ai_text", side_effect=AssertionError("provider")):
            result = replay.case(case, fixture)
        saved = replay.store.documents[route.SESSION_DOC]
        assert saved["selectedProductId"] == saved["detailProductId"] == "older"
        assert saved["lastShownProductIds"] == CURRENT
        assert saved["previousShownProductIds"] == ["older"]
        assert saved["cart"] == fixture["cart"] and saved["customerDraft"] == fixture["customerDraft"]
        assert not saved.get("orderId") and not saved.get("recentTurns")
        assert not replay.network_attempts and not replay.domain_attempts
    assert result["passed"], (result["failures"], result["reply"])
    assert expected.casefold() in result["reply"].casefold()
    assert result["reply"].count("?") == 1


@pytest.mark.parametrize(("question", "products", "expected"), [
    ("Compare Cedar Flat Pan and Mango Rim Cooker side by side.", PRODUCTS, ["copper", "rim"]),
    ("Cedar ekai Mango ekai sasandanna.", PRODUCTS, ["copper", "rim"]),
    ("Compare the outside widths of Cedar Flat Pan, Mango Rim Cooker and Mirth Pot.",
     PRODUCTS, ["copper", "rim", "older"]),
    ("Compare the outside widths of Cedar Flat Pan, Mango Rim Cooker and Soup Pot Mirth.",
     PRODUCTS, ["copper", "rim", "older"]),
    (ENGLISH, [*PRODUCTS, LUMA], ["copper", "rim", "luma"]),
])
def test_ordinary_comparison_keeps_real_exact_or_short_model_references(question, products, expected):
    case, fixture = _replay_case(question, "en", products)
    case["expect"].update(actions=["show-category"], productIds=expected)
    with route.Replay() as replay:
        original = replay.service.generate_comparison_answer
        with patch.object(replay.service, "generate_comparison_answer", wraps=original) as compare:
            result = replay.case(case, fixture)
        assert [[p["id"] for p in c.args[0]] for c in compare.call_args_list] == [expected]
    assert result["passed"], (result["failures"], result["reply"])


@pytest.mark.parametrize("question", [
    "Compare the outside widths of Cedar Flat Pan and Mango Rim Cooker including the rim.",
    "Compare the outside widths of Cedar Flat Pan, Mango Rim Cooker, including the rim.",
    "Compare the outside widths of Cedar Flat Pan, Mango Rim Cooker and Luma Pot to fit the shelf.",
    "Compare the outside widths of Cedar Flat Pan, Mango Rim Cooker and Luma Soup Pot before shipping.",
    "Compare the outside widths of Cedar Flat Pan, Mango Rim Cooker and Luma Soup Pot, and their warranty.",
    "Compare the outside widths of Cedar Flat Pan, Mango Rim Cooker, Mirth Soup Pot and Luma Hot Pan.",
    "Compare the outside widths of Cedar Flat Pan, Cedar Flat Pan and Luma Soup Pot.",
    "Which of the two above is cheapest?",
    "What’s the price of Mango Rim Cooker in Sri Lankan rupees?",
    "For a warranty claim, is the courier fee refunded only once you approve it?",
])
def test_other_conditions_and_scopes_are_not_treated_as_a_third_model(question):
    names = exterior_three_model_names(question)
    assert not names or not exterior_unresolved_third(names, PRODUCTS, CURRENT)


def test_must_match_two_distinct_current_listings_and_not_split_inside_their_titles():
    assert not exterior_unresolved_third(exterior_three_model_names(ENGLISH), PRODUCTS, ["rim", "older"])
    cedar_and_pine = {**CEDAR, "name": "Cedar and Pine Pan"}
    products = [cedar_and_pine, MANGO, MIRTH]
    assert exterior_unresolved_third(
        exterior_three_model_names(ENGLISH.replace("Cedar Flat Pan", "Cedar and Pine Pan")), products, CURRENT,
    )
    assert not exterior_unresolved_third(
        exterior_three_model_names("Compare the outside widths of Cedar and Pine Pan and Mango Rim Cooker."),
        products, CURRENT,
    )
