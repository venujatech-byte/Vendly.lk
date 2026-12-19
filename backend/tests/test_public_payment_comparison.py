"""Whole pre-order method comparison through authorized fictional Flask and signed routes."""
from copy import deepcopy
from unittest.mock import Mock

import pytest

from app.services import ai_service, public_chat_service as chat
from app.services.public_payment_comparison import preorder_payment_comparison_locale, preorder_payment_comparison_reply
from test_guest_checkout_courier_availability import SESSION_DOC, business_state, checkout, checkout_preview, say
from test_meta_category_menu_retry import NEW, _payload_menu, signed_local
from test_meta_read_only_guards import _linked_session, _orders, _reply_text, _state, channel_chat
from test_meta_saved_stock_notice import _sent_texts
from test_private_bank_replies import BANK, BUSINESS, PATH, _send, bank_app
from test_public_current_shop_hours import _authorized_hours_store
from test_whatsapp_pilot import pilot  # noqa: F401

FROZEN = "Can I pay the courier instead of transferring the money now?"
LIMITS = ("Cash on delivery is available only in Colombo. "
          "Fragile items and all other districts require full bank transfer before dispatch.")
DECLINES = "We do not offer cash on delivery. Bank transfer is required before dispatch."
UNKNOWN = "I can’t confirm whether this shop offers cash on delivery instead of a bank transfer."
SI = "දැන් බැංකුවෙන් සල්ලි මාරු කරනවා වෙනුවට බඩු ගෙදරට ආවම කුරියර් එකට සල්ලි දෙන්න පුළුවන්ද?"
SL = "Courier ta cash denna puluwanda, nathnam kalin bank transfer ekak karanna oneda?"
TA = "இப்போதே வங்கிப் பரிமாற்றம் செய்வதற்குப் பதிலாக, பார்சல் வந்ததும் கூரியரிடம் ரொக்கமாகச் செலுத்தலாமா?"
PUBLIC = (
    ("en", FROZEN),
    ("en", "Could I give the delivery driver cash at the door, or do I need to make a transfer first?"),
    ("en", "Instead of making a bank transfer now, can I pay the delivery driver in cash when it arrives?"),
    ("en", "Do I need to make a bank transfer first, or can I pay cash when the parcel arrives?"),
    ("si", SI),
    ("si", "ගෙදරට ගෙනාවම සල්ලි දෙන්න පුළුවන්ද, නැත්නම් කලින් බැංකුවෙන් ගෙවන්න ඕනද?"),
    ("si-Latn", SL),
    ("si-Latn", "Dan bank transfer karanawa wenuwata parcel eka gedarata awama courier ekata cash denna puluwanda?"),
    ("ta", TA),
    ("ta", "பார்சல் வந்ததும் பணம் கொடுக்கலாமா, இல்லையென்றால் முன்கூட்டியே வங்கியில் அனுப்ப வேண்டுமா?"),
)
COMPOSITIONAL = (
    ("en", "Is an upfront bank transfer mandatory, or can I pay cash to the courier when my package comes?"),
    ("en", "Could I settle it when my package gets here rather than sending the money via bank transfer upfront?"),
    ("en", "Pay the courier in cash or make a bank transfer first?"),
    ("si", "බැංකුවට කලින් සල්ලි දාන්නම ඕනෙද, නැත්තම් බඩු එනකොට කුරියර්ට සල්ලි දෙන්න පුළුවන් ද?"),
    ("si", "කුරියර් කෙනාට මුදල් දෙන්නද, නැත්නම් bank transfer එකක් අනිවාර්යද?"),
    ("si-Latn", "Bank transfer karanna bari unoth, badu enakota courier ta cash denna puluwan da?"),
    ("si-Latn", "Kalin bank ekata salli yawannama oneda, nattam parcel eka labunama courier ekata mudal gewanna puluwanda?"),
    ("si-Latn", "COD hari da nathnam bank transfer ekak aniwaryada?"),
    ("ta", "முதலில் வங்கி பரிமாற்றம் செய்ய வேண்டுமா, அல்லது பொருள் வீட்டில் கிடைக்கும்போது கொண்டு வருபவரிடம் ரொக்கம் தரலாமா?"),
    ("ta", "முன்கூட்டியே வங்கியில் பணம் அனுப்பாமல், பார்சல் பெற்ற பிறகு கூரியரிடம் பணத்தைச் செலுத்தலாமா?"),
)
BINARY = (
    ("en", "Cash on delivery or bank transfer?"),
    ("en", "Do you accept both bank transfer and COD?"),
    ("en", "Is making a bank transfer compulsory, or can I pay the delivery person when the parcel arrives?"),
    ("en", "Can I pay the courier in cash, or do I need to send it via bank transfer?"),
    ("si", "COD එකද, bank transfer එකද?"),
    ("si", "බැංකුවෙන් ගෙවන්න පුළුවන්ද? බඩු ආවම කුරියර්ට සල්ලි ගෙවන්න පුළුවන්ද?"),
    ("si-Latn", "COD da nathnam bank transfer da?"),
    ("si-Latn", "Bank transfer ekakda, cash on delivery ekada"),
    ("ta", "COD-ஆ அல்லது வங்கிப் பரிமாற்றமா?"),
    ("ta", "இப்போதே வங்கியில் பணம் அனுப்ப வேண்டுமா, அல்லது பொருள் வந்ததும் கூரியரிடம் ரொக்கமாகக் கொடுக்கலாமா?"),
    ("en", "COD? Bank transfer?"),
)
BOUNDARIES = (
    "Cash on delivery",
    "Change my payment from bank transfer to cash on delivery",
    "I already transferred it. Can I pay the courier instead?",
    "Can I pay the courier instead of transferring the money now? How much is the delivery fee?",
    "Can I pay the courier by card instead of making a bank transfer now?",
    "Can I pay cash at the counter instead of making a bank transfer now?",
    "Can I pay the courier tomorrow instead of transferring the money now?",
    "Can I pay the courier instead of transferring the money now? Send me the account number.",
    "Can I pay the courier instead of transferring the money now? My receipt is still pending.",
    "Can I pay the courier instead of transferring the money now? Place the order.",
    "I can’t pay the courier instead of making a bank transfer now.",
    "Can I pay the courier instead of transferring the money now for my previous order?",
    "Can I pay the courier rather than asking for my order's payment status?",
    "Can I collect this at your counter instead of paying a delivery fee?",
    "Dan mage order eka cash on delivery walata change karanna.",
    "අද කුරියර් ගාස්තුව විතරක් සල්ලි වලින් ගෙවන්න පුළුවන්ද?",
    "என் ரசீதை சரிபார்த்து கட்டண முறையை மாற்றுங்கள்.",
    "Is an upfront bank transfer mandatory, or can I pay the driver tomorrow?",
    "No, don't send a transfer; change this payment to cash.",
    "Bank transfer or cash on delivery",
    "Bank transfer karanna bari nam, mage order eka COD walata maru karanna.",
    "Do I have to pay the courier LKR 400 or can I transfer?",
    "Pay the courier in cash or make a bank transfer first? I already paid.",
    "Can I pay the courier in cash, or do I need to send it?",
    "Can I pay the courier in cash, or do I need to send the money?",
    "Can I pay the courier cash instead of sending the money now?",
    "COD da?",
    "Bank transfer ekada?",
    "COD or bank transfer",
    "COD da bank transfer da? Change my current payment.",


)
STATE = ("status","state","orderId","orderIds","pendingOrderNumber","orderVerificationAttempts",
         "paymentReceiptDraft","cart","customerDraft","replyLocale","language","checkoutQuote","recentTurns")


