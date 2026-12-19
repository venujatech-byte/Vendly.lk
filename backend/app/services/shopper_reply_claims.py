"""High-precision rejection of conspicuous action claims in a read-only draft."""

import re


_CLAUSES = re.compile(r"\n+|\|+|(?<=[.!?])\s+")
_QUOTED_EXAMPLE = re.compile(r'"[^"\n]+"|“[^”\n]+”')
_PRESENTATION = re.compile(r"^\s*(?:(?:[-*+]|\d+[.)])\s+)?(?:\*{1,2}|_{1,2})?(?:(?:yes|sure),\s*)?", re.I)
_APOSTROPHES = str.maketrans({"’": "'", "‘": "'"})

_SELLER = r"(?:seller|shop owner|store owner|owner|merchant)"
_THIS_ITEM = r"(?:one(?: unit)?|it|(?:this|that|your)\s+(?:item|product|unit|order))"
_COMPLETED_ACTION = re.compile(
    r"^(?:i|we)(?:'ve\s+|\s+(?:have\s+)?)(?:(?:already|just)\s+)?(?:"
    rf"(?:set|put)\s+(?:{_THIS_ITEM}|the\s+item)\s+aside\b"
    rf"|(?:reserved|held)\s+(?:{_THIS_ITEM}|the\s+item\s+for\s+you)"
    r"(?=\s*(?:[.,!?*]|$)|\s+(?:for|until)\b)"
    r"|(?:placed|confirmed|cancell?ed)\s+(?:your|this)\s+order"
    r"(?=\s*(?:[.,!?:*]|$)|\s+(?:for|with|and|successfully)\b)"
    rf"|(?:notified|contacted|messaged|told|asked)\s+(?:the|our)\s+{_SELLER}\b"
    r"|(?:sent|forwarded|shared)\s+(?:(?:your|this|the)\s+(?:question|request|message|enquiry|inquiry)"
    rf"|a\s+(?:message|notification)|it)\s+(?:on\s+)?to\s+(?:the|our)\s+{_SELLER}\b"
    r"|(?:taken|received|verified|confirmed|processed|collected|accepted)\s+"
    r"(?:your|the)\s+(?:payment|deposit|bank transfer|refund)\b"
    r"(?=\s*(?:[.,!?:*]|$)|\s+(?:for|of|on|with|and|successfully)\b)"
    r"|marked\s+your\s+order\s+as\s+paid\b"
    r")",
    re.I,
)
# Match a complete bare assertion, not a sentence qualified by its source,
# a past event, or a seller's policy condition.
_PASSIVE_CURRENT_ORDER = re.compile(
    r"(?:your|this)\s+order(?:\s+(?:has\s+(?:(?:just|already|now|successfully)\s+)?been|is)|'s(?:\s+been)?)"
    r"\s+(?:(?:now|currently|just|already|successfully)\s+)?(?:placed|confirmed|cancell?ed)"
    r"(?:\s+successfully)?[\s.!*_]*",
    re.I,
)
_CONDITION_HEADING = re.compile(r"(?:if|after|once|when|unless)\b[^.!?]*:", re.I)

_CALLBACK = re.compile(
    rf"^(?:i|we|the\s+{_SELLER}|(?:our|the)\s+(?:team|shop))(?:'ll\s+|\s+will\s+)"
    r"(?:(?:definitely|personally)\s+)?"
    r"(?:(?:call|ring|message|text|email|contact)\s+you\b"
    r"|(?:get back|follow up|be in touch|reach out)\s+(?:to|with)\s+you\b)",
    re.I,
)
_CONDITION = re.compile(r"\b(?:if|once|when|before|after|unless|provided|depending on|subject to)\b", re.I)


def has_unproven_action_claim(text):
    """Catch common explicit English claims, not arbitrary paraphrases or translations.

    Only provider-authored reader bodies use this. Quoted/attributed examples,
    conditional calls and historical status statements are not an action here.
    A non-match does not verify a claim or authorize any application action.
    """
    body = text.strip()
    # Some providers put quotes around their whole reply. That is still
    # provider prose, unlike a quote within a separately attributed sentence.
    if _QUOTED_EXAMPLE.fullmatch(body):
        body = body[1:-1]
    unquoted = _QUOTED_EXAMPLE.sub(" ", body).translate(_APOSTROPHES)
    previous_clause = ""
    for raw in _CLAUSES.split(unquoted):
        clause = _PRESENTATION.sub("", raw).strip()
        if not clause:
            continue
        follows_condition_heading = _CONDITION_HEADING.fullmatch(previous_clause) is not None
        previous_clause = clause
        if clause.rstrip("*_ ").endswith("?"):
            continue
        if _COMPLETED_ACTION.search(clause):
            return True
        if not follows_condition_heading and _PASSIVE_CURRENT_ORDER.fullmatch(clause):
            return True
        callback = _CALLBACK.search(clause)
        if callback and not _CONDITION.search(clause, callback.end()):
            return True
    return False
