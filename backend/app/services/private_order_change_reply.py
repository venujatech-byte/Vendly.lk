"""Local order change replies and explicit consent for a blocked seller escalation."""

import re


_ACTION = r"(?:change|edit|modify|update|cancel)"
_PASSIVE_ORDER_ACTION = re.compile(
    rf"\b(?:do not|don't|dont|never|not (?:asking|trying)(?:\s+you)?|not going to)(?:\s+want\s+to|\s+to)?\s+{_ACTION}\b"
    rf"|\b(?:how (?:do|can|could|should|would) i|how to|if i|what if i|would i be able to|"
    rf"can i|could i|is it possible to)\s+(?:\w+\s+){{0,3}}{_ACTION}\b"
    rf"|\b{_ACTION}\b[^.!?\n]{{0,36}}\b(?:karanna epaa?|karanne kohomada|karanna puluwan\s*da|gana ahanne)\b"
    r"|(?:වෙනස්|අවලංගු)[^.!?\n]{0,32}(?:එපා|කොහොමද|කෙසේද)"
    r"|(?:ரத்து|மாற்ற)[^.!?\n]{0,32}(?:வேண்டாம்|செய்யாதீர்கள்|எப்படி)"
    r"|எப்படி[^.!?\n]{0,32}(?:ரத்து|மாற்ற)",
    re.I,
)
_DIRECT_LEAD = r"^(?:(?:please|kindly)\s+|(?:can|could|would|will)\s+you\s+(?:please\s+)?|i\s+(?:want|need|would like)\s+(?:you\s+)?to\s+)?"
_DIRECT = {
    "cancel": re.compile(_DIRECT_LEAD + r"cancel(?:\s+(?:(?:my|this|the)\s+)?order\b|[.!]?\s*$)", re.I),
    "edit": re.compile(_DIRECT_LEAD + r"(?:change|edit|modify|update)\s+(?:(?:my|this|the)\s+)?"
                       r"(?:order|details|(?:delivery\s+|shipping\s+)?address|name|phone|district|city)\b", re.I),
}
_DIRECT_LOCAL = {
    "cancel": re.compile(r"^(?:(?:mage\s+)?order\s+eka\s+cancel\s+karanna|"
                         r"(?:මගේ\s+ඇණවුම\s+)?අවලංගු\s+කරන්න|(?:என்\s+ஆர்டரை\s+)?ரத்து\s+செய்(?:யுங்கள்)?)[.! ]*$", re.I),
    "edit": re.compile(r"^(?:(?:mage\s+)?order\s+eka\s+(?:change|edit|wenas)\s+karanna|"
                       r"(?:මගේ\s+)?ඇණවුම\s+වෙනස්\s+කරන්න|(?:என்\s+)?ஆர்டரை\s+மாற்றுங்கள்)[.! ]*$", re.I),
}


_ORDER_ACTION_MENTION = re.compile(rf"\b{_ACTION}\b|වෙනස්|අවලංගු|ரத்து|மாற்ற", re.I)
_PASSIVE_QUALIFIER = re.compile(
    r"\b(?:just asking|only asking|not asking you to do it|not a request|don't do it|never mind|no thanks)\b"
    r"|\b(?:actually\s+)?(?:don't|dont|do not)\s*[.!?]*$",
    re.I,
)


def passive_order_action(message):
    """Detect clearly negative or informational-only order changes locally."""
    text = message.casefold().replace("’", "'")
    return bool(_PASSIVE_ORDER_ACTION.search(text)
                or (_ORDER_ACTION_MENTION.search(text) and _PASSIVE_QUALIFIER.search(text)))


def explicit_order_escalation(message, kind, *, selecting_field=False):
    """A model's guess or an ordinary follow-up is not assent to notify the seller."""
    text = message.casefold().replace("’", "'").strip()
    if passive_order_action(text) or re.search(r"\b(?:if|unless|hypothetically)\b", text):
        return False
    if selecting_field and text.rstrip(".!") in {"name", "phone", "mobile", "address", "street", "district", "city", "town"}:
        return True
    if "?" in text and not re.match(r"^(?:can|could|would|will)\s+you\b", text):
        return False
    return bool(_DIRECT[kind].search(text) or _DIRECT_LOCAL[kind].fullmatch(text))

