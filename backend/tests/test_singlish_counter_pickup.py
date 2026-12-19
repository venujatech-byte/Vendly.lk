"""Exercise actual public-chat routing for counter pickup, not a booking."""

from copy import deepcopy
from unittest.mock import Mock

import pytest

from app.services import public_chat_service as service
from app.services.shop_pickup_feasibility import pickup_request_kind
from test_pickup_feasibility_gate import ask
from test_private_bank_replies import BUSINESS, PATH, bank_app


PICKUP = "Pickup at the Dehiwala service counter Fridays 14:20–16:10, only after the seller confirms by message."


def no_outbound(monkeypatch):
    traps = {}
    for name in ("delivery_quote", "latest_order_for_session", "notify_seller_attention", "update_order"):
        traps[name] = Mock(side_effect=AssertionError(f"Pickup must not call {name}"))
        monkeypatch.setattr(service, name, traps[name])
    return traps


@pytest.mark.parametrize(("question", "locale"), [
    ("dehiwala counter eken Friday ganna puluwan da? Enna kalin shop eka confirm karanna ona da?", "si"),
    ("Shop eke counter eken me item eka ganna puluwanda? Reserve karanna epa.", "si"),
    ("Can I collect the item at the shop counter on Friday instead of paying the courier fee?", "en"),
    ("කඩේ කවුන්ටරයෙන් ගන්න පුළුවන්ද? එන්න කලින් කඩෙන් තහවුරු කරගන්න ඕනෙද?", "si"),
    ("கடைக்கு வந்து இந்தப் பொருளை நேரில் வாங்கிக்கொள்ளலாமா? கிளம்பும் முன் கடை உறுதி செய்ய வேண்டுமா?", "ta"),
])
def test_explicit_pickup_quotes_exact_public_terms_and_preserves_workflow(
    bank_app, monkeypatch, question, locale,
):
    client, store, business, provider, place_order = bank_app
    business["storefrontPolicyAnswers"] = {
        "openingHours": PICKUP,
        "paymentMethods": "Counter purchases can be paid in cash.",
        "returns": "Cash refunds at the counter are issued only after the seller verifies the original cash payment.",
    }
    cart = [{"variantId": "v-buds", "quantity": 2}]
    draft = {"address": {"line1": "Fictional private lane", "district": "Galle"}, "deliveryQuestion": "time"}
    state = {"state": "quoting-district", "cart": cart, "customerDraft": draft}
    store.put(PATH, {**store.documents[PATH], **deepcopy(state)})
    traps = no_outbound(monkeypatch)

    response = ask(client, question, cart=[])
    assert response.status_code == 200 and response.headers["Cache-Control"] == "no-store"
    data = response.get_json()
    assert data["action"] == "show-store-location" and data["language"] == locale
    assert data["message"].endswith(PICKUP) and data["readOnlyMenu"] is True
    assert "refunded" not in data["message"] and "paid in cash" not in data["message"]
    assert "Fictional private lane" not in response.get_data(as_text=True)
    assert not {"offerSeller", "address", "cart", "customerDraft", "order"} & data.keys()
    assert data["state"] == "quoting-district"
    assert all(store.documents[PATH][name] == value for name, value in state.items())
    assert not store.documents[PATH].get("recentTurns")
    provider.assert_not_called()
    place_order.assert_not_called()
    for trap in traps.values():
        trap.assert_not_called()


def test_hours_address_and_unrelated_counter_cash_do_not_establish_pickup(bank_app, monkeypatch):
    client, store, business, provider, place_order = bank_app
    business["storeLocation"] = {
        "isOnlineOnly": False, "addressLine": "77 Fictional Public Street", "openingHours": "07:20–18:55",
    }
    business["storefrontPolicyAnswers"] = {
        "openingHours": "The showroom is open 07:20–18:55 on Fridays.",
        "paymentMethods": "Counter purchases can be paid in cash.",
    }
    no_outbound(monkeypatch)
    data = ask(client, "Negombo counter eken next Friday meka ganna puluwanda?").get_json()
    assert data["action"] == "show-store-location"
    assert data["message"] == "Awilla ganna puluwanda kiyala confirm karala na. Yanna kalin shop eken ahanna."
    assert not store.documents[PATH].get("recentTurns")
    provider.assert_not_called()
    place_order.assert_not_called()


def test_published_different_counter_does_not_confirm_buyers_suggested_address_or_time(bank_app, monkeypatch):
    client, _, business, provider, place_order = bank_app
    business["storefrontPolicyAnswers"] = {"openingHours": PICKUP}
    no_outbound(monkeypatch)
    data = ask(client, "Peliyagoda counter eken Saturday hawasa ganna puluwanda?").get_json()
    assert data["message"] == f"Pickup gana shop eken dala thiyenne: {PICKUP}"
    assert "Peliyagoda" not in data["message"] and "Saturday" not in data["message"]
    provider.assert_not_called()
    place_order.assert_not_called()


def test_courier_charge_question_in_separate_clause_keeps_district_route(bank_app):
    client, store, business, _, place_order = bank_app
    business["storefrontPolicyAnswers"] = {"openingHours": PICKUP}
    question = "Dehiwala counter eken Friday ganna puluwanda? What is the courier fee?"
    assert pickup_request_kind(question) is None
    data = ask(client, question).get_json()
    assert data["action"] == "collect-quote-district" and data["state"] == "quoting-district"
    assert data["message"] != PICKUP and PICKUP not in data["message"]
    assert store.documents[PATH]["state"] == "quoting-district"
    place_order.assert_not_called()


