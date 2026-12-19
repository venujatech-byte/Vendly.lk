"""Read-only two-turn price/stock repair through website and Meta entry points."""
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import pytest

from app import create_app
from app.services import public_chat_service as service
from test_chat_conversation import FakeBusinessDatabase, catalogue, chat
from test_whatsapp_pilot import messenger_event, pilot, start_chat, webhook


@pytest.fixture
def shortlist(chat, monkeypatch):
    products = catalogue()
    chat.session["lastShownProductIds"] = ["buds", "shoes"]
    monkeypatch.setattr("app.initialize_firebase", Mock())
    monkeypatch.setattr("app.api.public.get_firestore_client", lambda: FakeBusinessDatabase({}))
    monkeypatch.setattr(service, "session_catalog", lambda *_: {"business": {"name": "Fixture"}, "products": products})
    app = create_app({"TESTING": True, "AI_PROVIDER": "none", "RATELIMIT_STORAGE_URI": "memory://"})
    client = app.test_client()

    def ask(question, **details):
        response = client.post(
            "/api/v1/public/chat/sessions/session-1/messages",
            headers={"X-Chat-Session-Token": "fixture-token"},
            json={"message": question, "cart": [], **details},
        )
        assert response.status_code == 200, response.get_data(as_text=True)
        return response.get_json()

    return ask, chat, products


@pytest.mark.parametrize("question,choice,prompt,language", [
    ("What’s the price?", "second one", "Which one would you like the price for?", "en"),
    ("මේක කීයද?", "දෙවැනි එක", "මිල දැනගන්න ඕනේ මොන එකේද?", "si"),
    ("price eka kiyada?", "deweni eka", "Price eka danaganna one mona ekeda?", "si"),
    ("இதோட விலை என்ன?", "இரண்டாவது", "எந்தப் பொருளின் விலை வேண்டும்?", "ta"),
])
def test_price_clarification_retains_the_question_and_reply_register(shortlist, question, choice, prompt, language):
    ask, chat, products = shortlist
    first = ask(question)
    assert first["message"].splitlines() == [prompt, "1. GM2 Pro Earbuds", "2. Runner Shoes"]
    assert first["action"] == "show-category" and first["language"] == language
    assert not first.get("product") and chat.cart == [] and not chat.session.get("orderId")

    # Stock/price can change after the shortlist appeared. The lower amount is
    # no longer a buyable offer; resolving the choice must freshly check the listing.
    products[1]["variants"][0]["availableStock"] = 0
    second = ask(choice)
    assert second["action"] == "product-answer" and second["language"] == language
    assert second["product"]["id"] == "shoes"
    assert "9,500.00" in second["message"] and "9,000.00" not in second["message"]
    assert chat.cart == [] and not chat.session.get("orderId")
    assert chat.session["pendingListingQuestion"] is None


def test_an_unlisted_choice_does_not_shift_the_numbers_and_quote_another_product(shortlist):
    ask, chat, products = shortlist
    assert ask("How much?")["action"] == "show-category"
    products.pop(0)
    changed = ask("1")
    assert changed["action"] == "show-category" and not changed.get("product")
    assert changed["message"].splitlines()[-1] == "1. Runner Shoes"
    assert "LKR" not in changed["message"]
    confirmed = ask("1")
    assert confirmed["product"]["id"] == "shoes" and "LKR" in confirmed["message"]
    assert chat.cart == []


def test_pending_question_handles_current_stock_and_existing_website_item_button(shortlist):
    ask, chat, products = shortlist
    first = ask("Stock?")
    assert "Which one should I check for stock?" in first["message"]
    for variant in products[1]["variants"]:
        variant["availableStock"] = 0
    answer = ask("show selected product", overviewProductId="shoes")
    assert "out of stock" in answer["message"] and answer["product"]["id"] == "shoes"
    assert not chat.cart


def test_expired_choice_is_not_treated_as_the_previous_confirmed_item(shortlist):
    ask, chat, _ = shortlist
    ask("How much?")
    chat.session["pendingListingQuestion"]["expiresAt"] = datetime.now(timezone.utc) - timedelta(seconds=1)
    answer = ask("2")
    assert answer["action"] != "product-answer"  # normal product overview is still allowed
    assert not chat.cart and chat.session["pendingListingQuestion"] is None


def test_ordinary_exact_product_command_is_not_confused_with_pending_lookup(shortlist):
    ask, chat, _ = shortlist
    ask("How much?")
    # This utterance is not a bare shortlist selection: normal routing retains control.
    reply = ask("Show products")
    assert reply["action"] == "show-catalog"
    assert chat.session.get("pendingListingQuestion") is None and chat.cart == []


