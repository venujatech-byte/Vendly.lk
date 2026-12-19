"""Bounded read-only repair for an ambiguous shopping follow-up."""
import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal

from app.services.ai_service import money_text
from app.services.shopping_split_names import split_name_reference
from app.services.text import word_characters
from app.services.whatsapp_messages import conversation_text


_PRICE = {
    "en": r"(?:how much(?: is (?:it|this|that|this one|that one))?|(?:the )?price(?: please)?|what(?:'s| is) (?:the |its )?price)",
    "si": r"(?:(?:මේකෙ? |මේකේ |මේකෙ |මේ |ඒකෙ |ඒකේ )?(?:මිල|ගාන|ගණන) (?:කීයද|කොච්චරද)|(?:මේක|ඒක) (?:කීයද|කොච්චරද))",
    "si-Latn": r"(?:(?:(?:meka|meke|eka|eke) )?(?:(?:price eka|price|gana|mila) )?(?:kiyada|keeyada|kochcharada))",
    "ta": r"(?:(?:இதன் |இதோட |இதோடய |இந்தப் பொருளின் |இந்த பொருளின் )?விலை(?: என்ன| எவ்வளவு)|இது எவ்வளவு)",
}
_STOCK = {
    "en": r"(?:(?:is (?:it|this|that|this one|that one) )?(?:in stock|available)(?: now)?|stock(?: please)?)",
    "si": r"(?:(?:මේක |ඒක )?(?:stock |ස්ටොක් )?තියෙනවද|(?:මේක|ඒක) ගන්න තියෙනවද)",
    "si-Latn": r"(?:(?:meka |eka )?(?:stock )?(?:thiyenawada|tiyenawada|thiyenavada|tiyenavada)|(?:meka|eka) ganna puluwanda)",
    "ta": r"(?:(?:இது |அது )?(?:(?:கையிருப்பில் |ஸ்டாக் |stock )?(?:இருக்கா|இருக்கிறதா)|கிடைக்குமா))",
}
NUMBER_WORDS = {
    "first": 1, "palaweni": 1, "palaweni eka": 1, "පළවෙනි එක": 1, "පළමු එක": 1, "முதல் ஒன்று": 1, "முதலாவது": 1,
    "second": 2, "deweni": 2, "deweni eka": 2, "දෙවෙනි එක": 2, "දෙවැනි එක": 2, "இரண்டாவது": 2, "ரெண்டாவது": 2,
    "third": 3, "thunweni": 3, "thunweni eka": 3, "තුන්වෙනි එක": 3, "மூன்றாவது": 3,
    "fourth": 4, "hatharaweni": 4, "hatharaweni eka": 4, "හතරවෙනි එක": 4, "நான்காவது": 4,
}
MAX_CHOICES = 4


@dataclass(frozen=True)
class ShortlistQuestion:
    topic: str | None
    position: int | None
    earlier: bool
    unspecified: bool


