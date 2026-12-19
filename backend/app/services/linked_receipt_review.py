"""Read a submitted bank-transfer receipt decision, never an amount or payment action."""
from datetime import datetime
import re
import unicodedata

from google.api_core.exceptions import GoogleAPICallError, RetryError
from google.cloud.firestore_v1.base_query import FieldFilter


# Deliberately not payment/status classifiers. Require a completed upload
# statement and a whole receipt-review question, or an equally explicit single
# sentence. A receipt action, another person, reference, amount or second topic
# cannot be dropped to make a match.
_UPLOAD_EN = (
    r"(?:i(?:'ve| have)? (?:already )?(?:uploaded|submitted|sent) (?:my|the) "
    r"(?:bank )?(?:transfer )?(?:receipt|slip)(?: already)?"
    r"|(?:my|the) (?:bank )?(?:receipt|slip) (?:was|is|has been) (?:already )?(?:uploaded|submitted))"
)
# These follow-ups are meaningful only within _VERIFICATION's whole prior
# upload statement; never reuse them as standalone order/payment classifiers.
_REVIEW_EN_DONE = r"(?:verified|approved|checked|reviewed)"
_REVIEW_EN_WAIT = r"(?:still )?(?:pending(?: review)?|under review|being reviewed)"
_REVIEW_EN_EITHER = rf"{_REVIEW_EN_DONE}(?: yet| or (?:is it )?{_REVIEW_EN_WAIT})?"
_REVIEW_EN = (
    rf"(?:is (?:my|the|this) (?:payment|bank transfer|transfer|receipt) "
    rf"(?:{_REVIEW_EN_EITHER}|{_REVIEW_EN_WAIT})"
    rf"|has (?:the )?seller {_REVIEW_EN_DONE} (?:my|the|this) "
    r"(?:payment|bank transfer|transfer|receipt)(?: yet)?"
    rf"|has (?:the )?seller {_REVIEW_EN_DONE} it(?: yet)?"
    r"|did (?:the )?seller (?:verify|check|approve|review) it(?: yet)?"
    rf"|has it been {_REVIEW_EN_EITHER}"
    rf"|is it (?:{_REVIEW_EN_EITHER}|{_REVIEW_EN_WAIT}))"
)
_UPLOAD_SI = (
    r"(?:මගේ )?(?:බැංකු )?(?:ස්ලිප් එක|රිසිට් එක|රිසිට් පත|රිසිට්පත|receipt එක) "
    r"(?:කලින් |දැනටමත් )?(?:දැම්මා|යැව්වා|උඩුගත කළා|upload කළා|upload කරලා ඉවරයි)"
)
_REVIEW_SI = (
    r"(?:(?:මේ |මගේ )?(?:ගෙවීම|බැංකු මාරුව|රිසිට් එක|ස්ලිප් එක|payment එක) "
    r"(?:(?:විකුණුම්කරු|කඩෙන්) )?|(?:(?:විකුණුම්කරු|කඩෙන්) )?(?:ඒක|එය) )"
    r"(?:තහවුරු වෙලාද|තහවුරු කරලාද|පරීක්ෂා කරලාද|verify කරලාද)"
    r"(?:(?: නැත්නම්| නැත්තම්) (?:තවම |තාම )?(?:පරීක්ෂා කරනවද|review එකේද))?"
)
_UPLOAD_LATN = (
    r"(?:mage )?(?:bank )?(?:slip|receipt) eka (?:kalin |already )?"
    r"(?:upload karala(?: iwarai)?|yawala(?: iwarai)?|damma)"
)
_REVIEW_LATN = (
    r"(?:(?:mage |me )?(?:payment|bank transfer|transfer|receipt) eka (?:seller )?"
    r"|seller (?:eka|eeka) |(?:eka|eeka) (?:seller )?)"
    r"(?:(?:verify|confirm|check) karala ?da|review eke ?da|pending ?da)"
    r"(?:(?: nathnam| nattan) (?:thama |thawama )?(?:review eke ?da|pending ?da))?"
)
_UPLOAD_TA = (
    r"(?:என் |எனது )?(?:வங்கி )?(?:ரசீதை|ரசீதைப்|பரிமாற்ற ரசீதை) (?:ஏற்கெனவே )?"
    r"(?:பதிவேற்றினேன்|சமர்ப்பித்தேன்|அனுப்பிவிட்டேன்)"
)
_REVIEW_TA = (
    r"(?:(?:(?:என்|எனது|இந்த) )?(?:கட்டணம்|வங்கிப் பரிமாற்றம்|ரசீது|அது) "
    r"(?:சரிபார்க்கப்பட்டதா|உறுதிசெய்யப்பட்டதா|(?:இன்னும் )?(?:சரிபார்ப்பில்|பரிசீலனையில்) இருக்கிறதா)"
    r"(?: அல்லது (?:இன்னும் )?(?:பரிசீலனையில் இருக்கிறதா|சரிபார்ப்பில் இருக்கிறதா))?"
    r"|(?:அதை|அதனை) (?:விற்பனையாளர் )?(?:சரிபார்த்தாரா|உறுதிசெய்தாரா))"
)
_VERIFICATION = tuple(
    (locale, re.compile(rf"{upload}[.;,] (?:{review})"))
    for locale, upload, review in (
        ("en", _UPLOAD_EN, _REVIEW_EN), ("si", _UPLOAD_SI, _REVIEW_SI),
        ("si-Latn", _UPLOAD_LATN, _REVIEW_LATN), ("ta", _UPLOAD_TA, _REVIEW_TA),
    )
)
_EN_WHOLE = re.compile(
    r"(?:has (?:the )?seller (?:verified|approved|checked) (?:the )?(?:receipt|bank slip) i "
    r"(?:already )?(?:uploaded|submitted)(?: yet)?"
    r"|is (?:the )?(?:receipt|bank slip) i (?:already )?(?:uploaded|submitted) "
    r"(?:verified|approved|checked)(?: yet| or (?:still )?(?:pending|under review))?)"
)


