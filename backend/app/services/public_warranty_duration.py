"""Read the warranty period of one exact public catalogue listing."""
from dataclasses import dataclass
import re
import unicodedata


_DASHES = str.maketrans("‐‑‒–—−’", "------'")
_LABEL = r"(?P<model>[^,.!?;:/]{1,100}?)"
_SI_DURATION = r"(?:මාස (?:කීයකටද|කීයක්ද|කීයද)|කොච්චර කල්ද)"
_TA_DURATION = r"(?:எத்தனை (?:மாதங்கள்|மாதம்)|எவ்வளவு காலம்|காலம் எவ்வளவு)"
_QUESTION_FRAMES = (
    ("si", re.compile(
        rf"{_LABEL} (?:එකට|මාදිලියට|මොඩලයට) (?:(?P<seller>shop warranty(?: එක)?|"
        rf"(?:කඩේ(?: සඳහන් කරලා තියෙන)?|කඩෙන් දෙන|විකුණුම්කරු පළ කර ඇති) වගකීම)|වගකීම|වගකීම් කාලය)"
        rf" {_SI_DURATION}(?:\? (?P<seller_tail>කඩෙන් දෙන එක ගැන අහන්නේ))?[?.]?"
    )),
    ("si-Latn", re.compile(
        rf"{_LABEL} (?:ekata|eke) (?:(?P<seller>shop |seller ))?warranty"
        r"(?: eka| eke| period eka| duration eka)? (?:maasa (?:keeyada|kiyada)|(?:kaale )?kochchara(?: da)?)"
        r"(?:\? (?P<seller_tail>company eken dena eka nemei))?[?.]?"
    )),
    ("ta", re.compile(
        rf"{_LABEL}(?: (?:மாடலுக்கு|மாடலின்|மாதிரிக்கு)|-க்கு) "
        rf"(?:(?P<seller>கடை வெளியிட்ட |விற்பனையாளர் குறிப்பிட்ட )|பட்டியலில் )?"
        rf"(?:உத்தரவாதம்|உத்தரவாதக் காலம்) {_TA_DURATION}[?.]?"
    )),
    ("en", re.compile(
        rf"what(?:'s| is) (?:the )?(?:(?P<seller>shop |seller(?:'s)? ))?"
        rf"warranty (?:period|duration) (?:shown on {_LABEL}'s (?:own )?listing|"
        rf"(?:for|on) (?P<alternative>[^,.!?;:/]{{1,100}}?))[?.]?"
    )),
    ("en", re.compile(
        rf"how (?:many months|long) is (?:the )?(?:(?P<seller>shop |seller(?:'s)? )|(?:written|listed) )?"
        rf"warranty (?:on|for) {_LABEL}[?.]?"
    )),
)
_NONMODEL = re.compile(
    r"\b(?:my|our|this|that|current|previous|the (?:first|second|third|selected|earlier)) "
    r"(?:order|purchase|item|product|model|warranty)\b|මගේ ඇණවුම|என் ஆர்டர்", re.I,
)
_UNBOUND_SCOPE = re.compile(
    r"\b(?:and|or|versus|with|without|if|instead|compared|sku|earlier|previous|refund|return|replacement)\b"
    r"|(?: සහ | හෝ | மட்டும் | மற்றும் | அல்லது )", re.I,
)
_PROVIDER_ONLY = re.compile(
    r"\b(?:(?:manufacturer|maker|brand)(?:'s)?[- ]only warranty|(?:manufacturer|maker|brand)(?:'s)? warranty only|"
    r"only the (?:manufacturer|maker|brand) provides (?:the |this )?warranty|"
    r"no (?:separate )?(?:seller|shop|retailer) warranty)\b"
    r"|නිෂ්පාදක වගකීම පමණයි|உற்பத்தியாளர் உத்தரவாதம் மட்டும்", re.I,
)
_MAKER_TERM = re.compile(
    r"\b(?:manufacturer|maker|brand)(?:'s)? warranty\b|නිෂ්පාදක වගකී|உற்பத்தியாளர் உத்தரவாத", re.I,
)
_SELLER_TERM = re.compile(
    r"\b(?:seller|shop|retailer)(?:'s)? warranty\b|කඩෙන් දෙන වගකී|கடை உத்தரவாத", re.I,
)
_PERIOD_QUALIFIER = re.compile(
    r"^(?:only (?:for|if|when|applies to)|(?:this|that|the) (?:warranty|period|term) (?:only applies|applies only)|"
    r"මෙය අදාළ|இதற்கு மட்டும்)\b", re.I,
)
_DURATION_EN = (
    re.compile(
        r"\bwarranty(?: (?:period|only))?\s*(?::|=|\blasts\b|\bis\b|\bof\b)?"
        r"\s*(?P<amount>[0-9]{1,4})[\s-]*(?P<unit>months?|years?|weeks?|days?)\b"
    ),
    re.compile(
        r"\b(?P<amount>[0-9]{1,4})[\s-]*(?P<unit>months?|years?|weeks?|days?)\s+"
        r"(?:(?:shop|seller|retailer|manufacturer|maker|brand)(?:'s)?\s+)?warranty\b"
    ),
)
_DURATION_LOCAL = re.compile(
    r"(?:මාස\s*(?P<si>[0-9]{1,4})(?![0-9])|(?P<ta>[0-9]{1,4})\s*மாத(?:ம்|ங்கள்)|"
    r"\bmaasa\s+(?P<latin>[0-9]{1,4})(?![0-9]))"
)
_NO_COVER = re.compile(
    r"\b(?:no warranty(?=\s*(?:[.!?]|$))|no warranty (?:is )?(?:provided|included|offered|available)|"
    r"warranty(?:\s*:| is)\s*(?:none|not (?:provided|included|offered|available)))\b"
    r"|වගකීමක් නැහැ|உத்தரவாதம் இல்லை", re.I,
)
_NONSINGLE_PERIOD = re.compile(
    r"\blifetime warranty\b|\bwarranty (?:is )?(?:for )?(?:life|lifetime)\b|"
    r"\b[0-9]{1,4}\s*(?:-|to)\s*[0-9]{1,4}\s*(?:months?|years?)\b|"
    r"\b(?:up to|at least) [0-9]{1,4}\s*(?:months?|years?)\b", re.I,
)
_CONDITIONAL_PERIOD = re.compile(
    r"\b(?:warranty (?:is )?only (?:for|on|when)|(?:period|term) applies only|"
    r"months? (?:only )?for (?:the |this )?(?:battery|adapter|motor|screen|frame|red|blue|variant)|"
    r"subject to (?:registration|activation|the variant)|only applies to|only (?:for|if|when))\b", re.I,
)


