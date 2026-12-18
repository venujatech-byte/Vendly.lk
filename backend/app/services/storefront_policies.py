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


def is_payment_methods_question(message):
    return bool(_PAYMENT_METHOD_QUESTION.search(message))


def match_store_policy_question(message):
    return next((topic for topic, pattern in POLICY_QUESTION_PATTERNS.items() if re.search(pattern, message)),
                "paymentMethods" if is_payment_methods_question(message) else "")
