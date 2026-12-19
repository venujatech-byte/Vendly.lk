"""Small seller-grounded replies for requested facts with clear evidence boundaries."""
from dataclasses import dataclass
import re
import unicodedata

from app.services.whatsapp_messages import conversation_text

_COTTON = re.compile(r"\bcotton\b|කපු|பருத்தி", re.I)
_COMPOSITION = re.compile(r"%|\b(?:percentage|content|composition|blend|ratio|prathishathaya)\b|ප්‍රතිශත|சதவீதம்|கலவை", re.I)
_COTTON_AMOUNT = re.compile(
    r"(?:\b(?:cotton content|cotton)\b|කපු|பருத்தி)\s*(?::|=|is)?\s*\d{1,3}(?:\.\d+)?\s*%"
    r"|\d{1,3}(?:\.\d+)?\s*%[\s-]*(?:cotton|කපු|பருத்தி)"
    r"|\b(?:no cotton|cotton[- ]free|does not contain cotton)\b|කපු නැහැ|பருத்தி இல்லை",
    re.I,
)
_BOX = re.compile(
    r"\b(?:in the box|box contents|what(?:'s| is) included|what (?:do i|will i) get|"
    r"packet eke monawada|box eke monawada|box eke (?:thiyenne|enne))\b"
    r"|box එකේ මොනවද|පෙට්ටියේ මොනවද|பெட்டியில் என்ன|பொதியில் என்ன",
    re.I,
)
_BOX_HEADING = re.compile(
    r"^(?:📦\s*)?(?:\*\*)?(?:in the box|package contents|box contents|included (?:items|accessories)|"
    r"what's included|පෙට්ටියේ (?:තියෙන්නේ|ඇති දේ|අඩංගු දේ)|පැකේජයේ අඩංගු දේ|"
    r"(?:பெட்டியில்|பொதியில்) (?:உள்ளவை|வருபவை))\s*(?:\*\*)?(?:(?:\s*[:\-])\s*(.*))?$",
    re.I,
)
_BOX_SENTENCE = re.compile(r"^(?:the\s+)?(?:sealed\s+)?(?:box|package)\s+(?:includes?|contains?|comes with)\s+\S", re.I)
_BULLET = re.compile(r"^(?:[•·●◦▪‣➤✔✓✅*-]|\d{1,2}[.)])\s*\S|^\d+\s*[×x]\s+\S")
_OTHER_HEADING = re.compile(
    r"^(?:[•·●◦▪‣➤✔✓✅*-]\s*)?(?:ports?|connectors?|connections?|specifications?|warranty|returns?|"
    r"delivery|compatibility|power (?:input|output)|charging|dimensions?|බල ආදානය|සම්බන්ධක|"
    r"இணைப்புகள்|இணைப்பான்|விவரக்குறிப்புகள்|மின் உள்ளீடு|உத்தரவாதம்)\s*(?::|$)", re.I,
)
_EXCLUDED_ACCESSORY = re.compile(
    r"\b(?:sold separately|not (?:supplied|included|provided)|does not (?:include|come with)|doesn't (?:include|come with)|"
    r"purchased? separately|must (?:be )?(?:buy|bought) separately)\b|වෙනම ගන්න|අඩංගු නැ|ඇතුළත් නැ|"
    r"சேர்க்கப்படவில்லை|தனியாக (?:விற்க|வாங்க)|பெட்டியில் இல்லை", re.I,
)
_INCLUDED_ACCESSORY = re.compile(
    r"\b(?:included|supplied|provided in the box|comes? with)\b|අඩංගුයි|ඇතුළත් වෙනවා|"
    r"சேர்க்கப்பட்டுள்ளது|பெட்டியில் வழங்கப்படுகிறது", re.I,
)
_BUILT_IN = re.compile(r"\b(?:built[- ]in|integrated)\b|අභ්‍යන්තර|உள்ளமைக்கப்பட்ட", re.I)
_ACCESSORY_REQUIREMENT = re.compile(r"\b(?:required|requires|needed|compatible|optional)\b|අවශ්‍ය|தேவை", re.I)
_BOX_ONLY = re.compile(r"\bonly\b|විතරයි|மட்டும்", re.I)
_PARTS = (
    (r"\b(?:power adapter|wall adapter|adapter)\b|ඇඩැප්ටර|அடாப்ட(?:ர்|ரு)", "adapter"),
    (r"\b(?:power charger|wall charger|charger)\b|චාජර්|சார்ஜர்", "charger"),
    (r"\b(?:cable|lead|cord)\b|කේබල්|කේබල|கேபிள(?:்|ு)", "cable"),
    (r"\b(?:carry case|charging case|case)\b|කේස්|கேஸ்", "case"),
    (r"\b(?:ear tips|eartips|tips)\b|இயர் டிப்ஸ்", "ear tips"),
    (r"\b(?:shoe[- ]?)?laces?\b|සපත්තු ලේස්|காலணி லேஸ்", "laces"),
    (r"\bbatter(?:y|ies)\b|බැටරි|பேட்டரி", "battery"),
    (r"\bremote(?: control)?\b|රිමෝට්|ரிமோட்", "remote"),
    (r"\b(?:manual|instructions)\b|උපදෙස්|கையேடு", "manual"),
    (r"\blid\b|පියන|மூடி", "lid"),
    (r"\b(?:number lock|combination lock|lock)\b|අගුල|பூட்டு", "lock"),
    (r"\b(?:ice pack|gel pack)\b|අයිස් පැක්|ஐஸ் பேக்", "ice pack"),
)
_PARTS_CHECKS = re.compile(
    r"\b(?:is|are|does|do|included|comes? with|with it|ekka|ennawada|denawada|thiyenawada)\b"
    r"|එක්ක|එනවද|තියෙනවද|வருமா|சேருமா|கிடைக்குமா", re.I,
)
_PART_INCLUSION_ASK = re.compile(
    r"\b(?:included|in the box|comes? with|with it)\b|එක්ක[^.!?]{0,65}(?:එනවද|ලැබෙනවද|දෙනවද)|"
    r"පෙට්ටියේ|ඇතුළත්ද|பெட்டியில்|பொதியில்|கூட வருமா", re.I,
)
_PAIR_JOIN = re.compile(
    r"\b(?:and|as well as|along with|saha|dekama|ekai)\b|සහ|දෙකම|ත්\s|මற்றும்|கூடவே|ம்\s", re.I,
)
_PAIR_MIXED_INTENT = re.compile(
    r"\b(?:compatib\w*|work\w* with|which port|voltage|wattage|speed|length|same brand|"
    r"what (?:colour|color|size)|how long|repair|(?:charge|power|fit) (?:my|a|the) (?:phone|tablet|laptop))\b|ගැළප|ගැලප|பொருந்துமா|நீளம்", re.I,
)
_PAIR_PART_CUE = re.compile(
    r"\b(?:sold separately|included|come(?:s)? with|in the box)\b|අඩංගුද|ඇතුළත්ද|என்ன சேரும்|சேருமா|வருமா|உள்ளதா|தனியாக",
    re.I,
)
_OTHER = re.compile(
    r"\b(?:add to cart|order now|buy now|warranty|refund|return policy|in stock|payment|delivery fee|price|compare)\b"
    r"|මිල|බෙදාහැරීමේ ගාස්තු|விலை|கட்டணம்",
    re.I,
)
_BUYING = re.compile(r"\b(?:order|buy)\s+\d|ඇණවුම් කරන්න|ஆர்டர் செய்யுங்க", re.I)


