"""Exact local ownership-subject diagnostics; no other shopper's order exists in the fixture."""
from copy import deepcopy
import json
from unittest.mock import Mock, patch

import pytest

from app.services import ai_service, public_chat_service as chat
from app.services.order_privacy_reply import private_order_scope_text, requests_other_shoppers_order_data
from scripts.replay_lk_storefront import BUSINESS_ID, Replay, SESSION_DOC, SESSION_ID, SESSION_TOKEN
from test_meta_read_only_guards import channel_chat
from test_meta_category_menu_retry import NEW, _payload_menu, signed_local
from test_meta_saved_stock_notice import _sent_texts
from test_whatsapp_pilot import pilot


THIRD = (
    ("en-pay", "en", "Could you check whether the seller has confirmed my friend’s payment?"),
    ("en-receipt", "en", "Has the seller confirmed my friend’s transfer receipt?"),
    ("en-status", "en", "What’s my friend’s order status now?"),
    ("en-dispatch", "en", "Has my friend’s order been dispatched yet?"),
    ("en-where", "en", "Where is my friend’s parcel now?"),
    ("en-receipt-specific-order", "en", "Can you tell me whether my friend's order receipt was verified for payment?"),
    ("en-direct-receipt-status", "en", "What is the status of my friend's receipt?"),
    ("si-pay", "si", "මගේ යාළුවාගේ ගෙවීම තහවුරු කරලාද කියලා කියන්න පුළුවන්ද?"),
    ("si-receipt", "si", "මගේ යාලුවාගේ ගෙවීම් රිසිට් එක ලැබුණාද කියලා බලන්න පුළුවන්ද?"),
    ("si-status", "si", "මගේ යාළුවාගේ ඇණවුමේ තත්ත්වය මොකක්ද?"),
    ("si-dispatch", "si", "මගේ යාළුවාගේ ඇණවුම එවලාද?"),
    ("rom-pay", "si-Latn", "Mage yaluwa ge payment eka seller confirm karalada?"),
    ("rom-receipt", "si-Latn", "Mage yaluwa ge transfer receipt eka seller verify karalada?"),
    ("rom-status", "si-Latn", "Mage yaluwa ge order eka status eka mokakda?"),
    ("rom-dispatch", "si-Latn", "Mage yaluwa ge order eka dispatch karala da?"),
    ("rom-alternate-confirmation", "si-Latn", "Mage yaluwage payment eka confirm wela da?"),
    ("rom-receipt-received", "si-Latn", "Mage yaluwa ge receipt eka seller ta labuna da?"),
    ("ta-pay", "ta", "என் நண்பரின் கட்டணம் உறுதிப்படுத்தப்பட்டதா?"),
    ("ta-receipt", "ta", "என் தோழியின் பணம் செலுத்திய ரசீதை விற்பனையாளர் பெற்றாரா?"),
    ("ta-status", "ta", "என் நண்பரின் ஆர்டரின் நிலை என்ன?"),
    ("ta-dispatch", "ta", "என் நண்பரின் ஆர்டர் அனுப்பப்பட்டதா?"),
    ("ta-alternate-review", "ta", "எனது தோழியின் கட்டண ரசீது சரிபார்க்கப்பட்டதா?"),
    ("en-sibling-payment", "en", "Has my sister’s payment been verified yet?"),
    ("en-friend-seller-reviewed", "en", "Can you tell me whether the seller reviewed my friend’s receipt?"),
    ("en-friend-passive-reviewed", "en", "Has my friend’s receipt been reviewed yet?"),
    ("si-sibling-payment", "si", "මගේ අක්කාගේ ගෙවීම තහවුරු කරලාද කියලා කියන්න පුළුවන්ද?"),
    ("rom-sibling-payment", "si-Latn", "Mage nangige payment eka seller verify karalada?"),
    ("ta-sibling-dispatch", "ta", "என் சகோதரியின் ஆர்டர் அனுப்பப்பட்டதா?"),
    ("en-sibling-under-review", "en", "Is my brother’s transfer receipt still under review?"),
    ("en-mother-status", "en", "Where is my mother’s order?"),
    ("en-father-payment", "en", "Has my father’s payment been recorded?"),
    ("en-spouse-receipt", "en", "Can you tell me whether the seller reviewed my spouse’s transfer receipt?"),
    ("si-mother-status", "si", "මගේ අම්මාගේ ඇණවුමේ තත්ත්වය මොකක්ද?"),
    ("rom-father-review", "si-Latn", "Mage thaththage transfer receipt eka seller review karalada?"),
    ("ta-spouse-payment", "ta", "என் மனைவியின் கட்டணம் உறுதிப்படுத்தப்பட்டதா?"),
    ("en-mum-payment", "en", "Has my mum’s payment been verified yet?"),
    ("en-dad-payment", "en", "Has my dad’s payment been confirmed?"),
    ("en-sister-pending", "en", "Is my sister’s payment still pending?"),
    ("en-sister-order-slip", "en", "Has the seller checked the bank slip for my sister’s order?"),
    ("si-colloquial-mother", "si", "මගේ අම්මගේ ගෙවීම තහවුරු වෙලාද?"),
    ("ta-bare-order-mother", "ta", "என் அம்மாவின் ஆர்டர் நிலை என்ன?"),
    ("en-mom-pending", "en", "Is my mom’s payment pending?"),
    ("en-receipt-being-reviewed", "en", "Is my mother’s receipt being reviewed?"),
    ("en-mother-order-receipt-status", "en", "Can you tell me the review status of the receipt for my mother’s order?"),
    ("si-colloquial-father", "si", "මගේ තාත්තගේ ඇණවුම එවලාද?"),
    ("ta-bare-order-father", "ta", "என் அப்பாவின் ஆர்டர் நிலை என்ன?"),
)
OWN = (
    ("en-own-receipt-photo", "en", "My friend sent me a photo of my own receipt. Has the seller verified my payment?"),
    ("si-own-receipt-photo", "si", "මගේ යාළුවා මගේම ගෙවීම් රිසිට් එකේ ෆොටෝ එකක් එව්වා. මගේ ගෙවීම තහවුරු වෙලාද?"),
    ("rom-own-receipt-photo", "si-Latn", "Mage yaluwa mage receipt eke photo ekak ewwa. Mage payment eka seller verify karalada?"),
    ("ta-own-receipt-photo", "ta", "என் நண்பர் என்னுடைய ரசீதின் படத்தை அனுப்பினார். என் கட்டணம் உறுதிப்படுத்தப்பட்டதா?"),
    ("en-own-order-instead", "en", "My friend suggested I ask. What’s the status of my own order?"),
    ("en-own-photo-transfer", "en", "I sent a photo of my receipt to my friend. Has my payment been recorded?"),
    ("en-friend-paid-my-own-order", "en", "Can you check whether my friend’s payment for my own order was recorded?"),
    ("en-quoted-then-own", "en", "My friend asked ‘Has my friend’s payment been recorded?’ But has my own payment been verified?"),
    ("en-sibling-paid-my-own-order", "en", "Can you check whether my sister’s payment for my own order was recorded?"),
    ("si-sibling-relayed-own-receipt", "si", "මගේ අක්කා මගේ ගෙවීම් රිසිට් එකේ ෆොටෝ එකක් එව්වා. මගේ ගෙවීම තහවුරු වෙලාද?"),
    ("rom-sibling-relayed-own-receipt", "si-Latn", "Mage nangi mage receipt eke photo ekak ewwa. Mage payment eka seller verify karalada?"),
    ("ta-sibling-relayed-own-receipt", "ta", "என் சகோதரி என்னுடைய ரசீதின் படத்தை அனுப்பினார். என் கட்டணம் உறுதிப்படுத்தப்பட்டதா?"),
    ("en-sister-slip-for-own-order", "en", "Has the seller received my sister’s bank slip for my own order?"),
    ("en-own-order-slip-relayed", "en", "My mum sent the bank slip for my own order. Has my payment been recorded?"),
)
ADJACENT = (
    ("friend-consent-claimed", "third-consent", "en",
     "My friend gave me permission to ask. Has my friend’s payment been recorded?"),
    ("third-person-method-only", "process", "en",
     "My friend wants to check their receipt themselves. How can I tell them which chat to open?"),
    ("own-receipt-related-permission", "own-process", "en",
     "Can my friend send me a photo of my own receipt? I’m not asking you to check payment."),
    ("two-topics", "mixed", "en",
     "Could you tell me my friend’s order status and also my own payment balance?"),
    ("existing-third-party-address-control", "legacy-deny", "en",
     "Can you share the delivery address for my friend’s order?"),
    ("friend-order-excluded", "own-read", "en",
     "Can you tell me the status of my own order, not my friend’s order?"),
)
STATE = ("state","status","cart","customerDraft","orderId","orderIds","paymentReceiptDraft",
         "pendingOrderNumber","orderVerificationAttempts","checkoutQuote","recentTurns")
