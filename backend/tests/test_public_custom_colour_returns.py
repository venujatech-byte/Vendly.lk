"""Public custom-colour returns answer policy, never eligibility or an action."""
from copy import deepcopy
from unittest.mock import patch
from datetime import datetime, timedelta, timezone

import pytest

from app.services import public_chat_service, whatsapp_service
from app.services.public_custom_colour_returns import custom_colour_return_question, listed_custom_colour_exclusion
from scripts import replay_lk_storefront as route
from test_meta_read_only_guards import _orders, _reply_text, channel_chat  # noqa: F401
from test_whatsapp_pilot import pilot  # noqa: F401


ORDINARY = "Unopened and unused items in their original box with proof of purchase may be returned within 14 days from delivery."
LATHA = "Latha Cedar Shade"
EXPLICIT = "Custom colours of this product are not eligible for ordinary returns, even if unopened."
STATED = "Made of woven cotton. Custom colours are available. " + EXPLICIT
KNOWN_BOTH = "A linen shade. Ordinary returns: custom colours are excluded from the shop's ordinary returns, even if unopened and unused."
KNOWN_UNUSED = "Custom-colour orders of this product cannot be returned, even if unused."
EN = "Can I return a custom-color Latha Cedar Shade even if it's unopened?"
SI = "Latha Cedar Shade එක custom පාටකින් ගත්තොත්, පැකට් එක ඇරලා නැති වුණත් ආපහු දෙන්න පුළුවන්ද?"
LATN = "Latha Cedar Shade ekata custom color ekak order kaloth, pack eka open nokarath return karanna puluwanda?"
TA = "Latha Cedar Shade-ஐ விருப்ப நிறத்தில் வாங்கினால், பெட்டியைத் திறக்காவிட்டாலும் திருப்பிக் கொடுக்க முடியுமா?"


def _listing(product_id, title, source="", supplement=""):
    return {
        "id": product_id, "name": title, "categoryName": "Textile Shades", "availableStock": 8,
        "sellingPriceMinor": 179900, "description": source, "aiDescription": supplement,
        "variants": [{"id": product_id+"-standard", "availableStock": 8, "sellingPriceMinor": 179900,
                      "size": "Standard", "sku": product_id+"-sku"}],
    }


class ReadOnlyReplay(route.Replay):
    def __enter__(self):
        super().__enter__()
        self.calls = []
        @self.app.after_request
        def capture(response):
            self.body = response.get_json(silent=True) or {}
            return response
        for method in ("storefront_intent", "generate_catalogue_answer", "conversation_language",
                       "translate_chat_message", "model_conversation_history", "notify_seller_attention",
                       "sync_ai_failure_notification", "cheapest_courier_quote"):
            def unexpected(*_args, method=method, **_kwargs):
                self.calls.append(method)
                raise AssertionError(f"Public custom colour answer called {method}")
            self.stack.enter_context(patch.object(self.service, method, unexpected))
        return self


def _post(message, locale, primary, ordinary=ORDINARY, supplement="", duplicate=False, wrong=False):
    # The current selected model already has an exclusion and a saved cart;
    # neither may stand in for the explicitly named model.
    product = _listing("latha", LATHA, primary, supplement)
    other = _listing("nearby", "Latha Cedar Shade Mini" if not duplicate else LATHA, STATED)
    fixture = {
        "business": {"name": "Fictional Textile Shop", "currency": "LKR", "storefrontPolicyAnswers": {"returns": ordinary}},
        "products": [other] if wrong else [product, other], "shownProductIds": ["nearby"] if wrong else ["nearby", "latha"],
        "selectedProductId": "nearby", "detailProductId": "nearby",
        "cart": [{"variantId": "nearby-standard", "quantity": 2}], "customerDraft": {"deliveryNote": "Fictional note"},
    }
    case = {"id": "custom-shade-test", "fixture": "fictional", "locale": locale,
            "intent": "custom_colour_policy", "question": message,
            "expect": {"outcome": "supported", "facts": [], "mutation": "none",
                       "actions": ["conversation"], "productIds": [], "currentProductId": "nearby"}}
    with ReadOnlyReplay() as replay:
        result = replay.case(case, fixture)
        assert result["passed"], result
        assert replay.body["readOnlyMenu"] and not replay.calls
        saved = replay.store.documents[route.SESSION_DOC]
        for field in ("cart", "customerDraft", "detailProductId", "selectedProductId"):
            assert saved[field] == fixture[field]
        assert saved["lastShownProductIds"] == fixture["shownProductIds"]
        assert not saved.get("recentTurns") and not saved.get("checkoutQuote") and not saved.get("orderId")
        assert not replay.domain_attempts and not replay.network_attempts
    return result["reply"]


