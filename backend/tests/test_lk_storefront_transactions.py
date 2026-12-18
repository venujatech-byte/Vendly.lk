"""Synthetic Sri Lankan transaction questions through the actual public chat POST."""
from copy import deepcopy
from decimal import Decimal
import json
import os
from pathlib import Path
import re
import socket

import pytest

from app import create_app
from app.services import ai_service, public_chat_service as service
from app.services.courier_service import calculate_delivery_fee, normalize_district
from app.services.public_catalog_service import public_product
from test_chat_conversation import FakeBusinessDatabase, REAL_STOREFRONT_INTENT, chat


CORPUS = json.loads(Path(__file__).with_name("data").joinpath(
    "lk_storefront_transactions.json"
).read_text(encoding="utf-8"))
STYLES = {"en", "si", "ta", "si-Latn", "mixed"}
TRIALS = [(case, prompt) for case in CORPUS["scenarios"] for prompt in case["prompts"]]
INTENTS = {
    "price", "variant_price", "bargain", "variant_stock", "stock_privacy",
    "cash_on_delivery", "delivery_fee", "delivery_time", "pickup",
    "warranty", "authenticity", "payment_methods", "stock",
}
READ_ONLY_STATES = {"browsing", "clarifying-scope", "quoting-district"}


def test_corpus_has_unique_questions_complete_style_pairs_and_valid_fact_refs():
    assert CORPUS["schemaVersion"] == 1
    assert CORPUS["locale"] == "LK" and CORPUS["currency"] == "LKR"
    cases = CORPUS["scenarios"]
    assert len({case["id"] for case in cases}) == len(cases)
    assert {case["intent"] for case in cases} == INTENTS
    assert len({prompt["text"].casefold() for _, prompt in TRIALS}) == len(TRIALS)
    for case in cases:
        shop = CORPUS["shops"][case["shop"]]
        assert case["selectedProductId"] is None or case["selectedProductId"] in {
            product["id"] for product in shop["products"]
        }
        expected = case["expected"]
        assert expected["disposition"] in {"grounded", "partial", "unknown", "clarify"}
        assert bool(expected["groundedFacts"]) == (expected["disposition"] in {"grounded", "partial"})
        assert set(expected["groundedFacts"]) <= shop["evidence"].keys()
        assert expected["should"] and expected["mustNot"] and not expected["mutateCartOrCheckout"]
        assert len(case["prompts"]) == len(STYLES)
        assert {prompt["style"] for prompt in case["prompts"]} == STYLES
        for prompt in case["prompts"]:
            message = prompt["text"]
            assert 1 <= len(message) <= 2000
            sinhala = any("\u0d80" <= c <= "\u0dff" for c in message)
            tamil = any("\u0b80" <= c <= "\u0bff" for c in message)
            if prompt["style"] in {"si", "ta", "mixed"}:
                assert sinhala or tamil
                assert not (sinhala and tamil)
            if prompt["style"] == "mixed":
                assert any(c.isascii() and c.isalpha() for c in message)
            if prompt["style"] == "si":
                assert sinhala
            if prompt["style"] == "ta":
                assert tamil
            if prompt["style"] in {"en", "si-Latn"}:
                assert not sinhala and not tamil


def public_products(shop):
    # Use production projection: a sold-out variant isn't an orderable card.
    result = []
    for item in shop["products"]:
        raw = dict(item)
        raw["variantSummaries"] = [
            {**v, "stockAvailable": v["availableStock"]} for v in item["variants"]
        ]
        result.append(public_product(raw))
    return result


def check_no_internal_stock_counts(value):
    if isinstance(value, dict):
        assert "availableStock" not in value
        assert "stockAvailable" not in value
        for child in value.values():
            check_no_internal_stock_counts(child)
    elif isinstance(value, list):
        for child in value:
            check_no_internal_stock_counts(child)


