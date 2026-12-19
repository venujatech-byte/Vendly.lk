"""Published tabletop stand facts are not orders or wall-mount advice."""
from copy import deepcopy
from unittest.mock import Mock, patch

import pytest

from app.services.frame_tabletop_stand import frame_stand_question, published_frame_stand
from scripts.replay_lk_storefront import Replay, SESSION_DOC, SESSION_ID, SESSION_TOKEN, money_minor
from app.services import ai_service, public_chat_service as chat
from test_guest_checkout_courier_availability import SESSION_DOC as CHECKOUT_SESSION, business_state, checkout, checkout_preview, say
from test_meta_read_only_guards import _orders, _reply_text, _state, channel_chat
from test_whatsapp_pilot import pilot


def item(pid, name, description, **values):
    return {"id": pid, "name": name, "description": description, "categoryName": "Photo Frames",
            "sellingPriceMinor": 192500, "availableStock": 3,
            "variants": [{"id": f"{pid}-sku", "availableStock": 3, "sellingPriceMinor": 192500}], **values}


FRAMES = [
    item("whorl", "Whorl Lake Photo Frame", "A tabletop stand is sold separately."),
    item("wood", "Palu Fold Art Frame", "An attached easel stand is included for tabletop display."),
    item("sea", "Ocean Weave Picture Frame", "The frame does not have a table stand."),
    item("rock", "Muthu Rim Photo Frame", "மேசையில் நிறுத்துவதற்கான ஸ்டாண்ட் பெட்டியில் சேர்க்கப்பட்டுள்ளது."),
    item("wall", "Satin Hook Photo Frame", "Wall hanger is included.", aiDescription="A tabletop stand is included."),
]


@pytest.mark.parametrize(("source", "expected"), [
    ("A tabletop stand is included.", "included"),
    ("This photo frame comes with an attached easel stand.", "included"),
    ("The frame does not have a table stand.", "absent"),
    ("Package does not include a tabletop stand.", "absent"),
    ("A matching tabletop easel stand is sold separately.", "separate"),
    ("A table-top stand is included.", "included"),
    ("Package contents:\nA tabletop stand is included.", "included"),
    ("In the box: a tabletop stand is included.", "included"),
    ("මේස පාදයක් පෙට්ටියට ඇතුළත්", "included"),
    ("மேசையில் நிறுத்துவதற்கான ஸ்டாண்ட் பெட்டியில் சேர்க்கப்படவில்லை.", "absent"),
    ("A tabletop stand is available separately.", None),
    ("A tabletop stand is included. The wall hook is sold separately.", None),
    ("The following applies only to warranty returns. A tabletop stand is included.", None),
    ("The following package detail applies to the showroom display frame only, not the item for sale. A tabletop stand is included.", None),
    ("A tabletop stand is included. Only if you order the Studio Bundle.", None),
    ("Package contents:\nA tabletop stand is included. Wall hangers are attached.", None),
    ("In the box: a tabletop stand is included for the display frame only.", None),
    ("A tabletop stand is included only with the small size.", None),
    ("A tabletop stand is included. A tabletop stand is not included.", None),
    ("Wall hooks only. Portrait and landscape mounting supported.", None),
    ("Other models:\nA tabletop stand is included.", None),
    ("Returns policy:\nA tabletop stand is included.", None),
    ("Warranty & returns. A tabletop stand is included.", None),
    ("Warranty and returns\nA tabletop stand is included.", None),
    ("Package contents:\nWarranty & returns\nA tabletop stand is included.", None),
    ("Product details: a tabletop stand is included.", None),
    ("This is a review: a tabletop stand is included.", None),
    ("The seller recommends the optional tabletop stand.", None),
    ("A tabletop stand is included?", None),
    ("Is a tabletop stand included?", None),
    ("A tabletop stand is included...", None),
    ('"A tabletop stand is included."', None),
    ("A tabletop stand is included; not with lower-priced options.", None),
    ("Display package — A tabletop stand is included.", None),
])
def test_only_unambiguous_complete_primary_stand_facts_are_supported(source, expected):
    assert published_frame_stand({"description": source,
                                  "aiDescription": "This photo frame comes with an attached easel stand."}) == expected


