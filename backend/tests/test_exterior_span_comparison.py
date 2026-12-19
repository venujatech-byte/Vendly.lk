"""Read the same published exterior dimension without shopping side effects."""
from copy import deepcopy
from unittest.mock import patch

import pytest

from app.services.shopping_exterior_span import exterior_span_question, exterior_span_reply, exterior_span_targets
from scripts import replay_lk_storefront as route


def listing(pid, name, evidence, *, extra=""):
    return {"id": pid, "name": name, "description": evidence, "aiDescription":extra,
            "categoryName": "Fictional housewares", "availableStock": 3, "sellingPriceMinor": 239975,
            "variants": [{"id":f"{pid}-v","availableStock":3,"size":"","sellingPriceMinor":239975}]}


PRODUCTS=[
    listing("square","Samu Square","Outside width is 23.4 cm; internal width is 20 cm."),
    listing("round","Nila Round","Outside diameter is 25.7 cm including the rim; internal diameter is 21 cm."),
]
QUESTION="What is the outside width of Samu Square and the outside diameter of Nila Round?"
PROOFS=["Outside width is 23.4 cm","Outside diameter is 25.7 cm including the rim"]


def _offline(question, items, phrases, *, locale="en"):
    older=listing("older","Earlier Deep","External width: 89 cm.")
    fixture={"business":{"name":"Fictional household shop","currency":"LKR"},"products":[*items,older],
             "selectedProductId":"older","detailProductId":"older","shownProductIds":[p["id"] for p in items],
             "cart":[{"variantId":"older-v","quantity":1}],"customerDraft":{"deliveryNote":"not edited"},
             "sessionLanguage":"si" if locale=="si-Latn" else locale,"facts":{"width":"Two published exterior values."}}
    case={"id":"two-exterior-spans","locale":locale,"intent":"comparison_scope","fixture":"fictional",
          "signature":"two named widths","question":question,
          "expect":{"outcome":"supported","facts":["width"],"mutation":"none","currentProductId":"older",
                    "actions":["conversation"],"allText":phrases,"noneText":["89 cm","20 cm","21 cm","LKR"],
                    "replyLanguage":locale,"replyScript":{"en":"latin","si":"sinhala","si-Latn":"latin","ta":"tamil"}[locale]}}
    with route.Replay() as replay:
        for method in ("storefront_intent","generate_comparison_answer","generate_product_answer",
                       "translate_chat_message","notify_seller_attention"):
            replay.stack.enter_context(patch.object(replay.service,method,side_effect=AssertionError(method)))
        result=replay.case(case,deepcopy(fixture))
        stored=replay.store.documents[route.SESSION_DOC]
        assert stored["selectedProductId"]=="older" and stored["detailProductId"]=="older"
        assert stored["lastShownProductIds"]==fixture["shownProductIds"]
        assert stored["cart"]==fixture["cart"] and stored["customerDraft"]==fixture["customerDraft"]
        assert not stored.get("orderId") and not stored.get("recentTurns")
        assert not replay.network_attempts and not replay.domain_attempts
    assert result["passed"], (result["failures"],result["reply"])
    return result


def test_preserves_width_vs_outside_diameter_without_sorting_or_selecting():
    _offline(QUESTION,PRODUCTS,["Samu Square","Nila Round",*PROOFS])


@pytest.mark.parametrize("locale,question",[
    ("si","Samu Square එකෙයි Nila Round එකෙයි පිටත පළල කීයද? Round එකේ rim එකත් එක්ක කියන්න; ඇතුළේ මිනුම නෙවෙයි."),
    ("si-Latn","Samu Square ekai Nila Round ekai pita palala wen wenama kiyanna puluwanda? Athule space eka nemei."),
    ("ta","Samu Square, Nila Round இரண்டுக்கும் வெளிப்புற அகலம் எவ்வளவு?"),
])
def test_two_exact_local_names_receive_only_the_original_two_values(locale,question):
    _offline(question,PRODUCTS,["Samu Square","Nila Round",*PROOFS],locale=locale)


