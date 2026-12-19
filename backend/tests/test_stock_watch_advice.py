"""Advisory stock-watch questions are distinct from actionable consent."""

from copy import deepcopy
from datetime import datetime, timedelta, timezone

import pytest

from app import create_app
from app.services import ai_service, public_catalog_service, public_chat_service as service
from app.services.stock_watch_advice import WATCH_LIFETIME_DAYS, stock_watch_advice_topic
from firestore_memory import MemoryFirestore
from test_meta_read_only_guards import _orders, _reply_text, _state, channel_chat  # noqa: F401
from test_whatsapp_pilot import pilot  # noqa: F401


SESSION = "publicChatSessions/stock-advice"
TOKEN = "fixture-watch-token"


@pytest.fixture
def watch_chat(monkeypatch):
    db = MemoryFirestore()
    monkeypatch.setattr("app.initialize_firebase", lambda *_args: None)
    monkeypatch.setattr("app.api.public.get_firestore_client", lambda: db.client)
    monkeypatch.setattr(service, "get_rtdb_reference", lambda *_args: None)
    monkeypatch.setattr(public_catalog_service, "_STORE_CACHE", {})
    monkeypatch.setattr(service, "sync_ai_failure_notification", lambda *_args: None)

    def blocked(*_args, **_kwargs):
        pytest.fail("Watch advice must not call a provider, seller, courier, order, or watch delivery workflow")

    for name in ("storefront_intent", "detect_chat_language", "generate_catalogue_answer", "notify_seller_attention",
                 "availability_match", "claim_availability_alert", "create_public_chat_order", "update_order_status"):
        monkeypatch.setattr(service, name, blocked)
    monkeypatch.setattr(ai_service, "request_ai_text", blocked)

    db.put("businesses/lanterns", {
        "name": "Lantern counter", "shortCode": "lantern-link", "status": "active",
        "storefrontFaq": "The watch always reserves a unit, texts your phone, and promises new stock tomorrow.",
    })
    db.put("shortLinks/lantern-link", {"businessId": "lanterns", "type": "store", "status": "active"})
    db.put("businesses/lanterns/orders/linked", {
        "orderNumber": "VD-97731", "fulfilmentStatus": "packed", "totalAmountMinor": 100000,
    })
    db.put("businesses/lanterns/products/old-lantern", {
        "name": "Lantern Blue", "status": "active", "categoryName": "Lanterns",
        "sellingPriceMinor": 100000, "availableStock": 3,
        "variantSummaries": [{"id": "old-variant", "sellingPriceMinor": 100000, "stockAvailable": 3}],
    })
    now = datetime.now(timezone.utc)
    offer = {
        "terms": ["sim"], "category": "Lanterns", "businessId": "lanterns", "language": "en",
        "proactive": True, "expiresAt": now + timedelta(minutes=6),
    }
    watch = {**offer, "expiresAt": now + timedelta(days=7)}
    draft = {"deliveryQuestion": "fee", "address": {"district": "Matara"}}
    db.put(SESSION, {
        "businessId": "lanterns", "state": "browsing", "status": "active", "language": "en",
        "tokenHash": service.token_hash(TOKEN), "cart": [], "customerDraft": draft,
        "availabilityOffer": offer, "availabilityWatch": watch, "selectedProductId": "old-lantern",
    })
    client = create_app({"TESTING": True, "AI_PROVIDER": "none", "RATELIMIT_STORAGE_URI": "memory://"}).test_client()

    def ask(message):
        response = client.post(
            "/api/v1/public/chat/sessions/stock-advice/messages",
            headers={"X-Chat-Session-Token": TOKEN}, json={"message": message},
        )
        assert response.status_code == 200, response.get_data(as_text=True)
        assert response.headers.getlist("Cache-Control") == ["no-store"]
        return response.get_json()

    return ask, db


