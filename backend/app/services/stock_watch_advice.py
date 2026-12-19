"""Explain stock-watch behavior without starting, stopping or running a watch."""

import re
import unicodedata


WATCH_LIFETIME_DAYS = 30
_QUOTES = str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"'})


_STOCK_WATCH_STOP = {
    "stop alerts": "en",
    "දැනුම්දීම් නවත්වන්න": "si",
    "alerts nawaththanna": "si-Latn",
    "அறிவிப்புகளை நிறுத்துங்கள்": "ta",
}

_LOCAL_STOCK_WATCH_STOP_ACK = {
    "si": "තොග දැනුම්දීම් නතර කළා.",
    "si-Latn": "Stock alerts nawaththuwa.",
    "ta": "கையிருப்பு அறிவிப்புகள் நிறுத்தப்பட்டன.",
}


def stock_watch_stop_locale(text):
    # Just the whole command. Quotes, questions, negation and extra words
    # are not consent to stop a watch.
    return _STOCK_WATCH_STOP.get(unicodedata.normalize("NFC", text).strip().casefold())


def local_stock_watch_stop_ack(locale):
    return _LOCAL_STOCK_WATCH_STOP_ACK[locale]


def _plain(text):
    return " ".join(unicodedata.normalize("NFC", text).translate(_QUOTES).casefold().split())


_WATCH = re.compile(
    r"\b(?:(?:stock|restock|availability|chat|saved) (?:watch|alerts?)|"
    r"(?:watch|alerts?) (?:eka|ekak|on|for this item))\b"
    r"|තොග දැනුම්දී|stock දැනුම්|கையிருப்பு அறிவிப்ப"
)
_AGAIN = re.compile(
    r"\b(?:next time|message (?:us |you )?again|when i (?:next )?(?:message|chat)|"
    r"msg dunnama|ayeth message)\b|(?:ආපහු|ආයෙත්)\s*(?:message|පණිවිඩ)|නැවත message|மீண்டும் செய்தி"
)
_PROACTIVE = re.compile(
    r"\b(?:automatic\w*|proactive\w*|without (?:me )?(?:messaging|another message)|"
    r"(?:will|do) you (?:send|message|notify))\b|ස්වයංක්‍රීය|தானாக"
)
_STOCK_EVENT = re.compile(r"\b(?:restock(?:s|ed|ing)?|back in stock|next stock|new stock|aluth stock|product\s+awa)\b|භාණ්ඩය ආවොත්|product එක ආවොත්|மீண்டும் கையிரு")
_RESERVE = re.compile(r"\b(?:reserv\w*|hold|held)\b|වෙන් (?:කර|වෙන|වෙයි)|ஒதுக்கி|முன்பதிவு")
_CONTACT = re.compile(r"\b(?:calls?|phone call|sms|text message)\b|දුරකථන ඇමතුම|தொலைபேசி அழைப்பு|குறுஞ்செய்தி")
_VARIANT = re.compile(r"\b(?:variants?|colou?rs?|skus?|sizes?)\b|වර්ණය|පාට|நிறம்|அளவு")
_DATE = re.compile(
    r"\b(?:supplier|incoming date|arrival date|restock date|"
    r"when (?:will|do) (?:you|(?:new )?stock|the next batch) (?:restock|arrive|come))\b"
    r"|සැපයුම්කරු|එන දිනය|வழங்குநர்|வரும் தேதி"
)
_WINDOW = re.compile(r"\b(?:\d{1,3} days?|window|expire\w*|expiration|how long|indefinite\w*)\b|දවස්|කල් ඉකුත්|நாட்கள்|காலாவதி")
_ASK = re.compile(
    r"[?？]|\b(?:can|could|does|do|will|is|what|when|how|puluwanda|weida|wenawada|da)\b"
    r"|පුළුවන්ද|කියනවද|එනවද|වෙයිද|முடியுமா|வருமா|என்ன|எப்போது"
)
_STANDALONE_ACTION = re.compile(
    r"^(?:please\s+)?(?:notify me|stop alerts|unsubscribe|turn (?:it|alerts?) off)[ .!]*$"
)
_ACTUAL_ACTION = re.compile(
    r"\b(?:please|just|now) (?:start|enable|create|set up|subscribe(?: me)? to|cancel|stop|turn off) "
    r"(?:my |the |a |this )?(?:(?:stock )?watch|(?:stock )?alerts?|orders?)\b"
    r"|(?:^|[.!?;])\s*(?:also\s+)?(?:cancel my order|stop alerts now|notify me now|unsubscribe me)\b"
)
_STOP = re.compile(r"\bstop alerts\b")
# A buyer can ask about the actual label before choosing to use it. Keep
# this separate from the standalone control and from a later order action.
_STOP_LABEL = r"(?:the (?:(?:words|command|button|control|option) )?)?['\"]?stop alerts\b"
_STOP_HYPOTHETICAL = re.compile(
    rf"\b(?:if i (?:type|send|say|use|write|tap|click(?: on)?|press|select) {_STOP_LABEL}"
    rf"|(?:what happens|what (?:does|will|would)|does|will|would) "
    rf"(?:(?:sending|typing|tapping|clicking(?: on)?|pressing|selecting) )?{_STOP_LABEL}"
    r"|how (?:can|do) i stop alerts|stop alerts['\"]? kiyala (?:type|send) karoth)\b"
    r"|stop alerts['‘’\"]? කියලා (?:type|send|එව්වොත්)"
    r"|stop alerts['‘’\"]? என்று (?:அனுப்பினால்|தட்டச்சு செய்தால்)"
)
_STOP_TAIL = re.compile(
    r"(?:just (?:asking|checking)|information only|only asking|do not stop it|don't stop it|no action|"
    r"විස්තර විතරයි|දැනට stop කරන්න එපා|தகவல் மட்டும்|இப்போது நிறுத்த வேண்டாம்)(?:[ .!,;?]|$)"
)
_ROMANIZED = frozenset({
    "eka", "ekak", "ekata", "dunnama", "awoth", "weida", "wenawada", "puluwanda", "aluth",
    "balapu", "eni", "kiyala", "karoth", "ayeth", "mama", "mata", "unama",
})


