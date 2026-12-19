"""A whole pre-order doorstep-cash vs transfer question is not a payment choice."""
import re
import unicodedata

from app.services.private_payment_reply import safe_public_payment_policy
from app.services.shopper_reply_claims import has_unproven_action_claim
from app.services.shopping_private_history import has_private_payment_value



# Compose a doorstep payment clause with a separate prepay-transfer clause.
# The slot patterns are individually bounded and never consume arbitrary
# residue (for instance a fee, an existing order or a request to act).
_EN_ACTOR = r"(?:the |your )?(?:courier|delivery driver|delivery person)"
_EN_ARRIVAL = (
    r"(?:at (?:the|my|your) (?:door|doorstep)|on delivery|"
    r"(?:once|when|after) (?:it|(?:the |my )?(?:parcel|package|item|delivery)) "
    r"(?:arrives|comes|gets here|is delivered))"
)
_EN_CASH = (
    rf"(?:(?:pay|settle(?: up)? with) {_EN_ACTOR}(?: (?:in|with) cash)?(?: {_EN_ARRIVAL})?"
    rf"|(?:pay|settle)(?: it| the bill)?(?: later)? {_EN_ARRIVAL}"
    rf"|(?:pay|settle(?: the bill)?) (?:in |with )?cash(?: (?:to|with) {_EN_ACTOR})? {_EN_ARRIVAL}"
    rf"|(?:pay|settle) (?:in |with )?cash (?:to|with) {_EN_ACTOR}(?: {_EN_ARRIVAL})?"
    rf"|(?:give|hand) {_EN_ACTOR} cash(?: {_EN_ARRIVAL})?"
    rf"|(?:use|pay by) (?:cash on delivery|cod))"
)
_EN_DOOR = rf"(?:(?:can|could|may) (?:i|we)|is it possible to) {_EN_CASH}"
_EN_NOW = r"(?:now|first|before delivery|in advance|up[ -]?front)"
_EN_TENDER = r"(?:(?:a|the) )?(?:bank )?transfer"
_EN_T_ACTION = (
    rf"(?:(?:make|do|send) {_EN_TENDER}|transfer (?:the )?(?:money|payment)"
    r"(?: (?:by|via) bank transfer)?|send (?:(?:the )?(?:money|payment)|it) (?:by|via) bank transfer"
    r"|pay (?:by|via|with) bank transfer)"
)
_EN_T_GERUND = (
    rf"(?:(?:making|doing|sending) {_EN_TENDER}|transferring (?:the )?(?:money|payment)"
    r"(?: (?:by|via) bank transfer)?|sending (?:(?:the )?(?:money|payment)|it) (?:by|via) bank transfer"
    r"|paying (?:by|via|with) bank transfer)"
)
_EN_DUE = (
    rf"(?:(?:do (?:i|we) (?:need|have) to|must (?:i|we)|(?:am i|are we) required to) "
    rf"(?:{_EN_NOW} )?{_EN_T_ACTION}(?: {_EN_NOW})?"
    rf"|is (?:(?:(?:a|the|an) )?(?:{_EN_NOW} )?(?:bank )?transfer|{_EN_T_GERUND}) "
    rf"(?:required|mandatory|necessary|compulsory)(?: {_EN_NOW})?)"
)
_EN_ALT = rf"(?:{_EN_T_GERUND}|having to {_EN_T_ACTION})(?: {_EN_NOW})?"

