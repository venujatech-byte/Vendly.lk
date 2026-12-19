"""Answer existing-order payment questions from the recorded payment, without AI."""
import re
import unicodedata

from app.services.local_order_total import recorded_order_amounts_are_lkr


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


# Only a whole verification question, not a balance, an amount report, an
# instruction to upload or mark paid, or a shop-wide policy inquiry.
_VERIFICATION = {
    "en": (
        r"(?:has|did)\s+(?:the\s+)?seller\s+(?:verif(?:y|ied)|confirm(?:ed)?|check(?:ed)?)\s+(?:my|this|the)\s+(?:bank transfer|payment|deposit)"
        r"|(?:was|is|has)\s+(?:my|this|the)\s+(?:bank transfer|payment|deposit)\s+(?:(?:already|been|yet)\s+)?"
        r"(?:verified|confirmed|checked|still pending)(?:\s+yet)?"
    ),
    "si": (
        r"(?:මගේ\s+)?(?:බැංකු ගෙවීම|බැංකු මාරුව|ගෙවීම|මුදල|bank transfer එක|payment එක)\s+"
        r"(?:(?:විකුණුම්කරු|කඩෙන්)\s+)?(?:තහවුරු කරලාද|පරීක්ෂා කරලාද|තහවුරු වෙලාද|verify කරලාද)"
    ),
    "si-Latn": (
        r"(?:mage\s+)?(?:bank transfer|payment|deposit)\s+eka\s+(?:seller\s+)?"
        r"(?:verify\s+karala\s*da|confirm\s+karala\s*da|check\s+karala\s*da|review\s+eke\s*da|pending\s*da)"
        r"(?:\s+thama)?"
    ),
    "ta": (
        r"(?:(?:என்|எனது|இந்த)\s+)?(?:வங்கிப் பரிமாற்றத்தை|வங்கி பரிமாற்றத்தை|பணத்தை|கட்டணத்தை)\s+"
        r"(?:விற்பனையாளர்\s+)?(?:சரிபார்த்தாரா|உறுதிசெய்தாரா)"
        r"|(?:(?:என்|எனது|இந்த)\s+)?(?:ஆர்டரின்\s+)?(?:பணம்|கட்டணம்)\s+"
        r"(?:சரிபார்ப்பில் இருக்கிறதா|உறுதிசெய்யப்பட்டதா)"
    ),
}
_VERIFY_REFERENCE = r"(?:vd|vwb)[- ]?[0-9]{3,9}"
_VERIFICATION = [
    (locale, re.compile(rf"(?:{_VERIFY_REFERENCE}\s+)?(?:{pattern})(?:\s+(?:for|on)\s+(?:order\s+)?{_VERIFY_REFERENCE})?", re.I))
    for locale, pattern in _VERIFICATION.items()
]


def payment_verification_locale(message):
    """Recognize a read-only request to explain what the seller has verified."""
    if len(message) > 150 or _OTHER_REQUEST.search(message):
        return None
    normalized = unicodedata.normalize("NFC", message)
    question = " ".join(normalized.split()).rstrip(" .!?？")
    return next((locale for locale, pattern in _VERIFICATION if pattern.fullmatch(question)), None)