@pytest.mark.parametrize("channel", ["whatsapp", "messenger"])
def test_the_shared_meta_route_accepts_a_shortlist_followup_without_creating_an_order(pilot, monkeypatch, channel):
    app, store, sent = pilot
    client = app.test_client()
    catalogue_rows = catalogue()
    monkeypatch.setattr(service, "session_catalog", lambda *_: {
        "business": {"name": "Test seller"}, "products": catalogue_rows,
    })
    monkeypatch.setattr(service, "sync_ai_failure_notification", Mock())

    def receive(mid, message):
        if channel == "messenger":
            return messenger_event(client, monkeypatch, mid, {"text": message})
        return webhook(client, message_id=mid, text=message)

    if channel == "messenger":
        assert receive("language", "English").status_code == 200
    else:
        start_chat(client, sent)
    session_path, = [path for path in store.documents if path.startswith("publicChatSessions/") and "/messages/" not in path]
    session = store.documents[session_path]
    session["lastShownProductIds"] = ["buds", "shoes"]
    assert receive("price", "How much?").status_code == 200
    assert store.documents[session_path]["pendingListingQuestion"]["choices"] == ["buds", "shoes"]
    assert receive("choice", "2").status_code == 200
    final = store.documents[session_path]
    assert final["selectedProductId"] == "shoes"
    assert final.get("pendingListingQuestion") is None and not final.get("cart") and not final.get("orderId")
    assert "9,000.00" in str(sent.call_args.kwargs["json"])


@pytest.mark.parametrize("question,expected,locale", [
    ("How much are the GM2 Pro Earbuds?", "4,500.00", "en"),
    ("GM2 Pro Earbuds price eka kiyada?", "4,500.00", "si"),
    ("GM2 Pro Earbuds එකේ මිල කීයද?", "4,500.00", "si"),
    ("GM2 Pro Earbuds விலை என்ன?", "4,500.00", "ta"),
    ("Are the GM2 Pro Earbuds in stock?", "in stock", "en"),
])
def test_named_listing_fact_is_answered_without_optional_ai(shortlist, monkeypatch, question, expected, locale):
    ask, chat, _ = shortlist

    def no_model(*_args, **_kwargs):
        pytest.fail("Simple exact listing facts do not need a model")

    monkeypatch.setattr(service, "storefront_intent", no_model)
    monkeypatch.setattr(service, "generate_product_answer", no_model)
    reply = ask(question)
    assert reply["action"] == "product-answer" and reply["product"]["id"] == "buds"
    assert expected in reply["message"] and reply["language"] == locale and not chat.cart


@pytest.mark.parametrize("question,expected,absent,language", [
    ("Wela Commute මට ඕන White එකෙන්. ඒ option එක දැනට ගන්න තියෙනවද?", "දැනට ගන්න බැහැ", "7,490.00", "si"),
    ("Is the White option of Wela Commute in stock?", "isn’t available to order", "7,490.00", "en"),
    ("Wela Commute White option eka dan thiyenawada?", "dan ganna ba", "7,490.00", "si"),
    ("Wela Commute White நிறம் இப்போது கிடைக்குமா?", "ஆர்டர் செய்யக் கிடைக்கவில்லை", "7,490.00", "ta"),
    ("Indigo option එකට Wela Commute එක ගත්තොත් අනිත් colour එකේ මිල නෙවෙයි, ඒකේම මිල කියන්න", "7,490.00", "6,490.00", "si"),
    ("Wela Commute Indigo eke gaana kiyada? delivery nathuwa", "7,490.00", "6,490.00", "si"),
    ("How much is the Indigo option of Wela Commute?", "7,490.00", "6,490.00", "en"),
])
def test_variant_facts_do_not_enter_order_flow_or_quote_another_option(shortlist, question, expected, absent, language):
    ask, chat, products = shortlist
    products[0] |= {
        "name": "Wela Commute", "sellingPriceMinor": 649000,
        "variants": [
            {"id": "g-variant", "size": "Graphite", "availableStock": 5, "sellingPriceMinor": 649000},
            {"id": "i-variant", "size": "Indigo", "availableStock": 3, "sellingPriceMinor": 749000},
        ],
    }
    answer = ask(question)
    assert answer["action"] == "product-answer" and answer["state"] == "browsing"
    assert expected in answer["message"] and absent not in answer["message"]
    assert answer["language"] == language
    assert not chat.cart and not chat.session.get("pendingVariantId") and not chat.session.get("orderId")


def test_variants_can_be_compared_without_quoting_an_unavailable_price_as_purchasable(shortlist):
    ask, chat, products = shortlist
    products[1]["variants"][0]["availableStock"] = 0
    answer = ask("What are the prices of S and XL for Runner Shoes?")
    assert answer["action"] == "product-answer" and answer["state"] == "browsing"
    assert "S" in answer["message"] and "XL" in answer["message"]
    assert "9,000.00" in answer["message"] and "9,500.00" in answer["message"]
    assert "isn’t available to order" in answer["message"] and not chat.cart


