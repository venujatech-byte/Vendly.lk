"""One printed holding-capacity fact, not a catalogue search or a quantity quote."""
from dataclasses import dataclass
from fractions import Fraction
import re
import unicodedata

from app.services.shopping_device_runtime import device_model_reference
from app.services.whatsapp_messages import conversation_text


_AMOUNT_ASK = re.compile(
    r"\b(?:how (?:much|many)|what(?:'s| is) (?:the |its )?(?:amount|capacity|volume|fill|max(?:imum)? fill)|"
    r"keeyak|keeyada|kiyak|kiyada|kochchara)\b|කොච්චර|කොපමණ|කීයද|කීයක්|කීයක|எத்தனை|எவ்வளவு", re.I,
)
# A generic printed field lookup ("Volume eka ml kiyada?") already has
# a listing-spec route. This rule needs an affirmative holding/fill relation
# unless the buyer explicitly names one of the supported component scopes.
_HOLD_ACTION = re.compile(
    r"\b(?:hold(?:s|ing)?|contain(?:s)?|fill(?:s|ing)?|go(?:es)? (?:in|into)|"
    r"allanawada|pirenawada|yanawada|(?:danna|purawanna) puluwanda)\b"
    r"|පුරව|අල්ලන|පිරෙ|பிடிக்கும்|நிரப்ப|போடலாம்", re.I,
)
_SCOPE_ASK = {
    "max-fill": r"\b(?:max(?:imum)?(?: water)? (?:fill|line|mark|level|ඉර)|full (?:mark|line))\b"
                r"|උපරිම (?:පිරවුම්|සීමාව)|නියමිත උපරිම ඉර|அதிகபட்ச (?:நிரப்பு|கோடு)",
    "raw-rice": r"\b(?:uncooked rice|raw rice|amu (?:haal|hal|sahal))\b|අමු (?:හාල්|සහල්)|"
                r"சமைக்காத அரிசி|பச்சரிசி|பச்சை அரிசி",
    "inner-pot": r"\binner pot\b|ඇතුළේ (?:භාජනය|හැළිය)|உள் பாத்திர",
    "reservoir": r"\b(?:reservoir|(?:water|lower) tank)\b|වතුර ටැංකි|වතුර සංචිත|"
                 r"පහළ[^.!?]{0,45}වතුර බඳුන|தண்ணீர் (?:தொட்டி|தாங்கி)",
    "main": r"\b(?:main (?:bag|compartment|pocket)|loku compartment)\b|ප්‍රධාන මැදිර|பிரதான அறை",
    "pocket": r"\b(?:side|bottle) pocket\b|පැත්තේ පොකට්|பக்கப் பை",
    "tea-basket": r"\b(?:infuser(?:'s)?|loose (?:tea|leaves))\b[^.!?]{0,65}\bbasket\b|"
                  r"\bbasket\b[^.!?]{0,65}\b(?:loose (?:tea|leaves)|tea leaves)\b",
}
_SCOPE_ASK = {scope: re.compile(expression, re.I) for scope, expression in _SCOPE_ASK.items()}
_CONTAINER = re.compile(
    r"\b(?:bottle|flask|kettle|container|jug|pitcher|canteen)\b|බෝතල|කේතල|කෙට්ල්|"
    r"போத்தல|பாட்டில|குடுவை|கெட்டில்", re.I,
)
_HOLDER_TYPE = {
    "kettle": re.compile(r"\bkettles?\b|කේතල|කෙට්ල්|கெட்டில்", re.I),
    "bottle": re.compile(r"\b(?:bottles?|flasks?|canteens?)\b|බෝතල|போத்தல|பாட்டில|குடுவை", re.I),
    "jug": re.compile(r"\b(?:jugs?|pitchers?)\b", re.I),
}
_WATER_VOLUME = re.compile(
    r"\b(?:water|wathura|watura)\b|වතුර|தண்ணீர்", re.I,
)
_OUTSIDE = re.compile(
    r"\b(?:price|cost|lkr|rs\.?|budget|pay|paid|refund|delivery|shipping|courier|checkout|warranty|"
    r"stock|in stock|add to cart|place (?:my|an?) order|order now|buy now|send me (?:a|\d)|"
    r"battery|mAh|watt(?:s)?|runtime|time|hours?|manual|booklet|instructions?|dimensions?|wash(?:ing)?|soak|temperature|"
    r"size|inch(?:es)?|height|width|diameter|weight|kg|grams?|cm|mm|"
    r"size variants?|sku|colou?r|combined|total|together|compare|servings?|yield|"
    r"guests|how (?:do|should) i|suitable|serve|enough for|leak(?:s|ing|proof)?|boil[- ]dry)\b"
    r"|(?<![\u0d80-\u0dff])මිල(?:ට|ක්)?(?![\u0d80-\u0dff])|බජට්|බෙදාහැර|ඇණවුම්|බැටරි|බර|"
    r"සෝද|(?:කොච්චර|කොපමණ)\s+(?:වෙලා|කාලයක්)|அளவுகள்|விலை|எடை|வாங்க|விநியோக|எவ்வளவு நேரம்", re.I,
)
# A compound question with a separate duration must keep the thermal
# answer path. "Cold water" alone does not ask how long it stays cold.
_DURATION_AXIS = re.compile(
    r"\bhow long\b|\b(?:kochchara|koccara|kiyada|keeyada|kiyak|keeyak)\s+(?:wela(?:wak)?|kalayak)\b"
    r"|\b(?:paya|peya|minittu|winadi)\s+(?:keeyak|keeyada|kiyak|kiyada|kochchara)\b"
    r"|(?:කොච්චර|කොපමණ)\s+(?:වෙලා(?:වක්)?|කාලයක්)"
    r"|(?:පැය|විනාඩි|මිනිත්තු)\s+(?:කීයක්|කීයද|කොච්චර|කොපමණ)"
    r"|எவ்வளவு (?:நேரம்|காலம்)|எத்தனை (?:மணி|நிமிட)", re.I,
)
_SECOND = re.compile(r"[?？]|[.!](?=\s|$)")
_NEGATED_TAIL = re.compile(r"^(?:(?:the )?(?:side|bottle|main) pocket\b|(?:the )?rice cup\b).{0,28}\b(?:nemei|newei|neweyi)$", re.I)
_MARK_CONTEXT = re.compile(
    r"^(?:the )?listing says \d+(?:\.\d+)?\s*(?:l|litres?|liters?|ml)\b[^?!]{0,70}\b(?:overfill|max(?:imum)? fill)(?: it)?\b$", re.I,
)
_NEGATIVE_PART = re.compile(r",\s*(?:not|rather than)\s+(?:the\s+)?(?:side pocket|bottle pocket|planting pot|cooked rice|rice cups?)\s*$", re.I)
_NONCURRENT = re.compile(
    r"\b(?:earlier|previous|other model|first one|second|third|fourth|old model|not this|for both|these two)\b"
    r"|\bkalin (?:pennapu|thorapu|model)\b|(?:කලින්|පෙර)\s*(?:පෙන්න|තෝර|මාදිලි|model)|"
    r"දෙවැනි|දෙවන|නෙවෙයි|නෙමෙයි|முந்தைய|இரண்டாவது|அல்ல|வேண்டாம்|\b(?:nemei|newei|neweyi|instead of|not it)\b", re.I,
)
_CURRENT = re.compile(
    r"\b(?:this|current|selected|me|meke|meka|its|it|the (?:bottle|flask|kettle|lower reservoir))\b|"
    r"මේ(?:කේ|කට|\s*(?:එකට|එකේ|බෝතල|කේතල|පැල බඳුන|[a-z]))|(?:ඕ|ඔ)ක|"
    r"^පහළ(?:ට|ේ)|වතුර පුරවන්න\s+ලීටර්|"
    r"இந்த(?:ப்)?\s+(?:போத்தல|பாட்டில|குடுவை|ரைஸ்|குக்கர்|கெட்டில்|தண்ணீர்)", re.I,
)
# In a model-implicit request, unread Latin words can be a model label.
# Accept only the small public vocabulary of this field, never a fuzzy brand.
_BUYER_WORDS = frozenset("""
a its about actually at are amount and allanawada basket bag bottle can canteen capacity compartment contain
contains cooker current does do each eke eka ekata exactly fill filled full for flask go goes handa how hold holds
i in inner is it item jug keeyak keeyada kiyadha kiyak kiyada kochchara kettle level line l litre litres leaves
liter liters loose loku lower just mL main many mark marked maximum max measuring reaching reaches me meke meka milliliter
milliliters millilitre millilitres much nominal of on one only please pocket pot product puluwanda purawanna
raised raw reservoir rice say second selected side supplied tank tea teaspoon teaspoons tell thanks the this stated published
to total travel uncooked volume water wathura watura what what's will yanawada danna cup cups planting
infuser contain put take carry pirenawada
""".casefold().split())
_LATIN_WORD = re.compile(r"[A-Za-z]+(?:'[A-Za-z]+)?")
_CAPACITY_SINGLISH = re.compile(r"\b(?:allanawada|pirenawada|keeyak|kiyak|keeyada|wathura|watura)\b", re.I)
_MODEL_EXTENSION = re.compile(
    r"^\s+(?:pro|plus|mini|lite|ultra|deluxe|edition|v[0-9]+|"
    r"max(?!\s+(?:fill|mark|line|level|ඉර)\b))\b", re.I,
)
_ASK_AMOUNT_LITERAL = re.compile(r"(?<![\w.])\d+(?:\.\d+)?\s*(?:l|ml|cups?|lit(?:er|re)s?)\b", re.I)

