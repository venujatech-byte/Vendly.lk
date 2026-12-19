"""Quote one comparable exterior dimension from two exact current listings."""
import re
import unicodedata

from app.services.shopping_device_runtime import device_model_reference
from app.services.shopping_holding_capacity import (
    _MODEL_EXTENSION, _OTHER_HEADING, _PRIMARY_HEADING, _UNIDENTIFIED_HEADING, _clean, _label_spans,
)
from app.services.text import word_characters
from app.services.whatsapp_messages import conversation_text


_OUTSIDE_FIELD = re.compile(
    r"\b(?:(?:overall\s+)?(?:outside|outer|external|exterior) (?:widths?|diameter|span)"
    r"|pita (?:palala|width)|rim[- ]to[- ]rim)\b"
    r"|පිටත(?:ේ)?\s+(?:පළල|විෂ්කම්භය)|வெளிப்புற\s+(?:அகலம்|விட்டம்)", re.I,
)
_ASK = re.compile(
    r"\b(?:what|how (?:wide|many)|compare|tell me|kiyada|keeyada|monawada|puluwanda)\b"
    r"|කීයද|කීයක්|කියන්න|எவ்வளவு|சொல்லுங்", re.I,
)
_OTHER = re.compile(
    r"\b(?:price|cost|LKR|Rs|budget|shipping|delivery|cart|checkout|warranty|"
    r"refund|buy|order|stock|alt(?:ernative)?|battery|weights?|load|heights?|depths?|lengths?|runtime|colou?r|material|"
    r"volume|capacity|fit guarantee|(?:will|can|does) (?:it|they|both|either) fit|which (?:one|model) fits|"
    r"wider|narrower|difference|and (?:what|how|can|does|is)\b|"
    r"previous|earlier|old model|(?:another|different|other) (?:shop|seller|store))\b"
    r"|මිල|බර|ඇණවුම්|අනිත් කඩේ|වෙනත් කඩේ|කලින් පෙන්න|වඩා පළල|"
    r"விலை|வாங்க|முன்னால்|வேறு\s+கடை", re.I,
)
_INSIDE = re.compile(r"\b(?:inside|inner|internal|athule)\b|ඇතුළ|உள்புற", re.I)
_INSIDE_ONLY_EXCLUSION = re.compile(
    r"(?:\b(?:ignore|not|don't use)\b[^.!?]{0,16}\b(?:the )?(?:inside|inner|internal)"
    r"|\b(?:inside|inner|internal)\b[^.!?]{0,25}\b(?:don't matter|not needed)"
    r"|\bathule\b[^.!?]{0,30}\b(?:nemei|newei|epa)|ඇතුළ[^.!?]{0,22}(?:නෙවෙයි|නෙමෙයි|එපා)"
    r"|உள்புற[^.!?]{0,24}(?:வேண்டாம்|அல்ல))", re.I,
)
_SL_WIDTH = re.compile(r"\b(?:pita palala|athule|wen wenama|ekai|riyaka|kiyada|monawada)\b", re.I)
# Width-only residual language: an unresolved extra model is not an option
# we may silently drop from a requested comparison.
_RESIDUAL = frozenset("""
a above across actually all and are as at attached both by can compare diameter diameters dimensions do
does dont each edge edges exterior external fixed for give handles handle how ignore including inner inside
installed is it its lip matter measured not of on or outer outside overall please rails rim rims say side size
span tell the these to two usable what whats width widths with would
athule dala eka ekai eke epa gana kiyanna nemei newei pita palala puluwanda space thiyeddi wen wenama monawada
එක එකේ එකෙයි එකත් එක්ක කීයද කියන්න පිටත පළල විෂ්කම්භය ඇතුළේ මිනුම නෙවෙයි
எவ்வளவு அலமாரிக்குள் வைக்க இரண்டுக்கும் வெளிப்புற அகலம் அளவு விட்டம் கைப்பிடியையும் சேர்த்து சொல்லுங்க
""".casefold().split())
_JOIN = re.compile(r"(?<!\S)(?:and|or|saha|ho|සහ|හෝ|மற்றும்|அல்லது|&)(?=\s|$|[,.?])", re.I)
# Only an explicit list of three models for an exterior-width comparison.
_THREE_MODEL_FORM = (
    re.compile(r"^(?:please )?compare the (?:outside|outer|external|exterior) widths? of (?P<names>.+)$", re.I),
    re.compile(r"^(?P<names>.+) (?:කියන )?තුනේ(?:ම)? පිටත පළල සසඳන්න$"),
    re.compile(r"^(?P<names>.+) thuna(?:ma)? pita palala (?:sasandanna|sasadanna)$", re.I),
    re.compile(r"^(?P<names>.+) ஆகியவற்றின் வெளிப்புற அகல(?:ம்|த்தை) ஒப்பிடு(?:ங்கள்)?$"),
)
_OPERAND_SEPARATOR = re.compile(r"\s*,?\s+(?:and|saha|සහ|மற்றும்)\s+|\s*,\s*", re.I)
_SHORT_JOIN = re.compile(
    r"\s*(?:,|and|saha|සහ|மற்றும்|ekai|එකෙයි)"
    r"(?:\s+(?:the )?(?:outside|outer|external|exterior) (?P<kind>width|diameter) of)?\s*", re.I,
)
_SHORT_FIRST_KIND = re.compile(r"\b(?:outside|outer|external|exterior) (?P<kind>width|diameter) of\s*$", re.I)
_SHORT_OTHER = re.compile(
    r"\b(?:fit|fits|fitting|clearance|opening|old|earlier|prior|past|previous|former|"
    r"kalin|issella|other store|under|budget|warranty|shipping|price|cost)\b"
    r"|කලින්|පෙර|ගැළපේ|ගැලපෙ|මිල|முன்னால்|முந்தைய|பொருந்துமா|விலை", re.I,
)
_VALUE_GUESS = r"\d{1,4}(?:\.\d{1,3})?\s*(?:mm|cm|in(?:ch(?:es)?)?)?"
_SHORT_VALUE_CHECK = re.compile(
    rf"(?:(?:oven|pan|tin) )?widths? compare (?:karaddi|karana kota) (?P<first>[^\W\d_]+)"
    rf" {_VALUE_GUESS}\s+(?:saha|and|ekai) (?P<second>[^\W\d_]+) {_VALUE_GUESS}\s*(?:da|neda)\?"
    r"\s*(?:inside|internal|inner) (?:widths?|sizes?|diameter) mix karanna epa[.!]?", re.I,
)
_FIELD_END = {"width": ("width", "පළල", "அகலம்"), "diameter": ("diameter", "විෂ්කම්භය", "விட்டம்")}
_NON_MODEL_WORDS = frozenset("""
after as at before budget courier day delivery difference excluding fit fits for how i in include including
into is less mine model more my not now one ones only other please price rank same second shelf shipping
show shown size stock that the their these this to warranty what when which width will with without
kalin nemei විතරයි කලින් ඕනේ නෙවෙයි ඒක முன்னால் மட்டும்
""".split())
_QUALIFIERS = {
    "rim": re.compile(r"\brim\b|දාරය|விளிம்பு", re.I),
    "rails": re.compile(r"\b(?:side )?rails\b|රේල්|தண்டுகள்", re.I),
    "handles": re.compile(r"\bhandles?\b|හැන්ඩ්ල්|හසුරුව|கைப்பிடி", re.I),
}
_PART_LABELS = {
    "rim": r"(?:the )?rim|දාරය|விளிம்பு",
    "rails": r"(?:(?:the|both) )?(?:side )?rails|රේල්|தண்டுகள்",
    "handles": r"(?:(?:the|both) )?(?:fixed )?(?:carry )?handles?|හැන්ඩ්ල්|හසුරුව|கைப்பிடி",
}
_PART_ONLY = re.compile("|".join(f"(?:{part})" for part in _PART_LABELS.values()), re.I)
_POSITIVE_PART = {
    part: re.compile(rf"\b(?:incl(?:uding)?\.?|with)\s+(?:{label})(?!\w)|"
                     rf"(?:{label})\s+(?:included|installed|fitted|attached|ඇතුළුව|சேர்த்து)\b", re.I)
    for part,label in _PART_LABELS.items()
}
_EXCLUDED_PART = re.compile(
    r"\b(?:not|excluding|without|minus)\s+(?:(?:the|fixed|side|carry)\s+){0,3}(?:rim|rails|handles?)\b",
    re.I,
)
_INTERVAL = re.compile(r"^\s*(?:to|through|or|and|[−–—×x-])\s*\d", re.I)
_SOURCE_FIELD = re.compile(
    r"^(?:(?:the|its) )?(?:(?:overall )?(?:outside|outer|external|exterior) (?:width|diameter|span)"
    r"|පිටත\s+(?:පළල|විෂ්කම්භය)|வெளிப்புற\s+(?:அகலம்|விட்டம்))(?=$|[\s:—–-])", re.I,
)
_MEASURE = re.compile(r"(?<![\w.,/-])(?P<value>\d{1,4}(?:\.\d{1,3})?)\s*(?:mm|cm|m|inches|inch|in)(?!\w)", re.I)
_LINK = re.compile(
    r"^\s*(?:(?:is|එක|ஆகும்)\s*)?(?:(?:with|including|across|measured across)\s+[\w\s-]{1,60}?)?"
    r"\s*(?:[:=–—-]\s*)?$", re.I,
)
_NOT_EXACT = re.compile(
    r"\b(?:approx(?:imately)?|about|up to|at least|between|range|varies|"
    r"carton|shipping|packing|estimated|not (?:listed|stated|known|verified)|"
    r"without (?:the )?(?:handles?|rails|rim)|(?:handles?|rails) (?:removed|retracted|not fitted))\b",
    re.I,
)
_PHYSICAL_QUALIFIER = re.compile(
    r"^(?:only (?:with|when)|when (?:assembled|folded|closed|open)|without |measure(?:d)? with|"
    r"correction|revised dimensions)\b", re.I,
)
_SOURCE_SECTIONS = re.compile(r"\n+|;|(?<=[.!?。])\s+")


