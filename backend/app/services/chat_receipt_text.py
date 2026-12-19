"""Local copy for private receipt turns. Nothing here calls a provider."""

EXAMPLE_AMOUNT = "2,500.00"
SKIP_WORD = "skip"

_TEXT = {
    "en": {
        "ask": "How much did you transfer for order {order_number}? Enter the amount in LKR, for example {example}, or type '{skip}'.",
        "retry": "Enter the amount you transferred in LKR, for example {example}. Type '{skip}' to continue without it.",
        "reported": "I sent your receipt and amount to the seller for verification.",
        "skipped": "I skipped the payment amount. You can continue chatting.",
        "caption": "Sent a bank transfer receipt.",
    },
    "si": {
        "ask": (
            "{order_number} ඇණවුමට ඔබ බැංකුවෙන් මාරු කළ මුදල කීයද? LKR වලින් මුදල ඇතුළත් කරන්න. "
            "උදාහරණයක් ලෙස {example}, නැත්නම් '{skip}' කියලා ටයිප් කරන්න."
        ),
        "retry": (
            "ඔබ මාරු කළ මුදල LKR වලින් ඇතුළත් කරන්න. උදාහරණයක් ලෙස {example}. "
            "මුදල නොදී ඉදිරියට යන්න '{skip}' කියලා ටයිප් කරන්න."
        ),
        "reported": "රිසිට් එක සහ මුදල තහවුරු කරගන්න විකුණුම්කරුට යැව්වා.",
        "skipped": "ගෙවූ මුදල සඳහන් කිරීම මඟ හැරියා. ඔබට කතාබහ දිගටම කරගෙන යන්න පුළුවන්.",
        "caption": "බැංකු මාරුවේ රිසිට් එකක් එව්වා.",
    },
    "si-Latn": {
        "ask": (
            "Order {order_number} ekata bank eken transfer karapu mudala kiyada? "
            "LKR walin mudala type karanna, udaharanayak {example}. Nathnam '{skip}' kiyala type karanna."
        ),
        "retry": (
            "Transfer karapu mudala LKR walin type karanna, udaharanayak {example}. "
            "Mudala nodi idiriyata yanna '{skip}' kiyala type karanna."
        ),
        "reported": "Receipt eka saha mudala verify karanna seller ta yawwa.",
        "skipped": "Gewapu mudala sandahan karana eka maga hariya. Chat eka digatama karagena yanna puluwan.",
        "caption": "Bank transfer receipt ekak ewwa.",
    },
    "ta": {
        "ask": (
            "{order_number} ஆர்டருக்கு வங்கி வழியாக எவ்வளவு அனுப்பினீர்கள்? தொகையை LKR இல் உள்ளிடுங்கள். "
            "உதாரணமாக {example}, அல்லது '{skip}' என்று தட்டச்சு செய்யுங்கள்."
        ),
        "retry": (
            "வங்கியில் அனுப்பிய தொகையை LKR இல் உள்ளிடுங்கள். உதாரணமாக {example}. "
            "தொகையைச் சொல்லாமல் தொடர '{skip}' என்று தட்டச்சு செய்யுங்கள்."
        ),
        "reported": "ரசீதையும் தொகையையும் சரிபார்ப்பதற்காக விற்பனையாளரிடம் அனுப்பினேன்.",
        "skipped": "கட்டணத் தொகையைப் பதிவு செய்யாமல் விட்டேன். நீங்கள் தொடர்ந்து பேசலாம்.",
        "caption": "வங்கிப் பரிமாற்ற ரசீது அனுப்பப்பட்டது.",
    },
}


def receipt_chat_text(key, locale, *, order_number=""):
    """Keep the authorized order reference and literal input example unchanged."""
    templates = _TEXT.get(locale, _TEXT["en"]) if isinstance(locale, str) else _TEXT["en"]
    return templates[key].format(
        order_number=order_number, example=EXAMPLE_AMOUNT, skip=SKIP_WORD,
    )
