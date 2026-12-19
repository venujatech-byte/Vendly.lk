"""Published store projection never authorizes a stale or unknown initial watch claim."""
import pytest

from app.services import public_catalog_service, public_chat_service as service
from app.services.queued_stock_offer import STOCK_WATCH_CLAIM
from test_meta_category_menu_retry import _payload_menu, _text, signed_local
from test_meta_saved_stock_notice import NOTICE, _sent_texts, _watch
from test_meta_stock_notice_freshness import LINK, PRODUCT, SHOP, VARIANT
from test_whatsapp_pilot import pilot  # fixture dependency


_REAL_SESSION_CATALOG = service.session_catalog


@pytest.mark.parametrize("change", [
    "known LKR", "missing seller currency", "seller currency changed after catalogue",
    "variant currency conflict", "sold out after catalogue", "repriced after catalogue",
])
def test_initial_claim_checks_fresh_authority_before_writing_notice(signed_local, monkeypatch, change):
    _channel, store, sent, receive, answer, _sender, session = signed_local
    watch = _watch(store, session)
    # Project the actual persisted seller products/variants through the real
    # public store implementation, including its LKR presentation default.
    for item_id in ("buds", "shoes"):
        item_path = f"{SHOP}/products/{item_id}"
        item = store.documents[item_path]
        summaries = [dict(store.documents[f"{SHOP}/productVariants/{variant['id']}"]) for variant in item["variants"]]
        store.put(item_path, {**item, "variantSummaries": summaries})
    if change == "missing seller currency":
        store.put(SHOP, {key: value for key, value in store.documents[SHOP].items() if key != "currency"})
    elif change == "variant currency conflict":
        store.client.document(VARIANT).update({"currency": "USD"})

    observed = []
    monkeypatch.setattr(service, "get_public_store", public_catalog_service.get_public_store)
    monkeypatch.setattr(public_catalog_service, "_STORE_CACHE", {})

    def catalogue_then_seller_updates(database, chat):
        catalogue = _REAL_SESSION_CATALOG(database, chat)
        matched = service.availability_match(watch, catalogue["products"])
        assert matched and matched["id"] == "buds" and matched["sellingPriceMinor"] == 450000
        assert "currency" not in matched and "currency" not in matched["variants"][0]
        observed.append(catalogue["business"]["currency"])
        if change == "seller currency changed after catalogue":
            store.client.document(SHOP).update({"currency": "USD"})
        elif change == "sold out after catalogue":
            store.client.document(PRODUCT).update({"availableStock": 0, "stockStatus": "out-of-stock"})
            store.client.document(VARIANT).update({"stockAvailable": 0, "stockStatus": "out-of-stock"})
        elif change == "repriced after catalogue":
            store.client.document(VARIANT).update({"sellingPriceMinor": 520000})
        return catalogue

    monkeypatch.setattr(service, "session_catalog", catalogue_then_seller_updates)
    rpc = store.client._firestore_api_internal.batch_get_documents
    normal_get = rpc.side_effect
    projected_claim = []

    def see_claim_projection(request, **kwargs):
        mask = request.get("mask")
        if request.get("transaction") and mask:
            for ref in request["documents"]:
                path = ref.split("/documents/", 1)[-1]
                if path in {SHOP, LINK, PRODUCT, VARIANT}:
                    fields = set(mask.field_paths)
                    assert not {"variantSummaries", "costPriceMinor", "stockOnHand", "stockReserved", "inventoryBatches",
                                "bankDetails", "publicPhone"}.intersection(fields)
                    projected_claim.append(path)
        return normal_get(request, **kwargs)

    monkeypatch.setattr(rpc, "side_effect", see_claim_projection)
    assert receive("synthetic-stock-first-claim-authority", "Runner Shoes").status_code == 200
    assert observed == ["LKR"] and projected_claim[0] == SHOP
    assert _text(answer) == ["Runner Shoes"] and _payload_menu(sent)
    transcript = [row["message"] for path, row in store.documents.items()
                  if path.startswith(session + "/messages/") and row["role"] == "assistant"]
    if change == "known LKR":
        assert projected_claim == [SHOP, LINK, PRODUCT, VARIANT]
        assert store.documents[session]["availabilityWatch"] is None
        assert store.documents[session][STOCK_WATCH_CLAIM]["variantId"] == "v-buds"
        assert sum(t.count(NOTICE) for t in transcript) == 1
        assert _sent_texts(sent).count(NOTICE) == 1
    else:
        assert store.documents[session]["availabilityWatch"] == watch
        assert not store.documents[session].get(STOCK_WATCH_CLAIM)
        assert not any(NOTICE in text for text in [*transcript, *_sent_texts(sent)])
