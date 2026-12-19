"""Condition-bound device use and runtime from one current seller listing."""
from dataclasses import dataclass
from decimal import Decimal
import re
import unicodedata

from app.services.whatsapp_messages import conversation_text


_ASK = re.compile(
    r"[?？]|\b(?:how long|how many hours|what(?:'s| is)|does|can|kiyada|kochchara|puluwanda)\b"
    r"|කීයද|කොච්චරද|පුළුවන්ද|எத்தனை|எவ்வளவு|முடியுமா", re.I,
)
_OTHER = re.compile(
    r"\b(?:price|cost|budget|lkr|refund|warranty|delivery|checkout|gps|brightness|lumens?|"
    r"noise|noisy|loud|decibels?|db|vibration|order now|buy now|"
    r"i (?:want|would like) to (?:order|buy)|please (?:order|buy)|"
    r"(?:place|confirm) (?:my |the |an )?order|add\b[^.!?]{0,75}\bto (?:my |the )?(?:cart|basket))\b"
    r"|මිල|ඇණවුම් කරන්න|விலை|கூடையில் சேர்க்க", re.I,
)
_RUNTIME = re.compile(
    r"\b(?:run[- ]?time|battery life|operating time|how (?:long|many hours)\b[^.!?]{0,55}\b(?:run|operate|last))\b"
    r"|ධාවන කාලය|බැටරි කාලය|இயங்கும் நேரம்|இயக்க நேரம்|பேட்டரி ஆயுள்", re.I,
)
_RUN_PREDICATE = re.compile(
    r"\b(?:runs?|running|lasts?|operate[sd]?|operating)\b|ධාවනය|දුවන|இயங்க|நீடிக்", re.I,
)
_OPERATION = re.compile(r"\b(?:runs?|operate\w*|works?|use|duwann\w*|pavichchi)\b|පාවිච්චි|වැඩ|இயங்க|பயன்படுத்து", re.I)
_CHARGING = re.compile(
    r"\b(?:while (?:it is |it's |being )?(?:charging|recharging)|charge karana gaman)\b"
    r"|(?:charge|ආරෝපණය) කරන ගමන්|சார்ஜ் (?:செய்யும் போது|செய்யும்போது)", re.I,
)
_USB_POWER = re.compile(
    r"\b(?:while (?:connected|plugged) (?:in )?(?:to )?usb (?:power|supply)|"
    r"while usb[- ]powered|on usb power|usb gahagena)\b|usb බලයට සම්බන්ධ|யூஎஸ்பி மின்சாரத்தில்", re.I,
)
_MODE_PATTERNS = {
    "low": re.compile(
        r"\b(?:lowest|low|minimum) (?:fan )?(?:speed|setting|mode)\b|(?<!\w)low eka(?!\w)"
        r"|අඩුම (?:වේගය|setting)|குறைந்த(?:பட்ச)? (?:வேக(?:ம்|த்தில்)|அமைப்ப(?:ு|ில்))", re.I,
    ),
    "high": re.compile(
        r"\b(?:highest|high|maximum|max|full|top) (?:fan )?(?:speed|setting|mode)\b"
        r"|උපරිම (?:වේගය|setting)|அதிக(?:பட்ச)? (?:வேக(?:ம்|த்தில்)|அமைப்ப(?:ு|ில்))", re.I,
    ),
    "medium": re.compile(r"\b(?:medium|mid|middle) (?:fan )?(?:speed|setting|mode)\b|මැදි වේගය|நடுத்தர வேக(?:ம்|த்தில்)", re.I),
}
_DURATION = re.compile(
    r"(?<![\w.])(?P<value>[0-9]{1,4}(?:\.[0-9]{1,2})?)\s*[- ]?\s*(?P<unit>hours?|hrs?|h|minutes?|mins?)"
    r"(?!\w)|(?<![\w.])(?P<local_value>[0-9]{1,4}(?:\.[0-9]{1,2})?)\s*(?P<local_unit>පැය|විනාඩි|மணி(?:நேரம்)?|நிமிடம்)", re.I,
)
_BATTERY_DURATION_CONTEXT = re.compile(
    r"\b(?:run(?:s|ning|[- ]?time)?|lasts?|operate\w*|battery life|operating time|"
    r"duration|(?:fan|device|lamp) gives)\b|ධාවන කාලය|ඉන්න පුළුවන්|இயங்கும்|பேட்டரி ஆயுள்", re.I,
)
_CHARGE_TIME = re.compile(
    r"\b(?:(?:re)?charg(?:e|ing) (?:time|duration)|to (?:fully )?(?:re)?charge|"
    r"(?:re)?charges?(?: fully)? in (?:about |around |under |up to |approximately )?[0-9]{1,4}(?:\.[0-9]{1,2})?|"
    r"(?:takes?|needs?|requires?) [^.!?\n]{0,45}\bfor (?:a )?full (?:re)?charge)\b"
    r"|ආරෝපණ කාලය|சார்ஜ் (?:ஆகும்|செய்யும்) நேரம்",
    re.I,
)
_QUANTIFIED = re.compile(r"\b(?:up to|maximum|at least|approximately|about|around)\b|දක්වා|வரை", re.I)
_LIMIT = re.compile(
    r"^(?:only (?:at|on|if|when|with)|(?:this|that) (?:figure|runtime|duration|time) (?:applies|is)|"
    r"(?:tested|measured) (?:with|without|at|under|in|on)\b|"
    r"depending on|with .{1,30} off\b|මෙය අදාළ|இதற்கு மட்டும்)", re.I,
)
_NEGATIVE = re.compile(
    r"\b(?:cannot|can't|does not|doesn't|will not|won't|not supported|not possible|no operation|"
    r"no (?:runtime|battery life)|not (?:specified|listed|published)|"
    r"not guaranteed)\b|බැහැ|නොහැක|முடியாது|இல்லை", re.I,
)
_RECENT = re.compile(
    r"\b(?:you (?:have )?just showed|just shown|(?:latest|current|last) (?:list|cards|options)|"
    r"dan (?:pennapu|penwapu|ewapu)|aluth list)\b"
    r"|දැන් (?:පෙන්නපු|පෙන්වපු|එවපු)|අලුත් ලැයිස්තුව|இப்போதுதான் காட்டிய|இப்போது காட்டிய|கடைசியாகக் காட்டிய", re.I,
)
_OLD = re.compile(r"\b(?:earlier|prior|previous|old list|kalin)\b|කලින්|පෙර|முந்தைய", re.I)
_SLOT_CHOICES = (
    r"first|1st|palaweni|පළවෙනි|පළමු|முதல்|முதலாவது",
    r"second|2nd|deweni|dewani|දෙවැනි|දෙවෙනි|දෙවන|இரண்டாவது|இரண்டாம்",
    r"third|3rd|thunweni|තුන්වෙනි|තෙවන|மூன்றாவது|மூன்றாம்",
    r"fourth|4th|hatharaweni|හතරවෙනි|நான்காவது|நான்காம்",
)
_SLOT = re.compile(r"(?<!\w)(?:" + "|".join(f"(?P<slot{i}>{words})" for i, words in enumerate(_SLOT_CHOICES)) + r")(?!\w)", re.I)
_NEGATED = re.compile(r"\bnot (?:the )?|\bnever\b|නෙමෙයි|නෙවෙයි|வேண்டாம்|\bneme(?:i|yi)?\b", re.I)
_SLOT_OBJECT = re.compile(
    r"^\s+(?:fan|device|model|product|option|card|one|item|you just showed|"
    r"පංකාව(?:ේ|ට|ක්)?|භාණ්ඩය|එක|பொருள்|விசிறி(?:யின்|யை|க்கு)?|ஒன்று)(?=$|[\s.!?,;])", re.I,
)
_MODEL_NO_BEFORE = re.compile(r"(?:\bnot\b|\bexcept\b|\binstead of\b|\brather than\b)\s*(?:the\s+)?$", re.I)
_MODEL_NO_AFTER = re.compile(
    r"^(?:\s+(?:eka|eke|model eka|එක|එකේ|மாடல்))?\s+(?:neme(?:i|yi)?|නෙමෙයි|නෙවෙයි|வேண்டாம்)(?=$|[\s.!?])", re.I,
)
_SINGLISH = re.compile(r"\b(?:eke|eka|dan pennapu|puluwanda|kiyada|kochchara|duwanna|gaman|neme)\b", re.I)


