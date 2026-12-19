"""Current authorized public condition evidence; does not load order or model data."""
from copy import deepcopy
from unittest.mock import Mock

import pytest

from app.services import ai_service, public_chat_service as chat
from app.services.public_listing_condition import listed_condition, listing_condition_question
from test_meta_category_menu_retry import NEW, _payload_menu, signed_local
from test_meta_saved_stock_notice import _sent_texts
from test_public_current_shop_hours import _authorized_hours_store
from test_whatsapp_pilot import pilot  # noqa: F401


MAIN = "Maple Trail Camera"
OTHER = "Linden Trail Camera"
OPEN = "In the box: strap. Condition: open box. Seller warranty: 3 months."
FRESH = "Condition: brand new. In the box: stand. Seller warranty: 12 months."
EN = f"Is the {MAIN} new or has the box been opened?"
SI = f"{MAIN} එක අලුත්ද, කලින් පාවිච්චි කරපු එකක්ද?"
SL = f"{MAIN} eka second-hand da, aluth ekakda?"
TA = f"{MAIN} புதுசா, ஏற்கனவே பெட்டியைத் திறந்ததா?"
CASES = ((EN, "en", "open box"), (SI, "si", "පෙට්ටිය විවෘත කර ඇති"),
         (SL, "si-Latn", "open box"), (TA, "ta", "பெட்டி திறக்கப்பட்டது"),
         (f"{MAIN} packet eka aluth ekakda, open box/customer return ekakda?", "si-Latn", "open box"),
         (f"What is the listed condition of {MAIN}?", "en", "open box"),
         (f"{MAIN} eka aluthma ekakda, box eka kalin arala thiyenawada?", "si-Latn", "open box"),
         (f"{MAIN} එකේ තත්ත්වය මොකක්ද?", "si", "පෙට්ටිය විවෘත කර ඇති"),
         (f"{MAIN} மாடலின் நிலை என்ன?", "ta", "பெட்டி திறக்கப்பட்டது"))
PROTECTED = ("status", "state", "selectedProductId", "detailProductId",
             "lastShownProductIds", "previousShownProductIds", "cart", "customerDraft",
             "checkoutQuote", "orderId", "orderIds", "paymentReceiptDraft",
             "pendingVariantId", "pendingOrderNumber", "recentTurns", "replyLocale", "language")


def _protected(store, path):
    return {key: deepcopy(store.documents[path].get(key)) for key in PROTECTED}


def _product(name, code, source, ai="", status="active"):
    return {
        "name": name, "shortCode": code, "status": status, "categoryName": "Trail Cameras",
        "description": source, "aiDescription": ai, "sellingPriceMinor": 120075,
        "availableStock": 4, "stockStatus": "in-stock", "weightGrams": 500,
        "variantSummaries": [{"id": f"{code}-standard", "size": "Standard", "sellingPriceMinor": 120075,
                              "stockAvailable": 4, "stockStatus": "in-stock"}],
    }


