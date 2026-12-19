"""Direct current/exception hours: no clock, holiday lookup or availability inference."""
import re
import unicodedata

_EN_SHOP = r"(?:your|the) (?:shop|store)"
_EN_OPEN = rf"(?:are you open|is {_EN_SHOP} open|do you open|does {_EN_SHOP} open)"
_EN_TIME = rf"what time (?:do you|does {_EN_SHOP}) (?:open|close)"
_SI_SHOP = r"(?:කඩේ|සාප්පුව|වෙළඳසැල)"
_SI_OPEN = r"(?:ඇරලාද|විවෘතද|අරිනවද)"
_SI_TIME = r"(?:කීයට (?:අරිනවද|වහනවද)|විවෘත කරන (?:වෙලාව|වේලාව) මොකක්ද)"
_LATIN_SHOP = r"(?:shop|store) eka"
_LATIN_OPEN = r"(?:open da|arinawada|wahanawada)"
_TA_SHOP = r"(?:உங்கள் )?கடை"
_TA_OPEN = r"(?:திறந்திருக்கிறதா|திறக்குமா)"

_DIRECT = tuple((locale, scope, re.compile(pattern)) for locale, scope, pattern in (
    ("en", "current", rf"{_EN_OPEN}(?: (?:right )?now)?"),
    ("en", "today", rf"(?:{_EN_OPEN}|{_EN_TIME}) today"),
    ("en", "sunday", rf"(?:{_EN_OPEN}|{_EN_TIME}) on sundays?"),
    ("en", "dated-sunday", rf"(?:{_EN_OPEN}|{_EN_TIME}) (?:this|next) sunday"),
    ("en", "poya", rf"{_EN_OPEN} (?:on poya days?|for poya)"),
    ("en", "dated-poya", rf"(?:{_EN_OPEN}|{_EN_TIME}) on (?:this|the next|next) poya(?: (?:day|holiday))?"),
    ("si", "current", rf"(?:දැන් )?{_SI_SHOP} {_SI_OPEN}"),
    ("si", "today", rf"අද {_SI_SHOP} (?:{_SI_OPEN}|{_SI_TIME})"),
    ("si", "sunday", rf"ඉරිදා {_SI_SHOP} (?:{_SI_OPEN}|{_SI_TIME})"),
    ("si", "dated-sunday", rf"මේ ඉරිදා {_SI_SHOP} (?:{_SI_OPEN}|{_SI_TIME})"),
    ("si", "poya", rf"පෝය (?:දවසට|දිනවල) {_SI_SHOP} {_SI_OPEN}"),
    ("si-Latn", "current", rf"(?:(?:dan|danma) )?{_LATIN_SHOP} {_LATIN_OPEN}"),
    ("si-Latn", "today", rf"ada {_LATIN_SHOP} {_LATIN_OPEN}"),
    ("si-Latn", "sunday", rf"irida {_LATIN_SHOP} {_LATIN_OPEN}"),
    ("si-Latn", "dated-sunday", rf"me irida {_LATIN_SHOP} {_LATIN_OPEN}"),
    ("si-Latn", "poya", rf"poya (?:dawasata|dawas wala) {_LATIN_SHOP} {_LATIN_OPEN}"),
    ("ta", "current", rf"(?:இப்போது )?{_TA_SHOP} (?:இப்போது )?{_TA_OPEN}"),
    ("ta", "today", rf"இன்று {_TA_SHOP} {_TA_OPEN}"),
    ("ta", "sunday", rf"ஞாயிற்றுக்கிழமை {_TA_SHOP} {_TA_OPEN}"),
    ("ta", "dated-sunday", rf"இந்த ஞாயிற்றுக்கிழமை {_TA_SHOP} {_TA_OPEN}"),
    ("ta", "poya", rf"போயா நாட்களில் {_TA_SHOP} {_TA_OPEN}"),
))


def current_shop_hours_request(message):
    """Full direct shop hours only; never drop other asks or named qualifiers."""
    clean = " ".join(unicodedata.normalize("NFKC", message).casefold().split()).rstrip(" ?!.")
    return next(((locale, scope) for locale, scope, pattern in _DIRECT if pattern.fullmatch(clean)), None)


_TEXT = {
    "en": {
        "current": "I can’t confirm whether the shop is open right now.",
        "today": "I can’t confirm the shop’s opening hours for today.",
        "sunday": "I can’t confirm the shop’s Sunday hours.",
        "dated-sunday": "I can’t confirm the shop’s hours for that Sunday.",
        "poya": "I can’t confirm the shop’s Poya hours.",
        "dated-poya": "I can’t confirm the shop’s hours for that Poya holiday.",
    },
    "si": {
        "current": "දැන් කඩේ ඇරලාද කියලා තහවුරු කරන්න බැහැ.",
        "today": "අද කඩේ විවෘත වෙලාවන් තහවුරු කරන්න බැහැ.",
        "sunday": "ඉරිදා කඩේ විවෘත වෙලාවන් තහවුරු කරන්න බැහැ.",
        "dated-sunday": "ඒ ඉරිදා කඩේ විවෘත වෙලාවන් තහවුරු කරන්න බැහැ.",
        "poya": "පෝය දිනවල කඩේ විවෘත වෙලාවන් තහවුරු කරන්න බැහැ.",
        "dated-poya": "ඒ පෝය දවසේ කඩේ විවෘත වෙලාවන් තහවුරු කරන්න බැහැ.",
    },
    "si-Latn": {
        "current": "Dan shop eka aralada kiyala thahawuru karanna ba.",
        "today": "Ada shop eka arina welawal thahawuru karanna ba.",
        "sunday": "Irida shop eka arina welawal thahawuru karanna ba.",
        "dated-sunday": "E irida shop eke opening hours thahawuru karanna ba.",
        "poya": "Poya dawaswala shop eke opening hours thahawuru karanna ba.",
        "dated-poya": "E poya dawase shop eke opening hours thahawuru karanna ba.",
    },
    "ta": {
        "current": "கடை இப்போது திறந்திருக்கிறதா என்பதை உறுதிப்படுத்த முடியவில்லை.",
        "today": "இன்றைக்கான கடையின் திறந்திருக்கும் நேரத்தை உறுதிப்படுத்த முடியவில்லை.",
        "sunday": "ஞாயிற்றுக்கிழமை கடையின் திறந்திருக்கும் நேரத்தை உறுதிப்படுத்த முடியவில்லை.",
        "dated-sunday": "அந்த ஞாயிற்றுக்கிழமையன்று கடை திறந்திருக்கும் நேரத்தை உறுதிப்படுத்த முடியவில்லை.",
        "poya": "போயா நாட்களில் கடை திறந்திருக்கும் நேரத்தை உறுதிப்படுத்த முடியவில்லை.",
        "dated-poya": "அந்தப் போயா நாளில் கடை திறந்திருக்கும் நேரத்தை உறுதிப்படுத்த முடியவில்லை.",
    },
}


def current_shop_hours_reply(scope, locale):
    """Current or holiday hours are unconfirmed without an authoritative date/exception feed."""
    return _TEXT[locale][scope]
