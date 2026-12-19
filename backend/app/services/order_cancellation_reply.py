"""Local, explicit approval wording for an already prompted order cancellation."""

import re
from unicodedata import normalize


_CONFIRMATIONS = {
    "yes cancel", "yes cancel my order", "yes please cancel", "i confirm cancellation",
    "ow cancel", "ow cancel karanna", "ow order eka cancel karanna",
    "ඔව් අවලංගු කරන්න", "ඔව් ඇණවුම අවලංගු කරන්න",
    "ஆம் ரத்து செய்", "ஆம் ரத்து செய்யுங்கள்", "ஆம் ஆர்டரை ரத்து செய்யுங்கள்",
}
_ROMANIZED = re.compile(r"\b(?:ow|mage order|order eka|cancel karanna|cancel epa|karanna epa)\b", re.I)

_TEXT = {
    "en": {
        "prompt": "Cancel order {reference}? This cannot be undone. Reply 'yes cancel' to confirm.",
        "declined": "Your order has not been cancelled by this request.",
        "mismatch": "This cancellation confirmation is no longer active for your order. Ask to cancel the order again.",
        "advanced": "I could not cancel order {reference} because it has already moved on. Please contact the seller.",
        "failed": "I couldn’t confirm cancellation of order {reference}. Check its current status before trying again.",
        "cancelled": "Order {reference} has been cancelled and the items are back in stock.",
    },
    "si": {
        "prompt": "{reference} ඇණවුම අවලංගු කරන්නද? මේක ආපසු හරවන්න බැහැ. තහවුරු කරන්න ‘ඔව් අවලංගු කරන්න’ කියලා එවන්න.",
        "declined": "මේ ඉල්ලීමෙන් ඔබේ ඇණවුම අවලංගු කළේ නැහැ.",
        "mismatch": "මේ අවලංගු කිරීමේ තහවුරු කිරීම තවදුරටත් වලංගු නැහැ. අවලංගු කරන්න ඕන නම් නැවත ඉල්ලන්න.",
        "advanced": "{reference} ඇණවුම ඊළඟ අදියරට ගිහින් නිසා අවලංගු කරන්න බැහැ. විකුණුම්කරුගෙන් අහන්න.",
        "failed": "{reference} ඇණවුම අවලංගු වුණාද කියලා තහවුරු කරන්න බැහැ. නැවත උත්සාහ කරන්න කලින් තත්ත්වය බලන්න.",
        "cancelled": "{reference} ඇණවුම අවලංගු කළා. භාණ්ඩ නැවත තොගයට එකතු කළා.",
    },
    "si-Latn": {
        "prompt": "{reference} order eka cancel karannada? Meka undo karanna ba. Confirm karanna ‘ow cancel karanna’ kiyala ewanna.",
        "declined": "Me request eken oyage order eka cancel kale na.",
        "mismatch": "Me order eke cancel confirmation eka dan valid na. Cancel karanna ona nam ayeth illanna.",
        "advanced": "{reference} order eka ilanga step ekata gihilla nisa cancel karanna ba. Seller gen ahanna.",
        "failed": "{reference} order eka cancel unada kiyala confirm karanna ba. Ayeth try karanna kalin status eka balanna.",
        "cancelled": "{reference} order eka cancel kala. Items aye stock ekata ekathu kala.",
    },
    "ta": {
        "prompt": "{reference} ஆர்டரை ரத்து செய்யவா? இதைத் திரும்பப் பெற முடியாது. உறுதிப்படுத்த ‘ஆம் ரத்து செய்யுங்கள்’ எனப் பதிலளியுங்கள்.",
        "declined": "இந்தக் கோரிக்கையால் உங்கள் ஆர்டர் ரத்து செய்யப்படவில்லை.",
        "mismatch": "இந்த ஆர்டரை ரத்து செய்வதற்கான உறுதிப்படுத்தல் இனி செல்லாது. ரத்து செய்ய மீண்டும் கேளுங்கள்.",
        "advanced": "{reference} ஆர்டர் அடுத்த கட்டத்திற்குச் சென்றதால் ரத்து செய்ய முடியவில்லை. விற்பனையாளரைத் தொடர்புகொள்ளுங்கள்.",
        "failed": "{reference} ஆர்டர் ரத்து செய்யப்பட்டதா என உறுதிப்படுத்த முடியவில்லை. மீண்டும் முயற்சிக்கும் முன் நிலையைப் பாருங்கள்.",
        "cancelled": "{reference} ஆர்டர் ரத்து செய்யப்பட்டது. பொருட்கள் மீண்டும் இருப்பில் சேர்க்கப்பட்டன.",
    },
}


def confirms_cancellation(message):
    """Only a whole positive instruction. Keep questions and extra words significant."""
    text = normalize("NFC", message).casefold().strip().rstrip(".!。").replace(",", " ")
    return " ".join(text.split()) in _CONFIRMATIONS


def cancellation_locale(message, stored="en", preferred=None):
    if preferred in _TEXT:
        return preferred
    if re.search(r"[඀-෿]", message):
        return "si"
    if re.search(r"[஀-௿]", message):
        return "ta"
    if _ROMANIZED.search(message):
        return "si-Latn"
    return stored if stored in _TEXT else "en"


def cancellation_text(kind, locale, reference=""):
    label = reference if isinstance(reference, str) and len(reference) <= 80 and reference.isprintable() else ""
    return _TEXT.get(locale, _TEXT["en"])[kind].format(reference=label)
