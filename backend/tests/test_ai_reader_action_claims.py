"""Provider prose cannot substitute its own claims for action proof."""

import json
from unittest.mock import Mock, patch

import pytest

from app.services import ai_service, public_chat_service, whatsapp_service
from app.services.shopper_reply_claims import has_unproven_action_claim
from scripts.replay_lk_storefront import Replay
from test_ai_reply_markers import PRODUCT, QUESTION, SAVED_POLICY, product_result
from test_browsing_handoff_consent import _delivered_text
from test_whatsapp_pilot import messenger_event, pilot, webhook  # noqa: F401 (shared offline fixture)


@pytest.mark.parametrize("claim", [
    "I’ve set one aside for you.",
    "We have reserved one for Sunday collection.",
    "**Yes, I just put it aside for you.**",
    "I confirmed your order.",
    "We’ve placed your order successfully.",
    "I’ve notified the seller.",
    "I sent your question to the shop owner.",
    "We forwarded the request to the merchant.",
    "I’ve verified your payment.",
    "We have marked your order as paid.",
    "The seller will contact you tomorrow.",
    "The owner will ring you tomorrow.",
    "We’ll get back to you soon.",
])
def test_grounded_product_quote_cannot_justify_current_action(monkeypatch, claim):
    response = product_result(f"{PRODUCT['description']} {claim}")
    monkeypatch.setattr(ai_service, "request_ai_text", Mock(return_value=response))

    assert has_unproven_action_claim(claim)
    assert ai_service.generate_product_answer(QUESTION, PRODUCT) is None


@pytest.mark.parametrize("legitimate", [
    "The seller may hold stock for collection after confirming a request.",
    "We reserve stock for collection only after payment.",
    "If a callback is requested, the seller will contact you.",
    "The seller will call you only after you request a callback.",
    "The seller will call you before dispatch if you agree to the change.",
    "The seller can contact you if you select this option.",
    "When will the seller call you?",
    "We have not taken your payment.",
    "Your previous order is marked paid.",
    "The seller explained: “A hold is temporary. We’ll call you.”",
    'The message example says: "We’ve placed your order."',
    "I confirmed your order includes the optional cable.",
    "I confirmed your order number against the receipt.",
    "We have verified the payment options listed on the page.",
])
def test_scope_does_not_block_conditional_policy_capability_or_history(monkeypatch, legitimate):
    monkeypatch.setattr(ai_service, "request_ai_text", Mock(return_value=f"{legitimate} [ANSWERED]"))

    assert not has_unproven_action_claim(legitimate)
    assert ai_service.generate_catalogue_answer("What does your policy say?", [], "en", legitimate) == (
        f"{legitimate} [ANSWERED]"
    )


@pytest.mark.parametrize("footer", ["[ANSWERED]", "[NO_DATA]"])
def test_catalogue_checks_body_without_its_valid_legacy_footer(monkeypatch, footer):
    monkeypatch.setattr(ai_service, "request_ai_text", Mock(return_value=f"I’ve reserved one {footer}"))

    assert ai_service.generate_catalogue_answer("What does your policy say?", [], "en", SAVED_POLICY) is None


def test_recommendation_uses_evidence_and_not_a_hold_promise(monkeypatch):
    reason = PRODUCT["description"]
    provider = Mock(return_value=product_result(f"{reason} I’ve held one for you."))
    monkeypatch.setattr(ai_service, "request_ai_text", provider)

    assert ai_service.generate_catalogue_answer(QUESTION, [PRODUCT], recommend=True) is None

    provider.return_value = product_result(reason)
    recommendation = ai_service.generate_catalogue_answer(QUESTION, [PRODUCT], recommend=True)
    assert recommendation.ids == (PRODUCT["id"],)
    assert recommendation.reason == f"{reason} [ANSWERED]"


def test_general_definition_suppresses_explicit_seller_callback(monkeypatch):
    definition = "Matte means not shiny."
    provider = Mock(return_value=f"{definition} The seller will contact you tomorrow.")
    monkeypatch.setattr(ai_service, "request_ai_text", provider)

    assert ai_service.generate_general_answer("What does matte mean?", "en") is None

    provider.return_value = definition
    assert ai_service.generate_general_answer("What does matte mean?", "en") == definition


