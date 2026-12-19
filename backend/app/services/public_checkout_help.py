"""Recognize requests for instructions, not consent to begin checkout."""
import re


_EXPLICIT_ACTION = re.compile(
    r"^(?:yes[\s,!.]+)?(?:please\s+)?(?:"
    r"(?:add|put)\s+.{1,90}?\s+to\s+(?:my|the)\s+(?:cart|basket)\b|"
    r"(?:place|submit|confirm)\s+(?:my|the|this)\s+order\b|"
    r"buy\s+(?:one|two|this|that|it|\d+)\b|order\s+(?:one|two|this|that|it|\d+)\b)", re.I,
)
_EN_PROCESS = re.compile(
    r"\b(?:check[ -]?out|ordering|purchasing)\s+(?:steps?|process|procedure|instructions|guide)\b|"
    r"\b(?:steps?|process|procedure|instructions)\s+(?:for|to|before)\s+(?:check[ -]?out|ordering|purchasing)\b|"
    r"\bhow\s+(?:(?:does|does your|would|will)\s+(?:the\s+|your\s+)?check[ -]?out\s+(?:work|happen)|"
    r"(?:do|can|would|should)\s+i\s+(?:check[ -]?out|order|(?:place|submit)\s+(?:an?|my)\s+order))\b|"
    r"\b(?:explain|walk me through)\s+(?:how\s+)?(?:the\s+)?(?:check[ -]?out|ordering)(?:\s+works)?\b|"
    r"\b(?:what|which)\s+.{0,65}?\b(?:would|does|will)\s+(?:my\s+|the\s+)?check[ -]?out\s+(?:need|require)\b|"
    r"\bwhat\s+(?:the\s+)?check[ -]?out\s+(?:would|does|will)\s+(?:need|require)\b|"
    r"\b(?:what|which)\s+details\b.{0,45}\b(?:need|provide|enter|give)\b.{0,35}"
    r"\b(?:to\s+(?:buy|purchase|order)|at\s+check[ -]?out)\b|"
    r"\b(?:delivery|payment)\s+(?:selection|choice)\b.{0,65}\b(?:before|after)\s+(?:the\s+)?(?:final\s+)?confirm(?:ation)?\b", re.I,
)
_EN_ORDER = re.compile(r"\b(?:check[ -]?out|orders?|ordering|buy|bought|purchas\w*)\b", re.I)
_EN_HELP = re.compile(
    r"\b(?:next steps?|steps? to (?:buy|order)|process|instructions|at what step)\b|"
    r"\b(?:what (?:would happen|happens)|what would i need|do i have to confirm|"
    r"before (?:the )?final confirmation|same as confirming)\b", re.I,
)
_EN_HYPOTHETICAL = re.compile(
    r"\b(?:if i|before i (?:decide|buy|order)|later|only (?:asked|asking|want to know)|"
    r"just (?:asking|checking)|not (?:buying|ordering|confirming)|"
    r"don'?t (?:place|order|buy|add|start|confirm)|do not (?:place|order|buy|add|start|confirm)|"
    r"haven'?t (?:agreed|decided)|without (?:adding|buying|ordering|creating|placing))\b", re.I,
)
_TAMIL_TOPIC = re.compile(
    r"ஆர்டர|வாங்கு(?:ம்|வது|வதற்கு|வதற்கான)|வாங்கினால்|வாங்கவில்லை|வாங்கலாம்|வாங்க\s+எத்தகைய|"
    r"இறுதி ஒப்புதலுக்கு முன்பு.{0,38}விநியோக|செக்\s*அவுட்|check[ -]?out", re.I,
)
_TAMIL_HELP = re.compile(
    r"படிகள?|அடுத்து என்ன|அடுத்த படி|முறை(?:கள்)? மட்டும்|வாங்கும் முறை|செயல்முறை|"
    r"எந்தக் கட்ட|எந்த கட்ட|விவரங்கள் வேண்டும்|வாங்குவதற்கான விவரங்|எத்தகைய விவர|தனிப் படி|விளக்க|"
    r"முறையைச் சொல்ல|மொத்த விலை.{0,55}ஆர்டர் போடாமல்|"
    r"உறுதிப்படுத்த ஒரு|என் இறுதி ஒப்புதலுக்கு|உறுதியாகக் கருதப்படுமா|"
    r"எப்படி\s+(?:ஆர்டர்\s+(?:செய்ய|போட|வை)|வாங்க)|(?:ஆர்டர்\s+(?:செய்வது|போடுவது)|வாங்குவது)\s+எப்படி", re.I,
)
_SINHALA_TOPIC = re.compile(r"ඇණවු[ම්ම]|මිලදී ගැන|චෙක්\s*අවුට්|check[ -]?out", re.I)
_SINHALA_HELP = re.compile(
    r"පියවර|ක්‍රියාවලිය|මොන විස්තර|මොනවා කරන්න|මොනවද කරන්න|ඊළඟට|තහවුරු කරන්නේ|"
    r"ඇණවු[ම්ම].{0,12}(?:දාන්නේ|කරන්නේ) කොහොම|කොහොමද.{0,16}ඇණවු[ම්ම].{0,12}(?:දාන්නේ|කරන්නේ)", re.I,
)
_SINGLISH_TOPIC = re.compile(
    r"\b(?:check[ -]?out\s+ek[aey]|order\s+(?:(?:ekak?\s+)?(?:karann\w*|dann\w*)|eka\s+(?:steps?|process))|"
    r"(?:badu|item|product)\s+gann\w*)\b", re.I,
)
_SINGLISH_HELP = re.compile(
    r"\b(?:kohomad[ae]|komad[ae]|kohom|widiy\w*|vidiy\w*|piyawar\w*|"
    r"steps?|process|monawad[ae]\s+(?:karanna|one|on[eai]da))\b", re.I,
)


