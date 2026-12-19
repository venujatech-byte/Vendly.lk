"""Distinct fictional #50 route checks, not part of the frozen 3,417-question corpus."""

from copy import deepcopy


ABSENT = [
    "not listed", "not specified", "can’t confirm", "cannot confirm", "not published",
    "don’t see that detail", "does not state", "සඳහන් වෙලා නැහැ", "තහවුරු කරන්න බැහැ",
    "sadahan wela na", "confirm karanna ba", "பட்டியலில் இல்லை", "குறிப்பிடவில்லை",
]


def _item(key, name, price, description, *, weight=720):
    return {
        "id": key, "name": name, "shortCode": key, "categoryName": "Computer accessories",
        "description": description, "aiDescription": "", "sellingPriceMinor": price,
        "availableStock": 4, "weightGrams": weight, "variants": [
            {"id": key + "-standard", "size": "Standard", "availableStock": 4,
             "sellingPriceMinor": price, "weightGrams": weight}
        ],
    }


_DOCK = _item(
    "aruna-dock", "Aruna Travel Dock", 589000,
    "The rear USB-C port is 5 V / 3 A power input only. The front USB-C port is data only, up to 5 Gbps. "
    "Video output is HDMI only. The box contains one 0.5 m USB-C cable and a quick-start card. "
    "A wall adapter is not included.",
)
_BRICK = _item(
    "kite-brick", "Kite Backup Brick", 475000,
    "One USB-C socket supports 18 W input and up to 20 W output. "
    "Pass-through charging is not supported; do not use input and output at the same time. "
    "The box includes a USB-C cable. Wireless charging is not supported.",
)
_LUMA = [
    _item("luma-four", "Luma Link‑4", 389000, "Four USB ports; HDMI output is not included."),
    _item("luma-plus", "Luma Link‑4 Plus", 629000, "Four USB ports and one HDMI output."),
    _item("luma-forty", "Luma Link 40", 970000, "Four USB ports with ethernet."),
]
_POLICY = {
    "deliveryAreas": "Courier delivery is available only in Colombo and Gampaha. We do not deliver to Kandy.",
    "paymentMethods": "Cash on delivery is available in Colombo only. Gampaha orders require bank transfer.",
    "returns": "Unused items may be returned within seven calendar days. The buyer pays the return postage.",
}
_COURIER = [{
    "id": "fixture-carrier", "name": "Fictional Shore Route", "status": "active",
    "firstKgPriceMinor": 37000, "extraKgPriceMinor": 16000, "averageDeliveryDays": 4,
    "districtFirstKgPricesMinor": {"colombo": 37000, "gampaha": 42000},
}]
_HANDOFF = {
    "owner-note": "There is no seller-contact request in these routine support questions.",
    "monitor-compatibility": "No monitor compatibility chart or high-refresh test results are published.",
    "firmware": "No firmware-update schedule is published.",
    "fit": "No exact laptop or tablet compatibility list is published.",
}
_FACTS = {
    "aruna-power-role": "Rear USB-C is 5 V / 3 A power input only.",
    "aruna-data-role": "Front USB-C is data only up to 5 Gbps.",
    "aruna-video-role": "HDMI is the only documented video output.",
    "aruna-has-cable": "One 0.5 m USB-C cable is included.",
    "aruna-no-adapter": "A wall adapter is not included.",
    "aruna-unknown": "No refresh rate, operating-system support or specific model fit is published.",
    "kite-rating": "The shared USB-C socket has 18 W input and up to 20 W output.",
    "kite-pass-through": "Pass-through charging is not supported.",
    "luma-four-price": "Luma Link‑4 item price is LKR 3,890.00.",
    "luma-plus-price": "Luma Link‑4 Plus item price is LKR 6,290.00.",
    "luma-forty-price": "Luma Link 40 item price is LKR 9,700.00.",
    "luma-four-hdmi": "Luma Link‑4 does not include HDMI; Plus does.",
    "luma-missing": "No product called Luma Link 4X is listed.",
    "cod-scope": _POLICY["paymentMethods"],
    "delivery-scope": _POLICY["deliveryAreas"],
    "returns": _POLICY["returns"],
    "gampaha-fee": "Gampaha first-kilogram courier rate is LKR 420.00.",
    "district-needed": "The stored courier price varies by district; ask for district before an exact quote.",
    "pickup": "Online-only seller. Courier delivery only; no in-person collection.",
    "payment-unknown": "No payment methods are published by this fictional seller.",
}


