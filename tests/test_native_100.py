"""1.0.0: local tools, real Flet control trees and verified profile application."""
from test_native_092 import app, nested, message
import chat_tools as ct
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import Mock
import pytest


def test_catalogue_matches_browser():
    from pathlib import Path
    import json
    assert len(ct.FEATURES) == len(set(ct.FEATURES)) == 50
    js = Path('web/src/chat-tools.js').read_text()
    for feature in ct.FEATURES:
        assert json.dumps(feature, ensure_ascii=False) in js


@pytest.mark.parametrize('mode,expected', [('all',['bob','ann','#group']),('archive',['old']),('favorites',['ann']),('pinned',['bob']),('groups',['#group']),('direct',['bob','ann']),('unread',['ann'])])
def test_chat_filters(mode,expected):
    t=ct.ensure_tools()
    t['chats']={'old':{'archived':True},'bob':{'pinned':True},'ann':{'favorite':True,'unread':True,'folder':'Work'}}
    peers=['ann','bob','#group','old']
    assert ct.filter_chats(peers,t,{}, {}, {'bob':4,'ann':3,'#group':2,'old':1},mode=mode)==expected
    assert ct.filter_chats(peers,t,{}, {}, {},folder='work')==['ann']
    assert ct.filter_chats(peers,t,{}, {}, {},query='missing')==[]


def test_sort_alias_recents_preferences():
    t=ct.ensure_tools()
    ct.chat_options(t,'ann').update(alias='Zoo',note='local',color='#779edb',muted=True)
    ct.chat_options(t,'bob')['unread']=True
    for _ in range(2):
        for p in ['ann','bob']: ct.visit_chat(t,p)
    assert t['recent']==['bob','ann']
    assert ct.filter_chats(['ann','bob'],t,{}, {}, {},sort='name')==['bob','ann']
    assert ct.filter_chats(['ann','bob'],t,{}, {}, {},sort='unread')==['bob','ann']
    assert ct.filter_chats(['ann','bob'],t,{}, {}, {'ann':2,'bob':1},sort='oldest')==['bob','ann']
    assert ct.filter_chats(['ann','bob'],t,{}, {}, {},query='zoo')==['ann']


@pytest.mark.parametrize('kind', ['image','video','voice','file','text','links','bookmarks'])
def test_message_filters(kind):
    rows=[dict(id=str(i),type=k,ts=100,text='needle https://example.org' if k=='text' else '',sender='alice',filename='cat.txt' if k=='file' else '') for i,k in enumerate(['image','video','voice','file','text'])]
    t=ct.ensure_tools({'bookmarks':['2']})
    result=ct.filter_messages(rows,t,kind=kind)
    assert len(result)==1
    assert result[0]['id']==('4' if kind=='links' else '2' if kind=='bookmarks' else str(['image','video','voice','file','text'].index(kind)))
    assert len(ct.filter_messages(rows,t,query='cat.txt'))==1
    assert len(ct.filter_messages(rows,t,sender='@ali'))==5
    assert not ct.filter_messages(rows,t,after='2020-01-01')
    assert not ct.filter_messages(rows,t,before='1960-01-01')
    assert ct.chat_stats(rows)==dict(messages=5,media=4,links=1,senders=1)
    assert 'Alice:' in ct.transcript(rows,{'alice':'Alice'})


def signed(app,identity,**kw):
    p=dict(username='owner',name='Phone',enc_pub=identity['enc_pub'],sign_pub=identity['sign_pub'],ts=10,profile_rev=10001,avatar_b64=None)
    p.update(kw)
    return app.sign_profile(p,identity)


@pytest.mark.parametrize('change', ['valid','remove','stale','forged','encryption-key','username','invalid-clock'])
def test_own_profile_security(app,change):
    ident=app.generate_identity()
    p=signed(app,ident)
    user=dict(username='owner',profile_rev=10000)
    if change=='stale': p=signed(app,ident,profile_rev=9999)
    if change=='forged': p['name']='Attacker'
    if change=='encryption-key': p=signed(app,ident,enc_pub=app.generate_identity()['enc_pub'])
    if change=='username': p=signed(app,ident,username='other')
    if change=='invalid-clock': p=signed(app,ident,profile_rev='NaN')
    assert app.own_profile_is_current(p,user,ident)==(change in ['valid','remove'])


def test_native_profile_applies_and_removes_avatar_without_republishing(app):
    ident=app.generate_identity()
    user=dict(username='owner',profile_rev=10000,avatar_path='old.jpg')
    state=dict(user=user,identity=ident)
    save,remove,refresh=Mock(),Mock(),Mock()
    apply=nested(app,'apply_own_profile',state=state,me=lambda:'owner',save_user=save,cache_remove=remove,
                 store_contact_avatar=lambda nick,data,old:'new.jpg',ui={},refresh_chats_list=refresh,safe_update=Mock())
    assert apply(signed(app,ident,avatar_b64='YQ=='))
    assert user['avatar_path']=='new.jpg' and user['name']=='Phone'
    assert apply(signed(app,ident,profile_rev=10002,avatar_b64=None))
    assert user['avatar_path'] is None
    save.assert_called()
    remove.assert_any_call('new.jpg')
    assert not apply(signed(app,ident,profile_rev=9999,avatar_b64='YQ=='))
    assert user['avatar_path'] is None


@pytest.mark.parametrize('peer', ['friend',None])
def test_native_workspace_constructs_actual_flet_controls(app,peer):
    t=ct.ensure_tools()
    app.store.add_message(message())
    app.store.ensure_chat('friend')
    opened=[]
    # Serialize the tree to catch invalid property names against pinned Flet 0.28.3.
    env=dict(tools_state=lambda:t,tools_options=lambda p:ct.chat_options(t,p or ''),
        state=dict(user=dict(username='owner'),screen='chats',active_peer=None),T=dict(text='#ffffff',muted='#999999',divider='#444444',card='#222222'),
        page=SimpleNamespace(width=420,height=800),text_field=lambda **kw: app.ft.TextField(**kw),
        primary_button=lambda text,callback:app.ft.ElevatedButton(text,on_click=callback),
        display_name=lambda p:p,me=lambda:'owner',open_dialog=opened.append,safe_update=Mock(),
        file_image=Mock(return_value=None),save_tools=Mock())
    fn=nested(app,'open_tools',**env)
    fn(peer)
    assert len(opened)==1
    dlg=opened[0]
    command=dlg._build_add_commands(index={},added_controls=[])
    assert command
    tabs=dlg.content.content.controls[1]
    assert len(tabs.tabs)==3
    look=tabs.tabs[2].content
    # Save template, then verify it actually populates the list.
    template=look.controls[8]
    template.value='A quick response'
    look.controls[9].on_click(None)
    assert t['templates']==['A quick response']
    assert look.controls[10].controls


def test_programmatic_quick_reply_also_updates_native_draft_counter(app):
    t=ct.ensure_tools()
    counter=SimpleNamespace(value='0 / 10000')
    fn=nested(app,'stash_native_draft',chat_view=dict(input=SimpleNamespace(value='Quick reply'),peer='friend',draft_counter=counter),
              state=dict(user=dict(username='owner')),tools_state=lambda:t,save_tools=Mock())
    fn()
    assert counter.value=='11 / 10000'
    assert t['drafts']['friend']=='Quick reply'