# A complete new question must itself name a previously sent bank receipt.
# A generic receipt could be a shop-issued exchange receipt; neither earlier
# turns nor the existence of a bank report can identify the receipt asked about.
_WHOLE_LOCAL_BANK = tuple((locale, re.compile(pattern)) for locale, pattern in (
    ("si", r"මම (?:කලින් |දැනටමත් )?(?:යවපු|උඩුගත කළ|upload කරපු) බැංකු "
           r"(?:රිසිට් එක|ස්ලිප් එක) (?:කඩෙන්|විකුණුම්කරු) "
           r"(?:බලලා ඉවරද|පරීක්ෂා කරලාද|තහවුරු කරලාද|verify කරලාද)"),
    ("si-Latn", r"mama (?:kalin |already )?(?:yawapu|yavapu|upload karapu) bank "
                r"(?:receipt|slip) eka (?:seller|shop eken) "
                r"(?:balala iwara|check karala|verify karala|confirm karala) ?da"),
    ("ta", r"நான் (?:ஏற்கெனவே )?(?:அனுப்பிய|பதிவேற்றிய|சமர்ப்பித்த) வங்கி "
           r"(?:ரசீதை|ரசீதைச்) (?:விற்பனையாளர்|கடையினர்) "
           r"(?:சரிபார்த்தாரா|சரிபார்த்துவிட்டாரா|உறுதிசெய்தாரா)"),
))


def own_receipt_review_locale(message):
    if not isinstance(message, str) or not 1 <= len(message) <= 220:
        return None
    normalized = unicodedata.normalize("NFC", message).replace("’", "'").casefold()
    question = " ".join(normalized.split()).rstrip(" .!?？")
    if _EN_WHOLE.fullmatch(question):
        return "en"
    return next((locale for locale, pattern in (*_WHOLE_LOCAL_BANK, *_VERIFICATION) if pattern.fullmatch(question)), None)


_ORDER_FIELDS = (
    "orderNumber", "source", "customerContactSource", "paymentMethod",
    "paymentStatus", "paymentPending", "fulfilmentStatus",
)
_REPORT_FIELDS = (
    "orderId", "orderNumber", "receipt.id", "reportedAmountMinor",
    "verifiedAmountMinor", "verifiedBy", "verifiedAt",
)
_VERIFIED_FIELDS = ("verifiedAmountMinor", "verifiedBy", "verifiedAt")
_SAFE_DOC_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")
_RECEIPT_ID = re.compile(r"[0-9a-f]{32}")


def _server_time(value):
    return isinstance(value, datetime) and value.tzinfo is not None


def _positive_minor(value):
    # Validate server-record shape only; amounts never appear in the reply.
    return type(value) is int and value > 0


def _is_linked_transfer(order):
    method, status, fulfilment = (order.get(field) for field in ("paymentMethod", "paymentStatus", "fulfilmentStatus"))
    if not all(isinstance(value, str) for value in (method, status, fulfilment)):
        return False
    return (
        order.get("source") == "chatbot" and order.get("customerContactSource") == "checkout"
        and method in {"deposit", "paid"}
        and fulfilment in {"needs-confirmation", "confirmed", "packed", "shipped", "delivered"}
        and status in {"pending-payment", "unpaid", "partially-paid", "paid"}
        and order.get("paymentPending", status == "pending-payment") is (status == "pending-payment")
        and isinstance(order.get("orderNumber"), str) and bool(order["orderNumber"])
    )


