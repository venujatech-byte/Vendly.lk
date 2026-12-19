"""Read a seller's published same-day/express conditions, never quote a shipment."""
import re
from dataclasses import dataclass


_MODES = {
    "same-day": re.compile(r"\bsame[ \-‐‑–]+(?:working[ \-‐‑–]+)?day\b|එදිනම|அன்றே|அதே நாளில்", re.I),
    "express": re.compile(r"\bexpress\b|விரைவு டெலிவரி", re.I),
}
_QUESTION = re.compile(r"[?？]|^(?:what|when|where|does|is|are|can|could|will|please (?:tell|check))\b", re.I)
_OTHER_FLOW = re.compile(
    r"\b(?:pick[ -]?up|collect from (?:the|your) (?:shop|counter)|refund|return|warranty|repair|"
    r"claim|receipt|shelf life|best before|storage life|return shipping|my order|track(?:ing)?|"
    r"waybill|another (?:shop|seller)|other (?:shop|seller)|cancel|book|upgrade|reschedule|"
    r"can you (?:change|switch|add)\b)\b|ආපසු|වගකීම් ඉල්ල|තියාගන්න|திருப்பி|உத்தரவாதக் கோர", re.I,
)
_FEE = re.compile(r"\b(?:fees?|charges?|price|cost|rates?|free|how much|kiyada|gasthuwa)\b|ගාස්තු|கட்டணம்", re.I)
_PUBLISHED = re.compile(r"\b(?:publish(?:ed)?|list(?:ed)?|policy|terms?|post(?:ed)?|state[ds]?)\b|පළ කර|සඳහන්|குறிப்பிட", re.I)
_ASKS = {
    "cutoff": re.compile(
        r"\b(?:cut[ -]?off|noon|before|after|at)\b.{0,20}(?:\b(?:noon|midday|\d{1,2}:\d\d)\b)|"
        r"\b(?:cut[ -]?off|noon|midday|after confirmation|time of (?:placing|confirming))\b|"
        r"(?:confirm|order).{0,18}\b\d{1,2}:\d\d\b|(?:දවල්|மதியம்)\s*\d{1,2}:\d\d|"
        r"(?:කලින්|පස්සේ).{0,30}(?:දවල්|\d{1,2}:\d\d)|முன்|பிறகு", re.I,
    ),
    "coverage": re.compile(r"\b(?:zones?|radius|coverage|districts?|areas?|islandwide|\d+\s*km)\b|ප්‍රදේශ|பகுதி", re.I),
    "calendar": re.compile(r"\b(?:weekends?|saturdays?|sundays?|public holidays?|working days?)\b|සති අන්ත|வார இறுதி", re.I),
    "weather": re.compile(r"\b(?:weather|heavy rain|storms?|floods?)\b|වැස්ස|மழை", re.I),
    "arrival": re.compile(r"\b(?:guarantee(?:d)?|promise|exact (?:delivery|arrival|time)|arrive (?:by|at))\b|සහතික|உத்தரவாத", re.I),
}
_EVIDENCE = {
    **_ASKS,
    "cutoff": re.compile(
        r"\b(?:cut[ -]?off|noon|midday|\d{1,2}:\d\d|after confirmation|next working day)\b"
        r"|දවල්|மதியம்", re.I,
    ),
    "arrival": re.compile(
        r"\b(?:no|not|never|cannot|can’t|can't)\b[^.!?]{0,68}\b(?:guarantee\w*|promise\w*)\b|"
        r"\b(?:guarantee\w*|promise\w*)\b[^.!?]{0,35}\b(?:not|unavailable)\b|සහතික නැහැ|உத்தரவாதம் இல்லை", re.I,
    ),
}
_RELATION = re.compile(
    r"^(?:orders?\s+(?:confirmed|placed|at|after|on|outside)\b|weekend orders?|heavy rain|in (?:bad|severe) weather|"
    r"however\b|but\b|only\b|this\b|there is no\b|(?:the )?(?:coverage|same[ -]day cutoff)\b|"
    r"exact (?:delivery|arrival)|(?:the )?estimate is|"
    r"(?:at or after|after|before)\s+(?:noon|midday|\d{1,2}:\d\d)|"
    r"(?:on|during)\s+(?:weekends?|public holidays?))", re.I,
)
_OTHER_SERVICE = re.compile(
    r"\b(?:standard|economy|next[ -]day|ground|air) (?:delivery|shipping|service|courier|post)\b", re.I,
)
_SPLIT = re.compile(r"\n+|(?<=[.!?])\s+")
_PII = re.compile(r"@|https?://|\b(?:VD|VWB)[ -]?\d+\b|(?:\d[ +().-]*){8}", re.I)
_ROMANIZED = re.compile(
    r"\b(?:thiyenawada|tiyenawada|puluwanda|thibunata|kalin|passe|mekata|hari da|sure da|kiyada)\b", re.I,
)