@pytest.fixture
def real_shop(pilot, monkeypatch):
    client, store, sent, business, code, seller_headers, _ = _authorized_hours_store(pilot, monkeypatch)
    monkeypatch.setattr("app.api.products.get_firestore_client", lambda: store.client)
    # The production product writer/transaction/revision run. MemoryFirestore
    # cannot apply the unrelated post-write analytics Increment + timestamp,
    # and optional search indexing is not part of the publication contract.
    monkeypatch.setattr("app.services.product_service.refresh_listing", Mock(return_value=None))
    monkeypatch.setattr("app.api.products.bump_analytics_version", Mock(return_value=None))
    deny = Mock(side_effect=AssertionError("A listing condition must not call a model or change domain state"))
    for method in ("create_order", "create_public_chat_order", "update_order", "notify_seller_attention",
                   "model_conversation_history"):
        monkeypatch.setattr(chat, method, deny)
    monkeypatch.setattr(ai_service, "request_ai_text", deny)

    def ask(question, *, description=OPEN, generated="", duplicate=False, hide=False, inactive_shop=False,
            via_writer=False, title=MAIN, other_title=None):
        store.put(business + "/products/maple", _product(
            title, "MP", "" if via_writer else description, generated, status="inactive" if hide else "active",
        ))
        store.put(business + "/products/linden", _product(other_title or (title if duplicate else OTHER), "LI", FRESH))
        if via_writer:
            cached = client.get(f"/api/v1/public/stores/{code}")
            assert cached.status_code == 200 and next(
                row["description"] for row in cached.get_json()["products"] if row["id"] == "maple"
            ) == ""
            saved = client.patch("/api/v1/businesses/pilot/products/maple", headers=seller_headers,
                                 json={"description": description})
            assert saved.status_code == 200 and saved.get_json()["product"]["description"] == description
        public = client.get(f"/api/v1/public/stores/{code}")
        assert public.status_code == 200, public.get_json()
        published = {row["id"]: row for row in public.get_json()["products"]}
        assert set(published) == ({"linden"} if hide else {"maple", "linden"})
        if not hide:
            assert published["maple"]["description"] == description
        made = client.post("/api/v1/public/chat/sessions", json={"storeCode": code}).get_json()
        path = f"publicChatSessions/{made['sessionId']}"
        store.put(path, {**store.documents[path], "selectedProductId": "linden", "detailProductId": "linden",
                         "lastShownProductIds": ["linden"], "previousShownProductIds": ["maple"],
                         "cart": [{"variantId": "LI-standard", "quantity": 1}],
                         "customerDraft": {"deliveryNote": "Fictional draft stays"},
                         "recentTurns": [{"role": "customer", "text": "Keep prior shopping context."}]})
        if inactive_shop:
            # A cache entry from the active shop must not authorize a retired state.
            store.put(business, {**store.documents[business], "status": "inactive"})
        before = _protected(store, path)
        other_documents = deepcopy({k: v for k, v in store.documents.items() if not k.startswith("publicChatSessions/")})
        response = client.post(f"/api/v1/public/chat/sessions/{made['sessionId']}/messages",
                               headers={"X-Chat-Session-Token": made["sessionToken"]}, json={"message": question})
        assert response.status_code == 200 and response.headers.getlist("Cache-Control") == ["no-store"]
        assert _protected(store, path) == before
        assert other_documents == {k:v for k,v in store.documents.items() if not k.startswith("publicChatSessions/")}
        deny.assert_not_called()
        sent.assert_not_called()
        body = response.get_json()
        assert set(body) == {"message", "action", "state", "language", "readOnlyMenu"}
        assert body["action"] == "conversation" and body["state"] == "browsing" and body["readOnlyMenu"]
        return body

    return ask


@pytest.mark.parametrize("question,locale,answer", CASES)
def test_real_store_uses_own_published_plain_condition_not_other_item(real_shop, question, locale, answer):
    assert listing_condition_question(question).locale == locale
    body = real_shop(question)
    assert answer in body["message"] and body["language"] == ("si" if locale=="si-Latn" else locale)
    assert all(fragment not in body["message"] for fragment in (
        "brand new", "3 months", "Linden", "strap", "certified", "factory sealed", "in stock", "1200",
    ))
    if question == SL:
        assert "Kalin pawichchi karada kiyala listing eke sadahan wela naha" in body["message"]


@pytest.mark.parametrize(("kwargs", "fragment"), [
    ({"description": "", "generated": "Condition: brand new."}, "can’t confirm"),
    ({"description": "Condition: open box. Condition: brand new."}, "can’t confirm"),
    ({"description": "Condition: brand new. Box opened for inspection."}, "can’t confirm"),
    ({"description": "Condition: open box. The black option is the display unit."}, "can’t confirm"),
    ({"description": "Condition: brand new. Only for the Black option."}, "can’t confirm"),
    ({"description": "Condition: brand new if available."}, "can’t confirm"),
    ({"description": "Condition: display unit. Condition: display unit."}, "can’t confirm"),
    ({"description": "Condition: display unit.\nCondition:"}, "can’t confirm"),
    ({"description": "Condition details: brand new."}, "can’t confirm"),
    ({"duplicate": True}, "More than one listing"),
    ({"hide": True}, "can’t confirm"),
    ({"inactive_shop": True}, "can’t confirm"),
])
def test_unsupported_scope_or_missing_source_never_borrows_condition(real_shop, kwargs, fragment):
    body = real_shop(EN, **kwargs)
    assert fragment in body["message"]
    assert not any(value in body["message"] for value in ("brand new", "open box", "display unit", "seller refurbished", "1200"))


