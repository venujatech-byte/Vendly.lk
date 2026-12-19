"""Fresh fictional storefront cases for returns, warranty freight and delivery."""
from copy import deepcopy

import pytest

from app.services import public_chat_service as service
from app.services.storefront_policies import (
    is_sinhala_return_question, is_warranty_courier_refund_question,
    match_store_policy_question, warranty_courier_refund_evidence,
)
from test_chat_conversation import chat
from test_listing_question_clarification import shortlist


@pytest.fixture
def policy_store(shortlist, monkeypatch):
    ask, chat, products = shortlist
    terms = {
        "returns": "භාවිතා නොකළ සපත්තු මුල් පෙට්ටිය සහ බිල්පත එක්ක දින 6ක් ඇතුළත ආපසු දෙන්න පුළුවන්.",
        "warrantyClaim": (
            "Keep the receipt for inspection. The inspection courier charge can be reimbursed. "
            "However, only after the seller verifies a covered manufacturing defect. "
            "Exchanging the entire model is not guaranteed."
        ),
    }
    business = {"name": "Fictional Footwear Shop", "storefrontPolicyAnswers": terms}
    monkeypatch.setattr(service, "session_catalog", lambda *_: {"business": business, "products": products})
    return ask, chat, products, terms


def no_provider_or_courier(monkeypatch):
    def reject(*_args, **_kwargs):
        pytest.fail("A grounded warranty/return policy must not call AI or ask a courier")

    for name in ("storefront_intent", "detect_chat_language", "generate_catalogue_answer", "delivery_quote"):
        monkeypatch.setattr(service, name, reject)


@pytest.mark.parametrize("question", [
    "Runner Shoes use කරලා නැත්නම් මුල් පෙට්ටිය එක්ක ආපහු දෙන්න දවස් කීයක් තියෙනවද?",
    "මේ සපත්තු ආපසු දෙන්න පුළුවන්ද?",
    "Runner Shoes එක ආපහු භාර දෙන්න දින කියක්ද?",
    "Runner Shoes එක ආපහු භාරදෙන්න පුලුවන්ද",
])
def test_sinhala_returns_keep_all_seller_conditions(policy_store, monkeypatch, question):
    ask, chat, _, terms = policy_store
    no_provider_or_courier(monkeypatch)
    assert match_store_policy_question(question) == "returns"
    result = ask(question)
    assert result["action"] == "conversation" and result["state"] == "browsing"
    assert result["language"] == "si"
    assert result["message"] == "කඩේ පළ කරලා තියෙන return policy එක:\n\n" + terms["returns"]
    assert "දින 6ක්" in result["message"] and "බිල්පත" in result["message"]
    assert not {"cartSummary", "customerDraft"} & result.keys()
    assert not chat.cart and not chat.session.get("orderId")


def test_undisclosed_return_rule_does_not_infer_a_window(policy_store, monkeypatch):
    ask, _, _, terms = policy_store
    del terms["returns"]
    no_provider_or_courier(monkeypatch)
    result = ask("Runner Shoes එක භාවිතා කරලා නැත්නම් ආපහු දෙන්න දවස් කීයක්ද?")
    assert "සඳහන් වෙලා නැහැ" in result["message"] and not any(c.isdigit() for c in result["message"])
    assert result["state"] == "browsing"


@pytest.mark.parametrize("question", [
    "Does the shop refund the warranty inspection shipping charge, and when is it eligible?",
    "Courier charge eka return unne inspection ekata dunnama da, defect eka cover unama da?",
    "වගකීම් පරීක්ෂාවෙන් දෝෂය තහවුරු වුණාම කුරියර් ගාස්තුව ආපහු දෙනවද?",
])
def test_inspection_freight_keeps_the_sellers_condition_and_does_not_quote(policy_store, monkeypatch, question):
    ask, chat, _, _ = policy_store
    no_provider_or_courier(monkeypatch)
    assert is_warranty_courier_refund_question(question)
    assert not service.is_delivery_fee_question(question)
    result = ask(question)
    assert result["action"] == "conversation" and result["state"] == "browsing"
    assert result["message"] == (
        "The inspection courier charge can be reimbursed. "
        "However, only after the seller verifies a covered manufacturing defect."
    )
    assert not chat.cart and not chat.session.get("orderId")


