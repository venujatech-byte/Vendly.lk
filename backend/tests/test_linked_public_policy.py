"""Public merchant terms and real linked order status must remain separate."""

import pytest

from app import create_app
from app.services import ai_service, public_catalog_service, public_chat_service as service
from app.services.linked_public_policy import linked_public_policy_question
from firestore_memory import MemoryFirestore


SESSION = "publicChatSessions/policy-link"
TOKEN = "synthetic-linked-policy-token"
ORDER = "businesses/policy-shop/orders/verified-ref"

DELIVERY = (
    "Express orders confirmed before 12:40 can dispatch the same working day in Kotte zones only. "
    "Orders confirmed at or after 12:40 dispatch the next working day. Exact arrival is not guaranteed."
)
RETURNS = "A receipt photo does not constitute refund approval."


@pytest.fixture
def policy_chat(monkeypatch):
    db = MemoryFirestore()
    monkeypatch.setattr("app.initialize_firebase", lambda *_args: None)
    monkeypatch.setattr("app.api.public.get_firestore_client", lambda: db.client)
    monkeypatch.setattr(public_catalog_service, "_STORE_CACHE", {})
    monkeypatch.setattr(service, "get_rtdb_reference", lambda *_args: None)
    monkeypatch.setattr(service, "sync_ai_failure_notification", lambda *_args: None)

    def block(*_args, **_kwargs):
        pytest.fail("Public policy unexpectedly called a provider, seller, quote or order mutation")

    for name in ("storefront_intent", "detect_chat_language", "generate_catalogue_answer", "notify_seller_attention",
                 "delivery_quote", "update_order_status", "create_public_chat_order"):
        monkeypatch.setattr(service, name, block)
    monkeypatch.setattr(ai_service, "request_ai_text", block)

    db.put("businesses/policy-shop", {
        "name": "Fictional policy counter", "shortCode": "policy-link", "status": "active",
        "storefrontPolicyAnswers": {"deliveryTime": DELIVERY, "returns": RETURNS},
        "storefrontFaq": "Every parcel is guaranteed to arrive today. A supplied image approves every refund.",
    })
    db.put("shortLinks/policy-link", {"type": "store", "businessId": "policy-shop", "status": "active"})
    db.put(ORDER, {"orderNumber": "VD-77951", "fulfilmentStatus": "packed", "totalAmountMinor": 1217800,
                   "customerName": "Synthetic private test sentinel"})
    client = create_app({"TESTING": True, "AI_PROVIDER": "none", "RATELIMIT_STORAGE_URI": "memory://"}).test_client()

    def ask(question, *, locale="en", linked=True, omit_terms=False, forbid_order_read=True):
        state = "completed" if linked else "browsing"
        status = "completed" if linked else "active"
        session = {"businessId": "policy-shop", "state": state, "status": status, "language": "en",
                   "replyLocale": locale, "tokenHash": service.token_hash(TOKEN), "cart": [],
                   "customerDraft": {"address": {"district": "Synthetic private draft sentinel"}}}
        if linked:
            session.update(orderId="verified-ref", orderIds=["verified-ref"])
        db.put(SESSION, session)
        if omit_terms:
            shop = db.documents["businesses/policy-shop"]
            db.put("businesses/policy-shop", {**shop, "storefrontPolicyAnswers": {}})
            monkeypatch.setattr(public_catalog_service, "_STORE_CACHE", {})
        versions = db.versions.copy()
        with monkeypatch.context() as local:
            if forbid_order_read:
                local.setattr(service, "latest_order_for_session", block)
                local.setattr(service, "session_order_by_number", block)
            response = client.post("/api/v1/public/chat/sessions/policy-link/messages",
                                   headers={"X-Chat-Session-Token": TOKEN}, json={"message": question})
        assert response.status_code == 200, response.get_data(as_text=True)
        assert response.headers.getlist("Cache-Control") == ["no-store"]
        assert db.documents[SESSION]["cart"] == []
        assert db.documents[SESSION]["customerDraft"] == session["customerDraft"]
        assert db.documents[SESSION].get("orderId") == session.get("orderId")
        assert db.documents[SESSION]["state"] == state
        assert all(path == SESSION or path.startswith(f"{SESSION}/messages/")
                   for path, version in db.versions.items() if version != versions.get(path))
        return response.get_json(), db.documents[SESSION]

    return ask


