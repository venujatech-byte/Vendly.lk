"""Read-only choice and availability of positively identified public variants."""
from dataclasses import dataclass
import re
import unicodedata

from app.services.shopping_clarification import exclusive_description_colour_text, variant_question
from app.services.shopping_item_money import listing_row_currency_matches


_DASHES = str.maketrans("‐‑‒–—−’", "------'")
_OPTION = re.compile(r"\b(?:sizes?|variants?|options?|versions?|colou?rs?|paata|sku)\b|ප්‍රමාණය|පාට|විකල්ප|எண்ணிக்கை|அளவு|நிறம்|வகை", re.I)
_AVAIL = re.compile(
    r"\b(?:available|in stock|out of stock|stock(?: count)?|thiyenawada|tiyenawada|tiyenwda|ganna puluwanda|"
    r"how many (?:units?|items?) (?:are )?left)\b|ගන්න තියෙනවද|තියෙනවද|ගන්න පුළුවන්ද|කීයද ඉතිරි|"
    r"இருப்பில்|கையிருப்பு|கிடைக்குமா|கிடைக்கிறதா|இருக்கிறதா", re.I,
)
_PRICE = re.compile(r"\b(?:price|prices|how much|cost|kiyada|keeyada|gaana)\b|මිල|ගාණ|விலை|எவ்வளவு", re.I)
# A shared "price and stock" question differs from separately asking for
# the price of one option and the availability of another. Only the former
# can be applied to both option labels.
_PRICE_AXIS = r"(?:\b(?:prices?|costs?)\b(?:\s+eka(?:i|y)?)?|මිල(?:යි|ත්)?|விலை(?:யும்)?)"
_STOCK_AXIS = (
    r"(?:\b(?:stock(?: status)?|availability)\b(?:\s+eka(?:i|y)?)?|"
    r"(?:දැනට )?තිබෙනවද|දැනට තියෙනවද|கையிருப்பு(?:ம்)?|இருப்பு(?:ம்)?)"
)
_AXIS_JOIN = r"\s*(?:\band\b|&|/|සහ|හා|மற்றும்|\bsaha\b)\s*|\s+"
_SHARED_PRICE_STOCK = re.compile(
    rf"{_PRICE_AXIS}(?:{_AXIS_JOIN}){_STOCK_AXIS}|{_STOCK_AXIS}(?:{_AXIS_JOIN}){_PRICE_AXIS}", re.I,
)
_CLEAR_PRICE = re.compile(r"\b(?:prices?|costs?|selling price)\b|මිල|விலை", re.I)
_STOCK_COUNT = re.compile(
    r"\b(?:how many|how much (?:stock|is left|do you have)|stock count|"
    r"stock (?:ganana|gaana|kiyada)|(?:items?|units?) left)\b"
    r"|ඉතිරි (?:ගණන|ගාන|ගාණ)|எத்தனை|மீதம்", re.I,
)
_NO_PRICE = re.compile(
    r"\b(?:stock(?: status)? only|only (?:asking about |need )?stock|"
    r"(?:don't|do not) (?:need|want|quote|tell me) (?:the )?(?:price|prices|cost)|"
    r"not the price|price epa)\b|මිල එපා|මිල අහන්නේ නැහැ|விலை வேண்டாம்", re.I,
)
_BUDGET = re.compile(
    r"\b(?:budget|under|at most|no more than|price cap|cheaper than)\b|ට අඩු|க்குக் கீழ்", re.I,
)
_OPTION_JOIN = re.compile(
    r"[,;|?!]|(?<!\d)\.(?!\d)|\b(?:and|versus|vs|saha)\b|සහ|හා|மற்றும்", re.I,
)
_PAIR_SCOPE = re.compile(
    r"\b(?:(?:for|of) both|both (?:sizes?|colou?rs?|options?|variants?)|for each|"
    r"each (?:size|colou?r|option|variant)|options deka|variants deka)\b"
    r"|විකල්ප දෙක|පාට දෙක|இரண்டு (?:வகை|நிறம்|அளவு)", re.I,
)
_UNDECIDED = re.compile(
    r"\b(?:haven't (?:selected|picked|chosen|decided)|(?:not|never) (?:chosen|selected|picked)|"
    r"not sure which|(?:select|choose|decide) karala n(?:a|aha)|thama decide karala n(?:a|aha))\b"
    r"|තෝරලා (?:නැහැ|නෑ)|තීරණය කරලා නැහැ|தேர்வு செய்யவில்லை|முடிவு செய்யவில்லை", re.I,
)
_MULTIPLE_CHOICES = re.compile(
    r"\b(?:two (?:sizes?|variants?|options?|colou?rs?)|options dekak|dekama options|"
    r"(?:size|options?) (?:deka|dekak))\b|(?:විකල්ප|පාට|ප්‍රමාණ) දෙක|இரண்டு (?:அளவு|நிறம்|வகை)", re.I,
)
_DEICTIC = re.compile(
    r"\b(?:this|that|which|my|me) (?:size|variant|colou?r|option)\b|මේ (?:size|variant|option|පාට|ප්‍රමාණය)"
    r"|இந்த(?:ப்)? (?:அளவு|நிறம்|வகை|variant)", re.I,
)
_ALTERNATE = re.compile(
    r"\b(?:if .{0,45} (?:is not available|isn't available|is sold out|is out of stock)|"
    r"other (?:available )?(?:colou?rs?|sizes?|variants?|options?)|alternatives?|nathnam|next choice)\b"
    r"|නැත්නම්|වෙන(?:ත්|ම)? පාට|இல்லையென்றால்|வேறு (?:நிறம்|அளவு|வகை)", re.I,
)
_BOTH = re.compile(
    r"\b(?:both prices|(?:prices?|stock status) for both|compare|versus|vs|"
    r"each (?:price|cost)|wen wenama|dekema prices|dekema stock)\b|දෙකේම මිල|இரண்டின் விலை", re.I,
)
_BEFORE_ORDERING = re.compile(
    r"\b(?:before (?:placing an order|ordering|buying)|order karanna kalin)\b|"
    r"(?:order|ඇණවුම්) කරන්න කලින්|ஆர்டர் செய்வதற்கு முன்", re.I,
)
_ACTION = re.compile(
    r"\b(?:cart|checkout|buy now|purchase now|(?:place|confirm|cancel) (?:my |the |an )?order|"
    r"(?:i want|i would like) to (?:buy|order)|please (?:buy|order|reserve)|"
    r"(?:change|switch|set) (?:my|the) (?:size|variant|colou?r|option)|"
    r"order karanna|order karamu|refund|warranty|parcel|shipping|delivery|voucher|coupon|bank transfer|"
    r"(?:another|other) (?:shop|store|seller)|wena shop)\b"
    r"|order කරන්න|ඇණවුම් කරන්න|කූඩයට|ආපසු භාර|වගකීම්|டெலிவரி|கூடையில் சேர்க்க|ஆர்டர் செய்", re.I,
)
_LABEL = r"[A-Za-z0-9][A-Za-z0-9.,+/‐‑‒–—−-]*(?:\s+[A-Za-z0-9][A-Za-z0-9.,+/‐‑‒–—−-]*){0,4}"
_SPOKEN = re.compile(
    rf"(?:මට\s+ඕන(?:ේ)?|මට\s+අවශ්‍ය|mata\s+(?:ona|one))\s+(?P<label>{_LABEL})\s+"
    r"(?:එකෙන්|එකේ\s+option|eken|eke\s+option)(?=$|[\s.!?,])", re.I,
)
_SKU = re.compile(r"\bsku\s*[#:=-]?\s*(?P<label>[a-z0-9][a-z0-9_.-]{2,32})\b", re.I)
_SKU_STOP = {"for", "the", "option", "number", "code", "available", "price", "stock"}
# These patterns read an explicitly labelled option, not arbitrary colour words
# in the rest of the message. Seller labels remain open vocabulary; a fixed
# palette alone cannot distinguish "Teal colour" from the nearby SKU's Red row.
_TYPED_MARKER = (r"(?:colou?rs?|paata|sizes?|පාට(?:වල(?:ට|ින්)?|ට|ෙන්)?|ප්‍රමාණය|"
                 r"நிற(?:ம்|ங்கள்(?:ின்)?|த்தின்)|அளவு)")
