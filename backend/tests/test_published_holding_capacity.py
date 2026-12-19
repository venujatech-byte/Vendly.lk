"""Read a seller-published capacity without repricing or choosing a listing."""
from copy import deepcopy
from unittest.mock import patch

import pytest

from app.services.shopping_holding_capacity import holding_capacity_question
from scripts import replay_lk_storefront as route


def _listing(key, name, text, *, supplement=""):
    return {"id": key, "name": name, "description": text, "aiDescription": supplement,
            "categoryName": "Fictional household goods", "sellingPriceMinor": 379955,
            "availableStock": 2, "variants": [{"id": f"{key}-v", "size": "",
                                               "availableStock": 2, "sellingPriceMinor": 379955}]}


def _post(question, evidence, want, not_text=(), *, locale="en", supplement="", selected="current",
          detail=None, latest=("older", "current")):
    products = [
        _listing("current", "Malu Kettle", evidence, supplement=supplement),
        _listing("older", "Savi Solo", "Capacity: 1.75 L. Maximum water fill: 1.25 L."),
    ]
    fixture = {"business": {"name": "Fictional seller", "currency": "LKR"}, "products": products,
               "selectedProductId": selected, "detailProductId": detail, "shownProductIds": list(latest),
               "cart": [{"variantId": "older-v", "quantity": 1}], "customerDraft": {"deliveryNote": "unchanged"},
               "sessionLanguage": "si" if locale == "si-Latn" else locale,
               "facts": {"description": evidence or "No published capacity."}}
    case = {"id": "holding-test", "locale": locale, "intent": "holding-capacity",
            "question": question, "fixture": "holding", "signature": "holding",
            "expect": {"outcome": "supported", "facts": ["description"], "allText": list(want),
                       "noneText": list(not_text), "actions": ["conversation"], "mutation": "none",
                       "currentProductId": selected, "replyLanguage": locale,
                       "replyScript": {"en":"latin", "si":"sinhala", "si-Latn":"latin", "ta":"tamil"}[locale]}}
    with route.Replay() as replay:
        for method in ("storefront_intent", "generate_catalogue_answer", "generate_product_answer",
                       "translate_chat_message", "delivery_quote", "notify_seller_attention"):
            replay.stack.enter_context(patch.object(replay.service, method, side_effect=AssertionError(method)))
        result = replay.case(case, deepcopy(fixture))
        record = replay.store.documents[route.SESSION_DOC]
        assert record["selectedProductId"] == selected and record["detailProductId"] == detail
        assert record["lastShownProductIds"] == list(latest)
        assert record["cart"] == fixture["cart"] and record["customerDraft"] == fixture["customerDraft"]
        assert not record.get("orderId") and not record.get("recentTurns")
        assert not replay.domain_attempts and not replay.network_attempts
    assert result["passed"], (result["failures"], result["action"], result["reply"], result.get("detail"))
    return result["reply"]


