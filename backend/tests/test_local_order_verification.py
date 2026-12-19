"""Fictional guest verification over the actual storefront POST, always local."""

from unittest.mock import Mock

import pytest

from app.services import ai_service, public_chat_service as service
from test_private_bank_replies import BASE, BUSINESS, PATH, TOKEN, bank_app


_REAL_REQUEST = ai_service.request_ai_text
_OWN = "VD-74023"
_SECOND = "VWB-74137"
_PRIVATE_LABELS = ("FICTIONAL RECEIVER", "FICTIONAL STREET", "FIXTURE TRACK REF")
_PHONE = "0700000671"
_OTHER_PHONE = "0700000782"


@pytest.fixture
def local_verification(bank_app, monkeypatch):
    client, store, _, _, place_order = bank_app
    client.application.config.update(AI_PROVIDER="groq", AI_API_KEY="fictional-only",
                                     AI_MODEL="fictional-only", AI_FAST_MODEL="fictional-only")
    # Keep the real request/privacy checks. The fake transport is downstream
    # of those checks, so no real provider can be contacted even on failure.
    transport, translator, seller = Mock(return_value=None), Mock(return_value=None), Mock()
    monkeypatch.setattr(ai_service, "request_ai_text", _REAL_REQUEST)
    monkeypatch.setattr(ai_service, "generate_openai_compatible_answer", transport)
    monkeypatch.setattr(service, "translate_chat_message", translator)
    monkeypatch.setattr(service, "notify_seller_attention", seller)
    store.put(f"businesses/{BUSINESS}/orders/local-fixture", {
        "orderNumber": _OWN, "fulfilmentStatus": "packed", "totalAmountMinor": 627_500,
        "customerSnapshot": {"normalizedPhone": "94700000671", "name": _PRIVATE_LABELS[0]},
        "deliveryAddress": {"line1": _PRIVATE_LABELS[1]}, "waybillNumber": _PRIVATE_LABELS[2],
    })
    # A separate fictional shop has a record with a colliding order number.
    store.put("businesses/fictional-different-shop/orders/other-fixture", {
        "orderNumber": _OWN, "fulfilmentStatus": "shipped",
        "customerSnapshot": {"normalizedPhone": "94700000782", "name": "OTHER FIXTURE"},
    })
    yield client, store
    transport.assert_not_called()
    translator.assert_not_called()
    seller.assert_not_called()
    place_order.assert_not_called()
    assert not store.documents[PATH].get("recentTurns")


def post(client, text):
    response = client.post(BASE + "/messages", headers={"X-Chat-Session-Token": TOKEN}, json={"message": text})
    assert response.status_code == 200 and response.headers["Cache-Control"] == "no-store"
    return response.get_json()


def verify_pending(data, state, reference, locale, phrase):
    assert (data["action"], data["state"]) == ("collect-order-phone", "verifying-order")
    assert data["language"] == ("si" if locale == "si-Latn" else locale)
    assert state["pendingOrderNumber"] == reference and state["orderVerificationLocale"] == locale
    assert reference in data["message"] and phrase in data["message"]
    assert not state.get("orderId")
    assert not any(value in data["message"] for value in (*_PRIVATE_LABELS, _PHONE, _OTHER_PHONE, "LKR", "OTHER FIXTURE"))


@pytest.mark.parametrize(("question", "reference", "locale", "phrase"), [
    ("Order status for VD-74023?", _OWN, "en", "Which mobile number"),
    ("What’s the status of vd 74023?", _OWN, "en", "Which mobile number"),
    ("VD-74023 ඇණවුමේ තත්ත්වය කියන්න.", _OWN, "si", "ජංගම දුරකථන අංකය"),
    ("vd 74023 kohomada?", _OWN, "si-Latn", "mobile number eka ewanna"),
    ("VWB-74137 ஆர்டரின் நிலை என்ன?", _SECOND, "ta", "மொபைல் எண்ணை அனுப்புங்கள்"),
    ("What is the status of VWB74137? Reply in Tamil.", "VWB74137", "ta", "மொபைல் எண்ணை அனுப்புங்கள்"),
])
def test_all_accepted_reference_spellings_use_local_first_prompt(local_verification, question, reference, locale, phrase):
    client, store = local_verification
    data = post(client, question)
    verify_pending(data, store.documents[PATH], reference, locale, phrase)
    assert store.documents[PATH]["orderVerificationAttempts"] == 0
    assert any(row["message"] == question for path, row in store.documents.items() if path.startswith(PATH + "/messages/"))