_LIST_REFERENCE = re.compile(
    r"\b(?:list|cards?|options?|shown|pennapu|penwapu|pennuwa|pennana|deken|deke)\b"
    r"|ලැයිස්තුව|පෙන්නපු|පෙන්නුව|විකල්ප|பட்டியல|காட்டிய|விருப்பம்", re.I,
)
_UNSPECIFIED_MODEL = re.compile(
    r"\b(?:(?:didn['’]t|did not|haven['’]t|have not) (?:pick|select|choose)|"
    r"(?:not sure|(?:can['’]t|cannot) remember) which|"
    r"select (?:kare|kara|wela) n(?:a|aha)|guess karanna epa)\b"
    r"|මතක (?:නෑ|නැහැ)|තෝරලා (?:නෑ|නැහැ)|மாடல்(?:\s+எது)?\s+(?:ஞாபகம்|நினைவு) இல்லை|"
    r"தேர்வு செய்யவில்லை", re.I,
)
_LIST_POSITIONS = {
    **NUMBER_WORDS, "පළවෙනි": 1, "පළමු": 1, "දෙවෙනි": 2, "දෙවැනි": 2,
    "දෙවන": 2, "තුන්වෙනි": 3, "හතරවෙනි": 4,
    "முதல்": 1, "இரண்டாம்": 2, "மூன்றாம்": 3, "நான்காம்": 4,
}
_FIRST_TO_FOURTH = re.compile(
    r"(?<!\w)(?:" + "|".join(map(re.escape, sorted(_LIST_POSITIONS, key=len, reverse=True))) + r")(?!\w)",
    re.I,
)
_NAMED_POSITION = re.compile(
    r"\b(?:option|number|card)\s*#?([1-9]\d?)(?:st|nd|rd|th)?\b|"
    r"(?<!\w)([1-9]\d?)\s*(?:st|nd|rd|th|weni|වෙනි|வது)(?!\w)", re.I,
)
_EARLIER_LIST = re.compile(r"\b(?:previous|earlier|kalin|kalina)\b|කලින්|පෙර|முந்தைய|முன்பு", re.I)
_CURRENT_LIST = re.compile(
    r"\b(?:this|current|latest) (?:list|cards?)\b|\bdan (?:list|pennapu)\b|"
    r"දැන් (?:එවපු|පෙන්නපු)|இப்போதைய", re.I,
)
_SHORTLIST_STOCK = re.compile(r"\bavailability\b|stock\s+(?:da|d)\b|stock\s+ද", re.I)
_ONE_REFERENCE = re.compile(
    r"\b(?:(?:this|that)(?!\s+(?:list|range|catalogue|group|options))|it|meka|meke|mekata|idhu|ithu)\b"
    r"|මේක|ඒක|இது|இதன்|அது", re.I,
)
_SINGLISH_SHORTLIST = re.compile(
    r"\b(?:kalin|kalina|pennapu|pennuwa|palaweni|deken|deke|"
    r"mekata|mathaka|select kare na|select wela na|guess karanna epa)\b", re.I,
)


def plain_text(value):
    text = unicodedata.normalize("NFC", str(value)).replace("’", "'").casefold()
    return " ".join(text.split()).rstrip(" ?？!.。")


def listing_topic(message, product_name=None, *, item_price=False):
    text = plain_text(message)
    if product_name:
        # Only a full catalogue name in a factual shopper question is a
        # referent. Keep "buy it", combinations and other intents out.
        name = plain_text(product_name)
        marker = "\ufff0"
        if not name or marker in text:
            return None, None
        text, found = re.subn(r"(?<!\w)" + re.escape(name) + r"(?!\w)", marker, text)
        if found != 1:
            return None, None
        if item_price:
            # Only after masking the positively identified product name.
            text = re.sub(r"(?<!\w)item (?=price\b)", "", text, count=1)
        if re.fullmatch(r"(?:how much (?:is|are) (?:the )?|(?:what(?:'s| is) the )?price (?:of|for) (?:the )?)"
                        + marker, text):
            return "price", "en"
        if re.fullmatch(r"(?:(?:is|are) |do you have )(?:the )?" + marker + r" (?:in stock|available)(?: now)?", text):
            return "stock", "en"
        if not text.startswith(marker + " "):
            return None, None
        text = re.sub(r"^(?:eke |eka |එකේ |එක )", "", text[len(marker) + 1:])
    for topic, phrases in (("price", _PRICE), ("stock", _STOCK)):
        for locale, pattern in phrases.items():
            if re.fullmatch(pattern, text):
                # An isolated English retail word is used in all four languages.
                return topic, None if text in {"price", "stock", "available", "in stock"} else locale
    return None, None


_EXCLUDED_MODEL = r"[a-z0-9]+(?:[ \-‐‑]+[a-z0-9]+){0,5}"
_PRICE_CORRECTIONS = {
    "si-Latn": re.compile(
        rf"(?P<question>[^,;?!.]{{1,220}}), (?P<excluded>{_EXCLUDED_MODEL}) eka neme(?:i|yi)?"
    ),
    "ta": re.compile(
        rf"(?P<question>[^,;?!.]{{1,220}})\? (?P<excluded>{_EXCLUDED_MODEL}) விலையைக் கேட்கவில்லை"
    ),
}


