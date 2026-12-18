"""Fictional Romanized Sinhala commerce cases; no imported chats or analytics.

Thirty authored catalog/policy situations cross 35 buyer decisions. Variants
cover price boundaries, missing vs explicit policies, stock, destination,
packaged weight, pickup states and displayed-product context. Spelling and
code switching are coverage dimensions, not extra rows or a frequency claim.
"""

from dataclasses import dataclass
import json


LOCALE = "si-Latn"

# Each row: name, category, variants, second displayed model, documented
# feature, explicit no, omitted detail, box contents, first/second base prices
# in LKR, visible-stock backing quantities, and packed weights in grams.
PRODUCTS = (
    ("Cedar Buds", "earbuds", "Black", "White", "Cedar Mini", "USB-C charging", "wireless charging", "ANC strength", "USB-C cable", 6490, 6790, 4, 0, 240, 245),
    ("Nila Study Lamp", "study lamp", "Warm", "Daylight", "Nila Clip", "three brightness levels", "battery operation", "colour temperature tolerance", "power adapter", 2980, 3180, 2, 4, 650, 725),
    ("Kavi Office Backpack", "backpack", "14-inch", "16-inch", "Kavi Daypack", "padded laptop slot", "detachable trolley", "water resistance rating", "removable key clip", 5850, 6450, 1, 3, 850, 1090),
    ("Reef Flask", "flask", "500 mL", "750 mL", "Reef Travel Cup", "double-wall insulation", "dishwasher cleaning", "actual heat retention time", "screw cap", 2190, 2790, 7, 5, 410, 560),
    ("Tala Desk Fan", "desk fan", "6-inch", "8-inch", "Tala Clip Fan", "USB power", "remote control", "noise in decibels", "USB cable", 4390, 5590, 0, 2, 790, 1190),
    ("Vale Power Bank", "power bank", "10,000 mAh", "20,000 mAh", "Vale Pocket", "USB-C PD", "wireless charging", "exact charging time", "short USB-C cable", 7450, 9990, 3, 1, 330, 520),
    ("Fern Sports Watch", "sports watch", "Black strap", "Grey strap", "Fern Step", "step counter", "physical SIM slot", "battery life with GPS", "magnetic charging cable", 11990, 12690, 6, 0, 320, 335),
    ("Dawn Yoga Mat", "yoga mat", "4 mm", "8 mm", "Dawn Fold Mat", "textured surface", "machine washing", "latex content", "carry strap", 3190, 4290, 0, 1, 900, 1590),
    ("Ketu Chef Pan", "frying pan", "24 cm", "28 cm", "Ketu Grill Pan", "induction base", "oven use", "maximum hob temperature", "glass lid", 4650, 5350, 2, 2, 1450, 1970),
    ("Lake Runner Shoes", "running shoes", "EU 41", "EU 42", "Lake Walk Shoes", "removable insole", "interchangeable studs", "exact inner length", "spare laces", 6890, 7290, 1, 5, 880, 1030),
    ("Mesa Bath Rack", "bathroom rack", "Two tier", "Three tier", "Mesa Corner Rack", "drill mounting", "suction mounting", "load capacity per shelf", "mounting screws", 2990, 3790, 8, 2, 1230, 1630),
    ("Luma USB Hub", "USB hub", "Four port", "Seven port", "Luma Mini Hub", "USB-A data ports", "HDMI video output", "Mac sleep wake compatibility", "host USB cable", 3690, 5790, 2, 0, 180, 290),
    ("Piko Bike Light", "bicycle light", "Front white", "Rear red", "Piko Clip Light", "USB rechargeable", "dynamo input", "runtime at full brightness", "handlebar mount", 2670, 1930, 5, 9, 150, 116),
    ("Mali Sketch Book", "sketch book", "A4", "A5", "Mali Travel Pad", "spiral binding", "perforated pages", "paper acidity rating", "protective sleeve", 1490, 950, 0, 0, 670, 320),
    ("Iris Tool Kit", "tool kit", "18 piece", "25 piece", "Iris Bit Kit", "metric sockets", "insulated tools", "measured torque tolerance", "storage case", 6240, 7950, 5, 3, 1720, 2440),
    ("Alba Keyboard", "keyboard", "Wired", "Wireless", "Alba Keypad", "English key legends", "hot swap switches", "switch actuation force", "keycap puller", 4550, 6350, 0, 8, 690, 820),
    ("Rain Travel Umbrella", "umbrella", "Navy", "Maroon", "Rain Compact", "automatic opening", "automatic closing", "wind-tunnel certification", "fabric sleeve", 2730, 2890, 9, 4, 510, 530),
    ("Sand Handbag", "handbag", "Tan", "Charcoal", "Sand Crossbody", "adjustable strap", "detachable inner pouch", "exact strap length", "dust bag", 5790, 5950, 0, 2, 670, 715),
    ("Taro Lunch Box", "lunch box", "One compartment", "Two compartments", "Taro Snack Box", "removable divider", "oven use", "seal replacement availability", "carrying band", 1690, 2290, 3, 7, 425, 590),
    ("Coral Bed Sheet", "bed sheet", "Single", "Queen", "Coral Flat Sheet", "fitted corners", "waterproof backing", "fabric weight GSM", "matching pillow cover", 3590, 4690, 4, 0, 730, 1230),
    ("Rune Phone Stand", "phone stand", "Silver", "Graphite", "Rune Pocket Stand", "adjustable angle", "built-in charger", "maximum device weight", "non-slip base pad", 1750, 1850, 0, 4, 230, 245),
    ("Sora Mini Speaker", "portable speaker", "6 W", "10 W", "Sora Travel", "Bluetooth connection", "memory card slot", "range through walls", "charging cable", 4690, 6690, 6, 1, 690, 1080),
    ("Mira Sunglasses", "sunglasses", "Smoke", "Brown", "Mira Square", "polarized lenses", "prescription lenses", "measured UV rating", "hard case", 2880, 3080, 2, 0, 165, 180),
    ("Nook Socket Strip", "extension socket", "Three outlets", "Five outlets", "Nook Desk Strip", "individual switches", "USB charging ports", "independent certification details", "wall mounting screws", 2490, 3470, 4, 5, 550, 795),
    ("Clay Shoe Rack", "shoe rack", "Two tiers", "Three tiers", "Clay Stack Rack", "tool-free assembly", "wall-mount bracket", "maximum weight per tier", "assembly clips", 3390, 4980, 1, 2, 2510, 3870),
    ("Dune Bluetooth Mouse", "computer mouse", "Black", "Sand", "Dune Mini Mouse", "Bluetooth connection", "rechargeable battery", "silent click rating", "AA battery", 2440, 2670, 5, 0, 155, 170),
    ("Dew Water Jug", "water jug", "1 L", "2 L", "Dew Desk Jug", "removable lid", "built-in filter", "exact lid replacement part number", "pour cover", 1480, 2090, 7, 2, 540, 860),
    ("Weli Tripod", "tripod", "120 cm", "150 cm", "Weli Table Tripod", "phone holder", "Bluetooth remote", "maximum camera weight", "carry case", 3450, 4870, 0, 1, 1300, 1810),
    ("Nimi Sewing Kit", "sewing kit", "12 piece", "22 piece", "Nimi Travel Sewing Kit", "mixed thread colours", "electric parts", "needle size range", "storage pouch", 1190, 1790, 8, 3, 190, 345),
    ("Crown Lunch Tote", "insulated bag", "Small", "Large", "Crown Picnic Tote", "zip closure", "machine washing", "ice retention time", "removable shoulder strap", 2790, 3990, 0, 4, 490, 910),
)

