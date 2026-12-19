"""Read-only answers from the current seller's typed warranty policy."""
from dataclasses import dataclass
import re
import unicodedata

from app.services.whatsapp_messages import conversation_text


_WARRANTY = re.compile(r"\bwarrant(?:y|ies)\b|වගකීම|වගකීම්|உத்தரவாத", re.I)
_QUESTION = re.compile(
    r"[?？]|\b(?:how|which|what|does|can|thiyenawada|puluwanda|oneda|keeyak|kochchara)\b"
    r"|කොච්චර|ඕනද|පුළුවන්ද|කීයද|එකමද|எந்த|எத்தனை|தேவையா|முடியுமா", re.I,
)
_TRANSACTION = re.compile(
    r"\b(?:add\b[^.!?]{0,60}\bto (?:my |the )?(?:cart|basket)|buy now|(?:place|cancel) (?:an? |my |the )?order|"
    r"i (?:want|would like) to (?:order|buy)|(?:buy|order) (?:one|two|this|that|\d+)|"
    r"(?:please |^)(?:submit|file|open|approve) (?:an? |my |this )?(?:warranty )?claim|"
    r"(?:ask|contact|message) the seller|another (?:shop|seller))\b|ඇණවුම තහවුරු|ඇණවුම් කරන්න|கூடையில் சேர்க்க|ஆர்டர் செய்ய",
    re.I,
)
_DURATION = re.compile(
    r"\b(?:\d{1,4}|one|two|three|four|five|six|seven|eight|nine|ten|twelve)\s*[- ]?"
    r"(?:(?:business|working|calendar) )?(?:hours?|days?|weeks?|months?|years?)\b"
    r"|(?:මාස|දින|දවස්|අවුරුදු|நாட்கள்|மாதங்கள்|வருடங்கள்)\s*\d+"
    r"|\d+\s*(?:දින|මාස|දවස්|நாள்|மாதம்|ஆண்டு)", re.I,
)
_COMPONENTS = {
    "frame": r"\b(?:frame|chassis)\b|රාමුව|சட்டகம்",
    "pad": r"\bseat (?:pad|cushion)\b|ආසන (?:පෑඩ්|කුෂන්)|இருக்கை மெத்தை",
    "battery": r"\bbatter(?:y|ies)\b|බැටරි|பேட்டரி",
    "motor": r"\bmotor\b|මෝටර|மோட்டார்",
    "display": r"\b(?:screen|display)\b|තිරය|திரை",
}
_DAMAGE = {
    "fading": r"\b(?:fad(?:e|es|ed|ing)|colou?r (?:change[ds]?|fad\w+)|pata wenas)\b|පාට වෙනස්|நிறம் மாற",
    "wear": r"\b(?:wear(?: and tear)?|worn)\b|ගෙවී|தேய்மானம்",
    "scratch": r"\bscratch\w*\b|සීරී|கீறல்",
    "liquid": r"\b(?:water|liquid|spill\w*|wathura|di(y|ya)ra)\b|වතුර|දියර|தண்ணீர்|நீர்",
    "drop": r"\b(?:drop(?:ped|ping|s)?|impact)\b|වැටු|கீழே விழு",
    "misuse": r"\b(?:misuse|accidental damage)\b|වැරදි භාවිත|தவறான பயன்பாடு",
}
_PROOF = {
    "purchase": r"\b(?:proof of purchase|purchase proof|receipt|invoice)\b|බිල්පත|රිසිට්|ரசீது",
    "label": r"\b(?:model|serial) label\b|මාදිලි ලේබල|மாதிரி லேபிள்",
    "serial": r"\bserial (?:no\.?|number)\b|අනුක්‍රමික අංකය|வரிசை எண்",
    "reference": r"\border (?:id|reference|number)\b|ඇණවුම් අංකය|ஆர்டர் எண்",
    "photo": r"\b(?:photo\w*|picture|image)\b|ඡායාරූප|පින්තූර|புகைப்படம்",
}
_MAKER = re.compile(r"\b(?:manufacturer|maker|brand)(?:'s)?\b|නිෂ්පාදක|உற்பத்தியாளர்", re.I)
_MAKER_TERMS = re.compile(r"\b(?:manufacturer|maker|brand)(?:'s)?\s+warrant(?:y|ies)\b"
                          r"|නිෂ්පාදක වගකීම්|உற்பத்தியாளர் உத்தரவாத", re.I)