_SOURCE_NAMES = {
    "max-fill": r"max(?:imum)?(?: water)? fill(?: (?:line|level|mark))?|"
                r"(?:maximum|full) water (?:mark|line)|උපරිම පිරවුම් සීමාව",
    "raw-rice": r"(?:uncooked|raw) rice(?: (?:capacity|limit))?|අමු (?:හාල්|සහල්) ධාරිතාව",
    "main": r"main (?:bag|compartment)(?: (?:capacity|volume))?",
    "inner-pot": r"inner pot(?: (?:capacity|volume))?",
    "reservoir": r"(?:lower )?(?:water )?(?:reservoir|water tank)(?: (?:capacity|volume))?(?: \(lower compartment\))?",
    "pocket": r"(?:each|per) (?:side |bottle )?pocket(?: (?:capacity|volume))?|"
              r"(?:side|bottle) pocket (?:capacity|volume) (?:per pocket|each)",
    "tea-basket": r"(?:loose (?:tea|leaf) )?basket(?: capacity| volume)?",
    "volume": r"(?:(?:nominal|rated) )?(?:(?:bottle|flask|kettle|canteen|jug|container)(?: water)? |water )?"
              r"(?:capacity|volume)(?: \(nominal\))?|"
              r"(?:bottle|flask|kettle|container|canteen|jug)|ධාරිතාව|கொள்ளளவு",
}
_LABEL = {
    name: re.compile(
        rf"^(?:(?:the|this) )?(?:{pattern})(?=$|[\s:—–-])"
        r"(?:\s+(?:එක|is|holds?|contains?|takes?))?\s*(?:[:=—–-]\s*)?", re.I,
    )
    for name, pattern in _SOURCE_NAMES.items()
}
_NUMBER = r"(?:[0-9]{1,3}(?:,[0-9]{3}){1,2}(?:\.[0-9]{1,6})?|[0-9]{1,8}(?:\.[0-9]{1,6})?[¼½¾]?|[¼½¾])"
_AMOUNT = {
    "volume": re.compile(rf"^(?P<n>{_NUMBER})\s*(?P<u>mL|millilit(?:er|re)s?|මිලිලීටර්|மில்லில(?:ீற்றர்|ிட்டர்)|"
                         r"L|lit(?:er|re)s?|ලීටර්|லீற்றர்|லிட்டர்)(?!\w)", re.I),
    "raw-rice": re.compile(rf"^(?P<n>{_NUMBER})\s*(?:of the |of )?(?:supplied |included |provided )?"
                           r"(?:rice[- ]cooker |measuring |rice )?(?P<u>cups?)(?!\w)", re.I),
    "tea-basket": re.compile(rf"^(?P<n>{_NUMBER})\s*(?:level )?(?P<u>teaspoons?|tsp)(?!\w)", re.I),
}
_TEA_AFTER = re.compile(r"^(?:loose (?:tea|leaves) )?(?:teaspoons?|tsp)\s+(?P<n>එකක්|දෙකක්|තුනක්)(?!\w)", re.I)
_VALUE_START = re.compile(r"^(?:up to|about|approximately|approx\.?|උපරිම|அதிகபட்சம்)\s+", re.I)
_ANY_AMOUNT = re.compile(rf"(?<![\w.,/]){_NUMBER}\s*(?:mL|L|lit(?:er|re)s?|cups?|teaspoons?|tsp)\b", re.I)
_SECTIONS = re.compile(r"\n+|;|(?<=[.!?。])\s+")
_PRIMARY_HEADING = re.compile(r"^(?:product )?(?:specs|specifications|description|capacity details)\s*:\s*$", re.I)
_OTHER_HEADING = re.compile(r"^(?:(?:customer |buyer )?reviews?|testimonials?|(?:instruction )?booklet|manual|instructions?|other models?|"
                            r"packaging|shipping|carton|accessories)\b[^.]{0,35}:", re.I)
