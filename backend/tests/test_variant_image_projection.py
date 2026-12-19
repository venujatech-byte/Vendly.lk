"""An ordinary image upload must not rewrite current stock or cost projections."""
from copy import deepcopy
from io import BytesIO
import json
from unittest.mock import Mock

import pytest

from app import create_app
from app.api import products, public
from app.services import media_service, public_catalog_service
from firestore_memory import MemoryFirestore

SHOP = "fictional-image-interleave"
BUSINESS = f"businesses/{SHOP}"
PRODUCTS = f"/api/v1/{BUSINESS}/products"
STORE = f"/api/v1/public/stores/{SHOP}"
REVISION = f"{BUSINESS}/_cacheVersions/products"
HEADERS = {"Authorization": "Bearer fictional-inventory-owner"}
IMAGE = {"url": "https://example.test/media/fictional-variant-photo.png",
         "path": "vendly/fictional-variant-photo", "type": "image"}
FIXTURE = {
    "name": "Fictional Embossed Case", "costPrice": "41.21", "sellingPrice": "125.35",
    "weightKg": "0.600", "hasSizes": True, "variants": [
        {"size":"Compact","sku":"TEST-COMPACT","barcode":"TEST-COMPACT-BAR","stock":3,
         "costPrice":"41.21","sellingPrice":"125.35"},
        {"size":"Wide","sku":"TEST-WIDE","barcode":"TEST-WIDE-BAR","stock":4,
         "costPrice":"43.22","sellingPrice":"135.55"},
    ],
}


@pytest.fixture
def own_shop(monkeypatch):
    store = MemoryFirestore()
    store.put(BUSINESS, {"name":"Fictional Shop","shortCode":SHOP,"status":"active","currency":"LKR"})
    store.put(f"{BUSINESS}/members/fictional-owner",{"role":"owner","status":"active"})
    store.put(f"shortLinks/{SHOP}",{"type":"store","status":"active","businessId":SHOP})
    monkeypatch.setattr("app.initialize_firebase", Mock())
    monkeypatch.setattr("app.core.config.load_dotenv", Mock())
    monkeypatch.setattr("app.core.auth.firebase_auth.verify_id_token", Mock(return_value={"uid":"fictional-owner"}))
    monkeypatch.setattr("app.core.authorization.get_firestore_client", lambda: store.client)
    monkeypatch.setattr(products,"get_firestore_client",lambda:store.client)
    monkeypatch.setattr(products,"bump_analytics_version",Mock())
    monkeypatch.setattr(public,"get_firestore_client",lambda:store.client)
    monkeypatch.setattr(public_catalog_service,"_STORE_CACHE",{})
    app=create_app({"TESTING":True,"AI_PROVIDER":"none","SHOPPING_VECTOR_AUTO_REFRESH":False,
                    "RATELIMIT_STORAGE_URI":"memory://"})
    result=app.test_client().post(PRODUCTS,headers=HEADERS,json=FIXTURE)
    assert result.status_code==201,result.json
    return app,store,result.json["product"]


def image_route(app, product_id, variant_id):
    png=BytesIO(b"\x89PNG\r\n\x1a\nfictional-image")
    return app.test_client().post(f"{PRODUCTS}/{product_id}/variants/{variant_id}/image",headers=HEADERS,
                                  data={"file":(png,"fictional.png")})


def stock_route(app, product_id, variant_id, change):
    reply=app.test_client().post(f"{PRODUCTS}/{product_id}/variants/{variant_id}/adjust-stock",
                                 headers=HEADERS,json={"quantityChange":change,"reason":"Fictional stock verification",
                                                        "removalType":"damaged"})
    assert reply.status_code==200,reply.json
    return reply.json["product"]


def stock_sources(app, store, product_id, variant_id):
    raw_product = store.documents[f"{BUSINESS}/products/{product_id}"]
    variant = store.documents[f"{BUSINESS}/productVariants/{variant_id}"]
    public_reply=app.test_client().get(STORE)
    assert public_reply.status_code==200,public_reply.json
    projected=next(row["variants"] for row in public_reply.json["products"] if row["id"]==product_id)
    return {"productAvailable":raw_product["availableStock"],"variantAvailable":variant["stockAvailable"],
            "summaries":[{"id":row["id"],"stockAvailable":row["stockAvailable"],
                          "price":row["sellingPriceMinor"],"cost":row["costPriceMinor"],
                          "lots":[(lot["quantity"],lot["unitCostMinor"],type(lot["createdAt"]).__name__)
                                  for lot in row["inventoryBatches"]]}
                         for row in raw_product["variantSummaries"]],
            "publicVariantIds":[row["id"] for row in projected]}


def test_authenticated_image_upload_preserves_stock_adjustment_during_storage(own_shop,monkeypatch):
    app,store,product=own_shop
    pid=product["id"]
    target,other=(row["id"] for row in product["variantSummaries"])
    before=stock_sources(app,store,pid,target)
    old_revision=store.documents[REVISION]["revision"]
    stock = {}

    def upload(_file,business_id,product_id,*_):
        assert (business_id,product_id)==(SHOP,pid)
        stock_route(app,pid,target,-3)
        stock["raw"]=deepcopy(store.documents[f"{BUSINESS}/products/{pid}"]["variantSummaries"])
        stock["candidate_revision"]=store.documents[REVISION]["revision"]
        stock["summary"]=stock_sources(app,store,pid,target)
        return IMAGE

    uploader=Mock(side_effect=upload)
    monkeypatch.setattr(media_service,"upload_to_cloudinary",uploader)
    result=image_route(app,pid,target)
    assert result.status_code==201,result.json
    after=stock_sources(app,store,pid,target)
    print("IMAGE_STOCK_PROOF "+json.dumps({"before":before,"afterStockBeforeImage":stock["summary"],
                                           "afterImage":after},ensure_ascii=False))
    assert store.documents[REVISION]["revision"] not in {old_revision,stock["candidate_revision"]}
    assert after==stock["summary"]
    assert after["publicVariantIds"]==[other] and after["variantAvailable"]==0
    summaries=store.documents[f"{BUSINESS}/products/{pid}"]["variantSummaries"]
    assert summaries==[{**stock["raw"][0],"imageUrl":IMAGE["url"]},stock["raw"][1]]
    uploader.assert_called_once()


