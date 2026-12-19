"""Local wording for payment policy and private checkout bank instructions."""
import re


# An explicit purchase still belongs to the existing order state machine,
# even when the shopper adds "and I will pay by bank transfer."
_PURCHASE = re.compile(
    r"(?:^|[.!?]\s+)(?:please\s+)?(?:i (?:want|would like) to (?:buy|order)\b|"
    r"(?:buy (?:an?|this|that|one|two|[1-9][0-9]?)|order (?:this|that|one|two|[1-9][0-9]?))\b|"
    r"(?:place|confirm) (?:my |this |the |an )?order\b|add\b[^.!?]{0,80}\bto (?:my |the )?cart)"
    r"|\b(?:order karanna (?:ona|one)|cart ekata danna)\b|ඇණවුම් කරන්න ඕන|ஆர்டர் செய்ய வேண்டும்",
    re.I,
)
# A localized battery category is not a request for an account number.
# Removing just the product phrase leaves a separate banking request intact.
_POWER_BANK = re.compile(r"\bpower[\s\-‐‑–]*bank\b|(?<!\w)පවර්[\s-]*බැංකු(?=$|[\s,.;:?!])", re.I)
_BANK_CONTEXT = re.compile(
    r"\b(?:bank transfers?|bank deposits?|pre[- ]?pay|deposits?|advance payment|account (?:no|number)|"
    r"bank (?:account|details|ekata (?:salli )?transfer|eke (?:details|ginuma))|pay (?:online|in advance)|wire transfers?|iban|swift code)\b"
    r"|බැංකු|ගිණුම්|ගිණුම|வங்கி|முன்பணம்|கணக்கு",
    re.I,
)
# A merchant can accidentally paste credentials into a public policy field.
# Do not try to parse it as payment instructions or quote a suspect block.
_PRIVATE_BANK_POLICY = re.compile(
    r"\b(?:account\s*(?:number|no\.?|holder|name)|a\s*/\s*c\s*(?:no\.?|number|:)|iban|swift\s+code)\b"
    r"|(?:ගිණුම්\s*අංක|ගිණුමේ\s*නම|கணக்கு\s*(?:எண்|பெயர்))|(?:\d[\s().-]*){7}",
    re.I,
)
_ROMANIZED_PAYMENT = re.compile(
    r"\b(?:bank ekata|transfer karann\w*|salli yawann\w*|account number eka|puluwanda|"
    r"gewanna|gewanne|gewannada|kiyada|thiyenawda|tiyenawda|thiyenawada|tiyenawada|"
    r"ekama|issella|aniwaryada|witharada|advance salli)\b", re.I,
)
_FIELDS = ("bankName", "branch", "accountName", "accountNumber")
_DISPLAY_FIELDS = (*_FIELDS, "instructions")
_TEXT = {
    "en": {
        "after": "If bank transfer is available at checkout, choose it. Bank details are shown only after the order is confirmed.",
        "link": "If bank transfer is available, choose it at checkout. Vendly will send your private payment link after confirmation.",
        "existing": "For a confirmed bank transfer order, open the payment instructions in this chat.",
        "existing-link": "If you chose bank transfer on this confirmed order, reply 'payment link' to open its private payment page.",
        "full": "Transfer {amount} for order {reference}.",
        "part": "Transfer the agreed amount for order {reference}. Pay the balance on delivery.",
        "unknown": "Check the total for order {reference} before transferring.",
        "labels": ("Bank", "Branch", "Account name", "Account number"),
        "receipt": "After paying, upload your receipt and enter the amount you transferred. The seller will verify it.",
    },
    "si": {
        "after": "Checkout එකේ bank transfer තියෙනවා නම් ඒක තෝරන්න. ඇණවුම තහවුරු කළාට පස්සේ විතරයි බැංකු විස්තර පෙන්වන්නේ.",
        "link": "Checkout එකේ bank transfer තියෙනවා නම් ඒක තෝරන්න. ඇණවුම තහවුරු කළාට පස්සේ Vendly එකෙන් private payment link එක එවයි.",
        "existing": "Bank transfer එකෙන් තහවුරු කළ ඇණවුමක් නම් මේ chat එකේ payment instructions බලන්න.",
        "existing-link": "මේ ඇණවුමට bank transfer තෝරලා නම් private payment page එක අරින්න 'payment link' කියලා එවන්න.",
        "full": "{reference} ඇණවුමට {amount} bank transfer එකකින් ගෙවන්න.",
        "part": "{reference} ඇණවුමට එකඟ වුණු මුදල bank transfer එකකින් ගෙවන්න. ඉතිරිය බඩු ලැබුණාම ගෙවන්න.",
        "unknown": "මුදල් මාරු කරන්න කලින් {reference} ඇණවුමේ මුළු මුදල බලන්න.",
        "labels": ("බැංකුව", "ශාඛාව", "ගිණුමේ නම", "ගිණුම් අංකය"),
        "receipt": "ගෙවලා රිසිට් එකේ ෆොටෝ එකක් upload කරලා, මාරු කළ මුදල ඇතුළත් කරන්න. කඩෙන් ගෙවීම තහවුරු කරයි.",
    },
    "si-Latn": {
        "after": "Checkout eke bank transfer thiyenawanam eka thoranna. Order eka confirm kalata passe witharai bank details pennanne.",
        "link": "Checkout eke bank transfer thiyenawanam eka thoranna. Order eka confirm kalata passe Vendly private payment link eka ewai.",
        "existing": "Bank transfer order eka confirm karala nam me chat eke payment instructions open karanna.",
        "existing-link": "Me order ekata bank transfer thorala nam private payment page eka open karanna 'payment link' kiyala ewanna.",
        "full": "{reference} order ekata {amount} bank transfer karanna.",
        "part": "{reference} order ekata kathaa karagaththa mudala transfer karanna. Ithuru tika badu labunama gewanna.",
        "unknown": "Salli yawanna kalin {reference} order eke total eka balanna.",
        "labels": ("Bank", "Branch", "Account name", "Account number"),
        "receipt": "Gewuwata passe receipt eke photo ekak upload karala, yawapu mudala danna. Seller eka verify karai.",
    },
    "ta": {
        "after": "Checkout-இல் வங்கிப் பரிமாற்றம் இருந்தால் அதைத் தேர்வுசெய்யுங்கள். ஆர்டர் உறுதியான பிறகே வங்கி விவரங்கள் காட்டப்படும்.",
        "link": "Checkout-இல் வங்கிப் பரிமாற்றம் இருந்தால் அதைத் தேர்வுசெய்யுங்கள். ஆர்டர் உறுதியான பிறகு Vendly தனிப்பட்ட கட்டண இணைப்பை அனுப்பும்.",
        "existing": "வங்கிப் பரிமாற்ற ஆர்டர் உறுதியானிருந்தால், இந்த உரையாடலில் கட்டண வழிமுறைகளைத் திறக்கவும்.",
        "existing-link": "இந்த ஆர்டருக்கு வங்கிப் பரிமாற்றத்தைத் தேர்ந்திருந்தால், தனிப்பட்ட கட்டணப் பக்கத்தைத் திறக்க 'payment link' என்று பதிலளியுங்கள்.",
        "full": "{reference} ஆர்டருக்கு {amount} வங்கிப் பரிமாற்றம் மூலம் செலுத்துங்கள்.",
        "part": "{reference} ஆர்டருக்கு ஒப்புக்கொண்ட தொகையைச் செலுத்துங்கள். பொருள் கிடைக்கும்போது மீதித் தொகையைச் செலுத்துங்கள்.",
        "unknown": "பணத்தை அனுப்பும் முன் {reference} ஆர்டரின் மொத்தத் தொகையைச் சரிபாருங்கள்.",
        "labels": ("வங்கி", "கிளை", "கணக்குப் பெயர்", "கணக்கு எண்"),
        "receipt": "செலுத்திய பின் ரசீதைப் பதிவேற்றி, அனுப்பிய தொகையை உள்ளிடுங்கள். விற்பனையாளர் கட்டணத்தைச் சரிபார்ப்பார்.",
    },
}


