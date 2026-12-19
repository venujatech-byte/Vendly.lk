"""Two distinct accessories, two separately grounded seller facts."""
import pytest

from app.services.shopping_specific_facts import requested_specific_fact
from scripts.replay_lk_storefront import Replay


PAIRS = [
    (
        "panel-cable-in-adapter-out", "en",
        "For the Palmyra Panel, is the HDMI cable included and the power adapter sold separately?",
        "HDMI cable included and power adapter sold separately.",
        "Power adapter included.",
        ["HDMI cable included", "power adapter sold separately."], ["Power adapter included"],
    ),
    (
        "tamil-compound-accessories", "ta",
        "USB-C கேபிளும் அடாப்டரும் பெட்டியில் உள்ளதா?",
        "📦 பெட்டியில் உள்ளவை：\n• USB‑C கேபிள்\n\nஅடாப்டர் தனியாக விற்கப்படுகிறது.",
        "அடாப்டர் சேர்க்கப்பட்டுள்ளது.",
        ["• USB‑C கேபிள்", "அடாப்டர் தனியாக விற்கப்படுகிறது."], ["அடாப்டர் சேர்க்கப்பட்டுள்ளது"],
    ),
    (
        "sinhala-compound-accessories", "si",
        "HDMI කේබලයත් ඇඩැප්ටරයත් පෙට්ටියේ අඩංගුද?",
        "📦 පෙට්ටියේ ඇති දේ\n• HDMI කේබලය\n\nවිදුලි ඇඩැප්ටරය වෙනම ගන්න.",
        "ඇඩැප්ටරය අඩංගුයි.",
        ["• HDMI කේබලය", "විදුලි ඇඩැප්ටරය වෙනම ගන්න."], ["ඇඩැප්ටරය අඩංගුයි"],
    ),
    (
        "contradictory-cable-does-not-hide-known-adapter", "en",
        "Are the HDMI cable and power adapter included in the box?",
        "HDMI cable included. HDMI cable not included. Power adapter sold separately.",
        "HDMI cable included and power adapter included.",
        ["can’t confirm whether the HDMI cable", "Power adapter sold separately."],
        ["HDMI cable included", "power adapter included"],
    ),
    (
        "requirement-does-not-prove-adapter-included", "en",
        "Are the HDMI cable and power adapter included in the box?",
        "Package contents:\n• HDMI cable\n• Power adapter required for operation.",
        "",
        ["• HDMI cable", "can’t confirm whether the adapter"], ["adapter included", "required for operation"],
    ),
    (
        "wrong-connector-is-not-the-requested-cable", "en",
        "Are the HDMI cable and power adapter included in the box?",
        "The box includes a USB-C cable. Power adapter sold separately.",
        "",
        ["can’t confirm whether the HDMI cable", "Power adapter sold separately."], ["USB-C cable"],
    ),
    (
        "shared-inclusion-seller-clause", "en",
        "Are the HDMI cable and power adapter both included in the box?",
        "HDMI cable and power adapter included in the box.",
        "",
        ["HDMI cable and power adapter included in the box."], ["can’t confirm"],
    ),
    (
        "two-separate-explicit-inclusion-questions", "en",
        "Is the HDMI cable included? Is the power adapter sold separately?",
        "HDMI cable included; power adapter sold separately.",
        "",
        ["HDMI cable included", "power adapter sold separately."], ["can’t confirm"],
    ),
    (
        "ambiguous-exclusion-cannot-imply-inclusion", "en",
        "Are the HDMI cable and power adapter included in the box?",
        "Box contents: HDMI cable and power adapter sold separately.",
        "",
        ["can’t confirm whether the HDMI cable", "power adapter sold separately."], ["Box contents: HDMI cable"],
    ),
]


@pytest.mark.parametrize(("slug", "locale", "question", "description", "note", "required", "forbidden"),
                         PAIRS, ids=[row[0] for row in PAIRS])
def test_two_named_box_accessories_are_answered_independently_read_only(
        slug, locale, question, description, note, required, forbidden):
    item = {"id": "panel", "name": "Palmyra Panel", "categoryName": "Fictional Panels",
            "description": description, "aiDescription": note, "availableStock": 1,
            "sellingPriceMinor": 325000, "variants": []}
    fixture = {"business": {"name": "Fictional accessories shop"}, "products": [item],
               "selectedProductId": "panel", "facts": {"listing": description}}
    case = {"id": slug, "locale": locale, "intent": "two-box-accessories", "question": question,
            "fixture": slug, "signature": slug, "expect": {
                "outcome": "supported", "facts": ["listing"], "mutation": "none",
                "actions": ["product-answer"], "productIds": ["panel"], "currentProductId": "panel",
                "allText": required, "noneText": forbidden,
            }}
    request = requested_specific_fact(question)
    assert request and request[0] == "box-pair"
    with Replay() as replay:
        result = replay.case(case, fixture)
    assert result["passed"], result
    assert all(value in result["reply"] for value in required)
    # A shared seller statement is enough once, never repeated as two claims.
    if slug == "shared-inclusion-seller-clause":
        assert result["reply"].count(required[0]) == 1


@pytest.mark.parametrize("question", [
    "Are the cable, adapter and manual included in the box?",
    "Is the cable included and will the adapter work with my laptop?",
    "Is the cable included, can I repair the adapter?",
    "Does the HDMI cable come with a power adapter?",
    "Is the USB-C to HDMI cable and adapter included in the box?",
    "Add the panel to my cart. Is the cable and adapter included?",
])
def test_no_two_accessory_answer_for_an_unrelated_or_larger_request(question):
    assert not requested_specific_fact(question)



def test_two_connectors_with_the_same_accessory_noun_do_not_drop_a_third_request():
    assert requested_specific_fact("Does the box include the USB-C cable, the Lightning cable and the adapter?") is None
