"""Read a single seller-listed item condition, never infer the item's history."""
from dataclasses import dataclass
import re
import unicodedata


_DASHES = str.maketrans("‐‑‒–—−’", "------'")
_NAME = r"(?P<name>[^?？!.,;:/]{2,100}?)"
_END = r"[?？.]?"
_EN = r"(?:brand new|new|open[- ]box|used|pre[- ]owned|second[- ]hand|a display unit|seller refurbished|a customer return)"
_SL = (r"(?:aluth(?:ma)?(?: ekak)?|brand new|used(?: ekak)?|pawichchi karapu(?: ekak)?|second[- ]hand|"
       r"open[- ]box(?:/customer return)?(?: ekak)?|customer return(?: ekak)?|display unit(?: ekak)?|seller refurbished(?: ekak)?) ?da")
_SL_OPEN = r"(?:box eka (?:kalin )?arala thiyenawada|box eka arapu ekakda)"
_SI = (r"(?:අලුත්(?:ම)?(?: එකක්)?ද|(?:කලින් )?පාවිච්චි කරපු එකක්ද|භාවිත කරපු එකක්ද|"
       r"(?:කලින් )?පෙට්ටිය ඇරපු එකක්ද|පෙට්ටිය (?:කලින් )?ඇරලා තියෙනවද|"
       r"open box එකක්ද|ප්‍රදර්ශනයට තිබුණු එකක්ද|seller refurbished එකක්ද)")
_TA = (r"(?:புதுசா|புதியதா|பயன்படுத்தியதா|ஏற்கனவே பயன்படுத்தப்பட்டதா|(?:ஏற்கனவே )?பெட்டியைத் திறந்ததா|"
       r"திறந்த பெட்டியா|காட்சிக்கு வைத்திருந்ததா|விற்பனையாளர் புதுப்பித்ததா|open box-ஆ)")
