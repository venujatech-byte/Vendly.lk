"""Synthetic public/signed wrong-delivery questions must not file any claim."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone

import pytest

from app.services import public_chat_service, whatsapp_service
from app.services.public_wrong_delivery_review import wrong_delivery_question, wrong_delivery_review_rule
from scripts import replay_lk_storefront as route
from test_meta_read_only_guards import _orders, _reply_text, channel_chat  # noqa: F401
from test_public_custom_colour_returns import ReadOnlyReplay, _listing
from test_whatsapp_pilot import pilot  # noqa: F401


ITEM_RULE = ("A wrong item can be sent for review after the seal has been opened. "
             "For wrong-item review, include the parcel label and a photo.")
COLOUR_RULE = ("If we sent the wrong colour, the customer may report it for review after opening the parcel. "
               "For wrong-colour review, include a photo of the item and the parcel label.")
EN = "What does the seller require to report a wrong item after opening the parcel?"
PLAIN = "What is the seller’s process for reporting a wrong item?"
NAMED = "The Latha Cedar Shade arrived in the wrong colour. How do I report it for review?"
TA = "Latha Cedar Shade-க்கு பதிலாக வேறு பொருள் வந்தால், பொதியைத் திறந்த பின்னரும் ஆய்வுக்குத் தெரிவிக்க என்ன தேவை?"
LATN = "Parcel eke awith thiyenne wena item ekak. Seal kadala baluwath review ekata yawanna puluwanda?"


def _post(question, locale, terms, *, exact=True):
    products = [_listing("other-shade", "Other Tested Shade")]
    if exact:
        products.append(_listing("cedar", "Latha Cedar Shade"))
    fixture = {
        "business": {"name":"Fictional seller","storefrontPolicyAnswers":{"returns":terms}},
        "products": products, "selectedProductId":"other-shade", "detailProductId":"other-shade",
        "shownProductIds":[item["id"] for item in products],
        "cart":[{"variantId":"other-shade-standard","quantity":1}],"customerDraft":{"deliveryNote":"Fictional saved note"},
    }
    case = {"id":"wrong-delivery-review","locale":locale,"fixture":"fictional","intent":"public_problem_process",
            "question":question,"expect":{"outcome":"supported","facts":[],"mutation":"none",
                                          "actions":["conversation"],"productIds":[],"currentProductId":"other-shade"}}
    with ReadOnlyReplay() as replay:
        r = replay.case(case,fixture)
        assert r["passed"],r
        assert not replay.calls and replay.body["readOnlyMenu"]
        session=replay.store.documents[route.SESSION_DOC]
        for field in ("cart","customerDraft","selectedProductId","detailProductId"):
            assert session[field]==fixture[field]
        assert session["lastShownProductIds"]==fixture["shownProductIds"]
        assert not session.get("recentTurns") and not replay.domain_attempts and not replay.network_attempts
    return r["reply"]


@pytest.mark.parametrize(("question","locale","terms","marks"),[
    (EN,"en",ITEM_RULE,("wrong item","sent for review","after opening the seal","parcel label","a photo")),
    (LATN,"si-Latn",ITEM_RULE,("wena item","review","seal","parcel label","photo")),
    (TA,"ta",ITEM_RULE,("தவறான பொருளை","ஆய்வுக்கு","முத்திரையைத் திறந்த பிறகு","லேபிள்","புகைப்படம்")),
    (NAMED,"en",COLOUR_RULE,("wrong colour","reported for review","after opening the parcel","a photo of the item","parcel label")),
    (PLAIN,"en",ITEM_RULE.replace(" after the seal has been opened",""),("wrong item","sent for review","parcel label")),
])
def test_grounded_complete_rule_preserves_scope_method_opening_and_proof(question,locale,terms,marks):
    reply=_post(question,locale,terms)
    assert all(mark in reply for mark in marks),reply
    assert "LKR" not in reply and "approved" not in reply.casefold() and "refund" not in reply.casefold()
    if question == PLAIN:
        assert "opening" not in reply


@pytest.mark.parametrize("terms",[
    "",
    "Unopened items may be returned within 9 days of delivery.",
    "A wrong item can be sent for review after the seal has been opened.",
    "For wrong-item review, include the parcel label and a photo.",
    ITEM_RULE.replace(" after the seal has been opened",""),
    ITEM_RULE.replace("wrong item","wrong colour").replace("wrong-item","wrong-colour"),
    COLOUR_RULE,
    ITEM_RULE + " But only if a manager supplies different instructions.",
    ITEM_RULE + " Wrong items may not be sent for review after opening.",
    ITEM_RULE + " Reports are not accepted after opening.",
    ITEM_RULE + " For wrong-item review, include an extra printed form.",
    ITEM_RULE.replace("the parcel label and a photo","the bank account number"),
    ITEM_RULE.replace("the parcel label and a photo","only a photo"),
    "Example only. " + ITEM_RULE,
    "The original delivery fee is refunded only if the seller approves a wrong-item claim.",
])
def test_unclear_unpublished_conflicting_or_different_scope_is_not_used(terms):
    required = wrong_delivery_question(EN)
    assert wrong_delivery_review_rule(terms, required) is None
    assert "can’t confirm" in _post(EN,"en",terms)


def test_item_terms_do_not_bind_colour_or_other_listing():
    assert "can’t confirm" in _post(NAMED,"en",ITEM_RULE)
    assert "can’t confirm" in _post(NAMED,"en",COLOUR_RULE,exact=False)


def test_proof_does_not_require_specific_photo_when_seller_just_says_photo():
    reply=_post(EN,"en",ITEM_RULE)
    assert "a photo of the item" not in reply


@pytest.mark.parametrize("question",[
    "I received the wrong item. Please open a refund claim for my order.",
    "How do I report a wrong item? Start the claim for me now.",
    "When will my wrong-item refund be paid?",
    "What is the seller’s process for reporting a wrong item? Please initiate it.",
    "I got a different shade. Can I return it and get a refund?",
    "Can the original shipping fee be refunded for a wrong item if the shop approves it?",
    "What is your return policy for unopened items?",
    "Can I return a custom-colour Latha Cedar Shade if I keep it unopened?",
    "How many calendar days do I have to report a defective item?",
    "What law gives me the right to report a wrong item?",
    "How much will you refund if you send a wrong item?",
])
def test_no_merging_linked_actions_generic_returns_defect_or_refund_rules(question):
    assert wrong_delivery_question(question) is None


def test_signed_buyer_review_policy_keeps_menu_and_draft(channel_chat,pilot,monkeypatch):
    channel,store,sent,receive,session=channel_chat
    stamp=f"{channel}LastInboundAt"
    store.put(session,{**store.documents[session],stamp:datetime.now(timezone.utc)-timedelta(seconds=30),
                       "state":"browsing","cart":[{"variantId":"fake-standard","quantity":1}],
                       "customerDraft":{"deliveryNote":"Fictional preserved note"},
                       "selectedProductId":"fake-shade","lastShownProductIds":["fake-shade"]})
    before = deepcopy(store.documents[session])
    sender,=(path for path in store.documents if path.startswith(f"{channel}Conversations/") and path.count("/")==1)
    menu={"existing":{"text":"show products"}}
    expiry=datetime.now(timezone.utc)+timedelta(minutes=5)
    store.put(sender,{**store.documents[sender],"menu":menu,"menuExpiresAt":expiry})
    monkeypatch.setattr(public_chat_service,"session_catalog",lambda *_:{
        "business":{"storefrontPolicyAnswers":{"returns":ITEM_RULE}},
        "products":[_listing("fake","A fictional shade")],
    })
    receive("public-wrong-delivery-review-fixture",LATN)
    reply=_reply_text(channel,sent)
    assert "review" in reply and "parcel label" in reply and "photo" in reply
    current=store.documents[session]
    assert current[stamp]>before[stamp]
    envelopes={stamp,"lastMessage","lastMessageRole","hiddenFromSellerInbox"}
    assert {k:v for k,v in current.items() if k not in envelopes}=={k:v for k,v in before.items() if k not in envelopes}
    assert (store.documents[sender]["menu"],store.documents[sender]["menuExpiresAt"])==(menu,expiry)
    assert not _orders(store)
    whatsapp_service.notify_seller_attention.assert_not_called()
