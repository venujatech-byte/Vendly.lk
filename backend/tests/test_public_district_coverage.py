"""Real seller-publication and current storefront coverage; no customer data."""
from copy import deepcopy
from unittest.mock import Mock

import pytest

from app.services import ai_service, courier_service, public_chat_service as chat
from app.services.public_district_coverage import district_coverage_request
from test_guest_checkout_courier_availability import SESSION_DOC, business_state, checkout, checkout_preview, say
from test_meta_category_menu_retry import NEW, _payload_menu, signed_local
from test_meta_saved_stock_notice import _sent_texts
from test_public_current_shop_hours import _authorized_hours_store
from test_public_district_eta import _only_read_mask
from test_whatsapp_pilot import pilot  # noqa: F401


EN = "Do you deliver to Kegalle District?"
SL = "Kegalle district ekata courier karanawada?"
SI = "Kegalle දිස්ත්‍රික්කයට කුරියර් කරනවද?"
TA = "Kegalle மாவட்டத்திற்கு டெலிவரி கிடைக்குமா?"
LISTED = "Delivery is listed for Kegalle District."
DENIED = "We do not deliver to Kegalle District."
CONFLICT = LISTED + " " + DENIED
EN_UNKNOWN = "I can’t confirm delivery coverage for Kegalle District from the shop’s published terms."
SI_NO = "කෑගල්ල දිස්ත්‍රික්කයට delivery කරන්නේ නැහැ කියලා කඩේ සඳහන් කරලා තියෙනවා."
TA_NO = "கேகாலை மாவட்டத்திற்கு டெலிவரி இல்லை என்று கடை குறிப்பிட்டுள்ளது."
SL_LISTED = "Shop eka Kegalle district ekata delivery thiyenawa kiyala dala thiyenawa."
SL_UNKNOWN = ("Shop eke published terms eken Kegalle district ekata delivery thiyenawada "
              "kiyala hariyatama kiyanna ba.")
LOCALES = (
    (EN, "en", "The shop lists delivery to Kegalle District."),
    (SI, "si", SI_NO),
    (SL, "si", SL_LISTED),
    (TA, "ta", TA_NO),
    ("கேகாலை மாவட்டத்துக்கு டெலிவரி உண்டா?", "ta", TA_NO),
    ("කෑගල්ල දිස්ත්‍රික්කයට ඩිලිවරි තියෙනවද?", "si", SI_NO),
    ("Kegalla district ekata delivery tiyenawada?", "si", SL_LISTED),
    ("Kegalle district eka courier walin cover wenawada?", "si", SL_LISTED),
    ("Does your shop provide delivery to Kegalle District?", "en", "The shop lists delivery to Kegalle District."),
)
PASSTHROUGH = (
    "Do you not deliver to Kegalle District?",
    "Do you deliver to Kegalle District, not Galle District?",
    "Do you deliver to Galle District or Kegalle District?",
    "Do you deliver to Kegalle town?",
    "Kegaale district ekata delivery tiyenawada?",  # not in the exact alias mapping
    "Do you deliver to my Kegalle address?",
    "Do you deliver to Kegalle District and what's the shipping fee?",
    "Do you deliver to Kegalle District in two days?",
    "How long does standard delivery take to Kegalle District?",
    "What is the delivery fee to Kegalle District?",
    "Do you offer cash on delivery in Kegalle District?",
    "Do you deliver the Galle Trail Camera to Kegalle District?",
    "Do you deliver to Kegalle District? Please place my order.",
    "Kegalle district ekata Galle Trail Camera delivery karanawada?",
    "கேகாலை மாவட்டத்திற்கு டெலிவரி எத்தனை நாட்கள் ஆகும்?",
    "கேகாலை மாவட்டத்திற்கு டெலிவரி கட்டணம் என்ன?",
    "කෑගල්ල දිස්ත්‍රික්කයට කුරියර් ගාස්තුව කීයද?",
    "Does this charger support USB-C power delivery?",
    "Do you deliver to another seller's Kegalle District?",
    "Which areas do you cover on the ground-only route?",
)
FIELDS = ("state", "status", "cart", "selectedProductId", "detailProductId", "lastShownProductIds",
          "customerDraft", "checkoutQuote", "orderId", "orderIds", "paymentReceiptDraft",
          "pendingOrderNumber", "orderVerificationAttempts", "availabilityWatch",
          "availabilityOffer", "availabilityAlertClaimId", "recentTurns", "replyLocale", "language")
SELLER_FIELDS = {"status", "shortCode", "storefrontPolicyAnswers.deliveryAreas"}
LINK_FIELDS = {"status", "type", "businessId"}