_MARKER = rf"(?:{_TYPED_MARKER}|variants?|options?|versions?|විකල්ප(?:ය)?|வகை(?:களின்|கள்|யின்)?)"
_MARK_WORD = r"[a-z0-9\u0d80-\u0dff\u0b80-\u0bff][a-z0-9_.+\-/\u0d80-\u0dff\u0b80-\u0bff]*"
_MARK_LEFT = re.compile(rf"(?<![\w./+-])(?P<label>{_MARK_WORD})\s+(?P<marker>{_MARKER})(?!\w)", re.I)
_MARK_RIGHT = re.compile(rf"(?<!\w)(?P<marker>{_MARKER})(?!\w)\s*(?:[:=]\s*|\s+)(?P<label>{_MARK_WORD})", re.I)
_MARK_JOIN = re.compile(
    rf"(?<![\w./+-])(?P<label>{_MARK_WORD})\s*(?:,\s*(?:(?:and|saha|සහ|හා|மற்றும்)\s+)?|"
    r"\s+(?:and|saha|සහ|හා|மற்றும்|or|හෝ|அல்லது)\s+|\s*[&/]\s*)$", re.I,
)
_MARK_PREV = re.compile(rf"(?<![\w./+-])(?P<label>{_MARK_WORD})\s+$", re.I)
_MARK_NEXT = re.compile(
    rf"^\s*(?:,\s*(?:(?:and|saha|සහ|හා|மற்றும்)\s+)?|"
    rf"\s+(?:and|saha|සහ|හා|மற்றும்|or|හෝ|அல்லது)\s+|\s*[&/]\s*)(?P<label>{_MARK_WORD})", re.I,
)
_MARK_STOP = {
    "a", "an", "the", "this", "that", "these", "those", "and", "or", "for", "of", "to", "on", "in", "with",
    "than", "but", "not", "no", "is", "are", "has", "have", "what", "which", "any", "do", "does", "if",
    "all", "both", "each", "own", "my", "second", "other", "another", "different", "specific",
    "two", "three", "2", "3", "same", "one", "listed", "selected", "unselected", "current", "available",
    "stock", "availability", "price", "prices", "cost", "costs", "item", "unit", "selling", "only", "pick", "choose", "show", "tell",
    "looking", "said", "code", "sku", "yet", "wanted", "want", "need", "help", "please", "currently",
    "today", "now", "asking", "sells", "supply", "carries", "carrying",
    "deka", "dekak", "eka", "ekak", "eke", "ekata", "thiyenawada", "tiyenawada", "kiyada", "keeyada",
    "me", "ara", "oya", "gana", "nathnam", "saha", "dan", "danata", "කීයද", "මොන", "මේ", "ඒ", "වෙනත්",
    "වෙන", "දෙක", "දෙකට", "එක", "එකේ", "එකක්", "එකට", "වල", "වලින්", "සහ", "හා", "හෝ", "තියෙනවද",
    "තිබෙනවද", "මිල", "ගාණ", "ද", "දැන්", "දැනට",
    "இந்த", "அந்த", "எந்த", "வேறு", "ஒன்று", "இரண்டு", "என்ன", "எவ்வளவு", "மற்றும்", "அல்லது", "விலை",
    "கையிருப்பு", "இருப்பு", "கிடைக்குமா", "கிடைக்கிறதா", "இப்போது", "தற்போது",
}
_SKU_PARENS = re.compile(r"\(\s*sku\s*[#:=-]?\s*[a-z0-9][a-z0-9_.-]{2,32}\s*\)", re.I)
_NAMED_SIZE = re.compile(
    r"\b(?:size|sz)\s*[:=-]?\s*(?P<label>(?:xxs|xs|s|m|l|xl|xxl|[2-9]xl|"
    r"(?:eu|uk|us)\s*\d{1,3}(?:\.\d{1,2})?|\d{1,4}(?:\.\d{1,2})?\s*[- ]?(?:inch(?:es)?|mm|cm|ml|kg|gb|pack)))\b",
    re.I,
)
_COLORS = {
    "black": "Black", "white": "White", "red": "Red", "blue": "Blue", "green": "Green",
    "silver": "Silver", "grey": "Grey", "gray": "Gray", "brown": "Brown", "cream": "Cream",
    "pink": "Pink", "orange": "Orange", "yellow": "Yellow", "purple": "Purple", "navy": "Navy",
    "beige": "Beige", "කළු": "Black", "සුදු": "White", "රතු": "Red", "නිල්": "Blue",
    "கருப்பு": "Black", "வெள்ளை": "White", "சிவப்பு": "Red", "நீலம்": "Blue",
}
_COLOUR_PAIR = re.compile(
    r"(?<!\w)(?:" + "|".join(_COLORS) + r")\s+(?:and|saha|සහ|හා|மற்றும்)\s+(?:"
    + "|".join(_COLORS) + r")(?!\w)", re.I,
)
_EXPLICIT_COLOR = re.compile(
    r"\b(?:in|colou?r)\s*[:=-]?\s*(" + "|".join(_COLORS) + r")\b|("
    + "|".join(_COLORS) + r")(?=\s+(?:colou?r|option|variant|පාට|நிறம்)\b)", re.I,
)
_NEG_BEFORE = re.compile(
    r"\b(?:not(?: asking about)?|no|except|exclude|instead of|rather than|don't mean|do not mean)\s+(?:the\s+)?$", re.I,
)
_NEG_AFTER = re.compile(
    r"^\s+(?:(?:eka|gana|one|එක)\s+){0,2}(?:neme(?:i|yi)?|නෙමෙයි|නෙවෙයි|නොව|வேண்டாம்|அல்ல)(?!\w)", re.I,
)
_SINGLISH = re.compile(
    r"\b(?:eka|ekai|eke|thiyenawada|tiyenwada|kiyada|keeyada|penawa|nathnam|paata|ganna|wen wenama)\b", re.I,
)
_PUBLIC_LABEL = re.compile(r"^[^\r\n\t\u202a-\u202e\u2066-\u2069]{1,64}$")
_PRIVATE_COUNT_TEXT = re.compile(r"\b(?:[0-9]+\s+(?:units?\s+)?(?:in stock|left|remaining)|inventory count)\b", re.I)
_ALT_DIMENSION = ((re.compile(r"\bother colou?rs?\b|වෙන(?:ත්|ම)? පාට|வேறு நிறம்", re.I), "colour"),
                  (re.compile(r"\bother sizes?\b|වෙනත් ප්‍රමාණ|வேறு அளவு", re.I), "size"))


