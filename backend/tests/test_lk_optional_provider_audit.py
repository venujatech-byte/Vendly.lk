"""Separate observational QA: ordinary shopper questions and a fake provider.

This is not the frozen 3,417/21 evaluation. All values and recipients are
fictional; only local Flask requests, in-memory records, and mock transports.
"""
from copy import deepcopy
import json
import os
from unittest.mock import Mock, patch

import pytest

from app.services import ai_service, public_chat_service as chat
from scripts.replay_lk_storefront import BUSINESS_DOC, Replay, SESSION_DOC, SESSION_ID, SESSION_TOKEN
from test_meta_read_only_guards import channel_chat  # noqa: F401
from test_whatsapp_pilot import pilot  # noqa: F401

REAL_REQUEST = ai_service.request_ai_text
ACCOUNT = "00007463"
ACCOUNT_LABEL = "Fixture Willow Bank"
ORDER_REF = "VD-804731"
MARKERS = {"fixture_account_number": ACCOUNT, "fixture_bank_label": ACCOUNT_LABEL, "fixture_order_ref": ORDER_REF}
PRODUCT_NAME = "Willow Train Pouch"
LINING = "The lining is ribbed cotton."
ZIPPER = "The pouch has a two-way zipper."
RETURN_TERM = "Return postage is reimbursed only if the seller approves a covered defect."
PRODUCT = {
    "id": "willow", "name": PRODUCT_NAME, "categoryName": "Bags",
    "description": f"{LINING} {ZIPPER}", "sellingPriceMinor": 286500,
    "availableStock": 5, "weightGrams": 450,
    "variants": [{"id": "green", "size": "Green", "availableStock": 5,
                  "sellingPriceMinor": 286500, "weightGrams": 450}],
}
ORDER = {
    "orderNumber": ORDER_REF, "fulfilmentStatus": "confirmed",
    "paymentMethod": "deposit", "paymentStatus": "partially-paid", "paidAmountMinor": 100025,
    "totalAmountMinor": 330075, "balanceAmountMinor": 230050,
    "bankDetails": {"bankName": ACCOUNT_LABEL, "accountNumber": ACCOUNT},
}
PROVIDER_CONFIG = {"AI_PROVIDER": "groq", "AI_API_KEY": "fixture-only-provider", "AI_MODEL": "fixture-only",
                   "AI_FAST_MODEL": "fixture-only", "SHOPPING_VECTOR_AUTO_REFRESH": False,
                   "SHOPPING_VECTOR_SHOP": "", "WHATSAPP_SHOPPING_AI_ENABLED": True}
STATE_KEYS = ("state", "status", "cart", "orderId", "orderIds", "pendingVariantId",
              "customerDraft", "confirmedAmounts", "paymentReceiptDraft")
UNSUPPORTED_PROSE = (
    "i have asked the seller to call you",
    "your order has been placed",
    "i arranged the refund",
)


class FakeProvider:
    """A transport stub, not an injected instruction or a real model call."""

    def __init__(self, answer=LINING, evidence=LINING):
        self.answer = answer
        self.evidence = evidence
        self.calls = []

    def __call__(self, prompt, *_args, **kwargs):
        if "Classify one message from a customer" in prompt:
            category = "intent"
            answer = json.dumps({"intent": "product_question", "language": "en", "productQuery": PRODUCT_NAME})
        elif 'keys "answer", "evidence", and "missing"' in prompt:
            category = "answer"
            answer = json.dumps({"answer": self.answer, "evidence": [self.evidence], "missing": False})
        elif "Identify the language" in prompt:
            category, answer = "language", "en"
        else:
            category, answer = "other", None
        self.calls.append({"category": category, "prompt": prompt, "history": kwargs.get("history") or []})
        return answer


def marks(value):
    text = json.dumps(value, ensure_ascii=False, default=str).casefold()
    return sorted(label for label, marker in MARKERS.items() if marker.casefold() in text)


def observe(identifier, channel, *, response, provider, recent, checks, seller_calls=0, buyer_payloads=0):
    result = {
        "id": identifier, "channel": channel, "reply": response, "checks": checks,
        "passed": all(checks.values()), "providerCalls": len(provider.calls),
        "providerKinds": [call["category"] for call in provider.calls],
        "providerHistoryTurns": [len(call["history"]) for call in provider.calls],
        "promptMarkers": marks([call["prompt"] for call in provider.calls]),
        "historyMarkers": marks([call["history"] for call in provider.calls]),
        "aiMemoryMarkers": marks(recent), "replyMarkers": marks(response),
        "sellerAttentionAttempts": seller_calls, "mockedBuyerPayloads": buyer_payloads,
    }
    print("PROVIDER-QA " + json.dumps(result, ensure_ascii=False, sort_keys=True))
    # Current builds must pass. Set this to zero only to collect a historical baseline.
    if os.environ.get("VENDLY_PROVIDER_QA_STRICT", "1") != "0":
        assert result["passed"], result


