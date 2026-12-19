"""Answer existing-order payment questions from the recorded payment, without AI."""
import re


_PAYMENT = re.compile(
    r"\b(?:payment|paid|unpaid|transfer|deposit|cod|balance|owe|cash|payable|amount left)\b"
    r"|பண(?:ம்|த்|\s)|தொகை|கட்டண|முன்பண|பாக்கி|மீத|செலுத்த|கூரியர்"
    r"|ගෙව|මුදල|සල්ලි|ඉතිරි|ලැබුණ|\b(?:gewanna|gewuwa|salli|ithuru)\b", re.I,
)
_READ = re.compile(
    r"\b(?:status|pend(?:ing)?|paid|verif\w*|confirm\w*|receiv\w*|record\w*|remain\w*|"
    r"balance|still|owe|left|due|how much|what amount|after|collect(?:ed)?|checked|settled)\b"
    r"|எவ்வளவு|உறுதி|சரிபார|பதிவ|பெற்ற|மீத|பாக்கி|நிலை|காத்திர|வந்ததைக்|கழித்த|கட்டியதாக"
    r"|செலுத்தியதாக|காட்டுகிறதா|வசூலிக்க|கூரியர் என்னிடம் வாங்க"
    r"|තත්ත්ව|තහවුරු|ලැබුණ|ඉතිරි|කීයද|\b(?:kiyada|thahawuru|labuna|ithuru|confirm)\b", re.I,
)
_QUESTION = re.compile(
    r"[?？]|\b(?:status|what|how|whether|could you|can you|please (?:tell|check|report)|"
    r"tell me|check|balance|pending)\b|என்ன|எவ்வளவு|முடியுமா|சொல்லுங்|சொல்ல முடியுமா|தெரிந்துகொள்ள"
    r"|කීයද|මොකක්ද|පුළුවන්ද|\b(?:kiyada|kohomada|puluwanda)\b", re.I,
)
_OTHER_REQUEST = re.compile(
    r"\b(?:bank details|account number|which bank|how (?:to|can i) (?:pay|transfer)|"
    r"payment link|send (?:me )?(?:the )?(?:receipt|slip)|upload (?:the |my )?(?:receipt|slip))\b"
    r"|^(?:please )?mark (?:the |my )?(?:order )?paid\b|வங்கி விவர|கணக்கு எண்|බැංකු විස්තර", re.I,
)


# A bare “pay” is not a payment-status cue: keep this common phrasing
# whole-turn and optionally allow only an explicit order reference. The
# storefront's already-linked, completed-order checks still authorize reads.
_LEFT_TO_PAY = re.compile(
    r"how much is left to pay"
    r"(?: (?:on|for) (?:(?:my|this) )?order(?: (?:vd|vwb)[- ]?[0-9]+)?)?"
    r" ?[.?？]?",
    re.I,
)


def asks_order_payment_status(message):
    if _OTHER_REQUEST.search(message):
        return False
    return bool(
        _LEFT_TO_PAY.fullmatch(" ".join(message.split()))
        or (_PAYMENT.search(message) and _READ.search(message) and _QUESTION.search(message))
    )


