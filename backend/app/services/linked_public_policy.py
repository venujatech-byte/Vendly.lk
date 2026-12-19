"""Separate unmistakably public policy from a linked conversation's order data."""

import re
import unicodedata


_PUBLIC = re.compile(
    r"\b(?:(?:public|published|posted|general|your|(?:shop|seller|store)'s)"
    r"(?: (?:public|published|general|seller|shop|store|express|same-day|delivery|refund)){0,3}"
    r" (?:policy|rules?|terms|conditions?|cut[ -]?offs?)"
    r"|(?:(?:what(?:'s| is)|when is) (?:the )?(?:same[ -]day|express) cut[ -]?off))\b"
    r"|\b(?:shop|seller) eke (?:dala|publish karala) thiyena\b"
    r"|(?:කඩේ|විකුණුම්කරු) (?:පළ |දාලා |ප්‍රකාශ )"
    r"|(?:கடை|விற்பனையாளர்) (?:வெளியிட்ட|கூறிய)"
)
_DIRECT_RECEIPT = re.compile(
    r"(?:does|is) (?:a |the )?(?:receipt (?:photo|image|picture)|(?:a )?photo of (?:a |the )?receipt)"
    r" (?:count as|proof of|equivalent to|enough for) (?:a )?refund approval[?!. ]*"
)
_DISCLAIMED_SCOPE = re.compile(
    r"(?:(?<=^)|(?<=[,.!?;]))\s*"
    r"(?:i(?:'m| am) not asking (?:about|for) (?:my (?:own )?(?:order|parcel)(?:'s)? status|a parcel update)"
    r"|not (?:for )?(?:a|an) (?:parcel|order|delivery|dispatch|refund) (?:status )?update)"
    r"(?=[,.!?;]|$)"
)
_ORDER_OR_ACTION = re.compile(
    r"\b(?:(?:my|our|this|that|current|existing|linked|specific) (?:own )?"
    r"(?:order|parcel|shipment|dispatch|refund|payment|receipt|delivery|balance|booking|return)"
    r"|track(?:ing)?|waybill|order (?:number|total|status)|refund status|dispatch status|"
    r"payment status|bank details|card number|personal address|order history|"
    r"(?:courier|shipping|delivery|express) (?:quote|invoice)|"
    r"(?:need|want|request|require|give me|send me) (?:an? |the )?(?:new |actual |exact )?quote|"
    r"(?:what(?:'s| is)|how much is) (?:the )?(?:total|balance)|"
    r"(?:book|reserve|start|approve|issue|process|cancel|edit|change|upgrade|switch|create|place|export|"
    r"download|send|verify|confirm) (?:me |my |this |that |the |an? )?"
    r"(?:order|booking|reservation|refund|return|quote|invoice|receipt|receipt amount|payment|address|"
    r"delivery|dispatch|parcel|pickup|collection|slot|appointment)|"
    r"has (?:the |a )?(?:order|refund|parcel) been)\b"
    r"|මගේ (?:ඇණවුම|order|refund|parcel|ගෙවීම)|ඇණවුම අවලංගු|අංකය එවන්න"
    r"|என் (?:ஆர்டர்|பணம்|பார்சல்)|ஆர்டர் எண்|ரத்து செய்|முன்பதிவு செய்"
    r"|\b(?:mage|mama) (?:order|refund|delivery|parcel)\b"
)


def linked_public_policy_question(message):
    """Return a bounded public question, never remove a positive order request."""
    text = " ".join(unicodedata.normalize("NFC", message).replace("’", "'").casefold().split())
    if len(text) > 300:
        return None
    # Only strip complete explicit denials. A follow-on actual request
    # still appears in the checked text and disqualifies this route.
    text = _DISCLAIMED_SCOPE.sub("", text)
    text = re.sub(r",(?=[.!?;])", "", text)
    text = re.sub(r"([.!?;])(?:[.!?;])+", r"\1", text).strip(" ,.;")
    if _ORDER_OR_ACTION.search(text):
        return None
    return text if _PUBLIC.search(text) or _DIRECT_RECEIPT.fullmatch(text) else None