@dataclass(frozen=True)
class DeviceQuestion:
    kind: str
    modes: frozenset
    hours: tuple
    slot: int | None
    ambiguous_slot: bool


def _modes(text):
    named = {key for key, pattern in _MODE_PATTERNS.items() if pattern.search(text)}
    levels = re.findall(r"\b(?:speed|setting|mode) (?:level )?([1-9])\b", text, re.I)
    return frozenset(named | {f"level-{level}" for level in levels})


def _duration_values(text):
    values = []
    for match in _DURATION.finditer(text):
        digits = match["value"] or match["local_value"]
        hour = (match["unit"] or match["local_unit"]).casefold() in {
            "h", "hr", "hrs", "hour", "hours", "පැය", "மணி", "மணிநேரம்",
        }
        values.append((Decimal(digits), "hour" if hour else "minute"))
    return tuple(values)


def _sentences(value):
    if not isinstance(value, str):
        return []
    return [piece.strip() for piece in re.split(r"\n+|(?<=[.!?？])\s+", value) if piece.strip()]


def _recent_slot(message):
    positions = []
    invalid = False
    for clause in _sentences(message):
        cues = list(_RECENT.finditer(clause))
        slots = [slot for slot in _SLOT.finditer(clause) if _SLOT_OBJECT.match(clause[slot.end():])]
        if not slots:
            continue
        if not cues:
            # No older selection or compacted list substitutes for a slot
            # whose displayed list is not positively identified.
            invalid = True
            continue
        if _OLD.search(clause) or len(slots) != 1:
            invalid = True
            continue
        slot = slots[0]
        cue = min(cues, key=lambda item: abs(item.start() - slot.start()))
        gap = clause[min(cue.end(), slot.end()):max(cue.start(), slot.start())]
        if len(gap) > 55 or _NEGATED.search(gap):
            invalid = True
        else:
            positions.append(int(slot.lastgroup[-1]))
    if invalid or len(positions) > 1:
        return None, True
    return (positions[0], False) if positions else (None, False)


