"""Extract an advisory parcel assumption without changing a checkout."""
from dataclasses import dataclass
from decimal import Decimal
import re
import unicodedata

from app.services.courier_service import DISTRICT_ALIASES, DISTRICT_SLUGS


MAX_ESTIMATE_KG = 100
_KG = r"(?:kg|kilos?|kilograms?|කිලෝ(?:ග්‍රෑම්)?|கிலோ(?:கிராம்)?)"
_GRAM = r"(?:g|grams?|ග්‍රෑම්|கிராம்)"
_WEIGHT = re.compile(
    rf"(?<![\w.,/+−-])(?P<number>[+−-]?(?:[0-9]+(?:[.,][0-9]+)*|[.,][0-9]+))"
    rf"\s*(?P<unit>{_KG}|{_GRAM})(?!\w)", re.I,
)
_KILOGRAMS = re.compile(_KG, re.I)
_ASSUMPTION = re.compile(
    r"\b(?:assume|assuming|suppose|imagining|hypothetically|what if|kiyala (?:hithanna|hitanna|hithamu))\b|"
    r"(?:කියලා හිතන්න|කියලා හිතමු|என்று வைத்துக்கொள்வோம்|என்று எடுத்துக்கொள்ளுங்கள்)", re.I,
)
_PACKED_PARCEL = re.compile(r"^\s*(?:parcel|package|පාර්සලයක්?|பார்சல்)(?!\w)", re.I)
_QUANTITY_BEFORE = re.compile(r"(?:[0-9][,/]?\s+|\b[0-9]+\s*[x×]\s*)$", re.I)
_WEIGHT_IF = re.compile(r"^\s*(?:nam|නම්|என்றால்)(?!\w)", re.I)
_IF_BEFORE = re.compile(
    r"\bif(?:\s+(?:the|a|my|this|packed|parcel|package|weighs?|weight|weighing|is|were|we|use|it|weighed)){0,8}\s*$",
    re.I,
)
_PARCEL = re.compile(
    r"\b(?:packed|pack\s+weight|parcel|package)\b|පාර්සල|பார்சல்", re.I,
)
_DELIVERY = re.compile(
    r"\b(?:delive(?:r|red|ry)|ship(?:ping)?|courier|postage)\b|ඩිලිවරි|බෙදාහැරීම|කුරියර්|டெலிவரி|கூரியர்",
    re.I,
)
_RATE_ASK = re.compile(
    r"\b(?:how much|costs?|rates?|fees?|charges?|total|kiyada|keeyada|kiyak|keeyak|kochchara(?:\s+da|da)?)\b|"
    r"ගාස්තු|කීයද|එකතුව|கட்டணம்|எவ்வளவு|மொத்தம்", re.I,
)
_OTHER_ACTION = re.compile(
    r"\b(?:cash on delivery|cod|lankaqr|tracking|track my order|pickup|pick up|"
    r"(?:place|confirm|cancel|track) (?:the |my |an |this )?order|checkout|"
    r"cart ekata danna|order karamu)\b", re.I,
)
_ROMANIZED = re.compile(
    r"\b(?:eka|ekak|kiyala|hithanna|hitanna|hithamu|nam|kiyada|keeyada|kiyak|kochchara|"
    r"okkoma|ekata|witharak)\b", re.I,
)

# Avoid substring guessing in an advisory monetary quote: Kegalle must not
# match Galle, and a message naming two destinations needs clarification.
_DISTRICTS = {**{name.casefold(): key for key, name in DISTRICT_SLUGS.items()}, **DISTRICT_ALIASES}
_LATIN_SUFFIX = r"(?:walata|valata|ata|ta)?"
_LOCAL_SUFFIX = r"(?:ට(?:ත්|යි)?|(?:வுக்கு|க்கு|இற்கு)(?:ப்|ம்)?)?"
_DISTRICT_PATTERNS = tuple(
    (re.compile(
        r"(?<!\w)" + re.escape(unicodedata.normalize("NFC", term)).replace(r"\ ", r"[\s-]+")
        + (_LATIN_SUFFIX if term.isascii() else _LOCAL_SUFFIX) + r"(?!\w)", re.I,
    ), key)
    for term, key in _DISTRICTS.items()
)


@dataclass(frozen=True)
class ParcelEstimateRequest:
    weight_grams: int | None
    district: str | None
    locale: str


def parcel_estimate_request(message):
    """Recognize one user-supplied packed weight, never a routine rate question."""
    text = " ".join(unicodedata.normalize("NFC", message).split())
    if not _DELIVERY.search(text) or not _RATE_ASK.search(text) or _OTHER_ACTION.search(text):
        return None

    weights = list(_WEIGHT.finditer(text))
    assumed = _ASSUMPTION.search(text) is not None
    if assumed and not weights and not _PARCEL.search(text) and not re.search(r"\bweight\b", text, re.I):
        return None
    if not assumed and weights:
        for match in weights:
            before, after = text[:match.start()], text[match.end():]
            # "1.25 kg nam" and "for a 1.25 kg parcel" both state a
            # parcel to price, not the courier's per-kg tariff.
            if (_PACKED_PARCEL.match(after) or _IF_BEFORE.search(before)
                    or (_PARCEL.search(before) and _WEIGHT_IF.match(after))):
                assumed = True
                break
    if not assumed:
        return None

    grams = None
    if len(weights) == 1:
        weight = weights[0]
        number = weight["number"]
        # Reject grouping separators, exponential notation, nonpositive
        # values and precision finer than the checkout's whole grams.
        if (not _QUANTITY_BEFORE.search(text[:weight.start()])
                and re.fullmatch(r"(?:[0-9]{1,6}(?:\.[0-9]{1,6})?|\.[0-9]{1,6})", number)):
            value = Decimal(number) * (1000 if _KILOGRAMS.fullmatch(weight["unit"]) else 1)
            if 0 < value <= MAX_ESTIMATE_KG * 1000 and value == value.to_integral_value():
                grams = int(value)

    districts = {key for pattern, key in _DISTRICT_PATTERNS if pattern.search(text)}
    district = next(iter(districts)) if len(districts) == 1 else None
    if re.search(r"[\u0d80-\u0dff]", text):
        locale = "si"
    elif re.search(r"[\u0b80-\u0bff]", text):
        locale = "ta"
    else:
        locale = "si-Latn" if _ROMANIZED.search(text) else "en"
    return ParcelEstimateRequest(grams, district, locale)


def parcel_weight_label(grams):
    kilos, remainder = divmod(grams, 1000)
    return (f"{kilos}.{remainder:03d}".rstrip("0") if remainder else str(kilos)) + " kg"


def parcel_fee_label(minor):
    rupees, cents = divmod(minor, 100)
    return f"LKR {rupees:,}.{cents:02d}"
