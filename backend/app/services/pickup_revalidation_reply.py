"""Read an explicitly published pickup-move rule, never a buyer's proof."""
import re
import unicodedata


_DASHES = str.maketrans("’‐‑‒–—", "'-----")
_EN_MOVE = r"after (?:the )?pickup (?:branch|desk|counter) (?:move(?:d|s)?|changed|has moved)"
_EN_OLD = r"(?:the )?(?:old|previous|existing|earlier)"
_SL_MOVE = r"(?:pickup )?branch eka (?:maru|wenas) (?:unama|unata passe|welata passe)"
_SL_CONFIRM = r"(?:seller|shop eken|kaden) (?:ayeth )?confirm karaganna (?:one ?da|ona ?da)"
_SL_VALID = r"(?:sure ?da|accept wenawa ?da|valid ?da|thawama wada karana ?da|use karanna puluwan ?da)"
_SI_MOVE = r"pickup (?:ශාඛාව|කවුන්ටරය) මාරු (?:වුණාම|වුනාම|වුණාට පස්සේ)"
_SI_CONFIRM = r"(?:කඩෙන්|විකුණුම්කරුගෙන්) (?:ආයෙත් |නැවත )?තහවුරු කරගන්න (?:ඕනෙද|ඕනද|අවශ්‍යද)"
_TA_MOVE = r"(?:pickup |பொருள் பெறும் )கிளை (?:மாறிய|மாற்றப்பட்ட) பிறகு"
_TA_REF = r"(?:pickup reference|பெறுதல் குறிப்பு)"
_TA_CONFIRM = r"(?:கடை )?மீண்டும் உறுதி செய்ய வேண்டுமா"

# Whole public questions only. Do not delete extra clauses or accept identifiers,
# requests to message/book, or questions about whether an individual is cleared.
_ASKS = [(locale, topic, re.compile(pattern)) for locale, topic, pattern in (
    ("en", "reference",
     rf"{_EN_MOVE},? (?:does {_EN_OLD} pickup reference still work|"
     rf"(?:can the buyer|can buyers) still use {_EN_OLD} pickup reference|"
     rf"is {_EN_OLD} pickup reference still (?:valid|accepted))"
     r"(?:,? (?:or )?(?:does the seller need to|must the seller) (?:confirm (?:it|the move)|reconfirm it))?"),
    ("en", "appointment",
     rf"{_EN_MOVE},? (?:does {_EN_OLD} pickup appointment need (?:to be reconfirmed|seller confirmation again)"
     rf"|(?:do buyers|do i) need to reconfirm {_EN_OLD} pickup appointment)"
     r"(?: (?:with|by) the seller)?"),
    ("en", "screenshot",
     rf"{_EN_MOVE},? is (?:an? )?(?:old )?order confirmation screenshot (?:enough proof|accepted)"
     r" (?:instead of|without) (?:the )?(?:existing )?pickup reference"),
    ("si-Latn", "reference",
     rf"{_SL_MOVE},? (?:parana|kalin) (?:pickup )?reference eka {_SL_VALID}"
     rf"(?:[,?] ?{_SL_CONFIRM})?"),
    ("si-Latn", "appointment",
     rf"pickup branch eka (?:maru|wenas) (?:unama|unata passe|welata passe),? "
     rf"(?:kalin|parana) (?:dala thiyena )?(?:pickup )?appointment eka (?:aye |ayeth )?{_SL_CONFIRM}"),
    ("si", "reference",
     rf"{_SI_MOVE},? (?:පරණ|කලින් දීපු) (?:pickup )?(?:reference එක|යොමු අංකය) "
     rf"(?:තවම )?(?:පිළිගන්නවද|භාවිත කරන්න පුළුවන්ද)(?:[,?] ?{_SI_CONFIRM})?"),
    ("si", "appointment",
     rf"{_SI_MOVE},? කලින් (?:දාපු|වෙන් කළ) (?:pickup )?(?:appointment එක|හමුව) "
     rf"(?:ආයෙත් |නැවත )?{_SI_CONFIRM}"),
    ("ta", "reference",
     rf"{_TA_MOVE},? (?:பழைய|முந்தைய) {_TA_REF} (?:இன்னும் )?(?:ஏற்கப்படுமா|பயன்படுத்தலாமா)"
     rf"(?:[,?] ?{_TA_CONFIRM})?"),
    ("ta", "appointment",
     rf"{_TA_MOVE},? (?:முந்தைய|பழைய) (?:pickup )?முன்பதிவை {_TA_CONFIRM}"),
)]