def state(store, path):
    return {k: deepcopy(store.documents[path].get(k)) for k in STATE}


@pytest.mark.parametrize("locale,question",PUBLIC + COMPOSITIONAL + BINARY)
def test_preorder_comparison_quotes_full_current_policy_without_cart_or_model(bank_app, locale, question):
    client,store,business,provider,order=bank_app
    assert preorder_payment_comparison_locale(question)==locale
    business["storefrontPolicyAnswers"]={"paymentMethods":LIMITS}
    business["storefrontFaq"]="COD is available everywhere. Unrelated seller marketing."
    before=state(store,PATH)
    response=_send(client,"/messages",{"message":question,"cart":[]})
    body=response.get_json()
    assert response.status_code==200 and response.headers["Cache-Control"]=="no-store"
    assert set(body)=={"message","action","state","language","readOnlyMenu"}
    assert body["action"]=="conversation" and body["readOnlyMenu"] is True
    assert body["message"].endswith(LIMITS) and "available everywhere" not in body["message"]
    assert not any(secret in body["message"] for secret in BANK.values())
    assert state(store,PATH)==before
    provider.assert_not_called()
    order.assert_not_called()


@pytest.mark.parametrize("question",BOUNDARIES)
def test_compound_date_fee_order_amount_action_and_pickup_stay_off_comparison_route(question):
    assert preorder_payment_comparison_locale(question) is None