@pytest.mark.parametrize(("question", "description", "locale", "expected", "excluded"), [
    ("මේ බෝතලේට වතුර මිලිලීටර් කීයක් අල්ලනවද?",
     "Bottle capacity: 675 mL.\nThe lid doubles as a 120 mL cup.",
     "si", "Bottle capacity: 675 mL.", "120 mL"),
    ("තේ හදන්න මේ kettle එකට MAX ඉර දක්වා වතුර කොච්චර දාන්න පුළුවන්ද?",
     "Maximum water fill line: 0.85 L.\nMinimum fill line: 0.25 L.",
     "si", "Maximum water fill line: 0.85 L.", "0.25 L"),
    ("බත් උයන්න කලින් මේ cooker එකට අමු හාල් කෝප්ප කීයක් දාන්න පුළුවන්ද?",
     "Uncooked rice capacity: 4 supplied measuring cups.\nYield: 8 cups of cooked rice.",
     "si", "Uncooked rice capacity: 4 supplied measuring cups.", "8 cups"),
    ("මේ පැල බඳුනේ යට තියෙන වතුර ටැංකිය මිලිලීටර් කීයක් පිරෙනවද?",
     "Lower water reservoir capacity: 440 mL.\nUpper soil pot volume: 1.3 L.",
     "si", "Lower water reservoir capacity: 440 mL.", "1.3 L"),
    ("Malu Kettle eke loku compartment ekata litre keeyak allanawada? Side pocket eka nemei.",
     "Main compartment capacity: 17 L.\nEach side bottle pocket fits up to 700 mL.",
     "si-Latn", "Main compartment capacity: 17 L.", "700 mL"),
    ("Me infuser eke basket ekata loose tea the handa keeyak danna puluwanda?",
     "The basket holds 1½ level teaspoons of loose tea.\nRests on a 9 cm rim.",
     "si-Latn", "The basket holds 1½ level teaspoons of loose tea.", "9 cm"),
    ("Malu Kettle eke inner pot ekata litre keeyak allanawada? Rice cup gana newei.",
     "Inner pot volume: 0.72 L.\nUncooked rice capacity: 3 supplied measuring cups.",
     "si-Latn", "Inner pot volume: 0.72 L.", "3 supplied measuring cups"),
    ("Me travel kettle ekata wathura litre keeyak allanawada?",
     "Kettle water capacity: 0.74 L.\nA marked MAX fill level is not stated.",
     "si-Latn", "Kettle water capacity: 0.74 L.", "MAX fill"),
    ("இந்தப் போத்தலில் எத்தனை மில்லிலீற்றர் தண்ணீர் பிடிக்கும்?",
     "Bottle capacity: 525 mL.\nCarrying pouch included.",
     "ta", "Bottle capacity: 525 mL.", "Carrying pouch"),
    ("இந்த ரைஸ் குக்கரில் சமைக்காத அரிசி எத்தனை அளவுக் கோப்பை போடலாம்?",
     "Uncooked rice capacity: up to 3½ of the supplied measuring cups.\nInner pot volume: 0.9 L.",
     "ta", "Uncooked rice capacity: up to 3½ of the supplied measuring cups.", "0.9 L"),
    ("How much water goes in the lower reservoir on the Malu Kettle, not the planting pot?",
     "Water reservoir capacity (lower compartment): 575 mL.\nPlanting pot volume: 1.8 L.",
     "en", "Water reservoir capacity (lower compartment): 575 mL.", "1.8 L"),
    ("For the Malu Kettle, how much water reaches the MAX line? The listing says 1 litre, but I don't want to overfill it.",
     "Nominal kettle volume: 1 L.\nMaximum water fill line: 0.82 L.",
     "en", "Maximum water fill line: 0.82 L.", "1 L"),
])
def test_only_the_requested_printed_scope_is_cited(question, description, locale, expected, excluded):
    selected = "older" if "Malu Kettle" in question else "current"
    result = _post(question, description, [expected], [excluded, "LKR", "1.75 L"], locale=locale, selected=selected)
    assert expected in result


@pytest.mark.parametrize(("question", "description", "extra", "unproven"), [
    ("How much water will this kettle hold?", "Capacity: 0.9 L.\nCapacity: 1.1 L.", "", "0.9 L"),
    ("How much water will this kettle hold?", "Capacity: 0.9 L.\nCorrection: Capacity: 1.1 L.", "", "0.9 L"),
    ("How much water will this kettle hold?", "Capacity: 0.9 L.\nCapacity: 0.9 L or 1.1 L.", "", "0.9 L"),
    ("How much water will this kettle hold?", "Capacity: 0.9 L.", "Water volume: 1.1 L.", "0.9 L"),
    ("How much water will this kettle hold?", "Comes with a lid.", "Capacity: 1.1 L.", "1.1 L"),
    ("How much water reaches this kettle’s MAX line?", "Nominal kettle volume: 1 L.", "", "1 L"),
    ("How much water will this kettle hold?", "Package includes a 0.6 L bottle.\nRated battery capacity: 7 Wh.", "", "0.6 L"),
    ("How much water will this kettle hold?", "Customer reviews:\nCapacity: 0.85 L.", "", "0.85 L"),
    ("How much water will this kettle hold?", "Instruction booklet:\nCapacity: 0.85 L.", "", "0.85 L"),
    ("How much water will this kettle hold?", "Bottle capacity: 0.85 L.", "", "0.85 L"),
    ("How much water will this kettle hold?", "Savi Solo capacity: 1 L.\nCapacity: 1 L.", "", "1 L"),
    ("How much water goes in this lower reservoir?", "Upper planting pot volume: 1 L.", "", "1 L"),
    ("How much uncooked rice does this cooker hold?", "Cooked rice yield: 8 cups.", "", "8 cups"),
    ("How much does this side pocket hold?", "Each pocket fits up to a 750 mL bottle.", "", "750 mL"),
])
def test_unproven_scope_or_conflict_is_not_confirmation(question, description, extra, unproven):
    _post(question, description, ["can’t confirm that capacity"], [unproven, "1.75 L"], supplement=extra)