def _normalize(text):
    return " ".join(unicodedata.normalize("NFKC", text).translate(_DASHES).casefold().split())


@dataclass(frozen=True)
class PublicWarrantyDuration:
    model: str
    locale: str
    seller_scope: bool

    def listings(self, products):
        return [product for product in products
                if isinstance(name := product.get("name"), str) and _normalize(name) == self.model]

    def is_category(self, categories):
        return any(_normalize(name) == self.model for name in categories)

    @property
    def potentially_compound_label(self):
        return bool(_UNBOUND_SCOPE.search(self.model))


def public_warranty_duration_question(message):
    normalized = _normalize(message)
    for locale, frame in _QUESTION_FRAMES:
        if match := frame.fullmatch(normalized):
            groups = match.groupdict()
            model = groups.get("model") or groups.get("alternative")
            if not model or _NONMODEL.search(model):
                return None
            return PublicWarrantyDuration(model, locale, bool(groups.get("seller") or groups.get("seller_tail")))
    return None


def _statements(text):
    statements = []
    if isinstance(text, str):
        for part in re.split(r"\n+|(?<=[.!?])\s+", text):
            if not (line := part.strip()):
                continue
            if (statements and _PERIOD_QUALIFIER.search(_normalize(line))
                    and re.search(r"warranty|වගකී|உத்தரவாத", _normalize(statements[-1]))):
                statements[-1] += " " + line
            else:
                statements.append(line)
    return statements


def _stated_months(text):
    months = {None if m["unit"].startswith(("day", "week"))
              else int(m["amount"]) * (12 if m["unit"].startswith("year") else 1)
              for pattern in _DURATION_EN for m in pattern.finditer(text)}
    if re.search(r"warranty|වගකී|உத்தரவாத", text):
        months |= {int(next(value for value in m.groups() if value)) for m in _DURATION_LOCAL.finditer(text)}
    return months


