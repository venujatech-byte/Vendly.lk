"""Bounded storefront reply directives, distinct from product language facts."""
import re
import unicodedata
from contextvars import ContextVar
from dataclasses import dataclass
from functools import wraps

from app.services.text import word_characters


_LABELS = {
    "en": ("english", "ඉංග්‍රීසි", "ඉංග්‍රීසියෙන්", "ingreesiyen", "ஆங்கிலம்", "ஆங்கில", "ஆங்கிலத்தில்"),
    "si": ("sinhala", "sinhalese", "සිංහල", "සිංහලෙන්", "sinhalen", "சிங்களம்", "சிங்கள", "சிங்களத்தில்"),
    "si-Latn": ("singlish", "romanized sinhala", "romanised sinhala", "sinhala in english letters"),
    "ta": ("tamil", "தமிழ்", "தமிழில்", "දෙමළ", "දෙමළෙන්", "demalen"),
}
_BY_LABEL = {label: locale for locale, labels in _LABELS.items() for label in labels}
_LABEL = "|".join(re.escape(label) for label in sorted(_BY_LABEL, key=len, reverse=True))
_SELECTIONS = {
    " ".join(word_characters(phrase).split()): locale
    for label, locale in _BY_LABEL.items()
    for phrase in (label, f"in {label}", f"{label} please",
                   f"in {label} please", f"please {label}", f"please in {label}")
}

_BOUNDARY = r"(?:^|(?<=[\r\n,.?!;:]))\s*"
_FINISH = r"(?!\s*,?\s*(?:එපා|epa\b|வேண்டாம்|do not\b|don[’\']t\b))(?=\s*(?:$|[,.?!;:\r\n]))"
_CONTRAST = rf"(?:\s*,?\s*not\s+(?:{_LABEL})(?:\s+script)?)?"
_END_PLEASE = r"(?:\s*,?\s*please)?"
_SINHALA_REPLY = r"(?:උත්තර(?:ය|ේ|යක්)?|පිළිතුර(?:ක්|ය)?)"
_SINHALA_VERB = r"(?:දෙන්න|කියන්න|ලියන්න)"
_PATTERNS = (
    # English instructions require a clause boundary, so "Can this device
    # reply in Tamil?" is an enquiry about the device, not about this reply.
    _BOUNDARY + r"(?:(?:please|(?:can|could|would)\s+you)\s+)?"
    r"(?:reply|answer|respond|speak|write|switch)\s+(?:in|to)\s+"
    rf"(?P<label>{_LABEL})" + _CONTRAST + _END_PLEASE + _FINISH,
    # Sinhala can place the reply noun before or after the requested language.
    _BOUNDARY + rf"(?:(?:කරුණාකර|please)\s+)?(?:{_SINHALA_REPLY}\s+)?"
    rf"(?P<label>{_LABEL})(?:\s+(?:වලින්|භාෂාවෙන්|අකුරින්))?"
    rf"(?:\s+{_SINHALA_REPLY})?\s+{_SINHALA_VERB}" + _END_PLEASE + _FINISH,
    # An imperative after a named topic is natural in Romanized messaging:
    # "Blue light eke meaning eka Tamil walin reply karanna". Requiring the
    # verb and end of the clause avoids picking up "Tamil walin ...?" as a
    # product feature and avoids absorbing trailing "epa"/"නැ" negation.
    rf"(?<!\w)(?P<label>{_LABEL})\s+(?:walin|valin|bhashawen)\s+"
    r"(?:(?:reply|answer|respond)\s+(?:karanna|denna|kiyanna)|(?:kiyanna|liyanna))"
    + _END_PLEASE + _FINISH,
    _BOUNDARY + r"(?:(?:please|mata)\s+)?(?P<label>sinhalen|ingreesiyen|demalen)\s+(?:kiyanna|liyanna)"
    + _END_PLEASE + _FINISH,
    _BOUNDARY + rf"(?:(?:தயவு\s+செய்து|please)\s+)?(?P<label>{_LABEL})"
    r"(?:\s+மொழியில்)?\s+(?:பதில்\s+)?"
    r"(?:சொல்லுங்கள்|சொல்லுங்க|அளிக்கவும்|அளியுங்கள்|தாருங்கள்|எழுதுங்கள்|கூறுங்கள்)"
    + _END_PLEASE + _FINISH,
    # A localized command at the end of a native-script product question
    # needs the explicit reply noun to disambiguate it from product ability.
    rf"(?<!\w)(?P<label>{_LABEL})\s+(?:වලින්|භාෂාවෙන්|අකුරින්)\s+"
    rf"{_SINHALA_REPLY}\s+{_SINHALA_VERB}" + _END_PLEASE + _FINISH,
)
_DIRECTIVES = tuple(re.compile(pattern, re.IGNORECASE) for pattern in _PATTERNS)
_QUOTED = re.compile(r'“[^”]*”|‘[^’]*’|«[^»]*»|"[^"]*"|(?<!\w)\'[^\'\r\n]*\'(?!\w)|\x60[^\x60]*\x60')
_REPORTED = re.compile(
    r"\b(?:manual|label|listing|button|guide|device|phone|app|product)\b[^.!?;\r\n]{0,60}"
    r"\b(?:says|reads|shows|prompts|asks|mentions|prints)\s*[,;:]?\s*$", re.I,
)
_REPLY_LOCALE = ContextVar("storefront_turn_reply_locale", default=None)


