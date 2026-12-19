"""Bounded local handling for reading pickup policy, never booking it."""
import re
import unicodedata

from app.services.storefront_policies import is_cod_collection_question


_PICKUP = re.compile(
    r"\b(?:pick (?:it|this|that|the item|my order) up|self[- ]collection|collect in person|"
    r"(?:can|could|may) (?:i|we) (?:collect (?:it|this|that|the item|my order)|(?:do |choose )?pick[- ]?up)|"
    r"pick[- ]?up (?:this|that|it|my|the item|from|at)|"
    r"(?:offer|allow|for|choose|prefer) pick[- ]?up|"
    r"pick[- ]?up (?:is )?(?:option|hours?|times?|slots?|location|counter|available|instead)|"
    r"ready (?:for pick[- ]?up|to collect)|"
    r"(?:awilla|avila|avilla|gihin) ganna|(?:collect|pickup) karanna)\b"
    r"|(?:ඇවිත්|ඇවිල්ලා|ගිහින්)\s+ගන්න|(?:කඩෙන්|කවුන්ටරයෙන්)\s+ගන්න"
    r"|நேரில(?:்)?\s+(?:வந்து|பெற்றுக்\s*கொள்ள)|கடை(?:யில்|க்கு)\s+வந்து",
    re.I,
)
# "Counter eken ... ganna puluwanda?" is a shopper collecting an item
# only with explicit shop/pickup framing or a named counter plus item/day.
# A bare "ganna" can mean receiving cash, a refund, or a verification code.
_SI_LATN_COUNTER_COLLECTION = re.compile(
    r"\b(?:(?P<shop>(?:shop|store)(?:\s+eke)?|pickup)"
    r"|(?!(?:the|a|any|this|that|me|e|at|from|nearest|front|service)\s)[a-z][a-z'-]{1,31}(?:\s+service)?)"
    r"\s+counter\s+eken"
    r"(?P<detail>(?:\s+(?:(?:(?:this|next)\s+)?(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)"
    r"|ada|heta|anidda|senasurada|irida|hawasa|udeta|meka|badu|(?:(?:me|e)\s+)?(?:item|box|product)\s+eka)){0,3})"
    r"\s+ganna\s+puluwan\s*da\b",
    re.I,
)
_COUNTER_OTHER_TRANSACTION = re.compile(
    r"\b(?:refund\w*|return|exchange|warranty|cash|cod|salli|payment|pay|gewann\w*|receipt|"
    r"otp|verif\w*|track(?:ing)?|waybill|order|checkout|parcel number)\b"
    r"|මුදල්|ආපසු|ආපහු|ඇණවුම්|பணம்|திருப்பி|ஆர்டர்", re.I,
)
_NON_SHOP_COUNTER = re.compile(
    r"\b(?:courier|carrier|bank|atm|post office)(?:\s+(?:eke|branch|depot|pickup)){0,3}\s+counter\s+eken\b",
    re.I,
)
_COLLECT = re.compile(r"\b(?:can|could|may|where|when|is)\b[^?!.;]{0,65}\bcollect(?:ed|ion)?\b", re.I)
_COUNTER = re.compile(r"\b(?:shop|store|counter|in person)\b", re.I)
_CARRIER_COLLECTS = re.compile(
    r"\b(?:courier|carrier|delivery (?:person|driver)) (?:can )?(?:collects?|picks? up) "
    r"(?:this |that |my |the |an? )?(?:parcel|package|item|order)\b", re.I,
)
_CARRIER_LOCATION = re.compile(
    r"\b(?:courier|carrier|postal service)(?:['’]s)? (?:depot|branch|office|counter|pickup point)\b", re.I,
)