@pytest.mark.parametrize(("question", "selected", "detail", "latest"), [
    ("How much water does the Miro Z7 kettle hold?", "current", None, ("current",)),
    ("How much water does Malu Kettle Pro hold?", "current", None, ("current",)),
    ("How much water does this kettle hold, not Malu Kettle?", "current", None, ("current",)),
    ("How much water does Malu Kettle or Savi Solo hold?", "current", None, ("current",)),
    ("How much water does this kettle hold?", "current", None, ("older",)),
    ("How much water does this kettle hold?", "deleted", None, ("deleted", "older")),
    ("How much water does this kettle hold?", "current", "older", ("current", "older")),
    ("How much water does this kettle hold?", None, None, ("current", "older")),
    ("How much water does the kettle shown earlier hold?", "current", None, ("current", "older")),
])
def test_no_borrowing_a_neighbor_stale_or_qualified_variant(question, selected, detail, latest):
    _post(question, "Capacity: 0.9 L.", ["Which exact listing"], ["0.9 L", "1.75 L"],
          selected=selected, detail=detail, latest=latest)


@pytest.mark.parametrize(("question", "locale", "clarifier"), [
    ("මේ බෝතලේ නෙවෙයි, කිරි සෝලෝ එකට වතුර කොච්චර අල්ලනවද?", "si", "මොන listing"),
    ("இந்தப் போத்தலில் அல்ல, தாமரை போத்தலில் எவ்வளவு தண்ணீர் பிடிக்கும்?", "ta", "எந்த மாடலின்"),
])
def test_explicitly_negated_native_current_item_never_lends_its_capacity(question, locale, clarifier):
    _post(question, "Bottle capacity: 0.9 L.", [clarifier], ["0.9 L", "1.75 L"], locale=locale)


def test_clause_retains_bound_condition_and_does_not_rewrite_units():
    _post("How much water reaches this kettle’s MAX line?",
          "Maximum water fill line: up to 0.82 L.\nOnly with the removable basket out.",
          ["up to 0.82 L", "Only with the removable basket out"], ["820 mL"],
          supplement="Maximum water fill line: 820 mL.")


def test_scope_remains_per_pocket_not_sum_of_the_two():
    _post("How many litres does each side pocket on this bag hold?",
          "Each side pocket capacity: 0.6 L.\nTwo pockets.\nMain compartment capacity: 16 L.",
          ["Each side pocket capacity: 0.6 L"], ["1.2 L", "16 L"])


@pytest.mark.parametrize("question", [
    "How much is this kettle?", "How much is delivery for this 1 L kettle?",
    "Show kettles under LKR 2,000", "Do these fit a 24 cm shelf?",
    "What size pot does the booklet say to use?", "What capacity does the instruction booklet say?",
    "How much capacity is left in the battery?", "How many hours on the lowest setting?",
    "How much does each pocket hold and what is the price?", "How much capacity do the two bags have together?",
    "Can I add two 1 L kettles to my cart?", "How many 1 L kettles are in stock?",
    "How many ice packs come in the bag?",
    "ice water සීතලට කොච්චර වෙලා තියෙනවද?",
    "වොෂින් මැෂින් එකේ පළමු වතාවට වතුර කොච්චර උණු කරලා සෝදන්නද?",
    "Dew Water Jug 1 L ekai 2 L ekai gaana wen wenama kiyada?",
    "capacity එක එළියේ ගාණෙන් නෙවෙයි අසුරන්න පුළුවන් ලීටර් කීයද?",
])
def test_unrelated_buyer_intents_keep_their_existing_routes(question):
    assert holding_capacity_question(question) is None


