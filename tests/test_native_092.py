"""Native regression tests. No real broker, no Flet window, isolated SQLite/cache."""
import ast
import asyncio
import base64
import copy
import importlib.util
import io
import json
from pathlib import Path
import struct
import zipfile
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("FLET_APP_STORAGE_DATA", str(tmp_path))
    spec = importlib.util.spec_from_file_location("catchat_native_test", ROOT / "main.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    yield module
    module.store.db.close()


def message(i=0, ts=10, peer="friend"):
    return dict(id=f"message{i:08d}", peer=peer, sender="owner", type="text", text=str(i),
                file_path=None, filename=None, ts=ts, status=0, is_read=0, meta={})


def dataset(app):
    key = base64.b64encode(b"k" * 32).decode()
    return dict(v=1, owner="owner", app="0.9.1", messages=[message()], chats=[dict(peer="friend", created=1)],
                contacts=[dict(nick="friend", name="Friend", enc_pub=key, sign_pub=key)], groups=[], gifs=[])


def archive(app, entries):
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in entries:
            z.writestr(name, data)
    salt, nonce = b"s" * 16, b"n" * 12
    params = dict(app._kdf_params(), salt=app.b64e(salt), nonce=app.b64e(nonce))
    header = json.dumps(params).encode()
    key = app.derive_key("password for tests", params)
    return (app.BACKUP_MAGIC + struct.pack(">I", len(header)) + header +
            app.AESGCM(key).encrypt(nonce, packed.getvalue(), app.BACKUP_MAGIC + header))


def nested(app, name, **env):
    tree = ast.parse((ROOT / "main.py").read_text())
    main = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "main")
    node = copy.deepcopy(next(n for n in main.body if isinstance(n, ast.FunctionDef) and n.name == name))
    node.decorator_list = []
    scope = dict(vars(app), **env)
    exec(compile(ast.Module(body=[node], type_ignores=[]), "<native-ui-regression>", "exec"), scope)
    return scope[name]


def test_version_reactions(app):
    assert app.APP_VERSION == "0.9.2"
    assert len(app.REACTIONS) == len(set(app.REACTIONS)) == 32
    web = (ROOT / "web/src/emoji.js").read_text()
    assert all(json.dumps(em, ensure_ascii=False) in web for em in app.REACTIONS)


def test_same_timestamp_pagination_has_no_holes(app):
    for i in range(103):
        app.store.add_message(message(i))
    found, cursor = [], None
    while True:
        page = app.store.messages("friend", 17, before=cursor)
        if not page:
            break
        found = [m["id"] for m in page] + found
        cursor = (page[0]["ts"], page[0]["id"])
    assert found == [message(i)["id"] for i in range(103)]
    assert app.store.last_message("friend")["id"] == message(102)["id"]


@pytest.mark.parametrize("remove", ["clear_history", "delete_chat"])
def test_removed_messages_not_resent(app, remove):
    for i, peer in enumerate(["friend", "second"]):
        m = message(i, peer=peer)
        app.store.add_message(m)
        app.store.ensure_chat(peer)
        app.store.outbox_add(m["id"], peer, "text", None, 1)
    app.store.outbox_add("editcontrol1", "friend", "edit",
                         app.b64e(app.pack_frame(dict(ref=message()["id"], text="old private text"))), 1)
    getattr(app.store, remove)("friend")
    assert app.store.message_count("friend") == 0
    assert [r["to_nick"] for r in app.store.outbox_rows()] == ["second"]


def test_scroll_command_zero_duration_and_before_mount(app):
    view = app.ft.ListView(auto_scroll=True)
    app.stage_chat_scroll(view)
    assert not view.auto_scroll
    params = json.loads(view._get_attr("method"))
    assert params["p"]["offset"] == -1 and params["p"]["duration"] == 0
    old_id = params["i"]
    app.stage_chat_scroll(view, key="message00000000")
    params = json.loads(view._get_attr("method"))
    assert params["p"]["key"] == "message00000000" and params["i"] != old_id