_QUESTIONS = (
    ("en", rf"what(?:'s| is) (?:the )?(?:listed )?(?:item )?condition (?:of|for|on) (?:the )?{_NAME}"),
    ("en", rf"is (?:the )?{_NAME} {_EN}(?: or (?:{_EN}|has the (?:box|packaging) been opened))?"),
    ("en", rf"is (?:the )?{_NAME} listed as {_EN}(?: or {_EN})?"),
    ("si-Latn", rf"{_NAME} eke condition eka mokakda(?:[?？] brand new kiyala thiyen(?:a)?wda)?"),
    ("si-Latn", rf"{_NAME} (?:(?:me (?:piece|item|unit) eka|packet eka|eka) )?{_SL}"
                 rf"(?:[,?]? (?:(?:naththam|nathnam|nattam) )?(?:{_SL}|{_SL_OPEN}))?"
                 r"(?:[?？]? seller note eka anuwa kiyanna)?"),
    ("si", rf"{_NAME} (?:එකේ|මාදිලියේ) (?:තත්ත්වය|condition එක) මොකක්ද"),
    ("si", rf"{_NAME} (?:එක |මාදිලිය )?{_SI}(?:[,?]? (?:(?:නැත්නම්|නැත්තම්) )?{_SI})?"),
    ("ta", rf"{_NAME} (?:மாடலின் நிலை என்ன|பொருளின் நிலை என்ன|பட்டியலில் என்ன நிலை என்று உள்ளது)"),
    ("ta", rf"{_NAME}(?: மாடல்)? {_TA}(?:[,?]? (?:(?:அல்லது|இல்லையென்றால்) )?{_TA})?"),
)
_FRAMES = tuple((locale, re.compile(frame + _END)) for locale, frame in _QUESTIONS)
_UNBOUND = re.compile(
    r"\b(?:and|or|versus|vs|with|without|if|when|after|before|previous|earlier|my|our|this|that|first|"
    r"second|third|last|refund|return|warranty|receipt|sku|option|order|buy|add|ship)\b"
    r"|(?: සහ | හෝ | කලින් | සහතික| ඇණවු| மற்றும் | அல்லது | ஆர்டர| கட்டண| ரசீது)", re.I,
)
_ASKS_USE = re.compile(
    r"\b(?:used|pre[- ]owned|second[- ]hand|pawichchi)\b|පාවිච්චි කරපු|භාවිත කරපු|பயன்படுத்தி|பயன்படுத்தப்பட்ட",
)
_STATEMENTS = re.compile(r"(?<=[.!?])\s+")
_LISTING_NOUN = {
    "en": (" listing",), "si-Latn": (" listing",),
    "si": (" listing", " ලැයිස්තුව"), "ta": (" listing", " பட்டியல்"),
}
_MARKDOWN_HEADING = re.compile(r"^[ ]{0,3}(#{1,6})\s+(.+?)\s*#*\s*$")
_UNDERLINE = re.compile(r"^[ ]{0,3}(=+|-+)\s*$")
_BULLET = re.compile(r"^(?:[-*+] |[0-9]{1,3}[.)] )")
_PRODUCT_HEADINGS = {
    "product details", "item details", "listing details", "product specifications",
    "භාණ්ඩ විස්තර", "නිෂ්පාදන විස්තර", "பொருள் விவரங்கள்", "தயாரிப்பு விவரங்கள்",
}
_POLICY_HEADING = re.compile(
    r"\b(?:warranty|guarantee|eligibility|requirements|returns?|refunds?|exchanges?|repairs?|claims?|replacements?|restrictions|terms and conditions)\b"
    r"|වගකීම|වගකීම්|කොන්දේසි|ආපසු|உத்தரவாத|திருப்பி|நிபந்தனை|தகுதி",
)
_VARIANT_HEADING = re.compile(r"\b(?:variants?|options?|sizes?|colou?rs?|models?)\b|වර්ණ|அளவுகள்|நிறங்கள்")
_ACCESSORY_HEADING = re.compile(r"\b(?:accessor(?:y|ies)|kit contents|included contents)\b|අමතර උපාංග|துணைப்பொருட்கள்")
_BOX_FIELDS = {"in the box", "box contents", "package contents", "what's in the box"}
_SCALAR_POLICY_LABEL = re.compile(
    r"(?:(?:seller|manufacturer|shop) )?(?:warranty|guarantee|returns?|refunds?|exchanges?|repairs?)"
    r"(?: period| duration| length)?"
)
_TOPIC_SENTENCE = re.compile(
    r"(?:(?:(?:seller|manufacturer|shop) )?(?:warranty|returns?|refunds?|exchanges?|repairs?|accessory|variants?)"
    r"(?: (?:policy|terms|requirements|eligibility|conditions|information|details|notes|exceptions))?"
    r"|(?:box|package) contents)[.!?]?"
)
_POLICY_LEAD_IN = re.compile(
    r"^(?:for (?:an? |the )?(?:warranty|guarantee|returns?|refunds?|exchanges?)\b|"
    r"to (?:return|exchange|claim (?:an? |the )?warranty|request a refund)\b|ආපසු භාර|திருப்பி அளிக்க)"
)
_CONDITION = re.compile(r"condition\s*:\s*(?P<value>[a-z -]{1,32})[.]?")
_VALUES = {
    "brand new": "brand new",
    "new": "new",
    "open box": "open box",
    "opened box": "open box",
    "open-box": "open box",
    "seller refurbished": "seller refurbished",
    "display unit": "display unit",
    "used": "used",
    "pre-owned": "used",
    "pre owned": "used",
    "second-hand": "used",
}
_OTHER_EVIDENCE = re.compile(
    r"\b(?:condition|brand[- ]new|factory[- ]sealed|never (?:been )?used|previously used|second[- ]hand|pre[- ]owned|"
    r"(?:not|no longer) (?:new|used|sealed)|open(?:ed)?[- ]box|(?:box|packaging|seal) (?:has been |was |is )?(?:opened|broken|unsealed)|"
    r"(?:this (?:item|one)|this|it|the item) (?:is|was|has been) (?:used|unused|opened|sealed|new)|"
    r"display[- ]unit|refurbish(?:ed|ment)|(?:customer|used) return)\b"
    r"|පාවිච්චි කරපු|අලුත්ම|பெட்டியைத் திறந்த|பயன்படுத்திய|புதுப்பித்த",
)
_SCOPE = re.compile(r"\b(?:variants?|editions?|options?|colou?rs?|sizes?|volumes?|packs?|batches?|units?|models?)\b")
_SCOPED_VALUE = re.compile(r"\b(?:new|used|unused|sealed|opened|display|demo|renewed|refurbished)\b")
_QUALIFIER = re.compile(r"^(?:only (?:for|on|in|with)|(?:this |the )?condition applies|except |unless )")


def _normal(value):
    return " ".join(unicodedata.normalize("NFKC", value).translate(_DASHES).casefold().split())