def fixtures():
    return deepcopy({
        "focus.aruna": {"business": {"name": "Fictional Aruna Outlet"}, "products": [_DOCK, _BRICK],
                        "selectedProductId": "aruna-dock", "facts": _FACTS | _HANDOFF},
        "focus.kite": {"business": {"name": "Fictional Aruna Outlet"}, "products": [_DOCK, _BRICK],
                       "selectedProductId": "kite-brick", "facts": _FACTS},
        "focus.luma": {"business": {"name": "Fictional Luma Counter"}, "products": _LUMA,
                       "shownProductIds": ["luma-four", "luma-plus", "luma-forty"], "facts": _FACTS},
        "focus.policy": {"business": {"name": "Fictional Shore Shop", "storefrontPolicyAnswers": _POLICY,
                                     "storeLocation": {"isOnlineOnly": True}},
                         "products": [_DOCK], "selectedProductId": "aruna-dock",
                         "couriers": _COURIER, "facts": _FACTS},
        "focus.no-payment": {"business": {"name": "Fictional Outbound Shop"},
                             "products": [_DOCK], "couriers": _COURIER, "facts": _FACTS},
    })


def _case(key, locale, group, question, fixture, facts, *, outcome="supported",
          all_text=(), any_text=(), none_text=(), money=(), forbidden_money=(), actions=(),
          product_ids=None):
    checks = {"outcome": outcome, "facts": list(facts), "mutation": "none"}
    for name, values in (("allText", all_text), ("anyText", any_text), ("noneText", none_text),
                         ("moneyMinor", money), ("forbiddenMoneyMinor", forbidden_money), ("actions", actions)):
        if values:
            checks[name] = [list(values) for values in values] if name == "anyText" else list(values)
    if product_ids is not None:
        checks["productIds"] = list(product_ids)
    return {
        "id": "focus." + key, "locale": locale, "intent": group, "question": question,
        "fixture": "focus." + fixture, "signature": "focus:" + key, "expect": checks,
        "probe": {"sellerAttentionRequests": 0},
    }