def device_question(message):
    text = unicodedata.normalize("NFKC", message).replace("’", "'")
    if not _ASK.search(text) or _OTHER.search(text) or _CHARGE_TIME.search(text):
        # A charge-duration question is not a runtime question even if the
        # buyer mentions an operating mode or cites the same number.
        return None
    modes = _modes(text)
    hours = _duration_values(text)
    conditions = [kind for kind, pattern in (("charging", _CHARGING), ("usb", _USB_POWER)) if pattern.search(text)]
    if len(conditions) > 1:
        return None
    if _RUNTIME.search(text) or (hours and modes and _RUN_PREDICATE.search(text)):
        # This route knows speed and distinct power conditions, not generic
        # battery claims or unrelated test axes such as GPS/brightness.
        if not (modes or conditions):
            return None
        kind = f"runtime-{conditions[0]}" if conditions else "runtime"
    elif conditions and _OPERATION.search(text):
        kind = conditions[0]
    else:
        return None
    slot, ambiguous = _recent_slot(text)
    return DeviceQuestion(kind, modes, hours, slot, ambiguous)


def device_model_reference(message, product):
    """Return whether the complete seller label was positive and/or negated."""
    clean = unicodedata.normalize("NFKC", message)
    positive, negated = False, False
    shortcode = product.get("shortCode") or ""
    if not isinstance(shortcode, str) or len(shortcode) < 3 or not any(c.isalpha() for c in shortcode):
        shortcode = ""
    for label in (product.get("name"), shortcode):
        if not label:
            continue
        words = re.split(r"[\s-]+", unicodedata.normalize("NFKC", label).strip())
        token = r"[\s‐‑-]+".join(map(re.escape, words))
        for match in re.finditer(rf"(?<!\w){token}(?!\w)", clean, re.I):
            denied = _MODEL_NO_BEFORE.search(clean[:match.start()]) or _MODEL_NO_AFTER.match(clean[match.end():])
            if denied:
                negated = True
            else:
                positive = True
    return positive and not negated, negated


