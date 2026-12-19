"""Verify a delivered estimate through the authenticated, offline storefront."""

from copy import deepcopy
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, patch

import pytest

from app.services import ai_service, public_chat_service as chat, public_catalog_service
from app.services.product_service import create_product
from scripts.replay_lk_storefront import BUSINESS_DOC, Replay, SESSION_DOC, SESSION_ID, SESSION_TOKEN
from test_meta_read_only_guards import channel_chat  # noqa: F401 (shared signed fixture)
from test_whatsapp_pilot import pilot  # noqa: F401 (shared signed fixture)


_ITEM = "Fictional Canvas Tote"
_VARIANT = {"id": "tote", "size": "", "sku": "FX-T01", "sellingPriceMinor": 259901,
            "weightGrams": 1200, "availableStock": 4}
_PRODUCT = {"id": "tote-listing", "name": _ITEM, "categoryName": "Bags",
            "sellingPriceMinor": 259901, "weightGrams": 1200, "availableStock": 4, "variants": [_VARIANT]}
_COURIER = {"id": "district-courier", "name": "Fictional District Courier", "status": "active",
            "firstKgPriceMinor": 39900, "districtFirstKgPricesMinor": {"kandy": 32020, "galle": 40230},
            "extraKgPriceMinor": 6355, "waybillEnd": 100, "averageDeliveryDays": 3}
_SPENT = {"id": "spent-courier", "name": "Fictional Exhausted Courier", "status": "active",
          "firstKgPriceMinor": 1, "extraKgPriceMinor": 1, "nextWaybillSequence": 2, "waybillEnd": 1}
_ESTIMATE = f"How much is the {_ITEM} including delivery to Kandy?"
_ACTUAL_CATALOGUE = chat.session_catalog


def _seed_variant(store, prefix, product, row, **changes):
    path = f"{prefix}/productVariants/{row['id']}"
    store.put(path, {**row, "productId": product["id"], "status": "active",
                     "stockAvailable": row["availableStock"], **changes})
    return path


def _seed(replay, *, shop=None, product=None, couriers=None, locale="en"):
    product = product or _PRODUCT
    case = {"id": "fixture-start", "locale": "en", "intent": "checkout_help", "fixture": "synthetic",
            "question": "How do I place an order?", "expect": {"outcome": "supported", "facts": [], "mutation": "none"}}
    fixture = {"business": {"name": "Fictional Shop", "currency": "LKR", **(shop or {})},
               "products": [deepcopy(product)],
               "couriers": deepcopy([_COURIER, _SPENT] if couriers is None else couriers),
               "sessionLanguage": locale}
    assert replay.case(case, fixture)["http"] == 200
    for row in product["variants"]:
        _seed_variant(replay.store, BUSINESS_DOC, product, row)


def _post(replay, text, **extra):
    response = replay.client.post(f"/api/v1/public/chat/sessions/{SESSION_ID}/messages",
                                  headers={"X-Chat-Session-Token": SESSION_TOKEN}, json={"message": text, **extra})
    assert response.status_code == 200 and response.headers["Cache-Control"] == "no-store"
    return response.get_json()


def _never_model(*_args, **_kwargs):
    pytest.fail("A bounded delivered estimate must not use provider, catalog generation or intent calls")


def _assert_readonly(replay, path, seed, result):
    session = replay.store.documents[path]
    assert result["action"] == "conversation" and result["state"] == "browsing" and result["readOnlyMenu"] is True
    assert not ({"cartSummary", "customerDraft", "order", "suggestions", "deliveryQuote", "checkoutQuoteRevision"} & result.keys())
    for key in ("state", "cart", "customerDraft", "selectedProductId",
                "checkoutQuote", "orderId", "orderIds", "availabilityWatch", "recentTurns"):
        assert session.get(key) == seed.get(key), key
    assert replay.network_attempts == 0 and not replay.domain_attempts


