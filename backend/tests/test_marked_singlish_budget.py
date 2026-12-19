"""Ordinary marked Singlish budgets through local storefront and signed mocks."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone

import pytest

from app.services import public_chat_service, whatsapp_service
from app.services.shopping_local_budget import marked_singlish_budget_question
from scripts import replay_lk_storefront as route
from test_local_price_ceilings import CATALOGUE, LocalBudgetReplay
from test_meta_read_only_guards import _orders, _reply_text, channel_chat  # noqa: F401
from test_whatsapp_pilot import pilot  # noqa: F401


INCLUSIVE = "Power bank ekak balanne. Rs. 2,000.50 wadi wenna ba, stock thiyena options monawada?"
EXCLUSIVE = "Power bank ekak balanne. LKR 2,000.50 ta aduwen stock thiyena options monawada?"
BUYABLE = ["twin", "exact", "decimal"]


@pytest.mark.parametrize(("question", "inclusive", "ceiling"), [
    (INCLUSIVE, True, 200050),
    (EXCLUSIVE, False, 200049),
    ("Power bank ekak balanne. Rs 2000.50ta wada aduwen, stock thiyena options monawada?", False, 200049),
])
def test_two_whole_frames_require_exact_seller_category_and_keep_integer_cents(question, inclusive, ceiling):
    frame = marked_singlish_budget_question(question)
    assert frame and frame.amount_minor == 200050 and frame.inclusive is inclusive
    assert frame.bind(["PowerBanks", "Cables"]).ceiling_minor == ceiling
    assert frame.bind(["Portable Chargers"]) is None
    assert frame.bind(["PowerBanks", "Power Banks"]) is None


@pytest.mark.parametrize("question", [
    INCLUSIVE.replace("Rs.", "US$"),
    INCLUSIVE.replace("Rs.", "USD"),
    INCLUSIVE.replace("2,000.50", "0"),
    INCLUSIVE.replace("2,000.50", "-2,000.50"),
    INCLUSIVE.replace("2,000.50", "20,00.50"),
    INCLUSIVE.replace("2,000.50", "2,000.501"),
    INCLUSIVE.replace("2,000.50", "2,000.50 or Rs 2,500"),
    INCLUSIVE.replace("2,000.50", "2,000.50 or USD 7"),
    INCLUSIVE.replace("stock", "USB-C charging"),
    INCLUSIVE.replace("stock", "delivery ekath ekka stock"),
    INCLUSIVE.replace("stock", "kalin pennapu stock"),
    INCLUSIVE + " Cart ekata add karanna.",
    "Rs 2,000.50 wadi wenna ba, stock thiyena options monawada?",
    "Uda pennapu PowerBanks deken aduma gaana mokakda?",
    "Power bank ekak balanne. Rs 2,000.50 and Rs 1,000 ta aduwen, stock thiyena options monawada?",
])
def test_unverified_amounts_or_other_buyer_constraints_do_not_enter_this_route(question):
    assert marked_singlish_budget_question(question) is None


def _storefront(question, expected, *, currency="LKR", faq="", products=None):
    fx = {
        "business": {"name": "Fictional Budget Shop", "currency": currency, "storefrontFaq": faq},
        "products": deepcopy(CATALOGUE if products is None else products),
        "shownProductIds": ["over", "other"], "previousShownProductIds": ["twin"],
        "selectedProductId": "other", "detailProductId": "other",
        "cart": [{"variantId": "one-cent-under", "quantity": 2}],
        "customerDraft": {"deliveryNote": "unchanged fictional draft"},
    }
    case = {
        "id": "marked-singlish", "locale": "si-Latn", "intent": "budget", "question": question, "fixture": "marked",
        "expect": {"outcome": "supported", "facts": [], "mutation": "none", "productIds": expected,
                   "actions": ["show-category" if expected else "conversation"], "currentProductId": "other"},
    }
    with LocalBudgetReplay() as replay:
        result = replay.case(case, fx)
        assert result["passed"], result
        assert not replay.external
        assert not replay.network_attempts and not replay.domain_attempts
        session = replay.store.documents[route.SESSION_DOC]
        for field in ("cart", "customerDraft", "selectedProductId", "detailProductId", "previousShownProductIds"):
            assert session[field] == fx[field]
        assert session["lastShownProductIds"] == fx["shownProductIds"]
        assert not session.get("recentTurns")
        return deepcopy(replay.payload)


@pytest.mark.parametrize(("question", "expected", "required"), [
    (INCLUSIVE, BUYABLE, "LKR 2,000.50 wenakan"),
    (EXCLUSIVE, ["twin", "exact"], "LKR 2,000.50ta aduwen"),
    (INCLUSIVE.replace("2,000.50", "0.01"), [], "LKR 0.01"),
])
def test_actual_storefront_filters_by_buyable_price_without_selecting_or_mutating(question, expected, required):
    body = _storefront(question, expected)
    assert required in body["message"]
    assert "Fictional Model" not in body["message"]  # web cards already present the names
    cards = {item["id"]: item for item in body["products"]}
    if "twin" in cards:
        assert cards["twin"]["sellingPriceMinor"] == 199999
        assert [row["id"] for row in cards["twin"]["variants"]] == ["one-cent-under", "exact-major"]
    assert not any(row["id"] in {"next-cent", "sold-out-bait"}
                   for item in cards.values() for row in item.get("variants", []))


def test_sized_listing_with_no_buyable_variant_cannot_use_a_stale_headline():
    phantom = {**CATALOGUE[0], "id": "phantom", "name": "Fictional Phantom",
               "hasSizes": True, "variants": [], "sellingPriceMinor": 1}
    _storefront(INCLUSIVE, BUYABLE, products=[*CATALOGUE, phantom])


@pytest.mark.parametrize("currency,faq,where", [
    ("USD", "", None),
    ("LKR", "This shop lists prices in EUR.", None),
    ("LKR", "", "product"),
    ("LKR", "", "variant"),
])
def test_cannot_relabel_foreign_or_conflicting_prices_as_lkr(currency, faq, where):
    products = deepcopy(CATALOGUE)
    if where == "product":
        products[0]["currency"] = "EUR"
    if where == "variant":
        products[0]["variants"][1]["currency"] = "EUR"
    response = _storefront(INCLUSIVE, [], currency=currency, faq=faq, products=products)
    assert "LKR mila thahawuru karanna ba" in response["message"]
    assert "2,000.50" not in response["message"]


def test_signed_channels_get_useful_text_without_replacing_existing_menu(channel_chat, pilot, monkeypatch):
    channel, store, sent, receive, session = channel_chat
    stamp = f"{channel}LastInboundAt"
    row = store.documents[session]
    store.put(session, {**row, stamp: datetime.now(timezone.utc) - timedelta(seconds=30), "state": "browsing",
                        "lastShownProductIds": ["above"], "selectedProductId": "above",
                        "cart": [{"variantId": "one-cent-under", "quantity": 1}]})
    before = deepcopy(store.documents[session])
    sender, = (path for path in store.documents
               if path.startswith(f"{channel}Conversations/") and path.count("/") == 1)
    menu = {"existing": {"text": "show products"}}
    expiry = datetime.now(timezone.utc) + timedelta(minutes=5)
    store.put(sender, {**store.documents[sender], "menu": menu, "menuExpiresAt": expiry})
    monkeypatch.setattr(public_chat_service, "session_catalog", lambda *_args: {
        "business": {"name": "Fictional Budget Shop", "currency": "LKR"}, "products": deepcopy(CATALOGUE),
    })
    receive("signed-fixture-marked-budget", INCLUSIVE)
    sent.assert_called_once()
    content = _reply_text(channel, sent)
    assert "Fictional Model twin: LKR 1,999.99 idala" in content
    assert "Fictional Model decimal: LKR 2,000.50 idala" in content
    assert "Fictional Model above" not in content
    assert store.documents[session][stamp] > before[stamp]
    chat_log_fields = {"lastMessage", "lastMessageRole", "hiddenFromSellerInbox", stamp}
    assert {key: value for key, value in store.documents[session].items() if key not in chat_log_fields} == {
        key: value for key, value in before.items() if key not in chat_log_fields
    }
    assert store.documents[sender]["menu"] == menu and store.documents[sender]["menuExpiresAt"] == expiry
    assert not _orders(store)
    whatsapp_service.notify_seller_attention.assert_not_called()
