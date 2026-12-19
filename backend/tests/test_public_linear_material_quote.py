"""A seller-published measured material estimate is never a cart or cut."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone

import pytest

from app.services import public_chat_service, whatsapp_service
from app.services.public_linear_material_quote import public_linear_material_question, published_linear_material_quote
from scripts import replay_lk_storefront as route
from test_meta_read_only_guards import _orders, _reply_text, channel_chat  # noqa: F401
from test_public_custom_colour_returns import _listing
from test_public_swatch_price import HistoricReplay, HISTORY, OLD_PRIVATE, OLD_PRICE
from test_whatsapp_pilot import pilot  # noqa: F401


RATE = "The posted price is LKR 980.40 per linear metre of Elara Linen."
CUT = "Orders are cut in half-metre increments, with a 1 metre minimum."
SAMPLE = "The listing offers a 10 cm test swatch separately at LKR 125.50."
RULE = f"{RATE} {CUT}"
EN = "What's the material price for 1.5 linear metres of Elara Linen, excluding delivery?"
LATN = "Elara Linen eke 1.5 m cut eke redi gana witharai kiyada? Delivery eka epa."
SI = "Elara Linen රෙදි මීටර් 2.5කට රෙදිවල මිල විතරක් කීයද? ඩිලිවරි ගාස්තු ගණන් කරන්න එපා."
TA = "Elara Linen-க்கு 1.5 மீட்டர் துணியின் விலை மட்டும் என்ன? விநியோகக் கட்டணத்தைச் சேர்க்க வேண்டாம்."


def _post(question,locale,terms,*,extra="",seller_currency="LKR",item_currency=None,
          duplicate=False,unlisted=False):
    subject=_listing("elara","Elara Linen",terms,extra)
    if item_currency is not None:
        subject["currency"]=item_currency
    neighbor=_listing("other","Elara Linen" if duplicate else "Noru Linen",RULE.replace("Elara","Noru"))
    fixture={
        "business":{"name":"Fictional fabric seller","currency":seller_currency},
        "products":[neighbor] if unlisted else [subject,neighbor],
        "selectedProductId":"other","detailProductId":"other",
        "shownProductIds":["other"] if unlisted else ["other","elara"],
        "cart":[{"variantId":"other-standard","quantity":1}],"customerDraft":{"deliveryNote":"Fictional saved note"},
    }
    case={"id":"linear-material-quote","locale":locale,"fixture":"fictional","intent":"quoted_material_only",
          "question":question,"expect":{"outcome":"supported","facts":[],"mutation":"none",
                                        "actions":["conversation"],"productIds":[],"currentProductId":"other"}}
    with HistoricReplay() as replay:
        r=replay.case(case,fixture)
        assert r["passed"],r
        assert replay.body["readOnlyMenu"] and not replay.calls
        assert not replay.domain_attempts and not replay.network_attempts
        current=replay.store.documents[route.SESSION_DOC]
        for key in ("cart","customerDraft","selectedProductId","detailProductId"):
            assert current[key]==fixture[key]
        assert current["lastShownProductIds"]==fixture["shownProductIds"] and current["recentTurns"]==HISTORY
        assert not current.get("checkoutQuote") and not current.get("orderId")
    reply=r["reply"]
    assert all(marker not in reply for marker in (OLD_PRIVATE,OLD_PRICE,"LKR 125.50","2,495.25"))
    return reply


@pytest.mark.parametrize(("question","locale","terms","amount","details"),[
    (EN,"en",RULE+" "+SAMPLE,"LKR 1,470.60",("1.5 m","Material estimate","excluding delivery")),
    (LATN,"si-Latn",RULE,"LKR 1,470.60",("1.5 m","witharak","Delivery eka mekata athulath na")),
    (SI,"si",RULE.replace("980.40","1,040.20"),"LKR 2,600.50",("2.5","ඇස්තමේන්තු","ඩිලිවරි ගාස්තු නැතුව")),
    (TA,"ta",RULE,"LKR 1,470.60",("1.5 மீட்டர்","மதிப்பீடு","சேர்க்கப்படவில்லை")),
    (EN.replace("1.5","1"),"en",RULE,"LKR 980.40",("1 m","Material estimate")),
    (EN.replace("1.5","1.125"),"en",
     "LKR 2.00 per linear metre. Orders are cut in 0.125 metre increments, with a 1 metre minimum.",
     "LKR 2.25",("1.125 m","Material estimate")),
])
def test_exact_material_only_at_allowed_seller_length(question,locale,terms,amount,details):
    reply=_post(question,locale,terms)
    assert amount in reply and all(marker in reply for marker in details),reply
    assert "in stock" not in reply and "place your" not in reply


@pytest.mark.parametrize("source",[
    "",
    RATE,
    CUT,
    RATE.replace("linear","square")+" "+CUT,
    RATE.replace("per linear metre","per kilogram")+" "+CUT,
    RATE.replace("per linear metre","per metre")+" "+CUT,
    RATE.replace("LKR","USD")+" "+CUT,
    RATE.replace("LKR","Rs")+" "+CUT,
    RATE.replace("980.40","980.41")+" "+CUT,   # 1470.615 has no whole cent value.
    RATE.replace("980.40","980.400")+" "+CUT,
    RATE.replace("980.40","0.00")+" "+CUT,
    RATE.replace("Elara","Noru")+" "+CUT,
    RULE+" "+RATE.replace("980.40","1,045.20"),
    RULE+" Rate LKR 990 per m.",
    RULE+" Price LKR 890 per square metre.",
    RULE+" "+CUT.replace("a 1 metre","a 2 metre"),
    RULE+" However, a different rate applies to online orders.",
    "Example wording. "+RULE,
    RATE+" Orders are cut in half-metre increments, with a 0.75 metre minimum.",
    RATE+" The minimum cut is 1 metre.",
])
def test_missing_conflicting_untyped_or_non_cent_source_has_no_quote(source):
    question=public_linear_material_question(EN)
    fact=published_linear_material_quote(_listing("elara","Elara Linen",source,RULE),{"currency":"LKR"},question)
    assert fact.amount_minor is None and not fact.limitation
    assert "can’t confirm" in _post(EN,"en",source,extra=RULE)


def test_minimum_and_step_are_information_not_alternative_prices():
    lower=_post(EN.replace("1.5","0.5"),"en",RULE)
    off_step=_post(EN.replace("1.5","1.25"),"en",RULE)
    assert "minimum length of 1 m" in lower and "LKR" not in lower
    assert "0.5 m steps" in off_step and "LKR" not in off_step


def test_no_price_for_unlisted_duplicate_or_uncertain_currency_scope():
    assert "can’t confirm" in _post(EN,"en",RULE,duplicate=True)
    assert "can’t confirm" in _post(EN,"en",RULE,unlisted=True)
    assert "can’t confirm" in _post(EN,"en",RULE,seller_currency="USD")
    assert "can’t confirm" in _post(EN,"en",RULE,item_currency="USD")


@pytest.mark.parametrize("question",[
    "How much is the 10 cm Elara Linen swatch, not the fabric per metre?",
    "What is the material price for 1.5 linear metres of Elara Linen, including delivery?",
    "How much to deliver 1.5 metres of Elara Linen?",
    "What is the material price for 1.5 linear metres of this fabric, excluding delivery?",
    "Can you cut 1.5 metres of Elara Linen for me, without shipping?",
    EN+" Please add it to my cart now.",
    EN+" Will it fit my 3 metre window too?",
    EN.replace("Elara Linen","Elara Linen Blue variant"),
    EN.replace("1.5","0"),
    EN.replace("1.5","-1"),
    EN.replace("1.5","1.23456"),
    EN.replace("linear metres","square metres"),
    EN.replace("linear metres","kilograms"),
    EN.replace("Elara Linen","Elara Linen and Noru Linen"),
])
def test_no_cart_cuts_compounds_outside_units_or_contextual_product(question):
    assert public_linear_material_question(question) is None


def test_signed_material_estimate_preserves_menu_draft_and_history(channel_chat,pilot,monkeypatch):
    channel,store,sent,receive,session=channel_chat
    stamp=f"{channel}LastInboundAt"
    store.put(session,{**store.documents[session],stamp:datetime.now(timezone.utc)-timedelta(seconds=30),
                       "state":"browsing","cart":[{"variantId":"other-standard","quantity":1}],
                       "selectedProductId":"other","detailProductId":"other","lastShownProductIds":["other","elara"],
                       "customerDraft":{"deliveryNote":"Synthetic saved note"},"recentTurns":deepcopy(HISTORY)})
    before=deepcopy(store.documents[session])
    sender,=(path for path in store.documents if path.startswith(f"{channel}Conversations/") and path.count("/")==1)
    menu={"existing":{"text":"show products"}}
    expiry=datetime.now(timezone.utc)+timedelta(minutes=5)
    store.put(sender,{**store.documents[sender],"menu":menu,"menuExpiresAt":expiry})
    monkeypatch.setattr(public_chat_service,"session_catalog",lambda *_:{
        "business":{"currency":"LKR"},"products":[_listing("elara","Elara Linen",RULE)],
    })
    receive("public-linear-material-fixture",LATN)
    reply=_reply_text(channel,sent)
    assert "LKR 1,470.60" in reply and "witharak" in reply and OLD_PRIVATE not in reply and OLD_PRICE not in reply
    current=store.documents[session]
    assert current[stamp]>before[stamp]
    envelopes={stamp,"lastMessage","lastMessageRole","hiddenFromSellerInbox"}
    assert {k:v for k,v in current.items() if k not in envelopes}=={k:v for k,v in before.items() if k not in envelopes}
    assert (store.documents[sender]["menu"],store.documents[sender]["menuExpiresAt"])==(menu,expiry)
    assert not _orders(store)
    whatsapp_service.notify_seller_attention.assert_not_called()