TITLE_PAIR = [
    listing("copper", "Cedar Flat Pan", "Outside width is 31.2 cm. The inside width is 27.2 cm."),
    listing("rim", "Mango Rim Cooker", "Outside diameter is 287 mm including the rim. Internal diameter is 24.1 cm."),
]
TITLE_PROOFS = [
    "• Cedar Flat Pan: Outside width is 31.2 cm.",
    "• Mango Rim Cooker: Outside diameter is 287 mm including the rim.",
]


@pytest.mark.parametrize(("locale", "question"), [
    ("en", "What is the outside width of Cedar Flat Pan and the outside diameter of Mango Rim Cooker?"),
    ("si", "Cedar Flat Pan එකෙයි Mango Rim Cooker එකෙයි පිටත පළල කීයද?"),
    ("si-Latn", "Cedar Flat Pan ekai Mango Rim Cooker ekai pita palala wen wenama kiyanna puluwanda?"),
    ("ta", "Cedar Flat Pan, Mango Rim Cooker இரண்டுக்கும் வெளிப்புற அகலம் எவ்வளவு?"),
])
def test_qualifier_in_exact_product_title_is_not_a_requested_measurement_condition(locale, question):
    result = _offline(question, TITLE_PAIR, TITLE_PROOFS, locale=locale)
    assert "27.2 cm" not in result["reply"] and "24.1 cm" not in result["reply"]


def test_repeated_full_model_can_still_scope_an_explicit_rim_request():
    question = (
        "Cedar Flat Pan එකෙයි Mango Rim Cooker එකෙයි පිටත පළල කීයද? "
        "Mango Rim Cooker එකේ rim එකත් එක්ක කියන්න."
    )
    _offline(question, TITLE_PAIR, TITLE_PROOFS, locale="si")


def test_explicit_common_rim_request_still_requires_both_seller_conditions():
    question = "Compare the outside widths of Cedar Flat Pan and Mango Rim Cooker including the rim."
    assert exterior_span_targets(question, TITLE_PAIR, ["copper", "rim"]) == TITLE_PAIR
    assert exterior_span_reply(question, TITLE_PAIR, "en", lambda text, item: False) is None
    both = [listing("copper", "Cedar Flat Pan", "Outside width is 31.2 cm including the rim."), TITLE_PAIR[1]]
    _offline(question, both, ["31.2 cm including the rim", TITLE_PROOFS[1]])


def test_rails_in_exact_title_are_not_the_same_as_rails_in_the_request():
    items = [
        listing("rails", "Savi Side Rails", "Outside width is 43 cm."),
        listing("rack", "Nila Rack", "Outside width is 47.5 cm with side rails installed."),
    ]
    question = "What are the outside widths of Savi Side Rails and Nila Rack?"
    _offline(question, items, ["Savi Side Rails: Outside width is 43 cm", "47.5 cm with side rails installed"])
    explicit = "Compare the outside widths of Savi Side Rails and Nila Rack with side rails installed."
    assert exterior_span_reply(explicit, items, "en", lambda text, item: False) is None


def test_exact_label_equal_to_a_part_does_not_remove_an_explicit_condition():
    only_part = listing("rim", "Rim", "Outside diameter is 287 mm including the rim.")
    question = "Compare the outside widths of Cedar Flat Pan and Rim including the rim."
    assert exterior_span_reply(question, [TITLE_PAIR[0], only_part], "en", lambda text, item: False) is None


@pytest.mark.parametrize("question", [
    "Compare the outside widths of Cedar Flat Pan, Mango Rim Cooker and Mira Tray.",
    "Cedar Flat Pan එකෙයි Mango Rim Cooker එකෙයි කුමුදු ට්‍රේ එකෙයි පිටත පළල කීයද?",
])
def test_qualifier_in_title_does_not_relax_unlisted_third_item_scope(question):
    assert exterior_span_targets(question, TITLE_PAIR, ["copper", "rim"]) is None