def scoped_listing_price(message, product):
    """Parse only buyer wording anchored to a uniquely resolved, printed listing.

    The caller has already resolved the current shop's exact identity. Reuse
    the whole name from the buyer's text across safe dash/space spelling, not a
    newly selected SKU, inferred alias or arbitrary punctuation replacement.
    """
    if "\n" in message or "\r" in message:
        return None, None
    reference = split_name_reference(message, (product,))
    if reference is None:
        return None, None
    topic, locale = listing_topic(message, reference.phrase, item_price=True)
    if topic == "price":
        return topic, locale

    for correction_locale, frame in _PRICE_CORRECTIONS.items():
        correction = frame.fullmatch(plain_text(message))
        if not correction:
            continue
        excluded = " ".join(word_characters(correction["excluded"]).split())
        if not (any(char.isdigit() for char in excluded) and any(char.isalpha() for char in excluded)):
            continue
        compact = re.sub(r"^(?:regular|standard|base) ", "", excluded).replace(" ", "")
        labels = [product["name"], product.get("shortCode")]
        labels.extend(option.get(field) for option in product.get("variants") or [] for field in ("sku", "size"))
        if any(
            "".join(words[start:]) == compact
            for label in filter(None, labels)
            for words in [word_characters(label).split()]
            for start in range(len(words))
        ):
            # A partial spelling of the chosen listing or its variant is not
            # a clean exclusion. The rejected phrase never identifies a product.
            continue
        topic, locale = listing_topic(correction["question"], reference.phrase, item_price=True)
        if topic == "price" and locale == correction_locale:
            return topic, locale
    return None, None


_BASE_MODEL_APPOSITION = re.compile(r"(?P<question>[^,;?!.]{1,220}), (?:the )?base model")
_NAMED_MODEL_PRICE = re.compile(
    r"(?:(?:what(?:'s| is) the (?:item )?price (?:of|for)|how much is|"
    r"(?:can|could) you check (?:the )?(?:item )?price (?:of|for)) (?:the )?)"
    r"(?P<label>(?P<family>[a-z]+(?: [a-z]+){1,4}) "
    r"(?P<code>[a-z0-9]+(?:[-‐‑][a-z0-9]+){0,2}))"
    r"(?:\? i (?:don't|do not) want (?:a |the )?price for a similar model)?"
)
_NON_MODEL_WORDS = frozenset({
    "and", "or", "vs", "versus", "checkout", "cart", "order", "subtotal", "delivery", "shipping",
    "units", "qty", "quantity", "variant", "option", "budget", "other",
})


def buyer_qualified_base_price(message, product):
    """The apposition is the buyer's wording, not a stored edition relationship."""
    if "\n" in message or "\r" in message:
        return None, None
    match = _BASE_MODEL_APPOSITION.fullmatch(plain_text(message))
    if not match:
        return None, None
    return scoped_listing_price(match["question"], product)


def single_default_price(product):
    """Do not quote a different variant as the buyer's 'base model'."""
    variants = product.get("variants") or []
    if product.get("hasSizes") or len(variants) != 1:
        return None
    row = variants[0]
    stock, price = row.get("availableStock"), row.get("sellingPriceMinor")
    if (plain_text(row.get("size") or "") in {"", "standard"} and type(stock) is int and stock > 0
            and type(price) is int and price > 0):
        return price
    return None


def unmatched_listing_price(message, products):
    """Find a named price request with no full local offer, never a nearest product."""
    if "\n" in message or "\r" in message or len(message) > 240:
        return False
    match = _NAMED_MODEL_PRICE.fullmatch(plain_text(message))
    if not match:
        return False
    code = match["code"]
    if (len(code) > 18 or not (any(ch.isalpha() for ch in code) and any(ch.isdigit() for ch in code))
            or _NON_MODEL_WORDS.intersection(match["family"].split())):
        return False
    label = match["label"]
    key = " ".join(word_characters(label).split())
    if any(key == " ".join(word_characters(value or "").split()) for product in products
           for value in (product.get("name"), product.get("shortCode"))):
        return False
    split = split_name_reference(label, products)
    # A shorter product inside the buyer's complete model is not its identity.
    return not (split and plain_text(split.phrase) == label)


def shortlist_question(message):
    """Classify a reference repair, not general product discovery or checkout."""
    text = plain_text(message)
    unspecified = bool(_UNSPECIFIED_MODEL.search(text))
    list_context = _LIST_REFERENCE.search(text)
    if not (list_context or unspecified):
        return None
    item_text = _EXCLUDED_SHIPPING.sub(" ", text)
    if (_NON_VARIANT.search(item_text) or _SHIPPING_QUERY.search(item_text) or _SUBTOTAL.search(item_text)
            or (_BUY_NOW.search(text) and not _BEFORE_BUYING.search(text))):
        return None
    topic = (
        "stock" if _VARIANT_STOCK.search(item_text) or _SHORTLIST_STOCK.search(item_text)
        else "price" if _VARIANT_PRICE.search(item_text)
        else None
    )
    position = None
    if list_context:
        ordinal = _FIRST_TO_FOURTH.search(text)
        if ordinal:
            position = _LIST_POSITIONS[ordinal[0]]
        elif ordinal := _NAMED_POSITION.search(text):
            position = int(ordinal[1] or ordinal[2])
    if not (topic or position or unspecified and list_context and _ONE_REFERENCE.search(text)):
        return None
    if not (position or unspecified or _ONE_REFERENCE.search(text)):
        # A request to see or price a whole set, without a singular reference,
        # is not permission to narrow it to an old shortlist.
        return None
    return ShortlistQuestion(topic, position, bool(_EARLIER_LIST.search(text) and not _CURRENT_LIST.search(text)), unspecified)