_QUESTION = re.compile(
    r"[?？]|\b(?:can (?:i|we|you)|could (?:i|we|you)|do you (?:have|offer)|where|when|"
    r"is (?:it|there)|allowed|available|possible|puluwanda|kochchara|thiyenawada)\b"
    r"|පු[ළල]ුවන්ද|හැකිද|තියෙනවද|කොහෙද|කවදා|முடியுமா|பெறலாமா|எடுக்கலாமா|எப்போது|எங்கே",
    re.I,
)
_ACTION = re.compile(
    r"(?:^|[.!?;]\s*)(?:please\s+)?(?:book|reserve|arrange|schedule|hold|notify me)\b"
    r"|\b(?:can|could|would|will) you (?:please )?(?:book|reserve|arrange|schedule|hold|notify)\b"
    r"|\b(?:book|reserve|hold) karala denna\b|වෙන් කරලා දෙන්න|කලින් වෙන් කර දෙන්න|"
    r"මට දැනුම් දෙන්න|முன்பதிவு செய்து|முன்பதிவு செய்யுங்கள்|எனக்குத் தெரிவியுங்கள்",
    re.I,
)
# Remove explicit opt-outs from the action check, not from the question.
_HANDOFF = re.compile(
    r"\b(?:ask|message|contact) (?:the )?(?:seller|shop)\b|විකුණුම්කරුගෙන් අහන්න|விற்பனையாளரிடம் கேள்",
    re.I,
)
_DECLINES_ACTION = re.compile(
    r"\b(?:book|reserve|hold|schedule|notify)\s+(?:karanna|karala(?:\s+denna)?)\s+(?:epa|eppa)\b"
    r"|වෙන්\s+කරන්න\s+එපා|முன்பதிவு\s+செய்ய\s+வேண்டாம்", re.I,
)
_READY = re.compile(
    r"\b(?:is|has)\s+(?:my|this)\s+(?:order|parcel)\b.{0,45}\bready\b"
    r"|\b(?:ready|already)\b.{0,35}\b(?:my order|ready to collect)\b", re.I,
)
_DELIVERY = re.compile(r"\b(?:courier|delivery|shipping|postage)\b|කුරියර්|ඩිලිවරි|டெலிவரி|கூரியர்", re.I)
_COST = re.compile(r"\b(?:how much|fees?|charges?|costs?|kiyada|keeyada)\b|ගාස්තු|කීයද|கட்டணம்|எவ்வளவு", re.I)
_EXCLUDING = re.compile(
    r"\b(?:instead of|rather than|without|excluding|nathuwa|nethuwa|nogaha|epa)\b|නැතුව|නොගෙවා|இல்லாமல்|செலுத்தாமல்",
    re.I,
)
_SINGLISH = re.compile(r"\b(?:awilla|avila|avilla|gihin|puluwanda|karanna|nathuwa|nethuwa|nogaha)\b", re.I)

_WORDING = {
    "en": {
        "online": "This shop is online-only, so there’s no pickup counter.",
        "carrier": "I can’t confirm courier collection arrangements. Check with the shop or courier before travelling.",
        "unknown": "I can’t confirm pickup. Please check with the seller before travelling.",
        "known": "{note}",
        "action": "I haven’t booked or arranged pickup. Please confirm directly with the seller.",
        "ready": "I can’t confirm that your order is ready for pickup. Check for a ready-to-collect message from the seller before travelling.",
    },
    "si": {
        "online": "මේ කඩේ online විතරයි. ඇවිත් භාණ්ඩ ගන්න බැහැ.",
        "carrier": "කුරියර් එකෙන් භාණ්ඩ ගන්න හෝ භාරගන්න තැන තහවුරු කරන්න බැහැ. යන්න කලින් කඩෙන් හෝ කුරියර් එකෙන් අහන්න.",
        "unknown": "ඇවිත් භාණ්ඩ ගන්න පුළුවන්ද කියලා තහවුරු කරලා නැහැ. යන්න කලින් කඩෙන් අහන්න.",
        "known": "ඇවිත් ගන්න එක ගැන කඩෙන් දාලා තියෙන්නේ: {note}",
        "action": "මම pickup එකක් වෙන් කළේ නැහැ. කඩෙන් කෙළින්ම තහවුරු කරගන්න.",
        "ready": "ඔයාගේ ඇණවුම ඇවිත් ගන්න සූදානම්ද කියලා තහවුරු කරන්න බැහැ. යන්න කලින් කඩෙන් එවපු pickup පණිවිඩය බලන්න.",
    },
    "si-Latn": {
        "online": "Me shop eka online store ekak witharai. Awilla ganna ba.",
        "carrier": "Courier collection kohomada kiyala confirm karanna ba. Yanna kalin shop eken hari courier eken hari ahanna.",
        "unknown": "Awilla ganna puluwanda kiyala confirm karala na. Yanna kalin shop eken ahanna.",
        "known": "Pickup gana shop eken dala thiyenne: {note}",
        "action": "Man pickup ekak book kale na. Shop eken kelinma confirm karaganna.",
        "ready": "Oyage order eka pickup ekata ready da kiyala confirm karanna ba. Yanna kalin shop eken ewapu pickup message eka balanna.",
    },
    "ta": {
        "online": "இந்தக் கடை ஆன்லைனில் மட்டுமே இயங்குகிறது. நேரில் வந்து பொருளைப் பெற முடியாது.",
        "carrier": "கூரியர் மூலம் பொருளைப் பெறும் ஏற்பாட்டை உறுதிப்படுத்த முடியவில்லை. கிளம்பும் முன் கடை அல்லது கூரியரிடம் கேளுங்கள்.",
        "unknown": "நேரில் பொருளைப் பெற முடியுமா என்பது உறுதிப்படுத்தப்படவில்லை. கிளம்பும் முன் கடையிடம் கேளுங்கள்.",
        "known": "நேரில் பொருளைப் பெறுவது பற்றி கடை கூறுவது: {note}",
        "action": "நான் நேரில் பொருள் பெற முன்பதிவு செய்யவில்லை. கடையிடம் நேரடியாக உறுதிப்படுத்துங்கள்.",
        "ready": "உங்கள் ஆர்டர் நேரில் பெறத் தயாரா என்பதை உறுதிப்படுத்த முடியவில்லை. கிளம்பும் முன் கடையின் செய்தியைப் பாருங்கள்.",
    },
}


