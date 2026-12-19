"""Read one explicitly named accessory from the current seller listing."""
from dataclasses import dataclass
import re
import unicodedata

from app.services.whatsapp_messages import conversation_text


_PARTS = {
    "ear hooks": r"\b(?:ear(?:bud)?[\s-]*hooks?)\b|කන් කොකු|காதுக் கொக்கிகள்",
    "ice pack": r"\b(?:ice|gel)[\s-]+packs?\b|අයිස් පැක්|ஐஸ் பேக்",
    "duvet insert": r"\bduvet (?:insert|inner)\b|ඩුවේ ඇතුළු පිරවුම|டுவே நிரப்பு",
    "tiebacks": r"\b(?:curtain )?tie[\s-]*backs?\b|කර්ටන් බැඳුම්|திரை கட்டு",
    "drip tray": r"\bdrip[\s-]+trays?\b|துளித் தட்டு",
    "tray": r"\btrays?\b|තැටිය|தட்டு",
    "gasket": r"\bgaskets?\b|ගෑස්කට්|காஸ்கெட்",
}
_EAR_HOOK_ASK = re.compile(
    r"(?:කන(?:ේ|ට)|කන්වල|ka(?:ne|nata)|காதில்|for (?:my |your |the )?ears?)"
    r"[^.!?？]{0,30}(?P<part>\bhooks?\b)", re.I,
)
_ASK = re.compile(
    r"[?？]|\b(?:does|do|is|are|can|included da|ennawada|enawada|labennawada|denawada)\b"
    r"|එනවද|එන්නේ|දෙනවද|ලැබෙනවද|තියෙනවද|ඇතුළත්ද|අඩංගුද|சேருமா|வருமா|கிடைக்குமா|உள்ளதா",
    re.I,
)
# The inclusion predicate must be bound to the accessory, not to a
# later event ("ice packs inside all day: does condensation appear?").
_FINISH = r"\s*[?.!？]*\s*$"
_QUANTITY = (
    r"(?:(?:one|two|three|four|[1-9][0-9]?|extra|spare|reusable|matching|detachable|removable|an?|the|"
    r"eka|ekak|ekath|deka|dekak|dekath|thunak|"
    r"එකක්ත්|එකක්|එකත්|එක|දෙකක්|දෙකත්|දෙක|තුනක්|තුන|හතරක්|කීයක්|"
    r"ஒன்று|இரண்டு|மூன்று|எத்தனை)\s+){0,3}"
)
_EN_BOX = r"(?:in|inside)\s+(?:(?:the|this)\s+)?(?:box|package|bundle|set)"
_EN_INCLUDE_BEFORE = re.compile(
    rf"\b(?:includes?|comes? with|(?:supplied|provided|packaged) with|(?:i|we) (?:get|receive))\s+{_QUANTITY}$",
    re.I,
)
_EN_LOCAL_BOX_BEFORE = re.compile(r"^(?:is|are|do|how many)\s+(?:the\s+)?" + _QUANTITY + r"$", re.I)
_EN_BEFORE_CONDITION = re.compile(r"\b(?:if|when|while|after|once)\b", re.I)
_EN_OBJECT_END = re.compile(rf"^\s*(?:{_EN_BOX})?{_FINISH}", re.I)
_EN_INCLUDE_AFTER = re.compile(
    rf"^\s*(?:(?:is|are)\s+)?(?:included|supplied|provided|come(?:s)?)(?:\s+{_EN_BOX}|"
    r"\s+with\s+(?P<listing>(?!(?:itself|each|both|if|when|while|after|unless)\b)[\w'-]{1,40}"
    r"(?:\s+(?!(?:if|when|while|after|unless)\b)[\w'-]{1,40}){0,4}))?"
    rf"{_FINISH}", re.I,
)
_EN_LOCATIVE_AFTER = re.compile(rf"^\s*{_EN_BOX}{_FINISH}", re.I)
_SI_BOX = r"(?:\b(?:box|package|bundle|set)\s+එක(?:ේ|ට)|පෙට්ටි(?:යේ|යට)|පැකේජ(?:යේ|යට))"
_SI_AFTER = re.compile(
    rf"^\s*{_QUANTITY}(?:මුලින්\s+)?(?:(?:එක්කද|එක්ක)\s+)?(?:(?:{_SI_BOX})\s+)?"
    rf"(?:ලැබෙනවද|ලැබේද|එනවද|එන්නේ|එයිද|දෙනවද|ඇතුළත්ද|අඩංගුද|included(?:\s+(?:ද|da))?){_FINISH}",
    re.I,
)
_SI_LOCATIVE_AFTER = re.compile(rf"^\s*{_QUANTITY}{_SI_BOX}\s+තියෙනවද{_FINISH}", re.I)
_SL_AFTER = re.compile(
    rf"^\s*{_QUANTITY}(?:mulin\s+)?(?:(?:box|package|bundle)\s+(?:eke|ekata|ekka)\s+)?"
    rf"(?:(?:ekka|ekkada)\s+)?(?:enawada|ennawada|labennawada|denawada|included(?:\s+da)?){_FINISH}",
    re.I,
)
_TA_AFTER = re.compile(
    rf"^\s*(?:உம்|ம்)?\s*{_QUANTITY}(?:(?:பெட்டியில்|பொதியில்|பெட்டியுடன்|கூட)\s+)?"
    rf"(?:வருமா|சேருமா|வழங்கப்படுமா|சேர்க்கப்படுமா|தருவார்களா){_FINISH}",
    re.I,
)
_OUTSIDE = re.compile(
    r"\b(?:price|cost|refund|warranty|shipping|courier|checkout|track(?:ing)?|order now|buy now|"
    r"in stock|compatib\w*|fit my|work with|how (?:long|fast)|capacity|weight|weigh(?:s|ed)?|tare|"
    r"(?:another|different|other|earlier|previous) (?:item|listing|model|store|shop|seller)|"
    r"which (?:model|listing|product)|(?:add|put)\b[^.!?]{0,48}\b(?:cart|basket))\b"
    r"|මිල|වෙනම ගාණ|බර|ධාරිතාව|ගැළපෙනවද|ගැලපෙනවද|වෙන(?:ත්)? (?:කඩේ|model|මාදිලිය)|කලින් (?:මාදිලිය|එක)|"
    r"ඇණවුම් කරන්න|விலை|எடை|கொள்ளளவு|பொருந்துமா|முந்தைய மாடல்|வேறு கடை|கூடையில் சேர்க்க", re.I,
)
_DIMENSION = re.compile(r"\b\d+(?:\.\d+)?\s*(?:mm|cm|inch(?:es)?|watts?|volts?|mAh)\b", re.I)
_OTHER_PART = re.compile(
    r"(?:\band\b|\bor\b|සහ|හෝ|மற்றும்|அல்லது)\s*(?:(?:an?|the)\s+)?"
    r"(?:chargers?|adapters?|cables?|cords?|batter(?:y|ies)|ear tips|remote|carrying case)\b", re.I,
)
_EN_MODEL_SUBJECT = re.compile(
    r"^\s*(?:does|do|will|would|is|are)\s+(?P<subject>[\w'-]+(?:\s+[\w'-]+){0,6}?)\s+"
    r"(?:include|come with|supply|contains?|(?:supplied|provided|packaged) with)\b", re.I,
)
_CURRENT_SUBJECT = re.compile(
    r"(?:it|i|we|(?:this|that)(?: (?:box|package|set|kit|bundle|item|product|bag|cooler|pouch|cover))?|"
    r"(?:the|my) (?:current|selected) (?:box|package|set|kit|bundle|item|product|bag|cooler|pouch|cover)|"
    r"the (?:box|package|set|kit|bundle))", re.I,
)
_NAMED_OTHER_PREFIX = re.compile(r"^(?:[A-Za-z][A-Za-z0-9-]+\s+){1,4}$")
_ELLIPTIC_PREFIX = re.compile(
    r"^(?:(?:does|do|is|are|can|will) (?:it|this|that|i|we|there|the current item)|"
    r"(?:this|that|the) (?:one|item|box|bag)|in the (?:box|package)|how many)(?:\b|$)", re.I,
)
_NEGATED_MODEL_LEFT = re.compile(
    r"(?:\bnot|\bexcept|\brather than|\binstead of|\bdon't mean)\s+(?:the\s+)?$", re.I,
)
_NEGATED_MODEL_RIGHT = re.compile(
    r"^\s+(?:(?:eka|eke|එක|එකේ)\s+)?(?:neme(?:i|yi)?|නෙමෙයි|නෙවෙයි|வேண்டாம்)(?=$|[\s.!?,])", re.I,
)
_SECTIONS = re.compile(r"\n+|(?<=[.!?。])\s+")
_CLAUSES = re.compile(r";|,\s+(?:but|however)\s+", re.I)
_ACCESSORY_JOIN = re.compile(r"\s+(?:and|but|while|සහ|නමුත්|மற்றும்|ஆனால்)\s+", re.I)
_NEGATIVE = re.compile(
    r"\b(?:not (?:included|supplied|provided)|does not (?:include|come with)|"
    r"doesn't (?:include|come with)|sold separately|omitted)\b"
    r"|ඇතුළත් නැ|අඩංගු නැ|වෙනම (?:ගන්න|විකුණන)|சேர்க்கப்படவில்லை|தனியாக விற்க", re.I,
)
_POSITIVE = re.compile(
    r"\b(?:included|supplied|provided in (?:the )?(?:box|package)|comes? with|"
    r"(?:(?:this|the) )?(?:box|package|bundle|set) (?:contains?|includes?))\b"
    r"|ඇතුළත්|අඩංගුයි|(?:box|package|set|bundle)\s+එක(?:ේ|ට)\s+තියෙනවා"
    r"|சேர்க்கப்பட்டுள்ளது|பெட்டியில் வழங்கப்படுகிறது", re.I,
)
_REQUIREMENT_ONLY = re.compile(
    r"\b(?:compatible|requires?|required|needed|necessary|can hold|fits?|optional|integrated|built[- ]in|"
    r"may (?:be )?include(?:d)?|not guaranteed)\b"
    r"|අවශ්‍ය|ගැළපෙන|ගැලපෙන|தேவை|பொருந்தும்|உள்ளமைக்கப்பட்ட", re.I,
)
_NON_SELLER = re.compile(
    r"(?im)^\s*(?:customer|buyer|product)?\s*(?:reviews?|testimonials?|promotions?)\s*(?:[:—–-]|$)",
)
_PART_PREFIX = re.compile(
    r"^(?:(?:the|an?|one|two|three|four|detachable|removable|reusable|matching|spare|adjustable|"
    r"silicone|heat[- ]resistant|lid|drip|steam|drainage|standard|original|no|[0-9]{1,2}(?:\s*[×x])?)\s+)*$",
    re.I,
)
_DEPENDENT_SCOPE = re.compile(
    r"^(?:(?:this|that) (?:inclusion |offer |condition )?(?:only applies|applies only|"
    r"is only (?:included|provided))|only (?:applies|applicable|for|with|when|if|included|provided|available)|"
    r"unless\b|except (?:for|when|if)\b|මෙය අදාළ|இது\b.{0,70}மட்டுமே|"
    r"(?:[\w-]{1,30}\s+){1,3}(?:kit|bundle|set)\s+only[.!]?$)",
    re.I,
)
_BOX_HEADING = re.compile(r"^(?:in the box|package contents|box contents|included accessories)\s*:\s*$", re.I)
_BOX_INLINE = re.compile(r"^(?:in the box|package contents|box contents|included accessories)\s*:\s*\S", re.I)
_BOX_BULLET = re.compile(r"^[•●*+\-]\s+\S")
_BOX_SUBJECT = re.compile(
    r"^\s*(?:(?:this|the) )?(?:box|package|bundle|set)\s+(?:contains?|includes?|comes? with|"
    r"does not include|doesn't include)\s+(?:an? |the )?", re.I,
)
_COUNT_BEFORE_PART = re.compile(
    r"(?<!\w)(?:one|two|three|four|[1-9][0-9]?)\s*(?:[×x]\s*)?"
    r"(?:(?:reusable|matching|detachable|removable|spare)\s+){0,3}$",
    re.I,
)
_COUNT_AFTER_PART = re.compile(
    r"^\s*(?:එකක්|දෙකක්|තුනක්|හතරක්|ஒன்று|இரண்டு|மூன்று|"
    r"(?:[:x×(]\s*)(?:one|two|three|four|[1-9][0-9]?)\b)",
    re.I,
)
_REQUESTED_COUNT = re.compile(
    r"\b(?:two|three|four|[1-9][0-9]?|dekak|thunak|how many)\b"
    r"|දෙකක්|තුනක්|හතරක්|එකද|දෙකද|කීයක්ද|இரண்டு|மூன்று|எத்தனை",
    re.I,
)
_COUNT_UNKNOWN = {
    "en": "The listing doesn’t give a quantity.",
    "si": "ඒවා කීයක් ලැබෙනවද කියලා listing එකේ සඳහන් කරලා නැහැ.",
    "si-Latn": "Keeyak labenawada kiyala listing eke sadahan wela na.",
    "ta": "எண்ணிக்கை பட்டியலில் குறிப்பிடப்படவில்லை.",
}


