"""Read a named item's published transport rule, not a shipping quote or promise."""

import re
import unicodedata

from app.services.courier_service import find_district_in_text


def _plain(value):
    return " ".join(unicodedata.normalize("NFC", value).split())


_ROUTE = re.compile(
    r"\b(?:ground[- ]only|ground (?:route|shipping|courier)|by (?:air|ground)|"
    r"air (?:route|shipping|courier|cargo)|standard courier)\b"
    r"|ගුවන් (?:කුරියර්|මාර්ග|ප්‍රවාහන)|භූමි මාර්ග|සාමාන්‍ය කුරියර්"
    r"|தரை\s*வழி|விமான\s*(?:வழி|கூரிய)|வழக்கமான கூரியர்", re.I,
)
# Unparsed route prose about the item can contradict a clean rule, even
# when the prose is not a buyer phrase that this narrow route recognizes.
_OTHER_SOURCE_ROUTE = re.compile(
    r"\b(?:flown|flights?|airfreight|air freight|via air|by plane|by aircraft|"
    r"by land|road freight|land route|surface freight)\b",
    re.I,
)
_ASK = re.compile(
    r"[?？]|\b(?:can|could|does|do you|which|puluwanda|wenawada|enawada|mokakda)\b"
    r"|පු[ළල]ුවන්ද|කොහොමද|முடியுமா|எப்படி|எந்த", re.I,
)
_THERMAL = re.compile(
    r"\b(?:refrigerat\w*|chill(?:ed|ing)?|ice packs?|dry ice|frozen|"
    r"cold (?:chain|pack|storage|transport|courier|delivery|thiyagena|thiyala)|"
    r"keep\s+[^.!?]{0,30}\bcold|(?:kept|stay|arrive|come) cold|temperature[- ]controlled)\b"
    r"|ශීත|සීතල|අයිස්|குளிர்|குளிர்ச்சியாக|உறைந்த|வெப்பநிலை", re.I,
)
_OTHER = re.compile(
    r"\b(?:fees?|charges?|costs?|price|quote|budget|total|subtotal|lkr|usd|rs|cheapest|cheaper|"
    r"lowest[- ]priced|(?:most|least) expensive|best value|aduma|wadima|"
    r"delivery time|how (?:long|much|many)|what time|which days|arriv\w*|overnight|same[- ]day|next[- ]day|\d+ (?:days?|hours?)|"
    r"pickup|pick up|refund\w*|returns?|warranty|track\w*|waybill|my order|checkout|"
    r"bank transfer|cash on delivery|cod|payment methods?|pay|book|reserve|place an order|change (?:the |my )?address|"
    r"(?:another|other|different) (?:seller|shop|store)|wena (?:shop|kade)|"
    r"which air courier|courier name|carrier name|dangerous goods|hazmat|flammable|bypass|evade|mislabel\w*|kiyada|gana|gaana)\b"
    r"|ගාස්තු|මිල|කීයද|කොච්චර|දවස්|මුදල්|සල්ලි|ආපසු|කවුන්ටර|වෙන කඩ|"
    r"கட்டணம்|விலை|எவ்வளவு|நாட்கள்|பணம்|திருப்பி|கவுண்டர்|வேறு கடை", re.I,
)
_ROMAN = re.compile(r"\b(?:eka|eken|ekata|puluwanda|wenawada|nathnam|mokakda|yawanna|yawanne|kiyala)\b", re.I)