_TEXT = {
    "en": {
        "order": "order {reference}", "this": "this order",
        "offer": "The seller hasn’t confirmed {order} yet. Add these {count} item(s) to the same order and pay one delivery fee? Reply 'add to my order' or 'separate order'.",
        "edited": "You’ve finished editing {order}. It’s still awaiting confirmation from the seller.",
        "merged": "Items added to {order}. It now has {count} item(s), and the delivery fee was recalculated.",
        "merged-unknown-count": "Items added to {order}, and the delivery fee was recalculated.",
        "blocked": "I couldn’t change {order} here. Please contact the seller.",
        "blocked-cancel": "I couldn’t cancel {order} here. Please contact the seller.",
        "no-action": "I haven’t changed the order or sent a request to the seller.",
        "merge-below-paid": "I couldn’t add those items. Your original order hasn’t changed. Please check with the seller before changing it.",
        "queued": "I added your request to the seller’s inbox.",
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
        "blocked-cancel": "{order} මෙතැනින් අවලංගු කරන්න බැහැ. විකුණුම්කරුගෙන් අහන්න.",
        "no-action": "මම ඇණවුම වෙනස් කළේවත් විකුණුම්කරුට ඉල්ලීමක් යැව්වේවත් නැහැ.",
        "merge-below-paid": "ඒ භාණ්ඩ එකතු කරන්න බැරි වුණා. ඔබේ මුල් ඇණවුම වෙනස් කරලා නැහැ. වෙනස ගැන විකුණුම්කරුගෙන් අහන්න.",
        "queued": "ඔබේ ඉල්ලීම විකුණුම්කරුගේ inbox එකට එකතු කළා.",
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
        "blocked-cancel": "{order} methanin cancel karanna ba. Seller gen ahanna.",
        "no-action": "Mama order eka wenas kale na, seller ta request ekak yawweth na.",
        "merge-below-paid": "E items tika add karanna bari una. Oyage mul order eka wenas wela na. Wenas karanna kalin seller gen ahanna.",
        "queued": "Oyage request eka seller ge inbox ekata add kala.",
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
        "blocked-cancel": "{order} ஐ இங்கே ரத்து செய்ய முடியவில்லை. விற்பனையாளரிடம் கேளுங்கள்.",
        "no-action": "ஆர்டரை மாற்றவில்லை; விற்பனையாளருக்குக் கோரிக்கையும் அனுப்பவில்லை.",
        "merge-below-paid": "அந்தப் பொருட்களைச் சேர்க்க முடியவில்லை. உங்கள் அசல் ஆர்டர் மாறவில்லை. அதை மாற்றுவதற்கு முன் விற்பனையாளரிடம் விசாரியுங்கள்.",
        "queued": "உங்கள் கோரிக்கையை விற்பனையாளரின் இன்பாக்ஸில் சேர்த்தேன்.",
        "seller-phone": "விற்பனையாளர் வெளியிட்ட தொலைபேசி எண்: {phone}.",
        "total": "ஆர்டரின் மொத்தம்: {amount}.", "courier": "கூரியர்: {name}.", "waybill": "Waybill எண்: {reference}.",
    },
}


def _stored_label(value):
    return value if isinstance(value, str) and value.strip() and len(value) <= 128 and value.isprintable() else ""


def order_change_text(key, order, locale, *, count=None, published_phone="", queued=False):
    """Use only the selected order's exact display labels, count and total."""
    text = _TEXT.get(locale, _TEXT["en"])
    if key == "merge-below-paid":
        return text[key]
    reference = _stored_label(order.get("orderNumber"))
    label = text["order"].format(reference=reference) if reference else text["this"]
    if key == "merged":
        count = order.get("itemCount")
        if type(count) is not int or count < 0:
            key = "merged-unknown-count"
    message = text[key].format(order=label, count=count)
    if key in {"blocked", "blocked-cancel"}:
        if published_phone:
            message += f" {text['seller-phone'].format(phone=published_phone)}"
        if queued is True:
            message += f" {text['queued']}"
        return message
    if key in {"offer", "no-action"}:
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