@pytest.mark.parametrize(("question", "amounts"), [
    (_ESTIMATE, ("2,599.01", "383.75", "2,982.76")),
    (f"What is the total price of the {_ITEM} including delivery to Kandy?", ("2,599.01", "383.75", "2,982.76")),
    (f"How much are 2 {_ITEM} units including delivery to Kandy?", ("5,198.02", "447.30", "5,645.32")),
    (f"What is the total cost for 2 × {_ITEM} including delivery to Kandy?", ("5,198.02", "447.30", "5,645.32")),
])
def test_exact_storefront_delivered_total_uses_quantity_tier_and_never_writes_checkout(question, amounts):
    with Replay() as replay:
        _seed(replay)
        seed = deepcopy(replay.store.documents[SESSION_DOC])
        business_before = {key: deepcopy(row) for key, row in replay.store.documents.items()
                           if key.startswith(BUSINESS_DOC + "/")}
        # Pricing must use the merchant named by the authorized session.
        replay.store.put("businesses/other-fictional-shop/couriers/cheap", {
            **_COURIER, "districtFirstKgPricesMinor": {"kandy": 50}, "extraKgPriceMinor": 1,
        })
        with (
            patch.object(chat, "storefront_intent", _never_model),
            patch.object(ai_service, "request_ai_text", _never_model),
            patch.object(chat, "model_conversation_history", _never_model),
            patch.object(chat, "cheapest_courier_quote", wraps=chat.cheapest_courier_quote) as courier,
        ):
            result = _post(replay, question)
        _assert_readonly(replay, SESSION_DOC, seed, result)
        assert all(f"LKR {amount}" in result["message"] for amount in amounts)
        assert "Kandy" in result["message"] and "before offers" in result["message"] and "Estimated total" in result["message"]
        assert courier.call_args.args[1:] == (seed["businessId"], "kandy", 1200 if amounts[0] == "2,599.01" else 2400)
        assert {key: row for key, row in replay.store.documents.items() if key.startswith(BUSINESS_DOC + "/")} == business_before
        transcript = [row for key, row in replay.store.documents.items() if key.startswith(SESSION_DOC + "/messages/")]
        assert any(row["message"] == result["message"] for row in transcript)


@pytest.mark.parametrize(("question", "clarification"), [
    (f"How much is {_ITEM} including delivery?", "one Sri Lankan district"),
    (f"How much is {_ITEM} including delivery to Kandy or Galle?", "one Sri Lankan district"),
    (f"How much is {_ITEM} including delivery to Kandy හෝ ගාල්ල?", "one Sri Lankan district"),
    (f"How much is {_ITEM} including delivery to Unknown City?", "one Sri Lankan district"),
    (f"How much are 2.5 {_ITEM} including delivery to Kandy?", "whole number"),
    (f"How much are 100 {_ITEM} including delivery to Kandy?", "whole number"),
    (f"How much are 5 {_ITEM} including delivery to Kandy?", "confirm availability"),
    (f"How much is Another Unknown Listing including delivery to Kandy?", "exact listed product"),
])
def test_no_money_or_courier_for_missing_scope_or_unavailable_stock(question, clarification):
    with Replay() as replay:
        _seed(replay)
        seed = deepcopy(replay.store.documents[SESSION_DOC])
        with (
            patch.object(chat, "cheapest_courier_quote", Mock(side_effect=AssertionError("no courier for unproved scope"))),
            patch.object(chat, "storefront_intent", _never_model),
        ):
            result = _post(replay, question)
        _assert_readonly(replay, SESSION_DOC, seed, result)
        assert clarification in result["message"] and "Estimated total" not in result["message"]


def test_a_real_prior_fee_quote_never_supplies_or_replaces_the_new_estimates_district():
    with Replay() as replay:
        _seed(replay)
        prior = _post(replay, f"How much is the delivery fee for {_ITEM} to Galle?")
        assert prior["action"] == "show-delivery-quote" and "LKR 465.85" in prior["message"]
        seed = deepcopy(replay.store.documents[SESSION_DOC])
        assert seed["customerDraft"]["address"]["district"] == "Galle"
        with (
            patch.object(chat, "cheapest_courier_quote", Mock(side_effect=AssertionError("never use the prior district"))),
            patch.object(chat, "storefront_intent", _never_model),
        ):
            missing = _post(replay, f"How much is {_ITEM} including delivery?")
        assert "one Sri Lankan district" in missing["message"] and "Galle" not in missing["message"]
        _assert_readonly(replay, SESSION_DOC, seed, missing)
        with patch.object(chat, "storefront_intent", _never_model):
            explicit = _post(replay, _ESTIMATE)
        assert "Courier fee to Kandy: LKR 383.75" in explicit["message"] and "Galle" not in explicit["message"]
        _assert_readonly(replay, SESSION_DOC, seed, explicit)


