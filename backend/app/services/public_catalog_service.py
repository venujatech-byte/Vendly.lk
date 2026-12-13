import re
import time
from bisect import bisect_right
from operator import itemgetter

from app.core.errors import ApiError
from app.services.cache_revision_service import get_cache_revision
from app.services.product_service import PRODUCT_PAGE_SIZE, get_product, list_products

_STORE_CACHE = {}
_STORE_CACHE_TTL = 60  # seconds


def resolve_short_link(database, short_code, expected_type=None):
    snapshot = database.collection("shortLinks").document(short_code).get()

    if not snapshot.exists:
        raise ApiError("public_link_not_found", "This Vendly link is invalid.", 404)

    link = {"shortCode": snapshot.id, **snapshot.to_dict()}

    if link.get("status") != "active":
        raise ApiError("public_link_inactive", "This Vendly link is inactive.", 404)
    if expected_type and link.get("type") != expected_type:
        raise ApiError("public_link_not_found", "This Vendly link is invalid.", 404)

    return link


def public_variant(variant):
    return {
        "id": variant.get("id"),
        "size": variant.get("size", ""),
        "sku": variant.get("sku", ""),
        # Orders are priced and weighed from the variant, so the chatbot must
        # quote and total from the same numbers or its figures disagree with
        # the invoice.
        "sellingPriceMinor": variant.get("sellingPriceMinor", 0),
        "weightGrams": variant.get("weightGrams", 0),
        "availableStock": variant.get("stockAvailable", 0),
        "stockStatus": variant.get("stockStatus", "out-of-stock"),
        # Sellers photograph each colour or size separately in the product
        # form, and this dropped it - so the storefront showed the same picture
        # for every option and a customer choosing a colour could not see it.
        "imageUrl": variant.get("imageUrl", ""),
    }


def public_product(product):
    return {
        "id": product["id"],
        "shortCode": product.get("shortCode", ""),
        "name": product.get("name", ""),
        "colourName": product.get("colourName", ""),
        "colourHex": product.get("colourHex", ""),
        "productType": product.get("productType", ""),
        "categoryId": product.get("categoryId", ""),
        "categoryName": product.get("categoryName", ""),
        "brand": product.get("brand", ""),
        "description": product.get("description", ""),
        "aiDescription": product.get("aiDescription", ""),
        # Sellers record these as structured fields rather than prose, so
        # without them the chatbot cannot answer "what is the warranty?" no
        # matter how good the model is - the fact never leaves the database.
        "warrantyPeriodMonths": product.get("warrantyPeriodMonths", 0),
        "productSize": product.get("productSize", ""),
        "sellingPriceMinor": product.get("sellingPriceMinor", 0),
        "compareAtPriceMinor": product.get("compareAtPriceMinor", 0),
        "weightGrams": product.get("weightGrams", 0),
        "availableStock": product.get("availableStock", 0),
        "stockStatus": product.get("stockStatus", "out-of-stock"),
        "approvedReviewCount": product.get("approvedReviewCount", 0),
        "media": [
            {
                "type": item.get("type", "image"),
                "url": item.get("url", ""),
            }
            for item in product.get("media", [])
            if item.get("url")
        ],
        "hasSizes": product.get("hasSizes", False),
        "variants": [
            public_variant(variant)
            for variant in product.get("variantSummaries", [])
            if variant.get("stockAvailable", 0) > 0
        ],
    }


def customer_catalogue(payload):
    """Copy public product cards without exposing inventory counts."""
    if not isinstance(payload, dict):
        return payload
    result = dict(payload)
    stock = result.pop("availableStock", None)
    if stock is not None:
        result["inStock"] = stock > 0
    result.pop("stockStatus", None)
    for field in ("weightGrams", "unitWeightGrams", "lineWeightGrams"):
        result.pop(field, None)
    for key in ("product", "metadata"):
        if isinstance(result.get(key), dict):
            result[key] = customer_catalogue(result[key])
    for key in ("products", "variants", "messages", "cartSummary"):
        if isinstance(result.get(key), list):
            result[key] = [customer_catalogue(item) for item in result[key]]
    if result.get("role") == "assistant":
        for key in ("message", "text"):
            if isinstance(result.get(key), str):
                result[key] = redact_legacy_stock_text(result[key])
    return result


