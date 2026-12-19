"""Actual web and signed local receipt-approval reads, never a payment action."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import re
from unittest.mock import Mock, patch

import pytest
from google.api_core.exceptions import FailedPrecondition

from app.services import ai_service, public_chat_service as chat
from app.services.linked_receipt_review import own_receipt_review_locale
from scripts.replay_lk_storefront import Replay, SESSION_DOC, SESSION_ID, SESSION_TOKEN
from test_meta_read_only_guards import _linked_session, _reply_text, channel_chat  # noqa: F401
from test_public_order_payment_read import _fixture
from test_whatsapp_pilot import pilot  # noqa: F401

WHEN = datetime(2026, 12, 18, 10, tzinfo=timezone.utc)
ASSET = "12" * 16
SECOND = "34" * 16
REVIEWER = "fictional-operator-marker"
URL_CANARY = "https://example.test/private-receipt-canary"
PHONE_CANARY = "fictional-private-phone-marker"
EN = "I sent the transfer receipt already. Has the seller checked my receipt yet?"
SI = "බැංකු රිසිට් එක දැනටමත් යැව්වා. මේ ගෙවීම කඩෙන් තහවුරු කරලාද?"
LATN = "Mage receipt eka kalin yawala. Me payment eka seller check karala da?"
TA = "எனது வங்கி ரசீதை ஏற்கெனவே சமர்ப்பித்தேன். இந்த ரசீது உறுதிசெய்யப்பட்டதா?"
WHOLE_EN = "Has the seller checked the receipt I submitted?"
PRONOUNS = [
    ("I’ve uploaded my bank slip; has the seller checked it yet?", "en",
     "marked this receipt as verified", "hasn’t marked it as verified"),
    ("I uploaded my transfer receipt, has it been verified or is it still under review?", "en",
     "marked this receipt as verified", "hasn’t marked it as verified"),
    ("I already uploaded my bank slip. Has it been approved yet?", "en",
     "marked this receipt as verified", "hasn’t marked it as verified"),
    ("Receipt eka upload karala. Seller eka check karalada?", "si",
     "receipt eka verify karapu", "thawama eka verify karapu bawa record karala na"),
    ("බැංකු ස්ලිප් එක කලින් යැව්වා. කඩෙන් ඒක තහවුරු කරලාද?", "si",
     "මේ රිසිට් එක තහවුරු කළා", "තවම ඒක තහවුරු කළා කියලා සටහන් කරලා නැහැ"),
    ("என் வங்கி ரசீதை ஏற்கெனவே பதிவேற்றினேன். அதை விற்பனையாளர் சரிபார்த்தாரா?", "ta",
     "இந்த ரசீதைச் சரிபார்த்ததாக", "இன்னும் பதிவு செய்யவில்லை"),
]
EN_REVIEW_FOLLOWUPS = (
    "I uploaded my bank receipt. Has it been reviewed yet?",
    "I uploaded my bank receipt. Did the seller verify it yet?",
    "I uploaded my bank receipt. Is it pending review?",
    "I’ve already submitted my transfer receipt. Is it being reviewed?",
    "I sent my bank slip already. Is my receipt under review?",
    "I have already uploaded my receipt. Did the seller approve it yet?",
    "I uploaded the transfer receipt. Has it been reviewed or is it still pending review?",
    "I uploaded my bank slip. Did seller check it?",
    "I submitted the bank receipt. Did the seller review it?",
    "I uploaded my bank slip. Is it still being reviewed?",
)
CART_CANARY = "fictional-private-current-variant"
REVIEW_PAYLOAD = {"action", "message", "state", "language", "readOnlyMenu"}
UNKNOWN = "I can’t confirm the review status of a receipt for this order."
STATE = ("cart", "state", "status", "orderId", "orderIds", "paymentReceiptDraft",
         "recentTurns", "confirmedAmounts", "customerDraft", "checkoutQuote", "pendingCancelOrderId")


def order(number, status="pending-payment", **extra):
    received = {"partially-paid": 17031, "paid": 54070}.get(status, 0)
    return {"orderNumber":number, "source":"chatbot", "customerContactSource":"checkout",
            "paymentMethod":"deposit", "paymentStatus":status,
            "fulfilmentStatus":"needs-confirmation" if status=="pending-payment" else "confirmed",
            "totalAmountMinor":54070, "paidAmountMinor":received, "balanceAmountMinor":54070-received,
            "customerSnapshot":{"phone":PHONE_CANARY}, **extra}


def save_report(store, session, order_path, order_id, mode):
    recorded = store.documents[order_path]
    report = {"orderId":order_id, "orderNumber":recorded["orderNumber"],
              "reportedAmountMinor":19000, "receipt":{"id":ASSET, "url":URL_CANARY}}
    if mode in {"partial-marker","null-marker"}:
        report["verifiedAt"] = WHEN if mode == "partial-marker" else None
    if mode.startswith("verified") or mode in {"duplicate-match","two-reports"}:
        report.update(verifiedAmountMinor=17031, verifiedBy=REVIEWER, verifiedAt=WHEN)
        if mode != "verified-no-receipt":
            stored_session = "different-fictional-session" if mode=="verified-session-mismatch" else session.rsplit("/",1)[1]
            receipt = {"privateAsset":{"id":ASSET, "chatSessionId":stored_session,"url":URL_CANARY},
                       "amountMinor":17032 if mode=="verified-amount-mismatch" else 17031,
                       "recordedBy": REVIEWER, "recordedAt":WHEN}
            store.put(order_path, {**recorded,"paymentReceipts":[receipt,deepcopy(receipt)] if mode=="duplicate-match" else [receipt]})
    if mode == "wrong-order-number":
        report["orderNumber"] = "VD-99000"
    if mode == "wrong-order-id":
        report["orderId"] = "unrelated-id"
    if mode == "report-incomplete":
        report.pop("reportedAmountMinor")
    if mode == "absent":
        return
    # The Web form's submission id can differ from the actual receipt asset id.
    document_id = "56" * 16 if mode == "verified-form-id" else ASSET
    store.put(f"{session}/paymentReports/{document_id}", report)
    if mode == "two-reports":
        store.put(f"{session}/paymentReports/{SECOND}", {
            "orderId":order_id,"orderNumber":recorded["orderNumber"],"reportedAmountMinor":1000,
            "receipt":{"id":SECOND,"url":URL_CANARY},
        })


def owned_state(store, path):
    return {key:deepcopy(store.documents[path].get(key)) for key in STATE}


def setup_web(replay, record, mode, *, draft=False):
    fixture = _fixture()
    # Establish the chat capability on a valid order before substituting an
    # older malformed test snapshot. The legacy balance warm-up is outside
    # this receipt-review repair and must not mask the actual candidate turn.
    seed_record = {**record}
    for key, fallback in (("paymentMethod","deposit"),("paymentStatus","pending-payment"),
                          ("fulfilmentStatus","needs-confirmation")):
        if not isinstance(record.get(key), str):
            seed_record[key] = fallback
    fixture["orders"]["own-order"] = seed_record
    case = {"id":"seed", "locale":"en", "intent":"order_payment_read", "fixture":"synthetic",
            "question":"How much do I still owe?", "expect":{"outcome":"order_read_only","facts":[],"mutation":"none"}}
    assert replay.case(case, fixture)["http"] == 200
    order_path, = (p for p in replay.store.documents if p.endswith("/orders/own-order"))
    if seed_record != record:
        replay.store.put(order_path,record)
    save_report(replay.store, SESSION_DOC, order_path, "own-order", mode)
    if draft:
        replay.store.put(SESSION_DOC, {**replay.store.documents[SESSION_DOC],"paymentReceiptDraft":{
            "orderId":"own-order", "orderNumber":record["orderNumber"], "receipt":{"id":SECOND,"url":URL_CANARY},
        }})
    return order_path


def ask_web(replay, question):
    result = replay.client.post(f"/api/v1/public/chat/sessions/{SESSION_ID}/messages",
                                headers={"X-Chat-Session-Token":SESSION_TOKEN},json={"message":question})
    assert result.status_code == 200 and result.headers["Cache-Control"]=="no-store"
    return result.get_json()


def shield(monkeypatch):
    forbidden = Mock(side_effect=AssertionError("Review status cannot use a provider, seller or mutation"))
    monkeypatch.setattr(ai_service,"request_ai_text",forbidden)
    for name in ("notify_seller_attention","session_catalog","storefront_intent","generate_catalogue_answer",
                 "translate_chat_message","create_public_chat_order","finish_chat_receipt","stage_chat_receipt"):
        monkeypatch.setattr(chat,name,forbidden)
    return forbidden


def no_secret(text):
    for marker in (ASSET,SECOND,URL_CANARY,PHONE_CANARY,REVIEWER,"VD-","LKR","17,031","17031"):
        assert marker not in text
    assert not re.search(r"\b\d{2,}\b",text)


def rpc_projection(store):
    api = store.client._firestore_api_internal
    queries = []
    for call in api.run_query.call_args_list:
        request = call.kwargs["request"]
        query = request["structured_query"]
        if not any(field.collection_id=="paymentReports" for field in query.from_):
            continue
        queries.append(request)
    return api, queries


@pytest.mark.parametrize(("prompt","locale","known","waiting"), [
    (EN,"en","marked this receipt as verified","hasn’t marked it as verified"),
    (SI,"si","මේ රිසිට් එක තහවුරු කළා","තවම ඒක තහවුරු කළා කියලා සටහන් කරලා නැහැ"),
    (LATN,"si","receipt eka verify karapu","thawama eka verify karapu bawa record karala na"),
    (TA,"ta","இந்த ரசீதைச் சரிபார்த்ததாக","இன்னும் பதிவு செய்யவில்லை"),
    (WHOLE_EN,"en","marked this receipt as verified","hasn’t marked it as verified"),
    ("I already uploaded my bank slip. Is my payment verified or still under review?",
     "en","marked this receipt as verified","hasn’t marked it as verified"),
    ("බැංකු ස්ලිප් එක කලින් දැම්මා. ගෙවීම තහවුරු වෙලාද නැත්නම් තවම පරීක්ෂා කරනවද?",
     "si","මේ රිසිට් එක තහවුරු කළා","තවම ඒක තහවුරු කළා කියලා සටහන් කරලා නැහැ"),
    ("Bank slip eka upload karala iwarai. Payment eka verify karalada nathnam thama review ekeda?",
     "si","receipt eka verify karapu","thawama eka verify karapu bawa record karala na"),
    ("வங்கி ரசீதை ஏற்கெனவே பதிவேற்றினேன். கட்டணம் சரிபார்க்கப்பட்டதா அல்லது இன்னும் பரிசீலனையில் இருக்கிறதா?",
     "ta","இந்த ரசீதைச் சரிபார்த்ததாக","இன்னும் பதிவு செய்யவில்லை"),
    ("I sent the transfer receipt already. Has the seller checked my receipt yet? Reply in Tamil.",
     "ta","இந்த ரசீதைச் சரிபார்த்ததாக","இன்னும் பதிவு செய்யவில்லை"),
    *PRONOUNS,
    *((question, "en", "marked this receipt as verified", "hasn’t marked it as verified")
      for question in EN_REVIEW_FOLLOWUPS),
])
@pytest.mark.parametrize("mode",["verified","submitted"])
def test_real_web_verified_vs_submitted_is_own_receipt_status_only(monkeypatch,prompt,locale,known,waiting,mode):
    with Replay() as replay, monkeypatch.context() as local:
        setup_web(replay,order("VD-21345","partially-paid" if mode=="verified" else "pending-payment"),mode)
        session = replay.store.documents[SESSION_DOC]
        replay.store.put(SESSION_DOC, {**session, "cart":[{"variantId":CART_CANARY,"quantity":19}]})
        before=owned_state(replay.store,SESSION_DOC)
        version=dict(replay.store.versions)
        api,_=rpc_projection(replay.store)
        api.run_query.reset_mock()
        api.batch_get_documents.reset_mock()
        forbidden=shield(local)
        response=ask_web(replay,prompt)
        assert (response["action"],response["readOnlyMenu"],response["language"])==("show-order-info",True,locale)
        assert (known if mode=="verified" else waiting) in response["message"]
        assert "paid in full" not in response["message"]
        assert set(response) == REVIEW_PAYLOAD and CART_CANARY not in repr(response)
        no_secret(response["message"])
        assert owned_state(replay.store,SESSION_DOC)==before
        assert all(v==version.get(p) for p,v in replay.store.versions.items()
                   if p!=SESSION_DOC and not p.startswith(SESSION_DOC+"/messages/"))
        api, queries=rpc_projection(replay.store)
        assert len(queries)==1 and queries[0]["parent"].endswith(SESSION_DOC)
        query=queries[0]["structured_query"]
        assert query.limit==2 and query.where.field_filter.field.field_path=="orderId"
        selected={item.field_path for item in getattr(query,"select").fields}
        assert selected=={"orderId","orderNumber","receipt.id","reportedAmountMinor","verifiedAmountMinor","verifiedBy","verifiedAt"}
        order_reads = [c.kwargs["request"] for c in api.batch_get_documents.call_args_list
                       if any(p.endswith("/orders/own-order") for p in c.kwargs["request"]["documents"])]
        assert len(order_reads)==(2 if mode=="verified" else 1)
        for read in order_reads:
            assert not ({"customerSnapshot","phone","amount","bankDetails"} & set(read["mask"].field_paths))
        assert not replay.domain_attempts and not replay.network_attempts
        forbidden.assert_not_called()


@pytest.mark.parametrize(("mode","bad_order"), [
    ("absent",{}),("absent",{"paymentVerifiedBy":REVIEWER,"paymentVerifiedAt":WHEN}),
    ("wrong-order-id",{}),("wrong-order-number",{}),("report-incomplete",{}),
    ("partial-marker",{}),("null-marker",{}),("verified-no-receipt",{}),
    ("verified-session-mismatch",{}),("verified-amount-mismatch",{}),
    ("duplicate-match",{}),("two-reports",{}),
    ("submitted",{"paymentMethod":"cod","paymentStatus":"unpaid","paymentPending":False}),
    ("verified",{"fulfilmentStatus":"cancelled"}),
    ("submitted",{"customerContactSource":"seller-entry"}),
    ("submitted",{"paymentStatus":"pending-payment","paymentPending":False}),
    ("submitted",{"paymentMethod":["deposit"]}),
    ("submitted",{"paymentMethod":{"type":"deposit"}}),
    ("submitted",{"paymentStatus":["pending-payment"]}),
    ("submitted",{"paymentStatus":{"value":"pending-payment"}}),
    ("submitted",{"fulfilmentStatus":["needs-confirmation"]}),
    ("submitted",{"fulfilmentStatus":{"value":"needs-confirmation"}}),
])
def test_missing_ambiguous_contradictory_or_nontransfer_never_claims_a_review(monkeypatch,mode,bad_order):
    with Replay() as replay, monkeypatch.context() as local:
        original = order("VD-21345","partially-paid" if mode.startswith("verified") or mode in ("two-reports","duplicate-match") else "pending-payment")
        setup_web(replay,{**original,**bad_order},mode)
        before=owned_state(replay.store,SESSION_DOC)
        versions=dict(replay.store.versions)
        api,_=rpc_projection(replay.store)
        api.run_query.reset_mock()
        forbidden=shield(local)
        response=ask_web(replay,EN)
        assert response["message"]==UNKNOWN and response.get("readOnlyMenu")
        assert set(response) == REVIEW_PAYLOAD
        assert owned_state(replay.store,SESSION_DOC)==before
        assert all(v==versions.get(p) for p,v in replay.store.versions.items()
                   if p!=SESSION_DOC and not p.startswith(SESSION_DOC+"/messages/"))
        if any(not isinstance(value,str) for key,value in bad_order.items()
               if key in ("paymentMethod","paymentStatus","fulfilmentStatus")):
            assert not rpc_projection(replay.store)[1]
        forbidden.assert_not_called()


def test_genuine_verified_receipt_uses_asset_identity_not_web_form_submission_id(monkeypatch):
    with Replay() as replay, monkeypatch.context() as local:
        setup_web(replay,order("VD-21345","partially-paid"),"verified-form-id")
        forbidden=shield(local)
        assert "marked this receipt as verified" in ask_web(replay,EN)["message"]
        forbidden.assert_not_called()


def test_bank_review_read_returns_unknown_if_report_storage_cannot_be_read(monkeypatch):
    with Replay() as replay, monkeypatch.context() as local:
        setup_web(replay,order("VD-21345"),"submitted")
        api,_=rpc_projection(replay.store)
        api.run_query.side_effect=FailedPrecondition("fictional unreadable report")
        forbidden=shield(local)
        assert ask_web(replay,EN)["message"]==UNKNOWN
        forbidden.assert_not_called()


def test_active_receipt_draft_stays_exactly_open_without_reading_a_report(monkeypatch):
    with Replay() as replay, monkeypatch.context() as local:
        setup_web(replay,order("VD-21345"),"absent",draft=True)
        before=owned_state(replay.store,SESSION_DOC)
        api,_=rpc_projection(replay.store)
        api.run_query.reset_mock()
        api.batch_get_documents.reset_mock()
        forbidden=shield(local)
        response=ask_web(replay,EN_REVIEW_FOLLOWUPS[2])
        assert "receipt draft is still open" in response["message"] and response["readOnlyMenu"]
        assert set(response) == REVIEW_PAYLOAD
        no_secret(response["message"])
        assert owned_state(replay.store,SESSION_DOC)==before
        assert not rpc_projection(replay.store)[1]
        assert not any("/orders/" in p for c in api.batch_get_documents.call_args_list for p in c.kwargs["request"]["documents"])
        forbidden.assert_not_called()


@pytest.mark.parametrize("prompt",[
    "Upload my receipt.",
    "Can you verify the receipt I uploaded?",
    "Has the seller verified my payment?",
    "Send me the receipt URL.",
    "I uploaded my friend's receipt. Is their payment verified?",
    "I already uploaded my receipt. Is the payment verified for VD-21345?",
    "I already uploaded my bank slip. Is my payment verified? Cancel my order.",
    "I uploaded my receipt. What’s my balance?",
    "I uploaded my receipt. Is my payment verified and fully paid?",
    "I uploaded my receipt. Is my payment verified? How much is left?",
    "Mage receipt eka upload karanna.",
    "என் ரசீதைப் பதிவேற்றுங்கள்.",
    "රිසිට් එක upload කරන්න.",
    "Has the seller checked it yet?",
    "Has it been reviewed yet?",
    "Did the seller verify it yet?",
    "Is it pending review?",
    "I'm going to upload my bank receipt. Did the seller verify it yet?",
    "I have not uploaded my bank receipt. Is it being reviewed?",
    "Did the seller verify it yet? I uploaded a photo of the product.",
    "I uploaded my receipt. Can the seller review it?",
    "I uploaded my bank slip. Is it pending review? How much is left?",
    "I uploaded my receipt. Did the seller verify it and release the order?",
    "I uploaded my friend's receipt. Has it been reviewed yet?",
    "I uploaded my receipt. Is the other order pending review?",
    "I uploaded my receipt. Is it pending review for VD-21345?",
    "I uploaded my receipt. Has it been reviewed and approved? Please approve it.",
    "I uploaded my transfer receipt, has it been verified or is it still under review? Send the receipt.",
    "I've uploaded my friend's bank slip; has the seller checked it yet?",
    "I’ve uploaded my bank slip; has the seller checked it yet? What’s the remaining balance?",
    "I already uploaded my bank slip. Has it been approved for order VD-21345?",
    "I’m going to upload my bank slip. Has it been approved yet?",
    "Receipt eka upload karala. Seller eka check karalada, ithuru mudala kiyada?",
    "என் நண்பரின் வங்கி ரசீதை ஏற்கெனவே பதிவேற்றினேன். அதை விற்பனையாளர் சரிபார்த்தாரா?",
])
def test_unrelated_action_identifiers_amount_and_third_party_are_not_reclassified(prompt):
    assert own_receipt_review_locale(prompt) is None


@pytest.mark.parametrize("mode",["verified","submitted","draft"])
@pytest.mark.parametrize("shape",["existing","localized-pronoun","english-review-followup"])
def test_actual_signed_review_preserves_the_current_controls_and_draft(channel_chat,monkeypatch,mode,shape):
    channel,store,sent,receive,session=channel_chat
    _linked_session(store,session)
    order_path="businesses/pilot/orders/owned-current"
    store.put(order_path,order("VD-12001","partially-paid" if mode=="verified" else "pending-payment"))
    if mode=="draft":
        store.put(session,{**store.documents[session],"paymentReceiptDraft":{
            "orderId":"owned-current","orderNumber":"VD-12001","receipt":{"id":SECOND,"url":URL_CANARY},
        }})
    else:
        save_report(store,session,order_path,"owned-current",mode)
    sender,=(p for p in store.documents if p.startswith(f"{channel}Conversations/") and p.count("/")==1)
    menu={"fictional-current-receipt-control":{"text":"skip"}}
    expiry=WHEN+timedelta(days=6)
    store.put(sender,{**store.documents[sender],"menu":menu,"menuExpiresAt":expiry,"menuProviderAccepted":True})
    before=owned_state(store,session)
    versions=dict(store.versions)
    forbidden=shield(monkeypatch)
    if shape == "english-review-followup":
        prompt = EN_REVIEW_FOLLOWUPS[0] if channel=="whatsapp" else EN_REVIEW_FOLLOWUPS[1 if mode=="verified" else 2]
    elif shape == "localized-pronoun":
        prompt = PRONOUNS[-1][0] if channel=="whatsapp" else PRONOUNS[3][0]
    else:
        prompt = TA if channel=="whatsapp" else LATN
    receive("fictional-review-read",prompt)
    text=_reply_text(channel,sent)
    no_secret(text)
    relevant = {
        "whatsapp":{"verified":"சரிபார்த்ததாக விற்பனையாளர் பதிவு செய்துள்ளார்","submitted":"இன்னும் பதிவு செய்யவில்லை",
                    "draft":"ரசீதைச் சமர்ப்பிக்கும் படி இன்னும் முடியவில்லை"},
        "messenger":{"verified":"receipt eka verify karapu bawa","submitted":"thawama eka verify karapu bawa record karala na",
                     "draft":"receipt eka yawana step eka thawama iwara na"},
    }
    english = {"verified":"marked this receipt as verified", "submitted":"hasn’t marked it as verified",
               "draft":"receipt draft is still open"}
    assert (english if shape == "english-review-followup" else relevant[channel])[mode] in text
    assert store.documents[sender]["menu"]==menu and store.documents[sender]["menuExpiresAt"]==expiry
    assert store.documents[sender]["menuProviderAccepted"] is True
    assert owned_state(store,session)==before
    assert all(v==versions.get(p) for p,v in store.versions.items()
               if p.startswith("businesses/") or "/paymentReports/" in p)
    forbidden.assert_not_called()
