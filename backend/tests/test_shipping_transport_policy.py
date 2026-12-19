"""Public, current seller transport terms without shipping or pricing anything."""

from copy import deepcopy
from unittest.mock import Mock

import pytest

from app.services import public_chat_service as service
from app.services.shipping_transport_reply import shipping_transport_ask
from test_pickup_feasibility_gate import ask
from test_private_bank_replies import BUSINESS, PATH, bank_app


_ITEM = {
    "id": "curd-item", "name": "Hilltop Lime Curd", "categoryName": "Pantry", "availableStock": 6,
    "sellingPriceMinor": 98500, "description": "Glass jar. The listing does not specify refrigeration.",
    "variants": [{"id": "curd-one", "size": "", "availableStock": 6, "sellingPriceMinor": 98500}],
}
_ROUTE_RULE = "Hilltop Lime Curd requires ground-only shipping, not by air."
_SI = "Hilltop Lime Curd එක ගුවන් කුරියර් එකෙන් එවන්න පුළුවන්ද?"
_SIL = "Hilltop Lime Curd eka air courier eken yawanna puluwanda? Ground-only route ekada?"
_TA = "Hilltop Lime Curd-ஐ விமான வழியாக அனுப்ப முடியுமா?"


def make_shop(terms, bank_app, monkeypatch):
    client, store, business, provider, place_order = bank_app
    business["storefrontPolicyAnswers"] = {"deliveryAreas": terms, "deliveryTime": "Published expiry-free hours are not a route."}
    business["storefrontFaq"] = "We once used refrigerated air courier for Hilltop Lime Curd. A sample fee is LKR 192.00."
    store.put("businesses/unrelated-cook", {"status": "active", "storefrontPolicyAnswers": {
        "deliveryAreas": "Hilltop Lime Curd can ship by air courier.",
    }})
    catalog = Mock(return_value={"business": business, "products": [deepcopy(_ITEM)]})
    monkeypatch.setattr(service, "session_catalog", catalog)
    for name in ("delivery_quote", "latest_order_for_session", "notify_seller_attention",
                 "update_order", "update_order_status", "create_order", "storefront_intent"):
        monkeypatch.setattr(service, name, Mock(side_effect=AssertionError(f"Read-only route must not call {name}")))
    return client, store, provider, place_order, catalog


@pytest.mark.parametrize(("question", "language", "published_fact"), [
    (_SI, "si", "භූමි මාර්ගයෙන් විතරයි, ගුවන් මාර්ගයෙන් නෙවෙයි"),
    (_SIL, "si", "shop eke published rule eka anuwa"),
    (_TA, "ta", "தரை வழியாக மட்டுமே அனுப்பப்படும்; விமான வழியில் அல்ல"),
])
def test_current_named_item_gets_the_localized_published_route_without_a_quote(
    bank_app, monkeypatch, question, language, published_fact,
):
    client, store, provider, order, catalog = make_shop(_ROUTE_RULE, bank_app, monkeypatch)
    state = {"state": "browsing", "cart": [{"variantId": "curd-one", "quantity": 1}],
             "customerDraft": {"address": {"district": "Colombo", "line1": "FICTIONAL PRIVATE LANE"}}}
    store.put(PATH, {**store.documents[PATH], **deepcopy(state)})
    response = ask(client, question, cart=[], businessId="unrelated-cook")
    assert response.status_code == 200 and response.headers["Cache-Control"] == "no-store"
    data = response.get_json()
    assert (data["action"], data["state"], data["language"]) == ("conversation", "browsing", language)
    assert data["readOnlyMenu"] is True and "Hilltop Lime Curd" in data["message"]
    assert published_fact in data["message"].casefold()
    assert all(token not in data["message"] for token in ("LKR", "refrigerated", "Colombo", "FICTIONAL PRIVATE LANE"))
    assert all(store.documents[PATH][field] == expected for field, expected in state.items())
    assert not store.documents[PATH].get("recentTurns")
    assert not {"product", "products", "cart", "order", "offerSeller"} & data.keys()
    assert all(call.args[1]["businessId"] == BUSINESS for call in catalog.call_args_list)
    catalog.assert_called_once()
    provider.assert_not_called()
    order.assert_not_called()


