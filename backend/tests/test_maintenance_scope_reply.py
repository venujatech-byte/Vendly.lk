"""A routine cleaning-scope answer is grounded public information, not an action."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, patch

import pytest

from app.services import public_chat_service, whatsapp_service
from app.services.maintenance_scope_reply import maintenance_scope_question, maintenance_scope_reply
from scripts import replay_lk_storefront as route
from test_meta_read_only_guards import _reply_text, channel_chat  # noqa: F401
from test_public_custom_colour_returns import ReadOnlyReplay, _listing
from test_whatsapp_pilot import pilot  # noqa: F401


EN = 'For routine lens cleaning, do you clean just the outside, or open the lens as well?'
SI = 'Routine lens cleaning එකේදී කාචයේ පිටත විතරද පිරිසිදු කරන්නේ, ඇතුළේ කොටස් ගලවනවද?'
LATN = 'Routine lens clean ekedi pitin witharada, lens eka galawala athulath clean karanawada?'
TA = 'வழக்கமான லென்ஸ் சுத்தத்தில் வெளிப்புறம் மட்டும்தானா, லென்ஸைத் திறந்து உள்ளேயும் சுத்தம் செய்வார்களா?'
SI_SIMPLE = 'Cleaning visit එක ගත්තොත් lens එක ඇතුළේ parts ගලවලා clean කරන එකත් ඇතුළත්ද?'
EXTERIOR = 'Routine lens cleaning covers the lens surface only.'
EXCLUSION = 'Internal disassembly is not part of routine lens cleaning.'
RULE = EXTERIOR + ' ' + EXCLUSION
SCOPE_NAMED = ("The shop's Finch cleaning visit covers the lens surface only. "
               "Internal disassembly is not part of a routine cleaning visit.")
OTHER = (' Service appointments are accepted after the shop checks its calendar. '
         'The seller lists LKR 57.31 separately. Lens covers and spares are sold separately.')


@pytest.mark.parametrize(('question','locale'),[(EN,'en'),(SI,'si'),(LATN,'si-Latn'),(TA,'ta'),(SI_SIMPLE,'si'),
    ('Does a routine lens cleaning include removing internal lens parts?','en'),
    ('Is the inside of the lens cleaned during a routine cleaning visit?','en'),
    ('வழக்கமான லென்ஸ் சுத்தத்தில் உள்ளேயும் சுத்தம் செய்வார்களா?','ta')])
def test_whole_scope_inquiry(question, locale):
    assert maintenance_scope_question(question) == locale


@pytest.mark.parametrize('question',[
    'Please book me a lens-cleaning appointment for Saturday.',
    'Does a routine lens cleaning include opening the lens? Please book one.',
    'Has my lens-cleaning appointment been confirmed?',
    'How much is cleaning the lens inside?',
    'Does routine lens cleaning include opening the lens on my Sora L3?',
    'Please repair my lens and let me know when it will be ready.',
    'Does the lens warranty cover dust inside the lens?',
    'Should I take my camera apart to clean the lens internally?',
    'How do I open the lens for routine cleaning?',
    'Does the seller check the calendar before accepting a lens cleaning visit?',
    'Will you come to my home to clean the lens?',
    'Does routine lens cleaning include spare covers?',
    'Shipping and payment details for my lens cleaning, please.',
])
def test_service_actions_guidance_payments_specific_models_and_warranty_are_not_scope_queries(question):
    assert maintenance_scope_question(question) is None


@pytest.mark.parametrize('terms',[None, '', EXTERIOR, EXCLUSION,
    EXTERIOR+' Appointments are available only after review. '+EXCLUSION,
    RULE+' Routine lens cleaning also includes internal disassembly on request.',
    RULE+' The lens is taken apart during the same visit.',
    RULE+' Interior lens cleaning is included.',
    RULE+' However, the limit only applies to walk-in sessions.',
    'Archived terms. '+RULE,
    'Example only. These are training notes. '+RULE,
    'For some models only. '+RULE,
    'Routine cleaning covers the lens surface. '+EXCLUSION,
    RULE+' The exterior of the television may be wiped for a separate electrical repair. '
         'Routine lens cleaning includes cleaning the lens interior as well.',
    'Camera repair includes cleaning the inside of the lens. Lens brushes are sold nearby.',
    RULE+' '+SCOPE_NAMED,
])
def test_missing_different_truncated_restricted_or_conflicting_scope_stays_unknown(terms):
    reply = maintenance_scope_reply(terms, 'en')
    assert 'don’t confirm' in reply
    assert 'isn’t included' not in reply


def _post(question, terms, locale, status='active'):
    product = _listing('brush', 'Hedera Lens Brush', 'The packaging claims interior cleaning is included for this other service.')
    fixture = {'business':{'name':'Fictional Camera Shop','status':status,'storefrontFaq':terms,
                            'storefrontPolicyAnswers':{'warrantyClaim':'The warranty requires a private reference.'}},
               'products':[product],'selectedProductId':'brush','shownProductIds':['brush'],
               'cart':[{'variantId':'brush-standard','quantity':1}],'customerDraft':{'deliveryNote':'SYNTHETIC OLD DRAFT'}}
    case = {'id':'maintenance-scope','fixture':'camera-shop','locale':locale,'intent':'maintenance_scope','question':question,
            'expect':{'outcome':'supported','facts':[],'mutation':'none','actions':['conversation'],'productIds':[],
                      'currentProductId':'brush','replyLanguage':locale}}
    with ReadOnlyReplay() as replay:
        guard = Mock(side_effect=AssertionError('Public scope needs no product, quote, or order data'))
        with patch.object(public_chat_service,'session_catalog',guard), \
             patch.object(public_chat_service,'latest_order_for_session',guard), \
             patch.object(public_chat_service,'delivery_quote',guard):
            result = replay.case(case, fixture)
        assert result['passed'], result
        guard.assert_not_called()
        assert not replay.calls and replay.body['readOnlyMenu']
        saved = replay.store.documents[route.SESSION_DOC]
        for field in ('cart', 'customerDraft', 'selectedProductId'):
            assert saved[field] == fixture[field]
        assert saved['lastShownProductIds'] == ['brush']
        assert not saved.get('recentTurns') and saved['state'] == 'browsing'
        assert not replay.network_attempts and not replay.domain_attempts
        assert not any(v in result['reply'] for v in ('Hedera','SYNTHETIC','LKR','Finch','57.31','calendar'))
        return result['reply']


@pytest.mark.parametrize(('question','locale','terms','markers'),[
    (EN,'en',RULE,('only the outside','isn’t included')),
    (SI,'si','The routine camera lens-cleaning service cleans only the outer lens surface. '
             'We do not remove internal lens parts for routine cleaning.',('පිටත මතුපිට','ඇතුළත් නැහැ')),
    (LATN,'si-Latn','Our routine lens clean covers the lens exterior only; '
                   'it does not include dismantling the lens.',('pita witharai','athulath na')),
    (TA,'ta','Routine lens cleaning includes only the external lens surface. '
             'Lens disassembly is excluded from routine cleaning.',('வெளிப்புறம் மட்டுமே','இதில் அடங்காது')),
    (SI_SIMPLE,'si',SCOPE_NAMED,('පිටත මතුපිට','ඇතුළත් නැහැ')),
    (EN,'en','We offer routine camera cleaning.',('don’t confirm',)),
    (TA,'ta',RULE+' Routine lens cleaning also includes opening the lens.',('உறுதியாகத் தெரியவில்லை',)),
])
def test_whole_scope_flask_reply_keeps_draft_and_uses_only_seller_policy(question, locale, terms, markers):
    reply = _post(question, terms + OTHER, locale)
    assert all(marker in reply for marker in markers)


def test_inactive_seller_is_not_a_source_for_public_maintenance_terms():
    assert 'don’t confirm' in _post(EN, RULE, 'en', status='inactive')


def test_signed_public_scope_preserves_existing_menu(channel_chat):
    channel,store,sent,receive,path = channel_chat
    business = store.documents.get('businesses/pilot', {})
    store.put('businesses/pilot',{**business,'status':'active','storefrontFaq':RULE})
    sender, = (p for p in store.documents if p.startswith(f'{channel}Conversations/') and p.count('/') == 1)
    menu = {'fictional-current-menu':{'text':'show products'}}
    expiry = datetime.now(timezone.utc) + timedelta(minutes=3)
    store.put(sender,{**store.documents[sender],'menu':menu,'menuExpiresAt':expiry})
    old = deepcopy(store.documents[path]); receive('synthetic-public-maintenance-scope', LATN)
    assert 'pita witharai' in _reply_text(channel,sent)
    assert (store.documents[sender]['menu'],store.documents[sender]['menuExpiresAt']) == (menu,expiry)
    assert all(store.documents[path].get(k) == old.get(k) for k in (
        'state','status','cart','customerDraft','orderId','paymentReceiptDraft','recentTurns',
    ))
    whatsapp_service.notify_seller_attention.assert_not_called()
