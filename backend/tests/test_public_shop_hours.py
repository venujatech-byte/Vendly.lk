"""Ordinary published storefront hours through local web and signed routes."""
from copy import deepcopy
from unittest.mock import Mock

import pytest

from app.services import ai_service, public_chat_service as chat
from app.services.public_shop_hours import ordinary_shop_hours_locale
from test_guest_checkout_courier_availability import BUSINESS, SESSION_DOC, SHOP, business_state, checkout, say
from test_meta_category_menu_retry import signed_local
from test_meta_saved_stock_notice import _sent_texts, _watch
from test_whatsapp_pilot import pilot  # noqa: F401

REGULAR = "The shop's regular hours are Monday to Friday, 09:30–18:00. On Saturdays the shop opens 10:00–14:00."
PLAIN = "Mon–Fri 09:30–18:00; Sat 10:00–14:00"
EN = "What are your usual shop opening hours?"
SI = "කඩේ උදේ කීයට අරිනවද?"
LATN = "Oyalage shop eka udeta kiyatada arinne?"
TA = "உங்கள் கடை காலை எத்தனை மணிக்குத் திறக்கும்?"
UNKNOWN = "I can’t confirm published opening hours for this shop."
STATE = ("state", "status", "cart", "customerDraft", "recentTurns", "paymentReceiptDraft", "orderId", "orderIds",
         "checkoutQuote", "selectedProductId", "detailProductId", "lastShownProductIds", "availabilityOffer",
         "availabilityWatch", chat.STOCK_WATCH_CLAIM)


def verify_store(store, seller_id, *, policy=None, location=None, online=False):
    path = f"businesses/{seller_id}"
    seller = store.documents[path]
    code = seller.get("shortCode") or "fictional-hours-store"
    store.put(path, {**seller, "name":"Fictional shop", "status":"active", "shortCode":code,
        "storefrontPolicyAnswers":{} if policy is None else {"openingHours":policy},
        "storeLocation":{"addressLine":"Synthetic published address", "city":"Fictional city",
                         "openingHours":location, "isOnlineOnly":online},
    })
    store.put(f"shortLinks/{code}", {"type":"store", "status":"active", "businessId":seller_id})
    return f"shortLinks/{code}"


def deny_side_effects(monkeypatch):
    blocked = Mock(side_effect=AssertionError("Ordinary hours must not call the model or change commerce"))
    for name in ("session_catalog", "storefront_intent", "translate_chat_message", "detect_chat_language",
                 "generate_catalogue_answer", "model_conversation_history", "delivery_quote", "availability_match",
                 "notify_seller_attention", "create_public_chat_order"):
        monkeypatch.setattr(chat, name, blocked)
    monkeypatch.setattr(ai_service, "request_ai_text", blocked)
    return blocked


def protected(store, session):
    return {key:deepcopy(store.documents[session].get(key)) for key in STATE}


@pytest.fixture
def browsing_hours(checkout):
    client,store,*_ = checkout
    stored = store.documents[SESSION_DOC]
    store.put(SESSION_DOC, {**stored,"state":"browsing","selectedProductId":"obsolete-fictional-product",
        "availabilityWatch":{"terms":["fictional watch"]},
        "recentTurns":[{"role":"customer","text":"Fictional retained question"}],
    })
    return client,store


def web_answer(client, store, question):
    original, merchant = protected(store,SESSION_DOC), business_state(store)
    code,body = say(client,question)
    assert (code,body.get("action"),body.get("readOnlyMenu"))==(200,"conversation",True),body
    assert protected(store,SESSION_DOC)==original and business_state(store)==merchant
    assert "Synthetic published address" not in body["message"]
    assert not any(key in body for key in ("order","checkoutQuoteRevision","stockNotice","offerSeller"))
    messages = [(row.get("role"),row.get("message")) for key,row in store.documents.items()
                if key.startswith(SESSION_DOC+"/messages/")]
    assert ("customer",question) in messages and ("assistant",body["message"]) in messages
    return body["message"]


