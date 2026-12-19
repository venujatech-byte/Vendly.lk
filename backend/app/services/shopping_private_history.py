"""Conservative read-time screening for old private payment messages."""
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


def is_legacy_private_payment_text(text):
    """Inspect the stored copy, not a bank record, and never edit the original."""
    if not isinstance(text, str):
        return False
    normalized = unicodedata.normalize("NFC", text).replace("’", "'").replace("‘", "'")
    return bool(_ACCOUNT_VALUE.search(normalized)
                or _OLD_RECEIPT_AMOUNT_PROMPT.fullmatch(" ".join(normalized.split())))