_SI_NOW = r"(?:දැන්ම?|කලින්|ඉස්සෙල්ලා|පෙර)"
_SI_ARRIVAL = (
    r"(?:(?:බඩු|පාර්සලය|පාර්සල් එක|බඩුව)(?: ගෙදරට)? |(?:ගෙදරට|දොරකඩට) )"
    r"(?:ආවම|එනකොට|ගෙනාවම|ලැබුණාම|ලැබුනම|ආවට පස්සේ|ලැබුණට පස්සේ)"
)
_SI_ACTOR = r"(?:කුරියර්(?: එක| කෙනා| අයියා)?ට|ඩිලිවරි එකට|courier එකට)"
_SI_TENDER = r"(?:සල්ලි|මුදල්|cash|නගද මුදල්)"
_SI_PAY = r"(?:දෙන්න|ගෙවන්න)"
_SI_DOOR = (
    rf"(?:(?:{_SI_ARRIVAL}(?: {_SI_ACTOR})?|{_SI_ACTOR}(?: {_SI_ARRIVAL})?)"
    rf" {_SI_TENDER} {_SI_PAY}(?: පු[ළල]ුවන් ?ද| හරිද|ද)|(?:cod|cash on delivery) (?:ද|හරිද|තියෙනවද))"
)
_SI_T_SOURCE = r"(?:bank transfer(?: එකක්)?|බැංකු මාරුවක්|බැංකු මාරු කිරීමක්)"
_SI_T_BANK = r"(?:බැංකුවෙන්|බැංකුවට|bank එකට)"
_SI_T_DO = (
    rf"(?:{_SI_T_SOURCE} කරන්න|{_SI_T_BANK}(?: {_SI_NOW})?"
    rf"(?: (?:සල්ලි|මුදල්) (?:මාරු කරන්න|යවන්න|දාන්න)| ගෙවන්න))"
)
_SI_DUE = (
    rf"(?:(?:{_SI_NOW} )?{_SI_T_DO}(?:ම)?(?: ඕන ?ද| ඕනෙ ?ද| ඕනෑද| අනිවාර්යද| ඕනමද| වෙනවද)"
    rf"|{_SI_T_SOURCE} (?:ද|අනිවාර්යද|ඕනද))"
)
_SI_OPTION = (
    rf"(?:{_SI_DUE}|(?:{_SI_NOW} )?{_SI_T_DO} පු[ළල]ුවන් ?ද|"
    rf"{_SI_T_SOURCE} (?:හරිද|තියෙනවද|කරනවද))"
)
_SI_ALT = (
    rf"(?:{_SI_NOW} )?(?:{_SI_T_SOURCE} කරනවා|"
    rf"{_SI_T_BANK} (?:සල්ලි|මුදල්) (?:මාරු කරනවා|යවනවා|දානවා)|{_SI_T_BANK} ගෙවනවා)"
)

_SL_NOW = r"(?:danma|dan|kalin|issella)"
_SL_ARRIVAL = (
    r"(?:(?:parcel eka|badu|item eka)(?: gedarata)? |(?:gedarata|dorata) )"
    r"(?:awama|aawama|labunama|lebunama|genawama|enakota|awata passe)"
)
_SL_ACTOR = r"(?:courier(?: eka)? ?ta|delivery (?:driver|person)(?: eka)? ?ta)"
_SL_DOOR = (
    rf"(?:(?:{_SL_ARRIVAL}(?: {_SL_ACTOR})?|{_SL_ACTOR}(?: {_SL_ARRIVAL})?)"
    r" (?:cash|salli|mudal) (?:denna|gewanna)(?: puluwan ?da| hari ?da|da)"
    r"|(?:cod|cash on delivery) (?:thiyenawa ?da|thiyen ?da|hari ?da))"
)
_SL_T_SOURCE = r"(?:bank transfer(?: ekak)?|transfer ekak)"
_SL_T_BANK = r"(?:bank ekata|bank eken)"
_SL_T_DO = (
    rf"(?:{_SL_T_SOURCE} karanna|{_SL_T_BANK}(?: {_SL_NOW})? (?:salli |mudal )?(?:yawanna|danna|gewanna))"
)
_SL_DUE = (
    rf"(?:(?:{_SL_NOW} )?{_SL_T_DO}(?:ma)? (?:ona|one|oni|onema|aniwarya) ?da"
    rf"|{_SL_T_SOURCE} (?:ona|one|aniwarya) ?da)"
)
_SL_ALT = rf"(?:{_SL_NOW} )?(?:{_SL_T_SOURCE} karanawa|{_SL_T_BANK} (?:salli |mudal )?(?:yawanawa|danawa|gewanawa))"
_SL_IF_UNAVAILABLE = (
    rf"(?:{_SL_NOW} )?(?:{_SL_T_DO} bari ?(?:nam|unoth)|{_SL_T_SOURCE} (?:bari|nathi|na) ?nam)"
)