@pytest.mark.parametrize("question,where,lead,source",[
    (EN,"typed","The shop lists",REGULAR),
    ("What are your shop hours?","typed","The shop lists",PLAIN),
    (SI,"location","කඩේ පළ කරලා තියෙන සාමාන්‍ය විවෘත වේලාවන්:",REGULAR),
    ("සාප්පුව විවෘත කරන වෙලාව මොකක්ද?","typed","කඩේ පළ කරලා තියෙන සාමාන්‍ය විවෘත වේලාවන්:",REGULAR),
    (LATN,"location","Shop eka dala thiyena samanya opening hours:",REGULAR),
    (TA,"typed","கடை வெளியிட்ட",REGULAR),
    ("உங்கள் கடை திறக்கும் நேரம் என்ன?","location","கடை வெளியிட்ட","திங்கள்–வெள்ளி 09:30–18:00; சனி 10:00–14:00"),
    (SI,"typed","කඩේ පළ කරලා තියෙන සාමාන්‍ය විවෘත වේලාවන්:","සඳුදා–සිකුරාදා 09:30–18:00; සෙනසුරාදා 10:00–14:00"),
])
def test_web_quotes_the_complete_published_schedule_without_cart_or_provider(browsing_hours,monkeypatch,question,where,lead,source):
    client,store = browsing_hours
    verify_store(store,SHOP,policy=source if where=="typed" else None,location=source if where=="location" else None)
    denied = deny_side_effects(monkeypatch)
    reply=web_answer(client,store,question)
    assert reply.startswith(lead) and reply.endswith(source)
    denied.assert_not_called()


@pytest.mark.parametrize("kind", [
    "missing-hours", "conflicting-fields", "ambiguous-repeat", "overnight", "phone", "advertised-price", "order-action",
    "branch-mixed", "unparsed-holiday-condition", "online", "inactive", "unverified-status", "stale-link",
    "missing-link", "wrong-link-type", "mixed-pickup", "bad-data",
])
def test_web_abstains_without_current_safe_regular_hours(browsing_hours,monkeypatch,kind):
    client,store=browsing_hours
    policy,location=None,None
    if kind!="missing-hours":
        policy={
            "ambiguous-repeat":"Mon–Fri 09:30–18:00; Monday closed.",
            "overnight":"Mon–Fri 22:00–02:00; Sat closed.",
            "phone":PLAIN+" Call 0700000000.",
            "advertised-price":PLAIN+" New offers from LKR 99.",
            "order-action":PLAIN+" Ask to reserve an order.",
            "branch-mixed":PLAIN+" Repairs in Maharagama open at 11:00.",
            "unparsed-holiday-condition":PLAIN+" Hours may change on Poya days.",
            "mixed-pickup":"Pickups at the branch are Mon–Fri 09:30–18:00.",
            "bad-data":{"text":PLAIN},
        }.get(kind,PLAIN)
    if kind=="conflicting-fields":
        location="Mon–Fri 09:30–17:00"
    link=verify_store(store,SHOP,policy=policy,location=location,online=kind=="online")
    if kind=="inactive":
        store.put(BUSINESS,{**store.documents[BUSINESS],"status":"inactive"})
    elif kind=="unverified-status":
        seller=deepcopy(store.documents[BUSINESS])
        seller.pop("status")
        store.put(BUSINESS,seller)
    elif kind=="stale-link":
        store.put(link,{**store.documents[link],"businessId":"other-fictional-seller"})
    elif kind=="missing-link":
        store.documents.pop(link)
    elif kind=="wrong-link-type":
        store.put(link,{**store.documents[link],"type":"product"})
    denied=deny_side_effects(monkeypatch)
    assert web_answer(client,store,EN)==UNKNOWN
    denied.assert_not_called()


def test_same_policy_and_location_schedule_keeps_typed_terms_and_narrow_reads(browsing_hours,monkeypatch):
    client,store=browsing_hours
    verify_store(store,SHOP,policy=REGULAR,location="Mon–Fri 9:30am–6pm; Sat 10am–2pm")
    denied=deny_side_effects(monkeypatch)
    api=store.client._firestore_api_internal.batch_get_documents
    api.reset_mock()
    assert web_answer(client,store,EN).endswith(REGULAR)
    masked=[{*req["mask"].field_paths} for call in api.call_args_list if (req:=call.kwargs["request"]).get("mask")]
    assert masked==[
        {"status","shortCode","storefrontPolicyAnswers.openingHours","storeLocation.openingHours","storeLocation.isOnlineOnly"},
        {"status","type","businessId"},
    ]
    denied.assert_not_called()


