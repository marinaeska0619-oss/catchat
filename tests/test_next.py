"""Private sync, wire additions, navigation and notification regression tests."""
import copy
import json
from types import SimpleNamespace
from unittest.mock import Mock
import pytest
from test_native_092 import app, nested, node, message
import personal_sync as ps
import chat_extras as x


def test_private_preferences_roundtrip_and_js_interop(app):
    ident=app.generate_identity();t={'chats':{'friend':{'note':'Личный секрет','folder':'Учёба','font':18}},'appearance':{'theme':'light'},'templates':['Скоро буду']}
    assert ps.capture(t,'phone',1000)
    sealed=ps.seal(t,ident)
    assert 'Личный секрет' not in json.dumps(sealed,ensure_ascii=False)
    remote=ps.unseal(sealed,ident)
    target={};assert ps.merge(target,remote)
    assert target['chats']['friend']['note']=='Личный секрет'
    result=node('''import fs from 'node:fs';import * as P from './web/src/personal-sync.js';const {ident,blob}=JSON.parse(fs.readFileSync(0,'utf8'));const t={};P.merge(t,await P.unseal(blob,ident));t.chats.friend.folder='Friends';P.capture(t,'browser',2000);console.log(JSON.stringify({blob:await P.seal(t,ident),note:t.chats.friend.note}));''',dict(ident=ident,blob=sealed))
    assert result['note']=='Личный секрет'
    assert ps.merge(t,ps.unseal(result['blob'],ident))
    assert t['chats']['friend']['folder']=='Friends'
    other=app.generate_identity()
    with pytest.raises(Exception):ps.unseal(sealed,other)
    corrupt=dict(sealed,ct=sealed['ct'][:-3]+'AAA')
    with pytest.raises(Exception):ps.unseal(corrupt,ident)


def test_preferences_concurrent_fields_delete_replay_and_exclusions():
    phone={'chats':{'friend':{'folder':'Work'}}};pc={'chats':{'friend':{'note':'Only me'}}}
    ps.capture(phone,'a',1000);ps.capture(pc,'b',1000)
    a={'v':1,'records':copy.deepcopy(phone['_sync']['records'])};b={'v':1,'records':copy.deepcopy(pc['_sync']['records'])}
    ps.merge(phone,b);ps.merge(pc,a)
    assert phone['chats']==pc['chats']=={'friend':{'folder':'Work','note':'Only me'}}
    assert not ps.merge(phone,a)
    del phone['chats']['friend']['note'];ps.capture(phone,'a',2000)
    ps.merge(pc,{'v':1,'records':phone['_sync']['records']});assert 'note' not in pc['chats']['friend']
    assert not ps.merge(pc,b)
    phone.update(drafts={'friend':'do not publish'},scheduled=[{'text':'later'}],voice_positions={'id':123})
    phone['chats']['friend']['unread']=True
    projection=ps.projection(phone)
    assert all('draft' not in k and 'schedule' not in k and 'voice' not in k and 'unread' not in k for k in projection)
    bad={'v':1,'records':{'chat/friend/note':{'stamp':[3000,'x'],'value':'Good'},'__proto__':{'stamp':[4000,'x'],'value':None}}}
    before=copy.deepcopy(pc)
    with pytest.raises(ValueError):ps.merge(pc,bad)
    assert pc==before


@pytest.mark.parametrize('minutes,result',[(1319,False),(1320,True),(0,True),(479,True),(480,False)])
def test_quiet_hours_overnight(minutes,result):
    assert ps.quiet_now(dict(enabled=True,start=1320,end=480),minutes)==result


def test_qr_codes_symmetric_and_interop(app):
    a,b=app.generate_identity(),app.generate_identity()
    own=dict(username='alice',enc_pub=a['enc_pub'],sign_pub=a['sign_pub']);contact=dict(username='bob123',enc_pub=b['enc_pub'],sign_pub=b['sign_pub'])
    code=ps.verification_payload(own,contact)
    assert code==ps.verification_payload(contact,own)
    assert code!=ps.verification_payload(own,dict(contact,enc_pub=a['enc_pub']))
    assert node('''import fs from 'node:fs';import * as P from './web/src/personal-sync.js';const {a,b}=JSON.parse(fs.readFileSync(0,'utf8'));console.log(JSON.stringify(await P.safetyCode(a,b)));''',dict(a=own,b=contact))==code