@dataclass(frozen=True)
class VariantRequest:
    question: str
    availability: bool
    price: bool
    shared_price_stock: bool
    pair_expected: bool
    ambiguity: bool
    compare: bool
    alternatives: bool
    alt_dimension: str | None
    force_choice: bool
    sku: str | None
    sku_label: str | None
    all_skus: tuple
    excluded_skus: tuple


def _key(text):
    return " ".join(unicodedata.normalize("NFKC", str(text or "")).translate(_DASHES).casefold().split())


def _pattern(label):
    phrase = re.escape(_key(label)).replace(r"\ ", r"[ ‐‑‒–—−-]+").replace(r"\-", r"[ ‐‑‒–—−-]+")
    return re.compile(rf"(?<!\w){phrase}(?!\w)", re.I)


def _located(text, label, *, sku=False):
    if not label or not _PUBLIC_LABEL.fullmatch(str(label)):
        return ()
    pattern = re.compile(rf"(?<!\w){re.escape(_key(label))}(?!\w)", re.I) if sku else _pattern(label)
    return tuple(match for match in pattern.finditer(text)
                 if not (_NEG_BEFORE.search(text[:match.start()]) or _NEG_AFTER.search(text[match.end():])))


def _negated(text, left, right):
    return bool(_NEG_BEFORE.search(text[:left]) or _NEG_AFTER.search(text[right:]))


