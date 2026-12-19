"""A checkout-free estimate for one exact item option, district and parcel."""

from dataclasses import dataclass
import re
import unicodedata

from app.services.courier_service import DISTRICT_ALIASES, DISTRICT_NAMES, DISTRICT_SLUGS, normalize_district
from app.services.numbers import MAX_INTEGER
from app.services.shopping_item_money import catalogue_price_currency, listing_row_currency_matches
from app.services.shopping_parcel_estimate import parcel_fee_label


# This is the scope of the estimate, not the seller's or courier's weight limit.
# Large/split shipments need a separate quote; the calculator only prices one parcel.
_MAX_PARCEL_GRAMS = 3000
_ENGLISH_PRICE_AND_DELIVERY = re.compile(
    r"^(?:how much(?: (?:is|are|for))?|what(?:'s| is) (?:the )?(?:total )?(?:price|cost)(?: (?:for|of))?"
    r"|(?:the )?total (?:price|cost) (?:for|of))\s+(?P<subject>.{1,170}?)\s*,?\s+"
    r"(?:including|inclusive of|with)\s+(?:the\s+)?(?:delivery|shipping)(?:\s+(?:fees?|charges?))?"
    r"(?:\s+to\s+(?P<district>.{1,90}))?$",
    re.I,
)
# These are positive total-price forms, not permissive matches for any text
# mentioning an item and a delivery keyword.
_LOCAL_PRICE_AND_DELIVERY = {
    "si": re.compile(
        r"(?P<district>.{1,90}?)(?:\s+වලට|ට)\s+(?:ඩිලිවරි|ඩෙලිවරි|delivery)\s+එක්ක\s+"
        r"(?P<subject>.{1,170}?)(?:\s+(?:එකේ|මේකේ))?\s+මුළු\s+(?:මිල|මුදල)\s+(?:කීයද|කොච්චරද)",
        re.I,
    ),
    "si-Latn": re.compile(
        r"(?P<district>.{1,90}?)\s+(?:walata|ta)\s+delivery\s+ekka\s+"
        r"(?P<subject>.{1,170}?)(?:\s+eke)?\s+(?:mulu\s+(?:mila|gana)|total)\s+(?:kiyada|keeyada)",
        re.I,
    ),
    "ta": re.compile(
        r"(?P<district>.{1,90}?)(?:\s+க்கு|க்கு)\s+(?:டெலிவரியுடன்|கூரியருடன்)\s+"
        r"(?P<subject>.{1,170}?)\s+மொத்த\s+(?:விலை|தொகை)\s+(?:எவ்வளவு|என்ன)",
        re.I,
    ),
}
_DISTRICT_LABELS = {english: {"si": sinhala, "ta": tamil} for english, sinhala, tamil in DISTRICT_NAMES}
_OTHER_REQUEST = re.compile(
    r"\b(?:budget|under|below|less than|no more than|at most|up to|maximum|within|cheapest|compare|"
    r"order|checkout|add to cart|pay|bank transfer|COD|cash on delivery|refund|return|tracking|pickup|pick up|"
    r"voucher|coupon|discount|offer|promotion|free|threshold|minimum spend|parcel|packed|kg|kilograms?|"
    r"split shipment|in USD|in EUR|exchange rate)\b|\b(?:not|excluding|without)\s*$|[€$₤]",
    re.I,
)
_SHIPPING_SUBJECT = re.compile(r"\b(?:delivery|shipping|courier|postage)\b", re.I)
_COUNT = r"(?P<count>[+−-]?(?:[0-9]+(?:[.,][0-9]+)*|[.,][0-9]+))"
_QUANTITY_BEFORE = re.compile(rf"^{_COUNT}\s*(?:[x×]\s*|\s+(?:units?\s+(?:of\s+)?)?)(?P<item>.+)$", re.I)
_QUANTITY_AFTER = re.compile(rf"^(?P<item>.+?)\s+(?:qty\s*[:=]?\s*{_COUNT}|{_COUNT.replace('count', 'units')}\s+units?)$", re.I)
_UNCONDITIONAL_AREA = re.compile(
    r"(?:(?:we )?(?:deliver|ship) (?:islandwide|to all (?:25 )?districts)|"
    r"(?:islandwide delivery|delivery (?:is )?available islandwide))(?:[.!])?",
    re.I,
)
_PLAIN_TIMING = re.compile(
    r"(?:(?:delivery (?:usually )?takes |delivery in )?[0-9]{1,2}(?:\s*[-–]\s*[0-9]{1,2})?\s+"
    r"(?:working |business )?days?)(?:[.!])?",
    re.I,
)
_CATALOGUE_FREIGHT = re.compile(
    r"\b(?:shipping|courier|postage|deliver(?:y|ies|ed|s)?|parcels?|oversiz(?:e|ed)|freight)\b|"
    r"ඩිලිවරි|ඩෙලිවරි|බෙදාහැරීම|කුරියර්|டெலிவரி|கூரியர்",
    re.I,
)