@pytest.fixture
def public_storefront(chat, monkeypatch):
    def reject_outbound(*args, **kwargs):
        pytest.fail("A synthetic storefront fixture must not contact a live service")

    for name in ("connect", "connect_ex"):
        monkeypatch.setattr(socket.socket, name, reject_outbound)
    monkeypatch.setattr(socket, "getaddrinfo", reject_outbound)
    monkeypatch.setattr("app.initialize_firebase", lambda _settings: None)
    monkeypatch.setattr("app.core.config.load_dotenv", lambda: None)
    monkeypatch.setattr("app.api.public.get_firestore_client", lambda: FakeBusinessDatabase({}))

    # Use the production router under deliberate provider outage, not a mocked
    # expected intent or guaranteed model reply. Tests are not model evaluations.
    monkeypatch.setattr(service, "storefront_intent", REAL_STOREFRONT_INTENT)
    monkeypatch.setattr(ai_service, "request_ai_text", lambda *a, **k: None)
    monkeypatch.setattr(service, "create_public_chat_order", reject_outbound)
    app = create_app({
        "TESTING": True, "RATELIMIT_STORAGE_URI": "memory://",
        "AI_PROVIDER": "none", "SHOPPING_VECTOR_AUTO_REFRESH": False,
        "WHATSAPP_PILOT": {}, "USE_BREVO": False,
    })
    client = app.test_client()

    def send(case, prompt, *, storefront_overrides=None):
        shop = deepcopy(CORPUS["shops"][case["shop"]])
        products = public_products(shop)

        def catalogue(*args):
            return {"business": {
                "name": shop["storefront"]["name"],
                "storefrontFaq": shop["storefront"]["faq"],
                "storefrontPolicyAnswers": shop["storefront"].get("policyAnswers", {}),
                **(storefront_overrides or {}),
            }, "products": products}

        def courier_quotes(_db, _business, weight, district):
            key = normalize_district(district)
            return [
                {"courier": courier, "deliveryFeeMinor": calculate_delivery_fee(courier, weight, district),
                 "score": 10}
                for courier in shop["couriers"]
                if key in courier["districtFirstKgPricesMinor"]
            ]

        monkeypatch.setattr(service, "session_catalog", catalogue)
        monkeypatch.setattr(service, "recommend_couriers", courier_quotes)
        chat.session["selectedProductId"] = case["selectedProductId"]
        reply = client.post(
            "/api/v1/public/chat/sessions/session-1/messages",
            headers={"X-Chat-Session-Token": "fixture-token"},
            json={"message": prompt},
        )
        assert reply.status_code == 200, reply.get_data(as_text=True)
        return reply.get_json()

    return send, chat


def commercial_amounts(message):
    """Recognize rupee numbers without depending on punctuation or wording."""
    return {
        Decimal(value.replace(",", ""))
        for value in re.findall(r"\b\d+(?:,\d{3})*(?:\.\d+)?\b", message)
    }


def check_deterministic_facts(case, prompt, reply, chat):
    """Check stable locally grounded behavior; keep subjective scope in the rubric."""
    message = reply["message"]
    amounts = commercial_amounts(message)
    match case["id"]:
        case "price-selected" if prompt["style"] == "en":
            assert reply["action"] == "product-answer"
            assert "Cedar Buds" in message and Decimal("6490") in amounts
        case "delivery-fee-quote":
            assert reply["action"] == "show-delivery-quote"
            assert {Decimal("350"), Decimal("120")} <= amounts
            assert Decimal("620") not in amounts
            assert chat.session.get("customerDraft", {}).get("address", {}).get("district") == "Colombo"
        case "delivery-location-missing":
            assert reply["action"] == "collect-quote-district"
            assert not amounts
            assert not chat.session.get("customerDraft", {}).get("address", {}).get("district")
        case "ambiguous-item-availability":
            assert not reply.get("product")
            assert not chat.session.get("selectedProductId")
        case "warranty-not-listed":
            assert not amounts, "The sparse fixture contains no warranty duration"


@pytest.mark.parametrize("case,prompt", TRIALS, ids=[
    f"{case['id']}-{prompt['style']}" for case, prompt in TRIALS
])
def test_transaction_question_replay_is_read_only(public_storefront, case, prompt):
    send, chat = public_storefront
    original_cart = deepcopy(chat.cart)
    reply = send(case, prompt["text"])
    if os.environ.get("VENDLY_STORE_EVAL_REPORT") == "1":
        print(json.dumps({
            "case": case["id"], "style": prompt["style"],
            "expectedDisposition": case["expected"]["disposition"],
            "action": reply.get("action"), "language": reply.get("language"),
            "state": chat.state, "reply": reply.get("message"),
        }, ensure_ascii=False))

    assert isinstance(reply["message"], str) and reply["message"].strip()
    assert chat.cart == original_cart
    assert chat.state in READ_ONLY_STATES
    assert not chat.session.get("orderId")
    assert not {"name", "phoneNumber", "paymentChoice", "confirmedAmounts"} & (
        chat.session.get("customerDraft") or {}
    ).keys()
    check_no_internal_stock_counts(reply)
    check_deterministic_facts(case, prompt, reply, chat)