def test_local_exterior_qualifier_only_applies_to_its_already_named_model():
    q="Samu Square එකෙයි Nila Round එකෙයි පිටත පළල කීයද? Round එකේ rim එකත් එක්ක කියන්න."
    _offline(q,PRODUCTS,PROOFS,locale="si")


def test_mixed_published_measurement_units_are_quoted_not_converted_or_ranked():
    second=listing("round","Nila Round","Outside diameter is 257 mm including the rim.")
    _offline(QUESTION,[PRODUCTS[0],second],["23.4 cm","Outside diameter is 257 mm including the rim."])


@pytest.mark.parametrize(("source","extra"),[
    ("Interior width is 21 cm.", ""),
    ("Total depth: 25.7 cm.", ""),
    ("Outside width is up to 25.7 cm.", ""),
    ("Outside diameter: 25.7 cm to 27 cm.", ""),
    ("Outside diameter: 25.7 cm to 27.", ""),
    ("Outside width: 25.7 cm.\nOutside width: 26.2 cm.", ""),
    ("Outside width is approximately 25.7 cm.", ""),
    ("Outside width: 0 cm.", ""),
    ("Outside width: -25.7 cm.", ""),
    ("Outer width is 25.7 cm; only with the handle removed.", ""),
    ("Outside width is 25.7 cm. Only when folded.", ""),
    ("Packing specifications:\nOutside width is 25.7 cm.", ""),
    ("Internal width: 21 cm.", "Outside diameter 25.7 cm"),
    ("Outside diameter is 25.7 cm.", "Outside diameter is 26.2 cm."),
])
def test_unknown_interval_or_conflicting_measure_does_not_invent_a_pair(source,extra):
    items=[PRODUCTS[0],listing("round","Nila Round",source,extra=extra)]
    assert exterior_span_reply(QUESTION,items,"en",lambda text,item:False) is None


def test_positive_handle_relation_requires_handle_qualification_on_both_values():
    q="Compare the outside widths of Samu Square and Nila Round with the handles attached."
    first=listing("square","Samu Square","Outside width including the fixed handles: 43 cm.")
    excluded=listing("round","Nila Round","Outside diameter is 44 cm including the rim but not the handles.")
    omitted=listing("round","Nila Round","Outside diameter is 44 cm including the rim.")
    both=listing("round","Nila Round","Outside diameter including the handles: 47 cm.")
    for invalid in excluded,omitted:
        assert exterior_span_reply(q,[first,invalid],"en",lambda text,item:False) is None
    _offline(q,[first,both],["43 cm","47 cm","including the handles"])


@pytest.mark.parametrize("q", [
    "Compare the outside width of Samu Square and Nila Round and what are the prices?",
    "What are the outside widths and heights of Samu Square and Nila Round?",
    "Will Samu Square or Nila Round fit, given the outside width?",
    "What is the outside width of Samu Square and the one from the other seller?",
    "Which is wider outside, Samu Square or Nila Round?",
    "What are both the outside and inside widths of Samu Square and Nila Round?",
    "Show Samu Square and Nila Round under LKR 2000 by outside width.",
])
def test_other_axes_or_foreign_store_bypass_this_narrow_feature(q):
    assert not exterior_span_question(q)


@pytest.mark.parametrize(("question","latest"), [
    (QUESTION,["square","retired"]),
    (QUESTION,[]),
    ("What is the outside width of Samu Square Pro and Nila Round?",["square","round"]),
    ("What is the outside width of Samu Square, not Nila Round?",["square","round"]),
    ("Compare the outside widths of Samu Square, Nila Round and Mira Tray.",["square","round"]),
    ("Samu Square එකෙයි Nila Round එකෙයි කුමුදු ට්‍රේ එකෙයි පිටත පළල කීයද?",["square","round"]),
])
def test_stale_negated_or_qualified_model_does_not_borrow_live_other_proof(question,latest):
    assert exterior_span_targets(question,PRODUCTS,latest) is None
