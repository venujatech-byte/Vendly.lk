"""A changed checkout quote is an exact local readout, not a placement."""

from copy import deepcopy
from unittest.mock import Mock, patch

import pytest

from app.services import ai_service, order_service, public_chat_service
from scripts.replay_lk_storefront import BUSINESS_ID, Replay, SESSION_DOC, SESSION_ID, SESSION_TOKEN
from test_meta_read_only_guards import channel_chat  # noqa: F401 (signed fixture)
from test_whatsapp_pilot import pilot  # noqa: F401 (signed fixture)


_SERVER_SUBTOTAL = 9_007_199_254_740_993
_SERVER_DELIVERY = 72_013
_EXACT_TEXT = ("LKR 90,071,992,547,409.93", "LKR 720.13", "LKR 90,071,992,548,130.06")
_CART = [{"variantId": "variant-requote", "quantity": 1}]
_VARIANT_ID = _CART[0]["variantId"]
_PRODUCT = {
    "id": "product-requote", "name": "Fictional pouch", "categoryName": "Bags",
    "sellingPriceMinor": _SERVER_SUBTOTAL - 1, "weightGrams": 200, "availableStock": 4,
    "variants": [{"id": _VARIANT_ID, "sellingPriceMinor": _SERVER_SUBTOTAL - 1,
                  "availableStock": 4, "weightGrams": 200}],
}
_ADDRESS = {"line1": "42 Fictional Lane", "city": "Colombo", "district": "Colombo"}
_BUYER = "Fictional Requote Buyer"
_NOTE = "Fictional private checkout note"
_LOCALES = [
    ("en", "checkout amounts changed", "en", "confirm order"),
    ("si", "මුදල් ගණන් වෙනස් වුණා", "si", "තහවුරු කරන්න"),
    ("si-Latn", "order eke ganan wenas una", "si", "confirm order"),
    ("ta", "கட்டண விவரங்கள் மாறியுள்ளன", "ta", "உறுதிப்படுத்து"),
]
_REAL_WRAPPER = public_chat_service.create_public_chat_order
_REAL_REQUEST = ai_service.request_ai_text


def _draft():
    # Even if one cent moves between line items and delivery, changing both
    # components needs consent; the grand total here happens to be unchanged.
    return {
        "name": _BUYER, "phoneNumber": "0700000123", "address": _ADDRESS, "deliveryNote": _NOTE,
        "paymentMethod": "cod",
        "confirmedAmounts": {"subtotalMinor": _SERVER_SUBTOTAL - 1, "deliveryFeeMinor": _SERVER_DELIVERY + 1,
                             "courierId": "courier-requote"},
    }


def _app_provider(app):
    app.config.update(AI_PROVIDER="groq", AI_API_KEY="fixture-only", AI_MODEL="fixture-only",
                      AI_FAST_MODEL="fixture-only")


def _prime(store, session, business_id, locale):
    business = f"businesses/{business_id}"
    session_data = {**store.documents[session], "state": "awaiting-confirmation", "status": "active",
                    "cart": deepcopy(_CART), "customerDraft": deepcopy(_draft()), "replyLocale": locale,
                    "language": "si" if locale == "si-Latn" else locale}
    store.put(session, session_data)
    store.put(business, {**store.documents[business], "status": "active"})
    store.put(f"{business}/customers/buyer-requote", {
        "name": _BUYER, "status": "active", "normalizedPhone": "94700000123", "defaultAddress": _ADDRESS,
    })
    store.put(f"{business}/couriers/courier-requote", {
        "name": "Fictional courier", "status": "active", "firstKgPriceMinor": _SERVER_DELIVERY,
    })
    store.put(f"{business}/products/{_PRODUCT['id']}", {
        **_PRODUCT, "status": "active", "variantSummaries": [
            {"id": _VARIANT_ID, "stockAvailable": 4, "stockReserved": 0, "sellingPriceMinor": _SERVER_SUBTOTAL},
        ],
    })
    store.put(f"{business}/productVariants/{_VARIANT_ID}", {
        "productId": _PRODUCT["id"], "status": "active", "stockAvailable": 4, "stockReserved": 0,
        "sellingPriceMinor": _SERVER_SUBTOTAL, "weightGrams": 200, "costPriceMinor": 1200,
    })
    return business


