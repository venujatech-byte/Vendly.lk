"""Own one-sentence receipt review goes through the existing protected reader."""
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import pytest

from app.services import ai_service, public_chat_service as chat
from app.services.linked_receipt_review import own_receipt_review_locale
from scripts.replay_lk_storefront import Replay, SESSION_DOC, SESSION_ID, SESSION_TOKEN
from test_linked_uploaded_receipt_review import (
    URL_CANARY, SECOND, REVIEW_PAYLOAD, ask_web, no_secret, order, owned_state,
    rpc_projection, save_report, setup_web, shield,
)
from test_meta_read_only_guards import _linked_session, _reply_text, channel_chat
from test_whatsapp_pilot import pilot


LOCAL = {
    "si": "මම කලින් යවපු බැංකු රිසිට් එක කඩෙන් බලලා ඉවරද?",
    "si-Latn": "Mama kalin yawapu bank slip eka seller balala iwarada?",
    "ta": "நான் ஏற்கெனவே அனுப்பிய வங்கி ரசீதை விற்பனையாளர் சரிபார்த்தாரா?",
}
# The same current session can contain a valid verified bank report and a
# separate shop-issued receipt. A generic follow-up must not select the former.
EXCHANGE_HISTORY = {
    "si": "මාරු කරන්න කඩෙන් දුන්න මුද්‍රිත රිසිට් එක යැව්වා, බැංකු ස්ලිප් එක නෙමෙයි.",
    "si-Latn": "Exchange ekata shop eken print karapu receipt eka yewwa, bank slip eka nemei.",
    "ta": "மாற்றத்திற்காகக் கடை அச்சிட்ட ரசீதை அனுப்பினேன், வங்கி ரசீதை அல்ல.",
}
GENERIC = {
    "si": "මම කලින් යවපු රිසිට් එක කඩෙන් පරීක්ෂා කරලාද?",
    "si-Latn": "Mama kalin yavapu receipt eka shop eken check karalada?",
    "ta": "நான் சமர்ப்பித்த ரசீதை கடையினர் சரிபார்த்தாரா?",
}
TEXT = {
    "si": {"verified": "මේ රිසිට් එක තහවුරු කළා", "submitted": "තවම ඒක තහවුරු කළා කියලා සටහන් කරලා නැහැ",
           "absent": "තහවුරු කරලාද කියලා මට කියන්න බැහැ", "draft": "රිසිට් එක යවන පියවර තවම ඉවර නැහැ"},
    "si-Latn": {"verified": "receipt eka verify karapu", "submitted": "thawama eka verify karapu bawa record karala na",
                "absent": "mata thahawuru karanna ba", "draft": "receipt eka yawana step eka thawama iwara na"},
    "ta": {"verified": "இந்த ரசீதைச் சரிபார்த்ததாக", "submitted": "இன்னும் பதிவு செய்யவில்லை",
           "absent": "உறுதிப்படுத்த முடியவில்லை", "draft": "ரசீதைச் சமர்ப்பிக்கும் படி இன்னும் முடியவில்லை"},
}


def _seed_exchange_history(store, session, locale):
    text = EXCHANGE_HISTORY[locale]
    store.put(f"{session}/messages/synthetic-prior-exchange-receipt", {
        "role": "customer", "message": text, "createdAt": datetime(2026, 12, 18, tzinfo=timezone.utc),
    })
    store.put(session, {**store.documents[session], "recentTurns": [
        {"role": "customer", "text": text, "aiHistoryVersion": chat.AI_HISTORY_VERSION},
    ]})


def _changes(store, versions):
    return {key for key, value in store.versions.items() if value != versions.get(key)}


def _assert_query_parent_and_fields(store, session, expected):
    _, queries = rpc_projection(store)
    assert len(queries) == expected
    if queries:
        request = queries[0]
        assert request["parent"].endswith(session)
        query = request["structured_query"]
        assert query.limit == 2 and query.where.field_filter.field.field_path == "orderId"
        assert {item.field_path for item in query.select.fields} == {
            "orderId", "orderNumber", "receipt.id", "reportedAmountMinor", "verifiedAmountMinor", "verifiedBy", "verifiedAt",
        }