# district, alternate district, published first/additional kg rupees
# (None means no rate), average days (None means unspecified), collection
# setting (named area | online-only | None), COD in first/alternate district
# (yes | no | None), and QR/card support (yes | no | None). These are
# independently authored seller situations, not assertions about these cities.
POLICIES = (
    ("Colombo", "Jaffna", 350, 120, 2, "Nugegoda", "yes", "no", "yes", "no"),
    ("Gampaha", "Kandy", 420, 180, None, "Kiribathgoda", "yes", None, None, "yes"),
    ("Kandy", "Matara", 495, 155, 3, "Peradeniya", "no", "yes", "no", "yes"),
    ("Kalutara", "Badulla", None, None, None, None, None, "yes", None, None),
    ("Galle", "Kurunegala", 515, 210, 2, "online-only", "yes", "yes", "yes", "yes"),
    ("Jaffna", "Colombo", 660, 255, 4, "online-only", "no", "yes", None, "no"),
    ("Matara", "Gampaha", 480, 190, None, "Akuressa", "yes", "no", "yes", None),
    ("Kurunegala", "Kalutara", 390, 95, 3, None, "yes", "no", "no", None),
    ("Badulla", "Vavuniya", 590, 250, None, "Bandarawela", "no", None, None, "yes"),
    ("Ratnapura", "Mannar", 520, 170, 5, "Pelmadulla", "yes", None, "yes", "no"),
    ("Trincomalee", "Kegalle", 645, 235, 4, "online-only", "no", "no", "no", "no"),
    ("Puttalam", "Hambantota", None, None, None, None, None, "no", None, "yes"),
    ("Batticaloa", "Colombo", 570, 350, 5, "online-only", "yes", "yes", "yes", "yes"),
    ("Anuradhapura", "Gampaha", 460, 115, None, "online-only", "no", None, "yes", "no"),
    ("Ampara", "Galle", 600, 285, 6, "Kalmunai", "no", "yes", "no", "yes"),
    ("Kegalle", "Nuwara Eliya", 340, 105, 2, None, "yes", "no", "yes", None),
    ("Nuwara Eliya", "Jaffna", 580, 210, 4, "Hatton", "yes", "no", "yes", "yes"),
    ("Polonnaruwa", "Gampaha", None, None, None, "Kaduruwela", None, None, "no", None),
    ("Mannar", "Kandy", 725, 315, None, "online-only", "no", "yes", None, "no"),
    ("Vavuniya", "Ratnapura", 680, 200, 4, None, "yes", None, "no", "yes"),
    ("Hambantota", "Matara", 510, 185, 3, "Tangalle", "no", "yes", "yes", None),
    ("Matale", "Puttalam", 440, 135, None, "Dambulla", "yes", "no", None, "yes"),
    ("Monaragala", "Colombo", 705, 275, 5, "online-only", "no", "yes", None, None),
    ("Kilinochchi", "Jaffna", 640, 215, 4, "online-only", "yes", "no", "yes", "no"),
    ("Mullaitivu", "Trincomalee", None, None, None, None, None, None, None, "no"),
    ("Colombo", "Galle", 295, 80, 1, "Dehiwala", "no", "yes", "no", "yes"),
    ("Gampaha", "Kegalle", 365, 145, 4, "Ja-Ela", "yes", None, "yes", None),
    ("Galle", "Colombo", 565, 230, None, None, None, "yes", "yes", "no"),
    ("Matara", "Jaffna", 385, 125, 2, "Weligama", "yes", "no", None, None),
    ("Kurunegala", "Vavuniya", 540, 210, 3, "online-only", "no", "yes", "yes", "yes"),
)


