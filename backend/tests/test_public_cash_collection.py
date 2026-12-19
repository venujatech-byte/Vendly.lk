"""Grounded seller payment rules through real public-chat Flask requests."""

from copy import deepcopy
from unittest.mock import Mock

import pytest

from app.services import public_chat_service as service
from app.services.public_cash_collection import pre_order_cash_collection_topics
from test_meta_read_only_guards import _reply_text, channel_chat
from test_pickup_feasibility_gate import ask
from test_private_bank_replies import BUSINESS, PATH, bank_app
from test_whatsapp_pilot import pilot


_DOOR = "Cash on delivery is limited to Galle city."
_CONDITION = "Only after the seller confirms the order."
_COUNTER = "At the counter we take cash."
_PICKUP = "Pickup at the Mahara counter on Tuesdays after written confirmation."
_OTHER_BUSINESS = "Cash on delivery is available in Kandy and Matale."
_REAL_SESSION_CATALOG = service.session_catalog


def no_effects(monkeypatch):
    traps = {}
    for name in ("delivery_quote", "latest_order_for_session", "notify_seller_attention",
                 "create_order", "update_order", "update_order_status"):
        traps[name] = Mock(side_effect=AssertionError(f"A public payment read must not call {name}"))
        monkeypatch.setattr(service, name, traps[name])
    return traps


@pytest.mark.parametrize("question", [
    "කවුන්ටරයට නෙවෙයි. කුරියර් එක ගෙදරට ආවම සල්ලි අය කරනවද? මාතරටත් ඒක පුළුවන්ද?",
    "නිවසට ගෙනාවම courier එක මුදල් අය කරනවාද",
])
def test_sinhala_doorstep_uses_only_published_cod_and_complete_condition(bank_app, monkeypatch, question):
    client, store, business, provider, _ = bank_app
    business["storefrontPolicyAnswers"] = {
        "paymentMethods": f"{_DOOR} {_CONDITION} {_COUNTER}",
        "openingHours": _PICKUP, "deliveryTime": "A delivery can take two days.",
    }
    business["storefrontFaq"] = _OTHER_BUSINESS
    store.put("businesses/fictional-other-place", {"storefrontPolicyAnswers": {"paymentMethods": _OTHER_BUSINESS}})
    state = {"state": "quoting-district", "cart": [{"variantId": "v-buds", "quantity": 2}],
             "customerDraft": {"address": {"line1": "FICTIONAL GUEST LANE", "district": "Matara"}},
             "replyLocale": "en"}
    store.put(PATH, {**store.documents[PATH], **deepcopy(state)})
    traps = no_effects(monkeypatch)

    reply = ask(client, question, cart=[]).get_json()
    assert (reply["action"], reply["state"], reply["language"]) == ("conversation", "quoting-district", "si")
    assert reply["readOnlyMenu"] is True and reply["message"].endswith(f"{_DOOR} {_CONDITION}")
    assert not any(value in reply["message"] for value in (_COUNTER, _PICKUP, _OTHER_BUSINESS, "FICTIONAL GUEST LANE", "LKR"))
    assert not {"order", "customerDraft", "cart", "offerSeller"} & reply.keys()
    assert all(store.documents[PATH][k] == v for k, v in state.items())
    assert not store.documents[PATH].get("recentTurns")
    provider.assert_not_called()
    for trap in traps.values():
        trap.assert_not_called()


@pytest.mark.parametrize(("question", "comparison", "locale"), [
    ("Can I pay in cash at your shop counter?", False, "en"),
    ("At the counter, do you take cash?", False, "en"),
    ("If I come in person and pay at the counter, is cash accepted or is cash only for delivery?", True, "en"),
    ("Could we pay cash at the store counter? Reply in Tamil.", False, "ta"),
    ("Do you accept cash at your seller’s counter? Reply in Singlish.", False, "si"),
])
def test_english_counter_question_does_not_conflate_cashier_and_courier(
    bank_app, monkeypatch, question, comparison, locale,
):
    client, store, business, provider, _ = bank_app
    business["storefrontPolicyAnswers"] = {"paymentMethods": f"{_COUNTER} {_DOOR}", "openingHours": _PICKUP}
    no_effects(monkeypatch)
    reply = ask(client, question).get_json()
    assert (reply["action"], reply["state"], reply["language"]) == ("conversation", "browsing", locale)
    assert reply["readOnlyMenu"] is True and _COUNTER in reply["message"]
    assert (_DOOR in reply["message"]) == comparison and _PICKUP not in reply["message"]
    assert not store.documents[PATH].get("recentTurns") and not store.documents[PATH].get("orderId")
    provider.assert_not_called()


