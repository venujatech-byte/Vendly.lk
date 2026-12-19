"""End-to-end tests for the storefront conversation state machine.

Every other test in this suite exercises an extracted pure helper. Nothing
covered `answer_public_message` itself, which is where the fourteen ordered
steps, the early returns and the state transitions actually live. A branch that
never gets reached, an early return that shadows a later one, or a `respond()`
that persists the wrong state would all pass the unit tests untouched.

Only real boundaries are faked: Firestore, the AI provider, and the other
services. The ordering under test is the production code.
"""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.services import public_chat_service
from app.services.public_chat_service import answer_public_message

# The state gate lives inside storefront_intent, so testing it needs the real
# implementation with only the AI boundary underneath faked.
REAL_STOREFRONT_INTENT = public_chat_service.storefront_intent
# The fixture stubs message saving out; the conversation-window tests need the
# real one, which writes through the fake Firestore reference.
REAL_SAVE_CHAT_MESSAGE = public_chat_service.save_chat_message


class FakeReference:
    """Applies writes back to the session dict, the way Firestore would."""

    def __init__(self, session):
        self.session = session

    def update(self, changes):
        self.session.update(changes)

    def set(self, changes, merge=False):
        self.session.update(changes)

    def collection(self, _name):
        return self

    def document(self, _name=None):
        return self


class FakeSnapshot:
    def __init__(self, session):
        self.id = "session-1"
        self.session = session
        self.reference = FakeReference(session)


def catalogue():
    return [
        {
            "id": "buds",
            "name": "GM2 Pro Earbuds",
            "categoryName": "Earbuds",
            "brand": "Lenovo",
            "sellingPriceMinor": 450000,
            "weightGrams": 300,
            "availableStock": 5,
            "description": "Black wireless earbuds.",
            "media": [],
            "variants": [
                {"id": "v-buds", "size": "", "availableStock": 5,
                 "sellingPriceMinor": 450000, "weightGrams": 300},
            ],
        },
        {
            "id": "shoes",
            "name": "Runner Shoes",
            "categoryName": "Shoes",
            "sellingPriceMinor": 900000,
            "weightGrams": 800,
            "availableStock": 3,
            "description": "Running shoes.",
            "media": [],
            "variants": [
                {"id": "v-s", "size": "S", "availableStock": 2,
                 "sellingPriceMinor": 900000, "weightGrams": 800},
                {"id": "v-xl", "size": "XL", "availableStock": 1,
                 "sellingPriceMinor": 950000, "weightGrams": 850},
            ],
        },
    ]


class FakeBusinessDatabase:
    """Provide the legacy business document or its requested field projection."""

    def __init__(self, bank):
        self.bank = bank

    def collection(self, _name):
        return self

    def document(self, _name):
        return self

    def get(self, field_paths=None):
        return FakeBusinessSnapshot(self.bank, field_paths=field_paths)


class FakeBusinessSnapshot:
    exists = True

    def __init__(self, bank, *, field_paths=None):
        self.bank = bank
        self.field_paths = field_paths

    def to_dict(self):
        fields = {"bankDetails": self.bank}
        if self.field_paths is None:
            return fields
        return {name: fields[name] for name in self.field_paths if name in fields}


class Chat:
    """Drives a conversation, carrying session state between turns."""

    def __init__(self, session, intent_holder):
        self.session = session
        self.intent_holder = intent_holder
        self.bank = {}

    def say(self, message, intent=None, **fields):
        self.intent_holder["value"] = (
            {"intent": intent, "language": "en", **fields} if intent else {}
        )
        return answer_public_message(
            FakeBusinessDatabase(self.bank),
            "session-1",
            "token",
            {"message": message},
        )

    @property
    def state(self):
        return self.session.get("state")

    @property
    def cart(self):
        return self.session.get("cart", [])


@pytest.fixture
def chat(monkeypatch):
    session = {
        "businessId": "biz",
        "state": "browsing",
        "status": "active",
        "cart": [],
        "customerDraft": {},
        "language": "en",
        "aiPaused": False,
    }
    snapshot = FakeSnapshot(session)
    intent_holder = {"value": {}}
    products = catalogue()

    patches = {
        "authorize_public_chat_session": lambda *a, **k: (snapshot, session),
        # Keep real message saves on fake Firestore instead of contacting live RTDB.
        "get_rtdb_reference": lambda *a, **k: None,
        "save_chat_message": lambda *a, **k: None,
        "session_catalog": lambda *a: {"business": {"name": "VS Tech", "storefrontFaq": ""},
                                       "products": products},
        "storefront_intent": lambda *a: intent_holder["value"],
        "sync_ai_failure_notification": lambda *a: None,
        # Evaluated as an argument to the call above, so it runs even when that
        # call is patched out - and it reads current_app.
        "ai_status": lambda: {"failure": None},
        "translate_chat_message": lambda text, _language: text,
        "detect_chat_language": lambda _message: None,
        "generate_product_answer": lambda *a, **k: None,
        "generate_catalogue_answer": lambda *a, **k: None,
        "generate_comparison_answer": lambda *a, **k: None,
        "notify_seller_attention": lambda *a, **k: None,
        "latest_order_for_session": lambda *a: None,
        "describe_missing_variant": lambda *a: "Runner Shoes (size XL)",
        "list_public_product_reviews": lambda *a: [],
        "list_public_seller_reviews": lambda *a: [],
        "recommend_couriers": lambda _db, _biz, weight, _district: [
            {
                "courier": {"id": "c1", "name": "Koombiyo", "extraKgPriceMinor": 10000,
                            "districtFirstKgPricesMinor": {"colombo": 45000}},
                "deliveryFeeMinor": 45000,
                "score": 90.0,
            },
        ],
    }
    for name, replacement in patches.items():
        monkeypatch.setattr(public_chat_service, name, replacement)

    return Chat(session, intent_holder)


def test_a_product_question_does_not_touch_the_cart(chat):
    chat.say("do you have GM2 pro?", intent="product_question", productQuery="GM2 pro")

    # Asking about a product must never order it.
    assert chat.cart == []
    assert chat.state == "browsing"


@pytest.mark.parametrize("link,expected", [("shoe-link", "shoes"), ("foreign-link", "buds")])
def test_shared_chat_product_link_context_is_limited_to_this_stores_catalogue(chat, monkeypatch, link, expected):
    # A new product link may change the subject, but never resolve another seller's product.
    products = catalogue()
    products[1]["shortCode"] = "shoe-link"
    monkeypatch.setattr(public_chat_service, "session_catalog", lambda *_: {"products": products, "business": {"name": "VS Tech"}})
    chat.session.update({"sharedConversation": True, "selectedProductId": "buds"})
    chat.intent_holder["value"] = {"intent": "product_question", "language": "en"}
    response = answer_public_message(FakeBusinessDatabase(chat.bank), "session-1", "token", {
        "message": "tell me about this product", "productCode": link,
    })
    assert response["product"]["id"] == expected
    assert chat.cart == []


def test_a_product_link_does_not_override_a_newly_discussed_product_on_every_turn(chat, monkeypatch):
    products = catalogue()
    products[0]["shortCode"] = "buds-link"
    monkeypatch.setattr(public_chat_service, "session_catalog", lambda *_: {"products": products, "business": {"name": "Test shop"}})
    chat.session.update({"sharedConversation": True, "selectedProductId": "buds"})
    chat.intent_holder["value"] = {"intent": "product_question", "language": "en"}

    def ask(message):
        return answer_public_message(FakeBusinessDatabase(chat.bank), "session-1", "token", {
            "message": message, "productCode": "buds-link",
        })

    assert ask("Are the Runner Shoes waterproof?")["product"]["id"] == "shoes"
    assert ask("How much are they?")["product"]["id"] == "shoes"
    assert chat.cart == []


def test_ordering_asks_the_quantity_before_adding_anything(chat):
    reply = chat.say("mata GM2 pro ona", intent="start_order",
                     productQuery="GM2 pro", quantity=0, quantityMode="total")

    assert chat.state == "awaiting-item-quantity"
    assert chat.cart == []
    assert "How many" in reply["message"]

    reply = chat.say("2", intent="set_quantity", quantity=2, quantityMode="total")

    assert chat.cart == [{"variantId": "v-buds", "quantity": 2}]
    assert chat.state == "browsing"


@pytest.mark.parametrize("command, intent", [("skip", None), ("Cancel!", None), ("cancel this item", "cancel_order")])
def test_skipping_quantity_keeps_the_rest_of_the_cart(chat, command, intent):
    chat.session.update({
        "cart": [{"variantId": "v-xl", "quantity": 1}],
        "orderId": "previous-order",
    })
    prompt = chat.say("I want GM2 Pro Earbuds", intent="start_order", productQuery="GM2 pro")
    assert chat.state == "awaiting-item-quantity"
    assert "skip" in prompt["suggestions"]
    assert chat.session["pendingVariantId"] == "v-buds"

    reply = chat.say(command, intent=intent)

    assert reply["state"] == "browsing"
    assert "skipped that item" in reply["message"]
    assert chat.cart == [{"variantId": "v-xl", "quantity": 1}]
    assert chat.session["pendingVariantId"] == ""
    assert chat.session["orderId"] == "previous-order"


def test_a_stated_quantity_skips_the_question(chat):
    chat.say("mata GM2 pro dekak ona", intent="start_order",
             productQuery="GM2 pro", quantity=2, quantityMode="total")

    # They already answered it; asking again is friction.
    assert chat.state == "browsing"
    assert chat.cart == [{"variantId": "v-buds", "quantity": 2}]


def test_ordering_by_brand_alone_lists_that_brand(chat):
    # "I want to order Lenovo" resolves no single product and no category, so
    # it reached the brand fallback - which read `requested_brand` a hundred
    # lines before it was assigned. Live, that was a 500, not a wrong answer.
    reply = chat.say("I want to order Lenovo", intent="start_order",
                     productQuery="Lenovo")

    assert "Lenovo" in reply["message"]
    assert [item["id"] for item in reply["products"]] == ["buds"]


def test_show_my_cart_lists_what_is_in_it(chat):
    chat.say("mata GM2 pro ekak ona", intent="start_order",
             productQuery="GM2 pro", quantity=2, quantityMode="total")

    # "show my cart" names no product, so it was resolved as one, matched
    # nothing, and the customer was asked which product they meant - while
    # holding a cart the bot could simply have read out.
    reply = chat.say("show my cart", intent="show_cart")

    assert "GM2" in reply["message"]
    assert "2 x" in reply["message"]
    assert "did not catch" not in reply["message"]


def test_an_empty_cart_says_so_rather_than_asking_which_product(chat):
    reply = chat.say("what is in my cart", intent="show_cart")

    assert "empty" in reply["message"].lower()


def test_the_cart_question_survives_the_ai_being_down(chat):
    chat.say("mata GM2 pro ekak ona", intent="start_order",
             productQuery="GM2 pro", quantity=1, quantityMode="total")

    # No intent at all is what a rate-limited provider returns. The phrase
    # match has to carry it, or the feature dies exactly when the shop is busy.
    reply = chat.say("show my cart", intent=None)

    assert "GM2" in reply["message"]


def test_a_stated_quantity_replaces_rather_than_accumulates(chat):
    chat.say("mata GM2 pro ekak ona", intent="start_order",
             productQuery="GM2 pro", quantity=1, quantityMode="total")
    chat.say("meken mata 3k ona", intent="start_order",
             productQuery="GM2 pro", quantity=3, quantityMode="total")

    # "I want 3" is a total. Adding made this 4 and overcharged the customer.
    assert chat.cart == [{"variantId": "v-buds", "quantity": 3}]


def test_a_multi_variant_product_asks_which_variant(chat):
    chat.say("I want Runner Shoes", intent="start_order",
             productQuery="Runner Shoes", quantity=1, quantityMode="total")

    # Guessing a variant puts the wrong item in a real order.
    assert chat.cart == []
    assert chat.state == "awaiting-variant"


