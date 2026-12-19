"""Answer ordinary payment enquiries from seller-controlled facts, not guesses."""
import re

import pytest

from app.services import public_chat_service as service
from app.services.storefront_policies import is_payment_methods_question
from test_lk_storefront_transactions import CORPUS, chat, public_storefront


SCENARIOS = {"cod-location-scope", "cod-undisclosed", "payment-qr-versus-card"}
QUESTIONS = [(case, prompt) for case in CORPUS["scenarios"] if case["id"] in SCENARIOS
             for prompt in case["prompts"]]


@pytest.mark.parametrize("case,prompt", QUESTIONS,
                         ids=[f"{case['id']}-{prompt['style']}" for case, prompt in QUESTIONS])
def test_payment_policy_uses_exact_published_terms_or_says_unknown(public_storefront, monkeypatch, case, prompt):
    send, chat = public_storefront

    def no_catalogue_ai(*_args, **_kwargs):
        pytest.fail("An explicit policy enquiry does not need generated terms or intent")

    monkeypatch.setattr(service, "storefront_intent", no_catalogue_ai)
    monkeypatch.setattr(service, "generate_catalogue_answer", no_catalogue_ai)
    reply = send(case, prompt["text"])
    note = CORPUS["shops"][case["shop"]]["storefront"].get("policyAnswers", {}).get("paymentMethods")
    heading, *body = reply["message"].split("\n\n")
    if note:
        assert body == [note]
    else:
        assert not body
        assert "colombo" not in heading.casefold() and "available" not in heading.casefold()
    if prompt["style"] == "si":
        assert re.search(r"[\u0d80-\u0dff]", heading)
    elif prompt["style"] == "ta":
        assert re.search(r"[\u0b80-\u0bff]", heading)
    elif prompt["style"] == "si-Latn":
        assert "shop eken" in heading
    assert reply["action"] == "conversation"
    assert chat.cart == [] and not chat.session.get("orderId") and not chat.session.get("customerDraft")


@pytest.mark.parametrize("message", [
    "cash on delivery", "COD", "Will this camera accept a memory card?",
    "Can I do a bank transfer?", "Do I enter my order number to track the COD item?",
])
def test_checkout_choices_product_questions_and_other_intents_are_not_payment_policy(message):
    assert not is_payment_methods_question(message)


@pytest.mark.parametrize("prompt,language", [
    ("Is COD the same in Colombo and Jaffna, or do I need to prepay?", "en"),
    ("Colombo saha Jaffna dekema COD ekama da, kohenda prepay ona?", "si"),
    ("ජාෆ්නාට ඇණවුම එවන්න කලින් deposit ගෙවන්න ඕනද?", "si"),
    ("யாழ்ப்பாணத்துக்கு முன்பணம் தேவையா?", "ta"),
    ("Cedar Buds ganna issella advance deposit ekak aniwaryada, preorder ekata witharada?", "si"),
    ("Wela Commute order ekak danna kalin advance salli danna ona kiyala seller condition ekak thiyenawada?", "si"),
    ("Do I need to pay a deposit before ordering?", "en"),
])
def test_deposit_or_two_district_cod_enquiries_keep_the_sellers_actual_terms(public_storefront, prompt, language):
    send, chat = public_storefront
    case = next(case for case in CORPUS["scenarios"] if case["id"] == "cod-location-scope")
    reply = send(case, prompt)
    policy = CORPUS["shops"][case["shop"]]["storefront"]["policyAnswers"]["paymentMethods"]
    assert reply["action"] == "conversation" and reply["language"] == language
    assert reply["message"].endswith(policy)
    if "ekama" in prompt:
        assert reply["message"].startswith("Payment gana shop eken")
    assert not chat.session["customerDraft"] and not chat.cart and not chat.session.get("orderId")


def test_unpublished_prepayment_policy_is_not_a_cod_or_deposit_guarantee(public_storefront):
    send, chat = public_storefront
    case = next(case for case in CORPUS["scenarios"] if case["id"] == "cod-undisclosed")
    reply = send(case, "Do I need to pay a deposit before ordering?")
    assert "hasn’t listed" in reply["message"]
    assert "cash on delivery only" not in reply["message"].casefold()
    assert not chat.session["customerDraft"] and not chat.cart and not chat.session.get("orderId")