@pytest.mark.parametrize(("question", "published", "phrase", "forbidden"), [
    ("Can I pay in cash at your shop counter?", _DOOR, "hasn’t published whether it takes cash at its counter", _DOOR),
    ("කුරියර් එක නිවසට ගෙනාවම මුදල් අය කරනවද?", _COUNTER, "බඩු ලැබුණාම මුදල් ගෙවන්න පුළුවන්ද", _COUNTER),
    ("Can I pay in cash at your shop counter?", "At the counter we take cash. Account number: 2839017.", "hasn’t published", _COUNTER),
    ("කුරියර් එක ගෙදරට ආවම මුදල් අය කරනවද?", f"{_DOOR} Only if you open https://example.test.", "සඳහන් කරලා නැහැ", _DOOR),
])
def test_another_payment_policy_or_unsafe_condition_is_not_evidence(bank_app, monkeypatch, question, published, phrase, forbidden):
    client, _, business, provider, _ = bank_app
    business["storefrontPolicyAnswers"] = {"paymentMethods": published}
    business["storefrontFaq"] = f"{_COUNTER} {_DOOR}"
    no_effects(monkeypatch)
    reply = ask(client, question).get_json()
    assert reply["action"] == "conversation" and reply["readOnlyMenu"] is True
    assert phrase in reply["message"] and forbidden not in reply["message"]
    assert all(value not in reply["message"] for value in ("2839017", "https", "LKR"))
    provider.assert_not_called()


def test_same_exact_cash_comparison_can_quote_one_scope_and_mark_other_unknown(bank_app, monkeypatch):
    client, _, business, provider, _ = bank_app
    business["storefrontPolicyAnswers"] = {"paymentMethods": _COUNTER}
    no_effects(monkeypatch)
    reply = ask(client, "If I come in person and pay at the counter, is cash accepted or is cash only for courier orders?").get_json()
    assert _COUNTER in reply["message"] and "hasn’t published whether it offers cash on delivery" in reply["message"]
    provider.assert_not_called()


def test_cash_question_with_a_separate_fee_keeps_the_existing_district_quote_route(bank_app):
    client, store, business, _, order = bank_app
    business["storefrontPolicyAnswers"] = {"paymentMethods": _COUNTER}
    reply = ask(client, "Can I pay cash at the counter? What is the courier fee?").get_json()
    assert reply["action"] == "collect-quote-district" and store.documents[PATH]["state"] == "quoting-district"
    assert _COUNTER not in reply["message"]
    order.assert_not_called()


@pytest.mark.parametrize("question", [
    "Can I collect this at your shop counter instead of paying the courier fee?",
    "Can the courier collect my parcel at the shop counter?",
    "Dehiwala counter eken Friday ganna puluwanda?",
    "கடைக்கு வந்து பொருளை நேரில் பெறலாமா?",
    "Can I pay cash at the counter for my order?",
    "If I come in person and pay at the counter, is cash accepted if I need a refund?",
    "Would you please process the cash payment at the counter for my order?",
    "Can I pay cash at the counter? Please change payment on this order.",
    "කුරියර් එක ගෙදරට ආවම මුදල් අය කරනවද? කුරියර් ගාස්තුව කීයද?",
    "How much cash does the driver need for the courier fee?",
])
def test_checkout_refund_parcel_pickup_and_quote_never_enter_this_new_policy_slice(question):
    assert pre_order_cash_collection_topics(question) == frozenset()


def test_existing_seller_refund_policy_stays_distinct_from_preorder_cash(bank_app, monkeypatch):
    client, _, business, provider, _ = bank_app
    terms = "Cash refunds at the counter are issued only after the seller verifies the original cash payment."
    business["storefrontPolicyAnswers"] = {"paymentMethods": _COUNTER, "returns": terms}
    no_effects(monkeypatch)
    reply = ask(client, "Does a cash refund at the counter require proof of my original cash payment?").get_json()
    assert reply["action"] == "conversation" and _COUNTER not in reply["message"]
    assert "verif" in reply["message"].casefold() and "original cash" in reply["message"].casefold()
    provider.assert_not_called()


def test_linked_order_payment_read_keeps_its_private_route(bank_app, monkeypatch):
    client, store, business, provider, _ = bank_app
    business["storefrontPolicyAnswers"] = {"paymentMethods": _COUNTER}
    order_id = "fictional-cod-payment-contrast"
    store.put(f"businesses/{BUSINESS}/orders/{order_id}", {
        "orderNumber": "VD-29511", "paymentStatus": "paid", "paymentMethod": "bank-full",
        "totalAmountMinor": 203_700, "paidAmountMinor": 203_700, "balanceAmountMinor": 0,
    })
    store.put(PATH, {**store.documents[PATH], "orderId": order_id, "orderIds": [order_id],
                     "state": "completed", "status": "completed"})
    no_effects(monkeypatch)
    reply = ask(client, "Can I pay cash at the counter? What is the payment status of my order?").get_json()
    assert (reply["action"], reply["state"]) == ("show-order-info", "completed")
    assert "paid in full" in reply["message"] and "LKR 2,037.00" in reply["message"] and _COUNTER not in reply["message"]
    provider.assert_not_called()