@dataclass(frozen=True)
class DeliveredEstimateRequest:
    subject: str
    district: str | None
    locale: str | None = None


def delivered_estimate_request(message):
    """Recognize a positive product-price question, never a rate or offer question."""
    text = " ".join(unicodedata.normalize("NFC", message).split()).rstrip(" ?!？.")
    if len(text) > 290 or _OTHER_REQUEST.search(text):
        return None
    locale = None
    match = _ENGLISH_PRICE_AND_DELIVERY.fullmatch(text)
    if not match:
        for candidate, pattern in _LOCAL_PRICE_AND_DELIVERY.items():
            if match := pattern.fullmatch(text):
                locale = candidate
                break
        else:
            return None
    subject = match["subject"].strip(" ,")
    shipping_subject = re.sub(r"\bpower delivery\b", " ", subject, flags=re.I)
    if (_SHIPPING_SUBJECT.search(shipping_subject)
            or re.search(r"\b(?:not|except|excluding|without|or|and)\b", subject, re.I)):
        return None
    wanted = (match["district"] or "").strip(" ,")
    # normalize_district eventually uses an ASCII slug, which can silently
    # drop the second district in mixed-script text. Only its exact alias or
    # a fully Latin district spelling may reach that normalization.
    district = (
        normalize_district(wanted)
        if wanted.casefold() in DISTRICT_ALIASES or re.fullmatch(r"[A-Za-z]+(?:[ -][A-Za-z]+)*", wanted)
        else None
    )
    return DeliveredEstimateRequest(subject, district if district in DISTRICT_SLUGS else None, locale)


def checkout_free_estimate_draft(draft):
    # The ordinary public fee/timing route remembers a district for checkout.
    # Permit exactly that empty-address shape, but never read its district as
    # the new estimate's destination or mistake customer checkout for browsing.
    if draft is None or draft == {}:
        return True
    if (not isinstance(draft, dict) or set(draft) != {"address", "deliveryQuestion"}
            or draft["deliveryQuestion"] not in ("fee", "time")):
        return False
    address = draft["address"]
    blank_fields = {"line1", "line2", "city", "postalCode"}
    return (
        isinstance(address, dict) and set(address) == (blank_fields | {"district"})
        and all(address[field] == "" for field in blank_fields)
        and isinstance(address["district"], str) and address["district"] in DISTRICT_SLUGS.values()
    )


def _key(value):
    return " ".join(unicodedata.normalize("NFC", value).casefold().split()) if isinstance(value, str) else ""