@pytest.mark.parametrize(("terms", "condition"), [
    (f"{_ROUTE_RULE} This does not apply on Sundays.", "This does not apply on Sundays."),
    (f"{_ROUTE_RULE} However, only sealed jars are eligible.", "However, only sealed jars are eligible."),
    ("Hilltop Lime Curd requires ground-only shipping, not by air; only if the seal is intact.",
     "only if the seal is intact."),
])
def test_a_direct_exception_stays_with_its_exact_rule_without_projecting_an_alternative(
    bank_app, monkeypatch, terms, condition,
):
    client, _, provider, _, _ = make_shop(terms, bank_app, monkeypatch)
    result = ask(client, "Can Hilltop Lime Curd use air courier on Sunday?").get_json()
    assert result["readOnlyMenu"] is True and result["message"].endswith(terms)
    assert condition in result["message"] and "is available on Sunday" not in result["message"]
    provider.assert_not_called()


@pytest.mark.parametrize("terms", [
    None,
    "A different jar requires ground-only shipping, not by air.",
    f"{_ROUTE_RULE} Hilltop Lime Curd can ship by air courier.",
    f"{_ROUTE_RULE} Hilltop Lime Curd may be flown by plane.",
    f"{_ROUTE_RULE} However, the route is uncertain.",
    f"{_ROUTE_RULE} Only after a refrigerated pack is arranged.",
    f"{_ROUTE_RULE} This only applies in Colombo.",
    f"{_ROUTE_RULE} This restriction is subject to an additional LKR 50 fee.",
    f"{_ROUTE_RULE} All products can ship by air courier.",
])
def test_unpublished_mismatched_conflicting_or_out_of_scope_conditions_are_not_inferred(
    bank_app, monkeypatch, terms,
):
    client, _, provider, _, _ = make_shop(terms, bank_app, monkeypatch)
    result = ask(client, "Can Hilltop Lime Curd use air courier?").get_json()
    assert result["readOnlyMenu"] is True
    assert result["message"] == "I can’t confirm this item’s transport route from the seller’s published terms."
    provider.assert_not_called()


@pytest.mark.parametrize("question", [
    "Hilltop Lime Curd eka ground-only courier eken unath cold thiyagena enawada?",
    "Can Hilltop Lime Curd ship by refrigerated air courier?",
    "Can Hilltop Lime Curd be sent by air courier and kept cold?",
    "Hilltop Lime Curd குளிர்ச்சியாகவே வந்து சேருமா?",
    "Can Hilltop Lime Curd go by air to Kandy?",
    "What is the courier fee for Hilltop Lime Curd on the ground-only route?",
    "How much to send Hilltop Lime Curd by air courier?",
    "Will Hilltop Lime Curd arrive overnight if it uses ground-only shipping?",
    "Wena shop ekakin gaththa Hilltop Lime Curd eka air courier eken yawanna puluwanda?",
    "Can you place an order for Hilltop Lime Curd and ship it by air?",
    "Can I pay cash for Hilltop Lime Curd sent by air courier?",
    "Does my order for Hilltop Lime Curd have a ground-only tracking status?",
])
def test_a_transport_cue_never_claims_thermal_fee_destination_order_or_other_merchants(question):
    assert not shipping_transport_ask(question)


def test_fee_question_reaches_ordinary_courier_path(bank_app, monkeypatch):
    client, _, business, _, order = bank_app
    business["storefrontPolicyAnswers"] = {"deliveryAreas": _ROUTE_RULE}
    monkeypatch.setattr(service, "session_catalog", lambda *_: {"business": business, "products": [_ITEM]})
    quote = Mock(return_value=None)
    monkeypatch.setattr(service, "delivery_quote", quote)
    result = ask(client, "What is the courier fee for Hilltop Lime Curd on the ground-only route to Matara?").get_json()
    assert result["action"] == "show-delivery-quote" and _ROUTE_RULE not in result["message"]
    quote.assert_called_once()
    order.assert_not_called()


def test_mixed_cold_chain_route_does_not_inherit_the_published_ground_rule(bank_app, monkeypatch):
    client, _, business, _, order = bank_app
    business["storefrontPolicyAnswers"] = {"deliveryAreas": _ROUTE_RULE}
    monkeypatch.setattr(service, "session_catalog", lambda *_: {"business": business, "products": [_ITEM]})
    result = ask(client, "Hilltop Lime Curd eka ground-only courier eken unath cold thiyagena enawada?").get_json()
    assert result["state"] == "browsing" and "published rule eka anuwa" not in result["message"]
    assert not result.get("readOnlyMenu") and "LKR" not in result["message"]
    order.assert_not_called()