def test_same_shop_phone_match_preserves_ownership_and_singlish_register(local_verification):
    client, store = local_verification
    initial = post(client, "vd 74023 kohomada?")
    verify_pending(initial, store.documents[PATH], _OWN, "si-Latn", "mobile number eka ewanna")
    retry = post(client, _OTHER_PHONE)
    verify_pending(retry, store.documents[PATH], _OWN, "si-Latn", "thahawuru karaganna bari una")
    assert store.documents[PATH]["orderVerificationAttempts"] == 1

    correct = post(client, _PHONE)
    assert (correct["action"], correct["state"], correct["language"]) == ("show-order-info", "completed", "si")
    assert _OWN in correct["message"] and "pack karala thiyenawa" in correct["message"]
    assert "LKR 6,275.00" in correct["message"] and all(value not in correct["message"] for value in (
        _PHONE, _OTHER_PHONE, _PRIVATE_LABELS[0], _PRIVATE_LABELS[1], "OTHER FIXTURE",
    ))
    persisted = store.documents[PATH]
    assert persisted["orderId"] == "local-fixture"
    # The small Firestore transport fake does not apply transforms to its
    # memory document. Assert the real SDK still sends the ArrayUnion write.
    linked = [
        [value.string_value for value in transform.append_missing_elements.values]
        for call in store.client._firestore_api_internal.commit.call_args_list
        for write in call.kwargs["request"]["writes"] if write.update.name.endswith(f"/documents/{PATH}")
        for transform in write.update_transforms if transform.field_path == "orderIds"
    ]
    assert linked == [["local-fixture"]]
    assert persisted["orderVerificationAttempts"] == 0
    assert not persisted["pendingOrderNumber"] and not persisted["orderVerificationLocale"]


def test_reference_correction_and_exhaustion_preserve_the_normal_retry_limit(local_verification):
    client, store = local_verification
    post(client, "Order status for VD-74023? Reply in Tamil.")
    post(client, _OTHER_PHONE)
    assert store.documents[PATH]["orderVerificationAttempts"] == 1
    correction = post(client, "vwb 74137")
    verify_pending(correction, store.documents[PATH], _SECOND, "ta", "உறுதிப்படுத்த முடியவில்லை")
    assert store.documents[PATH]["orderVerificationAttempts"] == 0

    # Missing and mismatched orders use the same local wording and neither
    # reveals that a matching reference or saved contact record exists.
    for attempt in range(1, service.MAX_ORDER_VERIFICATION_ATTEMPTS):
        retry = post(client, _OTHER_PHONE)
        verify_pending(retry, store.documents[PATH], _SECOND, "ta", "மொபைல் எண்ணை அனுப்புங்கள்")
        assert store.documents[PATH]["orderVerificationAttempts"] == attempt

    exhausted = post(client, _OTHER_PHONE)
    assert (exhausted["action"], exhausted["state"], exhausted["language"]) == ("show-order-info", "browsing", "ta")
    assert "விற்பனையாளரை நேரடியாகத் தொடர்புகொள்ளுங்கள்" in exhausted["message"]
    assert not any(value in exhausted["message"] for value in (_SECOND, _OTHER_PHONE, *_PRIVATE_LABELS))
    persisted = store.documents[PATH]
    assert persisted["orderVerificationAttempts"] == 0
    assert not any(persisted.get(key) for key in ("pendingOrderNumber", "orderVerificationLocale", "orderId"))
