from unittest.mock import Mock

import httpx
from flask import Flask, g

from app.services import ai_service, shopping_vectors as vectors


def test_vector_candidates_respect_scope_and_revision_and_fail_closed(monkeypatch):
    app = Flask(__name__)
    app.config.update(SHOPPING_EMBEDDING_MODEL="pilot", SHOPPING_EMBEDDING_URL="https://example.test/embeddings",
                      SHOPPING_EMBEDDING_KEY="test")
    products = [{"name": f"Item {i}", "id": str(i)} for i in range(40)]
    collection = Mock()
    collection.select.return_value.stream.return_value = []
    provider = Mock(return_value=httpx.Response(200, request=httpx.Request("POST", "https://example.test"),
                                                 json={"data": [{"index": 0, "embedding": [0.1, 0.2]}]}))
    monkeypatch.setattr(vectors.httpx, "post", provider)
    with app.test_request_context():
        assert vectors.index_listings(collection, products)["changed"] == 40
        provider.assert_not_called()
        vectors.index_listings(collection, products[-1:], apply=True)
        stored = collection.document.return_value.set.call_args.args[0]
        collection.find_nearest.return_value.stream.return_value = [
            Mock(id="another-shop", to_dict=lambda: stored),
            Mock(id="38", to_dict=lambda: stored),
            Mock(id="39", to_dict=lambda: stored),
        ]
        g.shopping_vectors = collection
        g.shopping_search = ("query", "travel charger")
        ranked = ai_service._catalogue_rows("query", products)
        assert ranked[0]["productId"] == "39" and len(ranked) == 24
        assert provider.call_args.kwargs["json"]["input"] == ["travel charger"]
        assert not vectors.vector_ranks(collection, products, "customer@example.test")
        products[-1]["description"] = "Changed"
        assert not vectors.vector_ranks(collection, products, "travel charger")
        provider.side_effect = httpx.TimeoutException("offline")
        assert ai_service._catalogue_rows("query", products)[0]["productId"] == "0"


def test_refresh_only_changed_active_pilot_listings(monkeypatch):
    app = Flask(__name__)
    app.config.update(SHOPPING_VECTOR_SHOP="shop", SHOPPING_EMBEDDING_MODEL="m")
    db = Mock()
    target = db.collection.return_value.document.return_value.collection.return_value.document.return_value
    provider = Mock(return_value=[[1, 2]])
    monkeypatch.setattr(vectors, "embeddings", provider)
    product = {"id": "a", "name": "Blue", "status": "active", "costPriceMinor": 555}
    with app.app_context():
        vectors.refresh_listing(db, "shop", product)
        app.config["SHOPPING_VECTOR_AUTO_REFRESH"] = True
        vectors.refresh_listing(db, "other", product)
        db.collection.assert_not_called()
        target.get.return_value.to_dict.return_value = None
        vectors.refresh_listing(db, "shop", product)
        target.get.return_value.to_dict.return_value = target.set.call_args.args[0]
        vectors.refresh_listing(db, "shop", product)
        provider.assert_called_once_with(["Blue"])
        provider.side_effect = httpx.TimeoutException("offline")
        vectors.refresh_listing(db, "shop", dict(product, name="Changed"))
        target.set.assert_called_once()
        vectors.refresh_listing(db, "shop", dict(product, status="archived"))
        target.delete.assert_called_once()
