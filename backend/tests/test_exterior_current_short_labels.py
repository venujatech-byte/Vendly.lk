"""Only the two newest seller cards can authorize a short shape-label comparison."""
from copy import deepcopy
from unittest.mock import patch

import pytest

from app.services.shopping_exterior_span import exterior_short_targets, exterior_short_value_labels, exterior_span_reply
from scripts import replay_lk_storefront as route
from test_exterior_span_comparison import listing


SQUARE = listing("square", "Kora Square", "Overall outside width is 28.2 cm; internal width is 23 cm.")
ROUND = listing("round", "Kora Round", "Outside diameter is 291 mm including the rim; internal diameter is 25 cm.")
OLD = listing("old", "Nila Deep Casserole", "Exterior width is 97 cm.")
PRODUCTS = [SQUARE, ROUND, OLD]
LATEST = ["square", "round"]
TYPED = "What is the outside width of Square and the outside diameter of Round?"
WIDTH = "What are the outside widths of Square and Round?"
BORON_QUERY = "Oven width compare karaddi Square 23 saha Round 24 da? Inside width mix karanna epa."


def _offline(question, locale, phrases, products=PRODUCTS, previous=("old",), forbidden=()):
    old_id = previous[0] if previous else None
    fixture = {
        "business": {"name": "Fictional Baking Store", "currency": "LKR"},
        "products": products, "selectedProductId": old_id, "detailProductId": old_id,
        "shownProductIds": LATEST, "previousShownProductIds": list(previous),
        "cart": [{"variantId": "old-v", "quantity": 1}] if old_id else [],
        "customerDraft": {"deliveryNote": "Keep current draft"} if old_id else {},
        "sessionLanguage": "si" if locale == "si-Latn" else locale,
    }
    case = {
        "id": "two-current-short-labels", "locale": locale, "intent": "comparison_scope", "fixture": "synthetic",
        "question": question, "expect": {
            "outcome": "supported", "facts": ["separate seller exterior measurements"], "mutation": "none",
            "actions": ["conversation"], "productIds": [], "currentProductId": old_id,
            "replyLanguage": locale, "replyScript": {"en": "latin", "si": "sinhala", "si-Latn": "latin", "ta": "tamil"}[locale],
            "allText": phrases, "noneText": ["97 cm", "21 cm", "25 cm", "fits", "wider", "LKR", "Warranty", *forbidden],
        },
    }
    with route.Replay() as replay:
        for method in ("storefront_intent", "generate_comparison_answer", "generate_product_answer",
                       "translate_chat_message", "notify_seller_attention"):
            replay.stack.enter_context(patch.object(replay.service, method, side_effect=AssertionError(method)))
        with patch("app.services.ai_service.request_ai_text", side_effect=AssertionError("provider")):
            result = replay.case(case, deepcopy(fixture))
        state = replay.store.documents[route.SESSION_DOC]
        assert state["selectedProductId"] == state["detailProductId"] == old_id
        assert state["lastShownProductIds"] == LATEST and state["previousShownProductIds"] == list(previous)
        assert state["cart"] == fixture["cart"] and state["customerDraft"] == fixture["customerDraft"]
        assert not state.get("recentTurns") and not state.get("orderId")
        assert not replay.network_attempts and not replay.domain_attempts
    assert result["passed"], (result["failures"], result["reply"])


@pytest.mark.parametrize(("locale", "question"), [
    ("en", TYPED),
    ("si", "Square එකෙයි Round එකෙයි පිටත පළල කීයද? ඇතුළේ මිනුම නෙවෙයි."),
    ("si-Latn", "Square ekai Round ekai pita palala wen wenama kiyanna puluwanda?"),
    ("ta", "Square, Round இரண்டுக்கும் வெளிப்புற அகலம் எவ்வளவு?"),
])
def test_current_whole_suffixes_give_separately_labeled_seller_dimensions(locale, question):
    _offline(question, locale, ["Kora Square: Overall outside width is 28.2 cm",
                                 "Kora Round: Outside diameter is 291 mm including the rim"], forbidden=("23 cm",))


