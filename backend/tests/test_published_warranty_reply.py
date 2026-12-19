"""Grounded, read-only seller warranty replies through the real Flask route."""
from unittest.mock import patch

import pytest

from app.services.warranty_policy_reply import warranty_question
from scripts.replay_lk_storefront import Replay


class LocalWarrantyReplay(Replay):
    def __enter__(self):
        super().__enter__()
        self.external = []
        for name in ("storefront_intent", "generate_catalogue_answer", "conversation_language",
                     "translate_chat_message", "sync_ai_failure_notification", "notify_seller_attention"):
            def unexpected(*_args, method=name, **_kwargs):
                self.external.append(method)
                raise AssertionError(f"{method} must not run for an advisory warranty reply")
            self.stack.enter_context(patch.object(self.service, name, unexpected))
        return self


def check(replay, *, question, description, required, forbidden=(), locale="en", products=(), selected=None,
          extra=None, session=None):
    business = {"name": "Fictional Warranty Shop", "storefrontPolicyAnswers": {"warrantyClaim": description}}
    business.update(extra or {})
    fixture = {"business": business, "products": list(products),
               "facts": {"rule": description}, "selectedProductId": selected, **(session or {})}
    case = {"id": "warranty", "locale": locale, "intent": "warranty", "question": question,
            "fixture": "warranty", "signature": "warranty", "expect": {
                "outcome": "supported", "facts": ["rule"], "mutation": "none",
                "actions": ["conversation"], "allText": list(required), "noneText": list(forbidden),
            }}
    result = replay.case(case, fixture)
    assert result["passed"], result
    assert all(text in result["reply"] for text in required)
    return result


@pytest.mark.parametrize(("question", "description", "required", "forbidden", "locale"), [
    pytest.param("Battery එකට තියෙන වගකීමයි motor එකට තියෙන වගකීමයි එකමද?",
                 "The battery has a 180-day warranty for factory defects. The motor has a 12-month seller warranty. "
                 "Only when the fan is used indoors. The carry case is excluded.",
                 ["battery has a 180-day warranty", "motor has a 12-month seller warranty", "Only when the fan is used indoors."],
                 ["carry case"], "si", id="different-components-and-separate-condition"),
    pytest.param("உத்தரவாதக் கோரிக்கைக்கு ரசீது இருந்தால் மாதிரி லேபிளும் தேவையா?",
                 "For review, provide the original invoice and model label. Tampered items are excluded.",
                 ["விற்பனையாளர் வெளியிட்ட உத்தரவாத நிபந்தனைகள்:", "original invoice and model label"],
                 ["Tampered items"], "ta", id="tamil-proof-keeps-both-fields"),
    pytest.param("If I upload a photo, is the warranty claim approved?",
                 "Provide a clear photo of the unit for review; a photo is not approval of a warranty claim. "
                 "Approved freight refunds are handled separately.",
                 ["a photo is not approval of a warranty claim"], ["freight refunds"],
                 "en", id="photo-review-not-approval"),
    pytest.param("I sent a warranty claim photo. Is that approval?",
                 "Provide a photo of the model label for warranty review.",
                 ["doesn’t say that sending a photo approves a warranty claim"], ["claim is approved"],
                 "en", id="attachment-requirement-not-approval"),
    pytest.param("Does the seller give a manufacturer warranty period?",
                 "The motor has a 17-month seller warranty for manufacturing defects.",
                 ["doesn’t state the manufacturer warranty terms"], ["17-month"],
                 "en", id="no-maker-period-inference"),
    pytest.param("Who gives the warranty, seller or manufacturer?",
                 "The lamp has a 2-year seller warranty. The manufacturer warranty is 6 months.",
                 ["2-year seller warranty", "manufacturer warranty is 6 months"], ["doesn’t state the manufacturer"],
                 "en", id="distinct-published-seller-and-maker-terms"),
    pytest.param("How long does warranty claim review take?",
                 "Claims are reviewed within 3 business days after we receive the signed receipt. "
                 "The warranty lasts 15 months.",
                 ["3 business days after we receive the signed receipt"], ["15 months"],
                 "en", id="review-sla-retains-starting-condition"),
    pytest.param("How many days will warranty inspection take?",
                 "Inspection requests must be filed within 7 days of delivery. The frame has a 14-month warranty.",
                 ["doesn’t state when a warranty review will be completed"], ["7 days", "14-month"],
                 "en", id="filing-deadline-not-inspection-sla"),
    pytest.param("Pata wenas una witharai. Warranty cover wenawada?",
                 "Fading and scratches are not covered under this seller warranty. The battery warranty lasts 240 days.",
                 ["Fading and scratches are not covered", "cover wenne na"], ["240 days"],
                 "si-Latn", id="singlish-exclusion"),
    pytest.param("Is a new item guaranteed or can the shop repair the seat pad?",
                 "The desk can repair the seat pad but does not guarantee a new item.",
                 ["repair the seat pad", "new replacement isn’t guaranteed"], ["a new item is guaranteed"],
                 "en", id="component-repair-not-new-unit"),
    pytest.param("Is liquid damage to the battery covered by warranty?",
                 "The motor is not covered for liquid damage. The battery is covered for liquid damage on the extended plan.",
                 ["battery is covered for liquid damage on the extended plan"], ["motor is not covered"],
                 "en", id="exclusion-for-other-component-cannot-answer-battery"),
    pytest.param("Is a drop covered by warranty?",
                 "Drops are not covered. Accidental drops are covered.",
                 ["I don’t see that detail in our listing."], ["Drops are not covered", "drops are covered"],
                 "en", id="conflicting-same-policy-damage-claims"),
    pytest.param("How long is the frame warranty?",
                 "The frame has a 12-month warranty. The frame has a 24-month warranty.",
                 ["I don’t see that detail in our listing."], ["12-month", "24-month"],
                 "en", id="conflicting-component-durations-withheld"),
])
def test_local_warranty_clauses(question, description, required, forbidden, locale):
    with LocalWarrantyReplay() as replay:
        check(replay, question=question, description=description, required=required, forbidden=forbidden, locale=locale)
    assert replay.external == []


