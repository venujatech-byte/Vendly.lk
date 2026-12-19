"""Render a successful, server-recorded checkout without a model."""

from app.services.numbers import MAX_INTEGER


_TEXT = {
    "en": {
        "placed": "Your order {reference} was placed successfully.",
        "without-reference": "Your order was placed successfully.",
        "fields": ("Items subtotal", "Delivery", "Total"),
    },
    "si": {
        "placed": "ඔබේ ඇණවුම {reference} සාර්ථකව සටහන් කළා.",
        "without-reference": "ඔබේ ඇණවුම සාර්ථකව සටහන් කළා.",
        "fields": ("භාණ්ඩවල එකතුව", "බෙදාහැරීමේ ගාස්තුව", "මුළු එකතුව"),
    },
    "si-Latn": {
        "placed": "Oyage {reference} order eka hariyata place una.",
        "without-reference": "Oyage order eka hariyata place una.",
        "fields": ("Items subtotal eka", "Delivery fee eka", "Total eka"),
    },
    "ta": {
        "placed": "உங்கள் ஆர்டர் {reference} பதிவு செய்யப்பட்டது.",
        "without-reference": "உங்கள் ஆர்டர் பதிவு செய்யப்பட்டது.",
        "fields": ("பொருட்களின் கூட்டுத்தொகை", "விநியோகக் கட்டணம்", "மொத்தம்"),
    },
}
_AMOUNTS = ("subtotalMinor", "deliveryFeeMinor", "totalAmountMinor")


def placed_order_text(order, locale):
    """Display facts from the committed response, without guessing missing totals."""
    text = _TEXT.get(locale, _TEXT["en"])
    reference = order.get("orderNumber")
    if isinstance(reference, str) and reference.strip() and reference.isprintable() and len(reference) <= 128:
        heading = text["placed"].format(reference=reference)
    else:
        heading = text["without-reference"]

    parts = [heading]
    for field, label in zip(_AMOUNTS, text["fields"]):
        value = order.get(field)
        if type(value) is int and 0 <= value <= MAX_INTEGER:
            rupees, cents = divmod(value, 100)
            parts.append(f"{label}: LKR {rupees:,}.{cents:02d}.")
    return " ".join(parts)
