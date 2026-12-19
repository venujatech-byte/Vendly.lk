"""Private receipt prompts through authenticated in-memory Flask routes."""
from copy import deepcopy
import socket
from unittest.mock import Mock

import pytest

from app.services import ai_service, public_chat_service
from test_private_chat_attachments import CHAT, GUEST, PUBLIC, attachments
from test_private_payment_receipts import IMAGE


ORDER_PATH = "businesses/business-a/orders/receipt-fixture"
ORDER_NUMBER = "VD-70241"
ACCOUNT_CANARY = "SYNTHETIC-ACCOUNT-00017"


def _offline(monkeypatch):
    provider = Mock(side_effect=AssertionError("No private receipt turn may call a provider."))
    for name in ("translate_chat_message", "storefront_intent", "read_product_label"):
        monkeypatch.setattr(public_chat_service, name, provider)
    monkeypatch.setattr(ai_service, "request_ai_text", provider)
    monkeypatch.setattr(socket.socket, "connect", provider)
    monkeypatch.setattr(socket, "getaddrinfo", provider)
    return provider


def _pending(store, locale):
    order = {"orderNumber": ORDER_NUMBER, "paymentMethod": "deposit", "fulfilmentStatus": "confirmed",
             "paymentStatus": "partially-paid", "totalAmountMinor": 400000, "paidAmountMinor": 100000,
             "balanceAmountMinor": 300000, "bankDetails": {"accountNumber": ACCOUNT_CANARY}}
    store.put(ORDER_PATH, order)
    history = [{"role": "assistant", "text": "Ordinary earlier product reply."}]
    store.put(CHAT, {**store.documents[CHAT], "state": "completed", "status": "completed", "language": locale,
                     "orderId": "receipt-fixture", "recentTurns": history})
    return deepcopy(order), history


def _private_reply(response, status):
    assert response.status_code == status, response.get_json()
    assert response.headers["Cache-Control"] == "no-store"
    assert ACCOUNT_CANARY not in str(response.get_json())
    return response.get_json()


@pytest.mark.parametrize(("locale", "upload_phrase", "retry_phrase", "sent_phrase", "skip_phrase"), [
    ("en", "How much did you transfer for order", "Enter the amount you transferred in LKR",
     "for verification", "I skipped the payment amount."),
    ("si", "බැංකුවෙන් මාරු කළ මුදල කීයද", "මුදල LKR වලින් ඇතුළත් කරන්න",
     "තහවුරු කරගන්න විකුණුම්කරුට යැව්වා", "මඟ හැරියා"),
    ("si-Latn", "bank eken transfer karapu mudala kiyada", "LKR walin type karanna",
     "verify karanna seller ta yawwa", "maga hariya"),
    ("ta", "வங்கி வழியாக எவ்வளவு அனுப்பினீர்கள்", "LKR இல் உள்ளிடுங்கள்",
     "சரிபார்ப்பதற்காக விற்பனையாளரிடம் அனுப்பினேன்", "பதிவு செய்யாமல் விட்டேன்"),
])
@pytest.mark.parametrize("skip", [False, True])
def test_upload_retry_and_amount_or_skip_stay_local_and_pending(
        attachments, monkeypatch, locale, upload_phrase, retry_phrase, sent_phrase, skip_phrase, skip):
    client, store, upload, sync_access = attachments
    provider = _offline(monkeypatch)
    order, original_history = _pending(store, locale)

    image = _private_reply(client.post(f"{PUBLIC}/images", headers=GUEST, json={"image": IMAGE}), 201)
    assert upload_phrase in image["message"] and ORDER_NUMBER in image["message"]
    assert "2,500.00" in image["message"] and "'skip'" in image["message"]
    assert "imageUrl" not in image and upload.call_args.kwargs["data"]["type"] == "authenticated"
    if locale == "en":
        assert image["message"] == (
            f"How much did you transfer for order {ORDER_NUMBER}? Enter the amount in LKR, "
            "for example 2,500.00, or type 'skip'."
        )
    draft = deepcopy(store.documents[CHAT]["paymentReceiptDraft"])
    assert draft["orderNumber"] == ORDER_NUMBER
    assert draft["receipt"] == image["privateAttachment"]
    assert client.post(f"{PUBLIC}/images", headers=GUEST, json={"image": IMAGE}).status_code == 409
    upload.assert_called_once()

    invalid = _private_reply(client.post(f"{PUBLIC}/messages", headers=GUEST,
                                        json={"message": "not a valid amount"}), 200)
    assert retry_phrase in invalid["message"] and "2,500.00" in invalid["message"] and "'skip'" in invalid["message"]
    assert store.documents[CHAT]["paymentReceiptDraft"] == draft
    if locale == "en":
        assert invalid["message"] == (
            "Enter the amount you transferred in LKR, for example 2,500.00. Type 'skip' to continue without it."
        )

    final = _private_reply(client.post(f"{PUBLIC}/messages", headers=GUEST,
                                      json={"message": "skip" if skip else "LKR 1,234.50"}), 200)
    assert (skip_phrase if skip else sent_phrase) in final["message"]
    assert "1,234.50" not in final["message"]
    if locale == "en":
        assert final["message"] == (
            "I skipped the payment amount. You can continue chatting." if skip
            else "I sent your receipt and amount to the seller for verification."
        )
    assert store.documents[CHAT]["state"] == "completed"
    assert store.documents[CHAT]["orderId"] == "receipt-fixture"
    assert not store.documents[CHAT].get("paymentReceiptDraft")
    assert store.documents[CHAT]["recentTurns"] == original_history
    assert store.documents[ORDER_PATH] == order
    report = store.documents.get(f"{CHAT}/paymentReports/{draft['receipt']['id']}")
    assert (report is None) == skip
    if report:
        assert report["reportedAmountMinor"] == 123450
        assert "verifiedAmountMinor" not in report
    provider.assert_not_called()
    sync_access.assert_not_called()