def _state(store, path):
    return {key: deepcopy(store.documents[path].get(key)) for key in FIELDS}


def _business(store):
    return deepcopy({key: value for key, value in store.documents.items()
                     if key.startswith(("businesses/", "shortLinks/"))})


def _writer(pilot, monkeypatch, terms, *, faq="", timing=None):
    client, store, sent, business, code, owner, url = _authorized_hours_store(pilot, monkeypatch)
    fields = {"deliveryAreas":terms}
    if timing is not None:
        fields["deliveryTime"] = timing
    saved = client.patch(url, headers=owner, json={"storefrontPolicyAnswers":fields, "storefrontFaq":faq})
    assert saved.status_code == 200 and store.documents[business]["storefrontPolicyAnswers"] == {
        key:value for key,value in fields.items() if value
    }
    return client,store,sent,business,code


def _rates(store):
    courier_service.create_courier(store.client, "pilot", {
        "name":"Fictional Test Carrier", "code":"qf", "waybillPrefix":"QF", "waybillStart":1, "waybillEnd":99,
        "firstKgPrice":"13.19", "extraKgPrice":"25.35",
        "districtFirstKgPrices":{"Galle":"71.27","Kegalle":"211.73","Colombo":"100.25"},
    })


def _shop_session(client, code):
    response = client.post("/api/v1/public/chat/sessions", json={"storeCode":code})
    body = response.get_json()
    assert response.status_code == 201 and body.get("sessionId") and body.get("sessionToken")
    return body, f"publicChatSessions/{body['sessionId']}"


def _message(client, session, q):
    return client.post(f"/api/v1/public/chat/sessions/{session['sessionId']}/messages",
                       headers={"X-Chat-Session-Token":session["sessionToken"]}, json={"message":q})


def _no_other_path(monkeypatch):
    deny = Mock(side_effect=AssertionError("Published coverage must not enter a quote, catalogue, model or private workflow"))
    for name in ("session_catalog", "delivery_quote", "find_order_by_number", "list_customers",
                 "notify_seller_attention", "create_order", "model_conversation_history"):
        monkeypatch.setattr(chat,name,deny)
    monkeypatch.setattr(ai_service,"request_ai_text",deny)
    return deny


def _world(pilot, monkeypatch, published, question, *, faq="", mutate=None):
    client,store,sent,business,code = _writer(pilot,monkeypatch,published,faq=faq)
    _rates(store)
    made,path = _shop_session(client,code)
    if mutate:
        mutate(store,business,code)
    before, world = _state(store,path),_business(store)
    deny = _no_other_path(monkeypatch)
    store.client._firestore_api.batch_get_documents.reset_mock()
    result = _message(client,made,question)
    assert result.status_code==200 and result.headers.getlist("Cache-Control")==["no-store"]
    body = result.get_json()
    assert set(body)=={"message","action","state","language","readOnlyMenu"}
    assert (body["action"],body["state"],body["readOnlyMenu"])==("conversation","browsing",True)
    assert _state(store,path)==before and _business(store)==world
    assert "LKR" not in body["message"] and "71.27" not in body["message"] and "3 working days" not in body["message"]
    assert _only_read_mask(store,business)==[SELLER_FIELDS]
    deny.assert_not_called()
    sent.assert_not_called()
    return body, _only_read_mask(store,f"shortLinks/{code}")


@pytest.mark.parametrize(("question","language","want"), LOCALES)
def test_same_district_active_seller_source_through_actual_web(pilot,monkeypatch,question,language,want):
    terms = DENIED if want in {SI_NO, TA_NO} else LISTED
    body, links = _world(pilot,monkeypatch,terms,question)
    assert body["language"]==language and body["message"]==want
    assert links==[LINK_FIELDS]


@pytest.mark.parametrize(("terms","want"), (
    ("Delivery is not available to Kegalle District.", "The shop says it does not deliver to Kegalle District."),
    ("We don't deliver to Kegalle District.", "The shop says it does not deliver to Kegalle District."),
    ("Standard delivery is available to Kegalle District.", "The shop lists standard delivery to Kegalle District."),
    ("கேகாலை மாவட்டத்திற்கு டெலிவரி கிடைக்காது.", "The shop says it does not deliver to Kegalle District."),
    ("කෑගල්ල දිස්ත්‍රික්කයට කුරියර් කරනවා.", "The shop lists delivery to Kegalle District."),
    ("Kegalle district ekata delivery karanne naha.", "The shop says it does not deliver to Kegalle District."),
))
def test_complete_current_policy_literals_never_invert_the_seller(pilot,monkeypatch,terms,want):
    body,links = _world(pilot,monkeypatch,terms,EN)
    assert body["message"]==want and links==[LINK_FIELDS]