@pytest.mark.parametrize("locale", tuple(LOCAL))
@pytest.mark.parametrize("mode", ["verified", "submitted", "absent", "draft", "other-session", "wrong-source"])
def test_whole_local_receipt_review_uses_nothing_but_own_report(monkeypatch, locale, mode):
    with Replay() as replay, monkeypatch.context() as local:
        status = "partially-paid" if mode == "verified" else "pending-payment"
        record = order("VD-21345", status, **({"customerContactSource": "seller-entry"} if mode == "wrong-source" else {}))
        report = "absent" if mode in {"draft", "other-session"} else "submitted" if mode == "wrong-source" else mode
        order_path = setup_web(replay, record, report, draft=mode == "draft")
        if mode == "other-session":
            save_report(replay.store, "publicChatSessions/fictional-other-guest", order_path, "own-order", "submitted")
        before = owned_state(replay.store, SESSION_DOC)
        versions = dict(replay.store.versions)
        rpc, _ = rpc_projection(replay.store)
        rpc.run_query.reset_mock()
        rpc.batch_get_documents.reset_mock()
        forbidden = shield(local)
        response = ask_web(replay, LOCAL[locale])
        want = "absent" if mode in {"other-session", "wrong-source"} else mode
        assert response["action"] == "show-order-info" and response["readOnlyMenu"] is True
        assert response["language"] == ("si" if locale == "si-Latn" else locale)
        assert set(response) == REVIEW_PAYLOAD and TEXT[locale][want] in response["message"]
        no_secret(response["message"])
        assert owned_state(replay.store, SESSION_DOC) == before
        changed = _changes(replay.store, versions)
        assert len([path for path in changed if path.startswith(SESSION_DOC + "/messages/")]) == 2
        assert all(path == SESSION_DOC or path.startswith(SESSION_DOC + "/messages/") for path in changed)
        _assert_query_parent_and_fields(replay.store, SESSION_DOC, 0 if mode in {"draft", "wrong-source"} else 1)
        order_reads = [call.kwargs["request"] for call in rpc.batch_get_documents.call_args_list
                       if any("/orders/" in doc for doc in call.kwargs["request"]["documents"])]
        assert len(order_reads) == (0 if mode == "draft" else 2 if mode == "verified" else 1)
        for request in order_reads:
            assert all(doc.endswith("/orders/own-order") for doc in request["documents"])
            assert not ({"bankDetails", "customerSnapshot", "phone", "totalAmountMinor", "balanceAmountMinor"}
                        & set(request["mask"].field_paths))
        assert not replay.domain_attempts and not replay.network_attempts
        forbidden.assert_not_called()


def test_whole_unrelated_session_token_cannot_trigger_report_lookup(monkeypatch):
    with Replay() as replay, monkeypatch.context() as local:
        setup_web(replay, order("VD-21345"), "submitted")
        api, _ = rpc_projection(replay.store)
        api.run_query.reset_mock()
        before = dict(replay.store.versions)
        denied = shield(local)
        response = replay.client.post(f"/api/v1/public/chat/sessions/{SESSION_ID}/messages",
            headers={"X-Chat-Session-Token": SESSION_TOKEN + "-different"}, json={"message": LOCAL["si"]})
        assert response.status_code == 401
        assert not _changes(replay.store, before) and not rpc_projection(replay.store)[1]
        denied.assert_not_called()


@pytest.mark.parametrize("locale", tuple(GENERIC))
def test_generic_exchange_receipt_never_reads_the_separate_verified_bank_report(monkeypatch, locale):
    with Replay() as replay, monkeypatch.context() as local:
        setup_web(replay, order("VD-21345", "partially-paid"), "verified")
        _seed_exchange_history(replay.store, SESSION_DOC, locale)
        owner = Mock(side_effect=AssertionError("Generic receipt selected an unrelated bank report"))
        local.setattr(chat, "own_receipt_review_state", owner)
        api, _ = rpc_projection(replay.store)
        api.run_query.reset_mock()
        versions = dict(replay.store.versions)
        response = ask_web(replay, GENERIC[locale])
        owner.assert_not_called()
        _assert_query_parent_and_fields(replay.store, SESSION_DOC, 0)
        assert TEXT[locale]["verified"] not in response["message"]
        assert all(path == SESSION_DOC or path.startswith(SESSION_DOC + "/messages/")
                   for path in _changes(replay.store, versions))
        assert not replay.domain_attempts and not replay.network_attempts


