"""Test-only desktop-protocol peer. Uses an isolated localhost broker, never EMQX."""
import json
import sys
import threading
import time
import uuid

import paho.mqtt.client as mqtt
from web import protocol as p

body = json.load(sys.stdin)
nick = body['nick']
identity = body.get('identity') or p.generate_identity()
connected = threading.Event()
subscribed = threading.Event()
received = threading.Event()
result = {}
client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id='interop_' + nick, clean_session=False)
client.username_pw_set('test-client', 'test-client-only')


def on_connect(c, u, f, rc, props=None):
    if rc.is_failure:
        raise RuntimeError('Test broker rejected connection')
    connected.set()
    c.subscribe('catchat/v3/inbox/' + nick, qos=1)


def on_message(c, u, msg):
    if body['action'] != 'receive':
        return
    env = json.loads(msg.payload)
    if env.get('type') != 'text' or env.get('from') != body['browser_nick']:
        return
    meta, data = p.unpack_frame(p.open_message_envelope(identity, env, body['browser_profile']['sign_pub']))
    result.update(meta)
    received.set()


client.on_connect = on_connect
client.on_subscribe = lambda *a: subscribed.set()
client.on_message = on_message
try:
    client.connect('127.0.0.1', 18830, 30)
    client.loop_start()
    assert connected.wait(8) and subscribed.wait(8), 'No test broker subscription'
    if body['action'] == 'seed':
        profile = p.sign_profile({'v': 3, 'username': nick, 'name': 'Python peer',
            'enc_pub': identity['enc_pub'], 'sign_pub': identity['sign_pub'],
            'auth': p.make_password_record('test password 123!'),
            'key_blob': p.wrap_identity(identity, 'test password 123!', nick), 'ts': int(time.time())}, identity)
        info = client.publish('catchat/v3/registry/' + nick, json.dumps(profile).encode(), qos=1, retain=True)
        info.wait_for_publish(8)
        env = p.build_message_envelope(identity, nick, body['browser_nick'], body['browser_profile']['enc_pub'],
            uuid.uuid4().hex, 'text', p.pack_frame({'text': 'Python MQTT → browser 🐱'}), int(time.time()))
        info = client.publish('catchat/v3/inbox/' + body['browser_nick'], json.dumps(env).encode(), qos=1)
        info.wait_for_publish(8)
        print(json.dumps({'identity': identity, 'profile': profile}))
    else:
        assert received.wait(12), 'No encrypted reply from browser'
        print(json.dumps(result))
finally:
    client.disconnect()
    client.loop_stop()