# A customer reporting receipt of an order confirmation is not asserting
# pickup readiness. Only the complete, first-party confirmation/no-notice
# contrast and simple visit question is this intent. An appended side effect,
# order reference, branch, or payment question must keep its own path.
_NOTICE_SEPARATOR = r"(?:[,.;] ?| )"
_READY_NOTICE_EN = r"(?:ready[ -]to[ -]collect|ready[ -]for[ -]pickup|pickup[ -]ready) (?:message|text|notice|notification)"
_ORDER_CONFIRMED_EN = (r"(?:(?:my |the )?order confirmation (?:came|arrived)|"
                       r"i (?:got|received|have) (?:my |the |an )?order confirmation)")
_VISIT_EN = (r"(?:can|could|should|may) i (?:(?:come|go|head over)(?: (?:to|by) (?:the )?"
             r"(?:shop|pickup counter|counter))?|collect my order|pick up my order)(?: now)?")
_NOTICE_PATTERNS = {
    "en": (
        rf"{_ORDER_CONFIRMED_EN}{_NOTICE_SEPARATOR}(?:but )?(?:no|i (?:haven't|have not|didn't|did not)"
        rf" (?:get|got|receive|received|had)) (?:a |the |any )?{_READY_NOTICE_EN}(?: yet)?"
        rf"{_NOTICE_SEPARATOR}{_VISIT_EN}",
        rf"{_ORDER_CONFIRMED_EN}{_NOTICE_SEPARATOR}{_VISIT_EN} without (?:a |the )?{_READY_NOTICE_EN}",
    ),
    "si": (
        rf"(?:order එක confirm (?:වුණා|වුනා|උනා)|order confirmation එක (?:ලැබුණා|ලැබුනා|ආවා))"
        rf"{_NOTICE_SEPARATOR}(?:ඒත්|නමුත්) pickup එකට ready කියලා (?:message එකක්|පණිවිඩයක්)"
        rf" (?:ආවේ|ආවෙ|ලැබුණේ) (?:නෑ|නැහැ){_NOTICE_SEPARATOR}(?:දැන් )?(?:(?:කවුන්ටරයට|කඩේට) )?"
        rf"එන්න පුළුවන්ද",
        rf"order confirmation එක (?:ලැබුණා|ලැබුනා|ආවා){_NOTICE_SEPARATOR}"
        rf"(?:ready-to-collect|pickup ready) (?:message එක|පණිවිඩය) (?:නැතුවත්|නැතුව)"
        rf" (?:counter එකට|කවුන්ටරයට|කඩේට) එන්න පුළුවන්ද",
    ),
    "si-Latn": (
        rf"(?:order eka confirm (?:una|wuna|wunaa)|order confirmation eka (?:awa|aawa|labuna))"
        rf"{_NOTICE_SEPARATOR}(?:eth|aeth|namuth) pickup ekata ready kiyala (?:message|msg) ekak"
        rf" (?:awe|aave|awa|labune) (?:na|naa|ne){_NOTICE_SEPARATOR}(?:dan )?"
        rf"(?:(?:counter ekata|shop ekata) )?enna puluwan ?da",
        rf"order confirmation eka (?:awa|aawa|labuna){_NOTICE_SEPARATOR}"
        rf"(?:ready-to-collect|pickup ready) (?:message|msg) eka (?:nathuwath|nathuwa|nethuwa)"
        rf" (?:counter ekata|shop ekata) enna puluwan ?da",
    ),
    "ta": (
        rf"ஆர்டர் உறுதியான செய்தி வந்தது{_NOTICE_SEPARATOR}(?:ஆனால்|ஆனா)"
        rf" (?:பொருள் )?பெறத் தயார் என்ற செய்தி (?:இன்னும் )?வரவில்லை{_NOTICE_SEPARATOR}"
        rf"(?:இப்போது )?(?:(?:கவுண்டருக்கு|கடைக்கு) )?வரலாமா",
        rf"ஆர்டர் உறுதியான செய்தி வந்தது{_NOTICE_SEPARATOR}(?:பொருள் )?பெறத் தயார் என்ற செய்தி"
        rf" இல்லாமல் (?:இப்போது )?(?:கவுண்டருக்கு|கடைக்கு) வரலாமா",
    ),
}
_NOTICE_PATTERNS = {locale: tuple(map(re.compile, patterns)) for locale, patterns in _NOTICE_PATTERNS.items()}
_NOTICE_DASHES = str.maketrans("’‐‑‒–—", "'-----")
_NOTICE_REPLY = {
    "en": "An order confirmation alone doesn’t mean your order is ready to collect. Check for a pickup-ready message or confirm with the seller before you go.",
    "si": "Order එක confirm වුණා කියලා pickup එකට සූදානම් කියන්න බැහැ. යන්න කලින් pickup message එක බලන්න, නැත්නම් කඩෙන් තහවුරු කරගන්න.",
    "si-Latn": "Order eka confirm una kiyala pickup ekata ready kiyanna ba. Pickup message eka balanna. Eka nathnam yanna kalin shop eken confirm karaganna.",
    "ta": "ஆர்டர் உறுதியான செய்தி மட்டும் பொருள் பெறத் தயாராகிவிட்டது என்று அர்த்தமில்லை. கிளம்பும் முன் பொருளைப் பெறலாம் என்ற செய்தியைப் பாருங்கள் அல்லது கடையிடம் உறுதி செய்யுங்கள்.",
}


