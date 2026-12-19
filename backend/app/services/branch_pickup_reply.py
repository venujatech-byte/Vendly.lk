"""Read an exact seller-published pickup branch, without handling a pickup."""
import re
import unicodedata


_BRANCH_WORD = r"(?:branch\b|ශාඛා(?:වේ|වට|වෙන්|වෙහි|ව)?|கிளை(?:யில்|யிலிருந்து|க்கு|யின்)?)"
_BRANCH = re.compile(r"(?<!\w)" + _BRANCH_WORD, re.I)
_PICKUP = re.compile(
    r"\b(?:pick[ -]?up|pick (?:it|this|the item) up|collect(?:ion)?|ganna)\b"
    r"|(?:බඩු|භාණ්ඩ|ඇවිත්|ඇවිල්ලා)\s+ගන්න|நேரில்\s+(?:வந்து|பெற)|எடுத்துச்\s+செல்ல",
    re.I,
)
_HOURS = re.compile(
    r"\b(?:hours?|what time|when (?:does|do|is|are)|opening time|closing time|welaw\w*|welaaw\w*|k[eai]yatada)\b"
    r"|වෙලාව|වේලාව|කීයට|කවදා|நேரம்|எப்போது|எத்தனை\s+மணி", re.I,
)
_LOCATION = re.compile(
    r"\b(?:where|location|address|entrance|koheda|kohenda|kothanada)\b"
    r"|කොහෙද|කොහේද|ලිපිනය|එන්නෙ\s+කොහෙටද|எங்கே|எங்கு|முகவரி|நுழைவாயில்", re.I,
)
_NON_PUBLIC = re.compile(
    r"\b(?:bank|courier|carrier|postal|delivery|nearest|closest|directions|map|"
    r"returns?|refund\w*|exchange|warranty|payments?|cash|COD|fee|tracking|waybill|"
    r"ready|reference|verification|password|otp|id number|phone number|public email|contact details|"
    r"hold|reserved|someone else|home address)\b"
    r"|\b(?:my|our|their|someone['’]s) (?:order|parcel|pickup|address)\b"
    r"|\b(?:book|reserve|arrange|schedule) (?:me|us|it|an?|the|my)\b"
    r"|\b(?:checkout|buy|purchase|place (?:an|the|my) order|add [^?!.;]{0,32} to (?:my|the) cart)\b"
    r"|\b(?:notify|message|call|contact) (?:me|the seller|the shop)\b"
    r"|\b(?:former branch|old branch|rather than|instead of|not (?:at|from) the)\b"
    r"|ගෙදර\s+ලිපිනය|වෙන\s+කෙනෙකුගේ|ඇණවුම|ආපසු|මුදල්|කුරියර්|වෙන්\s+කරලා\s+දෙන්න"
    r"|ஆர்டர்|வீட்டு\s+முகவரி|திருப்பி|கூரியர்|பணம்|முன்பதிவு\s+செய்து\s+தாருங்கள்",
    re.I,
)
_SINGLISH = re.compile(r"\b(?:eke|eken|ganna|koheda|oneda|welaw\w*|monawada|kalin)\b", re.I)