@dataclass(frozen=True)
class BoxRequest:
    part: str
    asks_count: bool


def _clean(value):
    return unicodedata.normalize("NFKC", value).replace("’", "'").strip()


def _positive_inclusion_relation(text, start, end):
    before, after = text[:start], text[end:]
    if any(pattern.fullmatch(after) for pattern in (_SI_AFTER, _SI_LOCATIVE_AFTER, _SL_AFTER, _TA_AFTER)):
        return True
    # Inspect only the clause before the accessory, not a preceding
    # independent sentence or introductory purpose clause.
    prompt = re.split(r"[;:,.!?]", before)[-1].lstrip()
    if _EN_BEFORE_CONDITION.search(prompt):
        return False
    return bool(
        _EN_INCLUDE_AFTER.fullmatch(after)
        or (_EN_INCLUDE_BEFORE.search(prompt) and _EN_OBJECT_END.fullmatch(after))
        or (_EN_LOCAL_BOX_BEFORE.fullmatch(prompt) and _EN_LOCATIVE_AFTER.fullmatch(after))
    )


def single_box_request(message):
    text = _clean(message)
    if not _ASK.search(text) or _OUTSIDE.search(text) or _OTHER_PART.search(text) or _DIMENSION.search(text):
        return None
    matches = {key: match.span() for key, pattern in _PARTS.items() if (match := re.search(pattern, text, re.I))}
    if ear_hook := _EAR_HOOK_ASK.search(text):
        matches["ear hooks"] = ear_hook.span("part")
    if "drip tray" in matches:
        matches.pop("tray", None)
    if len(matches) != 1:
        return None
    part, (start, end) = next(iter(matches.items()))
    if not _positive_inclusion_relation(text, start, end):
        return None
    return BoxRequest(part, bool(_REQUESTED_COUNT.search(text)))


