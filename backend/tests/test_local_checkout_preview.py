"""The first private checkout quote stays local on storefront and signed Meta."""

from copy import deepcopy
from unittest.mock import Mock, patch

import pytest

from app.services import ai_service, public_chat_service
from scripts.replay_lk_storefront import BUSINESS_DOC, Replay, SESSION_DOC, SESSION_ID, SESSION_TOKEN
from test_meta_read_only_guards import channel_chat  # noqa: F401 (signed fixture)
from test_whatsapp_pilot import pilot  # noqa: F401 (signed fixture)


_REAL_PROVIDER_REQUEST = ai_service.request_ai_text
_SUBTOTAL = 9_007_199_254_740_993
_DELIVERY = 72_013
_EXACT = ("LKR 90,071,992,547,409.93", "LKR 720.13", "LKR 90,071,992,548,130.06")
_CART = [{"variantId": "preview-synthetic-variant", "quantity": 1}]
_PRODUCT = {
    "id": "preview-synthetic-product", "name": "Fictional Preview Tote", "categoryName": "Bags",
    "sellingPriceMinor": _SUBTOTAL, "availableStock": 4, "weightGrams": 1000,
    "variants": [{"id": _CART[0]["variantId"], "size": "Fictional Orchid", "sellingPriceMinor": _SUBTOTAL,
                  "availableStock": 4, "weightGrams": 1000}],
}
_COURIER_ID = "preview-fictional-courier"
_COURIER_NAME = "Fictional Preview Courier"
_BANK = {"bankName": "Fictional Seller Bank", "accountName": "Fictional Bank Account",
         "accountNumber": "000731046", "instructions": "Fixture-only bank instructions"}
_DRAFT = {
    "name": "Fictional Dahlia Shopper", "phoneNumber": "0700000124", "secondaryPhoneNumber": "0700000125",
    "address": {"line1": "Fictional Dahlia Lane", "city": "Fictional Dahlia City", "district": "Colombo"},
    "deliveryNote": "Fictional Dahlia Delivery Note",
}
_METHODS = {"cod": "cash on delivery", "bank-full": "full bank transfer", "bank-half": "half bank transfer"}


def _enable_provider(app):
    app.config.update(AI_PROVIDER="groq", AI_API_KEY="fixture-only", AI_MODEL="fixture-only",
                      AI_FAST_MODEL="fixture-only")


def _seed(store, session, business, locale, *, delivery=True, bank=True):
    store.put(session, {**store.documents[session], "state": "choosing-payment", "status": "active", "replyLocale": locale,
                        "language": "si" if locale == "si-Latn" else locale,
                        "cart": deepcopy(_CART), "customerDraft": deepcopy(_DRAFT)})
    store.put(business, {**store.documents[business], "bankDetails": _BANK if bank else {}})
    if delivery:
        store.put(f"{business}/couriers/{_COURIER_ID}", {
            "name": _COURIER_NAME, "status": "active", "firstKgPriceMinor": _DELIVERY,
        })
    store.put(f"{business}/productVariants/{_CART[0]['variantId']}", {
        "productId": _PRODUCT["id"], "status": "active", "stockAvailable": 4, "sellingPriceMinor": _SUBTOTAL,
    })


def _bootstrap(replay):
    case = {"id": "first-quote", "fixture": "synthetic", "locale": "en", "intent": "checkout_help",
            "question": "How do I place an order?", "expect": {"outcome": "supported", "facts": [], "mutation": "none"}}
    assert replay.case(case, {"business": {"name": "Fixture store"}, "products": [_PRODUCT]})["http"] == 200


def _post(replay, text, token=SESSION_TOKEN):
    return replay.client.post(f"/api/v1/public/chat/sessions/{SESSION_ID}/messages",
                              headers={"X-Chat-Session-Token": token}, json={"message": text})


def _assert_preview(message, locale_needle):
    private_checkout = (_DRAFT["name"], _DRAFT["phoneNumber"], _DRAFT["secondaryPhoneNumber"],
                        *_DRAFT["address"].values(), _DRAFT["deliveryNote"])
    assert all(value in message for value in (*_EXACT, *private_checkout, _COURIER_NAME, locale_needle))
    assert "1 × Fictional Preview Tote (Fictional Orchid)" in message
    assert all(value not in message for value in _BANK.values())
    assert "VENDLY_PRIVATE_" not in message and "/payment#" not in message
    assert "change order" in message


def _assert_private_session(store, session, message, method, customer_text):
    draft = store.documents[session]["customerDraft"]
    assert all(draft[key] == value for key, value in _DRAFT.items())
    assert draft["paymentChoice"] == method
    assert draft.get("depositChoice") == {"bank-full": "full", "bank-half": "part"}.get(method)
    amounts = draft["confirmedAmounts"]
    assert {key: amounts[key] for key in ("subtotalMinor", "deliveryFeeMinor", "courierId")} == {
        "subtotalMinor": _SUBTOTAL, "deliveryFeeMinor": _DELIVERY, "courierId": _COURIER_ID,
    }
    assert not draft.get("explicitConfirmationRequired")
    assert not store.documents[session].get("orderId") and store.documents[session]["status"] == "active"
    transcript = [turn for key, turn in store.documents.items() if key.startswith(f"{session}/messages/")]
    assert any(turn["role"] == "customer" and turn["message"] == customer_text for turn in transcript)
    assert any(turn["role"] == "assistant" and turn["message"] == message for turn in transcript)
    assert not store.documents[session].get("recentTurns")


def _business_docs(store, business):
    return deepcopy({key: row for key, row in store.documents.items()
                     if key == business or key.startswith(business + "/")})


