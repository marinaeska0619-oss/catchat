"""CatChat browser transport. Private keys and message plaintext never reach this server."""
import math
import base64
import hashlib
import json
import logging
import os
import secrets
import sqlite3
import threading
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import protocol as p

ROOT = Path(__file__).parent
MODE = os.getenv('CATCHAT_WEB_TRANSPORT', 'local')
if MODE not in ('local', 'mqtt'):
    raise RuntimeError('CATCHAT_WEB_TRANSPORT must be local or mqtt')
DATA = Path(os.getenv('CATCHAT_WEB_DATA', str(ROOT / '.data')))
DATA.mkdir(parents=True, exist_ok=True)
DB = DATA / 'transport.db'
TOPIC = 'catchat/v3'
log = logging.getLogger('catchat.web')


def connect():
    db = sqlite3.connect(DB, timeout=15)
    db.row_factory = sqlite3.Row
    return db


with connect() as db:
    db.executescript('''
    PRAGMA journal_mode=WAL;
    CREATE TABLE IF NOT EXISTS profiles(nick TEXT PRIMARY KEY, body TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY AUTOINCREMENT, topic TEXT NOT NULL, body TEXT NOT NULL, ts REAL NOT NULL);
    CREATE INDEX IF NOT EXISTS event_time ON events(ts);
    CREATE TABLE IF NOT EXISTS retained(topic TEXT PRIMARY KEY, body TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, nick TEXT NOT NULL, expires REAL NOT NULL);
    ''')


def profile_clock(profile):
    return float(profile.get('profile_rev') or float(profile.get('ts') or 0) * 1000)


class Transport:
    def __init__(self):
        self.client = None
        self.online = MODE == 'local'
        self.changed = threading.Condition()

    def save(self, topic, payload):
        try:
            if topic.startswith(TOPIC + '/registry/'):
                profile = json.loads(payload)
                nick = topic.rsplit('/', 1)[1]
                if not valid_profile(profile) or profile['username'] != nick:
                    return
                # Never silently replace a known identity, even if the broker is poisoned.
                with connect() as db:
                    old = db.execute('SELECT body FROM profiles WHERE nick=?', (nick,)).fetchone()
                    previous = json.loads(old['body']) if old else None
                    if previous and (previous['sign_pub'] != profile['sign_pub'] or previous['enc_pub'] != profile['enc_pub']):
                        log.warning('Rejected identity replacement for %s', nick)
                        return
                    revision = profile_clock(profile)
                    if not math.isfinite(revision) or previous and revision < profile_clock(previous):
                        return
                    db.execute('INSERT OR REPLACE INTO profiles VALUES (?,?)', (nick, json.dumps(profile)))
                    if previous and previous != profile:
                        db.execute('INSERT INTO events(topic,body,ts) VALUES (?,?,?)',
                                   (topic, base64.b64encode(payload).decode(), time.time()))
                with self.changed:
                    self.changed.notify_all()
                return
            if len(payload) > 1_200_000:
                return
            encoded = base64.b64encode(payload).decode()
            with connect() as db:
                db.execute('INSERT INTO events(topic,body,ts) VALUES (?,?,?)', (topic, encoded, time.time()))
                if '/stories/' in topic or '/status/' in topic:
                    db.execute('INSERT OR REPLACE INTO retained VALUES (?,?)', (topic, encoded))
                db.execute('DELETE FROM events WHERE ts < ?', (time.time() - 7 * 86400,))
        except Exception:
            log.warning('Rejected malformed broker packet', exc_info=True)

    def start(self):
        if MODE != 'mqtt':
            return
        import paho.mqtt.client as mqtt
        host = os.getenv('CATCHAT_MQTT_HOST')
        if not host:
            raise RuntimeError('Set CATCHAT_MQTT_HOST for MQTT mode')
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,
                                  client_id='catchat_web_' + secrets.token_hex(8))
        username = os.getenv('CATCHAT_MQTT_USER')
        if username:
            self.client.username_pw_set(username, os.getenv('CATCHAT_MQTT_PASSWORD'))
        tls = os.getenv('CATCHAT_MQTT_TLS', '1') == '1'
        if tls:
            self.client.tls_set(ca_certs=os.getenv('CATCHAT_MQTT_CA') or None)

        def on_connect(client, userdata, flags, code, properties=None):
            self.online = not code.is_failure
            if self.online:
                client.subscribe([(f'{TOPIC}/{kind}/+', 1) for kind in
                                  ('registry', 'inbox', 'typing', 'status', 'stories')])

        self.client.on_connect = on_connect
        self.client.on_disconnect = lambda *args: setattr(self, 'online', False)
        self.client.on_message = lambda c, u, m: self.save(m.topic, m.payload)
        self.client.connect_async(host, int(os.getenv('CATCHAT_MQTT_PORT', '8883' if tls else '1883')), 30)
        self.client.loop_start()

    def publish(self, topic, payload, retain=False):
        if not self.online:
            raise HTTPException(503, 'Нет связи с MQTT-брокером. Попробуйте позже.')
        if MODE == 'local':
            self.save(topic, payload)
        else:
            info = self.client.publish(topic, payload, qos=1, retain=retain)
            try:
                info.wait_for_publish(6)
            except (RuntimeError, ValueError):
                raise HTTPException(503, 'Брокер не подтвердил доставку')
            if not info.is_published():
                raise HTTPException(503, 'Брокер не подтвердил доставку')

    def profile(self, nick):
        with connect() as db:
            row = db.execute('SELECT body FROM profiles WHERE nick=?', (nick,)).fetchone()
        return json.loads(row['body']) if row else None