def exterior_span_question(message):
    if not isinstance(message, str) or len(message) > 350:
        return False
    text = _clean(message)
    return bool(_OUTSIDE_FIELD.search(text) and _ASK.search(text) and not _OTHER.search(text)
                and len(re.findall(r"[?？]", text)) <= 1
                and (not _INSIDE.search(text) or _INSIDE_ONLY_EXCLUSION.search(text)))


def exterior_three_model_names(message):
    """Return the bounded list text, without loading the catalogue on unrelated turns."""
    if not isinstance(message, str) or len(message) > 250:
        return None
    text = _clean(message).rstrip("?.!？")
    if _OTHER.search(text) or _INSIDE.search(text):
        return None
    for pattern in _THREE_MODEL_FORM:
        if match := pattern.fullmatch(text):
            return match["names"]
    return None


def exterior_unresolved_third(names, products, latest):
    """Detect one unresolved operand, never fill it from a shared model word."""
    if not isinstance(latest, list) or len(latest) < 2:
        return False
    spans = [span.span() for item in products for span in _label_spans(names, item)]
    separators = [match for match in _OPERAND_SEPARATOR.finditer(names) if not any(
        start <= match.start() and match.end() <= end for start, end in spans
    )]
    if len(separators) != 2:
        return False
    first, second = separators
    operands = names[:first.start()], names[first.end():second.start()], names[second.end():]
    labels = [(item["id"], word_characters(label).split()) for item in products
              for label in (item.get("name"), item.get("shortCode")) if label]
    bound, unresolved = set(), 0
    for operand in operands:
        tokens = word_characters(operand).split()
        token_set = set(tokens)
        exact = {ident for ident, label in labels if label == tokens}
        if len(exact) == 1:
            bound.update(exact)
        elif (not exact and 2 <= len(tokens) <= 6 and token_set.isdisjoint(_NON_MODEL_WORDS)
              and all(any(char.isalpha() for char in word) for word in tokens)
              and all(char.isalnum() or char in " -'’‐‑" or unicodedata.category(char)[0] == "M" for char in operand)
              and not any(token_set.issubset(label) for _, label in labels)):
            unresolved += 1
        else:
            # An actual alias/ambiguous alias or a non-model phrase is outside this guard.
            return False
    return unresolved == 1 and len(bound) == 2 and all(ident in latest for ident in bound)