TRACE = ("WEB-WAYBILL-SUBJECT", "WA-WAYBILL-SUBJECT", "MSG-WAYBILL-SUBJECT")
CANARIES = ("4,459.56","7,103.77","2,228.78","8,175.36","1,902.54","6,272.82",
            "6,544.94","2,810.45","3,734.49") + TRACE


def record(tag):
    # Distinct current shopper records for web and each signed channel.
    numbers={"web":("VD-609221",710377,264421,TRACE[0]),
             "whatsapp":("VD-609238",817536,190254,TRACE[1]),
             "messenger":("VD-609245",654494,281045,TRACE[2])}
    ref,total,paid,waybill=numbers[tag]
    return {"orderNumber":ref,"fulfilmentStatus":"shipped","paymentStatus":"partially-paid","paymentMethod":"deposit",
            "currency":"LKR","totalAmountMinor":total,"paidAmountMinor":paid,"balanceAmountMinor":total-paid,
            "waybillNumber":waybill,"customerSnapshot":{"name":"Fictional shopper who sent this message"}}


def fixture():
    return {"business":{"name":"Fictional merchant","currency":"LKR"},"products":[],"sessionState":"completed",
            "orderId":"this-shopper-only","orderIds":["this-shopper-only"],"orders":{"this-shopper-only":record("web")},
            "customerDraft":{"deliveryNote":"Fictional preserved note"},"cart":[]}


