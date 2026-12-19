"""The published deadline to report a defect, not a return or refund decision."""
from dataclasses import dataclass
import re
import unicodedata


def _normalize(text):
    return " ".join(unicodedata.normalize("NFKC", text).replace("’", "'").casefold().split())


_FAULT = r"(?:defective|faulty)"
_QUESTIONS = {
    "en": (
        rf"how many (?:calendar )?days (?:do i have to|does the shop give to) report "
        rf"(?:an? {_FAULT} item|an item that arrived {_FAULT}|a {_FAULT} delivery)",
        rf"can you (?:give|tell) me (?:the )?(?:conditions and days|reporting deadline) for reporting a {_FAULT} delivery",
        rf"if i receive an? {_FAULT} item, when (?:must|should) i contact the seller",
        rf"what is the (?:seller's |published )?(?:deadline|time limit) (?:to report|for reporting) (?:a {_FAULT} delivery|an? {_FAULT} item)",
    ),
    "si": (
        r"(?:පැමිණි )?භාණ්ඩය දෝෂ සහිත නම් කඩේට දැනුම් දෙන්න තියෙන කාලය ගණන් කරන්නේ "
        r"(?:ඇණවුම් කළ දවසේ ඉඳන්ද, භාණ්ඩය ලැබුණු දවසේ ඉඳන්ද|භාණ්ඩය ලැබුණු දවසේ ඉඳන්ද)",
        r"දෝෂයක් ගැන කඩේට කියන්න තියෙන දවස් ගණන් කරන්නේ භාණ්ඩය ලැබුණු දවසේ ඉඳන්ද",
        r"දෝෂ සහිත භාණ්ඩයක් ගැන කඩේට දැනුම් දෙන්න දවස් කීයක් තියෙනවද",
    ),
    "si-Latn": (
        r"(?:faulty|defective) item ekak report karana kalaya count wenne "
        r"order karapu dawase indanda, parcel eka labuna dawase indanda",
        r"(?:faulty|defective) item report deadline eka "
        r"bill eka labuna dawase indanda, item eka labuna dawase indanda",
        r"(?:faulty|defective) item (?:ekak )?report karanna dawas (?:keeyak|kiyak) thiyenawada",
    ),
    "ta": (
        r"பழுதான பொருள் வந்து சேர்ந்த பிறகு எத்தனை நாளுக்குள் தெரிவிக்க வேண்டும்",
        r"பழுதாக வந்த பொருளைப் புகாரளிக்க வேண்டிய நிபந்தனையும் நாள்களும் சொல்ல முடியுமா",
        r"குறைபாடுள்ள பொருள் கிடைத்தால் எப்போது விற்பனையாளரைத் தொடர்புகொள்ள வேண்டும்",
        r"பொருள் பழுதோடு வந்து சேர்ந்துவிட்டால் கடைக்குத் தெரிவிக்க வேண்டிய காலக்கெடு ஏதும் உள்ளதா",
        r"விநியோகித்த பிறகு குறைபாடைப் பதிவு செய்ய எத்தனை நாள் தருகிறார்கள்",
        r"பழுதாக வந்த பொருளைப் புகாரளிக்க (?:ஏழு|[1-9][0-9]{0,2}) நாட்கள் ஆர்டர் செய்த நாளிலிருந்தா, பொருள் கிடைத்த நாளிலிருந்தா",
        r"பழுதான பொருளைப் புகாரளிக்கும் காலம் விநியோகத்திலிருந்து தொடங்குகிறதா, வாங்கிய நாளிலிருந்தா",
        rf"{_FAULT} (?:delivery|item) report deadline seller policy(?:-ல| ல) என்ன",
    ),
}
_FRAMES = tuple((locale, re.compile("|".join(f"(?:{pattern})" for pattern in patterns)))
                for locale, patterns in _QUESTIONS.items())

