"""Scope and authority for current shop/holiday hours, with no live clock."""
from copy import deepcopy
from unittest.mock import Mock

import pytest

from app.services import public_catalog_service, public_chat_service as chat
from app.services.public_current_shop_hours import current_shop_hours_request
from test_guest_checkout_courier_availability import BUSINESS, SESSION_DOC, SHOP, checkout
from test_meta_category_menu_retry import signed_local
from test_meta_read_only_guards import _linked_session, _orders, _reply_text, _state, channel_chat
from test_meta_saved_stock_notice import _sent_texts, _watch
from test_public_shop_hours import browsing_hours, deny_side_effects, protected, verify_store, web_answer
from test_whatsapp_pilot import pilot  # noqa: F401

WEEKLY = "Mon–Fri 09:30–18:00; Sat 10:00–14:00."
POYA = "The shop is closed on Poya days."
UNKNOWN = "I can’t confirm the shop’s Poya hours."
ASK = "Is the shop open on Poya days?"


@pytest.mark.parametrize("question,locale,scope", [
    ("Are you open today?", "en", "today"),
    ("දැන් කඩේ ඇරලාද?", "si", "current"),
    ("Is the shop open on Poya days?", "en", "poya"),
    ("Do you open on Sundays?", "en", "sunday"),
    ("இப்போது உங்கள் கடை திறந்திருக்கிறதா?", "ta", "current"),
    ("Does your shop open for Poya?", "en", "poya"),
    ("පෝය දවසට කඩේ අරිනවද?", "si", "poya"),
    ("Poya dawasata shop eka arinawada?", "si-Latn", "poya"),
    ("ஞாயிற்றுக்கிழமை உங்கள் கடை திறக்குமா?", "ta", "sunday"),
    ("අද කඩේ විවෘත කරන වෙලාව මොකක්ද?", "si", "today"),
    ("Is the store open this Sunday?", "en", "dated-sunday"),
    ("Shop eka open da?", "si-Latn", "current"),
    ("What time does your store open on the next Poya holiday?", "en", "dated-poya"),
])
def test_only_whole_direct_temporal_questions_have_scope(question, locale, scope):
    assert current_shop_hours_request(question) == (locale, scope)


@pytest.mark.parametrize("question", [
    "What are your usual shop opening hours?",
    "What time do you usually close?",
    "Are you still open right now at the Dehiwala branch?",
    "What time can I pick up an item at the Nugegoda branch?",
    "Is the Maharagama repairs counter open today?",
    "Is the shop open today? Please hold my order.",
    "Is there a shop that is open today?",
    "Is delivery open for Poya?",
    "අද කඩේ විවෘත කරන වෙලාව මොකක්ද? මගේ ඇණවුම වෙන් කරන්න.",
    "இப்போது உங்கள் கடை திறந்திருக்கிறதா? என் ஆர்டரை முன்பதிவு செய்யுங்கள்.",
])
def test_products_branches_pickup_appointments_checkout_and_regular_hours_do_not_enter(question):
    assert current_shop_hours_request(question) is None


@pytest.mark.parametrize("question,lang,expected", [
    ("Are you open today?", "en", "I can’t confirm the shop’s opening hours for today."),
    ("දැන් කඩේ ඇරලාද?", "si", "දැන් කඩේ ඇරලාද කියලා තහවුරු කරන්න බැහැ."),
    ("Shop eka open da?", "si-Latn", "Dan shop eka aralada kiyala thahawuru karanna ba."),
    ("இப்போது உங்கள் கடை திறந்திருக்கிறதா?", "ta", "கடை இப்போது திறந்திருக்கிறதா என்பதை உறுதிப்படுத்த முடியவில்லை."),
    ("Is the store open this Sunday?", "en", "I can’t confirm the shop’s hours for that Sunday."),
    ("Do you open on Sundays?", "en", "I can’t confirm the shop’s Sunday hours."),
    ("What time does your store open on the next Poya holiday?", "en",
     "I can’t confirm the shop’s hours for that Poya holiday."),
])
def test_current_or_dated_turn_never_uses_a_weekly_or_relative_seller_note(
    browsing_hours, monkeypatch, question, lang, expected,
):
    client, store = browsing_hours
    verify_store(store, SHOP, policy=WEEKLY + " " + POYA + " The shop is closed today.",
                 location="Sunday 10:00–13:00")
    saved = store.documents[SESSION_DOC]
    store.put(SESSION_DOC, {**saved, "replyLocale":lang})
    api = store.client._firestore_api_internal.batch_get_documents
    api.reset_mock()
    blocked = deny_side_effects(monkeypatch)
    assert web_answer(client, store, question) == expected
    assert not [call for call in api.call_args_list if call.kwargs["request"].get("mask")]
    blocked.assert_not_called()