@pytest.mark.parametrize("policy,expected",[
    ("",UNKNOWN),
    ("Cards are accepted. Pickup is optional.",UNKNOWN),
    ("Customers can ask us about COD.",UNKNOWN),
    ("Cash on delivery is accepted. Cash on delivery is not accepted.",UNKNOWN),
    ("Cash on delivery is accepted. Bank transfer only.",UNKNOWN),
    ("Cash on delivery is offered today only.",UNKNOWN),
    ("Cash on delivery is offered until 27 December.",UNKNOWN),
    ("Cash on delivery is available 2026-12-27.",UNKNOWN),
    ("Cash on delivery is available. Account number: 901276345.",UNKNOWN),
    ("Cash on delivery is available if you open https://example.test.",UNKNOWN),
    ("Cash on delivery is available. I’ve notified the seller.",UNKNOWN),
    ("Cash on delivery is available. Receipt reference: RN-34912.",UNKNOWN),
    (DECLINES,DECLINES),
    ("Cash on delivery excludes fragile items. Those products require bank transfer before dispatch.",
     "Cash on delivery excludes fragile items. Those products require bank transfer before dispatch."),
    ("Cash on delivery is available. COD is not available for excluded products. They require bank transfer.",
     "Cash on delivery is available. COD is not available for excluded products. They require bank transfer."),

    ("Cash on delivery is not available outside Colombo. All other districts require bank transfer.",
     "Cash on delivery is not available outside Colombo. All other districts require bank transfer."),
    ("The shop accepts only bank transfers. Pickup is optional.",
     "The shop accepts only bank transfers. Pickup is optional."),
])
def test_actual_route_never_turns_private_conditional_absent_or_conflicting_text_into_approval(bank_app,policy,expected):
    client,store,business,provider,order=bank_app
    business["storefrontPolicyAnswers"]={"paymentMethods":policy}
    business["storefrontFaq"]="Cash on delivery is accepted everywhere."
    before=state(store,PATH)
    body=_send(client,"/messages",{"message":FROZEN}).get_json()
    assert body["action"]=="conversation" and body["readOnlyMenu"] is True
    assert body["message"].endswith(expected) and state(store,PATH)==before
    assert "everywhere" not in body["message"]
    if expected==UNKNOWN:
        assert body["message"]==UNKNOWN
    provider.assert_not_called()
    order.assert_not_called()


def test_explicit_reply_language_is_local_not_a_durable_payment_or_locale_change(bank_app):
    client,store,business,provider,_=bank_app
    business["storefrontPolicyAnswers"]={"paymentMethods":LIMITS}
    before=state(store,PATH)
    body=_send(client,"/messages",{"message":FROZEN+" Reply in Tamil."}).get_json()
    assert body["language"]=="ta"
    assert body["message"]==preorder_payment_comparison_reply(LIMITS,"ta")
    assert state(store,PATH)==before
    provider.assert_not_called()