_UNIDENTIFIED_HEADING = re.compile(r"^.{1,64}:$")
_SOURCE_INTRO = re.compile(r"^(?:note|updated spec|correction)\s*:\s*", re.I)
_OTHER_CLAIM = re.compile(
    r"\b(?:instead of|previous model|older model|old edition|compatible with|recommended|requires?|"
    r"not (?:specified|listed|confirmed|the capacity)|estimated by |as seen in|manual says)\b", re.I,
)
_LIMIT = re.compile(r"^(?:this (?:capacity|limit) )?(?:only (?:applies|with|when|for)|except |unless |"
                    r"valid only|applies only|මෙය අදාළ|இது\b.{0,55}மட்டுமே)", re.I)
_NO_LENGTH_CLAIM = re.compile(r"\b(?:dimensions?|shipping|carton|height|weight|diameter|cooked yield)\b", re.I)

_UNKNOWN = {
    "en": "I can’t confirm that capacity from this listing.",
    "si": "ඔයා අහන ධාරිතාව මේ listing එකෙන් තහවුරු කරන්න බැහැ.",
    "si-Latn": "Oya ahana capacity eka me listing eken confirm karanna ba.",
    "ta": "நீங்கள் கேட்கும் கொள்ளளவை இந்தப் பட்டியலிலிருந்து உறுதிப்படுத்த முடியவில்லை.",
}
_CHOOSE = {
    "en": "Which exact listing are you asking about?",
    "si": "ඔයා අහන්නේ මොන listing එක ගැනද?",
    "si-Latn": "Oya ahanne mona listing eka ganada?",
    "ta": "எந்த மாடலின் பட்டியலைக் கேட்கிறீர்கள்?",
}