_TECH_TERMS = re.compile(
    r"\b(?:chargers?|adapt(?:er|or)s?|ports?|connectors?|batter(?:y|ies)|locks?|ice pack|crease[- ]proof|ironing|iron(?:ing)?|compatible|compatibility)\b"
    r"|චාජර්|ඇඩැප්ටර|සම්බන්ධක|බැටරි|අගුල|ir[o]?n කරගන්න|ගැළපෙනවද|ගැලපෙනවද|சார்ஜர்|அடாப்டர்|பொருந்துமா|இணைப்பான்",
    re.I,
)
_TECH_QUESTION = re.compile(
    r"[?？]|\b(?:which|what|how|need|required|compatible|galapenawada|gela?penawada|requiredda|one da|"
    r"ona da|kohomada|mokakda)\b|අවශ්‍යද|අනිවාර්යද|ඕනද|දැක්වෙනවද|හඳුනාගන්න|எந்த|தேவையா|வேண்டுமா|எப்படி",
    re.I,
)
_LEADING_PURCHASE = re.compile(
    r"(?:^|[.!?]\s+)(?:please\s+)?(?:add\b[^.?!]{0,75}\bto (?:the |my )?(?:cart|basket)"
    r"|i (?:want|would like) to\s+(?:order|buy)\b|(?:order|buy)\s+(?:an?|one|two|this|that|\d+)\b)",
    re.I,
)
_PLACE_ORDER = re.compile(
    r"\b(?:add\b[^.?!]{0,75}\bto (?:the |my )?(?:cart|basket)|buy now|(?:confirm|place) (?:the |this |my )?order|"
    r"cart ekata danna)\b|ඇණවුම තහවුරු|කූඩයට දාන්න|கூடையில் சேர்க்க|ஆர்டரை உறுதி",
    re.I,
)
# Simultaneity is its own capability; separate input/output ratings do not
# establish it. Match an explicit question about both operations, not just
# ordinary phone charging or a mention of "pass-through" video.
_PASS_THROUGH_ASK = re.compile(
    r"\bpass[- ]?through charging\b"
    r"|\b(?:charging )?input and output (?:at the same time|simultaneously)\b"
    r"|\bcharge\b[^.!?]{1,76}\bfrom (?:a |the )?(?:wall (?:plug|socket|outlet|charger)|mains|ac (?:adapter|outlet))"
    r"\s+while (?:it|this (?:unit|device|power bank)) charges (?:my|a|the) (?:phone|tablet)\b"
    r"|\bcharg(?:e|ing) (?:my|a|the) (?:phone|tablet) while charging (?:a |the |my |this )?(?:power bank|battery pack)\b",
    re.I,
)
_PASS_THROUGH_QUESTION = re.compile(r"^\s*(?:can|could|does|will|is|are)\b", re.I)
_PASS_THROUGH_SUBJECT = r"pass[- ]?through charging"
_PASS_THROUGH_NO = re.compile(
    rf"\b(?:{_PASS_THROUGH_SUBJECT}(?:\s*:|\s+is)?\s+(?:not supported|unsupported)|"
    rf"(?:does not|doesn't) support {_PASS_THROUGH_SUBJECT})\b[.!]?", re.I,
)
_PASS_THROUGH_PROHIBITION = re.compile(
    r"do not use (?:charging )?input and output (?:at the same time|simultaneously)[.!]?", re.I,
)
_PASS_THROUGH_YES = re.compile(
    rf"(?:{_PASS_THROUGH_SUBJECT}(?:\s*:|\s+is)?\s+supported|"
    rf"(?:this (?:unit|device|power bank) )?supports {_PASS_THROUGH_SUBJECT})"
    r"(?P<condition>\s*,?\s+(?:but\s+)?(?:only\s+)?(?:with|when|if|using|via)\s+[^;!?]+)?[.!]?", re.I,
)
_PASS_THROUGH_LIMIT_ASK = re.compile(r"\b\d+(?:[.,]\d+)?\s*(?:w|watts?|v|volts?|a|amps?)\b", re.I)