def shortlist_romanized(message):
    return bool(_SINGLISH_SHORTLIST.search(plain_text(message)))


def listing_choice(message, offered, tapped_id=None):
    """Return (choice attempted, chosen ID). Never treat an order phrase as a tap."""
    if tapped_id is not None:
        matched = any(item and item["id"] == tapped_id for item in offered)
        return matched, tapped_id if matched else None
    text = plain_text(message)
    match = re.fullmatch(r"(?:option |#)?([0-9]{1,2})(?:st|nd|rd|th)?", text)
    ordinal = int(match[1]) if match else NUMBER_WORDS.get(text.removesuffix(" one"))
    if ordinal is not None:
        chosen = offered[ordinal - 1] if 1 <= ordinal <= len(offered) else None
        return True, chosen["id"] if chosen else None
    named = [item["id"] for item in offered if item and text == plain_text(item["name"])]
    return bool(named), named[0] if len(named) == 1 else None


def listing_detail_text(product, topic, locale):
    variants = product.get("variants") or []
    items = variants or [product]
    in_stock = [item for item in items if type(item.get("availableStock")) is int and item["availableStock"] > 0]
    unrecorded = [item for item in items if type(item.get("availableStock")) is not int]
    if topic == "stock" or not (in_stock or unrecorded):
        key = "in-stock" if in_stock else "listing-stock-not-listed" if unrecorded else "out-of-stock"
        return conversation_text(key, locale, product=product["name"])
    if not in_stock:
        # Quote only a published price and make the stock limit explicit.
        prices = [item["sellingPriceMinor"] for item in unrecorded
                  if type(item.get("sellingPriceMinor")) is int and item["sellingPriceMinor"] > 0]
        if prices:
            price = conversation_text("price-from" if len(set(prices)) > 1 else "price", locale,
                                      product=product["name"], amount=money_text(min(prices)))
            return price + " " + conversation_text("listing-stock-not-listed", locale, product=product["name"])
    prices = {
        price for item in in_stock if type(price := item.get("sellingPriceMinor")) is int and price > 0
    }
    if not prices:
        return conversation_text("listing-price-not-listed", locale, product=product["name"])
    return conversation_text(
        "price-from" if len(prices) > 1 else "price", locale,
        product=product["name"], amount=money_text(min(prices)),
    )