@pytest.mark.parametrize("policy,location", [
    (POYA,""), ("",POYA), (WEEKLY+" "+POYA,""), (POYA,"Closed on Poya days."),
    ("පෝය දිනවල කඩය වසා ඇත.",""), ("போயா நாட்களில் கடை மூடப்பட்டிருக்கும்.",""),
    (WEEKLY,""), ("",""), (POYA,"The store is open on Poya days."),
    (POYA,WEEKLY), (POYA+" Unless announced otherwise.",None),
    ("The repairs counter is closed on Poya days.",None),
    (POYA+" Please book before visiting.",None),
    (POYA+" Call the shop for the promotion.",None),
    ("The shop is open on Poya days. "+POYA,None),
])
def test_poya_is_unconfirmed_without_reading_or_exposing_any_legacy_hours_field(
    browsing_hours, monkeypatch, policy, location,
):
    client,store=browsing_hours
    verify_store(store,SHOP,policy=policy,location=location)
    api=store.client._firestore_api_internal.batch_get_documents
    api.reset_mock()
    blocked=deny_side_effects(monkeypatch)
    assert web_answer(client,store,ASK)==UNKNOWN
    assert not any("/businesses/" in path or "/shortLinks/" in path
                   for call in api.call_args_list for path in call.kwargs["request"]["documents"])
    blocked.assert_not_called()


@pytest.mark.parametrize("kind", ["inactive-seller", "missing-seller-status", "remapped", "inactive-link", "missing-link", "online"])
def test_no_poya_claim_with_an_inactive_or_unverified_shop_link(browsing_hours,monkeypatch,kind):
    client,store=browsing_hours
    link=verify_store(store,SHOP,policy=POYA,online=kind=="online")
    if kind=="inactive-seller":
        store.put(BUSINESS,{**store.documents[BUSINESS],"status":"inactive"})
    elif kind=="missing-seller-status":
        store.put(BUSINESS,{k:v for k,v in store.documents[BUSINESS].items() if k!="status"})
    elif kind=="remapped":
        store.put(link,{**store.documents[link],"businessId":"other-fictional-store"})
    elif kind=="inactive-link":
        store.put(link,{**store.documents[link],"status":"inactive"})
    elif kind=="missing-link":
        store.documents.pop(link)
    blocked=deny_side_effects(monkeypatch)
    assert web_answer(client,store,ASK)==UNKNOWN
    blocked.assert_not_called()


@pytest.mark.parametrize("question,policy,fragment",[
    ("පෝය දවසට කඩේ අරිනවද?",WEEKLY+" "+POYA,"තහවුරු කරන්න බැහැ."),
    ("Poya dawasata shop eka arinawada?",WEEKLY,"thahawuru karanna ba"),
    ("இப்போது உங்கள் கடை திறந்திருக்கிறதா?",POYA,"உறுதிப்படுத்த முடியவில்லை"),
    ("Is the store open this Sunday?",WEEKLY,"for that Sunday"),
])
def test_signed_deterministically_answers_without_takeover_of_prior_shop_context(
    signed_local, monkeypatch, question, policy, fragment,
):
    _channel,store,sent,receive,_answer,sender,path=signed_local
    verify_store(store,"pilot",policy=policy)
    _watch(store,path,terms=("fictional-unmatched-held-watch",))
    before=protected(store,path)
    menu=deepcopy(store.documents[sender].get("menu"))
    blocked=deny_side_effects(monkeypatch)
    assert receive("fictional-signed-current-hours",question).status_code==200
    reply,=_sent_texts(sent)
    assert fragment in reply
    assert "09:30" not in reply and "send this question" not in reply.casefold()
    assert protected(store,path)==before and store.documents[sender].get("menu")==menu
    blocked.assert_not_called()