# Ask which way this already-linked order is set to pay, not what the
# shop accepts, how to transfer, or how much or whether anything was paid.
_METHOD_REF = r"(?:vd|vwb)[- ]?\d{3,9}"
_METHOD_ORDER = rf"(?:{_METHOD_REF}|(?:(?:my|this|the) order(?: {_METHOD_REF})?|order {_METHOD_REF}))"
_METHOD_NAME = r"payment (?:method|option|type)"
_METHOD_CHOICE = r"(?:choose|pick|select)"
_COD_CHOICE = r"(?:cash on delivery|cod)"
_BANK_CHOICE = r"(?:a )?bank transfer"
_METHOD_QUESTIONS = {
    "en": (
        rf"(?:what|which) {_METHOD_NAME} did i {_METHOD_CHOICE} (?:for|on) {_METHOD_ORDER}"
        rf"|(?:what is|what's) (?:the )?(?:recorded )?{_METHOD_NAME} (?:for|on) {_METHOD_ORDER}"
        rf"|(?:what|which) {_METHOD_NAME} (?:is recorded|was (?:chosen|selected)) (?:for|on) {_METHOD_ORDER}"
        rf"|how did i {_METHOD_CHOICE} to pay (?:for|on) {_METHOD_ORDER}"
        rf"|did i {_METHOD_CHOICE} (?:{_COD_CHOICE}(?: or {_BANK_CHOICE})?"
        rf"|{_BANK_CHOICE}(?: or {_COD_CHOICE})?) (?:for|on) {_METHOD_ORDER}"
    ),
    "si": (
        rf"(?:(?:මේ|මගේ|මෙම)|{_METHOD_REF}) (?:ඇණවුමට|ඇණවුමේ|ඇනවුමට|ඇනවුමේ)"
        r" (?:(?:මම )?(?:තෝරපු|තෝරගත්ත|තෝරා ?ගත්|තෝරා ?ගත්ත) )?"
        r"(?:ගෙවීමේ ක්‍රමය|ගෙවීම් ක්‍රමය|ගෙවන විදිහ|payment method එක) (?:මොකක්ද|මොකද්ද|කුමක්ද)"
    ),
    "si-Latn": (
        rf"(?:me|mage|{_METHOD_REF}) order (?:ekata|eke) "
        r"(?:(?:mama )?(?:thorapu|thoragaththa|thoragatta|select karapu|choose karapu) )?"
        r"(?:payment (?:method|option|type) eka|gewana [wv]idi(?:h|y)?a|gewime krame) (?:mokak ?da|mokad ?da)"
    ),
    "ta": (
        rf"(?:இந்த|என்|எனது|{_METHOD_REF}) (?:ஆர்டருக்கு|ஆர்டரில்) "
        r"(?:(?:நான் )?(?:தேர்வு செய்த|தேர்ந்தெடுத்த|பதிவான|பதிவு செய்யப்பட்ட) )?"
        r"(?:கட்டண|பணம் செலுத்தும்) முறை என்ன"
    ),
}
_METHOD_QUESTIONS = [(locale, re.compile(pattern, re.I)) for locale, pattern in _METHOD_QUESTIONS.items()]