@pytest.mark.parametrize("variant", [
    {"name": "Fictional Shopper"},
    {"phone": "fictional phone field"},
    {"address": {"line1": "Fictional address", "line2": "", "city": "", "postalCode": "", "district": "Galle"}},
    {"address": {"line1": "", "line2": "", "city": "", "postalCode": "", "district": "Galle", "cityId": "x"}},
    {"deliveryQuestion": "purchase"},
    {"paymentMethod": "cash_on_delivery"},
])
def test_no_real_or_unknown_checkout_details_qualify_as_prior_public_quote(variant):
    from app.services.shopping_delivered_estimate import checkout_free_estimate_draft

    draft = {"deliveryQuestion": "fee",
             "address": {"line1": "", "line2": "", "city": "", "postalCode": "", "district": "Galle"}}
    assert checkout_free_estimate_draft(draft)
    assert not checkout_free_estimate_draft({**draft, **variant})


@pytest.mark.parametrize("revision_or_cart", [
    {"checkoutQuote": {"revision": "fictional", "cart": {"tote": 1}}},
    {"cart": [{"variantId": "tote", "quantity": 1}]},
])
def test_surviving_checkout_quote_or_cart_does_not_enter_read_only_estimate(revision_or_cart):
    with Replay() as replay:
        _seed(replay)
        replay.store.put(SESSION_DOC, {**replay.store.documents[SESSION_DOC], **revision_or_cart})
        with patch.object(chat, "delivered_estimate_reply", Mock(side_effect=AssertionError("existing checkout"))):
            result = _post(replay, _ESTIMATE)
        assert "Estimated total" not in result["message"]


@pytest.mark.parametrize(("sku", "shop", "couriers", "needle"), [
    ({"weightGrams": 0}, {}, [_COURIER], "packed weight"),
    ({"weightGrams": 3001}, {}, [_COURIER], "single-parcel"),
    ({}, {"storefrontFaq": "Heavy parcels may require separate shipping."}, [_COURIER], "published terms"),
    ({}, {"storefrontFaq": "Free delivery over LKR 2,500."}, [_COURIER], "published terms"),
    ({}, {"storefrontPolicyAnswers": {"deliveryAreas": "No deliveries to Kandy."}}, [_COURIER], "published terms"),
    ({}, {"storefrontPolicyAnswers": {"pickup": "Kandy is pickup only; no delivery there."}}, [_COURIER], "published terms"),
    ({}, {"currency": "USD"}, [_COURIER], "verify an LKR item price"),
    ({"currency": "EUR"}, {}, [_COURIER], "verify an LKR item price"),
    ({}, {}, [_SPENT], "verified courier rate"),
    ({}, {}, [{key: value for key, value in _COURIER.items() if key != "extraKgPriceMinor"}], "verified courier rate"),
    ({"weightGrams": 500}, {}, [{**_COURIER, "firstKgPriceMinor": None, "districtFirstKgPricesMinor": {}}],
     "verified courier rate"),
    ({"weightGrams": 500}, {}, [{key: value for key, value in _COURIER.items()
                              if key not in {"firstKgPriceMinor", "districtFirstKgPricesMinor"}}],
     "verified courier rate"),
])
def test_unproved_or_conflicting_rate_cannot_become_a_delivered_total(sku, shop, couriers, needle):
    with Replay() as replay:
        _seed(replay, product={**_PRODUCT, "variants": [{**_VARIANT, **sku}]}, shop=shop, couriers=couriers)
        seed = deepcopy(replay.store.documents[SESSION_DOC])
        with patch.object(chat, "storefront_intent", _never_model):
            result = _post(replay, _ESTIMATE)
        _assert_readonly(replay, SESSION_DOC, seed, result)
        assert needle in result["message"] and "Estimated total" not in result["message"]