@pytest.mark.parametrize("message", [
    "Poya dawasata shop eka arinawada?", "අද කඩේ විවෘත කරන වෙලාව මොකක්ද?",
    "Are you open today?", "What are the shop opening hours on Sunday?",
    "What time does the Maharagama repairs counter close on weekdays?",
    "What time can I pick up an item at the Nugegoda branch?",
    "What is your address?", "Where is your store and what are your shop opening hours?",
    "What are your usual shop opening hours? Reserve an item for me.",
    "My order is ready. What time does the shop open?",
])
def test_nonroutine_scope_is_not_captured(message):
    assert ordinary_shop_hours_locale(message) is None


@pytest.mark.parametrize("question,which,wrapper",[
    (SI,"location","කඩේ පළ කරලා තියෙන සාමාන්‍ය විවෘත වේලාවන්:"),
    (LATN,"location","Shop eka dala thiyena samanya opening hours:"),
    (TA,"policy","கடை வெளியிட்ட"),
    ("Reply in English: உங்கள் கடை திறக்கும் நேரம் என்ன?","policy","The shop lists"),
])
def test_signed_hours_are_local_and_keep_existing_watch_and_menu(signed_local,monkeypatch,question,which,wrapper):
    channel,store,sent,receive,_answer,sender,path=signed_local
    verify_store(store,"pilot",policy=PLAIN if which=="policy" else None,location=PLAIN if which=="location" else None)
    _watch(store,path,terms=("fixture-watching-unrelated-item",))
    before=protected(store,path)
    menu=deepcopy(store.documents[sender].get("menu"))
    blocked=deny_side_effects(monkeypatch)
    assert receive("fictional-published-hours",question).status_code==200
    reply,=_sent_texts(sent)
    assert reply.startswith(wrapper) and reply.endswith(PLAIN)
    assert protected(store,path)==before and store.documents[sender].get("menu")==menu
    blocked.assert_not_called()


@pytest.mark.parametrize("policy,location,expected", [
    ("Saturdays 8:00–11:30pm", "Sat 08:00–23:30", None),
    ("Sat 08:00–23:30", "Saturdays 8:00–11:30pm", None),
    ("Saturdays 08:00am–23:30", "Sat 08:00–23:30", None),
    ("Mon–Fri 09:00–17:00; Saturdays 8:00–11:30pm", None, None),
    ("Sat 08:00–23:30", "Saturdays 08:00am–11:30pm", "Sat 08:00–23:30"),
    ("Saturdays 08:00am–11:30pm", "Sat 08:00–23:30", "Saturdays 08:00am–11:30pm"),
    ("Saturdays 08:00am–11:30pm", None, "Saturdays 08:00am–11:30pm"),
])
def test_clock_notation_must_be_complete_within_each_interval(browsing_hours,monkeypatch,policy,location,expected):
    client,store = browsing_hours
    verify_store(store,SHOP,policy=policy,location=location)
    deny = deny_side_effects(monkeypatch)
    message = web_answer(client,store,"What time does the store normally close?")
    if expected is None:
        assert message==UNKNOWN
    else:
        assert message.endswith(expected)
    deny.assert_not_called()


@pytest.mark.parametrize("policy,location,expected", [
    ("Saturdays 8:00–11:30pm", "Sat 08:00–23:30", UNKNOWN),
    ("Sat 08:00–23:30", "Saturdays 08:00am–11:30pm", "Sat 08:00–23:30"),
    ("Saturdays 08:00am–11:30pm", None, "Saturdays 08:00am–11:30pm"),
])
def test_signed_clock_notation_never_creates_or_remembers_an_inference(signed_local,monkeypatch,policy,location,expected):
    _channel,store,sent,receive,_answer,sender,path = signed_local
    verify_store(store,"pilot",policy=policy,location=location)
    _watch(store,path,terms=("fixture-watching-unrelated-item",))
    before = protected(store,path)
    menu = deepcopy(store.documents[sender].get("menu"))
    deny = deny_side_effects(monkeypatch)
    assert receive("fictional-clock-notation-hours","What time does the store normally close?").status_code==200
    message, = _sent_texts(sent)
    assert message.endswith(expected)
    assert protected(store,path)==before and store.documents[sender].get("menu")==menu
    deny.assert_not_called()