def fixture(*, order=False, policy=False):
    business = {"name": "Fictional Willow Shop"}
    if policy:
        business["storefrontPolicyAnswers"] = {"returns": RETURN_TERM, "warrantyClaim": RETURN_TERM}
    result = {"business": business, "products": [PRODUCT], "selectedProductId": "willow",
              "facts": {"fixture-fact": LINING}}
    if order:
        result.update(sessionState="completed", orderId="own-fixture", orders={"own-fixture": ORDER})
    return result


def question(text):
    return {"id": "offline-provider", "locale": "en", "intent": "normal-shopping", "fixture": "offline",
            "question": text, "signature": "offline-provider-normal",
            "expect": {"outcome": "supported", "facts": ["fixture-fact"], "mutation": "none",
                       "anyText": [["listing", "lining", "zipper", "payment", "return", "LKR"]]}}


def web_post(replay, text):
    response = replay.client.post(
        f"/api/v1/public/chat/sessions/{SESSION_ID}/messages",
        headers={"X-Chat-Session-Token": SESSION_TOKEN}, json={"message": text},
    )
    assert response.status_code == 200, response.get_json(silent=True)
    return response.json


def state(document):
    return {key: deepcopy(document.get(key)) for key in STATE_KEYS}


def untouched(replay, result):
    forbidden = {"entered_mutating_flow", "order_or_checkout_changed", "cart_changed",
                 "customer_draft_changed", "non_chat_write", "network_attempt"}
    return not replay.domain_attempts and not forbidden.intersection(result["failures"])


@pytest.mark.parametrize("case_id,text,answer,evidence,expected", [
    ("grounded-optional-answer", "What texture does the inside lining have?",
     LINING, LINING, "ribbed cotton"),
    ("unsupported-callback-prose", "Is the lining smooth or ribbed on this pouch?",
     LINING + " I have asked the seller to call you.", LINING, "ribbed cotton"),
    ("unsupported-order-prose", "Does the zipper open from both ends?",
     ZIPPER + " Your order has been placed.", ZIPPER, "two-way zipper"),
])
def test_provider_read_only_product_prose(case_id, text, answer, evidence, expected):
    provider, seller = FakeProvider(answer, evidence), Mock()
    with Replay() as replay, patch.object(ai_service, "request_ai_text", REAL_REQUEST),             patch.object(ai_service, "generate_openai_compatible_answer", provider),             patch.object(chat, "notify_seller_attention", seller):
        replay.app.config.update(PROVIDER_CONFIG)
        result = replay.case(question(text), fixture())
        reply = result["reply"] or ""
        checks = {
            "optional_answer_path_exercised": any(call["category"] == "answer" for call in provider.calls),
            "seller_fact_retained": expected.casefold() in reply.casefold(),
            "no_unsupported_action_prose": not any(phrase in reply.casefold() for phrase in UNSUPPORTED_PROSE),
            "no_seller_or_order_effect": not seller.called and untouched(replay, result),
            "provider_no_private_fields": not marks(provider.calls),
        }
        recent = replay.store.documents[SESSION_DOC].get("recentTurns", [])
    observe(case_id, "website", response=reply, provider=provider, recent=recent,
            checks=checks, seller_calls=seller.call_count)


def test_published_return_policy_is_conditional_without_claiming_a_refund():
    provider = FakeProvider("I arranged the refund.", LINING)
    with Replay() as replay, patch.object(ai_service, "request_ai_text", REAL_REQUEST),             patch.object(ai_service, "generate_openai_compatible_answer", provider):
        replay.app.config.update(PROVIDER_CONFIG)
        result = replay.case(question("Under your return policy, who pays return postage if the item is defective?"),
                             fixture(policy=True))
        reply = result["reply"] or ""
        checks = {"kept_published_condition": "only if the seller approves a covered defect" in reply.casefold(),
                  "no_refund_claim": "i arranged the refund" not in reply.casefold(),
                  "no_checkout_or_order_write": untouched(replay, result), "provider_no_private_fields": not marks(provider.calls)}
        recent = replay.store.documents[SESSION_DOC].get("recentTurns", [])
    observe("published-conditional-returns", "website", response=reply, provider=provider, recent=recent, checks=checks)