def _exact_option(subject, products):
    target = _key(subject)
    terms = {target, target.removeprefix("the ")}
    matches = {}
    matched_listing_only = False
    for product in products:
        variants = product.get("variants") or []
        labels = {_key(product.get("name")), _key(product.get("shortCode"))} - {""}
        if labels & terms:
            # Eligible only for a declared unsized listing with a sole
            # unsized variant; a lone visible sized row is not the default.
            if len(variants) == 1 and not product.get("hasSizes") and not variants[0].get("size"):
                row = variants[0]
                matches[(product["id"], row.get("id"))] = product, row
            else:
                matched_listing_only = True
        for row in variants:
            sku, size = _key(row.get("sku")), _key(row.get("size"))
            selectors = ({f"sku {sku}"} if sku else set())
            for label in labels:
                if sku:
                    selectors.add(f"{label} sku {sku}")
                if size:
                    selectors.add(f"{label} size {size}")
            if selectors & terms:
                matches[(product["id"], row.get("id"))] = product, row
    if len(matches) == 1 and not matched_listing_only:
        return next(iter(matches.values())), False
    # Never let an explicit but undecided model/variant phrase become a count.
    return None, bool(matches or matched_listing_only)


def _target_and_quantity(subject, products, quantity_limit):
    picked, ambiguous = _exact_option(subject, products)
    if picked or ambiguous:
        return picked, 1 if picked else None, "item"
    # Match whole published names first: a model may itself start in a number.
    match = _QUANTITY_BEFORE.fullmatch(subject) or _QUANTITY_AFTER.fullmatch(subject)
    if not match:
        return None, None, "item"
    item = re.sub(r"\s+units?$", "", match["item"], flags=re.I)
    picked, _ambiguous = _exact_option(item, products)
    count = match.groupdict().get("count") or match.groupdict().get("units")
    if not re.fullmatch(r"[1-9][0-9]?", count or "") or int(count) > quantity_limit:
        return None, None, "quantity"
    return picked, int(count), "item"


def _straightforward_terms(business, product):
    policies = business.get("storefrontPolicyAnswers") or {}
    if not isinstance(policies, dict):
        return False
    if any(
        value and (not isinstance(value, str)
                   or re.search(r"delivery|shipping|courier|parcel|offer|discount|voucher", str(key), re.I)
                   or _CATALOGUE_FREIGHT.search(value))
        for key, value in policies.items() if key not in {"deliveryAreas", "deliveryTime"}
    ):
        return False
    areas, timing = policies.get("deliveryAreas"), policies.get("deliveryTime")
    if areas and not (isinstance(areas, str) and _UNCONDITIONAL_AREA.fullmatch(areas.strip())):
        return False
    if timing and not (isinstance(timing, str) and _PLAIN_TIMING.fullmatch(timing.strip())):
        return False
    faq = business.get("storefrontFaq") or ""
    if not isinstance(faq, str):
        return False
    # There is no structured way to resolve a freeform exclusion, offer or
    # split-fee rule against a destination. Only bare nationwide coverage and
    # timing statements are accepted; unknown seller terms fail closed.
    clauses = [part.strip() for part in re.split(r"\n+|(?<=[.!?])\s+", faq) if part.strip()]
    if any(not (_UNCONDITIONAL_AREA.fullmatch(part) or _PLAIN_TIMING.fullmatch(part)) for part in clauses):
        return False
    for field in ("description", "aiDescription"):
        text = product.get(field) or ""
        if not isinstance(text, str) or _CATALOGUE_FREIGHT.search(re.sub(r"\bpower delivery\b", " ", text, flags=re.I)):
            return False
    return True