# Recognize deliberately small seller sentence forms. A bare showroom, a
# courier depot or a general shop address is not a pickup branch record.
_NAME = r"(?P<name>[^\W\d_][\w\u0b80-\u0bff\u0d80-\u0dff’']*(?:[ -][^\W_][\w\u0b80-\u0bff\u0d80-\u0dff’']*){0,4})"
_NAMED_PICKUP = (
    re.compile(rf"^(?:store\s+)?pick[ -]?ups?\s+(?:at|from)\s+(?:the\s+)?{_NAME}\s+branch\b", re.I),
    re.compile(rf"^(?:the\s+)?{_NAME}\s+branch(?:['’]s)?\s+pick[ -]?ups?\b", re.I),
)
_NAMED_RULE = re.compile(rf"\b(?:for|at)\s+(?:the\s+)?{_NAME}\s+branch\s+pick[ -]?ups?\b", re.I)
_LEFT_CONTEXT = re.compile(
    r"(?:[?!.,:;]|(?:^|[?!.,:;])\s*the|\b(?:at|from|for|about|in)\b(?:\s+the)?|"
    r"\b(?:show|tell me)\s+the|මේ|එම|ඔයාලගේ|அந்த|உங்கள்)\s*$", re.I,
)
_TIME = r"(?:[01]?\d|2[0-3]):[0-5]\d"
_RANGE = re.compile(rf"(?<![\d:]){_TIME}\s*(?:to|[-–—])\s*{_TIME}(?![\d:])", re.I)
_CLOCK = re.compile(rf"(?<![\d:]){_TIME}(?![\d:])")
_DAY = re.compile(r"\b(monday|tuesday|wednesday|thursday|friday|saturday|sunday)s?\b", re.I)
_CLOSURE = re.compile(r"\b(?:unavailable|closed|no pickups?|does not apply|not (?:available|open))\b", re.I)
_PUBLIC_VENUE = re.compile(
    r"\b(?:public (?:[a-z-]+ ){0,3}(?:entrance|counter|concourse|lobby)|"
    r"(?:inside|at|in) [a-z][a-z .&'-]{1,52} (?:arcade|mall|shopping cent(?:er|re)))\b", re.I,
)
_RULE = re.compile(
    r"\b(?:appointments?|bookings?|reservations?|(?:photo |government[- ]issued )?id|"
    r"identity document|confirm(?:ed|ation)?|only|must|required|before|after|unless|except|closed|"
    r"unavailable|public holidays?|does not apply|not (?:apply|available|open|accepted))\b", re.I,
)
_START_ATTACHED_RULE = re.compile(
    r"^(?:(?:for (?:these|those|this) pickups?|only (?:after|with|by)|by appointment|"
    r"(?:an? )?(?:confirmed )?appointment|(?:bring )?(?:valid )?photo id|"
    r"this (?:does not apply|is (?:only|required))|except|unless)\b)", re.I,
)
_PRIVATE_OR_OTHER_EVIDENCE = re.compile(
    r"https?://|\b(?:home|residen\w*|house|flat|apartment|private|password|otp|passcode|"
    r"reference(?: number)?|phone|mobile|email|account|id number|"
    r"return\w*|refund\w*|courier|payment|showroom|former|moved|relocated)\b"
    r"|\b\d{4,}\b|\b\d{1,4}\s+\w+(?:\s+\w+){0,4}\s+(?:road|street|lane|avenue|drive)\b"
    r"|ගෙදර|නිවස|පදිංචි|පෞද්ගලික|මුරපද|வீட்ட(?:ு|ில்)|வசிப்பிடம்|கடவுச்சொல்",
    re.I,
)
_PUBLIC_PICKUP_TERM = re.compile(r"\b(?:pick[ -]?ups?|collection)\b", re.I)

_WORDING = {
    "en": ("The shop lists: {facts}",
           "I can’t confirm pickup hours or a pickup location for that branch from the shop’s information. Check with the seller before travelling."),
    "si": ("මේ ශාඛාවෙන් භාණ්ඩ ගන්න එක ගැන කඩෙන් දාලා තියෙන්නේ: {facts}",
           "ඒ ශාඛාවෙන් භාණ්ඩ ගන්න වෙලාව හෝ තැන තහවුරු කරන්න බැහැ. යන්න කලින් කඩෙන් අහන්න."),
    "si-Latn": ("Me branch eke pickup gana shop eken dala thiyenne: {facts}",
               "E branch eke pickup welawa hari thana hariyata kiyala na, e nisa confirm karanna ba. Yanna kalin shop eken ahala balanna."),
    "ta": ("இந்தக் கிளையில் நேரில் பொருள் பெறுவது பற்றி கடை குறிப்பிட்டது: {facts}",
           "அந்தக் கிளையில் நேரில் பொருள் பெறும் நேரத்தையோ இடத்தையோ உறுதிப்படுத்த முடியவில்லை. கிளம்பும் முன் கடையிடம் கேளுங்கள்."),
}


def _normal(value):
    return " ".join(unicodedata.normalize("NFC", value).split())


def branch_pickup_question(message):
    text = _normal(message)
    if (not _BRANCH.search(text) or not _PICKUP.search(text) or _NON_PUBLIC.search(text)):
        return frozenset()
    return frozenset(axis for axis, pattern in (("hours", _HOURS), ("location", _LOCATION)) if pattern.search(text))


def branch_pickup_locale(message, fallback):
    if re.search(r"[\u0d80-\u0dff]", message):
        return "si"
    if re.search(r"[\u0b80-\u0bff]", message):
        return "ta"
    if _SINGLISH.search(message):
        return "si-Latn"
    return fallback if fallback in _WORDING else "en"