def test_a_bare_variant_name_answers_the_variant_question(chat):
    chat.say("I want Runner Shoes", intent="start_order",
             productQuery="Runner Shoes", quantity=1, quantityMode="total")

    # The bug: "XL" on its own carries no sizeQuery, so the reply was read as
    # a new product, resolved to nothing, and the same question was asked
    # again - the customer could answer correctly and never get to order.
    reply = chat.say("XL", intent="unknown")

    assert chat.state == "awaiting-item-quantity"
    assert "how many" in reply["message"].lower()

    chat.say("1", intent="set_quantity", quantity=1)

    assert chat.cart == [{"variantId": "v-xl", "quantity": 1}]


def test_a_variant_answered_with_its_quantity_skips_the_extra_question(chat):
    chat.say("I want Runner Shoes", intent="start_order",
             productQuery="Runner Shoes", quantity=0, quantityMode="total")
    chat.say("XL", intent="start_order", quantity=1, quantityMode="total")

    assert chat.cart == [{"variantId": "v-xl", "quantity": 1}]


def test_changing_your_mind_escapes_the_variant_question(chat):
    chat.say("I want Runner Shoes", intent="start_order",
             productQuery="Runner Shoes", quantity=1, quantityMode="total")
    chat.say("actually show me the catalogue", intent="show_catalog")

    # Re-asking forever traps anyone who did not want that product after all.
    assert chat.state != "awaiting-variant"


def test_a_named_size_with_unavailable_quantity_is_rejected(chat):
    reply = chat.say("I want 5 Runner Shoes size XL", intent="start_order",
             productQuery="Runner Shoes", sizeQuery="XL", quantity=5,
             quantityMode="total")

    assert chat.cart == []
    assert "try a smaller quantity" in reply["message"]


def test_a_delivery_question_asks_for_the_district_then_quotes_it(chat):
    reply = chat.say("delivery fee kiyada?", intent="delivery_quote")

    assert chat.state == "quoting-district"
    assert "district" in reply["message"].lower()

    reply = chat.say("Colombo")

    assert chat.state == "browsing"
    assert "Colombo" in reply["message"]
    # The district is remembered so checkout does not ask for it again.
    assert chat.session["customerDraft"]["address"]["district"] == "Colombo"


def test_checkout_skips_the_district_it_already_captured(chat):
    chat.say("delivery fee kiyada?", intent="delivery_quote")
    chat.say("Colombo")
    chat.say("mata GM2 pro dekak ona", intent="start_order",
             productQuery="GM2 pro", quantity=2, quantityMode="total")
    chat.say("that's all", intent="finished_selecting")

    assert chat.state == "collecting-name"

    chat.say("Nimal Perera")
    assert chat.state == "collecting-phone"
    chat.say("0771234567")
    assert chat.state == "collecting-secondary-phone"
    chat.say("skip")
    assert chat.state == "collecting-address"
    reply = chat.say("No. 45 Park Road")

    # Colombo was captured during the quote, so the district step is skipped.
    assert chat.state == "collecting-nearest-city"
    assert "Colombo" in reply["message"]


def test_a_full_order_reaches_confirmation_with_a_real_total(chat, monkeypatch):
    chat.say("mata GM2 pro dekak ona", intent="start_order",
             productQuery="GM2 pro", quantity=2, quantityMode="total")
    chat.say("that's all", intent="finished_selecting")
    chat.say("Nimal Perera")
    chat.say("0771234567")
    chat.say("skip")
    chat.say("No. 45 Park Road")
    chat.say("Colombo")
    chat.say("Nugegoda")
    chat.say("skip")

    assert chat.state == "choosing-payment"

    reply = chat.say("cash on delivery")

    assert chat.state == "awaiting-confirmation"
    # Items 2 x 4,500 = 9,000, delivery 450, total 9,450. A summary that says
    # "will be calculated" is one nobody can confirm.
    assert "9,000.00" in reply["message"]
    assert "450.00" in reply["message"]
    assert "9,450.00" in reply["message"]
    labels = ("Customer:", "Delivery address:", "Items:", "Delivery to ", "Total:", "Payment:")
    summary_lines = [line.strip() for line in reply["message"].splitlines() if ":" in line]
    assert len(summary_lines) == len(labels)
    assert all(line.startswith(label) for line, label in zip(summary_lines, labels))


@pytest.mark.parametrize("translation_keeps_markers", [True, False])
def test_checkout_details_stay_out_of_ai_requests_and_history(chat, monkeypatch, translation_keeps_markers):
    provider_inputs = []
    saved_messages = []
    monkeypatch.setattr(public_chat_service, "save_chat_message", REAL_SAVE_CHAT_MESSAGE)
    monkeypatch.setattr(public_chat_service, "get_rtdb_reference", lambda path: (
        SimpleNamespace(push=saved_messages.append)
        if path.startswith("chatMessages/") else None
    ))
    monkeypatch.setattr(public_chat_service, "storefront_intent", REAL_STOREFRONT_INTENT)
    monkeypatch.setattr(public_chat_service, "generate_storefront_intent", lambda *args: provider_inputs.append(args))
    monkeypatch.setattr(public_chat_service, "detect_chat_language", lambda text: provider_inputs.append(text))

    def translate(text, language):
        provider_inputs.append(text)
        if language == "si":
            return f"සිංහල {text}" if translation_keeps_markers else text.replace("VENDLY_PRIVATE_", "")
        return text

    monkeypatch.setattr(public_chat_service, "translate_chat_message", translate)
    chat.session.update({
        "state": "collecting-name",
        "cart": [{"variantId": "v-buds", "quantity": 2}],
        "recentTurns": [{"role": "customer", "text": "Legacy private delivery detail"}],
    })

    # The UI and seller history retain the real checkout values.
    name = "Synthetic Checkout Customer Name"
    details = [name, "0770000123", "0710000456", "Synthetic Apartment Number Twelve",
               "Colombo", "Synthetic Nearest City", "Leave by the synthetic side gate"]
    chat.session["language"] = "si"
    greeting = chat.say(name)
    assert name in greeting["message"]
    # Earlier prompts that still translate keep their redaction/fallback.
    assert greeting["message"].startswith("සිංහල ") == translation_keeps_markers
    for detail in details[1:]:
        chat.say(detail)
    assert chat.session["language"] == "si"
    calls_before_preview = len(provider_inputs)
    summary = chat.say("cash on delivery")
    assert summary["state"] == "awaiting-confirmation"
    assert summary["message"].startswith("කරුණාකර ඇණවුම")
    assert len(provider_inputs) == calls_before_preview
    for detail in details:
        assert detail in summary["message"]
        assert any(message["message"] == detail for message in saved_messages)
    assert "VENDLY_PRIVATE_" not in summary["message"]
    assert "\n\n" in summary["message"]

    # A later normal provider call can still use shopping context.
    chat.session["recentTurns"].append({"role": "customer", "text": "Unmarked mixed-version reply"})
    provider_inputs.clear()
    chat.say("show my cart")
    assert any(isinstance(item, tuple) for item in provider_inputs)
    assert "cash on delivery" not in str(provider_inputs)
    assert "cash on delivery" not in str(chat.session["recentTurns"])
    for detail in [*details, "Legacy private delivery detail", "Unmarked mixed-version reply"]:
        assert detail not in str(provider_inputs)
        assert detail not in str(chat.session["recentTurns"])


def test_a_name_is_never_classified_as_an_intent(chat, monkeypatch):
    calls = []

    monkeypatch.setattr(public_chat_service, "storefront_intent", REAL_STOREFRONT_INTENT)
    monkeypatch.setattr(
        public_chat_service,
        "generate_storefront_intent",
        lambda message, *a: calls.append(message) or None,
    )

    chat.say("show me products")
    assert calls == ["show me products"]

    chat.session["state"] = "collecting-name"
    chat.say("Ruwan Silva")

    # In collecting-* states the message IS the data. Classifying "Ruwan Silva"
    # is both wasteful and wrong, and it costs a provider call per keystroke of
    # the checkout flow.
    assert "Ruwan Silva" not in calls


def test_a_sold_out_item_is_reported_before_anything_else(chat):
    chat.session["cart"] = [{"variantId": "v-gone", "quantity": 1}]
    reply = chat.say("do you have GM2 pro?", intent="product_question")

    # A changed order outranks the question they just asked, and the line must
    # not vanish silently.
    assert "sold out" in reply["message"].lower()
    assert chat.cart == []


def test_a_paused_ai_hands_over_without_answering(chat):
    chat.session["aiPaused"] = True
    reply = chat.say("hello?")

    assert reply["action"] == "waiting-for-seller"
    assert reply["message"] == ""


def test_a_returning_guest_must_prove_the_phone_before_seeing_an_order(chat, monkeypatch):
    lookups = []

    def fake_lookup(_db, _business, order_number, phone):
        lookups.append((order_number, phone))
        return (
            {"id": "o1", "orderNumber": "VD-000012", "fulfilmentStatus": "packed",
             "totalAmountMinor": 945000}
            if phone.strip() == "0771234567"
            else None
        )

    monkeypatch.setattr(public_chat_service, "find_order_by_number", fake_lookup)

    reply = chat.say("VD-000012 kohomada?")
    # The number alone reveals nothing about the order.
    assert chat.state == "verifying-order"
    assert "VD-000012" in reply["message"]
    assert "mobile number" in reply["message"]
    assert lookups == []

    reply = chat.say("0771234567")
    assert chat.state == "completed"
    assert "VD-000012" in reply["message"]
    assert "pack karala thiyenawa" in reply["message"]
    assert "LKR 9,450.00" in reply["message"]


def test_a_wrong_phone_reveals_nothing_and_does_not_link_the_order(chat, monkeypatch):
    monkeypatch.setattr(public_chat_service, "find_order_by_number", lambda *a: None)

    chat.say("where is VD-000012")
    reply = chat.say("0770000000")

    assert chat.state == "verifying-order"
    assert chat.session.get("orderId") in (None, "")
    # The same wording must cover "wrong phone" and "no such order", or the
    # reply becomes a way to discover which order numbers exist.
    assert "could not match" in reply["message"]


def test_a_missing_order_gives_the_same_answer_as_a_wrong_phone(chat, monkeypatch):
    monkeypatch.setattr(public_chat_service, "find_order_by_number", lambda *a: None)

    chat.say("VD-999999 status?")
    missing = chat.say("0771234567")["message"]

    chat.session["state"] = "browsing"
    chat.session["pendingOrderNumber"] = ""
    chat.session["orderVerificationAttempts"] = 0
    chat.say("VD-000012 status?")
    wrong_phone = chat.say("0770000000")["message"]

    assert missing.replace("VD-999999", "X") == wrong_phone.replace("VD-000012", "X")


def test_phone_guessing_is_capped(chat, monkeypatch):
    monkeypatch.setattr(public_chat_service, "find_order_by_number", lambda *a: None)

    chat.say("VD-000012 status?")
    for _attempt in range(4):
        reply = chat.say("0770000000")
        assert chat.state == "verifying-order"

    reply = chat.say("0770000000")

    # Five wrong phones ends it rather than allowing an endless guessing loop.
    assert chat.state == "browsing"
    assert "contact the seller" in reply["message"]
    assert chat.session["orderVerificationAttempts"] == 0


def test_an_order_number_does_not_hijack_a_session_that_owns_an_order(chat, monkeypatch):
    def fail(*_a):
        raise AssertionError("must not re-verify an order already linked")

    monkeypatch.setattr(public_chat_service, "find_order_by_number", fail)
    monkeypatch.setattr(
        public_chat_service,
        "latest_order_for_session",
        lambda *a: {"id": "o-existing", "orderNumber": "VD-000001",
                    "fulfilmentStatus": "shipped", "totalAmountMinor": 100000},
    )
    chat.session["orderId"] = "o-existing"

    reply = chat.say("VD-000001 kohomada?")

    assert "VD-000001" in reply["message"]
    assert "LKR 1,000.00" in reply["message"]
    assert chat.state == "completed"


def big_catalogue():
    """More products than a customer will happily scroll on a phone."""
    return [
        {
            "id": f"p{index}",
            "name": f"Product {index}",
            "categoryName": ["Earbuds", "Shoes", "Watches"][index % 3],
            "sellingPriceMinor": 100000 + index,
            "weightGrams": 200,
            "availableStock": 5,
            "media": [],
            "variants": [{"id": f"v{index}", "size": "", "availableStock": 5,
                          "sellingPriceMinor": 100000 + index, "weightGrams": 200}],
        }
        for index in range(12)
    ]