def test_boron_two_guess_question_keeps_printed_width_and_rim_diameter_distinct():
    boron = [
        listing("square", "Boron Square", "Boron Square has a 21 cm internal width; its outside width is 23 cm."),
        listing("round", "Boron Round", "Boron Round has a 20 cm internal diameter; outside diameter is 24 cm including the rim."),
    ]
    _offline(BORON_QUERY, "si-Latn", ["Boron Square: its outside width is 23 cm",
        "Boron Round: outside diameter is 24 cm including the rim"], boron, previous=(), forbidden=("20 cm",))


def test_wrong_buyer_guesses_do_not_become_seller_measurements():
    question = "Pan width compare karana kota Square 29 saha Round 31 da? Inside size mix karanna epa."
    _offline(question, "si-Latn", ["28.2 cm", "291 mm including the rim"], forbidden=("29 cm", "31 cm", "23 cm"))


@pytest.mark.parametrize(("question", "latest", "prior"), [
    (WIDTH, ["square", "round", "old"], []),
    (WIDTH, ["square", "unpublished"], ["round", "old"]),
    (WIDTH, LATEST, ["unknown-prior"]),
    (WIDTH, ["round", "round"], []),
    ("Square එකෙයි කලින් පෙන්නපු Round එකෙයි පිටත පළල කීයද?", LATEST, ["old"]),
    ("What are the outside widths of Square and Round and will they fit my oven?", LATEST, []),
    ("Compare the outside widths of Square, Round and Oval.", LATEST, []),
    ("What are the outside widths of Square and Roundup?", LATEST, []),
    ("Compare the outside widths of Square Plus and Round.", LATEST, []),
    ("What are the outside widths of Square and Round and what does it cost?", LATEST, []),
    ("What are the outside width and warranty of Square and Round?", LATEST, []),
    ("Oven width compare karaddi Square 23 saha Round 24 da?", LATEST, []),
    ("Oven width compare karaddi Square 23 saha Square 24 da? Inside width mix karanna epa.", LATEST, []),
    ("Oven width compare karaddi Square 23 saha Round 24 da? Will it fit?", LATEST, []),
])
def test_short_labels_do_not_override_stale_scope_or_other_shopping_axes(question, latest, prior):
    assert exterior_short_targets(question, PRODUCTS, latest, prior, exterior_short_value_labels(question)) is None


@pytest.mark.parametrize("collision", [
    listing("collision", "Miro Round Pan", "Outside width is 61 cm."),
    {**listing("collision", "Miro Serving Pan", "Outside width is 61 cm."), "shortCode": "ROUND"},
    {**listing("collision", "Miro Serving Pan", "Outside width is 61 cm."), "variants": [{"sku": "ROUND-71"}]},
])
def test_any_other_public_title_shortcode_or_sku_owner_blocks_the_alias(collision):
    assert exterior_short_targets(WIDTH, [*PRODUCTS, collision], LATEST) is None
    assert exterior_short_targets(BORON_QUERY, [*PRODUCTS, collision], LATEST,
                                  value_labels=exterior_short_value_labels(BORON_QUERY)) is None


def test_same_family_required_and_explicit_role_mismatch_does_not_supply_other_dimension():
    assert exterior_short_targets(WIDTH, [SQUARE, {**ROUND, "name": "Miro Round"}, OLD], LATEST) is None
    typed_other_axis = [SQUARE, {**ROUND, "description": "Outside width is 29.1 cm."}, OLD]
    items, fields = exterior_short_targets(TYPED, typed_other_axis, LATEST)
    assert fields == {"square": "width", "round": "diameter"}
    assert exterior_span_reply(TYPED, items, "en", lambda *_: False, fields) is None


@pytest.mark.parametrize("other", [
    {"description": "Outside diameter is 29.1 cm, fits any standard oven."},
    {"aiDescription": "Outside diameter is 58 cm."},
    {"description": "Internal diameter is 25 cm."},
])
def test_unaffirmed_or_conflicting_seller_scope_is_not_joined_to_the_other_card(other):
    items, fields = exterior_short_targets(WIDTH, [SQUARE, {**ROUND, **other}, OLD], LATEST)
    assert exterior_span_reply(WIDTH, items, "en", lambda *_: False, fields) is None
