"""Local replies from an already authorized order, without model localization."""

import re


_STATUS_REQUEST = re.compile(
    r"\b(?:order\s+(?:status|info(?:rmation)?|details)|(?:track|where(?:'s| is))\s+(?:my|this|the)\s+order|"
    r"(?:status|tracking|waybill)\s+(?:for|of|on)\s+(?:my|this|the)\s+order|(?:tracking|waybill)\s+number|"
    r"(?:my|this|the)\s+order\b[^.!?\n]{0,52}\b(?:ship(?:ped|ping)?|dispatch(?:ed)?|pack(?:ed)?|"
    r"deliver(?:ed|y)?|arriv(?:e|ed|ing)|confirm(?:ed)?|cancell?ed)|"
    r"(?:mage\s+)?order\s+eka\b[^.!?\n]{0,34}\b(?:status|koheda|kohomada|ship|dispatch|deliver))\b"
    r"|(?:ඇණවුම|ඕඩර්|order)[^.!?\n]{0,42}(?:තත්ත්වය|කොහෙද|කොහේද|එවලා|බෙදාහැර|තහවුරු)"
    r"|(?:ஆர்டர|ஆணை|order)[^.!?\n]{0,48}(?:நிலை|எங்கே|அனுப்ப|வந்ததா|உறுதிசெய்)",
    re.I,
)
_BARE_STATUS = {"status", "order status", "tracking", "waybill", "track order", "තත්ත්වය", "நிலை"}
_NAMED_STATUS = re.compile(r"\b(?:status|tracking|waybill|dispatch(?:ed)?|ship(?:ped)?|deliver(?:ed)?)\b|තත්ත්වය|நிலை", re.I)
_NEGATED_CHANGE = re.compile(
    r"\b(?:(?:do not|don't|never)\s+(?:change|edit|update)|change\s+karanna\s+epa)\b", re.I,
)
_EXCLUDED_PREFIX = re.compile(r"(?:^|[.!?,;]|\b(?:and|but))\s*not(?:\s+(?:order|for))?\s*$", re.I)
_EXCLUDED_SUFFIX = re.compile(r"^\s*(?:එක\s+ගැන\s+අහන්නේ\s+(?:නෑ|නැහැ)|(?:eka\s+)?gana\s+ahanne\s+na\b)", re.I)
_CHANGE_REQUEST = re.compile(r"\b(?:change|edit|modify|update|correct|replace|cancel)\b", re.I)
_SINGLISH = re.compile(r"\b(?:mage\s+order|order\s+eka|koheda|kohomada|thaththwaya)\b", re.I)
_ENGLISH_QUESTION = re.compile(r"^(?:where|what|when|has|is|can|please|track|check)\b", re.I)
_LIVE_STATES = {"confirmed", "packed", "shipped", "delivered"}

