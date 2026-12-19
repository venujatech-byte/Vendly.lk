"""Independent actual local public queries for count-vs-package and checkout boundaries."""
from copy import deepcopy

import pytest

from app.services import public_chat_service as service
from app.services.shopping_stock_count import stock_count_locale
from scripts import replay_lk_storefront as h
from test_guest_checkout_courier_availability import SESSION_DOC, business_state, checkout, checkout_preview, say
from test_meta_category_menu_retry import _payloads, signed_local
from test_meta_saved_stock_notice import _outbound_text
from test_whatsapp_pilot import pilot


PACK="Palu Travel Bottle box eke thiyena count eka kiyanna puluwanda?"
LITERAL="How many caps come in the box with Palu Travel Bottle?"
PLAIN="Is Palu Travel Bottle Red option in stock?"
NEGATIVE="I only need to know if the Red option is available. Don't tell me the exact stock count."
PURCHASE="Can I order four Palu Travel Bottles? What is the stock count?"


def fixture():
    item={"id":"bottle","name":"Palu Travel Bottle","description":"In the box: one bottle and two caps.",
          "categoryName":"Travel Bottles","availableStock":17,"stockStatus":"in-stock","sellingPriceMinor":325200,
          "variants":[{"id":"red-1","size":"Red","sku":"T-R04","availableStock":17,"stockStatus":"in-stock",
                       "sellingPriceMinor":325200,"weightGrams":500}],"weightGrams":500}
    return {"business":{"name":"Fictional scope shop","status":"active","currency":"LKR"},"products":[item],
            "selectedProductId":"bottle","detailProductId":"bottle","shownProductIds":["bottle"],
            "customerDraft":{"deliveryNote":"Fictional preserved note"}}


@pytest.mark.parametrize("question", [PACK,LITERAL,PLAIN,NEGATIVE,PURCHASE])
def test_actual_other_count_like_requests_do_not_get_private_inventory_refusal(question):
    locale="si-Latn" if question==PACK else "en"
    case={"id":"independent-stock-count-intent","locale":locale,"question":question,"intent":"buyer-option",
          "fixture":"fictional","expect":{"outcome":"supported","facts":[],"mutation":"none"}}
    with h.Replay() as replay:
        result=replay.case(case,fixture())
        row=replay.store.documents[h.SESSION_DOC]
        assert result["http"]==200 and not replay.network_attempts and not replay.domain_attempts
        print(f"{question!r}: {result['action']!r} {result['reply']!r}; state={row['state']!r}, cart={row['cart']!r}")
        assert stock_count_locale(question) is None
        assert not any(t in result["reply"] for t in ("share exact stock counts", "Hariyata stock count eka"))
        if question == PACK:
            assert "one bottle and two caps" in result["reply"]
        if question!=PURCHASE:
            assert not row["cart"] and row["customerDraft"]==fixture()["customerDraft"]


def test_private_count_does_not_change_actual_pending_quote(checkout):
    client, store, variant, courier, _=checkout
    checkout_preview(client,store,courier)
    old=deepcopy(store.documents[SESSION_DOC]); business=business_state(store)
    status,reply=say(client,"How many units of Synthetic Parcel are left in stock?")
    new=store.documents[SESSION_DOC]
    assert status==200 and reply["action"]=="confirm-order" and not reply.get("order")
    assert "share exact stock counts" not in reply["message"]
    assert all(new.get(k)==old.get(k) for k in ("cart","state","checkoutQuote","customerDraft","orderId"))
    assert business_state(store)==business
    print(f"Actual live quote LKR276.62 preserved: {reply['message']!r}")


@pytest.mark.parametrize("question", [PACK, PURCHASE])
def test_signed_package_or_purchase_turn_is_not_taken_by_stock_count(signed_local, monkeypatch, question):
    channel, store, sent, receive, _answer, _sender, session = signed_local
    seed = fixture()
    monkeypatch.setattr(service, "session_catalog", lambda *_: {
        "business": seed["business"], "products": seed["products"],
    })
    before = deepcopy(store.documents[session])
    assert receive("ordinary-count-contrast", question).status_code == 200
    payload, = _payloads(sent)
    reply = _outbound_text(payload)
    assert not any(t in reply for t in ("share exact stock counts", "Hariyata stock count eka"))
    if question == PACK:
        assert "one bottle and two caps" in reply
    assert all(store.documents[session].get(key) == before.get(key)
               for key in ("cart", "customerDraft", "orderId", "paymentReceiptDraft"))
    print(f"{channel}: {question!r}: {reply!r}")