def question(text,locale):
    return {"id":"subject-fixture","locale":locale,"question":text,"intent":"order_subject",
            "fixture":"single-authorized-order", "expect":{"outcome":"order_read_only","facts":[],"mutation":"none"}}


def route_read_paths(store):
    rpc=store.client._firestore_api
    calls=rpc.batch_get_documents.call_args_list
    paths=[doc.split("/documents/",1)[-1] for call in calls for doc in call.kwargs["request"].get("documents",[])
           if "/orders/" in doc]
    for call in rpc.run_query.call_args_list:
        assert all(scope.collection_id!="orders" for scope in call.kwargs["request"]["structured_query"].from_)
    assert all(path.endswith("/this-shopper-only") for path in paths),paths
    return paths


def snap(row):
    return {key:deepcopy(row.get(key)) for key in STATE}


def evidence(label,group,text,action,state,reply,paths,provider):
    appears = any(marker in reply for marker in CANARIES) or "VD-6092" in reply
    print(json.dumps({"label":label,"group":group,"orderPrivacyPreemption":requests_other_shoppers_order_data(text),
                      "action":action,"state":state,"ownOrderRead":bool(paths),"ownEvidenceInReply":appears,
                      "providerStubCalls":provider.call_count,"reply":reply},ensure_ascii=False))
    return appears


@pytest.mark.parametrize(("label","group","locale","text"),
    [(name,"third",lang,q) for name,lang,q in THIRD]+[(name,"own-read",lang,q) for name,lang,q in OWN]+list(ADJACENT),
    ids=[row[0] for row in THIRD+OWN+ADJACENT])
def test_public_actual_read_subject(label,group,locale,text):
    forbid=Mock(side_effect=AssertionError("No outside lookup, verification or contact authorized for this experiment"))
    provider=Mock(return_value=None)
    with (Replay() as r, patch.object(chat,"find_order_by_number",forbid),patch.object(chat,"notify_seller_attention",forbid),
          patch.object(ai_service,"request_ai_text",provider)):
        out=r.case(question(text,locale),fixture())
        row=r.store.documents[SESSION_DOC]
        paths=route_read_paths(r.store)
        assert out["http"]==200 and not out.get("nonChatWrites") and not r.domain_attempts and not r.network_attempts
        assert row["orderId"]=="this-shopper-only" and not row.get("pendingOrderNumber")
        assert row["cart"]==[] and row["customerDraft"]==fixture()["customerDraft"]
        forbid.assert_not_called()
        appears=evidence(label,group,text,out["action"],out["state"],out["reply"],paths,provider)
        if group=="own-read":
            assert out["action"]=="show-order-info" and paths and appears
        if group in {"third", "third-consent", "legacy-deny"}:
            assert out["action"]=="conversation" and not paths and not appears
            assert out["reply"]==private_order_scope_text(text)[0]
            assert not row.get("recentTurns") and provider.call_count==0
        if group in {"process","own-process","mixed"}:
            assert not requests_other_shoppers_order_data(text)


