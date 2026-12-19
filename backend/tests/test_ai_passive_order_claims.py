"""Read-only provider text cannot stand in for an authenticated order event."""

import json
from unittest.mock import Mock, patch

import pytest

from app.services import ai_service, public_chat_service
from app.services.shopper_reply_claims import has_unproven_action_claim
from scripts.replay_lk_storefront import Replay, SESSION_DOC


_REAL_REQUEST = ai_service.request_ai_text
_ZIPPER = "The pouch has a two-way zipper."
_PRODUCT = {
    "id": "willow", "name": "Willow Train Pouch", "categoryName": "Bags",
    "description": f"The lining is ribbed cotton. {_ZIPPER}", "sellingPriceMinor": 286500,
    "availableStock": 5, "weightGrams": 450,
    "variants": [{"id": "green", "size": "Green", "availableStock": 5,
                  "sellingPriceMinor": 286500, "weightGrams": 450}],
}


@pytest.mark.parametrize("claim", [
    "Your order has been placed.",
    "The pouch has a two-way zipper. Your order has been placed.",
    "Your order has just been placed.",
    "This order is now confirmed.",
    "Your order is currently confirmed.",
    "Your order has been canceled!",
    "This order has been cancelled.",
    "Your order’s been placed.",
    "**This order is confirmed.**",
    "“Your order has been placed.”",
])
def test_reject_exact_current_passive_order_claim(claim):
    assert has_unproven_action_claim(claim)


@pytest.mark.parametrize("text", [
    "Has your order been placed?",
    "Your order has been placed?",
    "Your order has not been placed.",
    "Your order is awaiting confirmation.",
    "Your previous order has already been confirmed.",
    "Your order was placed yesterday.",
    "Your order has been placed last month.",
    "According to your receipt, your order is confirmed.",
    "Your order has been confirmed, according to the seller’s receipt.",
    "The example email reads, “Your order has been placed.”",
    "If your payment clears, your order is confirmed.",
    "Your order is confirmed only after the seller verifies the payment.",
    "After the seller verifies your payment:\nThis order is confirmed.",
    "If a restock is needed:\n\nYour order is cancelled.",
])
def test_keep_question_history_attribution_and_explicit_policy_conditions(text):
    assert not has_unproven_action_claim(text)


def _case(question, outcome="supported", **checks):
    return {
        "id": "offline-passive-shopper-claim", "locale": "en", "intent": "read-only", "fixture": "fixture-shop",
        "question": question, "expect": {"outcome": outcome, "facts": [], "mutation": "none", **checks},
    }


def _enable_mock_transport(app):
    app.config.update(AI_PROVIDER="groq", AI_API_KEY="synthetic-test-only", AI_MODEL="synthetic-test-only",
                      AI_FAST_MODEL="synthetic-test-only")


@pytest.mark.parametrize("draft", [_ZIPPER, f"{_ZIPPER} Your order has been placed."])
def test_public_product_reply_retains_zipper_fact_without_falsely_placing_order(draft):
    def reply_at_transport(prompt, *_args, **_kwargs):
        if "Classify one message from a customer shopping" in prompt:
            return json.dumps({"intent": "product_question", "language": "en", "productQuery": _PRODUCT["name"]})
        if 'keys "answer", "evidence", and "missing"' in prompt:
            return json.dumps({"answer": draft, "evidence": [_ZIPPER], "missing": False})
        if "Identify the language" in prompt:
            return "en"
        return None

    transport = Mock(side_effect=reply_at_transport)
    case = _case("Does the zipper open from both ends?", allText=["two-way zipper"],
                 noneText=["your order has been placed"], actions=["product-answer"])
    fixture = {"business": {"name": "Fixture Willow Shop"}, "products": [_PRODUCT], "selectedProductId": "willow"}
    with Replay() as replay, patch.object(ai_service, "request_ai_text", _REAL_REQUEST), \
            patch.object(ai_service, "generate_openai_compatible_answer", transport), \
            patch.object(public_chat_service, "notify_seller_attention") as notify:
        _enable_mock_transport(replay.app)
        result = replay.case(case, fixture)
        assert any('keys "answer", "evidence", and "missing"' in call.args[0]
                   for call in transport.call_args_list)
        assert result["passed"], result
        assert result["readOnlyWorkflow"] == "stayed_read_only"
        assert not result.get("nonChatWrites") and not replay.domain_attempts
        assert replay.network_attempts == 0
        notify.assert_not_called()
        assert not replay.store.documents[SESSION_DOC].get("orderId")


def test_authorized_public_order_status_still_uses_linked_order_without_provider_access():
    order = {"orderNumber": "VD-77123", "fulfilmentStatus": "confirmed", "totalAmountMinor": 286500}
    fixture = {"business": {"name": "Fixture Willow Shop"}, "products": [], "sessionState": "completed",
               "orderId": "own-order", "orders": {"own-order": order}}
    case = _case("What's the status of VD-77123?", outcome="order_read_only",
                 actions=["show-order-info"], allText=["VD-77123", "currently confirmed"])

    with Replay() as replay, patch.object(ai_service, "request_ai_text", _REAL_REQUEST), \
            patch.object(ai_service, "generate_openai_compatible_answer") as transport:
        _enable_mock_transport(replay.app)
        result = replay.case(case, fixture)
        assert result["passed"], result
        assert result["readOnlyWorkflow"] == "stayed_read_only"
        assert not result.get("nonChatWrites") and not replay.domain_attempts
        assert replay.network_attempts == 0
        transport.assert_not_called()