@dataclass(frozen=True)
class CapacityQuestion:
    scope: str
    wording: str


def _clean(value):
    return " ".join(unicodedata.normalize("NFC", value).replace("’", "'").split())


def holding_capacity_question(message):
    """Require a physical amount question, not 'how much?' on its own."""
    if not isinstance(message, str) or len(message) > 350:
        return None
    text = _clean(message)
    parts = [clause.strip() for clause in _SECOND.split(text) if clause.strip()]
    if not parts:
        return None
    core, *tail = parts
    if tail and (
        len(tail) != 1 or not (_NEGATED_TAIL.fullmatch(tail[0]) or _MARK_CONTEXT.fullmatch(tail[0]))
    ):
        return None
    core = _NEGATIVE_PART.sub("", core)
    if (not _AMOUNT_ASK.search(core) or _OUTSIDE.search(core) or _DURATION_AXIS.search(core)
            or len(_ASK_AMOUNT_LITERAL.findall(core)) >= 2):
        return None
    scopes = [scope for scope, pattern in _SCOPE_ASK.items() if pattern.search(core)]
    if len(scopes) > 1 or not (scopes or _HOLD_ACTION.search(core)):
        return None
    if not scopes and not (_CONTAINER.search(core) or _WATER_VOLUME.search(core)):
        return None
    if not scopes and re.search(r"\b(?:pot|tank|compartment|pocket|basket|lid|cup fixture)\b", core, re.I):
        return None
    return CapacityQuestion(scopes[0] if scopes else "volume", core)