def test_signed_linked_receipt_keeps_its_existing_private_amount_prompt(channel_chat):
    channel,store,sent,receive,path=channel_chat
    _linked_session(store,path)
    store.put(path,{**store.documents[path],"paymentReceiptDraft":{
        "orderId":"owned-current","orderNumber":"VD-12001","receipt":{"id":"fictional-receipt"},
    }})
    before,orders=_state(store,path),_orders(store)
    receive("fictional-receipt-current-hours-neighbor","Are you open today?")
    assert "Enter the amount you transferred in LKR" in _reply_text(channel,sent)
    assert _state(store,path)==before and _orders(store)==orders


def test_authorized_faq_edit_conflicting_with_legacy_poya_hours_neither_claims_nor_reads_either(pilot,monkeypatch):
    app,store,sent=pilot
    client=app.test_client()
    business="businesses/pilot"
    code="pilot-store"
    store.put(business,{**store.documents[business],"status":"active","shortCode":code})
    store.put(f"shortLinks/{code}",{"status":"active","type":"store","businessId":"pilot"})
    store.put(business+"/members/fixture-owner",{"role":"owner","status":"active"})
    owner={"Authorization":"Bearer fictional-current-hours-owner"}
    monkeypatch.setattr("app.core.auth.firebase_auth.verify_id_token",
                        Mock(return_value={"uid":"fixture-owner","email_verified":True}))
    for path in ("app.core.authorization.get_firestore_client","app.api.businesses.get_firestore_client",
                 "app.api.public.get_firestore_client"):
        monkeypatch.setattr(path,lambda:store.client)
    monkeypatch.setattr(chat,"get_public_store",public_catalog_service.get_public_store)
    monkeypatch.setattr(public_catalog_service,"_STORE_CACHE",{})
    url="/api/v1/businesses/pilot/public-contact"
    assert client.patch(url,headers=owner,json={"storefrontPolicyAnswers":{"openingHours":POYA}}).status_code==200
    faq="Our physical shop opens 10:00–14:00 on every Poya day. These hours replace the old Poya closure notice."
    assert client.patch(url,headers=owner,json={"storefrontFaq":faq}).status_code==200
    published=client.get(f"/api/v1/public/stores/{code}")
    assert published.status_code==200 and published.get_json()["business"]["storefrontFaq"]==faq
    assert store.documents[business]["storefrontPolicyAnswers"]["openingHours"]==POYA
    session=client.post("/api/v1/public/chat/sessions",json={"storeCode":code}).get_json()
    path=f"publicChatSessions/{session['sessionId']}"
    before=protected(store,path)
    public_rows=deepcopy({k:v for k,v in store.documents.items() if k.startswith(("businesses/","shortLinks/"))})
    blocked=deny_side_effects(monkeypatch)
    api=store.client._firestore_api_internal.batch_get_documents
    api.reset_mock()
    reply=client.post(f"/api/v1/public/chat/sessions/{session['sessionId']}/messages",
                     headers={"X-Chat-Session-Token":session["sessionToken"]},json={"message":ASK})
    assert reply.status_code==200 and reply.headers["Cache-Control"]=="no-store"
    assert reply.get_json()["message"]==UNKNOWN and reply.get_json()["readOnlyMenu"] is True
    assert protected(store,path)==before
    assert public_rows=={k:v for k,v in store.documents.items() if k.startswith(("businesses/","shortLinks/"))}
    assert not any("/businesses/" in path or "/shortLinks/" in path
                   for call in api.call_args_list for path in call.kwargs["request"]["documents"])
    sent.assert_not_called()
    blocked.assert_not_called()