@pytest.mark.parametrize("gap,expected", [(0, True), (79, True), (200, False)])
def test_scroll_distance(app, gap, expected):
    assert app.scroll_is_at_bottom(1000 - gap, 1000) == expected
    assert not app.scroll_is_at_bottom(float("nan"), 100)


@pytest.mark.parametrize("bottom,foreground,screen,readable", [
    (True, True, "chat", True), (False, True, "chat", False),
    (True, False, "chat", False), (True, True, "settings", False),
])
def test_read_receipts_not_sent_for_hidden_or_old_history(app, bottom, foreground, screen, readable):
    state = dict(screen=screen, active_peer="friend")
    view = dict(peer="friend", at_bottom=bottom)
    assert app.chat_is_readable(state, view, dict(fg=foreground), "friend") == readable
    m = message(); m["sender"] = "friend"
    app.store.add_message(m)
    ack = Mock()
    fn = nested(app, "mark_chat_read", state=state, chat_view=view, app_state=dict(fg=foreground),
                prefs=dict(send_read=True), me=lambda: "owner", send_ack=ack, update_title=Mock())
    fn("friend")
    assert app.store.get_message(m["id"])["is_read"] == int(readable)
    assert ack.call_count == int(readable)


@pytest.mark.parametrize("bottom,sender,follow", [(False, "friend", False), (True, "friend", True),
                                                  (False, "owner", True)])
def test_incoming_respects_reader_scroll(app, bottom, sender, follow):
    view = dict(list=app.ft.ListView(auto_scroll=False), peer="friend", at_bottom=bottom,
                jump=SimpleNamespace(visible=False), last_day=None)
    fn = nested(app, "append_bubble", state=dict(screen="chat"), chat_view=view,
                render_lock=app.threading.RLock(), me=lambda: "owner", date_chip=lambda ts: app.ft.Text("date"),
                build_bubble=lambda msg: app.ft.Text(msg["text"]), safe_update=Mock(), is_wide=lambda: False)
    msg = message(); msg["sender"] = sender
    fn(msg)
    assert bool(view["list"]._get_attr("method")) == follow
    assert view["jump"].visible != follow


def test_backup_roundtrip_duplicates_files(app):
    data = dataset(app)
    data["messages"][0]["file_path"] = "cache/file.txt"
    assert app.restore_backup(data, {"file.txt": b"secret attachment"}, owner="owner") == 1
    blob = app.make_backup("password for tests", "owner")
    assert b"secret attachment" not in blob
    loaded, files = app.read_backup(blob, "password for tests")
    assert files["file.txt"] == b"secret attachment"
    assert app.restore_backup(loaded, files, owner="owner") == 0
    assert app.store.message_count() == 1
    with pytest.raises(app.InvalidTag):
        app.read_backup(blob, "wrong password")
    with pytest.raises(app.InvalidTag):
        app.read_backup(blob[:-1] + bytes([blob[-1] ^ 1]), "password for tests")


@pytest.mark.parametrize("field", ["file_path", "avatar_path", "gif_path"])
def test_backup_path_traversal_rejected_before_writes(app, field):
    data = dataset(app)
    if field == "file_path":
        data["messages"][0][field] = "cache/../../catchat_v3.db"
    elif field == "avatar_path":
        data["contacts"][0][field] = "/etc/passwd"
    else:
        data["gifs"] = [dict(path="cache/../catchat_v3.db", ts=1)]
    with pytest.raises(ValueError):
        app.restore_backup(data, {"new.txt": b"test"}, owner="owner")
    assert app.store.message_count() == 0
    assert not (Path(app.CACHE_DIR) / "new.txt").exists()


def test_backup_full_validation_and_key_conflict(app):
    data = dataset(app)
    data["messages"].append(message(1))
    data["messages"][-1]["ts"] = "invalid"
    with pytest.raises(ValueError):
        app.restore_backup(data, {})
    assert app.store.message_count() == 0
    data = dataset(app)
    assert app.restore_backup(data, {}) == 1
    data["messages"] = [message(2)]
    data["contacts"][0]["sign_pub"] = app.b64e(b"z" * 32)
    with pytest.raises(ValueError, match="Ключ контакта"):
        app.restore_backup(data, {"untrusted.txt": b"test"})
    assert app.store.message_count() == 1
    assert not (Path(app.CACHE_DIR) / "untrusted.txt").exists()
    with pytest.raises(ValueError):
        app.restore_backup(dataset(app), {}, owner="other")


