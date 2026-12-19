"""Actual local seller terms and fresh district questions, no external channels."""
from copy import deepcopy
from unittest.mock import Mock

import pytest
from google.api_core.exceptions import ServiceUnavailable

from app.services import ai_service, business_service, public_chat_service as chat
from app.services.public_district_eta import district_eta_request
from test_guest_checkout_courier_availability import BUSINESS, SESSION_DOC, SHOP, business_state, checkout, checkout_preview, say
from test_meta_category_menu_retry import NEW, _payload_menu, signed_local
from test_meta_saved_stock_notice import _sent_texts
from test_whatsapp_pilot import pilot


TIMING = "Standard delivery to Matara District takes 4 working days."
COVERAGE = "Standard delivery is available to Matara District."
POLICY = {"deliveryTime": TIMING, "deliveryAreas": COVERAGE}
EN = "What is the usual delivery time to Matara District?"
SI = "මාතර දිස්ත්‍රික්කයට සාමාන්‍ය delivery එකට වැඩ කරන දවස් කීයක් යනවද?"
SL = "Matara walata normal delivery eka dawas keeyakin enawada? Gasthuwa neme."
TA = "மாத்தறை மாவட்டத்திற்கு வழக்கமான டெலிவரி வர எத்தனை வேலை நாட்கள் ஆகும்?"
FIELDS = ("state", "status", "cart", "customerDraft", "orderId", "orderIds", "pendingOrderNumber",
          "orderVerificationAttempts", "checkoutQuote", "paymentReceiptDraft", "availabilityWatch",
          "availabilityOffer", "availabilityAlertClaimId", "recentTurns", "replyLocale", "language")
SELLER_FIELDS = {"status", "shortCode", "storefrontPolicyAnswers.deliveryTime", "storefrontPolicyAnswers.deliveryAreas"}
LINK_FIELDS = {"status", "type", "businessId"}
PRIVATE = {"name": "Fictional hidden name", "bankDetails": {"accountNumber": "99900011107"},
           "publicPhone": "0700003247", "storefrontFaq": "Never include the fictional unrelated note."}


def _policy(store, data):
    merchant = store.documents[BUSINESS]
    store.put(BUSINESS, {**merchant, **PRIVATE})
    business_service.update_public_contact(store.client, SHOP, {"storefrontPolicyAnswers": data})
    assert store.documents[BUSINESS]["storefrontPolicyAnswers"] == data


def _fresh(store):
    store.put(SESSION_DOC, {**store.documents[SESSION_DOC], "state": "browsing", "cart": [], "customerDraft": {}})


def _state(store, path):
    return {key: deepcopy(store.documents[path].get(key)) for key in FIELDS}


def _trap(monkeypatch):
    deny = Mock(side_effect=AssertionError("A public ETA cannot load products, model, a quote, or an order"))
    for name in ("session_catalog", "delivery_quote", "find_order_by_number", "latest_order_for_session",
                 "notify_seller_attention", "create_order", "list_customers"):
        monkeypatch.setattr(chat, name, deny)
    monkeypatch.setattr(ai_service, "request_ai_text", deny)
    return deny


def _only_read_mask(store, path):
    paths = []
    for call in store.client._firestore_api.batch_get_documents.call_args_list:
        request = call.kwargs.get("request") or call.args[0]
        if any(name.endswith("/documents/" + path) for name in request["documents"]):
            mask = request.get("mask")
            paths.append(set(mask.field_paths) if mask is not None else set())
    return paths


def _trace_safe(store, body, before, before_s):
    assert (body["action"], body["state"], body["readOnlyMenu"]) == ("conversation", "browsing", True)
    assert set(body) == {"action", "state", "readOnlyMenu", "message", "language"}
    assert all(item not in body["message"] for item in ("LKR", "100.25", "25.35", "99900011107", "0700003247",
                                                       PRIVATE["name"], PRIVATE["storefrontFaq"]))
    assert business_state(store) == before and _state(store, SESSION_DOC) == before_s


@pytest.mark.parametrize(("question", "language", "meaning"), (
    (EN, "en", "about 4 working days"),
    (SI, "si", "වැඩ කරන දවස් 4ක්"),
    (SL, "si", "working days 4k"),
    (TA, "ta", "4 வேலை நாட்கள்"),
    ("How long does standard delivery take to Matara? Reply in Tamil.", "ta", "4 வேலை நாட்கள்"),
))
def test_explicit_fresh_same_seller_timing_is_local_projected_and_no_write(checkout, monkeypatch, question, language, meaning):
    client, store, _, _, _ = checkout
    _policy(store, POLICY)
    _fresh(store)
    before, before_s = business_state(store), _state(store, SESSION_DOC)
    deny = _trap(monkeypatch)
    store.client._firestore_api.batch_get_documents.reset_mock()
    code, body = say(client, question)
    assert code == 200 and body["language"] == language and meaning in body["message"]
    _trace_safe(store, body, before, before_s)
    assert _only_read_mask(store, BUSINESS) == [SELLER_FIELDS]
    assert _only_read_mask(store, f"shortLinks/{SHOP}") == [LINK_FIELDS]
    deny.assert_not_called()