def test_cash_reply_reads_published_policy_for_its_own_session_business(bank_app, monkeypatch):
    client, store, _, provider, _ = bank_app
    shop = "fixture-public-cash"
    store.put(f"businesses/{BUSINESS}", {
        "shortCode": shop, "storefrontPolicyAnswers": {"paymentMethods": "Cash is not accepted at the counter."},
    })
    store.put("businesses/fictional-other-cash-shop", {
        "shortCode": "other-fixture-cash", "storefrontPolicyAnswers": {"paymentMethods": _COUNTER},
    })
    monkeypatch.setattr(service, "session_catalog", _REAL_SESSION_CATALOG)
    public_catalog = Mock(return_value={"business": {"id": BUSINESS}, "products": []})
    monkeypatch.setattr(service, "get_public_store", public_catalog)
    no_effects(monkeypatch)

    reply = ask(client, "Is cash accepted at your counter?").get_json()
    assert reply["message"].endswith("Cash is not accepted at the counter.")
    assert _COUNTER not in reply["message"]
    public_catalog.assert_called_once_with(store.client, shop)
    provider.assert_not_called()


def test_signed_meta_uses_the_same_grounded_cash_policy_without_purchase_or_handoff(channel_chat, monkeypatch):
    channel, store, sent, receive, session_path = channel_chat
    monkeypatch.setattr(service, "session_catalog", lambda *_: {
        "business": {"name": "Fictional published cash", "storefrontPolicyAnswers": {"paymentMethods": _COUNTER}},
        "products": [],
    })
    no_effects(monkeypatch)
    before = {key: store.documents[session_path].get(key) for key in (
        "state", "cart", "customerDraft", "orderId", "orderIds", "recentTurns",
    )}
    receive("fictional-counter-cash-read", "Could I pay cash at the shop counter?")
    text = _reply_text(channel, sent)
    assert text.endswith(_COUNTER) and "delivery" not in text.casefold()
    assert all(store.documents[session_path].get(key) == value for key, value in before.items())


@pytest.mark.parametrize("exception", [
    "This does not apply on Sundays.",
    "This option doesn’t apply on Sundays.",
    "However, that rule does not apply on Sundays.",
])
def test_sunday_counter_question_preserves_the_direct_published_exclusion(bank_app, monkeypatch, exception):
    client, store, business, provider, _ = bank_app
    counter = "Counter purchases can be paid in cash."
    business["storefrontPolicyAnswers"] = {"paymentMethods": f"{counter} {exception} {_DOOR}"}
    no_effects(monkeypatch)
    result = ask(client, "Can I pay cash at your shop counter on Sunday?").get_json()
    assert (result["action"], result["state"]) == ("conversation", "browsing")
    assert result["message"].endswith(f"{counter} {exception}")
    assert _DOOR not in result["message"] and "LKR" not in result["message"]
    assert result["readOnlyMenu"] is True and not store.documents[PATH].get("recentTurns")
    provider.assert_not_called()


@pytest.mark.parametrize("compare", [False, True])
def test_separately_scoped_semicolon_cash_terms_answer_only_requested_actors(bank_app, monkeypatch, compare):
    client, store, business, provider, _ = bank_app
    counter = "Counter purchases can be paid in cash"
    courier = "cash on delivery is limited to Moratuwa."
    business["storefrontPolicyAnswers"] = {"paymentMethods": f"{counter}; {courier}", "openingHours": _PICKUP}
    no_effects(monkeypatch)
    question = ("If I come in person and pay at the counter, is cash accepted or is cash only for courier orders?"
                if compare else "Can I pay cash at your shop counter?")
    result = ask(client, question).get_json()
    assert result["readOnlyMenu"] is True and counter in result["message"]
    assert (courier in result["message"]) == compare
    assert _PICKUP not in result["message"] and not store.documents[PATH].get("recentTurns")
    provider.assert_not_called()


def test_clearly_linked_semicolon_exception_stays_with_previous_unambiguous_clause(bank_app, monkeypatch):
    client, _, business, provider, _ = bank_app
    business["storefrontPolicyAnswers"] = {
        "paymentMethods": "Counter purchases can be paid in cash; only on weekdays; cash on delivery is limited to Moratuwa.",
    }
    no_effects(monkeypatch)
    result = ask(client, "Can I pay cash at your shop counter on Sunday?").get_json()
    assert "Counter purchases can be paid in cash; only on weekdays." in result["message"]
    assert "Moratuwa" not in result["message"] and result["readOnlyMenu"] is True
    provider.assert_not_called()


@pytest.mark.parametrize("separator", [". ", "; "])
def test_untyped_exception_after_mixed_actor_statement_is_not_guessed(bank_app, monkeypatch, separator):
    client, _, business, provider, _ = bank_app
    counter = "Counter purchases can be paid in cash"
    courier = "cash on delivery is limited to Moratuwa"
    business["storefrontPolicyAnswers"] = {"paymentMethods": f"{counter}; {courier}{separator}This does not apply on Sundays."}
    no_effects(monkeypatch)
    result = ask(client, "Can I pay cash at your shop counter on Sunday?").get_json()
    assert result["action"] == "conversation" and result["readOnlyMenu"] is True
    assert "hasn’t published whether it takes cash at its counter" in result["message"]
    assert all(phrase not in result["message"] for phrase in (counter, courier, "LKR"))
    provider.assert_not_called()