_TA_NOW = r"(?:இப்போதே|இப்பவே|முன்கூட்டியே|முன்பே|முதலில்)"
_TA_ARRIVAL = (
    r"(?:(?:பார்சல்|பொதி|பொருள்)(?: (?:வீட்டில்|வீட்டுக்கு|கையில்))? "
    r"(?:வந்ததும்|வந்த பிறகு|கிடைத்ததும்|கிடைக்கும்போது|கிடைத்த பிறகு|பெற்றதும்|பெற்ற பிறகு)|"
    r"(?:வீட்டுக்கு|வாசலுக்கு) வந்ததும்|(?:வாங்கும்போது|கிடைக்கும்போது|பெறும்போது))"
)
_TA_ACTOR = r"(?:கூரியரிடம்|கூரியருக்கு|கொண்டு வருபவரிடம்|டெலிவரி செய்பவரிடம்)"
_TA_PAY = (
    r"(?:(?:பணம்|பணத்தை(?:ச்|க்|த்)?|காசு|ரொக்கம்|cash) (?:நேரில் )?(?:கொடுக்கலாமா|குடுக்கலாமா|தரலாமா|"
    r"கொடுக்க முடியுமா|செலுத்தலாமா)|(?:ரொக்கமாக|பணமாக)(?:ச்|க்|த்)? (?:செலுத்தலாமா|கட்டலாமா|கொடுக்கலாமா))"
)
_TA_DOOR = rf"(?:{_TA_ARRIVAL}(?: {_TA_ACTOR})?|{_TA_ACTOR}(?: {_TA_ARRIVAL})?) {_TA_PAY}"
_TA_T_DO = (
    r"(?:வங்கி(?:ப்)? பரிமாற்றம் செய்ய|(?:வங்கியில்|வங்கி மூலம்) (?:பணம் )?(?:அனுப்ப|செலுத்த)|"
    r"வங்கி(?:ப்)? பரிமாற்றம்)"
)
_TA_DUE = rf"(?:{_TA_NOW} )?{_TA_T_DO} (?:வேண்டுமா|வேணுமா|கட்டாயமா|தேவையா)"
_TA_ALT = (
    rf"(?:{_TA_NOW} )?(?:வங்கி(?:ப்)? பரிமாற்றம் செய்வதற்குப்|(?:வங்கியில்|வங்கி மூலம்) "
    r"(?:பணம் )?(?:அனுப்புவதற்குப்|செலுத்துவதற்குப்)) பதிலாக"
)


def _either(door, transfer_due, connector):
    join = rf"\s*[,?]?\s+{connector}\s+"
    return (rf"{door}{join}{transfer_due}", rf"{transfer_due}{join}{door}")