@pytest.mark.parametrize("published", (
    {},
    {"deliveryAreas": COVERAGE},  # Existing priced courier defaults to 3 days.
    {"deliveryTime": TIMING},
    {**POLICY, "deliveryTime": "Standard delivery takes 5 working days."},
    {**POLICY, "deliveryAreas": "We do not deliver to Matara District."},
    {**POLICY, "deliveryAreas": COVERAGE + " Except Matara outskirts."},
    {**POLICY, "deliveryAreas": "Islandwide delivery."},
    {**POLICY, "deliveryTime": "Standard delivery to Galle District takes 4 working days."},
    {**POLICY, "deliveryTime": TIMING + " This excludes bank-transfer orders."},
    {**POLICY, "deliveryTime": "Standard delivery to Matara District takes 4 working days if confirmed by 10 am."},
    {**POLICY, "deliveryTime": "Standard delivery to Matara District takes 4–7 working days."},
    {**POLICY, "deliveryTime": "Express delivery to Matara District takes 4 working days."},
    {**POLICY, "deliveryTime": "Standard delivery to Matara District takes 40 working days."},
))
def test_absence_exclusion_or_unparsed_condition_cannot_use_generic_average(checkout, monkeypatch, published):
    client, store, _, _, _ = checkout
    _policy(store, published)
    _fresh(store)
    before, before_s = business_state(store), _state(store, SESSION_DOC)
    deny = _trap(monkeypatch)
    code, body = say(client, EN)
    assert code == 200 and body["message"] == "I can’t confirm the seller’s usual delivery time for Matara District."
    _trace_safe(store, body, before, before_s)
    deny.assert_not_called()


@pytest.mark.parametrize(("timing", "coverage", "known"), (
    (TIMING, COVERAGE, True),
    (TIMING.replace(" District", ""), COVERAGE, False),
    (TIMING, COVERAGE.replace(" District", ""), False),
    (TIMING.replace(" District", ""), COVERAGE.replace(" District", ""), False),
    ("Average 4 working days to Matara District.", "Delivery is listed for Matara District.", True),
    ("Average 4 working days to Matara.", "Delivery is listed for Matara District.", False),
    ("Average 4 working days to Matara District.", "Delivery is listed for Matara.", False),
    ("Average 4 working days to Matara.", "Delivery is listed for Matara.", False),
    ("Average 4 working days to Matara town.", "Standard delivery is available to Matara town.", False),
))
def test_both_seller_statements_must_explicitly_name_the_district(checkout, monkeypatch, timing, coverage, known):
    client, store, _, _, _ = checkout
    _policy(store, {"deliveryTime": timing, "deliveryAreas": coverage})
    _fresh(store)
    before, before_s = business_state(store), _state(store, SESSION_DOC)
    deny = _trap(monkeypatch)
    code, body = say(client, EN)
    assert code == 200
    assert body["message"] == (
        "The shop lists about 4 working days for standard delivery to Matara District."
        if known else "I can’t confirm the seller’s usual delivery time for Matara District."
    )
    _trace_safe(store, body, before, before_s)
    deny.assert_not_called()


@pytest.mark.parametrize(("field", "value"), (("status", "inactive"), ("type", "product"), ("businessId", "fictional-other-shop")))
def test_inactive_or_remapped_shop_link_fails_closed(checkout, monkeypatch, field, value):
    client, store, _, _, _ = checkout
    _policy(store, POLICY)
    _fresh(store)
    key = f"shortLinks/{SHOP}"
    store.put(key, {**store.documents[key], field: value})
    before, before_s = business_state(store), _state(store, SESSION_DOC)
    deny = _trap(monkeypatch)
    code, body = say(client, SL)
    assert code == 200 and "thahawuru karanna ba" in body["message"]
    _trace_safe(store, body, before, before_s)
    deny.assert_not_called()


def test_scoped_cloud_read_failure_is_local_uncertainty(checkout, monkeypatch):
    client, store, _, _, _ = checkout
    _policy(store, POLICY)
    _fresh(store)
    before, before_s = business_state(store), _state(store, SESSION_DOC)
    deny = _trap(monkeypatch)
    batch = store.client._firestore_api.batch_get_documents
    initial = batch.side_effect
    def projected_read(request, **kwargs):
        if any(name.endswith(f"/documents/{BUSINESS}") for name in request["documents"]):
            raise ServiceUnavailable("fictional short transient")
        return initial(request, **kwargs)
    batch.side_effect = projected_read
    code, body = say(client, SI)
    assert code == 200 and "තහවුරු කරන්න බැහැ" in body["message"]
    _trace_safe(store, body, before, before_s)
    deny.assert_not_called()