def test_wrong_session_cannot_view_or_process_receipt_prompt(attachments, monkeypatch):
    client, store, upload, _ = attachments
    provider = _offline(monkeypatch)
    order, history = _pending(store, "ta")
    wrong = {"X-Chat-Session-Token": "different-synthetic-session-token"}
    store.put("publicChatSessions/another", {"businessId": "business-a", "status": "active", "state": "browsing",
              "tokenHash": public_chat_service.token_hash(wrong["X-Chat-Session-Token"])})
    for target, headers in ((PUBLIC, wrong), (PUBLIC.replace("chat-a", "another"), GUEST)):
        failed = client.post(f"{target}/images", headers=headers, json={"image": IMAGE})
        assert failed.status_code == 401
        assert ORDER_NUMBER not in failed.get_data(as_text=True)
    upload.assert_not_called()
    _private_reply(client.post(f"{PUBLIC}/images", headers=GUEST, json={"image": IMAGE}), 201)
    draft = deepcopy(store.documents[CHAT]["paymentReceiptDraft"])
    failed = client.post(f"{PUBLIC}/messages", headers=wrong, json={"message": "LKR 1,234.50"})
    assert failed.status_code == 401
    assert ORDER_NUMBER not in failed.get_data(as_text=True)
    assert store.documents[CHAT]["paymentReceiptDraft"] == draft
    assert store.documents[CHAT]["recentTurns"] == history
    assert store.documents[ORDER_PATH] == order
    provider.assert_not_called()


def test_receipt_form_caption_remains_local_and_order_unverified(attachments, monkeypatch):
    client, store, upload, _ = attachments
    provider = _offline(monkeypatch)
    order, history = _pending(store, "ta")
    body = {"image": IMAGE, "payment": {"orderId": "receipt-fixture", "amount": "900.50", "submissionId": "a" * 32}}
    result = _private_reply(client.post(f"{PUBLIC}/images", headers=GUEST, json=body), 201)
    assert result["caption"] == "வங்கிப் பரிமாற்ற ரசீது அனுப்பப்பட்டது."
    assert ORDER_NUMBER not in result["caption"]
    assert _private_reply(client.post(f"{PUBLIC}/images", headers=GUEST, json=body), 201) == result
    assert store.documents[ORDER_PATH] == order
    assert store.documents[CHAT]["recentTurns"] == history
    upload.assert_called_once()
    provider.assert_not_called()



def test_explicit_stored_singlish_register_is_preserved_across_private_receipt_turns(attachments, monkeypatch):
    client, store, _, _ = attachments
    provider = _offline(monkeypatch)
    _pending(store, "si")
    store.put(CHAT, {**store.documents[CHAT], "replyLocale": "si-Latn"})
    upload = _private_reply(client.post(f"{PUBLIC}/images", headers=GUEST, json={"image": IMAGE}), 201)
    assert "bank eken transfer karapu mudala kiyada" in upload["message"] and ORDER_NUMBER in upload["message"]
    retry = _private_reply(client.post(f"{PUBLIC}/messages", headers=GUEST,
                                      json={"message": "not a valid amount"}), 200)
    assert retry["language"] == "si" and "LKR walin type karanna" in retry["message"]
    provider.assert_not_called()
