"""Fresh fictional listing facts through the real, offline public chat POST."""
import pytest

from app.services.shopping_specific_facts import requested_specific_fact
from scripts.replay_lk_storefront import Replay


POSITIONED_PORTS = "The rear USB-C port is 5 V / 3 A power input only. The front USB-C port is data only, up to 5 Gbps."


CASES = [
    (
        "rear-input-is-not-front-data", "en", "Palmyra Twin Dock",
        "What does the rear USB-C power input take?", POSITIONED_PORTS,
        "Unpositioned USB-C power input is 20 V.", ["rear USB-C port is 5 V / 3 A power input only."],
        ["front USB-C port", "5 Gbps", "20 V"],
    ),
    (
        "front-data-keeps-attached-speed", "en", "Palmyra Twin Dock",
        "How fast is the front USB-C data port?", POSITIONED_PORTS,
        "USB-C data is 10 Gbps.", ["front USB-C port is data only, up to 5 Gbps."],
        ["rear USB-C port", "3 A", "10 Gbps"],
    ),
    (
        "unscoped-port-does-not-answer-front", "en", "Palmyra Twin Dock",
        "How fast is the front USB-C data port?", "USB-C data only, up to 5 Gbps.", "",
        ["doesn’t specify that port detail"], ["5 Gbps"],
    ),
    (
        "two-requested-positions-are-ambiguous", "en", "Palmyra Twin Dock",
        "What is the front or rear USB-C input rating?", POSITIONED_PORTS, "",
        ["doesn’t specify that port detail"], ["5 V", "3 A", "5 Gbps"],
    ),
    (
        "detached-speed-is-not-a-port-rating", "en", "Palmyra Twin Dock",
        "What does the front USB-C data port support?",
        "The front USB-C port is data only; up to 9 Gbps. The rear USB-C port is power input only.", "",
        ["front USB-C port is data only"], ["9 Gbps", "power input"],
    ),
    (
        "unassigned-shared-connector-clause-is-unknown", "en", "Palmyra Twin Dock",
        "What is the rear USB-C power input?",
        "Front and rear USB-C ports: data and power input, 5 V.", "",
        ["doesn’t specify that port detail"], ["5 V"],
    ),
    (
        "secondary-positions-cannot-invalidate-primary-denial", "en", "Palmyra Twin Dock",
        "Does the USB-C port support video output?",
        "The USB-C port does not support video output.",
        "The front USB-C port supports video output. The rear USB-C port supports video output.",
        ["USB-C port does not support video output."], ["front USB-C", "rear USB-C"],
    ),
    (
        "known-primary-positions-block-unlabeled-secondary-capability", "en", "Palmyra Twin Dock",
        "Does the USB-C port support video output?",
        "The rear USB-C port accepts power input. The front USB-C port carries data.",
        "USB-C supports 4K video output.",
        ["doesn’t specify that port detail"], ["4K"],
    ),
    (
        "primary-video-denial-contradicts-alt-mode", "en", "Harbour Media Dock",
        "Does the USB-C port support DisplayPort Alt Mode?",
        "Video output is not supported on USB-C.", "USB-C supports DisplayPort Alt Mode.",
        ["Video output is not supported on USB-C."], ["supports DisplayPort Alt Mode"],
    ),
    (
        "tamil-box-heading", "ta", "Lotus Field Recorder", "பெட்டியில் என்ன வருகிறது?",
        "📦 பெட்டியில் உள்ளவை：\n• USB‑C கேபிள்\n• தொடக்கக் கையேடு\n\n🎛 இணைப்புகள்:\nUSB-A OUT.", "",
        ["📦 பெட்டியில் உள்ளவை：", "• USB‑C கேபிள்", "• தொடக்கக் கையேடு"], ["USB-A OUT"],
    ),
    (
        "sinhala-box-accessory", "si", "Kumbuk Travel Lamp", "Kumbuk Travel Lamp එක්ක USB-C කේබල් එකත් එනවද?",
        "📦 පෙට්ටියේ ඇති දේ\n• USB‑C කේබල් එක\n• කෙටි උපදෙස්\n\nබල ආදානය: USB‑C.", "",
        ["පෙට්ටියේ ඇති දේ", "• USB‑C කේබල් එක"], ["බල ආදානය", "කෙටි උපදෙස්", "USB-C wall charger"],
    ),
    (
        "tamil-charger-exclusion", "ta", "Aruvi Audio Receiver", "சார்ஜர் பெட்டியில் கூட வருமா?",
        "பெட்டியில் உள்ளவை:\n• ரிசீவர்\n• கையேடு\n\nசார்ஜர் பெட்டியில் சேர்க்கப்படவில்லை.",
        "Includes a wall charger and receiver.",
        ["சார்ஜர் பெட்டியில் சேர்க்கப்படவில்லை."], ["Includes a wall charger"],
    ),
    (
        "power-direction", "en", "Malli Link Dock", "Which port outputs charging power for my phone?",
        "USB‑C IN: mains power input only. USB‑A OUT: 5 V / 2 A phone charging.", "",
        ["USB‑A OUT: 5 V / 2 A phone charging."], ["mains power input", "supports fast charging"],
    ),
    (
        "connector-shape-not-video", "en", "Thal Port Cable", "Will this USB Type-C connector drive my 4K monitor?",
        "USB-C at both ends. Data up to 480 Mbps.", "",
        ["USB-C at both ends.", "can’t confirm"], ["4K video supported", "does not support video"],
    ),
    (
        "tamil-explicit-video-exclusion", "ta", "Dewline Panel Hub",
        "USB-C இணைப்பான் இந்தத் திரைக்கு பொருந்துமா? வீடியோ வெளியீடு வருமா?",
        "USB-C data port. Video output is not supported on USB-C.",
        "USB-C supports DisplayPort Alt Mode and video.",
        ["Video output is not supported on USB-C."], ["supports DisplayPort Alt Mode"],
    ),
    (
        "do-not-fill-exclusive-input-from-notes", "en", "Arana Hub",
        "Does the USB-C port output charging power?",
        "USB-C power input only.", "USB-C power output charges phones.",
        ["USB-C power input only."], ["output charges phones"],
    ),
    (
        "two-primary-statements-conflict", "en", "Vela Dock",
        "Does its USB-C port support video?",
        "USB-C supports video output. USB-C video output is not supported.",
        "USB-C supports 4K video output.",
        ["doesn’t specify that port detail"], ["supports 4K", "USB-C supports video output"],
    ),
    (
        "the-primary-box-is-exhaustive", "en", "Palmyra Audio Box", "Does it come with a charger?",
        "Box contents: Receiver and one setup guide only.", "A wall charger is included.",
        ["one setup guide only", "can’t confirm whether the charger"], ["wall charger is included"],
    ),
    (
        "secondary-explicit-direction-when-primary-is-silent", "en", "Nelum Station",
        "Which port outputs charging power?",
        "USB-C data port.", "USB-A output charging is 5 V.",
        ["USB-A output charging is 5 V."], ["USB-C data port"],
    ),
    (
        "preserve-grouped-electrical-units", "en", "Ganga Dock",
        "Which port outputs charging power?",
        "USB-A output charging: 1,000 mA.", "",
        ["USB-A output charging: 1,000 mA."], ["1 mA"],
    ),
    (
        "box-requirement-is-not-inclusion", "en", "Aruvi Lamp",
        "Does it come with a charger?",
        "**Box contents:**\n- Lamp\n- Charger required for operation", "",
        ["**Box contents:**", "can’t confirm whether the charger"], ["Charger is included"],
    ),
]