def test_show_products_asks_what_they_need_instead_of_dumping_everything(chat, monkeypatch):
    monkeypatch.setattr(
        public_chat_service,
        "session_catalog",
        lambda *a: {"business": {"name": "VS Tech", "storefrontFaq": ""},
                    "products": big_catalogue()},
    )

    reply = chat.say("show products", intent="show_catalog")

    # Twelve product cards makes the customer do the filtering and buries the
    # conversation on a phone.
    assert reply["action"] == "show-categories"
    assert reply["products"] == []
    assert reply["categories"] == ["Earbuds", "Shoes", "Watches"]
    assert "What kind of product" in reply["message"]


def test_a_small_shop_still_shows_everything(chat):
    # With two products there is nothing to narrow; asking would be friction.
    reply = chat.say("show products", intent="show_catalog")

    assert reply["action"] == "show-catalog"
    assert len(reply["products"]) == 2
    assert reply["categories"] == []


def test_naming_a_category_narrows_to_that_category(chat, monkeypatch):
    monkeypatch.setattr(
        public_chat_service,
        "session_catalog",
        lambda *a: {"business": {"name": "VS Tech", "storefrontFaq": ""},
                    "products": big_catalogue()},
    )

    chat.say("show products", intent="show_catalog")
    reply = chat.say("Shoes", intent="show_category", categoryQuery="Shoes")

    assert reply["action"] == "show-category"
    assert {p["categoryName"] for p in reply["products"]} == {"Shoes"}


def test_an_unrecognised_request_offers_categories_not_the_whole_catalogue(chat, monkeypatch):
    monkeypatch.setattr(
        public_chat_service,
        "session_catalog",
        lambda *a: {"business": {"name": "VS Tech", "storefrontFaq": ""},
                    "products": big_catalogue()},
    )

    reply = chat.say("hmm something nice", intent="unknown")

    assert reply["action"] == "show-categories"
    assert reply["products"] == []
    assert reply["categories"] == ["Earbuds", "Shoes", "Watches"]


def cancellable_chat(chat, monkeypatch, status="needs-confirmation"):
    """A session that already owns an order, with status writes captured."""
    calls = []
    chat.session["orderId"] = "o1"
    monkeypatch.setattr(
        public_chat_service,
        "latest_order_for_session",
        lambda *a: {"id": "o1", "orderNumber": "VD-000012",
                    "fulfilmentStatus": status, "totalAmountMinor": 945000},
    )
    monkeypatch.setattr(
        public_chat_service,
        "update_order_status",
        lambda _db, _biz, order_id, uid, payload: calls.append((order_id, payload)),
    )
    return calls


def test_cancelling_needs_an_explicit_confirmation(chat, monkeypatch):
    calls = cancellable_chat(chat, monkeypatch)

    reply = chat.say("cancel my order")

    # Releasing stock and voiding an order cannot happen on one ambiguous line.
    assert chat.state == "confirming-cancel"
    assert calls == []
    assert "cannot be undone" in reply["message"]

    chat.say("yes cancel")

    assert calls == [("o1", {"status": "cancelled",
                             "note": "Cancelled by the customer in the storefront chat."})]


def test_declining_at_the_confirmation_leaves_the_order_alone(chat, monkeypatch):
    calls = cancellable_chat(chat, monkeypatch)

    chat.say("cancel my order")
    reply = chat.say("actually no, leave it")

    assert calls == []
    assert "has not been cancelled" in reply["message"]
    assert chat.state == "completed"


def test_a_shipped_order_is_not_cancellable_and_the_seller_is_told(chat, monkeypatch):
    calls = cancellable_chat(chat, monkeypatch, status="shipped")
    told = []
    monkeypatch.setattr(
        public_chat_service,
        "notify_seller_attention",
        lambda *a, **k: told.append(a[-1]),
    )

    reply = chat.say("cancel my order")

    # The parcel is physically moving; only the seller can stop it.
    assert calls == []
    assert chat.state == "completed"
    assert "contact the seller" in reply["message"]
    assert told


def test_a_cancellation_always_notifies_the_seller(chat, monkeypatch):
    cancellable_chat(chat, monkeypatch)
    told = []
    monkeypatch.setattr(
        public_chat_service,
        "notify_seller_attention",
        lambda *a, **k: told.append(a[-1]),
    )

    chat.say("cancel my order")
    reply = chat.say("yes cancel")

    # The seller has stock to put back and may want to follow up.
    assert told
    assert "back in stock" in reply["message"]


def test_a_race_with_dispatch_fails_safely(chat, monkeypatch):
    from app.core.errors import ApiError

    cancellable_chat(chat, monkeypatch)
    monkeypatch.setattr(
        public_chat_service,
        "update_order_status",
        lambda *a: (_ for _ in ()).throw(
            ApiError("invalid_status_transition", "no", 409),
        ),
    )
    told = []
    monkeypatch.setattr(
        public_chat_service, "notify_seller_attention", lambda *a, **k: told.append(a),
    )

    chat.say("cancel my order")
    reply = chat.say("yes cancel")

    # Dispatched between the question and the answer: report it, do not crash.
    assert "already moved on" in reply["message"]
    assert told


def test_a_session_with_no_order_cannot_cancel_anything(chat, monkeypatch):
    def fail(*_a):
        raise AssertionError("must not touch order status without an order")

    monkeypatch.setattr(public_chat_service, "update_order_status", fail)

    reply = chat.say("cancel my order")

    # Falls through to normal handling rather than acting on someone's order.
    assert chat.state != "confirming-cancel"
    assert "cannot be undone" not in reply["message"]


def test_a_packed_order_is_escalated_rather_than_self_cancelled(chat, monkeypatch):
    calls = cancellable_chat(chat, monkeypatch, status="packed")
    told = []
    monkeypatch.setattr(
        public_chat_service,
        "notify_seller_attention",
        lambda *a, **k: told.append(a[-1]),
    )

    reply = chat.say("cancel my order")

    # The seller's own rules permit packed -> cancelled, but by then they have
    # picked, boxed and often labelled it. Undoing that work is their call.
    assert calls == []
    assert "contact the seller" in reply["message"]
    assert told


def test_a_confirmed_order_cannot_be_cancelled_by_the_customer(chat, monkeypatch):
    calls = cancellable_chat(chat, monkeypatch, status="confirmed")

    reply = chat.say("cancel my order")

    assert calls == []
    assert "contact the seller" in reply["message"]


def test_the_customer_cancel_window_is_narrower_than_the_sellers():
    from app.services.order_service import STATUS_TRANSITIONS
    from app.services.public_chat_service import CUSTOMER_CANCELLABLE_STATUSES

    seller_can_cancel = {
        status
        for status, allowed in STATUS_TRANSITIONS.items()
        if "cancelled" in allowed
    }

    # Every status the customer may cancel from must be one the seller allows,
    # so the chat can never drive an invalid transition.
    assert CUSTOMER_CANCELLABLE_STATUSES <= seller_can_cancel
    assert "packed" in seller_can_cancel
    assert "packed" not in CUSTOMER_CANCELLABLE_STATUSES


def test_cancelling_with_items_in_the_cart_clears_the_draft_not_a_past_order(chat, monkeypatch):
    def fail(*_a):
        raise AssertionError("must not touch a placed order while a draft is open")

    monkeypatch.setattr(public_chat_service, "update_order_status", fail)
    monkeypatch.setattr(
        public_chat_service,
        "latest_order_for_session",
        lambda *a: {"id": "o1", "orderNumber": "VD-000013",
                    "fulfilmentStatus": "delivered", "totalAmountMinor": 100000},
    )
    # A customer who has ordered before keeps orderId on the session forever.
    chat.session["orderId"] = "o1"
    chat.say("mata GM2 pro dekak ona", intent="start_order",
             productQuery="GM2 pro", quantity=2, quantityMode="total")

    reply = chat.say("I want 55 if not available cancel my order")

    # They meant "do not place this one", not "undo VD-000013".
    assert chat.cart == []
    assert chat.state == "browsing"
    assert "VD-000013" not in reply["message"]
    assert "cleared" in reply["message"]
    assert "earlier order is not affected" in reply["message"]


def test_cancelling_mid_checkout_clears_the_draft(chat, monkeypatch):
    monkeypatch.setattr(public_chat_service, "latest_order_for_session", lambda *a: None)
    chat.say("mata GM2 pro dekak ona", intent="start_order",
             productQuery="GM2 pro", quantity=2, quantityMode="total")
    chat.say("that's all", intent="finished_selecting")
    assert chat.state == "collecting-name"

    chat.say("cancel my order")

    assert chat.cart == []
    assert chat.session["customerDraft"] == {}
    assert chat.state == "browsing"


def test_cancelling_with_no_draft_still_targets_the_placed_order(chat, monkeypatch):
    calls = cancellable_chat(chat, monkeypatch)

    reply = chat.say("cancel my order")

    assert chat.state == "confirming-cancel"
    assert "VD-000012" in reply["message"]
    chat.say("yes cancel")
    assert [order_id for order_id, _payload in calls] == ["o1"]


BANK = {
    "bankName": "Commercial Bank",
    "branch": "Nugegoda",
    "accountName": "VS Tech Store",
    "accountNumber": "8001234567",
}


def test_browsing_asking_to_pay_by_transfer_does_not_send_account_or_record_intent(chat):
    chat.bank = BANK

    reply = chat.say("can I do a bank transfer?")

    assert "8001234567" not in reply["message"]
    assert "Commercial Bank" not in reply["message"]
    assert "only after the order is confirmed" in reply["message"]
    assert not chat.session["customerDraft"].get("paymentMethod")


@pytest.mark.parametrize("details", [{}, {"bankName": "Test Bank"}])
def test_missing_or_incomplete_bank_details_do_not_imply_cod_only(chat, details):
    chat.bank = details

    reply = chat.say("can I do a bank transfer?")

    # Never send a half-empty account block or guess the seller's payment restrictions.
    assert "only after the order is confirmed" in reply["message"]
    assert "cash on delivery only" not in reply["message"].casefold()
    assert "Test Bank" not in reply["message"]
    assert chat.session["customerDraft"].get("paymentMethod") is None


def test_whatsapp_checkout_keeps_bank_details_in_vendly(chat, monkeypatch):
    chat.session["channel"] = "whatsapp"
    chat.bank = BANK
    reply = chat.say("can I do a bank transfer?")
    assert "private payment link" in reply["message"]
    assert BANK["accountNumber"] not in reply["message"]
    assert not chat.session["customerDraft"].get("paymentMethod")

    create = Mock(return_value={"id": "o1", "orderNumber": "VD-TEST", "subtotalMinor": 900000,
                                "deliveryFeeMinor": 45000, "totalAmountMinor": 945000})
    monkeypatch.setattr(public_chat_service, "create_public_chat_order", create)
    for line in ["I want to order GM2 Pro Earbuds", "2", "that's all", "Test Customer", "0771234567",
                 "skip", "1 Example Road", "Colombo", "Nugegoda", "skip", "half bank transfer",
                 "confirm order"]:
        chat.say(line)
    assert chat.state == "completed"
    assert create.call_args.args[3]["paymentMethod"] == "deposit"


@pytest.mark.parametrize("channel", ["whatsapp", "messenger"])
@pytest.mark.parametrize("bank", ["legacy-text", {"accountNumber": 1000123}, {"accountNumber": "   "}])
def test_meta_checkout_does_not_select_unusable_bank_account(chat, channel, bank):
    chat.bank = bank
    cart = [{"variantId": "v-buds", "quantity": 1}]
    draft = {"address": {"line1": "1 Fictional Road", "city": "Colombo", "district": "Colombo"}}
    chat.session.update({"state": "choosing-payment", "channel": channel, "cart": cart, "customerDraft": draft})
    reply = chat.say("full bank transfer")
    assert reply["action"] == "choose-payment" and reply["state"] == "choosing-payment"
    assert "cash on delivery" in reply["message"]
    assert chat.cart == cart and chat.session["customerDraft"] == draft
    assert "paymentChoice" not in chat.session["customerDraft"]
    assert not chat.session.get("orderId")


