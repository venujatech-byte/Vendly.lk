import json

from app.services import ai_service
from app.services.ai_service import product_prompt


def sample_product():
    return {
        "name": "Watch",
        "description": "IP67 water resistance",
        "sellingPriceMinor": 200000,
        "variants": [],
    }


def test_product_prompt_contains_guardrails_and_seller_facts():
    prompt = product_prompt("Is it waterproof?", sample_product())

    assert "IP67 water resistance" in prompt
    assert "Never invent features" in prompt
    assert "Is it waterproof?" in prompt
    assert "real seller" in prompt
    assert "Keep it brief" in prompt
    assert "no web-search tool is connected" in prompt


def test_product_prompt_asks_for_one_language_only():
    # Replying in two languages at once made every English customer read
    # Sinhala too. The customer's own language is now the only one used.
    english = product_prompt("Is it waterproof?", sample_product(), "en")
    sinhala = product_prompt("මේක waterproof ද?", sample_product(), "si")
    tamil = product_prompt("Is it waterproof?", sample_product(), "ta")

    assert "Reply only in English" in english
    assert "Reply only in Sinhala" in sinhala
    assert "Sinhala" not in english
    assert "Reply only in Tamil" in tamil
    assert "Sinhala" not in tamil


def test_product_prompt_defaults_to_english():
    assert "Reply only in English" in product_prompt("Size?", sample_product())


def test_product_prompt_requests_evidence_and_explicit_uncertainty():
    prompt = product_prompt("Does it support SIM?", sample_product(), "si")

    assert 'keys "answer", "evidence", and "missing"' in prompt
    assert "one supporting each claim" in prompt
    assert "our listing does not specify" in prompt


def test_product_reply_requires_listing_evidence_and_rejects_invented_numbers(monkeypatch):
    product = {**sample_product(), "description": "Case finish: matte. " * 147 + "Up to 8 hours with ANC off."}
    reply = {"answer": "Up to 8 hours with ANC off. Charging time isn’t listed.",
             "evidence": ["Up to 8 hours with ANC off."], "missing": True}
    monkeypatch.setattr(ai_service, "request_ai_text", lambda *_args, **_kwargs: json.dumps(reply))
    question = "How long does it last and take to charge?"
    assert ai_service.generate_product_answer(question, product) == f"{reply['answer']} [NO_DATA]"
    reply["answer"] = "Up to 12 hours with ANC off."
    assert ai_service.generate_product_answer(question, product) is None
    reply["evidence"] = ["Up to 12 hours with ANC off."]
    assert ai_service.generate_product_answer(question, product) is None


def test_malformed_storefront_classifications_cannot_break_the_chat(monkeypatch):
    monkeypatch.setattr(ai_service, "request_ai_text", lambda *a, **k: '{"intent":["product_question"]}')
    assert ai_service.generate_storefront_intent("How long?", [], [], "browsing") is None
    monkeypatch.setattr(ai_service, "request_ai_text", lambda *a, **k: (
        '{"intent":"product_question","language":[],"productScope":{},"productQuery":{},"quantity":1e999}'
    ))
    result = ai_service.generate_storefront_intent("How long?", [], [], "browsing")
    assert (result["productQuery"], result["language"], result["productScope"], result["quantity"]) == ("", None, "none", 0)


def test_product_prompt_matches_sinhala_writing_style():
    romanized = product_prompt("Meke playback eka kochchara da?", sample_product(), "si")
    sinhala = product_prompt("මේකේ playback එක කොච්චරද?", sample_product(), "si")

    assert "Reply in casual Romanized Sinhala" in romanized
    assert "Write as the shop in first person" in romanized
    assert "give that part and name the missing detail" in romanized
    assert "Reply only in Sinhala" in sinhala


def test_a_configuration_error_is_logged_as_one_actionable_line(caplog, monkeypatch):
    import logging

    import httpx
    from flask import Flask

    from app.services import ai_service

    app = Flask(__name__)
    app.config.update(
        AI_PROVIDER="groq",
        AI_API_KEY="key",
        AI_MODEL="retired-model",
        AI_API_BASE_URL="",
        AI_TIMEOUT_SECONDS=5,
    )

    def raise_model_not_found(*arguments, **keywords):
        request = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
        response = httpx.Response(404, text='{"error":{"code":"model_not_found"}}', request=request)
        raise httpx.HTTPStatusError("404", request=request, response=response)

    monkeypatch.setattr(
        ai_service,
        "generate_openai_compatible_answer",
        raise_model_not_found,
    )

    with app.app_context(), caplog.at_level(logging.ERROR):
        assert ai_service.request_ai_text("hello") is None

    # A retired model name never recovers on its own, and every chat reply
    # silently drops back to English until someone notices. It must not be
    # buried among transient stack traces.
    assert "AI DISABLED" in caplog.text
    assert "retired-model" in caplog.text
    assert "HTTP 404" in caplog.text
    assert "model_not_found" not in caplog.text