def _business_docs(store, business):
    return deepcopy({key: item for key, item in store.documents.items()
                     if key == business or key.startswith(business + "/")})


def _assert_local_requote(store, session_path, message, needle):
    assert needle in message.casefold()
    assert all(exact in message for exact in _EXACT_TEXT)
    assert "Fictional courier" in message
    assert not any(private in message for private in (_BUYER, _NOTE, _ADDRESS["line1"]))
    session = store.documents[session_path]
    assert session["state"] == "awaiting-confirmation" and not session.get("orderId")
    assert session["cart"] == _CART
    assert session["customerDraft"] == {
        **_draft(), "explicitConfirmationRequired": True,
        "confirmedAmounts": {"subtotalMinor": _SERVER_SUBTOTAL, "deliveryFeeMinor": _SERVER_DELIVERY,
                             "courierId": "courier-requote"},
    }
    transcript = [turn for key, turn in store.documents.items() if key.startswith(f"{session_path}/messages/")]
    assert any(turn["role"] == "customer" and turn["message"] == "confirm order" for turn in transcript)
    assert any(turn["role"] == "assistant" and turn["message"] == message for turn in transcript)
    assert not any(exact in str(session.get("recentTurns")) for exact in _EXACT_TEXT)


@pytest.mark.parametrize(("locale", "needle", "language", "confirm"), _LOCALES)
def test_authenticated_web_checkout_requotes_real_transaction_then_requires_explicit_consent(locale, needle, language,
                                                                                           confirm):
    model = Mock(return_value=None)
    with (
        Replay() as replay,
        patch.object(public_chat_service, "create_public_chat_order", _REAL_WRAPPER),
        patch.object(public_chat_service, "create_order", order_service.create_order),
        patch.object(public_chat_service, "list_customers", return_value=[{"id": "buyer-requote"}]),
        patch("app.services.operations_service.dispatch_notification", Mock()),
        patch("app.services.email_service.send_order_confirmation_email", Mock()),
        patch.object(ai_service, "request_ai_text", _REAL_REQUEST),
        patch.object(ai_service, "generate_openai_compatible_answer", model),
    ):
        case = {"id": "checkout-before-requote", "locale": "en", "intent": "checkout_help", "fixture": "checkout",
                "question": "How do I place an order?", "expect": {"outcome": "supported", "facts": [], "mutation": "none"}}
        fixture = {"business": {"name": "Fictional shop"}, "products": [_PRODUCT]}
        assert replay.case(case, fixture)["http"] == 200
        _app_provider(replay.app)
        business = _prime(replay.store, SESSION_DOC, BUSINESS_ID, locale)
        before = _business_docs(replay.store, business)

        def post(command, token=SESSION_TOKEN):
            return replay.client.post(f"/api/v1/public/chat/sessions/{SESSION_ID}/messages",
                                      headers={"X-Chat-Session-Token": token}, json={"message": command})

        unauthorized = post("confirm order", "wrong-fixture-token")
        assert unauthorized.status_code == 401
        assert all(value not in unauthorized.text for value in _EXACT_TEXT)

        response = post("confirm order")
        assert response.status_code == 200 and response.headers["Cache-Control"] == "no-store", response.get_json()
        body = response.get_json()
        assert body["action"] == "confirm-order" and body["state"] == "awaiting-confirmation"
        assert body["language"] == language and body["suggestions"] == ["confirm-order", "change-order"]
        assert confirm in body["message"] and "change order" in body["message"]
        assert len(body["cartSummary"]) == 1
        assert body["cartSummary"][0]["unitPriceMinor"] == body["cartSummary"][0]["lineTotalMinor"] == _SERVER_SUBTOTAL
        assert body["cartSubtotalMinor"] == _SERVER_SUBTOTAL
        assert _business_docs(replay.store, business) == before
        _assert_local_requote(replay.store, SESSION_DOC, body["message"], needle)
        model.assert_not_called()

        assert post("yes").get_json()["state"] == "awaiting-confirmation"
        assert _business_docs(replay.store, business) == before
        assert not replay.store.documents[SESSION_DOC].get("orderId")
        assert all(value not in str(model.call_args_list) for value in _EXACT_TEXT)

        placed = post(confirm).get_json()
        assert (placed["state"], placed["action"]) == ("completed", "order-confirmed")
        order = replay.store.documents[f"{business}/orders/{replay.store.documents[SESSION_DOC]['orderId']}"]
        assert order["subtotalMinor"] == _SERVER_SUBTOTAL and order["deliveryFeeMinor"] == _SERVER_DELIVERY
        assert order["totalAmountMinor"] == _SERVER_SUBTOTAL + _SERVER_DELIVERY
        assert replay.store.documents[f"{business}/productVariants/{_VARIANT_ID}"]["stockAvailable"] == 3
        assert replay.network_attempts == 0 and not replay.domain_attempts