def explicit_payment_purchase(message):
    return bool(_PURCHASE.search(message))


def bank_transfer_question(message):
    # A named power bank is product context, not a private banking request.
    # Keep the rest of the utterance so a separate transfer question still works.
    return bool(_BANK_CONTEXT.search(_POWER_BANK.sub(" ", message)))


def safe_public_payment_policy(policy):
    if not isinstance(policy, str) or not policy.strip() or _PRIVATE_BANK_POLICY.search(policy):
        return ""
    return policy


def payment_reply_locale(message="", *, stored="en", preferred=None):
    """Only an established/explicit register or local text cues, never a model."""
    if preferred in _TEXT:
        return preferred
    if re.search(r"[\u0d80-\u0dff]", message):
        return "si"
    if re.search(r"[\u0b80-\u0bff]", message):
        return "ta"
    if _ROMANIZED_PAYMENT.search(message):
        return "si-Latn"
    return stored if stored in _TEXT else "en"


def details_after_checkout(locale, *, private_link=False, confirmed_order=False):
    key = ("existing-link" if private_link else "existing") if confirmed_order else ("link" if private_link else "after")
    return _TEXT.get(locale, _TEXT["en"])[key]


def bank_details_for_display(stored):
    """Project authorized customer-facing fields without changing legacy data."""
    if not isinstance(stored, dict):
        return {}
    return {
        field: value for field in _DISPLAY_FIELDS
        if isinstance(value := stored.get(field), str) and value.strip()
    }


def confirmed_bank_transfer_text(bank, order_reference, total_minor, *, deposit, locale):
    """Render facts verbatim after authorization. No provider or placeholder round-trip."""
    bank = bank_details_for_display(bank)
    if not bank.get("accountNumber"):
        return ""
    text = _TEXT.get(locale, _TEXT["en"])
    fields = [f"{label}: {bank[key]}" for key, label in zip(_FIELDS, text["labels"]) if bank.get(key)]
    if bank.get("instructions"):
        fields.append(bank["instructions"])
    if deposit:
        prompt = text["part"].format(reference=order_reference)
    elif type(total_minor) is int and total_minor >= 0:
        rupees, cents = divmod(total_minor, 100)
        prompt = text["full"].format(reference=order_reference, amount=f"LKR {rupees:,}.{cents:02d}")
    else:
        prompt = text["unknown"].format(reference=order_reference)
    return "\n\n".join((prompt, "\n".join(fields), text["receipt"]))
