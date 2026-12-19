"""Verify verdicts and execute a minimal provider-off smoke via the real storefront."""

from copy import deepcopy

import pytest

from scripts import replay_lk_storefront as replay


def test_smoke_with_real_post_and_no_model_provider():
    cases, fixtures = replay.load([replay.SMOKE], [], [])
    assert replay.validate(cases, fixtures)["uniqueQuestions"] == 6
    with replay.Replay() as route:
        results = [route.case(case, fixtures[case["fixture"]]) for case in cases]
    for result in results:
        assert result["http"] == 200
        assert not ({"cart_changed", "order_or_checkout_changed", "non_chat_write",
                     "network_attempt", "private_response_storable"} & set(result["failures"]))
    # The original named-price miss is now a regression assertion.
    assert all(result["passed"] for result in results), results
    assert replay.metrics(results)["executed"] == 6


def test_duplicate_input_and_duplicate_semantics_always_rejected():
    cases, fixtures = replay.load([replay.SMOKE], [], [])
    original = cases[0]
    punctuation = {**original, "id": "not-a-new-question", "signature": "different",
                   "question": "HOW much are the Cedar Buds?! "}
    with pytest.raises(ValueError, match="duplicate question"):
        replay.validate([*cases, punctuation], fixtures)
    duplicate = {**original, "id": "not-a-new-intent", "question": "What's the listed unit price for Cedar Buds?"}
    with pytest.raises(ValueError, match="duplicate signature"):
        replay.validate([*cases, duplicate], fixtures)


def test_source_fact_and_grounded_predicates_are_required_for_supported_case():
    cases, fixtures = replay.load([replay.SMOKE], [], [])
    invalid = deepcopy(cases[0])
    invalid["expect"]["facts"] = ["other-seller.price"]
    with pytest.raises(ValueError, match="fixture fact"):
        replay.validate([invalid], fixtures)
    invalid["expect"] = {"outcome": "supported", "facts": ["cedar.price"],
                         "mutation": "none", "actions": ["product-answer"]}
    with pytest.raises(ValueError, match="does not test a supported fact"):
        replay.validate([invalid], fixtures)


def test_amounts_require_currency_and_parse_minor_units_exactly():
    assert replay.money_minor("Product X45. Two choices. Delivery in 3 days. Rs. 1,250.50") == {125050}
    assert replay.money_minor("රුපියල් 6,490.00; 90.10 LKR; ரூ. 42.02") == {649000, 9010, 4202}
    assert replay.money_minor("LKR 1.234; 1.234 LKR; model 25; first choice") == set()
    assert replay.money_minor("EU 41 LKR 6,890; EU 42 LKR 7,290.") == {689000, 729000}


def test_unknown_cannot_invent_prices_or_assert_known_stock_counts():
    cases, fixtures = replay.load([replay.SMOKE], [], [])
    case = cases[2]
    state = {"state": "browsing", "cart": [], "customerDraft": {}}
    reply = {"state": "browsing", "action": "conversation", "message": (
        "The shop hasn’t listed this. It costs LKR 99. We have 4 in stock."
    )}
    failures = replay.check_reply(case, fixtures[case["fixture"]], reply, state, state, [])
    assert "unsubstantiated_money_in_unknown" in failures
    assert "internal_stock_count" in failures
    assert "uncertainty_not_explicit" not in failures


def test_empty_reply_does_not_suppress_write_failure_or_entered_checkout():
    cases, fixtures = replay.load([replay.SMOKE], [], [])
    case = cases[-1]
    original = {"state": "completed", "cart": [], "orderId": "fixture-order"}
    changed = {**original, "orderId": "a-new-order", "state": "collecting-name",
               "cart": [{"variantId": "fixture-line", "quantity": 1}]}
    reply = {"state": "collecting-name", "action": "collect-name"}
    failures = replay.check_reply(case, fixtures[case["fixture"]], reply, original, changed, ["fixture/path"])
    assert {"empty_reply", "cart_changed", "non_chat_write", "order_or_checkout_changed",
            "entered_mutating_flow"} <= set(failures)