def test_whatsapp_photo_card_selects_and_orders_exact_catalog_product(chat):
    chat.session["channel"] = "whatsapp"
    database = FakeBusinessDatabase(chat.bank)
    detail = answer_public_message(database, "session-1", "token", {"message": "show selected product"},
                                   whatsapp_product_id="buds")
    assert detail["action"] == "show-product"
    assert detail["product"]["name"] == "GM2 Pro Earbuds"
    assert chat.session["selectedProductId"] == "buds"

    quantity = answer_public_message(database, "session-1", "token", {"message": "I want to order"},
                                     whatsapp_product_id="buds")
    assert quantity["state"] == "awaiting-item-quantity"
    assert "4,500.00" in quantity["message"]
    chat.say("2")
    assert chat.cart == [{"variantId": "v-buds", "quantity": 2}]
    assert chat.say("that's all")["state"] == "collecting-name"


def test_the_recorded_payment_method_reaches_the_order(chat, monkeypatch):
    created = []
    monkeypatch.setattr(
        public_chat_service,
        "create_public_chat_order",
        lambda _db, _sid, _tok, payload, **_kwargs: created.append(payload)
        or {"id": "o1", "orderNumber": "VD-000014", "subtotalMinor": 900000,
            "deliveryFeeMinor": 45000, "totalAmountMinor": 945000},
    )
    chat.bank = BANK

    chat.say("mata GM2 pro dekak ona", intent="start_order",
             productQuery="GM2 pro", quantity=2, quantityMode="total")
    chat.say("can I do a bank transfer?")
    chat.say("that's all", intent="finished_selecting")
    chat.say("Nimal Perera")
    chat.say("0771234567")
    chat.say("skip")
    chat.say("No. 45 Park Road")
    chat.say("Colombo")
    chat.say("Nugegoda")
    chat.say("skip")
    # The direct answer is what counts now: the customer is asked outright
    # before the summary, and that answer outranks anything inferred from an
    # earlier question about bank transfers.
    chat.say("half bank transfer")
    chat.say("confirm order")

    assert created and created[0]["paymentMethod"] == "deposit"


def test_a_plain_order_is_still_cash_on_delivery(chat, monkeypatch):
    created = []
    monkeypatch.setattr(
        public_chat_service,
        "create_public_chat_order",
        lambda _db, _sid, _tok, payload, **_kwargs: created.append(payload)
        or {"id": "o1", "orderNumber": "VD-000015", "subtotalMinor": 900000,
            "deliveryFeeMinor": 45000, "totalAmountMinor": 945000},
    )

    chat.say("mata GM2 pro dekak ona", intent="start_order",
             productQuery="GM2 pro", quantity=2, quantityMode="total")
    chat.say("that's all", intent="finished_selecting")
    chat.say("Nimal Perera")
    chat.say("0771234567")
    chat.say("skip")
    chat.say("No. 45 Park Road")
    chat.say("Colombo")
    chat.say("Nugegoda")
    chat.say("skip")
    chat.say("cash on delivery")
    chat.say("confirm order")

    assert created and created[0]["paymentMethod"] == "cod"


def test_the_stated_deposit_amount_is_captured_and_sent_to_the_order(chat, monkeypatch):
    created = []
    monkeypatch.setattr(
        public_chat_service,
        "create_public_chat_order",
        lambda _db, _sid, _tok, payload, **_kwargs: created.append(payload)
        or {"id": "o1", "orderNumber": "VD-000016", "subtotalMinor": 900000,
            "deliveryFeeMinor": 45000, "totalAmountMinor": 945000},
    )
    chat.bank = BANK
    chat.say("mata GM2 pro dekak ona", intent="start_order",
             productQuery="GM2 pro", quantity=2, quantityMode="total")
    chat.say("can I do a bank transfer?")

    chat.say("just half")
    assert not chat.session["customerDraft"].get("depositChoice")

    for line in ["that's all", "Nimal", "0771234567", "skip", "No. 45 Park Road",
                 "Colombo", "Nugegoda", "skip"]:
        chat.say(line, intent="finished_selecting" if line == "that's all" else None)
    assert chat.state == "choosing-payment"
    reply = chat.say("half bank transfer")
    assert chat.session["customerDraft"]["depositChoice"] == "part"
    assert "balance on delivery" in reply["message"]
    chat.say("confirm order")

    assert created[0]["depositChoice"] == "part"
    assert created[0]["paymentMethod"] == "deposit"


def test_chat_shows_the_new_price_before_accepting_confirmation(chat, monkeypatch):
    from app.core.errors import ApiError

    create = Mock(side_effect=[
        ApiError("checkout_quote_changed", "Price changed.", 409, {
            "subtotalMinor": 500000, "deliveryFeeMinor": 45000,
            "unitPricesMinor": {"v-buds": 500000},
        }),
        {"id": "o1", "orderNumber": "VD-TEST", "subtotalMinor": 500000,
         "deliveryFeeMinor": 45000, "totalAmountMinor": 545000},
    ])
    monkeypatch.setattr(public_chat_service, "create_public_chat_order", create)

    for message in ["I want to order GM2 Pro Earbuds", "1", "that's all",
                    "Test Customer", "0771234567", "skip", "1 Example Road",
                    "Colombo", "Nugegoda", "skip", "cash on delivery"]:
        chat.say(message)
    assert chat.state == "awaiting-confirmation"

    quote = chat.say("confirm order")
    assert chat.state == "awaiting-confirmation"
    assert "Total: LKR 5,450.00" in quote["message"]
    assert quote["cartSummary"][0]["lineTotalMinor"] == 500000
    assert create.call_args.kwargs["confirmed_amounts"]["subtotalMinor"] == 450000

    chat.say("confirm order")
    assert chat.state == "completed"
    assert create.call_args.kwargs["confirmed_amounts"]["subtotalMinor"] == 500000


def test_a_full_transfer_is_captured_only_during_payment_selection(chat):
    chat.bank = BANK
    chat.say("can I do a bank transfer?")
    chat.say("I will send the full amount")
    assert not chat.session["customerDraft"].get("depositChoice")
    chat.session.update(state="choosing-payment", cart=[{"variantId": "v-buds", "quantity": 1}],
                        customerDraft={"name": "Fictional Buyer", "phoneNumber": "0700000123",
                                       "address": {"line1": "Fictional Lane", "city": "Colombo", "district": "Colombo"}})
    reply = chat.say("full bank transfer")

    assert chat.session["customerDraft"]["depositChoice"] == "full"
    assert reply["state"] == "awaiting-confirmation" and "full bank transfer" in reply["message"]


def test_a_browsing_amount_is_not_saved_or_reused(chat):
    chat.bank = BANK
    chat.say("can I do a bank transfer?")
    chat.say("full")

    # A later unrelated message must not be re-read as an amount.
    reply = chat.say("do you have GM2 pro?", intent="product_question")

    assert not chat.session["customerDraft"].get("depositChoice")
    assert "Noted" not in reply["message"]


def test_suggestions_follow_the_conversation(chat):
    # Nothing chosen yet.
    reply = chat.say("hello", intent="greeting")
    assert "show-products" in reply["suggestions"]
    assert "checkout" not in reply["suggestions"]

    # Being asked how many: offer the numbers, nothing else.
    reply = chat.say("mata GM2 pro ona", intent="start_order",
                     productQuery="GM2 pro", quantity=0, quantityMode="total")
    assert reply["suggestions"] == ["qty-1", "qty-2", "qty-3", "skip"]

    # With items in the cart, finishing becomes the useful next step.
    reply = chat.say("2", intent="set_quantity", quantity=2, quantityMode="total")
    assert "checkout" in reply["suggestions"]


def test_no_suggestions_while_typing_a_name_or_address(chat):
    chat.say("mata GM2 pro dekak ona", intent="start_order",
             productQuery="GM2 pro", quantity=2, quantityMode="total")
    reply = chat.say("that's all", intent="finished_selecting")

    # A chip cannot answer "what is your name", and would sit in the way.
    assert reply["suggestions"] == []

    chat.say("Nimal Perera")
    reply = chat.say("0771234567")

    # The optional steps are the exception: "skip" is a real answer.
    assert reply["suggestions"] == ["skip"]


def test_the_confirmation_step_offers_both_ways_out(chat):
    chat.say("mata GM2 pro dekak ona", intent="start_order",
             productQuery="GM2 pro", quantity=2, quantityMode="total")
    for line in ["that's all", "Nimal", "0771234567", "skip",
                 "No. 45 Park Road", "Colombo", "Nugegoda"]:
        chat.say(line, intent="finished_selecting" if line == "that's all" else None)
    reply = chat.say("skip")

    # Payment is asked between the delivery note and the summary.
    assert reply["suggestions"] == ["pay-cod", "pay-bank-full", "pay-bank-half"]

    reply = chat.say("cash on delivery")

    assert reply["suggestions"] == ["confirm-order", "change-order"]


def test_browsing_bank_help_does_not_offer_payment_actions(chat):
    chat.bank = BANK
    reply = chat.say("can I do a bank transfer?")

    assert not {"pay-full", "pay-part"} & set(reply.get("suggestions", []))


def test_a_completed_order_offers_order_actions(chat, monkeypatch):
    monkeypatch.setattr(
        public_chat_service,
        "latest_order_for_session",
        lambda *a: {"id": "o1", "orderNumber": "VD-000012",
                    "fulfilmentStatus": "packed", "totalAmountMinor": 945000},
    )
    chat.session["orderId"] = "o1"
    chat.session["state"] = "completed"
    chat.session["status"] = "completed"

    reply = chat.say("where is my order")

    assert reply["suggestions"] == ["order-status", "another-order", "cancel-order"]


def test_answering_the_district_keeps_an_english_chat_in_english(chat):
    # Reproduces the reported bug: an English conversation, "what is the
    # delivery fee", then "Gampaha" - and every later reply came back Sinhala.
    chat.say("what is the delivery fee", intent="delivery_quote")
    assert chat.state == "quoting-district"

    reply = chat.say("Gampaha", intent="delivery_quote", language="si")

    assert reply["language"] == "en"
    assert chat.session["language"] == "en"


def test_the_district_reply_is_not_sent_to_the_classifier(chat, monkeypatch):
    calls = []
    monkeypatch.setattr(public_chat_service, "storefront_intent", REAL_STOREFRONT_INTENT)
    monkeypatch.setattr(
        public_chat_service,
        "generate_storefront_intent",
        lambda message, *a: calls.append(message) or None,
    )

    chat.session["state"] = "quoting-district"
    chat.say("Gampaha")

    # A district name is data. Classifying it made the model guess a language
    # from a place name, and it costs a provider call for nothing.
    assert calls == []


def test_asking_where_the_shop_is_answers_from_the_store_location(chat, monkeypatch):
    monkeypatch.setattr(
        public_chat_service,
        "session_catalog",
        lambda *a: {
            "business": {
                "name": "VS Tech Store",
                "storefrontFaq": "",
                "storeLocation": {
                    "isOnlineOnly": False,
                    "addressLine": "No. 45 Galle Road",
                    "city": "Nugegoda",
                    "district": "Colombo",
                },
            },
            "products": catalogue(),
        },
    )

    reply = chat.say("do you have a physical shop?")

    assert reply["action"] == "show-store-location"
    assert "No. 45 Galle Road" in reply["message"]


def test_an_online_only_seller_tells_the_customer_not_to_travel(chat, monkeypatch):
    monkeypatch.setattr(public_chat_service, "session_catalog", lambda *a: {
        "business": {"name": "VS Tech", "storeLocation": {"isOnlineOnly": True}},
        "products": catalogue(),
    })
    reply = chat.say("where are you located?")

    assert "online store" in reply["message"]


def test_naming_a_product_shows_it_rather_than_starting_an_order(chat):
    # The classifier reads a bare product name as start_order, which sent the
    # customer to "how many would you like?" before they had seen the price,
    # the photos or the reviews.
    reply = chat.say("GM2 Pro Earbuds", intent="start_order",
                     productQuery="GM2 Pro Earbuds", quantity=0, quantityMode="total")

    assert chat.state == "browsing"
    assert chat.cart == []
    assert reply["action"] == "show-product"
    # A full overview carries the photos, the reviews and the similar strip.
    assert reply["product"]["id"] == "buds"
    assert reply["products"]
    assert "order-this" in reply["suggestions"]