_BRAND_REQUIREMENT = re.compile(r"\b(?:charger brand|adapter brand|same brand|specific brand)\b|brand එකේ|ஒரே பிராண்ட்", re.I)
_BRAND_EVIDENCE = re.compile(
    r"\b(?:charger|adap(?:t|tor))\b.+\b(?:brand (?:required|only)|any brand|specific brand)\b|"
    r"\b(?:only use|required charger|approved (?:charger|adapter)|no specific brand)\b",
    re.I,
)
_CONNECTION_EVIDENCE = re.compile(
    r"\b(?:usb[- ]?[abc]|type[- ]?[abc]|displayport|hdmi|thunderbolt|lightning|connector|port)\b|සම්බන්ධක|இணைப்பான்",
    re.I,
)
_PORT_ID = re.compile(r"\b(?:usb(?:[- ]type)?|type)[- ]?([abc])\b|\b(hdmi|displayport|thunderbolt|lightning)\b", re.I)
_PORT_POSITION_BEFORE = re.compile(r"\b(front|rear)(?:[- ](?:panel|side))?[- ]+$", re.I)
_PORT_POSITION_AFTER = re.compile(r"^\s*(?:(?:port|connector)\s+)?(?:on|at)\s+(?:the\s+)?(front|rear)\b", re.I)
_UNNAMED_PORT_POSITION = re.compile(r"\b(front|rear)(?:[- ](?:panel|side))?[- ]+(?:port|connector)\b", re.I)
_MULTIPLE_PORT_POSITIONS = re.compile(r"\b(?:front\s*(?:/|or|and)\s*rear|rear\s*(?:/|or|and)\s*front)\b", re.I)
# Query verbs are not seller evidence. In particular "drive my monitor"
# names a requested video capability, not a capability of the connector.
_MONITOR_VIDEO_ASK = re.compile(
    r"\b(?:drive|run)\s+(?:(?:an?|the|my|this|that)\s+)?"
    r"(?:(?:external|portable|[248]k|\d{3,4}p|\d{2,3}\s*hz)\s+){0,3}monitors?\b", re.I,
)
_HDMI_ONLY_VIDEO = re.compile(
    r"(?:video output\s*(?::\s*|is\s+)(?:via )?hdmi only"
    r"|only hdmi (?:supports|provides) video output"
    r"|hdmi is the only video output)[.!]?", re.I,
)
# DisplayPort Alt Mode in a USB-C claim names a protocol, not a second socket.
_USB_C_VIDEO_SUPPORT = re.compile(
    r"\busb(?:[- ]type)?[- ]?c(?: (?:port|connector))? (?:supports?|provides?|carries?) "
    r"(?:video(?: output)?|(?:displayport|dp) alt(?:ernate)?[- ]mode)\b", re.I,
)
_PORT_DIRECTIONS = {
    "input": re.compile(r"\b(?:inputs?|upstream|power[- ]?in)\b|ආදාන|உள்ளீடு", re.I),
    "output": re.compile(r"\b(?:outputs?|downstream|power[- ]?out)\b|ප්‍රතිදාන|வெளியீடு", re.I),
}
_SHORT_DIRECTION = re.compile(r"^\s+(in|out)\s*(?=[:\-.,(]|$)", re.I)
_PORT_CAPABILITIES = {
    "alt-mode": re.compile(r"\b(?:displayport|dp)\s+alt(?:ernate)?[- ]mode\b", re.I),
    "pd": re.compile(r"\b(?:usb[- ]pd|pd(?:\s+charging)?|power delivery)\b", re.I),
    "video": re.compile(r"\b(?:video|display output|monitor output|4k|1080p)\b|වීඩියෝ|வீடியோ", re.I),
    "power": re.compile(r"\b(?:power|charges?|charging)\b|බල (?:ආදාන|ප්‍රතිදාන|සැපයුම)|විදුලි බල|ආරෝපණ|மின்சார|சார்ஜ்", re.I),
    "data": re.compile(r"\b(?:data|mbps|gbps)\b|දත්ත|தரவு", re.I),
}
_DEVICE_FIT = re.compile(
    r"\b(?:compatib\w+|fit\w*|work\w* with|(?:drive|connect to) my|at both ends)\b"
    r"|ගැළපෙනවද|ගැලපෙනවද|பொருந்துமா|சாதனத்துடன்", re.I,
)
_PORT_ASK = re.compile(
    r"\b(?:which|what) (?:type of )?port\b|\bconnector\b|எந்த இணைப்பு|எந்த போர்ட்|මොන port|සම්බන්ධක|இணைப்பான்",
    re.I,
)
_PORT_DENIAL = re.compile(
    r"\b(?:not supported|does not support|doesn't support|no (?:video|data|power delivery|alt mode)|"
    r"cannot (?:output|charge)|unsupported)\b|சாத்தியமில்லை|ஆதரிக்காது|වීඩියෝ නැ", re.I,
)
_EXPLICIT_NO_VIDEO_OUTPUT = re.compile(
    r"\b(?:no video output|video output (?:is )?not supported|(?:does not|doesn't) support video output)\b",
    re.I,
)
_PORT_EXCLUSIVE_ROLE = re.compile(r"\b(?:input|output)\s+only\b", re.I)
_PORT_EXCLUSIVE_CAPABILITY = re.compile(
    r"\b(?:charging|power|data)\s+only\b|\bonly for (?:charging|power input|data transfer)\b"
    r"|ஆரம்ப சார்ஜிங்கிற்கு மட்டும்|சார்ஜ் செய்ய மட்டும்|ආරෝපණයට පමණයි", re.I,
)
_PORT_UNKNOWN = {
    "en": "The listing doesn’t specify that port detail.",
    "ta": "அந்த இணைப்பு விவரம் பட்டியலில் குறிப்பிடப்படவில்லை.",
    "si": "ඒ සම්බන්ධක විස්තරය listing එකේ සඳහන් කරලා නැහැ.",
    "si-Latn": "E port detail eka listing eke sadahan karala na.",
}
_CLAUSE_SEPARATOR = re.compile(r";|(?<!\d),|,(?!\d)|\s+(?:but|however|නමුත්|ஆனால்)\s+", re.I)
_PORT_SPEED_CONTINUATION = re.compile(
    r"\s*(?:(?:up to|maximum(?: of)?|max)\s+)?\d+(?:[.,]\d+)?\s*[kmg]bps\s*(?=[.!?]?(?:$|;))", re.I,
)