@pytest.mark.parametrize("question", [
    "How much water can the Rana Flask hold, and how long does it keep it cold?",
    "මේ බෝතලේට වතුර කොච්චර අල්ලනවද, සීතල තියාගන්න පැය කීයක් පුළුවන්ද?",
    "Me bottle ekata wathura litre keeyak allanawada, seethala thiyenne kochchara welawak da?",
    "Me bottle ekata wathura litre keeyak allanawada, cool eka paya keeyak thiyenawada?",
    "இந்தப் போத்தலில் எத்தனை மில்லிலீற்றர் தண்ணீர் பிடிக்கும், அது எத்தனை மணி நேரம் குளிராக இருக்கும்?",
])
def test_compound_capacity_does_not_take_over_the_thermal_duration_axis(question):
    assert holding_capacity_question(question) is None


@pytest.mark.parametrize("question", [
    "Fresh Flask eke Volume eka ml kiyada?",
    "What is the usable volume of the Fresh Flask?",
    "මේ බෝතලේ volume එක මිලිලීටර් කීයද?",
    "இந்தப் போத்தலின் கொள்ளளவு எத்தனை மில்லிலீற்றர்?",
])
def test_generic_volume_field_stays_on_the_existing_listing_spec_route(question):
    assert holding_capacity_question(question) is None


def test_cold_water_without_a_time_question_is_still_a_capacity_question():
    assert holding_capacity_question("How much cold water does this flask hold?").scope == "volume"
    assert holding_capacity_question("මේ බෝතලේට සීතල වතුර ලීටර් කීයක් අල්ලනවද?").scope == "volume"


@pytest.mark.parametrize("body_printed", [False, True])
def test_compound_rana_flask_preserves_thermal_and_adds_capacity_only_when_printed(body_printed):
    cold_fact = "Cold retention up to 11 hours; tested with ice."
    body_fact = "Bottle capacity: 930 mL."
    fixture = {
        "business": {"name": "Fictional household shop", "currency": "LKR"},
        "products": [
            _listing("current", "Rana Flask", f"{body_fact}\n{cold_fact}" if body_printed else cold_fact),
            _listing("older", "Udu Flask", "Capacity: 715 mL.\nCold retention up to 5 hours."),
        ],
        "selectedProductId": "current", "shownProductIds": ["current", "older"],
        "cart": [{"variantId": "older-v", "quantity": 1}],
        "customerDraft": {"deliveryNote": "unchanged synthetic draft"},
        "facts": {"cold": cold_fact, **({"body": body_fact} if body_printed else {})},
    }
    case = {
        "id": "capacity-and-thermal", "locale": "en", "intent": "technical specification",
        "fixture": "fictional flask", "signature": "published thermal fact not swallowed by capacity",
        "question": "How much water can the Rana Flask hold, and how long does it keep it cold?",
        "expect": {
            "outcome": "supported", "facts": list(fixture["facts"]), "mutation": "none",
            "actions": ["conversation" if body_printed else "product-answer"], "currentProductId": "current",
            "allText": [cold_fact, body_fact if body_printed else "I don’t see that detail in our listing."],
            "noneText": ["Which exact listing", "5 hours", "LKR",
                         "I don’t see that detail in our listing." if body_printed else "930 mL"],
        },
    }
    with route.Replay() as replay:
        with patch.object(replay.service, "holding_capacity_reply",
                          side_effect=AssertionError("holding capacity must not take over the compound query")):
            result = replay.case(case, deepcopy(fixture))
        record = replay.store.documents[route.SESSION_DOC]
        assert record["cart"] == fixture["cart"] and record["customerDraft"] == fixture["customerDraft"]
        assert not replay.network_attempts and not replay.domain_attempts
    assert result["passed"], (result["failures"], result["reply"])