@pytest.mark.parametrize(("description", "wanted"), [
    ("Condition: open-box.", "open box"), ("Condition: brand new.", "brand new"), ("Condition: new.", "new"),
    ("Condition: seller refurbished.", "seller refurbished"), ("Condition: display unit.", "display unit"),
    ("Condition: pre-owned.", "used"), ("Condition: Used. Suitable for outdoor photography.", "used"),
    ("Box opened for photos. Condition: brand new.", None), ("Condition: fully refurbished.", None),
    ("Condition: not used.", None), ("Condition: used… Condition: brand new.", None),
])
def test_condition_value_is_whole_primary_statement_not_guesswork(description, wanted):
    assert listed_condition({"description": description, "aiDescription": "Condition: brand new."}) == wanted


@pytest.mark.parametrize("prompt", [
    f"Is the {MAIN} factory sealed?",
    f"Is the {MAIN} manufacturer-certified refurbished?",
    f"Do you have proof that this {MAIN} is unused?",
    f"Is the {MAIN} new or open box? Add one to my cart.",
    f"What comes in the box with {MAIN}?",
    f"Can I return my {MAIN} if the box has been opened?",
    f"Are {MAIN} and {OTHER} both new?",
    f"Is the Black option for {MAIN} new or open box?",
    f"Is the {MAIN} new and how much is it?",
    f"{MAIN} eke warranty eka maasa keeyada?",
    "இந்த ஆர்டருக்கு இப்போது பதிவான பண நிலை என்ன?",
    "මේ ඇණවුමේ තත්ත්වය මොකක්ද?",
    f"{MAIN} உற்பத்தியாளர் சான்றளித்த புதுப்பித்த சாதனமா?",
])
def test_other_requests_do_not_enter_condition_only_route(prompt):
    assert listing_condition_question(prompt) is None


def test_both_signed_existing_menus_remain_accepted_and_no_new_domain_action(signed_local, monkeypatch):
    channel, store, sent, receive, _, sender, path = signed_local
    assert receive("fixture-condition-menu", NEW).status_code==200 and _payload_menu(sent)
    menu = {k:deepcopy(store.documents[sender].get(k)) for k in ("menu","menuExpiresAt","menuProviderAccepted")}
    before = _protected(store,path)
    monkeypatch.setattr(chat,"session_catalog",lambda *_:{
        "business":{"status":"active"},"products":[{"id":"maple", **_product(MAIN,"MP",OPEN)}],
    })
    deny = Mock(side_effect=AssertionError("Condition explanation cannot call a model"))
    monkeypatch.setattr(ai_service, "request_ai_text", deny)
    sent.reset_mock()
    q,term = (SL, "open box") if channel == "whatsapp" else (TA, "பெட்டி திறக்கப்பட்டது")
    assert receive("fixture-typed-listing-condition", q).status_code==200
    assert len(texts:=_sent_texts(sent))==1 and term in texts[0]
    assert not _payload_menu(sent)
    assert {k:store.documents[sender].get(k) for k in menu}==menu
    assert _protected(store,path)==before
    deny.assert_not_called()


def test_explicit_tamil_copy_is_a_single_turn_setting(real_shop):
    body = real_shop(EN + " Reply in Tamil.")
    assert body["language"] == "ta" and "பெட்டி திறக்கப்பட்டது" in body["message"]


