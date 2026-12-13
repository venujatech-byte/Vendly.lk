from unittest.mock import Mock

from app.services import message_service, public_chat_service
from test_chat_conversation import chat


def test_new_day_keeps_legacy_totals_out_of_daily_spend(chat, monkeypatch):
    chat.session["shoppingMetrics"] = {"turns": 8, "microUSD": 900}
    monkeypatch.setattr(public_chat_service, "chat_day", lambda: "2026-12-12")
    chat.say("show products")
    chat.say("show products")
    monkeypatch.setattr(public_chat_service, "chat_day", lambda: "2026-12-13")
    chat.say("show products")
    daily = chat.session["shoppingDaily"]
    assert daily["2026-12-12"]["turns"] == 2
    assert daily["2026-12-13"]["turns"] == 1
    assert daily["2026-12-13"]["microUSD"] == 0
    assert chat.session["shoppingMetrics"]["microUSD"] == 900
    assert chat.session["shoppingMetrics"]["turns"] == 11


def test_chat_report_scopes_query_and_excludes_hidden_or_private_fields():
    db = Mock()
    query = db.collection.return_value
    for method in ("where", "order_by", "select", "limit"):
        getattr(query, method).return_value = query
    hidden = Mock(id="hidden")
    hidden.to_dict.return_value = {"hiddenFromSellerInbox": True}
    visible = Mock(id="visible")
    visible.to_dict.return_value = {"channel": "messenger", "customerDraft": "private", "listingGap": "Buds · ANC"}
    query.stream.return_value = [hidden, visible]
    result = message_service.chat_analytics(db, "my-shop")
    scope = query.where.call_args.kwargs["filter"]
    assert (scope.field_path, scope.op_string, scope.value) == ("businessId", "==", "my-shop")
    assert [s["id"] for s in result["sessions"]] == ["visible"]
    assert result["sessions"][0]["gaps"] == ["Buds · ANC"]
    assert "private" not in str(result)
