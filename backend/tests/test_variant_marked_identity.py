"""Explicit option identities never inherit a neighbouring currency or stock fact."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone

import pytest

from app.services import public_chat_service
from app.services.shopping_variant_choice import variant_request
from test_meta_read_only_guards import _orders, _reply_text, _state, channel_chat  # noqa: F401
from test_variant_price_stock import check, option, product
from test_whatsapp_pilot import pilot  # noqa: F401


DENY_PRICE_OR_STOCK = ["LKR", "is in stock", "out of stock", "stock තියෙනවා",
                       "stock thiyenawa", "இப்போது இருப்பில் உள்ளது"]


@pytest.mark.parametrize(("question", "locale", "clarification"), [
    ("Nethra Runner, Red and Teal options: price and stock?", "en", "Which option"),
    ("Nethra Runner, Red, Blue and Teal options: price and stock?", "en", "Which option"),
    ("Nethra Runner options: Red and Teal; price and stock?", "en", "Which option"),
    ("Nethra Runner Ocean Blue colour (SKU NR-B2): price and stock?", "en", "Which option"),
    ("What is the price and stock of the Teal colour (SKU NR-R1) for Nethra Runner?", "en", "Which option"),
    ("Nethra Runner size Wide (SKU NR-R1): price and stock?", "en", "Which option"),
    ("Nethra Runner Red (SKU NR-R1) and Teal (SKU NR-B2) options: price and stock?", "en", "Which option"),
    ("Nethra Runner Teal colour (SKU NR-R1), is it in stock?", "en", "Which option"),
    ("Nethra Runner ටීල් පාට (SKU NR-R1) මිල සහ stock කියන්න?", "si", "මොන option"),
    ("Nethra Runner Teal paata (SKU NR-R1) price ekai stock ekai kiyada?", "si-Latn", "koi eka"),
    ("Nethra Runner நீலப்பச்சை நிறம் (SKU NR-R1) விலை மற்றும் கையிருப்பு என்ன?", "ta", "எந்த வகையைக்"),
    ("Nethra Runner Red සහ ටීල් පාටවල මිල සහ stock කියන්න?", "si", "මොන option"),
    ("Nethra Runner Red மற்றும் நீலப்பச்சை நிறங்கள்: விலை மற்றும் கையிருப்பு என்ன?", "ta", "எந்த வகையைக்"),
])
def test_unknown_explicit_label_is_not_dropped_or_bound_to_wrong_sku(question, locale, clarification):
    check(question, [clarification], locale=locale, forbidden=DENY_PRICE_OR_STOCK, clarify=True)


@pytest.mark.parametrize(("question", "locale", "clarification"), [
    ("Not SKU NR-R1. What is the price and is it in stock?", "en", "Which listing and exact option"),
    ("Nethra Runner, not SKU NR-R1: price and stock?", "en", "Which option"),
    ("Nethra Runner, not SKU NR-R1: what is the price?", "en", "Which option"),
    ("Nethra Runner Red option, not SKU NR-R1: price and stock?", "en", "Which option"),
    ("Nethra Runner SKU NR-R1, not SKU NR-R1: price and stock?", "en", "Which option"),
    ("SKU NR-R1 නෙවෙයි. මිල කීයද, stock තියෙනවද?", "si", "මොන listing"),
    ("SKU NR-R1 nemei. Price eka kiyada, stock thiyenawada?", "si-Latn", "Mona listing"),
    ("SKU NR-R1 வேண்டாம். விலை மற்றும் கையிருப்பு என்ன?", "ta", "எந்தப் பட்டியலில்"),
])
def test_excluded_sku_is_not_a_listing_or_stock_anchor(question, locale, clarification):
    check(question, [clarification], locale=locale, forbidden=DENY_PRICE_OR_STOCK, clarify=True)


def test_excluded_sku_has_no_global_lookup_input():
    request = variant_request("Not SKU NR-R1, is the option available and what is the price?")
    assert request.excluded_skus == ("nr-r1",)
    assert not request.all_skus and request.sku is None


def test_positive_sku_after_an_exclusion_is_still_exact():
    check("Nethra Runner: not SKU NR-R1, SKU NR-B2 instead. What's the price and stock?",
          ["Blue is listed but currently out of stock", "LKR 1,650.05"], amounts=[165005],
          forbidden=["LKR 1,275.50", "Red is in stock"])


def test_control_with_open_vocab_seller_colour_matched_exactly():
    teal = option("teal", "Teal", "NR-T3", 4, 180025)
    check("Nethra Runner Red (SKU NR-R1) and Teal (SKU NR-T3) options: price and stock?",
          ["Red is in stock", "Teal is in stock", "LKR 1,275.50", "LKR 1,800.25"],
          rows=[option("red", "Red", "NR-R1", 17, 127550), teal], amounts=[127550, 180025])


@pytest.mark.parametrize(("question", "locale", "availability"), [
    ("Nethra Runner රතු පාට (SKU NR-R1) මිල සහ stock කියන්න?", "si", "stock තියෙනවා"),
    ("Nethra Runner சிவப்பு நிறம் (SKU NR-R1) விலை மற்றும் கையிருப்பு என்ன?", "ta", "இப்போது இருப்பில் உள்ளது"),
])
def test_existing_local_color_alias_can_only_identify_its_exact_sku(question, locale, availability):
    check(question, [availability, "LKR 1,275.50"], amounts=[127550], locale=locale, forbidden=["LKR 1,650.05"])


def test_separate_price_and_availability_axes_do_not_get_reassigned():
    check("What is the price of Red and is the Blue option in stock for Nethra Runner?",
          ["Which option"], forbidden=DENY_PRICE_OR_STOCK, clarify=True)


def test_marker_hardening_leaves_both_signed_meta_channels_text_only(channel_chat, monkeypatch):
    channel, store, sent, receive, path = channel_chat
    rows = [option("red", "Red", "NR-R1", 17, 127550), option("blue", "Blue", "NR-B2", 0, 165005)]
    monkeypatch.setattr(public_chat_service, "session_catalog", lambda *_: {
        "business": {"name": "Fictional Variant Shop"}, "products": [deepcopy(product(rows))],
    })
    for method in ("storefront_intent", "generate_catalogue_answer", "translate_chat_message",
                   "conversation_language", "notify_seller_attention", "sync_ai_failure_notification"):
        monkeypatch.setattr(public_chat_service, method, lambda *_a, **_kw: pytest.fail("variant choice left scope"))
    store.put(path, {**store.documents[path], "cart": [{"variantId": "old-variant", "quantity": 1}],
                     "pendingVariantId": "old-variant", "selectedProductId": "old-listing"})
    sender_path, = (key for key in store.documents if key.startswith(f"{channel}Conversations/") and key.count("/") == 1)
    menu = {"existing-control": {"text": "keep this control"}}
    expiry = datetime.now(timezone.utc) + timedelta(minutes=5)
    store.put(sender_path, {**store.documents[sender_path], "menu": menu, "menuExpiresAt": expiry})
    state, orders = _state(store, path), _orders(store)
    receive("synthetic-variant-marker-conflict", "Nethra Runner Teal colour (SKU NR-R1): price and stock?")
    reply = _reply_text(channel, sent)
    assert "Which option" in reply and not any(bad in reply for bad in DENY_PRICE_OR_STOCK)
    assert _state(store, path) == state and _orders(store) == orders
    assert store.documents[sender_path]["menu"] == menu and store.documents[sender_path]["menuExpiresAt"] == expiry