_RULE = re.compile(
    r"(?:(?P<ground>(?:requires|must use) (?:the )?ground[ -]only(?: (?:route|service|shipping|courier))?"
    r"|(?:ships|is shipped|is sent) (?:only by ground|by ground only))"
    r"(?P<no_air>,?\s+(?:not by air|never the air route))?"
    r"|(?P<standard>(?:can|may) (?:ship|be shipped) by standard courier)"
    r"|(?P<air>(?:can|may) (?:ship|be shipped) by air courier)"
    r"|(?P<air_denied>(?:cannot|can not) (?:ship|be shipped) by air(?: courier)?))"
    r"(?P<condition>(?:\s*[,;]\s*|\s+)(?:only (?:if|after|on|when|for|with)|except|unless|provided that|subject to)\b[^!?]*)?",
    re.I,
)
_CONTINUATION = re.compile(
    r"^(?:(?:however|but)[,;:]?\s+)?(?:only\s+|except\b|unless\b|"
    r"provided that\b|subject to\b|(?:this|that)(?: (?:rule|restriction|route|policy))? "
    r"(?:only applies|applies|does not apply|doesn[’']t apply|excludes|is limited)\b)", re.I,
)
_FRAGMENT = re.compile(r"^(?:however|but|note|otherwise|this|that|these|both)(?:[,:; ]|$)", re.I)
_ALL_ITEMS = re.compile(r"\b(?:all (?:items|goods|products|orders|routes)|every (?:item|product|order)|both routes)\b", re.I)
_UNSAFE_SOURCE = re.compile(
    r"@|https?://|[$£€]|\b(?:vd|vwb)[ -]?\d+\b|(?:[0-9][ ().-]*){7}|"
    r"\b(?:lkr|usd|fees?|charges?|price|budget|guarantees?|promise\w*|arriv\w*|"
    r"same[- ]day|next[- ]day|overnight|remote (?:districts|areas)|\d+\s+(?:days?|hours?))\b",
    re.I,
)


def shipping_transport_ask(message):
    text = _plain(message)
    # A fee, time, district, or refrigerated-delivery question belongs to a
    # separate workflow, even if the shopper also mentions a route.
    return bool(len(text) <= 240 and _ROUTE.search(text) and _ASK.search(text)
                and not (_OTHER.search(text) or _THERMAL.search(text) or find_district_in_text(text)))


def shipping_transport_locale(message, preferred=None):
    if preferred in _TEXT:
        return preferred
    if re.search(r"[\u0d80-\u0dff]", message):
        return "si"
    if re.search(r"[\u0b80-\u0bff]", message):
        return "ta"
    return "si-Latn" if len({cue.casefold() for cue in _ROMAN.findall(message)}) >= 2 else "en"


def _safe_condition(text):
    return not (_THERMAL.search(text) or _UNSAFE_SOURCE.search(text) or find_district_in_text(text)
                or "?" in text or "？" in text)


def _published_rule(source, name):
    if not isinstance(source, str) or len(source) > 4000 or not isinstance(name, str):
        return None
    name = _plain(name)
    if not name or _UNSAFE_SOURCE.search(name):
        return None
    clauses = [part.strip() for part in re.split(r"(?<=[.!?。])\s+|\n+", source) if part.strip()]
    target = re.compile(r"(?<!\w)" + re.escape(name) + r"(?!\w)", re.I)
    prefix = re.compile(r"^(?:the )?" + re.escape(name) + r"\s+", re.I)
    matches = []
    for index, original in enumerate(clauses):
        clause = _plain(original)
        if not (_ROUTE.search(clause) or _OTHER_SOURCE_ROUTE.search(clause)):
            continue
        if not target.search(clause):
            if _ALL_ITEMS.search(clause):
                return None
            continue
        start = prefix.match(clause)
        match = _RULE.fullmatch(clause[start.end():].removesuffix(".").removesuffix("。")) if start else None
        if not match or not _safe_condition(clause[start.end():]):
            return None  # An exact item's other route claim may qualify or contradict this one.
        mode = "ground_no_air" if match["no_air"] else next(
            key for key in ("ground", "standard", "air", "air_denied") if match[key]
        )
        conditions = []
        for following in clauses[index + 1:]:
            normalized = _plain(following)
            if not _CONTINUATION.search(normalized):
                # A vague non-standalone connector cannot be detached safely.
                if _FRAGMENT.search(normalized):
                    return None
                break
            if not _safe_condition(normalized) or _ROUTE.search(normalized) or _OTHER_SOURCE_ROUTE.search(normalized) or ";" in normalized:
                return None
            conditions.append(following)
        matches.append((mode, " ".join([original, *conditions]) if conditions or match["condition"] else ""))
    distinct = set(matches)
    return next(iter(distinct)) if len(distinct) == 1 else None


