"""Locally render authorized order edit/merge messages, never a provider draft."""

_TEXT = {
    "en": {
        "order": "order {reference}", "this": "this order",
        "offer": "The seller hasn’t confirmed {order} yet. Add these {count} item(s) to the same order and pay one delivery fee? Reply 'add to my order' or 'separate order'.",
        "edited": "You’ve finished editing {order}. It’s still awaiting confirmation from the seller.",
        "merged": "Items added to {order}. It now has {count} item(s), and the delivery fee was recalculated.",
        "merged-unknown-count": "Items added to {order}, and the delivery fee was recalculated.",
        "blocked": "I couldn’t change {order} here. Please check with the seller.",
        "seller-phone": "Seller’s published phone: {phone}.",
        "total": "Order total: {amount}.", "courier": "Courier: {name}.", "waybill": "Waybill number: {reference}.",
    },
    "si": {
        "order": "{reference} ඇණවුම", "this": "මේ ඇණවුම",
        "offer": "විකුණුම්කරු {order} තවම තහවුරු කරලා නැහැ. මේ භාණ්ඩ {count} ඒ ඇණවුමට එකතු කරලා එක delivery ගාස්තුවක් ගෙවන්නද? 'add to my order' නැත්නම් 'separate order' කියලා එවන්න.",
        "edited": "{order} සංස්කරණය කරලා ඉවරයි. විකුණුම්කරු තවම තහවුරු කරලා නැහැ.",
        "merged": "{order}ට භාණ්ඩ එකතු කළා. දැන් භාණ්ඩ {count}ක් තියෙනවා. Delivery ගාස්තුව නැවත ගණන් කළා.",
        "merged-unknown-count": "{order}ට භාණ්ඩ එකතු කළා. Delivery ගාස්තුව නැවත ගණන් කළා.",
        "blocked": "{order} මෙතැනින් වෙනස් කරන්න බැහැ. විකුණුම්කරුගෙන් අහන්න.",
        "seller-phone": "විකුණුම්කරු දීලා තියෙන අංකය: {phone}.",
        "total": "ඇණවුමේ එකතුව: {amount}.", "courier": "කුරියර් සේවාව: {name}.", "waybill": "වේබිල් අංකය: {reference}.",
    },
    "si-Latn": {
        "order": "{reference} order eka", "this": "me order eka",
        "offer": "Seller {order} thawama confirm karala na. Me items {count} e order ekata add karala delivery fee ekak witharak gewannada? 'add to my order' nathnam 'separate order' kiyala ewanna.",
        "edited": "{order} edit karala iwarai. Seller thawama confirm karala na.",
        "merged": "{order}ta items add kala. Dan items {count}k thiyenawa. Delivery fee eka ayeth calculate kala.",
        "merged-unknown-count": "{order}ta items add kala. Delivery fee eka ayeth calculate kala.",
        "blocked": "{order} methanin wenas karanna ba. Seller gen ahanna.",
        "seller-phone": "Seller deela thiyena phone number eka: {phone}.",
        "total": "Order eke total eka: {amount}.", "courier": "Courier: {name}.", "waybill": "Waybill number eka: {reference}.",
    },
    "ta": {
        "order": "ஆர்டர் {reference}", "this": "இந்த ஆர்டர்",
        "offer": "{order} இன்னும் விற்பனையாளரால் உறுதிசெய்யப்படவில்லை. இந்த {count} பொருட்களை அதில் சேர்த்து ஒரே விநியோகக் கட்டணம் செலுத்தவா? 'add to my order' அல்லது 'separate order' என்று பதிலளிக்கவும்.",
        "edited": "{order} ஐத் திருத்தி முடித்துவிட்டீர்கள். விற்பனையாளர் இன்னும் உறுதிசெய்யவில்லை.",
        "merged": "{order} இல் பொருட்கள் சேர்க்கப்பட்டன. இப்போது {count} பொருட்கள் உள்ளன. விநியோகக் கட்டணம் மீண்டும் கணக்கிடப்பட்டது.",
        "merged-unknown-count": "{order} இல் பொருட்கள் சேர்க்கப்பட்டன. விநியோகக் கட்டணம் மீண்டும் கணக்கிடப்பட்டது.",
        "blocked": "{order} ஐ இங்கே மாற்ற முடியவில்லை. விற்பனையாளரிடம் கேளுங்கள்.",
        "seller-phone": "விற்பனையாளர் வெளியிட்ட தொலைபேசி எண்: {phone}.",
        "total": "ஆர்டரின் மொத்தம்: {amount}.", "courier": "கூரியர்: {name}.", "waybill": "Waybill எண்: {reference}.",
    },
}


def _stored_label(value):
    return value if isinstance(value, str) and value.strip() and len(value) <= 128 and value.isprintable() else ""


def order_change_text(key, order, locale, *, count=None, published_phone=""):
    """Use only the selected order's exact display labels, count and total."""
    text = _TEXT.get(locale, _TEXT["en"])
    reference = _stored_label(order.get("orderNumber"))
    label = text["order"].format(reference=reference) if reference else text["this"]
    if key == "merged":
        count = order.get("itemCount")
        if type(count) is not int or count < 0:
            key = "merged-unknown-count"
    message = text[key].format(order=label, count=count)
    if key == "blocked" and published_phone:
        return f"{message} {text['seller-phone'].format(phone=published_phone)}"
    if key in {"offer", "blocked"}:
        return message

    parts = [message]
    total = order.get("totalAmountMinor")
    if type(total) is int and total >= 0:
        rupees, cents = divmod(total, 100)
        parts.append(text["total"].format(amount=f"LKR {rupees:,}.{cents:02d}"))
    snapshot = order.get("courierSnapshot")
    courier_name = _stored_label(snapshot.get("name")) if isinstance(snapshot, dict) else ""
    waybill = _stored_label(order.get("waybillNumber"))
    if courier_name:
        parts.append(text["courier"].format(name=courier_name))
    if waybill:
        parts.append(text["waybill"].format(reference=waybill))
    return " ".join(parts)
