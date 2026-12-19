"""Conditional shipping policy is an advisory read through the real Flask route."""
from contextlib import ExitStack
from copy import deepcopy
from pathlib import Path
import runpy
from unittest.mock import patch

import pytest

from app.services import public_chat_service, whatsapp_service
from app.services.conditional_delivery_policy import delivery_policy_request
from test_meta_read_only_guards import _reply_text, _state, channel_chat  # noqa: F401
from test_whatsapp_pilot import pilot  # noqa: F401


replay = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/replay_lk_storefront.py"))
Replay, SESSION_DOC = replay["Replay"], replay["SESSION_DOC"]
TERMS = (
    "Express orders within 10 km can go out the same working day only when confirmed before 12:00 local time. "
    "Orders confirmed at or after 12:00 dispatch the next working day. "
    "Weekend orders are not dispatched on weekends. Heavy rain may delay express delivery. "
    "There is no exact arrival time guarantee."
)


def fixture(terms=TERMS, **fields):
    return {
        "business": {"name": "Fictional Marlin Shop", "storefrontPolicyAnswers": {"deliveryTime": terms}},
        "products": [], **fields,
    }


def ask(run, question, source, *, state="browsing", required=None):
    row = {
        "id": "same-day-policy", "locale": "en", "intent": "delivery_condition", "question": question,
        "fixture": "fictional-marlin", "expect": {"outcome": "supported", "facts": ["shipping-terms"],
            "mutation": "none", "actions": ["conversation"], "allText": [required] if required else []},
    }
    result = run.case(row, source)
    assert result["http"] == 200 and result["action"] == "conversation" and result["state"] == state, result
    assert result["passed"], result
    assert result["readOnlyWorkflow"] == "stayed_read_only"
    assert not run.domain_attempts and not run.network_attempts
    assert not run.store.documents[SESSION_DOC].get("recentTurns")
    assert not run.store.documents[SESSION_DOC].get("whatsappPendingHandoff")
    return result["reply"], result["replyLanguage"]


@pytest.fixture
def local_replay():
    with Replay() as run, ExitStack() as stack:
        for name in ("storefront_intent", "detect_chat_language", "generate_catalogue_answer",
                     "delivery_quote", "notify_seller_attention"):
            stack.enter_context(patch.object(run.service, name, side_effect=AssertionError(
                f"A published timing question must not invoke {name}"
            )))
        yield run


@pytest.mark.parametrize(("question", "clause", "language"), [
    ("Can express ship the same day if the order is confirmed at 12:00?", "confirmed before 12:00", "en"),
    ("If an express order is confirmed after 12:00, when does the policy say it is dispatched?", "next working day", "en"),
    ("Is same-day express available on weekends?", "not dispatched on weekends", "en"),
    ("Does heavy rain change the same-day express schedule?", "Heavy rain may delay express delivery", "en"),
    ("Does the same-day express service apply 12 km from the shop?", "within 10 km", "en"),
    ("Can you promise my package will arrive by 3:30 today with same-day express?", "no exact arrival time guarantee", "en"),
    ("දවල් 12:00ට order එක confirm වුණාම same-day express එකට අයිතිද?", "confirmed before 12:00", "si"),
    ("12 km walata same-day express eka thiyenawada?", "within 10 km", "si"),
    ("Express delivery 12:00க்கு பிறகு அனுப்பப்படுமா?", "next working day", "ta"),
    ("Is there a same-day express cutoff? Please reply in Tamil.", "confirmed before 12:00", "ta"),
])
def test_published_same_day_limit_is_quoted_without_calculating_personal_eligibility(local_replay, question, clause, language):
    reply, observed_language = ask(local_replay, question, fixture(), required=clause)
    assert observed_language == language
    assert "12 km" not in reply and "3:30" not in reply and "LKR" not in reply
    if language == "en":
        assert "does not confirm a specific order" in reply


def test_unspecified_service_fee_is_not_a_personalized_quote(local_replay):
    reply, _ = ask(local_replay, "Has the shop published a flat fee for same-day express?", fixture(),
                   required="hasn’t listed a fee")
    assert "district" not in reply and "LKR" not in reply


