import re


CHAT_STYLES = {
    "friendly": "Use a warm conversational tone.",
    "professional": "Use polite professional wording without emojis.",
    "casual": "Use relaxed everyday wording without forced slang.",
}
CHAT_LENGTHS = {
    "brief": "Prefer a single short sentence while retaining conditions.",
    "balanced": "Use up to three short sentences.",
}


STORE_POLICY_QUESTIONS = {
    "deliveryTime": "How long does delivery take?",
    "deliveryAreas": "Where do you deliver?",
    "warrantyClaim": "How do I make a warranty claim?",
    "returns": "What is your return and refund policy?",
    "exchanges": "How can I exchange an item?",
    "openingHours": "What are your shop opening hours?",
    "paymentMethods": "What payment methods do you accept?",
}


POLICY_QUESTION_PATTERNS = {
    "deliveryAreas": r"\b(?:where do you (?:deliver|ship)|delivery areas|islandwide delivery)\b|ඩිලිවරි කරන ප්‍රදේශ|எங்கே டெலிவரி",
    "warrantyClaim": r"\bwarranty claim\b.*\b(?:how|karann\w*)\b|\bhow\b.*\bwarranty claim\b|වගකීම් ඉල්ලීම|உத்தரவாதம்.*கோர",
    "returns": r"\b(?:return policy|refund policy|how (?:can|do) i return|return karann\w*|refund karann\w*)\b|ආපසු භාර|திருப்பிக் கொடு",
    "exchanges": r"\b(?:exchange policy|how (?:can|do) i exchange|exchange karann\w*)\b|මාරු කරගන්න|பொருளை மாற்ற",
    "openingHours": r"\b(?:opening hours|opening times|when (?:do you|does the shop) open|what time do you (?:open|close)|shop eka arin\w*)\b|විවෘත කරන|திறக்கும் நேரம்",
    "paymentMethods": r"\baccept bank transfer\b",
}


# Colloquial Sinhala "give it back" is a return, not a request to repeat
# the previous answer. Require the phrase at a word boundary plus a question.
_SINHALA_RETURN = re.compile(
    r"(?:^|[\s,.;?!:])ආප(?:හු|සු)\s+(?:දෙන්න(?:ද)?|දෙන්නේ|දෙන්ඩ|භාර\s*දෙන්න(?:ද)?)(?=$|[\s,.;?!:])",
)
_SINHALA_RETURN_QUERY = re.compile(r"[?？]|දවස්|දින|කොච්චර|පු[ළල]ුවන්ද|හැකිද|ආප(?:හු|සු)\s+දෙන්නද")
_REPEAT_REPLY = re.compile(r"(?:උත්තර(?:ය|ේ)?|පිළිතුර|පින්තූරය|reply|answer)\s+ආප(?:හු|සු)", re.I)

_SHIPPING_FEE = re.compile(
    r"\b(?:(?:courier|delivery|shipping)\s+(?:fees?|charges?|costs?)|return shipping|postage)\b"
    r"|(?:කුරියර්|ඩිලිවරි|ඩෙලිවරි|බෙදාහැරීමේ)\s+ගාස්තු|(?:கூரியர்|டெலிவரி)\s+கட்டணம்",
    re.I,
)
_WARRANTY_OR_INSPECTION = re.compile(
    r"\b(?:warrant(?:y|ies)|inspection|defects?)\b|වගකීම|වගකීම්|පරීක්ෂ|දෝෂ|உத்தரவாத|பரிசோதனை|குறைபாடு",
    re.I,
)
_SHIPPING_REIMBURSEMENT = re.compile(
    r"\b(?:refund\w*|reimburs\w*|paid back|money back)\b"
    r"|ආප(?:හු|සු)\s+(?:දෙන|ගෙවන|ලැබෙන)|திருப்பித்\s+தர",
    re.I,
)
_FEE_RETURN_PHRASE = re.compile(
    r"\b(?:courier|delivery|shipping)\s+(?:fee|charge|cost)\s+(?:eka\s+)?"
    r"(?:got\s+|is\s+|was\s+)?return(?:ed)?\b",
    re.I,
)
_REFUND_QUESTION = re.compile(
    r"[?？]|\b(?:when|how|can|do|does|is|eligible|puluwanda|kawadda|kohomada)\b"
    r"|කවදා|පුළුවන්ද|වෙන්නේ|எப்போது|எப்படி",
    re.I,
)
_FEE_CONDITION_FOLLOWUP = re.compile(
    r"^(?:(?:however|but|note(?: that)?)[,;:]?\s+)?"
    r"(?:only (?:if|after|when)|(?:this|that) applies|(?:this|the (?:refund|reimbursement)) is subject to|"
    r"(?:inspection|drop[- ]off) alone|මෙය අදාළ|පරීක්ෂාව පමණක්|இது பொருந்தும்)\b",
    re.I,
)