def test_frame_hardware_is_not_extended_to_unverified_options():
    description = "A tabletop stand is included."
    assert published_frame_stand({"description": description, "hasSizes": True}) is None
    assert published_frame_stand({"description": description, "variants": [{"id": "x"}, {"id": "y"}]}) is None


@pytest.mark.parametrize("message", [
    "Please add the Whorl Lake Photo Frame to my cart.",
    "How do I install a tabletop stand on my frame?",
    "I am looking for a replacement easel for my frame.",
    "Will this take 8×10 photos or 12×10?",
    "Does this frame include wall hangers?",
])
def test_other_actions_or_specifications_are_not_tabletop_inclusion(message):
    assert not frame_stand_question(message)


def _actual(message, locale, *, selected="wood", products=FRAMES, session_state="browsing",
            show_detail=True, shown=None):
    fixture = {
        "business": {"name": "Fictional Frame Seller", "status": "active", "currency": "LKR"},
        "products": products, "shownProductIds": [p["id"] for p in products] if shown is None else shown,
        "previousShownProductIds": ["inactive-frame"], "selectedProductId": selected,
        "detailProductId": selected if show_detail else None,
        "sessionState": session_state, "sessionLanguage": "si" if locale == "si-Latn" else locale,
        "cart": [{"variantId": "wood-sku", "quantity": 1}],
        "customerDraft": {"deliveryNote": "Fictional packing note", "address": {"district": "Colombo"}},
    }
    case = {"id": "actual-frame-inclusion", "question": message, "locale": locale,
            "intent": "synthetic_frame_stand", "fixture": "fictional",
            "expect": {"outcome": "supported", "facts": [], "mutation": "none"}}
    with Replay() as replay:
        with patch.object(replay.service, "storefront_intent") as provider, \
             patch.object(replay.service, "model_conversation_history") as history, \
             patch.object(replay.service, "delivery_quote") as courier:
            result = replay.case(case, fixture)
        assert (result["http"], result["action"], result["state"]) == (200, "conversation", "browsing"), result
        provider.assert_not_called()
        history.assert_not_called()
        courier.assert_not_called()
        assert not replay.domain_attempts and not replay.network_attempts and not result.get("nonChatWrites")
        assert not money_minor(result["reply"])
        stored = replay.store.documents[SESSION_DOC]
        for field in ("cart", "customerDraft", "selectedProductId", "detailProductId", "previousShownProductIds"):
            assert fixture[field] == stored[field]
        assert stored["lastShownProductIds"] == fixture["shownProductIds"]
        assert not stored.get("pendingVariantId") and not stored.get("orderId") and not stored.get("recentTurns")
        assert len([key for key in replay.store.documents if key.startswith(f"{SESSION_DOC}/messages/")]) == 2
        return result["reply"]


@pytest.mark.parametrize(("message", "locale", "grounded"), [
    ("Does the Ocean Weave Picture Frame include a tabletop stand?", "en", "does not come with a tabletop stand"),
    ("Palu Fold Art Frame එක මේසෙ උඩ තියාගන්න පාදයක් එක්ක එනවද?", "si", "මේස පාදයක් ලැබෙනවා"),
    ("Whorl Lake Photo Frame eka desk eke thiyanna tabletop stand eka box eke enawada, nathnam wenama ganna oneda?",
     "si-Latn", "wenama wikunanawa"),
    ("Muthu Rim Photo Frame மேசையில் நிறுத்துவதற்கான ஸ்டாண்ட் பெட்டியில் சேர்க்கப்பட்டுள்ளதா?",
     "ta", "ஸ்டாண்ட் சேர்க்கப்பட்டுள்ளது"),
    ("I rent and can’t put hooks on the wall. මේ frame එකට මේසෙ උඩ හිටවන්න පාදයක් එක්ක එනවද?",
     "mixed", "මේස පාදයක් ලැබෙනවා"),
    ("Is a tabletop stand included with the Satin Hook Photo Frame?", "en", "can’t confirm from the seller"),
])
def test_actual_storefront_localizes_current_primary_fact_without_order_or_context_change(message, locale, grounded):
    assert grounded in _actual(message, locale)