def pickup_confirmation_notice_locale(message):
    if not isinstance(message, str) or len(message) > 225:
        return None
    text = " ".join(unicodedata.normalize("NFC", message).translate(_NOTICE_DASHES).casefold().split())
    text = text.rstrip(" .!?？")
    return next((locale for locale, patterns in _NOTICE_PATTERNS.items()
                 if any(pattern.fullmatch(text) for pattern in patterns)), None)


def pickup_confirmation_notice_reply(locale):
    return _NOTICE_REPLY[locale]


def pickup_request_kind(message, *, allow_counter_collection=True):
    text = unicodedata.normalize("NFC", message)
    if is_cod_collection_question(text):
        return None
    if _HANDOFF.search(text):  # Leave seller-contact consent to its own route.
        return None
    counter_collection = None
    if not (_PICKUP.search(text) or (_COLLECT.search(text) and _COUNTER.search(text))):
        if (not allow_counter_collection or _COUNTER_OTHER_TRANSACTION.search(text)
                or _NON_SHOP_COUNTER.search(text)):
            return None
        counter_collection = _SI_LATN_COUNTER_COLLECTION.search(text)
        if not counter_collection or not (counter_collection["shop"] or counter_collection["detail"]):
            return None
    if _ACTION.search(_DECLINES_ACTION.sub(" ", text)):
        return "action"
    if _READY.search(text):
        return "ready"
    if not (counter_collection or _QUESTION.search(text)):
        return None
    # "Instead of paying the courier fee" is not a second question. An
    # independently stated ordinary delivery-price question retains its route.
    for clause in re.split(r"[?!;\n.]+", text):
        if _DELIVERY.search(clause) and _COST.search(clause) and not _EXCLUDING.search(clause):
            return None
    return "carrier" if _CARRIER_COLLECTS.search(text) or _CARRIER_LOCATION.search(text) else "information"


def pickup_reply_locale(message, fallback):
    if re.search(r"[\u0d80-\u0dff]", message):
        return "si"
    if re.search(r"[\u0b80-\u0bff]", message):
        return "ta"
    if _SINGLISH.search(message) or _SI_LATN_COUNTER_COLLECTION.search(message):
        return "si-Latn"
    return fallback if fallback in _WORDING else "en"


def pickup_feasibility_text(kind, locale, location=None, note=""):
    text = _WORDING.get(locale, _WORDING["en"])
    if kind in {"action", "ready", "carrier"}:
        return text[kind]
    # Explicitly published pickup arrangements can be at a third-party
    # counter even if the shop itself has no visitor-facing premises.
    if note:
        return text["known"].format(note=note)
    if isinstance(location, dict) and location.get("isOnlineOnly") is True:
        return text["online"]
    return text["unknown"]
