"""The authorized edit and merge flows never send order summaries to a model."""

from copy import deepcopy
from unittest.mock import Mock, patch

import pytest

from app.services import ai_service, public_chat_service
from app.services.private_order_change_reply import order_change_text
from scripts.replay_lk_storefront import Replay, SESSION_DOC, SESSION_ID, SESSION_TOKEN
from test_browsing_handoff_consent import _delivered_text
from test_meta_read_only_guards import channel_chat  # noqa: F401
from test_whatsapp_pilot import pilot  # noqa: F401


_REAL_REQUEST = ai_service.request_ai_text
_PERSON = "Fictional Juniper Person"
_ADDRESS = "Fictional Juniper Lane"
_WAYBILL = "FIC-MAPLE-Q24"
_ORDER_ID = "owned-edit"
_ORDER_NUMBER = "VD-74812"
_ORDER = {
    "id": _ORDER_ID, "orderNumber": _ORDER_NUMBER, "fulfilmentStatus": "needs-confirmation",
    "itemCount": 2, "totalAmountMinor": 945025, "waybillNumber": _WAYBILL,
    "courierSnapshot": {"name": "Fictional Courier", "averageDeliveryDays": 3},
    "customerSnapshot": {"name": _PERSON}, "deliveryAddress": {"line1": _ADDRESS},
}
_UPDATED = {**_ORDER, "itemCount": 3, "totalAmountMinor": 1025025}
_PRODUCT = {
    "id": "pouch", "name": "Willow pouch", "categoryName": "Bags", "description": "A zipper.",
    "sellingPriceMinor": 80000, "availableStock": 5, "weightGrams": 200,
    "variants": [{"id": "v-pouch", "size": "Green", "sellingPriceMinor": 80000,
                  "availableStock": 5, "weightGrams": 200}],
}
_CART = [{"variantId": "v-pouch", "quantity": 1}]


def _enable_provider(application):
    application.config.update(AI_PROVIDER="groq", AI_API_KEY="fictional-only", AI_MODEL="fixture-only",
                              AI_FAST_MODEL="fixture-only")


def _initial_web(replay):
    fixture = {"business": {"name": "Fictional shop"}, "products": [_PRODUCT],
               "sessionState": "completed", "sessionLanguage": "ta", "orderId": _ORDER_ID,
               "orders": {_ORDER_ID: _ORDER}}
    case = {"id": "start", "fixture": "synthetic", "question": "What's my remaining balance?",
            "locale": "en", "intent": "order_payment_read",
            "expect": {"outcome": "order_read_only", "facts": [], "mutation": "none"}}
    assert replay.case(case, fixture)["http"] == 200


def _set_flow(store, session_path, state, *, locale="ta"):
    active = state in {"browsing", "choosing-order-merge"}
    existing = store.documents[session_path]
    store.put(session_path, {**existing, "state": state, "status": "active" if active else "completed",
                            "language": locale, "replyLocale": locale, "orderId": _ORDER_ID,
                            "orderIds": [_ORDER_ID], "cart": _CART if active else [], "recentTurns": []})


def _post(replay, text):
    response = replay.client.post(f"/api/v1/public/chat/sessions/{SESSION_ID}/messages",
                                headers={"X-Chat-Session-Token": SESSION_TOKEN}, json={"message": text})
    assert response.status_code == 200 and response.headers["Cache-Control"] == "no-store", response.get_json()
    return response.get_json()


def _messages(store, session_path):
    return [entry["message"] for name, entry in store.documents.items() if name.startswith(f"{session_path}/messages/")]


def _assert_private_authorized_result(reply, store, session_path, original, provider):
    assert _PERSON not in reply and _ADDRESS not in reply
    assert original in _messages(store, session_path) and reply in _messages(store, session_path)
    recent = repr(store.documents[session_path].get("recentTurns"))
    recorded = repr(provider.call_args_list)
    assert not any(marker in recent or marker in recorded for marker in (_ORDER_NUMBER, _WAYBILL, _PERSON, _ADDRESS))


_FLOWS = [
    ("browsing", "that is everything", "choose-order-merge", "choosing-order-merge", False),
    ("choosing-order-merge", "add to my order", "show-order-info", "completed", True),
    ("editing-order", "done", "show-order-info", "completed", False),
]


@pytest.mark.parametrize(("state", "message", "action", "next_state", "merges"), _FLOWS)
def test_web_order_offer_and_success_remain_local_without_disrupting_order_choice(state, message, action,
                                                                                 next_state, merges):
    provider, merge = Mock(return_value=None), Mock(return_value=_UPDATED)
    with Replay() as replay, patch.object(ai_service, "request_ai_text", _REAL_REQUEST), \
            patch.object(ai_service, "generate_openai_compatible_answer", provider), \
            patch.object(public_chat_service, "add_items_to_order", merge):
        _enable_provider(replay.app)
        _initial_web(replay)
        _set_flow(replay.store, SESSION_DOC, state)
        provider.reset_mock()
        reply = _post(replay, message)
        assert (reply["action"], reply["state"]) == (action, next_state)
        assert reply["language"] == "ta" and "ஆர்டர்" in reply["message"]
        assert _ORDER_NUMBER in reply["message"]
        if merges:
            merge.assert_called_once()
            assert merge.call_args.args[2] == _ORDER_ID and merge.call_args.args[-1] == _CART
            assert reply["cart"] == [] and "LKR 10,250.25" in reply["message"]
        else:
            merge.assert_not_called()
        if state != "browsing":
            assert _WAYBILL in reply["message"]
            provider.assert_not_called()
        _assert_private_authorized_result(reply["message"], replay.store, SESSION_DOC, message, provider)
        assert not replay.network_attempts and not replay.domain_attempts