def _named_branch(sentence):
    for pattern in _NAMED_PICKUP:
        if match := pattern.match(sentence):
            return _normal(match["name"]), match.end()
    if _RULE.search(sentence) and (match := _NAMED_RULE.search(sentence)):
        return _normal(match["name"]), match.end()
    return "", 0


def _names_buyer_branch(message, name):
    # Don't resolve a shorter branch suffix: "West Garden Gate branch"
    # is not proven to mean "Garden Gate branch".
    match = re.search(r"(?<!\w)" + re.escape(name) + r"\s+" + _BRANCH_WORD, message, re.I)
    if not match:
        return False
    before = message[:match.start()].rstrip()
    return not before or bool(_LEFT_CONTEXT.search(before))


def _safe_public_sentence(sentence):
    return len(sentence) <= 320 and not _PRIVATE_OR_OTHER_EVIDENCE.search(sentence)


def _branch_facts(message, axes, terms):
    sentences = [_normal(sentence) for sentence in re.split(r"(?<=[.!?])\s+|[\r\n]+", terms)]
    scoped = [(sentence, *_named_branch(sentence)) for sentence in sentences if sentence]
    found = {name.casefold(): name for _, name, _ in scoped if name and _names_buyer_branch(message, name)}
    if len(found) != 1 or len(list(_BRANCH.finditer(message))) != 1:
        return ""
    branch, named = next(iter(found.items()))
    evidence = {"hours": [], "location": []}
    conditions = []
    previous_was_branch = False
    for sentence, name, scope_end in scoped:
        own = name.casefold() == branch
        attached = not name and previous_was_branch and _START_ATTACHED_RULE.search(sentence)
        previous_was_branch = own or bool(attached)
        if not own and not attached:
            # A rule about this named branch may not be dropped simply
            # because its sentence was too free-form to parse safely.
            if (not name and _PUBLIC_PICKUP_TERM.search(sentence) and _RULE.search(sentence)
                    and (re.search(r"(?<!\w)" + re.escape(named) + r"(?!\w)", sentence, re.I)
                         or not _BRANCH.search(sentence))):
                return ""
            continue
        if not _safe_public_sentence(sentence) or len(list(_BRANCH.finditer(sentence))) > 1:
            return ""
        ranges = _RANGE.findall(sentence)
        if len(ranges) > 1:
            return ""
        hours = bool(ranges)
        # A branch named "Old Post Arcade" is not itself a venue clause.
        location = bool(_PUBLIC_VENUE.search(sentence, scope_end))
        if hours and "hours" in axes:
            evidence["hours"].append(sentence)
        if location and "location" in axes:
            evidence["location"].append(sentence)
        if (hours or location) and not ((hours and "hours" in axes) or (location and "location" in axes)):
            if _RULE.search(sentence):
                return ""  # A condition in another axis may change the asked-for answer.
        if not hours and not location:
            if _CLOCK.search(sentence) or not _RULE.search(sentence):
                return ""  # Don't silently drop an unsupported scoped clause.
            conditions.append(sentence)
    distinct = {axis: list(dict.fromkeys(evidence[axis])) for axis in axes}
    if any(len(answers) != 1 for answers in distinct.values()):
        # Don't pick between competing times, dismissal and a different day,
        # or substitute the shop's general location for pickup.
        return ""
    if "hours" in distinct:
        offered_days = {day.casefold() for day in _DAY.findall(distinct["hours"][0])}
        for condition in conditions:
            if not _CLOSURE.search(condition):
                continue
            excluded_days = {day.casefold() for day in _DAY.findall(condition)}
            if (offered_days & excluded_days or not (offered_days and excluded_days)
                    and not re.search(r"\bholidays?\b", condition, re.I)):
                return ""
    allowed = set(conditions) | {items[0] for items in distinct.values()}
    return " ".join(dict.fromkeys(sentence for sentence, _name, _end in scoped if sentence in allowed))


def branch_pickup_reply(message, axes, terms, locale):
    known, unknown = _WORDING.get(locale, _WORDING["en"])
    facts = _branch_facts(_normal(message), axes, terms) if isinstance(terms, str) and axes else ""
    return known.format(facts=facts) if facts else unknown