# Deliberately limited seller grammar. A qualifying sentence must state the
# old proof/appointment and its dependency directly; quote no raw seller text.
_MOVE = r"(?:(?:when|after) the pickup (?:branch|desk|counter) (?:changes|moves|is moved|relocates)|after (?:a|the) pickup branch move)"
_REF = r"(?:an?|the) (?:existing|old|original|previous) pickup reference"
_CONFIRM = r"(?:only )?(?:after|once) the (?:seller|shop) confirms? (?:it was moved|the move|the transfer|the relocation)"
_PUBLIC_CLAIMS = {topic: tuple(map(re.compile, patterns)) for topic, patterns in {
    "reference": (
        rf"(?:{_MOVE},? )?(?:the )?(?:new|relocated) branch accepts {_REF} {_CONFIRM}",
        rf"{_MOVE},? {_REF} (?:is accepted|can be used|still works) {_CONFIRM}",
        rf"{_MOVE},? {_REF} (?:is not accepted|can't be used) unless the (?:seller|shop) confirms? (?:the move|the transfer|the relocation)",
    ),
    "appointment": (
        r"(?:pickup )?appointments? (?:booked|made) for the (?:previous|old|former) pickup branch "
        r"must be (?:confirmed again|reconfirmed) by the (?:seller|shop) before (?:arrival|collection)(?: at the new branch)?",
        rf"{_MOVE},? (?:an?|the) (?:old|previous|existing) pickup appointment must be (?:confirmed again|reconfirmed) by the (?:seller|shop)"
        r"(?: before (?:arrival|collection))?",
    ),
    "screenshot": (
        rf"{_MOVE},? (?:an? )?(?:old )?order confirmation screenshot "
        r"(?:does not replace|is not a substitute for|cannot replace) (?:the )?(?:existing )?pickup reference",
    ),
}.items()}
_MOVED = re.compile(r"\b(?:old|original|existing|earlier|previous|new branch|former|relocat\w*|mov(?:e|ed|es)|changes?)\b")
_ABOUT = {
    "reference": re.compile(r"\bpickup references?\b"),
    "appointment": re.compile(r"\b(?:appointments?|bookings?)\b"),
    "screenshot": re.compile(r"\bscreenshots?\b"),
}
_ATTACHED = re.compile(
    r"^(?:only if|if|provided|but|unless|except|exceptions?|subject to|restrictions?|not on|no collection|this (?:rule|reference|appointment|does not apply|only)|"
    r"the above|the rule|the policy|before|after|on (?:weekdays?|weekends?|mondays?|tuesdays?|wednesdays?|thursdays?|fridays?|saturdays?|sundays?))\b"
)
_PICKUP_CONTEXT = re.compile(r"\bpickup\b")
_SELLER_SIDE_SCOPE = re.compile(r"\b(?:returns?|refunds?|warranty|bank|courier)\b")