def _matching_text(text):
    # Match typographic punctuation without rewriting the quoted seller text.
    return unicodedata.normalize("NFKC", text).translate(str.maketrans("‐‑‒–—−’", "------'"))


def _port_ids(text):
    return frozenset(f"usb-{match[1].lower()}" if match[1] else match[2].lower()
                     for match in _PORT_ID.finditer(text))


@dataclass(frozen=True)
class _BoxPart:
    key: str
    connector: str | None = None


def _box_pair(question, mentions):
    # A compound noun or two unrelated requests aren't two box questions.
    if _PAIR_MIXED_INTENT.search(question) or _PLACE_ORDER.search(question):
        return None
    (first, left), (second, right) = sorted(mentions, key=lambda item: item[1].start())
    between = question[left.end():right.start()]
    boundary = re.search(r"[.!?]", between)
    if not boundary and not _PAIR_JOIN.search(between):
        boundary = re.search(r"[;,]", between)
    if boundary:
        split_at = left.end() + boundary.start()
        if not all(_PAIR_PART_CUE.search(text) for text in (question[:split_at], question[split_at + 1:])):
            return None
    elif not _PAIR_JOIN.search(between):
        return None
    parts = []
    for key, match in ((first, left), (second, right)):
        prefix = question[max(0, match.start() - 22):match.start()]
        connector = next((
            next(iter(_port_ids(port[0]))) for port in _PORT_ID.finditer(prefix)
            if not prefix[port.end():].strip(" -")
        ), None)
        if connector and len(_port_ids(prefix)) > 1:
            return None
        parts.append(_BoxPart(key, connector))
    return tuple(parts)


def _port_positions(text):
    if _MULTIPLE_PORT_POSITIONS.search(text):
        return frozenset({"front", "rear"})
    places = {match[1].lower() for match in _UNNAMED_PORT_POSITION.finditer(text)}
    for port in _PORT_ID.finditer(text):
        before = _PORT_POSITION_BEFORE.search(text[:port.start()])
        after = _PORT_POSITION_AFTER.match(text[port.end():])
        places.update(match[1].lower() for match in (before, after) if match)
    return frozenset(places)