def test_provider_comparison_falls_back_instead_of_rendering_action_inside_a_cell(monkeypatch):
    second = {**PRODUCT, "id": "cedar-case", "name": "Cedar Case", "description": "Gloss finish."}
    header = "| Spec | Indigo Case | Cedar Case |\n| --- | --- | --- |\n"
    provider = Mock(return_value=f"{header}| Collection | I’ve reserved one for you. | — |")
    monkeypatch.setattr(ai_service, "request_ai_text", provider)

    assert ai_service.generate_comparison_answer([PRODUCT, second]) is None

    valid = f"{header}| Finish | Matte | Gloss |"
    provider.return_value = valid
    assert ai_service.generate_comparison_answer([PRODUCT, second]) == valid


def test_standalone_translation_of_application_acknowledgement_is_not_a_reader(monkeypatch):
    # This mode may translate a real acknowledgement. A template already
    # chosen by the application must not be treated as a read-only answer.
    source = "Your question was sent to the seller. You can keep chatting here."
    romanized = "I’ve sent your question to the seller. Me chat eke continue karanna."
    assert has_unproven_action_claim(romanized)
    monkeypatch.setattr(ai_service, "_TRANSLATION_CACHE", {})
    monkeypatch.setattr(ai_service, "request_ai_text", Mock(return_value=romanized))

    assert ai_service.translate_chat_message(source, "si-Latn") == romanized


def _policy_provider(prompt, **_kwargs):
    if "Classify one message from a customer shopping" in prompt:
        return json.dumps({"intent": "policy_question", "policyTopic": "openingHours", "language": "en"})
    if "STORE POLICIES, in the seller" in prompt:
        return "We’re closed Sundays. The shop owner will call you back tomorrow. [ANSWERED]"
    return None


def _shop():
    return {"business": {"name": "Fixture Shop", "storefrontPolicyAnswers": {"openingHours": SAVED_POLICY}},
            "products": []}


def test_website_preserves_seller_policy_when_provider_adds_unqualified_callback():
    case = {
        "id": "policy-callback", "locale": "en", "intent": "policy", "fixture": "policy",
        "question": "Are you open on Sundays?", "expect": {"outcome": "supported", "facts": [], "mutation": "none"},
    }
    with Replay() as replay, patch.object(ai_service, "request_ai_text", side_effect=_policy_provider), \
            patch.object(public_chat_service, "notify_seller_attention") as notify:
        result = replay.case(case, _shop())
        assert result["http"] == 200, result
        assert result["reply"] == SAVED_POLICY
        assert result["readOnlyWorkflow"] == "stayed_read_only"
        assert not result.get("nonChatWrites")
        notify.assert_not_called()
        assert replay.network_attempts == 0


@pytest.mark.parametrize("channel", ["whatsapp", "messenger"])
def test_signed_channels_do_not_turn_seller_policy_into_a_promise(pilot, monkeypatch, channel):
    app, _, transport = pilot
    monkeypatch.setattr(public_chat_service, "session_catalog", lambda *_: _shop())
    monkeypatch.setattr(public_chat_service, "sync_ai_failure_notification", Mock())
    monkeypatch.setattr(ai_service, "request_ai_text", _policy_provider)
    notify = Mock()
    monkeypatch.setattr(public_chat_service, "notify_seller_attention", notify)
    monkeypatch.setattr(whatsapp_service, "notify_seller_attention", notify)
    client = app.test_client()
    if channel == "whatsapp":
        assert webhook(client, message_id="action-language", text="English").status_code == 200
        result = webhook(client, message_id="action-policy", text="Are you open on Sundays?")
    else:
        assert messenger_event(client, monkeypatch, "action-language", {"text": "English"}).status_code == 200
        result = messenger_event(client, monkeypatch, "action-policy", {"text": "Are you open on Sundays?"})

    assert result.status_code == 200
    assert _delivered_text(transport, channel) == SAVED_POLICY
    notify.assert_not_called()



@pytest.mark.parametrize("claim", ['"I have placed your order."', "“The seller will contact you tomorrow.”"])
def test_quotes_around_the_whole_provider_reply_are_not_attributed_policy(monkeypatch, claim):
    monkeypatch.setattr(ai_service, "request_ai_text", Mock(return_value=claim))
    assert ai_service.generate_general_answer("Can you explain this shop feature?", "en") is None