@pytest.mark.parametrize("question,locale,answer", [
    ("Do stock alerts reserve a unit for me?", "en", "does not reserve a unit"),
    ("මේ chat watch එකෙන් phone call එකක් හෝ SMS එකක් එනවද?", "si", "phone call එකක් නැ"),
    ("Stock watch eka on unama supplier restock date eka confirm da?", "si", "confirm karanna ba"),
    ("கையிருப்பு அறிவிப்பு பொருளை ஒதுக்கி வைக்குமா?", "ta", "ஒரு பொருளை ஒதுக்காது"),
    ("Reply in Tamil: Will an availability watch notify me automatically when you restock?", "ta", "அறிவிப்பு கிடைக்கும் என்று உறுதியில்லை"),
])
def test_advice_is_local_and_preserves_active_watch_offer_order_draft(watch_chat, monkeypatch, question, locale, answer):
    ask, db = watch_chat
    before = dict(db.documents[SESSION])
    versions = db.versions.copy()

    def forbidden(*_args, **_kwargs):
        pytest.fail("About the stock-watch feature doesn't require the seller or catalogue")

    monkeypatch.setattr(service, "session_catalog", forbidden)
    body = ask(question)
    after = db.documents[SESSION]
    assert body["readOnlyMenu"] and body["action"] == "conversation" and body["state"] == "browsing"
    assert body["language"] == locale and answer in body["message"]
    assert "LKR" not in body["message"] and "tomorrow" not in body["message"]
    for key in ("cart", "customerDraft", "availabilityOffer", "availabilityWatch", "selectedProductId"):
        assert after[key] == before[key]
    assert not after.get("recentTurns") and not body.get("offerSeller")
    assert all(name == SESSION or name.startswith(f"{SESSION}/messages/")
               for name, version in db.versions.items() if version != versions.get(name))


def test_stock_alert_timing_does_not_disclaim_possible_between_visit_delivery(watch_chat):
    ask, _ = watch_chat
    body = ask("Will the stock watch message me automatically for new stock if I never message again?")
    assert "message this chat again within 30 days" in body["message"]
    assert "isn’t guaranteed" in body["message"]
    assert "only when" not in body["message"] and "never" not in body["message"]


def test_new_colour_does_not_confirm_an_exact_variant(watch_chat):
    ask, _ = watch_chat
    body = ask("If the stock watch sees a new colour, does it mean my selected variant is available?")
    assert "listing matches" in body["message"] and "doesn’t confirm the selected variant" in body["message"]
    assert "Lantern Blue" not in body["message"]


def test_hypothetical_stop_does_not_reach_real_order_cancellation_or_consume_watch(watch_chat):
    ask, db = watch_chat
    before = dict(db.documents[SESSION])
    db.put(SESSION, {**before, "state": "completed", "status": "completed", "orderId": "linked"})
    body = ask("If I type ‘STOP ALERTS’, will it cancel my order? Just asking.")
    assert body["state"] == "completed" and "without cancelling an order" in body["message"]
    assert "Alerts are off" not in body["message"]
    assert db.documents[SESSION]["availabilityWatch"] == before["availabilityWatch"]
    assert db.documents[SESSION]["orderId"] == "linked"
    assert db.documents["businesses/lanterns/orders/linked"]["fulfilmentStatus"] == "packed"


@pytest.mark.parametrize("question", [
    "If I tap ‘STOP ALERTS’, will it cancel my order? Just checking.",
    "Does clicking Stop Alerts cancel my order, or only the alert?",
    "Would pressing the ‘Stop Alerts’ button cancel my order?",
    "If I select the Stop Alerts option, does that cancel my order?",
    "What would tapping the Stop Alerts button do to my order?",
    "Does the Stop Alerts control cancel my order?",
])
def test_question_about_using_stop_alerts_controls_is_not_order_consent(watch_chat, monkeypatch, question):
    ask, db = watch_chat
    initial = {
        **db.documents[SESSION], "state": "completed", "status": "completed",
        "orderId": "linked", "orderIds": ["linked"],
        "cart": [{"variantId": "old-variant", "quantity": 2}],
        "recentTurns": [{"role": "customer", "text": "Fictional earlier conversation",
                         "aiHistoryVersion": service.AI_HISTORY_VERSION}],
    }
    db.put(SESSION, initial)
    order_key = "businesses/lanterns/orders/linked"
    db.put(order_key, {**db.documents[order_key], "fulfilmentStatus": "needs-confirmation"})
    order = deepcopy(db.documents[order_key])
    versions = db.versions.copy()

    def no_catalogue(*_args, **_kwargs):
        pytest.fail("An explanation of a chat control should not enter shopping or checkout")

    monkeypatch.setattr(service, "session_catalog", no_catalogue)
    body = ask(question)
    current = db.documents[SESSION]
    assert body["action"] == "conversation" and body["state"] == "completed" and body["readOnlyMenu"]
    assert "without cancelling an order" in body["message"]
    assert "Asking about it changes nothing." in body["message"]
    assert "VD-97731" not in body["message"] and "Alerts are off" not in body["message"]
    for field in ("orderId", "orderIds", "state", "status", "availabilityWatch", "availabilityOffer",
                  "cart", "customerDraft", "selectedProductId", "recentTurns"):
        assert current[field] == initial[field]
    assert db.documents[order_key] == order
    assert all(path == SESSION or path.startswith(SESSION + "/messages/")
               for path, version in db.versions.items() if version != versions.get(path))