@pytest.mark.parametrize("name", ["../escape", "cache/../escape", "cache/..", "cache/sub/file", "/tmp/file"])
def test_archive_unsafe_names(app, name):
    blob = archive(app, [("data.json", json.dumps(dataset(app))), (name, b"test")])
    with pytest.raises(ValueError):
        app.read_backup(blob, "password for tests")


def test_archive_expansion_limit(app, monkeypatch):
    blob = archive(app, [("data.json", json.dumps(dataset(app))), ("cache/big.txt", b"x" * 2048)])
    monkeypatch.setattr(app, "BACKUP_EXPANDED_MAX", 1024)
    with pytest.raises(ValueError):
        app.read_backup(blob, "password for tests")


def test_backup_bad_headers_and_file_cap(app, monkeypatch):
    for blob in [b"", app.BACKUP_MAGIC, app.BACKUP_MAGIC + b"\xff" * 80,
                 app.BACKUP_MAGIC + struct.pack(">I", 4097) + b"x" * 5000]:
        with pytest.raises(ValueError):
            app.read_backup(blob, "password for tests")
    monkeypatch.setattr(app, "BACKUP_MAX_BYTES", 20)
    with pytest.raises(ValueError):
        app.read_backup(app.BACKUP_MAGIC + b"x" * 50, "password for tests")


def test_kdf_resource_limits(app):
    for n, r, p in [(131072, 16, 1), (131072, 8, 4), (32769, 8, 1)]:
        with pytest.raises(ValueError):
            app.derive_key("pw", dict(kdf="scrypt", n=n, r=r, p=p), b"s" * 16)


def test_emoji_animation_lifecycle(app, monkeypatch):
    animated = app.AnimatedEmoji(app.ft.Text("❤️"))
    assert animated.scale == 1
    updates = []
    async def sleep(_):
        pass
    monkeypatch.setattr(app.asyncio, "sleep", sleep)
    animated.update = lambda: updates.append(animated.scale)
    animated._alive = True
    asyncio.run(animated._pulse())
    assert updates == [1.12, 1.0, 1.12, 1.0]
    animated.will_unmount()
    asyncio.run(animated._pulse())
    assert len(updates) == 4


def test_build_metadata_matches_app_and_excludes_web():
    spec = importlib.util.spec_from_file_location("native_build_test", ROOT / "build_native.py")
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)
    assert builder.app_version() == "0.9.2"
    original = '[project]\nversion = "0.9.1"\n[tool.flet.app]\nexclude = ["build"]\n'
    prepared = builder.project_for_build(original, "0.9.2")
    import tomllib
    config = tomllib.loads(prepared)
    assert config["project"]["version"] == "0.9.2"
    assert config["tool"]["flet"]["android"]["min_sdk_version"] == 23
    overrides = config["tool"]["flet"]["flutter"]["pubspec"]["dependency_overrides"]
    assert overrides["record_platform_interface"] == "1.2.0"
    assert overrides["record_android"] == "1.3.1"
    assert {"web", "tests", "build", "native-dist"} <= set(config["tool"]["flet"]["app"]["exclude"])


def node(script, data):
    import subprocess
    return json.loads(subprocess.check_output(["node", "--input-type=module", "-e", script],
                                             input=json.dumps(data).encode(), cwd=ROOT))


