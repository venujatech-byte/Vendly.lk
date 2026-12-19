"""Read a named seller listing's literal charging or data socket type."""
from dataclasses import dataclass
import re

from app.services.shopping_box_inclusion import _DEPENDENT_SCOPE, _NON_SELLER
from app.services.shopping_specific_facts import _matching_text, _sections
from app.services.text import word_characters
from app.services.whatsapp_messages import conversation_text


_USB = r"(?:usb[ -](?:type[ -])?c|type[ -]c|micro[ -]usb|usb[ -]micro[ -]b)"
_NAME = r"(?P<name>[^.!?;？]{1,65}?)"
_FORMS = (
    ("si", "charge", re.compile(
        rf"{_NAME} එක (?:charge|recharge) කරන (?:port|socket) එක {_USB} ද {_USB} ද", re.I,
    )),
    ("si", "data", re.compile(
        rf"{_NAME} එකේ (?:files transfer කරන )?data (?:port|socket) එක (?:මොන USB type එකද|{_USB} ද {_USB} ද)", re.I,
    )),
    ("si-Latn", None, re.compile(
        rf"{_NAME} eke (?P<role>charging|recharge|data|file[ -]transfer) (?:port|socket) eka"
        rf"(?: {_USB} da {_USB} da| mona USB type ekada)", re.I,
    )),
    ("en", None, re.compile(
        rf"what (?:type|connector) is the (?P<role>charging|recharge|data|file[ -]transfer) (?:port|socket)"
        rf" (?:on|of) {_NAME}(?:, {_USB} or {_USB})?", re.I,
    )),
    ("ta", "charge", re.compile(rf"{_NAME} சார்ஜ் இணைப்பான் {_USB} ஆ {_USB} ஆ", re.I)),
)
_GENERIC_NAME = re.compile(
    r"^(?:the|this|that|it|my|your|our|meka|meke|ara|මේ|මෙම|අර|இந்த|அந்த)(?:\s|$)", re.I,
)
_OTHER_QUESTION = re.compile(
    r"\b(?:and (?:what|which|how|will|can)|warranty|price|voltage|watts?|amps?|rating|"
    r"pd|power delivery|fast charging|monitor|hdmi|alt mode|compatib\w*|fit|works? with|"
    r"front|rear|left|right|side|top|bottom|add to cart|buy now|before shipping|"
    r"\d+(?:[.,]\d+)?\s*(?:w|a|v))\b|මිල|පිටුපස|ඉදිරිපස|முன்புற|பின்புற|எவ்வளவு விலை", re.I,
)
_CHARGING = r"recharge|charg(?:e|ing)"
_DATA = r"data|file[ -]transfer"
_ROLE = rf"(?P<role>{_CHARGING}|{_DATA})"
_SOCKET = r"(?:port|socket)"
_DIRECT_ROLE = re.compile(
    rf"(?:the )?{_ROLE} {_SOCKET}(?: එක)?(?:\s*:\s*| is | )(?P<usb>{_USB})[.!]?", re.I,
)
_DIRECT_SOCKET = re.compile(
    rf"(?:the )?(?P<usb>{_USB}) {_SOCKET} is (?:for )?(?P<role>charging|data(?: transfer)?)(?: only)?[.!]?", re.I,
)
_ROLE_CUE = re.compile(rf"\b(?:(?:the|no|both|two) )?{_ROLE} {_SOCKET}s?\b", re.I)
_DENIAL = re.compile(r"\b(?:not|no|without|neither|isn't|doesn't|cannot|lacks)\b", re.I)
_ROLE_TAIL = re.compile(rf"\b{_SOCKET}s?\b[^.!?]{{0,45}}\b(?:for )?{_ROLE}\b", re.I)
_CONDITIONAL = re.compile(
    r"\b(?:only (?:if|when|with|for)|unless|except|depending on|(?:variant|edition|kit|model|bundle) only)\b", re.I,
)
_UNSCOPED = re.compile(
    r"^(?:in the box|(?:the )?(?:box|package) contents|included accessories|(?:charge|charging|usb) cable(?:s| specs)?|"
    r"compatibility|compatible models?|photos?|gallery|examples?|other models?)(?:\s*[:—-]|$)", re.I,
)
_DEVICE_SECTION = re.compile(r"^(?:device )?(?:ports?|connections?|connectors?|connectivity)\s*:$", re.I)
_OTHER_EDITION = re.compile(
    r"^(?:for )?(?:the )?(?:(?:old|older|earlier|previous|alternate|another|other) (?:models?|revision|edition|versions?|variants?)"
    r"|(?:[\w-]+ ){1,4}(?:edition|variant|version|kit|bundle))\s*(?:[:—,-]|$)", re.I,
)
_UNKNOWN = {
    "en": "The listing doesn’t confirm the physical socket type.",
    "si": "සම්බන්ධකයේ වර්ගය ලැයිස්තුවෙන් තහවුරු කරන්න බැහැ.",
    "si-Latn": "Listing eken socket eke type eka confirm karanna ba.",
    "ta": "இணைப்பானின் வகையைப் பட்டியல் உறுதிப்படுத்தவில்லை.",
}
_EXACT_NAME = {
    "en": "What’s the exact model name on the listing? I can check its socket type once I know which one.",
    "si": "ලැයිස්තුවේ තියෙන හරි මාදිලියේ නම මොකක්ද? ඒක දැනගත්තම සම්බන්ධකයේ වර්ගය බලන්න පුළුවන්.",
    "si-Latn": "Listing eke hari model name eka mokakda? Eka danagaththama socket eke type eka balanna puluwan.",
    "ta": "பட்டியலில் உள்ள சரியான மாடல் பெயர் என்ன? அது தெரிந்தால் இணைப்பானின் வகையைப் பார்க்க முடியும்.",
}


