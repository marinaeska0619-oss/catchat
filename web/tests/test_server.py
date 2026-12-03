import base64
import json
import os
import tempfile
import uuid
from pathlib import Path

# Never touch a running site's data during tests.
_testdata = tempfile.TemporaryDirectory(prefix='catchat-tests-')
os.environ['CATCHAT_WEB_DATA'] = _testdata.name
os.environ['CATCHAT_WEB_TRANSPORT'] = 'local'

import pytest
from fastapi.testclient import TestClient
from web import protocol as p
from web.server import app, connect, transport, limits


@pytest.fixture(autouse=True)
def clean():
    with connect() as db:
        for table in ('profiles', 'events', 'retained', 'sessions'):
            db.execute('DELETE FROM ' + table)
    limits.clear()


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def account(client, nick):
    identity = p.generate_identity()
    profile = p.sign_profile({'v': 3, 'username': nick, 'name': nick,
        'enc_pub': identity['enc_pub'], 'sign_pub': identity['sign_pub'],
        'auth': p.make_password_record('Correct Horse Battery 123!'),
        'key_blob': p.wrap_identity(identity, 'Correct Horse Battery 123!', nick),
        'ts': 100}, identity)
    assert client.post('/api/register', json=profile).status_code == 200
    return identity, profile


def login(client, nick, identity):
    challenge = client.post('/api/auth/challenge', json={'username': nick}).json()['challenge']
    body = {'challenge': challenge, 'signature': p.sign_bytes(identity, ('CatChat Web login|' + challenge).encode())}
    result = client.post('/api/auth/verify', json=body)
    assert result.status_code == 200
    return body


def packet(client, kind, peer, env):
    return client.post('/api/publish', json={'kind': kind, 'peer': peer,
        'payload': p.b64e(json.dumps(env).encode())})


def test_static_and_security(client):
    response = client.get('/')
    assert response.status_code == 200
    assert 'CatChat' in response.text
    assert "script-src 'self'" in response.headers['content-security-policy']
    assert client.get('/api/health').json()['online']
    assert client.get('/api/events').status_code == 401
    assert client.post('/api/auth/challenge', json={}, headers={'origin': 'https://evil.example'}).status_code == 403


def test_register_login_replay_logout(client):
    alice, profile = account(client, 'alice')
    assert p.verify_profile(client.get('/api/profile/alice').json())
    assert client.post('/api/register', json=profile).status_code == 409
    body = login(client, 'alice', alice)
    assert client.post('/api/auth/verify', json=body).status_code == 401
    assert client.get('/api/events').status_code == 200
    assert 'httponly' in client.cookies.get('catchat_session', '').lower() or client.cookies.get('catchat_session')
    client.post('/api/logout')
    assert client.get('/api/events').status_code == 401


def test_profile_forgery_and_key_rotation(client):
    alice, profile = account(client, 'alice')
    forged = {**profile, 'name': 'Mallory'}
    assert client.post('/api/register', json=forged).status_code == 400
    login(client, 'alice', alice)
    updated = p.sign_profile({**profile, 'name': 'Alice Updated'}, alice)
    assert client.put('/api/profile', json=updated).status_code == 200
    other = p.generate_identity()
    rotated = p.sign_profile({**profile, 'enc_pub': other['enc_pub'], 'sign_pub': other['sign_pub']}, other)
    assert client.put('/api/profile', json=rotated).status_code == 400
    transport.save('catchat/v3/registry/alice', json.dumps(rotated).encode())
    assert transport.profile('alice')['enc_pub'] == alice['enc_pub']