def test_wire_poll_circle_expiry_and_vote_replay(app):
    extra=x.metadata(dict(circle=True,ttl=60,poll=dict(question='Когда?',options=['Сейчас','Потом'])),100)
    assert extra['expires_at']==160 and x.expired(extra,160) and not x.expired(extra,159)
    assert not x.metadata(dict(ttl=-1,poll=dict(question='X',options=['only'])),100)
    poll=extra['poll']
    assert x.apply_vote(poll,'alice',1,[100,'id2'])
    assert not x.apply_vote(poll,'alice',0,[99,'id3'])
    assert not x.apply_vote(poll,'alice',2,[101,'id4'])
    assert x.apply_vote(poll,'alice',0,[101,'id5'])
    result=node('''import fs from 'node:fs';import * as X from './web/src/next-features.js';const {extra}=JSON.parse(fs.readFileSync(0,'utf8'));X.vote(extra.poll,'bob',1,[102,'id6']);console.log(JSON.stringify(extra));''',dict(extra=extra))
    assert result['poll']['votes']['bob']['option']==1
    assert result['circle'] is True
    # Same ordinary text/video wire types: old clients can still show fallback content.
    a,b=app.generate_identity(),app.generate_identity()
    env=app.build_message_envelope(a,'alice','bob123',b['enc_pub'],'a'*32,'video',app.pack_frame(extra,b'video bytes'),100)
    meta,data=app.unpack_frame(app.open_message_envelope(b,env,a['sign_pub']))
    assert meta==extra and data==b'video bytes'


def test_native_back_closes_chat_not_application(app):
    calls=[]
    state=dict(screen='chat',active_peer='friend',user={'username':'owner'})
    fn=nested(app,'back_inside',circle_session={'recorder':None},dialogs=[],layer={'ctrl':None},state=state,
              stash_native_draft=lambda:calls.append('draft'),render_chats_list=lambda:calls.append('chats'),
              page=SimpleNamespace(views=[SimpleNamespace(confirm_pop=lambda value:calls.append('exit'))]))
    fn()
    assert calls==['draft','chats']


def test_native_authenticated_feature_group_owner_and_vote(app):
    m=message();m['meta']={'poll':{'question':'Q','options':['A','B'],'votes':{}}};app.store.add_message(m)
    store=app.store;state={}
    fn=nested(app,'receive_feature',group_of=lambda peer: {'owner':'owner'} if peer.startswith('#') else None,
              rebuild_bubble=Mock(),pin_state=lambda peer:state.setdefault(peer,{}))
    fn('friend','friend',dict(action='vote',ref=m['id'],option=1),dict(ts=100,id='a'*32))
    assert store.get_message(m['id'])['meta']['poll']['votes']['friend']['option']==1
    group=message(2,peer='#'+'a'*20);app.store.add_message(group)
    fn('friend',group['peer'],dict(action='pin',ref=group['id'],enabled=True),dict(ts=100,id='b'*32))
    assert store.kv_get('pins_v1_'+group['peer'],{})=={}
    fn('owner',group['peer'],dict(action='pin',ref=group['id'],enabled=True),dict(ts=100,id='c'*32))
    assert store.kv_get('pins_v1_'+group['peer'])[group['id']]['enabled']


def test_windows_notification_identity_not_powershell(app,monkeypatch):
    run=Mock(return_value=SimpleNamespace(returncode=0,stderr=b''));monkeypatch.setattr(app.subprocess,'run',run)
    notifier=app.SystemNotifier('desktop');notifier._windows('Alice','Hello',None)
    assert run.call_args.kwargs['env']['CC_APPID']=='CatChat.Telephone.Desktop'
    assert 'DisplayName' in app.SystemNotifier.WIN_PS and "'CatChat'" in app.SystemNotifier.WIN_PS
    run.return_value.returncode=1;run.return_value.stderr=b'permission denied'
    with pytest.raises(RuntimeError):notifier._windows('Alice','Hello',None)
    monkeypatch.setattr(notifier,'_android',Mock(side_effect=RuntimeError('permission denied')))
    notifier.platform='android';notifier._show_safe('id','title','body',None)
    assert 'permission denied' in notifier.last_error


