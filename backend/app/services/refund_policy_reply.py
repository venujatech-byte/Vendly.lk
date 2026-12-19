"""Typed answers to read-only questions about the current seller's refund policy."""

import re
import unicodedata


_LOCALE_INDEX = {"en": 0, "si": 1, "si-Latn": 2, "ta": 3}


def _key(text):
    return " ".join(unicodedata.normalize("NFC", text).replace("’", "'").casefold().split())


_REFUND = re.compile(r"\b(?:refund\w*|reimburs\w*|money back)\b|ආපහු (?:ලැබ|දෙන|ගෙව)|මුදල් ආපසු|பணத்தைத்? திருப்பி|பணத்திருப்ப")
_RETURN = re.compile(r"\breturns?\b|ආපසු භාර|திருப்பித் தர")
_ASK = re.compile(r"[?？]|\b(?:does|do|can|could|what|which|when|whether|da|puluwanda|thiyenawada)\b|"
                  r"ද\b|පුළුවන්ද|ලැබෙන්නේ|முடியுமா|எப்படி|எப்போது|எந்த")
_OTHER_FLOW = re.compile(
    r"\b(?:warranty|inspection|cancel\w*|chargeback|track(?:ing)?|waybill|checkout|"
    r"(?:refund|reimburse) (?:my|this|the) (?:order|payment|purchase|item)|"
    r"(?:put|send|move|transfer|change|deposit) (?:my|this|the) refund|"
    r"(?:issue|process|send|initiate|start|submit|approve|request) (?:a |my |this |the )?(?:refund|return)|"
    r"(?:where|when) (?:is|will i get) my refund|"
    r"has my refund been|refund (?:eka )?(?:aawada|dammada|yawalada)|"
    r"(?:buy|order) (?:it|this|that|now)|add\b[^.?!]{0,55}\bto (?:the |my )?cart|order karanna|cart ekata)\b"
    r"|වගකීම්|අවලංගු කරන්න|உத்தரவாத|ரத்து செய்"
)
_CARD = re.compile(r"\bcards?\b|කාඩ්|அட்டை")
_CARD_ROUTE = re.compile(
    r"\b(?:(?:original|same|another|different|which|wena) card|(?:to|onto) (?:my |the )?card|card ekata)\b"
    r"|වෙන කාඩ්|මුල් කාඩ්|කාඩ් එකකට|කාඩ් එකට|அசல் அட்டை|வேறு அட்டை|அட்டைக்கு|அட்டைக்கே"
)
_CASH = re.compile(r"\bcash\b|නගද|නගදු|මුදල්\s*වලින්|මුදලින්|අතට මුදල්|මුදල් ලෙස|මුදල් ගෙව|ரொக்கம்")
# Tamil attaches the conjunction to the tender noun. Treat this as
# cash for split-payment timing only, not for counter or voucher refunds.
_TAMIL_CONNECTED_CASH = re.compile(r"ரொக்க(?:மும்|மாகவும்|த்திலும்)(?=[\s,.!?;]|$)")
_TAMIL_TENDER = re.compile(r"செலுத்த|கட்டண(?:ம்|த்தை|முறை)|பணம் கொடு")
_TAMIL_CASH_NEGATED = re.compile(
    r"ரொக்க(?:மும்|மாகவும்|த்திலும்)[ ,]*(?:இல்லை|அல்ல|செலுத்த(?:வில்லை|ாமல்)|கொடுக்கவில்லை)"
)
_CASH_PROOF = re.compile(
    r"\b(?:proof|confirm\w*|verif\w*|check\w*|original cash|cash purchase|cash payment)\b"
    r"|සාක්ෂි|පරීක්ෂා|තහවුරු|சான்று|சரிபார்க்க|உறுதிப்படுத்த"
)
_APPROVAL = re.compile(r"\bapprov\w*\b|අනුමත|තහවුරු|ஒப்புதல்|அங்கீகார")
_TIMING = re.compile(r"\b(?:timing|same day|how long|when|days?|dawas|instant)\b|දවස්|එදාම|කවදා|எப்போது|எத்தனை நாள்")
_RECEIPT = re.compile(r"\breceipts?\b|රිසිට්|බිල්පත|ரசீ(?:து|தின்)")
_IMAGE = re.compile(r"\b(?:photo|picture|image|upload\w*)\b|ඡායාරූප|පින්තූර|புகைப்படம்|படம்")
_CREDIT = re.compile(r"\b(?:voucher|(?:promo(?:tional)?|store|coupon) credit)\b|වවුචර්|வவுச்சர்|கூப்பன்")
_COUNTER = re.compile(r"\bcounter\b|කවුන්ටර|கவுண்டர்")
_WRONG = re.compile(r"\b(?:(?:wrong|incorrect)[ -]items?|wena item)\b|වැරදි (?:භාණ්ඩ|item)|වෙන item|தவறான பொருள்")
_ORIGINAL_FREIGHT = re.compile(r"\b(?:original|initial|outbound|outgoing)\b.*\b(?:delivery|shipping|postage|courier)\b|"
                               r"මුල් (?:delivery|ඩිලිවරි|කුරියර්)|அசல் (?:டெலிவரி|விநியோகக் கட்டண)")
