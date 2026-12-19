"""Signed normal fake events, never a real Meta event or credential."""
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import hmac
import json
from unittest.mock import Mock

import httpx
import pytest

from app.services import ai_service, public_chat_service as service, whatsapp_service
from scripts.replay_lk_storefront import offline_sockets
from test_chat_conversation import catalogue
from test_whatsapp_pilot import pilot, SETTINGS, webhook  # noqa: F401


OLD = "Show me GM2 Pro Earbuds"
NEW = "Show me Runner Shoes"


def _accepted(response_body=None, **_):
    return httpx.Response(200, json=response_body or {"message_id":"fictional-accepted"},
                          request=httpx.Request("POST","https://example.test"))


def _rate_limited(**_):
    # This stub explicitly declines without accepting the message.
    return httpx.Response(429, json={"error":{"code":4}}, request=httpx.Request("POST","https://example.test"))


def _choices(payload):
    if payload.get("type") == "interactive":
        action = payload["interactive"].get("action") or {}
        states = [entry["reply"]["id"] for entry in action.get("buttons", [])]
        states.extend(row["id"] for section in action.get("sections", []) for row in section.get("rows", []))
        return set(states)
    if isinstance(payload.get("message"), dict):
        return {entry["payload"] for entry in payload["message"].get("quick_replies", [])}
    return set()


def _payloads(sent):
    return [call.kwargs["json"] for call in sent.call_args_list if "json" in call.kwargs]


@pytest.fixture(params=["whatsapp","messenger"])
def signed_local(pilot, monkeypatch, request):
    app, store, sent = pilot
    client = app.test_client()
    channel = request.param
    fixed_second = int(datetime.now(timezone.utc).timestamp())
    settings = {**SETTINGS, "CHANNEL":"messenger", "businessId":"pilot"}
    if channel=="messenger":
        monkeypatch.setattr("app.api.whatsapp.seller_connection_config", lambda *a,**k: settings)

    def receive(mid, text):
        if channel=="whatsapp":
            return webhook(client,message_id=mid,text=text,timestamp=str(fixed_second))
        event = {"sender":{"id":"987654321"}, "recipient":{"id":settings["PHONE_NUMBER_ID"]},
                 "timestamp":fixed_second*1000,"message":{"mid":mid,"text":text}}
        data=json.dumps({"object":"page","entry":[{"id":settings["PHONE_NUMBER_ID"],"messaging":[event]}]}).encode()
        digest=hmac.new(settings["APP_SECRET"].encode(),data,hashlib.sha256).hexdigest()
        return client.post("/api/v1/webhooks/messenger/pilot", data=data, content_type="application/json",
                           headers={"X-Hub-Signature-256":f"sha256={digest}"})

    products = catalogue()
    monkeypatch.setattr(service,"session_catalog",lambda *_: {
        "business":{"name":"Fictional reliability shop","status":"active"},"products":products,
    })
    monkeypatch.setattr(ai_service,"request_ai_text",Mock(return_value=None))
    deny=Mock(side_effect=AssertionError("Ordinary browsing must not change orders, payments or notifications"))
    for name in ("create_order","create_public_chat_order","update_order","update_order_status",
                 "notify_seller_attention","stage_chat_receipt","finish_chat_receipt"):
        monkeypatch.setattr(service,name,deny)
    monkeypatch.setattr(whatsapp_service,"notify_seller_attention",deny)
    real=whatsapp_service.answer_public_message
    answer=Mock(wraps=real)
    monkeypatch.setattr(whatsapp_service,"answer_public_message",answer)
    with offline_sockets(deny):
        assert receive("synthetic-start","English").status_code==200
        sent.reset_mock()
        answer.reset_mock()
        sender, = (path for path in store.documents if path.startswith(f"{channel}Conversations/") and path.count("/")==1)
        session = "publicChatSessions/" + store.documents[sender]["sessionId"]
        before={key:deepcopy(store.documents[session].get(key)) for key in ("cart","customerDraft","orderId","paymentReceiptDraft")}
        yield channel,store,sent,receive,answer,sender,session
        assert before=={key:store.documents[session].get(key) for key in before}
    deny.assert_not_called()


def _event(store, sender, channel, mid):
    return store.documents[f"{sender}/{channel}Events/{hashlib.sha256(mid.encode()).hexdigest()}"]


def _text(answer):
    return [entry.args[3]["message"] for entry in answer.call_args_list]


def _payload_menu(sent):
    return set().union(*[_choices(payload) for payload in _payloads(sent)])


def test_confirmed_delivery_duplicate_is_a_noop(signed_local):
    channel,store,sent,receive,answer,sender,_=signed_local
    first=receive("synthetic-confirmed-id",OLD)
    assert first.status_code==200
    previous=len(sent.call_args_list)
    assert previous>=1
    menu=deepcopy(store.documents[sender]["menu"])
    second=receive("synthetic-confirmed-id",OLD)
    assert second.status_code==200 and len(sent.call_args_list)==previous
    assert _text(answer)==[OLD] and store.documents[sender]["menu"]==menu
    assert _event(store,sender,channel,"synthetic-confirmed-id")["state"]=="sent"
    print(json.dumps({"channel":channel,"scenario":"confirmed duplicate","botTurns":len(answer.call_args_list),
                      "additionalProviderCalls":len(sent.call_args_list)-previous}))


