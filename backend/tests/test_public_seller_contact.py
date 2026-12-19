"""Public seller details over the real storefront route, not an order or callback."""

from copy import deepcopy
from unittest.mock import Mock

import pytest

from app.services import public_chat_service as service, whatsapp_service
from app.services.public_seller_contact import seller_contact_information_request
from test_meta_read_only_guards import _linked_session, _reply_text, channel_chat
from test_pickup_feasibility_gate import ask
from test_private_bank_replies import BASE, BUSINESS, PATH, TOKEN, bank_app
from test_whatsapp_pilot import pilot


_PHONE = "0700000423"
_EMAIL = "published-sales@example.test"
_PRIVATE = ("0700000654", "owner-only@example.test", "FICTIONAL CUSTOMER ADDRESS", "FICTIONAL ORDER NOTES")
_ORDER = "VD-41027"


def business_record(**changes):
    return {"status": "active", "publicPhone": _PHONE, "publicEmail": _EMAIL,
            "phone": _PRIVATE[0], "ownerEmail": _PRIVATE[1],
            "bankDetails": {"accountNumber": "000004031"}, **changes}


def no_public_side_effects(monkeypatch):
    for name in ("session_catalog", "storefront_intent", "latest_order_for_session", "delivery_quote",
                 "create_order", "update_order", "notify_seller_attention"):
        monkeypatch.setattr(service, name, Mock(side_effect=AssertionError(f"Public contact must not call {name}")))


def sdk_reads(store):
    return [call.kwargs["request"] for call in store.client._firestore_api_internal.batch_get_documents.call_args_list]


@pytest.mark.parametrize(("question", "locale", "wording"), [
    ("How can I contact the seller?", "en", "Published phone"),
    ("විකුණුම්කරුට කතා කරන්නේ කොහොමද?", "si", "දුරකථන අංකය"),
    ("Seller ta katha karanne kohomada?", "si", "phone number eka"),
    ("விற்பனையாளரை எப்படித் தொடர்புகொள்வது?", "ta", "தொலைபேசி எண்"),
    ("How can I reach the shop? Reply in Tamil.", "ta", "தொலைபேசி எண்"),
])
def test_linked_session_reads_only_its_public_contact_fields(bank_app, monkeypatch, question, locale, wording):
    client, store, _, provider, _ = bank_app
    store.put(f"businesses/{BUSINESS}", business_record())
    store.put("businesses/fictional-other-shop", business_record(publicEmail="unrelated@example.test"))
    store.put(f"businesses/{BUSINESS}/orders/owned-contact-test", {
        "orderNumber": _ORDER, "fulfilmentStatus": "packed", "totalAmountMinor": 234_500,
        "deliveryAddress": {"line1": _PRIVATE[2]}, "internalNotes": _PRIVATE[3],
    })
    saved = {"state": "completed", "status": "completed",
             "orderId": "owned-contact-test", "orderIds": ["owned-contact-test"],
             "cart": [{"variantId": "v-buds", "quantity": 2}],
             "customerDraft": {"address": {"line1": _PRIVATE[2]}}}
    store.put(PATH, {**store.documents[PATH], **deepcopy(saved)})
    no_public_side_effects(monkeypatch)

    response = ask(client, question, cart=[], businessId="fictional-other-shop")
    assert response.status_code == 200 and response.headers["Cache-Control"] == "no-store"
    result = response.get_json()
    assert (result["action"], result["state"], result["language"]) == ("conversation", "completed", locale)
    assert result["readOnlyMenu"] is True
    assert all(value in result["message"] for value in (_PHONE, _EMAIL, wording))
    assert not any(value in response.get_data(as_text=True) for value in (
        *_PRIVATE, _ORDER, "LKR", "unrelated@example.test", "000004031", "callback", "wa.me",
    ))
    assert not {"offerSeller", "handoffOfferId", "order", "cart", "customerDraft"} & result.keys()
    assert all(store.documents[PATH][key] == value for key, value in saved.items())
    assert not store.documents[PATH].get("recentTurns")
    reads = sdk_reads(store)
    business_reads = [read for read in reads if any(name.endswith(f"/documents/businesses/{BUSINESS}") for name in read["documents"])]
    assert len(business_reads) == 1
    mask = business_reads[0]["mask"]
    assert set(mask.field_paths if hasattr(mask, "field_paths") else mask["field_paths"]) == {
        "status", "publicPhone", "publicEmail",
    }
    assert not any("/orders/" in name or "fictional-other-shop" in name for read in reads for name in read["documents"])
    provider.assert_not_called()


