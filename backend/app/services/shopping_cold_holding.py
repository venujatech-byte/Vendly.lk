"""Pair two explicitly requested printed facts on one current flask or bottle."""
from dataclasses import dataclass
import re
import unicodedata

from app.services.shopping_device_runtime import device_model_reference
from app.services.shopping_holding_capacity import (
    CapacityQuestion, _OTHER_HEADING, _PRIMARY_HEADING, _UNIDENTIFIED_HEADING,
    _clean, _label_spans, holding_capacity_question, holding_capacity_quote,
)
from app.services.whatsapp_messages import conversation_text


_BREAK = re.compile(
    r"[?？]\s*|\s*[,;]\s*(?:and\s+|සහ\s+|மற்றும்\s+)?|"
    r"\s+and\s+(?=how (?:long|many)\b)", re.I,
)
_DURATION_ASK = re.compile(
    r"\bhow (?:long|many (?:hours?|minutes?))\b|"
    r"\b(?:paya|peya|minittu|winadi)\s+(?:keeyak|kiyak|keeyada|kiyada|kochchara)\b"
    r"|(?:පැය|විනාඩි|මිනිත්තු)\s*(?:කීයක්|කීයද|කොච්චර|කොපමණ)"
    r"|(?:කොච්චර|කොපමණ)\s+(?:වෙලා(?:වක්)?|කාලයක්)"
    r"|எவ்வளவு\s+(?:நேரம்|காலம்)|எத்தனை\s+(?:மணி|நிமிட)", re.I,
)
_COLD = re.compile(r"\b(?:cold|chilled|seethala|sithala|cool)\b|සීතල|குளிர", re.I)
_PERSIST = re.compile(
    r"\b(?:keep(?:s)?|stay(?:s)?|last(?:s)?|retain(?:s)?|retention|thiyen\w*|thiyagann\w*)\b"
    r"|තියෙ|තියා|රඳ|இருக்க|நீடிக்க|தக்கவைக்க", re.I,
)
_ICE = re.compile(r"\bice\b|අයිස්|பனி", re.I)
_LID_MENTION = re.compile(r"\blid\b|මූඩිය|පියන|மூடியை|மூடி", re.I)
_CLOSED_LID = re.compile(
    r"\b(?:lid (?:shut|closed|sealed)|(?:closed|sealed) lid|lid eka (?:wahala|wahagena))\b"
    r"|(?:මූඩිය|මූඩියට|පියන|lid එක)\s*(?:වහලා|වහගෙන)|மூடியை\s+மூடி", re.I,
)
_OTHER_AXIS = re.compile(
    r"\b(?:price|cost|budget|LKR|Rs|delivery|courier|cart|checkout|purchase|warranty|"
    r"order|buy|refund|battery|charg\w*|runtime|electric\w*|hot|heat|warm|"
    r"open|unsealed|without|instead|versus|or|previous|earlier)\b"
    r"|(?<![\u0d80-\u0dff])මිල(?:ට|ක්)?(?![\u0d80-\u0dff])|පැරණි|ඇණවුම්|බැටරි|අයිස්\s*(?:නැතුව|නැතිව)|උණුසුම්|"
    r"விலை|வாங்க|சார்ஜ்|பனி\s*இல்லா|சூடாக|சூடான", re.I,
)
_THERMAL_WORDS = frozenset("""
a and are as bottle can closed cold cool could does flask for how hours hour ice if in it keep keeps
last long many minutes minute remain remains stays stay retention shut the this with water lid will
put sealed seal which does would tested our peya paya keeyak kiyak keeyada kiyada kochchara seethala
sithala thiyenne thiyenawada thiyaganna thiyagannawada wala wahala wahagena thibboth dala eka eke
wathura watura me meke meka da minittu winadi
අයිස් දාලා තියා තියලා තියාගෙන වහලා වහගෙන තිබ්බොත් තිබුණොත් තියෙන්නේ තියෙනවද පවතිනවද මේ
මේක මේකේ බෝතලේ බෝතලේට මූඩිය මූඩියට පියන එක සීතල සීතලට පැය විනාඩි කීයක් කීයක්ද කීයද
කොච්චර කොපමණ වෙලා වෙලාවක් කාලයක් වතුර රඳවාගන්න පුළුවන්ද
பனி போட்டு மூடியை மூடினால் மூடி தண்ணீர் இது இதில் இந்த இந்தப் போத்தல் போத்தலில் குளிராக
குளிர்ச்சியாக இருக்கும் நீடிக்கும் எத்தனை எவ்வளவு மணி நேரம் நிமிடம் நிமிடங்கள்
""".casefold().split())
_DIRECT_REFERENCE = re.compile(
    r"\b(?:it|this (?:flask|bottle)|the (?:flask|bottle)|me|meke|meka)\b"
    r"|^අයිස්|^මේ|^பனி|^மூடியை|^இது|^இதில்|^இந்த|^ice\b", re.I,
)
_RETENTION = re.compile(
    r"^(?:cold[- ]retention(?: (?:time|duration))?(?: is| එක)?|"
    r"keeps? (?:water|drinks?|contents) cold(?: for)?|"
    r"සීතල\s+(?:රඳවාගැනීම|තබාගැනීම)|குளிர்ச்சியைத்\s+தக்கவைக்கும்(?:\s+நேரம்)?)"
    r"\s*[:=–—-]?\s*(?:up to |at most |about |approximately |උපරිම\s+|அதிகபட்சம்\s+)?",
    re.I,
)
_NUMBER = r"(?:[0-9]{1,3}(?:\.[0-9]{1,2})?)"
_DURATION = re.compile(
    rf"(?:{_NUMBER}\s*(?:hours?|h(?:rs?)?|minutes?|mins?|පැය|විනාඩි|மணி(?: நேரம்)?|நிமிட(?:ம்|ங்கள்))\b|"
    rf"(?:පැය|විනාඩි|மணி|நிமிடங்கள்)\s*{_NUMBER}(?:යි|ක්)?(?!\w))", re.I,
)
_TESTED_ICE = re.compile(r"\b(?:with (?:the bottle )?(?:half |fully )?filled with ice|with ice|using ice"
                         r"|filled with ice)\b|ice එක්ක|අයිස් එක්ක|பனி போட்டு", re.I)