transport = Transport()
challenges = {}
limits = defaultdict(deque)
locks = threading.RLock()


def valid_profile(profile):
    try:
        return (isinstance(profile, dict) and p.valid_nick(profile['username'])
                and len(profile.get('name', '')) <= 80 and len(profile.get('bio', '')) <= 300
                and (profile.get('avatar_b64') is None or isinstance(profile.get('avatar_b64'), str) and len(profile['avatar_b64']) <= 200_000)
                and len(p.b64d(profile['enc_pub'])) == 32
                and len(p.b64d(profile['sign_pub'])) == 32 and p.verify_profile(profile))
    except (KeyError, TypeError, ValueError):
        return False


@asynccontextmanager
async def lifespan(app):
    transport.start()
    yield
    if transport.client:
        transport.client.disconnect()
        transport.client.loop_stop()


app = FastAPI(title='CatChat Web', lifespan=lifespan)


def normalized_origin(value):
    """Compare origins, not URL prefixes; reject null, credentials and paths."""
    try:
        url = urlsplit(value)
        if (url.scheme not in ('http', 'https') or not url.hostname
                or url.username is not None or url.password is not None
                or url.path not in ('', '/') or url.query or url.fragment):
            return None
        return (url.scheme, url.hostname.lower(), url.port or (443 if url.scheme == 'https' else 80))
    except (TypeError, ValueError):
        return None


def valid_request_origin(request):
    site = request.headers.get('sec-fetch-site')
    if site == 'cross-site':
        return False
    origin_header = request.headers.get('origin')
    if origin_header is None:
        # Non-browser API clients remain supported. Browsers include Origin on
        # cross-origin POSTs; Fetch Metadata above also rejects those requests.
        return True
    origin = normalized_origin(origin_header)
    if origin is None:
        return False
    if site == 'same-origin':
        # This forbidden browser header cannot be set by website JavaScript.
        # It refers to the browser's public URL, even when a reverse proxy
        # rewrites Host or terminates HTTPS before forwarding the request.
        return True
    allowed = {normalized_origin(str(request.base_url))}
    configured = os.getenv('CATCHAT_WEB_ORIGIN')
    if configured:
        allowed.add(normalized_origin(configured))
    # Only this sandbox's exact preview origin, never *.e2b.app.
    sandbox = os.getenv('E2B_SANDBOX_ID')
    server = request.scope.get('server')
    if sandbox and server:
        allowed.add(normalized_origin(f'https://{server[1]}-{sandbox}.e2b.app'))
    return origin in allowed


@app.middleware('http')
async def security(request: Request, call_next):
    if request.url.path.startswith('/api/'):
        # This app serves its own frontend. Reject cross-site state-changing requests.
        if request.method not in ('GET', 'HEAD'):
            if not valid_request_origin(request):
                return JSONResponse({'detail': 'Недопустимый источник запроса'}, status_code=403)
        if int(request.headers.get('content-length', '0') or 0) > 1_700_000:
            return JSONResponse({'detail': 'Слишком большой запрос'}, status_code=413)
        ip = request.client.host if request.client else 'unknown'
        bucket = 'auth' if request.url.path.startswith(('/api/auth', '/api/register')) else 'api'
        with locks:
            now = time.time()
            q = limits[(ip, bucket)]
            while q and q[0] < now - 60:
                q.popleft()
            if len(q) >= (40 if bucket == 'auth' else 600):
                return JSONResponse({'detail': 'Слишком много запросов. Подождите минуту.'}, status_code=429)
            q.append(now)
            if len(limits) > 10000:
                for key in list(limits):
                    if not limits[key] or limits[key][-1] < now - 60:
                        del limits[key]
    response = await call_next(request)
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['Referrer-Policy'] = 'no-referrer'
    response.headers['X-Frame-Options'] = 'SAMEORIGIN'
    response.headers['Content-Security-Policy'] = "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; media-src 'self' blob: data:; connect-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'self'"
    if request.url.path.startswith('/api/'):
        response.headers['Cache-Control'] = 'no-store'
    elif request.url.path.startswith('/static/') or request.url.path == '/icon.png':
        response.headers['Cache-Control'] = 'no-cache, must-revalidate'
    return response