_WORDING = {
    "en": {
        "reference": "The shop says an existing pickup reference is accepted only after the seller confirms the pickup move.",
        "appointment": "The shop says the seller must reconfirm a previous pickup appointment before collection at the new branch.",
        "screenshot": "The shop says an order confirmation screenshot does not replace the pickup reference after a branch move.",
        "unknown": "I can’t confirm the shop’s pickup rule after the branch move. Check with the seller before travelling.",
    },
    "si": {
        "reference": "කඩේ නියමය අනුව, pickup එක මාරු කළ බව කඩෙන් තහවුරු කළාට පස්සේ විතරයි පරණ pickup reference එක භාවිත කරන්න පුළුවන්.",
        "appointment": "කඩේ සඳහන් කරන විදිහට, අලුත් ශාඛාවෙන් ගන්න කලින් පරණ pickup appointment එක ආයෙත් කඩෙන් තහවුරු කරගන්න ඕනේ.",
        "screenshot": "කඩේ සඳහන් කරන විදිහට, ශාඛාව මාරු වුණාට පස්සේ order confirmation screenshot එකක් pickup reference එක වෙනුවට භාවිත කරන්න බැහැ.",
        "unknown": "ශාඛාව මාරු වුණාට පස්සේ pickup නියමය තහවුරු කරන්න බැහැ. යන්න කලින් කඩෙන් අහන්න.",
    },
    "si-Latn": {
        "reference": "Pickup eka maru una eka shop eken confirm kalata passe witharai parana pickup reference eka use karanna puluwan kiyala shop eke dala thiyenawa.",
        "appointment": "Shop eke rule eka anuwa, aluth branch eken ganna yanna issella kalin pickup appointment eka shop eken ayeth confirm karaganna one.",
        "screenshot": "Shop eken kiyala thiyenne branch eka maru unata passe order confirmation screenshot eka pickup reference eka wenuwata use karanna ba kiyala.",
        "unknown": "Branch eka maru unata passe pickup rule eka confirm karanna ba. Yanna kalin shop eken ahanna.",
    },
    "ta": {
        "reference": "பொருளைப் பெறும் ஏற்பாடு மாற்றப்பட்டதைக் கடை உறுதிசெய்த பிறகே பழைய pickup reference ஏற்கப்படும் என்று கடை குறிப்பிட்டுள்ளது.",
        "appointment": "புதிய கிளையில் பொருளைப் பெறுவதற்கு முன்பு பழைய முன்பதிவைக் கடை மீண்டும் உறுதிசெய்ய வேண்டும் என்று கடை குறிப்பிட்டுள்ளது.",
        "screenshot": "கிளை மாறிய பிறகு ஆர்டர் உறுதிப்படுத்தல் திரைப்பிடிப்பு pickup reference-க்கு மாற்றாகாது என்று கடை குறிப்பிட்டுள்ளது.",
        "unknown": "கிளை மாறிய பிறகு பொருளைப் பெறுவதற்கான கடையின் விதியை உறுதிப்படுத்த முடியவில்லை. கிளம்பும் முன் கடையிடம் கேளுங்கள்.",
    },
}


def _text(value):
    return " ".join(unicodedata.normalize("NFC", value).translate(_DASHES).casefold().split())


def pickup_revalidation_question(message):
    if not isinstance(message, str) or len(message) > 205:
        return None
    text = _text(message).rstrip(" .!?？")
    for locale, topic, pattern in _ASKS:
        if pattern.fullmatch(text):
            implicit = locale == "si-Latn" and topic == "reference" and "pickup" not in text.split()
            return locale, topic, implicit
    return None


def _seller_sentences(terms):
    if not isinstance(terms, str) or len(terms) > 4000:
        return []
    return [_text(line).rstrip(" .!?") for line in re.split(r"(?<=[.!?])\s+|[\r\n]+", terms) if line.strip()]


def _read_published_rule(terms, topic):
    related = recognized = previous = False
    ambiguous = False
    for line in _seller_sentences(terms):
        if previous and _ATTACHED.match(line):
            ambiguous = True  # Never strip an additional condition from the seller's rule.
        previous = any(pattern.fullmatch(line) for pattern in _PUBLIC_CLAIMS[topic])
        recognized |= previous
        scoped = bool(_ABOUT[topic].search(line) and _MOVED.search(line)
                      and (_PICKUP_CONTEXT.search(line) or not _SELLER_SIDE_SCOPE.search(line)))
        related |= previous or scoped
        ambiguous |= scoped and not previous
    return related, recognized and not ambiguous


def public_pickup_revalidation_reply(terms, topic, *, implicit, locale):
    related, supported = _read_published_rule(terms, topic)
    if implicit and not related:
        return None  # Without public pickup context, a branch/reference may mean a bank.
    copy = _WORDING.get(locale, _WORDING["en"])
    return copy[topic] if supported else copy["unknown"]
