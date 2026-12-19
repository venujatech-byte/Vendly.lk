"""The seller's published usual working days to one explicit district."""
import re
import unicodedata

from google.api_core.exceptions import GoogleAPICallError, RetryError

from app.services.courier_service import DISTRICT_NAMES, exact_district_label


_DISTRICT = r"(?P<district>[^?!.,;！？。]{1,48}?)"
_EN_NO_FEE = r"(?:[?,;.] (?:not (?:the )?(?:delivery )?fee|timing only))?"
_SI_NO_FEE = r"(?:[?,;.] (?:ගාස්තුව (?:එපා|නෙවෙයි)|කාලය විතරයි))?"
_SL_NO_FEE = r"(?:[?,;.] (?:(?:delivery )?(?:gasthuwa|gaasthuwa|fee eka) (?:neme|nemei|epa)|time eka witharai))?"
_TA_NO_FEE = r"(?:[?,;.] (?:கட்டணம் வேண்டாம்|நேரம் மட்டும்))?"
_ASKS = tuple((locale, re.compile(pattern, re.I)) for locale, pattern in (
    ("en", rf"what is the (?:usual |normal |standard )?delivery time to {_DISTRICT}(?: district)?{_EN_NO_FEE}"),
    ("en", rf"how long does (?:standard |normal )?delivery take to {_DISTRICT}(?: district)?{_EN_NO_FEE}"),
    ("si", rf"{_DISTRICT}(?: දිස්ත්‍රික්කයට| වලට|වලට|ට) (?:සාමාන්‍ය )?(?:delivery|ඩිලිවරි|කුරියර්) "
           rf"(?:එකට )?(?:වැඩ කරන )?දවස් (?:කීයක්|කීයකින්) (?:යනවද|යනවාද|එනවද){_SI_NO_FEE}"),
    ("si-Latn", rf"{_DISTRICT} (?:district ekata|walata|valata|ekata|ta) (?:normal |standard )?"
                rf"(?:delivery|courier)(?: eka)? dawas (?:keeyakin enawada|kiyakin enawada|"
                rf"keeyak yanawada|kiyak yanawada){_SL_NO_FEE}"),
    ("ta", rf"{_DISTRICT} (?:மாவட்டத்திற்கு|மாவட்டத்துக்கு) (?:வழக்கமான |சாதாரண )?"
           rf"(?:டெலிவரி|விநியோகம்) (?:வர )?எத்தனை (?:வேலை )?நாட்கள் ஆகும்{_TA_NO_FEE}"),
))
_DAYS = r"(?P<days>[1-9][0-9]?) working days?"
# Bare place names can mean a town, not the whole administrative district.
_TIMING = tuple(re.compile(pattern, re.I) for pattern in (
    rf"standard delivery to {_DISTRICT} district (?:usually )?takes {_DAYS}",
    rf"average {_DAYS} to {_DISTRICT} district",
))
_COVERAGE = tuple(re.compile(pattern, re.I) for pattern in (
    rf"standard delivery is available to {_DISTRICT} district",
    rf"delivery is listed for {_DISTRICT} district",
    rf"we deliver to {_DISTRICT} district",
))
_SELLER_FIELDS = ("status", "shortCode", "storefrontPolicyAnswers.deliveryTime", "storefrontPolicyAnswers.deliveryAreas")
_LINK_FIELDS = ("status", "type", "businessId")
_DISTRICT_LABELS = {exact_district_label(row[0]): row for row in DISTRICT_NAMES}
_LOCALES = {"en": 0, "si": 1, "si-Latn": 0, "ta": 2}
_TEXT = {
    "en": ("The shop lists about {days} working {unit} for standard delivery to {district} District.",
           "I can’t confirm the seller’s usual delivery time for {district} District."),
    "si": ("{district} දිස්ත්‍රික්කයට සාමාන්‍ය delivery එකට වැඩ කරන දවස් {days}ක් වගේ යනවා කියලා කඩේ සඳහන් කරලා තියෙනවා.",
           "{district} දිස්ත්‍රික්කයට සාමාන්‍ය delivery කාලය තහවුරු කරන්න බැහැ."),
    "si-Latn": ("{district} district ekata normal delivery ekata working days {days}k wage yanawa kiyala shop eka dala thiyenawa.",
                "{district} district ekata normal delivery eka dawas keeyak gannawada kiyala thahawuru karanna ba."),
    "ta": ("{district} மாவட்டத்திற்கு வழக்கமான டெலிவரிக்கு சுமார் {days} வேலை நாட்கள் ஆகும் என்று கடை குறிப்பிட்டுள்ளது.",
           "{district} மாவட்டத்திற்கான வழக்கமான டெலிவரி நேரத்தை உறுதிப்படுத்த முடியவில்லை."),
}


def district_eta_request(message):
    """A direct whole timing question, not an adopted district or another turn."""
    if len(message) > 220:
        return None
    text = " ".join(unicodedata.normalize("NFC", message).split()).rstrip(" ?!.？。！")
    for locale, pattern in _ASKS:
        if (match := pattern.fullmatch(text)) and (district := exact_district_label(match["district"])):
            return district, locale
    return None


def _published_clause(value, patterns, district):
    if not isinstance(value, str) or len(value) > 160 or any(unicodedata.category(c) == "Cc" for c in value):
        return None
    text = " ".join(unicodedata.normalize("NFC", value).split()).removesuffix(".")
    return next((match for pattern in patterns if (match := pattern.fullmatch(text))
                 and exact_district_label(match["district"]) == district), None)


def _published_days(database, business_id, district):
    try:
        snapshot = database.collection("businesses").document(business_id).get(field_paths=_SELLER_FIELDS)
        seller = (snapshot.to_dict() or {}) if snapshot.exists else {}
        code = seller.get("shortCode")
        if seller.get("status") != "active" or not isinstance(code, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", code):
            return None
        policy = seller.get("storefrontPolicyAnswers")
        if not isinstance(policy, dict) or not _published_clause(policy.get("deliveryAreas"), _COVERAGE, district):
            return None
        timing = _published_clause(policy.get("deliveryTime"), _TIMING, district)
        if not timing or not 1 <= (days := int(timing["days"])) <= 30:
            return None
        snapshot = database.collection("shortLinks").document(code).get(field_paths=_LINK_FIELDS)
        link = (snapshot.to_dict() or {}) if snapshot.exists else {}
        if link.get("status") == "active" and link.get("type") == "store" and link.get("businessId") == business_id:
            return days
    except (GoogleAPICallError, RetryError):
        pass
    return None


def public_district_eta_reply(database, business_id, district, locale):
    """Project a day count only from both complete, same-district public facts."""
    days = _published_days(database, business_id, district)
    label = _DISTRICT_LABELS[district][_LOCALES[locale]]
    known, unknown = _TEXT[locale]
    return (known if days else unknown).format(district=label, days=days, unit="day" if days == 1 else "days")