def test_circle_hardware_cleanup_on_cancel():
    from android_circle import CircleRecorder
    r=CircleRecorder();camera=Mock();surface=Mock();recorder=Mock()
    r.camera,r.surface,r.recorder=camera,surface,recorder
    assert r.stop(cancel=True) is None
    camera.release.assert_called_once();surface.release.assert_called_once();recorder.release.assert_called_once()
    assert r.camera is r.recorder is r.surface is None


def test_native_simple_note_dialog_keeps_saved_data(app):
    prefs={'note':'Old note','folder':'Friends'};opened=[];saved=Mock()
    fn=nested(app,'edit_chat_note',tools_options=lambda p:prefs,text_field=lambda **kw:app.ft.TextField(**kw),
              open_dialog=opened.append,save_tools=saved,close_dialog=Mock(),chat_view={},
              refresh_chats_list=Mock(),safe_update=Mock())
    fn('friend');dlg=opened[0]
    assert dlg._build_add_commands(index={},added_controls=[])
    assert len(dlg.content.content.controls)==3
    dlg.content.content.controls[2].value='A private note'
    dlg.actions[1].on_click(None)
    assert prefs['note']=='A private note' and prefs['folder']=='Friends'
    saved.assert_called_once()


@pytest.mark.parametrize('granted',[True,False])
def test_android_test_notification_waits_for_permission(app,granted):
    ctrl=Mock();ctrl.check_permission.return_value='denied';ctrl.request_permission.return_value='granted' if granted else 'denied'
    fph=SimpleNamespace(PermissionHandler=lambda:ctrl,PermissionType=SimpleNamespace(NOTIFICATION='notification'),PermissionStatus=SimpleNamespace(GRANTED='granted'))
    after=Mock();notify=Mock()
    fn=nested(app,'ask_notification_permission',page=SimpleNamespace(platform=app.ft.PagePlatform.ANDROID,overlay=[]),
              fph=fph,perm={'ctrl':None,'asked':False},safe_update=Mock(),show_notify=notify,
              threading=SimpleNamespace(Thread=lambda target,**kw:SimpleNamespace(start=target)))
    fn(force=True,after=after)
    assert after.called==granted
    assert notify.called!=granted


def test_hotfix_metadata_and_main_only_builder():
    import build_native, pathlib, tomllib
    assert build_native.app_build_number()==10001
    prepared=build_native.project_for_build('[project]\nversion="1.0.0"\ndependencies=["flet==0.28.3"]\n[tool.flet.app]\nexclude=["build"]\n','1.0.0')
    data=tomllib.loads(prepared)
    assert 'qrcode==7.4.2' in data['project']['dependencies']
    assert data['tool']['flet']['android']['permission']['android.permission.CAMERA']
    source=pathlib.Path('main.py').read_text();tree=__import__('ast').parse(source)
    main=next(n for n in tree.body if isinstance(n,__import__('ast').FunctionDef) and n.name=='main')
    render=next(n for n in main.body if isinstance(n,__import__('ast').FunctionDef) and n.name=='render_chat_room')
    room=__import__('ast').get_source_segment(source,render)
    assert '"Пространство"' not in room
    assert 'composer_body = [jump_button, emoji_panel, mode_bar, input_row, rec_row]' in room


def test_native_media_library_uses_real_store_and_flet_controls(app):
    app.store.add_message(message())
    opened=[];jumped=Mock()
    fn=nested(app,'media_library',text_field=lambda **kw:app.ft.TextField(**kw),
              tools_state=lambda:app.ct.ensure_tools({}),open_dialog=opened.append,
              close_dialog=Mock(),scroll_to_message=jumped,safe_update=Mock(),
              display_name=lambda who:who,page=SimpleNamespace(height=800),T={'muted':'grey'})
    fn('friend');dlg=opened[0]
    controls=dlg.content.content.controls
    controls[1].value='all';controls[1].on_change(None)
    assert len(controls[2].controls)==1
    assert dlg._build_add_commands(index={},added_controls=[])
    controls[2].controls[0].on_click(None);jumped.assert_called_once_with('message00000000')


def test_back_from_logged_out_secondary_screen_returns_to_auth(app):
    auth=Mock()
    fn=nested(app,'back_inside',circle_session={'recorder':None},dialogs=[],layer={'ctrl':None},
              state={'screen':'settings','user':None},render_auth_screen=auth)
    fn();auth.assert_called_once()