def user(request):
    token = request.cookies.get('catchat_session', '')
    with connect() as db:
        row = db.execute('SELECT nick FROM sessions WHERE token=? AND expires>?',
                         (hashlib.sha256(token.encode()).hexdigest(), time.time())).fetchone()
    if not row:
        raise HTTPException(401, 'Войдите в аккаунт')
    return row['nick']


@app.get('/api/config')
def config():
    return {'transport': MODE, 'online': transport.online, 'version': '1.0.0-web',
            'max_file': 600000, 'terms_version': '1.1'}


@app.get('/api/profile/{nick}')
def profile(nick: str):
    if not p.valid_nick(nick):
        raise HTTPException(400, 'Логин: 3–32 строчные латинские буквы или цифры')
    result = transport.profile(nick)
    if not result:
        raise HTTPException(404, 'Пользователь не найден')
    return result


@app.post('/api/register')
def register(body: dict):
    if not valid_profile(body) or not body.get('key_blob') or not body.get('auth'):
        raise HTTPException(400, 'Неверная подпись или формат профиля')
    nick = body['username']
    with locks:
        if transport.profile(nick):
            raise HTTPException(409, 'Этот @user уже занят')
        transport.publish(f'{TOPIC}/registry/{nick}', json.dumps(body, ensure_ascii=False).encode(), True)
        # Cache our confirmed publication without waiting for MQTT loopback.
        transport.save(f'{TOPIC}/registry/{nick}', json.dumps(body).encode())
    return {'ok': True}


@app.post('/api/auth/challenge')
def challenge(body: dict):
    nick = body.get('username', '')
    if not transport.profile(nick):
        raise HTTPException(404, 'Пользователь не найден')
    nonce = secrets.token_urlsafe(32)
    with locks:
        now = time.time()
        for key in list(challenges):
            if challenges[key][1] < now:
                del challenges[key]
        challenges[nonce] = (nick, now + 60)
    return {'challenge': nonce}


@app.post('/api/auth/verify')
def verify(body: dict, request: Request, response: Response):
    nonce = body.get('challenge', '')
    with locks:
        record = challenges.pop(nonce, None)
    if not record or record[1] < time.time():
        raise HTTPException(401, 'Запрос входа истёк')
    nick = record[0]
    profile = transport.profile(nick)
    if not p.verify_bytes(profile['sign_pub'], body.get('signature', ''), f'CatChat Web login|{nonce}'.encode()):
        raise HTTPException(401, 'Неверная подпись входа')
    token = secrets.token_urlsafe(48)
    with connect() as db:
        db.execute('DELETE FROM sessions WHERE expires < ?', (time.time(),))
        db.execute('INSERT INTO sessions VALUES (?,?,?)',
                   (hashlib.sha256(token.encode()).hexdigest(), nick, time.time() + 86400))
    secure = request.url.scheme == 'https' or os.getenv('CATCHAT_WEB_SECURE_COOKIE', '0') == '1'
    response.set_cookie('catchat_session', token, httponly=True, secure=secure, samesite='strict', max_age=86400)
    return {'username': nick}


@app.post('/api/logout')
def logout(request: Request, response: Response):
    token = request.cookies.get('catchat_session', '')
    with connect() as db:
        db.execute('DELETE FROM sessions WHERE token=?', (hashlib.sha256(token.encode()).hexdigest(),))
    response.delete_cookie('catchat_session')
    return {'ok': True}


@app.put('/api/profile')
def update_profile(body: dict, request: Request):
    nick = user(request)
    existing = transport.profile(nick)
    if not valid_profile(body) or body['username'] != nick or body['sign_pub'] != existing['sign_pub'] or body['enc_pub'] != existing['enc_pub']:
        raise HTTPException(400, 'Неверный профиль')
    if profile_clock(body) < profile_clock(existing):
        raise HTTPException(409, 'Уже существует более новый профиль')
    transport.publish(f'{TOPIC}/registry/{nick}', json.dumps(body, ensure_ascii=False).encode(), True)
    transport.save(f'{TOPIC}/registry/{nick}', json.dumps(body).encode())
    return {'ok': True}


