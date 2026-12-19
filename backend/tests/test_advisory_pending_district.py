"""An exact reply to the advisory district prompt is not a substring search."""
from unittest.mock import patch

import pytest

from app.services.courier_service import exact_district_label, normalize_district
from scripts.replay_lk_storefront import Replay, SESSION_DOC, money_minor


@pytest.mark.parametrize(("message", "expected"), [
    ("  Kegalle?! ", "kegalle"), ("Kegalla", "kegalle"), ("කෑගල්ල", "kegalle"),
    ("கேகாலை", "kegalle"), ("Galle", "galle"), ("Nuwara  Eliya", "nuwara-eliya"),
    ("Nuwara-Eliya", "nuwara-eliya"), ("Ella", None), ("Kegalle or Galle", None),
    ("Not to Kegalle", None), ("Kegalle இல்லை", None), ("Kegalle දිස්ත්‍රික්කයට", None),
    ("Delivery district is Kegalle", None),
])
def test_exact_district_label_requires_the_whole_reply(message, expected):
    assert exact_district_label(message) == expected


@pytest.mark.parametrize(("message", "locale", "topic", "expected", "amount"), [
    ("Kegalle", "en", "fee", "kegalle", 58317),
    ("Kegalla?", "si-Latn", "fee", "kegalle", 58317),
    ("කෑගල්ල", "si", "fee", "kegalle", 58317),
    ("கேகாலை", "ta", "fee", "kegalle", 58317),
    ("Galle", "en", "fee", "galle", 21763),
    ("Kegalle", "en", "time", "kegalle", 58317),
])
def test_actual_pending_quote_uses_exact_buyer_label_with_existing_amount_and_draft(
    message, locale, topic, expected, amount,
):
    cart = [{"variantId": "fixture-item-01", "quantity": 1}]
    fixture = {
        "business": {"name": "Fictional merchant", "currency": "LKR", "status": "active"},
        "products": [{"id": "fixture-product", "name": "Fixture Lunch Bag", "availableStock": 5,
                      "sellingPriceMinor": 120500, "variants": [{"id": "fixture-item-01",
                      "availableStock": 5, "sellingPriceMinor": 120500, "weightGrams": 725}]}],
        "sessionState": "quoting-district",
        "sessionLanguage": "si" if locale == "si-Latn" else locale,
        "customerDraft": {"deliveryQuestion": topic, "deliveryNote": "Fictional packing note",
                          "address": {"district": "Jaffna", "line1": "Fictional on-file street"}},
        "cart": cart,
        "couriers": [{"id": "fixture-courier", "name": "Fictional Courier",
                      "firstKgPriceMinor": 29501, "extraKgPriceMinor": 8305, "averageDeliveryDays": 3,
                      "districtFirstKgPricesMinor": {"galle": 21763, "kegalle": 58317}}],
    }
    case = {"id": "actual-pending-label", "locale": locale, "question": message,
            "intent": "synthetic_advisory_fee_district", "fixture": "fictional",
            "expect": {"outcome": "supported", "facts": [], "mutation": "none"}}
    with Replay() as replay:
        reads = []
        original_quote = replay.service.delivery_quote

        def quote(db, tenant, district, weight):
            result = original_quote(db, tenant, district, weight)
            reads.append((district, weight, result["deliveryFeeMinor"]))
            return result

        with patch.object(replay.service, "delivery_quote", quote):
            reply = replay.case(case, fixture)
        assert reply["http"] == 200 and reply["action"] == "show-delivery-quote", reply
        assert reads == [(expected, 725, amount)]
        assert amount in money_minor(reply["reply"])
        assert not replay.domain_attempts and not replay.network_attempts
        assert not reply.get("nonChatWrites") and "Fictional on-file street" not in reply["reply"]
        stored = replay.store.documents[SESSION_DOC]
        assert stored["state"] == "browsing" and stored["cart"] == cart
        assert not stored.get("orderId") and not stored.get("paymentReceiptDraft")
        draft = stored["customerDraft"]
        assert draft["deliveryQuestion"] == topic and draft["deliveryNote"] == "Fictional packing note"
        assert draft["address"]["line1"] == "Fictional on-file street"
        assert normalize_district(draft["address"]["district"]) == expected