@pytest.mark.parametrize(("slug", "locale", "name", "question", "description", "seller_note", "required", "forbidden"),
                         CASES, ids=[row[0] for row in CASES])
def test_explicit_box_or_port_evidence_follows_the_current_listing(
        slug, locale, name, question, description, seller_note, required, forbidden):
    product = {"id": "subject", "name": name, "categoryName": "Fictional Accessories",
               "description": description, "aiDescription": seller_note, "sellingPriceMinor": 325000,
               "availableStock": 1, "variants": []}
    fixture = {"business": {"name": "Fictional Listing Evidence Shop"}, "products": [product],
               "selectedProductId": "subject", "facts": {"source": description}}
    case = {"id": slug, "locale": locale, "intent": "explicit-listing-fact", "question": question,
            "fixture": slug, "signature": slug, "expect": {
                "outcome": "supported", "facts": ["source"], "mutation": "none",
                "actions": ["product-answer"], "currentProductId": "subject", "productIds": ["subject"],
                "allText": required, "noneText": forbidden,
            }}
    with Replay() as replay:
        result = replay.case(case, fixture)
    assert result["passed"], result
    # Harness comparisons normalize punctuation; also require the original
    # seller spelling, separator shapes, units, and exclusion on these spans.
    assert all(value in result["reply"] for value in required)


@pytest.mark.parametrize("question", [
    "Does it come with wireless charging?", "Please add the USB-C cable to my cart.",
    "Which port do I use? Please add the USB-C cable to my cart.",
])
def test_unrelated_features_and_purchase_commands_do_not_become_box_or_port_lookups(question):
    assert requested_specific_fact(question) is None