_TESTED_LID = re.compile(r"\b(?:lid (?:closed|shut|sealed)|(?:closed|sealed) lid)\b|lid එක වහලා|පියන වහලා|மூடியை மூடி", re.I)
_ATTACHED_CONDITION = re.compile(
    r"^(?:tested|measured|correction|revised|only (?:with|when|at|applies|for)|unless|except|provided that|"
    r"with (?:ice|the lid|lid)|ice එක්ක|අයිස් එක්ක|மூடியை மூடி)(?:\b|$)", re.I,
)
_NO_PROOF = re.compile(
    r"\b(?:not (?:tested|verified|known|guaranteed|stated)|unknown|unverified|not a rating|"
    r"example only|other models?|compared to|without ice|no ice|not (?:with|using|when|while|closed)|"
    r"open lid|lid (?:open|ajar)|hot|battery)\b", re.I,
)
_STATEMENTS = re.compile(r"\n+|(?<=[.!?。])\s+")


@dataclass(frozen=True)
class ColdHoldingQuestion:
    capacity: CapacityQuestion
    cold: str


def _words(value):
    return set("".join(c if unicodedata.category(c)[0] in "LM" else " " for c in value.casefold()).split())


def cold_holding_question(message):
    if not isinstance(message, str) or len(message) > 350 or _OTHER_AXIS.search(message):
        return None
    text = _clean(message).rstrip(" ?？")
    if len(re.findall(r"[?？]", text)) > 1:
        return None
    found = set()
    for cut in _BREAK.finditer(text):
        halves = text[:cut.start()].strip(), text[cut.end():].strip()
        for capacity, cold in (halves, halves[::-1]):
            if ("?" in capacity or "?" in cold or "？" in capacity or "？" in cold
                    or not (_DURATION_ASK.search(cold) and _COLD.search(cold) and _PERSIST.search(cold))
                    or re.search(r"\d", cold)):
                continue
            if (request := holding_capacity_question(capacity)) and request.scope in {"volume", "max-fill"}:
                found.add(ColdHoldingQuestion(request, cold))
    return next(iter(found)) if len(found) == 1 else None


def _same_reference(cold, product, named):
    if named:
        if len(named) != 1 or named[0]["id"] != product["id"] or not device_model_reference(cold, product)[0]:
            return False
        for start, end in sorted((m.span() for m in _label_spans(cold, product)), reverse=True):
            cold = cold[:start] + " " * (end - start) + cold[end:]
    elif not _DIRECT_REFERENCE.search(cold):
        return False
    # Fail closed on an unfamiliar subject rather than treating its name as
    # a pronoun or taking the other product's condition.
    return _words(cold) <= _THERMAL_WORDS


def _retention_claims(source, contains_other_model):
    """None means a labelled statement or directly attached qualifier is unsafe to combine."""
    if not isinstance(source, str):
        return set()
    lines = [part.strip() for part in _STATEMENTS.split(source) if part.strip()]
    result, blocked = set(), False
    for index, line in enumerate(lines):
        if _PRIMARY_HEADING.fullmatch(line):
            blocked = False
            continue
        if _OTHER_HEADING.match(line) or _UNIDENTIFIED_HEADING.fullmatch(line) or contains_other_model(line):
            blocked = True
            continue
        clean = _clean(line).lstrip("•*- ")
        label = _RETENTION.match(clean)
        if blocked or not label:
            continue
        if not _DURATION.match(clean[label.end():]):
            return None
        attached = [line]
        for qualifier in lines[index+1:index+3]:
            if not _ATTACHED_CONDITION.match(qualifier):
                break
            if contains_other_model(qualifier):
                return None
            attached.append(qualifier)
        quote = " ".join(attached)
        if "?" in quote or "？" in quote or _NO_PROOF.search(quote) or len(_DURATION.findall(quote)) != 1:
            return None
        result.add(quote)
    return result


def cold_holding_reply(product, request, named_cold, locale, contains_other_model):
    if product is None or not _same_reference(request.cold, product, named_cold):
        return None
    capacity = holding_capacity_quote(product, request.capacity, contains_other_model)
    primary = _retention_claims(product.get("description"), contains_other_model)
    extra = _retention_claims(product.get("aiDescription"), contains_other_model)
    if not capacity or not primary or len(primary) != 1 or extra is None or (extra and extra != primary):
        return None
    cold = next(iter(primary))
    if ((_ICE.search(request.cold) and not _TESTED_ICE.search(cold))
            or (_LID_MENTION.search(request.cold) and not (
                _CLOSED_LID.search(request.cold) and _TESTED_LID.search(cold)
            ))):
        return None
    return f"{conversation_text('seller-specs', locale)}\n• {capacity}\n• {cold}"
