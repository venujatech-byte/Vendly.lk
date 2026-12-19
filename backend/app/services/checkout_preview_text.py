"""The private, pre-confirmation checkout preview, rendered locally."""

_COPY = {
    "en": {
        "intro": "Please confirm your order",
        "labels": ("Customer", "Delivery address", "Note", "Items", "Total", "Payment"),
        "delivery": ("Delivery to {district}", "Delivery to {district} by {courier}"),
        "payment": {
            "cod": "cash on delivery.",
            "bank-full": "full bank transfer. Bank details are only shared after confirmation. The seller waits for payment.",
            "bank-half": "part bank transfer. Bank details are only shared after confirmation. Pay the balance on delivery.",
        },
        "next": "Reply 'confirm order' to submit, or 'change order' to edit the details.",
    },
    "si": {
        "intro": "කරුණාකර ඇණවුම තහවුරු කරන්න",
        "labels": ("පාරිභෝගිකයා", "බෙදාහැරීමේ ලිපිනය", "සටහන", "භාණ්ඩ", "මුළු මුදල", "ගෙවීම"),
        "delivery": ("{district} වෙත බෙදාහැරීම", "{courier} හරහා {district} වෙත බෙදාහැරීම"),
        "payment": {
            "cod": "බඩු ලැබුණාම ගෙවන්න.",
            "bank-full": "සම්පූර්ණ මුදල bank transfer කරන්න. බැංකු විස්තර ලැබෙන්නේ තහවුරු කළාට පස්සේ. කඩෙන් ගෙවීම ලැබෙනකම් ඉන්නවා.",
            "bank-half": "මුදලෙන් කොටසක් bank transfer කරන්න. බැංකු විස්තර ලැබෙන්නේ තහවුරු කළාට පස්සේ. ඉතිරිය බඩු ලැබුණාම ගෙවන්න.",
        },
        "next": "ඇණවුම යවන්න 'තහවුරු කරන්න' කියලා එවන්න. විස්තර වෙනස් කරන්න 'change order' කියලා එවන්න.",
    },
    "si-Latn": {
        "intro": "Order eka balala confirm karanna",
        "labels": ("Customer", "Delivery address eka", "Note eka", "Items", "Total eka", "Gewana widiya"),
        "delivery": ("{district} walata delivery", "{courier} haraha {district} walata delivery"),
        "payment": {
            "cod": "badu labunama gewanna.",
            "bank-full": "mulu mudalama bank transfer karanna. Order eka confirm kalata passe witharai bank details labenne. Gewima labena kan kaden balan innawa.",
            "bank-half": "mudalen kotasak bank transfer karanna. Order eka confirm kalata passe witharai bank details labenne. Ithuru tika badu labunama gewanna.",
        },
        "next": "Order eka yawanna 'confirm order' kiyala ewanna. Wenas karanna 'change order' kiyala ewanna.",
    },
    "ta": {
        "intro": "ஆர்டரைச் சரிபார்த்து உறுதிப்படுத்துங்கள்",
        "labels": ("வாடிக்கையாளர்", "டெலிவரி முகவரி", "குறிப்பு", "பொருட்கள்", "மொத்தம்", "கட்டணம்"),
        "delivery": ("{district} பகுதிக்கான டெலிவரி", "{courier} மூலம் {district} பகுதிக்கான டெலிவரி"),
        "payment": {
            "cod": "பொருள் கிடைக்கும்போது பணம் செலுத்துங்கள்.",
            "bank-full": "முழுத் தொகையையும் வங்கிப் பரிமாற்றம் மூலம் செலுத்துங்கள். உறுதிப்படுத்திய பிறகே வங்கி விவரங்கள் பகிரப்படும். விற்பனையாளர் பணம் வரும் வரை காத்திருப்பார்.",
            "bank-half": "தொகையின் ஒரு பகுதியை வங்கிப் பரிமாற்றம் மூலம் செலுத்துங்கள். உறுதிப்படுத்திய பிறகே வங்கி விவரங்கள் பகிரப்படும். பொருள் கிடைக்கும்போது மீதித் தொகையைச் செலுத்துங்கள்.",
        },
        "next": "ஆர்டரைச் சமர்ப்பிக்க 'உறுதிப்படுத்து' என்று பதிலளிக்கவும். விவரங்களை மாற்ற 'change order' என்று பதிலளிக்கவும்.",
    },
}


def _minor_text(amount_minor: int) -> str:
    rupees, cents = divmod(amount_minor, 100)
    return f"LKR {rupees:,}.{cents:02d}"


def checkout_preview_text(cart_summary, draft, quote, subtotal_minor: int, locale: str) -> str:
    """Render only the authorized draft and already-selected delivery quote."""
    copy = _COPY.get(locale, _COPY["en"])
    customer, address_label, note_label, items, total, payment = copy["labels"]
    item_text = ", ".join(
        f"{item['quantity']} × {item['productName']}"
        + (f" ({item['size']})" if item["size"] else "")
        for item in cart_summary
    )
    contact = f"{draft['name']}, {draft['phoneNumber']}"
    if draft.get("secondaryPhoneNumber"):
        contact += f" / {draft['secondaryPhoneNumber']}"
    address = draft["address"]
    lines = [
        copy["intro"], "", item_text, "",
        f"{customer}: {contact}",
        f"{address_label}: {address['line1']}, {address['city']}, {address['district']}",
    ]
    if draft.get("deliveryNote"):
        lines.append(f"{note_label}: {draft['deliveryNote']}")
    courier = quote.get("courierName") or ""
    delivery = copy["delivery"][bool(courier)].format(district=quote["district"], courier=courier)
    delivery_minor = quote["deliveryFeeMinor"]
    payment_text = copy["payment"][draft["paymentChoice"]]
    lines.extend((
        "",
        f"{items}: {_minor_text(subtotal_minor)}",
        f"{delivery}: {_minor_text(delivery_minor)}",
        f"{total}: {_minor_text(subtotal_minor + delivery_minor)}",
        f"{payment}: {payment_text}",
        "", copy["next"],
    ))
    return "\n".join(lines)
