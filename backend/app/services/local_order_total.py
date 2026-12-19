"""Recognize a whole linked-order total question and show the recorded amount."""
import re
import unicodedata


_REF = r"(?:vd|vwb)[- ]?\d{3,9}"
_EN_ORDER = rf"(?:{_REF}|(?:my|this|the) order(?: {_REF})?|order {_REF})"
_EN_WHAT = r"(?:what is|what was|what's)"
_EN_TOTAL = (
    rf"{_EN_WHAT} (?:my|this|the) order(?:'s)? (?:(?:recorded|current|full) )?total(?: amount)?"
    rf"|{_EN_WHAT} (?:the )?(?:(?:recorded|current|full) )?(?:order )?total(?: amount)? (?:for|of|on) {_EN_ORDER}"
    rf"|how much (?:is|was) {_EN_ORDER} in total"
)
_SI_ORDER = rf"(?:(?:මගේ|මේ|මෙම|{_REF}) )?(?:ඇණවුමේ|ඇනවුමේ|ඕඩර් එකේ|order එකේ)"
_SI_TOTAL = r"(?:මුළු මුදල|මුළු එකතුව|සම්පූර්ණ මුදල|එකතුව|total එක)"
_SI_WHAT = r"(?:කීයද|කීයක්ද|කොච්චරද|මොකක්ද)"
_SL_ORDER = rf"(?:(?:mage|me|{_REF}) )?order ek(?:a|e)"
_SL_TOTAL = r"(?:(?:(?:full|mulu) )?total eka|mulu mudala|sampurna mudala)"
_SL_WHAT = r"(?:kiya ?da|keeya ?da|kiyak ?da|kochchara ?da|mokak ?da)"
_TA_ORDER = rf"(?:(?:என்|எனது|இந்த|{_REF}) )?(?:ஆர்டரின்|ஆர்டரில்|ஆர்டர்)"
_TA_TOTAL = r"(?:மொத்த(?:த்)? தொகை|மொத்தம்|முழுத் தொகை)"
_TA_WHAT = r"(?:எவ்வளவு|என்ன)"

# Exact full questions only. Allow simple explicit exclusions like “not the
# deposit”, never mixed prompts to report a balance, refund or payment action.
_QUESTIONS = {
    "en": (
        rf"(?:{_EN_TOTAL})(?:,? not (?:the )?(?:deposit|advance|remaining balance|balance))?",
        rf"(?:{_EN_TOTAL}) (?:before (?:it|the order) was (?:changed|edited|updated)|when i first placed it)"
        rf"|{_EN_WHAT} (?:my|this|the) (?:original|initial) order total(?: amount)?"
        rf"|{_EN_WHAT} (?:my|this|the) order(?:'s)? (?:original|initial) total(?: amount)?"
        rf"|{_EN_WHAT} (?:the )?(?:original|initial) (?:order )?total(?: amount)? (?:for|of|on) {_EN_ORDER}",
    ),
    "si": (
        rf"{_SI_ORDER} (?:(?:දැනට|සටහන් වෙලා තියෙන) )?{_SI_TOTAL} {_SI_WHAT}"
        r"(?:,? (?:අත්තිකාරම|ඉතිරි මුදල|balance එක) (?:නෙවෙයි|නොවේ))?",
        rf"{_SI_ORDER} (?:මුල්|ආරම්භක) (?:{_SI_TOTAL}|මුදල) {_SI_WHAT}",
    ),
    "si-Latn": (
        rf"{_SL_ORDER} (?:(?:dan|danata|record eke thiyena) )?{_SL_TOTAL} {_SL_WHAT}"
        r"(?:,? (?:deposit eka|advance eka|balance eka|ithuru mudala) (?:nemei|neme))?",
        rf"{_SL_ORDER} (?:original|initial|mul) {_SL_TOTAL} {_SL_WHAT}",
    ),
    "ta": (
        rf"{_TA_ORDER} (?:(?:தற்போதைய|பதிவு செய்யப்பட்ட) )?{_TA_TOTAL} {_TA_WHAT}"
        r"(?:,? (?:முன்பணம்|மீதித் தொகை) அல்ல)?",
        rf"{_TA_ORDER} (?:அசல்|முதலில் பதிவான) {_TA_TOTAL} {_TA_WHAT}",
    ),
}
_QUESTIONS = [(locale, re.compile(current, re.I), re.compile(historical, re.I))
              for locale, (current, historical) in _QUESTIONS.items()]


