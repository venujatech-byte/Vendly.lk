"""Recognize an explicitly linked-only, first-party order status request."""
import re
import unicodedata


_REFERENCE = r"(?P<reference>(?:vd|vwb)[- ]?[0-9]{1,12})"
# Separate the two complete clauses; punctuation is not consent by itself.
_EN_BREAK = r"[.!?;,] "
_EN_VERIFICATION = r"(?:the )?(?:phone |mobile )?verification"
_EN_VERIFY_ORDER = r"(?:try to )?verify (?:it|(?:this|the) order)"
_EN_START = rf"(?:start|begin) {_EN_VERIFICATION}"
_EN_STOP = (
    r"(?:if it(?: isn't| is not|'s not) linked(?: to this chat| here)?|otherwise|if not),? "
    r"(?:please,? )?"
    rf"(?:stop before {_EN_VERIFICATION}|(?:don't|do not) (?:{_EN_START}|{_EN_VERIFY_ORDER}|"
    rf"ask (?:me )?for (?:my |the |a )?(?:mobile|phone) number"
    rf"(?: or (?:proceed|{_EN_START}|{_EN_VERIFY_ORDER}))?))"
)
_ASKS = (
    ("en",
     rf"(?:please )?(?:tell|show) me the status of my (?:own )?order {_REFERENCE} "
     rf"only if it(?: is|'s) already linked (?:to this chat|here){_EN_BREAK}{_EN_STOP}"),
    ("en",
     rf"if my (?:own )?order {_REFERENCE} is already linked (?:to this chat|here), "
     rf"(?:please )?(?:tell|show) me its status{_EN_BREAK}{_EN_STOP}"),
    ("si",
     rf"{_REFERENCE} මගේ ඇණවුමේ තත්ත්වය මේ (?:චැට් එකට|කතාබහට) දැනටමත් සම්බන්ධ නම් විතරක් කියන්න[.?] "
     r"සම්බන්ධ නැත්නම් (?:මගේ )?(?:(?:ජංගම )?දුරකථන අංකය අහන්න එපා|තහවුරු කරන්න පටන් ගන්න එපා)"),
    ("si-Latn",
     rf"{_REFERENCE} mage order eke status eka me chat ekata (?:danatama|already) "
     r"link wela nam witharai kiyanna[.?] link wela nathnam "
     r"(?:(?:mage )?(?:mobile|phone) number eka ahanna epa(?:, verify karanna epa)?|verify karanna epa)"),
    ("ta",
     rf"{_REFERENCE} என்ற என் ஆர்டரின் நிலையை, அது (?:இந்தச் சாட்டுடன்|இந்த உரையாடலுடன்) "
     r"ஏற்கனவே இணைக்கப்பட்டிருந்தால் மட்டும் சொல்லுங்கள்[.?] இணைக்கப்படவில்லை என்றால் "
     r"(?:என் (?:மொபைல்|தொலைபேசி) எண்ணைக் கேட்க வேண்டாம்|சரிபார்ப்பைத் தொடங்க வேண்டாம்)"),
)
_RULES = tuple((locale, re.compile(rf"{body}[.?]?", re.I)) for locale, body in _ASKS)

_UNKNOWN = {
    "en": "I can’t confirm that order from the orders already linked to this chat.",
    "si": "මේ කතාබහට දැනට සම්බන්ධ ඇණවුම්වලින් ඒ ඇණවුම තහවුරු කරන්න බැහැ.",
    "si-Latn": "Me chat ekata danatama link wela thiyena orders walin e order eka thahawuru karanna ba.",
    "ta": "இந்த உரையாடலுடன் ஏற்கனவே இணைக்கப்பட்ட ஆர்டர்களில் அந்த ஆர்டரை உறுதிப்படுத்த முடியவில்லை.",
}


def linked_only_order_status_request(message):
    text = unicodedata.normalize("NFC", message).replace("’", "'")
    text = " ".join(text.split())
    if len(text) > 300:
        return None
    for locale, rule in _RULES:
        if match := rule.fullmatch(text):
            return locale, match["reference"].replace(" ", "-").upper()
    return None


def unconfirmed_linked_order_text(locale):
    return _UNKNOWN[locale]
