"""Grounded public refund policy must not perform or report a transaction."""

import pytest

from app import create_app
from app.services import ai_service, public_catalog_service, public_chat_service as service
from app.services.refund_policy_reply import refund_policy_reply, refund_policy_topic
from firestore_memory import MemoryFirestore


TERMS = (
    "Refunds for card purchases are credited back to the same card if that was the original payment method. "
    "The outgoing shipping charge is reimbursed only after the shop has approved a wrong-item return. "
    "Promo vouchers cannot be refunded as cash. "
    "Cash refunds at the counter are issued only after the seller verifies the original cash payment. "
    "A photo of the receipt does not confirm approval of a refund. "
    "For reviewed returns of eligible items, only the verified item payment is refunded."
)

@pytest.fixture
def ask_refund(monkeypatch):
    db = MemoryFirestore()
    monkeypatch.setattr("app.initialize_firebase", lambda *_args: None)
    monkeypatch.setattr("app.api.public.get_firestore_client", lambda: db.client)
    monkeypatch.setattr(public_catalog_service, "_STORE_CACHE", {})
    monkeypatch.setattr(service, "get_rtdb_reference", lambda *_args: None)
    monkeypatch.setattr(service, "sync_ai_failure_notification", lambda *_args: None)

    def unexpected(*_args, **_kwargs):
        pytest.fail("A public refund policy reply attempted provider, courier, seller or purchase work")

    for name in ("storefront_intent", "detect_chat_language", "generate_catalogue_answer", "delivery_quote",
                 "notify_seller_attention", "create_public_chat_order", "create_customer"):
        monkeypatch.setattr(service, name, unexpected)
    monkeypatch.setattr(ai_service, "request_ai_text", unexpected)

    client = create_app({"TESTING": True, "AI_PROVIDER": "none", "RATELIMIT_STORAGE_URI": "memory://"}).test_client()

    def ask(seller, question, terms, *, draft=None, payload_cart=None):
        public_answers = {"returns": terms} if terms is not None else {}
        public_answers["warrantyClaim"] = "The courier fee for warranty inspection is reimbursed without approval."
        public_answers["paymentMethods"] = "The shop accepts card payments and bank transfer."
        db.put(f"businesses/{seller}", {
            "name": seller, "shortCode": f"{seller}-store", "status": "active",
            "storefrontPolicyAnswers": public_answers,
        })
        db.put(f"shortLinks/{seller}-store", {"type": "store", "businessId": seller, "status": "active"})
        path = f"publicChatSessions/{seller}"
        token = f"{seller}-token"
        db.put(path, {
            "businessId": seller, "status": "active", "state": "browsing", "language": "en",
            "tokenHash": service.token_hash(token), "cart": [], "customerDraft": draft or {},
        })
        previous = db.versions.copy()
        payload = {"message": question}
        if payload_cart is not None:
            payload["cart"] = payload_cart
        response = client.post(f"/api/v1/public/chat/sessions/{seller}/messages",
                               headers={"X-Chat-Session-Token": token}, json=payload)
        assert response.status_code == 200, response.get_data(as_text=True)
        assert response.headers.getlist("Cache-Control") == ["no-store"]
        body = response.get_json()
        assert body["action"] == "conversation" and body["state"] == "browsing"
        assert not (body.get("offerSeller") or body.get("product") or body.get("products"))
        assert not {"customerDraft", "cart", "cartSubtotalMinor"} & body.keys()
        current = db.documents[path]
        assert current["cart"] == [] and current["customerDraft"] == (draft or {})
        assert not (current.get("orderId") or current.get("recentTurns") or current.get("availabilityWatch"))
        assert all(name == path or name.startswith(f"{path}/messages/")
                   for name, version in db.versions.items() if version != previous.get(name))
        return body

    return ask


