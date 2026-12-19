"""Real Flask payment routes with a wholly fictional bank/order and no sockets."""
from unittest.mock import Mock

import pytest

from app import create_app
from app.api import public
from app.services import ai_service, public_chat_service as service
from firestore_memory import MemoryFirestore
from scripts.replay_lk_storefront import offline_sockets
from test_chat_conversation import catalogue


SESSION = "fictional-bank-chat"
TOKEN = "fictional-only-chat-token"
PATH = f"publicChatSessions/{SESSION}"
BASE = f"/api/v1/public/chat/sessions/{SESSION}"
BUSINESS = "fictional-only-shop"
BANK = {
    "bankName": "Fixture Only Bank", "branch": "Private Branch Marker",
    "accountName": "Fixture Only Merchant", "accountNumber": "000012345",
    "instructions": "Original bank instruction from fictional merchant.",
}
ORDER = {
    "id": "fictional-private-order", "orderNumber": "VD-FIXTURE-00007",
    "totalAmountMinor": 9_007_199_254_740_993, "paidAmountMinor": 0,
    "balanceAmountMinor": 9_007_199_254_740_993, "items": [],
    "paymentMethod": "paid", "paymentPending": True, "paymentStatus": "pending-payment",
}
CUSTOMER = {"name": "Fictional Buyer", "phoneNumber": "0700000123",
            "address": {"line1": "1 Fictional Lane", "city": "Colombo", "district": "Colombo"}}


@pytest.fixture
def bank_app(monkeypatch):
    store = MemoryFirestore()
    business = {"name": "Fixture Shop", "bankDetails": BANK, "storefrontPolicyAnswers": {}}
    store.put(f"businesses/{BUSINESS}", business)
    store.put(PATH, {"businessId": BUSINESS, "status": "active", "state": "browsing",
                     "language": "en", "tokenHash": service.token_hash(TOKEN), "customerDraft": {}})
    network_attempts = Mock()
    provider = Mock(return_value=None)
    order = Mock(return_value=ORDER)
    monkeypatch.setattr("app.initialize_firebase", Mock())
    monkeypatch.setattr("app.core.config.load_dotenv", Mock())
    monkeypatch.setattr(public, "get_firestore_client", lambda: store.client)
    monkeypatch.setattr(service, "get_rtdb_reference", lambda _path: None)
    monkeypatch.setattr(service, "session_catalog", lambda *_: {"business": business, "products": catalogue()})
    monkeypatch.setattr(service, "list_customers", lambda *_args, **_kwargs: [{"id": "fictional-buyer"}])
    monkeypatch.setattr(service, "create_order", order)
    monkeypatch.setattr(service, "sync_ai_failure_notification", Mock())
    monkeypatch.setattr(ai_service, "request_ai_text", provider)
    monkeypatch.setattr(ai_service, "_TRANSLATION_CACHE", {})
    with offline_sockets(network_attempts):
        app = create_app({"TESTING": True, "AI_PROVIDER": "none", "RATELIMIT_STORAGE_URI": "memory://"})
        client = app.test_client()
        yield client, store, business, provider, order
    network_attempts.assert_not_called()


def _send(client, suffix, body, token=TOKEN):
    return client.post(BASE + suffix, headers={"X-Chat-Session-Token": token}, json=body)


@pytest.mark.parametrize(("prompt", "expected"), [
    ("Can I do a bank transfer?", "only after the order is confirmed"),
    ("Can I pay using manual bank transfers?", "only after the order is confirmed"),
    ("Do you give payment instructions for wire transfers?", "only after the order is confirmed"),
    ("Bank ekata transfer karanna puluwanda?", "Order eka confirm kalata passe"),
    ("බැංකු විස්තර දෙන්න", "ඇණවුම තහවුරු කළාට පස්සේ"),
    ("வங்கி விவரங்கள் காட்டுங்கள்", "ஆர்டர் உறுதியான பிறகே"),
    ("My transfer was full. Can you give the account number?", "only after the order is confirmed"),
])
def test_browsing_enquiry_never_exposes_merchant_facts_or_alters_checkout(bank_app, prompt, expected):
    client, store, _, provider, order = bank_app
    cart = [{"variantId": "v-buds", "quantity": 6}]
    draft = {"selection": "kept", "paymentMethod": "deposit"}
    store.put(PATH, {**store.documents[PATH], "cart": cart, "customerDraft": draft})
    response = _send(client, "/messages", {"message": prompt, "cart": []})
    assert response.status_code == 200 and response.headers["Cache-Control"] == "no-store"
    body = response.get_json()
    assert expected in body["message"] and body["state"] == "browsing"
    assert all(value not in response.get_data(as_text=True) for value in BANK.values())
    assert store.documents[PATH]["cart"] == cart and store.documents[PATH]["customerDraft"] == draft
    assert not store.documents[PATH].get("recentTurns")
    assert not store.documents[PATH].get("orderId")
    provider.assert_not_called()
    order.assert_not_called()
    assert not ai_service._TRANSLATION_CACHE


