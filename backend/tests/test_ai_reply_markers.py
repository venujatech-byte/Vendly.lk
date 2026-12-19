"""Exercise the reserved reply-status boundary with synthetic provider outputs."""

import json
from unittest.mock import Mock, patch

import pytest

from app.services import ai_service, public_chat_service, whatsapp_service
from scripts.replay_lk_storefront import Replay
from test_browsing_handoff_consent import _delivered_text
from test_whatsapp_pilot import messenger_event, pilot, webhook  # noqa: F401 (shared offline fixture)


PRODUCT = {
    "id": "indigo-case",
    "name": "Indigo Case",
    "categoryName": "Covers",
    "description": "The case has a matte finish.",
    "sellingPriceMinor": 180000,
    "availableStock": 3,
    "variants": [{"id": "indigo-case-v", "sellingPriceMinor": 180000, "availableStock": 3}],
}
QUESTION = "Is the Indigo Case smooth to the touch?"
SAVED_POLICY = "Closed Sundays. The seller may hold stock for collection only after confirming the request."


def product_result(answer, *, evidence=None, missing=False):
    return json.dumps({
        "answer": answer,
        "evidence": [PRODUCT["description"]] if evidence is None else evidence,
        "missing": missing,
        "productId": PRODUCT["id"],
    })


@pytest.mark.parametrize("marker", ["[ANSWERED]", "[NO_DATA]"])
@pytest.mark.parametrize("missing", [False, True])
def test_product_status_comes_from_checked_boolean_not_provider_body(monkeypatch, marker, missing):
    answer = PRODUCT["description"]
    provider = Mock(return_value=product_result(f"{answer} {marker}", missing=missing))
    monkeypatch.setattr(ai_service, "request_ai_text", provider)

    assert ai_service.generate_product_answer(QUESTION, PRODUCT) is None

    provider.return_value = product_result(answer, missing=missing)
    expected = "[NO_DATA]" if missing else "[ANSWERED]"
    assert ai_service.generate_product_answer(QUESTION, PRODUCT) == f"{answer} {expected}"


def test_recommendation_checks_body_but_leaves_verbatim_seller_citation_available(monkeypatch):
    description = "The matte case includes an instruction card labelled [ANSWERED]."
    item = {**PRODUCT, "description": description}
    reason = "It includes an instruction card."
    provider = Mock(return_value=product_result(f"{reason} [NO_DATA]", evidence=[description]))
    monkeypatch.setattr(ai_service, "request_ai_text", provider)

    assert ai_service.generate_catalogue_answer(QUESTION, [item], recommend=True) is None

    provider.return_value = product_result(reason, evidence=[description])
    result = ai_service.generate_catalogue_answer(QUESTION, [item], recommend=True)
    assert result.ids == (PRODUCT["id"],)
    assert result.reason == f"{reason} [ANSWERED]"


@pytest.mark.parametrize("body", [
    "Only a matte finish is listed. [ANSWERED]",
    "More details are not listed.\n[NO_DATA]\n",
    "Our opening hours are listed separately.",
    "[NO_DATA]",
])
@pytest.mark.parametrize("with_products", [False, True])
def test_legacy_catalogue_text_keeps_single_terminal_or_absent_footer(monkeypatch, body, with_products):
    monkeypatch.setattr(ai_service, "request_ai_text", Mock(return_value=body))
    products = [PRODUCT] if with_products else []

    assert ai_service.generate_catalogue_answer("Is there a collection policy?", products, "en", SAVED_POLICY) == body


@pytest.mark.parametrize("body", [
    "[ANSWERED]",
    "Listed. [ANSWERED] [ANSWERED]",
    "Listed. [ANSWERED] [NO_DATA]",
    "Listed. [NO_DATA] [ANSWERED]",
    "[ANSWERED] Some details are not listed.",
    "The case [NO_DATA] has a matte finish.",
    "It is listed.[ANSWERED]",
    "The case is matte. [ANSWERED] Pickup is available.",
])
@pytest.mark.parametrize("with_products", [False, True])
def test_legacy_catalogue_text_rejects_body_status_or_conflicting_footer(monkeypatch, body, with_products):
    monkeypatch.setattr(ai_service, "request_ai_text", Mock(return_value=body))
    products = [PRODUCT] if with_products else []

    assert ai_service.generate_catalogue_answer("Is there a collection policy?", products, "en", SAVED_POLICY) is None


def test_catalogue_still_accepts_valid_in_scope_selection(monkeypatch):
    monkeypatch.setattr(ai_service, "request_ai_text", Mock(return_value=json.dumps({"productIds": [PRODUCT["id"]]})))

    result = ai_service.generate_catalogue_answer("Which covers are available?", [PRODUCT])
    assert result.ids == (PRODUCT["id"],)
    assert result.reason == ""


