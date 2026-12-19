"""Read-only localized stock-count limits and one exact consistent offer."""
from copy import deepcopy
from unittest.mock import Mock, patch

import pytest

from app.services import public_chat_service as service
from app.services.queued_stock_offer import STOCK_WATCH_CLAIM
from app.services.shopping_stock_count import stock_count_locale
from scripts import replay_lk_storefront as route
from test_local_stock_watch_stop import _leave_notice_pending
from test_meta_category_menu_retry import NEW, _event, _payload_menu, signed_local
from test_meta_read_only_guards import _reply_text
from test_meta_saved_stock_notice import NOTICE, _sent_texts, _watch
from test_readonly_variant_choice import VariantReplay, option, product
from test_whatsapp_pilot import pilot  # fixture dependency


LIMIT = {
    "en": "can’t share exact stock counts",
    "si": "තොගයේ ඉතිරි ගණන හරියටම කියන්න බැහැ.",
    "si-Latn": "Hariyata stock count eka kiyanna ba.",
    "ta": "கையிருப்பின் சரியான எண்ணிக்கையைப் பகிர முடியாது.",
}


def listing():
    red = {**option("red", "Red", "QA-R55", 17, 120055), "stockStatus": "in-stock"}
    blue = {**option("blue", "Blue", "QA-B04", 0, 110040), "stockStatus": "out-of-stock"}
    return {**product([red, blue], name="Palu Travel Bottle", key="bottle"),
            "status": "active", "stockStatus": "in-stock", "availableStock": 17}


@pytest.mark.parametrize("question,locale", [
    ("Product Palu Travel Bottle Red: ගබඩාවේ ඉතිරි ගණන හරියටම කීයද?", "si"),
    ("SKU QA-B04: stock ගණන කීයද?", "si"),
    ("Stock එක 12කට වැඩිද?", "si"),
    ("තොගයේ ඉතිරි ගණන කීයද?", "si"),
    ("Product Palu Travel Bottle Red: stock ganana keeyada?", "si-Latn"),
    ("SKU QA-R55: stock eke thiyena count eka kiyanna puluwanda?", "si-Latn"),
    ("Total stock ganana keeyada?", "si-Latn"),
    ("Product Palu Travel Bottle Red: கையிருப்பில் எத்தனை அலகுகள் உள்ளன?", "ta"),
    ("SKU QA-B04: கையிருப்பில் எத்தனை அலகுகள் மீதம் உள்ளன?", "ta"),
    ("கையிருப்பில் மொத்தம் எத்தனை பொருட்கள் இருக்கின்றன?", "ta"),
    ("Does SKU QA-R55 have more than 12 units in stock?", "en"),
    ("Does this option have at least 12 in stock?", "en"),
    ("SKU QA-R55: how many units are left in stock?", "en"),
    ("Product Palu Travel Bottle: tell me the exact stock count?", "en"),
    ("What is the exact stock count for SKU QA-R55?", "en"),
    ("Do you have at most 23 units in stock for SKU QA-R55?", "en"),
])
def test_count_only_is_a_local_abstention_with_no_catalogue_or_claim(question, locale):
    products = [product([option("old-line", "Small", "OTHER-1", 2)], name="Older model card", key="other"), listing()]
    fixture = {"business": {"name": "Fictional shop", "currency": "LKR"}, "products": products,
               "selectedProductId": "other", "shownProductIds": ["other", "bottle"],
               "cart": [{"variantId": "old-line", "quantity": 1}], "customerDraft": {"deliveryNote": "Preserve draft"},
               "facts": {"listed": "Current fictional public options."}}
    no_read = Mock(side_effect=AssertionError("Private stock count does not use the seller catalogue"))
    case = {"id": "private-stock-count", "locale": locale, "intent": "private-stock-count", "question": question,
            "fixture": "bottle", "signature": "fixture", "expect": {"outcome": "supported", "facts": ["listed"],
                "mutation": "none", "allText": [LIMIT[locale]],
                "noneText": ["LKR", "17 units", "17 left", "Fictional Plaza", "Palu Travel Bottle",
                             "Red", "Blue", "is in stock", "is out of stock"],
                "currentProductId": "other", "actions": ["conversation"], "productIds": []}}
    with VariantReplay() as replay, patch.object(service, "session_catalog", no_read):
        result = replay.case(case, fixture)
        session = replay.store.documents[route.SESSION_DOC]
        assert result["passed"], result
        assert result["replyLanguage"] == ("si" if locale == "si-Latn" else locale)
        assert result["readOnlyWorkflow"] == "stayed_read_only" and not replay.external
        assert not session.get("recentTurns") and not session.get("whatsappPendingHandoff")
        assert not session.get("availabilityWatch") and not session.get("availabilityOffer")
        assert session["lastShownProductIds"] == fixture["shownProductIds"]
        no_read.assert_not_called()