@pytest.mark.parametrize("terms", (
    "", CONFLICT, "We deliver to Kegalle District except for the northern villages.",
    "Delivery is listed for Galle District.", "We do not deliver to Galle District.",
    "We deliver to Kegalle town.", "Kegalle.", "Islandwide delivery.",
    "Delivery is only listed for Colombo and Galle Districts.",
    "Standard delivery is not available to Kegalle District.",  # not every service
    LISTED + "\nContact 0700000123 for exceptions.",
))
def test_missing_qualified_conflicting_rate_and_other_district_never_supply_coverage(pilot,monkeypatch,terms):
    body,links = _world(pilot,monkeypatch,terms,EN,faq=LISTED)
    assert body["message"]==EN_UNKNOWN and not links


def _inactive(store,business,code):
    store.put(business,{**store.documents[business],"status":"inactive"})


def _wrong_store(store,_business,code):
    store.put(f"shortLinks/{code}",{"type":"store","status":"active","businessId":"fixture-other-tenant"})


def _wrong_resource(store,_business,code):
    store.put(f"shortLinks/{code}",{"type":"product","status":"active","businessId":"pilot"})


@pytest.mark.parametrize("mutate",(_inactive,_wrong_store,_wrong_resource))
def test_fresh_active_seller_and_current_same_tenant_store_link_are_required(pilot,monkeypatch,mutate):
    body, _ = _world(pilot,monkeypatch,LISTED,EN,mutate=mutate)
    assert body["message"]==EN_UNKNOWN


@pytest.mark.parametrize("question",PASSTHROUGH)
def test_district_only_is_not_negated_wrong_scope_pricing_timing_or_action(question):
    assert district_coverage_request(question) is None


def test_single_turn_reply_locale_without_a_saved_preference_change(pilot,monkeypatch):
    body, _ = _world(pilot,monkeypatch,DENIED,EN+" Reply in Tamil.")
    assert body["language"]=="ta" and body["message"]==TA_NO


@pytest.mark.parametrize(("question","terms","want"), ((TA,DENIED,TA_NO),(SL,LISTED,SL_LISTED),(SL,CONFLICT,SL_UNKNOWN)))
def test_both_signed_current_seller_terms_preserve_existing_menu_and_cart(signed_local,pilot,monkeypatch,question,terms,want):
    _,store,sent,receive,_,sender,path = signed_local
    assert receive("fixture-coverage-products",NEW).status_code==200 and _payload_menu(sent)
    menu={key:deepcopy(store.documents[sender].get(key)) for key in ("menu","menuExpiresAt","menuProviderAccepted")}
    _writer(pilot,monkeypatch,terms)
    _rates(store)
    before, world = _state(store,path),_business(store)
    denied = _no_other_path(monkeypatch)
    sent.reset_mock()
    assert receive("fixture-coverage-read",question).status_code==200
    assert _sent_texts(sent)==[want] and not _payload_menu(sent)
    assert {k:store.documents[sender].get(k) for k in menu}==menu
    assert _state(store,path)==before and _business(store)==world
    denied.assert_not_called()


def test_ordinary_fee_and_published_timing_keep_their_established_routes(pilot,monkeypatch):
    client,store,_,_,code = _writer(pilot,monkeypatch,"Delivery is listed for Matara District.",
                                  timing="Standard delivery to Matara District takes 4 working days.")
    _rates(store)
    timing, _ = _shop_session(client,code)
    answer = _message(client,timing,"What is the usual delivery time to Matara District?").get_json()
    assert answer["message"]=="The shop lists about 4 working days for standard delivery to Matara District."
    fee, _ = _shop_session(client,code)
    answer = _message(client,fee,"What is the delivery fee to Colombo?").get_json()
    assert answer["action"]=="show-delivery-quote" and "LKR 100.25" in answer["message"]


def test_active_quote_review_remains_in_existing_confirmation_flow(checkout):
    client,store,_,courier,_ = checkout
    ready=checkout_preview(client,store,courier)
    before,world = _state(store,SESSION_DOC),business_state(store)
    status,answer=say(client,EN)
    assert status==200 and answer["action"]==ready["action"] and answer["state"]=="awaiting-confirmation"
    assert business_state(store)==world
    after=_state(store,SESSION_DOC)
    for k in ("state","cart","customerDraft","checkoutQuote","orderId","paymentReceiptDraft"):
        assert after[k]==before[k]