@dataclass(frozen=True)
class ListingConditionQuestion:
    name: str
    locale: str
    asks_use: bool

    def matches(self, products):
        def exact(name):
            return [
                row for row in products if isinstance(title := row.get("name"), str) and _normal(title) == name
            ]

        # A real current title ending in "Listing" takes precedence, including
        # ambiguity over that full title. Trim at most one grammatical noun.
        matches = exact(self.name)
        if not matches:
            for ending in _LISTING_NOUN.get(self.locale, ()):
                if self.name.endswith(ending):
                    return exact(self.name[:-len(ending)])
        return matches


def listing_condition_question(text):
    text = _normal(text)
    for locale, frame in _FRAMES:
        if match := frame.fullmatch(text):
            name = match["name"]
            if _UNBOUND.search(name) or not any(char.isalpha() for char in name):
                return None
            remainder = text[:match.start("name")] + text[match.end("name"):]
            return ListingConditionQuestion(name, locale, bool(_ASKS_USE.search(remainder)))
    return None


def _heading_kind(label):
    label = _normal(label).strip("*_:# ").rstrip(".")
    if label in _PRODUCT_HEADINGS:
        return "primary"
    if _POLICY_HEADING.search(label):
        return "policy"
    if _VARIANT_HEADING.search(label):
        return "variant"
    if label in _BOX_FIELDS or _ACCESSORY_HEADING.search(label):
        return "accessory"
    return "ambiguous"


def _plain_heading(value, *, compact):
    """Only find structural headings, not facts such as 'In the box: strap'."""
    text = value.strip().strip("*_").strip()
    label, colon, body = text.partition(":")
    label = label.strip("*_ ")
    clean = label.rstrip(".?!")
    # An unfinished Condition field is ambiguous evidence, not a new heading.
    if clean == "condition":
        return None
    if not 1 <= len(clean) <= 80 or re.search(r"[.?!;]", clean):
        return None
    kind = _heading_kind(clean)
    if colon and (kind == "ambiguous" and body.strip()):
        return None
    if not colon and kind == "ambiguous" and len(label.split()) > 9:
        return None
    if colon and compact and kind == "accessory" and _normal(label) in _BOX_FIELDS and body.strip():
        return None
    # A short topic label with a full stop can still head a section; a
    # complete prose fact is not a bare heading merely because it says warranty.
    if not colon and label != clean and not _TOPIC_SENTENCE.fullmatch(label):
        return None
    # A duration/value field is not an explicit heading. If it is followed
    # by another condition, the relationship is unclear: do not hide a
    # possible second primary value under a fabricated policy section.
    if kind == "policy" and colon and body.strip() and _SCALAR_POLICY_LABEL.fullmatch(clean):
        kind = "ambiguous"
    return kind, body.strip("*_ ") if colon else ""


def listed_condition(product):
    """Read one complete condition statement in the primary description scope."""
    description = product.get("description")
    if not isinstance(description, str) or not 1 <= len(description) <= 4000:
        return None
    value, plain, markdown = None, "primary", []
    lines = description.splitlines()
    row = 0
    while row < len(lines):
        raw = lines[row]
        row += 1
        if not raw.strip():
            continue
        header = _MARKDOWN_HEADING.fullmatch(raw)
        underline = _UNDERLINE.fullmatch(lines[row]) if row < len(lines) else None
        if header or underline:
            level = len(header[1]) if header else (1 if underline[1][0] == "=" else 2)
            label = header[2] if header else raw
            row += bool(underline and not header)
            while markdown and markdown[-1][0] >= level:
                markdown.pop()
            kind = _heading_kind(label)
            if kind == "primary" and plain != "primary" and (level != 1 or raw != raw.lstrip()):
                # Indeterminate nesting beneath a plain contextual header is
                # not enough to re-establish primary product details.
                kind = plain
            markdown.append((level, kind))
            plain = "primary"
            continue
        # Parse explicitly formatted/standalone headings before reading body
        # statements. Keep separate topics separate across blank lines.
        text = _BULLET.sub("", _normal(raw))
        # In a compact, sentence-delimited description, recognize "In the
        # box: strap" as a sibling field. An actual box heading stays scoped.
        parts = _STATEMENTS.split(text)
        for i, part in enumerate(parts):
            if not part:
                continue
            match = _CONDITION.fullmatch(part)
            if not match:
                heading = (_plain_heading(part, compact=len(parts) > 1)
                           if i == 0 or ":" in part or _TOPIC_SENTENCE.fullmatch(part) else None)
                if heading is None and _POLICY_LEAD_IN.search(part):
                    heading = ("policy", "")
                if heading is not None:
                    kind, body = heading
                    # A mid-line or indented product label cannot reopen an
                    # enclosing policy section. A genuine new heading can.
                    if kind != "primary" or (i == 0 and raw == raw.lstrip()):
                        # Mid-prose labels are not structural section changes.
                        plain = "ambiguous" if i else kind
                    part = body
                    match = _CONDITION.fullmatch(part)
            scopes = {kind for _, kind in markdown if kind != "primary"}
            scopes.update({plain} - {"primary"})
            if scopes:
                if scopes & {"ambiguous", "variant"} and (match or _OTHER_EVIDENCE.search(part)):
                    return None
                continue
            if match:
                if raw != raw.lstrip():
                    # Indented text may be a child of an unmarked note.
                    return None
                canonical = _VALUES.get(match["value"].strip())
                if value is not None or canonical is None:
                    return None
                value = canonical
            elif (_OTHER_EVIDENCE.search(part) or _QUALIFIER.search(part)
                  or _SCOPE.search(part) and _SCOPED_VALUE.search(part)):
                # A primary condition qualifier cannot silently be discarded.
                return None
    return value


