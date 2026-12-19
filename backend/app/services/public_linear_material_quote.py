"""Estimate seller-listed material only; never order or promise a measured cut."""
from dataclasses import dataclass
import re
import unicodedata


_TITLE = r"(?P<title>[^,.!?;:/\n]{1,160}?)"
_NUMBER = r"(?:0|[1-9][0-9]{0,2})(?:\.[0-9]{1,3})?"
_LENGTH = rf"(?P<length>{_NUMBER})"
_METRE = r"met(?:re|er)s?"
_QUESTIONS = (
    ("en", rf"what(?:'s| is) the material price for {_LENGTH}\s+(?:linear )?{_METRE} of {_TITLE}"
           r",? excluding (?:delivery|shipping)(?: (?:fees?|charges?))?"),
    ("en", rf"how much is {_LENGTH}\s+(?:linear )?{_METRE} of {_TITLE} for the fabric only"
           r",? excluding (?:delivery|shipping)(?: (?:fees?|charges?))?"),
    ("si-Latn", rf"{_TITLE} eke {_LENGTH}\s*(?:m|{_METRE}) cut eke redi (?:gana|gaana|mila) witharai (?:kiyada|keeyada)"
                r"[?.;] delivery eka epa"),
    ("si", rf"{_TITLE} රෙදි මීටර් {_LENGTH}\s*කට රෙදිවල මිල විතරක් කීයද"
           r"[?.;] (?:ඩිලිවරි|බෙදාහැරීමේ) ගාස්තු ගණන් කරන්න එපා"),
    ("ta", rf"{_TITLE}(?:-க்கு| க்கு) {_LENGTH} மீட்டர் துணியின் விலை மட்டும் என்ன"
           r"[?.;] விநியோகக் கட்டணத்தைச் சேர்க்க வேண்டாம்"),
)
_FRAMES = tuple((locale, re.compile(frame)) for locale, frame in _QUESTIONS)
_UNBOUND_TITLE = re.compile(
    r"^(?:my|our|this|that|your|first|second|older|earlier|previous)\b"
    r"|\b(?:receipt|refund|bank|account|order|shipping|delivery|checkout|buy|book|and|or|versus|with|without|"
    r"compare|stock|size|colour|color|variant|fits?|swatch|sample)\b"
    r"| සහ | හෝ | සාම්පල | மற்றும் | அல்லது |மாதிரி"
)
_MONEY = r"(?P<amount>(?:0|[1-9][0-9]{0,6}|[1-9][0-9]{0,2}(?:,[0-9]{3}){1,2})(?:\.[0-9]{1,2})?)"
_RATE = re.compile(
    rf"(?:(?:the )?posted price is |(?:the )?fabric costs )?lkr {_MONEY} per linear {_METRE}"
    rf"(?: of {_TITLE})?[.]?"
)
_CUT_RULE = re.compile(
    rf"(?:orders|cut lengths) are cut in (?P<step>half[- ]{_METRE}|{_NUMBER} {_METRE}) increments,"
    rf" with a (?P<minimum>{_NUMBER}) {_METRE} minimum[.]?"
)
_ESCALATING_RATE = re.compile(
    r"\bper (?:linear |square )?met(?:re|er)s?\b|\bper (?:m|kg|g|lb|kilograms?|grams?|yards?|foot|feet)\b"
    r"|\b(?:m²|m2)\b"
)
_RATE_CUE = re.compile(r"\b(?:price|rate|costs?|lkr|usd|rs\.?|charge|priced)\b")
_CUT_CUE = re.compile(r"\b(?:minimum|increments?|multiples|cut lengths? (?:only|must)|step size)\b")
_CUT_EXAMPLE = re.compile(r"^(?:example|draft|sample wording|not (?:confirmed|final))\b")
_CONDITION = re.compile(
    r"^(?:except(?:ion)?|unless|otherwise|however|but|only (?:if|when|after)|subject to|"
    r"(?:this|that) (?:rate|minimum|only applies|does not apply))\b"
)


def _key(text):
    return " ".join(unicodedata.normalize("NFKC", text).replace("’", "'").casefold().split())


def _scaled(token, digits):
    # All call sites use bounded ASCII decimal captures, never floats.
    whole, _, fraction = token.partition(".")
    return int(whole.replace(",", "")) * 10**digits + int(fraction.ljust(digits, "0"))


def _display_length(value):
    whole, dec = divmod(value, 1000)
    return f"{whole}.{dec:03d}".rstrip("0").rstrip(".")


@dataclass(frozen=True)
class MaterialQuoteQuestion:
    title: str
    length_thousandths: int
    locale: str

    def listing(self, products):
        matches = [item for item in products if isinstance(name := item.get("name"), str)
                   and _key(name) == self.title]
        return matches[0] if len(matches) == 1 else None


def public_linear_material_question(message):
    for locale, frame in _FRAMES:
        if m := frame.fullmatch(_key(message).rstrip("?.!？")):
            title = m["title"]
            metres = _scaled(m["length"], 3)
            if metres > 0 and not _UNBOUND_TITLE.search(title) and any(ch.isalpha() for ch in title):
                return MaterialQuoteQuestion(title, metres, locale)
    return None