def test_catalogue_context_lets_the_model_compare_real_products():
    from app.services.ai_service import product_prompt

    others = [
        {"name": "LP40 Pro", "sellingPriceMinor": 280000, "categoryName": "Earbuds"},
    ]
    prompt = product_prompt("which is cheaper?", sample_product(), "en", others)

    # A single product cannot answer a comparison. The alternatives are named
    # and priced so the model compares against the real catalogue.
    assert "LP40 Pro" in prompt
    assert "LKR 2,800.00" in prompt
    assert "Never mention a product that is not listed" in prompt


def test_prices_are_supplied_both_to_compare_with_and_to_quote():
    from app.services.ai_service import catalogue_entry, money_text, product_facts

    facts = product_facts({"name": "Watch", "sellingPriceMinor": 190000})

    # priceLkr is numeric so "cheapest" comparisons are arithmetic, priceText
    # is formatted so the customer never reads back "LKR 1900.0".
    assert facts["priceLkr"] == 1900.0
    assert facts["priceText"] == "LKR 1,900.00"
    assert catalogue_entry({"sellingPriceMinor": 45000})["priceText"] == "LKR 450.00"
    assert money_text(0) == "LKR 0.00"
    assert money_text(None) == "LKR 0.00"


def test_structured_seller_fields_reach_the_prompt():
    from app.services.ai_service import product_facts

    # These live as structured fields, not prose. Before they were exposed the
    # bot could not answer "what is the warranty" whatever the model did.
    facts = product_facts(
        {
            "name": "Watch",
            "warrantyPeriodMonths": 12,
            "productSize": "42mm",
            "weightGrams": 300,
            "availableStock": 4,
        },
    )

    assert facts["warrantyMonths"] == 12
    assert facts["size"] == "42mm"
    assert "weightKg" not in facts
    assert facts["inStock"] is True


def test_catalogue_answer_needs_products():
    from app.services.ai_service import generate_catalogue_answer

    assert generate_catalogue_answer("anything cheap?", [], "en") is None


def provider_app():
    from flask import Flask

    app = Flask(__name__)
    app.config.update(
        AI_PROVIDER="groq",
        AI_API_KEY="key",
        AI_MODEL="a-model",
        AI_API_BASE_URL="",
        AI_TIMEOUT_SECONDS=5,
    )
    return app


def raise_status(status, body):
    import httpx

    def raiser(*arguments, **keywords):
        request = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
        response = httpx.Response(status, text=body, request=request)
        raise httpx.HTTPStatusError(str(status), request=request, response=response)

    return raiser


def test_a_rate_limit_is_not_reported_as_a_broken_configuration(caplog, monkeypatch):
    import logging

    from app.services import ai_service

    monkeypatch.setattr(
        ai_service,
        "generate_openai_compatible_answer",
        raise_status(429, '{"error":{"message":"tokens per minute"}}'),
    )

    with provider_app().app_context(), caplog.at_level(logging.WARNING):
        assert ai_service.request_ai_text("hello") is None

    # 429 clears on its own. Calling it a broken configuration sends someone
    # editing a model name that was never wrong.
    assert "AI RATE LIMITED" in caplog.text
    assert "AI DISABLED" not in caplog.text
    assert "tokens per minute" not in caplog.text


def test_ai_transport_failure_logs_exception_type_without_details(caplog, monkeypatch):
    from app.services import ai_service

    # Provider exceptions can include URLs or private request details.
    def fail(*args, **kwargs):
        raise RuntimeError("synthetic-private-provider-detail")

    monkeypatch.setattr(ai_service, "generate_openai_compatible_answer", fail)
    monkeypatch.setattr(ai_service, "fallback_ai_text", lambda *args: None)
    with provider_app().app_context():
        assert ai_service.request_ai_text("hello") is None
    assert "RuntimeError" in caplog.text
    assert "synthetic-private-provider-detail" not in caplog.text


def test_store_policies_are_the_only_source_for_policy_answers():
    from app.services.ai_service import catalogue_prompt

    prompt = catalogue_prompt(
        "do you accept cash on delivery?",
        [{"name": "Watch", "sellingPriceMinor": 190000}],
        "en",
        "Payment: Cash on delivery island-wide.",
    )

    assert "Cash on delivery island-wide" in prompt
    assert "only from this text" in prompt
    assert "never invent a price, a warranty, a feature or a shop policy" in prompt