@pytest.mark.parametrize("question", [
    "Is SKU QA-R55 in stock?",
    "Palu Travel Bottle Red option එකේ price එක කීයද? stock තියෙනවද?",
    "How many caps are included in the box with Palu Travel Bottle?",
    "Is Palu Travel Bottle Red option available, regardless of how many units are left in stock?",
    "Please Check Palu Travel Bottle Red Availability And Tell Me The Exact Stock Count?",
    "Check The Red Option Availability And How Much Stock Is Left?",
    "Please Check Red Availability: Tell Me The Exact Stock Count?",
    "Please Check Palu Travel Bottle Red Availability And Stock Ganana Kiyanna?",
    "Please Check Palu Travel Bottle Red Availability And stock ganana kiyanna?",
    "Please Check Palu Travel Bottle Red Availability And ගබඩාවේ ඉතිරි ගණන කීයද?",
    "Please Check Palu Travel Bottle Red Availability And கையிருப்பில் எத்தனை அலகுகள் உள்ளன?",
    "Palu Travel Bottle Red: stock ganana keeyada?",
    "Palu Travel Bottle Red stock ganana keeyada?",
    "Palu Travel Bottle Red வகையில் கையிருப்பில் எத்தனை அலகுகள் உள்ளன?",
    "Palu Travel Bottle ගබඩාවේ ඉතිරි ගණන කීයද?",
    "Palu Travel Bottle eke stock count eka danaganna one na, Red ganna thiyenawada?",
    "Palu Travel Bottle එකේ stock ගණන කියන්න එපා, Red එක ගන්න තියෙනවද?",
    "I don't want to know the exact stock count, just tell me if the Red option is available?",
    "Is the Palu Travel Bottle made of stainless steel, and what is the stock count?",
    "Do you have enough to pack my existing order?",
    "Palu Travel Bottle eke stock ganana keeyada? order ekak neme",
    "How many red bottles are in stock for SKU QA-R55 and are they food-safe?",
    "Please show the exact price and how many red bottles are in stock for SKU QA-R55?",
    "What is the exact stock count?\nCan I collect this at the shop?",
    "Do you have enough to send 12 for my event?",
    "Can you confirm whether the amount in stock covers my order?",
    "මෙම කෝප්පය පෙට්ටියේ කීයක් තියෙනවද?",
    "කීයද ගණන?",
    "How many red bottles are in stock? Could I order now?",
    "Palu Travel Bottle box eke thiyena count eka kiyanna puluwanda?",
    "Palu Travel Bottle Red thiyena count eka kiyanna puluwanda, ganna kalin balanne",
    "Can I order four Palu Travel Bottles? What is the stock count?",
    "Order fourteen Palu Travel Bottles and tell me the stock count.",
    "What is the stock count? Is it suitable for a child?",
    "What material is it? What is the stock count?",
    "Packet එකක clips කීයක් දෙනවද? Shop එකේ මුළු stock ගාණ අහන්නේ නෑ.",
    "Palu Travel Bottle එකේ තොග ගණන අහන්නේ නැහැ. Red එක ගන්න තියෙනවද?",
    "How many ports are on the left of the laptop?",
    "How many payments are left on this order?",
    "Please order 3 Palu Travel Bottles; how many are left in stock?",
    "Don't need the exact stock count. Is the Red option in stock?",
    "Will my stock watch notify me about inventory counts?",
    "stop alerts", "alerts nawaththanna", "confirm order", "change order", "notify me",
])
def test_availability_price_checkout_control_and_contents_are_not_private_count_requests(question):
    assert stock_count_locale(question) is None


