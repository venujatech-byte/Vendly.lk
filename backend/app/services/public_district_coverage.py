"""Read the shop's published coverage for one explicit district, never quote."""
import re
import unicodedata

from google.api_core.exceptions import GoogleAPICallError, RetryError

from app.services.courier_service import DISTRICT_NAMES, exact_district_label


_DISTRICT = r"(?P<district>[^?!.,;:！？。]{1,48}?)"
_SI = r"(?:delivery|ඩිලිවරි|ඩෙලිවරි|කුරියර්|බෙදාහැරීම)"
_SL = r"(?:delivery|courier(?: delivery)?)"
_TA = r"(?:டெலிவரி|விநியோகம்)"
_ASKS = tuple((locale, re.compile(frame, re.I)) for locale, frame in (
    ("en", rf"(?:do you|does (?:the|this|your) shop) "
           rf"(?:deliver|ship|(?:offer|provide) delivery) to {_DISTRICT} district"),
    ("en", rf"is delivery (?:available|offered) (?:to|in) {_DISTRICT} district"),
    ("si", rf"{_DISTRICT} දිස්ත්‍රික්කයට {_SI}(?: එක)? (?:කරනවද|කරනවාද|තියෙනවද|තියෙනවාද|යවනවද|එවනවද)"),
    ("si-Latn", rf"{_DISTRICT} district (?:ekata|walata|valata) {_SL}(?: eka)? "
                r"(?:karanawada|karanavada|thiyenawada|tiyenawada|denawada)"),
    ("si-Latn", rf"{_DISTRICT} district eka {_SL} (?:walin|valin) cover (?:wenawada|karanawada)"),
    ("ta", rf"{_DISTRICT} (?:மாவட்டத்திற்கு|மாவட்டத்துக்கு) {_TA} "
           r"(?:கிடைக்குமா|உண்டா|இருக்கா|செய்வீர்களா|செய்கிறீர்களா)"),
))
_PUBLISHED = tuple((scope, re.compile(frame, re.I)) for scope, frame in (
    ("listed", rf"(?:delivery is (?:listed for|available to)|we deliver to) {_DISTRICT} district"),
    ("standard", rf"standard delivery is available to {_DISTRICT} district"),
    ("excluded", rf"(?:we (?:do not|don't) deliver to|delivery is not available to) {_DISTRICT} district"),
    ("listed", rf"{_DISTRICT} දිස්ත්‍රික්කයට {_SI} (?:කරනවා|තියෙනවා)"),
    ("excluded", rf"{_DISTRICT} දිස්ත්‍රික්කයට {_SI} (?:කරන්නේ නැහැ|කරන්නෙ නෑ|නැහැ)"),
    ("listed", rf"{_DISTRICT} district ekata {_SL} (?:karanawa|thiyenawa|tiyenawa)"),
    ("excluded", rf"{_DISTRICT} district ekata {_SL} (?:karanne naha|karanne na|naha)"),
    ("listed", rf"{_DISTRICT} (?:மாவட்டத்திற்கு|மாவட்டத்துக்கு) {_TA} (?:கிடைக்கும்|வழங்கப்படுகிறது)"),
    ("excluded", rf"{_DISTRICT} (?:மாவட்டத்திற்கு|மாவட்டத்துக்கு) {_TA} (?:கிடைக்காது|இல்லை|வழங்கப்படவில்லை)"),
))
_SELLER_FIELDS = ("status", "shortCode", "storefrontPolicyAnswers.deliveryAreas")
_LINK_FIELDS = ("status", "type", "businessId")
_LABELS = {exact_district_label(row[0]): row for row in DISTRICT_NAMES}
_LOCALES = {"en": 0, "si": 1, "si-Latn": 0, "ta": 2}