def listed_model_warranty_months(product, request, public_policy, named_products):
    """A seller-listed period is not evidence about the provider or remedy."""
    months = product.get("warrantyPeriodMonths")
    if type(months) is not int or months <= 0:
        return None
    own_id = {product["id"]}
    product_statements = [line for line in _statements(product.get("description"))
                          if (mentions := named_products(line)) in (set(), own_id)]
    named_policy = [line for line in _statements(public_policy) if named_products(line) == own_id]
    maker_period = seller_period = False
    for line in (*product_statements, *named_policy):
        text = _normalize(line)
        if _NO_COVER.search(text) or (request.seller_scope and _PROVIDER_ONLY.search(text)):
            return None
        if re.search(r"warranty|වගකී|உத்தரவாத", text) and _NONSINGLE_PERIOD.search(text):
            return None
        stated = _stated_months(text)
        if stated:
            if stated != {months} or _CONDITIONAL_PERIOD.search(text):
                return None
            maker_period |= bool(_MAKER_TERM.search(text))
            seller_period |= bool(_SELLER_TERM.search(text))
    if request.seller_scope and maker_period and not seller_period:
        return None
    return months


_COPY = {
    "en": (
        "The listing shows a warranty period of {months} {unit} for {name}.",
        "That’s the listed period, not confirmation of who provides the warranty.",
        "I can’t confirm a listed warranty period for that model.",
        "I can’t find that exact model in this shop’s listings.",
        "More than one listing uses that name. Which one do you mean?",
    ),
    "si": (
        "{name} ලැයිස්තුවේ වගකීම් කාලය මාස {months} ලෙස සඳහන් කරලා තියෙනවා.",
        "වගකීම භාර ගන්නේ කවුද කියලා ඒකෙන් තහවුරු වෙන්නේ නැහැ.",
        "මේ මාදිලියේ වගකීම් කාලය තහවුරු කරන්න බැහැ.",
        "ඒ නම තියෙන මාදිලිය මේ කඩේ ලැයිස්තුවේ හම්බ වුණේ නැහැ.",
        "ඒ නම තියෙන මාදිලි එකකට වඩා තියෙනවා. ඔයා අදහස් කරන්නේ මොන එකද?",
    ),
    "si-Latn": (
        "{name} eke warranty kaalaya maasa {months} kiyala listing eke dala thiyenawa.",
        "Warranty eka denne kauda kiyala eken thahawuru wenne na.",
        "Me model eke listed warranty kaalaya thahawuru karanna ba.",
        "E exact model eka me kade listings wala hambune na.",
        "E namata listings ekakata wada thiyenawa. Oyata ona mona ekada?",
    ),
    "ta": (
        "{name} மாடலுக்கு {months} {unit} உத்தரவாதக் காலமாகப் பட்டியலில் உள்ளது.",
        "உத்தரவாதத்தை யார் வழங்குகிறார்கள் என்பதை அந்தக் காலம் உறுதிப்படுத்தவில்லை.",
        "இந்த மாடலின் உத்தரவாதக் காலத்தைப் பட்டியலிலிருந்து உறுதிப்படுத்த முடியவில்லை.",
        "அந்தச் சரியான மாடலை இந்தக் கடையின் பட்டியலில் காணவில்லை.",
        "அதே பெயரில் ஒன்றுக்கு மேற்பட்ட பட்டியல்கள் உள்ளன. எந்த மாடலைக் கேட்கிறீர்கள்?",
    ),
}


def public_warranty_duration_reply(request, locale, listings, months):
    positive, provider_unknown, unknown, unlisted, ambiguous = _COPY[locale]
    if len(listings) != 1:
        return unlisted if not listings else ambiguous
    if months is None:
        return unknown
    unit = ("month" if months == 1 else "months") if locale == "en" else ("மாதம்" if months == 1 else "மாதங்கள்")
    name = " ".join(listings[0]["name"].split())
    text = positive.format(name=name, months=months, unit=unit)
    return text + f" {provider_unknown}" if request.seller_scope else text