def test_naming_a_product_with_a_quantity_still_orders(chat):
    reply = chat.say("2 GM2 Pro Earbuds", intent="start_order",
                     productQuery="GM2 Pro Earbuds", quantity=2, quantityMode="total")

    # Extra words beyond the name mean they really are ordering.
    assert chat.cart == [{"variantId": "v-buds", "quantity": 2}]
    assert reply["action"] == "start-order"


def test_an_ambiguous_budget_asks_which_scope(chat, monkeypatch):
    asked = []
    monkeypatch.setattr(
        public_chat_service,
        "generate_catalogue_answer",
        lambda question, scope, *a: asked.append((question, [p["id"] for p in scope]))
        or "The Runner Shoes at LKR 9,000.00 fit that budget.",
    )
    chat.session["lastCategoryShown"] = "Shoes"

    reply = chat.say("show me below Rs 2000")

    # Guessing the scope is wrong half the time, so it asks first.
    assert chat.state == "clarifying-scope"
    assert "Shoes" in reply["message"]
    assert asked == []

    chat.say("shoes")

    # The original budget question is carried into the scoped answer.
    question, scope = asked[0]
    assert "below Rs 2000" in question
    assert scope == ["shoes"]
    assert chat.state == "browsing"


def test_choosing_any_product_widens_the_search(chat, monkeypatch):
    scopes = []
    monkeypatch.setattr(
        public_chat_service,
        "generate_catalogue_answer",
        lambda question, scope, *a: scopes.append([p["id"] for p in scope]) or "Nothing under that.",
    )
    chat.session["lastCategoryShown"] = "Shoes"

    chat.say("show me below Rs 2000")
    chat.say("any product")

    assert scopes[0] == ["buds", "shoes"]


def test_a_budget_with_no_category_in_view_does_not_ask(chat, monkeypatch):
    monkeypatch.setattr(
        public_chat_service,
        "generate_catalogue_answer",
        lambda *a: "Nothing under that price.",
    )

    reply = chat.say("show me below Rs 2000")

    # Nothing to disambiguate against, so answering directly is right.
    assert chat.state == "browsing"
    assert "Just to be sure" not in reply["message"]


def test_comparing_the_products_on_screen_uses_only_those(chat, monkeypatch):
    scopes = []
    monkeypatch.setattr(
        public_chat_service,
        "generate_catalogue_answer",
        lambda question, scope, *a, **kw: scopes.append([p["id"] for p in scope])
        or "The Runner Shoes wins on build quality.",
    )
    # Two products were just listed.
    chat.session["lastShownProductIds"] = ["shoes"]
    chat.session["lastCategoryShown"] = "Shoes"

    chat.say("what is best among these two", intent="product_question")

    # Scoped to what is on screen, not the whole catalogue or the category.
    assert scopes and scopes[0] == ["shoes"]


def test_an_english_question_switches_a_sinhala_chat_back(chat):
    chat.session["language"] = "si"

    reply = chat.say(
        "what is best among these two I meant technically",
        intent="product_question",
        language="en",
    )

    # A settled language used to short-circuit before the detected language was
    # consulted, so Sinhala was a one-way trap.
    assert reply["language"] == "en"


def test_best_among_them_compares_the_products_on_screen(chat, monkeypatch):
    scopes = []
    monkeypatch.setattr(
        public_chat_service,
        "generate_catalogue_answer",
        lambda question, scope, *a, **kw: scopes.append([p["id"] for p in scope])
        or "The Runner Shoes wins on build quality.",
    )
    # Two products listed, and an unrelated product remembered from earlier.
    chat.session["lastShownProductIds"] = ["buds", "shoes"]
    chat.session["selectedProductId"] = "buds"

    # The single-product path must not claim this message. Asserting only on
    # the scope cannot tell the two apart, because the end-of-sequence
    # fallthrough scopes to the same products.
    product_answers = []
    monkeypatch.setattr(
        public_chat_service,
        "generate_product_answer",
        lambda *a, **k: product_answers.append(a[1]) or "About one product.",
    )

    reply = chat.say("what is best among them", intent="product_question")

    assert product_answers == [], "the remembered product claimed the comparison"
    assert scopes and scopes[0] == ["buds", "shoes"]
    assert "wins on build quality" in reply["message"]


def test_ai_can_resolve_an_unlisted_followup_to_the_products_just_shown(chat, monkeypatch):
    scopes = []
    monkeypatch.setattr(
        public_chat_service,
        "generate_catalogue_answer",
        lambda question, scope, *a, **kw: scopes.append([item["id"] for item in scope])
        or "GM2 Pro Earbuds are the best fit for you.",
    )
    chat.session["lastShownProductIds"] = ["buds", "shoes"]

    reply = chat.say(
        "oyala pennapu eken mata galapenne mokakda",
        intent="recommend_product",
        productScope="shown",
        language="si",
    )

    assert scopes == [["buds", "shoes"]]
    assert "best fit" in reply["message"]


def test_a_comparison_needs_more_than_one_product_on_screen(chat, monkeypatch):
    scopes = []
    monkeypatch.setattr(
        public_chat_service,
        "generate_catalogue_answer",
        lambda question, scope, *a, **kw: scopes.append([p["id"] for p in scope]) or "Only one option.",
    )
    chat.session["lastShownProductIds"] = ["buds"]
    chat.session["lastCategoryShown"] = "Earbuds"

    chat.say("what is best among them", intent="product_question")

    # One product is not a comparison, so it falls through to the ordinary
    # answer path scoped to the category rather than to a list of one.
    assert scopes and scopes[0] == ["buds"]


def test_checking_the_cart_mid_checkout_does_not_restart_it(chat):
    chat.say("mata GM2 pro dekak ona", intent="start_order",
             productQuery="GM2 pro", quantity=2, quantityMode="total")
    chat.say("that is everything", intent="finished_selecting")

    assert chat.state == "collecting-name"

    reply = chat.say("show my cart", intent="show_cart")

    # Reading the cart back is not a step in the conversation. Sending them to
    # browsing dropped a customer half way through checkout, who was then
    # asked for their name again from the top.
    assert chat.state == "collecting-name"
    assert "GM2" in reply["message"]


@pytest.mark.parametrize("intent", [None, "product_question", "show_cart", "cancel_order"])
def test_checkout_button_command_starts_contact_collection_with_a_cart(chat, intent):
    chat.say("I want GM2 Pro Earbuds", intent="start_order", productQuery="GM2 pro", quantity=1)
    assert chat.state == "browsing"
    assert chat.cart == [{"variantId": "v-buds", "quantity": 1}]

    reply = chat.say("that is everything", intent=intent)

    assert reply["action"] == "collect-name"
    assert reply["state"] == "collecting-name"
    assert reply["cart"] == [{"variantId": "v-buds", "quantity": 1}]


def open_order(status="needs-confirmation"):
    return {
        "id": "order-1",
        "orderNumber": "VD-000041",
        "fulfilmentStatus": status,
        "itemCount": 2,
        "totalAmountMinor": 500000,
    }


def test_an_unconfirmed_order_is_offered_the_new_items(chat, monkeypatch):
    monkeypatch.setattr(
        public_chat_service,
        "latest_order_for_session",
        lambda *a: open_order(),
    )
    chat.say("mata GM2 pro dekak ona", intent="start_order",
             productQuery="GM2 pro", quantity=2, quantityMode="total")
    reply = chat.say("that is everything", intent="finished_selecting")

    # Two orders minutes apart usually mean one delivery. Asking beats both
    # deciding for them and silently charging two delivery fees.
    assert chat.state == "choosing-order-merge"
    assert "VD-000041" in reply["message"]


def test_a_confirmed_order_is_not_offered(chat, monkeypatch):
    monkeypatch.setattr(
        public_chat_service,
        "latest_order_for_session",
        lambda *a: open_order("preparing"),
    )
    chat.say("mata GM2 pro dekak ona", intent="start_order",
             productQuery="GM2 pro", quantity=2, quantityMode="total")
    chat.say("that is everything", intent="finished_selecting")

    # Once the seller is packing it, the parcel no longer matches the record.
    assert chat.state == "collecting-name"


def test_choosing_to_merge_adds_the_items_and_reprices(chat, monkeypatch):
    added = {}

    def fake_add(_db, _business, order_id, _uid, items):
        added["orderId"] = order_id
        added["items"] = items
        return {**open_order(), "itemCount": 4, "totalAmountMinor": 950000}

    monkeypatch.setattr(
        public_chat_service, "latest_order_for_session", lambda *a: open_order(),
    )
    monkeypatch.setattr(public_chat_service, "add_items_to_order", fake_add)
    monkeypatch.setattr(
        public_chat_service, "order_information_message", lambda _order: "Order info.",
    )

    chat.say("mata GM2 pro dekak ona", intent="start_order",
             productQuery="GM2 pro", quantity=2, quantityMode="total")
    chat.say("that is everything", intent="finished_selecting")
    reply = chat.say("add to my order", intent="confirm_order")

    assert added["orderId"] == "order-1"
    assert added["items"] == [{"variantId": "v-buds", "quantity": 2}]
    # The cart must be emptied, or the next message re-uploads it and the same
    # items are added to the order a second time.
    assert chat.cart == []
    assert chat.state == "completed"
    assert "VD-000041" in reply["message"]


def test_choosing_a_separate_order_continues_to_checkout(chat, monkeypatch):
    monkeypatch.setattr(
        public_chat_service, "latest_order_for_session", lambda *a: open_order(),
    )
    monkeypatch.setattr(
        public_chat_service,
        "add_items_to_order",
        lambda *a: pytest.fail("a separate order must not touch the old one"),
    )

    chat.say("mata GM2 pro dekak ona", intent="start_order",
             productQuery="GM2 pro", quantity=2, quantityMode="total")
    chat.say("that is everything", intent="finished_selecting")
    reply = chat.say("separate order", intent="new_order")

    assert chat.state == "collecting-name"
    assert "full name" in reply["message"].lower()


def test_stock_lost_between_the_offer_and_the_choice_falls_back(chat, monkeypatch):
    from app.core.errors import ApiError

    def sold_out(*_arguments):
        raise ApiError("insufficient_stock", "Only 1 unit(s) are available.", 409)

    monkeypatch.setattr(
        public_chat_service, "latest_order_for_session", lambda *a: open_order(),
    )
    monkeypatch.setattr(public_chat_service, "add_items_to_order", sold_out)

    chat.say("mata GM2 pro dekak ona", intent="start_order",
             productQuery="GM2 pro", quantity=2, quantityMode="total")
    chat.say("that is everything", intent="finished_selecting")
    reply = chat.say("add to my order", intent="confirm_order")

    # Losing the cart because a merge failed would be the worst outcome: the
    # customer has to start again from an empty basket.
    assert chat.state == "collecting-name"
    assert "available" in reply["message"]


def test_an_unclear_reply_asks_again_rather_than_guessing(chat, monkeypatch):
    monkeypatch.setattr(
        public_chat_service, "latest_order_for_session", lambda *a: open_order(),
    )
    chat.say("mata GM2 pro dekak ona", intent="start_order",
             productQuery="GM2 pro", quantity=2, quantityMode="total")
    chat.say("that is everything", intent="finished_selecting")
    chat.say("hmm", intent="unknown")

    # Guessing either way is expensive: a wrong merge changes an order the
    # customer did not want changed, a wrong split charges a second delivery.
    assert chat.state == "choosing-order-merge"


def test_a_new_order_asks_what_they_need_on_a_large_catalogue(chat, monkeypatch):
    monkeypatch.setattr(
        public_chat_service,
        "session_catalog",
        lambda *a: {"business": {"name": "VS Tech", "storefrontFaq": ""},
                    "products": big_catalogue()},
    )
    chat.session["state"] = "completed"
    chat.session["status"] = "completed"

    reply = chat.say("I want to order again", intent="new_order")

    # Same rule as any other catalogue request. Dumping twelve products makes
    # the customer do the filtering, and it buries the conversation on a phone.
    assert reply["action"] == "show-categories"
    assert reply["products"] == []
    assert reply["categories"]