def _sku_matches(text):
    return tuple(match for match in _SKU.finditer(text) if _key(match["label"]) not in _SKU_STOP)


def _blank(text, spans):
    if not spans:
        return text
    pieces = list(text)
    for left, right in spans:
        pieces[left:right] = " " * (right - left)
    return "".join(pieces)


def variant_request(message):
    if _ACTION.search(_BEFORE_ORDERING.sub(" ", message)):
        return None
    question = " ".join(unicodedata.normalize("NFKC", message).replace("’", "'").split())
    price_allowed = not (_BUDGET.search(question) or _NO_PRICE.search(question))
    shared_price_stock = bool(price_allowed and _SHARED_PRICE_STOCK.search(question))
    availability = bool(_AVAIL.search(question)) or shared_price_stock
    price = (bool(_PRICE.search(question)) and price_allowed
             and (not _STOCK_COUNT.search(question) or bool(_CLEAR_PRICE.search(question))))
    price |= shared_price_stock
    undecided = bool(_UNDECIDED.search(question))
    ambiguity = bool(_DEICTIC.search(question) or undecided)
    explicit = bool(_OPTION.search(question) or _SPOKEN.search(question) or _EXPLICIT_COLOR.search(question)
                    or shared_price_stock and _OPTION_JOIN.search(question))
    marked = _sku_matches(question)
    excluded = tuple(dict.fromkeys(_key(hit["label"]) for hit in marked if _negated(question, *hit.span())))
    if not explicit or not (availability or (ambiguity or excluded) and (_PRICE.search(question) or undecided)):
        return None
    unexcluded = [hit for hit in marked if not _negated(question, *hit.span())]
    all_skus = tuple(dict.fromkeys(_key(hit["label"]) for hit in unexcluded))
    # A conflicting or excluded code can never be a global listing anchor.
    sku = all_skus[0] if len(all_skus) == 1 and all_skus[0] not in excluded else None
    alt_dimension = next((name for detector, name in _ALT_DIMENSION if detector.search(question)), None)
    pair_expected = bool(_PAIR_SCOPE.search(question) or _COLOUR_PAIR.search(question))
    return VariantRequest(question, availability, price, shared_price_stock, pair_expected, ambiguity, bool(_BOTH.search(question)),
                          bool(_ALTERNATE.search(question)), alt_dimension, bool(undecided or _MULTIPLE_CHOICES.search(question)),
                          sku, unexcluded[0]["label"] if sku else None, all_skus, excluded)


def matching_variant_sku(products, sku):
    return [product for product in products if any(
        _key(row.get("sku")) == sku for row in product.get("variants") or []
    )]


def matching_variant_sku_pair(products, skus):
    if len(skus) != 2:
        return []
    return [product for product in products if all(
        sum(_key(row.get("sku")) == sku for row in product.get("variants") or []) == 1 for sku in skus
    )]


def variant_choice_locale(message, fallback):
    if re.search(r"[\u0d80-\u0dff]", message):
        return "si"
    if re.search(r"[\u0b80-\u0bff]", message):
        return "ta"
    if _SINGLISH.search(message):
        return "si-Latn"
    return fallback if fallback in _TEXT else "en"