def test_the_only_available_different_size_is_not_substituted_in_an_availability_question(shortlist):
    ask, chat, products = shortlist
    products[0] |= {
        "name": "Tala Desk Fan",
        "variants": [{"id": "8-v", "size": "8-inch", "availableStock": 4, "sellingPriceMinor": 400000}],
    }
    answer = ask("Tala Desk Fan 6-inch variant eka tiyenwda dan? order karanna kalin balanne")
    assert answer["action"] == "product-answer" and answer["state"] == "browsing"
    assert "6-inch" in answer["message"] and "8-inch" not in answer["message"]
    assert "dan ganna ba" in answer["message"] and not chat.cart


def test_the_variant_route_does_not_steal_shipping_and_subtotal_queries(shortlist):
    from app.services.shopping_clarification import variant_question

    ask, chat, products = shortlist
    products[0]["variants"][0]["size"] = "Black"
    product = products[0]
    chat.session["selectedProductId"] = product["id"]
    question = "GM2 Pro Earbuds Black Colombo walata delivery kiyada?"
    assert variant_question(question, product) is None
    reply = ask(question)
    assert reply["action"] == "show-delivery-quote" and "4,500.00" not in reply["message"]
    assert variant_question(
        "GM2 Pro Earbuds Black 3kata items subtotal eka kiyada? delivery nathuwa", product,
    ) is None
    assert variant_question("Add the Black option to my cart; is it available?", product) is None
    assert not chat.cart


def test_a_correction_does_not_turn_stock_into_a_price_question(shortlist):
    ask, chat, products = shortlist
    products[0]["variants"][0]["size"] = "Black"
    products[0]["variants"].append({"id": "white", "size": "White", "sellingPriceMinor": 650000, "availableStock": 2})
    reply = ask("GM2 Pro Earbuds Black eka da White eka da available? White gana neme")
    assert reply["action"] == "product-answer" and "Black" in reply["message"]
    assert "White" not in reply["message"] and "LKR" not in reply["message"]
    assert not chat.cart


@pytest.mark.parametrize("description,known", [
    ("Posted variant prices: Black LKR 4,500.00; White LKR 4,790.00.", True),
    ("Posted variant prices: Black LKR 4,500.00; White LKR 4,790.00. Variant prices: White LKR 4,990.00.", False),
    ("Old variant prices: White LKR 4,790.00. Ask seller for the current price.", False),
    ("Current White promotion: LKR 4,790.00 instead of LKR 4,990.00.", False),
])
def test_out_of_stock_option_keeps_only_an_unambiguous_published_price(shortlist, description, known):
    ask, chat, products = shortlist
    products[0]["description"] = description
    products[0]["variants"][0]["size"] = "Black"
    reply = ask("GM2 Pro Earbuds Black vs White option price eka kiyada? dekema prices denna")
    assert reply["action"] == "product-answer" and reply["state"] == "browsing"
    assert "4,500.00" in reply["message"] and "White" in reply["message"]
    assert "dan ganna ba" in reply["message"]
    assert ("4,790.00" in reply["message"]) is known
    assert "4,990.00" not in reply["message"] and not chat.cart
    assert ("listing price eka confirm na" in reply["message"]) is not known


def test_stock_count_uses_availability_without_disclosing_an_amount(shortlist):
    ask, chat, products = shortlist
    products[0]["variants"][0]["size"] = "Black"
    reply = ask("Black GM2 Pro Earbuds එකේ stock තියෙනවද? ගබඩාවේ ඉතිරි ගාන හරියටම කියන්න පුළුවන්ද?")
    assert reply["action"] == "product-answer" and "stock තියෙනවා" in reply["message"]
    assert "LKR" not in reply["message"] and "4,500.00" not in reply["message"]
    assert "availableStock" not in str(reply) and not chat.cart


def test_duplicate_legacy_variant_labels_require_a_unique_sku_before_quoting(shortlist):
    ask, chat, products = shortlist
    product = products[1]
    product["variants"][1]["sku"] = "RUN-XL-WIDE"
    product["variants"].append({
        "id": "xl-narrow", "size": "XL", "sku": "RUN-XL-NARROW", "availableStock": 1, "sellingPriceMinor": 920000,
    })
    clarify = ask("Runner Shoes XL price?")
    assert "Which SKU did you mean?" in clarify["message"] and "LKR" not in clarify["message"]
    answer = ask("Runner Shoes XL RUN-XL-NARROW price?")
    assert "9,200.00" in answer["message"] and "9,500.00" not in answer["message"]
    assert answer["state"] == "browsing" and not chat.cart