# A comma followed by 3 digits can be normal grouping in a bulk quantity.
# Do not tell shoppers that "1,500 items" are a fractional count.
_FRACTIONAL_COUNT = r"\d{1,7}(?:\.\d{1,5}|,\d{1,2})(?![\d.,])"
_QUANTITY_FRACTION = re.compile(
    r"(?<![\w.,])" + _FRACTIONAL_COUNT
    + r"\s*(?:units?|items?|pieces?|qty|ඒකක|අයිටම්|அலகு(?:கள்)?|எண்ணிக்கை)(?=$|[\s.?!,])"
    + r"|(?:quantity|qty|pramanaya|ප්‍රමාණය|எண்ணிக்கை)\s*[:=]?\s*" + _FRACTIONAL_COUNT,
    re.I,
)
_TAMIL_QUANTITY_HELP = re.compile(r"தந்தால்|குறைத்தோ|கூட்டியோ|முழு எண்|ஆர்டர் செய்யாமல்|ஆர்டர் செய்யாதீர்கள்")
_SINHALA_QUANTITY_HELP = re.compile(r"දැම්මොත්|ලියුවොත්|ඇණවුම් නොකර|ඇණවුම් කරන්න එපා|වට කරනවද|මුළු ප්‍රමාණය")
_ROMAN_QUANTITY_HELP = re.compile(r"\b(?:dam[m]?oth|kiwwoth|order karanna epa|round karanwada|sampoorna gananak)\b", re.I)


def checkout_quantity_help_locale(message):
    clean = message.strip().casefold().replace("’", "'")
    if _EXPLICIT_ACTION.search(clean) or not _QUANTITY_FRACTION.search(clean):
        return None
    if _TAMIL_QUANTITY_HELP.search(clean):
        return "ta"
    if _SINHALA_QUANTITY_HELP.search(clean):
        return "si"
    if _ROMAN_QUANTITY_HELP.search(clean):
        return "si-Latn"
    if _EN_HYPOTHETICAL.search(clean) or re.search(r"\b(?:round(?:ed|ing)?|must i use|allow decimals)\b", clean):
        return "en"
    return None


CHECKOUT_QUANTITY_HELP = {
    "en": "Use a whole quantity, such as 1 or 2. I haven’t changed your basket or placed an order.",
    "ta": "1 அல்லது 2 போன்ற முழு எண்ணிக்கை மட்டும். உங்கள் கூடையை மாற்றவில்லை; ஆர்டரும் செய்யவில்லை.",
    "si": "1 හෝ 2 වගේ මුළු ප්‍රමාණයක් දෙන්න. බාස්කට් එක වෙනස් කළේ නැහැ; ඇණවුමක් දැම්මෙත් නැහැ.",
    "si-Latn": "1 hari 2 hari wage sampoorna quantity ekak denna. Cart eka wenas kale na; order ekak damme na.",
}


def checkout_help_locale(message):
    """Return a local help locale, or no match when normal shopping should handle it."""
    clean = message.strip().casefold().replace("’", "'")
    if _EXPLICIT_ACTION.search(clean):
        return None
    if _TAMIL_TOPIC.search(clean) and _TAMIL_HELP.search(clean):
        return "ta"
    if _SINHALA_TOPIC.search(clean) and _SINHALA_HELP.search(clean):
        return "si"
    if _SINGLISH_TOPIC.search(clean) and _SINGLISH_HELP.search(clean):
        return "si-Latn"
    if _EN_PROCESS.search(clean) or (_EN_ORDER.search(clean) and _EN_HELP.search(clean)
                                     and _EN_HYPOTHETICAL.search(clean)):
        if re.search(r"[\u0b80-\u0bff]", clean):
            return "ta"
        if re.search(r"[\u0d80-\u0dff]", clean):
            return "si"
        return "en"
    return None


CHECKOUT_HELP = {
    "en": (
        "Choose the item, option and quantity. When you’re ready, review the delivery details, "
        "payment method and total, then confirm to place your order. I haven’t changed your basket or placed an order."
    ),
    "ta": (
        "பொருள், வகை, எண்ணிக்கையைத் தேர்ந்தெடுங்கள். வாங்கத் தயாரானதும் விநியோக விவரங்கள், "
        "பணம் செலுத்தும் முறை, மொத்தத் தொகையைப் பாருங்கள். உங்கள் இறுதி ஒப்புதல் கிடைத்த பிறகே ஆர்டர் செய்யப்படும். "
        "இப்போது உங்கள் கூடையை மாற்றவில்லை; ஆர்டரும் செய்யவில்லை."
    ),
    "si": (
        "භාණ්ඩය, විකල්පය සහ ප්‍රමාණය තෝරන්න. මිලදී ගන්න සූදානම් වුණාම බෙදාහැරීමේ විස්තර, "
        "ගෙවීමේ ක්‍රමය සහ මුළු මුදල බලලා ඇණවුම තහවුරු කරන්න. "
        "දැනට බාස්කට් එක වෙනස් කළේ නැහැ; ඇණවුමක් දැම්මෙත් නැහැ."
    ),
    "si-Latn": (
        "Item eka, option eka saha pramanaya thoranna. Ganna ready unama delivery details, payment method saha "
        "total eka balala order eka confirm karanna. Dan cart eka wenas kale na; order ekak damme na."
    ),
}
