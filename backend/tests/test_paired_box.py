"""One literal package accessory across two same-seller cards, no guesses or actions."""
from copy import deepcopy
from unittest.mock import patch

import pytest

from app.services.shopping_pair_box import paired_box_reply, paired_box_request, paired_box_targets
from scripts import replay_lk_storefront as route
from test_exterior_span_comparison import listing

BORON = "Boron දෙකෙන් එකකටවත් cover එක ඇතුළත් වෙලා එනවද?"
EN = "Does either Riva Press or Riva Serve come with a lid in the box?"
RIVA = [
    listing("first", "Riva Press", "The box includes a glass lid."),
    listing("second", "Riva Serve", "The lid is sold separately."),
]
BORON_ITEMS = [
    listing("first", "Boron Square", "No cover is included with Boron Square."),
    listing("second", "Boron Round", "Boron Round includes a removable base, not a cover."),
]
NEWEST = ["first", "second"]


def _property_response(question, locale, products, phrases, forbidden=()):
    older = listing("old", "Prior Container", "The package includes a lid and cover.")
    fixture = {
        "business": {"name": "Fictional Kitchen Store", "currency": "LKR"},
        "products": [*products, older], "selectedProductId": "old", "detailProductId": "old",
        "shownProductIds": NEWEST, "previousShownProductIds": ["old"], "sessionLanguage": "si" if locale == "si-Latn" else locale,
        "cart": [{"variantId": "old-v", "quantity": 1}], "customerDraft": {"deliveryNote": "Keep this draft"},
    }
    case = {
        "id": "paired-package-claim", "locale": locale, "intent": "comparison_scope", "fixture": "synthetic",
        "question": question, "expect": {
            "outcome": "supported", "facts": ["one literal package accessory per exact listing"], "mutation": "none",
            "actions": ["conversation"], "productIds": [], "currentProductId": "old",
            "replyLanguage": locale, "replyScript": {"en": "latin", "si": "sinhala", "si-Latn": "latin", "ta": "tamil"}[locale],
            "allText": phrases, "noneText": ["Prior Container", "LKR", "warranty", "fit", *forbidden],
        },
    }
    with route.Replay() as replay:
        @replay.app.after_request
        def capture(response):
            replay.result_body = response.get_json(silent=True) or {}
            return response

        for method in ("storefront_intent", "generate_comparison_answer", "generate_catalogue_answer",
                       "translate_chat_message", "notify_seller_attention"):
            replay.stack.enter_context(patch.object(replay.service, method, side_effect=AssertionError(method)))
        with patch("app.services.ai_service.request_ai_text", side_effect=AssertionError("provider")):
            result = replay.case(case, deepcopy(fixture))
        state = replay.store.documents[route.SESSION_DOC]
        assert state["selectedProductId"] == state["detailProductId"] == "old"
        assert state["lastShownProductIds"] == NEWEST and state["previousShownProductIds"] == ["old"]
        assert state["cart"] == fixture["cart"] and state["customerDraft"] == fixture["customerDraft"]
        assert not state.get("recentTurns") and not state.get("orderId")
        assert not replay.network_attempts and not replay.domain_attempts
    assert result["passed"], (result["failures"], result["reply"])
    assert replay.result_body.get("readOnlyMenu") is True
    return result["reply"]


@pytest.mark.parametrize(("locale", "question", "items", "proofs"), [
    ("en", EN, RIVA, ("Riva Press: The box includes a glass lid", "Riva Serve: The lid is sold separately")),
    ("si", "Savi Flat සහ Savi Round දෙකෙන් එකකටවත් cover එක ඇතුළත් වෙලා එනවද?",
     [listing("first", "Savi Flat", "No cover is included with Savi Flat."),
      listing("second", "Savi Round", "Savi Round comes with a removable silicone cover.")],
     ("Savi Flat: No cover is included", "Savi Round comes with a removable silicone cover")),
    ("si-Latn", "Nila Picnic saha Nila Pantry deken cover eka box eke enne mona model ekatada?",
     [listing("first", "Nila Picnic", "The box includes a cover."),
      listing("second", "Nila Pantry", "A cover is shown in the photo. No cover is included with Nila Pantry.")],
     ("Nila Picnic: The box includes a cover", "Nila Pantry: No cover is included")),
    ("ta", "Aruvi Stack மற்றும் Aruvi Bento இரண்டிலும் மூடி பெட்டியில் சேருமா?",
     [listing("first", "Aruvi Stack", "Glass lid included in the box."),
      listing("second", "Aruvi Bento", "The package does not include a lid.")],
     ("Aruvi Stack: Glass lid included", "Aruvi Bento: The package does not include a lid")),
])
def test_labeled_seller_inclusion_or_exclusion_in_each_locale(locale, question, items, proofs):
    _property_response(question, locale, items, proofs, ("shown in the photo",))