def test_public_payment_policy_is_verbatim_but_never_an_account_list(bank_app):
    client, store, business, provider, order = bank_app
    safe = "Bank transfer is accepted; cash on delivery is available in Colombo only. We reply in 3 days."
    business["storefrontPolicyAnswers"] = {"paymentMethods": safe}
    reply = _send(client, "/messages", {"message": "What payment methods do you accept?"}).get_json()
    assert reply["message"].endswith(safe)
    business["storefrontPolicyAnswers"]["paymentMethods"] += f" Account number: {BANK['accountNumber']}."
    reply = _send(client, "/messages", {"message": "What payment methods do you accept?"}).get_json()
    assert BANK["accountNumber"] not in reply["message"]
    assert "COD only" not in reply["message"]
    unicode_account = "௦௦௦௦௧௨௩௪௫"
    business["storefrontPolicyAnswers"]["paymentMethods"] = f"Advance transfer: {unicode_account}."
    reply = _send(client, "/messages", {"message": "What payment methods do you accept?"}).get_json()
    assert unicode_account not in reply["message"]
    assert not store.documents[PATH].get("recentTurns") and not store.documents[PATH]["customerDraft"]
    provider.assert_not_called()
    order.assert_not_called()


def test_private_link_guidance_stays_separate_on_meta(bank_app):
    client, store, _, provider, order = bank_app
    store.put(PATH, {**store.documents[PATH], "channel": "whatsapp"})
    response = _send(client, "/messages", {"message": "Can I do a bank transfer?"})
    assert response.status_code == 200
    assert "private payment link" in response.get_json()["message"]
    assert all(value not in response.get_data(as_text=True) for value in BANK.values())
    provider.assert_not_called()
    order.assert_not_called()


@pytest.mark.parametrize(("locale", "label", "receipt"), [
    ("en", "Account number", "upload your receipt"),
    ("si", "ගිණුම් අංකය", "රිසිට්"),
    ("si-Latn", "Account number", "receipt eke photo"),
    ("ta", "கணக்கு எண்", "ரசீதைப் பதிவேற்றி"),
])
@pytest.mark.parametrize("method", ["paid", "deposit"])
def test_confirmed_order_keeps_private_usable_facts_without_translation(
    bank_app, locale, label, receipt, method,
):
    client, store, _, provider, order = bank_app
    store.put(PATH, {**store.documents[PATH], "language": "si" if locale == "si-Latn" else locale,
                     "replyLocale": locale})
    response = _send(client, "/orders", {"customer": CUSTOMER, "courierId": "fictional-courier",
                                         "paymentMethod": method, "paymentPending": False})
    assert response.status_code == 201 and response.headers["Cache-Control"] == "no-store"
    result = response.get_json()["order"]
    assert result["bankDetails"] == BANK and result["paymentPending"] is True
    request = result["paymentRequest"]
    text = request["message"]
    assert request["orderNumber"] == ORDER["orderNumber"] and request["orderId"] == ORDER["id"]
    assert ORDER["orderNumber"] in text and all(value in text for value in BANK.values())
    assert f"{label}: {BANK['accountNumber']}" in text and receipt in text
    assert ("LKR 90,071,992,547,409.93" in text) == (method == "paid")
    assert "LKR 90,071,992,547,409.94" not in text and "VENDLY_PRIVATE_" not in text
    assert not store.documents[PATH].get("recentTurns") and not ai_service._TRANSLATION_CACHE
    saved = [row for path, row in store.documents.items() if path.startswith(PATH + "/messages/")]
    assert len(saved) == 1 and saved[0]["message"] == text
    assert saved[0]["metadata"]["paymentRequest"] == {"orderId": ORDER["id"], "orderNumber": ORDER["orderNumber"]}
    provider.assert_not_called()
    order.assert_called_once()
    payment = order.call_args.args[3]
    assert payment["paymentMethod"] == method and payment["paymentPending"] is True
    assert payment.get("paidAmount", 0) == 0 and result["paidAmountMinor"] == 0


def test_explicit_singlish_bank_question_keeps_the_register_for_confirmed_checkout(bank_app):
    client, _, _, provider, _ = bank_app
    first = _send(client, "/messages", {"message": "Can I do a bank transfer? Reply in Singlish."})
    assert "confirm kalata passe" in first.get_json()["message"]
    checkout = _send(client, "/orders", {"customer": CUSTOMER, "courierId": "fictional-courier",
                                         "paymentMethod": "deposit"})
    assert "kathaa karagaththa mudala" in checkout.get_json()["order"]["paymentRequest"]["message"]
    provider.assert_not_called()