_TEXT = {
    "en": {
        "intro": "The seller’s published transport rule says:",
        "ground": "The seller lists ground-only shipping for {name}.",
        "ground_no_air": "The seller says {name} ships by ground only, not by air.",
        "standard": "The seller lists standard courier for {name}.",
        "air": "The seller lists air courier for {name}.",
        "air_denied": "The seller says {name} can’t be shipped by air.",
        "unknown": "I can’t confirm this item’s transport route from the seller’s published terms.",
    },
    "si": {
        "intro": "යවන මාර්ගය ගැන කඩෙන් දාලා තියෙන්නේ මෙහෙමයි:",
        "ground": "{name} යවන්නේ භූමි මාර්ගයෙන් විතරයි කියලා කඩේ සඳහන් කරනවා.",
        "ground_no_air": "{name} යවන්නේ භූමි මාර්ගයෙන් විතරයි, ගුවන් මාර්ගයෙන් නෙවෙයි කියලා කඩේ සඳහන් කරනවා.",
        "standard": "{name} සාමාන්‍ය කුරියර් එකෙන් යවන්න පුළුවන් කියලා කඩේ සඳහන් කරනවා.",
        "air": "{name} ගුවන් කුරියර් එකෙන් යවන්න පුළුවන් කියලා කඩේ සඳහන් කරනවා.",
        "air_denied": "{name} ගුවන් මාර්ගයෙන් යවන්න බැහැ කියලා කඩේ සඳහන් කරනවා.",
        "unknown": "කඩෙන් පළ කරලා තියෙන විස්තරවලින් මේ භාණ්ඩය යවන මාර්ගය තහවුරු කරන්න බැහැ.",
    },
    "si-Latn": {
        "intro": "Yawana route eka gana shop eken dala thiyenne mehemai:",
        "ground": "Shop eke published rule eka anuwa {name} yawanne ground route eken witharai.",
        "ground_no_air": "Shop eke published rule eka anuwa {name} yawanne ground route eken witharai, air courier eken nemei.",
        "standard": "Shop eke published rule eka anuwa {name} standard courier eken yawanna puluwan.",
        "air": "Shop eke published rule eka anuwa {name} air courier eken yawanna puluwan.",
        "air_denied": "Shop eke published rule eka anuwa {name} air courier eken yawanna ba.",
        "unknown": "Shop eken dala thiyena rules walin me item eka yawana route eka confirm karanna ba.",
    },
    "ta": {
        "intro": "கடை வெளியிட்ட அனுப்பும் வழிக்கான விதி:",
        "ground": "{name} தரை வழியாக மட்டுமே அனுப்பப்படும் என்று கடை குறிப்பிடுகிறது.",
        "ground_no_air": "{name} தரை வழியாக மட்டுமே அனுப்பப்படும்; விமான வழியில் அல்ல என்று கடை குறிப்பிடுகிறது.",
        "standard": "{name} வழக்கமான கூரியரில் அனுப்பப்படும் என்று கடை குறிப்பிடுகிறது.",
        "air": "{name} விமானக் கூரியரில் அனுப்பப்படும் என்று கடை குறிப்பிடுகிறது.",
        "air_denied": "{name} விமான வழியில் அனுப்ப முடியாது என்று கடை குறிப்பிடுகிறது.",
        "unknown": "கடை வெளியிட்ட விதிகளிலிருந்து இந்தப் பொருளை அனுப்பும் வழியை உறுதிப்படுத்த முடியவில்லை.",
    },
}


def shipping_transport_reply(source, product_name, locale):
    text = _TEXT[locale]
    rule = _published_rule(source, product_name)
    if rule is None:
        return text["unknown"]
    mode, exact = rule
    return f"{text['intro']}\n\n{exact}" if exact else text[mode].format(name=product_name)