@pytest.mark.parametrize("source", [
    "The following applies only to warranty returns. A tabletop stand is included.",
    "The following package detail applies to the showroom display frame only, not the item for sale. A tabletop stand is included.",
    "A tabletop stand is included. Only if you order the Studio Bundle.",
    "A tabletop stand is included. The wall hook is sold separately.",
    "Package contents:\nA tabletop stand is included. Only for selected sizes.",
])
def test_actual_rejects_scope_dropped_by_prior_draft_even_in_normal_same_listing(source):
    active = item("scoped", "Cedar Display Photo Frame", source)
    reply = _actual("Does the Cedar Display Photo Frame include a tabletop stand?", "en",
                    products=[*FRAMES, active])
    assert "can’t confirm from the seller’s listing" in reply
    assert "Cedar Display" not in reply and "a tabletop stand is included" not in reply


@pytest.mark.parametrize(("source", "phrase"), [
    ("Package contents:\nA matching tabletop stand is included.", "a tabletop stand is included"),
    ("The package does not include a tabletop stand.", "does not come with a tabletop stand"),
    ("A tabletop stand is sold separately.", "is sold separately"),
])
def test_confirmed_facts_never_echo_seller_marked_title_or_option_label(source, phrase):
    title = "Nacre LKR 4,250.75 7 Left Photo Frame"
    record = item("marked", title, source, variants=[{"id": "marked-row", "size": "ONLY 8 LEFT",
                  "sellingPriceMinor": 422500, "availableStock": 8}])
    reply = _actual(f"Does the {title} include a tabletop stand?", "en", products=[*FRAMES, record])
    assert phrase in reply
    assert not any(s in reply for s in ("Nacre", "LKR", "Left", "LEFT", "4,250.75", "8"))


def test_stale_or_unlisted_frame_never_reuses_focused_product_fact():
    stale = _actual("Does this frame include a tabletop stand?", "en", selected="inactive-frame")
    unlisted = _actual("Does the Unlisted Meadow Photo Frame include a tabletop stand?", "en")
    assert "listing name" in stale and "current listings" in unlisted
    assert "Palu Fold" not in stale + unlisted and "lists a tabletop stand with" not in stale + unlisted


def test_prior_active_selection_is_not_this_frame_after_the_displayed_list_changes():
    message = "මේ frame එකට මේස පාදයක් එක්ක එනවද?"
    # A new catalogue view clears detail but may leave a live older selected ID.
    wrong = _actual(message, "si", selected="wood", show_detail=False, shown=["sea", "wall"])
    assert "Palu Fold" not in wrong and "Listing එකේ නම" in wrong
    correct = _actual(message, "si", selected="wood", show_detail=False, shown=["wood"])
    assert "ලැබෙනවා" in correct and "Palu Fold" not in correct


@pytest.mark.parametrize(("show_detail", "shown", "grounded"), [
    (False, [], "listing name"),
    (False, ["wood"], "a tabletop stand is included"),
    (True, [], "a tabletop stand is included"),
])
def test_actual_only_live_frame_still_needs_current_view_for_demonstrative(show_detail, shown, grounded):
    unrelated = {"id": "cloth", "name": "Fictional Display Cloth", "categoryName": "Cleaning"}
    assert grounded in _actual("Does this frame include a tabletop stand?", "en",
                               products=[FRAMES[1], unrelated], show_detail=show_detail, shown=shown)