_TEXT = {
    "en": (
        "Which option for {product} did you mean?", "Which option for {product} did you mean: {options}?",
        "{product} has more than one {option} option. Which SKU did you mean?",
        "{option} isn’t among the currently listed options for {product}, so it isn’t available to order.",
        "{product} · {option} is listed but currently out of stock.",
        "{product} · {option} is in stock.", "I can’t confirm current availability for {product} · {option}.",
        "Other in-stock options on this listing: {options}.",
    ),
    "si": (
        "{product} එකේ මොන option එකද අහන්නේ?", "{product} එකේ මොන option එකද අහන්නේ: {options}?",
        "{product} එකේ {option} කියලා options කීපයක් තියෙනවා. මොන SKU එකද අහන්නේ?",
        "{product} එකේ {option} option එක මේ listing එකේ දැනට නැහැ. ඒ නිසා දැනට ගන්න බැහැ.",
        "{product} · {option} listing එකේ තියෙනවා, ඒත් දැනට stock නැහැ.",
        "{product} · {option} දැනට stock තියෙනවා.", "{product} · {option} දැනට ගන්න තියෙනවද කියලා තහවුරු කරන්න බැහැ.",
        "මේ listing එකේ stock තියෙන වෙනත් options: {options}.",
    ),
    "si-Latn": (
        "{product} eke koi eka da oya ahanne?", "{product} eke koi eka da oya ahanne: {options}?",
        "{product} eke {option} options kihipayak thiyenawa. Mona SKU ekada oya ahanne?",
        "{product} eke {option} option eka dan ganna ba; danata listing eke na.",
        "{product} · {option} listed, eth danata stock na.",
        "{product} · {option} danata stock thiyenawa.", "{product} · {option} danata stock da kiyala confirm karanna ba.",
        "Me listing eke stock thiyena wena options: {options}.",
    ),
    "ta": (
        "{product} பொருளில் எந்த வகையைக் கேட்கிறீர்கள்?", "{product} பொருளில் எந்த வகையைக் கேட்கிறீர்கள்: {options}?",
        "{product} பொருளில் {option} என்ற பெயரில் ஒன்றுக்கு மேற்பட்ட வகைகள் உள்ளன. எந்த SKU எண்ணைக் கேட்கிறீர்கள்?",
        "{product} பொருளின் தற்போதைய பட்டியலில் {option} வகை இல்லை; இப்போது ஆர்டர் செய்யக் கிடைக்கவில்லை.",
        "{product} · {option} பட்டியலில் உள்ளது, ஆனால் இப்போது இருப்பில் இல்லை.",
        "{product} · {option} இப்போது இருப்பில் உள்ளது.", "{product} · {option} தற்போது இருப்பில் உள்ளதா என்று உறுதிப்படுத்த முடியவில்லை.",
        "இதே பட்டியலில் இருப்பிலுள்ள மற்ற வகைகள்: {options}.",
    ),
}


def _row_label(row):
    for key in ("size", "colourName", "colorName", "sku"):
        value = row.get(key)
        if (isinstance(value, str) and _PUBLIC_LABEL.fullmatch(value) and value.strip()
                and not _PRIVATE_COUNT_TEXT.search(value)):
            return value.strip()
    return ""


def _availability_status(row):
    value = row.get("availableStock")
    return 5 if type(value) is int and value > 0 else 4 if type(value) is int and value == 0 else 6


def _spoken_label(text):
    phrase = _SPOKEN.search(text)
    if phrase:
        return phrase["label"].strip(), None
    if explicit := _NAMED_SIZE.search(text):
        return explicit["label"].strip(), None
    if colour := _EXPLICIT_COLOR.search(text):
        return _COLORS.get(_key(colour[1] or colour[2])), colour.span(1 if colour[1] else 2)
    return None, None


def _label_key(label):
    # Only allow spacing changes in an exact unit-qualified size. Never
    # collapse a different scale or adjust a numeric size/SKU value.
    key = re.sub(r"[ -]+", " ", _key(label))
    return re.sub(r"(?<=\d) +(?=(?:inches?|in|mm|cm|ml|l|kg|gb|tb|pack)\b)", "", key)


def _same_dimension(row, dimension):
    label = _key(_row_label(row))
    is_colour = bool(row.get("colourName") or row.get("colorName") or label in _COLORS
                     or label.split() and label.split()[-1] in _COLORS)
    if dimension == "colour":
        return is_colour
    if dimension == "size":
        return bool(row.get("size") and not is_colour)
    return True