@dataclass(frozen=True)
class DeliveryPolicyRequest:
    modes: frozenset[str]
    topics: frozenset[str]


def delivery_policy_request(message):
    """Explicit service-policy questions, not tracking, checkout, or a fee quote."""
    if len(message) > 300 or not _QUESTION.search(message) or _OTHER_FLOW.search(message):
        return None
    modes = frozenset(name for name, cue in _MODES.items() if cue.search(message))
    if not modes:
        return None
    if _FEE.search(message):
        return DeliveryPolicyRequest(modes, frozenset({"fee"})) if _PUBLISHED.search(message) else None
    topics = frozenset(name for name, cue in _ASKS.items() if cue.search(message))
    return DeliveryPolicyRequest(modes, topics) if topics else None


def delivery_policy_locale(message, *, preferred=None, stored="en"):
    if preferred in _LOCAL:
        return preferred
    if re.search(r"[\u0d80-\u0dff]", message):
        return "si"
    if re.search(r"[\u0b80-\u0bff]", message):
        return "ta"
    if _ROMANIZED.search(message):
        return "si-Latn"
    return stored if stored in _LOCAL else "en"


_LOCAL = {
    "en": (
        "The seller’s published delivery terms say:",
        "The seller hasn’t confirmed that detail in the published delivery terms.",
        "The seller hasn’t listed a fee in the published delivery terms for this service.",
        "This does not confirm a specific order or guarantee its arrival time.",
    ),
    "si": (
        "විකුණුම්කරු පළ කර ඇති delivery කොන්දේසි මෙහෙමයි:",
        "ඒ විස්තරේ පළ කර ඇති delivery කොන්දේසිවල සඳහන් කරලා නැහැ.",
        "මේ සේවාවට ගාස්තුවක් delivery කොන්දේසිවල සඳහන් කරලා නැහැ.",
        "මේකෙන් ඇණවුමක් හෝ ලැබෙන වෙලාවක් තහවුරු වෙන්නේ නැහැ.",
    ),
    "si-Latn": (
        "Seller dala thiyena delivery conditions mehemai:",
        "E detail eka seller ge delivery terms wala sadahan wela na.",
        "Me service eke fee eka seller ge delivery terms wala sadahan wela na.",
        "Meken order eka hari labena welawa hari confirm wenne na.",
    ),
    "ta": (
        "விற்பனையாளர் வெளியிட்ட டெலிவரி நிபந்தனைகள்:",
        "அந்த விவரம் வெளியிடப்பட்ட டெலிவரி நிபந்தனைகளில் குறிப்பிடப்படவில்லை.",
        "இந்தச் சேவைக்கான கட்டணம் வெளியிடப்பட்ட டெலிவரி நிபந்தனைகளில் குறிப்பிடப்படவில்லை.",
        "இது குறிப்பிட்ட ஆர்டரையோ அது வந்து சேரும் நேரத்தையோ உறுதி செய்யாது.",
    ),
}


def delivery_policy_reply(request, policy, locale):
    """Quote complete scoped clauses; do not compute zone, date, ETA or amount."""
    label, unknown, fee_unknown, not_guaranteed = _LOCAL[locale]
    if not isinstance(policy, str) or not policy.strip():
        return fee_unknown if request.topics == {"fee"} else unknown
    if len(policy) > 4000 or _PII.search(policy):
        return unknown
    if request.topics == {"fee"}:
        # If the seller does mention a fee, keep the existing rate route. This
        # slice is not a promise about the eligible price, tax, district or weight.
        return None if _FEE.search(policy) else fee_unknown
    chosen, answered = [], set()
    scoped = False
    for sentence in filter(None, (part.strip() for part in _SPLIT.split(policy))):
        modes = {name for name, cue in _MODES.items() if cue.search(sentence)}
        if modes or _OTHER_SERVICE.search(sentence) or not _RELATION.search(sentence):
            scoped = bool(modes & request.modes)
        if not scoped:
            continue
        if _OTHER_FLOW.search(sentence) or _FEE.search(sentence):
            # An unhandled condition can change how this service applies.
            # Do not quote a partial rule as if it were the complete policy.
            return unknown
        evidence = {kind for kind, cue in _EVIDENCE.items() if cue.search(sentence)}
        # Retain a contiguous qualification rather than inferring eligibility
        # from a separate time, district, or an unrelated delivery service.
        if evidence or _RELATION.search(sentence):
            chosen.append(sentence)
            answered.update(evidence)
    if not request.topics & answered:
        return unknown
    if len(chosen) > 8 or sum(map(len, chosen)) > 720:
        return unknown  # do not truncate away a necessary late condition
    return "\n\n".join((label, " ".join(chosen), not_guaranteed,
                       *((unknown,) if request.topics - answered else ())))
