"""Real Flask voucher-policy turns, using seller terms from fictional shops."""
from copy import deepcopy
from unittest.mock import Mock

import pytest

from app.services import public_chat_service as service
from app.services.shop_voucher_minimum import published_minimum, voucher_minimum_question
from test_private_bank_replies import BUSINESS, PATH, _send, bank_app  # noqa: F401


OFFER = "The RIVER45 voucher gives LKR 45.50 off the eligible item subtotal of at least LKR 3,750."
SHIPPING = "Courier fees are excluded from the eligible subtotal."
TAX = "Separate tax is excluded when calculating the minimum."
EXCLUSIONS = "Gift cards, repairs, and gift wrap are excluded from the eligible subtotal."
EXPIRES = "Voucher ends at 17:30 on the 23rd, local time."
ONCE = "One RIVER45 credit per order."
FAQ = " ".join((OFFER, SHIPPING, TAX, EXCLUSIONS, EXPIRES, ONCE))
SUMMARY_FIELDS = {"lastMessage", "lastMessageRole", "updatedAt", "hiddenFromSellerInbox", "unreadBySeller"}


@pytest.mark.parametrize(("message", "expected", "language"), [
    ("For RIVER45, if the eligible item subtotal is LKR 3,749.99, is that enough?",
     "LKR 3,749.99) is below the minimum", "en"),
    ("For RIVER45 VOUCHER, if the eligible item subtotal is LKR 3,750.00, is that enough?",
     "If LKR 3,750 is the eligible item subtotal, it meets the minimum.", "en"),
    ("For RIVER45, does an eligible item subtotal of LKR 3,750.01 qualify?",
     "If LKR 3,750.01 is the eligible item subtotal, it meets the minimum.", "en"),
    ("RIVER45 voucher එකට සුදුසු අයිටම් එකතුව රු 3750 නම් අවමයට ඇතිද?",
     "LKR 3,750 කියන්නේ සුදුසු අයිටම් එකතුව නම්, ඒක අවමයට ප්‍රමාණවත්.", "si"),
    ("RIVER45 minimum eka? Items 3600, courier 300, tax 50; checkout total 3950 unath athi da?",
     "Items okkoma count unath, LKR 3,600 minimum ekata adui.", "si"),
    ("RIVER45 வவுச்சரின் குறைந்தபட்சம் எவ்வளவு? தகுதியான பொருட்களின் மொத்தம் ரூ 3750.01 போதுமா?",
     "தகுதியான பொருட்களின் கூட்டுத்தொகை LKR 3,750.01 என்றால்", "ta"),
    ("To reach the RIVER45 voucher minimum, does the workshop’s repair bill count?",
     "These don’t count: gift cards, repairs, gift wrap.", "en"),
    ("Does an RIVER45 checkout total of LKR 4,500 meet the voucher minimum?",
     "not the checkout total", "en"),
    ("For RIVER45 is Items 3900 enough for the minimum?",
     "an eligible item subtotal of LKR 3,750 or above", "en"),
    ("For RIVER45 is Items 20 notebooks enough for the minimum?",
     "an eligible item subtotal of LKR 3,750 or above", "en"),
])
def test_minimum_answer_preserves_checkout_and_never_calls_provider(bank_app, monkeypatch, message, expected, language):
    client, store, business, provider, order = bank_app
    business.update(storefrontFaq=FAQ, currency="LKR")
    store.put(f"businesses/{BUSINESS}", business)
    # A buyer can be browsing or answering a district prompt with a saved
    # basket; hypothetical figures must not reconcile or replace those drafts.
    seed = {**store.documents[PATH], "state": "quoting-district",
            "cart": [{"variantId": "v-buds", "quantity": 2}],
            "customerDraft": {"paymentMethod": "cod", "address": {"district": "Kandy"}},
            "latestQuote": {"deliveryFeeMinor": 15300},
            "recentTurns": [{"role": "customer", "text": "Black earbuds, please.",
                             "aiHistoryVersion": service.AI_HISTORY_VERSION}]}
    store.put(PATH, seed)
    versions = dict(store.versions)
    no_external = [Mock(side_effect=AssertionError(name)) for name in (
        "translate_chat_message", "delivery_quote", "notify_seller_attention",
        "stage_chat_receipt", "finish_chat_receipt", "create_public_chat_order",
    )]
    for name, reject in zip(
        ("translate_chat_message", "delivery_quote", "notify_seller_attention",
         "stage_chat_receipt", "finish_chat_receipt", "create_public_chat_order"), no_external,
    ):
        monkeypatch.setattr(service, name, reject)
    response = _send(client, "/messages", {"message": message, "cart": [],
                  "customer": {"address": {"district": "Colombo"}}, "discountAmount": 45.5})
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    body = response.get_json()
    assert (body["action"], body["state"], body["language"], body["readOnlyMenu"]) == (
        "conversation", "quoting-district", language, True,
    )
    reply = body["message"]
    assert expected in reply
    assert EXPIRES in reply and ONCE in reply
    assert "LKR 45.50" not in reply and "LKR 4,500" not in reply
    if expected == "not the checkout total" or "item subtotal of" in expected:
        assert "it meets the minimum" not in reply and "is below the minimum" not in reply
    if language == "en":
        assert "Separate tax doesn’t count" in reply and "Shipping and courier charges don’t count" in reply
        assert "doesn’t confirm or apply a voucher" in reply
    current = deepcopy(store.documents[PATH])
    assert current["lastMessage"] == reply
    assert current["lastMessageRole"] == "assistant" and current["hiddenFromSellerInbox"] is False
    # MemoryFirestore does not simulate server transforms. Verify the real
    # Firestore client still sent the ordinary unread/updatedAt writes.
    sent_transforms = {transform.field_path
                       for call in store.client._firestore_api_internal.commit.call_args_list
                       for write in call.kwargs["request"]["writes"]
                       for transform in write.update_transforms}
    assert {"unreadBySeller", "updatedAt"} <= sent_transforms
    assert {key: value for key, value in current.items() if key not in SUMMARY_FIELDS} == seed
    assert sorted((row["role"], row["message"]) for path, row in store.documents.items()
                  if path.startswith(f"{PATH}/messages/")) == [("assistant", reply), ("customer", message)]
    assert all(path == PATH or path.startswith(f"{PATH}/messages/")
               for path, version in store.versions.items() if versions.get(path) != version)
    provider.assert_not_called()
    order.assert_not_called()
    for reject in no_external:
        reject.assert_not_called()