_TEXT = {
    "en": {
        "verify-initial": "I can check order{reference} for you. Which mobile number was used to place it?",
        "verify-retry": "I could not match that to order{reference}. Please send the mobile number used to place it.",
        "verify-exhausted": "I could not verify that order. Please contact the seller directly so they can check it for you.",
        "order": "Your order {reference}", "unlabelled": "Your order",
        "needs-confirmation": "{order} is awaiting confirmation from the seller.",
        "confirmed": "{order} is currently confirmed.",
        "packed": "{order} has been packed.",
        "shipped": "{order} has been dispatched.",
        "delivered": "{order} is marked as delivered.",
        "returned": "{order} is marked as returned.",
        "cancelled": "{order} is cancelled.",
        "unknown": "{order}: I can’t confirm the status from the saved record.",
        "conflict": "The saved information for {order} is inconsistent, so I can’t confirm its current status.",
        "multiple": "Please ask about one linked order at a time.",
        "total": "Order total: {amount}.", "courier": "Courier: {name}.", "waybill": "Waybill number: {reference}.",
        "estimate-one": "The courier’s recorded estimate is about {days} working day from dispatch.",
        "estimate-many": "The courier’s recorded estimate is about {days} working days from dispatch.",
    },
    "si": {
        "verify-initial": "ඇණවුම{reference} බලන්න, ඒක දාද්දී දුන්නු ජංගම දුරකථන අංකය එවන්න.",
        "verify-retry": "ඇණවුම{reference} තහවුරු කරගන්න බැරි වුණා. ඒක දාද්දී දුන්නු ජංගම දුරකථන අංකය එවන්න.",
        "verify-exhausted": "ඒ ඇණවුම තහවුරු කරගන්න බැරි වුණා. පරීක්ෂා කරගන්න කඩෙන් කෙළින්ම අහන්න.",
        "order": "ඔබේ {reference} ඇණවුම", "unlabelled": "ඔබේ ඇණවුම",
        "needs-confirmation": "{order} විකුණුම්කරු තවම තහවුරු කරලා නැහැ.",
        "confirmed": "{order} විකුණුම්කරු තහවුරු කරලා තියෙනවා.",
        "packed": "{order} ඇසුරුම් කරලා තියෙනවා.",
        "shipped": "{order} යවලා තියෙනවා.",
        "delivered": "{order} ලබා දී ඇති බව සටහන් වෙලා තියෙනවා.",
        "returned": "{order} ආපසු භාර ගත් බව සටහන් වෙලා තියෙනවා.",
        "cancelled": "{order} අවලංගු කරලා තියෙනවා.",
        "unknown": "{order} දැන් තියෙන තත්ත්වය සටහනෙන් තහවුරු කරන්න බැහැ.",
        "conflict": "{order} ගැන සටහන් ගැළපෙන්නේ නැහැ. දැන් තත්ත්වය තහවුරු කරන්න බැහැ.",
        "multiple": "එක වතාවකට මේ කතාබහට සම්බන්ධ එක ඇණවුමක් ගැන අහන්න.",
        "total": "ඇණවුමේ එකතුව: {amount}.", "courier": "කුරියර් සේවාව: {name}.", "waybill": "වේබිල් අංකය: {reference}.",
        "estimate-one": "යැවීමෙන් පසු වැඩ කරන දවසක් පමණ ගත වන බව කුරියර් සටහනේ සඳහන්.",
        "estimate-many": "යැවීමෙන් පසු වැඩ කරන දවස් {days}ක් පමණ ගත වන බව කුරියර් සටහනේ සඳහන්.",
    },
    "si-Latn": {
        "verify-initial": "Order eka{reference} balanna, eka daddi dunna mobile number eka ewanna.",
        "verify-retry": "Order eka{reference} thahawuru karaganna bari una. Eka daddi dunna mobile number eka ewanna.",
        "verify-exhausted": "E order eka thahawuru karaganna bari una. Seller ta kelinma kathaa karala balanna.",
        "order": "Oyage {reference} order eka", "unlabelled": "Oyage order eka",
        "needs-confirmation": "{order} seller thama confirm karala na.",
        "confirmed": "{order} seller confirm karala thiyenawa.",
        "packed": "{order} pack karala thiyenawa.",
        "shipped": "{order} dispatched kiyala record eke thiyenawa.",
        "delivered": "{order} deliver karala kiyala record eke thiyenawa.",
        "returned": "{order} return wela kiyala record eke thiyenawa.",
        "cancelled": "{order} cancel karala thiyenawa.",
        "unknown": "{order} dan mona status ekeda kiyala record eken thahawuru karanna ba.",
        "conflict": "{order} gana records galapenne na. Dan status eka thahawuru karanna ba.",
        "multiple": "Ekama welawata me chat ekata link una eka order ekak gana ahanna.",
        "total": "Order eke total eka: {amount}.", "courier": "Courier: {name}.", "waybill": "Waybill number eka: {reference}.",
        "estimate-one": "Courier record eke estimate eka dispatch karata passe working day {days}k wage.",
        "estimate-many": "Courier record eke estimate eka dispatch karata passe working days {days}k wage.",
    },
    "ta": {
        "verify-initial": "ஆர்டரை{reference} பார்க்க, அதைச் செய்தபோது கொடுத்த மொபைல் எண்ணை அனுப்புங்கள்.",
        "verify-retry": "ஆர்டரை{reference} உறுதிப்படுத்த முடியவில்லை. அதைச் செய்தபோது கொடுத்த மொபைல் எண்ணை அனுப்புங்கள்.",
        "verify-exhausted": "அந்த ஆர்டரை உறுதிப்படுத்த முடியவில்லை. சரிபார்க்க விற்பனையாளரை நேரடியாகத் தொடர்புகொள்ளுங்கள்.",
        "order": "உங்கள் ஆர்டர் {reference}", "unlabelled": "உங்கள் ஆர்டர்",
        "needs-confirmation": "{order} விற்பனையாளரின் உறுதிப்படுத்தலுக்காகக் காத்திருக்கிறது.",
        "confirmed": "{order} விற்பனையாளரால் உறுதிசெய்யப்பட்டுள்ளது.",
        "packed": "{order} பொதி செய்யப்பட்டுள்ளது.",
        "shipped": "{order} அனுப்பப்பட்டுள்ளது.",
        "delivered": "{order} வழங்கப்பட்டதாகப் பதிவாகியுள்ளது.",
        "returned": "{order} திருப்பி அனுப்பப்பட்டதாகப் பதிவாகியுள்ளது.",
        "cancelled": "{order} ரத்துசெய்யப்பட்டுள்ளது.",
        "unknown": "{order}: தற்போதைய நிலையைப் பதிவிலிருந்து உறுதிசெய்ய முடியவில்லை.",
        "conflict": "{order}: பதிவில் விவரங்கள் முரண்படுகின்றன. தற்போதைய நிலையை உறுதிசெய்ய முடியவில்லை.",
        "multiple": "இந்த உரையாடலுடன் இணைக்கப்பட்ட ஒரு ஆர்டரைப் பற்றி மட்டும் கேளுங்கள்.",
        "total": "ஆர்டரின் மொத்தம்: {amount}.", "courier": "கூரியர்: {name}.", "waybill": "Waybill எண்: {reference}.",
        "estimate-one": "கூரியர் பதிவின் மதிப்பீடு: அனுப்பியதிலிருந்து சுமார் {days} வேலை நாள்.",
        "estimate-many": "கூரியர் பதிவின் மதிப்பீடு: அனுப்பியதிலிருந்து சுமார் {days} வேலை நாட்கள்.",
    },
}
_KNOWN_STATES = _LIVE_STATES | {"needs-confirmation", "returned", "cancelled"}