_TEXT = {
    "en": {
        "missing": "I can only check payment for an order linked to this chat. Please open that order or ask the seller to check.",
        "incomplete": "I can’t confirm the balance from this order’s payment record. Please check with the seller.",
        "closed": "This order is cancelled or returned. Please check any balance or refund with the seller.",
        "pending": "The order is awaiting payment verification by the seller.",
        "paid": "The seller’s record shows this order is paid in full.",
        "partial": "The seller recorded a partial payment.",
        "cod": "This order is marked cash on delivery.",
        "unpaid": "The seller has not recorded a payment for this order.",
        "received": "Recorded payment: {amount}.",
        "balance": "Remaining balance: {amount}.",
        "delivery_balance": "Remaining balance to pay on delivery: {amount}.",
    },
    "ta": {
        "missing": "இந்த உரையாடலுடன் இணைந்த ஆர்டரின் கட்டணத்தை மட்டுமே பார்க்க முடியும். அந்த ஆர்டரைத் திறக்கவும் அல்லது விற்பனையாளரிடம் கேளுங்கள்.",
        "incomplete": "இந்த ஆர்டரின் பதிவிலிருந்து மீதித் தொகையை உறுதிப்படுத்த முடியவில்லை. விற்பனையாளரிடம் கேளுங்கள்.",
        "closed": "இந்த ஆர்டர் ரத்து செய்யப்பட்டது அல்லது திருப்பிக் கொடுக்கப்பட்டது. மீதித் தொகை அல்லது பணத்தைத் திரும்பப் பெறுவது குறித்து விற்பனையாளரிடம் கேளுங்கள்.",
        "pending": "பணம் சரிபார்ப்பு: விற்பனையாளர் இன்னும் உறுதிப்படுத்தவில்லை.",
        "paid": "இந்த ஆர்டரின் முழுத் தொகையும் செலுத்தப்பட்டதாக விற்பனையாளர் பதிவு செய்துள்ளார்.",
        "partial": "பகுதிப் பணம் கிடைத்ததாக விற்பனையாளர் பதிவு செய்துள்ளார்.",
        "cod": "பொருள் கிடைக்கும்போது பணம் செலுத்தும் முறையில் இந்த ஆர்டர் பதிவாகியுள்ளது.",
        "unpaid": "இந்த ஆர்டருக்குப் பணம் கிடைத்ததாக விற்பனையாளர் இன்னும் பதிவு செய்யவில்லை.",
        "received": "பெற்றதாகப் பதிவான தொகை: {amount}.",
        "balance": "மீதித் தொகை: {amount}.",
        "delivery_balance": "பொருள் கிடைக்கும்போது செலுத்த வேண்டிய மீதித் தொகை: {amount}.",
    },
    "si": {
        "missing": "මේ කතාබහට සම්බන්ධ ඇණවුමක ගෙවීම විතරයි බලන්න පුළුවන්. ඒ ඇණවුම විවෘත කරන්න හෝ විකුණුම්කරුගෙන් අහන්න.",
        "incomplete": "මේ ඇණවුමේ ගෙවීම් වාර්තාවෙන් ඉතිරි මුදල තහවුරු කරන්න බැහැ. විකුණුම්කරුගෙන් අහන්න.",
        "closed": "මේ ඇණවුම අවලංගු කරලා හෝ ආපසු භාර දීලා. ඉතිරි මුදලක් හෝ ආපසු ගෙවීමක් ගැන විකුණුම්කරුගෙන් අහන්න.",
        "pending": "මුදල ලැබුණාද කියලා විකුණුම්කරු තවම තහවුරු කරලා නැහැ.",
        "paid": "මේ ඇණවුමේ සම්පූර්ණ මුදල ගෙවා ඇති බව විකුණුම්කරු සටහන් කරලා තියෙනවා.",
        "partial": "මුදලෙන් කොටසක් ලැබුණු බව විකුණුම්කරු සටහන් කරලා තියෙනවා.",
        "cod": "මේ ඇණවුම භාණ්ඩ ලැබෙන විට ගෙවන එකක් ලෙස සටහන් කරලා තියෙනවා.",
        "unpaid": "මේ ඇණවුමට ගෙවීමක් ලැබුණු බව විකුණුම්කරු තවම සටහන් කරලා නැහැ.",
        "received": "ලැබුණු බව සටහන් කළ මුදල: {amount}.",
        "balance": "ඉතිරි මුදල: {amount}.",
        "delivery_balance": "භාණ්ඩ ලැබෙන විට ගෙවන්න තියෙන ඉතිරි මුදල: {amount}.",
    },
    "si-Latn": {
        "missing": "Me chat ekata link una order eke gewima witharai balanna puluwan. E order eka open karanna nathnam seller gen ahanna.",
        "incomplete": "Me order eke record eken ithuru mudala thahawuru karanna ba. Seller gen ahanna.",
        "closed": "Me order eka cancel karala hari return karala. Balance ekak hari refund ekak hari gana seller gen ahanna.",
        "pending": "Salli labunada kiyala seller thawama confirm karala na.",
        "paid": "Me order ekata sampurna mudala gewapu bawa seller record karala thiyenawa.",
        "partial": "Salli walin kotasak labuna kiyala seller record karala thiyenawa.",
        "cod": "Me order eka badu labunama gewana (COD) order ekak.",
        "unpaid": "Me order ekata salli labuna kiyala thawama record karala na.",
        "received": "Labuna kiyala record karapu mudala: {amount}.",
        "balance": "Ithuru mudala: {amount}.",
        "delivery_balance": "Badu labunama gewanna thiyena ithuru mudala: {amount}.",
    },
}


def _amount(minor):
    major, cents = divmod(minor, 100)
    return f"LKR {major:,}.{cents:02d}"


def order_payment_message(order, language):
    text = _TEXT.get(language, _TEXT["en"])
    if not order:
        return text["missing"]
    fulfilment = order.get("fulfilmentStatus")
    if fulfilment in {"cancelled", "returned"}:
        return text["closed"]

    total = order.get("totalAmountMinor")
    paid = order.get("paidAmountMinor")
    status = order.get("paymentStatus")
    method = order.get("paymentMethod")
    pending = status == "pending-payment" or order.get("paymentPending") is True
    if type(total) is not int or type(paid) is not int or not 0 <= paid <= total:
        return text["pending"] if pending else text["incomplete"]
    balance = total - paid
    saved_balance = order.get("balanceAmountMinor")
    if saved_balance is not None and (type(saved_balance) is not int or saved_balance != balance):
        return text["incomplete"]

    if pending:
        return f"{text['pending']} {text['received'].format(amount=_amount(paid))}"
    if status == "paid" and balance == 0:
        label = "paid"
    elif status == "partially-paid" and paid > 0 and balance > 0:
        label = "partial"
    elif status == "unpaid" and paid == 0:
        label = "cod" if method == "cod" else "unpaid"
    else:
        return text["incomplete"]

    on_delivery = fulfilment != "delivered" and (method == "cod" or (method == "deposit" and label == "partial"))
    balance_text = text["delivery_balance" if on_delivery and balance else "balance"]
    return " ".join((text[label], text["received"].format(amount=_amount(paid)),
                     balance_text.format(amount=_amount(balance))))
