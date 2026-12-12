from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import pytest

from firestore_memory import MemoryFirestore
from scripts import process_shopping_alerts as alerts


@pytest.mark.parametrize("channel", ["website", "whatsapp", "messenger"])
def test_alert_checks_scope_consent_window_and_deduplicates(channel, monkeypatch):
    store = MemoryFirestore()
    now = datetime.now(timezone.utc)
    store.put("businesses/shop", {"status": "active"})
    item = {"categoryName": "Watches", "description": "Nano SIM slot.", "availableStock": 1,
            "status": "active", "name": "Watch", "sellingPriceMinor": 90000}
    store.put("businesses/other/products/one", item)
    store.put("businesses/shop/products/one", {**item, "status": "archived"})
    request = {"terms": ["sim"], "category": "Watches", "businessId": "shop", "language": "en",
               "expiresAt": now + timedelta(days=1), "proactive": True}
    session = {"channel": channel, "businessId": "shop", "status": "active", "state": "browsing",
               "expiresAt": now + timedelta(hours=1), channel + "LastInboundAt": now, "availabilityWatch": request}
    ref = store.client.collection("publicChatSessions").document("one")
    ref.set(session)
    saved, wa, fb = Mock(), Mock(), Mock()
    monkeypatch.setattr(alerts, "save_chat_message", saved)
    monkeypatch.setattr(alerts, "send_whatsapp_seller_message", wa)
    monkeypatch.setattr(alerts, "send_messenger_seller_message", fb)
    assert alerts.process_alert(store.client, ref.get(), "shop", send=True) == "waiting"
    store.put("businesses/shop/products/one", item)
    assert alerts.process_alert(store.client, ref.get(), "shop") == "eligible"
    old = ref.get()
    ref.update({"availabilityWatch": None})
    assert alerts.process_alert(store.client, old, "shop", send=True) == "skipped"
    ref.update({"availabilityWatch": request})
    if channel != "website":
        ref.update({channel + "LastInboundAt": now - timedelta(days=2)})
        assert alerts.process_alert(store.client, ref.get(), "shop", send=True) == "deferred"
        ref.update({channel + "LastInboundAt": now})
    assert alerts.process_alert(store.client, ref.get(), "shop", send=True) == "sent"
    assert alerts.process_alert(store.client, old, "shop", send=True) == "skipped"
    saved.assert_called_once()
    assert wa.call_count == int(channel == "whatsapp")
    assert fb.call_count == int(channel == "messenger")
