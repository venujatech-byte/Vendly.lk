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