def exterior_short_value_labels(message):
    """Two per-label number guesses plus an explicit request to ignore inside size."""
    if isinstance(message, str) and len(message) <= 220:
        match = _SHORT_VALUE_CHECK.fullmatch(_clean(message))
        if match:
            return match["first"].casefold(), match["second"].casefold()
    return None


def _known_label_words(product):
    return set(word_characters(" ".join([
        str(product.get("name") or ""), str(product.get("shortCode") or ""),
        *(str(variant.get("sku") or "") for variant in product.get("variants") or []),
    ])).split())


def exterior_short_targets(message, products, latest, prior=(), value_labels=None):
    """Ground short buyer labels only in two currently shown, distinct family cards."""
    if not isinstance(latest, list) or len(latest) != 2 or latest[0] == latest[1]:
        return None
    if len(message) > 220 or _OTHER.search(message) or _SHORT_OTHER.search(message):
        return None
    by_id = {p["id"]: p for p in products}
    if any(not isinstance(key, str) or key not in by_id for key in (*latest, *prior) if key is not None):
        return None
    if not all(latest):
        return None
    items = [by_id[key] for key in latest]
    titles = [word_characters(item["name"]).split() for item in items]
    if any(len(title) < 2 for title in titles) or titles[0][:-1] != titles[1][:-1]:
        return None
    aliases = [title[-1] for title in titles]
    if aliases[0] == aliases[1] or any(len(alias) < 3 or not alias.isalpha() for alias in aliases):
        return None
    owners = [(item["id"], _known_label_words(item)) for item in products]
    if any(alias in words and ident != item["id"]
           for alias, item in zip(aliases, items) for ident, words in owners):
        return None

    if value_labels is not None:
        return (items, {}) if set(value_labels) == set(aliases) else None
    if not exterior_span_question(message):
        return None
    text = _clean(message)
    matches = []
    for alias, item in zip(aliases, items):
        hits = list(re.finditer(rf"(?<![\w+‐‑-]){re.escape(alias)}(?![\w+‐‑-])", text, re.I))
        if len(hits) != 1:
            return None
        matches.append((hits[0], item["id"]))
    (first, first_id), (second, second_id) = sorted(matches, key=lambda match: match[0].start())
    join = _SHORT_JOIN.fullmatch(text[first.end():second.start()])
    if not join or any(not (first.end() <= cue.start() < second.start()) for cue in _JOIN.finditer(text)):
        return None
    prefix = text[:first.start()]
    residual = " ".join((prefix, text[first.end():second.start()], text[second.end():]))
    if not set(word_characters(residual.replace("'", "")).split()) <= _RESIDUAL:
        return None
    kinds = {}
    if join["kind"]:
        if not (first_field := _SHORT_FIRST_KIND.search(prefix)):
            return None
        kinds = {first_id: first_field["kind"].casefold(), second_id: join["kind"].casefold()}
    return items, kinds