_ASKS = tuple((locale, re.compile(pattern, re.I)) for locale, patterns in (
    ("en", (
        *_either(_EN_DOOR, _EN_DUE, "or"),
        rf"{_EN_DOOR} (?:instead of|rather than|without) {_EN_ALT}",
        rf"(?:instead of|rather than|without) {_EN_ALT},? {_EN_DOOR}",
    )),
    ("si", (
        *_either(_SI_DOOR, _SI_OPTION, r"(?:නැත්නම්|නැත්තම්|එහෙම නැත්නම්)"),
        # Two complete interrogatives, not two unpunctuated instructions.
        rf"{_SI_DOOR}\s*\?\s*{_SI_OPTION}",
        rf"{_SI_OPTION}\s*\?\s*{_SI_DOOR}",
        rf"{_SI_ALT} වෙනුවට,? {_SI_DOOR}",
    )),
    ("si-Latn", (
        *_either(_SL_DOOR, _SL_DUE, r"(?:nathnam|nattam|naththnam)"),
        rf"{_SL_ALT} (?:wenuwata|venuwata),? {_SL_DOOR}",
        rf"{_SL_IF_UNAVAILABLE},? {_SL_DOOR}",
        rf"{_SL_T_SOURCE} (?:nathuwa|natuwa),? {_SL_DOOR}",
    )),
    ("ta", (
        *_either(_TA_DOOR, _TA_DUE, r"(?:இல்லையென்றால்|இல்லாவிட்டால்|அல்லது)"),
        rf"{_TA_ALT},? {_TA_DOOR}",
        rf"(?:{_TA_NOW} )?(?:வங்கியில் (?:பணம் )?அனுப்பாமல்|வங்கி(?:ப்)? பரிமாற்றம் செய்யாமல்),? {_TA_DOOR}",
    )),
) for pattern in patterns)
_TERSE_EN = re.compile(
    rf"(?:{_EN_CASH},? or {_EN_T_ACTION} {_EN_NOW}|{_EN_T_ACTION} {_EN_NOW},? or {_EN_CASH})", re.I,
)

# The bare option lane has exactly two named methods, never a single payment
# label. A question mark licenses an explicit binary connector; otherwise
# both labels independently need the local interrogative particle.
_LITERAL_COD = r"(?:cod|cash on delivery)"
_LITERAL_BANK = r"(?:bank transfer|advance bank transfer|upfront bank transfer)"
_LITERAL_SI_COD = rf"(?:{_LITERAL_COD}(?: එක)?|බඩු ලැබුණාම මුදල් ගෙවීම)"
_LITERAL_SI_BANK = rf"(?:{_LITERAL_BANK}(?: එකක්?)?|බැංකු මාරුව(?:ක්)?)"
_LITERAL_SL_COD = rf"(?:{_LITERAL_COD}(?: ?eka)?|badu labunama cash)"
_LITERAL_SL_BANK = rf"(?:{_LITERAL_BANK}(?: ?eka| ?ekak)?|bank ekata (?:salli )?transfer)"
_LITERAL_TA_COD = rf"(?:{_LITERAL_COD}|பொருள் வந்ததும் ரொக்கம்|பொருள் வந்ததும் பணம் செலுத்துதல்)"
_LITERAL_TA_BANK = rf"(?:{_LITERAL_BANK}|வங்கி(?:ப்)? பரிமாற்றம்)"


def _two_labels(first, second, separator):
    return rf"(?:{first}{separator}{second}|{second}{separator}{first})"


_BOTH_EN = _two_labels(_LITERAL_COD, _LITERAL_BANK, r"\s+and\s+")
_LITERAL = tuple((locale, re.compile(pattern, re.I), question_required) for locale, pattern, question_required in (
    ("en", _two_labels(_LITERAL_COD, _LITERAL_BANK, r"\s+(?:or|versus|vs[.]?|and)\s+"), True),
    ("en", rf"(?:do you (?:offer|accept) both |are both ){_BOTH_EN}(?: available)?", True),
    ("en", _two_labels(_LITERAL_COD, _LITERAL_BANK, r"\s*\?\s*"), True),
    ("si", _two_labels(_LITERAL_SI_COD, _LITERAL_SI_BANK, r"\s+(?:නැත්නම්|නැත්තම්|හෝ|සහ)\s+"), True),
    ("si", _two_labels(rf"{_LITERAL_SI_COD} ?(?:එක)?ද", rf"{_LITERAL_SI_BANK} ?(?:එක)?ද",
                       r"(?:\s*[,?]\s*|\s+)(?:(?:නැත්නම්|නැත්තම්|හෝ)\s+)?"), False),
    ("si-Latn", _two_labels(_LITERAL_SL_COD, _LITERAL_SL_BANK, r"\s+(?:nathnam|nattam|hari|ho)\s+"), True),
    ("si-Latn", _two_labels(rf"{_LITERAL_SL_COD} ?(?:eka)?da", rf"{_LITERAL_SL_BANK} ?(?:eka)?da",
                            r"(?:\s*[,?]\s*|\s+)(?:(?:nathnam|nattam|or|hari)\s+)?"), False),
    ("ta", _two_labels(_LITERAL_TA_COD, _LITERAL_TA_BANK, r"\s+(?:அல்லது|இல்லையென்றால்|மற்றும்)\s+"), True),
    ("ta", _two_labels(rf"(?:{_LITERAL_COD}[- ]?(?:ஆ|தானா)|பொருள் வந்ததும் ரொக்கமா)",
                       rf"(?:{_LITERAL_BANK}[- ]?(?:ஆ|தானா)|வங்கி(?:ப்)? பரிமாற்றமா)",
                       r"(?:\s*[,?]\s*|\s+)(?:(?:அல்லது|இல்லையென்றால்)\s+)?"), False),
))

