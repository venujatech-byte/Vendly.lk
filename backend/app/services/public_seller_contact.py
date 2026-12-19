"""Questions about published seller details are not instructions to contact anyone."""

import re
import unicodedata


_SELLER = r"(?:seller|shop|store|merchant)"
_OWNER = rf"(?:(?:(?:the|this|your)\s+)?{_SELLER}(?:'s)?|your)"
_GIVE_DETAILS = (
    r"(?:(?:(?:can|could|would)\s+you(?:\s+please)?|please)\s+)?"
    r"(?:(?:give|show|tell)\s+(?:me|us)|share(?:\s+with\s+(?:me|us))?)\s+"
)
_REQUEST = rf"(?:what(?:'s|\s+is)\s+|(?:can|could|may)\s+i\s+have\s+|{_GIVE_DETAILS})"
_TAIL = r"(?:\s+with\s+(?:me|us))?(?:\s+please)?"
_ASK = {
    "en": {
        "any": rf"how\s+(?:can|could|may|do)\s+(?:i|we)\s+(?:contact|reach|get in touch with|speak to|talk to)"
               rf"\s+(?:(?:the|this|your)\s+)?{_SELLER}|{_REQUEST}{_OWNER}\s+contact details{_TAIL}",
        "phone": rf"(?:{_REQUEST}{_OWNER}\s+|(?:the\s+)?{_SELLER}(?:'s)?\s+)(?:contact|phone|telephone) number{_TAIL}",
        "email": rf"(?:{_REQUEST}{_OWNER}\s+|(?:the\s+)?{_SELLER}(?:'s)?\s+)email(?: address)?{_TAIL}",
    },
    "si": {
        "any": r"(?:විකුණුම්කරුට|විකුණන කෙනාට|කඩේට|seller\s*ට)\s+"
               r"(?:කතා කරන්නේ කොහොමද|කතා කරන්නෙ කොහොමද|කොහොමද කතා කරන්නේ|සම්බන්ධ වෙන්නේ කොහොමද)",
        "phone": r"(?:විකුණුම්කරුගේ|කඩේ|shop එකේ)\s+(?:දුරකථන අංකය|phone number එක)\s+(?:මොකක්ද|දෙන්න පු[ළල]ුවන්ද)",
        "email": r"(?:විකුණුම්කරුගේ|කඩේ|shop එකේ)\s+(?:විද්‍යුත් තැපැල් ලිපිනය|email එක)\s+(?:මොකක්ද|දෙන්න පු[ළල]ුවන්ද)",
    },
    "si-Latn": {
        "any": r"(?:seller|shop)\s+(?:ta|ekata)\s+(?:katha|contact)\s+karann(?:e|a)\s+kohomada",
        "phone": r"(?:seller\s+ge|shop\s+eke)\s+(?:contact|phone|telephone) number eka\s+mokakda",
        "email": r"(?:seller\s+ge|shop\s+eke)\s+email(?: address)? eka\s+mokakda",
    },
    "ta": {
        "any": r"(?:விற்பனையாளரை|இந்தக் கடையை|கடையை)\s+எப்படி(?:த்)?\s+தொடர்பு\s*கொள்(?:வது|ளலாம்)",
        "phone": r"(?:விற்பனையாளரின்|கடையின்)\s+தொலைபேசி எண்\s+என்ன",
        "email": r"(?:விற்பனையாளரின்|கடையின்)\s+மின்னஞ்சல் முகவரி\s+என்ன",
    },
}
_ASK_PATTERNS = [(locale, channel, re.compile(pattern, re.I))
                 for locale, patterns in _ASK.items() for channel, pattern in patterns.items()]
_PHONE = re.compile(r"\+?[0-9(][0-9 ()-]{6,24}")
_EMAIL = re.compile(r"[\w.!#$%&'*+/=?^`{|}~-]+@(?:[a-z0-9-]+\.)+[a-z]{2,63}", re.I)
_TEXT = {
    "en": ("Published phone", "Published email", "The seller hasn’t published a phone number.",
           "The seller hasn’t published an email address.", "The shop hasn’t published a contact phone number or email."),
    "si": ("කඩෙන් දාලා තියෙන දුරකථන අංකය", "කඩෙන් දාලා තියෙන email ලිපිනය",
           "කඩෙන් දුරකථන අංකයක් දාලා නැහැ.", "කඩෙන් email ලිපිනයක් දාලා නැහැ.",
           "කඩෙන් සම්බන්ධ වෙන්න දුරකථන අංකයක් හෝ email ලිපිනයක් දාලා නැහැ."),
    "si-Latn": ("Shop eken dala thiyena phone number eka", "Shop eken dala thiyena email eka",
                "Shop eken phone number ekak dala na.", "Shop eken email address ekak dala na.",
                "Shop eka contact karanna phone number ekak hari email ekak hari dala na."),
    "ta": ("கடை வெளியிட்ட தொலைபேசி எண்", "கடை வெளியிட்ட மின்னஞ்சல் முகவரி",
           "கடை தொலைபேசி எண்ணை வெளியிடவில்லை.", "கடை மின்னஞ்சல் முகவரியை வெளியிடவில்லை.",
           "தொடர்புகொள்ளத் தொலைபேசி எண்ணையோ மின்னஞ்சல் முகவரியையோ கடை வெளியிடவில்லை."),
}


def seller_contact_information_request(question):
    """Recognize only a request for this shop's own public contact information."""
    if len(question) > 160:
        return None
    normalized = unicodedata.normalize("NFC", question).replace("’", "'")
    question = " ".join(normalized.split()).rstrip(" .!?？")
    return next(((locale, channel) for locale, channel, rule in _ASK_PATTERNS if rule.fullmatch(question)), None)


def seller_contact_information_reply(locale, channel, public_fields):
    """Render published values only; a telephone number is not a WhatsApp promise."""
    phone_label, email_label, missing_phone, missing_email, missing_both = _TEXT.get(locale, _TEXT["en"])
    phone = public_fields.get("publicPhone")
    phone = phone.strip() if isinstance(phone, str) else ""
    phone_valid = bool(_PHONE.fullmatch(phone) and 7 <= sum(char.isdigit() for char in phone) <= 15)
    email = public_fields.get("publicEmail")
    email = email.strip() if isinstance(email, str) else ""
    email_valid = bool(len(email) <= 160 and _EMAIL.fullmatch(email))

    if channel == "phone":
        return f"{phone_label}: {phone}" if phone_valid else missing_phone
    if channel == "email":
        return f"{email_label}: {email}" if email_valid else missing_email
    lines = ([f"{phone_label}: {phone}"] if phone_valid else []) + ([f"{email_label}: {email}"] if email_valid else [])
    return "\n".join(lines) if lines else missing_both