def test_real_encrypted_exchange_and_inbox_isolation(client):
    alice, _ = account(client, 'alice')
    bob, _ = account(client, 'bob123')
    mallory, _ = account(client, 'mallory')
    login(client, 'alice', alice)
    env = p.build_message_envelope(alice, 'alice', 'bob123', bob['enc_pub'], uuid.uuid4().hex,
                                   'text', p.pack_frame({'text': 'Привет, Боб! 🐱'}), 1234567)
    assert packet(client, 'inbox', 'bob123', env).status_code == 200
    assert client.get('/api/events').json()['events'] == []
    with connect() as db:
        stored = db.execute('SELECT body FROM events').fetchone()['body']
    assert 'Привет' not in stored
    client.post('/api/logout')
    login(client, 'mallory', mallory)
    assert client.get('/api/events').json()['events'] == []
    client.post('/api/logout')
    login(client, 'bob123', bob)
    events = client.get('/api/events').json()['events']
    assert len(events) == 1
    received = json.loads(p.b64d(events[0]['body']))
    meta, _ = p.unpack_frame(p.open_message_envelope(bob, received, alice['sign_pub']))
    assert meta['text'] == 'Привет, Боб! 🐱'
    ack = p.build_ack(bob, 'bob123', 'alice', env['id'], 'read')
    assert packet(client, 'inbox', 'alice', ack).status_code == 200
    assert packet(client, 'inbox', 'bob123', env).status_code == 400  # sender impersonation
    ack['status'] = 'forged'
    assert packet(client, 'inbox', 'alice', ack).status_code == 400


def test_packet_signature_and_size(client):
    alice, _ = account(client, 'alice')
    bob, _ = account(client, 'bob123')
    login(client, 'alice', alice)
    env = p.build_message_envelope(alice, 'alice', 'bob123', bob['enc_pub'], uuid.uuid4().hex, 'text', p.pack_frame({'text': 'private'}), 123)
    env['ct'] = p.b64e(b'tampered')
    assert packet(client, 'inbox', 'bob123', env).status_code == 400
    assert client.post('/api/publish', json={'kind': 'inbox', 'peer': 'bob123', 'payload': 'x' * 1_700_000}).status_code == 413


def test_signed_stories_and_typing(client):
    alice, _ = account(client, 'alice')
    login(client, 'alice', alice)
    story = {'kind': 'text', 'author': 'alice', 'text': 'A good day', 'color': '#556677', 'ts': 123}
    story['sig'] = p.sign_bytes(alice, p.story_sig_data(story))
    assert packet(client, 'stories', 'alice', story).status_code == 200
    assert len(client.get('/api/retained').json()) == 1
    story['text'] = 'tampered'
    assert packet(client, 'stories', 'alice', story).status_code == 400
    assert packet(client, 'typing', 'bob123', p.build_typing(alice, 'alice', 'bob123')).status_code == 200


def test_password_and_tampering():
    identity = p.generate_identity()
    blob = p.wrap_identity(identity, 'correct password', 'alice')
    assert p.unwrap_identity(blob, 'correct password', 'alice') == identity
    with pytest.raises(Exception):
        p.unwrap_identity(blob, 'wrong password', 'alice')
    with pytest.raises(Exception):
        p.unwrap_identity(blob, 'correct password', 'mallory')


def test_binary_story_signature_and_hash(client):
    alice, _ = account(client, 'alice')
    login(client, 'alice', alice)
    import hashlib
    media = b'example binary media bytes'
    story = {'author': 'alice', 'kind': 'image', 'text': 'photo', 'color': '',
             'ts': 123, 'sha': hashlib.sha256(media).hexdigest()}
    story['sig'] = p.sign_bytes(alice, p.story_sig_data_v2(story))
    body = {'kind': 'stories', 'peer': 'alice', 'payload': p.b64e(p.pack_frame(story, media))}
    assert client.post('/api/publish', json=body).status_code == 200
    body['payload'] = p.b64e(p.pack_frame(story, b'tampered'))
    assert client.post('/api/publish', json=body).status_code == 400