def test_definite_decline_retry_keeps_pending_menu_when_no_newer_turn(signed_local):
    channel,store,sent,receive,answer,sender,_=signed_local
    sent.return_value=_rate_limited()
    first=receive("synthetic-declined-id",OLD)
    assert first.status_code==503
    assert _event(store,sender,channel,"synthetic-declined-id")["state"]=="ready"
    menu=set(store.documents[sender]["menu"])
    assert menu and _payload_menu(sent)==menu
    sent.reset_mock()
    sent.return_value=_accepted()
    assert receive("synthetic-declined-id",OLD).status_code==200
    assert _text(answer)==[OLD] and _payload_menu(sent)==menu
    sends=sent.call_count
    assert receive("synthetic-declined-id",OLD).status_code==200 and sent.call_count==sends
    print(json.dumps({"channel":channel,"scenario":"definite decline; no newer turn","botTurns":len(answer.call_args_list),
                      "retriedMenuMatchesCurrent":_payload_menu(sent)==menu}))


@pytest.mark.parametrize("remote_accepted_before_timeout",[False,True])
def test_ambiguous_timeout_local_retry_cannot_observe_remote_acceptance(signed_local, remote_accepted_before_timeout):
    channel,store,sent,receive,answer,sender,_=signed_local
    accepted=[]
    calls=0
    def post(*_a,**kwargs):
        nonlocal calls
        calls+=1
        if calls==1:
            if remote_accepted_before_timeout:
                accepted.append(deepcopy(kwargs.get("json")))
            raise httpx.ReadTimeout("fictional unknown result")
        accepted.append(deepcopy(kwargs.get("json")))
        return _accepted()
    sent.side_effect=post
    assert receive("synthetic-unknown-id",OLD).status_code==503
    assert _event(store,sender,channel,"synthetic-unknown-id")["state"]=="ready"
    assert receive("synthetic-unknown-id",OLD).status_code==200
    after=calls
    assert receive("synthetic-unknown-id",OLD).status_code==200 and calls==after
    assert _text(answer)==[OLD]
    repeated=remote_accepted_before_timeout and len(accepted)>1 and accepted[0]==accepted[1]
    assert repeated is remote_accepted_before_timeout
    print(json.dumps({"channel":channel,"scenario":"unknown network outcome","botTurns":len(answer.call_args_list),
                      "firstFakeRemoteAccepted":remote_accepted_before_timeout,"sameFakeRemotePayloadAcceptedTwice":repeated,
                      "localWebhookResponses":[503,200,200]}))


def test_definitely_rejected_category_menu_is_retired_only_after_newer_controls_are_accepted(signed_local):
    channel,store,sent,receive,answer,sender,session=signed_local
    sent.return_value=_rate_limited()
    assert receive("synthetic-menu-old-id",OLD).status_code==503
    stale=set(store.documents[sender]["menu"])
    assert stale and _payload_menu(sent)==stale
    assert _event(store,sender,channel,"synthetic-menu-old-id")["state"]=="ready"
    sent.reset_mock()
    sent.return_value=_accepted()
    assert receive("synthetic-menu-new-id",NEW).status_code==200
    active=set(store.documents[sender]["menu"])
    assert store.documents[sender]["sessionId"]==session.rsplit("/",1)[-1]
    assert active and active.isdisjoint(stale) and _payload_menu(sent)==active
    before=deepcopy(store.documents[sender])
    assert before["menuProviderAccepted"] is True
    sent.reset_mock()
    assert receive("synthetic-menu-old-id",OLD).status_code==200
    sent.assert_not_called()
    event=_event(store,sender,channel,"synthetic-menu-old-id")
    assert event["state"]=="superseded-category-menu" and event["reply"] is None
    assert store.documents[sender]["menu"]==before["menu"] and store.documents[sender]["menuExpiresAt"]==before["menuExpiresAt"]
    assert _text(answer)==[OLD,NEW]
    assert receive("synthetic-menu-old-id",OLD).status_code==200
    sent.assert_not_called()
    print(json.dumps({"channel":channel,"scenario":"definitely rejected pure category chooser; newer accepted menu",
                      "oldMenuCount":len(stale),"newMenuCount":len(active),"oldControlsRedelivered":0,
                      "currentMenuReinstalled":False,"botTurns":len(answer.call_args_list)}))


def test_later_read_only_reply_does_not_make_queued_browse_menu_stale(signed_local):
    channel,store,sent,receive,answer,sender,_=signed_local
    store.put("businesses/pilot", {**store.documents["businesses/pilot"], "status":"active"})
    sent.return_value=_rate_limited()
    assert receive("synthetic-still-current-menu",OLD).status_code==503
    prior=deepcopy(store.documents[sender])
    assert prior["menu"]
    sent.reset_mock()
    sent.return_value=_accepted()
    question="How can I contact the seller?"
    assert receive("synthetic-read-only-info",question).status_code==200
    assert not _payload_menu(sent)
    assert store.documents[sender]["menu"]==prior["menu"] and store.documents[sender]["menuExpiresAt"]==prior["menuExpiresAt"]
    sent.reset_mock()
    assert receive("synthetic-still-current-menu",OLD).status_code==200
    assert _payload_menu(sent)==set(prior["menu"])
    assert _text(answer)==[OLD,question]
    print(json.dumps({"channel":channel,"scenario":"later lasting read-only info","botTurns":len(answer.call_args_list),
                      "queuedOldControlsStillCurrent":_payload_menu(sent)==set(store.documents[sender]["menu"])}))