@pytest.mark.parametrize("question,locale", [
    ("Product Palu Travel Bottle Red: stock ganana keeyada?", "si-Latn"),
    ("SKU QA-B04: கையிருப்பில் எத்தனை அலகுகள் உள்ளன?", "ta"),
])
def test_signed_stock_count_has_no_card_or_provider_and_preserves_the_active_menu(signed_local, monkeypatch, question, locale):
    channel, store, sent, receive, _answer, sender, session = signed_local
    assert receive("synthetic-before-private-stock-count", NEW).status_code == 200
    assert _payload_menu(sent)
    _watch(store, session)
    keys = ("menu", "menuExpiresAt", "menuProviderAccepted")
    menu = {key: deepcopy(store.documents[sender].get(key)) for key in keys}
    stored = deepcopy(store.documents[session])
    forbidden = Mock(side_effect=AssertionError("Stock-count limits do not invoke an optional provider or seller"))
    for operation in ("session_catalog", "storefront_intent", "generate_catalogue_answer", "conversation_language", "translate_chat_message",
                      "notify_seller_attention", "claim_availability_alert"):
        monkeypatch.setattr(service, operation, forbidden)
    sent.reset_mock()
    assert receive("synthetic-exact-private-stock-count", question).status_code == 200
    reply = _reply_text(channel, sent)
    assert LIMIT[locale] in reply and "LKR" not in reply and "17" not in reply
    assert not _payload_menu(sent)
    assert {key: store.documents[sender].get(key) for key in keys} == menu
    for key in ("cart", "state", "customerDraft", "paymentReceiptDraft", "orderId", "recentTurns",
                "availabilityWatch", "availabilityOffer", STOCK_WATCH_CLAIM, "whatsappPendingHandoff"):
        assert store.documents[session].get(key) == stored.get(key)
    forbidden.assert_not_called()


def test_signed_count_does_not_cancel_an_already_queued_notice(signed_local, monkeypatch):
    channel, store, sent, receive, _answer, sender, session = signed_local
    pending = _leave_notice_pending(signed_local)
    claim = deepcopy(store.documents[session][STOCK_WATCH_CLAIM])
    prior_menu = {key: deepcopy(store.documents[sender][key])
                  for key in ("menu", "menuExpiresAt", "menuProviderAccepted")}
    question = "Total stock ganana keeyada?"
    forbidden = Mock(side_effect=AssertionError("An exact count cannot re-claim a notice or call a provider"))
    for operation in ("session_catalog", "storefront_intent", "generate_catalogue_answer", "translate_chat_message",
                      "notify_seller_attention", "claim_availability_alert"):
        monkeypatch.setattr(service, operation, forbidden)
    assert receive("synthetic-count-does-not-stop-watch", question).status_code == 200
    assert len(_sent_texts(sent)) == 1 and LIMIT["si-Latn"] in _sent_texts(sent)[0]
    assert not _payload_menu(sent) and store.documents[session][STOCK_WATCH_CLAIM] == claim
    assert {key: store.documents[sender][key] for key in prior_menu} == prior_menu
    assert _event(store, sender, channel, pending)["state"] == "ready"
    sent.reset_mock()
    assert receive(pending, NEW).status_code == 200
    assert _sent_texts(sent) == [NOTICE] and not _payload_menu(sent)
    assert _event(store, sender, channel, pending)["state"] == "sent"
    forbidden.assert_not_called()