# Only interpret a read-only variant enquiry after the caller resolves a
# single seller product. The checkout router still owns actual order requests.
_VARIANT_PRICE = re.compile(
    r"\b(?:prices?|how much|costs?|kiyada|keeyada|keeyak|mila)\b|\bgaa?na\s+(?:kiyada|keeyada|kiyak|keeyak|kochcharada)\b|මිල|ගාණ|ගාන|කීයද|விலை|எவ்வளவு|காசு",
    re.I,
)
_VARIANT_STOCK = re.compile(
    r"\b(?:in stock|stock|available|thiyenawada|tiyenawada|thiyenavada|tiyenavada|tiyenwda|thiyenwda|ganna puluwanda)\b|"
    r"තියෙනවද|ගන්න පුළුවන්ද|ගන්න තියෙන|කඩේ තියෙන|கையிருப்பில்|இருக்கா|இருக்கிறதா|கிடைக்குமா",
    re.I,
)
_EXCLUDED_SHIPPING = re.compile(
    r"\b(?:without (?:delivery|shipping|postage)|excluding (?:delivery|shipping|postage)|"
    r"(?:delivery|shipping|postage) (?:not included|nathuwa|nethuwa|nogaha|neme|nemei))\b"
    r"|(?:delivery|ඩිලිවරි) නැතුව|டெலிவரி இல்லாமல்",
    re.I,
)
_SHIPPING_QUERY = re.compile(r"\b(?:delivery|shipping|courier|postage)\b|ඩිලිවරි|டெலிவரி", re.I)
_SUBTOTAL = re.compile(
    r"\b(?:sub[- ]?total|items total|total for|okkoma(?:ta)?|"
    r"(?:\d{1,2}|two|three|dekak|thunak)\s*(?:kata|units|pcs|items))\b|එකතුව|மொத்தம்",
    re.I,
)
_NON_VARIANT = re.compile(
    r"\b(?:cash on delivery|cod|lankaqr|refund|return policy|warranty|"
    r"(?:shipping|delivery|courier) (?:fee|charge|time|cost))\b|ගාස්තු|වගකීම්|உத்தரவாத|கட்டணம்",
    re.I,
)
_BUY_NOW = re.compile(
    r"\b(?:place (?:an |the |this |my )?order|buy (?:it|this|now)|add\b[^.?!]{0,90}\bto (?:the |my )?cart|"
    r"cart ekata danna|order karanna|order karamu)\b|order කරන්න|ඇණවුම් කරන්න|ஆர்டர் செய்|கூடையில் சேர்",
    re.I,
)
_BEFORE_BUYING = re.compile(
    r"\b(?:before (?:buying|ordering)|order karanna kalin)\b|(?:order|ඇණවුම්) කරන්න කලින්|ஆர்டர் செய்வதற்கு முன்",
    re.I,
)
_OPTION_CONTEXT = re.compile(
    r"\b(?:option|variant|version|sz|size|colour|color|eke|eka|ekata|ekaen)\b|එකේ|එකෙන්|එකට|"
    r"அளவு|நிறம்|மாடல்|(?:දැනට|දැන්) ගන්න",
    re.I,
)
_COMMON_VARIANT_COLOURS = {
    "black": "Black", "white": "White", "silver": "Silver", "grey": "Grey", "gray": "Gray",
    "blue": "Blue", "red": "Red", "green": "Green", "brown": "Brown", "cream": "Cream",
    "orange": "Orange", "pink": "Pink", "purple": "Purple", "navy": "Navy", "yellow": "Yellow", "beige": "Beige",
}
_COLOUR_WORD = "|".join(_COMMON_VARIANT_COLOURS)
_EXCLUSIVE_DESCRIPTION_COLOUR = re.compile(
    rf"(?:(?:the )?(?:current seller|this shop|this store) (?:has|lists|offers) (?:the )?"
    rf"({_COLOUR_WORD}) (?:colou?r|variant|option) only"
    rf"|(?:colou?r\s*:\s*|(?:this listing is )?available in )({_COLOUR_WORD}) only"
    rf"|only available in ({_COLOUR_WORD}))"
)
_OTHER_COLOUR_STATEMENT = re.compile(
    rf"\b(?:{_COLOUR_WORD}|colou?rs?|variants?|shades?|also (?:comes in|offers|lists|has))\b"
)
_COLOUR_IN_SKU = re.compile(rf"\b(?:{_COLOUR_WORD}|blk|wht|blu|grn|gry|ylw)\b")
_NON_LISTING_SECTION = re.compile(
    r"(?im)^[ \t]*[#* \t]*(?:(?:customer|buyer|product|shop) +)?"
    r"(?:reviews?|testimonials?|promos?|promotions?|special offers?)\s*(?=[:—–-]|$)"
)
_LISTING_ONLY_COLOUR = {
    "en": "The listing description names {colour} as its only colour.",
    "si": "මේ listing එකේ සඳහන් කරලා තියෙන්නේ {colour} පාට විතර.",
    "si-Latn": "Listing eke sandahan karala thiyenne {colour} paata witharai.",
    "ta": "பட்டியலில் {colour} நிறம் மட்டுமே குறிப்பிடப்பட்டுள்ளது.",
}