def test_the_policy_block_is_omitted_when_the_seller_wrote_nothing():
    from app.services.ai_service import catalogue_prompt

    prompt = catalogue_prompt("do you accept cash on delivery?", [], "en", "   ")

    assert "STORE POLICIES" not in prompt


def test_a_policy_question_is_answerable_without_any_products():
    from app.services import ai_service

    calls = []
    original = ai_service.request_ai_text
    ai_service.request_ai_text = lambda prompt, **kw: calls.append(prompt) or "ok"
    try:
        # A shop with an empty catalogue can still answer "what are your hours".
        assert ai_service.generate_catalogue_answer("hours?", [], "en", "9am to 6pm") == "ok"
        assert ai_service.generate_catalogue_answer("hours?", [], "en", "") is None
    finally:
        ai_service.request_ai_text = original

    assert len(calls) == 1


def test_catalogue_rows_carry_the_description():
    from app.services.ai_service import catalogue_entry

    # Without the description the model sees only names and prices, so a
    # question like "which of these supports a SIM?" cannot be answered - it
    # either guesses or lists everything regardless.
    row = catalogue_entry(
        {
            "name": "T800 Watch",
            "description": "  Bluetooth calling,\n  no SIM slot.  ",
            "sellingPriceMinor": 130000,
        },
    )

    assert row["description"] == "Bluetooth calling, no SIM slot."


def test_a_long_description_is_trimmed_not_dropped():
    from app.services.ai_service import catalogue_entry

    row = catalogue_entry({"name": "X", "description": "word " * 200})

    assert row["description"] and len(row["description"]) <= 400


def test_search_terms_retrieve_late_specs_from_both_description_fields():
    from flask import Flask, g
    from app.services.ai_service import catalogue_prompt

    question = "Phone ekak gahala monitor ekata pennanna puluwanda"
    product = {
        "name": "Travel Hub",
        "description": "Compact aluminium enclosure. " * 180 + "DisplayPort Alt Mode is required.",
        "aiDescription": "Easy to carry. " * 160 + "HDMI output supports 4K at 30 Hz.",
    }

    with Flask(__name__).test_request_context():
        g.shopping_search = (question, "displayport HDMI video output")
        for prompt in (catalogue_prompt(question, [product]), product_prompt(question, product)):
            assert "DisplayPort Alt Mode is required." in prompt
            assert "HDMI output supports 4K at 30 Hz." in prompt
        assert "Compact aluminium enclosure." not in catalogue_prompt(question, [product])

        # Search terms from a previous or unrelated question cannot affect this one.
        assert "DisplayPort Alt Mode" not in catalogue_prompt("warranty?", [product])


def test_a_product_with_no_description_says_none():
    from app.services.ai_service import catalogue_entry

    assert catalogue_entry({"name": "X"})["description"] is None


def test_large_catalogue_prompt_retrieves_relevant_listing_before_truncating():
    catalogue = [{"name": f"Generic adapter {i}", "description": "Aluminium shell."} for i in range(80)]
    catalogue.append({"name": "Monitor Hub", "description": "HDMI output requires DisplayPort Alt Mode."})

    prompt = ai_service.catalogue_prompt("Which adapter supports DisplayPort Alt Mode?", catalogue)

    assert "Monitor Hub" in prompt
    assert "HDMI output requires DisplayPort Alt Mode." in prompt
    assert prompt.count('"name":') == 24


def test_the_catalogue_prompt_forbids_listing_products_that_do_not_match():
    from app.services.ai_service import catalogue_prompt

    prompt = catalogue_prompt("which has SIM support?", [{"name": "X"}], "en")

    assert "Check the description of each product" in prompt
    assert "say so plainly" in prompt


def test_the_comparison_prompt_asks_for_a_table_and_forbids_a_verdict():
    from app.services.ai_service import comparison_prompt

    prompt = comparison_prompt(
        [
            {"name": "Anker R60i", "description": "Adaptive ANC 52dB, LDAC.",
             "sellingPriceMinor": 999900},
            {"name": "Redmi Buds 6", "description": "30h battery, IP54.",
             "sellingPriceMinor": 500000},
        ],
        "en",
    )

    # "Compare these" asks to see the differences. A recommendation buries the
    # very thing that was asked for, so the table is the whole reply.
    assert "ONE markdown table" in prompt
    assert "no recommendation" in prompt
    # The rows come from what the seller actually wrote, not a fixed list.
    assert "Adaptive ANC 52dB" in prompt
    assert "30h battery" in prompt
    assert "Never invent a value" in prompt
    assert "put a dash" in prompt
    assert "each useful specification its own row" in prompt