@pytest.mark.parametrize("composed",["original","full","binary"])
def test_signed_typed_comparison_keeps_an_existing_menu_and_watch(signed_local,monkeypatch,composed):
    channel,store,sent,receive,_,sender,path=signed_local
    assert receive("fixture-comparison-menu",NEW).status_code==200 and _payload_menu(sent)
    menu={k:deepcopy(store.documents[sender].get(k)) for k in ("menu","menuExpiresAt","menuProviderAccepted")}
    # Enter as a typed pre-order question; no button or signed product action.
    fields=store.documents[path]
    watch={"terms":["fictional-unrelated-watch"]}
    store.put(path,{**fields,"availabilityWatch":watch})
    before=state(store,path)
    blocked=Mock(side_effect=AssertionError("Public comparison must not enter AI context"))
    monkeypatch.setattr(ai_service,"request_ai_text",blocked)
    monkeypatch.setattr(chat,"session_catalog",lambda *_:{
        "business":{"status":"active","storefrontPolicyAnswers":{"paymentMethods":LIMITS}},
        "products":[],
    })
    sent.reset_mock()
    if composed == "full":
        question = COMPOSITIONAL[5 if channel=="whatsapp" else 9][1]
    elif composed == "binary":
        question = BINARY[6 if channel=="whatsapp" else 8][1]
    else:
        question = SL if channel=="whatsapp" else TA
    assert receive("fixture-typed-payment-comparison",question).status_code==200
    assert _sent_texts(sent)==[preorder_payment_comparison_reply(LIMITS,"si-Latn" if channel=="whatsapp" else "ta")]
    assert not _payload_menu(sent)
    assert {k:store.documents[sender].get(k) for k in menu}==menu
    assert state(store,path)==before and store.documents[path]["availabilityWatch"]==watch
    blocked.assert_not_called()


def test_actual_seller_edit_is_the_only_typed_evidence_and_inactive_source_is_not_borrowed(pilot,monkeypatch):
    client,store,sent,business,code,owner,url=_authorized_hours_store(pilot,monkeypatch)
    assert client.patch(url,headers=owner,json={
        "storefrontPolicyAnswers":{"paymentMethods":LIMITS},
        "storefrontFaq":"Cash on delivery is accepted in every district.",
        "bankDetails":BANK,
    }).status_code==200
    created=client.post("/api/v1/public/chat/sessions",json={"storeCode":code}).get_json()
    path=f"publicChatSessions/{created['sessionId']}"
    token={"X-Chat-Session-Token":created["sessionToken"]}
    before=state(store,path)
    blocked=Mock(side_effect=AssertionError("Public comparison must not enter AI context"))
    monkeypatch.setattr(ai_service,"request_ai_text",blocked)

    def ask(expected):
        response=client.post(f"/api/v1/public/chat/sessions/{created['sessionId']}/messages",
                             headers=token,json={"message":FROZEN})
        assert response.status_code==200 and response.get_json()["readOnlyMenu"]
        assert response.get_json()["message"]==expected and state(store,path)==before
        assert not any(secret in response.get_json()["message"] for secret in BANK.values())

    ask(preorder_payment_comparison_reply(LIMITS,"en"))
    store.put(business,{**store.documents[business],"status":"inactive"})
    ask(UNKNOWN)
    blocked.assert_not_called()
    sent.assert_not_called()


def test_existing_checkout_confirmation_and_amount_remain_unaffected(checkout):
    client,store,_,courier,_=checkout
    preview=checkout_preview(client,store,courier)
    before=state(store,SESSION_DOC)
    domain=business_state(store)
    code,body=say(client,FROZEN)
    assert code==200 and body["action"]==preview["action"]
    assert "confirm order" in body["message"] and body.get("state")=="awaiting-confirmation"
    assert all(state(store,SESSION_DOC)[k]==before[k] for k in ("state","cart","customerDraft","checkoutQuote","orderId"))
    assert business_state(store)==domain


def test_open_signed_receipt_keeps_authorized_amount_prompt(channel_chat):
    channel,store,sent,receive,path=channel_chat
    _linked_session(store,path)
    store.put(path,{**store.documents[path],"paymentReceiptDraft":{
        "orderId":"owned-current","orderNumber":"VD-12001","receipt":{"id":"synthetic-held-receipt"},
    }})
    before,orders=_state(store,path),_orders(store)
    receive("synthetic-existing-receipt-method-wording",FROZEN)
    assert "Enter the amount you transferred in LKR" in _reply_text(channel,sent)
    assert _state(store,path)==before and _orders(store)==orders