@dataclass(frozen=True)
class _ConnectionRequest:
    ports: frozenset
    positions: frozenset
    directions: frozenset
    capabilities: frozenset
    fit: bool


def _connection_request(question):
    ports = _port_ids(question)
    positions = _port_positions(question)
    directions = frozenset(key for key, pattern in _PORT_DIRECTIONS.items() if pattern.search(question))
    capabilities = {key for key, pattern in _PORT_CAPABILITIES.items() if pattern.search(question)}
    monitor = _MONITOR_VIDEO_ASK.search(question)
    if monitor:
        capabilities.add("video")
    if "alt-mode" in capabilities:
        capabilities.discard("video")
    if "pd" in capabilities:
        capabilities.discard("power")
    fit = bool(monitor or _DEVICE_FIT.search(question))
    if _CONNECTION_EVIDENCE.search(question) and (
        _PORT_ASK.search(question) or fit or positions or (ports and (directions or capabilities))
    ):
        return _ConnectionRequest(ports, positions, directions, frozenset(capabilities), fit)
    return None


def _asks_pass_through(question):
    return bool(_PASS_THROUGH_ASK.search(question)
                and (_TECH_QUESTION.search(question) or _PASS_THROUGH_QUESTION.search(question)))


def is_pre_purchase_technical_question(question):
    """A request for a specification isn't approval to start ordering."""
    clean = _matching_text(question)
    return bool((_asks_pass_through(clean) or
                 ((_TECH_TERMS.search(clean) or _connection_request(clean)) and _TECH_QUESTION.search(clean)))
                and not (_PLACE_ORDER.search(question) or _LEADING_PURCHASE.search(question)))


def requested_specific_fact(question):
    question = _matching_text(question)
    topic_text = re.sub(
        r"\b(?:included in the price|part of the price)\b|මිලට ඇතුළත්ද|விலையில் சேருமா",
        " ", question, flags=re.I,
    )
    if _OTHER.search(topic_text) or _BUYING.search(question) or _LEADING_PURCHASE.search(question):
        return None
    if _COTTON.search(question) and _COMPOSITION.search(question):
        return ("cotton", None)
    mentions = [(label, match) for pattern, label in _PARTS if (match := re.search(pattern, question, re.I))]
    inclusion = _BOX.search(question) or (mentions and _PARTS_CHECKS.search(question) and _PART_INCLUSION_ASK.search(question))
    if len(mentions) == 2 and (inclusion or (_PART_INCLUSION_ASK.search(question) and _PAIR_PART_CUE.search(question))):
        # A duplicate noun can name a genuinely different accessory, for
        # example USB-C cable and Lightning cable. Do not answer only one.
        if any(len(re.findall(pattern, question, re.I)) > 1 for pattern, _ in _PARTS):
            return None
        pair = _box_pair(question, mentions)
        return ("box-pair", pair) if pair else None
    if inclusion:
        return ("box", mentions[0][0] if mentions else None) if len(mentions) <= 1 else None
    if is_pre_purchase_technical_question(question):
        if _BRAND_REQUIREMENT.search(question):
            return ("charger-brand", None)
        if _asks_pass_through(question):
            return ("pass-through", bool(_PASS_THROUGH_LIMIT_ASK.search(question)))
        if not _COTTON.search(question) and (connection := _connection_request(question)):
            return ("connection", connection)
    return None


def _sections(text):
    return [part.strip() for part in re.split(r"\n+|(?<=[.!?])\s+", text or "") if part.strip()]


def _clauses(text):
    return [piece.strip() for sentence in _sections(text)
            for piece in _CLAUSE_SEPARATOR.split(sentence)
            if piece.strip()]


def _box_blocks(text):
    """Return original heading/entry spans, bounded by the next section."""
    lines = (text or "").splitlines()
    for index, line in enumerate(lines):
        for sentence in _sections(line):
            clean = _matching_text(sentence)
            clean = re.sub(r"^((?:📦\s*)?)\*\*([^*]+)\*\*$", r"\1\2", clean)
            heading = _BOX_HEADING.fullmatch(clean)
            if _BOX_SENTENCE.search(clean) or (heading and heading[1]):
                yield sentence, ()
            elif heading:
                items = []
                for following in lines[index + 1:]:
                    original = following.strip()
                    key = _matching_text(original)
                    if not _BULLET.search(key) or _OTHER_HEADING.search(key) or _BOX_HEADING.fullmatch(key):
                        break
                    items.append(original)
                if items:
                    yield sentence, tuple(items)


_ACCESSORY_TAIL = re.compile(
    r"^(?:sold separately|not (?:supplied|included|provided)|included in the box)[.!]?$", re.I,
)
_SELLER_ACCESSORY_JOIN = re.compile(r"\s+(?:and|as well as|සහ|மற்றும்)\s+", re.I)