@pytest.mark.parametrize("qid,question,locale,required,unrelated", [
    ("freight-en", "Can the original shipping fee be refunded for a wrong item if the shop approves it?",
     "en", ("original delivery charge", "only if", "approve", "wrong-item"), "inspection"),
    ("card-si", "මුදල් ආපසු දෙන්නේ මුල් කාඩ් එකටද නැත්තම් වෙන කාඩ් එකකටද?",
     "si", ("මුලින්", "මුල් කාඩ්", "විතරයි"), "bank transfer"),
    ("cash-latn", "Counter eken cash refund ganna kalin proof eka check karanne nathuwa denawada?",
     "si", ("original cash purchase", "confirm karanna one"), "bank transfer"),
    ("card-ta", "பணத்தைத் திருப்பித் தரும்போது அசல் அட்டைக்கே அனுப்புவார்களா, வேறு அட்டைக்கு அனுப்பலாமா?",
     "ta", ("அசல் அட்டைக்கே", "வேறு அட்டைக்கு அல்ல"), "bank transfer"),
    ("promo-en", "Can the promotional voucher be refunded in cash?",
     "en", ("Promotional credit", "cannot be refunded as cash"), "shipping"),
    ("receipt-en", "Does a photo of my receipt count as refund approval?",
     "en", ("receipt photo is not approval",), "approved"),
    ("amount-si", "Return එක approve වුණොත් list price එක නෙවෙයි, මම ඇත්තටම ගෙවූ මුදලද ගන්නේ?",
     "si", ("භාණ්ඩය", "ගෙවූ", "තහවුරු කළ මුදල විතරයි"), "credit"),
])
def test_one_seller_clause_and_its_conditions_across_reply_registers(
    ask_refund, qid, question, locale, required, unrelated,
):
    answer = ask_refund(qid, question, TERMS)
    assert answer["language"] == locale
    assert all(part in answer["message"] for part in required)
    assert unrelated not in answer["message"] and "LKR" not in answer["message"]


def test_unpublished_destination_does_not_use_other_shop_or_other_policy(ask_refund):
    question = "Could a card refund go to another card or only to the original card?"
    other = ask_refund("other", question, TERMS)
    here = ask_refund("here", question, "Returns are available on unopened products.")
    assert "goes back to that original card" in other["message"]
    assert "cannot confirm" in here["message"] and "bank transfer" not in here["message"]
    assert "goes back" not in here["message"]


@pytest.mark.parametrize("appendix", [
    "Card refunds can also go to another card with approval.",
    "However, there are exceptions for online orders.",
    "Instead, the refund may go to the customer's bank.",
    "A seller may reject returns made with a different card.",
])
def test_conflicting_or_unparsed_conditions_are_not_omitted(ask_refund, appendix):
    statement = "Card refunds are sent to the original card, if that was the original tender."
    question = "If I get a refund, can it go to another card instead of the original card?"
    answer = ask_refund("cove", question, statement + " " + appendix)
    assert "cannot confirm" in answer["message"] and "goes back" not in answer["message"]


def test_published_split_timing_retains_units_and_approval_condition(ask_refund):
    question = "Is there a refund timeline if I paid split tender, part by card and part cash, or is timing unknown?"
    terms = "Split-tender refunds may take up to 8 business days after seller approval."
    body = ask_refund("pier", question, terms)
    assert terms in body["message"] and "guaranteed" not in body["message"]
    unknown = ask_refund("quay", question, TERMS)
    assert "cannot confirm" in unknown["message"] and "8 business days" not in unknown["message"]


def test_typed_advice_does_not_adopt_checkout_cart_or_draft(ask_refund):
    answer = ask_refund(
        "cliff", "Reply in Tamil: Could a promotional credit be refunded as cash?", TERMS,
        draft={"deliveryQuestion": "time", "address": {"district": "Kandy"}},
        payload_cart=[{"variantId": "shopper-untrusted-sku", "quantity": 5}],
    )
    assert answer["language"] == "ta" and "ரொக்கமாகத் திருப்பிப் பெற முடியாது" in answer["message"]


@pytest.mark.parametrize("question", [
    "What is the courier fee to send a warranty inspection return to Galle?",
    "Is the warranty inspection courier charge refunded if the defect is covered?",
    "Can I pay by another card during checkout?",
    "I paid by card. Am I eligible to ask for a damaged-item refund?",
    "How long does a refund to my original card take?",
    "How long does a counter cash refund take?",
    "Could you move my refund to another card?",
    "Please process my refund to another card.",
    "Has my refund been sent to the original card?",
    "Cancel my return request and refund my order.",
    "Can I get both a cash refund for promo credit and another card for the card refund?",
])
def test_read_only_typed_classifier_does_not_guess_an_order_action_or_other_facet(question):
    assert refund_policy_topic(question) is None


def test_plain_return_window_is_not_a_refund_detail():
    assert refund_policy_topic("How many days do I have to return an unopened item?") is None
    assert "cannot confirm" in refund_policy_reply("Unopened returns within 10 days.", "amount", "en")