_SELLER = re.compile(r"\b(?:seller|shop|retailer)(?:'s)?\b|විකුණුම්කරු|කඩේ|விற்பனையாளர்", re.I)
_WHO = re.compile(r"\b(?:who|whose|provided by|seller or|shop or|official)\b|කවුද|කඩේ දෙන|யார்", re.I)
_PROOF_CONTEXT = re.compile(r"\b(?:claim|proof)\b|ඉල්ලීම|සාක්ෂි|கோரிக்கை|சான்று", re.I)
_REVIEW = re.compile(r"\b(?:review\w*|inspect\w*|approv\w*|decision|respond\w*|reply)\b|පරීක්ෂ|තහවුරු|பரிசோத|பரிசீல", re.I)
_APPROVAL = re.compile(r"\b(?:approv\w*|authori[sz]\w*|guarantee\w*)\b|අනුමත|තහවුරු|ஒப்புதல்|உறுதி", re.I)
_NO_COVER = re.compile(
    r"\b(?:not (?:defects? )?covered|not defects? covered|exclud\w*|does not cover|not eligible)\b"
    r"|ආවරණය නො|ඇතුළත් නැ|விலக்கு|பொருந்தாது", re.I,
)
_BARE_DAMAGE = r"(?:wear(?: and tear)?|fading|scratches?|drops?|water damage|liquid damage|misuse|accidental damage)"
_UNQUALIFIED_EXCLUSION = re.compile(
    rf"{_BARE_DAMAGE}(?:(?:,? and |, ){_BARE_DAMAGE}){{0,7}} (?:is|are) "
    r"(?:not (?:defects? )?covered|excluded)(?: under (?:this |the )?(?:seller )?warranty)?[.!]?", re.I,
)
_NO_DAMAGE_COVER = {
    "en": "That damage is not covered by this warranty.",
    "si": "ඒ හානිය මේ වගකීමෙන් ආවරණය වෙන්නේ නැ.",
    "si-Latn": "E damage eka me warranty eken cover wenne na.",
    "ta": "அந்தச் சேதம் இந்த உத்தரவாதத்தில் சேராது.",
}
_REQUIRED = re.compile(r"\b(?:need\w*|requir\w*|give|provide|include|submit|must|for review)\b|අවශ්‍ය|எடுத்துவர|தேவை", re.I)
_PHOTO_LIMIT = re.compile(
    r"\b(?:not (?:an? )?(?:approval|approved)|does not (?:mean|constitute|guarantee|approve)|"
    r"doesn't (?:mean|constitute|guarantee|approve)|only (?:for|used for) review)\b"
    r"|අනුමැතියක් නො|ஒப்புதல் அல்ல", re.I,
)
_REPLACEMENT = re.compile(r"\b(?:repair\w*|replac\w*|aluth ekak\w*)\b|අලුත්වැඩියා|මාරු කරන|අලුතින්|பழுது|மாற்று", re.I)
_WHOLE = re.compile(r"\b(?:whole|entire|new|aluth ekak\w*)\b|මුළු|අලුතින්|முழு|புதிய", re.I)
_TIMING_ASK = re.compile(
    r"\b(?:how (?:long|many)|when|turnaround|sla|same day|dawas (?:keeyak|kiyak))\b"
    r"|කොච්චර කල්|දවස් කීයක්|எத்தனை நாட்கள்|எப்போது", re.I,
)
_TIMING_EVIDENCE = re.compile(
    r"\b(?:(?:inspection|review|decision) (?:(?:is|will be) )?(?:normally |usually )?"
    r"(?:completed|finished|made|takes?)|(?:claims?|requests?) (?:are|will be) (?:reviewed|inspected|decided)"
    r"|(?:completes?|finishes?) (?:its |the )?(?:warranty )?(?:inspection|review)"
    r"|responds?|replies|decides)\s+(?:within|in|after|same day|(?=\d|one|two|three|five|seven))", re.I,
)
_NO_PUBLICATION = re.compile(r"\b(?:not (?:published|listed|stated|specified)|no fixed)\b", re.I)
_REPAIR_CONDITION = re.compile(
    r"\b(?:inspect\w*|before deciding|subject to|not guarantee\w*|does not (?:promise|guarantee))\b"
    r"|පරීක්ෂ|சோதனை", re.I,
)
_NO_NEW_REPLACEMENT = re.compile(
    r"\b(?:(?:does not|doesn't) (?:guarantee|promise)|no guarantee of) a (?:new|whole)\b"
    r"|\b(?:new|whole) (?:unit|item|replacement) is not guaranteed\b", re.I,
)
_NO_NEW = {
    "en": "A new replacement isn’t guaranteed.",
    "si": "අලුත් එකක් ලැබෙන බවට සහතික නැ.",
    "si-Latn": "Aluth ekak labenawa kiyala sure na.",
    "ta": "புதிய பொருள் வழங்கப்படும் என்று உத்தரவாதமில்லை.",
}
_CONTINUATION = re.compile(
    r"^(?:(?:however|note that),?\s+)?(?:only (?:if|after|when|for)|except (?:if|when|for)|"
    r"(?:this|that) (?:coverage|term|period|warranty|limit) (?:applies|starts|begins)|"
    r"මෙය අදාළ|இதற்கு மட்டும்)\b", re.I,
)
_SINGLISH = re.compile(
    r"\b(?:eke|eka|oneda|pata wenas|thiyena\w*|puluwanda|kochchara|dawas|dunnama|aluth ekak\w*)\b", re.I,
)
_TEMPLATES = {
    "en": ("Seller’s published warranty terms:", "The policy doesn’t state the manufacturer warranty terms.",
           "The policy doesn’t state when a warranty review will be completed.",
           "The policy doesn’t say that sending a photo approves a warranty claim."),
    "si": ("විකුණුම්කරු පළ කර ඇති වගකීම් කොන්දේසි:",
           "නිෂ්පාදක වගකීමේ කොන්දේසි මේ ප්‍රතිපත්තියේ සඳහන් කරලා නැහැ.",
           "වගකීම් ඉල්ලීම පරීක්ෂා කරලා අවසන් කරන කාලය සඳහන් කරලා නැහැ.",
           "ඡායාරූපයක් එවීමෙන් වගකීම් ඉල්ලීම අනුමත වන බව සඳහන් කරලා නැහැ."),
    "si-Latn": ("Seller dala thiyena warranty conditions:",
                "Manufacturer warranty conditions policy eke sadahan wela na.",
                "Fixed review time ekak policy eke dala na, e nisa thahawuru karanna ba.",
                "Photo ekak ewuwama claim eka approve wenawa kiyala policy eke sadahan wela na."),
    "ta": ("விற்பனையாளர் வெளியிட்ட உத்தரவாத நிபந்தனைகள்:",
           "உற்பத்தியாளர் உத்தரவாத நிபந்தனைகள் கொள்கையில் குறிப்பிடப்படவில்லை.",
           "உத்தரவாதக் கோரிக்கை பரிசீலனை எப்போது முடியும் என்று கொள்கையில் குறிப்பிடப்படவில்லை.",
           "புகைப்படம் அனுப்பினாலே கோரிக்கை அங்கீகரிக்கப்படும் என்று கொள்கையில் கூறப்படவில்லை."),
}