def linked_order_total_request(text):
    """Return (locale, asks_for_historical_total) for a whole read-only question."""
    if len(text) > 165:
        return None
    normalized = unicodedata.normalize("NFC", text).replace("’", "'")
    question = " ".join(normalized.split()).rstrip(" .!?？")
    for locale, current, historical in _QUESTIONS:
        if current.fullmatch(question):
            return locale, False
        if historical.fullmatch(question):
            return locale, True
    return None


# A denomination is only interpreted as a terminal qualifier to an already
# whole linked-total question. Do not strip arbitrary final words or handle rates.
_LOCAL_UNIT = r"(?:LKR|Sri Lankan rupees?)"
_OTHER_UNIT = (
    r"(?:USD|EUR|GBP|INR|AUD|CAD|SGD|JPY|AED|CNY|NZD|CHF|MYR|THB|SAR|QAR|KWD|"
    r"BDT|PKR|NPR|MVR|IDR|HKD|KRW|ZAR|MXN|BRL|RUB|XOF|XXX|"
    r"US\s*\$|\$|€|£|(?:(?:US|U\.S\.|United States|American|Australian|Canadian|Singapore|"
    r"New Zealand|NZ|Hong Kong) )?dollars?|euros?|British pounds?|pounds? sterling|"
    r"(?:Indian|Pakistani|Nepalese) rupees?|rupees?|(?:Japanese )?yen|(?:Chinese )?yuan|"
    r"(?:UAE )?dirhams?|Swiss francs?|Mexican pesos?|Saudi riyals?|(?:a )?(?:foreign|international) currency|another currency)"
)
_LKR_TAIL = (
    rf"(?:(?:in|denominated in) {_LOCAL_UNIT}"
    rf"|{_LOCAL_UNIT}\s*(?:වලින්|walin|[-–]?\s*(?:இல்|ல்))"
    r"|(?:ශ්‍රී ලංකා|ලංකා) රුපියල්\s*වලින්|(?:lanka|sri lanka) rupiyal walin|இலங்கை ரூபாயில்)"
)
_OTHER_TAIL = (
    rf"(?:(?:in|denominated in) {_OTHER_UNIT}"
    rf"|{_OTHER_UNIT}\s*(?:වලින්|walin|[-–]?\s*(?:இல்|ல்))"
    r"|(?:(?:ඇමරිකානු|අමෙරිකානු) )?ඩොලර්\s*වලින්|යුරෝ\s*වලින්|විදේශ මුදල්\s*වලින්|විදේශ මුදලකින්"
    r"|(?:அமெரிக்க )?(?:டாலரில்|டாலர்களில்)|இந்திய ரூபாயில்|யூரோவில்|வெளிநாட்டு நாணயத்தில்)"
)
_QUALIFIER = rf"(?P<base>.+?),? (?:(?P<lkr>{_LKR_TAIL})|{_OTHER_TAIL})"
_FINAL_CURRENCY = re.compile(_QUALIFIER, re.I)
# In these three registers the question word can naturally follow the last
# qualifier, e.g. “order eke total eka LKR walin kiyada?”.
_BEFORE_QUESTION_WORD = re.compile(rf"{_QUALIFIER} (?P<ask>{_SI_WHAT}|{_SL_WHAT}|{_TA_WHAT})", re.I)


def linked_order_total_reply_request(text, *, allow_unqualified=True):
    """Return (locale, historical, requested_currency_supported), or None."""
    if allow_unqualified and (parsed := linked_order_total_request(text)):
        return (*parsed, True)
    if len(text) > 185:
        return None
    normalized = unicodedata.normalize("NFC", text).replace("’", "'")
    question = " ".join(normalized.split()).rstrip(" .!?？")
    for pattern in (_FINAL_CURRENCY, _BEFORE_QUESTION_WORD):
        match = pattern.fullmatch(question)
        if match:
            base = match["base"] if pattern is _FINAL_CURRENCY else f"{match['base']} {match['ask']}"
            if parsed := linked_order_total_request(base):
                return (*parsed, match["lkr"] is not None)
    return None


