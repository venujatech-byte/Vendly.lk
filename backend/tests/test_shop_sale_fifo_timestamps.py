"""Normal POS reversals preserve values while ordering the two saved arrival formats."""

from copy import deepcopy
from datetime import datetime, timezone
from unittest.mock import Mock

from google.api_core.datetime_helpers import DatetimeWithNanoseconds

from app import create_app
from app.api import products, shop_sales
from app.services.inventory_batches import restore_fifo_batches
from firestore_memory import MemoryFirestore
from scripts.replay_lk_storefront import offline_sockets


BUSINESS = "businesses/fictional-pos"
API = f"/api/v1/{BUSINESS}"
HEADERS = {"Authorization": "Bearer synthetic-pos-token"}


def test_created_stock_and_iso_restock_restore_through_the_seller_pos_void(monkeypatch):
    store = MemoryFirestore()
    store.put(BUSINESS, {"name": "Fictional POS", "status": "active"})
    store.put(f"{BUSINESS}/members/seller", {"role": "owner", "status": "active"})
    monkeypatch.setattr("app.initialize_firebase", Mock())
    monkeypatch.setattr("app.core.config.load_dotenv", Mock())
    monkeypatch.setattr("app.core.auth.firebase_auth.verify_id_token", Mock(return_value={"uid": "seller"}))
    monkeypatch.setattr("app.core.authorization.get_firestore_client", lambda: store.client)
    monkeypatch.setattr(products, "get_firestore_client", lambda: store.client)
    monkeypatch.setattr(shop_sales, "get_firestore_client", lambda: store.client)
    # The fake transport does not implement transform-only analytics increments.
    monkeypatch.setattr(products, "bump_analytics_version", Mock())
    monkeypatch.setattr(shop_sales, "bump_analytics_version", Mock())

    blocked = Mock()
    with offline_sockets(blocked):
        client = create_app({"TESTING": True, "AI_PROVIDER": "none", "RATELIMIT_STORAGE_URI": "memory://"}).test_client()
        response = client.post(f"{API}/products", headers=HEADERS, json={
            "name": "Fictional Copper Mug", "costPrice": "41.01", "sellingPrice": "75.51", "weightKg": "0.600",
            "variants": [{"sku": "SYNTH-POS", "barcode": "SYNTH-POS-BAR", "stock": 3}],
        })
        assert response.status_code == 201, response.json
        product = response.json["product"]
        variant_id = product["variantSummaries"][0]["id"]
        variant_path = f"{BUSINESS}/productVariants/{variant_id}"
        product_path = f"{BUSINESS}/products/{product['id']}"
        response = client.post(f"{API}/products/{product['id']}/variants/{variant_id}/adjust-stock",
                               headers=HEADERS, json={"quantityChange": 9, "unitCost": "69.08",
                                                       "reason": "Fictional supplier delivery"})
        assert response.status_code == 200, response.json
        initial = deepcopy(store.documents[variant_path]["inventoryBatches"])
        assert len(initial) == 2 and isinstance(initial[0]["createdAt"], datetime)
        assert isinstance(initial[1]["createdAt"], str)
        sold = client.post(f"{API}/shop-sales", headers=HEADERS, json={
            "items": [{"variantId": variant_id, "quantity": 5}], "paymentMethod": "cash", "discountAmount": "0.01",
        })
        assert sold.status_code == 201, sold.json
        sale = sold.json["shopSale"]
        assert sale["totalAmountMinor"] == 37754
        saved_sale_path = f"{BUSINESS}/shopSales/{sale['id']}"
        before = deepcopy(store.documents[saved_sale_path])
        frozen_lots = before["items"][0]["consumedBatches"]
        assert sum(batch["quantity"] * batch["unitCostMinor"] for batch in frozen_lots) == 26119
        assert store.documents[variant_path]["stockAvailable"] == 7

        voided = client.delete(f"{API}/shop-sales/{sale['id']}", headers=HEADERS)
        assert voided.status_code == 200 and voided.json["shopSale"]["status"] == "voided", voided.json
        final_variant = store.documents[variant_path]
        final_product = store.documents[product_path]
        final_lots = final_variant["inventoryBatches"]
        assert (final_variant["stockOnHand"], final_variant["stockAvailable"], final_variant["stockReserved"]) == (12, 12, 0)
        assert (final_product["totalStock"], final_product["availableStock"]) == (12, 12)
        assert final_product["variantSummaries"][0]["inventoryBatches"] == final_lots
        # POS already persists fifoOrder; compare every other original lot field, including the actual types.
        assert [{k: v for k, v in lot.items() if k != "fifoOrder"} for lot in final_lots] == initial
        assert [type(lot["createdAt"]) for lot in final_lots] == [type(lot["createdAt"]) for lot in initial]
        assert final_variant["costPriceMinor"] == final_product["costPriceMinor"] == 4101
        after = store.documents[saved_sale_path]
        assert all(after[k] == before[k] for k in ("items", "subtotalMinor", "discountTotalMinor", "totalAmountMinor"))
        frozen = deepcopy(store.documents)
        repeated = client.delete(f"{API}/shop-sales/{sale['id']}", headers=HEADERS)
        assert repeated.status_code == 409 and repeated.json["error"]["code"] == "shop_sale_already_voided"
        assert store.documents == frozen
    blocked.assert_not_called()


def lot(batch_id, at, ordinal, quantity=1):
    return {"batchId": batch_id, "createdAt": at, "fifoOrder": ordinal,
            "quantity": quantity, "initialQuantity": quantity, "unitCostMinor": 125}


def test_utc_equivalence_and_nanos_keep_original_fifo_order_and_stored_types():
    native = DatetimeWithNanoseconds(2026, 12, 1, tzinfo=timezone.utc, nanosecond=123456789)
    rows = [
        lot("native-same", native, 2),
        lot("offset-first", "2026-12-01T05:30:00.123456789+05:30", 0),
        lot("ascii-earlier", "2026-12-01T00:00:00.123456788Z", 6),
        lot("naive-utc-same", "2026-12-01T00:00:00.123456789", 3),
        lot("iso-later", "2026-12-01T00:00:00.123456790+00:00", 0),
    ]
    restored = restore_fifo_batches(rows[:2], rows[2:])
    assert restored == [rows[i] for i in (2, 1, 0, 3, 4)]
    assert restored[2]["createdAt"] is native


def test_invalid_arrivals_are_deterministic_without_replacing_recorded_values():
    a = lot("invalid-month", "2026-20-01T13:00:00+00:00", 2)
    b = lot("legacy-marker", "unknown-legacy-arrival", 1)
    c = lot("bad-type", {"legacy": True}, 1)
    valid = lot("known", "2026-12-01T12:00:00Z", 8)
    assert restore_fifo_batches([a, c], [b, valid]) == [valid, b, c, a]
