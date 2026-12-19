"""Keep explicitly labeled payment values out of model input and history."""
import re
import unicodedata


# Only a specific account-number label followed by a value is a banking
# record. A product called Power Bank, or a short public policy such as
# "bank details after order confirmation", has neither.
_ACCOUNT_LABEL = (
    r"(?:account\s+(?:number|no\.?|#)|a\s*/\s*c\s*(?:(?:number|no\.?)[ .]*|(?=[:：]))|"
    r"ගිණුම්\s*අංකය?|ගිණුමේ\s*අංකය?|கணக்கு\s*எண்|வங்கிக்\s*கணக்கு\s*எண்|"
    r"ginum(?:e|a)?\s*ankaya|ginume\s+number\s+eka)"
)
_ACCOUNT_VALUE = re.compile(
    rf"(?<!\w){_ACCOUNT_LABEL}(?:(?:\s+is|\s+eka)?\s*[:：=—–-]?\s*)"
    r"(?:[a-z]{1,3}[- ]?)?\d(?:[ .\t/\-‐‑–]{0,2}\d){4,31}(?!\d)",
    re.I,
)
_OLD_RECEIPT_AMOUNT_PROMPT = re.compile(
    r"how much did you transfer for order "
    r"#?[a-z0-9][a-z0-9_/-]{1,48}\? "
    r"enter the amount in lkr, for example 2,500\.00, or type 'skip'[.]?",
    re.I,
)


_ACCOUNT_HOLDER = re.compile(
    r"(?:^|(?<=[\n.;]))[ \t]*(?:account\s+(?:name|holder(?:\s+name)?)|"
    r"ගිණුමේ\s*නම|கணக்கு\s*(?:பெயர்|உரிமையாளர்))[ \t]*[:：=][ \t]*\S",
    re.I,
)
_REFERENCE_LABEL = (
    r"(?:(?:payment|(?:bank\s+)?transfer|transaction|receipt|bank\s+slip)\s+"
    r"(?:ref(?:erence)?(?:\s+(?:id|code|no\.?|number))?|id|no\.?|number|#)"
    r"|ගෙවීම්\s*යොමුව|රිසිට්\s*අංකය?|(?:கட்டண|பரிவர்த்தனை)\s*குறிப்பு|ரசீது\s*எண்)"
)
_PAYMENT_REFERENCE = re.compile(
    rf"(?<!\w)(?:{_REFERENCE_LABEL}(?:[ \t]+(?:is|eka)\b)?(?:[ \t]*[:：=][ \t]*|[ \t]+)"
    r"|(?:receipt|bank\s+slip)[ \t]*[:：=][ \t]*)"
    r"([a-z0-9][a-z0-9_/-]{2,47})(?![a-z0-9_/-])", re.I,
)


def _normalize(text):
    return unicodedata.normalize("NFC", text).replace("’", "'").replace("‘", "'")


def _has_private_payment_value(text):
    if _ACCOUNT_VALUE.search(text) or _ACCOUNT_HOLDER.search(text):
        return True
    # A question about a reference is public. Require an ID-shaped value
    # after the explicit label, not ordinary prose such as "is required".
    return any(
        any(char.isdigit() for char in value)
        or (value.isupper() and len(value) >= 5 and any(char in "_/-" for char in value))
        for value in _PAYMENT_REFERENCE.findall(text)
    )


def has_private_payment_value(text):
    """Recognize labeled bank fields or payment identifiers, not general payment talk."""
    return isinstance(text, str) and _has_private_payment_value(_normalize(text))


def is_legacy_private_payment_text(text):
    """Inspect the stored copy, not a bank record, and never edit the original."""
    if not isinstance(text, str):
        return False
    normalized = _normalize(text)
    return bool(_has_private_payment_value(normalized)
                or _OLD_RECEIPT_AMOUNT_PROMPT.fullmatch(" ".join(normalized.split())))
