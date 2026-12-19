"""Simple return-window facts localize offline; unparsed rules stay seller quotes."""
from copy import deepcopy

import pytest

from app.services import public_chat_service as service
from app.services.return_policy_reply import return_policy_text, return_window_fact
from test_chat_conversation import chat
from test_storefront_policy_routing import no_provider_or_courier, policy_store
from test_listing_question_clarification import shortlist


@pytest.mark.parametrize(("question", "language", "expected"), [
    ("Nila Lamp pack eka open nokara return karanna dawas keeyak thiyenawda?",
     "si", "Pack eka open nokara thiyenawanam, 14 days athulatha return karanna puluwan."),
    ("Pack එක විවෘත කරලා නැත්නම් ආපහු දෙන්න දවස් කීයක් තියෙනවද?",
     "si", "පැකට් එක විවෘත කරලා නැත්නම්, දවස් 14ක් ඇතුළත ආපහු දෙන්න පුළුවන්."),
    ("பொதியைத் திறக்காமல் எத்தனை நாட்களுக்குள் திருப்பித் தரலாம்?",
     "ta", "பொதியைத் திறக்கவில்லை என்றால், 14 நாட்களுக்குள் திருப்பித் தரலாம்."),
    ("Nila Lamp unopened thiyeddi return period eka monawada?",
     "si", "Pack eka open nokara thiyenawanam, 14 days athulatha return karanna puluwan."),
    ("What is the return policy? Reply in Singlish.",
     "si", "Pack eka open nokara thiyenawanam, 14 days athulatha return karanna puluwan."),
    ("What is the return policy?", "en", "Unopened returns within 14 days."),
])
def test_simple_stored_window_is_localized_offline_at_the_website_endpoint(
    policy_store, monkeypatch, question, language, expected,
):
    ask, chat, _, terms = policy_store
    terms["returns"] = "Unopened returns within 14 days."
    no_provider_or_courier(monkeypatch)
    result = ask(question)
    assert result["action"] == "conversation" and result["state"] == "browsing"
    assert result["message"] == expected and result["language"] == language
    assert not {"cart", "cartSummary", "customerDraft"} & result.keys()
    assert not chat.cart and not chat.session.get("orderId")


@pytest.mark.parametrize(("question", "expected"), [
    ("What is the return policy? Reply in Singlish.",
     "Item eka use karala nathnam saha original box eka saha original receipt eka thiyenawanam, "
     "item eka labuna dawase idan 7 days athulatha return karanna puluwan."),
    ("What is the return policy? Reply in Sinhala.",
     "භාවිතා කරලා නැත්නම් සහ මුල් පෙට්ටියත් මුල් බිල්පතත් තියෙනවා නම්, "
     "භාණ්ඩය ලැබුණු දවසේ ඉඳන් දවස් 7ක් ඇතුළත ආපහු දෙන්න පුළුවන්."),
    ("What is the return policy? Reply in Tamil.",
     "பொருளைப் பயன்படுத்தவில்லை என்றால் மேலும் அசல் பெட்டியும் அசல் ரசீதும் இருந்தால், "
     "பொருள் கிடைத்த நாளிலிருந்து 7 நாட்களுக்குள் திருப்பித் தரலாம்."),
])
def test_every_recognized_pack_receipt_and_date_condition_survives(
    policy_store, monkeypatch, question, expected,
):
    ask, _, _, terms = policy_store
    terms["returns"] = "Unused items in the original box with the original receipt may be returned within 7 days of delivery."
    no_provider_or_courier(monkeypatch)
    assert ask(question)["message"] == expected


@pytest.mark.parametrize("source", [
    "Unopened returns within 14 business days.",
    "Unopened returns within 14 days. Sale items are excluded.",
    "Unopened returns within 14 days\nA LKR 400 restocking fee applies.",
    "Unopened items may be returned within 14 days except customised items.",
    "Unopened or unused items may be returned within 14 days.",
    "Unopened returns within 1 day of pickup.",
    "Unopened returns within 14 days subject to inspection.",
    "Unused returns within 14 days.",
    "Full refund only after bank approval.",
])
def test_unrecognized_terms_stay_a_verbatim_seller_quote(policy_store, monkeypatch, source):
    ask, _, _, terms = policy_store
    terms["returns"] = source
    no_provider_or_courier(monkeypatch)
    assert return_window_fact(source) is None
    result = ask("What is the return policy? Reply in Singlish.")
    assert result["message"] == "Shop eke dala thiyena return policy eka:\n\n" + source


@pytest.mark.parametrize(("locale", "must_include", "must_not_include"), [
    ("si-Latn", ("open karalath", "use karalath", "original packaging", "purchase proof", "gaththa", "1 day"),
     ("receipt", "original box", "labuna")),
    ("si", ("විවෘත", "භාවිතා", "මුල් ඇසුරුම", "සාක්ෂිය", "මිලදී ගත්", "1ක්"),
     ("බිල්පත", "පෙට්ටිය", "ලැබුණු")),
    ("ta", ("திறக்காமலும்", "பயன்படுத்தாமலும்", "அசல் பொதியும்", "சான்றும்", "வாங்கிய", "1 நாளுக்குள்"),
     ("ரசீது", "அசல் பெட்டி", "கிடைத்த")),
])
def test_multiple_exact_facts_preserve_distinctions(locale, must_include, must_not_include):
    source = "Unopened and unused items in the original packaging with proof of purchase can be returned within 1 day after purchase."
    result = return_policy_text(source, locale)
    assert all(value in result for value in must_include)
    assert all(value not in result for value in must_not_include)


def test_checkout_stays_in_existing_payment_state(policy_store):
    ask, chat, _, terms = policy_store
    terms["returns"] = "Unopened returns within 14 days."
    cart = [{"variantId": "v-buds", "quantity": 1}]
    draft = {"deliveryQuestion": "time", "address": {"district": "Colombo"}}
    chat.session.update(state="choosing-payment", cart=deepcopy(cart), customerDraft=deepcopy(draft))
    reply = ask("What is the return policy?", cart=cart)
    assert reply["state"] == "choosing-payment" and chat.session["state"] == "choosing-payment"
    assert "Unopened returns within 14 days." in reply["message"]
    assert chat.cart == cart and chat.session["customerDraft"] == draft
    assert not chat.session.get("orderId")
