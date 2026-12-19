"""Read the stored status for a waybill already linked to the buyer's chat."""
import re
import unicodedata

from google.api_core.exceptions import GoogleAPICallError, RetryError

from app.services.local_order_status import recorded_order_status_text


# Courier-generated references have a seller-configured prefix and a numeric
# suffix. Keep the supplied separator and digits, including leading zeroes.
_CODE = r"(?P<code>[\w][\w _-]{0,39}-[0-9]{1,19})"
_REQUEST = {
    "en": [
        rf"(?:what is|what's) (?:the )?(?:(?:current|dispatch|delivery|shipment|tracking) )?status "
        rf"(?:for|of|on) (?:the |my )?waybill {_CODE}",
        rf"(?:please )?(?:track|check (?:the )?(?:current )?status (?:for|of)) (?:the |my )?waybill {_CODE}",
        rf"(?:has|was) (?:the )?parcel (?:for|on) waybill {_CODE} (?:been )?(?:dispatched|shipped|delivered)",
    ],
    "si": [
        rf"{_CODE} (?:වේබිල්|waybill) අංකයට (?:අදාළ )?(?:පාර්සලය|ඇණවුම) "
        r"(?:යවලාද|භාර දීලාද|ලැබිලාද|තත්ත්වය මොකක්ද)",
        rf"(?:වේබිල්|waybill) අංකය {_CODE} (?:පාර්සලයේ|ඇණවුමේ) තත්ත්වය මොකක්ද",
    ],
    "si-Latn": [
        rf"{_CODE} waybill eke (?:(?:parcel|order) eka )?"
        r"(?:dispatch kala ?da|ship una ?da|deliver kala ?da|status eka (?:mokak ?da|kiyanna))",
        rf"waybill {_CODE} eke (?:dan )?status eka (?:mokak ?da|kiyanna)",
    ],
    "ta": [
        rf"{_CODE} (?:வேபில்|waybill) எண்ணுக்கான (?:பார்சல்|ஆர்டர்) "
        r"(?:அனுப்பப்பட்டதா|வழங்கப்பட்டதா|நிலை என்ன)",
        rf"(?:வேபில்|waybill) எண் {_CODE} (?:பார்சலின்|ஆர்டரின்) நிலை என்ன",
    ],
}
_REQUESTS = [(locale, re.compile(pattern, re.I)) for locale, patterns in _REQUEST.items() for pattern in patterns]
_LINKED_LIMIT = 100
_FIELDS = ("waybillNumber", "fulfilmentStatus", "paymentStatus")
_UNKNOWN = {
    "en": "I can’t confirm the status for that waybill from the orders linked to this chat.",
    "si": "මේ කතාබහට සම්බන්ධ ඇණවුම්වලින් ඒ වේබිල් අංකයේ තත්ත්වය තහවුරු කරන්න බැහැ.",
    "si-Latn": "Me chat ekata link una orders walin e waybill eke status eka thahawuru karanna ba.",
    "ta": "இந்த உரையாடலுடன் இணைக்கப்பட்ட ஆர்டர்களிலிருந்து அந்த வேபில் எண்ணின் நிலையை உறுதிசெய்ய முடியவில்லை.",
}


def linked_waybill_status_request(message):
    """Recognize only a whole status question supplying one waybill code."""
    if len(message) > 175:
        return None
    text = unicodedata.normalize("NFC", message).replace("’", "'").strip(" .!?？")
    for locale, pattern in _REQUESTS:
        if match := pattern.fullmatch(text):
            return locale, match["code"]
    return None


def _waybill_status_fields(database, session, code):
    # The typed code is never a document ID or a query filter. Match only
    # against projected existing links, including an older authorized order.
    history = session.get("orderIds") or []
    if not isinstance(history, list):
        return None
    linked = list(dict.fromkeys(
        order_id for order_id in (session.get("orderId"), *history)
        if isinstance(order_id, str) and 0 < len(order_id) <= 512 and "/" not in order_id
    ))
    if not linked or len(linked) > _LINKED_LIMIT:
        return None
    orders = database.collection("businesses").document(session["businessId"]).collection("orders")
    references = [orders.document(order_id) for order_id in linked]
    found = None
    key = code.casefold()  # exact canonical reference, ignoring letter case only
    try:
        for snapshot in database.get_all(references, field_paths=_FIELDS):
            if not snapshot.exists:
                continue
            record = snapshot.to_dict() or {}
            saved = record.get("waybillNumber")
            if not isinstance(saved, str) or unicodedata.normalize("NFC", saved).casefold() != key:
                continue
            if found is not None:
                return None  # Two linked records share the reference; don't pick one.
            found = {field: record.get(field) for field in _FIELDS if field != "waybillNumber"}
    except (GoogleAPICallError, RetryError):
        return None
    return found


def linked_waybill_status_text(database, session, code, locale):
    record = _waybill_status_fields(database, session, code)
    if record is None:
        return _UNKNOWN.get(locale, _UNKNOWN["en"])
    # The projection cannot render amounts, addresses, references, courier
    # tracking links, or a promised/estimated arrival time.
    return recorded_order_status_text(record, locale)
