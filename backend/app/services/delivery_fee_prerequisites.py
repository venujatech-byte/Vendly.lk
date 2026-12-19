"""Recognize a public quote-prerequisite question, not a destination or command."""
from dataclasses import dataclass
import re

from app.services.courier_service import exact_district_label
from app.services.text import word_characters


def _words(value):
    # Join controls in natural Sinhala/Tamil orthography are not new words.
    return " ".join(word_characters(str(value).replace("\u200d", "").replace("\u200c", "")).split())


_SENTENCES = re.compile(r"[.!?…。！？;\r\n]+")
_EN_FEE = r"(?:the |a )?(?:delivery|shipping|courier) (?:fee|charge|cost|estimate)"
_EN_INFO = (
    r"(?:what(?: (?:details|information|info))? do you need(?: from me)?"
    r"|what (?:should|can) i (?:give you|tell you|provide|send you))"
)
_EN_GOAL = rf"{_EN_INFO} (?:to (?:quote|calculate|estimate|work out|check) {_EN_FEE}|for {_EN_FEE})"
_EN_TITLE = r"(?:(?:a|an|the) )?(?P<title>.+)"
_EN_NAMED = re.compile(rf"{_EN_GOAL} (?:for|on) {_EN_TITLE}")
_EN_GOAL_ONLY = re.compile(_EN_GOAL)
_EN_NAMED_LABEL = re.compile(rf"the (?:item|product|listing) is {_EN_TITLE}")
_SI = re.compile(
    r"(?P<title>.+?)(?: එක| එකට)?(?: ගෙදරට (?:ගෙන්නගන්න|එවන්න|යවන්න))? "
    r"(?:(?:delivery|courier) (?:fee|charge|ගාස්තුව)|(?:ඩිලිවරි|ඩෙලිවරි|කුරියර්|බෙදාහැරීමේ) ගාස්තුව)"
    r"(?: එක)? (?:හදන්න|බලන්න|ගණන් කරන්න|කියන්න) "
    r"(?:මගෙන් )?(?:තව )?මොන (?:විස්තර|තොරතුරු) ?ද (?:ඕනේ?|අවශ්ය)"
)
_SI_LATN = re.compile(
    r"(?P<title>.+?)(?: eka| ekata)?(?: gedarata (?:yawanna|ewanna|gennaganna))? "
    r"(?:delivery|courier) (?:fee|charge)(?: eka)? (?:balanna|hadanna|kiyanna|calculate karanna) "
    r"(?:(?:magen|mage|mata) )?(?:thawa )?mona (?:details?|info|visthara)(?: da)? (?:one|ona|oneda)"
)
_TA = re.compile(
    r"(?P<title>.+?)(?: பொருளுக்கு| பொருளுக்கான| பொருளை)? "
    r"(?:டெலிவரி|கூரியர்|விநியோகக்) கட்டணம் (?:கணக்கிட|தெரிந்துகொள்ள|சொல்ல) "
    r"(?:என்ன (?:தகவல்|தகவல்கள்|விவரம்|விவரங்கள்) (?:வேண்டும்|தேவை)"
    r"|நான் என்ன (?:தகவல்|விவரங்கள்) கொடுக்க வேண்டும்)"
)
# A location-only name, flexible catalogue alias, or a title that itself can
# read like an address/alternative is not enough evidence to override a quote.
_LOCATION_CONNECTORS = frozenset((
    "to", "for", "from", "towards", "in", "or", "district", "destination", "ekata", "walata",
    "දිස්ත්‍රික්කය", "දිස්ත්‍රික්කයට", "හෝ", "மாவட்டம்", "மாவட்டத்திற்கு", "அல்லது",
))
_LOCATION_CONNECTORS = frozenset(map(_words, _LOCATION_CONNECTORS))


@dataclass(frozen=True)
class FeePrerequisiteQuestion:
    title: str
    locale: str

    def matches_catalogue(self, products):
        return sum(product.get("status") in (None, "active") and _words(product.get("name") or "") == self.title
                   for product in products) == 1


def fee_prerequisite_question(message):
    """Recognize a complete question, subject to exact live-title verification."""
    parts = [clause for part in _SENTENCES.split(message) if (clause := _words(part))]
    if len(parts) == 1:
        locale, match = next(((locale, hit) for locale, rule in (
            ("en", _EN_NAMED), ("si", _SI), ("si-Latn", _SI_LATN), ("ta", _TA),
        ) if (hit := rule.fullmatch(parts[0]))), (None, None))
    elif len(parts) == 2 and _EN_GOAL_ONLY.fullmatch(parts[0]):
        locale, match = "en", _EN_NAMED_LABEL.fullmatch(parts[1])
    else:
        return None
    if not match:
        return None

    title = match["title"]
    words = title.split()
    if len(words) < 2 or exact_district_label(title) or set(words) & _LOCATION_CONNECTORS:
        return None
    # A complete district label merely identifies the narrow slice. It is
    # never a destination; a separate destination cannot be part of this frame.
    spans = words + [" ".join(pair) for pair in zip(words, words[1:])]
    if len({district for part in spans if (district := exact_district_label(part))}) != 1:
        return None
    return FeePrerequisiteQuestion(title, locale)


_REPLIES = {
    "en": "A delivery estimate needs the destination district. The parcel’s total weight can also affect the fee.",
    "si": "ඩිලිවරි ගාස්තුව බලන්න යවන දිස්ත්‍රික්කය අවශ්‍යයි. Parcel එකේ මුළු බර අනුව ගාස්තුව වෙනස් වෙන්න පුළුවන්.",
    "si-Latn": "Delivery fee eka estimate karanna yawana district eka one. Parcel eke mulu bara anuwa fee eka wenas wenna puluwan.",
    "ta": "டெலிவரி கட்டணத்தை மதிப்பிட, அனுப்ப வேண்டிய மாவட்டம் தேவை. பார்சலின் மொத்த எடையைப் பொறுத்து கட்டணம் மாறலாம்.",
}


def fee_prerequisite_reply(locale):
    return _REPLIES[locale]