def _lkr_compatible(record):
    currency = record.get("currency")
    return currency in (None, "") or isinstance(currency, str) and currency.strip().casefold() == "lkr"


@dataclass(frozen=True)
class MaterialQuote:
    amount_minor: int | None = None
    limitation: str = ""
    metres: int = 0


def published_linear_material_quote(product, business, question):
    """Use only one primary linear rate and a complete published cut rule."""
    unknown = MaterialQuote()
    if product is None or not (_lkr_compatible(product) and _lkr_compatible(business)):
        return unknown
    source = product.get("description")
    if not isinstance(source, str) or len(source) > 4000:
        return unknown
    rates, cuts = set(), set()
    just_used = False
    for part in re.split(r"\n+|(?<=[.!?。])\s+", source):
        line = _key(part).lstrip("•*- ")
        if not line:
            continue
        if _CUT_EXAMPLE.search(line) or just_used and _CONDITION.search(line):
            return unknown
        just_used = False
        if m := _RATE.fullmatch(line):
            if m["title"] not in (None, question.title):
                return unknown
            value = _scaled(m["amount"], 2)
            if value <= 0:
                return unknown
            rates.add(value)
            just_used = True
        elif m := _CUT_RULE.fullmatch(line):
            step = 500 if m["step"].startswith("half") else _scaled(m["step"].split()[0], 3)
            minimum = _scaled(m["minimum"], 3)
            if step <= 0 or minimum <= 0 or minimum % step:
                return unknown  # Don't guess a starting grid for cuts.
            cuts.add((step, minimum))
            just_used = True
        elif (_ESCALATING_RATE.search(line) and _RATE_CUE.search(line)) or _CUT_CUE.search(line):
            return unknown
    if len(rates) != 1 or len(cuts) != 1:
        return unknown
    (step, minimum), = cuts
    if question.length_thousandths < minimum:
        return MaterialQuote(limitation="minimum", metres=minimum)
    if question.length_thousandths % step:
        return MaterialQuote(limitation="increment", metres=step)
    amount, remainder = divmod(next(iter(rates)) * question.length_thousandths, 1000)
    return MaterialQuote(amount) if amount > 0 and not remainder else unknown


_COPY = {
    "en": ("Material estimate for {length} m: {price}, excluding delivery.",
           "I can’t confirm a material-only estimate for that length from the seller’s listing.",
           "The seller lists a minimum length of {limit} m. I can’t quote the shorter length.",
           "The seller lists cuts in {limit} m steps, so I can’t quote that length."),
    "si": ("ඩිලිවරි ගාස්තු නැතුව, මීටර් {length}කට රෙදිවල ඇස්තමේන්තු මිල {price}.",
           "ඒ දිගට රෙදිවල ඇස්තමේන්තු මිල විතරක් කඩේ ලැයිස්තුවෙන් තහවුරු කරන්න බැහැ.",
           "කඩේ සඳහන් කරන අවම දිග මීටර් {limit}යි. ඊට අඩු දිගට මිලක් කියන්න බැහැ.",
           "කඩේ සඳහන් කරන්නේ මීටර් {limit} බැගින් කපන බවයි. ඔයා අහන දිගට මිලක් කියන්න බැහැ."),
    "si-Latn": ("{length} m redi walata witharak estimate eka {price}. Delivery eka mekata athulath na.",
               "E diga ta redi witharak estimate eka shop listing eken thahawuru karanna ba.",
               "Shop eke minimum diga {limit} m kiyala dala thiyenawa. Ita adu digata price ekak kiyanna ba.",
               "Shop eke kapana wenasa {limit} m kiyala dala thiyenawa. Ahapu digata price ekak kiyanna ba."),
    "ta": ("{length} மீட்டர் துணிக்கான மதிப்பீடு {price}; விநியோகக் கட்டணம் சேர்க்கப்படவில்லை.",
           "அந்த நீளத்துக்குத் துணியின் விலையை மட்டும் கடையின் பட்டியலிலிருந்து உறுதிப்படுத்த முடியவில்லை.",
           "கடை குறிப்பிட்ட குறைந்தபட்ச நீளம் {limit} மீட்டர். அதைவிடக் குறைந்த நீளத்துக்கு விலை சொல்ல முடியவில்லை.",
           "கடை {limit} மீட்டர் அளவுகளாகக் குறிப்பிடுகிறது. கேட்ட நீளத்துக்கு விலை சொல்ல முடியவில்லை."),
}


def public_linear_material_reply(question, quote, locale):
    known, unknown, minimum, increment = _COPY[locale]
    if quote.limitation:
        return (minimum if quote.limitation == "minimum" else increment).format(limit=_display_length(quote.metres))
    if quote.amount_minor is None:
        return unknown
    major, cents = divmod(quote.amount_minor, 100)
    return known.format(length=_display_length(question.length_thousandths), price=f"LKR {major:,}.{cents:02d}")