def exterior_span_locale(message, fallback):
    if re.search(r"[\u0d80-\u0dff]", message):
        return "si"
    if re.search(r"[\u0b80-\u0bff]", message):
        return "ta"
    return "si-Latn" if _SL_WIDTH.search(message) else fallback


def exterior_span_targets(message, matches, latest):
    if (len(matches) != 2 or not isinstance(latest, list)
            or not all(item["id"] in latest for item in matches)):
        return None
    text = _clean(message)
    found = []
    for item in matches:
        spans = list(_label_spans(text, item))
        if (not spans or not device_model_reference(text, item)[0]
                or any(_MODEL_EXTENSION.match(text[span.end():]) for span in spans)):
            return None
        found.append([span.span() for span in spans])
    (_, first_end), (second_start, _) = sorted(group[0] for group in found)
    all_spans = sorted((coords for group in found for coords in group), reverse=True)
    if any(not (first_end <= join.start() < second_start or any(
        start <= join.start() < end for start, end in all_spans
    )) for join in _JOIN.finditer(text)):
        return None
    for start, end in all_spans:
        text = text[:start] + " " * (end - start) + text[end:]
    suffixes = [item["name"].split()[-1] for item in matches]
    for suffix in suffixes:
        if suffixes.count(suffix) == 1:
            text = re.sub(
                rf"(?<!\w){re.escape(suffix)}(?=\s+(?:එකේ|eke|இன்)\s+(?:rim|rails|handles?)\b)",
                " ", text, flags=re.I,
            )
    words = "".join(c if unicodedata.category(c)[0] in "LMN" else " "
                    for c in text.casefold().replace("'", "")).split()
    return matches if set(words) <= _RESIDUAL else None