def _description_alternative_for(product, requested):
    """Return an explicit listing colour, not a purchasable replacement."""
    requested = plain_text(requested)
    if requested not in _COMMON_VARIANT_COLOURS:
        return None
    live_options = product.get("variants") or []
    if (product.get("colourName") or product.get("colourHex") or product.get("hasSizes")
            or len(live_options) != 1 or any(
                option.get("size") or option.get("colourName") or option.get("colorName")
                or option.get("colourHex") or option.get("colorHex")
                or _COLOUR_IN_SKU.search(plain_text(option.get("sku") or ""))
                or type(option.get("availableStock")) is not int or option["availableStock"] <= 0
                for option in live_options
            )):
        # A named or multiple SKU option may encode a different colour. If
        # no SKU is visible, the public view may have omitted sold-out labels.
        return None
    description = product.get("description") or ""
    if _NON_LISTING_SECTION.search(description):
        return None
    colours = set()
    for sentence in re.split(r"\n|(?<=[.!?。])\s+(?=[^\W\d_])", description):
        sentence = plain_text(sentence)
        if match := _EXCLUSIVE_DESCRIPTION_COLOUR.fullmatch(sentence):
            colours.add(next(colour for colour in match.groups() if colour))
        elif _OTHER_COLOUR_STATEMENT.search(sentence):
            # Do not settle conflicting, qualified or ambiguous seller prose.
            return None
    if len(colours) == 1:
        colour = next(iter(colours))
        if colour.replace("gray", "grey") != requested.replace("gray", "grey"):
            return _COMMON_VARIANT_COLOURS[colour]
    return None


def exclusive_description_colour_text(product, requested, locale):
    """Attributed primary seller wording; does not assert stock of the named colour."""
    colour = _description_alternative_for(product, requested)
    if colour:
        return _LISTING_ONLY_COLOUR.get(locale, _LISTING_ONLY_COLOUR["en"]).format(colour=colour)
    return None


_WHOLE_OPTION = r"[A-Za-z0-9][A-Za-z0-9\-–./]*(?:\s+[A-Za-z0-9][A-Za-z0-9\-–./]*){0,4}"
_SPOKEN_OPTION = re.compile(
    r"(?:මට\s+ඕන(?:ේ)?|මට\s+අවශ්‍ය|mata\s+(?:ona|one))\s+"
    r"(?P<label>" + _WHOLE_OPTION + r")\s*(?:එකෙන්|එකේ\s+option|eken|eke\s+option)(?=[\s.?!,]|$)",
    re.I,
)
_EXPLICIT_NUMERIC_OPTION = re.compile(
    r"(?<!\w)(?P<before>\d{1,4}(?:\.\d{1,2})?[- ]?(?:inches|inch|mm|cm|ml|kg|gb|tb|pack))"
    r"(?=\s+(?:variant|option|size|version)\b)"
    r"|\b(?:variant|option|size|version)\s+(?P<after>\d{1,4}(?:\.\d{1,2})?[- ]?(?:inches|inch|mm|cm|ml|kg|gb|tb|pack))\b"
)
_VARIANT_NEGATION = re.compile(
    r"(?:\b(?:not|except|instead of|other than|nathuwa)\b|නැතුව|හැර|தவிர)\s+(?:the\s+)?$",
    re.I,
)


_STOCK_COUNT_ASK = re.compile(
    r"\b(?:how many|exact (?:stock|quantity)|units? (?:left|in stock)|stock count|itha?ri gaana|"
    r"stock (?:keeyak|kiyak|gaana))\b|ඉතිරි (?:ගාන|ගාණ|ගණන)|ගබඩාවේ ඉතිරි|எத்தனை|மீதம்",
    re.I,
)
_EXPLICIT_PRICE = re.compile(r"\b(?:price|lkr|rupees)\b|මිල|වிலை|விலை|රුපියල්", re.I)
_PRICE_LIST_HEADING = re.compile(
    r"^(?:(?:posted|listed|current)\s+)?(?:variant|option|colou?r|size)\s+prices?(?: list)?\s*:\s*(.+)$"
    r"|^(?:විකල්ප මිල|වර්ණ මිල|அளவு விலை|நிற விலை)\s*:\s*(.+)$",
    re.I,
)
_PRICE_ENTRY = re.compile(
    r"(?P<label>[^:;|,\r\n]{1,60}?)\s*(?:[:=-]\s*)?"
    r"(?:LKR|Rs\.?|රු\.?|ரூ\.?)\s*"
    r"(?P<amount>(?:\d{1,3}(?:,\d{3}){1,2}|\d{1,9})(?:\.\d{1,2})?)(?:\s+(?:each|per item))?",
    re.I,
)