def redact_legacy_stock_text(text):
    """Remove explicit counts used by previous generated stock replies."""
    text = re.sub(
        r"\bOnly [\d,]+\s+(?:units?\s+)?(?:left in stock|in stock|available)\b",
        "The requested quantity is unavailable", text, flags=re.I,
    )
    text = re.sub(
        r"\bOnly [\d,]+ of ([^\r\n]+?) are left, so I reduced that line to [\d,]+\.",
        r"The requested quantity of \1 was unavailable, so I adjusted that line.",
        text, flags=re.I,
    )
    def stock_label(count):
        return "In stock" if int(count.replace(",", "")) else "Out of stock"

    text = re.sub(
        r"\b(\d[\d,]*)\s+(?:units?\s+)?in stock\b",
        lambda match: stock_label(match[1]), text, flags=re.I,
    )
    return re.sub(
        r"(?m)^(\s*\|\s*(?:stock|available stock|availability)\s*\|)([^\r\n]*)",
        lambda match: match[1] + re.sub(
            r"(?<=\|)([ \t]*)(\d[\d,]*)(?:\s+(?:units?\s+)?available)?([ \t]*)(?=\|)",
            lambda cell: cell[1] + stock_label(cell[2]) + cell[3],
            "|" + match[2], flags=re.I,
        )[1:],
        text, flags=re.I,
    )


def public_business(snapshot):
    business = snapshot.to_dict()
    return {
        "id": snapshot.id,
        "name": business.get("name", ""),
        "shortCode": business.get("shortCode", ""),
        "logoUrl": business.get("logoUrl", ""),
        "phone": business.get("publicPhone", ""),
        "email": business.get("publicEmail", ""),
        "currency": business.get("currency", "LKR"),
        # The seller's own words on returns, cash on delivery, exchanges and
        # opening hours. It is the only source the chatbot may answer policy
        # questions from.
        "storefrontFaq": business.get("storefrontFaq", ""),
        # A shop address is meant to be found, so unlike bankDetails this is
        # safe to publish with the rest of the storefront.
        "storeLocation": business.get("storeLocation") or {},
        "status": business.get("status", "inactive"),
    }


def get_public_store(database, short_code):
    now = time.time()
    link = resolve_short_link(database, short_code, "store")
    revision = get_cache_revision(database, link["businessId"], "products")
    cached = _STORE_CACHE.get(short_code)
    if (cached and now - cached[0] < _STORE_CACHE_TTL and cached[2] == revision
            and cached[1]["business"]["id"] == link["businessId"]):
        return cached[1]

    business_snapshot = database.collection("businesses").document(
        link["businessId"],
    ).get()

    if not business_snapshot.exists or business_snapshot.to_dict().get("status") != "active":
        raise ApiError("store_not_found", "This Vendly store is unavailable.", 404)

    # Share one bounded Firestore scan across storefront pages and chatbot lookups.
    products = list_products(database, business_snapshot.id, status="active")
    store_data = {
        "business": public_business(business_snapshot),
        "products": [public_product(product) for product in products],
    }
    # Complete catalogues are larger, so release expired entries as stores are loaded.
    for code, (cached_at, _, _) in list(_STORE_CACHE.items()):
        if now - cached_at >= _STORE_CACHE_TTL:
            _STORE_CACHE.pop(code, None)
    _STORE_CACHE[short_code] = (time.time(), store_data, revision)
    return store_data


def get_public_store_page(database, short_code, after=""):
    """Return a bounded response with a cursor scoped to this store's active products."""
    if "/" in after or len(after.encode("utf-8")) > 1500:
        raise ApiError("invalid_product_cursor", "The catalogue cursor is invalid.", 422)

    catalog = get_public_store(database, short_code)
    products = catalog["products"]
    # The Firestore scan uses document ID order. A removed cursor still has a valid position.
    start = bisect_right(products, after, key=itemgetter("id")) if after else 0
    end = start + PRODUCT_PAGE_SIZE
    page = products[start:end]
    return {
        "business": catalog["business"],
        "products": page,
        "nextCursor": page[-1]["id"] if end < len(products) else None,
    }


def get_public_product(database, short_code):
    link = resolve_short_link(database, short_code, "product")
    business_snapshot = database.collection("businesses").document(
        link["businessId"],
    ).get()

    if not business_snapshot.exists or business_snapshot.to_dict().get("status") != "active":
        raise ApiError("store_not_found", "This Vendly store is unavailable.", 404)

    product = get_product(database, link["businessId"], link["productId"])

    if product.get("status") != "active":
        raise ApiError("product_not_found", "This product is unavailable.", 404)

    return {
        "business": public_business(business_snapshot),
        "product": public_product(product),
    }