def test_exact_zero_rate_and_large_integer_cents_stay_distinct_from_unknown():
    price = 9_007_199_254_740_993
    with Replay() as replay:
        _seed(replay, product={**_PRODUCT, "variants": [{**_VARIANT, "sellingPriceMinor": price, "weightGrams": 500}]},
              couriers=[{**_COURIER, "districtFirstKgPricesMinor": {"kandy": 0}}])
        seed = deepcopy(replay.store.documents[SESSION_DOC])
        result = _post(replay, _ESTIMATE)
        _assert_readonly(replay, SESSION_DOC, seed, result)
        assert "Courier fee to Kandy: LKR 0.00" in result["message"]
        assert "Estimated total: LKR 90,071,992,547,409.93" in result["message"]


def test_variant_requires_an_explicit_option_even_if_one_sized_variant_is_public():
    with Replay() as replay:
        _seed(replay, product={**_PRODUCT, "hasSizes": True, "variants": [{**_VARIANT, "size": "Large"}]})
        seed = deepcopy(replay.store.documents[SESSION_DOC])
        unknown = _post(replay, _ESTIMATE)
        wrong = _post(replay, f"How much is {_ITEM} size XL including delivery to Kandy?")
        exact = _post(replay, f"How much is {_ITEM} SKU FX-T01 including delivery to Kandy?")
        for result in (unknown, wrong, exact):
            _assert_readonly(replay, SESSION_DOC, seed, result)
        assert "exact listed product" in unknown["message"] and "exact listed product" in wrong["message"]
        assert "Large" in exact["message"] and "2,982.76" in exact["message"]


@pytest.mark.parametrize("question", [
    f"How much is the delivery fee for {_ITEM} to Kandy?",
    f"How much is {_ITEM} without delivery to Kandy?",
    "Any bags under LKR 3,000 including delivery to Kandy?",
    f"How much is {_ITEM} with a voucher including delivery to Kandy?",
    f"Can you place my order for {_ITEM} including delivery to Kandy?",
    "Assuming a 1.25 kg packed parcel, how much is delivery to Kandy?",
])
def test_existing_fee_budget_offer_and_hypothetical_parcel_questions_do_not_get_a_total(question):
    with Replay() as replay:
        _seed(replay)
        with patch.object(chat, "delivered_estimate_reply", Mock(side_effect=AssertionError("unrelated intent"))):
            result = _post(replay, question)
        assert "Estimated total" not in result["message"]


@pytest.mark.parametrize(("locale", "heading", "language"), [
    ("si", "ඇස්තමේන්තුගත මුළු මුදල", "si"),
    ("ta", "மதிப்பிடப்பட்ட மொத்தம்", "ta"),
])
def test_preserves_established_reply_language_with_exact_money(locale, heading, language):
    with Replay() as replay:
        _seed(replay, locale=locale)
        result = _post(replay, _ESTIMATE)
        assert result["language"] == language and f"{heading}: LKR 2,982.76" in result["message"]


@pytest.mark.parametrize(("change", "expected"), [
    ({"productId": "different-fictional-product"}, "confirm availability"),
    ({"status": "inactive"}, "confirm availability"),
    ({"stockAvailable": 0}, "confirm availability"),
    ({"sku": "changed-fictional-sku"}, "confirm availability"),
    ({"sellingPriceMinor": 200000}, "verify an LKR item price"),
    ({"currency": "USD"}, "verify an LKR item price"),
    ({"weightGrams": None}, "packed weight"),
])
def test_no_quote_when_published_variant_no_longer_matches_current_seller_record(change, expected):
    with Replay() as replay:
        _seed(replay)
        _seed_variant(replay.store, "businesses/cross-tenant-fixture", _PRODUCT, _VARIANT)
        _seed_variant(replay.store, BUSINESS_DOC, _PRODUCT, _VARIANT, **change)
        seed = deepcopy(replay.store.documents[SESSION_DOC])
        with (
            patch.object(chat, "cheapest_courier_quote", Mock(side_effect=AssertionError("unproved variant"))),
            patch.object(chat, "storefront_intent", _never_model),
            patch.object(ai_service, "request_ai_text", _never_model),
        ):
            result = _post(replay, _ESTIMATE)
        _assert_readonly(replay, SESSION_DOC, seed, result)
        assert expected in result["message"] and "Estimated total" not in result["message"]