def test_asset_versions_and_logo(client):
    import hashlib
    import re
    from web.server import ROOT
    response = client.get('/')
    assert response.headers['cache-control'] == 'no-store'
    for asset in ('app.js', 'style.css'):
        version = hashlib.sha256((ROOT / 'static' / asset).read_bytes()).hexdigest()[:16]
        url = f'/static/{asset}?v={version}'
        assert url in response.text
        result = client.get(url)
        assert result.status_code == 200
        assert result.headers['cache-control'] == 'no-cache, must-revalidate'
    logo = client.get('/icon.png')
    assert logo.content == (ROOT.parent / 'icon.png').read_bytes()
    assert 'brand-logo' in client.get('/static/app.js').text


@pytest.mark.parametrize('headers,allowed', [
    ({'origin': 'http://testserver'}, True),
    ({'origin': 'http://testserver:80'}, True),
    ({'origin': 'https://public-preview.example', 'sec-fetch-site': 'same-origin'}, True),
    ({'origin': 'https://public-preview.example'}, False),
    ({'origin': 'https://evil.example', 'sec-fetch-site': 'cross-site'}, False),
    ({'origin': 'http://testserver', 'sec-fetch-site': 'cross-site'}, False),
    ({'origin': 'https://evil.example', 'sec-fetch-site': 'same-site'}, False),
    ({'origin': 'null', 'sec-fetch-site': 'same-origin'}, False),
    ({'origin': 'http://testserver.evil.example'}, False),
    ({'origin': 'http://testserver@evil.example'}, False),
    ({'origin': 'http://testserver/path'}, False),
    ({'origin': 'https://evil.example', 'x-forwarded-host': 'evil.example'}, False),
])
def test_origin_checks_behind_proxy(client, headers, allowed):
    # Missing account returns 404, proving middleware let the request through.
    result = client.post('/api/auth/challenge', json={'username': 'nobody'}, headers=headers)
    assert result.status_code == (404 if allowed else 403)


def test_explicit_public_origin(client, monkeypatch):
    monkeypatch.setenv('CATCHAT_WEB_ORIGIN', 'https://chat.example.com')
    for origin, expected in [('https://chat.example.com', 404),
                             ('https://chat.example.com:443', 404),
                             ('https://chat.example.com.evil.example', 403),
                             ('http://chat.example.com', 403)]:
        result = client.post('/api/auth/challenge', json={'username': 'nobody'}, headers={'origin': origin})
        assert result.status_code == expected


def test_registration_login_with_public_origin_and_internal_host(client):
    # Model the actual preview: external HTTPS origin but internal HTTP Host.
    client.headers.update({'origin': 'https://public-preview.example', 'sec-fetch-site': 'same-origin'})
    identity, _ = account(client, 'proxyuser')
    login(client, 'proxyuser', identity)
    assert client.get('/api/events').status_code == 200
    assert packet(client, 'status', 'proxyuser', {'online': True, 'ts': 123}).status_code == 200


def test_remote_own_profile_events_and_revision_guard(client):
    identity, profile = account(client, 'alice')
    login(client, 'alice', identity)
    fresh = p.sign_profile({**profile, 'name': 'Phone', 'avatar_b64': 'YQ==', 'profile_rev': 100001}, identity)
    transport.save('catchat/v3/registry/alice', json.dumps(fresh).encode())
    found = client.get('/api/events').json()['events']
    assert len(found) == 1 and found[0]['topic'] == 'catchat/v3/registry/alice'
    assert transport.profile('alice')['name'] == 'Phone'
    # Stale signed profiles and one-key substitutions must not replace metadata.
    transport.save('catchat/v3/registry/alice', json.dumps(profile).encode())
    different = p.sign_profile({**fresh, 'enc_pub': p.generate_identity()['enc_pub'], 'profile_rev': 100002}, identity)
    transport.save('catchat/v3/registry/alice', json.dumps(different).encode())
    assert transport.profile('alice')['enc_pub'] == identity['enc_pub']
    assert transport.profile('alice')['name'] == 'Phone'
    assert client.put('/api/profile', json=profile).status_code == 409
    removed = p.sign_profile({**fresh, 'avatar_b64': None, 'profile_rev': 100003}, identity)
    assert client.put('/api/profile', json=removed).status_code == 200
    assert transport.profile('alice')['avatar_b64'] is None