@dataclass(frozen=True)
class ReplyRequest:
    locale: str | None
    question: str


def coarse_language(locale):
    return "si" if locale == "si-Latn" else locale


def parse_reply_request(message):
    """Return a bounded positive directive and the separate shopper question."""
    text = unicodedata.normalize("NFC", str(message)).strip()
    unquoted = _QUOTED.sub(lambda match: " " * len(match[0]), text)
    if unquoted == text:
        choice = _SELECTIONS.get(" ".join(word_characters(text).split()))
        if choice:
            return ReplyRequest(choice, "")

    matches = []
    for pattern in _DIRECTIVES:
        for match in pattern.finditer(unquoted):
            if not _REPORTED.search(unquoted[:match.start()]):
                matches.append((match.start(), match.end(), _BY_LABEL[match["label"].casefold()]))
    if not matches:
        return ReplyRequest(None, text)

    # Prefer the full clause over a shorter alternative matching inside it.
    spans = []
    for lo, hi, locale in sorted(matches, key=lambda item: (item[0], -item[1])):
        if not spans or lo >= spans[-1][1]:
            spans.append((lo, hi, locale))
    if len({locale for _, _, locale in spans}) != 1:
        return ReplyRequest(None, text)

    pieces = []
    end = 0
    for lo, hi, _ in spans:
        before = text[end:lo]
        pieces.append(before)
        end = hi
        # A command beginning a clause has its own terminal punctuation.
        # Keep punctuation belonging to the preceding product question.
        if not before.strip() or before.rstrip()[-1:] in ".?!;:,\n":
            separator = re.match(r"\s*[,.?!;:]+\s*", text[end:])
            if separator:
                end += separator.end()
    pieces.append(text[end:])
    question = ""
    for piece in pieces:
        current = piece.strip()
        if current:
            if question and current[0] not in ",.!?;:":
                question += " "
            question += current
    if not word_characters(question).strip():
        question = ""
    return ReplyRequest(spans[0][2], question)


def language_selection_locale(message):
    request = parse_reply_request(message)
    return request.locale if not request.question else None


def language_selection(message):
    """A menu action only if the entire message chooses a reply language."""
    return coarse_language(language_selection_locale(message))


def requested_language(message):
    return coarse_language(parse_reply_request(message).locale)


def turn_reply_locale():
    return _REPLY_LOCALE.get()


def set_turn_reply_locale(locale):
    _REPLY_LOCALE.set(locale)


def isolated_reply_locale(function):
    """Keep transient style out of later turns, including a Meta webhook batch."""
    @wraps(function)
    def wrapped(*args, **kwargs):
        token = _REPLY_LOCALE.set(None)
        try:
            return function(*args, **kwargs)
        finally:
            _REPLY_LOCALE.reset(token)
    return wrapped