def _required_parts(message, items):
    required = {item["id"]: set() for item in items}
    suffixes = [item["name"].split()[-1] for item in items]
    message = _clean(message)
    request = message
    # The two items have already been bound. A word in an exact title is not
    # a requested condition. Leave part-only labels conservative: e.g. "Rim"
    # can itself be the explicitly requested part, not another model mention.
    ambiguous = (_PART_ONLY, _OUTSIDE_FIELD, _EXCLUDED_PART, *_POSITIVE_PART.values())
    spans = {
        span.span() for item in items for span in _label_spans(message, item)
        if not any(pattern.fullmatch(span.group()) for pattern in ambiguous)
    }
    for start, end in sorted(spans, reverse=True):
        request = request[:start] + " " * (end - start) + request[end:]
    for key, pattern in _QUALIFIERS.items():
        for match in pattern.finditer(request):
            # Keep original offsets for a condition attached to a named model.
            prefix = message[:match.start()]
            # "Round එකේ rim" is a qualifier of an already exactly named
            # model. The suffix never resolves an item by itself.
            attached = [item for item, suffix in zip(items, suffixes) if suffixes.count(suffix) == 1 and
                        re.search(rf"(?<!\w){re.escape(suffix)}\s+(?:එකේ|eke|இன்)\s*$", prefix, re.I)]
            for item in attached if len(attached) == 1 else items:
                required[item["id"]].add(key)
    return required


def _span_claims(source, product, contains_other_model, expected_kind=None):
    if not isinstance(source, str):
        return set()
    statements = [part.strip() for part in _SOURCE_SECTIONS.split(source) if part.strip()]
    claims, blocked = set(), False
    for index, statement in enumerate(statements):
        if _PRIMARY_HEADING.fullmatch(statement):
            blocked = False
            continue
        if _OTHER_HEADING.match(statement) or _UNIDENTIFIED_HEADING.fullmatch(statement) or contains_other_model(statement):
            blocked = True
            continue
        text = _clean(statement).lstrip("•*- ")
        label = next((span for span in _label_spans(text, product) if span.start() == 0), None)
        if label:
            text = text[label.end():].lstrip(" :—–-")
        marker = _SOURCE_FIELD.match(text)
        if blocked or not marker:
            continue
        if expected_kind and not marker.group().casefold().endswith(_FIELD_END[expected_kind]):
            return None
        trailing = text[marker.end():]
        values = list(_MEASURE.finditer(trailing))
        if (len(values) != 1 or not re.search(r"[1-9]", values[0]["value"])
                or not _LINK.fullmatch(trailing[:values[0].start()])
                or "?" in text or _NOT_EXACT.search(text) or _EXCLUDED_PART.search(text)
                or _INTERVAL.match(trailing[values[0].end():])):
            return None
        # Do not detach a separate condition we cannot safely bind to this assertion.
        if index + 1 < len(statements) and _PHYSICAL_QUALIFIER.match(statements[index + 1]):
            return None
        claims.add(statement)
    return claims


def exterior_span_reply(message, items, locale, has_other_model, short_fields=None):
    if items is None:
        return None
    required = _required_parts(message, items)
    lines = []
    for item in items:
        def other_model(text):
            return has_other_model(text, item["id"])
        expected_kind = short_fields.get(item["id"]) if short_fields is not None else None
        primary = _span_claims(item.get("description"), item, other_model, expected_kind)
        extra = _span_claims(item.get("aiDescription"), item, other_model, expected_kind)
        if not primary or len(primary) != 1 or extra is None or (extra and primary != extra):
            return None
        quote = next(iter(primary))
        if short_fields is not None and _SHORT_OTHER.search(quote):
            return None
        if any(not _POSITIVE_PART[key].search(quote) for key in required[item["id"]]):
            return None
        lines.append(f"• {item['name']}: {quote}")
    return "\n".join([conversation_text("seller-specs", locale), *lines])