def test_upload_once_then_fresh_summary_on_commit_retry(own_shop,monkeypatch):
    app,store,product=own_shop
    pid=product["id"]
    target=product["variantSummaries"][0]["id"]
    product_path=f"{BUSINESS}/products/{pid}"
    variant_path=f"{BUSINESS}/productVariants/{target}"
    latest={}

    def concurrently_receive(_database):
        stock_route(app,pid,target,2)
        latest["summary"]=deepcopy(store.documents[product_path]["variantSummaries"])
        latest["variant"]=deepcopy(store.documents[variant_path])

    def upload(_file,business_id,product_id,*_):
        assert (business_id,product_id)==(SHOP,pid)
        # Race the Firestore write, not just the external upload.
        store.before_commit=concurrently_receive
        return IMAGE

    uploader=Mock(side_effect=upload)
    monkeypatch.setattr(media_service,"upload_to_cloudinary",uploader)
    attempts,commits=store.attempts,store.commits
    saved=image_route(app,pid,target)
    assert saved.status_code==201,saved.json
    assert store.attempts == attempts + 3  # upload commit conflicts, stock commits, upload retries
    assert store.commits == commits + 2
    assert store.documents[product_path]["variantSummaries"]==[
        {**latest["summary"][0],"imageUrl":IMAGE["url"]},latest["summary"][1],
    ]
    after=deepcopy(store.documents[variant_path])
    after.pop("updatedAt",None)
    latest["variant"].pop("updatedAt",None)
    assert after=={**latest["variant"],"imageUrl":IMAGE["url"],"imagePath":IMAGE["path"]}
    assert after["stockAvailable"]==5 and len(after["inventoryBatches"])==2
    buyer=app.test_client().get(STORE).json["products"][0]
    assert [row["imageUrl"] for row in buyer["variants"]]==[IMAGE["url"],""]
    uploader.assert_called_once()


def test_option_removed_during_upload_never_writes_an_image_or_own_revision(own_shop,monkeypatch):
    app,store,product=own_shop
    pid=product["id"]
    removed,remaining=(row["id"] for row in product["variantSummaries"])
    observed={}

    def upload(_file,business_id,product_id,*_):
        assert (business_id,product_id)==(SHOP,pid)
        current=deepcopy(FIXTURE)
        current["variants"]=[{**current["variants"][1],"id":remaining}]
        reply=app.test_client().patch(f"{PRODUCTS}/{pid}",headers=HEADERS,json=current)
        assert reply.status_code==200,reply.json
        observed["documents"]=deepcopy(store.documents)
        return IMAGE

    uploader=Mock(side_effect=upload)
    monkeypatch.setattr(media_service,"upload_to_cloudinary",uploader)
    response=image_route(app,pid,removed)
    assert response.status_code==404 and response.json["error"]["code"]=="variant_not_found",response.json
    assert store.documents==observed["documents"]
    uploader.assert_called_once()


@pytest.mark.parametrize("kind",["missing-summary","duplicate-target-summary","inactive-variant"])
def test_ambiguous_or_inactive_variant_is_not_uploaded(own_shop,monkeypatch,kind):
    app,store,product=own_shop
    pid=product["id"]
    target=product["variantSummaries"][0]["id"]
    if kind=="inactive-variant":
        path=f"{BUSINESS}/productVariants/{target}"
        store.put(path,{**store.documents[path],"status":"archived"})
        expected_status,expected_code=404,"variant_not_found"
    else:
        path=f"{BUSINESS}/products/{pid}"
        raw=deepcopy(store.documents[path])
        rows=raw["variantSummaries"]
        if kind=="missing-summary":
            rows.pop(0)
        else:
            rows.append(deepcopy(rows[0]))
        store.put(path,raw)
        expected_status,expected_code=409,"variant_summary_changed"
    before=deepcopy(store.documents)
    uploader=Mock(return_value=IMAGE)
    monkeypatch.setattr(media_service,"upload_to_cloudinary",uploader)
    reply=image_route(app,pid,target)
    assert (reply.status_code,reply.json["error"]["code"])==(expected_status,expected_code)
    assert store.documents==before
    uploader.assert_not_called()


def test_current_active_variant_still_accepts_image_on_a_draft_product(own_shop,monkeypatch):
    app,store,product=own_shop
    pid=product["id"]
    target=product["variantSummaries"][0]["id"]
    saved=app.test_client().patch(f"{PRODUCTS}/{pid}",headers=HEADERS,json={"status":"draft"})
    assert saved.status_code==200,saved.json
    uploader=Mock(return_value=IMAGE)
    monkeypatch.setattr(media_service,"upload_to_cloudinary",uploader)
    reply=image_route(app,pid,target)
    assert reply.status_code==201 and reply.json["product"]["status"]=="draft"
    assert store.documents[f"{BUSINESS}/productVariants/{target}"]["imagePath"]==IMAGE["path"]
    uploader.assert_called_once()