def show_both(chat):
    """Put two products on screen, the way a category listing would."""
    chat.session["lastShownProductIds"] = ["buds", "shoes"]


def test_compare_returns_a_table_and_no_verdict(chat, monkeypatch):
    calls = {}
    monkeypatch.setattr(
        public_chat_service,
        "generate_comparison_answer",
        lambda products, language: calls.setdefault(
            "products", [item["id"] for item in products],
        ) and None or "| Spec | A | B |\n|---|---|---|\n| Price | 1 | 2 |",
    )
    monkeypatch.setattr(
        public_chat_service,
        "generate_catalogue_answer",
        lambda *a, **k: pytest.fail("a comparison must not ask for a verdict"),
    )
    show_both(chat)

    reply = chat.say("compare these", intent="product_question")

    # "Compare" and "which is best" want opposite answers. Sharing a branch
    # answered a comparison request with a recommendation, hiding the very
    # differences that were asked for.
    assert calls["products"] == ["buds", "shoes"]
    assert "| Spec |" in reply["message"]
    assert [item["id"] for item in reply["products"]] == ["buds", "shoes"]


def test_the_best_product_path_is_untouched(chat, monkeypatch):
    calls = []
    chat.session["recentTurns"] = [
        {"role": "customer", "text": "show me these earbuds", "aiHistoryVersion": 1},
        {"role": "assistant", "text": "Here are the earbuds.", "aiHistoryVersion": 1},
    ]
    monkeypatch.setattr(
        public_chat_service,
        "generate_catalogue_answer",
        lambda *a, **k: calls.append(a) or "The GM2 Pro Earbuds are the better buy. [ANSWERED]",
    )
    monkeypatch.setattr(
        public_chat_service,
        "generate_comparison_answer",
        lambda *a, **k: pytest.fail("a recommendation must not become a table"),
    )
    show_both(chat)

    reply = chat.say("what is best from these", intent="product_question")

    assert "better buy" in reply["message"]
    assert calls[0][-1] == chat.session["recentTurns"][:2]


def test_comparison_still_includes_catalogue_prices_when_ai_is_down(chat, monkeypatch):
    monkeypatch.setattr(
        public_chat_service, "generate_comparison_answer", lambda *a, **k: None,
    )
    show_both(chat)

    reply = chat.say("compare these two", intent="product_question")

    assert "| Price | LKR 4,500.00 | LKR 9,000.00 |" in reply["message"]
    assert "Availability" not in reply["message"]


def test_a_named_category_is_compared_without_anything_on_screen(chat, monkeypatch):
    monkeypatch.setattr(
        public_chat_service,
        "session_catalog",
        lambda *a: {"business": {"name": "VS Tech", "storefrontFaq": ""},
                    "products": big_catalogue()},
    )
    monkeypatch.setattr(
        public_chat_service,
        "generate_comparison_answer",
        lambda products, language: "| Spec |\n|---|\n"
        + f"| {len(products)} compared |",
    )

    # "Compare the earbuds" carries its own scope, so it must not depend on
    # what happened to be listed before it - here, nothing was.
    reply = chat.say("compare the earbuds", intent="product_question")

    assert "| Price |" in reply["message"]
    assert len(reply["products"]) > 1
    assert all(item["categoryName"] == "Earbuds" for item in reply["products"])


def test_whatsapp_compares_the_current_product_in_readable_sections(chat, monkeypatch):
    chat.session["channel"] = "whatsapp"
    products = big_catalogue()
    products[6]["description"] = "Bluetooth 5.3. Up to 8 hours of playback."
    monkeypatch.setattr(public_chat_service, "generate_comparison_answer", lambda *_a, **_k: None)
    monkeypatch.setattr(public_chat_service, "session_catalog", lambda *a: {
        "business": {"name": "Test Store"}, "products": products,
    })
    response = answer_public_message(
        FakeBusinessDatabase(chat.bank), "session-1", "token", {"message": "compare similar products"},
        whatsapp_product_id="p6",
    )
    assert [product["id"] for product in response["products"]] == ["p6", "p0", "p3", "p9"]
    assert "*Product 6*\nPrice: LKR 1,000.06\nBluetooth connectivity: Bluetooth 5.3" in response["message"]
    assert "Battery life: Up to 8 hours of playback" in response["message"]
    assert "|" not in response["message"]
    assert response["comparison"] is True


def test_comparing_one_product_asks_what_to_compare_it_with(chat):
    chat.session["lastShownProductIds"] = ["buds"]

    reply = chat.say("compare this", intent="product_question")

    # A one-column table is not a comparison.
    assert "at least two" in reply["message"]


def test_vs_is_read_as_a_comparison(chat, monkeypatch):
    monkeypatch.setattr(
        public_chat_service,
        "generate_comparison_answer",
        lambda *a, **k: "| Spec | A | B |",
    )
    show_both(chat)

    reply = chat.say("GM2 Pro Earbuds vs Runner Shoes", intent="product_question")

    assert "| Spec |" in reply["message"]


def watch_catalogue():
    return [
        {"id": "t800", "name": "T800 Ultra Smart Watch", "categoryName": "Smart watch",
         "description": "Bluetooth calling, IP67 water resistant.",
         "sellingPriceMinor": 130000, "weightGrams": 100, "availableStock": 48,
         "media": [], "variants": [{"id": "v-t800", "size": "", "availableStock": 48,
                                    "sellingPriceMinor": 130000, "weightGrams": 100}]},
        {"id": "zeblace", "name": "Zeblace Gts 3 Smart Watch", "categoryName": "Smart watch",
         "description": "AMOLED display, 30 days battery.",
         "sellingPriceMinor": 500000, "weightGrams": 100, "availableStock": 40,
         "media": [], "variants": [{"id": "v-zeb", "size": "", "availableStock": 40,
                                    "sellingPriceMinor": 500000, "weightGrams": 100}]},
    ]


def test_a_feature_request_filters_the_category_without_calling_the_ai(chat, monkeypatch):
    monkeypatch.setattr(
        public_chat_service,
        "session_catalog",
        lambda *a: {"business": {"name": "VS Tech", "storefrontFaq": ""},
                    "products": watch_catalogue()},
    )
    monkeypatch.setattr(
        public_chat_service,
        "generate_catalogue_answer",
        lambda *a, **k: pytest.fail("the descriptions answer this without a call"),
    )

    reply = chat.say("send me smart watches with water resistant",
                     intent="show_category", categoryQuery="Smart watch")

    # Only the watch whose description mentions it. Listing both would read as
    # though the Zeblace is water resistant too.
    assert [item["id"] for item in reply["products"]] == ["t800"]
    assert "water resistant" in reply["message"]


@pytest.mark.parametrize(("question", "language", "single_product", "expected_ids"), [
    ("Oyalage anc thiyena earbuds monada", "si", False, ["pro"]),
    ("ඔයාලගේ ANC තියෙන earbuds මොනවාද?", "si", False, ["pro"]),
    ("Ungalidam ANC earbuds irukka?", "ta", False, ["pro"]),
    ("Do you have ANC earbuds?", "en", True, []),
    ("Do you have ANC earbuds under LKR 5,000?", "en", False, []),
    ("Do you have ANC earbuds under LKR 7,000?", "en", False, ["pro"]),
])
def test_storefront_availability_uses_the_named_feature(
    chat, monkeypatch, question, language, single_product, expected_ids,
):
    lite = {**catalogue()[0], "name": "Buds Lite Earbuds", "description": "ENC for calls. No ANC."}
    pro = {**lite, "id": "pro", "name": "Buds Pro ANC Earbuds", "sellingPriceMinor": 600000,
           "variants": [{**lite["variants"][0], "id": "v-pro", "sellingPriceMinor": 600000}],
           "description": "Active noise cancellation is supported."}
    monkeypatch.setattr(public_chat_service, "session_catalog", lambda *_: {
        "business": {"name": "Test shop"},
        "products": [lite] if single_product else [lite, pro],
    })

    # Availability stays read-only even if the classifier guesses an order.
    reply = chat.say(question, intent="start_order")

    assert [item["id"] for item in reply["products"]] == expected_ids
    assert chat.session["language"] == language
    assert chat.state == "browsing"
    assert chat.cart == []
    assert "ANC" in reply["message"]
    assert "oyala" not in reply["message"].casefold()


@pytest.mark.parametrize(("topic", "question", "intent"), [
    ("deliveryTime", "How many days does delivery take?", None),
    ("deliveryAreas", "Where do you deliver?", None),
    ("warrantyClaim", "Warranty claim karanne kohomada?", None),
    ("returns", "திருப்பிக் கொடுப்பது எப்படி?", None),
    ("exchanges", "මේක මාරු කරගන්න පුළුවන්ද?", None),
    ("openingHours", "Are you open on Sundays?", "policy_question"),
    ("paymentMethods", "Do you accept bank transfer?", None),
])
def test_saved_policy_answers_work_with_a_product_selected(chat, monkeypatch, topic, question, intent):
    answer = "Our saved answer for this question."
    chat.session["selectedProductId"] = "buds"
    monkeypatch.setattr(public_chat_service, "session_catalog", lambda *_: {
        "business": {"storefrontPolicyAnswers": {topic: answer}, "storefrontFaq": "Old policy notes."},
        "products": catalogue(),
    })

    reply = chat.say(question, intent=intent, policyTopic=topic)

    if topic == "returns":
        assert reply["message"] == f"கடை வெளியிட்ட திருப்பித் தரும் விதிமுறைகள்:\n\n{answer}"
    elif topic == "paymentMethods":
        assert reply["message"] == f"Here’s what the shop lists for payment:\n\n{answer}"
    else:
        assert reply["message"] == answer
    assert reply["action"] == "conversation"
    assert chat.session["selectedProductId"] == "buds"
    assert chat.cart == []


def test_legacy_policy_notes_still_reach_the_model(chat, monkeypatch):
    monkeypatch.setattr(public_chat_service, "session_catalog", lambda *_: {
        "business": {"storefrontFaq": "Exchanges are available within 10 days."},
        "products": catalogue(),
    })

    def answer_from_policy(question, products, language, policies, history):
        assert products == []
        assert policies == "Exchanges are available within 10 days."
        return "You can exchange it within 10 days. [ANSWERED]"

    monkeypatch.setattr(public_chat_service, "generate_catalogue_answer", answer_from_policy)

    assert chat.say("How can I exchange it?")["message"] == "You can exchange it within 10 days."


@pytest.mark.parametrize("correction", [
    "powerbanks neme mata earbuds vala visthara dana ganna ona.",
    "Not powerbanks, but show me earbuds.",
])
def test_storefront_follows_the_corrected_category_after_an_anc_search(chat, monkeypatch, correction):
    earbuds = {**catalogue()[0], "description": "ENC for calls."}
    power_bank = {**catalogue()[1], "name": "Travel Power Bank", "categoryName": "PowerBanks"}
    monkeypatch.setattr(public_chat_service, "session_catalog", lambda *_: {
        "business": {"name": "Test shop"}, "products": [power_bank, earbuds],
    })

    chat.say("show me powerbanks")
    anc = chat.say("mata anc thiyena earbuds ewanavada")
    assert anc["products"] == []
    assert "ANC" in anc["message"]
    assert "ewanavada" not in anc["message"].casefold()

    # The explicit correction wins even when the classifier returns the prior category.
    reply = chat.say(correction, intent="show_category", categoryQuery="PowerBanks")
    assert [item["id"] for item in reply["products"]] == ["buds"]
    assert chat.session["lastCategoryShown"] == "Earbuds"
    assert "Earbuds" in reply["message"]
    if "neme" in correction:
        assert reply["language"] == "si"
        assert "මෙන්න" in reply["message"]
    assert chat.cart == []


