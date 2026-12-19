"""Direct current/exception hours: no clock, holiday lookup or availability inference."""
import re
import unicodedata

from app.services.private_payment_reply import safe_public_payment_policy
from app.services.public_shop_hours import bare_sunday_window_agrees
from app.services.shopper_reply_claims import has_unproven_action_claim
from app.services.shopping_private_history import has_private_payment_value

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



_ALT_HOURS_FAQ = re.compile(
    r"\b(?:sundays?|saturdays?|weekends?|weekdays?|poya|irida|(?:open|business|opening|closing) hours|"
    r"opening|closing|open|closed|closure|holidays?|appointments?|relocat\w*|moved|new (?:shop|store|address|location|branch))\b"
    r"|\d{1,2}:\d{2}|ඉරිදා|පෝය|විවෘත|වසා|වහන|අරින|නිවාඩු|නව ස්ථානය|"
    r"ஞாயிற|போயா|திற|மூட|விடுமுறை|இடமாற்ற",
    re.I,
)
_NOT_PLAIN = re.compile(r"@|https?://|\bwww\.|\b(?:vd|vwb)-[a-z0-9]|[<>\[\]\u202a-\u202e\u2066-\u2069]", re.I)
# Colon-delimited time windows never look like a phone number. Guard
# typographic dashes/slashes too, which pasted contact text may contain.
_PHONE_SHAPED = re.compile(r"(?<!\w)\+?(?:\d[\s()./‐‑‒–—-]*){7,15}(?!\d)")
_DATED_NOTE = re.compile(
    r"\b(?:today|tomorrow|right now|(?:this|next|coming) sunday|"
    r"ada|heta|danma|dan|(?:me|ilanga|labana) irida)\b"
    r"|අද|හෙට|දැන්|මේ ඉරිදා|ලබන ඉරිදා|இன்று|நாளை|இப்போது|இந்த ஞாயிற்று|அடுத்த ஞாயிற்று",
    re.I,
)

_SUNDAY_SOURCE = {
    "en": "",
    "si": "කඩේ පළ කළ විවෘත වේලාවන් පිළිබඳ සටහන:\n\n",
    "si-Latn": "Shop eka dala thiyena opening hours note eka:\n\n",
    "ta": "கடை வெளியிட்ட திறந்திருக்கும் நேரக் குறிப்பு:\n\n",
}


_MONTH = (
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|"
    r"sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?|"
    r"ජනවාරි|පෙබරවාරි|මාර්තු|අප්‍රේල්|මැයි|ජූනි|ජූලි|අගෝස්තු|සැප්තැම්බර්|ඔක්තෝබර්|නොවැම්බර්|දෙසැම්බර්|"
    r"ஜனவரி|பிப்ரவரி|மார்ச்|ஏப்ரல்|மே|ஜூன்|ஜூலை|ஆகஸ்ட்|செப்டம்பர்|அக்டோபர்|நவம்பர்|டிசம்பர்)"
)
_DAY = r"(?:0?[1-9]|[12]\d|3[01])(?:st|nd|rd|th)?"
_ABSOLUTE_DATE = re.compile(
    rf"(?<!\w)(?:{_DAY}\s+(?:of\s+)?{_MONTH}|{_MONTH}\s+{_DAY})(?!\w)"
    r"|(?<!\d)(?:\d{4}[-/.]\d{1,2}[-/.]\d{1,2}|\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4})(?!\d)"
    # A yearless slash date is clear immediately after the named weekday
    # with a date-like boundary; an appointment duration such as 1/2 hr is not.
    r"|(?<!\w)(?:sun(?:day)?s?|irida|ඉරිදා|ஞாயிற்றுக்கிழமை)[ ,:]+(?:on\s+)?"
    r"(?:0?[1-9]|[12]\d|3[01])/(?:0?[1-9]|1[0-2])(?=\s*(?:[.,;:]|\d{1,2}:|only\b|$))",
    re.I,
)
_ONE_OFF_EVENT = re.compile(
    r"\b(?:one[- ]off|single day only|launch event|special event only|one[- ]time event)\b"
    r"|එදින පමණයි|එක් දිනක් පමණයි|திறப்பு விழா|ஒரு நாள் மட்டும்", re.I,
)
_RECURRING_SUNDAY = re.compile(
    r"\b(?:sun(?:day)?s?|weekends?|daily|every day|each day|all days|irida|hama dawasema)\b"
    r"|ඉරිදා|සෑම දිනකම|දිනපතා|ஞாயிற|தினமும்|ஒவ்வொரு நாளும்",
    re.I,
)
_SCHEDULE_FACT = re.compile(
    r"\b(?:hours|open(?:s|ing)?|clos(?:e|es|ed|ing)|appointment|arinaw|wahanaw)\b"
    r"|\d{1,2}:\d{2}|විවෘත|ඇර|වසා|திற|மூட", re.I,
)
_OTHER_CALENDAR = re.compile(
    r"\b(?:mon(?:day)?s?|tue(?:sday)?s?|wed(?:nesday)?s?|thu(?:rsday)?s?|fri(?:day)?s?|"
    r"sat(?:urday)?s?|weekdays?|poya|holidays?)\b"
    r"|සඳුදා|අඟහරුවාදා|බදාදා|බ්‍රහස්පතින්දා|සිකුරාදා|සෙනසුරාදා|පෝය|"
    r"திங்கள்|செவ்வாய்|புதன்|வியாழன்|வெள்ளி|சனி|போயா",
    re.I,
)
_DATED_CLOSURE = re.compile(
    r"^(?:exception:\s*)?(?:(?:the (?:shop|store|showroom) (?:is|will be)|we are) )?closed\b"
    r"|^(?:වසා ඇත|மூடப்படும்|மூடப்பட்டுள்ளது)", re.I,
)