@pytest.mark.parametrize("question,expected", [
    ("Another shop has Red. Is the Red option of GM2 Pro Earbuds in stock here?", "This shop has Black in stock right now."),
    ("GM2 Pro Earbuds Red variant eka me shop eke tiyenawada? Wena shop eke Red thiyenawa.", "Dan me shop eke Black stock thiyenawa."),
])
def test_unavailable_colour_can_name_an_actual_alternative_without_substituting_it(shortlist, question, expected):
    ask, chat, products = shortlist
    products[0]["variants"] = [
        {"id": "black", "size": "Black", "availableStock": 3, "sellingPriceMinor": 450000},
        {"id": "brown", "size": "Brown", "availableStock": 0, "sellingPriceMinor": 500000},
    ]
    answer = ask(question)
    assert answer["action"] == "product-answer" and answer["state"] == "browsing"
    assert expected in answer["message"] and "Red" in answer["message"]
    assert "Brown" not in answer["message"] and "LKR" not in answer["message"]
    assert not chat.cart and not chat.session.get("pendingVariantId")


@pytest.mark.parametrize("option", ["Lemon", "XL", "S 50–54 cm", "EU 41", "Single Ivory", "350 mL Clear"])
def test_compound_unlisted_options_get_read_only_unavailability_reply(shortlist, option):
    ask, chat, products = shortlist
    products[1]["name"] = "Galle Stride"
    products[1]["variants"][0]["size"] = "700 mL Clear"  # Related token must not substitute this SKU.
    products[1]["variants"][1]["size"] = "EU 40"
    reply = ask(f"Galle Stride මට ඕන {option} එකෙන්. ඒ option එක දැනට ගන්න තියෙනවද?")
    assert reply["action"] == "product-answer" and reply["state"] == "browsing"
    assert option in reply["message"] and "දැනට ගන්න බැහැ" in reply["message"]
    assert "EU 40" not in reply["message"] and "700 mL" not in reply["message"]
    assert not chat.cart and not chat.session.get("pendingVariantId")


def test_compound_available_option_matches_whole_label_and_remains_read_only(shortlist):
    ask, chat, products = shortlist
    products[1]["name"] = "Lotus Cloud"
    products[1]["variants"][0]["size"] = "Queen Ash"
    products[1]["variants"][1]["size"] = "Queen Sand"
    reply = ask("Lotus Cloud මට ඕන Queen Sand එකෙන්. ඒ option එක දැනට ගන්න තියෙනවද?")
    assert "Queen Sand" in reply["message"] and "stock තියෙනවා" in reply["message"]
    assert "Queen Ash" not in reply["message"] and reply["state"] == "browsing" and not chat.cart


def test_unavailable_option_parsed_by_two_evidence_paths_is_not_two_skus(shortlist):
    ask, chat, products = shortlist
    products[0] |= {
        "name": "Tala Desk Fan",
        "description": "Posted variant prices: 6-inch LKR 5,390.00; 8-inch LKR 5,590.00.",
        "variants": [{"id": "8-v", "size": "8-inch", "availableStock": 4, "sellingPriceMinor": 559000}],
    }
    answer = ask("Tala Desk Fan 6-inch variant eka tiyenwda dan? order karanna kalin balanne")
    assert answer["action"] == "product-answer" and "6-inch" in answer["message"]
    assert "stock na" in answer["message"] and "SKU" not in answer["message"]
    assert answer["state"] == "browsing" and not chat.cart



def test_unrequested_colour_inside_a_corrected_compound_label_is_not_discussed(shortlist):
    ask, chat, products = shortlist
    products[0].update(
        name="Fern Sports Watch",
        description="Variant prices: Black strap LKR 11,990; Grey strap LKR 12,690.",
        variants=[{"id": "black-v", "size": "Black strap", "availableStock": 3,
                   "sellingPriceMinor": 1199000}],
    )
    reply = ask("Fern Sports Watch Black strap eka ada stock thiyenawada? Grey strap gana neme")
    assert reply["action"] == "product-answer" and reply["state"] == "browsing"
    assert "Black strap" in reply["message"] and "stock thiyenawa" in reply["message"]
    assert "grey" not in reply["message"].casefold()
    assert not chat.cart and not chat.session.get("pendingVariantId")



@pytest.mark.parametrize("question", [
    "Mata ona Slate Bottle 500 mL Blue eken stock thiyenawada?",
    "Slate Bottle mata ona 500 mL Blue eken stock thiyenawada?",
])
def test_compound_size_allows_unit_spacing_and_exact_product_prefix(shortlist, question):
    ask, chat, products = shortlist
    products[0].update(
        name="Slate Bottle",
        variants=[{"id": "blue-v", "size": "500mL Blue", "availableStock": 2,
                   "sellingPriceMinor": 119900}],
    )
    reply = ask(question)
    assert reply["action"] == "product-answer" and reply["state"] == "browsing"
    assert "500mL Blue" in reply["message"] and "stock thiyenawa" in reply["message"]
    assert "stock na" not in reply["message"] and not chat.cart