def order_payment_method_locale(message):
    """Recognize only a whole question about an existing order's recorded choice."""
    if len(message) > 150:
        return None
    normalized = unicodedata.normalize("NFC", message).replace("’", "'")
    question = " ".join(normalized.split()).rstrip(" .!?？")
    return next((locale for locale, pattern in _METHOD_QUESTIONS if pattern.fullmatch(question)), None)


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
        "verification-unknown": "I can’t confirm from this order’s record whether the seller has verified the payment.",
        "closed": "This order is cancelled or returned. Please check any balance or refund with the seller.",
        "pending": "The order is awaiting payment verification by the seller.",
        "paid": "The seller’s record shows this order is paid in full.",
        "separate-verification-unknown": "That status alone doesn’t show whether this payment was separately verified.",
        "partial": "The seller recorded a partial payment.",
        "cod": "This order is marked cash on delivery.",
        "unpaid": "The seller has not recorded a payment for this order.",
        "received": "Recorded payment: {amount}.",
        "balance": "Remaining balance: {amount}.",
        "currency-unknown": "I can’t confirm the currency on this order, so I can’t give an amount.",
        "delivery_balance": "Remaining balance to pay on delivery: {amount}.",
    },
    "ta": {
        "missing": "இந்த உரையாடலுடன் இணைந்த ஆர்டரின் கட்டணத்தை மட்டுமே பார்க்க முடியும். அந்த ஆர்டரைத் திறக்கவும் அல்லது விற்பனையாளரிடம் கேளுங்கள்.",
        "incomplete": "இந்த ஆர்டரின் பதிவிலிருந்து மீதித் தொகையை உறுதிப்படுத்த முடியவில்லை. விற்பனையாளரிடம் கேளுங்கள்.",
        "verification-unknown": "விற்பனையாளர் பணத்தைச் சரிபார்த்தாரா என்பதை இந்த ஆர்டரின் பதிவிலிருந்து உறுதிசெய்ய முடியவில்லை.",
        "closed": "இந்த ஆர்டர் ரத்து செய்யப்பட்டது அல்லது திருப்பிக் கொடுக்கப்பட்டது. மீதித் தொகை அல்லது பணத்தைத் திரும்பப் பெறுவது குறித்து விற்பனையாளரிடம் கேளுங்கள்.",
        "pending": "பணம் சரிபார்ப்பு: விற்பனையாளர் இன்னும் உறுதிப்படுத்தவில்லை.",
        "paid": "இந்த ஆர்டரின் முழுத் தொகையும் செலுத்தப்பட்டதாக விற்பனையாளர் பதிவு செய்துள்ளார்.",
        "separate-verification-unknown": "அந்த நிலையிலிருந்து இந்தக் கட்டணம் தனியாகச் சரிபார்க்கப்பட்டதா என்று சொல்ல முடியாது.",
        "partial": "பகுதிப் பணம் கிடைத்ததாக விற்பனையாளர் பதிவு செய்துள்ளார்.",
        "cod": "பொருள் கிடைக்கும்போது பணம் செலுத்தும் முறையில் இந்த ஆர்டர் பதிவாகியுள்ளது.",
        "unpaid": "இந்த ஆர்டருக்குப் பணம் கிடைத்ததாக விற்பனையாளர் இன்னும் பதிவு செய்யவில்லை.",
        "received": "பெற்றதாகப் பதிவான தொகை: {amount}.",
        "balance": "மீதித் தொகை: {amount}.",
        "currency-unknown": "இந்த ஆர்டரின் நாணயத்தை உறுதிசெய்ய முடியவில்லை. அதனால் தொகையைச் சொல்ல முடியாது.",
        "delivery_balance": "பொருள் கிடைக்கும்போது செலுத்த வேண்டிய மீதித் தொகை: {amount}.",
    },
    "si": {
        "missing": "මේ කතාබහට සම්බන්ධ ඇණවුමක ගෙවීම විතරයි බලන්න පුළුවන්. ඒ ඇණවුම විවෘත කරන්න හෝ විකුණුම්කරුගෙන් අහන්න.",
        "incomplete": "මේ ඇණවුමේ ගෙවීම් වාර්තාවෙන් ඉතිරි මුදල තහවුරු කරන්න බැහැ. විකුණුම්කරුගෙන් අහන්න.",
        "verification-unknown": "විකුණුම්කරු මේ ගෙවීම තහවුරු කරලාද කියලා ඇණවුමේ වාර්තාවෙන් කියන්න බැහැ.",
        "closed": "මේ ඇණවුම අවලංගු කරලා හෝ ආපසු භාර දීලා. ඉතිරි මුදලක් හෝ ආපසු ගෙවීමක් ගැන විකුණුම්කරුගෙන් අහන්න.",
        "pending": "මුදල ලැබුණාද කියලා විකුණුම්කරු තවම තහවුරු කරලා නැහැ.",
        "paid": "මේ ඇණවුමේ සම්පූර්ණ මුදල ගෙවා ඇති බව විකුණුම්කරු සටහන් කරලා තියෙනවා.",
        "separate-verification-unknown": "ඒ තත්ත්වයෙන් මේ ගෙවීම වෙනම තහවුරු කළාද කියලා කියන්න බැහැ.",
        "partial": "මුදලෙන් කොටසක් ලැබුණු බව විකුණුම්කරු සටහන් කරලා තියෙනවා.",
        "cod": "මේ ඇණවුම භාණ්ඩ ලැබෙන විට ගෙවන එකක් ලෙස සටහන් කරලා තියෙනවා.",
        "unpaid": "මේ ඇණවුමට ගෙවීමක් ලැබුණු බව විකුණුම්කරු තවම සටහන් කරලා නැහැ.",
        "received": "ලැබුණු බව සටහන් කළ මුදල: {amount}.",
        "balance": "ඉතිරි මුදල: {amount}.",
        "currency-unknown": "මේ ඇණවුමේ මුදල් ඒකකය තහවුරු කරන්න බැරි නිසා ගාණ කියන්න බැහැ.",
        "delivery_balance": "භාණ්ඩ ලැබෙන විට ගෙවන්න තියෙන ඉතිරි මුදල: {amount}.",
    },
    "si-Latn": {
        "missing": "Me chat ekata link una order eke gewima witharai balanna puluwan. E order eka open karanna nathnam seller gen ahanna.",
        "incomplete": "Me order eke record eken ithuru mudala thahawuru karanna ba. Seller gen ahanna.",
        "verification-unknown": "Seller me gewima verify karalada kiyala order eke record eken kiyanna ba.",
        "closed": "Me order eka cancel karala hari return karala. Balance ekak hari refund ekak hari gana seller gen ahanna.",
        "pending": "Salli labunada kiyala seller thawama confirm karala na.",
        "paid": "Me order ekata sampurna mudala gewapu bawa seller record karala thiyenawa.",
        "separate-verification-unknown": "E status eken me gewima wenama verify karalada kiyanna ba.",
        "partial": "Salli walin kotasak labuna kiyala seller record karala thiyenawa.",
        "cod": "Me order eka badu labunama gewana (COD) order ekak.",
        "unpaid": "Me order ekata salli labuna kiyala thawama record karala na.",
        "received": "Labuna kiyala record karapu mudala: {amount}.",
        "balance": "Ithuru mudala: {amount}.",
        "currency-unknown": "Me order eke currency eka thahawuru karanna ba. E nisa gana kiyanna ba.",
        "delivery_balance": "Badu labunama gewanna thiyena ithuru mudala: {amount}.",
    },
}