_MIXED_TEXT = {
    "en": ("Price: {amount}.", "Posted price: {amount} (not currently buyable).",
           "I can’t confirm a current buyable price.", "Which exact listing are these options for?"),
    "si": ("මිල: {amount}.", "ලැයිස්තුගත මිල: {amount} (දැනට ගන්න බැහැ).",
           "දැනට ගන්න පුළුවන් මිලක් තහවුරු කරන්න බැහැ.", "මේ options දෙක මොන listing එකේද?"),
    "si-Latn": ("Price eka: {amount}.", "Listing price eka: {amount} (dan ganna ba).",
                "Danata ganna puluwan price eka confirm karanna ba.", "Me options deka mona listing ekeda?"),
    "ta": ("விலை: {amount}.", "பட்டியலிடப்பட்ட விலை: {amount} (இப்போது வாங்க முடியாது).",
           "தற்போதைய வாங்கக்கூடிய விலையை உறுதிப்படுத்த முடியவில்லை.", "இந்த வகைகள் எந்தப் பட்டியலைச் சேர்ந்தவை?"),
}


def variant_listing_prompt(locale):
    return _MIXED_TEXT.get(locale, _MIXED_TEXT["en"])[3]


def _priced_availability(product, row, phrases, locale, currency, *, include_sku=False, include_unknown_price=True):
    status = _availability_status(row)
    display = _row_label(row)
    if include_sku:
        display = f"{display} (SKU {row['sku']})"
    availability = phrases[status].format(product=product["name"], option=display)
    buyable, posted, price_unknown, _ = _MIXED_TEXT.get(locale, _MIXED_TEXT["en"])
    amount = row.get("sellingPriceMinor")
    if not listing_row_currency_matches(row, currency) or type(amount) is not int or amount <= 0 or status == 6:
        return f"{availability} {price_unknown}" if include_unknown_price else availability
    major, minor = divmod(amount, 100)
    price = (buyable if status == 5 else posted).format(amount=f"LKR {major:,}.{minor:02d}")
    return f"{availability} {price}"


def _unique_pair(text, hits):
    # Multiple matching rows on one label are a set, not two requests.
    # Labels and SKUs in one option phrase must identify the same row.
    by_span = {}
    rows = {}
    for left, right, row in hits:
        ident = _key(row.get("id")) or _key(_row_label(row))
        by_span.setdefault((left, right), set()).add(ident)
        rows[ident] = row
    groups = []
    last_end = None
    for (left, right), candidates in sorted(by_span.items()):
        if last_end is None or _OPTION_JOIN.search(text[last_end:left]):
            groups.append(set(candidates))
        else:
            groups[-1] &= candidates
        last_end = right
    if len(groups) != 2 or any(len(group) != 1 for group in groups):
        return None
    order = [next(iter(group)) for group in groups]
    return [rows[ident] for ident in order] if len(set(order)) == 2 else None


def _has_unbound_marked_colour(text, hits):
    for match in _EXPLICIT_COLOR.finditer(text):
        left, right = match.span(1 if match[1] else 2)
        if _NEG_BEFORE.search(text[:left]) or _NEG_AFTER.search(text[right:]):
            continue
        if not any(start <= left and right <= end for start, end, _ in hits):
            return True
    return False


def variant_identity_prompt(locale):
    return {
        "en": "Which listing and exact option did you mean?",
        "si": "මොන listing එකේ මොන option එකද අහන්නේ?",
        "si-Latn": "Mona listing eke mona option ekada oya ahanne?",
        "ta": "எந்தப் பட்டியலில் எந்த வகையைக் கேட்கிறீர்கள்?",
    }.get(locale, "Which listing and exact option did you mean?")


def _marked_label_spans(text):
    """Nearby label tokens and adjacent list members, never free-text guesses."""
    def usable(label):
        key = _key(label).rstrip(".")
        return bool(key and key not in _MARK_STOP and not re.fullmatch(_MARKER, key, re.I))

    marker_text = _blank(text, [hit.span() for hit in _SKU_PARENS.finditer(text)])
    for match in _MARK_LEFT.finditer(marker_text):
        if not usable(match["label"]):
            continue
        left, right = match.span("label")
        yield left, left + len(marker_text[left:right].rstrip("."))
        if re.fullmatch(_TYPED_MARKER, match["marker"], re.I):
            # A typed compound such as Ocean Blue colour is not the
            # publicly listed Blue unless the full description agrees.
            for _ in range(2):
                earlier = _MARK_PREV.search(marker_text[:left])
                if earlier is None or not usable(earlier["label"]):
                    break
                left, right = earlier.span("label")
                yield left, left + len(earlier["label"].rstrip("."))
        # "Red, Blue and Teal options": the shared marker binds every
        # separately named choice, not only the options we were able to find.
        for _ in range(5):
            previous = _MARK_JOIN.search(marker_text[:left])
            if previous is None or not usable(previous["label"]):
                break
            left, right = previous.span("label")
            yield left, left + len(marker_text[left:right].rstrip("."))
    for match in _MARK_RIGHT.finditer(marker_text):
        label = match["label"]
        if not usable(label):
            continue
        left, right = match.span("label")
        yield left, left + len(label.rstrip("."))
        if re.search(r"[:=]", marker_text[match.end("marker"):left]):
            # A marked list can follow its label, not only precede it.
            for _ in range(5):
                following = _MARK_NEXT.search(marker_text[right:])
                if following is None or not usable(following["label"]):
                    break
                left, right = (right + index for index in following.span("label"))
                yield left, left + len(following["label"].rstrip("."))


