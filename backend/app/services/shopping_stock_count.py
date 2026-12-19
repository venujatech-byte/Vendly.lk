"""Local abstention for complete, explicitly marked private count requests."""
import re
import unicodedata


_SKU = r"sku (?:# *)?[a-z0-9][a-z0-9_.-]{2,31}"
_LABEL_WORD = r"[a-z0-9][a-z0-9_.-]*"
_LABEL = rf"{_LABEL_WORD}(?: {_LABEL_WORD}){{0,7}}"
_MARKED_HEAD = re.compile(rf"(?:{_SKU}|product {_LABEL}): ", re.I)
_EN_TARGET = rf"(?:{_SKU}|(?:this|that) (?:item|product|option))"
_DESTINATION = rf"(?: (?:for|of) {_EN_TARGET})?"
_EXACT = r"(?:stock count|inventory (?:count|quantity|total)|total stock count)"
_UNIT = r"(?:units?|items?|pieces?|bottles?)"
_DEGREE = r"(?:(?:more|less|fewer) than|at least|at most|exactly) [0-9]{1,6}"
_SI_COUNT = r"(?:ගණන|ගාන|ගාණ|ප්‍රමාණය)"
_SI_ASK = r"(?:හරියටම )?(?:කීයද|කීයක්ද|කියන්න)"
_LATN_COUNT = r"(?:ganana|gaana|gana|count(?: eka)?)"
_LATN_ASK = r"(?:keeyada|kiyada|kiyakda|kiyanna(?: puluwanda)?|kiyanda)"

_RULES = tuple((locale, tuple(re.compile(rule, re.I) for rule in rules)) for locale, rules in (
    ("si", (
        rf"(?:(?:මේ|මෙම) (?:භාණ්ඩයේ|විකල්පයේ) )?(?:ගබඩාවේ ඉතිරි|තොගයේ(?: ඉතිරි)?|stock(?: එකේ)?)"
        rf" {_SI_COUNT} {_SI_ASK}",
        r"stock(?: එක)? [0-9]{1,6}(?:කට|ට) (?:වැඩිද|අඩුද)",
    )),
    ("ta", (
        r"(?:இந்த (?:பொருளின்|வகையின்) )?(?:கையிருப்பில்|இருப்பில்) (?:மொத்தம் )?எத்தனை "
        r"(?:அலகுகள்|பொருட்கள்|துண்டுகள்)(?: மீதம்)? (?:உள்ளன|இருக்கின்றன|இருக்கிறது)",
        r"(?:இந்த (?:பொருளின்|வகையின்) )?கையிருப்பின் (?:சரியான |மொத்த )?எண்ணிக்கை (?:என்ன|எவ்வளவு)",
    )),
    ("si-Latn", (
        rf"(?:me (?:item eke|option eke) )?(?:stock(?: eke thiyena)?|ithuru stock|total stock)"
        rf" {_LATN_COUNT} {_LATN_ASK}",
    )),
    ("en", (
        rf"(?:what(?: is|['’]s)|(?:please )?tell me) (?:the )?(?:exact )?{_EXACT}{_DESTINATION}",
        rf"how much (?:stock|inventory) (?:is )?(?:left|remaining){_DESTINATION}",
        rf"how many (?:(?:red|blue|green|black|white) )?{_UNIT}"
        rf"(?: of {_EN_TARGET})? (?:are )?(?:still )?(?:left )?in stock{_DESTINATION}",
        rf"(?:does {_EN_TARGET}|do you) have {_DEGREE}(?: {_UNIT})? in stock{_DESTINATION}",
    )),
))

_REPLY = {
    "en": "I can’t share exact stock counts, but I can help with availability questions.",
    "si": "තොගයේ ඉතිරි ගණන හරියටම කියන්න බැහැ. ගන්න තියෙනවද කියලා අහන්න පුළුවන්.",
    "si-Latn": "Hariyata stock count eka kiyanna ba. Ganna thiyenawada kiyala ahanna puluwan.",
    "ta": "கையிருப்பின் சரியான எண்ணிக்கையைப் பகிர முடியாது. கிடைக்கிறதா என்று கேட்கலாம்.",
}


def stock_count_locale(message):
    # A marked field has a real boundary. Never treat arbitrary leading words
    # as a product title: they can belong to a separate shopper request.
    if "\r" in message or "\n" in message:
        return None
    text = " ".join(unicodedata.normalize("NFC", message).split())
    if text.endswith(("?", "？")):
        text = text[:-1].rstrip()
    if len(text) > 200:
        return None
    if head := _MARKED_HEAD.match(text):
        text = text[head.end():]
    return next((locale for locale, rules in _RULES if any(rule.fullmatch(text) for rule in rules)), None)


def stock_count_reply(locale):
    return _REPLY[locale]