def test_invalid_token_and_cod_do_not_receive_a_payment_request(bank_app):
    client, _, _, provider, order = bank_app
    payload = {"customer": CUSTOMER, "courierId": "fictional-courier", "paymentMethod": "paid"}
    denied = _send(client, "/orders", payload, token="different-fictional-token")
    assert denied.status_code == 401
    assert all(value not in denied.get_data(as_text=True) for value in BANK.values())
    provider.assert_not_called()
    order.assert_not_called()

    order.return_value = {**ORDER, "paymentMethod": "cod", "paymentPending": False, "paymentStatus": "unpaid"}
    response = _send(client, "/orders", {**payload, "paymentMethod": "cod"})
    assert response.status_code == 201
    result = response.get_json()["order"]
    assert not result["bankDetails"] and "paymentRequest" not in result
    provider.assert_not_called()


def test_later_catalogue_model_context_contains_no_payment_message_or_merchant_data(bank_app):
    client, store, _, provider, _ = bank_app
    bank_question = "Please give me the bank account number."
    first = _send(client, "/messages", {"message": bank_question})
    assert first.status_code == 200
    followup = _send(client, "/messages", {"message": "What other models do you carry?"})
    assert followup.status_code == 200 and provider.called
    actual_inputs = repr(provider.call_args_list)
    assert all(value not in actual_inputs for value in BANK.values())
    assert bank_question not in actual_inputs and "VENDLY_PRIVATE_" not in actual_inputs
    assert bank_question not in repr(store.documents[PATH].get("recentTurns"))


@pytest.mark.parametrize(("channel", "message"), [
    ("web", "open the payment instructions in this chat"),
    ("whatsapp", "reply 'payment link'"),
])
def test_completed_chat_points_to_existing_private_details_without_reissuing_them(bank_app, channel, message):
    client, store, _, provider, order = bank_app
    store.put(PATH, {**store.documents[PATH], "channel": channel, "status": "completed", "state": "completed",
                     "orderId": ORDER["id"], "customerDraft": {"paymentMethod": "deposit"}})
    reply = _send(client, "/messages", {"message": "Can I see the bank details for my confirmed order?"})
    assert reply.status_code == 200 and reply.headers["Cache-Control"] == "no-store"
    assert message in reply.get_json()["message"] and reply.get_json()["state"] == "completed"
    assert all(value not in reply.get_data(as_text=True) for value in BANK.values())
    assert store.documents[PATH]["orderId"] == ORDER["id"]
    assert store.documents[PATH]["customerDraft"] == {"paymentMethod": "deposit"}
    assert not store.documents[PATH].get("recentTurns")
    provider.assert_not_called()
    order.assert_not_called()


@pytest.mark.parametrize("message", [
    "I want to order GM2 Pro Earbuds and pay by bank transfer.",
    "Buy a GM2 Pro Earbuds set and pay by bank transfer.",
    "Buy an Aura Lamp and pay by bank transfer.",
])
def test_browsing_transfer_words_do_not_swallow_an_explicit_purchase(bank_app, monkeypatch, message):
    client, store, business, _, order = bank_app
    buds = catalogue()[0]
    monkeypatch.setattr(service, "session_catalog", lambda *_: {
        "business": business, "products": [buds, {**buds, "id": "aura-lamp", "name": "Aura Lamp",
                                                   "variants": [{**buds["variants"][0], "id": "v-aura"}]}],
    })
    reply = _send(client, "/messages", {"message": message})
    assert reply.status_code == 200
    assert reply.get_json()["action"] == "collect-item-quantity"
    assert store.documents[PATH]["state"] == "awaiting-item-quantity"
    assert all(value not in reply.get_data(as_text=True) for value in BANK.values())
    order.assert_not_called()


@pytest.mark.parametrize("name", ["Aura Power Bank", "Aura Power-Bank"])
def test_power_bank_details_are_product_questions_but_a_separate_transfer_still_works(bank_app, monkeypatch, name):
    client, _, business, provider, _ = bank_app
    fixture = {**catalogue()[0], "name": name, "description": "The USB-C port supports input and output."}
    monkeypatch.setattr(service, "session_catalog", lambda *_: {"business": business, "products": [fixture]})
    request = f"Can I get {name} details?"
    product = _send(client, "/messages", {"message": request})
    assert product.status_code == 200
    assert product.get_json()["action"] != "show-bank-details"
    assert "only after" not in product.get_json()["message"]

    provider.reset_mock()
    transfer = _send(client, "/messages", {"message": f"{request} Can I do a bank transfer?"})
    assert transfer.status_code == 200
    assert "only after the order is confirmed" in transfer.get_json()["message"]
    provider.assert_not_called()