_PAID_AMOUNT = re.compile(r"\b(?:list(?:ed)? price|item payment|amount (?:actually )?paid|actual payment)\b|"
                          r"ගෙවූ තහවුරු|ඇත්තටම ගෙවූ|ගෙවූ මුදල|செலுத்திய தொகை|பட்டியல் விலை")
_ROMANIZED = frozenset({
    "eka", "ekata", "eken", "unoth", "unama", "thiyenawada", "tiyenawada", "puluwanda",
    "kale", "tikak", "karanne", "denne", "nathuwa", "gaththoth", "dekam", "kiyala",
})


def refund_policy_topic(message):
    """Classify one policy facet; never resolve a transaction from its wording."""
    text = _key(message)
    if not _ASK.search(text) or _OTHER_FLOW.search(text):
        return None
    refund = bool(_REFUND.search(text))
    if not refund and not (_RETURN.search(text) and _APPROVAL.search(text)):
        return None

    card, cash = bool(_CARD.search(text)), bool(_CASH.search(text))
    voucher_cash = bool(cash and _CREDIT.search(text))
    if voucher_cash and (card and _CARD_ROUTE.search(text) or _COUNTER.search(text) and _CASH_PROOF.search(text)):
        return None  # Do not collapse two potential refund routes into one.
    timing = bool(_TIMING.search(text))
    split_cash = cash or (
        timing and _TAMIL_CONNECTED_CASH.search(text) and _TAMIL_TENDER.search(text)
        and not _TAMIL_CASH_NEGATED.search(text)
    )
    split = bool(re.search(r"\bsplit[ -]tender\b|ක්‍රම දෙක|இரு முறைகளில்", text) or card and split_cash)
    topics = []
    if refund and split and timing:
        topics.append("split-timing")
    if refund and _ORIGINAL_FREIGHT.search(text) and (_WRONG.search(text) or _APPROVAL.search(text)):
        topics.append("delivery")
    if refund and voucher_cash:
        topics.append("credit")
    if refund and card and not (split or timing) and _CARD_ROUTE.search(text):
        topics.append("card")
    if refund and cash and not (split or timing) and _COUNTER.search(text) and _CASH_PROOF.search(text):
        topics.append("cash")
    if refund and _RECEIPT.search(text) and _IMAGE.search(text) and _APPROVAL.search(text):
        topics.append("receipt")
    if _PAID_AMOUNT.search(text):
        topics.append("amount")
    return topics[0] if len(topics) == 1 else None


def refund_policy_language(message, fallback="en"):
    if re.search(r"[\u0d80-\u0dff]", message):
        return "si"
    if re.search(r"[\u0b80-\u0bff]", message):
        return "ta"
    words = set(re.findall(r"[a-z]+", _key(message)))
    return "si-Latn" if len(words & _ROMANIZED) >= 2 else fallback if fallback in _LOCALE_INDEX else "en"


