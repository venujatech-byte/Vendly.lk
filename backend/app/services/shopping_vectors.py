"""Optional shop-scoped retrieval. Only rank records already visible to this shopper."""
import hashlib
import math
import re

import httpx
from flask import current_app
from google.api_core.exceptions import GoogleAPICallError, RetryError
from google.cloud.firestore_v1.base_vector_query import DistanceMeasure
from google.cloud.firestore_v1.vector import Vector


def listing_text(product):
    return "\n".join(str(product.get(field) or "") for field in (
        "name", "brand", "categoryName", "description", "aiDescription",
    )).strip()


def revision(model, text):
    return hashlib.sha256(f"{model}\n{text}".encode()).hexdigest()


def embeddings(texts):
    config = current_app.config
    url = config["SHOPPING_EMBEDDING_URL"]
    if not url.startswith("https://") or not config["SHOPPING_EMBEDDING_MODEL"]:
        raise ValueError("Configure the HTTPS embedding endpoint and model")
    key = config["SHOPPING_EMBEDDING_KEY"]
    response = httpx.post(url, headers={"Authorization": f"Bearer {key}"} if key else {},
                          json={"model": config["SHOPPING_EMBEDDING_MODEL"], "input": texts}, timeout=3)
    response.raise_for_status()
    rows = sorted(response.json()["data"], key=lambda row: row["index"])
    if [row["index"] for row in rows] != list(range(len(texts))):
        raise ValueError("Incomplete embedding batch")
    vectors = []
    for row in rows:
        values = row["embedding"]
        if (not isinstance(values, list) or not 1 <= len(values) <= 2048 or not any(values)
                or not all(type(x) in (float, int) and math.isfinite(x) for x in values)):
            raise ValueError("Invalid embedding")
        vectors.append(Vector(values))
    return vectors


def index_listings(collection, products, *, apply=False):
    model = current_app.config["SHOPPING_EMBEDDING_MODEL"]
    previous = {snap.id: snap.to_dict()["revision"] for snap in collection.select(["revision"]).stream()}
    pending = []
    for product in products:
        text = listing_text(product)
        digest = revision(model, text)
        if previous.pop(product["id"], None) != digest:
            pending.append((product["id"], text, digest))
    if apply:
        for offset in range(0, len(pending), 16):
            batch = pending[offset:offset + 16]
            vectors = embeddings([text for _, text, _ in batch])
            for (key, _, digest), vector in zip(batch, vectors):
                collection.document(key).set({"revision": digest, "embedding": vector})
        for key in previous:
            collection.document(key).delete()
    return {"changed": len(pending), "removed": len(previous)}


def vector_ranks(collection, products, hints):
    # Embed only short shopping hints. Never send a transcript, cart or checkout fields.
    if not hints or len(hints) > 240 or re.search(r"@|https?://|(?:\d[ +().-]*){8}|\bVD-", hints, re.I):
        return {}
    model = current_app.config["SHOPPING_EMBEDDING_MODEL"]
    try:
        vector, = embeddings([hints])
        query = collection.find_nearest("embedding", vector, 24, DistanceMeasure.COSINE)
        scope = {item["id"]: item for item in products}
        return {snap.id: rank for rank, snap in enumerate(query.stream(timeout=3, retry=None), 1)
                if snap.id in scope and snap.to_dict().get("revision") == revision(model, listing_text(scope[snap.id]))}
    except (GoogleAPICallError, RetryError, httpx.HTTPError, KeyError, ValueError, TypeError, OverflowError):
        current_app.logger.warning("Vector search unavailable, using listing text")
        return {}


def refresh_listing(database, business_id, product):
    """Run outside the product transaction so provider outages never roll back a sale."""
    from flask import has_app_context

    if not has_app_context() or not current_app.config.get("SHOPPING_VECTOR_AUTO_REFRESH"):
        return
    if not business_id or current_app.config.get("SHOPPING_VECTOR_SHOP") != business_id:
        return
    try:
        business = database.collection("businesses").document(business_id)
        target = business.collection("shoppingVectors").document(product["id"])
        if product.get("status") != "active":
            target.delete()
            return
        text = listing_text(product)
        digest = revision(current_app.config["SHOPPING_EMBEDDING_MODEL"], text)
        if (target.get(field_paths=["revision"]).to_dict() or {}).get("revision") == digest:
            return
        vector, = embeddings([text])
        target.set({"revision": digest, "embedding": vector})
    except (GoogleAPICallError, RetryError, httpx.HTTPError, KeyError, ValueError, TypeError, OverflowError):
        current_app.logger.warning("Listing saved without vector refresh. Run index_shopping_vectors to reconcile.")