def box_listing_reference(message, matches, selected, detail, latest):
    """One exact mention, or the still-current displayed listing."""
    text = _clean(message)
    if len(matches) == 1:
        product = matches[0]
        for value in (product.get("name"), product.get("shortCode")):
            if not value:
                continue
            pattern = rf"(?<!\w){re.escape(_clean(value))}(?!\w)"
            if any(_NEGATED_MODEL_LEFT.search(text[:match.start()])
                   or _NEGATED_MODEL_RIGHT.match(text[match.end():])
                   for match in re.finditer(pattern, text, re.I)):
                return None
        return product["id"]
    subject = _EN_MODEL_SUBJECT.search(text)
    if (matches or (subject and not _CURRENT_SUBJECT.fullmatch(subject["subject"]))
            or (detail and selected and detail != selected)):
        return None
    # A terse different-model prompt ("Miro Cooler ice packs included?")
    # must not borrow the still-selected product simply because the model
    # isn't in this seller's current catalogue.
    for part in _PARTS.values():
        if match := re.search(part, text, re.I):
            prefix = text[:match.start()].lstrip()
            suffix = _EN_INCLUDE_AFTER.fullmatch(text[match.end():])
            if suffix and suffix["listing"] and not _CURRENT_SUBJECT.fullmatch(suffix["listing"].strip()):
                return None
            if (_EN_INCLUDE_BEFORE.search(prefix) and not subject
                    and not re.search(r"\b(?:i|we) (?:get|receive)\b", prefix, re.I)):
                return None
            if (_NAMED_OTHER_PREFIX.fullmatch(prefix) and not _ELLIPTIC_PREFIX.match(prefix.strip())
                    and not _EN_LOCAL_BOX_BEFORE.fullmatch(prefix) and not _PART_PREFIX.fullmatch(prefix)):
                return None
    candidate = detail or selected
    if latest and (not isinstance(latest, list) or latest != [candidate]):
        return None
    return candidate