def test_storefront_answers_anc_for_the_named_product(chat, monkeypatch):
    lite = {**catalogue()[0], "description": "ENC for calls. No ANC."}
    monkeypatch.setattr(public_chat_service, "session_catalog", lambda *_: {
        "business": {"name": "Test shop"}, "products": [lite],
    })
    monkeypatch.setattr(
        public_chat_service, "generate_product_answer",
        lambda *_: "It has ANC. " + public_chat_service.ANSWERED_MARKER,
    )

    reply = chat.say("Do you have ANC on the GM2 Pro Earbuds?", intent="product_question")

    assert reply["action"] == "product-answer"
    assert "No ANC" in reply["message"]
    assert "It has ANC" not in reply["message"]
    assert chat.cart == []


def test_a_feature_nobody_has_is_said_plainly(chat, monkeypatch):
    monkeypatch.setattr(
        public_chat_service,
        "session_catalog",
        lambda *a: {"business": {"name": "VS Tech", "storefrontFaq": ""},
                    "products": watch_catalogue()},
    )

    reply = chat.say("send me smart watches with satellite gps",
                     intent="show_category", categoryQuery="Smart watch")

    assert "match your request right now" in reply["message"]
    assert "let you know" not in reply["message"].casefold()
    assert not chat.session.get("availabilityOffer") and not reply["products"]


def test_the_ai_is_consulted_before_denying_a_feature(chat, monkeypatch):
    monkeypatch.setattr(
        public_chat_service,
        "session_catalog",
        lambda *a: {"business": {"name": "VS Tech", "storefrontFaq": ""},
                    "products": watch_catalogue()},
    )
    monkeypatch.setattr(
        public_chat_service,
        "generate_catalogue_answer",
        lambda *a, **k: "The Zeblace Gts 3 Smart Watch has an always-on "
                        "screen. [ANSWERED]",
    )

    reply = chat.say("send me smart watches with always on display",
                     intent="show_category", categoryQuery="Smart watch")

    # A seller may describe a feature in words the matcher does not know, so
    # the model gets a look before the customer is told it does not exist.
    assert "always-on" in reply["message"]
    assert [item["id"] for item in reply["products"]] == ["zeblace"]


def test_a_plain_category_request_still_lists_the_category(chat, monkeypatch):
    monkeypatch.setattr(
        public_chat_service,
        "session_catalog",
        lambda *a: {"business": {"name": "VS Tech", "storefrontFaq": ""},
                    "products": watch_catalogue()},
    )

    reply = chat.say("show me smart watches", intent="show_category",
                     categoryQuery="Smart watch")

    assert len(reply["products"]) == 2


def test_a_group_of_products_offers_to_compare_them(chat, monkeypatch):
    monkeypatch.setattr(
        public_chat_service,
        "session_catalog",
        lambda *a: {"business": {"name": "VS Tech", "storefrontFaq": ""},
                    "products": big_catalogue()},
    )

    reply = chat.say("show me earbuds", intent="show_category",
                     categoryQuery="Earbuds")

    # Comparing is the next thing a customer wants from a list and the hardest
    # thing to phrase by typing.
    assert len(reply["products"]) > 1
    assert "compare-these" in reply["suggestions"]


def test_a_single_product_does_not_offer_a_comparison(chat):
    reply = chat.say("tell me about GM2 pro", intent="product_question",
                     productQuery="GM2 pro")

    assert "compare-these" not in reply["suggestions"]


def test_the_compare_chip_sends_a_message_the_bot_acts_on(chat, monkeypatch):
    # The chip is only useful if its wording reaches the comparison branch.
    # "compare these" is what the storefront sends for this id.
    monkeypatch.setattr(
        public_chat_service,
        "generate_comparison_answer",
        lambda *a, **k: "| Spec | A | B |",
    )
    chat.session["lastShownProductIds"] = ["buds", "shoes"]

    reply = chat.say("compare these", intent="product_question")

    assert "| Spec |" in reply["message"]


def sim_watches():
    return [
        {"id": "t800", "name": "T800 Ultra Smart Watch", "categoryName": "Smart watch",
         "description": "Bluetooth calling, IP67 water resistant. No SIM slot.",
         "sellingPriceMinor": 130000, "weightGrams": 100, "availableStock": 48,
         "media": [], "variants": [{"id": "v-t800", "size": "", "availableStock": 48,
                                    "sellingPriceMinor": 130000, "weightGrams": 100}]},
        {"id": "zeblace", "name": "Zeblace Gts 3 Smart Watch", "categoryName": "Smart watch",
         "description": "AMOLED display, 30 days battery.",
         "sellingPriceMinor": 500000, "weightGrams": 100, "availableStock": 40,
         "media": [], "variants": [{"id": "v-zeb", "size": "", "availableStock": 40,
                                    "sellingPriceMinor": 500000, "weightGrams": 100}]},
    ]


def test_a_sinhala_feature_question_is_not_answered_with_products_lacking_it(
    chat, monkeypatch,
):
    monkeypatch.setattr(
        public_chat_service,
        "session_catalog",
        lambda *a: {"business": {"name": "VS Tech", "storefrontFaq": ""},
                    "products": sim_watches()},
    )

    reply = chat.say("sim danna puluwan smart watch nadda",
                     intent="product_question", productQuery="smart watch")

    # Both watches matched on "smart watch" and the bot asked which one was
    # meant - about two products that neither take a SIM. The Sinhala request
    # words were also being read as features, so nothing could ever match.
    assert "SIM danna puluwan smartwatch ekak na" in reply["message"]
    assert "which one" not in reply["message"].lower()


def test_no_unrelated_alternatives_when_the_feature_is_missing(
    chat, monkeypatch,
):
    monkeypatch.setattr(
        public_chat_service,
        "session_catalog",
        lambda *a: {"business": {"name": "VS Tech", "storefrontFaq": ""},
                    "products": sim_watches()},
    )

    reply = chat.say("sim danna puluwan ewa evanna", intent="product_question",
                     productQuery="smart watch")

    assert not reply["products"]
    assert "notify me" in reply["message"] and "ayeth message kalama" in reply["message"]
    assert "danwannam" not in reply["message"]


def power_banks():
    def bank(identifier, name, description, price):
        return {
            "id": identifier, "name": name, "categoryName": "PowerBanks",
            "description": description, "sellingPriceMinor": price,
            "weightGrams": 300, "availableStock": 20, "media": [],
            "variants": [{"id": f"v-{identifier}", "size": "",
                          "availableStock": 20, "sellingPriceMinor": price,
                          "weightGrams": 300}],
        }

    return [
        bank("wiwu", "WIWU Essen Power Bank", "10000mAh, 18W fast charging.", 399000),
        bank("xiaomi", "Xiaomi Power Bank", "20000mAh, 18W fast charge, dual USB.", 699000),
        bank("aspor", "ASPOR A337 Power Bank", "20000mAh with built-in cables.", 550000),
    ]


def test_a_feature_survives_an_order_intent(chat, monkeypatch):
    monkeypatch.setattr(
        public_chat_service,
        "session_catalog",
        lambda *a: {"business": {"name": "VS Tech", "storefrontFaq": ""},
                    "products": power_banks()},
    )

    reply = chat.say("send me 20000mah power banks", intent="start_order",
                     categoryQuery="PowerBanks")

    # The ordering branch asked "which PowerBanks would you like to order?"
    # and listed all three, ignoring the capacity entirely. A feature is a
    # filter whatever the customer intends to do with the result.
    assert [item["id"] for item in reply["products"]] == ["xiaomi", "aspor"]


def test_a_feature_survives_a_plain_listing_request(chat, monkeypatch):
    monkeypatch.setattr(
        public_chat_service,
        "session_catalog",
        lambda *a: {"business": {"name": "VS Tech", "storefrontFaq": ""},
                    "products": power_banks()},
    )

    reply = chat.say("show me 10000mah power banks", intent="show_category",
                     categoryQuery="PowerBanks")

    assert [item["id"] for item in reply["products"]] == ["wiwu"]


def test_a_question_about_one_product_is_not_treated_as_a_filter(chat, monkeypatch):
    monkeypatch.setattr(
        public_chat_service,
        "session_catalog",
        lambda *a: {"business": {"name": "VS Tech", "storefrontFaq": ""},
                    "products": power_banks()},
    )
    monkeypatch.setattr(
        public_chat_service,
        "generate_product_answer",
        lambda *a, **k: "The Xiaomi Power Bank is 20000mAh. [ANSWERED]",
    )

    reply = chat.say("is the Xiaomi Power Bank 20000mah?",
                     intent="product_question", productQuery="Xiaomi Power Bank")

    # Naming one product is a question about it, not a filter over a group.
    assert reply["action"] in {"show-product", "product-answer"}


def test_a_new_product_question_without_punctuation_gets_a_focused_answer(chat, monkeypatch):
    monkeypatch.setattr(
        public_chat_service, "generate_product_answer",
        lambda *_: "The case supports wireless charging. [ANSWERED]",
    )
    reply = chat.say("GM2 Pro Earbuds case eka wireless charge karanna puluwanda",
                     intent="product_question", searchTerms="case wireless charging")

    assert reply["action"] == "product-answer"
    assert reply["message"] == "The case supports wireless charging."
    assert chat.cart == []


def test_a_classified_product_question_does_not_need_question_marks_or_search_terms(chat, monkeypatch):
    monkeypatch.setattr(
        public_chat_service,
        "generate_product_answer",
        lambda *_args, **_kwargs: "The listing does not mention aptX support. "
        + public_chat_service.MISSING_FACT_MARKER,
    )

    reply = chat.say(
        "Does the GM2 Pro Earbuds support aptX",
        intent="product_question",
        productQuery="GM2 Pro Earbuds",
    )

    assert reply["action"] == "product-answer"
    assert "aptX" in reply["message"]
    assert chat.cart == []


def test_romanized_product_reply_keeps_the_answer_and_flags_the_missing_detail(chat, monkeypatch):
    product = {**catalogue()[0], "description": "Up to 8 hours of playback."}
    monkeypatch.setattr(public_chat_service, "session_catalog", lambda *_: {
        "business": {"name": "Test shop"}, "products": [product],
    })
    answer = "Playback eka up to 8 hours. Water resistance gana listing eke sadahan wela na."
    monkeypatch.setattr(public_chat_service, "generate_product_answer", lambda *_: f"{answer} [NO_DATA]")
    questions = []
    monkeypatch.setattr(public_chat_service, "notify_seller_attention", lambda *args: questions.append(args[3]))
    message = "GM2 Pro Earbuds battery eka kochchara da? Wessata use karanna puluwanda?"

    reply = chat.say(message, intent="product_question", language="si")

    assert reply["message"] == answer
    assert reply["language"] == "si"
    assert not questions
    assert chat.cart == []


@pytest.mark.parametrize(("question", "language", "answer"), [
    ("What can I plug into the Travel Hub Pro", "en", "You can connect an HDMI monitor if your phone supports DisplayPort Alt Mode."),
    ("Travel Hub Pro එකට monitor එක සම්බන්ධ කරන්න පුළුවන්ද?", "si", "Phone එක DisplayPort Alt Mode support කරනවා නම් HDMI monitor එකක් සම්බන්ධ කරන්න පුළුවන්."),
    ("Travel Hub Pro ekata monitor ekak gahanna puluwanda?", "si", "Phone eka DisplayPort Alt Mode support nam HDMI monitor eka connect karanna puluwan."),
    ("Travel Hub Pro மூலம் மானிட்டரை இணைக்க முடியுமா?", "ta", "உங்கள் போனில் DisplayPort Alt Mode இருந்தால் HDMI மானிட்டரை இணைக்கலாம்."),
])
def test_product_question_uses_the_exact_models_seller_description(chat, monkeypatch, question, language, answer):
    import json

    from app.services import ai_service

    base = {"id": "hub", "name": "Travel Hub", "description": "USB only.", "variants": []}
    condition = "HDMI output requires DisplayPort Alt Mode."
    pro = {**base, "id": "hub-pro", "name": "Travel Hub Pro", "description": condition}
    chat.session["selectedProductId"] = base["id"]
    monkeypatch.setattr(public_chat_service, "session_catalog", lambda *_: {
        "business": {"name": "Test shop"}, "products": [base, pro],
    })
    monkeypatch.setattr(public_chat_service, "generate_product_answer", ai_service.generate_product_answer)

    def model(prompt, **_):
        assert condition in prompt and "USB only." not in prompt
        return json.dumps({"answer": answer, "evidence": [condition], "missing": False})

    monkeypatch.setattr(ai_service, "request_ai_text", model)
    reply = chat.say(question, intent=None if language == "en" else "product_question", language=language)
    assert reply["action"] == "product-answer"
    assert reply["product"]["id"] == "hub-pro"
    assert reply["message"] == answer
    assert reply["language"] == language
    assert chat.cart == []