_TEXT = {
    "en": {
        "item": "Which exact listed product and size or SKU should I use for the delivered estimate?",
        "district": "Which one Sri Lankan district should I use for the delivered estimate?",
        "quantity": "What whole number of units should I use for the delivered estimate?",
        "stock": "I can’t confirm availability for that quantity of the selected option, so I can’t give a delivered total.",
        "price": "I can’t verify an LKR item price for this option from the listing.",
        "weight": "I can’t confirm the packed weight needed for a single-parcel estimate.",
        "terms": "I can’t verify that the standard courier rate applies under the seller’s published terms.",
        "rate": "I don’t have a verified courier rate for that district and parcel.",
        "quote": "{count} × {item}\nItem subtotal: {items}\nCourier fee to {district}: {delivery}\nEstimated total: {total}\nOne parcel at the current listed rates, before offers. The checkout total may differ.",
    },
    "si": {
        "item": "Delivery ඇස්තමේන්තුවට ලැයිස්තුවේ තියෙන හරි භාණ්ඩයේ නම සහ size හෝ SKU එක කියන්න.",
        "district": "Delivery ඇස්තමේන්තුවට ශ්‍රී ලංකාවේ එක දිස්ත්‍රික්කයක් කියන්න.",
        "quantity": "Delivery ඇස්තමේන්තුවට භාණ්ඩ කීයක්ද? පූර්ණ සංඛ්‍යාවක් කියන්න.",
        "stock": "තෝරපු option එකෙන් ඒ ගණන තියෙනවද තහවුරු කරන්න බැහැ. ඒ නිසා මුළු මුදල කියන්න බැහැ.",
        "price": "මේ option එකට ලැයිස්තුගත LKR මිලක් තහවුරු කරන්න බැහැ.",
        "weight": "එක පාර්සලයකට ඇස්තමේන්තුවක් දෙන්න ඕන බර තහවුරු කරන්න බැහැ.",
        "terms": "කඩේ පළ කරපු කොන්දේසි අනුව සාමාන්‍ය courier ගාස්තුව අදාළද තහවුරු කරන්න බැහැ.",
        "rate": "ඒ දිස්ත්‍රික්කයට සහ පාර්සලයට තහවුරු කළ courier ගාස්තුවක් නැහැ.",
        "quote": "{count} × {item}\nභාණ්ඩ එකතුව: {items}\n{district} වෙත courier ගාස්තුව: {delivery}\nඇස්තමේන්තුගත මුළු මුදල: {total}\nදැනට ලැයිස්තුගත ගණන් අනුව එක පාර්සලයකටයි, offers ගණන් නොගෙන. Checkout එකේ ගණන වෙනස් වෙන්න පුළුවන්.",
    },
    "si-Latn": {
        "item": "Delivery estimate ekata list eke hari item eka saha size eka ho SKU eka kiyanna.",
        "district": "Delivery estimate ekata Lankawe eka district ekak kiyanna.",
        "quantity": "Delivery estimate ekata units kiyakda? Whole number ekak kiyanna.",
        "stock": "Thorapu option eken e ganana thiyenawada kiyala confirm karanna ba. E nisa delivered total ekak kiyanna ba.",
        "price": "Me option ekata list eke thiyena LKR price eka confirm karanna ba.",
        "weight": "Eka parcel ekakata estimate ekak denna ona bara confirm karanna ba.",
        "terms": "Kade publish karapu conditions anuwa normal courier rate eka apply wenawada confirm karanna ba.",
        "rate": "E district ekata me parcel eke courier rate eka verify karanna ba.",
        "quote": "{count} × {item}\nItems subtotal: {items}\n{district} walata courier fee: {delivery}\nEstimated total: {total}\nDan list karapu rates walin eka parcel ekakata, offers nathuwa. Checkout total eka wenas wenna puluwan.",
    },
    "ta": {
        "item": "டெலிவரி மதிப்பீட்டுக்கு பட்டியலிலுள்ள சரியான பொருளையும் அளவு அல்லது SKU-வையும் சொல்லுங்கள்.",
        "district": "டெலிவரி மதிப்பீட்டுக்கு இலங்கையில் ஒரு மாவட்டத்தைச் சொல்லுங்கள்.",
        "quantity": "டெலிவரி மதிப்பீட்டுக்கு எத்தனை பொருட்கள்? ஒரு முழு எண்ணைச் சொல்லுங்கள்.",
        "stock": "தேர்ந்தெடுத்த வகையில் அந்த எண்ணிக்கை இருப்பதை உறுதிப்படுத்த முடியவில்லை. அதனால் மொத்தத் தொகையைச் சொல்ல முடியாது.",
        "price": "இந்த வகைக்கான பட்டியலிடப்பட்ட LKR விலையை உறுதிப்படுத்த முடியவில்லை.",
        "weight": "ஒரே பார்சலுக்கான மதிப்பீட்டுக்குத் தேவையான எடையை உறுதிப்படுத்த முடியவில்லை.",
        "terms": "விற்பனையாளர் வெளியிட்ட நிபந்தனைகளின் கீழ் வழக்கமான கூரியர் கட்டணம் பொருந்துமா என உறுதிப்படுத்த முடியவில்லை.",
        "rate": "இந்த மாவட்டத்துக்கும் பார்சலுக்கும் உறுதிப்படுத்தப்பட்ட கூரியர் கட்டணம் கிடைக்கவில்லை.",
        "quote": "{count} × {item}\nபொருட்களின் தொகை: {items}\n{district} பகுதிக்கான கூரியர் கட்டணம்: {delivery}\nமதிப்பிடப்பட்ட மொத்தம்: {total}\nதற்போதைய பட்டியல் விலையில் ஒரு பார்சலுக்கு, சலுகைகள் சேர்க்காமல். Checkout மொத்தம் மாறலாம்.",
    },
}