_METHOD_TEXT = {
    "en": {
        "cod": "The order lists cash on delivery (COD).",
        "full": "The order lists bank transfer for the full payment.",
        "deposit": "The order lists bank transfer for the deposit.",
        "unknown": "The order’s record doesn’t show a clear payment method.",
        "pending-unknown": "The order shows a pending payment, but the record doesn’t specify a payment method.",
        "closed": "This order is cancelled or returned, so I can’t confirm an active payment method.",
    },
    "si": {
        "cod": "බඩු ලැබුණාම මුදල් ගෙවන ක්‍රමය (COD) මේ ඇණවුමේ සටහන් වෙලා තියෙනවා.",
        "full": "මුළු මුදලම බැංකු මාරුවකින් ගෙවන ක්‍රමය මේ ඇණවුමේ සටහන් වෙලා තියෙනවා.",
        "deposit": "අත්තිකාරම බැංකු මාරුවකින් ගෙවන ක්‍රමය මේ ඇණවුමේ සටහන් වෙලා තියෙනවා.",
        "unknown": "මේ ඇණවුමේ ගෙවීමේ ක්‍රමය පැහැදිලිව සටහන් වෙලා නැහැ.",
        "pending-unknown": "මේ ඇණවුමේ ගෙවීම තවම බලාපොරොත්තුවෙන් ඉන්න බව සටහන් වෙලා තියෙනවා. ගෙවන ක්‍රමය දක්වලා නැහැ.",
        "closed": "මේ ඇණවුම අවලංගු කරලා හෝ ආපසු භාර දීලා. දැන් වලංගු ගෙවීමේ ක්‍රමයක් තහවුරු කරන්න බැහැ.",
    },
    "si-Latn": {
        "cod": "Me order eke payment method eka cash on delivery (COD) kiyala record karala thiyenawa.",
        "full": "Me order eke sampurna mudalama bank transfer ekakin gewana widihata record karala thiyenawa.",
        "deposit": "Me order eke deposit eka bank transfer ekakin gewana widihata record karala thiyenawa.",
        "unknown": "Me order eke payment method eka hariyata record karala na.",
        "pending-unknown": "Me order eke payment eka pending. Gewana widihaka record karala na.",
        "closed": "Me order eka cancel karala hari return karala. Dan thiyena payment method ekak confirm karanna ba.",
    },
    "ta": {
        "cod": "பொருள் கிடைக்கும்போது பணம் செலுத்தும் முறை (COD) இந்த ஆர்டரில் பதிவாகியுள்ளது.",
        "full": "இந்த ஆர்டரில் முழுத் தொகையையும் வங்கிப் பரிமாற்றம் மூலம் செலுத்தும் முறை பதிவாகியுள்ளது.",
        "deposit": "இந்த ஆர்டரில் முன்பணத்தை வங்கிப் பரிமாற்றம் மூலம் செலுத்தும் முறை பதிவாகியுள்ளது.",
        "unknown": "இந்த ஆர்டரின் பதிவில் கட்டண முறை தெளிவாகக் குறிப்பிடப்படவில்லை.",
        "pending-unknown": "இந்த ஆர்டரின் கட்டணம் நிலுவையில் உள்ளது; கட்டண முறை பதிவில் குறிப்பிடப்படவில்லை.",
        "closed": "இந்த ஆர்டர் ரத்து செய்யப்பட்டது அல்லது திருப்பிக் கொடுக்கப்பட்டது. தற்போது எந்தக் கட்டண முறையும் உறுதிசெய்ய முடியாது.",
    },
}