def test_linked_status_keeps_existing_order_path(bank_app, monkeypatch):
    client, store, provider, order, catalog = make_shop(_ROUTE_RULE, bank_app, monkeypatch)
    oid = "fictional-owned-route-order"
    store.put(PATH, {**store.documents[PATH], "state": "completed", "status": "completed", "orderId": oid})
    store.put(f"businesses/{BUSINESS}/orders/{oid}", {
        "orderNumber": "VD-26408", "fulfilmentStatus": "packed", "totalAmountMinor": 293_325,
    })
    result = ask(client, "Has my order been packed? Can Hilltop Lime Curd use air courier?").get_json()
    assert (result["action"], result["state"]) == ("show-order-info", "completed")
    assert "VD-26408" in result["message"] and "ground-only" not in result["message"]
    catalog.assert_not_called()
    provider.assert_not_called()
    order.assert_not_called()


def test_new_current_list_rank_stays_a_current_buyable_price_comparison(bank_app, monkeypatch):
    client, store, business, provider, order = bank_app
    business["currency"] = "LKR"
    business["storefrontPolicyAnswers"] = {"deliveryAreas": _ROUTE_RULE}
    jam = {"id": "ginger-jam", "name": "Ginger Orchard Jam", "categoryName": "Pantry",
           "sellingPriceMinor": 134455, "availableStock": 4,
           "variants": [{"id": "jam-one", "availableStock": 4, "sellingPriceMinor": 134455}]}
    monkeypatch.setattr(service, "session_catalog", lambda *_: {"business": business, "products": [_ITEM, jam]})
    store.put(PATH, {**store.documents[PATH], "lastShownProductIds": [_ITEM["id"], jam["id"]]})
    reply = ask(client, "Of these Pantry options, which has the lowest starting price before delivery?").get_json()
    assert reply["action"] == "product-answer" and reply["state"] == "browsing"
    assert "Hilltop Lime Curd" in reply["message"] and "LKR 985.00" in reply["message"]
    assert "ground-only" not in reply["message"]
    assert store.documents[PATH]["lastShownProductIds"] == [_ITEM["id"], jam["id"]]
    provider.assert_not_called()
    order.assert_not_called()


@pytest.mark.parametrize("question", [
    "Is Hilltop Lime Curd the cheapest option that goes by ground courier?",
    "Which is the least expensive way to ship Hilltop Lime Curd, air courier or ground-only?",
])
def test_named_route_words_do_not_capture_a_builtin_price_comparison(question):
    assert not shipping_transport_ask(question)


def test_new_authorized_linked_delivery_reader_keeps_locale_and_saved_estimate(bank_app, monkeypatch):
    client, store, provider, order, catalog = make_shop(_ROUTE_RULE, bank_app, monkeypatch)
    oid = "fictional-current-ginger-order"
    store.put(PATH, {**store.documents[PATH], "state": "completed", "status": "completed", "orderId": oid})
    store.put(f"businesses/{BUSINESS}/orders/{oid}", {
        "orderNumber": "VD-29306", "fulfilmentStatus": "shipped", "waybillNumber": "FIXTURE-GINGER-106",
        "courierSnapshot": {"name": "Fictional Hill Courier", "averageDeliveryDays": 2},
    })
    reply = ask(client, "Mage parcel eka kawadda enne? Reply in Tamil.").get_json()
    assert (reply["action"], reply["state"], reply["language"]) == ("show-order-info", "completed", "ta")
    assert "VD-29306" in reply["message"] and "FIXTURE-GINGER-106" in reply["message"]
    assert "2 வேலை நாட்கள்" in reply["message"] and "எந்த நாளில் வரும்" in reply["message"]
    assert "ground-only" not in reply["message"] and "LKR" not in reply["message"]
    catalog.assert_not_called()
    provider.assert_not_called()
    order.assert_not_called()


def test_temperature_only_never_turns_a_ground_rule_into_cold_chain_confirmation(bank_app, monkeypatch):
    client, _, business, _, order = bank_app
    business["storefrontPolicyAnswers"] = {"deliveryAreas": _ROUTE_RULE}
    monkeypatch.setattr(service, "session_catalog", lambda *_: {"business": business, "products": [_ITEM]})
    question = "Hilltop Lime Curd குளிர்ச்சியாகவே வந்து சேருமா?"
    assert not shipping_transport_ask(question)
    reply = ask(client, question).get_json()
    assert reply["state"] == "browsing" and reply["language"] == "ta"
    assert "தரை வழி" not in reply["message"] and "ground-only" not in reply["message"]
    assert "guarantee" not in reply["message"].casefold()
    order.assert_not_called()