def _is_stop_advice(text):
    """Treat only a hypothetical command, never a command followed by an action."""
    if not _STOP.search(text):
        return False
    parts = re.split(r"[?？]", text, maxsplit=1)
    question = parts[0]
    if not _STOP_HYPOTHETICAL.search(question) or _ACTUAL_ACTION.search(question):
        return False
    if len(parts) == 1:
        return not re.search(r"[.!;]", question) and bool(_ASK.search(question))
    tail = parts[1].strip()
    while tail:
        note = _STOP_TAIL.match(tail)
        if not note:
            return False
        tail = tail[note.end():].lstrip(" ,.;!")
    return True


def stock_watch_advice_topic(message):
    text = _plain(message)
    if _STANDALONE_ACTION.fullmatch(text):
        return None
    if _is_stop_advice(text):
        return "stop"
    if _STOP.search(text) or _ACTUAL_ACTION.search(text) or not _ASK.search(text):
        return None
    watch, again = bool(_WATCH.search(text)), bool(_AGAIN.search(text))
    proactive, event = bool(_PROACTIVE.search(text)), bool(_STOCK_EVENT.search(text))
    variant = bool(_VARIANT.search(text))
    if not (watch or again and (variant or event and proactive) or event and proactive):
        return None
    if _CONTACT.search(text):
        return "contact"
    if _RESERVE.search(text):
        return "reserve"
    if _DATE.search(text) and event:
        return "supplier-date"
    if variant and (watch or again):
        return "variant"
    if watch and _WINDOW.search(text) and not proactive:
        return "window"
    if again or proactive:
        return "next"
    return None


def stock_watch_advice_locale(message, stored="en"):
    if re.search(r"[\u0d80-\u0dff]", message):
        return "si"
    if re.search(r"[\u0b80-\u0bff]", message):
        return "ta"
    tokens = set(re.findall(r"[a-z]+", _plain(message)))
    if len(tokens & _ROMANIZED) >= 2:
        return "si-Latn"
    return stored if stored in {"en", "si", "si-Latn", "ta"} else "en"


