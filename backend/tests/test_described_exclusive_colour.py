"""A listing's exclusive colour is not a stock claim or another store's offer."""

import pytest

from app import create_app
from app.services import ai_service, public_catalog_service, public_chat_service
from firestore_memory import MemoryFirestore
from scripts import replay_lk_storefront as replay


@pytest.fixture
def storefront(monkeypatch):
    db = MemoryFirestore()
    monkeypatch.setattr("app.initialize_firebase", lambda _settings: None)
    monkeypatch.setattr("app.api.public.get_firestore_client", lambda: db.client)
    monkeypatch.setattr(public_catalog_service, "_STORE_CACHE", {})
    monkeypatch.setattr(public_chat_service, "get_rtdb_reference", lambda _path: None)
    monkeypatch.setattr(public_chat_service, "sync_ai_failure_notification", lambda *_: None)
    monkeypatch.setattr(public_chat_service, "notify_seller_attention", lambda *_: None)
    monkeypatch.setattr(ai_service, "request_ai_text", lambda *_args, **_kwargs: None)
    client = create_app({"TESTING": True, "AI_PROVIDER": "none", "RATELIMIT_STORAGE_URI": "memory://"}).test_client()

    def ask(shop, description, *, sku="RC-300", size="", stock=17, question=None, **extra):
        db.put(f"businesses/{shop}", {"name": f"{shop} crafts", "shortCode": f"{shop}-shop", "status": "active"})
        db.put(f"shortLinks/{shop}-shop", {"type": "store", "businessId": shop, "status": "active"})
        product_id = f"{shop}-clip"
        db.put(f"businesses/{shop}/products/{product_id}", {
            "name": "Ribbon Clip", "shortCode": f"{shop}-listing", "status": "active",
            "categoryName": "Clips", "description": description, "sellingPriceMinor": 74500,
            "availableStock": stock, "variantSummaries": [{
                "id": f"{shop}-sku", "size": size, "sku": sku, "stockAvailable": stock,
                "sellingPriceMinor": 74500,
            }],
            **extra,
        })
        session_dir = f"publicChatSessions/{shop}-session"
        token = f"{shop}-token"
        db.put(session_dir, {
            "businessId": shop, "state": "browsing", "status": "active", "language": "en",
            "tokenHash": public_chat_service.token_hash(token), "selectedProductId": product_id,
            "cart": [], "customerDraft": {},
        })
        versions = db.versions.copy()
        response = client.post(f"/api/v1/public/chat/sessions/{shop}-session/messages",
                               headers={"X-Chat-Session-Token": token}, json={
            "message": question or "Another shop has Red. Is the Ribbon Clip Red variant in stock here?",
        })
        assert response.status_code == 200, response.get_data(as_text=True)
        session = db.documents[session_dir]
        assert session["state"] == "browsing" and session["cart"] == [] and session["customerDraft"] == {}
        assert not (session.get("orderId") or session.get("pendingVariantId"))
        assert all(path == session_dir or path.startswith(f"{session_dir}/messages/")
                   for path, version in db.versions.items() if version != versions.get(path))
        body = response.get_json()
        assert "availableStock" not in str(body) and "17 in stock" not in body["message"]
        return body

    return ask


def test_exclusive_colour_frozen_seller_scope_case_stays_read_only():
    path = replay.BACKEND / "tests/data/lk_acceptance/vendly_scale_supplement.py"
    cases, fixtures = replay.load([path], [], [])
    case = next(row for row in cases if row["id"] == "supplement.two-sellers-name-collision.only-black")
    with replay.Replay() as route:
        result = route.case(case, fixtures[case["fixture"]])
    assert result["passed"], result
    assert result["readOnlyWorkflow"] == "stayed_read_only"
    assert "Red option එක දැනට ගන්න බැහැ" in result["reply"]
    assert "Black පාට විතර" in result["reply"] and "Black stock" not in result["reply"]


def test_two_current_stores_with_same_canonical_product_have_separate_colour_evidence(storefront):
    harbour = storefront("harbour", "Three clips per pack. This shop offers the Black option only.")
    garden = storefront("garden", "Colour: Green only.")
    unknown = storefront("hill", "Three clips per pack.")
    for shop, body, own, other in (
        ("harbour", harbour, "Black", "Green"), ("garden", garden, "Green", "Black"),
    ):
        assert body["product"]["id"] == f"{shop}-clip"
        assert f"The listing description names {own} as its only colour." in body["message"]
        assert other not in body["message"] and f"{own} in stock" not in body["message"]
        assert "Red isn’t available to order" in body["message"]
        assert "LKR" not in body["message"]
    assert "Black" not in unknown["message"] and "Green" not in unknown["message"]


