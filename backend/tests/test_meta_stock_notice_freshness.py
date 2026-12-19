"""Queued stock notices always recheck the one exact public seller offer."""
from datetime import datetime, timedelta, timezone
import json

from google.api_core.exceptions import PermissionDenied
import pytest

from app.services import public_chat_service as service
from app.services.public_catalog_service import public_product
from app.services.queued_stock_offer import STOCK_WATCH_CLAIM
from test_meta_category_menu_retry import NEW, _accepted, _event, _payload_menu, _rate_limited, _text, signed_local
from test_meta_saved_stock_notice import NOTICE, _sent_texts, _watch
from test_whatsapp_pilot import pilot  # fixture dependency


SHOP = "businesses/pilot"
PRODUCT = f"{SHOP}/products/buds"
VARIANT = f"{SHOP}/productVariants/v-buds"
LINK = "shortLinks/pilot-store"


@pytest.mark.parametrize("change", [
    "unchanged", "aggregate sellout", "variant sellout", "price above cap", "price still below cap",
    "published evidence changed", "archived", "replaced variant", "closed store link", "currency changed",
    "seller currency missing", "product currency conflict", "variant currency conflict",
    "watch expired", "cannot read current variant",
])
def test_old_category_stock_notice_uses_only_fresh_exact_public_offer(signed_local, monkeypatch, change):
    channel, store, sent, receive, answer, sender, session = signed_local
    _watch(store, session)
    oldest = "synthetic-stock-listing-refused"
    sent.return_value = _rate_limited()
    assert receive(oldest, NEW).status_code == 503
    assert _event(store, sender, channel, oldest)["categoryMenuRejected"] is True
    assert sent.call_count == 1 and not _sent_texts(sent).count(NOTICE)
    old_controls = _payload_menu(sent)
    current_claim = dict(store.documents[session][STOCK_WATCH_CLAIM])
    assert current_claim["variantId"] == "v-buds" and current_claim["priceMinor"] == 450000
    assert current_claim["ceilingMinor"] == 500000

    def update(path, **values):
        store.client.document(path).update(values)

    if change == "aggregate sellout":
        update(PRODUCT, availableStock=0, stockStatus="out-of-stock")
    elif change == "variant sellout":
        update(VARIANT, stockAvailable=0, stockStatus="out-of-stock")
    elif change in {"price above cap", "price still below cap"}:
        amount = 520000 if change == "price above cap" else 480000
        update(PRODUCT, sellingPriceMinor=amount)
        update(VARIANT, sellingPriceMinor=amount)
    elif change == "published evidence changed":
        update(PRODUCT, description="Wired earbuds; no wireless connection.")
    elif change == "archived":
        update(PRODUCT, status="archived")
    elif change == "replaced variant":
        store.put(f"{SHOP}/productVariants/different-saleable", {**store.documents[VARIANT]})
        store.client.document(VARIANT).delete()
    elif change == "currency changed":
        update(SHOP, currency="USD")
    elif change == "seller currency missing":
        store.put(SHOP, {key: value for key, value in store.documents[SHOP].items() if key != "currency"})
    elif change == "product currency conflict":
        update(PRODUCT, currency="USD")
    elif change == "variant currency conflict":
        update(VARIANT, currency="USD")
    elif change == "watch expired":
        claim = {**current_claim, "expiresAt": datetime.now(timezone.utc) - timedelta(seconds=2)}
        update(session, **{STOCK_WATCH_CLAIM: claim})

    sent.reset_mock()
    sent.return_value = _accepted()
    assert receive("synthetic-stock-listing-later", "Hi").status_code == 200
    assert _payload_menu(sent) and _payload_menu(sent).isdisjoint(old_controls)
    active = tuple(store.documents[sender][key] for key in ("menu", "menuExpiresAt", "menuProviderAccepted"))
    read_log = []
    rpc = store.client._firestore_api_internal.batch_get_documents
    get_documents = rpc.side_effect

    def record_projected_request(request, **kwargs):
        projection = request.get("mask")
        mask = set(projection.field_paths) if projection else set()
        for ref in request["documents"]:
            path = ref.split("/documents/", 1)[-1]
            if path in {SHOP, PRODUCT, VARIANT, LINK} and mask:
                read_log.append((path, mask))
                if path == LINK and change == "closed store link":
                    # Webhook admission verified the link; a seller closed it
                    # before the separately projected typed-dispatch check.
                    store.put(LINK, {**store.documents[LINK], "status": "inactive"})
                if path == VARIANT and change == "cannot read current variant":
                    raise PermissionDenied("fictional unavailable current product projection")
        return get_documents(request, **kwargs)

    monkeypatch.setattr(rpc, "side_effect", record_projected_request)
    monkeypatch.setattr(service, "session_catalog", lambda *_: pytest.fail("Retry must not query the store catalogue"))
    sent.reset_mock()
    assert receive(oldest, NEW).status_code == 200
    assert _text(answer) == [NEW, "Hi"]
    assert not _payload_menu(sent) and tuple(store.documents[sender][key]
               for key in ("menu", "menuExpiresAt", "menuProviderAccepted")) == active
    assert current_claim["claimId"] not in json.dumps(_sent_texts(sent))
    allowed = {
        SHOP: {"status", "currency", "shortCode"}, LINK: {"status", "type", "businessId"},
        PRODUCT: {"status", "currency", "availableStock", "stockStatus", "name", "categoryName", "description",
                  "aiDescription", "productSize", "brand", "colourName"},
        VARIANT: {"productId", "status", "currency", "stockAvailable", "stockStatus", "sellingPriceMinor", "size", "sku"},
    }
    assert all(mask == allowed[path] for path, mask in read_log)
    if change == "watch expired":
        assert not read_log
    else:
        assert read_log and read_log[0][0] == SHOP
    if change == "unchanged":
        assert store.documents[SHOP]["currency"] == "LKR"
        assert "currency" not in store.documents[PRODUCT] and "currency" not in store.documents[VARIANT]
        assert _sent_texts(sent) == [NOTICE]
        assert [path for path, _ in read_log] == [SHOP, LINK, PRODUCT, VARIANT]
    else:
        sent.assert_not_called()


def test_legacy_listing_without_bound_saleable_variant_does_not_consume_watch(signed_local, monkeypatch):
    _channel, store, sent, receive, _answer, _sender, session = signed_local
    watch = _watch(store, session)
    catalogue = service.session_catalog(None, None)
    product = next(item for item in catalogue["products"] if item["id"] == "buds")
    product["variants"] = []
    assert receive("synthetic-stock-legacy-only", "Runner Shoes").status_code == 200
    assert not any(NOTICE in text for text in _sent_texts(sent))
    assert store.documents[session]["availabilityWatch"] == watch
    assert not store.documents[session].get(STOCK_WATCH_CLAIM)