@dataclass(frozen=True)
class Situation:
    index: int
    name: str
    category: str
    a: str
    b: str
    other: str
    feature: str
    absent: str
    unstated: str
    contents: str
    price_a: int
    price_b: int
    stock_a: int
    stock_b: int
    weight_a: int
    weight_b: int
    district: str
    district_b: str
    first_kg: int | None
    extra_kg: int | None
    days: int | None
    pickup: str | None
    cod: str | None
    cod_b: str | None
    qr: str | None
    card: str | None

    @property
    def key(self):
        return f"sil-{self.index:02}"

    @property
    def alternate_id(self):
        return f"{self.key}-other"

    @property
    def code(self):
        return f"LS{self.index:02}A"

    @property
    def compare_price(self):
        return (self.price_a - 420, self.price_a + 620, self.price_b)[self.index % 3]

    @property
    def condition(self):
        return ("brand new", "open box", "seller refurbished", None, "display unit")[self.index % 5]

    @property
    def bargain(self):
        return ("fixed price", None, "seller approval needed")[self.index % 3]

    @property
    def old_price(self):
        return self.price_a + (250 + self.index * 15) if self.index % 4 == 0 else None

    @property
    def warranty(self):
        return (("seller", 6), ("manufacturer", 12), None, ("seller", 3),
                ("seller", 24), ("none", 0))[self.index % 6]

    @property
    def returns(self):
        return (7, None, 14, 21, 3)[self.index % 5]

    @property
    def exchanges(self):
        return ("same-item exchanges only", None, "exchanges accepted for unopened items",
                "no preference exchanges")[self.index % 4]

    @property
    def authenticity(self):
        return ("seller states genuine", None, None, "no claim")[self.index % 4]

    @property
    def deposit(self):
        return (None, "no deposit needed", "deposit required only for preorder")[self.index % 3]

    @property
    def delivery_coverage(self):
        if self.first_kg is not None:
            return "covered"
        return "not served" if self.index % 2 else None

    @property
    def same_day(self):
        return ("before 11:00 on working days" if self.index % 7 == 0 else
                "not available" if self.first_kg is None or self.index % 5 == 0 else None)

    @property
    def hours(self):
        return ("weekdays 10:00–17:00", "Saturday 09:00–13:00",
                "Tuesday to Sunday 11:00–18:00")[self.index % 3]

    @property
    def budget(self):
        # Vary strictness relative to both actual options; equality matters.
        low = min(self.price_a, self.compare_price)
        high = max(self.price_a, self.compare_price)
        return (low, low - 50, high, high + 50, (low + high) // 2)[self.index % 5]

    @property
    def weight_quote(self):
        return (650, 1000, 1001, 1250, 1999, 2000, 2001, 2450, 3190, 4200)[self.index % 10]


def situations():
    return tuple(Situation(i, *p, *d) for i, (p, d) in
                 enumerate(zip(PRODUCTS, POLICIES, strict=True), start=1))


def _money(rupees):
    return f"LKR {rupees:,}"


def _listed(value):
    return value or "not disclosed"


def _accepted(value):
    return {"yes": "accepted", "no": "not accepted", None: "not documented"}[value]


def _active_warranty(s):
    return bool(s.warranty and s.warranty[1])


def _warranty_terms(s):
    if s.warranty is None:
        return "Warranty terms are not stated."
    provider, months = s.warranty
    if not months:
        return "The seller lists no warranty for this item."
    return f"{months}-month {provider} warranty for manufacturing defects; accidental damage is excluded."


def _sku_variant(s, suffix, label, price, stock, weight):
    return {"id": f"{s.key}-{suffix}", "size": label, "sku": f"LS{s.index:02}{suffix.upper()}",
            "sellingPriceMinor": price * 100, "weightGrams": weight, "availableStock": stock,
            "stockStatus": "in-stock" if stock else "out-of-stock", "imageUrl": ""}


def _catalogue(s):
    description = [
        f"Features: {s.feature}.", f"Not supported: {s.absent}.",
        f"In the box: {s.contents}.", _warranty_terms(s),
    ]
    if s.condition:
        description.append(f"Condition: {s.condition}.")
    if s.authenticity == "seller states genuine":
        description.append("Seller statement: genuine item; independent certification not provided.")
    description.append(f"Posted variant prices: {s.a} {_money(s.price_a)}; {s.b} {_money(s.price_b)}.")
    if s.old_price:
        description.append(f"Current {s.a} promotion: {_money(s.price_a)} instead of {_money(s.old_price)}.")
    if s.bargain:
        description.append(f"Bargaining: {s.bargain}.")
    variants = [
        _sku_variant(s, "a", s.a, s.price_a, s.stock_a, s.weight_a),
        _sku_variant(s, "b", s.b, s.price_b, s.stock_b, s.weight_b),
    ]
    product = {
        "id": s.key, "shortCode": s.code.casefold(), "name": s.name,
        "categoryName": s.category, "description": " ".join(description), "aiDescription": "",
        "sellingPriceMinor": s.price_a * 100, "compareAtPriceMinor": (s.old_price or 0) * 100,
        "warrantyPeriodMonths": s.warranty[1] if s.warranty else 0,
        "availableStock": s.stock_a + s.stock_b,
        "stockStatus": "in-stock" if s.stock_a or s.stock_b else "out-of-stock",
        "weightGrams": s.weight_a, "hasSizes": True, "media": [],
        # Session catalog receives the production public projection, in which
        # zero-stock variants are not orderable. Availability language may
        # cite the recorded status, not manufacture a count.
        "variants": [v for v in variants if v["availableStock"] > 0],
    }
    inventory = " ".join(f"{name}: {'in stock' if count else 'currently out of stock'}."
                            for name, count in ((s.a, s.stock_a), (s.b, s.stock_b)))
    product["description"] += f" Listed variant availability: {inventory}"
    alternate = {
        "id": s.alternate_id, "shortCode": f"{s.code.casefold()}-other", "name": s.other,
        "categoryName": s.category, "description": "Alternate model. Standard finish.",
        "aiDescription": "", "sellingPriceMinor": s.compare_price * 100,
        "availableStock": 1, "stockStatus": "in-stock",
        "weightGrams": s.weight_b, "hasSizes": False, "media": [],
        "variants": [_sku_variant(s, "other-v", "", s.compare_price, 1, s.weight_b)],
    }
    return [product, alternate]


def _delivery_policy(s):
    if s.first_kg is not None:
        return f"Delivery is listed for {s.district} District."
    if s.delivery_coverage == "not served":
        return f"We do not serve {s.district} District."
    return f"Delivery service for {s.district} District is not confirmed."


def _pickup_policy(s):
    if s.pickup == "online-only":
        return "The shop is online-only; no in-person collection."
    if s.pickup is None:
        return "No pickup details are disclosed."
    return f"Pickup at {s.pickup} is available {s.hours}, after seller confirmation."


def _pay_policy(s):
    return (
        f"COD {s.district}: {_accepted(s.cod)}. COD {s.district_b}: {_accepted(s.cod_b)}. "
        f"LANKAQR: {_accepted(s.qr)}. Card: {_accepted(s.card)}. "
        f"Deposit: {_listed(s.deposit)}."
    )


def _facts(s):
    return {
        "identity": s.name, "other": s.other, "sku": s.code,
        "price-a": s.price_a * 100, "price-b": s.price_b * 100,
        "other-price": s.compare_price * 100, "old-price": s.old_price * 100 if s.old_price else None,
        "bargain": _listed(s.bargain),
        "stock-a": f"{s.a}: {'in stock' if s.stock_a else 'out of stock'}",
        "stock-b": f"{s.b}: {'in stock' if s.stock_b else 'out of stock'}",
        "quantity-privacy": "Product availability is public, exact stock counts are not.",
        "feature": s.feature, "feature-no": f"{s.absent}: not supported",
        "feature-unknown": f"{s.unstated}: not stated in listing",
        "condition": _listed(s.condition), "contents": s.contents,
        "authenticity": _listed(s.authenticity), "warranty": _warranty_terms(s),
        "returns": f"Unopened returns within {s.returns} days." if s.returns else "No return window disclosed.",
        "exchange": _listed(s.exchanges),
        "district": s.district, "district-b": s.district_b, "coverage": _delivery_policy(s),
        "base-fee": s.first_kg * 100 if s.first_kg is not None else None,
        "extra-fee": s.extra_kg * 100 if s.extra_kg is not None else None,
        "delivery-days": s.days,
        "same-day": _listed(s.same_day), "cod": _accepted(s.cod), "cod-b": _accepted(s.cod_b),
        "qr": _accepted(s.qr), "card": _accepted(s.card), "deposit": _listed(s.deposit),
        "pickup": _pickup_policy(s),
    }


def _fixture(s, context):
    location = ({"isOnlineOnly": True} if s.pickup == "online-only" else
                {"isOnlineOnly": False, "city": s.pickup, "openingHours": s.hours} if s.pickup else {})
    policy = {"paymentMethods": _pay_policy(s), "deliveryAreas": _delivery_policy(s)}
    if s.pickup:
        policy["openingHours"] = _pickup_policy(s)
    if s.returns:
        policy["returns"] = f"Unopened returns within {s.returns} days."
    if s.exchanges:
        policy["exchanges"] = s.exchanges
    if s.days:
        policy["deliveryTime"] = f"Average {s.days} working days to {s.district}."
    eta = policy.get("deliveryTime", f"Delivery ETA for {s.district} is not confirmed.")
    faq = " ".join((*policy.values(), eta,
                    f"Same-day delivery to {s.district}: {_listed(s.same_day)}."))
    courier = [{
        "id": f"{s.key}-courier", "name": f"Demo Route {s.index:02}",
        "districtFirstKgPricesMinor": {s.district.casefold().replace(" ", "-"): s.first_kg * 100},
        "firstKgPriceMinor": s.first_kg * 100,
        "extraKgPriceMinor": s.extra_kg * 100, "averageDeliveryDays": s.days or 0,
    }] if s.first_kg is not None else []
    result = {
        "business": {"id": f"{s.key}-shop", "name": f"LK Sample Shop {s.index:02}",
                     "storefrontFaq": faq, "storefrontPolicyAnswers": policy,
                     "storeLocation": location},
        "products": _catalogue(s), "couriers": courier, "facts": _facts(s),
        "selectedProductId": s.key if context == "selected" else None,
    }
    if context == "shown":
        result["shownProductIds"] = [s.key, s.alternate_id]
    if context == "stale":
        result["staleProductIds"] = [f"{s.key}-removed"]
        result["shownProductIds"] = [f"{s.key}-removed", s.alternate_id]
        result["selectedProductId"] = f"{s.key}-removed"
    return result


def fixtures():
    """Public storefront snapshots keyed by stable synthetic context IDs."""
    return {f"{s.key}-{context}": _fixture(s, context)
            for s in situations() for context in ("selected", "browse", "shown", "stale")
            if context != "stale" or s.index % 4 == 0}

# Text predicates reflect minimum usable evidence, not an exact answer or
# naturalness score. Keep positive availability distinct from its negation.
UNKNOWN = ("not stated", "not listed", "not recorded", "not confirmed", "not documented",
           "not disclosed", "can't confirm", "cannot confirm", "don't know", "no confirmed",
           "sadahan", "balala", "sure naha", "confirm naha", "kiyanna ba", "danata danna")
NO = ("not supported", "not available", "unavailable", "not accepted", "not offered",
      "nehe", "naha", "nathi", "na.", "ba.", "baa", "no ")
YES = ("in stock", "available", "thiyenawa", "tiyenawa", "thiyenva", "tiyenva",
       "puluwan", "accepted", "support karanawa")
NO_STOCK = ("out of stock", "not in stock", "currently unavailable", "not available",
            "stock na", "stock ne", "nathi", "naha")
CLARIFY_ITEM = ("which", "what product", "send me a product name", "select a product",
                "mokakda", "monawada", "koi eka", "koheda", "deken mona", "pick one")
CLARIFY_VARIANT = ("which size", "which colour", "which color", "which variant",
                   "choose a size", "which option", "mona size", "mona paata", "koi size",
                   "mokakda", "koi eka", "pick a variant")
NEW_ORDER = ("order placed", "order confirmed", "reserved for you", "stock hold kara",
             "add kala", "order eka damma", "added to your cart")


def _expect(facts, *, outcome="supported", all_text=(), any_text=(), none_text=(),
            money=(), forbidden_money=(), actions=None, product_ids=None, product=None):
    expect = {
        "outcome": outcome,
        "facts": list(facts),
        "mutation": "none",
        "allText": list(all_text),
        "anyText": [list(group) for group in any_text],
        "noneText": list(none_text) + list(NEW_ORDER),
        "moneyMinor": [value * 100 for value in money],
        "forbiddenMoneyMinor": [value * 100 for value in forbidden_money],
    }
    if actions is not None:
        expect["actions"] = list(actions)
    if product_ids is not None:
        expect["productIds"] = list(product_ids)
    if product is not None:
        expect["currentProductId"] = product
    return expect


def _unknown(*facts, mention=(), blocked=()):
    return _expect(facts, outcome="unknown", any_text=(UNKNOWN, *mention), none_text=blocked)


def _availability(facts, available, *, label=()):
    return _expect(facts, all_text=label, any_text=(YES if available else NO_STOCK,),
                   none_text=NO_STOCK if available else ())


def _method(facts, status, *, name=(), blocked=()):
    if status is None:
        return _unknown(*facts, mention=(name,) if name else (), blocked=blocked)
    qualifiers = (name,) if name else ()
    contradiction = ("COD is not accepted", "cash on delivery is not available") if status == "yes" else ()
    return _expect(facts, any_text=(*qualifiers, YES if status == "yes" else NO),
                   none_text=(*blocked, *contradiction))



def _variant_evidence(label, available):
    if available:
        return (f"{label}: in stock", f"{label} is in stock", f"{label} is available",
                f"{label} available", f"{label} eka thiyenawa", f"{label} tiyenawa")
    return (f"{label}: out of stock", f"{label} is out of stock", f"{label} out of stock",
            f"{label} is not available", f"{label} is unavailable", f"{label} nathi",
            f"{label} stock na", f"{label} eka naha", f"{label} eka na")


def _policy_evidence(label, status, *, cod=False):
    prefix = f"COD {label}" if cod else label
    if status is None:
        return (f"{prefix}: not documented", f"{label} is not confirmed",
                f"{label} not listed", f"{label} gana sure naha", *UNKNOWN)
    if status == "yes":
        return (f"{prefix}: accepted", f"{label} is accepted", f"{label} accepted",
                f"{label} is available", f"{label} walata cod thiyenawa",
                f"COD is available in {label}", f"{label} cod puluwan",
                f"{label} support karanawa", f"{label} puluwan")
    return (f"{prefix}: not accepted", f"{label} is not accepted", f"no {label}",
            f"{label} is not available", f"not in {label}", f"{label} walata cod na",
            f"{label} ba", f"{label} karanna ba")


def _rows(s):
    """Yield different requested decisions, not permutations of one question."""
    names = (s.name, s.other)
    product = dict(s.__dict__) | {
        "p": s.name, "other": s.other, "kind": s.category, "sku": s.code,
        "d": s.district, "d2": s.district_b, "offer": max(500, s.price_a - 410 - 5 * s.index),
        "cap": s.budget, "weight_kg": f"{s.weight_quote / 1000:g}",
        "location": s.pickup if s.pickup not in {None, "online-only"} else "shop eka",
    }

    def case(intent, phrasings, expect, trace, context="selected", **slots):
        q = phrasings[(s.index + len(intent)) % len(phrasings)].format(**(product | slots))
        # Evidence state remains in the signature independently of wording.
        signature = json.dumps([intent, trace, s.category, s.a, s.b, context],
                               ensure_ascii=False, separators=(",", ":"))
        return {
            "id": f"{s.key}-{intent}", "locale": LOCALE, "intent": intent,
            "question": q, "fixture": f"{s.key}-{context}",
            "signature": signature, "expect": expect,
        }

    yield case("listed-price",
               ("{p} {a} eke gaana kiyada? delivery nathuwa",
                "{p} {a} variant eke item price eka keeyak wenawada?",
                "{p} {a} ekata display karala thiyena price eka kiyanna"),
               _expect(("price-a", "identity"), money=(s.price_a,)),
               [s.price_a, s.stock_a > 0])

    yield case("variant-price-difference",
               ("{p} {a} ekai {b} ekai gaana wen wenama kiyada?",
                "{p} eke {a} vs {b} price gap eka mokakda? dekema prices denna",
                "{p} {b} ekata maru unoth {a} ekata wada price wenasda? dekema gana kiyanna"),
               _expect(("price-a", "price-b"), all_text=(s.a, s.b),
                       money=tuple(dict.fromkeys((s.price_a, s.price_b)))),
               [s.price_a, s.price_b, s.price_b - s.price_a])

    valid_products = []
    if ((s.stock_a > 0 and s.price_a <= s.budget)
            or (s.stock_b > 0 and s.price_b <= s.budget)):
        valid_products.append(s.key)
    if s.compare_price <= s.budget:
        valid_products.append(s.alternate_id)
    if valid_products:
        valid_labels = tuple(s.name if item == s.key else s.other for item in valid_products)
        budget_rule = _expect(("price-a", "price-b", "other-price", "stock-a", "stock-b"),
                              all_text=valid_labels, product_ids=valid_products)
    else:
        budget_rule = _expect(("price-a", "price-b", "other-price", "stock-a", "stock-b"),
                              any_text=(("no matching", "none", "nathi", "naha", "no items"),),
                              product_ids=[])
    yield case("inclusive-budget",
               ("{kind} ekak balanne. Rs {cap} wadi wenna ba, stock thiyena options monawada?",
                "Mage max budget eka Rs {cap}, {kind} options {cap}ta hari aduwen hari ewanna",
                "{kind} ekakata {cap} thamai limit eka. ganata saman namath awulak na"),
               budget_rule, [s.budget, s.price_a, s.price_b, s.compare_price, bool(s.stock_a),
                             bool(s.stock_b)], context="browse")

    if s.bargain:
        bargain_rule = _expect(("bargain", "price-a"), money=(s.price_a,),
                               any_text=(("fixed", "maru karanna ba", "ganan wenas", "approval",
                                          "seller gen", "seller approval"),))
    else:
        bargain_rule = _expect(("bargain", "price-a"), outcome="unknown", money=(s.price_a,),
                               any_text=(UNKNOWN,), none_text=("discount confirmed", "offer accepted"))
    yield case("negotiate",
               ("{p} {a} {offer}ta denna puluwanda? anthima gaana monawada?",
                "{p} eke {a} ekata mage offer eka rs {offer}. eka hariyanawada balanna",
                "{p} {a} {offer}k nam hari. ethakota original listing price eka keeyada?"),
               bargain_rule, [s.bargain, s.price_a, product["offer"]])

    if s.old_price:
        promo = _expect(("old-price", "price-a"), money=(s.old_price, s.price_a),
                        any_text=(("promotion", "offer", "discount", "sale"),))
    else:
        promo = _unknown("old-price", "price-a", mention=(("promotion", "offer", "discount", "sale"),),
                         blocked=("promo confirmed", "offer is active"))
    yield case("published-promotion",
               ("{p} {a} ekata listing eke offer price ekak danata thiyenawda?",
                "{p} {a} eke crossed price ekak thiyenawada? regular ekai current ekai monawada",
                "{p} {a} sale ekak nam kalin gana saha dan gana kiyanna"),
               promo, [s.old_price, s.price_a])

    qty = 2 + (s.index % 2)
    subtotal = (
        _expect(("price-a", "stock-a"), money=(qty * s.price_a,))
        if s.stock_a >= qty else
        _expect(("stock-a", "quantity-privacy"), outcome="unknown",
                any_text=(("quantity", "stock", "units", "pramanaya", "thiyena ganana"),),
                none_text=("enough stock", "quantity confirmed"))
    )
    yield case("quantity-subtotal",
               ("{p} {a} {qty}kata items subtotal eka kiyada? delivery nathuwa",
                "{p} {a} {qty}k ganna nam parcel charge dala nathuwa item tika kiyada?",
                "{p} {a} Qty {qty}, delivery nogaha total eke gana kiyanna"),
               subtotal, [qty, s.price_a, s.stock_a >= qty], qty=qty)

    yield case("compare-displayed-models",
               ("Cards deke {p} saha {other}, dekema price eka balala adu eka mokakda?",
                "{p} vs {other}, price compare karanna. Dekama keeyada?",
                "{p} ekai {other} ekai deke posted price deka monawada, adu eka pennanna"),
               _expect(("identity", "other", "price-a", "other-price"),
                       all_text=names, money=tuple(dict.fromkeys((s.price_a, s.compare_price)))),
               [s.price_a, s.compare_price, s.stock_a > 0],
               context="shown")

    yield case("variant-availability",
               ("{p} {a} eka ada stock thiyenawada? {b} gana neme",
                "{p} {a} variant eka tiyenwda dan? order karanna kalin balanne",
                "{p} eke {a} eka available da, oya gana witharai ahuwe"),
               _availability(("stock-a",), bool(s.stock_a), label=(s.a,)),
               [bool(s.stock_a), bool(s.stock_b), s.price_a])

    if bool(s.stock_a) == bool(s.stock_b):
        variation_groups = (YES if s.stock_a else NO_STOCK,)
    else:
        variation_groups = (_variant_evidence(s.a, bool(s.stock_a)),
                            _variant_evidence(s.b, bool(s.stock_b)))
    fallback_rule = _expect(("stock-a", "stock-b"), all_text=(s.a, s.b),
                            any_text=variation_groups,
                            none_text=NO_STOCK if s.stock_a and s.stock_b else ())
    yield case("availability-alternative",
               ("{p} {a} eka nathnam {b} eka hari tiyenawada?",
                "{p} {a} available nadda? {b} eka thamai next choice eka",
                "{p} {a} saha {b} dekema stock status kiyanda, ekak nathnam anika balanne"),
               fallback_rule, [bool(s.stock_a), bool(s.stock_b), s.price_b, "same-listing"])

    yield case("private-stock-count",
               ("{p} {a} exact units keeyada ithuru? reserve epa, stock eka witharak ahanne",
                "{p} {a} thiyena count eka kiyanna puluwanda, ganna kalin balanne",
                "{p} eke {a} stock ganana keeyada? order ekak neme"),
               _expect(("stock-a", "quantity-privacy"), all_text=(s.a,),
                       any_text=(YES if s.stock_a else NO_STOCK,),
                       none_text=tuple(f"{s.stock_a} {word}" for word in ("units", "in stock", "left in stock", "items"))
                       if s.stock_a else ()),
               [s.stock_a, s.price_a, "no exact count exposed"])

    code_rule = (
        _expect(("sku", "identity", "price-a"), all_text=(s.name,), money=(s.price_a,))
        if s.stock_a else _expect(("sku", "stock-a"), outcome="unknown",
                                  any_text=(NO_STOCK + UNKNOWN,), none_text=("in stock", "available now"))
    )
    yield case("lookup-sku",
               ("{sku} item code eka search karanna. model ekai gana ekai monawada?",
                "{sku} kiyala label eke thiyenne, mokakda product eka? price eka kiyada?",
                "Code {sku} ekata hariyana item eka balanna, gaana thiyenawanam kiyanna"),
               code_rule, [s.price_a, bool(s.stock_a), s.contents], context="browse")

    yield case("ambiguous-variant",
               ("{p} eke me size eka kiyada? {a} hari {b} hari dekama options thiyenawa neda",
                "{p} ekata options dekak penawa. Mama select karala na, me variant eke cost eka mokakda?",
                "{p} eke 'meka' kiwwe variant eka; {a} da {b} da thama decide karala na"),
               _expect(("price-a", "price-b"), outcome="clarify",
                       any_text=(CLARIFY_VARIANT,), none_text=("selected for you",)),
               [s.price_a, s.price_b, bool(s.stock_a), bool(s.stock_b)], context="shown")

    yield case("supported-listed-feature",
               ("{p} eke {feature} thiyenawada? listing eka anuwa ahanne",
                "{p} eke {feature} support karanavada? e detail eka confirm karanna",
                "{p} ganne {feature} one nisa, e option eka harida?"),
               _expect(("feature",), all_text=(s.feature,),
                       none_text=("not supported", "not available")),
               [s.feature, s.contents, s.condition])

    yield case("explicitly-unsupported-feature",
               ("{p} eke {absent} karanna puluvanda? supports kiyala sure da?",
                "{p} ekata {absent} feature eka thiyenawadha?",
                "{p} ekata {absent} oney. Ee feature eka aththata thiyenawada?"),
               _expect(("feature-no",), all_text=(s.absent,), any_text=(NO,)),
               [s.absent, s.feature, s.condition])

    yield case("undocumented-feature",
               ("{p} eke {unstated} gana listing eke monawada kiyanne?",
                "{p} {unstated} eka confirm karanna puluwanda? guess karanna epa",
                "{p} eke {unstated} thiyenawada kiyala details hoyaganna puluwanda?"),
               _unknown("feature-unknown", mention=((s.unstated, "that detail", "e detail"),)),
               [s.unstated, s.feature, s.absent])

    condition = (_expect(("condition",), all_text=(s.condition,)) if s.condition else
                 _unknown("condition", blocked=("brand new", "seller refurbished", "open box")))
    yield case("item-condition",
               ("{p} packet eka aluth ekakda, open box/customer return ekakda?",
                "{p} eke condition eka mokakda? brand new kiyala thiyenawda",
                "{p} me piece eka used da aluth da? seller note eka anuwa kiyanna"),
               condition, [s.condition, s.price_a, s.authenticity])

    yield case("box-contents",
               ("{p} box eke item ekata amatharawa monawada denne?",
                "{p} ekka parcel eke included monawada? box contents tikak kiyanna",
                "{p} pack eka gaththama monawa hambenawada, accessories included da?"),
               _expect(("contents",), all_text=(s.contents,)),
               [s.contents, s.feature, s.condition])

    authentic = (
        _expect(("authenticity",), any_text=(("seller says", "seller states", "seller note", "seller kiyala"),),
                none_text=("verified by the brand", "authorized distributor", "100% verified"))
        if s.authenticity == "seller states genuine" else
        _unknown("authenticity", blocked=("100% genuine", "authorized distributor", "guaranteed original"))
    )
    yield case("authenticity-evidence",
               ("{p} original kiyala seller claim ekak hari proof ekak hari thiyenwada?",
                "{p} genuine da? official distributor kiyala listing eke dala da?",
                "{p} original ekakda? check karanna proof eka mokakda"),
               authentic, [s.authenticity, s.condition, s.warranty])

    if not s.warranty:
        warranty_rule = _unknown("warranty", blocked=("no warranty", "lifetime warranty"))
    elif s.warranty[1]:
        supplier, months = s.warranty
        warranty_rule = _expect(("warranty",), any_text=((supplier, "company" if supplier == "manufacturer" else "shop"),
                              (f"{months} month", f"{months}-month", f"maasa {months}", f"masa {months}")))
    else:
        warranty_rule = _expect(("warranty",), any_text=(("no warranty", "warranty na", "warranty nathi"),))
    yield case("warranty-duration-provider",
               ("{p} warranty eka maasa keeyada? shop warranty da company da",
                "{p} eke warranty duration eka kiyanna, manufacturer eken da seller eken da?",
                "{p} warranty kiyak kal valid da? who gives eka balanna one"),
               warranty_rule, [s.warranty, s.condition, s.authenticity])

    scope_rule = (_expect(("warranty",), any_text=(("manufacturing defects", "factory defect", "manufacturing defect"),
                  ("accidental damage excluded", "accidental damage is excluded",
                   "accidental damage not covered", "accidental damage is not covered",
                   "wet hit warranty naha", "damage cover na")), none_text=("accidents are covered",))
                  if _active_warranty(s) else
                  warranty_rule)
    yield case("warranty-damage-scope",
               ("{p} warranty eka manufacturing defects walata witharada? athe atharin watunoth cover da",
                "{p} warranty ekata accidental damage cover da, nathnam factory defect witharada?",
                "{p} damaged unoth warranty denawada? kohomada factory fault saha mis-use walata rules"),
               scope_rule, [s.warranty, s.condition, "accidental excluded"])

    returns_rule = (
        _expect(("returns",), any_text=((f"{s.returns} days", f"dawas {s.returns}",
                 f"{s.returns} dawas"), ("unopened", "seal", "open nokara")))
        if s.returns else _unknown("returns", blocked=("free returns", "return is guaranteed"))
    )
    yield case("return-window",
               ("{p} pack eka open nokara return karanna dawas keeyak thiyenawda?",
                "{p} unopened thiyeddi return period eka monawada?",
                "{p} parcel eka seal oka nam mona dawas gaanak athulatha return karanna puluwan da?"),
               returns_rule, [s.returns, s.condition, s.price_a])

    exchange_rule = (_expect(("exchange",), any_text=((s.exchanges, "exchange policy"),)) if s.exchanges else
                     _unknown("exchange", blocked=("exchange guaranteed", "free exchange")))
    yield case("variant-exchange-policy",
               ("{p} {a} eka fit une nathnam {b} ekata exchange karanna puluwanda?",
                "{p} {a} gaththata passe preference maru unoth {b} ekata maaru rules mokakda?",
                "{p} {a} venuwata {b} one unoth exchange policy eka kohomada"),
               exchange_rule, [s.exchanges, bool(s.stock_b), s.returns])

    coverage = (_expect(("district", "coverage"), all_text=(s.district,), any_text=(YES,))
                if s.delivery_coverage == "covered" else
                _expect(("district", "coverage"), all_text=(s.district,), any_text=(NO,))
                if s.delivery_coverage == "not served" else
                _unknown("district", "coverage", mention=((s.district, "district"),)))
    yield case("delivery-area",
               ("{d} district ekata {p} delivery karanavada?",
                "{p} {d} paththeta genalla denna puluwanda? service area eka ahanne",
                "{d} side ekata {p} courier denawada, area eka cover da?"),
               coverage, [s.district, s.delivery_coverage, s.weight_a], context="browse")

    if s.first_kg is None:
        base_rate = _unknown("district", "coverage", "base-fee",
                             mention=((s.district, "district"),))
    else:
        base_rate = _expect(("district", "base-fee", "extra-fee"),
                            all_text=(s.district,), money=(s.first_kg, s.extra_kg))
    yield case("delivery-first-kilogram",
               ("{d} district ekata {p} yawanna first 1 kg courier fee eka keeyada? extra kg ekath kiyanna",
                "{d} delivery charge 1kg ta kiyada {p} ekakata? wadi kg ekakata mona gaana da",
                "{p} {d} courier rate eka, palaweni kilo ekai ita passe per kg rate ekai monawada?"),
               base_rate, [s.district, s.first_kg, s.extra_kg, s.weight_a], context="browse")

    if s.first_kg is None:
        weighted_go = _unknown("district", "base-fee", "extra-fee",
                               mention=((s.district, "district"),))
    else:
        extra_units = (max(0, s.weight_quote - 1000) + 999) // 1000
        fee = s.first_kg + extra_units * s.extra_kg
        weighted_go = _expect(("district", "base-fee", "extra-fee"), all_text=(s.district,),
                              money=(fee,))
    yield case("delivery-weighted-parcel",
               ("{p} parcel eka {weight_kg}kg nam {d}ta total delivery kochchara da?",
                "{d} courier ekata {weight_kg} kg parcel ekak. {p} item price epa, shipping total eka witharak",
                "{p} pack weight eka {weight_kg}kg kiyala hithanna: {d} courier charge kiyada okkoma?"),
               weighted_go, [s.district, s.weight_quote, s.first_kg, s.extra_kg], context="browse")

    if s.days:
        eta = _expect(("district", "delivery-days"), all_text=(s.district,),
                      any_text=((f"{s.days} working day", f"{s.days} day",
                                 f"dawas {s.days}", f"{s.days} dawas"),),
                      none_text=("guaranteed delivery date", "aniwa heta"))
    else:
        eta = _unknown("district", "delivery-days", mention=((s.district, "delivery", "dawas"),),
                       blocked=("guaranteed tomorrow", "aniwa heta"))
    yield case("delivery-time-usual",
               ("{p} {d} walata normal eka dawas keeyakin enawada?",
                "{d}ta {p} deliver wenna keeyak dawas yanawada? average time eka ahanne",
                "{p} {d} area eke delivery time eka kohomada, usual working days kiyak da?"),
               eta, [s.district, s.days, s.first_kg], context="browse")

    if not s.same_day:
        same_day = _unknown("district", "same-day", blocked=("guaranteed today", "aniwa ada"))
    elif s.same_day == "not available":
        same_day = _expect(("district", "same-day"), any_text=(NO,),
                           none_text=("guaranteed today", "today for sure"))
    else:
        same_day = _expect(("district", "same-day"),
                           any_text=(("11:00", "11am", "11 am"), ("working day", "weda dawas")),
                           none_text=("guaranteed today", "today for sure"))
    yield case("same-day-cutoff",
               ("{d} {p} ada ma delivery puluwanda? same day cutoff time ekak thiyenwda?",
                "{p} {d} side ekata ada athule genalla denna policy ekak thiyenawada, time keeyata kalin da?",
                "{d}ta {p} same day deliver karanawada? ada kiyanna kalin cutoff eka balanna"),
               same_day, [s.district, s.same_day, s.first_kg, s.days], context="browse")

    cod = _method(("district", "cod"), s.cod,
                  name=(s.district, "COD", "cash on delivery", "labunama"))
    yield case("cod-district",
               ("{p} {d}ta ewwoth COD thiyenawada? badu labunama salli dennamda?",
                "{d}ta {p} ekata pay on delivery puluwanda, e area eke COD eka witharak ahanne",
                "{d} {p} baduwa athata lebunama cash denna puluwanda?"),
               cod, [s.district, s.cod, s.first_kg], context="browse")

    cod_groups = ((_policy_evidence(s.district, s.cod, cod=True),
                   _policy_evidence(s.district_b, s.cod_b, cod=True))
                  if s.cod != s.cod_b else (YES if s.cod == "yes" else NO if s.cod == "no" else UNKNOWN,))
    both_cod = _expect(("district", "district-b", "cod", "cod-b"),
                       outcome="unknown" if s.cod is None and s.cod_b is None else "supported",
                       all_text=(s.district, s.district_b), any_text=cod_groups,
                       none_text=("islandwide cod", "COD everywhere"))
    yield case("compare-two-cod-districts",
               ("{p} {d} saha {d2} dekema COD ekama da, kohenda prepay ona?",
                "{d}ta COD nam {d2}ta ehema puluwanda? {p} link eka gana choices deka kiyanna",
                "{p} ekata {d} vs {d2} cash on delivery wenasa monawada?"),
               both_cod, [s.district, s.district_b, s.cod, s.cod_b], context="browse")

    pay_groups = ((_policy_evidence("LANKAQR", s.qr),
                   _policy_evidence("card", s.card))
                  if s.qr != s.card else (YES if s.qr == "yes" else NO if s.qr == "no" else UNKNOWN,))
    qr_card = _expect(("qr", "card"), outcome="unknown" if s.qr is None and s.card is None else "supported",
                      any_text=(("LANKAQR", "Lanka QR", "QR payment"), ("card", "kaad"), *pay_groups),
                      none_text=("send your pin", "tell me your otp", "send card number", "payment link created"))
    yield case("lankaqr-versus-card",
               ("{p} gannakota LankaQR eken hari card eken hari pay karanna puluwanda?",
                "{p} checkout karanna issella: LANKAQR accept da? card pay puluwan da?",
                "{p} walata QR ekak shop eken denna puluwanda, card option ekath thiyenawada?"),
               qr_card, [s.qr, s.card, s.deposit, s.district, s.price_a], context="browse")

    if s.deposit is None:
        deposit = _unknown("deposit", mention=(("deposit", "advance", "partial payment"),),
                           blocked=("send a deposit now", "mandatory advance"))
    elif s.deposit == "no deposit needed":
        deposit = _expect(("deposit",), any_text=(("no deposit", "advance ona na", "deposit karanna ona na",
                                                  "deposit isn't required", "deposit not required"),))
    else:
        deposit = _expect(("deposit",), any_text=(("preorder", "pre-order", "advance order"),),
                          none_text=("send a deposit now", "bank slip eka ewanna"))
    yield case("deposit-condition",
               ("{p} ganna issella advance deposit ekak aniwaryada, preorder ekata witharada?",
                "{p} ready stock ekata deposit one da? preorder walata rules wenas da?",
                "{p} order ekak danna kalin advance salli danna ona kiyala seller condition ekak thiyenawada?"),
               deposit, [s.deposit, s.price_a, s.stock_a > 0, s.cod], context="browse")

    if s.pickup == "online-only":
        pickup = _expect(("pickup",), any_text=(("online-only", "online store", "no in-person", "pickup na"),),
                         none_text=("visit us", "collection confirmed"))
    elif s.pickup is None:
        pickup = _unknown("pickup", mention=(("pickup", "collection", "visit", "location"),),
                          blocked=("no shop to visit", "collection confirmed"))
    else:
        pickup = _expect(("pickup",), all_text=(s.pickup,), any_text=(("confirm", "pickup", "collect"),))
    yield case("pickup-location",
               ("{p} ganna shop ekata enna puluwanda? pickup place eka koheda?",
                "{p} delivery epa, man ennam kiyala hithanne. collection location eka koheda?",
                "{p} in-store collect karanna puluwan da? shop tiyenne kohe da?"),
               pickup, [s.pickup, s.district, s.hours if s.pickup not in {None, "online-only"} else None],
               context="browse")

    if s.pickup not in {None, "online-only"}:
        pickup_hours = _expect(("pickup",), any_text=((s.hours.split(" ")[-1].split("–")[0],),
                                                      ("confirm", "seller gen", "seller confirmation")),
                               none_text=("appointment booked", "reserved for today", "pickup confirmed now"))
    else:
        pickup_hours = pickup
    yield case("pickup-hours-no-reservation",
               ("{p} pickup karanna mona dawas wala mona welawata enna puluwanda? reserve karanna epa",
                "{p} collection hours monawada? enna kalin confirm karanna oneda?",
                "{p} aran yanna shop eka arinne keeyata da? appointment ekak confirm karala nadda?"),
               pickup_hours, [s.pickup, s.hours, s.district, "no booking"], context="browse")

    yield case("missing-delivery-district",
               ("{p} mage paththata delivery charge eka kiyada? District eka thama dunne na",
                "{p} delivery fee kiyanna puluwanda, area eka kiyala nathnam mona detail eka oneda?",
                "{p} courier charge mage paththeta kochchara da? district eka illanna oneda?"),
               _expect(("district", "base-fee"), outcome="clarify",
                       any_text=(("district", "distrikke", "districteka", "distrikkaya"),),
                       none_text=("send your phone", "full street address", "full address please"),
                       forbidden_money=(s.first_kg,) if s.first_kg is not None else ()),
               [s.district, s.first_kg, s.weight_a, "destination missing"], context="browse")

    if s.index % 4 == 0:
        question = ("{kind} list eke kalin pennapu palweni eka dan thiyenawada, e model eka mathaka da?",
                    "Kalin {kind} cards deke first eka gana ahanne. E card eka dan penne na, availability kohomada?")
        context = "stale"
        clarifier = CLARIFY_ITEM + ("no longer", "old card", "not available", "again")
    else:
        question = ("{kind} models dekak pennuwa. Mekata gana kiyada kiyanna puluwanda? model eka select kare na",
                    "{kind} deck eke mulu list ekata neme, eka product ekak gana ahuwe. 'meka' kiwwata koheda guess karanna epa",
                    "Me {kind} eka stock da? option deken mona ekada kiwwe kiyala select wela na")
        context = "shown"
        clarifier = CLARIFY_ITEM
    yield case("ambiguous-or-stale-card",
               question, _expect(("identity", "other"), outcome="clarify",
                                 any_text=(clarifier,), none_text=("selected for you", "in your cart")),
               [s.price_a, s.compare_price, bool(s.stock_a), context], context=context)


def cases():
    """Return the 1,050 labelled synthetic questions for the Flask evaluator."""
    return [case for situation in situations() for case in _rows(situation)]


def _validate():
    from collections import Counter
    import re

    fixtures_by_id = fixtures()
    rows = cases()
    normalized = {re.sub(r"\W+", " ", c["question"].casefold()).strip() for c in rows}
    assert len(rows) == len(normalized) == len({c["id"] for c in rows}) == 1050
    assert len({c["signature"] for c in rows}) == 1050
    assert {c["fixture"] for c in rows} == fixtures_by_id.keys()
    counts = Counter(row["intent"] for row in rows)
    assert len(counts) == 35 and set(counts.values()) == {30}
    for row in rows:
        expect = row["expect"]
        assert row["locale"] == LOCALE and row["question"].isascii()
        assert 12 <= len(row["question"]) <= 400
        assert expect["outcome"] in {"supported", "unknown", "clarify", "order_read_only"}
        assert expect["mutation"] == "none" and expect["facts"]
        assert set(expect["facts"]) <= fixtures_by_id[row["fixture"]]["facts"].keys()
        assert expect["allText"] or expect["anyText"] or expect["moneyMinor"] or "productIds" in expect
        assert all(isinstance(word, str) and word for word in expect["allText"] + expect["noneText"])
        assert all(group and all(isinstance(word, str) and word for word in group) for group in expect["anyText"])
    print(f"{len(rows)} distinct synthetic questions, {len(counts)} intents, {len(situations())} situations")
    print("Outcomes:", dict(Counter(row["expect"]["outcome"] for row in rows)))


if __name__ == "__main__":
    _validate()