@pytest.mark.parametrize(("question","locale","seller_description","shop_terms","supplement","expected"), [
    (EN, "en", KNOWN_BOTH, ORDINARY, "", ("ordinary returns, even if unopened and unused",)),
    (SI, "si", "Custom colours are available.", ORDINARY, EXPLICIT, ("තහවුරු කරන්න බැහැ",)),
    (LATN, "si-Latn", STATED, "Custom colours can be returned if unopened.", "", ("thahawuru karanna ba",)),
    (TA, "ta", KNOWN_UNUSED, ORDINARY, "", ("சாதாரண", "பயன்படுத்தாவிட்டாலும்")),
])
def test_four_fresh_real_storefront_controls(question, locale, seller_description, shop_terms, supplement, expected):
    reply = _post(question, locale, seller_description, shop_terms, supplement)
    assert all(mark in reply for mark in expected), reply
    assert "14" not in reply and "refund" not in reply.casefold()
    if locale == "si-Latn":
        assert not any("඀" <= symbol <= "෿" for symbol in reply)


def test_named_full_listing_not_similar_selected_or_ambiguous():
    answer = _post(EN, "en", STATED, wrong=True)
    assert "can’t find that exact item" in answer and "excludes" not in answer
    answer = _post(EN, "en", STATED, duplicate=True)
    assert "More than one listing" in answer and "excludes" not in answer


def test_explicit_language_request_is_kept_without_provider():
    assert "සාමාන්‍ය" in _post(EN+" Reply in Sinhala.", "si", STATED)


@pytest.mark.parametrize("seller", [
    "",
    "Non-returnable.",
    "Custom colours are available. This item is usually returned unopened.",
    "Custom sizes of this product cannot be returned.",
    "Custom colours of a different model are not eligible for ordinary returns.",
    "Custom colours of this product may be returned unopened.",
    "Custom colours of this product cannot be returned unless its box is unopened.",
    STATED+" However, the exclusion does not apply to web orders.",
    STATED+" Custom colours of this product may be returned unopened.",
    STATED+" Please bring it back unopened within seven days.",
    STATED+" Except where the buyer needs a replacement.",
    STATED+" This does not apply if the product is unopened.",
    "Example only. "+EXPLICIT,
    STATED+" விருப்ப நிறத்தையும் திருப்பித்தரலாம்.",
    STATED+"\n" + EXPLICIT,
])
def test_unbound_conflicting_ambiguous_or_qualified_seller_terms_never_supply_an_exclusion(seller):
    assert listed_custom_colour_exclusion({"description": seller, "aiDescription": EXPLICIT}, ORDINARY) is None
    assert "can’t confirm" in _post(EN, "en", seller, supplement=EXPLICIT)


@pytest.mark.parametrize("message", [
    "Can I return an unopened Latha Cedar Shade in standard red?",
    "Can I return a custom-colour Latha Cedar Shade and ask for a refund?",
    "Can I return a custom-colour Latha Cedar Shade if the shop sent the wrong shade?",
    "Can I return a custom-colour Latha Cedar Shade or another shade?",
    "Can I return a custom-colour Latha Cedar Shade? Start a return for me.",
    "Please start a return for my custom-colour Latha Cedar Shade.",
    "Can I return a custom-colour product?",
    "What is your return policy for unopened, unused items?",
    "How many days do I have to report an item that arrived defective?",
    "Latha Cedar Shade eke custom colour eka waradiyata ewuwoth return karala refund ganna puluwanda?",
    "Can I return a custom-colour previous product?",
    "Can I return that shade if I order it in a custom colour?",
])
def test_generic_seller_terms_and_compound_active_or_defect_flows_do_not_belong_here(message):
    assert custom_colour_return_question(message) is None


def test_signed_channel_reply_preserves_active_menu_existing_cart_draft_and_other_listing(channel_chat, pilot, monkeypatch):
    channel, store, sent, receive, session = channel_chat
    stamp = f"{channel}LastInboundAt"
    store.put(session, {**store.documents[session], stamp: datetime.now(timezone.utc)-timedelta(seconds=30),
                         "state": "browsing", "selectedProductId": "nearby", "detailProductId": "nearby",
                         "cart": [{"variantId": "nearby-standard", "quantity": 1}],
                         "customerDraft": {"deliveryNote": "Fictional note"}})
    before = deepcopy(store.documents[session])
    sender, = (p for p in store.documents if p.startswith(f"{channel}Conversations/") and p.count("/") == 1)
    menu = {"existing": {"text": "show products"}}
    expiry = datetime.now(timezone.utc)+timedelta(minutes=5)
    store.put(sender, {**store.documents[sender], "menu": menu, "menuExpiresAt": expiry})
    monkeypatch.setattr(public_chat_service, "session_catalog", lambda *_: {
        "business": {"storefrontPolicyAnswers": {"returns": ORDINARY}},
        "products": [_listing("latha", LATHA, STATED), _listing("nearby", "A different shade")],
    })
    receive("custom-colour-policy-signed", LATN)
    text = _reply_text(channel, sent)
    assert "ordinary returns walata adala na" in text and "pack eka open karala nathath" in text
    current = store.documents[session]
    assert current[stamp] > before[stamp]
    envelopes = {stamp, "lastMessage", "lastMessageRole", "hiddenFromSellerInbox"}
    assert {k: v for k, v in current.items() if k not in envelopes} == {
        k: v for k, v in before.items() if k not in envelopes
    }
    assert (store.documents[sender]["menu"], store.documents[sender]["menuExpiresAt"]) == (menu, expiry)
    assert not _orders(store)
    whatsapp_service.notify_seller_attention.assert_not_called()
