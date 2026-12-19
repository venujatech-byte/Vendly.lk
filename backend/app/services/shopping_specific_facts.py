"""Small seller-grounded replies for requested facts with clear evidence boundaries."""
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
    r"packet eke monawada|box eke monawada|box eke (?:thiyenne|enne)|comes? with)\b"
    r"|box එකේ මොනවද|පෙට්ටියේ මොනවද|එක්ක එනවද|ඇතුළත්ද|பெட்டியில் என்ன|பெட்டியில் .*வருமா|கூட வருமா",
    re.I,
)
_CONTENTS_LABEL = re.compile(
    r"(?:^|\b)(?:in the box|package contents|box contents|included (?:items|accessories)|what's included)\s*:"
    r"|\bbox (?:includes?|contains?|comes with)\b|පෙට්ටියේ තියෙන්නේ\s*:|பெட்டியில் உள்ளவை\s*:",
    re.I,
)
_PARTS = (
    (r"\b(?:power adapter|wall adapter|adapter)\b|ඇඩැප්ටර|அடாப்டர்", "adapter"),
    (r"\b(?:power charger|wall charger|charger)\b|චාජර්|சார்ஜர்", "charger"),
    (r"\b(?:cable|lead|cord)\b|කේබල්|கேபிள்", "cable"),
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


def is_pre_purchase_technical_question(question):
    """A request for a specification isn't approval to start ordering."""
    return bool(_TECH_TERMS.search(question) and _TECH_QUESTION.search(question)
                and not (_PLACE_ORDER.search(question) or _LEADING_PURCHASE.search(question)))


def requested_specific_fact(question):
    question = unicodedata.normalize("NFC", question).replace("’", "'")
    topic_text = re.sub(
        r"\b(?:included in the price|part of the price)\b|මිලට ඇතුළත්ද|விலையில் சேருமா",
        " ", question, flags=re.I,
    )
    if _OTHER.search(topic_text) or _BUYING.search(question) or _LEADING_PURCHASE.search(question):
        return None
    if _COTTON.search(question) and _COMPOSITION.search(question):
        return ("cotton", None)
    if is_pre_purchase_technical_question(question):
        if _BRAND_REQUIREMENT.search(question):
            return ("charger-brand", None)
        if _CONNECTION_EVIDENCE.search(question) and _COTTON.search(question) is None and re.search(
            r"compatible|compatibility|which port|what port|connector|ගැළපෙනවද|ගැලපෙනවද|பொருந்துமா",
            question, re.I,
        ):
            return ("connection", None)
    part = next((label for pattern, label in _PARTS if re.search(pattern, question, re.I)), None)
    if _BOX.search(question) or (part and _PARTS_CHECKS.search(question)
                                 and re.search(r"\b(?:included|in the box|comes? with)\b|එක්ක එනවද|பெட்டியில்|கூட வருமா", question, re.I)):
        # A request for two named accessories is a separate multi-fact answer.
        if sum(bool(re.search(pattern, question, re.I)) for pattern, _ in _PARTS) <= 1:
            return ("box", part)
    return None


def _sections(text):
    return [part.strip() for part in re.split(r"\n+|(?<=[.!?])\s+", text or "") if part.strip()]


def answer_specific_fact(product, request, locale):
    kind, part = request
    # Use the seller's published description first, and only consider the
    # current listing's additional seller detail when the first does not
    # address the fact. Never infer composition from weight or a model name.
    sources = [_sections(product.get(field)) for field in ("description", "aiDescription")]
    if kind == "cotton":
        for sections in sources:
            evidence = [line for line in sections if _COTTON_AMOUNT.search(line)]
            if evidence:
                return f"{conversation_text('seller-specs', locale)} {' '.join(evidence[:2])}"
        return conversation_text("listing-cotton-unknown", locale)

    if kind in {"charger-brand", "connection"}:
        matcher = _BRAND_EVIDENCE if kind == "charger-brand" else _CONNECTION_EVIDENCE
        evidence = next(([line for line in lines if matcher.search(line)] for lines in sources
                         if any(matcher.search(line) for line in lines)), [])
        if kind == "charger-brand":
            return (" ".join(evidence[:2]) if evidence else conversation_text("listing-charger-brand-unknown", locale))
        limit = conversation_text("listing-device-connection-unconfirmed", locale)
        lead = f"{conversation_text('seller-specs', locale)} {evidence[0]} " if evidence else ""
        return f"{lead}{limit}"
    product_contents = []
    related_evidence = []
    if part is None:
        for sections in sources:
            if listing := [line for line in sections if _CONTENTS_LABEL.search(line)]:
                return " ".join(listing[:2])
        return conversation_text("listing-box-unknown", locale)
    matcher = next(re.compile(pattern, re.I) for pattern, label in _PARTS if label == part)
    relation = re.compile(
        r"\b(?:built[- ]in|integrated|included|sold separately|not supplied|not included|comes? with)\b"
        r"|වෙනම ගන්න|சேர்க்கப்படவில்லை|தனியாக", re.I,
    )
    for sections in sources:
        evidence = [line for line in sections if _CONTENTS_LABEL.search(line)]
        if not product_contents:
            product_contents = evidence
        match = [line for line in evidence if matcher.search(line)]
        if not match:
            # Built-in items and an explicit seller exclusion are evidence,
            # even when the seller did not use a "Box contents" heading.
            match = [
                line for line in sections if matcher.search(line) and (
                    relation.search(line) or (part == "laces" and re.search(
                        r"\b(?:shoe[- ]?)?laces?\s+(?:is|are)\s+supplied\b", line, re.I,
                    ))
                )
            ]
        if match:
            return " ".join(match[:2])
        if part == "ear tips" and not related_evidence:
            # Stated tip sizes help with a named parts question, but size
            # availability does not establish what the package includes.
            related_evidence = [line for line in sections if matcher.search(line) and re.search(
                r"\bcome(?:s)? in (?:sizes? )?(?:small|medium|large|\d+\s*mm)\b", line, re.I,
            )]
        if any(re.search(r"\bonly\b|විතරයි|மட்டும்", line, re.I) for line in evidence):
            break
    return " ".join(filter(None, [
        " ".join(product_contents[:2] or related_evidence[:1]),
        conversation_text("unlisted-box-part", locale, part=part),
    ]))