GENERAL_PAYMENT_POLICY = "What payment methods do you accept besides bank transfer?"


@pytest.mark.parametrize("policy", [LIMITS, "", f"Account number: {BANK['accountNumber']}"])
def test_signed_existing_public_payment_policy_keeps_passive_menu(signed_local, monkeypatch, policy):
    channel, store, sent, receive, _, sender, path = signed_local
    assert receive("synthetic-existing-policy-menu", NEW).status_code == 200 and _payload_menu(sent)
    menu = {k: deepcopy(store.documents[sender].get(k)) for k in ("menu", "menuExpiresAt", "menuProviderAccepted")}
    before = state(store, path)
    blocked = Mock(side_effect=AssertionError("Stored public methods must not enter AI context"))
    monkeypatch.setattr(ai_service, "request_ai_text", blocked)
    monkeypatch.setattr(chat, "session_catalog", lambda *_: {
        "business": {"storefrontPolicyAnswers": {"paymentMethods": policy}},
        "products": [],
    })
    assert not preorder_payment_comparison_locale(GENERAL_PAYMENT_POLICY)
    assert chat.is_payment_methods_question(GENERAL_PAYMENT_POLICY)
    assert chat.bank_transfer_question(GENERAL_PAYMENT_POLICY)
    assert not chat.pre_order_cash_collection_topics(GENERAL_PAYMENT_POLICY)
    sent.reset_mock()
    assert receive("synthetic-existing-payment-policy", GENERAL_PAYMENT_POLICY).status_code == 200
    key = "payment-policy" if policy == LIMITS else "payment-policy-unknown"
    expected = chat.conversation_text(key, "en")
    if policy == LIMITS:
        expected += f"\n\n{LIMITS}"
    assert _sent_texts(sent) == [expected]
    assert not _payload_menu(sent)
    assert {k: store.documents[sender].get(k) for k in menu} == menu
    # The original policy branch already writes this local reply preference.
    assert state(store, path) == {**before, "replyLocale": "en"}
    blocked.assert_not_called()


@pytest.mark.parametrize(("fields", "prompt", "want_action"), [
    ({}, GENERAL_PAYMENT_POLICY, "conversation"),  # Web does not receive this marker.
    ({"channel": "whatsapp", "orderIds": ["fictional-linked-id"]}, GENERAL_PAYMENT_POLICY, "conversation"),
    ({"channel": "messenger", "cart": [{"variantId": "v-buds", "quantity": 1}]}, GENERAL_PAYMENT_POLICY, "conversation"),
    ({"channel": "whatsapp", "customerDraft": {"district": "Colombo"}}, GENERAL_PAYMENT_POLICY, "conversation"),
    ({"channel": "messenger", "checkoutQuote": {"revision": "fixture-current-quote"}},
     GENERAL_PAYMENT_POLICY, "conversation"),
    ({"channel": "messenger", "paymentReceiptDraft": {"receipt": {"id": "fictional-receipt"}}},
     GENERAL_PAYMENT_POLICY, "conversation"),
    ({"channel": "whatsapp"}, "Can I do a bank transfer?", "show-bank-details"),
    ({"channel": "messenger", "state": "completed", "status": "completed", "orderId": "fictional-confirmed-id"},
     "Can I do a bank transfer?", "show-bank-details"),
])
def test_marker_does_not_change_web_occupied_or_private_bank_action(bank_app, fields, prompt, want_action):
    client, store, business, provider, order = bank_app
    business["storefrontPolicyAnswers"] = {"paymentMethods": LIMITS}
    store.put(PATH, {**store.documents[PATH], **fields})
    before = state(store, PATH)
    response = _send(client, "/messages", {"message": prompt})
    assert response.status_code == 200
    body = response.get_json()
    assert body["action"] == want_action and "readOnlyMenu" not in body
    if want_action == "show-bank-details":
        assert not any(value in body["message"] for value in BANK.values())
    if not fields or fields.get("state") != "completed":
        assert body["state"] == "browsing"
    assert {k: v for k, v in before.items() if k != "replyLocale"} == {
        k: v for k, v in state(store, PATH).items() if k != "replyLocale"
    }
    provider.assert_not_called()
    order.assert_not_called()