def is_linked_status_question(text, *, named=False):
    """Only a read-shaped utterance, not an order edit or cancellation command."""
    normalized = text.replace("’", "'").strip().rstrip(".?!？").casefold()
    if _CHANGE_REQUEST.search(_NEGATED_CHANGE.sub("", normalized)):
        return False
    return bool(normalized in _BARE_STATUS or _STATUS_REQUEST.search(normalized)
                or (named and _NAMED_STATUS.search(normalized)))


def status_reference_excluded(text, start, end):
    """Honor an explicit narrow exclusion without granting access to another ID."""
    return bool(_EXCLUDED_PREFIX.search(text[:start]) or _EXCLUDED_SUFFIX.match(text[end:]))


def order_status_locale(text="", *, stored="en", preferred=None):
    if preferred in _TEXT:
        return preferred
    if re.search(r"[\u0b80-\u0bff]", text):
        return "ta"
    if re.search(r"[\u0d80-\u0dff]", text):
        return "si"
    if _SINGLISH.search(text):
        return "si-Latn"
    if _ENGLISH_QUESTION.search(text):
        return "en"
    return stored if stored in _TEXT else "en"


def order_verification_text(kind, locale, reference=""):
    """Render verification guidance without sending any reference to a translator."""
    text = _TEXT.get(locale, _TEXT["en"])
    suffix = (f" {reference}" if text is _TEXT["en"] else f" ({reference})") if reference else ""
    return text[f"verify-{kind}"].format(reference=suffix)


def _saved_label(value):
    # Nothing customer-entered or inferred: print a stored single-line label
    # verbatim, or omit a corrupt/missing field without trying to repair it.
    if isinstance(value, str) and value.strip() and len(value) <= 128 and value.isprintable():
        return value
    return ""


def recorded_order_status_text(order, locale, *, multiple=False):
    text = _TEXT.get(locale, _TEXT["en"])
    if multiple:
        return text["multiple"]
    order = order if isinstance(order, dict) else {}
    reference = _saved_label(order.get("orderNumber"))
    label = text["order"].format(reference=reference) if reference else text["unlabelled"]
    status = order.get("fulfilmentStatus")
    if status == "dispatched":  # legacy recorded wording, equivalent to shipped
        status = "shipped"
    if not isinstance(status, str) or status not in _KNOWN_STATES:
        status = "unknown"
    elif status in _LIVE_STATES and order.get("paymentStatus") == "pending-payment":
        # The order service refuses seller confirmation while a bank transfer
        # is pending. Do not assert approval if a stored legacy record conflicts.
        status = "conflict"

    parts = [text[status].format(order=label)]
    total = order.get("totalAmountMinor")
    if type(total) is int and total >= 0:
        rupees, cents = divmod(total, 100)
        parts.append(text["total"].format(amount=f"LKR {rupees:,}.{cents:02d}"))
    courier_snapshot = order.get("courierSnapshot")
    courier = _saved_label(courier_snapshot.get("name")) if isinstance(courier_snapshot, dict) else ""
    if courier:
        parts.append(text["courier"].format(name=courier))
    waybill = _saved_label(order.get("waybillNumber"))
    if waybill:
        parts.append(text["waybill"].format(reference=waybill))
    # The order's saved courier estimate is relative to dispatch, not a live
    # arrival date; never show it before dispatch or after the order closed.
    days = courier_snapshot.get("averageDeliveryDays") if isinstance(courier_snapshot, dict) else None
    if status == "shipped" and type(days) is int and 0 < days <= 365:
        parts.append(text["estimate-one" if days == 1 else "estimate-many"].format(days=days))
    return " ".join(parts)