def own_receipt_review_state(database, reference, session, *, receipt_amount_pending):
    """Only the authorized current linked order and this session's own report."""
    order_id, business_id = session.get("orderId"), session.get("businessId")
    if (session.get("state") != "completed"
            or not isinstance(order_id, str) or not _SAFE_DOC_ID.fullmatch(order_id)
            or not isinstance(business_id, str) or not _SAFE_DOC_ID.fullmatch(business_id)):
        return "unknown"
    if receipt_amount_pending:
        # Leave the existing unfinished receipt and its controls alone.
        return "draft"
    order_ref = database.collection("businesses").document(business_id).collection("orders").document(order_id)
    try:
        order = order_ref.get(field_paths=_ORDER_FIELDS).to_dict() or {}
        if not _is_linked_transfer(order):
            return "unknown"
        matching = list(reference.collection("paymentReports")
                        .where(filter=FieldFilter("orderId", "==", order_id))
                        .select(_REPORT_FIELDS).limit(2).stream())
        # Report rows have no reliable order-by-created field. Never pick a
        # "latest" report or assert that a different receipt is the one asked for.
        if len(matching) != 1:
            return "unknown"
        report = matching[0].to_dict() or {}
        receipt = report.get("receipt")
        receipt_id = receipt.get("id") if isinstance(receipt, dict) else None
        if (report.get("orderId") != order_id or report.get("orderNumber") != order["orderNumber"]
                or not isinstance(receipt_id, str) or not _RECEIPT_ID.fullmatch(receipt_id)
                or not _positive_minor(report.get("reportedAmountMinor"))):
            return "unknown"
        if not any(field in report for field in _VERIFIED_FIELDS):
            return "submitted"
        verified_by = report.get("verifiedBy")
        received = report.get("verifiedAmountMinor")
        if (not _positive_minor(received) or not isinstance(verified_by, str) or not verified_by.strip()
                or not _server_time(report.get("verifiedAt"))):
            return "unknown"
        # Firestore cannot project fields within an array. Read the existing
        # receipts array only for a claimed verified report, then inspect matching
        # privateAsset.id/session and recording markers, never URL, phone or image.
        verified_order = order_ref.get(field_paths=(*_ORDER_FIELDS, "paymentReceipts")).to_dict() or {}
        if (not _is_linked_transfer(verified_order) or verified_order["orderNumber"] != order["orderNumber"]
                or verified_order.get("paymentStatus") not in {"paid", "partially-paid"}):
            return "unknown"
        receipts = verified_order.get("paymentReceipts")
        if not isinstance(receipts, list):
            return "unknown"
        exact = []
        for entry in receipts:
            asset = entry.get("privateAsset") if isinstance(entry, dict) else None
            if isinstance(asset, dict) and asset.get("id") == receipt_id and asset.get("chatSessionId") == reference.id:
                exact.append(entry)
        if (len(exact) == 1 and exact[0].get("recordedBy") == verified_by and _server_time(exact[0].get("recordedAt"))
                and _positive_minor(exact[0].get("amountMinor")) and exact[0]["amountMinor"] == received):
            return "verified"
    except (GoogleAPICallError, RetryError):
        pass
    return "unknown"


_COPY = {
    "en": {
        "verified": "The seller marked this receipt as verified.",
        "submitted": "Your receipt was submitted, but the seller hasn’t marked it as verified.",
        "unknown": "I can’t confirm the review status of a receipt for this order.",
        "draft": "A receipt draft is still open in this chat. I can’t confirm its verification yet.",
    },
    "si": {
        "verified": "විකුණුම්කරු මේ රිසිට් එක තහවුරු කළා කියලා සටහන් කරලා තියෙනවා.",
        "submitted": "ඔයාගේ රිසිට් එක යවලා තියෙනවා. විකුණුම්කරු තවම ඒක තහවුරු කළා කියලා සටහන් කරලා නැහැ.",
        "unknown": "මේ ඇණවුමේ රිසිට් එක තහවුරු කරලාද කියලා මට කියන්න බැහැ.",
        "draft": "මේ chat එකේ රිසිට් එක යවන පියවර තවම ඉවර නැහැ. ඒක තහවුරු කරලාද කියලා දැන් කියන්න බැහැ.",
    },
    "si-Latn": {
        "verified": "Seller me receipt eka verify karapu bawa record karala thiyenawa.",
        "submitted": "Oyage receipt eka yawila thiyenawa. Seller thawama eka verify karapu bawa record karala na.",
        "unknown": "Me order eke receipt eka verify karalada kiyala mata thahawuru karanna ba.",
        "draft": "Me chat eke receipt eka yawana step eka thawama iwara na. Eka verify karalada kiyala dan kiyanna ba.",
    },
    "ta": {
        "verified": "இந்த ரசீதைச் சரிபார்த்ததாக விற்பனையாளர் பதிவு செய்துள்ளார்.",
        "submitted": "உங்கள் ரசீது சமர்ப்பிக்கப்பட்டுள்ளது. அதைச் சரிபார்த்ததாக விற்பனையாளர் இன்னும் பதிவு செய்யவில்லை.",
        "unknown": "இந்த ஆர்டருக்கான ரசீது சரிபார்க்கப்பட்டதா என்பதை என்னால் உறுதிப்படுத்த முடியவில்லை.",
        "draft": "இந்த உரையாடலில் ரசீதைச் சமர்ப்பிக்கும் படி இன்னும் முடியவில்லை. அதைச் சரிபார்த்தார்களா என்பதை இப்போது உறுதிப்படுத்த முடியாது.",
    },
}


def own_receipt_review_reply(locale, state):
    return _COPY[locale][state]