SCOPED = (
    "Warranty eligibility:\nCondition: brand new.",
    "**Return requirements:**\n\nCondition: open box.",
    "## Accessory notes\nCondition: brand new.",
    "Variant options:\n- Condition: open box.",
    "### Unverified seller notes\nCondition: brand new.",
    "# Warranty\n## Product details\nCondition: open box.",
    "Warranty requirements:\n  ### Product details\nCondition: brand new.",
    "Return eligibility.\nCondition: open box.",
    "For warranty claims only.\nCondition: brand new.",
    "Warranty terms: eligible models. Condition: brand new.",
    "Camera uses AA batteries. Return requirements. Condition: brand new.",
    "Box contents: one adapter.\nCondition: open box.",
    "Condition: open box. Seller warranty: 3 months. Condition: brand new.",
    "Condition: open box.\nSeller warranty period: 3 months.\nCondition: brand new.",
    "Condition: open box. Generic accessories: cable. Condition: brand new.",
    "உத்தரவாத நிபந்தனைகள்:\nCondition: open box.",
)


@pytest.mark.parametrize("description", SCOPED)
def test_actual_seller_writer_scoped_condition_cannot_become_item_condition(real_shop, description):
    body = real_shop(EN, description=description, via_writer=True)
    assert "can’t confirm" in body["message"]
    assert all(value not in body["message"] for value in ("brand new", "open box", "seller refurbished"))


@pytest.mark.parametrize("description", [
    "Condition: open box.\n\nWarranty eligibility:\nCondition: brand new.",
    "# Product details\nCondition: open box.\n# Returns\nCondition: brand new.",
    "Return requirements:\nCondition: brand new.\n\nProduct details:\nCondition: open box.",
    "Product details:\n- Condition: open box.\nBox contents:\nStrap.",
    "Condition: open box.\nWarranty eligibility: applies during the stated period. Condition: brand new.",
])
def test_actual_writer_explicit_primary_condition_retains_its_scope(real_shop, description):
    body = real_shop(EN, description=description, via_writer=True)
    assert body["message"] == "The seller lists this item as open box."


@pytest.mark.parametrize(("fields", "want"), [
    ({"description":"Condition: seller refurbished."}, "seller refurbished"),
    ({"description":"Condition: seller refurbished.", "title": MAIN+" Listing", "other_title": MAIN}, "seller refurbished"),
    ({"description":"Condition: seller refurbished.", "duplicate":True}, "More than one"),
    ({"description":"Condition: seller refurbished.", "title": MAIN+" Listing", "duplicate":True}, "More than one"),
])
def test_exact_named_listing_noun_has_one_fallback_but_full_title_comes_first(real_shop, fields, want):
    body = real_shop(f"What is the condition of the {MAIN} listing?", **fields)
    assert want in body["message"] and "brand new" not in body["message"]


def test_signed_explicit_listing_noun_no_scope_fallback_after_public_key(signed_local, monkeypatch):
    channel, store, sent, receive, _, sender, path = signed_local
    assert receive("fixture-named-listing-menu", NEW).status_code==200 and _payload_menu(sent)
    menu = {k:deepcopy(store.documents[sender].get(k)) for k in ("menu","menuExpiresAt","menuProviderAccepted")}
    before = _protected(store,path)
    source = ("Product details:\nCondition: seller refurbished.\n\nReturn requirements:\nCondition: brand new."
              if channel=="whatsapp" else "Return requirements:\nCondition: brand new.")
    monkeypatch.setattr(chat,"session_catalog",lambda *_:{
        "business":{"status":"active"},"products":[{"id":"maple", **_product(MAIN,"MP",source)}],
    })
    blocked = Mock(side_effect=AssertionError("Condition explanation cannot call a model"))
    monkeypatch.setattr(ai_service, "request_ai_text", blocked)
    sent.reset_mock()
    question=f"{MAIN} listing eke condition eka mokakda?"
    assert receive("fixture-typed-named-listing-condition", question).status_code==200
    term = "seller refurbished" if channel=="whatsapp" else "hariyatama kiyanna ba"
    assert len(replies:=_sent_texts(sent)) == 1 and term in replies[0] and "brand new" not in replies[0]
    assert not _payload_menu(sent)
    assert {k:store.documents[sender].get(k) for k in menu}==menu and _protected(store,path)==before
    blocked.assert_not_called()


def test_does_not_strip_more_than_one_listing_noun(real_shop):
    body=real_shop(f"What is the condition of the {MAIN} listing listing?")
    assert "can’t confirm" in body["message"] and "open box" not in body["message"]
