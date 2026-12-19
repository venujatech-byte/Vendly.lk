"""Narrow composite buyer answers from two independent published clauses."""
from copy import deepcopy
from unittest.mock import patch

import pytest

from app.services.shopping_cold_holding import cold_holding_question, cold_holding_reply
from scripts import replay_lk_storefront as route


PAIR = "How much water can this bottle hold, and how long does it keep water cold with ice and the lid closed?"
BODY = "Bottle capacity: 610 mL."
COLD = "Cold retention up to 9 hours with ice and the lid closed, measured at 24°C."
PRODUCT = {"id": "current", "name": "Malu Flask", "description": f"{BODY}\n{COLD}", "categoryName": "Insulated Bottles",
           "availableStock": 3, "sellingPriceMinor": 239975,
           "variants": [{"id": "current-v", "availableStock": 3, "size": "", "sellingPriceMinor": 239975}]}
OLDER = {**PRODUCT, "id": "older", "name": "Nila Flask", "description": "Bottle capacity: 460 mL.\nCold retention up to 17 hours.",
         "variants": [{"id": "older-v", "availableStock": 3, "size": "", "sellingPriceMinor": 239975}]}


def _local(question, expected, *, locale="en", product=None, selected="older",
           shown=("older", "current")):
    fixture = {"business": {"name": "Fictional seller", "currency": "LKR"},
               "products": [product or PRODUCT, OLDER], "selectedProductId": selected,
               "shownProductIds": list(shown), "detailProductId": selected,
               "cart": [{"variantId": "older-v", "quantity": 1}],
               "customerDraft": {"deliveryNote": "unchanged fictional draft"},
               "sessionLanguage": "si" if locale == "si-Latn" else locale,
               "facts": {"body": BODY, "cold": COLD}}
    case = {"id": "local-cold-hold", "locale": locale, "intent": "pair", "fixture": "fictional",
            "signature": "capacity and cold", "question": question,
            "expect": {"outcome": "supported", "facts": ["body", "cold"], "mutation": "none",
                       "currentProductId": selected, "actions": ["conversation"], "allText": expected,
                       "noneText": ["460 mL", "17 hours", "LKR"], "replyLanguage": locale,
                       "replyScript": {"en":"latin", "si":"sinhala", "si-Latn":"latin", "ta":"tamil"}[locale]}}
    with route.Replay() as replay:
        for method in ("storefront_intent", "generate_catalogue_answer", "generate_product_answer",
                       "translate_chat_message", "notify_seller_attention"):
            replay.stack.enter_context(patch.object(replay.service,method,side_effect=AssertionError(method)))
        result = replay.case(case, deepcopy(fixture))
        assert not replay.network_attempts and not replay.domain_attempts
        stored = replay.store.documents[route.SESSION_DOC]
        assert stored["selectedProductId"] == selected and stored["detailProductId"] == selected
        assert stored["lastShownProductIds"] == list(shown)
        assert stored["cart"] == fixture["cart"] and stored["customerDraft"] == fixture["customerDraft"]
        assert not stored.get("orderId") and not stored.get("recentTurns") and not stored.get("availabilityWatch")
    assert result["passed"], (result["failures"], result.get("detail"), result["reply"])
    return result["reply"]


def test_a_named_pair_uses_one_model_without_selecting_it():
    reply = _local("How much water does the Malu Flask hold? How long does it keep water cold with ice and the lid closed?",
                   [BODY, COLD])
    assert "measured at 24°C" in reply


def test_first_and_second_questions_may_be_reversed_when_the_current_item_is_clear():
    _local("How long does this bottle stay cold with ice and the lid closed? How much water does this bottle hold?",
           [BODY, COLD], selected="current")


@pytest.mark.parametrize(("question","locale"),[
    ("මේ බෝතලේට වතුර මිලිලීටර් කීයක් අල්ලනවද? අයිස් දාලා පියන වහලා තිබ්බොත් සීතල පැය කීයක් තියෙනවද?", "si"),
    ("Me bottle ekata wathura ml keeyak allanawada, ice dala lid eka wahala thibboth sithala paya keeyak thiyenawada?", "si-Latn"),
    ("இந்தப் போத்தலில் எத்தனை மில்லிலீற்றர் தண்ணீர் பிடிக்கும்? பனி போட்டு மூடியை மூடினால் எத்தனை மணி நேரம் குளிராக இருக்கும்?", "ta"),
])
def test_pair_is_local_and_retains_exact_public_measurement_conditions(question, locale):
    _local(question, [BODY, COLD], locale=locale, selected="current")


def test_original_following_test_condition_is_not_detached_from_the_duration():
    item = {**PRODUCT, "description": f"{BODY}\nCold retention up to 9 hours.\nTested with ice and lid closed, measured at 24°C."}
    _local(PAIR, [BODY, "Cold retention up to 9 hours.", "Tested with ice and lid closed, measured at 24°C."],
           product=item, selected="current")