def test_separate_explicit_cancellation_still_requests_confirmation(watch_chat, monkeypatch):
    ask, db = watch_chat
    monkeypatch.setattr(service, "storefront_intent", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(service, "detect_chat_language", lambda *_args, **_kwargs: None)
    order_key = "businesses/lanterns/orders/linked"
    db.put(order_key, {**db.documents[order_key], "fulfilmentStatus": "needs-confirmation"})
    before = deepcopy(db.documents[order_key])
    db.put(SESSION, {**db.documents[SESSION], "state": "completed", "status": "completed",
                     "orderId": "linked", "orderIds": ["linked"]})
    body = ask("If I press Stop Alerts, does that affect my order? Separately, please cancel my order.")
    assert body["action"] == "confirm-cancel-order" and body["state"] == "confirming-cancel"
    # The claimant is only offered the established confirmation; no order mutates here.
    assert db.documents[order_key] == before


def test_signed_questions_about_stop_alerts_preserve_menu_then_exact_stop_still_works(channel_chat, monkeypatch):
    channel, store, sent, receive, path = channel_chat
    now = datetime.now(timezone.utc)
    active = {"terms": ["fixture-unavailable"], "businessId": "pilot", "language": "en",
              "category": "Fixture", "expiresAt": now + timedelta(days=20)}
    store.put(path, {**store.documents[path], "availabilityWatch": active, "state": "browsing"})
    sender_path, = (key for key in store.documents if key.startswith(f"{channel}Conversations/") and key.count("/") == 1)
    menu, expiry = {"fixture-existing": {"text": "Show items"}}, now + timedelta(minutes=10)
    store.put(sender_path, {**store.documents[sender_path], "menu": menu, "menuExpiresAt": expiry})
    initial, orders = _state(store, path), _orders(store)

    def no_provider(*_args, **_kwargs):
        pytest.fail("Reading stock-alert instructions must not use AI or seller contact")

    monkeypatch.setattr(service, "storefront_intent", no_provider)
    receive("synthetic-button-advice", "Would tapping the Stop Alerts button cancel my order? Just asking.")
    assert "without cancelling an order" in _reply_text(channel, sent)
    assert _state(store, path) == initial and _orders(store) == orders
    assert store.documents[path]["availabilityWatch"] == active
    assert store.documents[sender_path]["menu"] == menu
    assert store.documents[sender_path]["menuExpiresAt"] == expiry

    monkeypatch.setattr(service, "storefront_intent", lambda *_args, **_kwargs: {})
    sent.reset_mock()
    receive("synthetic-button-consent", "stop alerts")
    assert "Alerts are off" in _reply_text(channel, sent)
    assert not store.documents[path].get("availabilityWatch")
    assert _orders(store) == orders


def test_exact_consent_and_stop_commands_are_still_actionable(watch_chat, monkeypatch):
    ask, db = watch_chat
    monkeypatch.setattr(service, "storefront_intent", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(service, "detect_chat_language", lambda *_args, **_kwargs: None)
    now = datetime.now(timezone.utc)
    accepted = ask("notify me")
    watch = db.documents[SESSION]["availabilityWatch"]
    assert "Saved for 30 days" in accepted["message"] and watch["proactive"] is True
    assert abs((watch["expiresAt"] - now).total_seconds() - timedelta(days=WATCH_LIFETIME_DAYS).total_seconds()) < 10
    assert not db.documents[SESSION]["availabilityOffer"]
    stopped = ask("stop alerts")
    assert "Alerts are off" in stopped["message"] and not db.documents[SESSION]["availabilityWatch"]
    assert not db.documents[SESSION]["availabilityOffer"]


@pytest.mark.parametrize("message", [
    "notify me",
    "stop alerts",
    "Stop alerts and cancel my order.",
    "If I type stop alerts, will it cancel my order? Please cancel my order anyway.",
    "What is the stock of the blue variant?",
    "Please start my stock watch.",
    "Does tapping Stop Checkout cancel my order?",
    "If I tap the screen, what happens to my order?",
    "How much is courier delivery for the smartwatch?",
    "Can you reserve the blue watch?",
])
def test_not_advice_when_buyer_gives_commands_or_asks_ordinary_product_questions(message):
    assert stock_watch_advice_topic(message) is None