class Packet(BaseModel):
    kind: str = Field(pattern='^(inbox|typing|stories|status)$')
    peer: str = Field(min_length=3, max_length=32)
    payload: str = Field(max_length=1_500_000)


@app.post('/api/publish')
def publish(body: Packet, request: Request):
    nick = user(request)
    if not p.valid_nick(body.peer):
        raise HTTPException(400, 'Неверный получатель')
    try:
        raw = base64.b64decode(body.payload, validate=True)
        if len(raw) > 1_000_000:
            raise ValueError('size')
        own = transport.profile(nick)
        if body.kind in ('inbox', 'typing'):
            env = json.loads(raw)
            if env.get('from') != nick or env.get('to') != body.peer:
                raise ValueError('sender')
            typ = env.get('type')
            if typ == 'ack':
                valid = body.kind == 'inbox' and env.get('status') in ('read', 'delivered') and p.verify_ack(env, own['sign_pub'])
            elif typ == 'typing':
                valid = body.kind == 'typing' and p.verify_typing(env, own['sign_pub'])
            else:
                valid = body.kind == 'inbox' and typ in ('text', 'image', 'video', 'file', 'gif', 'voice', 'edit', 'del', 'react', 'group', 'feature') and p.verify_bytes(own['sign_pub'], env['sig'], p._msg_sig_data(env))
            if not valid:
                raise ValueError('signature')
        elif body.kind == 'stories':
            if raw.startswith(b'{'):
                story, media = json.loads(raw), b''
            else:
                story, media = p.unpack_frame(raw)
            if body.peer != nick or story.get('author') != nick or len(story['text']) > 120:
                raise ValueError('story author')
            if story.get('kind') == 'text':
                valid = not media and p.verify_bytes(own['sign_pub'], story['sig'], p.story_sig_data(story))
            else:
                valid = (story.get('kind') in ('image', 'video') and 0 < len(media) <= 850000
                         and hashlib.sha256(media).hexdigest() == story.get('sha')
                         and p.verify_bytes(own['sign_pub'], story['sig'], p.story_sig_data_v2(story)))
            if not valid:
                raise ValueError('story signature')
        elif body.kind == 'status':
            status = json.loads(raw)
            if body.peer != nick or not isinstance(status.get('online'), bool):
                raise ValueError('status')
    except Exception:
        raise HTTPException(400, 'Неверная подпись или формат пакета')
    transport.publish(f'{TOPIC}/{body.kind}/{body.peer}', raw, body.kind in ('stories', 'status'))
    return {'ok': True}


@app.get('/api/events')
def events(request: Request, after: int = 0):
    nick = user(request)
    after = max(0, after)
    # Only the logged-in user's encrypted inbox is returned. Public presence and
    # stories are deliberately public, matching the original CatChat protocol.
    with connect() as db:
        rows = db.execute('''SELECT id,topic,body FROM events WHERE id>? AND
            (topic=? OR topic=? OR topic=? OR topic LIKE ? OR topic LIKE ?) ORDER BY id LIMIT 150''',
            (after, f'{TOPIC}/inbox/{nick}', f'{TOPIC}/typing/{nick}', f'{TOPIC}/registry/{nick}',
             f'{TOPIC}/stories/%', f'{TOPIC}/status/%')).fetchall()
    return {'events': [dict(r) for r in rows], 'online': transport.online}


@app.get('/api/retained')
def retained(request: Request):
    user(request)
    with connect() as db:
        rows = db.execute('SELECT topic,body FROM retained').fetchall()
    return [dict(r) for r in rows]


@app.get('/api/health')
def health():
    return {'ok': True, 'transport': MODE, 'online': transport.online}


@app.get('/')
def index():
    # A content-derived URL changes whenever the built assets change, even if a
    # browser or preview proxy still has the previous unversioned files cached.
    html = (ROOT / 'static' / 'index.html').read_text(encoding='utf-8')
    for asset in ('app.js', 'style.css'):
        version = hashlib.sha256((ROOT / 'static' / asset).read_bytes()).hexdigest()[:16]
        html = html.replace(f'/static/{asset}', f'/static/{asset}?v={version}')
    return HTMLResponse(html, headers={'Cache-Control': 'no-store'})


@app.get('/icon.png')
def icon():
    return FileResponse(ROOT.parent / 'icon.png')


app.mount('/static', StaticFiles(directory=ROOT / 'static'), name='static')