def holding_capacity_locale(wording, fallback):
    if re.search(r"[\u0d80-\u0dff]", wording):
        return "si"
    if re.search(r"[\u0b80-\u0bff]", wording):
        return "ta"
    return "si-Latn" if _CAPACITY_SINGLISH.search(wording) else fallback


def _holder_types(text):
    return {kind for kind, pattern in _HOLDER_TYPE.items() if pattern.search(text or "")}


def _label_spans(text, item):
    for value in (item.get("name"), item.get("shortCode")):
        if not isinstance(value, str) or not value.strip():
            continue
        tokens = re.split(r"[\s‐‑-]+", _clean(value))
        pattern = r"[\s‐‑-]+".join(map(re.escape, tokens))
        yield from re.finditer(rf"(?<!\w){pattern}(?!\w)", text, re.I)


def holding_capacity_target(request, matches, selected, detail, latest, catalogue):
    """Resolve a complete affirmative label or a demonstrably current card."""
    text = request.wording
    if _NONCURRENT.search(text):
        return None
    if len(matches) == 1:
        item = matches[0]
        positive, _ = device_model_reference(text, item)
        spans = sorted((match.span() for match in _label_spans(text, item)), reverse=True)
        if not positive or not spans or any(_MODEL_EXTENSION.match(text[end:]) for start, end in spans):
            return None
        for start, end in spans:
            text = text[:start] + " " * (end - start) + text[end:]
        candidate = item["id"]
    else:
        if matches or not _CURRENT.search(text) or (detail and selected and detail != selected):
            return None
        candidate = detail or selected
        if latest:
            if not isinstance(latest, list):
                return None
            if candidate:
                if candidate not in latest:
                    return None
            elif len(latest) == 1:
                candidate = latest[0]
    if (not candidate or _ASK_AMOUNT_LITERAL.search(text)
            or any(word.casefold().removesuffix("'s") not in _BUYER_WORDS for word in _LATIN_WORD.findall(text))):
        return None
    target = next((item for item in catalogue if item["id"] == candidate), None)
    requested = _holder_types(text) if request.scope in {"volume", "max-fill"} else set()
    declared = _holder_types(target.get("categoryName")) if target else set()
    if len(requested) > 1 or (requested and declared and requested.isdisjoint(declared)):
        return None
    return target


_INLINE_LIMIT = re.compile(r"\b(?:only|unless|with the .* removed|when|provided that)\b", re.I)


def _decimal_value(number):
    fractional = {"¼": Fraction(1, 4), "½": Fraction(1, 2), "¾": Fraction(3, 4)}
    written = {"එකක්": 1, "දෙකක්": 2, "තුනක්": 3}
    if number in written:
        return Fraction(written[number])
    if number[-1] in fractional:
        return Fraction(number[:-1] or "0") + fractional[number[-1]]
    return Fraction(number.replace(",", ""))


