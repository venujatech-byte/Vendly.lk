"""An attributed regular shop schedule; never infer today's status or pickup."""
import re
import unicodedata

from google.api_core.exceptions import GoogleAPICallError, RetryError


_ASK = tuple((locale, re.compile(pattern)) for locale, pattern in (
    ("en", r"(?:what are (?:your|the) (?:(?:usual|regular) )?(?:(?:shop |store )?(?:opening|business) hours|(?:shop|store) hours)"
           r"|what time (?:do you|does (?:your|the) (?:shop|store)) (?:usually |normally )?(?:open|close)"
           r"|when does (?:your|the) (?:shop|store) (?:usually |normally )?open)"),
    ("si", r"(?:(?:ඔයාලගේ|ඔබේ) )?(?:කඩේ|සාප්පුව|වෙළඳසැල) "
           r"(?:(?:(?:උදේ|සාමාන්‍යයෙන්) )?කීයට (?:අරිනවද|අරින්නේ|වහනවද|වහන්නේ)"
           r"|(?:විවෘත කරන|වහන) (?:වෙලාව|වේලාව) මොකක්ද)"),
    ("si-Latn", r"(?:(?:oyalage|oyage) )?(?:shop|store) eka "
                r"(?:(?:(?:udeta|ude|samanyayen) )?(?:kiyatada|keeyatada) (?:arinne|arinawada|wahenne|wahanawada)"
                r"|(?:arinne|wahenne) (?:kiyatada|keeyatada))"),
    ("ta", r"(?:(?:உங்கள்|உங்களுடைய) )?(?:கடை|கடையின்) "
           r"(?:(?:காலை )?எத்தனை மணிக்கு(?:த்|க்)? (?:திறக்கும்|மூடும்)"
           r"|(?:திறக்கும்|மூடும்) நேரம் என்ன)"),
))


def ordinary_shop_hours_locale(message):
    """Whole routine shop questions only, not a day, branch or action."""
    text = " ".join(unicodedata.normalize("NFKC", message).casefold().split()).rstrip(" ?.!")
    return next((locale for locale, pattern in _ASK if pattern.fullmatch(text)), None)


_DAY_NAMES = (
    ("mon", "monday", "සඳුදා", "திங்கள்"), ("tue", "tues", "tuesday", "අඟහරුවාදා", "செவ்வாய்"),
    ("wed", "wednesday", "බදාදා", "புதன்"), ("thu", "thur", "thurs", "thursday", "බ්‍රහස්පතින්දා", "வியாழன்"),
    ("fri", "friday", "සිකුරාදා", "வெள்ளி"), ("sat", "saturday", "සෙනසුරාදා", "சனி"),
    ("sun", "sunday", "ඉරිදා", "ஞாயிறு"),
)
_DAYS = {name: index for index, names in enumerate(_DAY_NAMES) for name in names}
_SINGLE_DAY = "(?:" + "|".join(sorted(_DAYS, key=len, reverse=True)) + ")s?"
_SPAN = r"(?:to|through|[-–—])"
_SCOPE = (
    rf"(?P<days>daily|every day|weekdays|weekends|{_SINGLE_DAY}"
    rf"(?:\s*{_SPAN}\s*{_SINGLE_DAY})?)"
)
_HOUR = r"(?:0?[1-9]|1[0-2])"
_24_HOUR = r"(?:[01]?[0-9]|2[0-3])"
_CLOCK = rf"(?:{_HOUR}(?::[0-5][0-9])?\s*(?:am|pm)|{_24_HOUR}:[0-5][0-9])"
_HOURS = rf"(?P<start>{_CLOCK})\s*{_SPAN}\s*(?P<end>{_CLOCK})"
_DAY_SEPARATOR = r"(?:\s*[:,]\s*|\s+)"
_LABEL = r"(?:(?:the )?(?:(?:shop|store)['’]s )?(?:regular |usual )?(?:opening |business )?hours(?: are|:)\s*)?"
_DAY_OPEN = r"(?:(?:the (?:shop|store) )?(?:opens|is open)(?: from)?\s+|from\s+)?"
_OPEN = (
    re.compile(rf"{_LABEL}(?:on )?{_SCOPE}{_DAY_SEPARATOR}{_DAY_OPEN}{_HOURS}"),
    re.compile(rf"(?:the )?(?:shop|store) (?:opens|is open) (?:on )?{_SCOPE}"
               rf"{_DAY_SEPARATOR}(?:from )?{_HOURS}"),
)
_CLOSED = (
    re.compile(rf"(?:on )?{_SCOPE}{_DAY_SEPARATOR}(?:(?:the (?:shop|store) )?is )?closed"),
    re.compile(rf"(?:(?:the (?:shop|store) )?is )?closed (?:on )?{_SCOPE}"),
)
_GENERIC_DAYS = {
    "daily": range(7), "every day": range(7), "weekdays": range(5), "weekends": range(5, 7),
}


def _days(spelling):
    if spelling in _GENERIC_DAYS:
        return _GENERIC_DAYS[spelling]
    parts = [part.strip().rstrip("s") for part in re.split(rf"\s*{_SPAN}\s*", spelling)]
    indexes = [_DAYS.get(part) for part in parts]
    if None in indexes or not 1 <= len(indexes) <= 2 or indexes[0] > indexes[-1]:
        return ()
    return range(indexes[0], indexes[-1] + 1)


