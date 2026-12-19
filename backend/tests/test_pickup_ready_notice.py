"""No pickup clearance is inferred from a shopper's order confirmation."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import pytest

from app.services import ai_service, public_chat_service as service, whatsapp_service
from test_private_bank_replies import BASE, PATH, TOKEN, bank_app
from test_whatsapp_pilot import messenger_event, pilot, webhook


CASES = (
    ('en', 'en', 'My order confirmation came, but no ready-to-collect message yet. Can I come to the counter?',
     'An order confirmation alone', 'before you go'),
    ('si', 'si', 'Order එක confirm වුණා, ඒත් pickup එකට ready කියලා message එකක් ආවේ නෑ. දැන් කවුන්ටරයට එන්න පුළුවන්ද?',
     'Order එක confirm වුණා කියලා', 'යන්න කලින්'),
    ('si-Latn', 'si', 'Order eka confirm una, eth pickup ekata ready kiyala message ekak awe na. Dan counter ekata enna puluwanda?',
     'Order eka confirm una kiyala', 'yanna kalin'),
    ('ta', 'ta', 'ஆர்டர் உறுதியான செய்தி வந்தது, ஆனால் பெறத் தயார் என்ற செய்தி வரவில்லை. இப்போது கவுண்டருக்கு வரலாமா?',
     'ஆர்டர் உறுதியான செய்தி மட்டும்', 'கிளம்பும் முன்'),
)


@pytest.mark.parametrize('locale,language,question,contrast,travel', CASES)
@pytest.mark.parametrize('state', ['browsing', 'completed'])
def test_confirmation_is_not_pickup_readiness_in_real_route(
    bank_app, monkeypatch, locale, language, question, contrast, travel, state,
):
    client, store, pub, provider, create_order = bank_app
    pub['storefrontFaq'] = 'Pickup: PUBLIC SHOP ADDRESS AND HOURS ONLY.'
    old = {**store.documents[PATH], 'status': 'completed' if state == 'completed' else 'active',
           'state': state, 'cart': [{'variantId': 'fictional-v', 'quantity': 2}],
           'customerDraft': {'private': 'FICTIONAL HOME'}, 'selectedProductId': 'fixture-item',
           'selectedProductIds': ['fixture-history'],
           'recentTurns': [{'role': 'user', 'content': 'Previous fixture turn.'}]}
    if state == 'completed':
        old['orderId'] = 'fictional-completed'
    store.put(PATH, old)
    blocked = {}
    for name in ('latest_order_for_session', 'notify_seller_attention', 'delivery_quote'):
        blocked[name] = Mock()
        monkeypatch.setattr(service, name, blocked[name])
    response = client.post(BASE + '/messages', headers={'X-Chat-Session-Token': TOKEN},
                           json={'message': question, 'cart': []})
    assert response.status_code == 200, response.get_data(as_text=True)
    assert response.headers['Cache-Control'] == 'no-store'
    reply = response.get_json()
    assert reply['action'] == 'conversation' and reply['language'] == language, reply
    assert contrast in reply['message'] and travel in reply['message'], reply
    assert reply['state'] == state and reply['readOnlyMenu'] is True
    assert not {'products', 'product', 'cart', 'cartSummary', 'offerSeller', 'order', 'phone'} & reply.keys()
    assert all(term not in reply['message'] for term in ('PUBLIC SHOP ADDRESS', 'FICTIONAL HOME'))
    kept = store.documents[PATH]
    for name in ('state', 'status', 'customerDraft', 'cart', 'selectedProductId', 'selectedProductIds', 'recentTurns', 'orderId'):
        assert kept.get(name) == old.get(name), name
    for callback in [*blocked.values(), provider, create_order]:
        callback.assert_not_called()


@pytest.mark.parametrize('channel,case', [('whatsapp', CASES[2]), ('messenger', CASES[1])])
def test_signed_ready_notice_preserves_menu(pilot, monkeypatch, channel, case):
    application, store, sent = pilot
    client = application.test_client()
    model, notify = Mock(return_value=None), Mock()
    monkeypatch.setattr(service, 'session_catalog', lambda *_: {
        'business': {'name': 'Fictional Meta Shop', 'storeLocation': {'isOnlineOnly': True}}, 'products': [],
    })
    monkeypatch.setattr(ai_service, 'request_ai_text', model)
    monkeypatch.setattr(whatsapp_service, 'notify_seller_attention', notify)

    def receive(msgid, question):
        if channel == 'whatsapp':
            return webhook(client, message_id=msgid, text=question)
        return messenger_event(client, monkeypatch, msgid, {'text': question})

    # Select a stable signed conversation via the actual language menu.
    assert receive('fixture-readiness-language', 'English').status_code == 200
    sender, = [key for key in store.documents
               if key.startswith(channel + 'Conversations/') and key.count('/') == 1]
    expiry = datetime.now(timezone.utc) + timedelta(minutes=5)
    menu = {'active-fixture-option': {'text': 'show product', 'productId': 'fixture-item'}}
    store.put(sender, {**store.documents[sender], 'menu': deepcopy(menu), 'menuExpiresAt': expiry})
    sent.reset_mock()
    _, _, question, contrast, travel = case
    assert receive('fixture-readiness-question', question).status_code == 200
    assert sent.call_count == 1, sent.call_args_list
    payload = sent.call_args.kwargs['json']
    if channel == 'messenger':
        assert 'quick_replies' not in payload['message']
        text = payload['message']['text']
    else:
        assert payload['type'] == 'text'
        text = payload['text']['body']
    assert contrast in text and travel in text, text
    assert store.documents[sender]['menu'] == menu
    assert store.documents[sender]['menuExpiresAt'] == expiry
    model.assert_not_called()
    notify.assert_not_called()
    assert receive('fixture-readiness-question', question).status_code == 200
    assert sent.call_count == 1


@pytest.mark.parametrize('question,wants', [
    ('I received an order confirmation. Can I come by the shop without a ready-for-pickup text?',
     'An order confirmation alone'),
    ('I got my order confirmation, but no pickup-ready message yet. Can I go?',
     'An order confirmation alone'),
    ('I received my order confirmation but I haven’t received a pickup-ready notification yet. Should I head over?',
     'An order confirmation alone'),
    ('Order එක confirm උනා, ඒත් pickup එකට ready කියලා message එකක් ආවෙ නැහැ. දැන් එන්න පුළුවන්ද?',
     'Order එක confirm වුණා කියලා'),
    ('Order eka confirm wuna, eth pickup ekata ready kiyala msg ekak aave naa. Dan enna puluwanda?',
     'Order eka confirm una kiyala'),
    ('ஆர்டர் உறுதியான செய்தி வந்தது, ஆனால் பொருள் பெறத் தயார் என்ற செய்தி இன்னும் வரவில்லை. இப்போது வரலாமா?',
     'ஆர்டர் உறுதியான செய்தி மட்டும்'),
    ('Order confirmation එක ආවා. Pickup ready message එක නැතුව කඩේට එන්න පුළුවන්ද?',
     'Order එක confirm වුණා කියලා'),
    ('Order confirmation eka aawa. Ready-to-collect msg eka nathuwa shop ekata enna puluwan da?',
     'Order eka confirm una kiyala'),
    ('ஆர்டர் உறுதியான செய்தி வந்தது. பொருள் பெறத் தயார் என்ற செய்தி இல்லாமல் கடைக்கு வரலாமா?',
     'ஆர்டர் உறுதியான செய்தி மட்டும்'),
    ('I received an order confirmation. Can I come by the shop without a ready-for-pickup text? Reply in Tamil.',
     'ஆர்டர் உறுதியான செய்தி மட்டும்'),
])
def test_direct_contrast_alternatives_and_explicit_reply_language(bank_app, question, wants):
    client, _, _, model, create_order = bank_app
    response = client.post(BASE + '/messages', headers={'X-Chat-Session-Token': TOKEN}, json={'message': question})
    result = response.get_json()
    assert response.status_code == 200 and result['readOnlyMenu'] is True
    assert wants in result['message']
    model.assert_not_called()
    create_order.assert_not_called()


@pytest.mark.parametrize('question', [
    'I received payment confirmation. Can I come to the counter without a ready-to-collect text?',
    'I received my friend’s order confirmation. Can I come to the shop without a ready-to-collect text?',
    'I received my order confirmation. Can I come to the shop without a ready-to-collect text for VD-4219?',
    'I got the order confirmation. Can I come to the Kotte branch without a ready-to-collect text?',
    'I received my order confirmation. Can I come to the shop without a ready-to-collect text? Book it for me.',
    'I got the order confirmation. Should I collect my order now without a ready-for-pickup message? Is delivery extra?',
    'I got the order confirmation. I also got the ready-to-collect message. Can I come to the counter?',
    'Can I use an order confirmation instead of a pickup reference after the branch moved?',
    'Can you send me a ready-to-collect notification?',
    'Does your guitar have a magnetic pickup?',
    'Could you ask the seller if my order is ready to collect?',
    'Is my order ready to collect?',
    'I got the order confirmation and I still have no pickup-ready notification. Can I go pay my other order?',
    'I got the order confirmation, no pickup-ready notification yet. Should my friend go?',
    'I got the bank confirmation, no ready-to-collect notification yet. Can I go?',
])
def test_no_interception_for_other_orders_or_separate_policies(question):
    from app.services.shop_pickup_feasibility import pickup_confirmation_notice_locale

    assert pickup_confirmation_notice_locale(question) is None