@pytest.mark.parametrize(("question", "published", "text"), [
    ("What's the seller's phone number?", {"publicPhone": ""}, "The seller hasn’t published a phone number."),
    ("Could I have the shop's email address?", {"publicEmail": ""}, "The seller hasn’t published an email address."),
    ("How can I contact the seller?", {"publicEmail": "", "publicPhone": ""}, "The shop hasn’t published a contact"),
    ("How do I reach the seller?", {"status": "inactive"}, "The shop hasn’t published a contact"),
    ("How can I contact the seller?", {"publicEmail": "call seller\nowner-only@example.test", "publicPhone": "+()-()"},
     "The shop hasn’t published a contact"),
    ("விற்பனையாளரின் மின்னஞ்சல் முகவரி என்ன?", {"publicEmail": ""}, "கடை மின்னஞ்சல் முகவரியை வெளியிடவில்லை."),
])
def test_missing_inactive_or_malformed_public_contact_does_not_fallback_to_private_values(
    bank_app, monkeypatch, question, published, text,
):
    client, store, _, provider, _ = bank_app
    store.put(f"businesses/{BUSINESS}", business_record(**published))
    no_public_side_effects(monkeypatch)
    result = ask(client, question).get_json()
    assert result["action"] == "conversation" and result["readOnlyMenu"] is True
    assert text in result["message"]
    assert not any(value in result["message"] for value in (*_PRIVATE, "wa.me", _PHONE, _EMAIL))
    provider.assert_not_called()


@pytest.mark.parametrize("question", [
    "Ask the seller", "Can you contact the seller for me?", "Could you ask the seller to call me?",
    "Tell the seller to cancel my order.", "Can you call the shop right now?", "I want a refund from the seller.",
    "What is the customer's contact number?", "How can I contact the seller? Where is my order?",
    "My order is VD-41027. What is its status?", "Seller ta me prashne yawanna", "விற்பவரிடம் கேள்",
    "විකුණුම්කරුට මට කතා කරන්න කියන්න",
])
def test_contact_information_detector_does_not_choose_contact_or_order_actions(question):
    assert seller_contact_information_request(question) is None


def test_existing_authorized_status_request_still_reads_own_order(bank_app, monkeypatch):
    client, store, _, provider, _ = bank_app
    store.put(f"businesses/{BUSINESS}", business_record())
    store.put("businesses/fictional-other-shop", business_record(publicEmail="unrelated@example.test"))
    store.put(f"businesses/{BUSINESS}/orders/owned-contact-test", {
        "orderNumber": _ORDER, "fulfilmentStatus": "packed", "totalAmountMinor": 234_500,
    })
    saved = {
        "state": "completed", "status": "completed", "orderId": "owned-contact-test",
        "orderIds": ["owned-contact-test"], "cart": [{"variantId": "v-buds", "quantity": 2}],
        "customerDraft": {"deliveryNote": "Fictional draft note"},
    }
    store.put(PATH, {**store.documents[PATH], **deepcopy(saved)})
    no_public_side_effects(monkeypatch)
    response = ask(client, "How can I contact the seller? Has my order been packed?")
    assert response.status_code == 200 and response.headers["Cache-Control"] == "no-store"
    result = response.get_json()
    assert (result["action"], result["state"]) == ("show-order-info", "completed")
    assert all(value in result["message"] for value in (_ORDER, "packed", "LKR 2,345.00"))
    assert not any(value in response.get_data(as_text=True) for value in (
        _PHONE, _EMAIL, *_PRIVATE, "000004031", "Fictional draft note", "unrelated@example.test",
    ))

    reads = sdk_reads(store)
    merchant_reads = [(name.rsplit("/documents/", 1)[-1], read["mask"])
                      for read in reads for name in read["documents"]
                      if name.rsplit("/documents/", 1)[-1].startswith("businesses/")
                      and name.rsplit("/documents/", 1)[-1].count("/") == 1]
    assert [path for path, _ in merchant_reads] == [f"businesses/{BUSINESS}"]
    mask = merchant_reads[0][1]
    assert set(mask.field_paths if hasattr(mask, "field_paths") else mask["field_paths"]) == {"currency"}
    assert all(store.documents[PATH][field] == value for field, value in saved.items())
    assert not store.documents[PATH].get("recentTurns")
    provider.assert_not_called()


