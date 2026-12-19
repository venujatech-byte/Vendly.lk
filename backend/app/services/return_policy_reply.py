"""Offline rendering of a small, fully recognized seller return-window fact."""
from dataclasses import dataclass
import re


_DAY_WINDOW = r"within (?P<days>[1-9][0-9]{0,3}) (?P<unit>day|days)"
_START = r"(?:(?: of| from| after) (?P<start>delivery|purchase))?"
_SIMPLE_WINDOW = re.compile(rf"(?P<condition>unopened) returns {_DAY_WINDOW}{_START}[.]?", re.I)
_ITEM_WINDOW = re.compile(
    r"(?P<condition>unopened(?: and unused)?|unused(?: and unopened)?) items?"
    r"(?: in (?:the |its |their )?original (?P<package>box|packaging))?"
    r"(?: with (?P<proof>(?:the )?original receipt|proof of purchase))?"
    rf" (?:may|can) be returned {_DAY_WINDOW}{_START}[.]?", re.I,
)
_ROMANIZED_RETURN = re.compile(r"\breturn karann\w*\b", re.I)
_ROMANIZED_CUES = {
    "dawas", "davas", "keeyak", "kiyak", "nokara", "puluwanda",
    "thiyenawda", "tiyenawda", "thiyeddi", "tiyeddi", "monawada", "athulatha", "gaththa", "gatta",
}
_RETURN_WINDOW_ASK = re.compile(
    r"\b(?:return (?:period|window)|how (?:long|many days) do i have to return)\b", re.I,
)
_TAMIL_RETURN = re.compile(r"(?:திருப்பித்\s+தர|திருப்பிக்\s+கொடுக்க|திருப்பி\s+அனுப்ப)")
_TAMIL_QUESTION = re.compile(r"[?？]|முடியுமா|எத்தனை|நாட்களுக்குள்|விதிமுறை|கொள்கை")
_QUOTE_LABEL = {
    "en": "Seller’s published return policy:",
    "si": "කඩේ පළ කරලා තියෙන return policy එක:",
    "si-Latn": "Shop eke dala thiyena return policy eka:",
    "ta": "கடை வெளியிட்ட திருப்பித் தரும் விதிமுறைகள்:",
}


@dataclass(frozen=True)
class ReturnWindow:
    days: int
    condition: str
    package: str | None
    proof: str | None
    start: str | None


def return_window_fact(source):
    """Only a whole statement in the recognized grammar becomes a template."""
    normalized = " ".join(source.split()).casefold()
    match = _SIMPLE_WINDOW.fullmatch(normalized) or _ITEM_WINDOW.fullmatch(normalized)
    if not match:
        return None
    facts = match.groupdict()
    days = int(facts["days"])
    if (days == 1) != (facts["unit"] == "day"):
        return None
    proof = facts.get("proof")
    if proof == "the original receipt":
        proof = "original receipt"
    condition = facts["condition"]
    if " and " in condition:
        condition = "both"
    return ReturnWindow(days, condition, facts.get("package"), proof, facts.get("start"))


def is_return_window_question(question):
    return bool(_RETURN_WINDOW_ASK.search(question)
                or (_TAMIL_RETURN.search(question) and _TAMIL_QUESTION.search(question)))


def return_policy_locale(question, fallback):
    """Pick a known reply register locally for a recognized policy question."""
    if re.search(r"[\u0d80-\u0dff]", question):
        return "si"
    if re.search(r"[\u0b80-\u0bff]", question):
        return "ta"
    cues = set(re.findall(r"[a-z]+", question.casefold()))
    if _ROMANIZED_RETURN.search(question) or len(cues & _ROMANIZED_CUES) >= 2:
        return "si-Latn"
    return fallback if fallback in _QUOTE_LABEL else "en"


def return_policy_text(source, locale):
    """Render only conditions we can preserve exactly; otherwise quote the seller."""
    locale = locale if locale in _QUOTE_LABEL else "en"
    window = return_window_fact(source)
    if window is None:
        return f"{_QUOTE_LABEL[locale]}\n\n{source}"
    if locale == "en":
        return source

    if locale == "si-Latn":
        condition = {
            "unopened": "Pack eka open nokara thiyenawanam",
            "unused": "Item eka use karala nathnam",
            "both": "Pack eka open karalath nathnam, item eka use karalath nathnam",
        }[window.condition]
        qualifiers = {
            "box": "original box eka", "packaging": "original packaging eka",
            "original receipt": "original receipt eka", "proof of purchase": "purchase proof eka",
        }
        docs = [qualifiers[key] for key in (window.package, window.proof) if key]
        if docs:
            condition += " saha " + " saha ".join(docs) + " thiyenawanam"
        start = {"delivery": "item eka labuna dawase idan ", "purchase": "gaththa dawase idan "}.get(window.start, "")
        units = "day" if window.days == 1 else "days"
        return f"{condition}, {start}{window.days} {units} athulatha return karanna puluwan."

    if locale == "si":
        condition = {
            "unopened": "පැකට් එක විවෘත කරලා නැත්නම්",
            "unused": "භාවිතා කරලා නැත්නම්",
            "both": "පැකට් එක විවෘත කරලත් නැත්නම්, භාවිතා කරලත් නැත්නම්",
        }[window.condition]
        qualifiers = {
            "box": "මුල් පෙට්ටියත්", "packaging": "මුල් ඇසුරුමත්",
            "original receipt": "මුල් බිල්පතත්", "proof of purchase": "මිලදී ගත් බවට සාක්ෂියත්",
        }
        docs = [qualifiers[key] for key in (window.package, window.proof) if key]
        if docs:
            condition += " සහ " + " ".join(docs) + " තියෙනවා නම්"
        start = {"delivery": "භාණ්ඩය ලැබුණු දවසේ ඉඳන් ", "purchase": "මිලදී ගත් දවසේ ඉඳන් "}.get(window.start, "")
        return f"{condition}, {start}දවස් {window.days}ක් ඇතුළත ආපහු දෙන්න පුළුවන්."

    condition = {
        "unopened": "பொதியைத் திறக்கவில்லை என்றால்",
        "unused": "பொருளைப் பயன்படுத்தவில்லை என்றால்",
        "both": "பொதியைத் திறக்காமலும் பொருளைப் பயன்படுத்தாமலும் இருந்தால்",
    }[window.condition]
    qualifiers = {
        "box": "அசல் பெட்டியும்", "packaging": "அசல் பொதியும்",
        "original receipt": "அசல் ரசீதும்", "proof of purchase": "வாங்கியதற்கான சான்றும்",
    }
    docs = [qualifiers[key] for key in (window.package, window.proof) if key]
    if docs:
        condition += " மேலும் " + " ".join(docs) + " இருந்தால்"
    start = {"delivery": "பொருள் கிடைத்த நாளிலிருந்து ", "purchase": "வாங்கிய நாளிலிருந்து "}.get(window.start, "")
    unit = "நாளுக்குள்" if window.days == 1 else "நாட்களுக்குள்"
    return f"{condition}, {start}{window.days} {unit} திருப்பித் தரலாம்."