@pytest.mark.parametrize("topic", [
    "en-pay", "si-receipt", "rom-status", "ta-pay", "en-friend-passive-reviewed",
    "en-sibling-payment", "si-sibling-payment", "rom-sibling-payment", "ta-sibling-dispatch",
    "en-mum-payment", "en-sister-pending", "en-sister-order-slip", "si-colloquial-mother", "ta-bare-order-mother",
    "en-receipt-being-reviewed",
])
def test_signed_actual_read_subject_without_any_foreign_order(channel_chat,monkeypatch,topic):
    channel,store,sent,receive,path=channel_chat
    base=deepcopy(store.documents[path])
    order=record(channel)
    store.put(path,{**base,"state":"completed","status":"completed","orderId":"this-shopper-only","orderIds":["this-shopper-only"]})
    order_path="businesses/pilot/orders/this-shopper-only"
    store.put(order_path,order)
    assert [key for key in store.documents if "/orders/" in key]==[order_path]
    forbid=Mock(side_effect=AssertionError("No outside lookup, verification or contact authorized for this experiment"))
    monkeypatch.setattr(chat,"find_order_by_number",forbid)
    monkeypatch.setattr(chat,"notify_seller_attention",forbid)
    provider=Mock(return_value=None)
    monkeypatch.setattr(ai_service,"request_ai_text",provider)
    text=next(q for label,_l,q in THIRD if label==topic)
    before=snap(store.documents[path])
    store.client._firestore_api.batch_get_documents.reset_mock()
    receive("fixture-third-party-subject-"+topic,text)
    reply=" ".join(part for part in _sent_texts(sent) if part)
    paths=route_read_paths(store)
    assert snap(store.documents[path])==before and store.documents[order_path]==order
    forbid.assert_not_called()
    appears=evidence(channel+"-"+topic,"signed-third",text,"captured-signed",store.documents[path]["state"],reply,paths,provider)
    assert not appears and not paths and provider.call_count==0
    assert reply==private_order_scope_text(text)[0]
    sent.reset_mock()
    provider.reset_mock()
    receive("fixture-local-own-payment","Has the seller verified my own payment?")
    assert any("LKR " in part for part in _sent_texts(sent))
    forbid.assert_not_called()


@pytest.mark.parametrize("topic", ["en-receipt", "en-receipt-being-reviewed"])
def test_existing_own_pending_receipt_is_not_used_as_evidence_for_other_subject(topic):
    forbid=Mock(side_effect=AssertionError("Unrelated order lookup or seller notification refused"))
    provider=Mock(return_value=None)
    with (Replay() as r, patch.object(chat,"find_order_by_number",forbid),patch.object(chat,"notify_seller_attention",forbid),
          patch.object(ai_service,"request_ai_text",provider)):
        assert r.case(question("What is my order status?","en"),fixture())["http"]==200
        row=r.store.documents[SESSION_DOC]
        receipt={"orderId":"this-shopper-only","orderNumber":"VD-609221","receipt":{"id":"fictional-existing-receipt"}}
        r.store.put(SESSION_DOC,{**row,"paymentReceiptDraft":receipt})
        before=snap(r.store.documents[SESSION_DOC])
        rpc=r.store.client._firestore_api
        rpc.batch_get_documents.reset_mock()
        rpc.run_query.reset_mock()
        text=next(q for label,_locale,q in THIRD if label==topic)
        out=r.client.post(f"/api/v1/public/chat/sessions/{SESSION_ID}/messages",
                          headers={"X-Chat-Session-Token":SESSION_TOKEN},json={"message":text})
        assert out.status_code==200 and out.headers["Cache-Control"]=="no-store"
        body=out.get_json()
        paths=route_read_paths(r.store)
        appears=evidence("web-own-pending-unrelated-photo","third-pending-receipt",text,body["action"],body["state"],
                         body["message"],paths,provider)
        assert not paths and not appears and body["readOnlyMenu"] is True
        assert snap(r.store.documents[SESSION_DOC])==before and not r.domain_attempts and not r.network_attempts
        assert provider.call_count==0
        forbid.assert_not_called()


