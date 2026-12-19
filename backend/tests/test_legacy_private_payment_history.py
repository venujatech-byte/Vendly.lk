"""A later real Flask message sees filtered AI history, not filtered chat."""
from datetime import datetime, timedelta, timezone

import pytest

from app.services import message_service, public_chat_service as service
from app.services.shopping_private_history import is_legacy_private_payment_text
from test_private_bank_replies import bank_app, BASE, PATH, TOKEN


LEGACY_BANK = (
    "We can arrange a transfer. Bank: Fictional Historic Bank. Account name: Sensitive Historical Holder. "
    "Account number: 000-271. Historical transfer note only."
)
LEGACY_SINHALA = "පැරණි බැංකු විස්තර. ගිණුම් අංකය: 009-717."
LEGACY_TAMIL = "பழைய வங்கி விவரங்கள். கணக்கு எண்: ௦௦௪‑௫௬௭."
LEGACY_SINGLISH = "Me thiyenne kalin dunnu details. Ginum ankaya: 090-771."
LEGACY_RECEIPT = (
    "How much did you transfer for order LEGACY-RECEIPT-005? Enter the amount in LKR, "
    "for example 2,500.00, or type 'skip'."
)
SAFE_POLICY = "Bank transfer is offered at checkout. The account number appears only after confirmation."
SAFE_PRODUCT = "I was looking at an Aura Power Bank with a 3.5 mm port."
SAFE_SMALL_NUMBER = "There’s a 3-day window for the public payment policy and a 24-month product warranty."
LATE_LABEL = "Latest saved note: " + ("Z" * 218) + " Account number: 005-671."
LEGACY_TURNS = (LEGACY_BANK, LEGACY_SINHALA, LEGACY_TAMIL, LEGACY_SINGLISH, LEGACY_RECEIPT, LATE_LABEL)


@pytest.mark.parametrize("value", [*LEGACY_TURNS, "A/C No.: 414-663", "Account no. is 007-221",
                                   "Account number: AC-088-129",
                                   LEGACY_RECEIPT.replace("LEGACY-RECEIPT-005", "STORE-SAMPLE-REFERENCE")])
def test_known_private_legacy_forms_are_recognized(value):
    assert is_legacy_private_payment_text(value)


@pytest.mark.parametrize("value", [SAFE_POLICY, SAFE_PRODUCT, SAFE_SMALL_NUMBER,
    "Account number can only be entered after confirmation. Normally 2 days.",
    "Did the seller publish a receipt policy?",
    "Bank transfer charge: LKR 120.50. Check with the shop.",
    "Can I buy the orange Aura Power Bank?",
])
def test_ordinary_words_short_numbers_and_public_payment_terms_are_retained(value):
    assert not is_legacy_private_payment_text(value)


def test_provider_copy_is_filtered_but_authorized_legacy_chat_and_state_survive(bank_app, monkeypatch):
    client, store, _, provider, order = bank_app
    monkeypatch.setattr(message_service, "get_rtdb_reference", lambda _path: None)
    previous = [
        *({"role": "assistant", "text": text, "aiHistoryVersion": service.AI_HISTORY_VERSION}
          for text in LEGACY_TURNS),
        {"role": "assistant", "text": SAFE_POLICY, "aiHistoryVersion": service.AI_HISTORY_VERSION,
         "oldMetadata": "Unsupported legacy record attribute"},
        {"role": "customer", "text": SAFE_PRODUCT, "aiHistoryVersion": service.AI_HISTORY_VERSION},
        {"role": "assistant", "text": SAFE_SMALL_NUMBER, "aiHistoryVersion": service.AI_HISTORY_VERSION},
    ]
    store.put(PATH, {**store.documents[PATH], "recentTurns": previous, "customerDraft": {"district": "Colombo"}})
    for i, turn in enumerate(previous):
        store.put(f"{PATH}/messages/legacy-{i}", {
            "role": turn["role"], "message": turn["text"], "metadata": {},
            "createdAt": datetime(2025, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=i),
        })
    headers = {"X-Chat-Session-Token": TOKEN}
    response = client.post(BASE + "/messages", headers=headers,
                           json={"message": "Which other models would suit me?"})
    assert response.status_code == 200 and response.get_json()["state"] == "browsing"
    histories = [call.kwargs["history"] for call in provider.call_args_list if call.kwargs.get("history")]
    assert histories  # A real later route attempted to use remembered shopper context.
    for history in histories:
        assert [turn["text"] for turn in history] == [SAFE_POLICY, SAFE_PRODUCT, SAFE_SMALL_NUMBER]
        assert all(set(turn) == {"role", "text", "aiHistoryVersion"} for turn in history)
    inputs = repr(provider.call_args_list)
    for private in ("Sensitive Historical Holder", "Historical transfer note only", "000-271",
                    "009-717", "௦௦௪‑௫௬௭", "090-771", "LEGACY-RECEIPT-005", "005-671", "ZZZZZZ",
                    "Unsupported legacy record attribute"):
        assert private not in inputs
    assert store.documents[PATH]["recentTurns"][:len(previous)] == previous
    assert store.documents[PATH]["customerDraft"] == {"district": "Colombo"}
    order.assert_not_called()

    saved = client.get(BASE + "/messages", headers=headers)
    assert saved.status_code == 200 and saved.headers["Cache-Control"] == "no-store"
    texts = {record["message"] for record in saved.get_json()["messages"]}
    assert set(LEGACY_TURNS) <= texts

    denied = client.get(BASE + "/messages", headers={"X-Chat-Session-Token": "wrong-fictional-token"})
    assert denied.status_code == 401 and "Sensitive Historical Holder" not in denied.get_data(as_text=True)