def _has_unbound_marked_label(text, hits):
    for left, right in set(_marked_label_spans(text)):
        if not _negated(text, left, right) and not any(start <= left and right <= end for start, end, _ in hits):
            return True
    return False


def _single_stock_colour_evidence(product, request, text, locale):
    # Keep the existing description parser and its source priority. The
    # second parser confirms this is availability rather than a price ask;
    # its single known colour alone cannot authorize dropping marked others.
    ask = variant_question(request.question, product)
    if not ask or ask[0] != "stock" or ask[2] or len(ask[1]) != 1:
        return None, None, False
    label, row = ask[1][0]
    if row is not None or not (attribution := exclusive_description_colour_text(product, label, locale)):
        return None, None, False
    extra_label = any(
        not _negated(text, left, right)
        and _label_key(_COLORS.get(_key(text[left:right]), text[left:right])) != _label_key(label)
        for left, right in _marked_label_spans(text)
    )
    return label, attribution, extra_label or request.compare


def variant_choice_reply(product, request, locale, *, currency="LKR", include_unknown_price=True):
    phrases = _TEXT.get(locale, _TEXT["en"])
    rows = [row for row in product.get("variants") or [] if _row_label(row)]
    if not rows and not product.get("hasSizes"):
        return None
    text = request.question
    if set(request.all_skus).intersection(request.excluded_skus):
        return phrases[0].format(product=product["name"]), True
    # Mask the entire negative marker before locating catalogue labels. The
    # bare code's own prefix ("not SKU ") is not a positive mention.
    text = _blank(text, [hit.span() for hit in _sku_matches(text) if _negated(text, *hit.span())])
    names = [label for label in (product.get("name"), product.get("shortCode")) if label]
    if (request.price or request.availability) and any(_pattern(label).search(text) for label in names):
        if not any(_located(text, label) for label in names):
            return variant_listing_prompt(locale), True
    for label in names:
        text = _pattern(label).sub(" ", text)

    located = []
    for row in rows:
        for label, sku in ((_row_label(row), _row_label(row) == row.get("sku")), (row.get("sku"), True)):
            for match in _located(text, label, sku=sku):
                located.append((match.start(), match.end(), row))
    for left, right in set(_marked_label_spans(text)):
        label = _key(text[left:right])
        translated = _COLORS.get(label)
        if translated and label != _key(translated) and not _negated(text, left, right):
            located.extend((left, right, row) for row in rows if _label_key(_row_label(row)) == _label_key(translated))
    strongest = [(left, right, row) for left, right, row in located if not any(
        outer_left <= left and right <= outer_right and (outer_left, outer_right) != (left, right)
        for outer_left, outer_right, _ in located
    )]
    found = {_key(row.get("id")) or _key(_row_label(row)): row for _, _, row in sorted(strongest, key=lambda hit: hit[:2])}
    picked = list(found.values())
    all_labels = list(dict.fromkeys(_row_label(row) for row in rows))
    if (request.excluded_skus and (not picked and not request.sku
                                  or any(_key(row.get("sku")) in request.excluded_skus for row in picked))):
        return phrases[0].format(product=product["name"]), True
    mixed = request.price and request.availability
    if (request.all_skus or mixed and not request.alternatives) and _has_unbound_marked_label(text, strongest):
        return phrases[0].format(product=product["name"]), True
    if mixed and not request.shared_price_stock and not request.alternatives:
        if len({_label_key(_row_label(row)) for row in picked}) > 1 or len(request.all_skus) > 1:
            # Independent scopes ("price of Red, is Blue in stock?") are not
            # a shared request for both facts about one guessed option.
            return phrases[0].format(product=product["name"]), True

    if request.shared_price_stock and (request.pair_expected or len(picked) > 1 or len(request.all_skus) > 1):
        ordered = _unique_pair(text, strongest)
        if request.all_skus and (not ordered or not set(request.all_skus) <= {_key(row.get("sku")) for row in ordered}):
            ordered = None
        if not ordered or _has_unbound_marked_colour(text, strongest):
            return phrases[0].format(product=product["name"]), True
        same_label = _label_key(_row_label(ordered[0])) == _label_key(_row_label(ordered[1]))
        if same_label and not all(isinstance(row.get("sku"), str) and _PUBLIC_LABEL.fullmatch(row["sku"])
                                  and not _PRIVATE_COUNT_TEXT.search(row["sku"]) for row in ordered):
            return phrases[0].format(product=product["name"]), True
        return "\n".join(_priced_availability(product, row, phrases, locale, currency, include_sku=same_label,
                                                    include_unknown_price=include_unknown_price)
                          for row in ordered), False

    explicit_rows = [row for row in rows if request.sku and request.sku == _key(row.get("sku"))]
    if len(explicit_rows) == 1:
        exact = explicit_rows[0]
        label = _key(_row_label(exact))
        if not request.alternatives and any(_key(_row_label(row)) != label for row in picked if row != exact):
            return phrases[0].format(product=product["name"]), True
        if not request.alternatives:
            picked = [exact]
    elif len(explicit_rows) > 1:
        labels = list(dict.fromkeys(_row_label(row) for row in explicit_rows))
        if 1 < len(labels) <= 3:
            return phrases[1].format(product=product["name"], options=" / ".join(labels)), True
        return phrases[0].format(product=product["name"]), True

    spoken, colour_span = _spoken_label(text)
    if colour_span and any(left <= colour_span[0] and colour_span[1] <= right
                           and (left, right) != colour_span for left, right, _ in strongest):
        # "Dark Grey colour" names the full label rather than generic Grey.
        spoken = None
    if spoken and not request.alternatives:
        # A complete requested label is not a neighbouring colour token or
        # the same number in another size system.
        spoken_rows = [row for row in rows if _label_key(_row_label(row)) == _label_key(spoken)
                       or _key(row.get("sku")) == _key(spoken)]
        if len(explicit_rows) == 1:
            if explicit_rows[0] not in spoken_rows:
                return phrases[0].format(product=product["name"]), True
            picked = explicit_rows
        else:
            picked = spoken_rows
    missing = (f"SKU {request.sku_label}" if request.sku and not explicit_rows else spoken
               if spoken and not any(_label_key(_row_label(row)) == _label_key(spoken)
                                     or _key(row.get("sku")) == _key(spoken) for row in rows) else None)

    if len(picked) > 1 and len({_key(_row_label(row)) for row in picked}) == 1:
        return phrases[2].format(product=product["name"], option=_row_label(picked[0])), True
    if (request.ambiguity and not request.compare and not request.alternatives and not missing
            and not (request.sku and len(explicit_rows) == 1)
            and (request.force_choice or len(picked) > 1 or (not picked and (len(rows) > 1 or product.get("hasSizes"))))):
        labels = list(dict.fromkeys(_row_label(row) for row in picked)) or all_labels
        if len(labels) <= 1 or len(labels) > 3:
            return phrases[0].format(product=product["name"]), True
        return phrases[1].format(product=product["name"], options=" / ".join(labels)), True
    # An exact price remains with the existing cents-aware quote path.
    if not request.availability:
        return None
    attribution = None
    if not picked and not (mixed or request.all_skus or request.excluded_skus
                           or request.alternatives or request.ambiguity or _STOCK_COUNT.search(text)):
        marked = sorted({(left, right) for left, right in _marked_label_spans(text)
                         if not _negated(text, left, right)})
        marked_pair = request.pair_expected or any(
            _OPTION_JOIN.search(text[end:start]) for (_, end), (start, _) in zip(marked, marked[1:])
        )
        if marked_pair and any(
            exclusive_description_colour_text(product, colour, locale)
            for left, right in marked if (colour := _COLORS.get(_key(text[left:right])))
        ):
            # Do not drop either explicitly named option or replace both
            # with a description about a different colour. Unrelated option
            # topics (for example payment methods) stay with their own route.
            return phrases[0].format(product=product["name"]), True
        label, seller_text, incomplete = _single_stock_colour_evidence(product, request, text, locale)
        if incomplete:
            return phrases[0].format(product=product["name"]), True
        if missing and label and _label_key(missing) == _label_key(label):
            attribution = seller_text
    if not picked and not missing:
        return None
    if len(picked) > 1 and not (request.alternatives or request.compare):
        return phrases[1].format(product=product["name"], options=" / ".join(_row_label(row) for row in picked[:3])), True

    output = [phrases[3].format(product=product["name"], option=missing)] if missing else []
    if attribution:
        output.append(attribution)
    # When a single exact option is identified, honour both of the buyer's
    # questions even if the price and stock words are in separate sentences.
    if request.price and len(picked) == 1 and not missing and not request.alternatives:
        output.append(_priced_availability(product, picked[0], phrases, locale, currency,
                                           include_unknown_price=include_unknown_price))
    else:
        output.extend(phrases[_availability_status(row)].format(
            product=product["name"], option=_row_label(row),
        ) for row in picked[:3])
    if request.alternatives and len(picked) <= 1 and (missing or picked and _availability_status(picked[0]) != 5):
        # Only adjacent current publicly buyable options when specifically
        # requested; never silently substitute or suggest another listing.
        alternate_labels = list(dict.fromkeys(_row_label(row) for row in rows if row not in picked
                                              and _availability_status(row) == 5
                                              and _same_dimension(row, request.alt_dimension)))
        if alternate_labels:
            output.append(phrases[7].format(options=" / ".join(alternate_labels[:2])))
    return "\n".join(output), False