def test_no_public_contact_read_from_an_invalid_session_token(bank_app, monkeypatch):
    client, store, _, _, _ = bank_app
    store.put(f"businesses/{BUSINESS}", business_record())
    no_public_side_effects(monkeypatch)
    response = client.post(BASE + "/messages", headers={"X-Chat-Session-Token": TOKEN + "-wrong"},
                           json={"message": "How can I contact the seller?"})
    assert response.status_code == 401
    assert not any(name.endswith(f"/documents/businesses/{BUSINESS}") for read in sdk_reads(store) for name in read["documents"])


def test_signed_meta_contact_info_does_not_trigger_existing_handoff(channel_chat, monkeypatch):
    channel, store, sent, receive, session_path = channel_chat
    _linked_session(store, session_path)
    store.put("businesses/pilot", {**store.documents.get("businesses/pilot", {}), **business_record()})
    no_public_side_effects(monkeypatch)
    notification = Mock(side_effect=AssertionError("Plain contact information must not notify"))
    monkeypatch.setattr(whatsapp_service, "notify_seller_attention", notification)
    receive("fictional-contact-info-read", "How can I contact the seller?")
    result = _reply_text(channel, sent)
    assert all(detail in result for detail in (_PHONE, _EMAIL))
    assert not any(detail in result for detail in ("VD-12001", "LKR", "request", "callback"))
    assert store.documents[session_path]["orderId"] == "owned-current"
    notification.assert_not_called()


@pytest.mark.parametrize(("question", "wanted", "omitted", "locale"), [
    ("Could you give me the seller’s phone number?", _PHONE, _EMAIL, "en"),
    ("Could you please show me the shop’s email address?", _EMAIL, _PHONE, "en"),
    ("Can you tell us your store’s contact number?", _PHONE, _EMAIL, "en"),
    ("Please share the merchant's email address with me.", _EMAIL, _PHONE, "en"),
    ("Share the seller's contact details with me.", _PHONE, "", "en"),
    ("Could you give me the shop’s phone number? Reply in Tamil.", _PHONE, _EMAIL, "ta"),
])
def test_bounded_request_to_give_show_tell_or_share_uses_only_published_merchant_details(
    bank_app, monkeypatch, question, wanted, omitted, locale,
):
    client, store, _, provider, _ = bank_app
    store.put(f"businesses/{BUSINESS}", business_record())
    store.put(f"businesses/{BUSINESS}/orders/owned-contact-test", {
        "orderNumber": _ORDER, "fulfilmentStatus": "packed", "totalAmountMinor": 234_500,
    })
    store.put(PATH, {**store.documents[PATH], "state": "completed", "status": "completed",
                     "orderId": "owned-contact-test"})
    no_public_side_effects(monkeypatch)

    reply = ask(client, question).get_json()
    assert (reply["action"], reply["state"], reply["language"]) == ("conversation", "completed", locale)
    assert reply["readOnlyMenu"] is True and wanted in reply["message"]
    if omitted:
        assert omitted not in reply["message"]
    else:
        assert _EMAIL in reply["message"]
    assert all(token not in reply["message"] for token in (*_PRIVATE, _ORDER, "LKR", "callback"))
    assert not {"offerSeller", "handoffOfferId", "order"} & reply.keys()
    assert not store.documents[PATH].get("recentTurns")
    provider.assert_not_called()


@pytest.mark.parametrize("question", [
    "Could you give the seller my phone number?",
    "Could you show me another seller’s phone number?",
    "Could you tell me the buyer’s contact details?",
    "Could you share the shop’s phone number with my driver?",
    "Can you call the seller and tell me their number?",
    "Could you ask the shop to share their email with me?",
    "Please notify the seller and tell me when they reply.",
])
def test_request_verbs_with_other_people_or_actual_message_actions_are_not_contact_information(question):
    assert seller_contact_information_request(question) is None