def test_only_two_current_boron_cards_each_explicitly_exclude_cover():
    _property_response(BORON, "si", BORON_ITEMS,
                       ("No cover is included with Boron Square", "Boron Round includes a removable base, not a cover"))
    request = paired_box_request(BORON)
    assert paired_box_targets(request, BORON_ITEMS, NEWEST) is None
    for p in (
        listing("third", "Boron Round Plus", "The box includes a cover."),
        {**listing("third", "Other Container", ""), "brand": "Boron"},
        {**listing("third", "Other Container", ""), "shortCode": "BORON-PLUS"},
        {**listing("third", "Other Container", ""), "variants": [{"sku": "BORON-PLUS"}]},
    ):
        assert paired_box_targets(request, [*BORON_ITEMS, p], NEWEST, full_public_catalogue=True) is None


@pytest.mark.parametrize("source", [
    "Compatible with a 20 cm lid. The product photo shows a lid.",
    "The lid is required to use this product.",
    "A cover is included.",
    "The package contains a tray but no lid is mentioned.",
    "The lid is included. The lid is not included.",
])
def test_known_side_does_not_turn_the_other_listing_into_a_yes_or_no(source):
    reply = _property_response(EN, "en", [RIVA[0], {**RIVA[1], "description": source}], [
        "Riva Press: The box includes a glass lid", "Riva Serve: I can’t confirm whether the lid comes in the box",
    ], ("20 cm",))
    assert reply.count("I can’t confirm") == 1


def test_two_unknowns_do_not_become_a_neither_claim_or_borrow_supplementary_copy():
    items = [
        {**RIVA[0], "description": "A lid is pictured.", "aiDescription": "The box includes a lid."},
        {**RIVA[1], "description": "The removable base is not a lid."},
    ]
    reply = _property_response("Do both Riva Press and Riva Serve include a lid?", "en", items, [
        "Riva Press: I can’t confirm", "Riva Serve: I can’t confirm",
    ], ("neither", "not a lid", "The box includes a lid"))
    assert reply.count("I can’t confirm") == 2


@pytest.mark.parametrize("conditions", [
    "Lid included. Only applies to the Deluxe kit.",
    "Lid included. Deluxe edition only.",
    "Lid not included. Black colour only.",
    "Lid not included unless you select the Holiday bundle.",
    "The box includes a lid if you buy the Deluxe kit.",
    "The lid is supplied with the Deluxe kit.",
])
def test_dependent_kit_scope_delegates_without_dropping_conditions(conditions):
    items = [RIVA[0], {**RIVA[1], "description": conditions}]
    request = paired_box_request(EN)
    assert paired_box_reply(items, request, "en", lambda *_: False) is None


@pytest.mark.parametrize("message", [
    "Does Riva Press come with a lid?",
    "Does either Riva Press or Riva Serve come with a lid and a tray?",
    "Does either Riva Press or Riva Serve come with a lid and what does it cost?",
    "Will the Riva Press or Riva Serve lid fit my pan?",
    "Can I heat Riva Press or Riva Serve with the lid on?",
    "Which port on Riva Press and Riva Serve supports my monitor?",
    "Does either Riva Press or Riva Serve include a lid? Add it to cart.",
])
def test_no_box_comparison_for_other_axes_or_multiple_accessories(message):
    assert paired_box_request(message) is None


def test_never_binds_two_mentions_to_duplicate_or_stale_listing():
    request = paired_box_request(EN)
    duplicate = listing("second-copy", "Riva Serve", "A lid is included.")
    assert paired_box_targets(request, [*RIVA, duplicate], NEWEST) is None
    sku_collision = {**listing("third", "Side Bowl", ""), "variants": [{"sku": "RIVA-PRESS"}]}
    assert paired_box_targets(request, [*RIVA, sku_collision], NEWEST) is None
    assert paired_box_targets(request, RIVA, ["first", "removed"]) is None
    assert paired_box_targets(request, RIVA, ["first", "first"]) is None
    assert paired_box_targets(request, RIVA, ["first", "second", "third"]) is None