def is_sinhala_return_question(message):
    return bool(_SINHALA_RETURN.search(message) and _SINHALA_RETURN_QUERY.search(message)
                and not _REPEAT_REPLY.search(message))


def is_warranty_courier_refund_question(message):
    """A returned inspection fee isn't a request for a new delivery quote."""
    return bool(_SHIPPING_FEE.search(message) and _WARRANTY_OR_INSPECTION.search(message)
                and (_SHIPPING_REIMBURSEMENT.search(message) or _FEE_RETURN_PHRASE.search(message))
                and _REFUND_QUESTION.search(message))


def warranty_courier_refund_evidence(text, *, warranty_scope=False):
    """Quote the seller's own inspection-freight terms, not a guessed refund rule."""
    lines = [line.strip() for line in re.split(r"\n+|(?<=[.!?])\s+", text or "") if line.strip()]
    matches = []
    for index, line in enumerate(lines):
        if (not _SHIPPING_FEE.search(line)
                or not (_SHIPPING_REIMBURSEMENT.search(line) or _FEE_RETURN_PHRASE.search(line))
                or not (warranty_scope or _WARRANTY_OR_INSPECTION.search(line))):
            continue
        matches.append(line)
        # A seller can put an important limitation in the sentence after the
        # main rule ("Only after inspection …"). Keep it with the rule.
        for condition in lines[index + 1:]:
            if not _FEE_CONDITION_FOLLOWUP.search(condition):
                break
            matches.append(condition)
    return " ".join(dict.fromkeys(matches))


# Match availability questions, not "COD" alone: that can be a checkout
# selection. Nor is a memory-card product question a payment enquiry.
_PAYMENT_METHOD_QUESTION = re.compile(
    r"\b(?:payment (?:methods|options)|how (?:can|do) i pay|"
    r"(?:accept|do you do) (?:cod|cash on delivery|cards?|lankaqr)|"
    r"(?:is|do you have|do you offer) (?:cod|cash on delivery)|"
    r"(?:cod|cash on delivery) (?:available|thiyenawada)|"
    r"pay (?:by|with|using|via) (?:a |credit |debit )?(?:cards?|lankaqr)|"
    r"lankaqr accept|card payments? (?:available|thiyenawada)|"
    r"badu (?:labunama|hambunama) salli denna)\b"
    r"|ගෙවීමේ ක්‍රම|බඩු ලැබුණාම සල්ලි|(?:cod හරිද|card payment තියෙනවද)"
    r"|கட்டண முறைகள்|பொருள் வந்த(?: பிறகு|தும்) பணம்"
    r"|\blankaqr\b.{0,70}(?:ගෙවන්න|செலுத்த|gewanna)",
    re.IGNORECASE,
)