def _matches(patterns, message):
    return {kind for kind, pattern in patterns.items() if re.search(pattern, message, re.I)}


@dataclass(frozen=True)
class WarrantyQuestion:
    kind: str
    subjects: frozenset = frozenset()
    component_scope: frozenset = frozenset()


def warranty_question(message):
    if not _QUESTION.search(message) or _TRANSACTION.search(message):
        return None
    warranty = _WARRANTY.search(message)
    review = _REVIEW.search(message)
    proof = _matches(_PROOF, message)
    components = _matches(_COMPONENTS, message)
    damage = _matches(_DAMAGE, message)
    if _TIMING_ASK.search(message) and review and (warranty or re.search(
            r"\bservice desk\b|සේවා මධ්‍යස්ථානය|சேவை மையம்", message, re.I)):
        return WarrantyQuestion("timing")
    if warranty and "photo" in proof and _APPROVAL.search(message):
        return WarrantyQuestion("photo", frozenset(proof))
    if warranty and proof and (_PROOF_CONTEXT.search(message) or _REQUIRED.search(message)):
        return WarrantyQuestion("proof", frozenset(proof))
    if warranty and damage:
        return WarrantyQuestion("exclusion", frozenset(damage), frozenset(components))
    if warranty and _MAKER.search(message):
        return WarrantyQuestion("seller" if _WHO.search(message) else "manufacturer",
                                component_scope=frozenset(components))
    if _REPLACEMENT.search(message) and (warranty or (components and _WHOLE.search(message))):
        return WarrantyQuestion("replacement", frozenset(components))
    # Two explicit components plus a period can be a comparison even if the
    # buyer assumes "warranty" is understood. One bare period is not enough.
    if components and (warranty or (len(components) == 2 and _DURATION.search(message))):
        return WarrantyQuestion("component", frozenset(components))
    return None


def warranty_policy_locale(message, fallback):
    if re.search(r"[\u0d80-\u0dff]", message):
        return "si"
    if re.search(r"[\u0b80-\u0bff]", message):
        return "ta"
    if _SINGLISH.search(message):
        return "si-Latn"
    return fallback if fallback in _TEMPLATES else "en"