@pytest.mark.parametrize("state,message", [
    ("editing-order", f"Please change the address to {_ADDRESS}."),
    ("choosing-order-merge", f"Add to my order please; my name is {_PERSON}."),
    ("editing-address", _ADDRESS),
])
def test_keeps_volunteered_person_details_out_of_model_and_memory_without_losing_transcript(state, message):
    provider, merge, update = Mock(return_value=None), Mock(return_value=_UPDATED), Mock()
    with Replay() as replay, patch.object(ai_service, "request_ai_text", _REAL_REQUEST), \
            patch.object(ai_service, "generate_openai_compatible_answer", provider), \
            patch.object(public_chat_service, "add_items_to_order", merge), \
            patch.object(public_chat_service, "update_order", update):
        _enable_provider(replay.app)
        _initial_web(replay)
        _set_flow(replay.store, SESSION_DOC, state, locale="en")
        provider.reset_mock()
        body = _post(replay, message)
        allowed_update = state == "editing-address"
        assert update.call_count == int(allowed_update)
        assert merge.call_count == int(state == "choosing-order-merge")
        if allowed_update:
            assert update.call_args.args[2] == _ORDER_ID
            assert update.call_args.args[-1]["deliveryAddress"]["line1"] == _ADDRESS
        provider.assert_not_called()
        _assert_private_authorized_result(body["message"], replay.store, SESSION_DOC, message, provider)


@pytest.mark.parametrize(("state", "message", "action", "next_state", "merges"), _FLOWS)
def test_signed_meta_order_offer_and_success_do_not_save_private_summary_for_model(channel_chat, pilot, monkeypatch,
                                                                                     state, message, action,
                                                                                     next_state, merges):
    channel, store, sent, receive, session_path = channel_chat
    application, *_ = pilot
    _enable_provider(application)
    _set_flow(store, session_path, state)
    store.put(f"businesses/pilot/orders/{_ORDER_ID}", deepcopy(_ORDER))
    monkeypatch.setattr(public_chat_service, "session_catalog", lambda *_: {
        "business": {"name": "Fictional shop"}, "products": [_PRODUCT],
    })
    provider, merge = Mock(return_value=None), Mock(return_value=_UPDATED)
    monkeypatch.setattr(ai_service, "request_ai_text", _REAL_REQUEST)
    monkeypatch.setattr(ai_service, "generate_openai_compatible_answer", provider)
    monkeypatch.setattr(public_chat_service, "add_items_to_order", merge)
    receive("synthetic-order-edit-merge", message)
    body = _delivered_text(sent, channel)
    assert "ஆர்டர்" in body and _ORDER_NUMBER in body
    assert store.documents[session_path]["state"] == next_state
    assert merge.call_count == int(merges)
    if state != "browsing":
        provider.assert_not_called()
    _assert_private_authorized_result(body, store, session_path, message, provider)


@pytest.mark.parametrize("locale,token", [
    ("en", "Items added"), ("si", "භාණ්ඩ එකතු කළා"), ("si-Latn", "items add kala"), ("ta", "பொருட்கள் சேர்க்கப்பட்டன"),
])
def test_typed_success_can_render_exact_saved_fields_without_a_live_eta(locale, token):
    result = order_change_text("merged", _UPDATED, locale)
    assert all(value in result for value in (token, _ORDER_NUMBER, _WAYBILL, "LKR 10,250.25"))
    assert all(value not in result for value in (_PERSON, _ADDRESS, "3 working days"))


def test_blocked_order_edit_keeps_public_seller_contact_local_without_promising_a_callback():
    provider = Mock(return_value=None)
    phone = "077 123 4567"
    with Replay() as replay, patch.object(ai_service, "request_ai_text", _REAL_REQUEST), \
            patch.object(ai_service, "generate_openai_compatible_answer", provider):
        _enable_provider(replay.app)
        _initial_web(replay)
        _set_flow(replay.store, SESSION_DOC, "editing-order", locale="en")
        replay.fixture["business"]["phone"] = phone
        order_file = next(key for key in replay.store.documents if key.endswith(f"/orders/{_ORDER_ID}"))
        replay.store.put(order_file, {**_ORDER, "fulfilmentStatus": "confirmed"})
        reply = _post(replay, "done")
        assert reply["state"] == "completed" and reply["action"] == "show-order-info"
        assert phone in reply["message"] and "will contact" not in reply["message"]
        provider.assert_not_called()
        assert phone not in repr(replay.store.documents[SESSION_DOC].get("recentTurns"))