_LINKED_PAYMENT_TEXT = re.compile(
    r"\b(?:my order|order number|track(?:ing)?|receipt|waybill|payment status|remaining balance)\b|ඇණවුම් අංකය|ஆர்டர் எண்",
    re.I,
)
_COD_MENTION = re.compile(r"\b(?:cod|cash on delivery|pay (?:on delivery|when (?:it|the item) arrives))\b", re.I)
_COD_QUESTION_CUE = re.compile(
    r"[?？]|\b(?:where|which|both|same|available|availability|support|requires?|prepay|prepaid|"
    r"ekama|kohenda|puluwanda|karannada|tiyenawada|thiyenawada|tiyenwda|nadda|ona da)\b"
    r"|හරිද|එකමද|තියෙනවද|පුළුවන්ද|ගන්න පුළුවන්ද|இருக்கா|கிடைக்குமா|செலுத்தலாமா|அதே",
    re.I,
)
_DEPOSIT_POLICY_QUESTION = re.compile(
    r"\b(?:deposit|advance(?: payment)?|prepay)\b.{0,55}\b(?:aniwaryada|aniwa|witharada|danna ona|one da|ona da|required)\b"
    r"|\b(?:do i (?:need|have) to (?:pay|make) (?:an? |the )?(?:deposit|advance)|"
    r"(?:is|do you need|do you take|do you require) (?:a |an |the )?(?:deposit|advance payment)|"
    r"(?:deposit|advance(?: payment)?|prepay|prepaid|upfront) (?:mandatory|required|optional|kiyada|ona|one da|"
    r"kohenda|kochchara|puluwanda|thiyenawada|danma))\b"
    r"|\b(?:do i have to|do i need to|can i) (?:pay (?:in advance|upfront)|prepay)\b"
    r"|(?:advance|deposit|prepay).{0,35}(?:කලින් ඕනද|ගෙවන්න ඕනද|අනිවාර්ය|முன்பணம்|தேவையா|கட்டாயமா)"
    r"|ගෙදරට ආවම.{0,25}ගෙවන්න පුළුවන්ද|முன்பணம்.{0,25}(?:தேவையா|கட்டாயமா)",
    re.I,
)


# A person at the doorstep collecting a payment is different from a
# shopper collecting a parcel. Require the actor and payment/delivery frame
# or a cash-collection request explicitly about the shopper's purchase.
_DELIVERY_PAYMENT_COLLECTION = re.compile(
    r"\b(?:website|shop|store|courier|carrier|driver|delivery (?:person|driver)) (?:can )?collects? "
    r"(?:the )?(?:cash|payment|money) (?:from me )?(?:at (?:the|my|our) (?:doorstep|door)|on delivery)\b"
    r"|\bcash collection\b[^.!?]{0,55}\b(?:for (?:my|this|the) (?:purchase|delivery)|on delivery|at (?:the|my) doorstep)\b"
    r"|ගෙදරට (?:ගෙනාවම|ආවම).{0,30}(?:සල්ලි|මුදල්) (?:ගන්න|අය කරන්න)"
    r"|\b(?:gedarata|dorakata) (?:awama|genawama).{0,35}\b(?:salli|cash) (?:ganna|collect karanna)\b"
    r"|(?:வீட்டுக்கு வந்ததும்|வாசலில்).{0,30}(?:பணம்|ரொக்கம்) (?:வாங்க|வசூலிக்க)",
    re.I,
)
_SHOP_DOORSTEP = re.compile(r"\b(?:website|shop|store) (?:can )?collects? at (?:the|my|our) (?:doorstep|door)\b", re.I)
_DELIVERY_FRAME = re.compile(r"\b(?:choose|select|opt for|pick) delivery\b", re.I)


def is_cod_collection_question(message):
    return bool(_COD_QUESTION_CUE.search(message) and (
        _DELIVERY_PAYMENT_COLLECTION.search(message)
        or (_SHOP_DOORSTEP.search(message) and _DELIVERY_FRAME.search(message))
    ))


def is_payment_methods_question(message):
    if _LINKED_PAYMENT_TEXT.search(message):
        return False
    return bool(_PAYMENT_METHOD_QUESTION.search(message) or _DEPOSIT_POLICY_QUESTION.search(message)
                or is_cod_collection_question(message)
                or (_COD_MENTION.search(message) and _COD_QUESTION_CUE.search(message)))


def match_store_policy_question(message):
    if is_sinhala_return_question(message):
        return "returns"
    return next((topic for topic, pattern in POLICY_QUESTION_PATTERNS.items() if re.search(pattern, message)),
                "paymentMethods" if is_payment_methods_question(message) else "")