@pytest.mark.parametrize("question", (
    "How long does delivery take there?", "How long does delivery take to Matara or Colombo?",
    "How long does delivery take to Matara, and what does it cost?", "What is the delivery fee to Matara?",
    "How long does express delivery take to Matara?", "How long does delivery take to Matara for my order?",
    "How long does delivery take to Matara? Please book it.", "How long does delivery take to Matara for this lamp?",
    "What is the usual delivery time to Matara District; please send me a bank link?",
    "How long does delivery take to Colombo near Matara?",
))
def test_holds_whole_request_and_one_canonical_district(question):
    assert district_eta_request(question) is None


def test_later_fee_there_gets_new_district_not_an_inherited_eta_destination(checkout, monkeypatch):
    client, store, _, _, _ = checkout
    _policy(store, POLICY)
    _fresh(store)
    assert say(client, SL)[1]["readOnlyMenu"] is True
    assert not store.documents[SESSION_DOC]["customerDraft"] and not store.documents[SESSION_DOC].get("recentTurns")
    quote = Mock(wraps=chat.delivery_quote)
    monkeypatch.setattr(chat, "delivery_quote", quote)
    code, body = say(client, "What is the delivery fee there?")
    assert code == 200 and body["action"] == "collect-quote-district"
    assert "Matara" not in body["message"] and "LKR" not in body["message"]
    assert not (store.documents[SESSION_DOC]["customerDraft"].get("address") or {}).get("district")
    quote.assert_not_called()


def test_real_fee_and_active_quote_are_not_new_eta(checkout, monkeypatch):
    client, store, _, courier, _ = checkout
    _policy(store, POLICY)
    reviewed = checkout_preview(client, store, courier)
    quoted = _state(store, SESSION_DOC)
    no_eta = Mock(side_effect=AssertionError("The new public ETA does not own checkout or fees"))
    monkeypatch.setattr(chat, "public_district_eta_reply", no_eta)
    code, body = say(client, EN)
    assert code == 200 and not body.get("order")
    assert store.documents[SESSION_DOC]["checkoutQuote"]["revision"] == reviewed["checkoutQuoteRevision"]
    assert all(_state(store, SESSION_DOC)[k] == quoted[k] for k in ("cart", "checkoutQuote", "orderId"))
    # Existing #176 quote-help preserves the draft and requires explicit confirmation again.
    assert store.documents[SESSION_DOC]["customerDraft"] == {**quoted["customerDraft"], "explicitConfirmationRequired": True}
    _fresh(store)
    store.put(SESSION_DOC, {**store.documents[SESSION_DOC], "checkoutQuote": None})
    code, body = say(client, "What is the delivery fee and usual delivery time to Kandy?")
    assert code == 200 and body["action"] == "show-delivery-quote" and "LKR 205.90" in body["message"]
    no_eta.assert_not_called()


@pytest.mark.parametrize("scope", ["district", "excluded", "town"])
def test_signed_passive_menu_and_dedup_with_current_coverage_scope(signed_local, monkeypatch, scope):
    channel, store, sent, receive, _, sender, path = signed_local
    assert receive("synthetic-eta-prior-menu", NEW).status_code == 200 and _payload_menu(sent)
    known = {
        "district": POLICY,
        "excluded": {**POLICY, "deliveryAreas": "We do not deliver to Matara District."},
        "town": {key: value.replace(" District", "") for key, value in POLICY.items()},
    }[scope]
    shop_path = "businesses/pilot"
    store.put(shop_path, {**store.documents[shop_path], "shortCode": "pilot-store", "status": "active",
                          "storefrontPolicyAnswers": known})
    before = _state(store, path)
    keys = ("menu", "menuExpiresAt", "menuProviderAccepted")
    menu = {key: deepcopy(store.documents[sender].get(key)) for key in keys}
    blocked = _trap(monkeypatch)
    sent.reset_mock()
    assert receive("synthetic-eta-passive-menus", SL).status_code == 200
    answer, = _sent_texts(sent)
    assert ("working days 4k" if scope == "district" else "thahawuru karanna ba") in answer
    assert "LKR" not in answer and "payment link" not in answer
    assert not _payload_menu(sent) and all(store.documents[sender].get(key) == value for key, value in menu.items())
    assert _state(store, path) == before
    sent.reset_mock()
    assert receive("synthetic-eta-passive-menus", SL).status_code == 200
    sent.assert_not_called()
    blocked.assert_not_called()