def _seller_clause(clause, match, product_name):
    left = clause[:match.start()].lstrip()
    if _PART_PREFIX.fullmatch(left) or _BOX_SUBJECT.match(clause) or _BOX_INLINE.match(clause):
        return True
    return bool(re.match(rf"^(?:the )?{re.escape(_clean(product_name))}\s+(?:includes?|comes? with|"
                         r"does not include|doesn't include)\s+", clause, re.I))


def _separate_predicates(clause):
    """Do not copy a separate accessory's inclusion or exclusion."""
    for join in _ACCESSORY_JOIN.finditer(clause):
        left, right = clause[:join.start()], clause[join.end():]
        left_has = _POSITIVE.search(left) or _NEGATIVE.search(left) or _REQUIREMENT_ONLY.search(left)
        right_has = _POSITIVE.search(right) or _NEGATIVE.search(right) or _REQUIREMENT_ONLY.search(right)
        if left_has and right_has:
            return (left, right)
    return (clause,)


def _accessory_evidence(source, part, product_name, contains_other_model):
    """An unparsed primary mention blocks conflicting supplementary copy."""
    if not isinstance(source, str):
        return False, []
    pattern = re.compile(_PARTS[part], re.I)
    seen = bool(pattern.search(_clean(source)))
    claims = []
    if _NON_SELLER.search(source):
        return seen, claims
    heading = None
    other_scope = False
    statements = [statement.strip() for statement in _SECTIONS.split(source) if statement.strip()]
    for index, statement in enumerate(statements):
        if _DEPENDENT_SCOPE.search(statement):
            continue
        if contains_other_model(statement):
            other_scope, heading = True, None
            continue
        if other_scope and not re.match(rf"^(?:the )?{re.escape(_clean(product_name))}(?:\s|:)", statement, re.I):
            continue
        other_scope = False
        if _BOX_HEADING.fullmatch(statement):
            heading = statement
            continue
        listed_item = heading and _BOX_BULLET.search(statement)
        if not listed_item:
            heading = None
        if "?" in statement or "？" in statement:
            continue
        quote = f"{heading}\\n{statement}" if listed_item else statement
        conditions = []
        for following in statements[index + 1:]:
            if not _DEPENDENT_SCOPE.search(following):
                break
            conditions.append(following)
        suffix = " ".join(conditions)
        for span in _CLAUSES.split(statement):
            for local in _separate_predicates(span):
                local_quote = local.strip() if local != span else quote
                if suffix:
                    local_quote = f"{local_quote} {suffix}"
                normalized = _clean(local)
                if listed_item:
                    normalized = normalized.lstrip("•●*+- ")
                match = pattern.search(normalized)
                if not match or not _seller_clause(normalized, match, product_name):
                    continue
                if _NEGATIVE.search(normalized) or (
                    re.match(r"^no\s+", normalized, re.I) and not _REQUIREMENT_ONLY.search(normalized)
                ):
                    claims.append((False, local_quote, False))
                elif ((_POSITIVE.search(normalized) or listed_item or _BOX_INLINE.match(normalized))
                      and not _REQUIREMENT_ONLY.search(normalized)):
                    count_known = bool(_COUNT_BEFORE_PART.search(normalized[:match.start()])
                                       or _COUNT_AFTER_PART.match(normalized[match.end():]))
                    claims.append((True, local_quote, count_known))
    return seen, list(dict.fromkeys(claims))


