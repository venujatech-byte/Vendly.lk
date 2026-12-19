"""Read one actual seller's boxed accessory without altering the current selection."""
from copy import deepcopy
from unittest.mock import patch

import pytest

from app.services.shopping_box_inclusion import box_listing_reference, single_box_request
from scripts import replay_lk_storefront as route


def item(identifier="current", name="Malu Cooler", description="Two ice packs are included.", extra=""):
    return {"id": identifier,"name": name,"description": description,"aiDescription": extra,
            "categoryName":"Fictional home goods","availableStock":1,
            "sellingPriceMinor":295050,"variants":[{"id": f"{identifier}-variant","availableStock":1,
                                                    "sellingPriceMinor":295050, "size":""}]}


def check(question, expected, forbidden=(), *, locale="en", items=None, selected="current", shown=()):
    items = items or [item(), item("neighbor","Neela Cooler","Two batteries are included.")]
    fixture = {"business":{"name":"Fictional kitchen shop"},"products":items,"selectedProductId": selected,
               "shownProductIds": list(shown),"previousShownProductIds":["neighbor"],
               "customerDraft":{"deliveryNote":"unchanged synthetic draft"},
               "cart":[{"variantId":"current-variant","quantity":1}],
               "facts":{"box":"Current published seller facts."}}
    case = {"id":"one-item-inclusion","locale":locale,"intent":"one-item","question":question,
            "fixture":"one-item","signature":"one-item",
            "expect":{"outcome":"supported","facts":["box"],"mutation":"none","actions":["conversation"],
                      "allText":list(expected),"noneText":list(forbidden),"currentProductId":selected}}
    with route.Replay() as run:
        for method in ("storefront_intent","generate_catalogue_answer","translate_chat_message","conversation_language",
                       "notify_seller_attention","sync_ai_failure_notification","delivery_quote"):
            run.stack.enter_context(patch.object(run.service,method,side_effect=AssertionError(method)))
        result = run.case(case, deepcopy(fixture))
        stored = run.store.documents[route.SESSION_DOC]
        assert stored["cart"] == fixture["cart"] and stored["customerDraft"] == fixture["customerDraft"]
        assert stored["selectedProductId"] == selected and stored["lastShownProductIds"] == list(shown)
        assert not stored.get("recentTurns") and not stored.get("orderId")
    assert result["passed"], result
    assert all(text in result["reply"] for text in expected)
    return result["reply"]


@pytest.mark.parametrize(("question","locale","evidence"), [
    ("මේ මල්ලත් එක්ක අයිස් පැක් දෙකක් ලැබෙනවද?", "si", "Reusable ice packs දෙකක් included."),
    ("Malu Cooler eke ice packs deka box ekka enawada?", "si-Latn", "Two reusable ice packs are included."),
    ("Malu Cooler பெட்டியில் இரண்டு ஐஸ் பேக் வருமா?", "ta", "ஐஸ் பேக் இரண்டு பெட்டியில் சேர்க்கப்பட்டுள்ளது."),
    ("Does Malu Cooler include two ice packs?", "en", "Two ice packs are included."),
])
def test_exact_seller_count_not_a_neighbor_listing_or_purchase(question, locale, evidence):
    check(question, [evidence], ["batteries", "LKR", "added to cart"], locale=locale,
          items=[item(description=evidence), item("neighbor","Neela Cooler","Three ice packs are included.")])


@pytest.mark.parametrize(("question","locale","evidence"), [
    ("දුවනකොට කනේ තියන්න hook එකක් එනවද?", "si", "Detachable ear hooks දෙකක් box එකට ඇතුළත්."),
    ("Kavi Quilt cover eka gaththama duvet insert ekath enawada?", "si-Latn",
     "Duvet insert එක ඇතුළත් නැහැ; cover සහ pillowcases විතරයි."),
    ("Kavi Quilt பெட்டியில் டுவே நிரப்பு சேருமா?", "ta",
     "Duvet insert is not included; only the cover and pillowcases."),
    ("Are two curtain tiebacks included with Kavi Quilt?", "en", "Tiebacks are not supplied."),
])
def test_distinct_accessory_and_explicit_negative(question, locale, evidence):
    check(question, [evidence], ["LKR"], locale=locale, items=[item(name="Kavi Quilt",description=evidence)])


def test_secondary_seller_detail_only_when_primary_does_not_address_the_item():
    p = item(name="Malu Infuser",description="Stainless mesh for tea.",extra="Drip tray එකක් package එකට ඇතුළත්.")
    check("Malu Infuser එකට තෙමුණු කොටස තියන්න tray එකක් ලැබෙනවද?",
          ["Drip tray එකක් package එකට ඇතුළත්."], ["LKR", "steam tray"], locale="si", items=[p])


def test_primary_exclusion_overrides_secondary_inclusion():
    p = item(description="Ice packs are not included.",extra="Two ice packs are included.")
    check("Does Malu Cooler include ice packs?", ["Ice packs are not included."],
          ["Two ice packs are included."], items=[p])


@pytest.mark.parametrize("description,explains", [
    ("Ice packs are required for five hours of cooling.", []),
    ("No ice packs are needed.", []),
    ("Ice packs are included. Ice packs are sold separately.", []),
    ("Ice packs included? Details pending.", []),
    ("Royal Cooler includes two ice packs. Ice packs are included.", []),
    ("Ear hooks are not included; ice packs are required.", []),
])
def test_requirement_conflict_question_and_cross_model_never_become_inclusion(description, explains):
    p = item(description=description)
    check("Does Malu Cooler include ice packs?", ["confirm whether", *explains],
          ["five hours", "two ice packs are included", "Ear hooks"], items=[p, item("other","Royal Cooler")])