def test_missing_warranty_freight_does_not_infer_from_an_unrelated_return_policy(policy_store, monkeypatch):
    ask, _, _, terms = policy_store
    terms["warrantyClaim"] = "The seller asks for a receipt and model code."
    terms["returns"] = "The delivery charge is refunded on returns during the first two days."
    no_provider_or_courier(monkeypatch)
    result = ask("Does the seller reimburse the warranty inspection courier fee?")
    assert "don’t see" in result["message"] and "refunded on returns" not in result["message"]
    assert result["action"] == "conversation"


def test_current_product_condition_precedes_general_warranty_note(policy_store, monkeypatch):
    ask, chat, products, _ = policy_store
    no_provider_or_courier(monkeypatch)
    products[1]["description"] += " The warranty inspection courier charge is not refundable for these shoes."
    result = ask("Does the Runner Shoes warranty reimburse the courier charge if a defect is found?")
    assert result["message"] == "The warranty inspection courier charge is not refundable for these shoes."
    assert not chat.cart


def test_explicit_freight_question_interrupts_no_existing_quote_or_basket(policy_store, monkeypatch):
    ask, chat, _, _ = policy_store
    no_provider_or_courier(monkeypatch)
    draft = {"address": {"district": "Galle"}, "deliveryQuestion": "time"}
    cart = [{"variantId": "v-xl", "quantity": 2}]
    chat.session.update(state="quoting-district", customerDraft=deepcopy(draft), cart=deepcopy(cart))
    result = ask("When is the warranty inspection courier fee to Colombo refunded?")
    assert result["state"] == "quoting-district" and result["action"] == "conversation"
    assert "covered manufacturing defect" in result["message"]
    assert chat.session["customerDraft"] == draft and chat.cart == cart
    assert not {"cart", "customerDraft"} & result.keys()


@pytest.mark.parametrize("question", [
    "මේක යවන්න දවස් කීයක් යනවද?",
    "මේක එවන්න දවස් කීයක් යනවද?",
    "ඩිලිවරි එකට දවස් කීයක් යනවද?",
])
def test_genuine_sinhala_delivery_timing_still_asks_where(policy_store, question):
    ask, chat, _, _ = policy_store
    assert service.is_delivery_time_question(question)
    result = ask(question)
    assert result["action"] == "collect-quote-district" and result["state"] == "quoting-district"
    assert chat.session["customerDraft"]["deliveryQuestion"] == "time"


@pytest.mark.parametrize("question", [
    "මම ආපහු message එකක් දැම්මේ නැත්නම් දවස් 15ක් ඇතුළත stock ආවොත් ස්වයංක්‍රීයව කියනවද?",
    "දවස් 4කට කලින් දාපු උත්තරේ ආපහු දෙන්න පුළුවන්ද?",
])
def test_unrelated_sinhala_text_does_not_open_a_delivery_or_return_flow(policy_store, question):
    ask, chat, _, terms = policy_store
    assert not service.is_delivery_time_question(question)
    assert not is_sinhala_return_question(question)
    result = ask(question)
    assert result["action"] != "collect-quote-district"
    assert result["state"] == "browsing" and result["message"] != terms["returns"]
    assert not chat.session.get("availabilityWatch") and not chat.session["customerDraft"]


@pytest.mark.parametrize("question", [
    "What is the courier fee to ship a warranty replacement?",
    "How much is the shipping cost for sending a warranty replacement?",
    "Warranty replacement එක යවන්න courier fee එක කීයද?",
])
def test_ordinary_delivery_fee_despite_warranty_phrase_keeps_its_route(policy_store, question):
    ask, _, _, _ = policy_store
    assert not is_warranty_courier_refund_question(question)
    assert service.is_delivery_fee_question(question)
    result = ask(question)
    assert result["action"] == "collect-quote-district" and result["state"] == "quoting-district"


def test_generic_return_shipping_terms_are_not_a_warranty_evidence_substitute():
    assert not is_warranty_courier_refund_question("Is postage eligible for reimbursement when I change my mind?")
    assert not warranty_courier_refund_evidence("Shipping cost is refunded on regular returns.")
    assert not warranty_courier_refund_evidence("Coverage includes defects. Shipping cost is LKR 400.")