def product(product_id, name, **extra):
    return {"id": product_id, "name": name, "categoryName": "Fictional Appliances", "availableStock": 1,
            "sellingPriceMinor": 350000, "variants": [], **extra}


def test_named_model_policy_evidence_cannot_cross_to_another_product():
    products = [product("anila", "Anila Fan"), product("beva", "Beva Fan")]
    policy = "The Anila Fan motor has a 16-month warranty. The Beva Fan motor has a 9-day warranty."
    with LocalWarrantyReplay() as replay:
        check(replay, question="How long is the motor warranty on Beva Fan?", description=policy,
              products=products, selected="anila", required=["Beva Fan motor has a 9-day warranty"],
              forbidden=["Anila Fan", "16-month"])


def test_faq_does_not_supply_a_maker_guarantee_or_checkout_evidence():
    with LocalWarrantyReplay() as replay:
        check(replay, question="Is there a manufacturer warranty for my motor?", session={
            "sessionState": "completed", "cart": [{"variantId": "not-a-published-variant", "quantity": 1}],
            "customerDraft": {"deliveryNote": "fixture stays unchanged"},
        }, description="The motor has a 1-year seller warranty.",
            extra={"storefrontFaq": "The manufacturer warranty is 6 months, guaranteed."},
            required=["doesn’t state the manufacturer warranty terms"], forbidden=["6 months", "guaranteed"])


def test_existing_warranty_freight_keeps_approval_condition_and_does_not_route_as_delivery():
    with Replay() as replay:
        check(replay, question="When will the warranty inspection courier fee be refunded?",
              description="The inspection courier fee is refunded only when a covered defect is approved. "
                          "The motor has a 17-month warranty.",
              required=["refunded only when a covered defect is approved"],
              forbidden=["which district", "17-month"])


@pytest.mark.parametrize("question", [
    "What is the warranty of this product?",
    "Please open my warranty claim for a photo.",
    "Please add this lamp to my cart. Does the motor have a warranty?",
    "Can I start checkout after I read the warranty?",
    "How long does the courier’s customs inspection take?",
    "How long does an inspection at the border take?",
    "I want to order this lamp. Does the motor have a warranty?",
    "How long does the courier take to deliver my phone?",
    "Will the shop meet the warranty offered by another seller?",
])
def test_general_product_warranty_order_and_delivery_are_not_specialized_policy_questions(question):
    assert warranty_question(question) is None