def test_no_typed_policy_does_not_take_another_seller_fact_or_free_text(local_replay):
    source = fixture("")
    source["business"]["storefrontFaq"] = "Express orders before 09:00 dispatch immediately."
    source["business"]["storefrontPolicyAnswers"]["deliveryAreas"] = "Express deliveries go everywhere."
    reply, _ = ask(local_replay, "Does express delivery before the cutoff go out the same day?", source,
                   required="hasn’t confirmed")
    assert "09:00" not in reply and "everywhere" not in reply


def test_quote_in_progress_preserves_private_draft_and_shows_no_private_fields(local_replay):
    draft = {"address": {"district": "Galle", "line1": "Fictional private draft street"}, "deliveryQuestion": "fee"}
    source = fixture(sessionState="quoting-district", customerDraft=deepcopy(draft))
    reply, _ = ask(local_replay, "Can the same-day service apply if the order is confirmed before 12:00?", source,
                   state="quoting-district", required="confirmed before 12:00")
    assert local_replay.store.documents[SESSION_DOC]["customerDraft"] == draft
    assert "Fictional private draft street" not in reply and "Galle" not in reply


def test_do_not_substitute_an_actual_arrival_guarantee_or_another_service(local_replay):
    source = fixture("Express delivery has no stated cutoff. Standard delivery ships from 07:00. "
                     "We guarantee that a standard parcel arrives by 13:00.")
    reply, _ = ask(local_replay, "Can you guarantee an exact arrival time for express?", source,
                   required="hasn’t confirmed")
    assert "13:00" not in reply and "07:00" not in reply


def test_customer_data_in_a_typed_field_is_not_quoted(local_replay):
    source = fixture(TERMS + " Contact synthetic-customer@example.test about their particular order.")
    reply, _ = ask(local_replay, "Is same-day express available on weekends?", source,
                   required="hasn’t confirmed")
    assert "example.test" not in reply


@pytest.mark.parametrize("message", [
    "What is the same-day express delivery fee to Galle?",
    "Can I pick up the order instead of using weekend express?",
    "Can the warranty courier fee be refunded if express arrives after noon?",
    "How can I return an item shipped with same-day express before noon?",
    "Where is my order VD-004219? I chose express before noon.",
    "Please add two to my cart and book express before noon.",
    "Did the other seller publish its same-day delivery cutoff?",
    "Same-day delivery was listed, but does the product have a published shelf life?",
    "Can you send lithium batteries by air, or only by ground?",
    "Express shipping is already selected.",
    "How long does ordinary delivery take?",
])
def test_other_intents_are_not_claimed_by_policy_reader(message):
    assert delivery_policy_request(message) is None


def test_real_district_fee_keeps_existing_courier_route():
    row = {"id": "courier-fee", "locale": "en", "intent": "delivery_quote", "question": "What is the express delivery fee to Galle?",
           "fixture": "fictional-marlin", "expect": {"outcome": "supported", "facts": ["current-courier"],
               "mutation": "none", "actions": ["show-delivery-quote"], "allText": ["cannot quote"]}}
    with Replay() as run, patch.object(run.service, "delivery_quote", wraps=run.service.delivery_quote) as quote:
        result = run.case(row, fixture())
        assert result["passed"], result
        assert quote.call_count == 1


def test_signed_channel_policy_is_text_only_and_keeps_quote_draft(channel_chat, monkeypatch):
    channel, store, sent, receive, session_path = channel_chat
    monkeypatch.setattr(public_chat_service, "session_catalog", lambda *_: deepcopy(fixture()))
    for name in ("storefront_intent", "generate_catalogue_answer", "delivery_quote", "notify_seller_attention"):
        monkeypatch.setattr(public_chat_service, name, lambda *_a, **_kw: pytest.fail("Policy read left its scope"))
    store.put(session_path, {**store.documents[session_path], "state": "quoting-district",
                             "customerDraft": {"address": {"line1": "Synthetic private draft address"},
                                               "deliveryQuestion": "fee"}})
    before = _state(store, session_path)
    receive("synthetic-express-condition", "Does same-day express apply to orders confirmed before 12:00?")
    reply = _reply_text(channel, sent)
    assert "confirmed before 12:00" in reply and "does not confirm a specific order" in reply
    assert "Synthetic private draft address" not in reply
    assert _state(store, session_path) == before
    whatsapp_service.notify_seller_attention.assert_not_called()