_CHOOSE_LISTING = {
    "en": "Which exact listing do you mean? I can’t confirm what’s included until I know the model.",
    "si": "ඔයා අහන්නේ මොන listing එක ගැනද? මාදිලිය නොදැන box එකේ එන දේ තහවුරු කරන්න බැහැ.",
    "si-Latn": "Mona listing ekada oya ahanne? Model eka nathuwa box eke ena de confirm karanna ba.",
    "ta": "எந்தப் பட்டியலைக் கேட்கிறீர்கள்? மாடல் உறுதியாகாமல் பெட்டியில் என்ன வரும் என்று சொல்ல முடியாது.",
}


def box_listing_unknown(locale):
    return _CHOOSE_LISTING.get(locale, _CHOOSE_LISTING["en"])


def single_box_reply(product, request, locale, contains_other_model):
    for field in ("description", "aiDescription"):
        mentioned, claims = _accessory_evidence(
            product.get(field), request.part, product["name"], contains_other_model,
        )
        if len(claims) == 1:
            included, quote, count_known = claims[0]
            answer = f"{conversation_text('seller-specs', locale)} {quote}"
            if included and request.asks_count and not count_known:
                answer += " " + _COUNT_UNKNOWN.get(locale, _COUNT_UNKNOWN["en"])
            return answer
        if mentioned:
            break
    return conversation_text("unlisted-box-part", locale, part=request.part)