def test_published_accessory_comes_from_heading_not_later_compatibility_section():
    p = item(description="Box contents:\n- Two ice packs\nCompatibility:\n- Fits extra ice packs")
    check("Does Malu Cooler include two ice packs?", ["Box contents:", "Two ice packs"],
          ["Compatibility", "extra ice packs"], items=[p])


def test_listed_accessory_without_count_does_not_confirm_requested_quantity():
    answer = check("Does Malu Cooler include two ice packs?", ["Ice packs are included.", "doesn’t give a quantity"],
                   ["two ice packs"], items=[item(description="Ice packs are included.")])
    assert "Two" not in answer


@pytest.mark.parametrize("question", [
    "Does Malu Cooler include ice packs and a charger?",
    "Please add Malu Cooler to my cart. Does it include ice packs?",
    "Does a 25 mm gasket come with Malu Cooler?",
    "Are drip trays available in stock?",
    "Which model comes with ice packs?",
    "Can I buy ear hooks, and what is the price?",
    "Can Malu Cooler keep food cold if I add ice packs?",
    "Does the 500 g capacity include the empty tray weight?",
    "Tray එකේ බරත් එක්කද මුළු capacity එක?",
])
def test_mixed_and_non_inclusion_turns_are_not_reclassified(question):
    assert single_box_request(question) is None


def test_current_card_binding_does_not_reuse_an_old_selection_or_unknown_model():
    assert box_listing_reference("Does it include ice packs?", [], "current", None, ["newer"]) is None
    assert box_listing_reference("Does it include ice packs?", [], "current", "other", []) is None
    assert box_listing_reference("Does Miro Cooler include ice packs?", [], "current", None, []) is None
    assert box_listing_reference("Miro cooler ice packs included?", [], "current", None, []) is None
    assert box_listing_reference("Not Malu Cooler. Does it include ice packs?", [item()], "current", None, []) is None
    assert box_listing_reference("Does Malu Cooler include ice packs?", [item()], "other", None, ["other"]) == "current"


def test_other_accessory_exclusion_cannot_change_the_requested_accessory_or_quantity():
    p = item(description="Ice packs are included and charger not included.")
    check("Does Malu Cooler include two ice packs?", ["Ice packs are included", "doesn’t give a quantity"],
          ["charger", "not included", "two ice packs"], items=[p])


def test_an_accessory_in_sinhala_does_not_claim_a_quantity_question():
    part = single_box_request("Tea infuser එකත් එක්ක gasket එකක් ලැබෙනවද?")
    assert part and part.part == "gasket" and not part.asks_count


@pytest.mark.parametrize("question", [
    "දවසම ice packs ඇතුළේ තියාගත්තොත් zip එකේ condensation ගොඩක් එනවද?",
    "අයිස් පැක් එක ඇතුළට දැම්මොත් කෑම පෙට්ටිය තෙමෙනවද?",
    "Dawasama ice packs athule thiyagaththoth zip eke wessa wage enawada?",
    "Will the zip get wet if I include two ice packs?",
    "If I keep ice packs inside the box all day, does condensation collect at the zip?",
    "நாள் முழுவதும் ஐஸ் பேக் உள்ளே வைத்தால் ஜிப்பில் ஈரம் வருமா?",
])
def test_hypothetical_placement_and_outcomes_are_not_packaging_inclusion(question):
    assert single_box_request(question) is None


@pytest.mark.parametrize("question", [
    "Are two reusable ice packs included?",
    "Do two ice packs come in the box?",
    "Is the selected box supplied with ice packs?",
    "අයිස් පැක් දෙකක් පැකේජයට තියෙනවද?",
    "Ice packs deka box ekka enawada?",
    "பெட்டியில் இரண்டு ஐஸ் பேக் வருமா?",
])
def test_positive_single_item_completion_can_refer_to_the_unmistakably_current_card(question):
    p=item(description="Two ice packs are included.")
    check(question, ["Two ice packs are included."], ["LKR", "not listed"], items=[p])


@pytest.mark.parametrize("question", [
    "Is the Miro Cooler box supplied with ice packs?",
    "Are ice packs included with the Miro Cooler?",
    "Miro Cooler ice packs included?",
])
def test_clear_unlisted_named_subject_never_borrows_the_visible_cooler(question):
    check(question, ["Which exact listing"], ["Two ice packs are included.", "Malu Cooler", "LKR"],
          items=[item()], selected="current", shown=("current",))


@pytest.mark.parametrize("description", [
    "Ice packs are included. Only applies to the Deluxe kit.",
    "Ice packs are included.\nOnly applies to the Deluxe kit.",
    "Box contents:\n- Ice packs\nOnly applies to the Deluxe kit.",
])
def test_directly_dependent_seller_condition_stays_with_its_inclusion_claim(description):
    check("Does Malu Cooler include ice packs?", ["Ice packs", "Only applies to the Deluxe kit."],
          ["Standard kit also includes", "Yes, definitely"], items=[item(description=description)])


def test_kit_number_in_a_dependent_condition_is_not_an_accessory_count():
    p=item(description="Ice packs are included. Only applies to the Deluxe kit 2.")
    check("Does Malu Cooler include two ice packs?",
          ["Ice packs are included.", "Only applies to the Deluxe kit 2.", "doesn’t give a quantity"],
          ["two ice packs included"], items=[p])