_COPY = {
    "en": {
        "listed": "The shop lists delivery to {district} District.",
        "standard": "The shop lists standard delivery to {district} District.",
        "excluded": "The shop says it does not deliver to {district} District.",
        "unknown": "I can’t confirm delivery coverage for {district} District from the shop’s published terms.",
    },
    "si": {
        "listed": "කඩේ සඳහන් කරලා තියෙන විදිහට {district} දිස්ත්‍රික්කයට delivery තියෙනවා.",
        "standard": "කඩේ සඳහන් කරලා තියෙන විදිහට {district} දිස්ත්‍රික්කයට සාමාන්‍ය delivery තියෙනවා.",
        "excluded": "{district} දිස්ත්‍රික්කයට delivery කරන්නේ නැහැ කියලා කඩේ සඳහන් කරලා තියෙනවා.",
        "unknown": "කඩේ පළ කරලා තියෙන විස්තරවලින් {district} දිස්ත්‍රික්කයට delivery තියෙනවද කියලා තහවුරු කරන්න බැහැ.",
    },
    "si-Latn": {
        "listed": "Shop eka {district} district ekata delivery thiyenawa kiyala dala thiyenawa.",
        "standard": "Shop eka {district} district ekata normal delivery thiyenawa kiyala dala thiyenawa.",
        "excluded": "Shop eka {district} district ekata delivery karanne naha kiyala dala thiyenawa.",
        "unknown": "Shop eke published terms eken {district} district ekata delivery thiyenawada kiyala hariyatama kiyanna ba.",
    },
    "ta": {
        "listed": "{district} மாவட்டத்திற்கு டெலிவரி இருப்பதாக கடை குறிப்பிட்டுள்ளது.",
        "standard": "{district} மாவட்டத்திற்கு வழக்கமான டெலிவரி இருப்பதாக கடை குறிப்பிட்டுள்ளது.",
        "excluded": "{district} மாவட்டத்திற்கு டெலிவரி இல்லை என்று கடை குறிப்பிட்டுள்ளது.",
        "unknown": "கடை வெளியிட்ட விதிகளிலிருந்து {district} மாவட்டத்திற்கு டெலிவரி உள்ளதா என்பதை உறுதிப்படுத்த முடியவில்லை.",
    },
}


def _plain(value, maximum):
    if not isinstance(value, str) or not 1 <= len(value) <= maximum:
        return ""
    if any(unicodedata.category(c) in {"Cc", "Zl", "Zp"} for c in value):
        return ""
    return " ".join(unicodedata.normalize("NFC", value).split())


def district_coverage_request(message):
    """Bind exactly one explicitly named district from the whole buyer turn."""
    text = _plain(message, 200)
    if text[-1:] in {"?", "？", ".", "。"}:
        text = text[:-1].rstrip()
    for locale, frame in _ASKS:
        if (match := frame.fullmatch(text)) and (district := exact_district_label(match["district"])):
            return district, locale
    return None


def _published_scope(value, district):
    # Only one complete statement has authority. Never cut off a qualification,
    # use a rate, invert another district's rule, or infer what "islandwide" means.
    text = _plain(value, 180)
    if text[-1:] in {".", "。"}:
        text = text[:-1].rstrip()
    for scope, frame in _PUBLISHED:
        if (match := frame.fullmatch(text)) and exact_district_label(match["district"]) == district:
            return scope
    return None


def _current_shop_scope(database, business_id, district):
    try:
        snapshot = database.collection("businesses").document(business_id).get(field_paths=_SELLER_FIELDS)
        seller = (snapshot.to_dict() or {}) if snapshot.exists else {}
        code = seller.get("shortCode")
        if seller.get("status") != "active" or not isinstance(code, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", code):
            return None
        terms = seller.get("storefrontPolicyAnswers")
        scope = _published_scope(terms.get("deliveryAreas"), district) if isinstance(terms, dict) else None
        if scope:
            snapshot = database.collection("shortLinks").document(code).get(field_paths=_LINK_FIELDS)
            link = (snapshot.to_dict() or {}) if snapshot.exists else {}
            if link.get("status") == "active" and link.get("type") == "store" and link.get("businessId") == business_id:
                return scope
    except (GoogleAPICallError, RetryError):
        pass
    return None


def public_district_coverage_reply(database, business_id, district, locale):
    scope = _current_shop_scope(database, business_id, district) or "unknown"
    return _COPY[locale][scope].format(district=_LABELS[district][_LOCALES[locale]])