def _has_accessory_predicate(clause):
    return any(pattern.search(_matching_text(clause)) for pattern in (
        _EXCLUDED_ACCESSORY, _INCLUDED_ACCESSORY, _BUILT_IN, _ACCESSORY_REQUIREMENT,
    ))


def _pair_evidence_spans(span, patterns, *, from_box):
    """Keep original clauses; a neighboring item's predicate is not evidence."""
    for sentence in _sections(span):
        separators = list(_CLAUSE_SEPARATOR.finditer(sentence))
        bounds = list(zip([0, *(split.end() for split in separators)],
                          [*(split.start() for split in separators), len(sentence)]))
        index = 0
        while index < len(bounds):
            start, end = bounds[index]
            clause = sentence[start:end].strip()
            labels = {key for key, pattern in patterns.items() if pattern.search(_matching_text(clause))}
            if len(labels) == 1:
                if index + 1 < len(bounds):
                    following = sentence[bounds[index + 1][0]:bounds[index + 1][1]].strip()
                    if _ACCESSORY_TAIL.fullmatch(_matching_text(following)):
                        index += 1
                        clause = sentence[start:bounds[index][1]].strip()
                yield clause
            elif len(labels) == 2:
                for join in _SELLER_ACCESSORY_JOIN.finditer(clause):
                    left, right = clause[:join.start()].strip(), clause[join.end():].strip()
                    left_keys = {key for key, pattern in patterns.items() if pattern.search(_matching_text(left))}
                    right_keys = {key for key, pattern in patterns.items() if pattern.search(_matching_text(right))}
                    if len(left_keys) != 1 or len(right_keys) != 1 or left_keys == right_keys:
                        continue
                    if _has_accessory_predicate(left) and _has_accessory_predicate(right):
                        yield left
                        yield right
                    elif from_box and (_EXCLUDED_ACCESSORY.search(_matching_text(right))
                                       or _ACCESSORY_REQUIREMENT.search(_matching_text(right))):
                        # "Box contents: cable and adapter sold separately"
                        # does not expressly include the cable. Only a left
                        # assertion ("Box contains a cable") proves it.
                        if _BOX_SENTENCE.search(_matching_text(left)):
                            yield left
                        yield right
                    elif not _has_accessory_predicate(left) and not re.search(r"\bno\b", left, re.I) and (
                        (_INCLUDED_ACCESSORY.search(_matching_text(right)) and not _EXCLUDED_ACCESSORY.search(_matching_text(right)))
                        or (from_box and not _has_accessory_predicate(right))
                    ):
                        # A true shared positive, such as "cable and adapter
                        # included", remains one qualified seller quotation.
                        yield clause
                    break
            index += 1


def _accessory_relation(span, part_pattern, *, from_box=False):
    clauses = _clauses(span)
    for index, clause in enumerate(clauses):
        clean = _matching_text(clause)
        match = part_pattern.search(clean)
        if not match:
            continue
        # Sellers write "uses one AA battery, sold separately". Only attach
        # a bare inclusion/exclusion modifier when no second item is named.
        if index + 1 < len(clauses) and _ACCESSORY_TAIL.fullmatch(clauses[index + 1]):
            clean = f"{clean} {clauses[index + 1]}"
        if _EXCLUDED_ACCESSORY.search(clean) or re.search(r"\bno(?:\s+\w+){0,2}\s+$", clean[:match.start()], re.I):
            yield "excluded"
        elif _BUILT_IN.search(clean):
            yield "built-in"
        elif _INCLUDED_ACCESSORY.search(clean) or (from_box and not _ACCESSORY_REQUIREMENT.search(clean)):
            yield "included"


def _answer_box(raw_sources, part, locale, *, scoped_pair=(), connector=None):
    contents = []
    related = []
    part_pattern = next((re.compile(pattern, re.I) for pattern, label in _PARTS if label == part), None)
    patterns = {label: re.compile(pattern, re.I) for pattern, label in _PARTS} if scoped_pair else {}
    display = f"{connector.upper()} {part}" if connector else part

    def attributed(span, *, from_box=False):
        spans = _pair_evidence_spans(span, patterns, from_box=from_box) if scoped_pair else (span,)
        for quote in spans:
            if connector and connector not in _port_ids(_matching_text(quote)):
                continue
            for relation in _accessory_relation(quote, part_pattern, from_box=from_box):
                yield relation, quote

    for source in raw_sources:
        blocks = list(_box_blocks(source))
        if not contents and blocks:
            contents = ["\n".join((heading, *lines)) for heading, lines in blocks]
        if not part_pattern:
            if contents:
                return "\n".join(contents[:2])
            continue

        matches = []
        box_sentences = set()
        for heading, lines in blocks:
            box_sentences.update((heading, *lines))
            for line in lines or (heading,):
                for relation, quote in attributed(line, from_box=True):
                    matches.append((relation, f"{heading}\n{quote}" if lines else quote))
        for line in _sections(source):
            if line in box_sentences:
                continue
            matches.extend(attributed(line))
            if part == "ear tips" and not related and part_pattern.search(_matching_text(line)) and re.search(
                r"\bcome(?:s)? in (?:sizes? )?(?:small|medium|large|\d+\s*mm)\b", line, re.I,
            ):
                related.append(line)
        if matches:
            if len({relation for relation, _ in matches}) == 1:
                return " ".join(list(dict.fromkeys(quote for _, quote in matches))[:2])
            # Contradictory primary statements are uncertain, not an invitation
            # for a supplemental note to pick a polarity.
            return conversation_text("unlisted-box-part", locale, part=display)
        if any(_BOX_ONLY.search(_matching_text(heading)) for heading, _ in blocks):
            break
    if not part:
        return conversation_text("listing-box-unknown", locale)
    context = "" if scoped_pair else "\n".join((contents or related)[:2])
    return " ".join(filter(None, [context, conversation_text("unlisted-box-part", locale, part=display)]))