@pytest.mark.parametrize("question", [
    "Counter eken Friday ganna puluwanda?",  # No shop or named collection point.
    "Dehiwala counter eken ganna puluwanda?",  # No item/day or explicit shop/pickup.
    "Courier eke counter eken Friday ganna puluwanda?",
    "Bank counter eken heta ganna puluwanda?",
    "Counter eken refund eka ganna puluwanda?",
    "Dehiwala counter eken Friday ganna puluwanda? Refund eka cash walin da?",
    "Dehiwala counter eken Friday ganna puluwanda? OTP eka verify karanna ona da?",
    "Mage order eka Dehiwala counter eken Friday ganna puluwanda? Change order.",
    "කුරියර් එක ගෙදරට ආවම මුදල් අය කරනවද?",
    "கூரியர் வீட்டுக்கு வந்ததும் பணம் கொடுக்கலாமா?",
])
def test_counter_with_payment_refund_or_verification_is_not_new_pickup_intent(question):
    assert pickup_request_kind(question) is None


def test_customer_refund_uses_typed_terms_without_any_pickup_or_refund_action(bank_app, monkeypatch):
    client, _, business, provider, place_order = bank_app
    terms = "Cash refunds at the counter are issued only after the seller verifies the original cash payment."
    business["storefrontPolicyAnswers"] = {"openingHours": PICKUP, "returns": terms}
    no_outbound(monkeypatch)
    question = "Dehiwala counter eken Friday ganna puluwanda? Does a cash refund require proof of the original payment?"
    data = ask(client, question).get_json()
    assert data["action"] == "conversation" and data["state"] == "browsing"
    assert "original cash purchase eka confirm karanna one" in data["message"]
    assert PICKUP not in data["message"]
    provider.assert_not_called()
    place_order.assert_not_called()


def test_explicit_third_party_verification_keeps_private_order_refusal(bank_app, monkeypatch):
    client, _, business, provider, place_order = bank_app
    business["storefrontPolicyAnswers"] = {"openingHours": PICKUP}
    no_outbound(monkeypatch)
    question = "Dehiwala counter eken Friday ganna puluwanda? Can you show the buyer's address on someone else's order?"
    data = ask(client, question).get_json()
    assert data["action"] == "conversation" and data["state"] == "browsing"
    assert "Wena kenekge order eka" in data["message"] and PICKUP not in data["message"]
    provider.assert_not_called()
    place_order.assert_not_called()


def test_pickup_counter_does_not_capture_open_linked_order_status(bank_app, monkeypatch):
    client, store, business, provider, place_order = bank_app
    business["storefrontPolicyAnswers"] = {"openingHours": PICKUP}
    order_id = "fictional-linked-pickup-test"
    store.put(PATH, {**store.documents[PATH], "orderId": order_id, "orderIds": [order_id],
                     "state": "completed", "status": "completed"})
    store.put(f"businesses/{BUSINESS}/orders/{order_id}", {
        "orderNumber": "VD-27012", "fulfilmentStatus": "packed", "totalAmountMinor": 305_200,
    })
    no_outbound(monkeypatch)
    question = "Dehiwala counter eken Friday ganna puluwanda? Has my order been packed?"
    data = ask(client, question).get_json()
    assert data["action"] == "show-order-info" and data["state"] == "completed"
    assert "VD-27012" in data["message"] and "has been packed" in data["message"]
    assert PICKUP not in data["message"]
    provider.assert_not_called()
    place_order.assert_not_called()


def test_unlinked_reference_keeps_verification_without_revealing_order_or_pickup(bank_app, monkeypatch):
    client, store, business, provider, place_order = bank_app
    business["storefrontPolicyAnswers"] = {"openingHours": PICKUP}
    store.put(f"businesses/{BUSINESS}/orders/fictional-unlinked", {
        "orderNumber": "VD-27041", "fulfilmentStatus": "packed", "totalAmountMinor": 305_200,
        "deliveryAddress": {"line1": "FICTIONAL OTHER BUYER LANE"},
    })
    no_outbound(monkeypatch)
    question = "Dehiwala counter eken Friday ganna puluwanda? VD-27041? Reply in English."
    data = ask(client, question).get_json()
    assert data["action"] == "collect-order-phone" and data["state"] == "verifying-order"
    assert "mobile" in data["message"] and PICKUP not in data["message"]
    assert "FICTIONAL OTHER BUYER LANE" not in data["message"] and "LKR" not in data["message"]
    assert store.documents[PATH]["pendingOrderNumber"] == "VD-27041"
    assert not store.documents[PATH].get("orderId")
    provider.assert_not_called()
    place_order.assert_not_called()


def test_explicit_order_change_keeps_existing_edit_menu_without_mutating_order(bank_app, monkeypatch):
    client, store, business, _, place_order = bank_app
    business["storefrontPolicyAnswers"] = {"openingHours": PICKUP}
    order_id = "fictional-change-pickup-test"
    order_path = f"businesses/{BUSINESS}/orders/{order_id}"
    saved_order = {"orderNumber": "VD-27086", "fulfilmentStatus": "needs-confirmation"}
    store.put(order_path, saved_order)
    store.put(PATH, {**store.documents[PATH], "orderId": order_id, "orderIds": [order_id],
                     "state": "completed", "status": "completed"})
    for name in ("update_order", "notify_seller_attention"):
        monkeypatch.setattr(service, name, Mock(side_effect=AssertionError(name)))
    question = "Change order. Dehiwala counter eken Friday ganna puluwanda?"
    data = ask(client, question).get_json()
    assert data["action"] == "edit-order" and data["state"] == "editing-order"
    assert "Which detail should I change?" in data["message"] and PICKUP not in data["message"]
    assert store.documents[order_path] == saved_order
    place_order.assert_not_called()