def _scoped_statements(source, product_id, product_mentions):
    """Keep full statements and immediate qualifiers without crossing models."""
    bundles = []
    active_scope = set()
    for line in re.split(r"\n+|(?<=[.!?])\s+", source):
        raw = line.strip()
        if not raw:
            continue
        scope = product_mentions(raw)
        if scope:
            active_scope = scope
        elif bundles and _CONTINUATION.search(raw):
            old, bound_scope = bundles[-1]
            bundles[-1] = (f"{old} {raw}", bound_scope)
            continue
        bundles.append((raw, active_scope))
    for raw, scoped in bundles:
        if not scoped or (product_id and scoped == {product_id}):
            yield raw, unicodedata.normalize("NFKC", raw)


def warranty_policy_text(source, request, locale, product_id, product_mentions):
    label, maker_unknown, timing_unknown, photo_unknown = _TEMPLATES[locale]
    unavailable = conversation_text("unknown", locale)
    unknown = {"manufacturer": maker_unknown, "timing": timing_unknown, "photo": photo_unknown}.get(request.kind, unavailable)
    terms, covered, maker_terms, covered_damage = [], set(), [], set()
    for raw, text in _scoped_statements(source, product_id, product_mentions):
        components = _matches(_COMPONENTS, text)
        if request.component_scope and components and not components & request.component_scope:
            continue
        proof = _matches(_PROOF, text)
        term = _WARRANTY.search(text) and _DURATION.search(text)
        condition = _REPLACEMENT.search(text) and _REPAIR_CONDITION.search(text)
        manufacturer = bool(_MAKER_TERMS.search(text) and (term or _NO_PUBLICATION.search(text)))
        if manufacturer:
            maker_terms.append(raw)
        if request.kind == "component" and term and components & request.subjects:
            covered |= components & request.subjects
        elif request.kind == "exclusion" and (damage := _matches(_DAMAGE, text) & request.subjects):
            if not _NO_COVER.search(text):
                if re.search(r"\b(?:is|are) covered\b|\bwarranty covers?\b", text, re.I):
                    covered_damage |= damage
                    terms.append(raw)
                continue
            covered |= damage
        elif request.kind == "proof" and _REQUIRED.search(text) and proof & request.subjects:
            covered |= proof & request.subjects
        elif request.kind == "photo" and "photo" in proof and _PHOTO_LIMIT.search(text) and (
                _APPROVAL.search(text) or _REVIEW.search(text)):
            pass
        elif request.kind == "seller" and term and _SELLER.search(text):
            pass
        elif request.kind == "manufacturer" and manufacturer:
            pass
        elif request.kind == "timing" and _REVIEW.search(text) and (
                (_TIMING_EVIDENCE.search(text) and (_DURATION.search(text) or "same day" in text.casefold()))
                or (_NO_PUBLICATION.search(text) and _TIMING_ASK.search(text))):
            pass
        elif request.kind == "replacement" and condition and (
                not components or not request.subjects or components & request.subjects):
            pass
        elif request.kind == "replacement" and term and not request.subjects:
            # A date alone says nothing about replacement; accompany it with
            # the seller's defect limit and actual decision process.
            if not re.search(r"\bmanufacturing (?:defects?|faults?)\b|නිෂ්පාදන දෝෂ|உற்பத்திக் குறை", text, re.I):
                continue
        else:
            continue
        terms.append(raw)

    terms = list(dict.fromkeys(terms))
    # Unresolved, potentially conflicting terms aren't an invitation to pick
    # an arbitrary period from a lengthy shop policy.
    if not terms or len(terms) > 2 or covered & covered_damage:
        return unknown
    if request.kind == "component" and len(terms) > len(covered):
        return unknown
    if request.kind == "replacement" and not any(_REPAIR_CONDITION.search(line) for line in terms):
        return unknown
    if request.kind == "seller" and len(terms) > 1:
        return unknown
    covered |= covered_damage
    tail = f" {unknown}" if request.kind in {"component", "proof", "exclusion"} and request.subjects - covered else ""
    if request.kind == "exclusion" and request.subjects <= covered and all(
            _UNQUALIFIED_EXCLUSION.fullmatch(line) for line in terms):
        tail = f" {_NO_DAMAGE_COVER[locale]}"
    if request.kind == "seller":
        tail = f" {maker_unknown}" if not maker_terms else ""
        if len(maker_terms) == 1 and maker_terms[0] not in terms:
            terms.extend(maker_terms)
    if request.kind == "replacement" and any(_NO_NEW_REPLACEMENT.search(line) for line in terms):
        tail = f" {_NO_NEW[locale]}"
    return f"{label} {' '.join(terms)}{tail}"