def published_option_prices(product):
    """Read explicit current option-price lists in the seller description.

    Publisher visibility is not sellable inventory. Don't scrape unrelated
    numbers, infer a current promotion, or use a conflicting label amount.
    """
    prices = {}
    for sentence in re.split(r"\n|(?<=[.!?])\s+(?=[^\W\d_])", product.get("description") or ""):
        section = _PRICE_LIST_HEADING.fullmatch(sentence.strip())
        if not section:
            continue
        for entry in re.split(r"[;|]", section[1] or section[2]):
            match = _PRICE_ENTRY.fullmatch(entry.strip().rstrip("."))
            if not match:
                continue
            label = plain_text(match["label"])
            if label:
                amount = int(Decimal(match["amount"].replace(",", "")) * 100)
                if amount > 0:
                    prices.setdefault(label, set()).add(amount)
    return {label: next(iter(values)) for label, values in prices.items() if len(values) == 1}


_VARIANT_CORRECTION = re.compile(
    # Match a colour inside a corrected compound label ("Grey strap gana
    # neme"), as well as a fully matched option name or a standalone colour.
    r"^\s+(?:(?:strap|band|case)\s+)?(?:(?:eka|eke|one|gana|gaana|colou?r|එක|ගැන)\s+){0,2}"
    r"(?:neme|nemei|nemeyi|නෙවෙයි|නෙමෙයි|வேண்டாம்)(?=[\s.!?,]|$)",
    re.I,
)


def variant_question(message, product):
    """Resolve requested options using public seller SKU/size labels, without ordering."""
    original = unicodedata.normalize("NFC", str(message))
    text = plain_text(original)
    name = plain_text(product["name"])
    if name:
        text = re.sub(r"(?<!\w)" + re.escape(name) + r"(?!\w)", " ", text)
    item_text = _EXCLUDED_SHIPPING.sub(" ", text)
    price, stock = bool(_VARIANT_PRICE.search(item_text)), bool(_VARIANT_STOCK.search(item_text))
    if stock and _STOCK_COUNT_ASK.search(item_text) and not _EXPLICIT_PRICE.search(item_text):
        price = False
    if not (price or stock) or _NON_VARIANT.search(item_text) or _SHIPPING_QUERY.search(item_text) or _SUBTOTAL.search(item_text):
        return None
    if _BUY_NOW.search(text) and not _BEFORE_BUYING.search(text):
        return None
    # Exclude frictionless "I want the White one" and comparisons not about
    # price/stock; these continue to the normal intent ladder.
    variants = product.get("variants") or []
    if not variants and not product.get("hasSizes"):
        return None

    def locate(label):
        token = plain_text(label)
        if not token:
            return None
        if len(token) == 1 and not _OPTION_CONTEXT.search(text) and not (
            token in {"s", "m", "l"} and re.search(r"(?<!\w)" + token.upper() + r"(?!\w)", original)
        ):
            return None
        phrase = re.escape(token).replace(r"\ ", r"[\s-]+").replace(r"\-", r"[\s-]+")
        matches = list(re.finditer(r"(?<!\w)" + phrase + r"(?!\w)", text))
        if any(_VARIANT_CORRECTION.search(text[match.end():]) for match in matches):
            return None
        return next((match for match in matches if not _VARIANT_NEGATION.search(text[:match.start()])), None)

    found = {}
    documented_labels = set()

    def unlisted_key(label):
        # Normalise a unit separator for unavailable size labels found by both
        # the option grammar and a seller price list. Actual SKUs remain separate.
        token = plain_text(label)
        key = re.sub(r"(?<=\d)[-\s]+(?=(?:inches?|in|mm|cm|ml|kg|gb|tb|pack)\b)", "", token)
        return f"unlisted-{key}"
    for item in variants:
        labels = [str(value) for value in (item.get("size"), item.get("sku")) if value]
        documented_labels.update(plain_text(label) for label in labels)
        mentions = [(match.start(), label) for label in labels if (match := locate(label))]
        if mentions:
            start, matching = min(mentions)
            found[item["id"]] = (start, item.get("size") or matching, item)
    if _OPTION_CONTEXT.search(text):
        # A recognised but unlisted colour is not currently offered. The
        # public projection omits unavailable options, so do not claim that
        # it was previously stocked or guess a price for it.
        for token, label in _COMMON_VARIANT_COLOURS.items():
            if token not in documented_labels and (match := locate(token)):
                overlaps = any(
                    (listed := locate(name)) and listed.start() <= match.start() < listed.end()
                    for name in documented_labels if token in name.split()
                )
                if not overlaps:
                    found[unlisted_key(token)] = (match.start(), label, None)
        for match in _EXPLICIT_NUMERIC_OPTION.finditer(text):
            label = match["before"] or match["after"]
            def unit_key(value):
                return re.sub(r"[-\s]+", "", value)
            if not any(unit_key(label) == unit_key(option) for option in documented_labels):
                found.setdefault(unlisted_key(label), (match.start(), label, None))
    wanted = _SPOKEN_OPTION.search(original) if stock else None
    if wanted:
        # Resolve the whole requested size/colour, not an isolated token.
        # In "mata ona [product] [option] eken", strip the exact product prefix.
        label = wanted["label"]
        prefix = r"^" + re.escape(name).replace(r"\ ", r"\s+") + r"\s+"
        if name:
            label = re.sub(prefix, "", label, count=1, flags=re.I)
        key = plain_text(label)

        def size_key(value):
            return re.sub(r"(?<=\d)[-\s]+(?=(?:inches?|in|mm|cm|ml|l|kg|gb|tb|pack)\b)", "", plain_text(value))

        found = {
            item["id"]: (wanted.start("label"), item.get("size") or label, item)
            for item in variants if (plain_text(item.get("sku") or "") == key
                                     or size_key(item.get("size") or "") == size_key(label))
        }
        if not found:
            found = {unlisted_key(label): (wanted.start("label"), label, None)}
    for label in published_option_prices(product) if not wanted else ():
        if label not in documented_labels and (match := locate(label)):
            found.setdefault(unlisted_key(label), (match.start(), text[match.start():match.end()], None))
    if not found or len(found) > MAX_CHOICES:
        return None
    # Separate legacy duplicate labels unless this question names a unique SKU.
    groups = {}
    for _, label, item in sorted(found.values(), key=lambda row: (row[0], row[1])):
        groups.setdefault(plain_text(label), []).append((label, item))
    options, ambiguous = [], []
    for group in groups.values():
        if len(group) == 1:
            options.extend(group)
            continue
        explicit = [(label, item) for label, item in group if item and item.get("sku") and locate(item["sku"])]
        if explicit:
            options.extend((f"{label} ({item['sku']})", item) for label, item in explicit)
        else:
            ambiguous.append(group[0][0])
    return ("price" if price else "stock"), options, ambiguous