def test_current_web_backup_interop(app):
    data = dataset(app)
    data["messages"][0]["type"] = "file"
    data["messages"][0]["file_path"] = "cache/private.txt"
    data["messages"][0]["filename"] = "private.txt"
    blob = node('''
      import fs from 'node:fs';
      import * as C from './web/src/crypto.js';
      import * as H from './web/src/history-transfer.js';
      const data=JSON.parse(fs.readFileSync(0,'utf8'));
      console.log(JSON.stringify(C.b64(await H.encodeBackup(data,
        {'private.txt':C.bytes('actual attachment')},'password for tests'))));
    ''', data)
    loaded, files = app.read_backup(app.b64d(blob), "password for tests")
    assert app.restore_backup(loaded, files, owner="owner") == 1
    native_blob = app.make_backup("password for tests", "owner")
    merged = node('''
      import fs from 'node:fs';
      import * as C from './web/src/crypto.js';
      import * as H from './web/src/history-transfer.js';
      const raw=JSON.parse(fs.readFileSync(0,'utf8'));
      const imported=await H.decodeBackup(C.un64(raw),'password for tests','owner');
      const vault={messages:[],contacts:{},groups:{},peers:[],outbox:[],stories:{}};
      const result=H.mergeHistory(vault,imported,'owner');
      console.log(JSON.stringify({added:result.added,text:C.text.decode(C.un64(result.vault.messages[0].data))}));
    ''', app.b64e(native_blob))
    assert merged == dict(added=1, text="actual attachment")


def test_all_reactions_python_javascript_crypto(app):
    alice, bob = app.generate_identity(), app.generate_identity()
    meta = [dict(ref="message00000000", emoji=e) for e in app.REACTIONS]
    packets = [app.build_message_envelope(alice, "alice", "bob", bob["enc_pub"], f"reaction{i:08d}",
                                          "react", app.pack_frame(m), 100)
               for i, m in enumerate(meta)]
    reverse = node('''
      import fs from 'node:fs';
      import * as C from './web/src/crypto.js';
      const {alice,bob,packets,expected}=JSON.parse(fs.readFileSync(0,'utf8'));
      const result=[];
      for (let i=0;i<packets.length;i++) {
        const {meta}=await C.decrypt(bob,packets[i],alice.sign_pub);
        if (meta.emoji!==expected[i].emoji) throw Error('reaction mismatch');
        result.push(await C.encrypt(bob,'bob','alice',alice.enc_pub,'react',C.frame(meta)));
      }
      console.log(JSON.stringify(result));
    ''', dict(alice=alice, bob=bob, packets=packets, expected=meta))
    for packet, expected in zip(reverse, meta):
        actual, data = app.unpack_frame(app.open_message_envelope(alice, packet, bob["sign_pub"]))
        assert actual == expected and data == b""


def test_091_backup_is_still_accepted(app):
    import subprocess
    import sys
    source = ROOT / "web/tests/reference_backup.py"
    data = dataset(app)
    data["messages"][0]["meta"] = "{}"  # SQLite representation in 0.9.1 files
    old = json.loads(subprocess.check_output([sys.executable, str(source)], input=json.dumps(dict(
        action="encode", data=data, files={}, password="password for tests")).encode(), cwd=ROOT))
    data, files = app.read_backup(app.b64d(old["blob"]), "password for tests")
    assert app.restore_backup(data, files, owner="owner") == 1
    current_blob = app.make_backup("password for tests", "owner")
    result = json.loads(subprocess.check_output([sys.executable, str(source)], input=json.dumps(dict(
        action="decode", blob=app.b64e(current_blob), password="password for tests")).encode(), cwd=ROOT))
    assert result["added"] == 1 and result["repeated"] == 0


def test_build_restores_project_on_failure(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("native_build_test", ROOT / "build_native.py")
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)
    monkeypatch.setattr(builder, "ROOT", tmp_path)
    (tmp_path / "main.py").write_text('APP_VERSION="0.9.2"\n')
    original = b'[project]\nversion="0.9.1"\n[tool.flet.app]\nexclude=["build"]\n'
    (tmp_path / "pyproject.toml").write_bytes(original)
    (tmp_path / "icon.png").write_bytes(b"test icon")
    def fail(command):
        assert command[0:3] == ["flet", "build", "apk"]
        assert 'version = "0.9.2"' in (tmp_path / "pyproject.toml").read_text()
        raise RuntimeError("simulated build failure")
    monkeypatch.setattr(builder, "run_logged", fail)
    with pytest.raises(RuntimeError):
        builder.build("apk")
    assert (tmp_path / "pyproject.toml").read_bytes() == original
