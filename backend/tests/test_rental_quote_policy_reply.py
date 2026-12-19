"""A public rental quote policy does not advance checkout or reserve stock."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import pytest

from app.services import public_chat_service, whatsapp_service
from app.services.rental_quote_policy_reply import public_rental_quote_reply, rental_quote_hold_question
from test_meta_read_only_guards import _reply_text, channel_chat
from test_pickup_feasibility_gate import ask
from test_private_bank_replies import PATH, bank_app
from test_whatsapp_pilot import pilot


RULE = "A rental quotation does not hold a unit; seller confirmation is required."
BILLING = "The Harbor Tray rental is quoted per calendar day, not per 24-hour block."
OLD = "Ganang quote ekak awe. Mame unit eka already hold da hithanna puluwanda?"
SL = "Rental quote eka labunama unit eka hold wenawada, shop eken confirm karanna oneda?"
SI = "කුලී quotation එකක් ලැබුණාම භාණ්ඩය වෙන් වෙනවද, නැත්නම් කඩෙන් තහවුරු කරන්න ඕනෙද?"
TA = "வாடகைக்கான விலை மதிப்பீடு வந்தாலே பொருள் ஒதுக்கப்படுமா, கடையின் உறுதிப்படுத்தல் வேண்டுமா?"
EN = "Does an emailed rental quote put a unit on hold for a day?"


@pytest.mark.parametrize(("question","locale","implicit"), [
    (SL,"si-Latn",False),(SI,"si",False),(TA,"ta",False),(EN,"en",False),(OLD,"si-Latn",True),
    ("Does receiving a rental price estimate automatically reserve an item?","en",False),
])
def test_whole_public_quote_question(question,locale,implicit):
    assert rental_quote_hold_question(question) == (locale,implicit)


@pytest.mark.parametrize("question", [
    "Please hold my rental until Saturday.",
    "Does the rental quote reserve it? Confirm the booking for me.",
    "Does a rental quote hold a unit? Ask the seller to reserve one.",
    "Does a rental quote hold a unit or do I need to pay a deposit?",
    "What happens to rental returns after the clock passes 17:30?",
    "Does your alert reserve a rental unit?",
    "Is my quote VD-81631 already reserved?",
    "How can I get the shipping quote for this rental?",
    "What are the pickup hours for the rental stand?",
    "The quote arrived, is my order confirmed?",
    "Does a rental quote put a unit?",
    "How long after seller confirmation do you actually hold my rental?",
])
def test_real_requests_other_terms_and_unrelated_holds_stay_outside(question):
    assert rental_quote_hold_question(question) is None


@pytest.mark.parametrize(("faq","known"), [
    (RULE,True),
    (BILLING+" "+RULE,True),
    ("Rental is quoted per calendar day, not per a 24–hour block. "+RULE,True),
    (BILLING,False),
    (BILLING+" A rental quote automatically blocks an item until the seller calls. "+RULE,False),
    (BILLING+" A quote guarantees the reservation. "+RULE,False),
    (BILLING.rstrip(".")+"; a quote automatically blocks the stock. "+RULE,False),
    ("Quote blocks the Harbor Tray rental is quoted per calendar day, not per 24-hour block. "+RULE,False),
    (BILLING+" "+RULE+" However, this does not apply on Sundays.",False),
    ("A price quote for a rental does not reserve a unit. The shop must explicitly confirm the booking.",True),
    ("For rentals, a quote does not reserve any item unless the seller confirms the booking.",True),
    (" The Mango Trolley rental is billed per calendar day. "
     "A quotation does not hold a unit; confirmation from the seller is required.",True),
    ("No seller terms on holds.",False),
    ("A quote does not hold a unit; seller confirmation is required.",False),
    ("A rental quotation does not hold a unit.",False),
    ("A rental quotation does not hold a unit; written seller confirmation is required.",False),
    (RULE+" An earlier booking policy promised a rental quote automatically holds a unit.",False),
    (RULE+" Once quoted, the item is held automatically.",False),
    (RULE+" The reservation is guaranteed without separate confirmation.",False),
    (RULE+" However, this doesn't apply at holidays.",False),
    (RULE+" This applies only to quotes obtained on Fridays.",False),
    ("Rental information is in a brochure. We stock bags. The counter opens at lunch. "
     "A quote does not hold a unit; seller confirmation is required.",False),
    ("Old terms, before July. "+RULE,False),
    ("A rental estimate is priced per calendar day. Retail quotes are separate. "
     "A quote does not hold a unit; seller confirmation is required.",False),
    ("For the short trolley only, a rental quote does not hold a unit; seller confirmation is required.",False),
])
def test_published_scope_and_confirmation_are_both_needed(faq,known):
    answer=public_rental_quote_reply(faq,implicit=False,locale="en")
    assert ("does not hold a unit" in answer and "confirmation is required" in answer) == known
    assert ("can’t confirm" in answer) != known
    assert not any(value in answer for value in ("July","holidays","written","short trolley"))


def test_implicit_public_question_does_not_guess_a_rental_or_a_particular_unit():
    assert public_rental_quote_reply("Delivery estimates are available.",implicit=True,locale="en") is None
    answer=public_rental_quote_reply(RULE,implicit=True,locale="en")
    assert answer.startswith("If you mean a rental:") and "Seller confirmation is required" in answer
    uncertain=public_rental_quote_reply("Rentals are by the day.",implicit=True,locale="en")
    assert uncertain.startswith("If you mean a rental:") and "can’t confirm" in uncertain


@pytest.mark.parametrize(("question","faq","locale","answer"), [
    (SL,RULE,"si","Reservation eka shop eken confirm karanna one"),
    (OLD,BILLING+" "+RULE,"si","Reservation eka shop eken confirm karanna one"),
    (TA,BILLING+" "+RULE,"ta","ஒதுக்கீட்டைக் கடை உறுதிசெய்ய வேண்டும்"),
    (EN,BILLING+" A quote blocks stock until payment. "+RULE,"en","can’t confirm"),
    (OLD,RULE,"si","Rental ekak gana nam"),
    (SI,RULE,"si","වෙන් කිරීම කඩෙන් තහවුරු කරන්න ඕනේ"),
    (TA,RULE,"ta","ஒதுக்கீட்டைக் கடை உறுதிசெய்ய வேண்டும்"),
    (EN,"We rent by the day.","en","can’t confirm"),
    (TA,RULE+" An existing quote automatically holds a rental unit.","ta","உறுதிப்படுத்த முடியவில்லை"),
])
def test_actual_flask_policy_reply_does_not_enter_checkout_or_ai(bank_app, monkeypatch, question, faq, locale, answer):
    client,store,business,provider,place_order=bank_app
    business.update(storefrontFaq=faq,storefrontPolicyAnswers={
        "returns":"The seller checks returns independently.",
        "openingHours":"Pickup at the Mallow Gate branch is available Saturdays."
    })
    guard=Mock(side_effect=AssertionError("Published quote terms cannot look up an order, quote delivery, or notify"))
    for name in ("latest_order_for_session","delivery_quote","notify_seller_attention"):
        monkeypatch.setattr(public_chat_service,name,guard)
    before={"state":"browsing","cart":[{"variantId":"v-buds","quantity":2}],
            "customerDraft":{"address":{"line1":"Synthetic private draft"}},
            "recentTurns":[{"role":"customer","text":"Any mugs?","aiHistoryVersion":1}]}
    store.put(PATH,{**store.documents[PATH],**deepcopy(before)})
    response=ask(client,question,cart=[])
    assert response.status_code==200 and response.headers["Cache-Control"]=="no-store"
    data=response.get_json()
    assert data["action"]=="conversation" and data["readOnlyMenu"] and data["language"]==locale
    assert answer in data["message"]
    assert not ({"order","offerSeller","cart","customerDraft","suggestions"} & data.keys())
    assert all(store.documents[PATH].get(k)==v for k,v in before.items())
    assert all(term not in response.get_data(as_text=True) for term in (
        "Synthetic private draft", "Mallow Gate", "LKR", "Harbor Tray", "24-hour", "calendar day",
    ))
    guard.assert_not_called()
    place_order.assert_not_called()
    provider.assert_not_called()


def test_signed_public_quote_policy_preserves_current_menu(channel_chat,monkeypatch):
    channel,store,sent,receive,session=channel_chat
    sender,=(path for path in store.documents if path.startswith(f"{channel}Conversations/") and path.count("/")==1)
    menu={"synthetic-published-products":{"text":"show products"}}
    expires=datetime.now(timezone.utc)+timedelta(minutes=5)
    store.put(sender,{**store.documents[sender],"menu":menu,"menuExpiresAt":expires})
    initial=deepcopy(store.documents[session])
    monkeypatch.setattr(public_chat_service,"session_catalog",lambda *_:{
        "business":{"name":"Synthetic Rental Seller","storefrontFaq":RULE},"products":[]})
    receive("signed-public-rental-quote",OLD)
    answer=_reply_text(channel,sent)
    assert "confirm karanna one" in answer and "hold wenne na" in answer
    assert (store.documents[sender]["menu"],store.documents[sender]["menuExpiresAt"])==(menu,expires)
    assert all(store.documents[session].get(field)==initial.get(field) for field in (
        "state","status","cart","customerDraft","recentTurns","orderId","replyLocale",
    ))
    whatsapp_service.notify_seller_attention.assert_not_called()
