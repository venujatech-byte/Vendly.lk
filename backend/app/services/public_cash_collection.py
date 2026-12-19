"""Read only the current seller's published pre-order cash collection rules."""

import re


_CLAUSES = re.compile(r"[.!?;\n]+")
_COURIER_ACTOR = re.compile(r"\b(?:courier|delivery (?:driver|person))\b|කුරියර්|බෙදාහරින කෙනා|ඩ[ිෙ]ලිවරි", re.I)
_HOME_ARRIVAL_SI = re.compile(r"(?:ගෙදරට|නිවසට)\s+(?:ආවම|ගෙනාවම|එනකොට|ගෙනෙනකොට)")
_CASH_CHARGED_SI = re.compile(r"(?:මුදල්|සල්ලි)\s+අය\s+කර(?:නවද|නවාද)(?=$|[\s,;:])")

_COUNTER = r"at\s+(?:(?:your|the)\s+)?(?:(?:shop|store|seller['’]s)\s+)?counter"
_ACCEPT = r"(?:accept|take)\s+cash"
_COUNTER_QUESTION = re.compile(
    rf"\b(?:(?:can|could|may)\s+(?:i|we)\s+pay\s+(?:in |with )?cash"
    rf"|(?:do|can|could|would)\s+you\s+{_ACCEPT}|is\s+cash\s+accepted)\s+{_COUNTER}\b"
    rf"|\b{_COUNTER}\s*[,]?\s+(?:can\s+(?:i|we)\s+pay\s+(?:in )?cash|do\s+you\s+{_ACCEPT})\b"
    rf"|\b(?:i|we)\s+(?:come in person|collect (?:it|this|the item)|visit (?:the|your) shop)"
    rf"[^.!?;\n]{{0,35}}\bpay\s+{_COUNTER}\s*[,]?\s+"
    rf"(?:is\s+cash\s+accepted|do\s+you\s+{_ACCEPT})\b", re.I,
)
_COURIER_CONTRAST = re.compile(
    r"\b(?:or|versus|vs)\b[^.!?;\n]{0,30}\b(?:cash on delivery|cod|cash\s+(?:only\s+)?"
    r"(?:for|on)\s+(?:courier (?:orders|deliveries)|delivery))\b", re.I,
)
_OTHER_FLOW = re.compile(
    r"\b(?:refund\w*|reimburs\w*|returns?|exchanges?|warranty|claims?|receipt|"
    r"my (?:order|parcel)|order (?:number|status)|track(?:ing)?|waybill|checkout|"
    r"(?:place|confirm|submit|change|switch|edit|update|cancel)(?:\s+\w+){0,3}\s+(?:order|payment|cod)|"
    r"another (?:shop|seller)|other (?:shop|seller))\b"
    r"|මුදල්\s*ආප(?:සු|හු)|ඇණවුම්\s*අංකය|வாங்கியதைத்\s*திருப்ப|பணத்தைத்\s*திருப்ப|ஆர்டர்\s*எண்",
    re.I,
)
_QUOTE = re.compile(
    r"\b(?:courier|delivery|shipping)\s+(?:fees?|charges?|costs?|price)\b"
    r"|\bhow much\b[^.!?;\n]{0,40}\b(?:courier|delivery|shipping)\b"
    r"|(?:කුරියර්|ඩ[ිෙ]ලිවරි|பார்சல்|கூரியர்|டெலிவரி)\s*(?:ගාස්තු|கட்டணம்)", re.I,
)
_PUBLISHED = re.compile(r"(?<=[.!?])\s+|\n+")
_DEPENDENT = re.compile(
    r"^(?:(?:however|but)[,;:]?\s+)?(?:only (?:if|in|for|after|on|when)|except\b|"
    r"outside\b|(?:this|that)(?: (?:rule|policy|option))? (?:applies|excludes|is limited|"
    r"does not apply|doesn['’]t apply)\b|(?:මෙය|இதற்கு)\s)", re.I,
)
_DOORSTEP_RULE = re.compile(
    r"\b(?:cash on delivery|cod)\b[^.!?]{0,75}\b(?:available|unavailable|offered|accepted|"
    r"supported|limited|allowed|excluded|only|not (?:offered|accepted|available))\b"
    r"|\b(?:accept|offer|support|allow|no)\s+(?:cash on delivery|cod)\b"
    r"|\b(?:courier|driver)\b[^.!?]{0,45}\b(?:accepts?|collects?|takes?)\s+cash\s+(?:at the door(?:step)?|on delivery)\b"
    r"|(?:බඩු ලැබුණාම|ගෙදරට ගෙනාවම)\s+(?:සල්ලි|මුදල්)\s+ගෙවන්න"
    r"|பொருள் வந்ததும்\s+(?:பணம்|ரொக்கம்)\s+செலுத்த", re.I,
)
_COUNTER_RULE = re.compile(
    rf"\bcounter\s+(?:purchases|payments)\b[^.!?]{{0,40}}\b(?:cash|cashless)\b"
    rf"|\bcash(?:\s+payments?)?\b[^.!?]{{0,35}}\b(?:accepted|taken|allowed|not accepted)\s+"
    rf"(?:only\s+)?{_COUNTER}\b"
    rf"|\b{_COUNTER}\b[^.!?]{{0,30}}\b(?:accept|take)\s+cash\b"
    r"|කවුන්ටර(?:යේදී|යෙන්)\s+(?:නගද|මුදල්|සල්ලි)\s+ගෙවන්න"
    r"|கவுண்டரில்\s+(?:பணம்|ரொக்கம்)\s+செலுத்த", re.I,
)
_UNSAFE_NOTE = re.compile(r"@|https?://|\b(?:vd|vwb)[ -]?\d+\b|\b(?:refund\w*|reimburs\w*|receipt)\b", re.I)
_LOCAL_UNKNOWN = {
    "en": ("The shop hasn’t published whether it takes cash at its counter.",
           "The shop hasn’t published whether it offers cash on delivery."),
    "si": ("කවුන්ටරයේදී මුදල් ගෙවන්න පුළුවන්ද කියලා කඩෙන් සඳහන් කරලා නැහැ.",
           "බඩු ලැබුණාම මුදල් ගෙවන්න පුළුවන්ද කියලා කඩෙන් සඳහන් කරලා නැහැ."),
    "si-Latn": ("Counter eke cash gewanna puluwanda kiyala shop eka dala na.",
                "Badu labunama cash gewanna puluwanda kiyala shop eka dala na."),
    "ta": ("கவுண்டரில் ரொக்கமாகச் செலுத்த முடியுமா என்று கடை குறிப்பிடவில்லை.",
           "பொருள் கிடைக்கும்போது பணம் செலுத்த முடியுமா என்று கடை குறிப்பிடவில்லை."),
}
_RULES = (("counter", _COUNTER_RULE), ("doorstep", _DOORSTEP_RULE))