def _answer_pass_through(raw_sources, asks_for_rating, locale):
    unknown = conversation_text("unknown", locale)
    for source in raw_sources:
        supported, denied = [], []
        has_unparsed_claim = False
        for statement in _sections(source):
            clean = _matching_text(statement)
            left, _, right = (piece.strip() for piece in clean.partition(";"))
            if (_PASS_THROUGH_NO.fullmatch(clean) or _PASS_THROUGH_PROHIBITION.fullmatch(clean)
                    or (_PASS_THROUGH_NO.fullmatch(left) and _PASS_THROUGH_PROHIBITION.fullmatch(right))):
                denied.append(statement)
            elif positive := _PASS_THROUGH_YES.fullmatch(clean):
                supported.append((statement, bool(positive["condition"])))
            elif re.search(_PASS_THROUGH_SUBJECT, clean, re.I):
                # Don't take a qualified or unclear primary statement as
                # permission to quote a conflicting secondary claim.
                has_unparsed_claim = True
        if has_unparsed_claim or (supported and denied):
            return unknown
        if denied:
            return f"{conversation_text('seller-specs', locale)} {denied[0]}"
        if supported:
            conditional = [statement for statement, has_condition in supported if has_condition]
            # Multiple different published conditions may be contradictory.
            if len(set(conditional)) > 1:
                return unknown
            quote = conditional[0] if conditional else supported[0][0]
            unconfirmed = f" {unknown}" if asks_for_rating else ""
            return f"{conversation_text('seller-specs', locale)} {quote}{unconfirmed}"
    return unknown


def _port_clauses(text):
    for sentence in _sections(text):
        start = 0
        for separator in _CLAUSE_SEPARATOR.finditer(sentence):
            piece = sentence[start:separator.start()]
            # Only keep a trailing speed with the same single, already
            # identified data connector. Never pull it across a new clause.
            if separator[0] == "," and _PORT_SPEED_CONTINUATION.match(sentence, separator.end()):
                key = _matching_text(piece)
                if len(_port_ids(key)) == 1 and len(_port_positions(key)) <= 1 and _PORT_CAPABILITIES["data"].search(key):
                    continue
            if piece.strip():
                yield piece.strip()
            start = separator.end()
        if sentence[start:].strip():
            yield sentence[start:].strip()


def _connection_facts(text):
    for line in _port_clauses(text):
        clean = _matching_text(line)
        ids = _port_ids(clean)
        positions = _port_positions(clean)
        if len(ids) != 1 or len(positions) > 1:
            # Even two USB-C sockets must not share a detail we cannot assign.
            continue
        directions = {key for key, pattern in _PORT_DIRECTIONS.items() if pattern.search(clean)}
        for port in _PORT_ID.finditer(clean):
            if short := _SHORT_DIRECTION.match(clean[port.end():]):
                directions.add("input" if short[1].lower() == "in" else "output")
        capabilities = {key for key, pattern in _PORT_CAPABILITIES.items() if pattern.search(clean)}
        denied = bool(_PORT_DENIAL.search(clean))
        socket = next(iter(ids)), next(iter(positions), None)
        yield line, socket, directions, capabilities, denied, clean


def _hdmi_video_limits(source):
    # Full statements only: "HDMI only at 4K" and "HDMI output only"
    # are not an exhaustive statement about all video routes.
    exact = None
    qualified = False
    for line in _sections(source):
        clean = _matching_text(line)
        if _HDMI_ONLY_VIDEO.fullmatch(clean):
            exact = line
        elif _HDMI_ONLY_VIDEO.match(clean):
            qualified = True
    return exact, qualified


def _other_video_route(source, facts):
    return any(
        port != "hdmi" and not denied and "input" not in directions
        and bool(capabilities & {"video", "alt-mode"})
        and not _PORT_EXCLUSIVE_CAPABILITY.search(clean)
        for _, (port, _), directions, capabilities, denied, clean in facts
    ) or any(
        _USB_C_VIDEO_SUPPORT.search(clean) and not _PORT_DENIAL.search(clean)
        for clean in map(_matching_text, _port_clauses(source))
    )