# These whole-clause grammars have fixed meanings. Unparsed conditions,
# alternate destinations and partial token matches never become evidence.
_EVIDENCE = {
    "delivery": re.compile(
        r"(?:the )?(?:original|initial|outbound|outgoing) (?:delivery|shipping|postage|courier)(?: (?:fees?|costs?|charges?))? "
        r"(?:is|are|will be) (?:refunded|reimbursed) only (?:if|when|after) "
        r"(?:the )?(?:seller|shop) (?:approves|has approved) (?:a |the )?(?:wrong|incorrect)[ -]item (?:claim|return)"
    ),
    "credit": re.compile(
        r"(?:a |the )?(?:promotional|promo) (?:credit|voucher)s? "
        r"(?:(?:is|are) not cash refundable|(?:isn't|aren't) cash refundable|cannot be refunded (?:in|as) cash|"
        r"(?:is|are) not eligible for (?:a )?cash refund)"
    ),
    "card": re.compile(
        r"(?:card refunds|refunds for card (?:payments|purchases)) "
        r"(?:(?:are (?:sent|credited|returned)|go)(?: back)? to) (?:the )?(?:original|same) card"
        r"(?:,? (?:if|when) that was the original (?:tender|payment method))?"
    ),
    "cash": re.compile(
        r"(?:counter cash refunds|cash refunds at the counter) "
        r"(?:require (?:the )?(?:seller|shop) to (?:confirm|verify)|"
        r"(?:are issued|are available) only after (?:the )?(?:seller|shop) (?:confirms|verifies)) "
        r"(?:the )?original cash (?:purchase|payment)"
    ),
    "receipt": re.compile(
        r"(?:a |the )?(?:receipt (?:image|photo|picture)|(?:image|photo|picture) of (?:the )?receipt) "
        r"(?:is not (?:a )?(?:refund approval|approval of (?:a )?refund)|"
        r"does not (?:confirm|constitute) (?:a )?(?:refund approval|approval of (?:a )?refund))"
    ),
    "split-timing": re.compile(
        r"split[ -]tender refunds (?:may take up to|are processed within) [1-9][0-9]{0,2} "
        r"(?:working|business|calendar) days? after (?:the )?(?:seller(?:'s)? |refund )?approval"
    ),
    "amount": re.compile(
        r"(?:a )?reviewed return of an eligible item refunds only (?:the )?verified item payment"
        r"|(?:for|on) reviewed returns of eligible items,? only (?:the )?verified item payment is refunded"
    ),
}
_POSSIBLE_OTHER_TERM = {
    "delivery": re.compile(r"\b(?:delivery|shipping|postage|courier)\b.*\b(?:refund\w*|reimburse\w*)\b|"
                           r"\b(?:refund\w*|reimburse\w*)\b.*\b(?:delivery|shipping|postage|courier)\b"),
    "credit": re.compile(r"\b(?:credit|voucher|promo\w*)\b.*\b(?:cash|refund\w*)\b"),
    "card": re.compile(r"\bcards?\b.*\b(?:refund\w*|account|credit\w*|bank|tender)\b|"
                       r"\b(?:refund\w*|another|different|original|new)\b.*\bcards?\b"),
    "cash": re.compile(r"\b(?:counter|cash purchase|cash payment)\b.*\b(?:cash|refund\w*|proof|confirm\w*)\b"),
    "receipt": re.compile(r"\breceipt\b.*\b(?:approv\w*|refund\w*)\b"),
    "split-timing": re.compile(r"\bsplit[ -]tender\b"),
    "amount": re.compile(r"\b(?:verified item payment|listed price|list price|amount paid|eligible item|item payment)\b"),
}
_CONDITIONAL_CONTINUATION = re.compile(
    r"^(?:but|however|instead|otherwise|except\b|unless|only (?:if|after|when)|subject to|provided that|"
    r"this (?:only )?applies|an exception|exceptions?)\b"
)


def _evidence(topic, source):
    if not isinstance(source, str) or len(source) > 4000:
        return None
    clauses = [part.strip() for part in re.split(r"(?<=[.!?。])\s+|\n", source) if part.strip()]
    hits = {}
    previous_target = False
    for sentence in clauses:
        clause = _key(sentence).rstrip(".。")
        if previous_target and _CONDITIONAL_CONTINUATION.search(clause):
            return None
        supported_topic = next((key for key, pattern in _EVIDENCE.items() if pattern.fullmatch(clause)), None)
        previous_target = supported_topic == topic
        if previous_target:
            hits[clause] = sentence
        elif not supported_topic and _POSSIBLE_OTHER_TERM[topic].search(clause):
            return None
    return next(iter(hits.values())) if len(hits) == 1 else None