def order_payment_method_message(order, language):
    if not order:
        return _TEXT.get(language, _TEXT["en"])["missing"]
    text = _METHOD_TEXT.get(language, _METHOD_TEXT["en"])
    if order.get("fulfilmentStatus") in ("cancelled", "returned"):
        return text["closed"]

    method = order.get("paymentMethod")
    status = order.get("paymentStatus")
    # create_order persists the canonical status, not its paymentPending input.
    # An explicit contradictory flag on an older record is not evidence.
    pending = order.get("paymentPending", status == "pending-payment")
    if method == "cod" and status != "pending-payment" and pending is False:
        return text["cod"]
    if status == "pending-payment" and pending is True and method in ("paid", "deposit"):
        # Public checkout sets the pending transfer choice and stamps both
        # fields when persisting the order. These modes alone (for example on
        # a manually-created order) are not proof of a specific payment rail.
        if order.get("source") == "chatbot" and order.get("customerContactSource") == "checkout":
            return text["full" if method == "paid" else "deposit"]
        return text["pending-unknown"]
    return text["unknown"]


def _amount(minor):
    major, cents = divmod(minor, 100)
    return f"LKR {major:,}.{cents:02d}"


def order_payment_message(order, language, *, verification_only=False, seller_currency="LKR"):
    text = _TEXT.get(language, _TEXT["en"])
    incomplete = text["verification-unknown" if verification_only else "incomplete"]
    if not order:
        return text["missing"]
    fulfilment = order.get("fulfilmentStatus")
    if fulfilment in {"cancelled", "returned"}:
        return text["closed"]

    total = order.get("totalAmountMinor")
    paid = order.get("paidAmountMinor")
    status = order.get("paymentStatus")
    method = order.get("paymentMethod")
    pending_flag = order.get("paymentPending")
    if verification_only and (
        status not in ("pending-payment", "paid", "partially-paid", "unpaid")
        or (pending_flag is True and status != "pending-payment")
        or (pending_flag is False and status == "pending-payment")
    ):
        return incomplete
    pending = status == "pending-payment" or pending_flag is True
    if type(total) is not int or type(paid) is not int or not 0 <= paid <= total:
        return text["pending"] if pending else incomplete
    balance = total - paid
    saved_balance = order.get("balanceAmountMinor")
    if saved_balance is not None and (type(saved_balance) is not int or saved_balance != balance):
        return incomplete

    if pending:
        if verification_only:
            return text["pending"]
        if not recorded_order_amounts_are_lkr(order, seller_currency):
            return f"{text['pending']} {text['currency-unknown']}"
        return f"{text['pending']} {text['received'].format(amount=_amount(paid))}"
    if status == "paid" and balance == 0:
        label = "paid"
    elif status == "partially-paid" and paid > 0 and balance > 0:
        label = "partial"
    elif status == "unpaid" and paid == 0:
        label = "cod" if method == "cod" else "unpaid"
    else:
        return incomplete

    if verification_only:
        # Order-level paid/partial (including COD or a manual ledger entry)
        # is not proof that this particular bank transfer was verified.
        if label in {"paid", "partial"}:
            return f"{text[label]} {text['separate-verification-unknown']}"
        return text[label]
    if not recorded_order_amounts_are_lkr(order, seller_currency):
        return f"{text[label]} {text['currency-unknown']}"
    on_delivery = fulfilment != "delivered" and (method == "cod" or (method == "deposit" and label == "partial"))
    balance_text = text["delivery_balance" if on_delivery and balance else "balance"]
    return " ".join((text[label], text["received"].format(amount=_amount(paid)),
                     balance_text.format(amount=_amount(balance))))