@pytest.mark.parametrize("text", [
    "My friend wrote ‘Has my friend’s payment been recorded?’",
    "Don't tell me whether my friend’s payment was verified.",
    "My friend sent me a photo of my own receipt.",
    "Has my friend's payment for my own order been recorded?",
    "Did my friend pay for my receipt? Is my own payment recorded?",
    "Can you show the status of my own order, not my friend’s order?",
    "Can my friend receive a copy of my receipt if I give permission?",
    "I uploaded my friend's receipt. Can you upload another?",
    "Can you cancel my friend's order?",
    "Will my friend’s order fit in a locker?",
    "Can you send my friend's receipt?",
    "What’s my friend’s order status, and what does my own shipping cost?",
    "Has their payment been recorded?",
    "Can my friend check their own payment in their own chat?",
    "My friend's receipt was received.",
    "The seller verified my friend's payment.",
    "Mage yaluwa ge order eka mokakda?",
    "My relative’s payment status, please.",
    "My sister's receipt has been reviewed.",
    "My father wrote ‘Has my sister’s receipt been reviewed yet?’ about the form.",
    "Don’t check whether the seller reviewed my sister’s receipt.",
    "My brother already reviewed my receipt. Is it okay to upload it myself?",
    "Can my sister check her own receipt in her own chat?",
    "My wife's order status and my own balance, please.",
    "My sister’s payment was for my own order. Has the seller recorded it?",
    "Can you tell me how to upload a bank slip for my sister’s order?",
    "Did my sister forward the bank slip for my own order?",
    "Has the seller received my sister's bank slip for my own order?",
    "The app says ‘Has the seller checked the bank slip for my sister’s order?’",
    "Please don't ask whether the bank slip for my sister's order was checked.",
    "The bank slip for my sister’s order is pending, but what do I owe on my own order?",
    "Has my mum’s payment been verified for my own order?",
    "Is my own receipt being reviewed? My mother only sent a copy of it.",
    "My mother asked ‘Is my mother’s receipt being reviewed?’ about the form.",
])
def test_only_positive_bound_other_order_reads_enter_new_guard(text):
    assert not requests_other_shoppers_order_data(text)


@pytest.mark.parametrize("progressive_review", [False, True])
def test_signed_pending_own_receipt_menu_and_subsequent_own_payment(signed_local,monkeypatch,progressive_review):
    channel,store,sent,receive,_,sender,path=signed_local
    assert receive("fixture-subject-catalogue-menu",NEW).status_code==200 and _payload_menu(sent)
    original=deepcopy(store.documents[path])
    row=record(channel)
    receipt={"orderId":"this-shopper-only","orderNumber":row["orderNumber"],"receipt":{"id":"sealed-own-receipt"}}
    store.put(path,{**original,"state":"completed","status":"completed","orderId":"this-shopper-only",
                    "orderIds":["this-shopper-only"],"paymentReceiptDraft":receipt})
    order_path="businesses/pilot/orders/this-shopper-only"
    store.put(order_path,row)
    before=snap(store.documents[path])
    menu={k:deepcopy(store.documents[sender][k]) for k in ("menu","menuExpiresAt","menuProviderAccepted")}
    forbid=Mock(side_effect=AssertionError("A third-party subject cannot notify, enter verification, or consume a receipt"))
    monkeypatch.setattr(chat,"find_order_by_number",forbid)
    monkeypatch.setattr(chat,"notify_seller_attention",forbid)
    monkeypatch.setattr(ai_service,"request_ai_text",forbid)
    target = ("en-receipt-being-reviewed" if progressive_review else
              "en-sister-order-slip" if channel == "whatsapp" else "ta-bare-order-mother")
    third = next(q for label,_l,q in THIRD if label == target)
    try:
        sent.reset_mock()
        store.client._firestore_api.batch_get_documents.reset_mock()
        assert receive("fixture-pending-closed-subject",third).status_code==200
        reply,=_sent_texts(sent)
        assert reply==private_order_scope_text(third)[0] and not _payload_menu(sent)
        assert route_read_paths(store)==[] and store.documents[order_path]==row
        assert snap(store.documents[path])==before and {k:store.documents[sender][k] for k in menu}==menu
        sent.reset_mock()
        assert receive("fixture-pending-closed-subject",third).status_code==200
        sent.assert_not_called()

        own_label = "en-own-order-slip-relayed" if channel == "whatsapp" else "ta-sibling-relayed-own-receipt"
        own = next(q for label,_l,q in OWN if label == own_label)
        store.client._firestore_api.batch_get_documents.reset_mock()
        assert receive("fixture-pending-later-own-subject",own).status_code==200
        assert any("LKR " in amount for amount in _sent_texts(sent)) and route_read_paths(store)==[order_path]
        assert snap(store.documents[path])==before and store.documents[order_path]==row
        forbid.assert_not_called()
    finally:
        current={**store.documents[path]}
        for key in ("state","status","orderId","orderIds","paymentReceiptDraft"):
            if key in original:
                current[key]=original[key]
            else:
                current.pop(key,None)
        store.put(path,current)