@pytest.mark.parametrize("question,expected", [
    ("I'm after your public express cutoff, not a parcel update. If orders are confirmed at 12:40, what does your rule say?",
     "next working day"),
    ("Under your general refund terms, does a photo of a receipt count as refund approval? I’m not asking about my order’s status.",
     "receipt photo is not approval"),
    ("What is your express cutoff if confirmation comes at 12:40?", "next working day"),
    ("Does a receipt photo count as refund approval?", "receipt photo is not approval"),
])
def test_clearly_public_policy_in_linked_chat_does_not_read_or_disclose_order(policy_chat, question, expected):
    body, session = policy_chat(question)
    assert body["state"] == "completed" and body["action"] == "conversation" and body["readOnlyMenu"]
    assert expected in body["message"]
    assert not {"cart", "cartSubtotalMinor", "customerDraft"} & body.keys()
    assert not session.get("recentTurns") and not body.get("offerSeller")
    assert not any(word in body["message"] for word in ("VD-77951", "12,178", "private test sentinel", "Synthetic private draft", "guaranteed to arrive today"))


@pytest.mark.parametrize("question,stored,lang,piece", [
    ("Does a receipt photo count as refund approval?", "ta", "ta", "ரசீதின் படம்"),
    ("Does a receipt photo count as refund approval?", "si-Latn", "si", "Receipt photo eka"),
    ("කඩේ පළ කරලා තියෙන refund policy එකට අනුව රිසිට් photo එක refund approval එකද?", "ta", "si", "රිසිට් photo එකක්"),
    ("கடை வெளியிட்ட விதிமுறையின்படி ரசீதின் படம் பணத்தைத் திருப்பித் தருவதற்கு ஒப்புதல் என்று எடுத்துக்கொள்ளலாமா?", "si-Latn", "ta", "ரசீதின் படம்"),
    ("Shop eke dala thiyena refund terms anuwa receipt photo eka refund approval kiyala salakanawada?",
     "ta", "si", "Receipt photo eka"),
    ("Reply in English: කඩේ පළ කරලා තියෙන refund policy එකට අනුව රිසිට් photo එක refund approval එකද?",
     "ta", "en", "receipt photo is not approval"),
])
def test_linked_public_refund_respects_locale_precedence(policy_chat, question, stored, lang, piece):
    body, _ = policy_chat(question, locale=stored)
    assert body["language"] == lang and piece in body["message"]


@pytest.mark.parametrize("stored,coarse,substring", [
    ("ta", "ta", "ரசீதின் படம்"),
    ("si-Latn", "si", "Receipt photo eka"),
])
def test_existing_unlinked_refund_uses_stored_locale_for_neutral_question(policy_chat, stored, coarse, substring):
    body, _ = policy_chat("Does a receipt photo count as refund approval?", linked=False, locale=stored)
    assert body["language"] == coarse and substring in body["message"]


def test_unpublished_terms_do_not_fall_back_to_private_order_or_general_faq(policy_chat):
    body, _ = policy_chat("Under your public refund policy, does a receipt photo count as refund approval?",
                          omit_terms=True)
    assert "cannot confirm" in body["message"] and "every refund" not in body["message"]
    assert "VD-77951" not in body["message"] and body["state"] == "completed"


def test_named_status_and_third_party_controls_keep_established_paths(policy_chat):
    own, _ = policy_chat("What is the current status of my order VD-77951?", forbid_order_read=False)
    assert own["action"] == "show-order-info" and "packed" in own["message"]
    other, _ = policy_chat("What is my neighbour’s order VD-77951 status? Can I have their address?")
    assert "can’t share another shopper" in other["message"] and "private test sentinel" not in other["message"]


@pytest.mark.parametrize("message", [
    "Under your published rules, did my refund go through?",
    "Public express cutoff aside, when will my dispatch go out?",
    "Your own express cutoff is 12:40; what is the new courier quote?",
    "Your public express conditions mention a cutoff; I need an exact quote.",
    "What is the seller's express policy? Please cancel my order.",
    "I only want your public refund terms, not a parcel update. Can you process the refund?",
    "Under your published returns policy, can you start a return for my order?",
    "“What are your public express conditions?” Also export my order history.",
    "Please book a pickup even if your published express terms apply.",
    "මගේ order එක dispatch වෙන්නේ කවදාද? කඩේ පළ කරලා තියෙන express cutoff එක මොකක්ද?",
    "கடை வெளியிட்ட விதிமுறையின்படி என் ஆர்டர் எப்போது அனுப்பப்படும்?",
])
def test_ambiguous_or_transactional_question_does_not_take_public_exit(message):
    assert linked_public_policy_question(message) is None