def pre_order_cash_collection_topics(message):
    """Keep seller cash questions distinct from parcel pickup or a live payment change."""
    if len(message) > 360 or _OTHER_FLOW.search(message) or _QUOTE.search(message):
        return frozenset()
    topics = set()
    if any(_COURIER_ACTOR.search(clause) and _HOME_ARRIVAL_SI.search(clause) and _CASH_CHARGED_SI.search(clause)
           for clause in _CLAUSES.split(message)):
        topics.add("doorstep")
    if _COUNTER_QUESTION.search(message):
        topics.add("counter")
        if _COURIER_CONTRAST.search(message):
            topics.add("doorstep")
    return frozenset(topics)


def _published_topics(clause):
    return {topic for topic, rule in _RULES if rule.search(clause)}


def _scoped_clauses(sentence):
    """Split only distinct, complete payment facets; keep safe attached limits."""
    parts = [part.strip() for part in sentence.split(";") if part.strip()]
    scopes = [_published_topics(part) for part in parts]
    actors = set().union(*scopes)
    if len(parts) < 2 or len(actors) < 2:
        return [(actors, sentence)]

    groups, seen = [], set()
    for part, scope in zip(parts, scopes):
        if len(scope) == 1:
            groups.append((scope, part))
            seen.update(scope)
        elif not scope and groups and len(seen) == 1 and _DEPENDENT.search(part):
            previous_scope, previous_text = groups[-1]
            groups[-1] = (previous_scope, f"{previous_text}; {part}")
        else:
            # A free-standing qualifier after both actors, or an incomplete
            # third fragment, is not a license to project either rule alone.
            return []
    return [(scope, text if text.endswith((".", "!", "?")) else f"{text}.") for scope, text in groups]


def cash_collection_reply(topics, safe_policy, locale, label):
    """Quote whole seller conditions. Never infer an approval, district, price or payment."""
    published = [part.strip() for part in _PUBLISHED.split(safe_policy) if part.strip()] \
        if len(safe_policy) <= 4000 else []
    claims = []
    for index, sentence in enumerate(published):
        groups = _scoped_clauses(sentence)
        actors = set().union(*(scope for scope, _ in groups))
        if not actors.intersection(topics):
            continue
        following = []
        for condition in published[index + 1:]:
            if not _DEPENDENT.search(condition):
                break
            following.append(condition)
        if following and (len(actors) != 1 or any(
            _published_topics(part) or _UNSAFE_NOTE.search(part) or part.endswith("?") for part in following
        )):
            continue  # An ambiguous or unsafe dependency cannot simply be dropped.
        for scope, clause in groups:
            scoped = scope & topics
            if scoped and not clause.endswith("?") and not _UNSAFE_NOTE.search(clause):
                claims.append((scoped, " ".join((clause, *following))))

    answers, missing = [], []
    unknown = _LOCAL_UNKNOWN.get(locale, _LOCAL_UNKNOWN["en"])
    for index, (topic, _) in enumerate(_RULES):
        if topic in topics:
            available = [text for marked, text in claims if topic in marked]
            if available:
                answers.extend(available)
            else:
                missing.append(unknown[index])
    lines = [label, " ".join(dict.fromkeys(answers))] if answers else []
    return "\n\n".join([*lines, *missing])