def test_storewide_search_uses_catalogue_instead_of_a_remembered_product(chat, monkeypatch):
    chat.session.update(selectedProductId="buds", lastCategoryShown="Earbuds")
    monkeypatch.setattr(
        public_chat_service, "generate_catalogue_answer",
        lambda question, products, *_: (
            "Runner Shoes meet that requirement. [ANSWERED]"
            if {item["id"] for item in products} == {"buds", "shoes"} else None
        ),
    )
    reply = chat.say("what do you have that grips wet pavement", intent="show_catalog",
                     searchTerms="running shoes wet grip slip resistance")

    assert [item["id"] for item in reply["products"]] == ["shoes"]
    assert chat.cart == []


@pytest.fixture
def followup_catalogue(chat, monkeypatch):
    earbuds, other = catalogue()
    items = [
        {**earbuds, "id": "pro", "name": "Pro Earbuds", "sellingPriceMinor": 800000,
         "variants": [{**earbuds["variants"][0], "id": "v-pro", "sellingPriceMinor": 800000}],
         "description": "ANC. Water-resistant housing."},
        {**earbuds, "id": "lite", "name": "Lite Earbuds", "sellingPriceMinor": 400000,
         "variants": [{**earbuds["variants"][0], "id": "v-lite", "sellingPriceMinor": 400000}],
         "description": "ANC available. Water resistance: not supported."},
        {**earbuds, "id": "unseen", "name": "Sport Earbuds", "sellingPriceMinor": 300000,
         "variants": [{**earbuds["variants"][0], "id": "v-unseen", "sellingPriceMinor": 300000}],
         "description": "Water resistant."},
        {**other, "id": "bank", "name": "Travel Power Bank", "categoryName": "PowerBanks"},
    ]
    monkeypatch.setattr(public_chat_service, "session_catalog", lambda *_: {
        "business": {"name": "Test shop"}, "products": items,
    })
    chat.session.update(lastShownProductIds=["lite", "pro"], lastCategoryShown="Earbuds", language="si")


@pytest.mark.parametrize("message", [
    "mavagen water resistant thiyenne monavalada",
    "Which of the above products are water resistant?",
    "Which of these earbuds has water resistance?",
])
def test_feature_followup_checks_only_the_visible_matches(chat, followup_catalogue, message):
    reply = chat.say(message)

    assert [item["id"] for item in reply["products"]] == ["pro"]
    assert chat.cart == []


def test_a_followup_that_cannot_be_confirmed_does_not_widen_the_list(chat, followup_catalogue):
    reply = chat.say("which of these has ENC?")
    assert reply["products"] == []
    assert chat.session["lastShownProductIds"] == ["lite", "pro"]


@pytest.mark.parametrize("question", [
    "is the second one water resistant?",
    "deweni eka water resistant da?",
    "දෙවෙනි එක water resistant ද?",
    "இரண்டாவது பொருள் water resistant ஆ?",
])
def test_a_second_item_question_uses_display_order_and_answers_the_feature(chat, followup_catalogue, question):
    reply = chat.say(question)
    assert reply["action"] == "product-answer"
    assert reply["product"]["id"] == "pro"


def test_a_sold_out_item_does_not_shift_the_visible_positions(chat, followup_catalogue):
    chat.session["lastShownProductIds"] = ["lite", "sold-out", "pro"]
    reply = chat.say("the second one")
    assert reply["product"] is None
    assert reply["products"] == []
    assert chat.session["lastShownProductIds"] == ["lite", "sold-out", "pro"]


@pytest.mark.parametrize("question", [
    "which of these is cheapest?",
    "mavagen aduma eka",
    "which of these is under LKR 5,000?",
])
def test_a_price_followup_ignores_an_unseen_cheaper_product(chat, followup_catalogue, question):
    reply = chat.say(question)
    assert [item["id"] for item in reply["products"]] == ["lite"]


def test_new_category_overrides_visible_products_and_stale_classifier(chat, followup_catalogue):
    reply = chat.say("show me powerbanks instead", intent="show_category", categoryQuery="Earbuds")
    assert [item["id"] for item in reply["products"]] == ["bank"]
    assert chat.session["lastShownProductIds"] == ["bank"]


@pytest.mark.parametrize("question", ["that is too expensive", "I don't like this one"])
def test_a_shopper_objection_offers_genuinely_cheaper_options(chat, followup_catalogue, question):
    chat.session.update(selectedProductId="pro", language="en")
    reply = chat.say(question)

    assert reply["action"] == "suggest-alternatives"
    assert [item["id"] for item in reply["products"]] == ["unseen", "lite"]
    assert "LKR 3,000.00" in reply["message"]
    assert chat.cart == []


def test_a_product_overview_does_not_repeat_what_the_card_shows(chat):
    reply = chat.say("tell me about GM2 pro", intent="product_question",
                     productQuery="GM2 pro")

    # The card carries name, price, warranty, stock and description in a
    # readable layout. Printing them in the message too showed everything
    # twice and pushed the card off a phone screen.
    assert reply["product"]["id"] == "buds"
    assert "Price: LKR" not in reply["message"]
    assert "Black wireless earbuds" not in reply["message"]
    # The card needs the facts it is now responsible for showing.
    assert reply["product"]["sellingPriceMinor"] == 450000


def test_the_conversation_window_accumulates_both_sides(chat, monkeypatch):
    monkeypatch.setattr(
        public_chat_service, "save_chat_message", REAL_SAVE_CHAT_MESSAGE,
    )
    chat.say("hello", intent="greeting")
    chat.say("show me earbuds", intent="show_category", categoryQuery="Earbuds")

    turns = chat.session["recentTurns"]
    roles = [turn["role"] for turn in turns]

    # Both halves, oldest first. Without the assistant's turns the model cannot
    # tell what "the second one" refers to.
    assert "customer" in roles and "assistant" in roles
    assert turns[0]["text"] == "hello"


def test_repeated_answers_are_not_collapsed(chat, monkeypatch):
    monkeypatch.setattr(
        public_chat_service, "save_chat_message", REAL_SAVE_CHAT_MESSAGE,
    )
    # "skip", "2" and "yes" repeat constantly in a checkout. An append that
    # deduplicates would quietly drop them and leave a history that never
    # happened.
    for _ in range(3):
        chat.say("skip")

    texts = [turn["text"] for turn in chat.session["recentTurns"]]

    assert texts.count("skip") == 3


def test_the_window_stays_small(chat, monkeypatch):
    monkeypatch.setattr(
        public_chat_service, "save_chat_message", REAL_SAVE_CHAT_MESSAGE,
    )
    for index in range(12):
        chat.say(f"message {index}")

    # Long enough for a browse, a few questions and a follow-up; short enough
    # that an old topic cannot outweigh the current one, and it caps the tokens
    # spent on history for every single call.
    assert len(chat.session["recentTurns"]) <= 12


def test_the_model_is_given_the_turns_before_the_current_message(chat, monkeypatch):
    monkeypatch.setattr(
        public_chat_service, "save_chat_message", REAL_SAVE_CHAT_MESSAGE,
    )
    # The real wrapper, so the spy below is actually reached.
    monkeypatch.setattr(
        public_chat_service, "storefront_intent", REAL_STOREFRONT_INTENT,
    )
    seen = {}
    monkeypatch.setattr(
        public_chat_service,
        "generate_storefront_intent",
        lambda message, names, categories, state, history=None, shown_products=None: seen.update(
            {"message": message, "history": list(history or [])},
        ) or {"intent": "product_question", "language": "en"},
    )

    chat.say("show me earbuds", intent="show_category", categoryQuery="Earbuds")
    chat.say("is the second one waterproof?")

    # The current message is passed separately; including it in the history too
    # would read as though the customer asked it twice.
    assert seen["message"] == "is the second one waterproof?"
    assert all(turn["text"] != seen["message"] for turn in seen["history"])
    assert any("earbuds" in turn["text"] for turn in seen["history"])


def test_a_partly_named_category_resolves_without_asking(chat, monkeypatch):
    monkeypatch.setattr(
        public_chat_service,
        "session_catalog",
        lambda *a: {"business": {"name": "VS Tech", "storefrontFaq": ""},
                    "products": [
                        {**item, "categoryName": "Routers and modems"}
                        for item in big_catalogue()[:4]
                    ]},
    )

    reply = chat.say("do you have routers", intent="unknown")

    # A seller writes "Routers and modems"; a customer types "routers".
    # Requiring every word meant the customer had to guess the seller's exact
    # wording or get nothing at all.
    assert reply["products"], reply["message"]
    assert "did not catch" not in reply["message"]


def test_a_model_code_alone_offers_that_product(chat):
    reply = chat.say("do you have the gm2", intent="unknown")

    # A code mixing letters and digits identifies one product even when the
    # rest of the name is wrong or missing.
    assert "Did you mean" in reply["message"]
    assert "GM2" in reply["message"]


def test_an_ambiguous_word_still_offers_the_category_list(chat, monkeypatch):
    monkeypatch.setattr(
        public_chat_service,
        "session_catalog",
        lambda *a: {"business": {"name": "VS Tech", "storefrontFaq": ""},
                    "products": big_catalogue()},
    )

    reply = chat.say("qwertyuiop", intent="unknown")

    # Nothing to guess at. Inventing a suggestion would be worse than asking.
    assert "Did you mean" not in reply["message"]
    assert reply["categories"]


def test_a_delivery_time_question_is_not_answered_with_a_price(chat, monkeypatch):
    monkeypatch.setattr(
        public_chat_service,
        "recommend_couriers",
        lambda _db, _biz, weight, _district: [
            {
                "courier": {"id": "c1", "name": "Royal Express",
                            "averageDeliveryDays": 3, "extraKgPriceMinor": 10000,
                            "districtFirstKgPricesMinor": {"gampaha": 45000}},
                "deliveryFeeMinor": 45000,
                "score": 90.0,
            },
        ],
    )
    reply = chat.say("delivery time eka kohomada", intent="delivery_quote")

    # Asking "how long does it take" and being told "I will check the fee",
    # twice, reads as not listening - the question was never registered.
    assert reply["action"] == "collect-quote-district"
    assert chat.session["customerDraft"]["deliveryQuestion"] == "time"
    assert "district" in reply["message"].casefold()
    assert "fee" not in reply["message"].casefold() and "LKR" not in reply["message"]

    reply = chat.say("Gampaha")

    # And the answer leads with the days rather than burying them under a
    # price breakdown the customer did not ask for.
    assert reply["message"].index("days") < reply["message"].index("LKR")


def test_a_delivery_fee_question_still_leads_with_the_price(chat):
    reply = chat.say("delivery fee kiyada", intent="delivery_quote")

    assert reply["action"] == "collect-quote-district"
    assert chat.session["customerDraft"]["deliveryQuestion"] == "fee"
    assert "district" in reply["message"].casefold()
    assert "fee" in reply["message"].casefold() and "LKR" not in reply["message"]

    reply = chat.say("Gampaha")

    assert reply["message"].startswith("Delivery to Gampaha")


def test_battery_fallback_keeps_the_second_question_open(chat, monkeypatch):
    product = {**catalogue()[0], "description": "Up to 8 hours of playback."}
    monkeypatch.setattr(public_chat_service, "session_catalog", lambda *_: {
        "business": {"name": "Test shop"}, "products": [product],
    })
    questions = []
    monkeypatch.setattr(public_chat_service, "notify_seller_attention", lambda *args: questions.append(args[3]))
    message = "GM2 Pro Earbuds battery eka kochchara da? Wessata use karanna puluwanda?"
    reply = chat.say(message, intent="product_question", language="si")
    assert "Up to 8 hours" in reply["message"]
    assert not questions
    assert "Ithuru tika thama hariyatama kiyanna ba." in reply["message"]
    assert "E gana mama balala kiyannam." not in reply["message"]