def test_comparison_ai_uses_only_saved_description_text():
    from app.services.ai_service import comparison_prompt

    long_detail = "Extra feature " * 40 + "USB-C fast charging"
    prompt = comparison_prompt([
        {"name": "A", "description": long_detail, "aiDescription": "Seller says ANC 52dB.",
         "categoryName": "Earbuds", "brand": "Hidden brand", "sellingPriceMinor": 500000,
         "colourName": "Black", "productSize": "Medium", "weightGrams": 42,
         "availableStock": 8, "variants": [{"size": "Black", "availableStock": 5}]},
        {"name": "B", "description": "IPX4 water resistance", "categoryName": "Earbuds",
         "availableStock": 3},
    ])

    assert "USB-C fast charging" in prompt
    assert "ANC 52dB" in prompt
    assert '"name": "A"' in prompt
    assert "ONLY the supplied description" in prompt
    assert "do not infer specifications from a name" in prompt
    assert "Hidden brand" not in prompt
    assert '"weightGrams"' not in prompt
    assert '"availableStock"' not in prompt
    assert '"priceText"' not in prompt


def test_a_comparison_needs_at_least_two_products():
    from app.services.ai_service import generate_comparison_answer

    # A one-column table is not a comparison, and it would still cost a call.
    assert generate_comparison_answer([], "en") is None
    assert generate_comparison_answer([{"name": "Solo"}], "en") is None


def test_customer_guess_cannot_supply_a_specification(monkeypatch):
    product = {**sample_product(), "name": "Buds 2", "description": "Playback up to 8 hours."}
    reply = {"answer": "Yes, 12 hours.", "evidence": [product["description"]], "missing": False}
    monkeypatch.setattr(ai_service, "request_ai_text", lambda *a, **kw: json.dumps(reply))
    question = "Do Buds 2 last 12 hours?"
    assert ai_service.generate_product_answer(question, product) is None
    reply["answer"] = "Buds 2 last up to 8 hours."
    assert ai_service.generate_product_answer(question, product) == reply["answer"] + " [ANSWERED]"
    product["description"] = "Playback up to 18 hours."
    reply["evidence"] = ["8 hours."]
    assert ai_service.generate_product_answer(question, product) is None


def test_english_only_reply_to_tamil_question_gets_one_checked_translation(monkeypatch):
    product = {**sample_product(), "description": "Up to 8 hours with ANC off."}
    reply = {"answer": product["description"], "evidence": [product["description"]], "missing": False}
    monkeypatch.setattr(ai_service, "request_ai_text", lambda *a, **kw: json.dumps(reply))
    question = "பேட்டரி எவ்வளவு நேரம் நீடிக்கும்?"
    tamil = "ANC ஆஃப் நிலையில் அதிகபட்சம் 8 மணி நேரம்."
    for translated in (tamil, tamil.replace("8", "12"), reply["answer"]):
        monkeypatch.setattr(ai_service, "translate_chat_message", lambda *a, **kw: translated)
        answer = ai_service.generate_product_answer(question, product, "ta")
        assert answer == (tamil + " [ANSWERED]" if translated == tamil else None)


def test_classification_hints_help_interpretation_but_cannot_be_cited(monkeypatch):
    from flask import Flask, g

    question = "Me light eke paata wenas karanna puluwanda?"
    product = {**sample_product(), "description": "White backlight has three brightness levels."}

    def model(prompt, **kwargs):
        assert "RGB backlight colour control" in prompt
        return json.dumps({"answer": "Yes, RGB.", "evidence": ["RGB backlight colour control"], "missing": False})

    monkeypatch.setattr(ai_service, "request_ai_text", model)
    with Flask(__name__).test_request_context():
        g.shopping_search = (question, "RGB backlight colour control")
        assert ai_service.generate_product_answer(question, product, "si") is None
        assert "RGB backlight colour control" not in product_prompt("Price?", product)


def test_missing_usage_and_invalid_pricing_cannot_report_a_free_call():
    from app.services.ai_service import record_usage

    stats = {"tokens": 0, "unpriced": 0, "microUSD": 0}
    record_usage(stats, {}, "example", "model", {})
    record_usage(stats, {"usage": {"prompt_tokens": 3, "completion_tokens": 1}},
                 "example", "model", {"SHOPPING_RATES": '{"example/model":[-1,2]}'})
    assert stats == {"tokens": 4, "unpriced": 2, "microUSD": 0}