@pytest.mark.parametrize(("question", "district", "heading", "language"), [
    (f"මහනුවරට ඩිලිවරි එක්ක {_ITEM} එකේ මුළු මිල කීයද?", "මහනුවර", "ඇස්තමේන්තුගත මුළු මුදල", "si"),
    (f"Mahanuwara walata delivery ekka {_ITEM} eke mulu mila kiyada?", "Kandy", "Estimated total", "si"),
    (f"கண்டிக்கு டெலிவரியுடன் {_ITEM} மொத்த விலை எவ்வளவு?", "கண்டி", "மதிப்பிடப்பட்ட மொத்தம்", "ta"),
])
def test_explicit_local_all_in_price_question_uses_local_copy(question, district, heading, language):
    with Replay() as replay:
        _seed(replay)
        seed = deepcopy(replay.store.documents[SESSION_DOC])
        with patch.object(chat, "storefront_intent", _never_model):
            result = _post(replay, question)
        _assert_readonly(replay, SESSION_DOC, seed, result)
        assert result["language"] == language and district in result["message"]
        assert f"{heading}: LKR 2,982.76" in result["message"]
        if "Mahanuwara" in question:
            assert "offers nathuwa" in result["message"]


def test_with_actual_public_catalogue_projection_uses_variant_weight_and_price():
    with Replay() as replay:
        _seed(replay)
        replay.store.put(BUSINESS_DOC, {"name": "Fictional Shop", "currency": "LKR", "status": "active",
                                       "shortCode": "delivered-quote-fixture"})
        business_id = replay.store.documents[SESSION_DOC]["businessId"]
        replay.store.put("shortLinks/delivered-quote-fixture", {"type": "store", "status": "active", "businessId": business_id})
        create_product(replay.store.client, business_id, "fixture-seller", {
            "name": _ITEM, "costPrice": "1000.00", "sellingPrice": "2599.01", "weightKg": "1.200",
            "variants": [{"sku": "FX-T01", "barcode": "FX-BC", "stock": 4}],
        })
        with (
            patch.object(chat, "session_catalog", _ACTUAL_CATALOGUE),
            patch.object(public_catalog_service, "_STORE_CACHE", {}),
            patch.object(chat, "storefront_intent", _never_model),
        ):
            published = _ACTUAL_CATALOGUE(replay.store.client, replay.store.documents[SESSION_DOC])
            assert published["products"][0]["variants"][0]["weightGrams"] == 0
            result = _post(replay, _ESTIMATE)
        assert "Estimated total: LKR 2,982.76" in result["message"]
        assert not replay.store.documents[SESSION_DOC].get("customerDraft")


def test_signed_channel_keeps_menu_and_does_not_offer_checkout(channel_chat, pilot, monkeypatch):
    channel, store, sent, receive, session = channel_chat
    for courier in (_COURIER, _SPENT):
        store.put(f"businesses/pilot/couriers/{courier['id']}", courier)
    _seed_variant(store, "businesses/pilot", _PRODUCT, _VARIANT)
    monkeypatch.setattr(chat, "session_catalog", lambda *_args: {
        "business": {"name": "Fictional shop", "currency": "LKR"}, "products": [_PRODUCT],
    })
    sender_path, = (path for path in store.documents
                    if path.startswith(f"{channel}Conversations/") and path.count("/") == 1)
    original_menu = {"fixture-choice": {"text": "English"}}
    expiry = datetime.now(timezone.utc) + timedelta(minutes=10)
    store.put(sender_path, {**store.documents[sender_path], "menu": original_menu, "menuExpiresAt": expiry})
    receive("synthetic-delivered-total", _ESTIMATE)
    sent.assert_called_once()
    payload = sent.call_args.kwargs["json"]
    message = payload["text"]["body"] if channel == "whatsapp" else payload["message"]["text"]
    assert "Estimated total: LKR 2,982.76" in message
    assert store.documents[sender_path]["menu"] == original_menu
    assert store.documents[sender_path]["menuExpiresAt"] == expiry
    assert not store.documents[session].get("customerDraft") and not store.documents[session].get("orderId")