@pytest.mark.parametrize(("main", "extra"), [
    (f"{BODY}\nHot retention up to 9 hours with ice and lid closed.", ""),
    (f"{BODY}\nBattery life up to 9 hours.", ""),
    (f"{BODY}\nCold retention up to 9 hours with ice.", ""),
    (f"{BODY}\nCold retention up to 9 hours with ice but not with the lid closed.", ""),
    (f"{BODY}\nCold retention up to 9 hours without ice and with lid closed.", ""),
    (f"{BODY}\nCold retention up to 9 hours with ice and lid closed.\nCold retention up to 10 hours with ice and lid closed.", ""),
    (f"{BODY}\nCold retention up to 9 hours with ice and lid closed.\nCorrection: 7 hours in that test.", ""),
    (f"{BODY}\n{COLD}", "Cold retention up to 10 hours with ice and lid closed."),
    (f"{BODY}\n{COLD}", "Cold retention not verified with ice."),
    (BODY, COLD),
    (f"Lid doubles as a 160 mL cup.\n{COLD}", ""),
    (f"{BODY}\nCold retention tests begin after 9 hours with ice and lid closed.", ""),
    (f"{BODY}\nAnother model:\n{COLD}", ""),
])
def test_missing_or_conflicting_half_cannot_create_a_composite_reply(main, extra):
    question = cold_holding_question(PAIR)
    assert question is not None
    assert cold_holding_reply({**PRODUCT,"description":main,"aiDescription":extra},question,[],"en",lambda _:False) is None


@pytest.mark.parametrize("question", [
    "How much water can this bottle hold, and how long does it stay cold with ice and the lid sealed?",
    "මේ බෝතලේට වතුර මිලිලීටර් කීයක් අල්ලනවද? අයිස් දාලා පියන වහගෙන තිබ්බොත් සීතල පැය කීයක් තියෙනවද?",
])
def test_requested_lid_condition_also_needs_explicit_seller_evidence(question):
    parsed = cold_holding_question(question)
    assert parsed is not None
    assert cold_holding_reply({**PRODUCT, "description": f"{BODY}\nCold retention up to 9 hours with ice."},
                              parsed, [], "en", lambda _: False) is None


@pytest.mark.parametrize("question",[
    "How much water does this bottle hold?",
    "How long does it stay cold with ice and lid closed?",
    "How much water does this bottle hold, and how long does it stay hot?",
    "How much water does this bottle hold, and how long does it stay cold with the lid open?",
    "How much water does this bottle hold, and how long does it stay cold without ice?",
    "How much water does this bottle hold, and how long does it stay cold at 35°C?",
    "How much water does this bottle hold, and how long does the battery take to charge?",
    "How much water does this bottle hold, and how long does the warranty last?",
    "How much water does this bottle hold, and how long does it stay cold, and what is the price?",
    "How much water does this bottle hold, and how long does it stay cold? Please buy it.",
    "How much water does this bottle hold? How many hours does it stay cold? Are covers included?",
    "How much water does this bottle hold, how long does it stay cold and how many ice packs are included?",
    "Fresh Flask eke Volume eka ml kiyada?",
])
def test_standalone_and_extra_axes_are_left_to_the_original_routes(question):
    parsed = cold_holding_question(question)
    if parsed:
        assert cold_holding_reply(PRODUCT,parsed,[],"en",lambda _:False) is None


@pytest.mark.parametrize(("ask", "thermal_names"),[
    ("How much water does this bottle hold? How long does Nila Flask keep water cold with ice and the lid closed?", [OLDER]),
    ("How much water does this bottle hold? How long does Miro Plus keep water cold with ice and the lid closed?", []),
    ("How much water does this bottle hold? How long does it keep the Miro Plus cold with ice and the lid closed?", []),
    ("How much water does this bottle hold? How long does Malu Flask Pro keep water cold with ice and the lid closed?", [PRODUCT]),
])
def test_thermal_fact_cannot_be_borrowed_across_models(ask, thermal_names):
    parsed = cold_holding_question(ask)
    assert parsed is not None
    assert cold_holding_reply(PRODUCT,parsed,thermal_names,"en",lambda _:False) is None


def test_stale_current_capacity_cannot_bind_the_compound_to_a_new_card():
    fixture = {"business": {"name": "Fictional seller"}, "products": [PRODUCT, OLDER],
               "selectedProductId": "older", "shownProductIds": ["current"], "facts": {}}
    case = {"id": "stale-cold", "locale": "en", "intent": "pair", "fixture": "fictional", "signature": "stale",
            "question": PAIR, "expect": {"outcome": "supported", "facts": [], "mutation": "none",
                                       "noneText": ["610 mL", "9 hours"]}}
    with route.Replay() as replay:
        with patch.object(replay.service,"cold_holding_reply",side_effect=AssertionError("stale target")):
            result = replay.case(case,fixture)
        assert result["passed"], result