_TEXT = {
    "next": (
        "A saved watch can check for a match when you message this chat again within {days} days. "
        "An update before then isn’t guaranteed.",
        "Watch එක සේව් කළාට පස්සේ දවස් {days} ඇතුළත මේ chat එකට ආයෙත් message කළොත් බලන්න පුළුවන්. "
        "ඒ අතරේ message එකක් එන බවට පොරොන්දුවක් නැහැ.",
        "Watch eka save karapu dawase idan dawas {days} athulatha me chat ekata ayeth message kaloth balanna puluwan. "
        "Ita kalin message ekak enawa kiyala guarantee na.",
        "சேமித்ததிலிருந்து {days} நாட்களுக்குள் இந்த அரட்டையில் மீண்டும் செய்தி அனுப்பினால் பொருத்தம் பார்க்கலாம். "
        "அதற்கு முன் அறிவிப்பு கிடைக்கும் என்று உறுதியில்லை.",
    ),
    "window": (
        "A saved stock watch lasts up to {days} days from when it’s saved. It stops counting after that.",
        "Watch එක සේව් කළ දවසේ ඉඳන් දවස් {days} ඇතුළත විතරයි ක්‍රියාත්මක. ඊට පස්සේ පරණ watch එක කල් ඉකුත් වෙනවා.",
        "Watch eka save karapu dawase idan dawas {days} athulatha witharai. Ita passe parana watch eka expire wenawa.",
        "சேமித்த நாளிலிருந்து {days} நாட்கள் வரை மட்டுமே கையிருப்பு அறிவிப்பு செயலில் இருக்கும். அதன் பிறகு அது காலாவதியாகும்.",
    ),
    "reserve": (
        "A stock watch does not reserve a unit or place an order.",
        "Stock watch එකෙන් භාණ්ඩයක් වෙන් කරන්නේ නැහැ. ඒකෙන් ඇණවුමක් දාන්නෙත් නැහැ.",
        "Stock watch eka save kalata unit ekak reserve wenne na. Order ekak watenneth na.",
        "கையிருப்பு அறிவிப்பு ஒரு பொருளை ஒதுக்காது; ஆர்டரும் இடாது.",
    ),
    "stop": (
        "Sending ‘stop alerts’ clears the stock watch without cancelling an order. Asking about it changes nothing.",
        "‘stop alerts’ කියලා එව්වොත් නවතින්නේ stock watch එක විතරයි. Order එක අහෝසි කරන්නේ නැ. මේ ප්‍රශ්නයෙන් කිසිවක් නවත්වලා නැහැ.",
        "‘stop alerts’ kiyala ewuwoth stock watch eka witharai nawathinne. Order eka cancel wenne na. Me prashnen mukuth wenas kale na.",
        "‘stop alerts’ என்று அனுப்பினால் கையிருப்பு அறிவிப்பு மட்டும் நிற்கும்; ஆர்டர் ரத்தாகாது. கேள்வி கேட்டதால் எதுவும் மாறவில்லை.",
    ),
    "variant": (
        "The watch checks for listing matches. A new colour doesn’t confirm the selected variant is in stock.",
        "Watch එකෙන් බලන්නේ ගැළපෙන listings තියෙනවද කියලා. වෙන වර්ණයක් ආවා කියලා ඔයා තෝරපු variant එක stock කියලා තහවුරු වෙන්නේ නැහැ.",
        "Watch eka balanne galapena listings. Aluth colour ekak awa kiyala oya balapu selected variant eka stock kiyala confirm wenne na.",
        "அறிவிப்பு பொருந்தும் பட்டியல்களைப் பார்க்கும். வேறு நிறம் வந்ததால் நீங்கள் தேர்ந்தெடுத்த வகை கையிருப்பில் உள்ளது என்று உறுதியாகாது.",
    ),
    "contact": (
        "Stock watches don’t place phone calls or send SMS. A stock update, if available, appears in your chat.",
        "Stock watch එකෙන් වෙනම phone call එකක් නැ. SMS එකක් එවන්නෙත් නැහැ. Update එකක් ආවොත් ඒක මේ chat එකේමයි.",
        "Stock watch eka nisa phone call ekak enne na, SMS ewanneth na. Update ekak nam me chat ekema penne.",
        "கையிருப்பு அறிவிப்பு தொலைபேசியில் அழைக்காது, SMS அனுப்பாது. தகவல் இருந்தால் அது இந்த அரட்டையிலேயே வரும்.",
    ),
    "supplier-date": (
        "A stock watch doesn’t tell us the supplier’s restock date. I cannot confirm a date from the watch.",
        "Stock watch එකෙන් සැපයුම්කරු stock එවන දිනය කියන්න බැහැ. ඒ දිනය තහවුරු කරන්න බැහැ.",
        "Stock watch eken supplier restock date eka confirm karanna ba. Date ekak guess karanne na.",
        "கையிருப்பு அறிவிப்பு வழங்குநரின் மறுவரவு தேதியைச் சொல்லாது. அதிலிருந்து தேதியை உறுதிப்படுத்த முடியவில்லை.",
    ),
}


def stock_watch_advice_text(topic, locale):
    index = {"en": 0, "si": 1, "si-Latn": 2, "ta": 3}.get(locale, 0)
    return _TEXT[topic][index].format(days=WATCH_LIFETIME_DAYS)