def device_locale(message, fallback):
    if re.search(r"[\u0d80-\u0dff]", message):
        return "si"
    if re.search(r"[\u0b80-\u0bff]", message):
        return "ta"
    if _SINGLISH.search(message):
        return "si-Latn"
    return fallback if fallback in _REPLIES else "en"


def _source_statements(description):
    lines = _sentences(description)
    index = 0
    while index < len(lines):
        raw = lines[index]
        for _ in range(2):
            if index + 1 >= len(lines):
                break
            following = lines[index + 1]
            if not _LIMIT.search(following) or _duration_values(following) or _CHARGE_TIME.search(following):
                break
            raw += " " + following
            index += 1
        yield raw
        index += 1


def _power_conditions(text):
    return frozenset(key for key, pattern in (("charging", _CHARGING), ("usb", _USB_POWER)) if pattern.search(text))


def _power_evidence(statements, condition):
    statements = [line for line in statements
                  if _power_conditions(line) == {condition} and _OPERATION.search(line)]
    statuses = {bool(_NEGATIVE.search(line)) for line in statements}
    return statements[0] if len(statuses) == 1 and len(set(statements)) == 1 else None


def _duration_qualifier(line):
    if not (match := _QUANTIFIED.search(line)):
        return None
    token = match[0].casefold()
    if token in {"up to", "maximum", "දක්වා", "வரை"}:
        return "ceiling"
    if token == "at least":
        return "floor"
    return "estimate"


def _runtime_evidence(statements, request):
    facts = []
    negative = set()
    expected_power = {request.kind.removeprefix("runtime-")} if request.kind != "runtime" else set()
    for line in statements:
        duration = _duration_values(line)
        modes = _modes(line)
        if _power_conditions(line) != expected_power or not (
                _BATTERY_DURATION_CONTEXT.search(line) or (modes and re.search(r"\blists\s+up to\b", line, re.I))):
            continue
        if _CHARGE_TIME.search(line):
            continue
        if _NEGATIVE.search(line):
            negative |= modes
            continue
        # Multiple durations or speed modes inside a single line are too
        # ambiguous to split without losing their power/load predicates.
        if len(duration) != 1 or len(modes) > 1:
            continue
        facts.append((line, next(iter(modes), None), duration[0], _duration_qualifier(line)))

    # Detect contradictory source claims before filtering on a duration cited
    # by the buyer; their question cannot pick one of two seller answers.
    modes_listed = {mode for _, mode, _, _ in facts}
    conflicting_modes = {
        mode for mode in modes_listed
        if len({(value, limited) for _, setting, value, limited in facts if setting == mode}) > 1
    }
    selected = [fact for fact in facts if not request.modes or fact[1] in request.modes]
    if {fact[1] for fact in selected} & (negative | conflicting_modes):
        return [], True
    if request.hours:
        # A cited figure asks where it came from, not for a prediction.
        selected = [fact for fact in selected if fact[2] in request.hours]
    if not selected and request.hours and request.modes:
        # The buyer cited a real figure at the wrong speed. Quote the
        # original, separately labelled setting instead of confirming theirs.
        alternatives = [fact for fact in facts
                        if fact[1] and fact[2] in request.hours and fact[1] not in negative | conflicting_modes]
        if len(alternatives) == 1:
            return [alternatives[0][0]], True
    requested_modes = {mode for _, mode, _, _ in selected}
    if not selected or requested_modes & negative:
        return [], True
    lines = list(dict.fromkeys(line for line, _, _, _ in selected))
    if len(lines) > 2:
        return [], True
    partial = bool(request.modes - requested_modes and (not request.hours or len(request.hours) > 1))
    return lines, partial