def test_exact_name_does_not_need_a_current_view():
    assert "a tabletop stand is included" in _actual(
        "Does the Palu Fold Art Frame include a tabletop stand?", "en", products=[FRAMES[1]],
        selected="older-frame", show_detail=False, shown=[])


def test_generic_furniture_or_stand_does_not_bind_existing_frame():
    for message in ("Does the table frame include a tabletop stand?", "Does the computer monitor have a desk stand?"):
        q = frame_stand_question(message)
        assert not q or (q.target(FRAMES, {"selectedProductId": "wood"}) is None and not q.is_frame_reference())


def test_asking_if_the_stand_is_separate_does_not_leave_quantity_pending():
    case = {"id": "actual-two-turn-frame-inclusion", "locale": "si-Latn", "intent": "synthetic_frame_stand",
            "question": "Whorl Lake Photo Frame eka tabletop stand eka box eke enawada, nathnam wenama ganna oneda?",
            "fixture": "fictional", "expect": {"outcome": "supported", "facts": [], "mutation": "none"}}
    fixture = {"business": {"name": "Fictional Frame Seller", "status": "active", "currency": "LKR"},
               "products": FRAMES, "selectedProductId": "wood", "detailProductId": "wood", "sessionState": "browsing",
               "shownProductIds": [p["id"] for p in FRAMES], "cart": [{"variantId": "wood-sku", "quantity": 1}]}
    with Replay() as replay:
        first = replay.case(case, fixture)
        assert first["action"] == "conversation" and "wenama wikunanawa" in first["reply"]
        second = replay.client.post(f"/api/v1/public/chat/sessions/{SESSION_ID}/messages",
                                    headers={"X-Chat-Session-Token": SESSION_TOKEN}, json={"message": "1"})
        assert second.status_code == 200
        assert replay.store.documents[SESSION_DOC]["cart"] == fixture["cart"]
        assert not replay.domain_attempts and not replay.network_attempts


def test_signed_separate_or_box_uses_static_fact_without_checkout_or_title(channel_chat, monkeypatch):
    channel, store, sent, receive, session = channel_chat
    marked = item("marked", "Nacre Only 7 Left Photo Frame", "A tabletop stand is sold separately.")
    sample = [*FRAMES, marked]
    monkeypatch.setattr(chat, "session_catalog", lambda *_: {
        "business": {"name": "Fictional gallery", "status": "active"}, "products": sample,
    })
    current = store.documents[session]
    store.put(session, {**current, "cart": [{"variantId": "wood-sku", "quantity": 1}],
                        "customerDraft": {"deliveryNote": "Fictional note", "address": {"district": "Kandy"}}})
    before = _state(store, session)
    unexpected = Mock(side_effect=AssertionError("No model, courier or seller notification for a package question"))
    for name in ("storefront_intent", "model_conversation_history", "delivery_quote", "notify_seller_attention"):
        monkeypatch.setattr(chat, name, unexpected)
    monkeypatch.setattr(ai_service, "request_ai_text", unexpected)
    receive("mock-signed-frame-stand-question",
            "Nacre Only 7 Left Photo Frame eka tabletop stand eka box eke enawada, nathnam wenama ganna oneda?")
    reply = _reply_text(channel, sent)
    assert "wenama wikunanawa" in reply and "Nacre" not in reply and "7 Left" not in reply
    assert _state(store, session) == before and not _orders(store)
    unexpected.assert_not_called()


def test_existing_pinned_checkout_is_not_replaced_by_package_question(checkout):
    client, store, _, courier, _ = checkout
    checkout_preview(client, store, courier)
    before, business = deepcopy(store.documents[CHECKOUT_SESSION]), business_state(store)
    status, reply = say(client, "Does the Palu Fold Art Frame include a tabletop stand?")
    assert status == 200 and reply["action"] == "confirm-order" and not reply.get("order")
    assert business_state(store) == business
    after = store.documents[CHECKOUT_SESSION]
    assert all(after.get(k) == before.get(k) for k in ("state", "cart", "customerDraft", "checkoutQuote", "orderId"))