def _clock(value):
    value = value.replace(" ", "")
    suffix = value[-2:] if value.endswith(("am","pm")) else ""
    fields = (value[:-2] if suffix else value).split(":")
    hour = int(fields[0])
    if suffix:
        hour = hour % 12 + (12 if suffix == "pm" else 0)
    return hour * 60 + (int(fields[1]) if len(fields)==2 else 0)


def _regular_schedule(value):
    """Validate the entire printed schedule; do not discard extras/conditions."""
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= 320:
        return None
    original = value.strip()
    clean = unicodedata.normalize("NFKC", original).casefold()
    clean = re.sub(r"\b([ap])\.m\.(?=\s|$)", r"\1m", clean)
    parts = re.split(r"[;\n]+|\.(?:\s+|$)", clean.rstrip("."))
    if not 1 <= len(parts) <= 7:
        return None
    result = {}
    for clause in parts:
        clause = " ".join(clause.split())
        match = next((found for rule in _OPEN if (found := rule.fullmatch(clause))), None)
        if match:
            start, end = match["start"], match["end"]
            # A single meridiem can qualify either one endpoint or both.
            if start.endswith(("am", "pm")) != end.endswith(("am", "pm")):
                return None
            window = (_clock(start), _clock(end))
            # An overnight interval and next-day closure cannot be reconciled here.
            if window[0] >= window[1]:
                return None
        else:
            match = next((found for rule in _CLOSED if (found := rule.fullmatch(clause))), None)
            if not match:
                return None
            window = None
        days = tuple(_days(match["days"]))
        if not days or any(day in result for day in days):
            return None
        result.update(dict.fromkeys(days, window))
    return (original, result) if any(result.values()) else None


_BARE_SUNDAY = re.compile(rf"sundays?(?:\s*:\s*|\s+){_HOURS}[.]?")
_LEADING_SUNDAY = re.compile(rf"sundays?(?: hours are(?: from)?)?(?:\s*:\s*|\s+){_HOURS}(?=\s|[.;]|$)")


def bare_sunday_window_agrees(location, policy):
    """An identical bare window is not a replacement for the seller’s conditions."""
    def normalize(value):
        return " ".join(unicodedata.normalize("NFKC", value).casefold().split())

    if not _BARE_SUNDAY.fullmatch(normalize(location)):
        return False
    typed = normalize(policy)
    match = _LEADING_SUNDAY.match(typed)
    if not match or re.search(r"\bsundays?\b", typed[match.end():]):
        return False
    bare = _regular_schedule(location)
    primary = _regular_schedule(f"Sunday {match['start']}–{match['end']}")
    return bool(bare and primary and bare[1] == primary[1])


_SELLER_FIELDS = ("status", "shortCode", "storefrontPolicyAnswers.openingHours",
                  "storeLocation.openingHours", "storeLocation.isOnlineOnly")
_LINK_FIELDS = ("status", "type", "businessId")


def _current_public_schedule(database, business_id):
    try:
        business = database.collection("businesses").document(business_id).get(field_paths=_SELLER_FIELDS)
        if not business.exists:
            return None
        fields = business.to_dict() or {}
        code = fields.get("shortCode")
        if fields.get("status") != "active" or not isinstance(code, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", code):
            return None
        policy = fields.get("storefrontPolicyAnswers", {})
        location = fields.get("storeLocation", {})
        if (not isinstance(policy, dict) or not isinstance(location, dict)
                or location.get("isOnlineOnly", False) is not False):
            return None
        schedules = []
        for value in (policy.get("openingHours"), location.get("openingHours")):
            if value is None or isinstance(value, str) and not value.strip():
                continue
            if not (schedule := _regular_schedule(value)):
                return None
            schedules.append(schedule)
        if not schedules or any(schedule[1] != schedules[0][1] for schedule in schedules[1:]):
            return None
        shop_link = database.collection("shortLinks").document(code).get(field_paths=_LINK_FIELDS)
        link = (shop_link.to_dict() or {}) if shop_link.exists else {}
        if link.get("status") == "active" and link.get("type") == "store" and link.get("businessId") == business_id:
            return schedules[0][0]
    except (GoogleAPICallError, RetryError):
        pass
    return None


_TEXT = {
    "en": ("The shop lists these regular opening hours: {hours}",
           "I can’t confirm published opening hours for this shop."),
    "si": ("කඩේ පළ කරලා තියෙන සාමාන්‍ය විවෘත වේලාවන්: {hours}",
           "මේ කඩේ පළ කර ඇති විවෘත වේලාවන් තහවුරු කරන්න බැහැ."),
    "si-Latn": ("Shop eka dala thiyena samanya opening hours: {hours}",
                "Me shop eke dala thiyena opening hours thahawuru karanna ba."),
    "ta": ("கடை வெளியிட்ட வழக்கமான திறந்திருக்கும் நேரம்: {hours}",
           "இந்தக் கடை வெளியிட்ட திறந்திருக்கும் நேரத்தை உறுதிப்படுத்த முடியவில்லை."),
}


def public_shop_hours_reply(database, business_id, locale):
    known, unknown = _TEXT[locale]
    hours = _current_public_schedule(database, business_id)
    return known.format(hours=hours) if hours else unknown