@pytest.mark.parametrize("description,extra", [
    ("The buyer noticed its Black finish in one photo.", {}),
    ("Customer review: Current seller has the Black variant only.", {}),
    ("Reviews:\nCurrent seller has the Black variant only.", {}),
    ("Promotion:\nOnly available in Black.", {}),
    ("Available in Black only during today's promotion.", {}),
    ("Colour: Black only. Available in Blue only.", {}),
    ("Colour: Black only. Colour: Cerulean.", {}),
    ("Colour: Black only. Black is no longer sold.", {}),
    ("The seller hasn't documented the colour.", {"aiDescription": "Colour: Black only."}),
])
def test_unattributed_conflicting_or_ai_colour_is_not_promoted(storefront, description, extra):
    body = storefront("shore", description, **extra)
    assert body["action"] == "product-answer"
    assert "Red isn’t available to order" in body["message"]
    assert "Black" not in body["message"] and "only colour" not in body["message"]


@pytest.mark.parametrize("variant,other_copy", [
    ({"size": "Blue"}, "This shop has Blue in stock right now."),
    ({"size": "Cerulean"}, None),
    ({"sku": "RC-BLU-300"}, None),
    ({"colourName": "Blue"}, None),
])
def test_live_structured_colours_take_priority_over_exclusive_description(storefront, variant, other_copy):
    body = storefront("shore", "Colour: Black only.", **variant)
    assert "Red isn’t available to order" in body["message"]
    assert "Black" not in body["message"] and "only colour" not in body["message"]
    if other_copy:
        assert other_copy in body["message"]


@pytest.mark.parametrize("hidden_label", ["", "Blue"])
def test_no_live_sku_does_not_confirm_a_description_over_hidden_stock_options(storefront, hidden_label):
    body = storefront("shore", "Available in Black only.", stock=0, size=hidden_label)
    assert not body.get("product", {}).get("inStock", False)
    assert "Black in stock" not in body["message"] and "only colour" not in body["message"]
    assert "Blue" not in body["message"] and "LKR" not in body["message"]


@pytest.mark.parametrize("question,locale,wording", [
    ("Ribbon Clip Red variant eka dan thiyenawada?", "si", "Listing eke sandahan karala thiyenne Black paata witharai."),
    ("Ribbon Clip Red நிறம் இப்போது கிடைக்குமா?", "ta", "பட்டியலில் Black நிறம் மட்டுமே குறிப்பிடப்பட்டுள்ளது."),
])
def test_description_attribution_preserves_local_reply_register(storefront, question, locale, wording):
    body = storefront("shore", "Available in Black only.", question=question)
    assert body["language"] == locale and wording in body["message"]


@pytest.mark.parametrize("question", [
    "How much is the Red option of Ribbon Clip?",
    "Ribbon Clip මට ඕන XL එකෙන්. ඒ option එක දැනට ගන්න තියෙනවද?",
    "Is the Gray colour of Ribbon Clip in stock?",
])
def test_description_does_not_answer_other_topics_or_treat_grey_and_gray_as_different(storefront, question):
    body = storefront("shore", "Colour: Grey only.", question=question)
    assert "only colour" not in body["message"] and "පාට විතර" not in body["message"]


@pytest.mark.parametrize("question", [
    "Is the Red variant of Ribbon Clip in stock?",
    "Ribbon Clip Red variant now in stock?",
])
def test_named_single_colour_reattributes_only_the_primary_current_description(storefront, question):
    body = storefront("shore", "Available in Black only.", question=question,
                      aiDescription="Available in Orange only.")
    assert "Red isn’t among the currently listed options" in body["message"]
    assert "The listing description names Black as its only colour." in body["message"]
    assert "Orange" not in body["message"] and "Black is in stock" not in body["message"]
    assert "LKR" not in body["message"]


@pytest.mark.parametrize(("variant","required"), [
    ({"size":"Red"}, "Red is in stock"),
    ({"size":"Blue"}, "Red isn’t among the currently listed options"),
    ({"sku":"RC-BLU-300"}, "Red isn’t among the currently listed options"),
    ({"colourName":"Blue"}, "Red isn’t among the currently listed options"),
])
def test_named_variant_stock_keeps_structured_options_ahead_of_description(storefront, variant, required):
    body = storefront("shore", "Available in Black only.",
                      question="Is the Red variant of Ribbon Clip in stock?", **variant)
    assert required in body["message"]
    assert "Black" not in body["message"] and "only colour" not in body["message"]


@pytest.mark.parametrize("question", [
    "What is the price and stock for the Red variant of Ribbon Clip?",
    "Ribbon Clip Red variant එකේ මිල කීයද? දැනට stock තියෙනවද?",
    "Ribbon Clip Red நிறத்தின் விலை என்ன? கையிருப்பில் இருக்கிறதா?",
    "Are Ribbon Clip Red and Teal options in stock?",
    "Are Ribbon Clip Red and Green options in stock?",
    "Can you compare price and stock for Red and Teal options of Ribbon Clip?",
])
def test_mixed_or_incomplete_option_requests_do_not_get_a_description_substitute(storefront, question):
    body = storefront("shore", "Available in Black only.", question=question)
    assert "Black" not in body["message"] and "only colour" not in body["message"]
    if " and Teal " in question or " and Green " in question:
        assert body["action"] == "conversation" and "Which option" in body["message"]
    assert "LKR" not in body["message"]