def variant_detail_text(product, ask, locale):
    topic, options, ambiguous = ask
    lines = [
        conversation_text("listing-option-ambiguous", locale, product=product["name"], option=label)
        for label in ambiguous
    ]
    published_prices = published_option_prices(product) if topic == "price" else {}
    missing_colour = False
    for option_label, option in options:
        label = f"{product['name']} · {option_label}"
        is_colour = plain_text(option_label) in _COMMON_VARIANT_COLOURS
        if is_colour and (option is None or option.get("availableStock") == 0):
            missing_colour = True
        if option is None:
            availability = conversation_text("listing-option-unavailable", locale, product=label)
            if amount := published_prices.get(plain_text(option_label)):
                listed = conversation_text("price", locale, product=label, amount=money_text(amount))
                lines.append(f"{listed} {availability}")
            elif topic == "price":
                lines.append(f"{availability} {conversation_text('listing-option-price-unknown', locale)}")
            else:
                lines.append(availability)
            continue
        item = {**product, "name": label, "variants": [option]}
        price = option.get("sellingPriceMinor")
        if topic == "price" and option.get("availableStock") == 0 and type(price) is int and price > 0:
            # If the seller still provides an exact listed price, distinguish
            # it from an offer to buy the currently unavailable variant.
            lines.append(
                conversation_text("price", locale, product=label, amount=money_text(price)) + " "
                + conversation_text("listing-option-unavailable", locale, product=label)
            )
        else:
            lines.append(listing_detail_text(item, topic, locale))
    if topic == "stock" and missing_colour and not any(
        option and option.get("availableStock", 0) > 0 for _, option in options
    ):
        # Offer real seller colours when the requested one isn't buyable.
        # Do not replace missing sizes, SKUs or compatibility constraints.
        labels = {
            p["size"] for p in product.get("variants", [])
            if p.get("size") and plain_text(p["size"]) in _COMMON_VARIANT_COLOURS
            and p.get("availableStock", 0) > 0
        }
        if labels:
            lines.append(conversation_text("listing-colour-alternatives", locale, options=", ".join(sorted(labels)[:2])))
        elif not ambiguous and len(options) == 1:
            if attribution := exclusive_description_colour_text(product, options[0][0], locale):
                lines.append(attribution)
    return "\n".join(lines)
