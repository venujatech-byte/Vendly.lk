"""Synthetic exact swatch-price questions are listing facts, not sale quantities."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone

import pytest

from app.services import public_chat_service, whatsapp_service
from app.services.public_swatch_price import public_swatch_price_question, published_swatch_price_minor
from scripts import replay_lk_storefront as route
from test_meta_read_only_guards import _orders, _reply_text, channel_chat  # noqa: F401
from test_public_custom_colour_returns import ReadOnlyReplay, _listing
from test_whatsapp_pilot import pilot  # noqa: F401


CANONICAL = "The listing offers a 10 cm test swatch separately at LKR 125.50."
MATERIAL = "The posted price is LKR 980.40 per linear metre of Elara Linen."
EN = "How much is the 10 cm Elara Linen swatch, not the fabric per metre?"
SOLO = "How much is the 10 cm swatch?"
SI = "Elara Linen එකේ සෙන්ටිමීටර් 10 සාම්පල කැබැල්ල කීයද? මීටරයක මිල නෙවෙයි."
LATN = "Fabric eka balanna 10 cm sample swatch eka price eka kiyada, metre eke gana neme?"
TA = "Elara Linen-இன் 10 செ.மீ. துணி மாதிரிக்குத் தனி விலை என்ன?"
OLD_PRIVATE = "fictional-old-order-receipt-reference"
OLD_PRICE = "LKR 777.77"
HISTORY = [{"role":"assistant","text":f"Historical receipt {OLD_PRIVATE}; prior swatch price {OLD_PRICE}."}]


class HistoricReplay(ReadOnlyReplay):
    def __enter__(self):
        super().__enter__()
        class Memory(self.store_class):
            def put(self,path,data,*args,**kwargs):
                if path == route.SESSION_DOC and path not in self.documents:
                    data = {**data,"recentTurns":deepcopy(HISTORY)}
                return super().put(path,data,*args,**kwargs)
        self.store_class=Memory
        return self


def _seller_listing(primary,supplement="",currency=None):
    item=_listing("elara","Elara Linen",MATERIAL+" "+primary,supplement)
    if currency is not None:
        item["currency"]=currency
    return item


def _post(question,locale,primary,*,supplement="",business_currency="LKR",product_currency=None,
          selected="other",detail="other",shown=None,duplicate=False,unlisted=False):
    other=_listing("other","Elara Linen" if duplicate else "Noru Linen",
                   "A 10 cm fabric swatch is sold separately for LKR 215.10.")
    products=[other] if unlisted else [_seller_listing(primary,supplement,product_currency),other]
    shown=[p["id"] for p in products] if shown is None else shown
    fixture={"business":{"name":"Fictional textile shop","currency":business_currency},"products":products,
             "selectedProductId":selected,"detailProductId":detail,"shownProductIds":shown,
             "cart":[{"variantId":"other-standard","quantity":1}],
             "customerDraft":{"deliveryNote":"Fictional existing delivery note"}}
    case={"id":"swatch-fact","locale":locale,"fixture":"fictional","intent":"swatch_price",
          "question":question,"expect":{"outcome":"supported","facts":[],"mutation":"none",
                                        "actions":["conversation"],"productIds":[],"currentProductId":selected}}
    with HistoricReplay() as replay:
        result=replay.case(case,fixture)
        assert result["passed"],result
        assert replay.body["readOnlyMenu"] and not replay.calls
        assert not replay.domain_attempts and not replay.network_attempts
        saved=replay.store.documents[route.SESSION_DOC]
        for key in ("cart","customerDraft","selectedProductId","detailProductId"):
            assert saved[key]==fixture[key]
        assert saved["lastShownProductIds"]==shown and saved["recentTurns"]==HISTORY
        assert not saved.get("orderId") and not saved.get("checkoutQuote")
    assert OLD_PRIVATE not in result["reply"] and OLD_PRICE not in result["reply"]
    return result["reply"]


@pytest.mark.parametrize(("ask","locale","primary","amount"),[
    (EN,"en",CANONICAL,"LKR 125.50"),
    (SI,"si",CANONICAL,"LKR 125.50"),
    (TA,"ta","A 10 cm fabric swatch is sold separately for LKR 1,245.05.","LKR 1,245.05"),
    ("What is the separate price of the 100 mm swatch for Elara Linen?","en",
     "Separately priced sample: 100 mm test swatch for LKR 19.90.","LKR 19.90"),
    ("Elara Linen eke 10 cm swatch eka price eka kiyada?","si-Latn",CANONICAL,"LKR 125.50"),
])
def test_exact_price_locally_same_unit_each_locale(ask,locale,primary,amount):
    reply=_post(ask,locale,primary)
    assert amount in reply and "LKR 980.40" not in reply and "LKR 215.10" not in reply
    expected_size=public_swatch_price_question(ask)
    assert f"{expected_size.size} {expected_size.unit}" in reply


def test_only_current_unique_context_not_earlier_or_mixed_shortlist():
    assert "LKR 125.50" in _post(LATN,"si-Latn",CANONICAL,selected="elara",detail="elara",shown=["elara"])
    assert "thahawuru karanna ba" in _post(LATN,"si-Latn",CANONICAL,selected="elara",detail="other")
    assert "can’t confirm" in _post(SOLO,"en",CANONICAL,selected="elara",detail="elara")


@pytest.mark.parametrize("primary",[
    "",
    "The listing offers a 20 cm test swatch separately at LKR 125.50.",
    "The listing offers a 100 mm test swatch separately at LKR 125.50.",
    "The listing offers a 10 cm test swatch separately at USD 1.25.",
    "The listing offers a 10 cm test swatch separately at Rs 125.50.",
    "The listing offers a 10 cm test swatch separately at LKR 125.555.",
    "The listing offers a 10 cm test swatch separately at LKR 0.00.",
    "The listing offers a 10 cm test swatch separately at LKR 125.50 only with a metre purchase.",
    "There is a 10 cm sample but its price is not published.",
    "Example only. "+CANONICAL,
    CANONICAL+" However, this only applies for existing orders.",
    CANONICAL+" The 10 cm sample swatch has been withdrawn.",
    CANONICAL+" A 10 cm test swatch is sold separately for LKR 160.",
    CANONICAL+" A 10 cm test swatch is sold separately for USD 5.",
    CANONICAL+" Swatch price isn't published.",
])
def test_wrong_size_unit_currency_conflict_or_unsupported_primary_unknown(primary):
    request=public_swatch_price_question(EN)
    assert published_swatch_price_minor(_seller_listing(primary,CANONICAL),{"currency":"LKR"},request) is None
    assert "can’t confirm" in _post(EN,"en",primary,supplement=CANONICAL)


def test_absent_unlisted_ambiguous_and_non_lkr_terms_do_not_pick_an_amount():
    assert "உறுதிப்படுத்த முடியவில்லை" in _post(TA,"ta","A 10 cm swatch is available separately.",supplement=CANONICAL)
    assert "can’t confirm" in _post(EN,"en",CANONICAL,duplicate=True)
    assert "can’t confirm" in _post(EN,"en",CANONICAL,unlisted=True)
    assert "can’t confirm" in _post(EN,"en",CANONICAL,business_currency="USD")
    assert "can’t confirm" in _post(EN,"en",CANONICAL,product_currency="USD")


@pytest.mark.parametrize("question",[
    "How much to deliver a 10 cm swatch?",
    "Please add a 10 cm Elara Linen swatch to my order.",
    "What is my receipt for the 10 cm Elara Linen swatch?",
    "Can I return a 10 cm Elara Linen sample?",
    "What is the price of Elara Linen per metre?",
    "Is 148 cm roll width or the length that is cut?",
    "Can you cut 1.5 metres without delivery?",
    "What is the price of a 10 cm or 20 cm Elara Linen swatch?",
    "How much is the latest 10 cm swatch? Add it to my cart.",
    "How much is the 10 cm swatch in USD?",
    "How much is the 10 cm swatch if I order two metres?",
])
def test_no_checkout_shipping_currency_negotiation_or_compounds(question):
    assert public_swatch_price_question(question) is None


def test_signed_swatch_lookup_keeps_menu_and_draft(channel_chat,pilot,monkeypatch):
    channel,store,sent,receive,session=channel_chat
    stamp=f"{channel}LastInboundAt"
    store.put(session,{**store.documents[session],stamp:datetime.now(timezone.utc)-timedelta(seconds=30),
                       "state":"browsing","cart":[{"variantId":"other-standard","quantity":1}],
                       "selectedProductId":"elara","detailProductId":"elara","lastShownProductIds":["elara"],
                       "customerDraft":{"deliveryNote":"Fictional note"},"recentTurns":deepcopy(HISTORY)})
    before=deepcopy(store.documents[session])
    sender,=(path for path in store.documents if path.startswith(f"{channel}Conversations/") and path.count("/")==1)
    menu={"existing":{"text":"show products"}}
    expiry=datetime.now(timezone.utc)+timedelta(minutes=5)
    store.put(sender,{**store.documents[sender],"menu":menu,"menuExpiresAt":expiry})
    monkeypatch.setattr(public_chat_service,"session_catalog",lambda *_:{
        "business":{"currency":"LKR"},"products":[_seller_listing(CANONICAL)],
    })
    receive("public-swatch-read-only-fixture",LATN)
    reply=_reply_text(channel,sent)
    assert "10 cm swatch" in reply and "LKR 125.50" in reply and OLD_PRIVATE not in reply and OLD_PRICE not in reply
    current=store.documents[session]
    assert current[stamp]>before[stamp]
    envelopes={stamp,"lastMessage","lastMessageRole","hiddenFromSellerInbox"}
    assert {k:v for k,v in current.items() if k not in envelopes}=={k:v for k,v in before.items() if k not in envelopes}
    assert (store.documents[sender]["menu"],store.documents[sender]["menuExpiresAt"])==(menu,expiry)
    assert not _orders(store)
    whatsapp_service.notify_seller_attention.assert_not_called()
