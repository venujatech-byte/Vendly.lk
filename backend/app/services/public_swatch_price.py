"""Quote the exact, separately advertised shop LKR price of one sample size."""
from dataclasses import dataclass
from decimal import Decimal
import re
import unicodedata


_TITLE = r"(?P<title>[^,.!?;:/\n]{1,160}?)"
_NUMBER = r"(?:0|[1-9][0-9]{0,2})(?:\.[0-9]{1,2})?"
_CM = r"cm|centimet(?:re|er)s?|සෙන්ටිමීටර්|செ\.மீ\.?"
_MM = r"mm|millimet(?:re|er)s?|මිලිමීටර්|மி\.மீ\.?"
_UNIT = rf"(?:{_CM}|{_MM})"
_SIZE = rf"(?P<size>{_NUMBER})\s*(?P<unit>{_UNIT})"
_SIZE_FIRST_SI = rf"(?P<unit>{_UNIT})\s*(?P<size>{_NUMBER})"
_QUESTIONS = (
    ("en", rf"how much is (?:the |a )?{_SIZE} {_TITLE} (?:test |fabric )?(?:sample )?swatch"
           r"(?:,? not the (?:fabric|price) per metre)?"),
    ("en", rf"what is the (?:separate )?price of (?:the |a )?{_SIZE} (?:test |fabric )?(?:sample )?swatch for {_TITLE}"),
    ("en", rf"(?:how much is|what is the (?:separate )?price of) (?:the |a )?{_SIZE} "
           r"(?:test |fabric )?(?:sample )?swatch(?:,? not the (?:fabric|price) per metre)?"),
    ("si", rf"{_TITLE} එකේ {_SIZE_FIRST_SI} සාම්පල කැබැල්ල(?:ේ මිල)? කීයද(?:[?.] මීටරයක මිල නෙවෙයි)?"),
    ("si", rf"{_TITLE} එකේ {_SIZE} සාම්පල කැබැල්ල(?:ේ මිල)? කීයද(?:[?.] මීටරයක මිල නෙවෙයි)?"),
    ("si-Latn", rf"fabric eka balanna {_SIZE} (?:sample )?swatch eka price eka kiyada,? metre eke gana nemei?"),
    ("si-Latn", rf"{_TITLE} eke {_SIZE} (?:sample )?swatch (?:eka|eke) (?:price|gana) eka (?:kiyada|keeyada)"
                r"(?:,? metre eke gana nemei?)?"),
    ("ta", rf"{_TITLE}(?:-இன்| இன்) {_SIZE} துணி மாதிரிக்குத் தனி விலை என்ன"),
)
_FRAMES = tuple((locale, re.compile(frame)) for locale, frame in _QUESTIONS)
_UNBOUND_TITLE = re.compile(
    r"^(?:my|our|this|that|your|first|second|older|earlier|previous)\b"
    r"|\b(?:receipt|refund|bank|account|order|shipping|delivery|checkout|and|or|versus|with|without|compare|stock)\b"
    r"| සහ | හෝ | மற்றும் | அல்லது "
)
_CM_ONLY = re.compile(_CM)
_ANY_SIZE = re.compile(rf"(?<![0-9.]){_SIZE}(?![\w.])")
_SAMPLE = re.compile(r"\b(?:swatch(?:es)?|fabric samples?|test samples?|sample pieces?)\b|සාම්පල|துணி மாதிரி")
_UNSCOPED_PRICE = re.compile(
    r"\b(?:price[sd]?|costs?|free|inclusive|not (?:offered|sold|available|published)"
    r"|no longer|only|instead|lkr|usd|rs\.?|(?:is|are) (?:not|unavailable))\b|මිල|விலை"
)
_UNPUBLISHED = re.compile(r"^(?:example|sample wording|draft|not (?:confirmed|final))\b")
_CONDITION = re.compile(
    r"^(?:except(?:ion)?|unless|otherwise|however|but|only (?:if|when|after)"
    r"|subject to|priced separately only|this (?:only applies|does not apply|price is conditional))\b"
)
_MONEY = r"(?P<amount>(?:0|[1-9][0-9]{0,6}|[1-9][0-9]{0,2}(?:,[0-9]{3}){1,2})(?:\.[0-9]{1,2})?)"
_TERMS = (
    re.compile(rf"(?:the )?listing offers (?:a |the )?{_SIZE} (?:test |fabric )?(?:sample )?swatch separately at lkr {_MONEY}[.]?"),
    re.compile(rf"(?:a |the )?{_SIZE} (?:test |fabric )?(?:sample )?swatch is sold separately for lkr {_MONEY}[.]?"),
    re.compile(rf"separately priced sample: {_SIZE} (?:test |fabric )?swatch for lkr {_MONEY}[.]?"),
)