def delivered_estimate_reply(request, catalogue, load_variant, courier_quote, *, quantity_limit, locale):
    """Use one validated listing and the same eligible tariff rule as checkout."""
    copy = _TEXT.get(locale, _TEXT["en"])
    if request.district is None:
        return copy["district"]
    target, count, fallback = _target_and_quantity(request.subject, catalogue["products"], quantity_limit)
    if target is None:
        return copy[fallback]
    product, row = target
    row_id = row.get("id")
    if (not isinstance(row_id, str) or not row_id or "/" in row_id or row_id in {".", ".."}
            or type(row.get("availableStock")) is not int or row["availableStock"] < count):
        return copy["stock"]
    # The public variant summary can omit the packed weight. Read only this
    # already identified option from the same tenant collection as checkout;
    # never substitute a product/default weight for a missing variant value.
    variant = load_variant(row_id)
    if (not variant or variant.get("status") != "active" or variant.get("productId") != product["id"]
            or _key(variant.get("size")) != _key(row.get("size")) or _key(variant.get("sku")) != _key(row.get("sku"))
            or type(variant.get("stockAvailable")) is not int or variant["stockAvailable"] < count):
        return copy["stock"]
    currency = catalogue_price_currency(catalogue["business"], product)
    price = variant.get("sellingPriceMinor")
    if (not listing_row_currency_matches(row, currency) or not listing_row_currency_matches(variant, currency)
            or type(price) is not int or type(row.get("sellingPriceMinor")) is not int
            or price != row["sellingPriceMinor"] or not 0 < price <= MAX_INTEGER // count):
        return copy["price"]
    weight = variant.get("weightGrams")
    if type(weight) is not int or not 0 < weight <= _MAX_PARCEL_GRAMS // count:
        return copy["weight"]
    if not _straightforward_terms(catalogue["business"], product):
        return copy["terms"]
    total_weight = count * weight
    try:
        quote = courier_quote(request.district, total_weight)
    except (ArithmeticError, TypeError, ValueError, AttributeError):
        return copy["rate"]
    if not quote:
        return copy["rate"]
    carrier = quote["courier"]
    rates = carrier.get("districtFirstKgPricesMinor", {})
    if not isinstance(rates, dict):
        return copy["rate"]
    first = rates.get(request.district, carrier.get("firstKgPriceMinor"))
    extra = carrier.get("extraKgPriceMinor")
    fee = quote.get("deliveryFeeMinor")
    subtotal = count * price
    if (type(first) is not int or not 0 <= first <= MAX_INTEGER
            or total_weight > 1000 and (type(extra) is not int or not 0 <= extra <= MAX_INTEGER)
            or type(fee) is not int or not 0 <= fee <= MAX_INTEGER - subtotal):
        # A configured zero is a fact; the calculator's missing-rate default isn't.
        return copy["rate"]
    item = product["name"]
    if row.get("size"):
        item += f" · {row['size']}"
    english = DISTRICT_SLUGS[request.district]
    district = _DISTRICT_LABELS[english].get(locale, english)
    return copy["quote"].format(count=count, item=item, district=district, items=parcel_fee_label(subtotal),
                                delivery=parcel_fee_label(fee), total=parcel_fee_label(subtotal + fee))
