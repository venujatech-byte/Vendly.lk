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


def is_payment_methods_question(message):
    if _LINKED_PAYMENT_TEXT.search(message):
        return False
    return bool(_PAYMENT_METHOD_QUESTION.search(message) or _DEPOSIT_POLICY_QUESTION.search(message)
                or (_COD_MENTION.search(message) and _COD_QUESTION_CUE.search(message)))


def match_store_policy_question(message):
    return next((topic for topic, pattern in POLICY_QUESTION_PATTERNS.items() if re.search(pattern, message)),
                "paymentMethods" if is_payment_methods_question(message) else "")