def _ordinary_sunday_authority(note):
    """Keep a bounded recurring rule, not a dated event or another weekday."""
    if _DATED_NOTE.search(note):
        return False
    ordinary = False
    schedule_evidence = False
    for clause in re.split(r"[;\n]+|(?<=[.!?])\s+", note.strip()):
        if _ABSOLUTE_DATE.search(clause) or _ONE_OFF_EVENT.search(clause):
            # Keep a separate, explicit dated closure only when another
            # clause independently supplies the recurring Sunday policy.
            if not (_ABSOLUTE_DATE.search(clause) and _DATED_CLOSURE.search(clause.strip())):
                return False
            schedule_evidence = True
            continue
        day = _RECURRING_SUNDAY.search(clause)
        fact = _SCHEDULE_FACT.search(clause)
        ordinary |= bool(day and fact)
        schedule_evidence |= bool(day or fact or _OTHER_CALENDAR.search(clause))
    # An opaque typed note is legacy seller prose, not an inferred schedule.
    return ordinary or not schedule_evidence


def recurring_sunday_hours_reply(business, locale):
    """Only an unopposed published seller policy, in full and without paraphrase."""
    unknown = current_shop_hours_reply("sunday", locale)
    if not isinstance(business, dict) or business.get("status", "active") != "active":
        return unknown
    answers = business.get("storefrontPolicyAnswers") or {}
    location = business.get("storeLocation")
    if location is None:
        location = {}
    if (not isinstance(answers, dict) or not isinstance(location, dict)
            or location.get("isOnlineOnly", False) is not False):
        return unknown
    note = answers.get("openingHours")
    if not isinstance(note, str) or not note.strip() or len(note) > 500:
        return unknown
    normalized = unicodedata.normalize("NFKC", note)
    if (_NOT_PLAIN.search(normalized) or _PHONE_SHAPED.search(normalized)
            or not _ordinary_sunday_authority(normalized)
            or any(unicodedata.category(c) == "Cc" and c not in "\n\t" for c in note)
            or not safe_public_payment_policy(note) or has_private_payment_value(note)
            or has_unproven_action_claim(note)):
        return unknown
    alternate = location.get("openingHours")
    if alternate is not None and (not isinstance(alternate, str) or (
        alternate.strip() and alternate.strip() != note.strip() and not bare_sunday_window_agrees(alternate, note)
    )):
        return unknown
    faq = business.get("storefrontFaq")
    if faq is not None and (not isinstance(faq, str) or (
        faq.strip() != note.strip() and _ALT_HOURS_FAQ.search(unicodedata.normalize("NFKC", faq))
    )):
        return unknown
    return _SUNDAY_SOURCE[locale] + note
