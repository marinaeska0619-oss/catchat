"""Android permission flow without a device, real OS dialogs or production broker."""
import threading
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from test_native_092 import app, nested


def permission_flow(app, status='denied', result='granted', saved=None, platform=None):
    saved = {} if saved is None else saved
    handler = Mock()
    handler.check_permission.return_value = status
    handler.request_permission.return_value = result
    plugin = SimpleNamespace(
        PermissionHandler=Mock(return_value=handler),
        PermissionType=SimpleNamespace(NOTIFICATION='notification', MICROPHONE='microphone', CAMERA='camera'),
        PermissionStatus=SimpleNamespace(GRANTED='granted', PERMANENTLY_DENIED='permanent', RESTRICTED='restricted'),
    )
    page = SimpleNamespace(platform=platform or app.ft.PagePlatform.ANDROID, web=False, overlay=[])
    state = {'ctrl': None, 'auto_started': False}
    store = SimpleNamespace(kv_get=lambda key, default=False:saved.get(key, default), kv_set=lambda key,value:saved.update({key:value}))
    update = Mock()
    request = nested(app, 'request_android_permission', page=page, fph=plugin, perm=state,
                     permission_lock=threading.RLock(), store=store, safe_update=update)
    return SimpleNamespace(request=request, handler=handler, plugin=plugin, page=page, state=state, saved=saved, update=update)


def test_automatic_permissions_mount_handler_once_and_remember_prompts(app):
    flow = permission_flow(app)
    for kind in ('NOTIFICATION', 'MICROPHONE', 'CAMERA'):
        assert flow.request(kind, automatic=True)
    assert [call.args[0] for call in flow.handler.request_permission.call_args_list] == ['notification','microphone','camera']
    assert flow.page.overlay == [flow.handler]
    flow.plugin.PermissionHandler.assert_called_once()
    flow.update.assert_called_once()
    assert flow.saved == {f'android_permission_prompted_{kind}':True for kind in ('notification','microphone','camera')}


def test_denial_is_not_repeated_automatically_across_launches_but_action_retries(app):
    first = permission_flow(app, result='denied')
    assert not first.request('MICROPHONE', automatic=True)
    second = permission_flow(app, saved=first.saved)
    assert not second.request('MICROPHONE', automatic=True)
    second.handler.request_permission.assert_not_called()
    assert second.request('MICROPHONE')
    second.handler.request_permission.assert_called_once_with('microphone', wait_timeout=60)


@pytest.mark.parametrize('status', ['granted', 'permanent', 'restricted', None])
def test_granted_blocked_or_unknown_permissions_do_not_open_os_dialog(app, status):
    flow = permission_flow(app, status=status)
    assert flow.request('CAMERA') == (status == 'granted')
    flow.handler.request_permission.assert_not_called()


def test_grant_in_system_settings_is_detected_despite_old_denial(app):
    flow = permission_flow(app, status='granted', saved={'android_permission_prompted_camera':True})
    assert flow.request('CAMERA', automatic=True)
    flow.handler.request_permission.assert_not_called()


@pytest.mark.parametrize('platform', ['WINDOWS', 'IOS'])
def test_other_platforms_do_not_get_android_prompts(app, platform):
    flow = permission_flow(app, platform=getattr(app.ft.PagePlatform, platform))
    assert flow.request('CAMERA', automatic=True)
    flow.plugin.PermissionHandler.assert_not_called()


def test_startup_queues_all_permissions_once_and_continues_after_denial_or_error(app):
    request = Mock(side_effect=[False, RuntimeError('unavailable'), True])
    perm = {'auto_started':False}
    page = SimpleNamespace(platform=app.ft.PagePlatform.ANDROID, web=False, run_thread=lambda target:target())
    trace = Mock()
    fn = nested(app, 'ask_android_permissions', page=page, perm=perm, request_android_permission=request,
                traceback=SimpleNamespace(print_exc=trace))
    fn(); fn()
    assert [call.args[0] for call in request.call_args_list] == ['NOTIFICATION','MICROPHONE','CAMERA']
    assert all(call.kwargs == {'automatic':True} for call in request.call_args_list)
    trace.assert_called_once()


def test_concurrent_recording_and_startup_permission_requests_are_serialized(app):
    flow = permission_flow(app)
    entered = threading.Event(); release = threading.Event(); second_started = threading.Event()
    calls = []
    def os_request(kind, **kwargs):
        calls.append(kind)
        if kind == 'camera':
            entered.set()
            assert release.wait(5)
        return 'granted'
    flow.handler.request_permission.side_effect = os_request
    first = threading.Thread(target=lambda:flow.request('CAMERA'))
    def microphone():
        second_started.set()
        flow.request('MICROPHONE')
    second = threading.Thread(target=microphone)
    first.start()
    try:
        assert entered.wait(5)
        second.start()
        assert second_started.wait(5)
        assert calls == ['camera']
    finally:
        release.set();first.join(5)
        if second.ident is not None:second.join(5)
    assert not first.is_alive() and not second.is_alive()
    assert calls == ['camera','microphone']


def test_missing_plugin_is_nonfatal(app):
    flow = permission_flow(app)
    request = nested(app, 'request_android_permission', page=flow.page, fph=None)
    assert not request('CAMERA', automatic=True)
