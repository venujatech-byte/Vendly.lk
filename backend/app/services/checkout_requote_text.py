"""Local shopper text for an unaccepted, transaction-calculated quote."""

_COPY = {
    "en": (
        "Your checkout amounts changed. Please review them before confirming.",
        ("Items", "Delivery", "Courier", "Total"),
        "Reply 'confirm order' to submit, or 'change order' to edit.",
    ),
    "si": (
        "ඇණවුමේ මුදල් ගණන් වෙනස් වුණා. තහවුරු කරන්න කලින් අලුත් ගණන් බලන්න.",
        ("භාණ්ඩ", "බෙදාහැරීම", "කුරියර් සේවාව", "මුළු මුදල"),
        "ඇණවුම යවන්න 'තහවුරු කරන්න' කියලා එවන්න. විස්තර වෙනස් කරන්න 'change order' කියලා එවන්න.",
    ),
    "si-Latn": (
        "Order eke ganan wenas una. Confirm karanna kalin aluth ganan balanna.",
        ("Items", "Delivery", "Courier", "Total"),
        "Order eka yawanna 'confirm order' kiyala ewanna. Wenas karanna 'change order' kiyala ewanna.",
    ),
    "ta": (
        "ஆர்டருக்கான கட்டண விவரங்கள் மாறியுள்ளன. உறுதிப்படுத்தும் முன் புதிய தொகைகளைச் சரிபார்க்கவும்.",
        ("பொருட்கள்", "டெலிவரி", "கூரியர்", "மொத்தம்"),
        "ஆர்டரைச் சமர்ப்பிக்க 'உறுதிப்படுத்து' என்று பதிலளிக்கவும். விவரங்களை மாற்ற 'change order' என்று பதிலளிக்கவும்.",
    ),
}


def _minor_text(amount_minor: int) -> str:
    rupees, cents = divmod(amount_minor, 100)
    return f"LKR {rupees:,}.{cents:02d}"


_DELIVERY_REVIEW = {
    "en": "Please review this delivery option and total before confirming.",
    "si": "තහවුරු කරන්න කලින් මේ බෙදාහැරීමේ විකල්පය සහ මුළු මුදල බලන්න.",
    "si-Latn": "Confirm karanna kalin me delivery option eka saha total eka balanna.",
    "ta": "உறுதிப்படுத்தும் முன் இந்த டெலிவரி விருப்பத்தையும் மொத்தத் தொகையையும் சரிபார்க்கவும்.",
}


def checkout_requote_text(subtotal_minor: int, delivery_minor: int, locale: str, *,
                          courier_name: str = "", amounts_changed: bool = True) -> str:
    """Show the new server quote without indicating that an order was placed."""
    introduction, (items, delivery, courier, total), instructions = _COPY.get(locale, _COPY["en"])
    lines = [
        introduction if amounts_changed else _DELIVERY_REVIEW.get(locale, _DELIVERY_REVIEW["en"]),
        f"{items}: {_minor_text(subtotal_minor)}",
        f"{delivery}: {_minor_text(delivery_minor)}",
    ]
    if courier_name:
        lines.append(f"{courier}: {courier_name}")
    lines.extend((f"{total}: {_minor_text(subtotal_minor + delivery_minor)}", "", instructions))
    return "\n".join(lines)