_OUTSIDE = re.compile(
    r"\d|\b(?:receipt|refund\w*|waybill|bank details|account number|card number|"
    r"(?:shipping|courier|delivery) (?:fee|charge|cost)s?|"
    r"(?:my|our|this|current|existing|linked) (?:order|payment|receipt)|"
    r"confirm order|place the order|cancel order|switch (?:my |the )?(?:order|payment)|"
    r"already (?:paid|transferred|sent|ordered))\b"
    r"|රිසිට්|ඇණවුම් අංකය|ගාස්තුව|ரசீது|ஆர்டர் எண்|கூரியர் கட்டணம்",
    re.I,
)


def preorder_payment_comparison_locale(message):
    """A finite comparison with neither an instruction nor any linked subject."""
    raw = " ".join(unicodedata.normalize("NFKC", message).split())
    if len(raw) > 240 or _OUTSIDE.search(raw):
        return None
    text = raw.rstrip(" ?.!")
    for locale, pattern in _ASKS:
        if pattern.fullmatch(text):
            return locale
    question = raw.endswith("?")
    if question and _TERSE_EN.fullmatch(text):
        return "en"
    return next((locale for locale, pattern, needs_question in _LITERAL
                 if (question or not needs_question) and pattern.fullmatch(text)), None)


_COD = r"(?:cash on delivery|cod)"
_POSITIVE = re.compile(
    rf"\b{_COD}(?: and bank transfers?)? (?:is |are )?(?:also )?(?:available|accepted|offered|supported|allowed)\b"
    rf"|\b(?:we|the (?:shop|seller)) (?:accepts?|offers?|supports?) {_COD}\b"
    r"|\byou can pay (?:the |your )?(?:courier|delivery driver) in cash\b"
    r"|\b(?:courier|delivery driver) (?:can )?(?:accepts?|collects?|takes?) cash (?:at the door(?:step)?|on delivery)\b"
    r"|(?:බඩු ලැබුණාම|ගෙදරට ගෙනාවම) (?:සල්ලි|මුදල්) (?:ගෙවන්න|දෙන්න) පුළුවන්"
    r"|(?:பொருள்|பார்சல்) வந்ததும் (?:பணம்|ரொக்கம்) செலுத்தலாம்", re.I,
)
_NEGATIVE = re.compile(
    rf"\b(?:no {_COD}|{_COD} (?:is |are )?(?:unavailable|not (?:available|accepted|offered|supported|allowed))"
    rf"|(?:do|does) not (?:accept|offer|support) {_COD})\b"
    r"|(?:බඩු ලැබුණාම|ගෙදරට ගෙනාවම) (?:සල්ලි|මුදල්) (?:ගෙවන්න|දෙන්න) බැහැ"
    r"|(?:பொருள்|பார்சல்) வந்ததும் (?:பணம்|ரொக்கம்) செலுத்த முடியாது", re.I,
)
_RESTRICTED = re.compile(
    rf"\b{_COD} (?:is )?(?:limited to|only (?:in|for|after|when)|excludes?|"
    r"does not (?:cover|apply to)|is excluded for|remains unavailable for)\b"
    r"|\b(?:bank transfers? only|only bank transfers? (?:is |are )?accepted|"
    r"(?:full )?bank transfer (?:is )?required before dispatch)\b", re.I,
)
_EXCLUSIVE_TRANSFER = re.compile(
    r"\b(?:bank transfers? only|only bank transfers? (?:is |are )?accepted|"
    r"(?:we|the (?:shop|seller)) accepts? only bank transfers?)\b", re.I,
)
_SCOPE = re.compile(
    r"\b(?:only (?:in|for|when|after|if)|outside|elsewhere|except|unless|"
    r"for (?:orders|fragile items|selected products|excluded products)|in (?:districts?|areas?))\b"
    r"|(?:පමණයි|විතරයි)|(?:மட்டும்|தவிர)", re.I,
)
_UNPUBLISHABLE = re.compile(
    r"@|https?://|\bwww\.|\b(?:vd|vwb)[ -]?\d+\b|[<>\[\]\u202a-\u202e\u2066-\u2069]"
    r"|(?<!\w)\+?(?:\d[\s()./‐‑‒–—-]*){7,15}(?!\d)"
    r"|\b(?:today|tomorrow|(?:this|next) (?:week|month|sunday|poya)|right now|temporary promotion)\b"
    r"|\b(?:until|expires(?: on)?|valid (?:only )?(?:on|until)) (?:\d{1,2}\b|(?:this|next)\b)"
    r"|(?<!\d)(?:20\d{2}[-/.]\d{1,2}[-/.]\d{1,2}|\d{1,2}[-/.]\d{1,2}[-/.]20\d{2})(?!\d)"
    r"|\b(?:\d{1,2} (?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|"
    r"aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?))\b"
    r"|අද|හෙට|මේ ඉරිදා|ලබන ඉරිදා|இன்று|நாளை|இந்த ஞாயிறு|அடுத்த ஞாயிறு", re.I,
)
_TEXT = {
    "en": ("Here’s the shop’s published payment policy:", "I can’t confirm whether this shop offers cash on delivery instead of a bank transfer."),
    "si": ("කඩේ පළ කළ ගෙවීම් විස්තර:", "බැංකු මාරුවක් වෙනුවට බඩු ලැබුණාම මුදල් ගෙවන්න පුළුවන්ද කියලා තහවුරු කරන්න බැහැ."),
    "si-Latn": ("Shop eka dala thiyena payment policy eka:", "Bank transfer ekak wenuwata badu labunama cash gewanna puluwanda kiyala thahawuru karanna ba."),
    "ta": ("கடை வெளியிட்ட கட்டண விதிமுறை:", "வங்கிப் பரிமாற்றத்திற்குப் பதிலாக பொருள் கிடைத்ததும் பணம் செலுத்த முடியுமா என்பதை உறுதிப்படுத்த முடியவில்லை."),
}


def preorder_payment_comparison_reply(value, locale):
    """Attribute complete terms; never turn a conditional rule into approval."""
    label, unknown = _TEXT[locale]
    if not isinstance(value, str) or not value.strip() or len(value) > 700:
        return unknown
    normalized = unicodedata.normalize("NFKC", value)
    if (_UNPUBLISHABLE.search(normalized) or any(unicodedata.category(c) == "Cc" and c not in "\n\t" for c in value)
            or not safe_public_payment_policy(normalized) or has_private_payment_value(normalized)
            or has_unproven_action_claim(normalized)):
        return unknown
    clauses = re.split(r"[.!?;\n]+", normalized)
    positive = any(_POSITIVE.search(clause) for clause in clauses)
    negative = any(_NEGATIVE.search(clause) for clause in clauses)
    restricted = any(_RESTRICTED.search(clause) or _EXCLUSIVE_TRANSFER.search(clause) for clause in clauses)
    absolute_denial = any((_NEGATIVE.search(clause) or _EXCLUSIVE_TRANSFER.search(clause))
                          and not _SCOPE.search(clause) for clause in clauses)
    if not (positive or negative or restricted) or (positive and absolute_denial):
        return unknown
    return f"{label}\n\n{value}"
