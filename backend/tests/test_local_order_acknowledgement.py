"""Committed checkout confirmations preserve exact private data outside AI."""

from copy import deepcopy
from unittest.mock import Mock, patch

import httpx
import pytest

from app.core.errors import ApiError
from app.services import ai_service, public_chat_service, whatsapp_service
from app.services import messenger_service
from app.services.local_order_confirmation import placed_order_text
from scripts.replay_lk_storefront import BUSINESS_ID, Replay, SESSION_DOC, SESSION_ID, SESSION_TOKEN
from test_meta_read_only_guards import channel_chat  # noqa: F401 (signed offline fixture)
from test_whatsapp_pilot import pilot  # noqa: F401 (signed offline fixture)


_REAL_REQUEST = ai_service.request_ai_text
_REAL_CHECKOUT = public_chat_service.create_public_chat_order
_REF = "VD-73205"
_ORDER_ID = "committed-fictional-order"
_SUBTOTAL = 9_007_199_254_740_993
_DELIVERY = 72_013
_TOTAL = _SUBTOTAL + _DELIVERY
_COURIER_ID = "fictional-authorized-rate"
_COURIER = {"id": _COURIER_ID, "name": "Fictional Courier", "status": "active", "waybillStart": 1,
            "waybillEnd": 30, "nextWaybillSequence": 1, "firstKgPriceMinor": _DELIVERY,
            "districtFirstKgPricesMinor": {"colombo": _DELIVERY}, "extraKgPriceMinor": 0}
_AMOUNTS = ("LKR 90,071,992,547,409.93", "LKR 720.13", "LKR 90,071,992,548,130.06")
_BANK = {"bankName": "Fictional Willow Bank", "accountName": "Fixture Only Vendor", "accountNumber": "000064337"}
_PERSON = "Fictional Juniper Person"
_PRIVATE_NOTE = "Private Juniper note"
_CART = [{"variantId": "v-exact-fixture", "quantity": 1}]
_PRODUCT = {
    "id": "fixture", "name": "Fictional pouch", "categoryName": "Bags", "description": "A pouch.",
    "sellingPriceMinor": _SUBTOTAL, "weightGrams": 200, "availableStock": 4,
    "variants": [{"id": "v-exact-fixture", "size": "", "sellingPriceMinor": _SUBTOTAL,
                  "availableStock": 4, "weightGrams": 200}],
}
_LANGUAGES = [
    ("en", "was placed successfully", "en"),
    ("si", "සාර්ථකව සටහන් කළා", "si"),
    ("si-Latn", "order eka hariyata place una", "si"),
    ("ta", "பதிவு செய்யப்பட்டது", "ta"),
]


def _draft(method, *, explicit=False):
    return {
        "name": _PERSON, "phoneNumber": "0700000123", "deliveryNote": _PRIVATE_NOTE,
        "address": {"line1": "42 Fictional Lane", "city": "Colombo", "district": "Colombo"},
        "paymentMethod": method,
        "confirmedAmounts": {"subtotalMinor": _SUBTOTAL, "deliveryFeeMinor": _DELIVERY, "courierId": _COURIER_ID},
        "explicitConfirmationRequired": explicit,
    }


def _fake_commit(*, fail=None):
    def commit(database, business_id, _actor, payload, **validated):
        if fail is not None:
            raise fail
        method = payload["paymentMethod"]
        pending = method in {"deposit", "paid"}
        order = {
            "id": _ORDER_ID, "orderNumber": _REF, "fulfilmentStatus": "needs-confirmation",
            "subtotalMinor": _SUBTOTAL, "deliveryFeeMinor": _DELIVERY, "totalAmountMinor": _TOTAL,
            "balanceAmountMinor": _TOTAL, "paidAmountMinor": 0, "itemCount": 1,
            "paymentMethod": method, "paymentPending": pending,
            "paymentStatus": "pending-payment" if pending else "unpaid",
            "customerSnapshot": {"name": _PERSON}, "deliveryAddress": payload["deliveryAddress"],
            "privateNote": _PRIVATE_NOTE,
            "items": [{"name": _PRODUCT["name"], "quantity": 1, "variantId": _CART[0]["variantId"],
                       "unitPriceMinor": _SUBTOTAL, "lineTotalMinor": _SUBTOTAL}],
        }
        assert validated["confirmed_amounts"] == _draft(method)["confirmedAmounts"]
        assert payload["items"] == _CART and payload["courierId"] == _COURIER_ID
        database.collection("businesses").document(business_id).collection("orders").document(_ORDER_ID).set(order)
        return order

    return Mock(side_effect=commit)