_REPLIES = {
    "en": (
        "I don’t see a runtime for that setting in the listing.",
        "I don’t see whether this model can run under that power condition in the listing.",
        "Which recently shown item did you mean? I can’t confirm that slot.",
    ),
    "si": (
        "ඒ වේගයට ධාවන කාලය listing එකේ සඳහන් වෙලා නැහැ.",
        "ඒ විදුලි තත්ත්වය යටතේ මේ මාදිලිය වැඩ කරනවද කියලා listing එකේ සඳහන් වෙලා නැහැ.",
        "දැන් පෙන්නපු ලැයිස්තුවෙන් මොන භාණ්ඩයද? ඒ තැන තහවුරු කරන්න බැහැ.",
    ),
    "si-Latn": (
        "E setting eke runtime eka listing eke sadahan wela na.",
        "E power condition eke me model eka duwanawada kiyala listing eke sadahan wela na.",
        "Dan pennapu list eke mona item ekada? E slot eka confirm karanna ba.",
    ),
    "ta": (
        "அந்த அமைப்பில் இயங்கும் நேரம் பட்டியலில் குறிப்பிடவில்லை.",
        "அந்த மின் நிலையில் இந்த மாடல் இயங்குமா என்று பட்டியலில் குறிப்பிடவில்லை.",
        "சமீபத்தில் காட்டிய எந்தப் பொருளைக் கேட்கிறீர்கள்? அந்த இடத்தை உறுதிப்படுத்த முடியவில்லை.",
    ),
}


_PARTIAL = {
    "en": "I don’t see runtime for the other requested setting in the listing.",
    "si": "අහපු අනෙක් වේගයට ධාවන කාලය listing එකේ සඳහන් වෙලා නැහැ.",
    "si-Latn": "Ahapu anith setting eke runtime eka listing eke sadahan wela na.",
    "ta": "கேட்ட மற்ற அமைப்பின் இயங்கும் நேரம் பட்டியலில் குறிப்பிடவில்லை.",
}


def device_slot_unknown(locale):
    return _REPLIES.get(locale, _REPLIES["en"])[2]


_MODEL_UNKNOWN = {
    "en": "Which exact model did you mean?",
    "si": "ඔයා අහන්නේ මොන මාදිලිය ගැනද?",
    "si-Latn": "Oya ahanne mona model eka ganada?",
    "ta": "எந்த மாடலைக் கேட்கிறீர்கள்?",
}


def device_model_unknown(locale):
    return _MODEL_UNKNOWN.get(locale, _MODEL_UNKNOWN["en"])


_GENERIC_SUBJECT = re.compile(
    r"^(?:(?:its?|(?:the|this) (?:device|fan|model|unit|product)|"
    r"(?:the )?(?:(?:battery )?run[- ]?time|battery life|operating time)|"
    r"runs?|lasts?|operates?|can run|cannot run|does not run)\b"
    r"|ධාවන කාලය|බැටරි කාලය|இயங்கும் நேரம்|இயக்க நேரம்)", re.I,
)


def _bound_statements(description, product, other_models):
    foreign = False
    label = re.escape(unicodedata.normalize("NFKC", product["name"]).strip())
    own_subject = re.compile(rf"^(?:the )?{label}(?=$|[\s:.,-])", re.I)
    for line in _source_statements(description):
        own_label = bool(own_subject.match(unicodedata.normalize("NFKC", line)))
        generic = _GENERIC_SUBJECT.search(line) and not re.match(
            r"^(?:the )?(?:run[- ]?time|operating time|battery life) (?:for|of)\b", line, re.I,
        )
        mentioned_other = other_models(line)
        if mentioned_other or not (own_label or generic):
            # An unbound clause can introduce another device even without a
            # duration or power claim ("Rival Fan has a new motor. It lasts…").
            # Do not inherit its pronoun; an explicit own model can rebind.
            foreign = True
            continue
        if foreign and not own_label:
            continue
        foreign = False
        yield line


def device_reply(product, request, locale, other_models):
    runtime_unknown, power_unknown, _ = _REPLIES.get(locale, _REPLIES["en"])
    label = f"{product['name']} · "
    # Only actual seller descriptions on the positively bound current model.
    # The derived aiDescription and adjacent listings cannot establish runtime.
    statements = _bound_statements(product.get("description"), product, other_models)
    if request.kind in {"charging", "usb"}:
        fact = _power_evidence(statements, request.kind)
        return f"{label}{conversation_text('seller-specs', locale)} {fact}" if fact else label + power_unknown
    lines, partial = _runtime_evidence(statements, request)
    if not lines:
        return label + runtime_unknown
    evidence = f"{label}{conversation_text('seller-specs', locale)} {' '.join(lines)}"
    return f"{evidence} {_PARTIAL.get(locale, _PARTIAL['en'])}" if partial else evidence
