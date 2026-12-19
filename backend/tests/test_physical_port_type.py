"""Printed socket shapes cannot imply fit, USB features, or charger advice."""
from copy import deepcopy
from unittest.mock import patch

import pytest

from app.services.shopping_physical_port import physical_port_reply, physical_port_request
from scripts import replay_lk_storefront as route
from test_exterior_span_comparison import listing


TORCH = "Kora Trail Torch එක charge කරන port එක micro USB ද type C ද?"
OLD = listing("old", "Previously Shown Dock", "The rear USB-C port is data only, up to 10 Gbps.")


def offline(question, locale, product, wanted, forbidden=(), *, duplicate=None):
    products=[product,OLD] if not duplicate else [product,OLD,duplicate]
    fixture={
        "business":{"name":"Fictional Electronics Shelf","currency":"LKR"}, "products":products,
        "shownProductIds":[product["id"]],"previousShownProductIds":["old"],
        "selectedProductId":"old","detailProductId":"old","sessionLanguage":"si" if locale=="si-Latn" else locale,
        "cart":[{"variantId":"old-v","quantity":1}],"customerDraft":{"deliveryNote":"Keep this draft"},
    }
    case={
        "id":"printed-physical-port-type","locale":locale,"question":question,"intent":"socket-role","fixture":"synthetic",
        "expect":{"outcome":"supported","facts":["seller primary physical socket role"],"mutation":"none",
                  "actions":["conversation"],"currentProductId":"old","productIds":[],"allText":wanted,
                  "noneText":["Previously Shown Dock","10 Gbps","LKR",*forbidden],
                  "replyLanguage":locale,"replyScript":{"en":"latin","si":"sinhala","si-Latn":"latin","ta":"tamil"}[locale]},
    }
    with route.Replay() as replay:
        @replay.app.after_request
        def capture(response):
            replay.body=response.get_json(silent=True) or {}
            return response
        for method in ("storefront_intent","generate_catalogue_answer","generate_product_answer",
                       "translate_chat_message","notify_seller_attention"):
            replay.stack.enter_context(patch.object(replay.service,method,side_effect=AssertionError(method)))
        with patch("app.services.ai_service.request_ai_text",side_effect=AssertionError("provider")):
            result=replay.case(case,deepcopy(fixture))
        saved=replay.store.documents[route.SESSION_DOC]
        assert saved["cart"]==fixture["cart"] and saved["customerDraft"]==fixture["customerDraft"]
        assert saved["selectedProductId"]==saved["detailProductId"]=="old"
        assert saved["lastShownProductIds"]==fixture["shownProductIds"] and saved["previousShownProductIds"]==["old"]
        assert not saved.get("recentTurns") and not saved.get("orderId")
        assert not replay.network_attempts and not replay.domain_attempts
    assert result["passed"],(result["failures"],result["reply"])
    assert replay.body.get("readOnlyMenu") is True
    return result["reply"]


@pytest.mark.parametrize(("locale","title","question","description","wanted","forbidden"),[
    ("si","Kora Trail Torch",TORCH,"Recharge port එක USB-C.\nThe box includes a Micro-USB cable.",
     "Recharge port එක USB-C.",["Micro-USB","cable"]),
    ("si-Latn","Nelu Travel Radio","Nelu Travel Radio eke charging port eka type C da micro USB da?",
     "Recharge socket: Micro-USB.\nData port: USB-C.","Recharge socket: Micro-USB.",["Data port","USB-C"]),
    ("si","Mora Field Recorder","Mora Field Recorder එකේ files transfer කරන data port එක මොන USB type එකද?",
     "File-transfer port: USB-C.\nCharging port: Micro-USB.","File-transfer port: USB-C.",["Charging port","Micro-USB"]),
    ("si-Latn","Kavi Audio Logger","Kavi Audio Logger eke data port eka micro USB da type C da?",
     "Data port: Micro‑USB. Charging socket: USB-C.","Data port: Micro‑USB.",["Charging socket","USB-C"]),
])
def test_read_only_named_socket_type_quotes_the_right_primary_role(locale,title,question,description,wanted,forbidden):
    reply=offline(question,locale,listing("target",title,description),[wanted],forbidden)
    assert wanted in reply  # Do not replace the seller's punctuation or USB spelling.