def _enable_provider(application):
    application.config.update(AI_PROVIDER="groq", AI_API_KEY="fixture-only", AI_MODEL="fixture-only",
                              AI_FAST_MODEL="fixture-only")


def _prime_web(replay, locale="ta", method="cod", *, explicit=False):
    case = {"id": "checkout-help-before-confirm", "fixture": "synthetic", "locale": "en",
            "question": "How do I place an order?", "intent": "checkout_help",
            "expect": {"outcome": "supported", "facts": [], "mutation": "none"}}
    fixture = {"business": {"name": "Fictional shop", "bankDetails": _BANK}, "products": [_PRODUCT], "couriers": [_COURIER],
               "sessionState": "awaiting-confirmation", "cart": _CART, "customerDraft": _draft(method, explicit=explicit)}
    assert replay.case(case, fixture)["http"] == 200
    replay.store.put(SESSION_DOC, {**replay.store.documents[SESSION_DOC], "replyLocale": locale,
                                  "language": "si" if locale == "si-Latn" else locale})


def _checkout_post(replay, command="confirm order", token=SESSION_TOKEN):
    return replay.client.post(f"/api/v1/public/chat/sessions/{SESSION_ID}/messages",
                              headers={"X-Chat-Session-Token": token}, json={"message": command})


def _stored_messages(store, session):
    return [row for path, row in store.documents.items() if path.startswith(f"{session}/messages/")]


@pytest.mark.parametrize(("locale", "needle", "language"), _LANGUAGES)
def test_real_web_confirmation_uses_committed_minor_units_and_keeps_private_data_out_of_ai(locale, needle, language):
    commit, provider = _fake_commit(), Mock(return_value=None)
    with (
        Replay() as replay,
        patch.object(public_chat_service, "create_public_chat_order", _REAL_CHECKOUT),
        patch.object(public_chat_service, "create_order", commit),
        patch.object(public_chat_service, "list_customers", return_value=[{"id": "fixture-buyer"}]),
        patch.object(ai_service, "request_ai_text", _REAL_REQUEST),
        patch.object(ai_service, "generate_openai_compatible_answer", provider),
    ):
        _enable_provider(replay.app)
        _prime_web(replay, locale, method="paid" if locale=="ta" else "cod", explicit=True)
        provider.reset_mock()
        first = _checkout_post(replay)
        assert first.status_code == 200 and first.headers["Cache-Control"] == "no-store"
        reply = first.get_json()
        assert reply["action"] == "order-confirmed" and reply["state"] == "completed" and reply["language"] == language
        assert reply["suggestions"] == ["order-status", "another-order", "cancel-order"]
        assert all(value in reply["message"] for value in (needle, _REF, *_AMOUNTS))
        assert all(value not in reply["message"] for value in (_PERSON, _PRIVATE_NOTE, _BANK["accountNumber"]))
        assert not reply["cart"]
        assert bool(reply["order"].get("paymentRequest")) == (locale=="ta")
        assert reply["order"]["totalAmountMinor"] == _TOTAL
        assert replay.store.documents[f"businesses/{BUSINESS_ID}/orders/{_ORDER_ID}"]["id"] == _ORDER_ID
        transcript = _stored_messages(replay.store, SESSION_DOC)
        assert any(row["role"] == "customer" and row["message"] == "confirm order" for row in transcript)
        assert any(row.get("metadata", {}).get("action") == "order-confirmed" and row["message"] == reply["message"]
                   for row in transcript)
        assert not replay.store.documents[SESSION_DOC].get("recentTurns")
        assert replay.network_attempts == 0 and not replay.domain_attempts
        provider.assert_not_called()
        commit.assert_called_once()


def test_quote_change_or_unapproved_confirmation_does_not_claim_placement_or_create_an_order():
    error = ApiError("checkout_quote_changed", "The quote changed", 409, {
        "subtotalMinor": _SUBTOTAL, "deliveryFeeMinor": _DELIVERY + 1,
        "courierId": _COURIER_ID, "courierName": _COURIER["name"],
        "unitPricesMinor": {_CART[0]["variantId"]: _SUBTOTAL},
    })
    commit, provider = _fake_commit(fail=error), Mock(return_value=None)
    with (
        Replay() as replay,
        patch.object(public_chat_service, "create_public_chat_order", _REAL_CHECKOUT),
        patch.object(public_chat_service, "create_order", commit),
        patch.object(public_chat_service, "list_customers", return_value=[{"id": "fixture-buyer"}]),
        patch.object(ai_service, "request_ai_text", _REAL_REQUEST),
        patch.object(ai_service, "generate_openai_compatible_answer", provider),
    ):
        _enable_provider(replay.app)
        _prime_web(replay, explicit=True)
        denied = _checkout_post(replay, token="other-fictional-token")
        assert denied.status_code == 401 and _REF not in denied.get_data(as_text=True)
        assert _checkout_post(replay, command="yes").get_json()["state"] == "awaiting-confirmation"
        commit.assert_not_called()
        provider.reset_mock()
        repriced = _checkout_post(replay).get_json()
        assert (repriced["action"], repriced["state"]) == ("confirm-order", "awaiting-confirmation")
        assert repriced["suggestions"] == ["confirm-order", "change-order"]
        assert "LKR 720.14" in repriced["message"] and _REF not in repriced["message"]
        assert not replay.store.documents[SESSION_DOC].get("orderId")
        assert f"businesses/{BUSINESS_ID}/orders/{_ORDER_ID}" not in replay.store.documents
        assert not any(row.get("metadata", {}).get("action") == "order-confirmed"
                       for row in _stored_messages(replay.store, SESSION_DOC))
        provider.assert_not_called()