@dataclass(frozen=True)
class PhysicalPortRequest:
    name: str
    purpose: str
    locale: str


def _purpose(role):
    return "data" if role.casefold().startswith(("data", "file")) else "charge"


def physical_port_request(message):
    if not isinstance(message, str) or len(message) > 175:
        return None
    text = _matching_text(message.strip()).rstrip("?.!？")
    for locale, direct, pattern in _FORMS:
        if match := pattern.fullmatch(text):
            name = match["name"].strip()
            if len(word_characters(name).split()) < 2 or _GENERIC_NAME.search(name):
                return None
            return PhysicalPortRequest(name, direct or _purpose(match["role"]), locale)
    return None


def _primary_socket(item, purpose, other_model):
    source = item.get("description")
    if not isinstance(source, str) or _NON_SELLER.search(source):
        return None
    item_heading = re.compile(rf"^(?:the )?{re.escape(_matching_text(item['name']))}(?:\s*[:—-]\s*|\s+|$)", re.I)
    facts, unset = {}, False
    foreign = False
    statements = _sections(source)
    for index, line in enumerate(statements):
        if other_model(line, item["id"]):
            foreign = True
            continue
        clean = _matching_text(line)
        title = item_heading.match(clean)
        if title:
            clean = clean[title.end():]
        if _OTHER_EDITION.match(clean):
            foreign = True
            continue
        if _UNSCOPED.match(clean):
            unset = True
            continue
        if title:
            unset = foreign = False
        elif _DEVICE_SECTION.fullmatch(clean) and not foreign:
            unset = False
        if unset or foreign:
            continue
        match = _DIRECT_ROLE.fullmatch(clean) or _DIRECT_SOCKET.fullmatch(clean)
        if not match:
            # An unparsed claim about the requested role may be a denial,
            # conditional edition, or multiple sockets. Do not select the
            # favorable line from a contradictory primary description.
            cue = _ROLE_CUE.match(clean) or _ROLE_TAIL.search(clean)
            if not cue and _DENIAL.search(clean):
                cue = _ROLE_CUE.search(clean)
            if cue and _purpose(cue["role"]) == purpose:
                return None
            continue
        if _purpose(match["role"]) != purpose:
            continue
        following = statements[index + 1] if index + 1 < len(statements) else ""
        if _DEPENDENT_SCOPE.search(following) or _CONDITIONAL.search(following):
            return None
        connector = "micro-usb" if "micro" in match["usb"].casefold() else "usb-c"
        facts.setdefault(connector, line)
    return next(iter(facts.values())) if len(facts) == 1 else None


def physical_port_reply(request, products, locale, other_model):
    name = word_characters(request.name).split()
    candidates = [item for item in products if word_characters(item.get("name") or "").split() == name]
    conflict = any(name in (
        word_characters(item.get("shortCode") or "").split(),
        *(word_characters(variant.get("sku") or "").split()
          for variant in item.get("variants") or [] if isinstance(variant, dict)),
    ) for item in products if not candidates or item["id"] != candidates[0]["id"])
    if len(candidates) != 1 or conflict:
        if _OTHER_QUESTION.search(request.name):
            return None
        return _EXACT_NAME.get(locale, _EXACT_NAME["en"])
    item = candidates[0]
    quote = _primary_socket(item, request.purpose, other_model)
    reply = f"{conversation_text('seller-specs', locale)} {quote}" if quote else _UNKNOWN.get(locale, _UNKNOWN["en"])
    return f"{item['name']}: {reply}"