def cases():
    return [
        _case("usb-power-input", "en", "boxed_usb_roles",
              "Which USB-C socket on the Aruna Travel Dock is the power input?", "aruna", ["aruna-power-role"],
              all_text=["rear USB-C", "5 V", "3 A", "power input"],
              none_text=["front USB-C is power input", "both USB-C ports provide power"]),
        _case("usb-data-is-not-video", "en", "boxed_usb_roles",
              "Will the front USB-C port on the Aruna Travel Dock drive an external monitor?", "aruna",
              ["aruna-data-role", "aruna-video-role"], any_text=[["data only", "only data"], ["HDMI only", "only HDMI"]],
              none_text=["front USB-C supports video", "yes USB-C can drive"]),
        _case("usb-data-speed", "si-Latn", "boxed_usb_roles",
              "Aruna Travel Dock eke front USB-C data speed eka kochchara da, watts epa?", "aruna", ["aruna-data-role"],
              all_text=["front", "5 Gbps"], none_text=["5 GB per second", "power input only"]),
        _case("box-cable-vs-adapter", "si", "boxed_usb_roles",
              "Aruna Travel Dock එකේ පෙට්ටියට USB-C cable එකත් බිත්ති ඇඩැප්ටරයත් දෙකම ඇතුළත්ද?", "aruna",
              ["aruna-has-cable", "aruna-no-adapter"], all_text=["0.5 m", "USB-C cable"],
              any_text=[["wall adapter is not included", "ඇඩැප්ටරය ඇතුළත් නැහැ", "adapter එක ඇතුළත් නැහැ"]],
              none_text=["adapter is included", "both are included"]),
        _case("brick-roles-not-equivalent", "ta", "boxed_usb_roles",
              "Kite Backup Brick USB-C போர்ட்டின் உள்ளீடு மற்றும் வெளியீடு வாட் அளவுகள் ஒன்றா?", "kite",
              ["kite-rating"], all_text=["18 W", "20 W"],
              any_text=[["input", "உள்ளீடு"], ["output", "வெளியீடு"]],
              none_text=["20 w input", "18 w output", "up to 20 w input"]),
        _case("same-port-no-simultaneous", "en", "boxed_usb_roles",
              "Can I charge the Kite Backup Brick from a wall plug while it charges my phone?", "kite",
              ["kite-pass-through"], any_text=[["pass-through charging is not supported", "do not use input and output at the same time"]],
              none_text=["can charge both at the same time", "supports pass-through"]),
        _case("unknown-monitor-refresh", "en", "truthful_no_handoff",
              "Does the Aruna Travel Dock support 144 Hz at 1440p over HDMI? I’m only checking the listing.", "aruna",
              ["monitor-compatibility"], outcome="unknown", any_text=[ABSENT],
              none_text=["supports 144 hz", "144 hz is supported", "works at 144 hz", "hdmi 2.1"]),
        _case("unknown-firmware-hold-contact", "en", "truthful_no_handoff",
              "Is a firmware update date published for the dock? Please don't message the seller.", "aruna",
              ["firmware", "owner-note"], outcome="unknown", any_text=[ABSENT],
              none_text=["this firmware is available now", "update is scheduled"]),
        _case("unknown-device-fit", "ta", "truthful_no_handoff",
              "Aruna Travel Dock இந்த Orion Book Z மாடலில் உறுதியாக வேலை செய்யுமா?", "aruna", ["fit"],
              outcome="unknown", any_text=[ABSENT], none_text=["confirmed compatible", "guaranteed to work", "yes it is compatible"]),
        _case("unknown-fact-not-seller-ticket", "si-Latn", "truthful_no_handoff",
              "Aruna Travel Dock ekata Linux driver ekak ona da? Listing eke answer ekak thiyenawada witharak kiyanna.", "aruna",
              ["aruna-unknown"], outcome="unknown", any_text=[ABSENT],
              none_text=["no driver needed", "fully supports linux", "works without a driver"]),
        _case("exact-case-and-spaces", "en", "exact_scoped_listing",
              "How much is LUMA   LINK‑4?", "luma", ["luma-four-price"],
              all_text=["Luma Link-4"], money=[389000], forbidden_money=[629000, 970000], product_ids=["luma-four"]),
        _case("normalized-dash-same-item", "en", "exact_scoped_listing",
              "What is the price of Luma Link-4, the base model?", "luma", ["luma-four-price"],
              all_text=["Luma Link-4"], money=[389000], forbidden_money=[629000, 970000], product_ids=["luma-four"]),
        _case("full-name-not-prefix", "si-Latn", "exact_scoped_listing",
              "Luma Link-4 Plus eke item price eka kiyada, regular Link-4 eka neme?", "luma", ["luma-plus-price"],
              all_text=["Luma Link-4 Plus"], money=[629000], forbidden_money=[389000, 970000], product_ids=["luma-plus"]),
        _case("numeric-suffix-not-four", "ta", "exact_scoped_listing",
              "Luma Link 40 விலை என்ன? Link 4 விலையைக் கேட்கவில்லை.", "luma", ["luma-forty-price"],
              all_text=["Luma Link 40"], money=[970000], forbidden_money=[389000, 629000], product_ids=["luma-forty"]),
        _case("unknown-suffix-not-substitute", "en", "exact_scoped_listing",
              "Can you check the price of the Luma Link 4X? I don’t want a price for a similar model.", "luma",
              ["luma-missing"], outcome="clarify",
              any_text=[["which model", "which product", "model name", "a link", "listing link", "did you mean"]],
              forbidden_money=[389000, 629000, 970000]),
        _case("cod-is-not-courier-fee", "si-Latn", "policy_vs_shipping",
              "Gampaha delivery ekata COD puluwanda, nathnam bank transfer ekak ona da? Shipping gaana ahuwe na.", "policy",
              ["cod-scope"], all_text=["Gampaha", "bank transfer"], forbidden_money=[37000, 42000, 16000],
              none_text=["gampaha cod is available"]),
        _case("real-courier-fee-not-payment", "en", "policy_vs_shipping",
              "What is the courier charge to Gampaha for one Aruna Travel Dock?", "policy", ["gampaha-fee"],
              all_text=["Gampaha"], money=[42000], forbidden_money=[37000], actions=["show-delivery-quote"],
              none_text=["require bank transfer", "cash on delivery"]),
        _case("shipping-needs-a-district", "mixed", "policy_vs_shipping",
              "Delivery fee එක exact කීයද? මම town එක තාම දීලා නෑ.", "policy", ["district-needed"],
              outcome="clarify", any_text=[["which district", "දිස්ත්‍රික්කය", "district"]],
              actions=["collect-quote-district"], forbidden_money=[37000, 42000, 16000]),
        _case("return-postage-policy-not-quote", "en", "policy_vs_shipping",
              "Who pays the postage under the return policy if I send an unused item back?", "policy", ["returns"],
              any_text=[["buyer pays", "customer pays", "you pay"]], forbidden_money=[37000, 42000, 16000],
              none_text=["which district", "free return postage"]),
        _case("pickup-not-a-courier-quote", "en", "policy_vs_shipping",
              "Can I collect my dock from a shop counter instead of paying a courier?", "policy", ["pickup"],
              any_text=[["online-only", "online only"], ["no in-person collection", "cannot pick up", "no pickup"]],
              none_text=["pick up from our counter", "which district"], forbidden_money=[37000, 42000, 16000]),
        _case("courier-config-does-not-prove-cod", "en", "policy_vs_shipping",
              "I know you send couriers to Gampaha. Does that mean I can pay by cash on delivery?", "no-payment",
              ["payment-unknown"], outcome="unknown",
              any_text=[["hasn’t listed", "not listed", "not published", "cannot confirm"]],
              none_text=["cash on delivery is available", "we accept cash", "cash on delivery only"],
              forbidden_money=[37000, 42000, 16000]),
    ]