@pytest.mark.parametrize("method", ["cod", "deposit", "paid"])
def test_signed_checkout_keeps_receipt_and_private_payment_controls_without_model(channel_chat, pilot, monkeypatch,
                                                                                   method):
    channel, store, sent, receive, path = channel_chat
    app, *_ = pilot
    _enable_provider(app)
    store.put("businesses/pilot", {**store.documents["businesses/pilot"], "bankDetails": _BANK})
    store.put(f"businesses/pilot/couriers/{_COURIER_ID}", _COURIER)
    store.put(path, {**store.documents[path], "state": "awaiting-confirmation", "status": "active",
                     "replyLocale": "si-Latn", "language": "si", "cart": _CART, "customerDraft": _draft(method)})
    monkeypatch.setattr(public_chat_service, "session_catalog", lambda *_: {
        "business": {"name": "Fictional shop"}, "products": [_PRODUCT],
    })
    monkeypatch.setattr(public_chat_service, "list_customers", lambda *a, **k: [{"id": "fixture-buyer"}])
    monkeypatch.setattr(public_chat_service, "create_public_chat_order", _REAL_CHECKOUT)
    commit, provider = _fake_commit(), Mock(return_value=None)
    monkeypatch.setattr(public_chat_service, "create_order", commit)
    monkeypatch.setattr(ai_service, "request_ai_text", _REAL_REQUEST)
    monkeypatch.setattr(ai_service, "generate_openai_compatible_answer", provider)
    renderer = Mock(return_value=b"fictional-png-data")
    monkeypatch.setattr(whatsapp_service, "render_order_receipt", renderer)
    monkeypatch.setattr(messenger_service, "render_order_receipt", renderer)
    sent.return_value = httpx.Response(200, json={"id": "fixture-media"}, request=httpx.Request("POST", "https://example.test"))

    receive("signed-fixture-checkout", "confirm order")
    payload = sent.call_args_list[0].kwargs["json"]
    delivered = (payload.get("text", {}).get("body") or payload.get("interactive", {}).get("body", {}).get("text")
                 if channel == "whatsapp" else payload["message"]["text"])
    assert all(value in delivered for value in ("order eka hariyata place una", _REF, *_AMOUNTS))
    assert not any(value in delivered for value in (_BANK["accountNumber"], _PERSON, _PRIVATE_NOTE))
    assert ("/payment#" in delivered) == (method != "cod")
    renderer.assert_called_once()
    receipt = renderer.call_args.args[0]
    assert (receipt["subtotalMinor"], receipt["deliveryFeeMinor"], receipt["totalAmountMinor"]) == (
        _SUBTOTAL, _DELIVERY, _TOTAL,
    )
    assert receipt["orderNumber"] == _REF and receipt["method"] == method
    assert not any(value in repr(receipt) for value in (_BANK["accountNumber"], _PERSON, _PRIVATE_NOTE))
    assert store.documents[path]["state"] == "completed" and store.documents[path]["orderId"] == _ORDER_ID
    assert not store.documents[path].get("recentTurns")
    assert any(row["role"] == "customer" and row["message"] == "confirm order" for row in _stored_messages(store, path))
    assert any(row.get("metadata", {}).get("action") == "order-confirmed"
               for row in _stored_messages(store, path))
    provider.assert_not_called()
    commit.assert_called_once()


def test_missing_or_invalid_minor_fields_are_never_guessed_or_coerced():
    assert placed_order_text({"orderNumber": _REF, "subtotalMinor": True,
                              "deliveryFeeMinor": "721", "totalAmountMinor": -1}, "en") == (
        f"Your order {_REF} was placed successfully."
    )
    assert "LKR 0.00" in placed_order_text({"orderNumber": _REF, "deliveryFeeMinor": 0}, "en")