@pytest.mark.parametrize("description",[
    "Charging socket: Micro USB. Recharge port: USB-C.",
    "Recharge port: USB-C. The charging port is not USB-C.",
    "Recharge port: USB-C. USB-C is not the charging port.",
    "Recharge port: USB-C. There is no charging socket.",
    "Recharge port: USB-C. Deluxe edition only.",
    "Recharge port: USB-C only with the optional charging module.",
    "Box contents: USB-C charging cable.\nPhotos show the USB-C cable.",
    "Box contents:\nRecharge port: USB-C.",
    "Example:\nRecharge port: USB-C.",
    "Previously Shown Dock:\nRecharge port: USB-C.",
    "Previous model:\nPorts:\nRecharge port: USB-C.",
    "Deluxe edition:\nCharging socket: USB-C.",
    "File-transfer port: USB-C.",
    "USB-C at both ends.",
    "Charger requirement: USB-C.",
])
def test_absent_conflicting_or_other_scope_is_unknown_without_quoting_untrusted_copy(description):
    product=listing("target","Kora Trail Torch",description,extra="Recharge port: USB-C.")
    reply=offline(TORCH,"si",product,["තහවුරු කරන්න බැහැ"],["Recharge port","USB-C","Micro USB"])
    assert "තහවුරු කරන්න බැහැ" in reply


def test_near_name_and_duplicate_exact_name_ask_for_listing_instead_of_using_current_or_previous():
    near="Aruvi Field Lamp එක charge කරන port එක micro USB ද type C ද?"
    offline(near,"si",listing("target","Aruvi Field Lamp Mini","Recharge port: Micro-USB."),
            ["හරි මාදිලියේ නම මොකක්ද"],["Micro-USB","Aruvi Field Lamp Mini"])
    offline(TORCH,"si",listing("target","Kora Trail Torch","Recharge port: USB-C."),
            ["හරි මාදිලියේ නම මොකක්ද"],["USB-C","Micro-USB"],
            duplicate=listing("copy","Kora Trail Torch","Recharge port: Micro-USB."))


@pytest.mark.parametrize("identity", [
    {"shortCode": "KORA-TRAIL-TORCH"},
    {"variants": [{"sku": "KORA-TRAIL-TORCH"}]},
])
def test_another_live_shortcode_or_sku_can_make_the_typed_title_ambiguous(identity):
    rival={**listing("copy","Other Product","Recharge port: Micro-USB."),**identity}
    offline(TORCH,"si",listing("target","Kora Trail Torch","Recharge port: USB-C."),
            ["හරි මාදිලියේ නම මොකක්ද"],["USB-C","Micro-USB"],duplicate=rival)


def test_explicit_usbc_type_never_confirms_usb4_or_a_buyer_device():
    product=listing("target","Kora Trail Torch","Ports:\nKora Trail Torch: USB-C socket is for charging only.\nUSB4 support isn't specified.")
    offline(TORCH,"si",product,["USB-C socket is for charging only"],["USB4","specified","suitable"])


@pytest.mark.parametrize("question",[
    "How fast is the front USB-C data port?",
    "What does the rear USB-C input take?",
    "Will Kora Trail Torch work with my USB-C charger?",
    "Does Kora Trail Torch recommend a Micro-USB charger that works with this socket?",
    "What type is the charging port on this model, USB-C or Micro-USB?",
    "Does the USB-C port on Kora Trail Torch support HDMI output?",
    "Can it charge my phone while the unit is charging?",
    "How many W can Kora Trail Torch take from USB-C PD?",
    "What is the charging voltage and warranty?",
    TORCH + " Add it to my cart.",
    "USB එකකින් torch එක charge කරන්නේ micro USB ද type C ද?",
])
def test_unaffected_role_position_power_and_payment_routes_do_not_parse_as_named_socket_types(question):
    assert physical_port_request(question) is None


@pytest.mark.parametrize("question", [
    "What type is the charging port on Kora Trail Torch and what charger do I need?",
    "What type is the charging socket on Vela Twin Hub at the rear, USB-C or Micro-USB?",
    "What type is the charging socket on Vela Twin Hub and is it PD?",
    "What type is the charging port on Vela Twin Hub for my HDMI monitor?",
])
def test_unresolved_compound_or_position_description_delegates(question):
    request=physical_port_request(question)
    assert request is not None
    assert physical_port_reply(request,[OLD],"en",lambda *_:False) is None
