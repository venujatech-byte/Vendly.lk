"""Exact variants and one useful clarification through authenticated local routes."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest

from app.services import public_chat_service, whatsapp_service
from app.services.shopping_variant_choice import variant_request
from scripts import replay_lk_storefront as route
from test_meta_read_only_guards import _orders, _reply_text, _state, channel_chat  # noqa: F401
from test_whatsapp_pilot import pilot  # noqa: F401


def option(key, label, sku, stock, price=249550):
    return {"id": key, "size": label, "sku": sku, "availableStock": stock, "sellingPriceMinor": price}


ROWS = [
    option("nr-41", "EU 41", "NR-41", 0, 210000),
    option("nr-42", "EU 42", "NR-42", 17),
]
COLORS = [
    option("nr-dark", "Dark Grey", "NR-GRY", 3),
    option("nr-white", "White", "NR-WHT", 2),
    option("nr-42", "EU 42", "NR-42", 17),
]


def product(rows=ROWS, name="Nethra Runner", key="nethra"):
    return {"id": key, "name": name, "categoryName": "Fictional Shoes", "hasSizes": True,
            "availableStock": 500, "sellingPriceMinor": 285000, "variants": rows}


class VariantReplay(route.Replay):
    def __enter__(self):
        super().__enter__()
        self.external = []
        for name in (
            "storefront_intent", "generate_catalogue_answer", "conversation_language", "translate_chat_message",
            "sync_ai_failure_notification", "notify_seller_attention",
        ):
            def unexpected(*_args, method=name, **_kwargs):
                self.external.append(method)
                raise AssertionError(f"variant question must not invoke {method}")
            self.stack.enter_context(patch.object(self.service, name, unexpected))
        return self


def check(question, required, forbidden=(), *, locale="en", rows=ROWS, products=None, clarify=False):
    fixture = {
        "business": {"name": "Fictional Variant Shop"}, "products": [product(rows)] if products is None else products,
        "facts": {"sku": "Fixture public SKU choices."}, "selectedProductId": "other-card",
        "shownProductIds": ["other-card", "nethra"],
        "cart": [{"variantId": "unrelated-basket-line", "quantity": 1}],
        "customerDraft": {"deliveryNote": "saved unchanged"},
    }
    case = {"id": "readonly-option", "locale": locale, "intent": "readonly-variant", "question": question,
            "fixture": "variant", "signature": "variant", "expect": {
                "outcome": "clarify" if clarify else "supported", "facts": ["sku"], "mutation": "none",
                "actions": ["conversation" if clarify else "product-answer"], "productIds": [], "currentProductId": "other-card",
                "allText": list(required), "noneText": ["LKR", "17 units", "added to cart", *forbidden],
            }}
    with VariantReplay() as replay:
        result = replay.case(case, fixture)
        session = replay.store.documents[route.SESSION_DOC]
        assert session["lastShownProductIds"] == fixture["shownProductIds"]
        assert not session.get("recentTurns")
        assert not session.get("whatsappPendingHandoff")
    assert result["passed"], result
    assert result["replyLanguage"] == ("si" if locale == "si-Latn" else locale)
    assert all(value in result["reply"] for value in required)
    assert replay.external == []
    return result["reply"]


@pytest.mark.parametrize(("question", "phrase", "locale"), [
    ("I haven’t chosen a size. What’s this variant price of Nethra Runner?", "Which option", "en"),
    ("Nethra Runner එකේ මේ size එකේ මිල කීයද? මම තෝරලා නැහැ.", "මොන option එකද", "si"),
    ("Nethra Runner options dekak penawa. Mama select karala na, me variant eke cost eka mokakda?",
     "koi eka", "si-Latn"),
    ("Nethra Runner எந்த அளவு? இன்னும் தேர்வு செய்யவில்லை. இந்த வகையின் விலை என்ன?",
     "எந்த வகையைக் கேட்கிறீர்கள்", "ta"),
])
def test_unchosen_variant_asks_one_question_without_default_price(question, phrase, locale):
    reply = check(question, [phrase, "EU 41", "EU 42"], locale=locale, clarify=True)
    assert reply.count("?") == 1


def test_last_visible_live_variant_is_not_assumed_to_be_the_chosen_option():
    check("Nethra Runner eke me size eka kiyada? EU 41 hari EU 42 hari dekama options thiyenawa neda?",
          ["koi eka"], ["EU 41", "EU 42"], locale="si-Latn", rows=ROWS[1:], clarify=True)


def test_has_sizes_but_no_current_public_variants_does_not_quote_stale_options():
    check("Nethra Runner options dekak penawa. Mama select karala na, me variant eke cost eka mokakda?",
          ["koi eka"], ["EU 41", "EU 42"], locale="si-Latn", rows=(), clarify=True)


@pytest.mark.parametrize(("question", "required", "forbidden"), [
    ("Is the Nethra Runner size EU 42 in stock?", ["EU 42 is in stock"], ["EU 41"]),
    ("Is the Nethra Runner size EU 41 in stock?", ["EU 41 is listed but currently out of stock"], ["EU 42"]),
    ("Is the Nethra Runner size EU 44 in stock?", ["EU 44 isn’t among the currently listed options"],
     ["EU 42", "out of stock"]),
    ("Is SKU NR-42 in stock?", ["Nethra Runner · EU 42 is in stock"], ["EU 41"]),
])
def test_unlisted_available_and_true_zero_stock_are_distinct(question, required, forbidden):
    check(question, required, forbidden)


def test_size_does_not_pick_one_of_two_exact_skus_and_explicit_sku_disambiguates():
    rows = [option("regular", "EU 42", "NR42A", 0), option("wide", "EU 42", "NR42B", 8)]
    check("Is the Nethra Runner size EU 42 in stock?", ["Which SKU did you mean?"], rows=rows, clarify=True)
    check("Is Nethra Runner size EU 42, SKU NR42B, in stock?", ["EU 42 is in stock"],
          ["out of stock"], rows=rows)


def test_same_shop_other_product_sku_does_not_override_named_listing():
    other = product([option("other", "Red", "OTHER42", 3)], name="Aru Runner", key="aru")
    check("Is Nethra Runner SKU OTHER42 in stock?", ["SKU OTHER42 isn’t among the currently listed options"],
          ["Aru Runner", "Red is in stock"], products=[product(), other])


def test_whole_compound_color_beats_partial_colour_token():
    check("Is Nethra Runner Dark Grey colour in stock?", ["Dark Grey is in stock"],
          ["isn’t among", "White"], rows=COLORS)


def test_adjacent_options_are_same_listing_and_only_a_requested_dimension():
    check("Is Nethra Runner in Red? Any other colours in stock?",
          ["Red isn’t among the currently listed options", "Dark Grey / White"],
          ["EU 42"], rows=COLORS)
    check("Is Nethra Runner in Red available?", ["Red isn’t among the currently listed options"],
          ["Dark Grey", "White", "EU 42"], rows=COLORS)


@pytest.mark.parametrize("question", [
    "What is the exact price of Nethra Runner, SKU NR-42, before shipping?",
    "Compare both prices for the Nethra Runner EU 41 and EU 42 options.",
    "Add the Nethra Runner size EU 42 to my cart. Is it in stock?",
    "Change my size to EU 42. Is the Nethra Runner option in stock?",
    "How long does the Nethra Runner variant run at its lowest setting?",
])
def test_ordinary_prices_comparison_runtime_and_cart_do_not_enter_variant_read(question):
    assert variant_request(question) is None


def test_signed_channel_replies_preserve_cart_menu_and_seller_consent(channel_chat, monkeypatch):
    channel, store, sent, receive, session_path = channel_chat
    monkeypatch.setattr(public_chat_service, "session_catalog", lambda *_: {
        "business": {"name": "Fictional Variant Shop"}, "products": [deepcopy(product())],
    })
    for name in ("storefront_intent", "generate_catalogue_answer", "translate_chat_message",
                 "conversation_language", "notify_seller_attention", "sync_ai_failure_notification"):
        monkeypatch.setattr(public_chat_service, name, lambda *_a, **_kw: pytest.fail("variant read left its scope"))
    store.put(session_path, {**store.documents[session_path], "cart": [{"variantId": "existing", "quantity": 1}],
                             "selectedProductId": "other", "pendingVariantId": "existing",
                             "customerDraft": {"deliveryNote": "left unchanged"}})
    sender_path, = (path for path in store.documents if path.startswith(f"{channel}Conversations/") and path.count("/") == 1)
    menu = {"older-choice": {"text": "keep original"}}
    expiration = datetime.now(timezone.utc) + timedelta(minutes=5)
    store.put(sender_path, {**store.documents[sender_path], "menu": menu, "menuExpiresAt": expiration})
    before, orders = _state(store, session_path), _orders(store)
    for index, (question, phrase) in enumerate([
        ("Nethra Runner eka select karala na, me variant eke price eka kiyada?", "koi eka"),
        ("Nethra Runner size EU 44 in stock?", "isn’t among the currently listed options"),
    ]):
        sent.reset_mock()
        receive(f"variant-read-{index}", question)
        reply = _reply_text(channel, sent)
        assert phrase in reply and "LKR" not in reply and "17 units" not in reply
        assert _state(store, session_path) == before and _orders(store) == orders
        assert store.documents[sender_path]["menu"] == menu
        assert store.documents[sender_path]["menuExpiresAt"] == expiration
    whatsapp_service.notify_seller_attention.assert_not_called()