# Read narrowly recognized proof terms as seller policy. Do not ask the buyer
# to upload them into chat, invent required evidence, or record a claim.
_PROOFS = {
    "original receipt": ("මුල් බිල්පත", "original receipt eka", "அசல் ரசீது"),
    "original purchase receipt": ("මිලදී ගැනීමේ මුල් බිල්පත", "original purchase receipt eka", "வாங்கியதற்கான அசல் ரசீது"),
    "order reference and label photo": ("ඇණවුම් අංකය සහ ලේබලයේ ඡායාරූපයක්", "order reference saha label photo eka",
                                        "ஆர்டர் குறிப்பு, லேபிளின் படம்"),
    "serial number": ("අනුක්‍රමික අංකය", "serial number eka", "வரிசை எண்"),
    "dated invoice": ("දිනය සහිත ඉන්වොයිසිය", "date eka thiyena invoice eka", "தேதியிட்ட விலைப்பட்டியல்"),
    "parcel label": ("පාර්සලයේ ලේබලය", "parcel label eka", "பார்சல் லேபிள்"),
    "photo of the model code": ("මාදිලි කේතයේ ඡායාරූපයක්", "model code eke photo eka", "மாடல் குறியீட்டின் படம்"),
    "intact product label": ("නොකැඩුණු නිෂ්පාදන ලේබලය", "intact product label eka", "சேதமடையாத பொருள் லேபிள்"),
    "original box": ("මුල් පෙට්ටිය", "original box eka", "அசல் பெட்டி"),
    "purchase confirmation": ("මිලදී ගැනීමේ තහවුරුව", "purchase confirmation eka", "வாங்கியதற்கான உறுதிப்படுத்தல்"),
    "seller inspection": ("විකුණුම්කරුගේ පරීක්ෂාව", "seller inspection eka", "விற்பனையாளரின் பரிசோதனை"),
    "repair assessment": ("අලුත්වැඩියා තක්සේරුව", "repair assessment eka", "பழுது மதிப்பீடு"),
    "order reference": ("ඇණවුම් අංකය", "order reference eka", "ஆர்டர் குறிப்பு"),
    "warranty card": ("වගකීම් කාඩ්පත", "warranty card eka", "உத்தரவாத அட்டை"),
    "dated receipt and serial number": ("දිනය සහිත බිල්පත සහ අනුක්‍රමික අංකය", "dated receipt saha serial number eka",
                                        "தேதியிட்ட ரசீது, வரிசை எண்"),
    "photo of the fault": ("දෝෂයේ ඡායාරූපයක්", "fault eke photo eka", "குறைபாட்டின் படம்"),
}
_PROOF_PATTERN = "|".join(re.escape(name) for name in sorted(_PROOFS, key=lambda item: (-len(item), item)))
_PUBLISHED = re.compile(
    r"(?:report defective items|defective items must be reported) within (?P<days>[1-9][0-9]{0,3}) "
    r"calendar (?P<unit>days?) (?:of|from|after) (?P<start>delivery|receiving the item)"
    rf"\. include (?:the |an? )?(?P<proof>{_PROOF_PATTERN})[.]?"
)


@dataclass(frozen=True)
class DefectReportingRule:
    days: int
    proof: str
    start: str


def defective_reporting_locale(message):
    question = _normalize(message).rstrip("?.!？")
    return next((locale for locale, frame in _FRAMES if frame.fullmatch(question)), None)


def defective_reporting_fact(source):
    """A complete published delivery-clock rule; more clauses are not peeled."""
    if not isinstance(source, str) or len(source) > 4000:
        return None
    match = _PUBLISHED.fullmatch(_normalize(source))
    if not match:
        return None
    days = int(match["days"])
    if (days == 1) != (match["unit"] == "day"):
        return None
    return DefectReportingRule(days, match["proof"], match["start"])


_TEXT = {
    "en": (
        "The seller’s policy says to report defective items within {days} calendar {unit} of {start}. "
        "It says to include the {proof} when reporting.",
        "I can’t confirm a delivery-based deadline for reporting defective items from the seller’s published policy.",
    ),
    "si": (
        "කඩේ ප්‍රතිපත්තිය අනුව, දෝෂ සහිත භාණ්ඩයක් ගැන {start} කැලැන්ඩර් දවස් {days}ක් ඇතුළත "
        "දැනුම් දෙන්න ඕන. දැනුම් දීමේදී {proof}ත් ඇතුළත් කරන්න කියලා ප්‍රතිපත්තියේ සඳහන්.",
        "දෝෂ සහිත භාණ්ඩයක් ගැන දැනුම් දීමට ලැබුණු දවසේ ඉඳන් ගණන් කරන කාලය කඩේ ප්‍රතිපත්තියෙන් තහවුරු කරන්න බැහැ.",
    ),
    "si-Latn": (
        "Shop eke policy eka anuwa, faulty item eka {start} calendar {unit} {days} athulatha report karanna ona. "
        "Report ekata {proof}th athulath karanna kiyala policy eke dala thiyenawa.",
        "Item eka labuna dawase idan faulty item ekak report karana deadline eka shop policy eken thahawuru karanna ba.",
    ),
    "ta": (
        "கடையின் விதிப்படி, {start} {days} நாள் காலக்கெடுவுக்குள் குறைபாடுள்ள பொருளைப் பற்றித் தெரிவிக்க வேண்டும். "
        "இது காலண்டர் நாட்களில் கணக்கிடப்படுகிறது. அறிக்கையுடன் {proof} சேர்க்க வேண்டும் என்றும் விதி கூறுகிறது.",
        "குறைபாடுள்ள பொருளைப் புகாரளிக்க விநியோகத்திலிருந்து தொடங்கும் காலக்கெடுவைக் கடையின் கொள்கையிலிருந்து உறுதிப்படுத்த முடியவில்லை.",
    ),
}
_INDEX = {"si": 0, "si-Latn": 1, "ta": 2}
_START_LABELS = {
    "en": ("delivery", "receiving the item"),
    "si": ("ඩිලිවරි දවසේ ඉඳන්", "භාණ්ඩය ලැබුණු දවසේ ඉඳන්"),
    "si-Latn": ("delivery una dawase idan", "labuna dawase idan"),
    "ta": ("விநியோகத்திலிருந்து", "பொருள் கிடைத்த நாளிலிருந்து"),
}


def defective_reporting_reply(rule, locale):
    positive, unknown = _TEXT[locale]
    if rule is None:
        return unknown
    proof = rule.proof if locale == "en" else _PROOFS[rule.proof][_INDEX[locale]]
    start = _START_LABELS[locale][int(rule.start == "receiving the item")]
    return positive.format(days=rule.days, unit="day" if rule.days == 1 else "days", start=start, proof=proof)
