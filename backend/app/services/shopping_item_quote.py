"""Read-only listing quotes when a buyer explicitly leaves shipping out."""
from dataclasses import dataclass
import re
import unicodedata

from app.services.shopping_clarification import listing_topic, plain_text, single_default_price
from app.services.shopping_item_money import listing_row_currency_matches
from app.services.shopping_split_names import split_name_reference

_SHIPPING = r"(?:delivery|shipping|courier|postage|parcel\s+charge|ඩිලිවරි|டெலிவரி)"
_COST = r"(?:\s+(?:fees?|charges?|costs?))?"
_EXCLUSION = re.compile(
    rf"(?<!\w)(?:(?:without|excluding|exclude|not\s+including)\s+(?:the\s+)?{_SHIPPING}{_COST}|"
    rf"{_SHIPPING}{_COST}\s+(?:(?:dala|ekathu\s+karala)\s+)?"
    r"(?:nathuwa|natuwa|nethuwa|nogaha|nodama|noda|epa|excluded|not\s+included|නැතුව|இல்லாமல்))(?!\w)",
    re.I,
)
_SHIPPING_MENTION = re.compile(rf"(?<!\w){_SHIPPING}(?!\w)", re.I)
_PRICE_ASK = re.compile(
    r"\b(?:how much|prices?|costs?|sub[- ]?total|total|kiyada|keeyada|kiyak|keeyak|kochcharada)\b|"
    r"මිල|කීයද|එකතුව|விலை|எவ்வளவு|மொத்தம்", re.I,
)
_OTHER_ACTION = re.compile(
    r"\b(?:cash on delivery|cod|lankaqr|refund|my order|my cart|cart total|tracking|"
    r"add\b[^.?!]{0,80}\bto (?:the |my )?cart|cart ekata danna|place (?:the |my |an )?order|"
    r"confirm (?:my |the |this )?order|checkout|order karamu|buy (?:now|this|it))\b",
    re.I,
)
_ROMANIZED = re.compile(
    r"\b(?:nathuwa|natuwa|nethuwa|nogaha|nodama|noda|epa|kiyada|keeyada|kiyak|keeyak|kochcharada|"
    r"ganna nam|gana kiyanna)\b", re.I,
)
_SUBTOTAL = re.compile(r"\b(?:sub[- ]?total|total|item tika|okkoma(?:ta)?)\b|එකතුව|மொத்தம்", re.I)
# Whole quantities need a count suffix or an explicit cue. Never interpret
# numbers embedded in a listing name, SKU, option size, or money as counts.
_NUMBER = r"(?P<count>[+−-]?(?:[0-9]+(?:[.,][0-9]+)*|[.,][0-9]+))"
_QUANTITY = (
    re.compile(rf"\b(?:qty|quantity)\s*[:=]?\s*{_NUMBER}(?![\w.]|,[0-9])", re.I),
    re.compile(rf"(?<![\w.,+−-]){_NUMBER}\s*(?:kata|k|units?|items?|pcs|pieces)(?!\w)", re.I),
    re.compile(rf"\b(?:sub[- ]?total|total)\s+(?:for|of)\s+{_NUMBER}(?![\w.]|,[0-9])", re.I),
)
_OPTION_NAME = re.compile(r"\b(?:variant|options?|sizes?|colou?rs?)\b", re.I)
_OPTION_NEGATION = re.compile(r"\b(?:not|except|instead of|neme|nemei|nemeyi)\b|නෙවෙයි|வேண்டாம்", re.I)

# Resolve the original card elsewhere. For an implicit Standard price, the
# entire remaining wording must still be one clean price-only question.
_ORDINAL_CARD = re.compile(
    r"\b(?:(?:first|second|third|fourth|[1-9]\d?(?:st|nd|rd|th)) (?:card|item|one)|card #?[1-9]\d?)"
    r"(?: (?:on|in|from) (?:(?:this|the|that) )?(?:(?:earlier|previous|current|latest) )?list"
    r"| you (?:just )?showed(?: me)?)?\b",
)


@dataclass(frozen=True)
class ItemQuoteQuestion:
    wording: str
    locale: str


def item_quote_question(message):
    """Return a narrow browse enquiry, not a shipping quote or cart request."""
    text = " ".join(unicodedata.normalize("NFC", message).split())
    wording, excluded = _EXCLUSION.subn(" ", text)
    if not excluded or not _PRICE_ASK.search(wording):
        return None
    # "Without shipping, and what is shipping to Galle?" still has a live
    # shipping request and should not be answered with one item subtotal.
    if _SHIPPING_MENTION.search(wording) or _OTHER_ACTION.search(text):
        return None
    if re.search(r"[\u0d80-\u0dff]", text):
        locale = "si"
    elif re.search(r"[\u0b80-\u0bff]", text):
        locale = "ta"
    else:
        locale = "si-Latn" if _ROMANIZED.search(text) else "en"
    return ItemQuoteQuestion(wording, locale)


def _label_pattern(label):
    label = unicodedata.normalize("NFC", " ".join(label.split()))
    return re.compile(r"(?<!\w)" + re.escape(label).replace(r"\ ", r"[\s-]+").replace(r"\-", r"[\s-]+")
                      + r"(?!\w)", re.I)