@pytest.mark.parametrize(("locale", "method", "needle", "confirm_word"), [
    ("en", "cod", "Please confirm your order", "confirm order"),
    ("si", "bank-full", "සම්පූර්ණ මුදල bank transfer කරන්න", "තහවුරු කරන්න"),
    ("si-Latn", "bank-half", "Ithuru tika badu labunama gewanna.", "confirm order"),
    ("ta", "bank-half", "பொருள் கிடைக்கும்போது மீதித் தொகையைச் செலுத்துங்கள்.", "உறுதிப்படுத்து"),
])
def test_authorized_web_preview_keeps_cents_and_checkout_details_local(locale, method, needle, confirm_word):
    model = Mock(return_value=None)
    with (
        Replay() as replay,
        patch.object(ai_service, "request_ai_text", _REAL_PROVIDER_REQUEST),
        patch.object(ai_service, "generate_openai_compatible_answer", model),
    ):
        _bootstrap(replay)
        _enable_provider(replay.app)
        _seed(replay.store, SESSION_DOC, BUSINESS_DOC, locale)
        before = _business_docs(replay.store, BUSINESS_DOC)
        # Payment selection is already recognized locally. Extra words on a
        # deterministically selected turn should not reach language detection.
        text = _METHODS[method] + (" please, for Fictional Dahlia Shopper" if locale == "en" else "")
        denied = _post(replay, text, "other-synthetic-token")
        assert denied.status_code == 401 and _DRAFT["name"] not in denied.text
        response = _post(replay, text)
        assert response.status_code == 200 and response.headers["Cache-Control"] == "no-store", response.get_json()
        body = response.get_json()
        assert body["action"] == "confirm-order" and body["state"] == "awaiting-confirmation"
        assert body["language"] == ("si" if locale == "si-Latn" else locale)
        assert body["suggestions"] == ["confirm-order", "change-order"] and confirm_word in body["message"]
        assert body["cart"] == _CART and body["cartSubtotalMinor"] == _SUBTOTAL
        revision = body["checkoutQuoteRevision"]
        assert revision and replay.store.documents[SESSION_DOC]["checkoutQuote"] == {
            "revision": revision, "cart": {_CART[0]["variantId"]: 1},
        }
        assert any(row.get("metadata", {}).get("checkoutQuoteRevision") == revision
                   for key, row in replay.store.documents.items() if key.startswith(f"{SESSION_DOC}/messages/"))
        assert len(body["cartSummary"]) == 1
        assert body["cartSummary"][0]["unitPriceMinor"] == body["cartSummary"][0]["lineTotalMinor"] == _SUBTOTAL
        assert body["customerDraft"] == replay.store.documents[SESSION_DOC]["customerDraft"]
        _assert_preview(body["message"], needle)
        _assert_private_session(replay.store, SESSION_DOC, body["message"], method, text)
        assert _business_docs(replay.store, BUSINESS_DOC) == before
        assert not replay.domain_attempts and replay.network_attempts == 0
        model.assert_not_called()


@pytest.mark.parametrize("method", ["cod", "bank-full", "bank-half"])
def test_signed_meta_preview_keeps_existing_payment_choice_and_confirm_controls(channel_chat, pilot, monkeypatch, method):
    channel, store, sent, receive, session = channel_chat
    locale, needle = ("si-Latn", "Order eka balala confirm karanna") if channel == "whatsapp" else (
        "ta", "ஆர்டரைச் சரிபார்த்து உறுதிப்படுத்துங்கள்",
    )
    _enable_provider(pilot[0])
    _seed(store, session, "businesses/pilot", locale)
    before = _business_docs(store, "businesses/pilot")
    provider = Mock(return_value=None)
    monkeypatch.setattr(ai_service, "request_ai_text", _REAL_PROVIDER_REQUEST)
    monkeypatch.setattr(ai_service, "generate_openai_compatible_answer", provider)
    monkeypatch.setattr(public_chat_service, "session_catalog", lambda *_: {
        "business": {"name": "Fictional shop"}, "products": [_PRODUCT],
    })
    receive("signed-fixture-initial-checkout-preview", _METHODS[method])
    sent.assert_called_once()
    payload = sent.call_args.kwargs["json"]
    if channel == "whatsapp":
        delivered = payload["interactive"]["body"]["text"]
        keys = [button["reply"]["id"] for button in payload["interactive"]["action"]["buttons"]]
    else:
        delivered = payload["message"]["text"]
        keys = [reply["payload"] for reply in payload["message"]["quick_replies"]]
    sender, = (row for key, row in store.documents.items()
               if key.startswith(f"{channel}Conversations/") and key.count("/") == 1)
    assert [sender["menu"][key]["text"] for key in keys] == ["confirm order", "change order"]
    _assert_preview(delivered, needle)
    assert not store.documents[session].get("checkoutQuote")
    _assert_private_session(store, session, delivered, method, _METHODS[method])
    assert _business_docs(store, "businesses/pilot") == before
    provider.assert_not_called()


def test_checkout_without_an_eligible_delivery_quote_stays_uncommitted_and_does_not_replace_draft():
    with Replay() as replay:
        _bootstrap(replay)
        _seed(replay.store, SESSION_DOC, BUSINESS_DOC, "en", delivery=False)
        before = _business_docs(replay.store, BUSINESS_DOC)
        body = _post(replay, "cash on delivery").get_json()
        assert (body["state"], body["action"]) == ("choosing-payment", "checkout-delivery-unavailable")
        assert "no order was placed" in body["message"].casefold()
        assert "customerDraft" not in body and "cartSummary" not in body
        assert replay.store.documents[SESSION_DOC]["customerDraft"] == _DRAFT
        assert _business_docs(replay.store, BUSINESS_DOC) == before
        assert not replay.domain_attempts and replay.network_attempts == 0
