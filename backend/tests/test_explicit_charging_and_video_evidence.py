"""Separate simultaneous charging/video facts from port specifications."""
import pytest

from app.services.shopping_specific_facts import requested_specific_fact
from scripts.replay_lk_storefront import Replay


CHARGING = "Can I charge the Kuru Backup Brick from a wall plug while it charges my phone?"
MONITOR = "Will the front USB-C port on the Kuru Backup Brick drive an external monitor?"
RATINGS = "One USB-C socket supports 18 W input and up to 20 W output."
NO_PASS = "Pass-through charging is not supported; do not use input and output at the same time."
FRONT_DATA = "The front USB-C port is data only, up to 5 Gbps."
REAR_POWER = "The rear USB-C port is 5 V / 3 A power input only."
HDMI_ONLY = "Video output is HDMI only."
FIT_UNKNOWN = "can’t confirm it’ll work with your device"
DETAIL_UNKNOWN = "I don’t see that detail in our listing."


@pytest.mark.parametrize(("question", "locale", "description", "note", "required", "forbidden"), [
    pytest.param(CHARGING, "en", f"{RATINGS} {NO_PASS}", "", [NO_PASS],
                 ["18 W", "20 W", "can charge both"], id="explicit-simultaneous-denial"),
    pytest.param(CHARGING, "en", RATINGS, "", [DETAIL_UNKNOWN],
                 ["18 W", "20 W", "can charge both"], id="ratings-do-not-establish-simultaneity"),
    pytest.param(CHARGING, "en", "Supports ordinary USB-C PD. Wireless pass-through video is available.", "",
                 [DETAIL_UNKNOWN], ["PD", "pass-through video"], id="unrelated-charging-and-video"),
    pytest.param(CHARGING, "en", NO_PASS, "Pass-through charging is supported.", [NO_PASS],
                 ["charging is supported"], id="explicit-primary-denial-wins"),
    pytest.param(CHARGING, "en", f"{NO_PASS} Pass-through charging is supported.", "", [DETAIL_UNKNOWN],
                 ["is supported", NO_PASS], id="same-source-pass-through-conflict"),
    pytest.param(CHARGING, "en", "Pass-through charging is supported; only on some versions.",
                 "Pass-through charging is supported.", [DETAIL_UNKNOWN], ["charging is supported"],
                 id="incomplete-primary-qualifier-not-truncated"),
    pytest.param("இந்த பவர் பேங்கில் pass-through charging ஆதரிக்கிறதா?", "ta",
                 "Pass-through charging is supported. Pass-through charging is supported only with the supplied 30 W charger.",
                 "", ["எங்கள் பட்டியலில் உள்ள விவரங்கள் இதோ.", "supported only with the supplied 30 W charger"],
                 ["charging is supported. Pass-through"], id="localized-positive-keeps-seller-condition"),
    pytest.param("Does this support pass-through charging at 45 W?", "en",
                 "Pass-through charging is supported.", "", ["Pass-through charging is supported.", DETAIL_UNKNOWN],
                 ["45 W charging is supported"], id="positive-does-not-establish-requested-rate"),
    pytest.param("Can I charge my phone while charging the power bank?", "en",
                 "Pass-through charging is not supported.", "", ["Pass-through charging is not supported."],
                 ["simultaneous charging is supported"], id="two-devices-reverse-wording"),
    pytest.param(MONITOR, "en", f"{REAR_POWER} {FRONT_DATA} {HDMI_ONLY}", "",
                 [FRONT_DATA, HDMI_ONLY], ["rear USB-C", "works with your monitor"], id="exact-front-and-exclusive-video"),
    pytest.param(MONITOR, "en", HDMI_ONLY, "", [HDMI_ONLY], ["front USB-C is data only"],
                 id="exclusive-video-does-not-invent-usb-c-role"),
    pytest.param(MONITOR, "en", "Front USB-C connector. HDMI output.", "", [FIT_UNKNOWN],
                 ["HDMI only", "does not support video", "supports video"], id="connector-shape-and-hdmi-are-not-exclusion"),
    pytest.param(MONITOR, "en", "Front USB-C connector. Video output is HDMI only at 4K.", "", [FIT_UNKNOWN],
                 ["HDMI only", "does not support video"], id="qualified-4k-only-not-a-universal-denial"),
    pytest.param(MONITOR, "en",
                 "Front USB-C connector. Video output is HDMI only, except when USB-C mode is enabled.",
                 "", [FIT_UNKNOWN], ["HDMI only", "does not support video"], id="comma-exception-not-truncated"),
    pytest.param(MONITOR, "en", "Front USB-C connector. Video output is HDMI only at 4K.",
                 HDMI_ONLY, [FIT_UNKNOWN], ["HDMI only", "does not support video"],
                 id="qualified-primary-blocks-stale-universal-claim"),
    pytest.param(MONITOR, "en", f"Front USB-C connector. USB-C supports DisplayPort Alt Mode. {HDMI_ONLY}",
                 "", [FIT_UNKNOWN], [HDMI_ONLY, "supports DisplayPort Alt Mode"],
                 id="alt-mode-protocol-conflicts-with-same-source-closure"),
    pytest.param(MONITOR, "en", f"{FRONT_DATA} The front USB-C port supports video output. {HDMI_ONLY}", "",
                 [FIT_UNKNOWN], [HDMI_ONLY, "supports video output"], id="same-source-video-conflict"),
    pytest.param(MONITOR, "en", "The front USB-C port supports video output.", HDMI_ONLY,
                 ["The front USB-C port supports video output.", FIT_UNKNOWN],
                 [HDMI_ONLY, "confirmed compatible"], id="primary-video-over-stale-closure"),
    pytest.param(MONITOR, "en", f"{FRONT_DATA} {HDMI_ONLY}",
                 "The front USB-C port supports video output.",
                 [FRONT_DATA, HDMI_ONLY], ["supports video output"], id="explicit-primary-closure-over-stale-video"),
    pytest.param(MONITOR, "en", FRONT_DATA, HDMI_ONLY, [FRONT_DATA], [HDMI_ONLY],
                 id="never-combine-closure-with-other-source"),
    pytest.param("Does this USB-C port support DisplayPort Alt Mode?", "en",
                 "USB-C has a reversible connector. Video output is HDMI only at 4K.", "",
                 ["doesn’t specify that port detail"], ["HDMI only", "supports DisplayPort Alt Mode"],
                 id="no-invention-about-alt-mode"),
    pytest.param("Will the front USB-C drive my 144 Hz monitor?", "en",
                 "The front USB-C port supports video output.", "",
                 ["The front USB-C port supports video output.", FIT_UNKNOWN],
                 ["supports 144 Hz", "works at 144 Hz", "HDMI only"], id="video-is-not-monitor-fit-or-refresh"),
])
def test_precise_listing_facts_in_offline_flask(question, locale, description, note, required, forbidden):
    product = {"id": "subject", "name": "Kuru Backup Brick", "categoryName": "Fictional Accessories",
               "description": description, "aiDescription": note, "sellingPriceMinor": 325000,
               "availableStock": 1, "variants": []}
    fixture = {"business": {"name": "Fictional Evidence Shop"}, "products": [product],
               "selectedProductId": "subject", "facts": {"source": description}}
    case = {"id": "explicit-technical", "locale": locale, "intent": "explicit-listing-fact", "question": question,
            "fixture": "technical", "signature": "technical", "expect": {
                "outcome": "supported", "facts": ["source"], "mutation": "none",
                "actions": ["product-answer"], "currentProductId": "subject", "productIds": ["subject"],
                "allText": required, "noneText": forbidden,
            }}
    with Replay() as replay:
        result = replay.case(case, fixture)
    assert result["passed"], result
    assert all(value in result["reply"] for value in required)


@pytest.mark.parametrize("question", [
    "Can it charge my phone?",
    "Can this device do HDMI pass-through video?",
    "Can the USB-C connector drive the fan in my monitor?",
    "Does the power bank charge from a wall socket?",
    "I want to order this charger. Does this support pass-through charging?",
    "Does it support pass-through charging? Please add it to my cart.",
])
def test_ordinary_charging_video_and_checkout_are_not_pass_through_questions(question):
    fact = requested_specific_fact(question)
    assert fact is None or fact[0] != "pass-through"
    if "fan" in question:
        assert fact is None or "video" not in fact[1].capabilities