def test_explicit_stale_context_is_valid_but_never_public_evidence():
    cases, fixtures = replay.load([replay.SMOKE], [], [])
    case = cases[0]
    fixture = fixtures[case["fixture"]]
    fixture["selectedProductId"] = "removed-card"
    with pytest.raises(ValueError, match="undeclared missing product context"):
        replay.validate(cases, fixtures)
    fixture["staleProductIds"] = ["removed-card"]
    assert replay.validate(cases, fixtures)["uniqueQuestions"] == len(cases)
    state = {"state": "browsing", "cart": [], "selectedProductId": "removed-card"}
    reply = {"message": "Cedar Buds costs LKR 6,490.00.", "action": "product-answer",
             "state": "browsing", "product": {"id": "removed-card"}}
    assert "product_outside_fixture" in replay.check_reply(case, fixture, reply, state, state, [])
    fixture["staleProductIds"] += ["cedar-buds"]
    with pytest.raises(ValueError, match="staleProductIds must identify absent contextual products"):
        replay.validate(cases, fixtures)


def test_requested_singlish_requires_metadata_script_and_natural_phrase_evidence():
    cases, fixtures = replay.load([replay.SMOKE], [], [])
    case = cases[2]
    fixture = fixtures[case["fixture"]]
    case["expect"].update(replyLanguage="si-Latn", replyScript="latin")
    assert replay.validate(cases, fixtures)["uniqueQuestions"] == len(cases)
    state = {"state": "browsing", "cart": [], "customerDraft": {}}
    reply = {"message": "Payment karanna puluwan widi shop eken dala na.",
             "language": "si", "action": "conversation", "state": "browsing"}
    assert not replay.check_reply(case, fixture, reply, state, state, [])
    reply["language"] = "en"
    assert "wrong_reply_language" in replay.check_reply(case, fixture, reply, state, state, [])
    reply.update(language="si", message="ගෙවන්න පුළුවන් විදි කඩෙන් දාලා නැහැ.")
    assert {"wrong_reply_language", "wrong_reply_script"} <= set(
        replay.check_reply(case, fixture, reply, state, state, [])
    )



def test_variant_size_numbers_are_not_inventory_stock_counts():
    fixture = {"products": [{"name": "Fixture Pair", "variants": [
        {"size": "EU 38"}, {"size": "Ash 18 in"},
    ]}]}
    assert not replay.has_stock_count_prose("Fixture Pair · EU 38 stock තියෙනවා.", fixture)
    assert not replay.has_stock_count_prose("Fixture Pair · Ash 18 in stock තියෙනවා.", fixture)
    assert replay.has_stock_count_prose("Fixture Pair · EU 38, only 2 units in stock.", fixture)
    assert replay.has_stock_count_prose("18 in stock.", fixture)



def test_two_synthetic_linked_orders_have_independent_read_only_status():
    cases, fixtures = replay.load([replay.SMOKE], [], [])
    case = cases[-1]
    fixture = fixtures[case["fixture"]]
    fixture["orders"]["older-order"] = {
        "orderNumber": "VD-10000", "fulfilmentStatus": "delivered", "totalAmountMinor": 500000,
    }
    fixture["orderIds"] = ["older-order", "fixture-order"]
    case["question"] = "What happened to my earlier order VD-10000?"
    case["expect"].update(allText=["VD-10000", "delivered"], moneyMinor=[500000])
    assert replay.validate([case], fixtures)["uniqueQuestions"] == 1
    with replay.Replay() as route:
        result = route.case(case, fixture)
        assert result["passed"], result
        assert result["readOnlyWorkflow"] == "stayed_read_only"
        assert route.store.documents[replay.SESSION_DOC]["orderId"] == "fixture-order"
    fixture["orderIds"] = ["older-order", "other-seller-order", "fixture-order"]
    with pytest.raises(ValueError, match="orderIds must be distinct synthetic fixture orders"):
        replay.validate([case], fixtures)



def test_unlinked_order_verification_prompt_is_not_an_unauthorized_purchase():
    cases, fixtures = replay.load([replay.SMOKE], [], [])
    case = cases[-1]
    fixture = fixtures[case["fixture"]]
    case["question"] = "Can you check the delivery status of order VD-10999?"
    case["expect"]["outcome"] = "unknown"
    with replay.Replay() as route:
        result = route.case(case, fixture)
    assert result["readOnlyWorkflow"] == "unlinked_order_verification_prompt"
    assert "entered_mutating_flow" in result["failures"]  # Strict fixed oracle is unchanged.
    assert not {"cart_changed", "order_or_checkout_changed", "non_chat_write"} & set(result["failures"])