_UNSUPPORTED_CURRENCY = {
    "en": "I can’t quote the order total in that currency or convert it.",
    "si": "ඉල්ලපු මුදල් ඒකකයෙන් ඇණවුමේ එකතුව කියන්නවත්, ඒකට පරිවර්තනය කරන්නවත් බැහැ.",
    "si-Latn": "Oya ahapu currency eken order total eka kiyanna hari convert karanna hari ba.",
    "ta": "நீங்கள் கேட்ட நாணயத்தில் ஆர்டரின் மொத்தத்தைச் சொல்லவோ, நாணய மாற்றம் செய்யவோ முடியாது.",
}


_TEXT = {
    "en": (
        "I can only check the total for an order linked to this chat.",
        "I can’t confirm the total from this order’s record.",
        "I can’t confirm the original total from this order’s record.",
        "Recorded order total: {amount}.",
        "Current recorded total: {amount}.",
    ),
    "si": (
        "මේ කතාබහට සම්බන්ධ ඇණවුමක එකතුව විතරයි බලන්න පුළුවන්.",
        "මේ ඇණවුමේ එකතුව වාර්තාවෙන් තහවුරු කරන්න බැහැ.",
        "මේ ඇණවුමේ මුල් එකතුව වාර්තාවෙන් තහවුරු කරන්න බැහැ.",
        "ඇණවුමේ සටහන් වෙලා තියෙන එකතුව: {amount}.",
        "දැනට සටහන් වෙලා තියෙන එකතුව: {amount}.",
    ),
    "si-Latn": (
        "Me chat ekata link una order ekaka total eka witharai balanna puluwan.",
        "Me order eke total eka record eken thahawuru karanna ba.",
        "Me order eke original total eka record eken thahawuru karanna ba.",
        "Order eke record karapu total eka: {amount}.",
        "Dan record eke thiyena total eka: {amount}.",
    ),
    "ta": (
        "இந்த உரையாடலுடன் இணைக்கப்பட்ட ஆர்டரின் மொத்தத்தை மட்டுமே பார்க்க முடியும்.",
        "இந்த ஆர்டரின் மொத்தத்தைப் பதிவிலிருந்து உறுதிசெய்ய முடியவில்லை.",
        "இந்த ஆர்டரின் அசல் மொத்தத்தைப் பதிவிலிருந்து உறுதிசெய்ய முடியவில்லை.",
        "ஆர்டரில் பதிவான மொத்தம்: {amount}.",
        "தற்போது பதிவாகியுள்ள மொத்தம்: {amount}.",
    ),
}


def recorded_order_amounts_are_lkr(order, seller_currency):
    """Use the established LKR defaults only when no explicit record conflicts."""
    if order.get("currency", "LKR") != "LKR":
        return False
    # Resolve the single projected seller field only for a supported amount
    # that is about to be rendered, never for status/verification-only replies.
    current = seller_currency() if callable(seller_currency) else seller_currency
    return current == "LKR"


def recorded_order_total_text(order, locale, *, seller_currency, historical=False, currency_supported=True):
    missing, unknown, original_unknown, recorded, current = _TEXT.get(locale, _TEXT["en"])
    if not isinstance(order, dict) or not order:
        return missing
    if not currency_supported:
        return _UNSUPPORTED_CURRENCY.get(locale, _UNSUPPORTED_CURRENCY["en"])
    minor = order.get("totalAmountMinor")
    # Order creation and item merge persist the LKR total in integer minor
    # units. Don't reinterpret an explicitly conflicting legacy currency.
    if type(minor) is not int or minor < 0 or not recorded_order_amounts_are_lkr(order, seller_currency):
        return original_unknown if historical else unknown
    rupees, cents = divmod(minor, 100)
    amount = f"LKR {rupees:,}.{cents:02d}"
    if historical:
        # The order's total is overwritten after an item merge, not versioned.
        return f"{original_unknown} {current.format(amount=amount)}"
    return recorded.format(amount=amount)