def _scoped_claim(raw, scope):
    clean = _clean(raw).lstrip("•*- ")
    active = _LABEL[scope].match(clean)
    # A bare 'capacity' cannot spill across an explicit nominal/MAX or part label.
    if not active or _OTHER_CLAIM.search(clean) or _NO_LENGTH_CLAIM.search(clean):
        return None
    expected = scope if scope in {"raw-rice", "tea-basket"} else "volume"
    remainder = _VALUE_START.sub("", clean[active.end():])
    match = _AMOUNT[expected].match(remainder)
    if match is None and scope == "tea-basket":
        match = _TEA_AFTER.match(remainder)
    if not match or _ANY_AMOUNT.search(remainder[match.end():]):
        return None
    amount = _decimal_value(match["n"])
    if amount <= 0:
        return None
    if expected == "volume" and not re.match(
        r"(?:m|මිලි|மில்லி)", match["u"], re.I,
    ):
        amount *= 1000  # compare equivalent printed units, never re-render one
    return amount


def _seller_claims(source, scope, product, contains_other_model, holder):
    if not isinstance(source, str):
        return [], False
    claims = []
    ambiguous = False
    statements = [part.strip() for part in _SECTIONS.split(source) if part.strip()]
    blocked_section = False
    for index, statement in enumerate(statements):
        if _PRIMARY_HEADING.fullmatch(statement):
            blocked_section = False
            continue
        if (_OTHER_HEADING.match(statement) or _UNIDENTIFIED_HEADING.fullmatch(statement)
                or contains_other_model(statement)):
            blocked_section = True
            continue
        if blocked_section or "?" in statement or "？" in statement or _LIMIT.match(statement):
            continue
        current_title = next((span for span in _label_spans(statement, product) if span.start() == 0), None)
        claim = statement[current_title.end():].lstrip(" :—–-") if current_title else statement
        claim = _SOURCE_INTRO.sub("", claim)
        types = _holder_types(claim)
        if holder and types and holder.isdisjoint(types):
            continue
        amount = _scoped_claim(claim, scope)
        if amount is None:
            # A same-field numeric line we cannot untangle cannot endorse a
            # second number. Distinct labelled fields such as MIN remain separate.
            if _LABEL[scope].match(_clean(claim).lstrip("•*- ")) and _ANY_AMOUNT.search(claim):
                ambiguous = True
            continue
        qualifiers = []
        for following in statements[index + 1:]:
            if not _LIMIT.match(following):
                break
            if contains_other_model(following) or "?" in following or "？" in following:
                # A detached limit naming another product cannot qualify this claim.
                ambiguous = True
                break
            qualifiers.append(following)
        claims.append((amount, " ".join([statement, *qualifiers]), bool(qualifiers or _INLINE_LIMIT.search(claim))))
    return claims, ambiguous


def holding_capacity_quote(product, request, contains_other_model):
    """Return only the unambiguous original seller clause, never a reply."""
    holder = _holder_types(request.wording) if request.scope in {"volume", "max-fill"} else set()
    primary, ambiguous = _seller_claims(
        product.get("description"), request.scope, product, contains_other_model, holder,
    )
    extra, extra_ambiguous = _seller_claims(
        product.get("aiDescription"), request.scope, product, contains_other_model, holder,
    )
    qualified = {quote for _, quote, condition in primary if condition}
    if (not primary or ambiguous or extra_ambiguous or len(qualified) > 1
            or len({amount for amount, _, _ in [*primary, *extra]}) != 1):
        return None
    # Preserve an attached limitation; do not pass it off as an unconditional figure.
    return max(primary, key=lambda row: row[2])[1]


def holding_capacity_reply(product, request, locale, contains_other_model):
    if product is None:
        return _CHOOSE.get(locale, _CHOOSE["en"])
    quote = holding_capacity_quote(product, request, contains_other_model)
    if quote is None:
        return _UNKNOWN.get(locale, _UNKNOWN["en"])
    return f"{conversation_text('seller-specs', locale)} {quote}"