def _answer_connection(raw_sources, request, locale):
    fit_unknown = conversation_text("listing-device-connection-unconfirmed", locale)
    detail_unknown = _PORT_UNKNOWN.get(locale, _PORT_UNKNOWN["en"])
    if len(request.positions) > 1:
        return fit_unknown if request.fit else detail_unknown
    sources = [list(_connection_facts(source)) for source in raw_sources]
    related = None
    blocked_ports = set()
    known_positions = {}
    can_use_hdmi_exclusion = (request.ports == {"usb-c"} and request.capabilities == {"video"}
                              and request.directions <= {"output"})
    stronger_video_limit = False
    for source, facts in zip(raw_sources, sources):
        # A secondary listing note cannot use its positional labels to
        # reinterpret or disqualify a primary statement.
        for _, (port, position), *_ in facts:
            if position:
                known_positions.setdefault(port, set()).add(position)
        exact = []
        exclusive_ports = set()
        for line, socket, directions, capabilities, denied, clean in facts:
            port, position = socket
            if (socket in blocked_ports or (request.ports and port not in request.ports)
                    or (request.positions and position not in request.positions)
                    or (position is None and len(known_positions.get(port, ())) > 1)):
                continue
            if related is None and not denied:
                related = line
            # A current explicit video-output denial is relevant to a
            # DisplayPort Alt Mode enquiry. Keep the original denial over a
            # conflicting alternate detail, without inventing a revision.
            if denied and "alt-mode" in request.capabilities and _EXPLICIT_NO_VIDEO_OUTPUT.search(clean):
                capabilities.add("alt-mode")
            if not (request.directions <= directions and request.capabilities <= capabilities):
                exclusive_role = not request.directions <= directions and _PORT_EXCLUSIVE_ROLE.search(clean)
                exclusive_capability = not request.capabilities <= capabilities and _PORT_EXCLUSIVE_CAPABILITY.search(clean)
                if exclusive_role or exclusive_capability:
                    exclusive_ports.add(socket)
                    if request.ports:
                        exact.append((line, socket, True))
                continue
            exact.append((line, socket, denied))
        blocked_ports.update(exclusive_ports)
        if not request.ports:
            exact = [item for item in exact if item[1] not in exclusive_ports]
        if can_use_hdmi_exclusion:
            other_video = _other_video_route(source, facts)
            closure, qualified = _hdmi_video_limits(source)
            if closure:
                if qualified or other_video or any(not denied for _, _, denied in exact):
                    return fit_unknown if request.fit else detail_unknown
                if not stronger_video_limit:
                    # The exclusive video route answers the USB-C capability,
                    # not compatibility with a buyer's individual monitor.
                    same_tier_port = next((line for line, _, _ in exact), None)
                    quoted = " ".join(filter(None, (same_tier_port, closure)))
                    return f"{conversation_text('seller-specs', locale)} {quoted}"
            stronger_video_limit |= other_video or qualified
        if not exact:
            continue
        if any(len({denied for _, candidate, denied in exact if candidate == port}) > 1
               for port in {candidate for _, candidate, _ in exact}):
            return fit_unknown if request.fit else detail_unknown
        label = conversation_text("seller-specs", locale)
        quoted = " ".join(dict.fromkeys(line for line, _, _ in exact[:2]))
        # A seller's express negative can answer that exact capability. A
        # positive connector property alone never verifies customer-device fit.
        if request.fit and not (request.capabilities and all(denied for _, _, denied in exact)):
            return f"{label} {quoted} {fit_unknown}"
        return f"{label} {quoted}"
    if request.fit and related:
        return f"{conversation_text('seller-specs', locale)} {related} {fit_unknown}"
    return fit_unknown if request.fit else detail_unknown


def answer_specific_fact(product, request, locale):
    kind, part = request
    # Only the published fields on the resolved current listing are evidence.
    raw_sources = [product.get(field) for field in ("description", "aiDescription")]
    if kind == "cotton":
        for source in raw_sources:
            evidence = [line for line in _sections(source) if _COTTON_AMOUNT.search(line)]
            if evidence:
                return f"{conversation_text('seller-specs', locale)} {' '.join(evidence[:2])}"
        return conversation_text("listing-cotton-unknown", locale)
    if kind == "charger-brand":
        for source in raw_sources:
            evidence = [line for line in _sections(source) if _BRAND_EVIDENCE.search(line)]
            if evidence:
                return " ".join(evidence[:2])
        return conversation_text("listing-charger-brand-unknown", locale)
    if kind == "pass-through":
        return _answer_pass_through(raw_sources, part, locale)
    if kind == "connection":
        return _answer_connection(raw_sources, part, locale)
    if kind == "box-pair":
        keys = tuple(item.key for item in part)
        answers = (_answer_box(raw_sources, item.key, locale, scoped_pair=keys, connector=item.connector) for item in part)
        return "\n".join(dict.fromkeys(answers))
    return _answer_box(raw_sources, part, locale)