def _key(text):
    return " ".join(unicodedata.normalize("NFKC", text).replace("’", "'").casefold().split())


def _measured(match):
    return Decimal(match["size"]), "cm" if _CM_ONLY.fullmatch(match["unit"]) else "mm"


@dataclass(frozen=True)
class PublicSwatchPrice:
    locale: str
    title: str | None
    size: str
    unit: str

    def listing(self, products, session):
        if self.title:
            matches = [p for p in products if isinstance(value := p.get("name"), str) and _key(value) == self.title]
        else:
            # Never borrow a similarly sized sample from an older card or a
            # multi-item shortlist. Require the existing active selection.
            product_id = session.get("selectedProductId")
            detail = session.get("detailProductId")
            shown = session.get("lastShownProductIds") or []
            if not product_id or detail not in (None, product_id) or shown not in ([], [product_id]):
                return None
            matches = [p for p in products if p.get("id") == product_id]
        return matches[0] if len(matches) == 1 else None


def public_swatch_price_question(message):
    text = _key(message).rstrip("?.!？")
    for locale, frame in _FRAMES:
        if match := frame.fullmatch(text):
            title = match.groupdict().get("title")
            amount, unit = _measured(match)
            if amount <= 0 or title and (_UNBOUND_TITLE.search(title) or not any(ch.isalpha() for ch in title)):
                continue
            return PublicSwatchPrice(locale, title, match["size"], unit)
    return None


def _lkr_compatible(record):
    currency = record.get("currency")
    return currency in (None, "") or isinstance(currency, str) and currency.strip().casefold() == "lkr"


def published_swatch_price_minor(product, business, question):
    """A primary-description quote for a size, never the product/variant rate."""
    if product is None or not (_lkr_compatible(product) and _lkr_compatible(business)):
        return None
    source = product.get("description")
    if not isinstance(source, str) or len(source) > 4000:
        return None
    requested = Decimal(question.size), question.unit
    amounts = set()
    previous_target = False
    for part in re.split(r"\n+|(?<=[.!?。])\s+", source):
        line = _key(part).lstrip("•*- ")
        if not line:
            continue
        if _UNPUBLISHED.search(line) or previous_target and _CONDITION.search(line):
            return None
        previous_target = False
        match = next((match for frame in _TERMS if (match := frame.fullmatch(line))), None)
        if match:
            if _measured(match) == requested:
                # The grammar permits cents only; no conversion or rounding.
                amount = int(Decimal(match["amount"].replace(",", "")) * 100)
                if amount <= 0:
                    return None
                amounts.add(amount)
                previous_target = True
        elif _SAMPLE.search(line):
            sizes = {_measured(m) for m in _ANY_SIZE.finditer(line)}
            if requested in sizes or not sizes and _UNSCOPED_PRICE.search(line):
                return None
    return next(iter(amounts)) if len(amounts) == 1 else None


_TEXT = {
    "en": ("The seller lists the {size} {unit} swatch separately at {price}.",
           "I can’t confirm a published price for that {size} {unit} swatch."),
    "si": ("කඩේ ලැයිස්තුවේ {size} {unit} සාම්පල කැබැල්ලේ වෙනම මිල {price} කියලා සඳහන්.",
           "ඒ {size} {unit} සාම්පල කැබැල්ලට කඩේ පළ කරපු මිලක් තහවුරු කරන්න බැහැ."),
    "si-Latn": ("Shop eke listing eke {size} {unit} swatch eka wenama {price} kiyala dala thiyenawa.",
               "E {size} {unit} swatch eke price eka shop listing eken thahawuru karanna ba."),
    "ta": ("கடையின் பட்டியலில் {size} {unit} துணி மாதிரியின் தனி விலை {price} என்று உள்ளது.",
           "அந்த {size} {unit} துணி மாதிரிக்குக் கடை வெளியிட்ட விலையை உறுதிப்படுத்த முடியவில்லை."),
}


def swatch_price_reply(question, amount, locale):
    known, unknown = _TEXT[locale]
    if amount is None:
        return unknown.format(size=question.size, unit=question.unit)
    major, cents = divmod(amount, 100)
    return known.format(size=question.size, unit=question.unit, price=f"LKR {major:,}.{cents:02d}")