def test_signed_meta_requote_displays_exact_values_and_retains_confirmation_buttons(channel_chat, pilot, monkeypatch):
    channel, store, sent, receive, session = channel_chat
    locale, needle = ("si-Latn", "order eke ganan wenas una") if channel == "whatsapp" else (
        "ta", "கட்டண விவரங்கள் மாறியுள்ளன",
    )
    _app_provider(pilot[0])
    business = _prime(store, session, "pilot", locale)
    before = _business_docs(store, business)
    model = Mock(return_value=None)
    monkeypatch.setattr(ai_service, "request_ai_text", _REAL_REQUEST)
    monkeypatch.setattr(ai_service, "generate_openai_compatible_answer", model)
    monkeypatch.setattr(public_chat_service, "create_public_chat_order", _REAL_WRAPPER)
    monkeypatch.setattr(public_chat_service, "create_order", order_service.create_order)
    monkeypatch.setattr(public_chat_service, "list_customers", lambda *args, **kwargs: [{"id": "buyer-requote"}])
    monkeypatch.setattr(public_chat_service, "session_catalog", lambda *args: {
        "business": {"name": "Fictional shop"}, "products": [_PRODUCT],
    })

    receive("signed-fictional-checkout-requote", "confirm order")
    sent.assert_called_once()
    payload = sent.call_args.kwargs["json"]
    if channel == "whatsapp":
        delivered = payload["interactive"]["body"]["text"]
        action_keys = [button["reply"]["id"] for button in payload["interactive"]["action"]["buttons"]]
    else:
        delivered = payload["message"]["text"]
        action_keys = [reply["payload"] for reply in payload["message"]["quick_replies"]]
    sender, = (item for key, item in store.documents.items()
               if key.startswith(f"{channel}Conversations/") and key.count("/") == 1)
    assert [sender["menu"][key]["text"] for key in action_keys] == ["confirm order", "change order"]
    _assert_local_requote(store, session, delivered, needle)
    assert _business_docs(store, business) == before
    model.assert_not_called()


def test_local_quote_displays_a_known_zero_fee_and_optional_server_courier_without_a_placement_claim():
    from app.services.checkout_requote_text import checkout_requote_text

    text = checkout_requote_text(200001, 0, "ta", courier_name="Fictional Couriers")
    assert "பொருட்கள்: LKR 2,000.01" in text and "டெலிவரி: LKR 0.00" in text
    assert "கூரியர்: Fictional Couriers" in text and "மொத்தம்: LKR 2,000.01" in text
    assert "உறுதிப்படுத்து" in text and "பதிவு செய்யப்பட்டது" not in text
    assert "Courier:" not in checkout_requote_text(200001, 0, "en")


def test_same_fee_courier_requote_does_not_claim_that_amounts_changed():
    from app.services.checkout_requote_text import checkout_requote_text
    text = checkout_requote_text(200001, 6000, "en", courier_name="Fictional New Courier", amounts_changed=False)
    assert "review this delivery option and total" in text.lower()
    assert "amounts changed" not in text and "Fictional New Courier" in text
    assert "LKR 2,000.01" in text and "LKR 2,060.01" in text
    assert "'confirm order'" in text and "placed successfully" not in text
