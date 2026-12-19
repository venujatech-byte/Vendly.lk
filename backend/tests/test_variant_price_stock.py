"""One or two current variants can answer prices and qualitative stock together."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone

import pytest

from app.services import public_chat_service, whatsapp_service
from app.services.shopping_variant_choice import variant_request
from scripts import replay_lk_storefront as route
from test_meta_read_only_guards import _orders, _reply_text, _state, channel_chat  # noqa: F401
from test_readonly_variant_choice import VariantReplay, option, product
from test_whatsapp_pilot import pilot  # noqa: F401

ROWS = [
    option("red", "Red", "NR-R1", 17, 127550),
    option("blue", "Blue", "NR-B2", 0, 165005),
]


def check(question, required, *, locale="en", amounts=(), rows=ROWS, products=None, clarify=False,
          currency="LKR", forbidden=()):
    contents = list(rows)
    fixture = {
        "business": {"name": "Fictional Variant Shop", "currency": currency},
        "products": [product(contents)] if products is None else products,
        "facts": {"offer": "Current fictional listing options."},
        "selectedProductId": "old-card",
        "shownProductIds": ["old-card", "nethra"],
        "cart": [{"variantId": "old-line", "quantity": 1}],
        "customerDraft": {"deliveryNote": "unchanged"},
    }
    case = {"id": "price-stock", "locale": locale, "intent": "variant-price-stock", "question": question,
            "fixture": "variant", "signature": "variant", "expect": {
                "outcome": "clarify" if clarify else "supported", "facts": ["offer"], "mutation": "none",
                "actions": ["conversation" if clarify else "product-answer"], "productIds": [],
                "moneyMinor": list(amounts), "allText": list(required),
                "noneText": ["17 units", "added to cart", *forbidden], "currentProductId": "old-card",
            }}
    with VariantReplay() as replay:
        result = replay.case(case, fixture)
        session = replay.store.documents[route.SESSION_DOC]
        assert session["lastShownProductIds"] == fixture["shownProductIds"]
        assert not session.get("recentTurns") and not session.get("whatsappPendingHandoff")
    assert result["passed"], result
    assert all(value in result["reply"] for value in required)
    assert replay.external == []
    return result["reply"]


@pytest.mark.parametrize(("question", "locale", "buyable", "posted"), [
    ("Can you compare the price and stock for Red and Blue options of Nethra Runner?", "en",
     "is in stock. Price:", "Posted price: LKR 1,650.05 (not currently buyable)"),
    ("Nethra Runner එකේ Red සහ Blue options වල මිල සහ stock දෙකම කියන්න?", "si",
     "දැනට stock තියෙනවා. මිල:", "ලැයිස්තුගත මිල: LKR 1,650.05 (දැනට ගන්න බැහැ)"),
    ("Nethra Runner Red saha Blue options price ekai stock ekai wen wenama kiyanna?", "si-Latn",
     "danata stock thiyenawa. Price eka:", "Listing price eka: LKR 1,650.05 (dan ganna ba)"),
    ("Nethra Runner Red மற்றும் Blue வகைகளின் விலை மற்றும் கையிருப்பு என்ன?", "ta",
     "இப்போது இருப்பில் உள்ளது. விலை:", "பட்டியலிடப்பட்ட விலை: LKR 1,650.05 (இப்போது வாங்க முடியாது)"),
])
def test_pair_has_individually_grounded_minor_prices_and_stock_in_four_locales(question, locale, buyable, posted):
    reply = check(question, [buyable, posted], locale=locale, amounts=[127550, 165005])
    lines = reply.splitlines()
    assert len(lines) == 2
    assert "Red" in lines[0] and "LKR 1,275.50" in lines[0]
    assert "Blue" in lines[1] and "LKR 1,650.05" in lines[1]


@pytest.mark.parametrize("model,variant,minor", [
    ("Wela Commute", "Graphite", 649000), ("Nelu Sip", "Mint", 329000), ("Savi Metro", "Navy", 725000),
])
def test_sinhala_explicit_stock_addendum_does_not_drop_the_single_exact_price(model, variant, minor):
    # Current synthetic listing has a distinct advertised base. Only the
    # named structured option can supply the requested price.
    subject = product([option("typed", variant, "ONE-01", 17, minor)], name=model)
    question = f"{model} එකේ {variant} version එකට item price එක කීයද? දැනට stock තියෙනවද?"
    check(question, [variant, "stock තියෙනවා. මිල:"], amounts=[minor], locale="si", products=[subject],
          forbidden=["LKR 2,850.00"])


def test_two_literal_skus_can_resolve_a_same_shop_pair_without_using_selected_card():
    check("What is the price and stock of SKU NR-R1 and SKU NR-B2?",
          ["Red is in stock", "Blue is listed but currently out of stock"], amounts=[127550, 165005])


def test_two_sku_and_compatible_colour_pairs_are_checked_separately():
    check("Nethra Runner Red (SKU NR-R1) and Blue (SKU NR-B2) options: price and stock?",
          ["Red is in stock", "Blue is listed but currently out of stock"], amounts=[127550, 165005])


def test_same_named_size_can_show_two_distinct_explicit_skus_without_merging_cycles():
    rows = [option("wide", "EU 42", "NR-WIDE", 1, 127550), option("narrow", "EU 42", "NR-NARROW", 0, 165005)]
    check("Nethra Runner size EU 42 (SKU NR-WIDE) and size EU 42 (SKU NR-NARROW): price and stock?",
          ["EU 42 (SKU NR-WIDE) is in stock", "EU 42 (SKU NR-NARROW) is listed but currently out of stock"],
          amounts=[127550, 165005], rows=rows)


def test_sku_and_colour_conflict_never_returns_a_price_or_inventory():
    check("Nethra Runner Red (SKU NR-B2) and Blue (SKU NR-R1) options: price and stock?",
          ["Which option"], forbidden=["LKR", "is in stock", "out of stock"], clarify=True)


def test_unlisted_colour_contradicts_a_known_sku_without_defaulting_to_it():
    check("Nethra Runner Green option (SKU NR-R1): what is the price and stock?",
          ["Which option"], forbidden=["LKR", "is in stock"], clarify=True)


def test_omitted_option_is_not_invented_or_replaced_with_a_visible_one():
    check("Nethra Runner Red and Green options, what is the price and stock for both?",
          ["Which option"], forbidden=["LKR", "Green is in stock", "Green is out of stock"], clarify=True)


def test_unknown_stock_cannot_make_a_listed_amount_buyable_or_reveal_counts():
    unknown = option("blue", "Blue", "NR-B2", None, 165005)
    check("What is the price and stock for Red and Blue options of Nethra Runner?",
          ["LKR 1,275.50", "can’t confirm current availability", "can’t confirm a current buyable price"],
          amounts=[127550], rows=[ROWS[0], unknown], forbidden=["LKR 1,650.05"])


def test_explicitly_excluded_listing_cannot_bind_even_a_known_variant():
    check("I don't mean Nethra Runner. What is the price and stock of this Red option?",
          ["Which exact listing"], forbidden=["LKR", "is in stock"], clarify=True)


def test_multiple_listings_ask_for_one_listing_without_pricing_or_picking():
    other = product([option("other", "Green", "O-1", 3, 180000)], name="Aru Runner", key="aru")
    check("Compare price and stock for the Red option of Nethra Runner and the Green option of Aru Runner?",
          ["Which exact listing"], forbidden=["LKR", "is in stock"], clarify=True, products=[product(ROWS), other])


def test_stock_only_and_stock_count_stay_qualitative():
    check("Is Nethra Runner Red option in stock?", ["Red is in stock"], forbidden=["LKR", "Blue"])
    check("Nethra Runner Red option how much stock is left?", ["Red is in stock"], forbidden=["LKR", "Blue"])
    check("Do not quote the price. Is the Red option of Nethra Runner in stock?",
          ["Red is in stock"], forbidden=["LKR", "Blue"])


def test_price_only_and_cart_requests_keep_their_existing_paths():
    assert variant_request("What are the exact prices of the Red and Blue options of Nethra Runner?") is None
    assert variant_request("Add the Red option of Nethra Runner to my cart and tell me its price and stock.") is None


def test_non_lkr_seller_does_not_get_labeled_with_a_converted_or_invented_amount():
    check("What is the price and stock for Red and Blue options of Nethra Runner?",
          ["Red is in stock", "Blue is listed but currently out of stock", "can’t confirm a current buyable price"],
          currency="USD", forbidden=["LKR", "USD 1,275.50"])



def test_signed_channels_keep_exact_mixed_reply_text_only_and_preserve_prior_menu(channel_chat, monkeypatch):
    channel, store, sent, receive, path = channel_chat
    monkeypatch.setattr(public_chat_service, "session_catalog", lambda *_: {
        "business": {"name": "Fictional Variant Shop"}, "products": [deepcopy(product(ROWS))],
    })
    for method in ("storefront_intent", "generate_catalogue_answer", "translate_chat_message",
                   "conversation_language", "notify_seller_attention", "sync_ai_failure_notification"):
        monkeypatch.setattr(public_chat_service, method, lambda *_a, **_kw: pytest.fail("mixed read left scope"))
    store.put(path, {**store.documents[path], "cart": [{"variantId": "old-variant", "quantity": 1}],
                     "pendingVariantId": "old-variant", "selectedProductId": "old-listing"})
    sender_path, = (key for key in store.documents if key.startswith(f"{channel}Conversations/") and key.count("/") == 1)
    previous_menu = {"existing-control": {"text": "keep this control"}}
    expires = datetime.now(timezone.utc) + timedelta(minutes=5)
    store.put(sender_path, {**store.documents[sender_path], "menu": previous_menu, "menuExpiresAt": expires})
    initial_state, initial_orders = _state(store, path), _orders(store)
    receive("synthetic-single-and-stock", "Nethra Runner Red option eka price eka kiyada? stock thiyenawada?")
    reply = _reply_text(channel, sent)
    assert "LKR 1,275.50" in reply and "stock thiyenawa" in reply
    assert "LKR 1,650.05" not in reply and "17 units" not in reply
    assert _state(store, path) == initial_state and _orders(store) == initial_orders
    assert store.documents[path]["selectedProductId"] == "old-listing"
    assert store.documents[sender_path]["menu"] == previous_menu
    assert store.documents[sender_path]["menuExpiresAt"] == expires
    whatsapp_service.notify_seller_attention.assert_not_called()