@pytest.mark.parametrize("first_definitely_rejected", [False, True])
def test_unknown_old_control_send_is_not_retired_even_after_newer_confirmed_menu(signed_local, first_definitely_rejected):
    channel, store, sent, receive, answer, sender, _ = signed_local
    mid = "synthetic-unknown-prior-menu"
    if first_definitely_rejected:
        sent.return_value = _rate_limited()
        assert receive(mid, OLD).status_code == 503
        assert _event(store, sender, channel, mid)["categoryMenuRejected"] is True
    sent.side_effect = httpx.ReadTimeout("fictional unknown result")
    assert receive(mid, OLD).status_code == 503
    old = set(store.documents[sender]["menu"])
    assert old and _event(store, sender, channel, mid)["categoryMenuRejected"] is False
    sent.side_effect = None
    sent.return_value = _accepted()
    assert receive("synthetic-newer-unknown-control", NEW).status_code == 200
    active = set(store.documents[sender]["menu"])
    assert active.isdisjoint(old) and store.documents[sender]["menuProviderAccepted"] is True
    sent.reset_mock()
    assert receive(mid, OLD).status_code == 200
    assert _payload_menu(sent) == old
    assert _event(store, sender, channel, mid)["state"] == "sent"
    assert _text(answer) == [OLD, NEW]
    assert set(store.documents[sender]["menu"]) == active


@pytest.mark.parametrize("newer_outcome", ["rate limited", "format fallback"])
def test_newer_menu_not_accepted_as_controls_does_not_allow_retirement(signed_local, newer_outcome):
    channel, store, sent, receive, answer, sender, _ = signed_local
    sent.return_value = _rate_limited()
    assert receive("synthetic-not-retirable-old", OLD).status_code == 503
    old = set(store.documents[sender]["menu"])
    if newer_outcome == "rate limited":
        assert receive("synthetic-not-accepted-new", NEW).status_code == 503
    else:
        formatting = httpx.Response(400, json={"error": {"code": 100}},
                                    request=httpx.Request("POST", "https://example.test"))
        sent.side_effect = [formatting, _accepted()]
        assert receive("synthetic-not-accepted-new", NEW).status_code == 200
        sent.side_effect = None
    assert store.documents[sender]["menuProviderAccepted"] is False
    active = set(store.documents[sender]["menu"])
    assert active and old.isdisjoint(active)
    sent.reset_mock()
    sent.return_value = _accepted()
    assert receive("synthetic-not-retirable-old", OLD).status_code == 200
    assert _payload_menu(sent) == old and _event(store, sender, channel, "synthetic-not-retirable-old")["state"] == "sent"
    assert _text(answer) == [OLD, NEW]
    assert set(store.documents[sender]["menu"]) == active
    assert store.documents[sender]["menuProviderAccepted"] is False


def test_plain_information_still_retries_after_newer_category_menu(signed_local):
    channel, store, sent, receive, answer, sender, _ = signed_local
    store.put("businesses/pilot", {**store.documents["businesses/pilot"], "status": "active"})
    question = "How can I contact the seller?"
    sent.return_value = _rate_limited()
    assert receive("synthetic-plain-old", question).status_code == 503
    assert not _event(store, sender, channel, "synthetic-plain-old").get("categoryBrowseMenu")
    sent.return_value = _accepted()
    assert receive("synthetic-plain-new", NEW).status_code == 200
    prior = deepcopy(store.documents[sender])
    assert prior["menuProviderAccepted"] and prior["menu"]
    sent.reset_mock()
    assert receive("synthetic-plain-old", question).status_code == 200
    assert sent.call_count == 1 and not _payload_menu(sent)
    assert _event(store, sender, channel, "synthetic-plain-old")["state"] == "sent"
    assert _text(answer) == [question, NEW]
    assert store.documents[sender]["menu"] == prior["menu"]


def test_seller_paused_chat_cannot_deliver_a_ready_category_retry(signed_local):
    channel, store, sent, receive, answer, sender, session = signed_local
    sent.return_value = _rate_limited()
    assert receive("synthetic-category-paused", OLD).status_code == 503
    prior = deepcopy(store.documents[sender])
    store.put(session, {**store.documents[session], "aiPaused": True})
    sent.reset_mock()
    sent.return_value = _accepted()
    assert receive("synthetic-category-paused", OLD).status_code == 200
    sent.assert_not_called()
    assert _event(store, sender, channel, "synthetic-category-paused")["state"] == "sent"
    assert _text(answer) == [OLD]
    assert store.documents[sender]["menu"] == prior["menu"]
