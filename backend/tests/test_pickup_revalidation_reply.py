"""Public proof conditions do not handle orders, tokens or scheduling."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import pytest

from app.services import public_chat_service, whatsapp_service
from app.services.pickup_revalidation_reply import pickup_revalidation_question, public_pickup_revalidation_reply
from test_meta_read_only_guards import _reply_text, channel_chat
from test_pickup_feasibility_gate import ask
from test_private_bank_replies import PATH, bank_app
from test_whatsapp_pilot import pilot


IMPLICIT = "Branch eka maru unama parana reference eka sure da, seller confirm karaganna oneda?"
EXPLICIT = "Pickup branch eka maru unama parana reference eka accept wenawada, shop eken confirm karaganna oneda?"
APPOINTMENT = "Pickup ශාඛාව මාරු වුණාම කලින් දාපු appointment එක ආයෙත් කඩෙන් තහවුරු කරගන්න ඕනෙද?"
SCREENSHOT = "After the pickup branch move, is an old order confirmation screenshot enough proof instead of the pickup reference?"
MOVE_RULE = "When the pickup branch changes, an existing pickup reference is accepted only after the seller confirms the move."
APPOINTMENT_RULE = (
    "Appointments booked for the previous pickup branch must be confirmed again by the seller before collection at the new branch."
)
SCREENSHOT_RULE = "After a pickup branch move, an order confirmation screenshot does not replace the pickup reference."
TA = "Pickup கிளை மாறிய பிறகு பழைய pickup reference இன்னும் ஏற்கப்படுமா?"


def test_only_narrow_public_questions_are_parsed():
    assert pickup_revalidation_question(IMPLICIT) == ("si-Latn", "reference", True)
    assert pickup_revalidation_question(EXPLICIT) == ("si-Latn", "reference", False)
    assert pickup_revalidation_question("Branch eka maru unama parana pickup reference eka sure da?") == (
        "si-Latn", "reference", False,
    )
    assert pickup_revalidation_question(APPOINTMENT) == ("si", "appointment", False)
    assert pickup_revalidation_question(TA) == ("ta", "reference", False)
    assert pickup_revalidation_question(SCREENSHOT) == ("en", "screenshot", False)


@pytest.mark.parametrize("question", [
    "Please book a pickup slot after the branch move.",
    "Is my order ready to collect at the pickup counter? Can you give me my pickup reference?",
    "After the pickup branch moves, is VD-81451 ready?",
    "What are pickup hours at the Junction Lane branch?",
    "After the pickup branch move, is the old pickup reference still valid? Tell the seller to confirm it for me.",
    "Branch eka maru unama parana bank reference eka sure da, seller confirm karaganna oneda?",
    "Can I use my old pickup reference now? It is 345902.",
    "What are your courier terms for checking a branch reference?",
    "After the pickup branch move, do buyers need to reconfirm the previous pickup appointment and pay a courier fee?",
])
def test_bookings_private_items_hours_and_mixed_requests_stay_outside(question):
    assert pickup_revalidation_question(question) is None


@pytest.mark.parametrize(("terms","expected"), [
    (MOVE_RULE, "confirms the pickup move"),
    ("The new branch accepts the existing pickup reference after the seller confirms it was moved.", "confirms the pickup move"),
    (MOVE_RULE + " Exceptions: Saturday pickups are excluded.", "can’t confirm"),
    (MOVE_RULE + " Old pickup references are accepted automatically when the branch moves.", "can’t confirm"),
    ("Only the showroom hours have changed.", "can’t confirm"),
    ("An existing pickup reference 345902 is accepted only after the seller confirms the move.", "can’t confirm"),
    ("The new branch accepts the existing pickup reference after the seller confirms it was moved. "
     "The policy applies to pickup references only after a second visit.", "can’t confirm"),
])
def test_seller_clauses_are_interpreted_only_when_complete_and_unambiguous(terms,expected):
    reply=public_pickup_revalidation_reply(terms,"reference",implicit=False,locale="en")
    assert expected in reply
    assert "345902" not in reply and "Saturday" not in reply
    assert public_pickup_revalidation_reply("", "reference", implicit=True, locale="en") is None


@pytest.mark.parametrize(("question","terms","locale","expected"), [
    (IMPLICIT,MOVE_RULE,"si","shop eken confirm kalata passe witharai"),
    (EXPLICIT,MOVE_RULE,"si","shop eken confirm kalata passe witharai"),
    (APPOINTMENT,APPOINTMENT_RULE,"si","ආයෙත් කඩෙන් තහවුරු කරගන්න"),
    (SCREENSHOT,SCREENSHOT_RULE,"en","does not replace the pickup reference"),
    (TA,MOVE_RULE + " Existing pickup references are accepted automatically after the branch moves.","ta",
     "உறுதிப்படுத்த முடியவில்லை"),
    (TA,"No branch pickup policy has been published.","ta","உறுதிப்படுத்த முடியவில்லை"),
])
def test_flask_uses_public_rule_without_history_provider_or_changed_checkout(bank_app, monkeypatch, question, terms, locale, expected):
    client,store,business,provider,place_order=bank_app
    business["storefrontPolicyAnswers"]={"openingHours":terms}
    business["storeLocation"]={"addressLine":"Fictional public address","mapUrl":"https://example.test/shop"}
    fields={"state":"browsing","cart":[{"variantId":"v-buds","quantity":2}],
            "customerDraft":{"address":{"line1":"Fictional private draft"}},
            "recentTurns":[{"role":"customer","text":"Any kettles?","aiHistoryVersion":1}]}
    store.put(PATH,{**store.documents[PATH],**deepcopy(fields)})
    blocked=Mock(side_effect=AssertionError("Public pickup proof cannot inspect an order or alert a seller"))
    monkeypatch.setattr(public_chat_service,"latest_order_for_session",blocked)
    monkeypatch.setattr(public_chat_service,"notify_seller_attention",blocked)
    response=ask(client,question,cart=[])
    assert response.status_code==200 and response.headers["Cache-Control"]=="no-store"
    data=response.get_json()
    assert data["state"]=="browsing" and data["action"]=="conversation" and data["readOnlyMenu"]
    assert data["language"]==locale and expected in data["message"]
    assert not any(text in response.get_data(as_text=True) for text in ("Fictional private draft","Fictional public address","https://"))
    assert all(store.documents[PATH].get(k)==v for k,v in fields.items())
    assert not {"order","suggestions","offerSeller","customerDraft","cart"} & data.keys()
    blocked.assert_not_called()
    provider.assert_not_called()
    place_order.assert_not_called()


def test_signed_public_revalidation_preserves_current_menu(channel_chat, monkeypatch):
    channel,store,sent,receive,session=channel_chat
    donor,=(p for p in store.documents if p.startswith(f"{channel}Conversations/") and p.count("/")==1)
    menu={"ordinary-menu-entry":{"text":"show products"}}
    expires=datetime.now(timezone.utc)+timedelta(minutes=5)
    store.put(donor,{**store.documents[donor],"menu":menu,"menuExpiresAt":expires})
    initial=deepcopy(store.documents[session])
    monkeypatch.setattr(public_chat_service,"session_catalog",lambda *_:{
        "business":{"name":"Fictional pickup shop","storefrontPolicyAnswers":{"openingHours":MOVE_RULE}},
        "products":[],
    })
    receive("fictional-public-revalidation",IMPLICIT)
    assert "shop eken confirm kalata passe witharai" in _reply_text(channel,sent)
    retained=store.documents[session]
    assert (store.documents[donor]["menu"],store.documents[donor]["menuExpiresAt"])==(menu,expires)
    assert all(retained.get(key)==initial.get(key) for key in (
        "state","status","cart","customerDraft","orderId","orderIds","recentTurns","replyLocale",
    ))
    whatsapp_service.notify_seller_attention.assert_not_called()