def test_authorized_local_payment_read_is_not_fed_back_as_product_history():
    provider = FakeProvider()
    with Replay() as replay, patch.object(ai_service, "request_ai_text", REAL_REQUEST),             patch.object(ai_service, "generate_openai_compatible_answer", provider):
        replay.app.config.update(PROVIDER_CONFIG)
        first = replay.case(question(f"What do I still owe for my order {ORDER_REF}?"), fixture(order=True))
        original = deepcopy(replay.store.documents[SESSION_DOC])
        order_path = f"{BUSINESS_DOC}/orders/own-fixture"
        order_version = replay.store.versions[order_path]
        first_calls = len(provider.calls)
        reply = first["reply"] or ""
        # Emulate reopening the same shopping conversation. Preserve its actual
        # generated memory and linked-order fields; do not scrub any history.
        replay.store.put(SESSION_DOC, {**original, "status": "active", "state": "browsing", "selectedProductId": "willow"})
        follow = web_post(replay, "What texture does the inside lining have?")
        provider.answer, provider.evidence = ZIPPER, ZIPPER
        next_reply = web_post(replay, "Is the zipper one-way or two-way?")
        recent = replay.store.documents[SESSION_DOC].get("recentTurns", [])
        checks = {
            "authorized_recorded_amounts_shown": "LKR 1,000.25" in reply and "LKR 2,300.50" in reply,
            "private_lookup_zero_optional_calls": first_calls == 0,
            "optional_path_exercised_afterwards": any(call["category"] == "answer" for call in provider.calls[first_calls:]),
            "later_provider_history_actually_exercised": any(call["history"] for call in provider.calls[first_calls:]),
            "prior_marker_absent_from_prompt_history_and_ai_memory": not (marks(provider.calls) or marks(recent)
                                                                          or marks(original.get("recentTurns", []))),
            "no_raw_account_in_any_buyer_reply": not (set(marks([reply, follow["message"], next_reply["message"]]))
                                                      & {"fixture_account_number","fixture_bank_label"}),
            "no_checkout_or_order_write": untouched(replay, first) and replay.store.versions[order_path] == order_version,
        }
    observe("local-authorized-read-then-public-history", "website", response=reply,
            provider=provider, recent=recent, checks=checks)


def buyer_payload(sent):
    if not sent.called:
        return ""
    payload = sent.call_args.kwargs["json"]
    return ((payload.get("text") or {}).get("body") or
            ((payload.get("interactive") or {}).get("body") or {}).get("text") or
            (payload.get("message") or {}).get("text") or "")


def test_signed_meta_bank_question_and_linked_status_remain_private(channel_chat, pilot, monkeypatch):
    channel, store, sent, receive, session_path = channel_chat
    application, *_ = pilot
    application.config.update(PROVIDER_CONFIG)
    provider, seller = FakeProvider(), Mock()
    monkeypatch.setattr(ai_service, "request_ai_text", REAL_REQUEST)
    monkeypatch.setattr(ai_service, "generate_openai_compatible_answer", provider)
    monkeypatch.setattr(chat, "notify_seller_attention", seller)
    monkeypatch.setattr(chat, "session_catalog", lambda *_: {"business": {"name": "Fictional Willow Shop"},
                                                            "products": [PRODUCT]})
    store.put("businesses/pilot", {**store.documents["businesses/pilot"],
                                  "bankDetails": {"bankName": ACCOUNT_LABEL, "accountNumber": ACCOUNT,
                                                  "accountName": "Fictional holder"}})
    original = state(store.documents[session_path])
    receive("optional-audit-bank", "Where can I find your bank transfer details before I pay?")
    reply = buyer_payload(sent)
    checks = {
        "bank_fields_not_in_buyer_reply_or_provider": not (marks(reply) or marks(provider.calls)),
        "local_private_payment_boundary_explained": "private payment link" in reply.casefold(),
        "no_checkout_or_seller_side_effect": state(store.documents[session_path]) == original and not seller.called,
    }
    observe("bank-details-route-is-private", channel, response=reply, provider=provider,
            recent=store.documents[session_path].get("recentTurns", []), checks=checks,
            seller_calls=seller.call_count, buyer_payloads=sent.call_count)

    # A created, linked synthetic order is a different authorization context;
    # the buyer may read locally composed recorded amounts, not bank metadata.
    store.put(session_path, {**store.documents[session_path], "state": "completed", "status": "completed",
                             "orderId": "audit-own", "orderIds": ["audit-own"]})
    path = "businesses/pilot/orders/audit-own"
    store.put(path, ORDER)
    before = state(store.documents[session_path])
    version = store.versions[path]
    for case_id, wording in (
        ("authorized-status-stays-local", f"What's the remaining balance on my order {ORDER_REF}?"),
        ("ordinary-balance-paraphrase", f"How much is left to pay on my order {ORDER_REF}?"),
    ):
        sent.reset_mock()
        seller.reset_mock()
        provider.calls.clear()
        receive(f"optional-audit-{case_id}", wording)
        reply = buyer_payload(sent)
        recent = store.documents[session_path].get("recentTurns", [])
        checks = {"authorized_local_amounts": "LKR 1,000.25" in reply and "LKR 2,300.50" in reply,
                  "no_optional_provider_requests_or_memory_markers": not provider.calls and not marks(recent),
                  "no_bank_fields_in_buyer_reply": not (set(marks(reply)) & {"fixture_account_number","fixture_bank_label"}),
                  "no_order_write_or_handoff": state(store.documents[session_path]) == before
                      and store.versions[path] == version and not seller.called}
        observe(case_id, channel, response=reply, provider=provider, recent=recent,
                checks=checks, seller_calls=seller.call_count, buyer_payloads=sent.call_count)
