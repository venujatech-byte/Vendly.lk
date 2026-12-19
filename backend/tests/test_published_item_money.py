"""Public exact SKU/LKR replies have no order, payment or provider effects."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest

from app.services import public_chat_service, whatsapp_service
from app.services.shopping_item_money import item_money_question, item_money_reply
from scripts.replay_lk_storefront import Replay
from test_meta_read_only_guards import _orders, _reply_text, _state, channel_chat  # noqa: F401
from test_whatsapp_pilot import pilot  # noqa: F401


class LocalMoneyReplay(Replay):
    def __enter__(self):
        super().__enter__()
        self.external = []
        for name in (
            "storefront_intent", "generate_catalogue_answer", "conversation_language", "translate_chat_message",
            "sync_ai_failure_notification", "notify_seller_attention", "delivery_quote",
        ):
            def unexpected(*_args, method=name, **_kwargs):
                self.external.append(method)
                raise AssertionError(f"unexpected {method} for an exact public money reply")
            self.stack.enter_context(patch.object(self.service, name, unexpected))
        return self


def product(name="Nadun Lamp", *, variants=None, base=198000, stock=4):
    default = [{"id": "nadun-standard", "size": "Standard", "sku": "NX1", "availableStock": stock,
                "sellingPriceMinor": 127550}]
    return {"id": "nadun-lamp", "name": name, "categoryName": "Fictional Lighting", "availableStock": stock,
            "sellingPriceMinor": base, "variants": default if variants is None else variants}


OPTIONS = [
    {"id": "one", "size": "Blue", "sku": "NX1", "availableStock": 3, "sellingPriceMinor": 127550},
    {"id": "two", "size": "Red", "sku": "NX2", "availableStock": 1, "sellingPriceMinor": 165005},
    {"id": "three", "size": "Green", "sku": "NX3", "availableStock": 0, "sellingPriceMinor": 105000},
]
GIFT = "A printed gift note is an optional LKR 35.25 line item."
FREIGHT = "Delivery is calculated separately from the posted lamp price."


def check(question, *, required, forbidden=(), money=(), locale="en", items=(), currency="LKR", faq="",
          action="conversation"):
    business = {"name": "Fictional Money Shop", "currency": currency, "storefrontFaq": faq}
    fixture = {"business": business, "products": list(items), "facts": {"local-evidence": "Fixture merchant inputs."},
               "cart": [{"variantId": "unchanged-variant", "quantity": 1}],
               "customerDraft": {"deliveryNote": "unchanged private draft"}}
    case = {"id": "item-money", "locale": locale, "intent": "item-money", "question": question,
            "fixture": "item-money", "signature": "item-money", "expect": {
                "outcome": "supported", "facts": ["local-evidence"], "mutation": "none",
                "actions": [action], "productIds": [],
                "allText": list(required), "noneText": list(forbidden), "moneyMinor": list(money),
            }}
    with LocalMoneyReplay() as replay:
        result = replay.case(case, fixture)
    assert result["passed"], result
    assert not replay.external
    assert all(text in result["reply"] for text in required)
    return result


@pytest.mark.parametrize(("question", "locale", "message"), [
    ("How much is Nadun Lamp before shipping?", "en", "Nadun Lamp: LKR 1,275.50 per item, excluding shipping."),
    ("What is the exact price of Nadun Lamp to the cent?", "en", "Nadun Lamp: LKR 1,275.50 per item, excluding shipping."),
    ("What is the price of Nadun Lamp in LKR before shipping?", "en", "LKR 1,275.50"),
    ("Nadun Lamp එකේ මිල cents එක්කම කියන්න.", "si", "Delivery ගාස්තුව ඇතුළත් නැහැ."),
    ("Nadun Lamp eke price eka delivery nathuwa kiyada?", "si-Latn", "Delivery eka ekathu karala na."),
    ("Nadun Lamp விலை சதத்துடன் சொல்லுங்கள்.", "ta", "LKR 1,275.50"),
])
def test_structured_variant_price_is_exact_and_is_not_a_shipping_quote(question, locale, message):
    check(question, required=[message], forbidden=["LKR 1,980.00", "LKR 1,275.00", "LKR 1,276.00"],
          money=[127550], locale=locale, items=[product()])


def test_explicit_current_sku_does_not_use_advertised_or_other_variant():
    check("What is the price of Nadun Lamp, SKU NX2, before shipping?",
          required=["Nadun Lamp · Red: LKR 1,650.05"], forbidden=["LKR 1,275.50", "LKR 1,980.00"],
          money=[165005], items=[product(variants=OPTIONS)])


@pytest.mark.parametrize("question", [
    "What is the price of Nadun Lamp before shipping?",
    "What is the price of Nadun Lamp, SKU NX4, before shipping?",
])
def test_missing_or_multiple_skus_require_an_exact_option(question):
    check(question, required=["option"], forbidden=["LKR 1,275.50", "LKR 1,650.05"],
          items=[product(variants=OPTIONS)])


def test_sold_out_variant_not_replaced_with_a_different_price():
    check("What is the price of Nadun Lamp, SKU NX3, before shipping?",
          required=["can’t confirm a current buyable price"], forbidden=["LKR 1,050.00", "LKR 1,275.50"],
          items=[product(variants=OPTIONS)])


def test_non_lkr_shop_metadata_not_relabeled_or_converted_to_lkr():
    check("What is the price of Nadun Lamp in LKR before shipping?",
          required=["can’t confirm an exact LKR price"], forbidden=["LKR 1,275.50", "USD 1,275.50"],
          currency="USD", items=[product()])


def test_stale_faq_product_price_is_not_a_live_sku_quote():
    check("What is the exact price of Nadun Lamp to the cent?",
          required=["Which product"], forbidden=["1,275.50"], faq="Nadun Lamp was posted at LKR 1,275.50.")


def test_gift_note_is_only_a_documented_option_never_a_combined_total():
    check("How much is Nadun Lamp with a printed gift note before delivery?",
          required=["LKR 1,275.50 per item", GIFT, "can’t confirm a combined item-and-note total"],
          forbidden=["1,310.75"], money=[127550, 3525], items=[product()], faq=GIFT)


def test_unbound_gift_note_fee_is_not_substitute_product_or_total():
    check("How much is Nadun Lamp with a printed gift note before delivery?",
          required=[GIFT, "can’t confirm a combined item-and-note total"],
          forbidden=["1,275.50", "1,310.75"], money=[3525], faq=GIFT)


@pytest.mark.parametrize("faq", [
    "A gift note can be requested; price is not shown.",
    f"{GIFT} Only available for store pickup.",
    f"{GIFT} A different printed gift note costs LKR 75.00.",
])
def test_missing_or_conditional_addon_fee_is_not_invented_or_generalized(faq):
    check("How much does the printed gift note cost before delivery?",
          required=["can’t confirm the gift-note fee"], forbidden=["LKR 35.25", "LKR 75.00"], faq=faq)


def test_posted_delivery_scope_not_a_fee_or_checkout_quote():
    check("Does the posted price include delivery, or is shipping separate?",
          required=["fee is separate", FREIGHT], forbidden=["free delivery", "LKR 500.00"], faq=FREIGHT)


@pytest.mark.parametrize("opposite", ["Delivery is included.", "The listed price includes delivery."])
def test_opposing_delivery_notes_do_not_establish_inclusion(opposite):
    check("Does the posted price include delivery?",
          required=["don’t see whether delivery is included"], forbidden=[FREIGHT, "free delivery"],
          faq=FREIGHT + " " + opposite)


def test_seller_currency_does_not_establish_bank_exchange_rate_or_surcharge():
    check("Does this shop post the exchange rate today?", required=["can’t confirm a shop exchange rate"],
          forbidden=["LKR 300", "USD 1,275.50"])
    check("Is my foreign card surcharge published in the listing?",
          required=["can’t confirm an international bank or card surcharge"], forbidden=["no surcharge", "3%"])


@pytest.mark.parametrize("question", [
    "How much is Nadun Lamp before shipping and what is the shipping cost to Galle?",
    "Add Nadun Lamp to my cart before shipping.",
    "What is Nadun Lamp's voucher price including cents?",
    "What is the refund amount for Nadun Lamp, including cents?",
    "What is the subtotal for 2 Nadun Lamps before shipping?",
    "Which power banks cost less than 2,000 before shipping?",
    "Which power banks cost at or below Rs 2,000 before the courier charge?",
    "My exact price limit is LKR 2000.50 before shipping. Any power banks?",
])
def test_other_workflows_and_foreign_quotes_are_not_bare_item_price(question):
    assert item_money_question(question) is None


@pytest.mark.parametrize(("question", "locale", "stock"), [
    ("What is the exact price and stock of Nadun Lamp Red option in LKR before shipping?", "en", "Red is in stock"),
    ("Nadun Lamp Red option item price in LKR before shipping, including cents? Is it in stock?", "en", "Red is in stock"),
    ("Nadun Lamp එකේ Red option එකේ මිල LKR වලින් කියන්න. දැනට stock තියෙනවද?", "si", "stock තියෙනවා"),
    ("Nadun Lamp Red option price eka in LKR kiyada? stock thiyenawada?", "si-Latn", "stock thiyenawa"),
    ("Nadun Lamp Red வகையின் விலை LKR-ல் என்ன? கையிருப்பு உள்ளதா?", "ta", "இப்போது இருப்பில் உள்ளது"),
])
def test_explicit_lkr_cents_and_scope_preserve_the_same_exact_stock_answer(question, locale, stock):
    check(question, required=[stock, "LKR 1,650.05"], forbidden=["LKR 1,275.50", "LKR 1,980.00", "cart"],
          money=[165005], locale=locale, items=[product(variants=OPTIONS)], action="product-answer")


@pytest.mark.parametrize(("question", "locale", "stock", "foreign"), [
    ("What is the price and stock of Nadun Lamp Red option in USD before shipping?", "en", "Red is in stock", "USD"),
    ("Nadun Lamp Red option එකේ මිල USD වලින් කියන්න. දැනට stock තියෙනවද?", "si", "stock තියෙනවා", "USD"),
    ("Nadun Lamp Red option price eka EUR walin kiyada? stock thiyenawada?", "si-Latn", "stock thiyenawa", "EUR"),
    ("Nadun Lamp Red வகையின் விலை USD-ல் என்ன? கையிருப்பு உள்ளதா?", "ta", "இப்போது இருப்பில் உள்ளது", "USD"),
])
def test_requested_foreign_price_is_not_substituted_but_exact_stock_is_still_useful(question, locale, stock, foreign):
    check(question, required=[stock, foreign], forbidden=["1,650.05", "1,275.50", "1,980.00", "LKR"],
          locale=locale, items=[product(variants=OPTIONS)], action="product-answer")


def test_pair_keeps_distinct_availability_without_fabricating_foreign_prices():
    result = check("What is the price and stock for Red and Green options of Nadun Lamp in USD?",
                   required=["Red is in stock", "Green is listed but currently out of stock", "listed USD price"],
                   forbidden=["LKR", "1650", "1,650.05", "1,050.00"], items=[product(variants=OPTIONS)],
                   action="product-answer")
    assert result["reply"].count("USD") == 1


def test_currency_choice_states_shop_denomination_not_a_foreign_amount_or_a_cart():
    check("What is the price and stock of Nadun Lamp Red option in LKR or USD?",
          required=["Red is in stock", "lists prices in LKR", "can’t confirm a posted USD price"],
          forbidden=["1,650.05", "1,980.00"], items=[product(variants=OPTIONS)], action="product-answer")


def test_explicit_ambiguous_dollar_symbol_is_not_treated_as_local_rupees():
    check("What is the price and stock of Nadun Lamp Red option in $?",
          required=["Red is in stock", "price in the requested currency"],
          forbidden=["1,650.05", "LKR"], items=[product(variants=OPTIONS)], action="product-answer")


def test_exact_foreign_request_has_no_quote_even_if_seller_stores_an_unrelated_rate():
    req = item_money_question("What is the price of Nadun Lamp in USD before shipping?")
    assert req.kind == "foreign-unit" and req.requested_currency == "USD"
    check("What is the price of Nadun Lamp in USD before shipping?",
          required=["can’t confirm a listed USD price or quote a conversion"],
          forbidden=["1,275.50", "1,980.00", "300.00", "4.25", "LKR"],
          items=[product()], faq="This shop quotes 1 USD = LKR 300.00.")


@pytest.mark.parametrize(("currency", "faq"), [
    (None, ""), ("", ""), (False, ""), ("USD", ""), ("LKR", "This shop lists prices in USD."),
])
def test_missing_invalid_or_contradictory_store_currency_cannot_label_item_price(currency, faq):
    check("What is the exact price of Nadun Lamp to the cent?",
          required=["can’t confirm an exact LKR price"], forbidden=["1,275.50", "1,980.00", "USD"],
          items=[product()], currency=currency, faq=faq)


def test_same_sku_currency_disagreement_is_not_an_authoritative_lkr_amount():
    options = [{**OPTIONS[0], "currency": "USD"}, OPTIONS[1], OPTIONS[2]]
    check("What is the price of Nadun Lamp, SKU NX1, before shipping?",
          required=["can’t confirm an exact LKR price"], forbidden=["1,275.50", "1,650.05"],
          items=[product(variants=options)])
    check("What is the price and stock of Nadun Lamp Blue option before shipping?",
          required=["Blue is in stock", "can’t confirm a current buyable price"],
          forbidden=["1,275.50", "1,650.05"], items=[product(variants=options)], action="product-answer")


@pytest.mark.parametrize("variants", [
    [],
    [{"id": "x", "size": "Standard", "availableStock": 4}],
    [{"id": "x", "size": "Standard", "sellingPriceMinor": 127550}],
    [{"id": "x", "size": "Standard", "sellingPriceMinor": "127550", "availableStock": 4}],
    [{"id": "x", "size": "Standard", "sellingPriceMinor": 127550.0, "availableStock": 4}],
])
def test_unavailable_structured_amount_or_inventory_never_falls_back_to_card_price(variants):
    check("How much is Nadun Lamp before shipping?", required=["can’t confirm a current buyable price"],
          forbidden=["1,980.00", "1,275.50"], items=[product(variants=variants)])


def test_explicit_non_usd_currency_choice_preserves_the_requested_currency_not_usd():
    check("What is the price and stock of Nadun Lamp Red option in LKR or EUR?",
          required=["Red is in stock", "lists prices in LKR", "can’t confirm a posted EUR price"],
          forbidden=["1,650.05", "1,980.00", "USD"], items=[product(variants=OPTIONS)], action="product-answer")


def test_marked_price_only_option_uses_the_exact_current_row():
    check("What is the exact price of Nadun Lamp Red option before shipping?",
          required=["Nadun Lamp · Red: LKR 1,650.05"], forbidden=["1,275.50", "1,980.00"],
          money=[165005], items=[product(variants=OPTIONS)])


@pytest.mark.parametrize("question", [
    "What is the exact price of Nadun Lamp Red option (SKU NX1) before shipping?",
    "What is the exact price of Nadun Lamp, SKU Red, before shipping?",
])
def test_price_only_explicit_sku_cannot_be_treated_as_a_different_or_conflicting_label(question):
    check(question, required=["option"], forbidden=["1,275.50", "1,650.05", "1,980.00"],
          items=[product(variants=OPTIONS)])


@pytest.mark.parametrize("requested", ["US$", "US $", "American dollars"])
def test_explicit_us_dollar_forms_keep_stock_but_never_relabel_an_amount(requested):
    question = f"What is the price and stock of Nadun Lamp Red option in {requested}?"
    request = item_money_question(question)
    assert (request.kind, request.requested_currency) == ("foreign-unit", "USD")
    check(question, required=["Red is in stock", "listed USD price or quote a conversion"],
          forbidden=["LKR", "1,650.05", "1,980.00", "LKR 300.00"],
          items=[product(variants=OPTIONS)], faq="This shop quotes 1 USD = LKR 300.00.",
          action="product-answer")


def test_currency_choice_with_a_dollar_symbol_is_same_public_denomination_not_a_quote():
    check("What is the price and stock of Nadun Lamp Red option in LKR or US$?",
          required=["Red is in stock", "lists prices in LKR", "can’t confirm a posted USD price"],
          forbidden=["1,650.05", "1,980.00"], items=[product(variants=OPTIONS)], action="product-answer")


def test_foreign_store_metadata_cannot_make_a_local_amount():
    check("What is the exact item price of Nadun Lamp in LKR before shipping?",
          required=["can’t confirm an exact LKR price"], forbidden=["1,275.50", "1,980.00"],
          items=[product()], currency="US$")


def test_positive_exact_item_frame_preserves_cents_current_option_and_no_freight_quote():
    check("What is the exact item price of Nadun Lamp before shipping?",
          required=["Nadun Lamp: LKR 1,275.50 per item, excluding shipping."],
          forbidden=["1,980.00"], money=[127550], items=[product()])
    check("What is the exact item price for Nadun Lamp, SKU NX2, before shipping?",
          required=["Nadun Lamp · Red: LKR 1,650.05"], forbidden=["1,275.50", "1,980.00"],
          money=[165005], items=[product(variants=OPTIONS)])
    check("What is the exact item price of Nadun Lamp, SKU NX1, Red option, before shipping?",
          required=["option"], forbidden=["1,275.50", "1,650.05", "1,980.00"],
          items=[product(variants=OPTIONS)])


@pytest.mark.parametrize("question", [
    "What is the exact item price of Nadun Lamp, including shipping to Galle?",
    "Which items have an exact item price under US$20 before shipping?",
    "My exact item price limit is LKR 2,000 before shipping. What are the options?",
])
def test_exact_item_price_frame_does_not_override_delivery_or_budget(question):
    assert item_money_question(question) is None


def test_negative_phrase_is_not_normalized_into_an_exact_price():
    request = item_money_question("I do not want the exact item price of Nadun Lamp before shipping. What about the colour?")
    assert request is None or item_money_reply(request, {"currency": "LKR"}, product(), "en") is None


def test_signed_meta_preserves_exact_stock_and_respects_requested_currency(channel_chat, monkeypatch):
    channel, store, sent, receive, path = channel_chat
    monkeypatch.setattr(public_chat_service, "session_catalog", lambda *_: {
        "business": {"name": "Fictional Money Shop", "currency": "LKR"},
        "products": [deepcopy(product(variants=OPTIONS))],
    })
    for name in ("storefront_intent", "generate_catalogue_answer", "conversation_language", "translate_chat_message",
                 "sync_ai_failure_notification", "delivery_quote"):
        monkeypatch.setattr(public_chat_service, name, lambda *_a, **_kw: pytest.fail("money turn left scope"))
    store.put(path, {**store.documents[path], "cart": [{"variantId": "one", "quantity": 1}],
                     "pendingVariantId": "one", "selectedProductId": "old-listing"})
    sender_path, = (key for key in store.documents if key.startswith(f"{channel}Conversations/") and key.count("/") == 1)
    menu = {"existing-control": {"text": "keep this control"}}
    expiry = datetime.now(timezone.utc) + timedelta(minutes=5)
    store.put(sender_path, {**store.documents[sender_path], "menu": menu, "menuExpiresAt": expiry})
    initial_state, initial_orders = _state(store, path), _orders(store)
    receive("fictional-currency-lkr", "Nadun Lamp Red option item price in LKR before shipping. Is it in stock?")
    local = _reply_text(channel, sent)
    assert "Red is in stock" in local and "LKR 1,650.05" in local
    sent.reset_mock()
    receive("fictional-currency-usd", "Nadun Lamp Red option item price in USD before shipping. Is it in stock?")
    unsupported = _reply_text(channel, sent)
    assert "Red is in stock" in unsupported and "can’t confirm a listed USD price" in unsupported
    assert "1,650.05" not in unsupported and "LKR" not in unsupported
    assert _state(store, path) == initial_state and _orders(store) == initial_orders
    assert store.documents[path]["selectedProductId"] == "old-listing"
    assert store.documents[sender_path]["menu"] == menu and store.documents[sender_path]["menuExpiresAt"] == expiry
    whatsapp_service.notify_seller_attention.assert_not_called()