_COPY = {
    "en": (
        "The seller lists this item as {value}.",
        "I can’t confirm this item’s condition from the seller’s listing.",
        "More than one listing has that name. Which listing do you mean?",
        "The listing doesn’t say whether it was used.",
    ),
    "si": (
        "විකුණුම්කරු මේ භාණ්ඩයේ තත්ත්වය ‘{value}’ ලෙස සඳහන් කරලා තියෙනවා.",
        "විකුණුම්කරුගේ listing එකෙන් මේ භාණ්ඩයේ තත්ත්වය තහවුරු කරන්න බැහැ.",
        "ඒ නමින් listings එකකට වඩා තියෙනවා. ඔයා අහන්නේ මොන එක ගැනද?",
        "කලින් පාවිච්චි කළාද කියලා listing එකේ සඳහන් කරලා නැහැ.",
    ),
    "si-Latn": (
        "Seller listing eke me item eke condition eka {value} kiyala dala thiyenawa.",
        "Me item eke condition eka seller listing eken hariyatama kiyanna ba.",
        "Oya namin listings dekak hari ita wada thiyenawa. Mokak gana da ahanne?",
        "Kalin pawichchi karada kiyala listing eke sadahan wela naha.",
    ),
    "ta": (
        "விற்பனையாளர் இந்தப் பொருளின் நிலையை {value} என்று பட்டியலிட்டுள்ளார்.",
        "விற்பனையாளரின் பட்டியலிலிருந்து இந்தப் பொருளின் நிலையை உறுதிப்படுத்த முடியவில்லை.",
        "அந்தப் பெயரில் ஒன்றுக்கு மேற்பட்ட பட்டியல்கள் உள்ளன. எதைக் கேட்கிறீர்கள்?",
        "முன்பு பயன்படுத்தப்பட்டதா என்று பட்டியலில் குறிப்பிடப்படவில்லை.",
    ),
}
_LOCAL_VALUES = {
    "si": {
        "brand new": "අලුත්", "new": "අලුත්", "open box": "පෙට්ටිය විවෘත කර ඇති",
        "seller refurbished": "විකුණුම්කරු refurbish කළ", "display unit": "ප්‍රදර්ශනයට තැබූ", "used": "පාවිච්චි කළ",
    },
    "ta": {
        "brand new": "புத்தம் புதியது", "new": "புதியது", "open box": "பெட்டி திறக்கப்பட்டது",
        "seller refurbished": "விற்பனையாளர் புதுப்பித்தது", "display unit": "காட்சிக்கு வைக்கப்பட்டது", "used": "பயன்படுத்தப்பட்டது",
    },
}


def listing_condition_reply(value, ambiguous, request, locale):
    known, unknown, clarify, use_unknown = _COPY.get(locale, _COPY["en"])
    if ambiguous:
        return clarify
    if value is None:
        return unknown
    reply = known.format(value=_LOCAL_VALUES.get(locale, {}).get(value, value))
    if request.asks_use and value in {"open box", "display unit", "seller refurbished"}:
        reply += f" {use_unknown}"
    return reply