def _strip_labels(text, labels):
    for label in sorted(filter(None, labels), key=len, reverse=True):
        text = _label_pattern(label).sub(" ", text)
    return text


def _quote_option(product, wording):
    variants = product.get("variants") or []
    named_option = bool(product.get("hasSizes") or _OPTION_NAME.search(wording))
    if not variants:
        return None if named_option else product
    matches = []
    for variant in variants:
        for label in (variant.get("size"), variant.get("sku")):
            if not label:
                continue
            pattern = _label_pattern(label)
            if len(label) == 1:
                # Don't interpret a sentence's article "a" as option "A".
                pattern = re.compile(pattern.pattern)
            if pattern.search(wording):
                matches.append(variant)
                break
    if matches:
        return matches[0] if len(matches) == 1 and not _OPTION_NEGATION.search(wording) else None
    if len(variants) == 1 and not variants[0].get("size") and not named_option:
        return variants[0]
    # The public projection omits unavailable variants. A sole remaining
    # purchasable option must not silently replace the option the buyer named.
    return None


def _before_product_counts(text, name):
    # In "how much are 2 Runner Shoes", the number is a count only
    # because it is immediately before this exact, current model name.
    model = _label_pattern(name).pattern
    pattern = re.compile(rf"(?<![\w.,+−-]){_NUMBER}\s*(?:[x×]\s*)?\s+{model}", re.I)
    return {match["count"] for match in pattern.finditer(text)}


def _money_text(value):
    rupees, cents = divmod(value, 100)
    return f"LKR {rupees:,}.{cents:02d}"


def _legacy_standard_option(product, wording, bound_reference):
    """Price only one complete request for the already resolved Standard row."""
    if not single_default_price(product) or product.get("status", "active") != "active":
        return None, None
    row, = product["variants"]
    if row.get("status", "active") != "active":
        return None, None
    if bound_reference == "split":
        split = split_name_reference(wording, (product,))
        phrase = split.phrase if split else None
    else:
        ordinal = _ORDINAL_CARD.search(plain_text(wording))
        phrase = ordinal[0] if ordinal else None
    if not phrase:
        return None, None

    # Mask the bound title/list slot first: a product title can itself contain
    # "Standard" or the SKU. Strip only this row's exact selectors afterwards.
    text, marker = plain_text(wording), "vendlyquoteditem"
    if marker in text:
        return None, None
    text, found = re.subn(r"(?<!\w)" + re.escape(plain_text(phrase)) + r"(?!\w)", marker, text)
    if found != 1:
        return None, None
    selectors = [r"(?:standard(?: (?:option|variant|size))?|(?:option|variant|size) standard)"]
    sku = row.get("sku")
    if isinstance(sku, str) and sku.strip():
        selectors.append(r"(?:sku\s*[:#]?\s*)?" + re.escape(plain_text(sku)))
    text, named = re.subn(r"(?<!\w)(?:" + "|".join(selectors) + r")(?!\w)", " ", text)
    if listing_topic(text.strip(" ,;:"), marker, item_price=True)[0] != "price":
        return None, None  # Unknown or conflicting size, shade, SKU, or purchase wording.
    if not named and any(record.get(field) for record in (product, row)
                         for field in ("colourName", "colorName", "colourHex")):
        return None, None
    return row, row.get("size") if named else None


def item_quote_text(product, question, quantity_limit, *, currency="LKR", bound_reference=None):
    """Return (translation key, grounded values); never create cart/order state."""
    if product is None:
        return "item-quote-product", {}
    wording = _strip_labels(question.wording, (product["name"], product.get("shortCode")))
    variants = product.get("variants") or []
    if (bound_reference in {"ordinal", "split"} and not product.get("hasSizes") and len(variants) == 1
            and plain_text(variants[0].get("size") or "") == "standard"):
        option, label = _legacy_standard_option(product, question.wording, bound_reference)
    else:
        option = _quote_option(product, wording)
        label = option.get("size") if option is not None and option is not product else None
    if option is None:
        return "item-quote-option", {"product": product["name"]}
    product_name = f"{product['name']} · {label}" if label else product["name"]
    wording = _strip_labels(wording, (label, option.get("sku")))
    quantities = {match["count"] for pattern in _QUANTITY for match in pattern.finditer(wording)}
    quantities.update(_before_product_counts(question.wording, product["name"]))
    values = {"product": product_name}
    subtotal = bool(quantities or _SUBTOTAL.search(wording))
    if subtotal:
        quantity = next(iter(quantities), "")
        if len(quantities) != 1 or not re.fullmatch(r"[1-9][0-9]?", quantity) or int(quantity) > quantity_limit:
            return "item-quote-quantity", {**values, "limit": quantity_limit}
        count = int(quantity)
        stock = option.get("availableStock")
        if type(stock) is not int or stock < count:
            return "item-quote-stock", values
    else:
        count = 1
    price = option.get("sellingPriceMinor")
    if not listing_row_currency_matches(option, currency) or type(price) is not int or price <= 0:
        return "listing-price-not-listed", values
    if subtotal:
        return "item-quote-subtotal", {**values, "count": count, "amount": _money_text(count * price)}
    return "item-quote-price", {**values, "amount": _money_text(price)}
