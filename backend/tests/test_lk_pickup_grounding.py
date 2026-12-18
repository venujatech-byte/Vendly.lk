"""Pickup: missing disclosure must not be treated as an explicit no."""
import re

import pytest

from test_lk_storefront_transactions import CORPUS, chat, public_storefront


PICKUP_CASES = {
    case["shop"]: case for case in CORPUS["scenarios"]
    if case["intent"] == "pickup"
}
QUESTION = "Can I visit your shop to collect it in person?"


@pytest.mark.parametrize("location", [None, {"isOnlineOnly": False}],
                         ids=["missing-location", "not-marked-online-only"])
def test_missing_pickup_information_is_not_an_online_only_policy(public_storefront, location):
    send, chat = public_storefront
    reply = send(PICKUP_CASES["sparse"], QUESTION, storefront_overrides={
        "storeLocation": location,
    })
    message = reply["message"].casefold()
    assert re.search(r"pickup|collection|location|address|visit", message), message
    assert re.search(
        r"not (?:listed|set|provided|confirmed|specified|recorded)|"
        r"(?:hasn|haven)[’']t (?:listed|set|provided|confirmed)|"
        r"(?:can[’']t|cannot|can't) confirm|don[’']t have",
        message,
    ), message
    assert "online store" not in message and "no shop to visit" not in message
    assert "delivered to your address" not in message
    assert chat.cart == [] and not chat.session.get("orderId")


def test_explicit_online_only_policy_rules_out_visits(public_storefront):
    send, chat = public_storefront
    reply = send(PICKUP_CASES["sparse"], QUESTION, storefront_overrides={
        "storeLocation": {"isOnlineOnly": True},
    })
    message = reply["message"].casefold()
    assert re.search(r"online.?only|online store", message)
    assert re.search(r"no shop to visit|no (?:in-person )?pickup|not available (?:for )?pickup", message)
    assert "nugegoda" not in message
    assert chat.cart == [] and not chat.session.get("orderId")


def test_pickup_facts_are_kept_from_the_published_policy(public_storefront):
    send, chat = public_storefront
    # The seller published a pickup policy, but has not saved structured
    # address fields. The policy gives only suburb, hours and confirmation.
    reply = send(PICKUP_CASES["complete"], QUESTION)
    message = reply["message"].casefold()
    assert "nugegoda" in message
    assert "10:00" in message and "17:00" in message
    assert "confirm" in message
    assert "no shop to visit" not in message
    assert chat.cart == [] and not chat.session.get("orderId")