@pytest.mark.parametrize("marker", ["[ANSWERED]", "[NO_DATA]"])
@pytest.mark.parametrize("reader", ["general", "comparison"])
def test_general_and_comparison_are_plain_text_readers(monkeypatch, marker, reader):
    if reader == "general":
        good_body = "Matte is a finish without a shine."

        def generate():
            return ai_service.generate_general_answer("What does matte mean?", "en")
    else:
        good_body = "| Feature | Indigo Case | Cedar Case |\n| --- | --- | --- |\n| Finish | Matte | Gloss |"

        def generate():
            second = {**PRODUCT, "id": "cedar-case", "name": "Cedar Case", "description": "Gloss finish."}
            return ai_service.generate_comparison_answer([PRODUCT, second])

    provider = Mock(return_value=f"{good_body} {marker}")
    monkeypatch.setattr(ai_service, "request_ai_text", provider)
    assert generate() is None

    provider.return_value = good_body
    assert generate() == good_body


@pytest.mark.parametrize("marker", ["[ANSWERED]", "[NO_DATA]"])
def test_stale_and_new_invalid_translations_are_not_reused_or_cached(monkeypatch, marker):
    original = "The case has a matte finish."
    tamil = "கேஸில் மேட் ஃபினிஷ் உள்ளது."
    key = ("ta", original)
    cache = {key: f"{marker} {tamil}"}
    monkeypatch.setattr(ai_service, "_TRANSLATION_CACHE", cache)
    provider = Mock(side_effect=[f"{tamil} {marker}", tamil])
    monkeypatch.setattr(ai_service, "request_ai_text", provider)

    assert ai_service.translate_chat_message(original, "ta") == original
    assert key not in cache
    assert ai_service.translate_chat_message(original, "ta") == tamil
    assert ai_service.translate_chat_message(original, "ta") == tamil
    assert provider.call_count == 2


def test_final_checked_product_body_cannot_gain_a_marker_after_translation(monkeypatch):
    english = PRODUCT["description"]
    tamil = "கேஸில் மேட் ஃபினிஷ் உள்ளது."
    monkeypatch.setattr(ai_service, "request_ai_text", Mock(return_value=product_result(english)))
    translation = Mock(side_effect=[f"{tamil} [ANSWERED]", tamil])
    monkeypatch.setattr(ai_service, "translate_chat_message", translation)
    question = "இந்த கேஸில் மேட் ஃபினிஷ் இருக்கிறதா?"

    assert ai_service.generate_product_answer(question, PRODUCT, "ta") is None
    assert ai_service.generate_product_answer(question, PRODUCT, "ta") == f"{tamil} [ANSWERED]"


def policy_provider(prompt, **_kwargs):
    if "Classify one message from a customer shopping" in prompt:
        return json.dumps({"intent": "policy_question", "policyTopic": "openingHours", "language": "en"})
    if "STORE POLICIES, in the seller" in prompt:
        return "The shop is open on Sundays. [ANSWERED] [NO_DATA]"
    return None


def test_website_uses_saved_conditional_policy_if_provider_footer_is_invalid():
    case = {
        "id": "policy-fallback", "locale": "en", "intent": "policy", "fixture": "policy",
        "question": "Are you open on Sundays?", "expect": {"outcome": "supported", "facts": [], "mutation": "none"},
    }
    fixture = {"business": {"name": "Fixture Shop", "storefrontPolicyAnswers": {"openingHours": SAVED_POLICY}},
               "products": []}
    with Replay() as replay, patch.object(ai_service, "request_ai_text", side_effect=policy_provider), \
            patch.object(public_chat_service, "notify_seller_attention") as notify:
        result = replay.case(case, fixture)
        assert result["http"] == 200, result
        assert result["reply"] == SAVED_POLICY
        assert result["readOnlyWorkflow"] == "stayed_read_only"
        assert not result.get("nonChatWrites")
        notify.assert_not_called()
        assert replay.network_attempts == 0


@pytest.mark.parametrize("channel", ["whatsapp", "messenger"])
def test_signed_meta_reply_keeps_saved_policy_not_an_invalid_provider_footer(pilot, monkeypatch, channel):
    app, _, transport = pilot
    monkeypatch.setattr(public_chat_service, "session_catalog", lambda *_: {
        "business": {"name": "Fixture Shop", "storefrontPolicyAnswers": {"openingHours": SAVED_POLICY}}, "products": [],
    })
    monkeypatch.setattr(public_chat_service, "sync_ai_failure_notification", Mock())
    monkeypatch.setattr(ai_service, "request_ai_text", policy_provider)
    notify = Mock()
    monkeypatch.setattr(public_chat_service, "notify_seller_attention", notify)
    monkeypatch.setattr(whatsapp_service, "notify_seller_attention", notify)
    client = app.test_client()
    if channel == "whatsapp":
        assert webhook(client, message_id="marker-language", text="English").status_code == 200
        result = webhook(client, message_id="marker-policy", text="Are you open on Sundays?")
    else:
        assert messenger_event(client, monkeypatch, "marker-language", {"text": "English"}).status_code == 200
        result = messenger_event(client, monkeypatch, "marker-policy", {"text": "Are you open on Sundays?"})

    assert result.status_code == 200
    assert _delivered_text(transport, channel) == SAVED_POLICY
    notify.assert_not_called()