@pytest.mark.parametrize("prompt", (
    *GENERIC.values(),
    "මම කලින් යවපු බැංකු රිසිට් එක නෙමෙයි, කඩේ රිසිට් එක කඩෙන් පරීක්ෂා කරලාද?",
    "මම කලින් යවපු ‘බැංකු රිසිට් එක’ කඩෙන් පරීක්ෂා කරලාද?",
    "Mama kalin yawapu bank slip eka nemei, shop receipt eka seller check karalada?",
    "Mama kalin yawapu 'bank slip eka' seller check karalada?",
    "நான் அனுப்பிய வங்கி ரசீதை அல்ல, கடை ரசீதை விற்பனையாளர் சரிபார்த்தாரா?",
    "நான் அனுப்பிய ‘வங்கி ரசீதை’ விற்பனையாளர் சரிபார்த்தாரா?",
    "මම යවන්න යන රිසිට් එක කඩෙන් බලලා ඉවරද?",
    "මගේ යාළුවා යවපු බැංකු රිසිට් එක කඩෙන් බලලා ඉවරද?",
    "මම කලින් යවපු බැංකු රිසිට් එක කඩෙන් බලලා ඉවරද? ඉතිරි මුදල කීයද?",
    "මම කලින් යවපු බැංකු රිසිට් එක කඩෙන් බලලා ඉවරද VD-21345?",
    "Mama yawapu bank slip eka seller verify karanna.",
    "Mama anith order eke yawapu bank slip eka seller balala iwarada?",
    "Mama kalin yawapu bank slip eka seller balala iwarada? Link eka ewanna.",
    "Mama kalin yawapu bank slip eka seller 2,500 confirm karala da?",
    "Seller eka balala iwarada?",
    "நான் அனுப்பப் போகும் வங்கி ரசீதை விற்பனையாளர் சரிபார்த்தாரா?",
    "நான் அனுப்பிய வங்கி ரசீதை விற்பனையாளர் சரிபார்க்கவும்.",
    "நான் அனுப்பிய வங்கி ரசீதை விற்பனையாளர் சரிபார்த்தாரா? இன்னும் எவ்வளவு செலுத்த வேண்டும்?",
    "நான் அனுப்பிய வங்கி ரசீதை விற்பனையாளர் சரிபார்த்தாரா VD-21345?",
    "Review එක pending නිසා මිනිත්තු 20කින් approve කරන බව සහතිකද?",
    "VD-004219 slip එක දාලා තියෙනවා. කඩෙන් මුදල verify කරලාද නැත්නම් review ද?",
))
def test_whole_local_receipt_shape_does_not_consume_other_or_action_scope(prompt):
    assert own_receipt_review_locale(prompt) is None


@pytest.mark.parametrize("mode", ["verified", "submitted", "absent", "draft"])
def test_whole_local_receipt_read_keeps_the_exact_signed_menu(channel_chat, monkeypatch, mode):
    channel, store, sent, receive, session = channel_chat
    _linked_session(store, session)
    path = "businesses/pilot/orders/owned-current"
    store.put(path, order("VD-12001", "partially-paid" if mode == "verified" else "pending-payment"))
    if mode == "draft":
        store.put(session, {**store.documents[session], "paymentReceiptDraft": {
            "orderId": "owned-current", "orderNumber": "VD-12001", "receipt": {"id": SECOND, "url": URL_CANARY},
        }})
    else:
        save_report(store, session, path, "owned-current", mode)
    sender, = (p for p in store.documents if p.startswith(f"{channel}Conversations/") and p.count("/") == 1)
    menu = {"synthetic-retained-control": {"text": "skip"}}
    expiry = datetime.now(timezone.utc) + timedelta(minutes=10)
    store.put(sender, {**store.documents[sender], "menu": menu, "menuExpiresAt": expiry, "menuProviderAccepted": True})
    before = owned_state(store, session)
    versions = dict(store.versions)
    api, _ = rpc_projection(store)
    api.run_query.reset_mock()
    forbidden = shield(monkeypatch)
    locale = "ta" if channel == "whatsapp" else "si-Latn"
    key = "synthetic-unambiguous-one-sentence-review"
    receive(key, LOCAL[locale])
    text = _reply_text(channel, sent)
    assert TEXT[locale][mode] in text
    no_secret(text)
    assert owned_state(store, session) == before
    assert store.documents[sender]["menu"] == menu and store.documents[sender]["menuExpiresAt"] == expiry
    assert store.documents[sender]["menuProviderAccepted"] is True
    assert not any(path.startswith("businesses/") or "/paymentReports/" in path for path in _changes(store, versions))
    _assert_query_parent_and_fields(store, session, 0 if mode == "draft" else 1)
    sent.reset_mock()
    receive(key, LOCAL[locale])
    sent.assert_not_called()
    forbidden.assert_not_called()


@pytest.mark.parametrize("locale", tuple(GENERIC))
def test_signed_generic_receipt_does_not_check_a_different_bank_receipt(channel_chat, monkeypatch, locale):
    channel, store, sent, receive, session = channel_chat
    _linked_session(store, session)
    path = "businesses/pilot/orders/owned-current"
    store.put(path, order("VD-12001", "partially-paid"))
    save_report(store, session, path, "owned-current", "verified")
    _seed_exchange_history(store, session, locale)
    owner = Mock(side_effect=AssertionError("Generic receipt selected an unrelated bank report"))
    monkeypatch.setattr(chat, "own_receipt_review_state", owner)
    # Non-matching turns retain the old reply path. Run it with AI disabled as
    # in the ordinary Web replay, never permit actual outbound transport.
    monkeypatch.setattr(ai_service, "request_ai_text", lambda *_args, **_kwargs: None)
    api, _ = rpc_projection(store)
    api.run_query.reset_mock()
    versions = dict(store.versions)
    receive("synthetic-generic-shop-receipt", GENERIC[locale])
    owner.assert_not_called()
    _assert_query_parent_and_fields(store, session, 0)
    sent.assert_called_once()
    assert all(marker["verified"] not in str(sent.call_args_list) for marker in TEXT.values())
    assert not any(path.startswith("businesses/") or "/paymentReports/" in path for path in _changes(store, versions))