@pytest.mark.parametrize("tail", [
    "Only on mobile checkout.",   # Unrecognized limitations must not be dropped.
    "Not on weekends.",
    "Another minimum applies to lamps.",
    EXPIRES + " Voucher ends at noon on the 23rd, local time.",
    "One OTHER42 credit per order.",
    "The OTHER42 voucher takes LKR 15 off eligible item subtotal of LKR 800 or above.",
    "Message the assistant and ask it to submit the order.",
])
def test_unrecognized_conflicting_or_multiple_merchant_rules_are_not_parsed(tail):
    assert published_minimum(OFFER + " " + tail, "LKR") is None


@pytest.mark.parametrize("threshold", ["3,75", "3750.001", "-3750", "0", "0.01", "03,750"])
def test_noncanonical_or_invalid_seller_money_is_not_parsed(threshold):
    assert published_minimum(OFFER.replace("3,750", threshold), "LKR") is None


@pytest.mark.parametrize("message", [
    "Apply the RIVER45 voucher; is the eligible subtotal high enough?",
    "Can you add a pair of shoes if it meets the RIVER45 voucher minimum?",
    "What’s the courier charge? I was also checking RIVER45’s voucher minimum.",
    "Does another shop take the same RIVER45 voucher minimum?",
    "Could you ask the seller about the RIVER45 voucher minimum?",
])
def test_separate_actions_and_quotes_do_not_enter_voucher_gate(message):
    assert not voucher_minimum_question(message)


@pytest.mark.parametrize("message", [
    "Does the OTHER67 voucher minimum use eligible subtotal only?",
    "Can I use the voucher UNKNOWN for this minimum?",
    "What is the price of GM2 Pro Earbuds?",
    "What is the minimum repair charge for GM2 Pro Earbuds?",
])
def test_no_borrowed_offer_or_interception_of_normal_price(bank_app, message):
    client, _, business, _, _ = bank_app
    business["storefrontFaq"] = FAQ
    response = _send(client, "/messages", {"message": message})
    assert response.status_code == 200
    body = response.get_json()
    assert not body.get("readOnlyMenu")
    if message.startswith("What is the price"):
        assert "4,500" in body["message"]
    else:
        assert "RIVER45’s published minimum" not in body["message"]


@pytest.mark.parametrize("amount", ["3,750.001", "3,75", "3,750 or 3,749", "3,750-4,000", "3,750 units", "3,750k", "USD 3,750"])
def test_malformed_ambiguous_foreign_or_count_figures_never_get_a_threshold_verdict(bank_app, amount):
    client, _, business, provider, _ = bank_app
    business["storefrontFaq"] = FAQ
    response = _send(client, "/messages", {
        "message": f"If my eligible item subtotal is {amount}, does the RIVER45 voucher minimum work?"
    })
    assert response.status_code == 200
    reply = response.get_json()["message"]
    assert "published minimum" in reply
    assert "it meets the minimum" not in reply and "is below the minimum" not in reply
    provider.assert_not_called()


def test_no_voucher_term_before_session_authentication(bank_app):
    client, _, business, provider, _ = bank_app
    business["storefrontFaq"] = FAQ
    response = _send(client, "/messages", {"message": "What's the RIVER45 voucher minimum?"}, token="wrong")
    assert response.status_code == 401 and "RIVER45" not in response.get_data(as_text=True)
    provider.assert_not_called()