_REPLY = {
    "delivery": (
        "The seller refunds the original delivery charge only if they approve the wrong-item claim.",
        "මුල් delivery ගාස්තුව ආපහු දෙන්නේ වැරදි භාණ්ඩය ගැන claim එක seller approve කළොත් විතරයි.",
        "Original delivery charge eka refund karanne wena item ekak awa kiyala claim eka seller approve kaloth witharai.",
        "தவறான பொருளுக்கான கோரிக்கையைக் கடை ஏற்றால் மட்டுமே அசல் விநியோகக் கட்டணம் திருப்பித் தரப்படும்.",
    ),
    "credit": (
        "Promotional credit cannot be refunded as cash.",
        "ප්‍රවර්ධන credit එක cash විදිහට ආපහු ගන්න බැහැ.",
        "Promo credit ekata cash refund ba.",
        "விளம்பரக் கிரெடிட்டை ரொக்கமாகத் திருப்பிப் பெற முடியாது.",
    ),
    "card": (
        "If the original payment was made by card, the refund goes back to that original card, not another card.",
        "මුලින් කාඩ් එකෙන් ගෙව්වා නම්, refund එක යන්නේ ඒ මුල් කාඩ් එකට විතරයි.",
        "Mulin card eken gewwa nam refund eka yanne original card ekatamai, wena card ekakata nemei.",
        "முதலில் அட்டையால் செலுத்தியிருந்தால், பணம் அந்த அசல் அட்டைக்கே திருப்பப்படும்; வேறு அட்டைக்கு அல்ல.",
    ),
    "cash": (
        "The seller must verify the original cash purchase before issuing a counter cash refund.",
        "කවුන්ටරයෙන් cash refund එකක් දෙන්න කලින් මුලින් මුදල් ගෙවා ගත් බව කඩෙන් තහවුරු කරන්න ඕන.",
        "Counter eken cash refund karanna kalin shop eka original cash purchase eka confirm karanna one.",
        "கவுண்டரில் ரொக்கமாகத் திருப்பித் தரும் முன், அசல் ரொக்கக் கொள்முதலைக் கடை உறுதிப்படுத்த வேண்டும்.",
    ),
    "receipt": (
        "A receipt photo is not approval for a refund.",
        "රිසිට් photo එකක් තිබුණාට refund approval එක තහවුරු නැ.",
        "Receipt photo eka vitharak refund approval nemei.",
        "ரசீதின் படம் மட்டும் பணத்தைத் திருப்பித் தருவதற்கான ஒப்புதல் அல்ல.",
    ),
    "amount": (
        "For an eligible item after return review, only the verified payment for the item is refunded.",
        "සුදුසු භාණ්ඩයක return එක පරීක්ෂා කළාට පස්සේ, ආපහු දෙන්නේ ඒ භාණ්ඩයට ගෙවූ බව තහවුරු කළ මුදල විතරයි.",
        "Return eka review karala item eka eligible nam, refund karanne item ekata gewapu verified payment eka vitharai.",
        "தகுதியுள்ள பொருளின் திருப்பத்தைப் பரிசீலித்த பின், அந்தப் பொருளுக்குச் செலுத்தியதாக உறுதிப்படுத்தப்பட்ட தொகை மட்டுமே திருப்பப்படும்.",
    ),
    "unknown": (
        "I cannot confirm that refund detail from the shop’s published policy.",
        "කඩේ පළ කරලා තියෙන policy එකෙන් ඒ refund විස්තරය තහවුරු කරන්න බැහැ.",
        "Shop eke policy eken e refund detail eka confirm karanna ba.",
        "கடை வெளியிட்ட விதிமுறைகளிலிருந்து அந்தப் பணத்திருப்புத் தகவலை உறுதிப்படுத்த முடியவில்லை.",
    ),
    "split-timing": (
        "The seller’s published split-payment refund timing: {clause}",
        "ගෙවීම බෙදා කරපු විට refund timing ගැන කඩේ පළ කරලා තියෙන්නේ මෙහෙමයි: {clause}",
        "Split payment refund timing gana shop eken dala thiyenne mehemai: {clause}",
        "பிரித்துச் செலுத்தியதற்கான பணத்திருப்பு நேரம் குறித்து கடை வெளியிட்டது: {clause}",
    ),
}


def refund_policy_reply(source, topic, locale):
    clause = _evidence(topic, source)
    language_index = _LOCALE_INDEX.get(locale, 0)
    return _REPLY[topic if clause else "unknown"][language_index].format(clause=clause)
