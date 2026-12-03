import flet as ft
import base64
import hashlib
import hmac
import io
import json
import os
import queue
import re
import shutil
import ssl
import sqlite3
import struct
import threading
import time
import traceback
import urllib.parse
import urllib.request
import uuid
from datetime import datetime
from functools import lru_cache
from typing import Any

from PIL import Image, ImageOps
import paho.mqtt.client as mqtt

from cryptography.exceptions import InvalidSignature, InvalidTag
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ed25519, x25519
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

if not hasattr(ft, "app"):
    raise SystemExit(
        "CatChat рассчитан на Flet 0.28.3, а в этом окружении стоит другая версия.\n"
        'Выполни:  pip install "flet[all]==0.28.3"   и запусти снова.'
    )

try:
    import certifi
except ImportError:
    certifi = None
try:
    import flet_video as ftv
except Exception:
    ftv = None
APP_VERSION = "0.4.0"

#EMQX Cloud
MQTT_HOST = os.getenv("CATCHAT_MQTT_HOST", "eebdf7ae.ala.asia-southeast1.emqxsl.com")
MQTT_USE_TLS = os.getenv("CATCHAT_MQTT_TLS", "1") == "1"
MQTT_PORT = int(os.getenv("CATCHAT_MQTT_PORT", "8883" if MQTT_USE_TLS else "1883"))
MQTT_USERNAME = os.getenv("CATCHAT_MQTT_USER", "CatChat") or None
MQTT_PASSWORD = os.getenv("CATCHAT_MQTT_PASSWORD", "xXV-q4i-SRn-C6h") or None
MQTT_CA_CERTS = os.getenv("CATCHAT_MQTT_CA") or None
MQTT_KEEPALIVE = 30

TOPIC_ROOT = "catchat/v3"

PBKDF2_ITERATIONS = 200_000
MAX_FILE_BYTES = 600_000
STORY_MEDIA_MAX = 850_000
STORY_IMAGE_SIDE = 1080
STORY_LIFETIME = 24 * 60 * 60
TYPING_THROTTLE = 2.5
TYPING_TTL = 4.0
STORY_COLORS = ["#2B5278", "#6A1B9A", "#00695C", "#AD1457", "#EF6C00"]

# Статусы исходящих сообщений
ST_PENDING, ST_SENT, ST_DELIVERED, ST_READ = 0, 1, 2, 3


MSG_TYPES = ("text", "image", "file", "gif", "video")
IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".webp", ".bmp")
VIDEO_EXTS = (".mp4", ".mov", ".m4v", ".webm", ".mkv", ".3gp", ".avi")

GIPHY_API_KEY = os.getenv("CATCHAT_GIPHY_KEY", "ВАШ_КЛЮЧ_ИЗ_СКРИНШОТА")

COMPANY_NAME = "Tele-phone"
TERMS_VERSION = "1.1"
TERMS_DATE = "03.12.2026"
CONTACT_EMAIL = "carhigfikolol@gmail.com"
GOVERNING_LAW = ""


def build_terms_text():
    t = f"""ПОЛЬЗОВАТЕЛЬСКОЕ СОГЛАШЕНИЕ CatChat
Версия {TERMS_VERSION} от {TERMS_DATE}

1. Общие положения
Приложение CatChat (далее — «Сервис») принадлежит компании {COMPANY_NAME} (далее — «Компания»), которой принадлежат все права на Сервис, его название, логотип и программный код. Создавая аккаунт или входя в Сервис, вы подтверждаете, что прочитали это Соглашение и принимаете его условия. Если вы не согласны — не используйте Сервис.

2. Что такое Сервис
CatChat — мессенджер для обмена сообщениями, фотографиями, видео, GIF, файлами и короткими историями через MQTT-брокер. Сервис предоставляется «как есть». Компания не гарантирует бесперебойную работу и доставку каждого сообщения.

3. Возраст
Вы можете пользоваться Сервисом, если по законам вашей страны вправе принять такое соглашение. Если вы несовершеннолетний, используйте Сервис только с согласия родителей или законных представителей.

4. Аккаунт и пароль
@user (логин), ник (отображаемое имя) и пароль вы выбираете сами. Пароль нигде не хранится в открытом виде и не может быть восстановлен: если вы его забудете, доступ к аккаунту и ключам шифрования будет потерян. Вы отвечаете за сохранность пароля и за всё, что происходит под вашим аккаунтом.

5. Шифрование и какие данные обрабатываются
• Содержимое личных сообщений и вложений шифруется на устройствах (сквозное шифрование). У Компании нет ключей, и она не может его прочитать.
• Технические данные видны серверу (брокеру): @user отправителя и получателя, время и размер сообщений, статус «в сети» (если вы не скрыли его в настройках), факт отправки сигнала «печатает».
• Публичный профиль хранится на сервере и доступен всем, у кого есть доступ к брокеру: @user, ник, аватар, публичные ключи, версия принятого Соглашения, а также хеш пароля и блок ключей, защищённый вашим паролем. Выбирайте длинный уникальный пароль.
• Истории (текст, фото и видео) не шифруются: их может увидеть любой, кто подпишется на ваш топик, и они могут храниться на сервере дольше 24 часов.
• Переписка, вложения и ключи хранятся на вашем устройстве. Удаление чата или выход из аккаунта стирают их только на этом устройстве, но не у собеседника.
• Мы не продаём ваши данные и не используем их для рекламы.

6. Правила использования
Запрещено: распространять незаконный контент и материалы, нарушающие права других лиц; рассылать спам; выдавать себя за другого человека; распространять вредоносное ПО; пытаться взломать Сервис или нарушить его работу; использовать Сервис для травли и угроз. За содержимое своих сообщений отвечаете вы. При нарушении Компания вправе ограничить доступ к Сервису.

7. Права на содержимое
Содержимое, которое вы отправляете, остаётся вашим. Компания предоставляет вам неисключительную, непередаваемую лицензию на использование Сервиса в личных целях. Копировать, декомпилировать и распространять Сервис без разрешения {COMPANY_NAME} нельзя.

8. Ограничение ответственности
В пределах, допускаемых законом, Компания не отвечает за потерю данных, недоставку сообщений, действия других пользователей и перебои в работе интернета или сервера. Ответственность, которую закон исключить не позволяет, сохраняется.

9. Прекращение использования
Вы можете в любой момент выйти из аккаунта и удалить приложение. Компания вправе приостановить или прекратить доступ при нарушении Соглашения.

10. Изменения
Компания может изменять Соглашение. О новой версии вы узнаете в приложении и должны будете принять её, чтобы продолжить пользоваться Сервисом.
"""
    if GIPHY_API_KEY:
        t += ("\nПоиск GIF выполняется через сервис GIPHY: он получает ваш поисковый запрос и IP-адрес "
              "и действует по собственным правилам.\n")
    if GOVERNING_LAW:
        t += f"\n11. Применимое право\n{GOVERNING_LAW}\n"
    if CONTACT_EMAIL:
        t += f"\nСвязь с Компанией: {CONTACT_EMAIL}\n"
    t += f"\n© {COMPANY_NAME}"
    return t


TERMS_TEXT = build_terms_text()
HOME_DIR = os.path.expanduser("~")
STORAGE_DIR = os.getenv("FLET_APP_STORAGE_DATA") or HOME_DIR
try:
    os.makedirs(STORAGE_DIR, exist_ok=True)
except Exception:
    STORAGE_DIR = HOME_DIR

DB_PATH = os.path.join(STORAGE_DIR, "catchat_v3.db")
CACHE_REL = "cache"
CACHE_DIR = os.path.join(STORAGE_DIR, CACHE_REL)
os.makedirs(CACHE_DIR, exist_ok=True)

_downloads = os.path.join(HOME_DIR, "Downloads")
DOWNLOADS_DIR = _downloads if os.path.isdir(_downloads) else os.path.join(STORAGE_DIR, "downloads")


# =====================================================================
#  ТОПИКИ
# =====================================================================
def t_registry(nick): return f"{TOPIC_ROOT}/registry/{nick}"
def t_inbox(nick): return f"{TOPIC_ROOT}/inbox/{nick}"
def t_typing(nick): return f"{TOPIC_ROOT}/typing/{nick}"
def t_status(nick): return f"{TOPIC_ROOT}/status/{nick}"
def t_story(nick): return f"{TOPIC_ROOT}/stories/{nick}"

def b64e(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def b64d(text: str) -> bytes:
    return base64.b64decode(text)


def valid_nick(n):
    return isinstance(n, str) and 3 <= len(n) <= 32 and n.isascii() and n.isalnum() and n == n.lower()


_MSG_ID_RE = re.compile(r"[A-Za-z0-9]{8,64}")


def valid_msg_id(x):
    """id попадает в имя файла в кеше — пускаем только буквы и цифры (иначе контакт мог бы подсунуть '../')."""
    return isinstance(x, str) and _MSG_ID_RE.fullmatch(x) is not None


def safe_ext(name, default=""):
    ext = re.sub(r"[^a-z0-9]", "", os.path.splitext(name or "")[1].lower())[:5]
    return ("." + ext) if ext else default


def safe_filename(name):
    """Убираем пути вида ../../x — иначе чужой файл может записаться куда угодно."""
    name = os.path.basename((name or "").replace("\\", "/")).strip().strip(".")
    name = "".join(ch for ch in name if ord(ch) >= 32 and ch not in '<>:"|?*')
    return name or "file.bin"


def unique_path(directory, name):
    path = os.path.join(directory, name)
    base, ext = os.path.splitext(name)
    i = 1
    while os.path.exists(path):
        path = os.path.join(directory, f"{base} ({i}){ext}")
        i += 1
    return path


def canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def fmt_time(ts):
    try:
        return datetime.fromtimestamp(ts).strftime("%H:%M")
    except Exception:
        return ""


def msg_preview(m):
    t = m.get("type")
    if t == "image":
        return "📷 Фотография"
    if t == "gif":
        return "GIF"
    if t == "video":
        return "🎬 Видео"
    if t == "file":
        return f"📎 {m.get('filename') or 'Файл'}"
    return m.get("text") or ""

def compress_image_bytes(file_path, max_size=320, quality=75):
    try:
        with Image.open(file_path) as img:
            img = ImageOps.exif_transpose(img)  # фото с телефона иначе лежат боком
            if img.mode in ("RGBA", "LA", "P"):
                img = img.convert("RGBA")
                bg = Image.new("RGB", img.size, (255, 255, 255))
                bg.paste(img, mask=img.getchannel("A"))
                img = bg
            else:
                img = img.convert("RGB")
            img.thumbnail((max_size, max_size))
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=quality, optimize=True)
            return buf.getvalue()
    except Exception:
        traceback.print_exc()
        return None


def compress_story_image(file_path):
    """Фото для истории: до 1080 px, качество снижаем, пока не влезет в лимит."""
    for side, q in ((STORY_IMAGE_SIDE, 82), (STORY_IMAGE_SIDE, 70), (860, 65), (640, 60)):
        data = compress_image_bytes(file_path, max_size=side, quality=q)
        if data and len(data) <= STORY_MEDIA_MAX:
            return data
    return None


def abs_path(rel):
    return os.path.join(STORAGE_DIR, rel)


def cache_write(name, data: bytes):
    """Пишет файл в cache/ и возвращает ОТНОСИТЕЛЬНЫЙ путь (его и хранит SQLite)."""
    rel = f"{CACHE_REL}/{name}"
    with open(abs_path(rel), "wb") as f:
        f.write(data)
    return rel


@lru_cache(maxsize=64)
def _file_b64_cached(rel):
    with open(abs_path(rel), "rb") as f:  # исключение не кешируется — файл, которого ещё нет, не «залипнет» как None
        return b64e(f.read())


def file_b64(rel):
    """base64 файла из кеша для ft.Image (имена в кеше уникальны, поэтому кешировать безопасно)."""
    try:
        return _file_b64_cached(rel)
    except Exception:
        return None


def cache_remove(rel):
    if not rel:
        return
    try:
        p = abs_path(rel)
        if os.path.exists(p):
            os.remove(p)
    except Exception:
        pass
    _file_b64_cached.cache_clear()

def _priv_raw(key):
    return key.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
                             serialization.NoEncryption())


def _pub_raw(key):
    return key.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)


def pbkdf2(password, salt, iterations=PBKDF2_ITERATIONS, dklen=32):
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations, dklen)


def make_password_record(password):
    salt = os.urandom(16)
    return {"salt": b64e(salt), "iter": PBKDF2_ITERATIONS, "hash": b64e(pbkdf2(password, salt))}


def verify_password(password, rec):
    try:
        calc = pbkdf2(password, b64d(rec["salt"]), int(rec["iter"]))
        return hmac.compare_digest(calc, b64d(rec["hash"]))
    except Exception:
        return False


def generate_identity():
    """Две пары ключей: X25519 (шифрование) и Ed25519 (подпись). Всё в base64."""
    enc = x25519.X25519PrivateKey.generate()
    sig = ed25519.Ed25519PrivateKey.generate()
    return {
        "enc_priv": b64e(_priv_raw(enc)), "enc_pub": b64e(_pub_raw(enc.public_key())),
        "sign_priv": b64e(_priv_raw(sig)), "sign_pub": b64e(_pub_raw(sig.public_key())),
    }


def identity_from_private(enc_priv_raw: bytes, sign_priv_raw: bytes):
    enc = x25519.X25519PrivateKey.from_private_bytes(enc_priv_raw)
    sig = ed25519.Ed25519PrivateKey.from_private_bytes(sign_priv_raw)
    return {
        "enc_priv": b64e(enc_priv_raw), "enc_pub": b64e(_pub_raw(enc.public_key())),
        "sign_priv": b64e(sign_priv_raw), "sign_pub": b64e(_pub_raw(sig.public_key())),
    }


def wrap_identity(identity, password, username):
    """Приватные ключи, зашифрованные паролем: нужны, чтобы войти с другого устройства."""
    salt, nonce = os.urandom(16), os.urandom(12)
    key = pbkdf2(password, salt)
    plain = b64d(identity["enc_priv"]) + b64d(identity["sign_priv"])
    ct = AESGCM(key).encrypt(nonce, plain, username.encode("utf-8"))
    return {"salt": b64e(salt), "iter": PBKDF2_ITERATIONS, "nonce": b64e(nonce), "ct": b64e(ct)}


def unwrap_identity(blob, password, username):
    key = pbkdf2(password, b64d(blob["salt"]), int(blob["iter"]))
    plain = AESGCM(key).decrypt(b64d(blob["nonce"]), b64d(blob["ct"]), username.encode("utf-8"))
    return identity_from_private(plain[:32], plain[32:64])


def fingerprint(enc_pub_b64, sign_pub_b64):
    h = hashlib.sha256(b64d(enc_pub_b64) + b64d(sign_pub_b64)).hexdigest()[:32].upper()
    return " ".join(h[i:i + 4] for i in range(0, 32, 4))


def sign_bytes(identity, data: bytes) -> str:
    key = ed25519.Ed25519PrivateKey.from_private_bytes(b64d(identity["sign_priv"]))
    return b64e(key.sign(data))


def verify_bytes(sign_pub_b64, sig_b64, data: bytes) -> bool:
    try:
        ed25519.Ed25519PublicKey.from_public_bytes(b64d(sign_pub_b64)).verify(b64d(sig_b64), data)
        return True
    except (InvalidSignature, ValueError, KeyError, TypeError):
        return False

def sign_profile(profile, identity):
    body = {k: v for k, v in profile.items() if k not in ("sig", "_valid")}
    profile["sig"] = sign_bytes(identity, canonical(body))
    return profile


def verify_profile(profile):
    try:
        body = {k: v for k, v in profile.items() if k not in ("sig", "_valid")}
        return verify_bytes(profile["sign_pub"], profile["sig"], canonical(body))
    except Exception:
        return False

def _msg_aad(env):
    return "|".join([env["from"], env["to"], env["id"], env["type"], str(env["ts"])]).encode("utf-8")


def _msg_sig_data(env):
    return "|".join(["CC3M", env["from"], env["to"], env["id"], env["type"], str(env["ts"]),
                     env["eph"], env["nonce"], env["ct"]]).encode("utf-8")


def _derive_msg_key(shared, eph_pub: bytes, recipient_pub: bytes):
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=None,
                info=b"CatChat v3 msg" + eph_pub + recipient_pub).derive(shared)

def build_message_envelope(identity, my_nick, peer_nick, peer_enc_pub, msg_id, msg_type, plaintext, ts):
    env = {"v": 3, "id": msg_id, "from": my_nick, "to": peer_nick, "type": msg_type, "ts": int(ts)}
    recipient_pub = b64d(peer_enc_pub)
    eph = x25519.X25519PrivateKey.generate()
    eph_pub = _pub_raw(eph.public_key())
    shared = eph.exchange(x25519.X25519PublicKey.from_public_bytes(recipient_pub))
    key = _derive_msg_key(shared, eph_pub, recipient_pub)
    nonce = os.urandom(12)
    ct = AESGCM(key).encrypt(nonce, plaintext, _msg_aad(env))
    env["eph"], env["nonce"], env["ct"] = b64e(eph_pub), b64e(nonce), b64e(ct)
    env["sig"] = sign_bytes(identity, _msg_sig_data(env))
    return env

def open_message_envelope(identity, env, sender_sign_pub):
    """Проверяет подпись отправителя и расшифровывает. Бросает исключение, если что-то не так."""
    if not verify_bytes(sender_sign_pub, env["sig"], _msg_sig_data(env)):
        raise InvalidSignature("bad message signature")
    my_pub = b64d(identity["enc_pub"])
    eph_pub = b64d(env["eph"])
    priv = x25519.X25519PrivateKey.from_private_bytes(b64d(identity["enc_priv"]))
    shared = priv.exchange(x25519.X25519PublicKey.from_public_bytes(eph_pub))
    key = _derive_msg_key(shared, eph_pub, my_pub)
    return AESGCM(key).decrypt(b64d(env["nonce"]), b64d(env["ct"]), _msg_aad(env))

def build_ack(identity, me, peer, ref_id, status):
    ack = {"v": 3, "type": "ack", "from": me, "to": peer, "ref": ref_id, "status": status, "ts": int(time.time())}
    ack["sig"] = sign_bytes(identity, "|".join(["CC3A", me, peer, ref_id, status, str(ack["ts"])]).encode())
    return ack

def verify_ack(env, sign_pub):
    data = "|".join(["CC3A", env["from"], env["to"], env["ref"], env["status"], str(env["ts"])]).encode()
    return verify_bytes(sign_pub, env["sig"], data)


def build_typing(identity, me, peer):
    pkt = {"v": 3, "type": "typing", "from": me, "to": peer, "ts": int(time.time())}
    pkt["sig"] = sign_bytes(identity, "|".join(["CC3T", me, peer, str(pkt["ts"])]).encode())
    return pkt


def verify_typing(env, sign_pub):
    data = "|".join(["CC3T", env["from"], env["to"], str(env["ts"])]).encode()
    return verify_bytes(sign_pub, env["sig"], data)


def story_sig_data(story):
    return "|".join(["CC3S", story["author"], story["text"], story["color"], str(story["ts"])]).encode("utf-8")


def story_sig_data_v2(story):
    """Подпись фото/видео-истории: покрывает вид, подпись к ней и sha256 самого файла."""
    return "|".join(["CC3S2", story["author"], story["kind"], str(story.get("text", "")), str(story.get("color", "")),
                     str(story["ts"]), story["sha"]]).encode("utf-8")


def pack_frame(meta: dict, data: bytes = b"") -> bytes:
    m = json.dumps(meta, ensure_ascii=False).encode("utf-8")
    return struct.pack(">I", len(m)) + m + data


def unpack_frame(blob: bytes):
    (n,) = struct.unpack(">I", blob[:4])
    return json.loads(blob[4:4 + n].decode("utf-8")), blob[4 + n:]


# =====================================================================
#  SQLITE
# =====================================================================
SCHEMA = """
CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS chats (peer TEXT PRIMARY KEY, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS contacts (
    nick TEXT PRIMARY KEY, name TEXT, enc_pub TEXT NOT NULL, sign_pub TEXT NOT NULL,
    avatar_path TEXT, updated REAL
);
CREATE TABLE IF NOT EXISTS messages (
    id TEXT PRIMARY KEY, peer TEXT NOT NULL, sender TEXT NOT NULL, type TEXT NOT NULL,
    text TEXT, file_path TEXT, filename TEXT, ts REAL NOT NULL,
    status INTEGER NOT NULL DEFAULT 0, is_read INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_messages_peer_ts ON messages(peer, ts);
CREATE TABLE IF NOT EXISTS stories (
    author TEXT PRIMARY KEY, text TEXT NOT NULL, color TEXT, time TEXT, ts REAL NOT NULL,
    kind TEXT DEFAULT 'text', media_path TEXT
);
CREATE TABLE IF NOT EXISTS gifs (path TEXT PRIMARY KEY, ts REAL NOT NULL);
"""


class Store:
    def __init__(self, path):
        self.lock = threading.RLock()
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        with self.lock:
            self.db.execute("PRAGMA journal_mode=WAL")
            self.db.executescript(SCHEMA)
            cols = {r["name"] for r in self.db.execute("PRAGMA table_info(stories)").fetchall()}
            for col, ddl in (("kind", "TEXT DEFAULT 'text'"), ("media_path", "TEXT")):  # миграция старой БД
                if col not in cols:
                    self.db.execute(f"ALTER TABLE stories ADD COLUMN {col} {ddl}")
            self.db.commit()

    def run(self, sql, args=()):
        with self.lock:
            cur = self.db.execute(sql, args)
            self.db.commit()
            return cur

    def all(self, sql, args=()):
        with self.lock:
            return [dict(r) for r in self.db.execute(sql, args).fetchall()]

    def one(self, sql, args=()):
        rows = self.all(sql, args)
        return rows[0] if rows else None

    # --- kv
    def kv_get(self, key, default=None):
        row = self.one("SELECT value FROM kv WHERE key=?", (key,))
        return json.loads(row["value"]) if row else default

    def kv_set(self, key, value):
        self.run("INSERT OR REPLACE INTO kv(key, value) VALUES (?, ?)", (key, json.dumps(value, ensure_ascii=False)))

    # --- chats / contacts
    def ensure_chat(self, peer):
        return self.run("INSERT OR IGNORE INTO chats(peer, created) VALUES (?, ?)", (peer, time.time())).rowcount > 0

    def chat_peers(self):
        return [r["peer"] for r in self.all("SELECT peer FROM chats")]

    def get_contact(self, nick):
        return self.one("SELECT * FROM contacts WHERE nick=?", (nick,))

    def contacts(self):
        return self.all("SELECT * FROM contacts")

    def save_contact(self, nick, name, enc_pub, sign_pub, avatar_path):
        self.run("INSERT OR REPLACE INTO contacts(nick, name, enc_pub, sign_pub, avatar_path, updated) "
                 "VALUES (?, ?, ?, ?, ?, ?)", (nick, name, enc_pub, sign_pub, avatar_path, time.time()))

    # --- messages
    def add_message(self, m):
        cur = self.run(
            "INSERT OR IGNORE INTO messages(id, peer, sender, type, text, file_path, filename, ts, status, is_read) "
            "VALUES (:id, :peer, :sender, :type, :text, :file_path, :filename, :ts, :status, :is_read)", m)
        return cur.rowcount > 0

    def has_message(self, msg_id):
        return self.one("SELECT 1 AS x FROM messages WHERE id=?", (msg_id,)) is not None

    def delete_message(self, msg_id):
        self.run("DELETE FROM messages WHERE id=?", (msg_id,))

    def messages(self, peer, limit=300):
        return self.all("SELECT * FROM (SELECT * FROM messages WHERE peer=? ORDER BY ts DESC LIMIT ?) ORDER BY ts",
                        (peer, limit))

    def last_message(self, peer):
        return self.one("SELECT * FROM messages WHERE peer=? ORDER BY ts DESC LIMIT 1", (peer,))

    def raise_status(self, msg_id, status, sender=None):
        sql, args = "UPDATE messages SET status=? WHERE id=? AND status<?", [status, msg_id, status]
        if sender:
            sql += " AND sender=?"
            args.append(sender)
        return self.run(sql, args).rowcount > 0

    def unread_counts(self, me):
        rows = self.all("SELECT peer, COUNT(*) AS n FROM messages WHERE is_read=0 AND sender<>? GROUP BY peer", (me,))
        return {r["peer"]: r["n"] for r in rows}

    def unread_incoming(self, peer, me):
        return self.all("SELECT id FROM messages WHERE peer=? AND is_read=0 AND sender<>?", (peer, me))

    def mark_read(self, ids):
        for i in ids:
            self.run("UPDATE messages SET is_read=1 WHERE id=?", (i,))

    def peer_files(self, peer):
        rows = self.all("SELECT file_path FROM messages WHERE peer=? AND file_path IS NOT NULL "
                        "AND file_path NOT IN (SELECT path FROM gifs)", (peer,))
        return [r["file_path"] for r in rows]

    def clear_history(self, peer):
        self.run("DELETE FROM messages WHERE peer=?", (peer,))

    def delete_chat(self, peer):
        self.run("DELETE FROM messages WHERE peer=?", (peer,))
        self.run("DELETE FROM chats WHERE peer=?", (peer,))
        self.run("DELETE FROM contacts WHERE nick=?", (peer,))

    # --- stories
    def save_story(self, s):
        self.run("INSERT OR REPLACE INTO stories(author, text, color, time, ts, kind, media_path) "
                 "VALUES (?, ?, ?, ?, ?, ?, ?)",
                 (s["author"], s.get("text") or "", s.get("color"), s.get("time"), s["ts"],
                  s.get("kind") or "text", s.get("media_path")))

    def get_story(self, author):
        return self.one("SELECT * FROM stories WHERE author=?", (author,))

    def expired_stories(self):
        return self.all("SELECT * FROM stories WHERE ts<=?", (time.time() - STORY_LIFETIME,))

    # --- сохранённые GIF («Мои GIF»)
    def add_gif(self, path):
        self.run("INSERT OR REPLACE INTO gifs(path, ts) VALUES (?, ?)", (path, time.time()))

    def gifs(self):
        return [r["path"] for r in self.all("SELECT path FROM gifs ORDER BY ts DESC")]

    def remove_gif(self, path):
        self.run("DELETE FROM gifs WHERE path=?", (path,))

    def delete_story(self, author):
        self.run("DELETE FROM stories WHERE author=?", (author,))

    def fresh_stories(self):
        return self.all("SELECT * FROM stories WHERE ts>? ORDER BY ts DESC", (time.time() - STORY_LIFETIME,))

    def wipe(self):
        for t in ("kv", "chats", "contacts", "messages", "stories", "gifs"):
            self.run(f"DELETE FROM {t}")


store = Store(DB_PATH)


# =====================================================================
#  MQTT: клиенты и реестр ников (всё блокирующее — вызывать только из фоновых потоков!)
# =====================================================================
def new_client(client_id="", persistent=False):
    c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id, clean_session=not persistent)
    if MQTT_USERNAME:
        c.username_pw_set(MQTT_USERNAME, MQTT_PASSWORD)
    if MQTT_USE_TLS:
        ca = MQTT_CA_CERTS or (certifi.where() if certifi else None)
        c.tls_set(ca_certs=ca)
    return c


def fetch_profiles(nicks, timeout=8.0, quiet=1.2):
    """{ник: профиль | None} либо "ERROR". Профиль помечается _valid=True, если подпись верна.
    Ждём, пока придут все retained-профили; если новых нет `quiet` секунд — считаем, что остальных не существует."""
    nicks = list(dict.fromkeys(nicks))
    if not nicks:
        return {}
    topics = {t_registry(n): n for n in nicks}
    found = {n: None for n in nicks}
    subscribed = threading.Event()
    all_found = threading.Event()
    last = {"t": time.time()}

    def on_connect(c, u, f, rc, p=None):
        c.subscribe([(t, 1) for t in topics])

    def on_subscribe(c, u, mid, rc_list, p=None):
        last["t"] = time.time()
        subscribed.set()

    def on_message(c, u, msg):
        nick = topics.get(msg.topic)
        if not nick or not msg.payload:
            return
        try:
            prof = json.loads(msg.payload.decode("utf-8"))
            if not isinstance(prof, dict):
                raise ValueError("not a dict")
            prof["_valid"] = bool(verify_profile(prof) and prof.get("username") == nick)
        except Exception:
            prof = {"username": nick, "_valid": False}
        found[nick] = prof
        last["t"] = time.time()
        if all(v is not None for v in found.values()):
            all_found.set()

    c = new_client()
    try:
        c.on_connect, c.on_subscribe, c.on_message = on_connect, on_subscribe, on_message
        c.connect(MQTT_HOST, MQTT_PORT, 10)
        c.loop_start()
        if not subscribed.wait(timeout):
            return "ERROR"
        deadline = time.time() + timeout
        while time.time() < deadline:
            if all_found.wait(0.1):
                break
            if time.time() - last["t"] > quiet:
                break
        return found
    except Exception:
        traceback.print_exc()
        return "ERROR"
    finally:
        try:
            c.loop_stop()
            c.disconnect()
        except Exception:
            pass


def claim_profile(profile):
    """Публикует подписанный профиль в реестр. True — если брокер подтвердил приём."""
    c = new_client()
    try:
        body = {k: v for k, v in profile.items() if k != "_valid"}
        c.connect(MQTT_HOST, MQTT_PORT, 10)
        c.loop_start()
        info = c.publish(t_registry(profile["username"]), json.dumps(body, ensure_ascii=False).encode("utf-8"),
                         qos=1, retain=True)
        info.wait_for_publish(6)
        return info.is_published()
    except Exception:
        traceback.print_exc()
        return False
    finally:
        try:
            c.loop_stop()
            c.disconnect()
        except Exception:
            pass


# =====================================================================
#  ЭМОДЗИ И GIF
# =====================================================================
EMOJI_CATS = [
    ("😀", "😀 😃 😄 😁 😆 😅 😂 🤣 😊 😇 🙂 🙃 😉 😌 😍 🥰 😘 😗 😙 😚 😋 😛 😝 😜 🤪 🤨 🧐 🤓 😎 🥳 😏 😒 😞 😔 😟 😕 🙁 😣 😖 😫 😩 🥺 😢 😭 😤 😠 😡 🤬 🤯 😳 🥵 🥶 😱 😨 😰 😥 😓 🤗 🤔 🤭 🤫 🤥 😶 😐 😑 😬 🙄 😯 😦 😧 😮 😲 🥱 😴 🤤 😪 😵 🤐 🥴 🤢 🤮 🤧 😷 🤒 🤕 🤑 🤠 😈 👿 👻 💀 👽 🤖 💩".split()),
    ("👍", "👍 👎 👌 ✌️ 🤞 🤟 🤘 🤙 👈 👉 👆 👇 ☝️ ✋ 🤚 🖐 🖖 👋 🤝 🙏 💪 👏 🙌 👐 🤲 ✍️ 💅 🙈 🙉 🙊 👀 👁 👅 👄 🧠 👶 👦 👧 👨 👩 🧑 👴 👵".split()),
    ("🐱", "🐶 🐱 🐭 🐹 🐰 🦊 🐻 🐼 🐨 🐯 🦁 🐮 🐷 🐸 🐵 🐔 🐧 🐦 🐤 🦆 🦅 🦉 🦇 🐺 🐗 🐴 🦄 🐝 🐛 🦋 🐌 🐞 🐜 🐢 🐍 🦎 🐙 🦑 🦀 🐠 🐟 🐬 🐳 🐋 🦈 🐊 🐘 🦒 🦓 🐕 🐈 🌵 🌲 🌴 🌸 🌹 🌻 🍀 🍁".split()),
    ("🍕", "🍏 🍎 🍐 🍊 🍋 🍌 🍉 🍇 🍓 🍒 🍑 🥭 🍍 🥥 🥝 🍅 🥑 🥦 🥕 🌽 🌶 🥔 🍞 🧀 🥚 🍳 🥞 🥓 🥩 🍗 🍖 🌭 🍔 🍟 🍕 🌮 🌯 🍜 🍝 🍣 🍤 🍦 🍩 🍪 🎂 🍰 🍫 🍬 🍭 ☕ 🍵 🍺 🍷 🥂 🍹".split()),
    ("⚽", "⚽ 🏀 🏈 ⚾ 🎾 🏐 🏉 🎱 🏓 🏸 🥊 🎯 🎮 🎲 🎸 🎹 🎤 🎧 🎬 🎨 📱 💻 📷 🎁 🎉 🎊 🔥 ✨ 🌟 💡 📚 ✏️ 📌 🔒 🔑 💰 ⏰ 🚀 ✈️ 🚗 🚕 🚌 🚲 🏠 🌍 🌈 ☀️ 🌙 ⭐ ⚡ ❄️ 🌧".split()),
    ("❤️", "❤️ 🧡 💛 💚 💙 💜 🖤 🤍 🤎 💔 ❣️ 💕 💞 💓 💗 💖 💘 💝 💯 ✅ ❌ ⭕ ❗ ❓ ‼️ ⚠️ ♻️ ➕ ➖ ✔️ ☑️ 🔴 🟠 🟡 🟢 🔵 🟣 ⚫ ⚪".split()),
]


def _ssl_ctx():
    try:
        return ssl.create_default_context(cafile=certifi.where() if certifi else None)
    except Exception:
        return None


def _http_get(url, limit=None, timeout=10):
    req = urllib.request.Request(url, headers={"User-Agent": f"CatChat/{APP_VERSION}"})
    with urllib.request.urlopen(req, timeout=timeout, context=_ssl_ctx()) as r:
        return r.read(limit + 1) if limit else r.read()


def giphy_search(query, limit=18):
    """Блокирующий вызов (только из фонового потока). [{preview, url}] — url уже подобран под лимит размера."""
    params = {"api_key": GIPHY_API_KEY, "limit": limit, "rating": "pg-13", "lang": "ru"}
    if query:
        params["q"] = query
    url = ("https://api.giphy.com/v1/gifs/" + ("search" if query else "trending") + "?" +
           urllib.parse.urlencode(params))
    data = json.loads(_http_get(url).decode("utf-8"))
    out = []
    for item in data.get("data", []):
        im = item.get("images") or {}
        prev = (im.get("fixed_width_small_still") or im.get("fixed_width_still") or {}).get("url")
        send = None
        for key in ("fixed_width", "fixed_height", "fixed_width_small", "fixed_height_small"):
            r = im.get(key) or {}
            try:
                size = int(r.get("size") or 0)
            except (TypeError, ValueError):
                size = 0
            if r.get("url") and 0 < size <= MAX_FILE_BYTES:
                send = r["url"]
                break
        if prev and send:
            out.append({"preview": prev, "url": send})
    return out


def giphy_download(url):
    try:
        host = urllib.parse.urlparse(url).hostname or ""
        if not host.endswith("giphy.com"):
            return None
        data = _http_get(url, limit=MAX_FILE_BYTES)
    except Exception:
        traceback.print_exc()
        return None
    return data if data.startswith(b"GIF8") and len(data) <= MAX_FILE_BYTES else None


# =====================================================================
#  ПРИЛОЖЕНИЕ
# =====================================================================
def main(page: ft.Page):
    page.title = "CatChat"
    page.theme_mode = ft.ThemeMode.DARK
    page.bgcolor = "#0E1621"
    page.padding = 0
    try:
        page.window.width = 420
        page.window.height = 750
    except Exception:
        pass
    page.update()
    print("[catchat] окно создано, строю интерфейс…")

    state: dict[str, Any] = {
        "user": store.kv_get("user"),
        "identity": store.kv_get("identity"),
        "screen": "auth",          # auth | chats | chat | settings
        "active_peer": None,
        "client": None,
        "queue": None,
        "net": "offline",          # online | connecting | offline
        "auth_mode": "register",
        "peer_online": {},
        "key_alerts": set(),
    }
    if not (state["user"] and state["identity"]):
        state["user"] = state["identity"] = None

    ui: dict[str, Any] = {"net_dot": None, "net_label": None}
    chat_view: dict[str, Any] = {"list": None, "peer": None, "ticks": {}, "status": None,
                                 "avatar_box": None, "name_lbl": None}
    typing_until = {}
    typing_sent = {}  # ник -> время последней отправки (раньше был один счётчик на всех собеседников)
    mid_lock = threading.Lock()
    mid_map, mid_done = {}, set()

    # Экраны перерисовываются и из UI, и из фоновых потоков (входящие, истории, профили).
    # Без блокировки два render_* могли склеиться и задвоить интерфейс.
    render_lock = threading.RLock()

    def locked(fn):
        def wrapper(*a, **kw):
            with render_lock:
                return fn(*a, **kw)
        wrapper.__name__ = fn.__name__
        return wrapper

    def refresh_chats_list():
        """Для фоновых потоков: перерисовывает список ТОЛЬКО если пользователь сейчас на нём
        (раньше проверка и отрисовка шли раздельно — можно было выбросить человека из открытого чата)."""
        with render_lock:
            if state["screen"] == "chats":
                render_chats_list()

    # ------------------------------------------------------------ общие помощники

    def safe_update():
        try:
            page.update()
        except Exception:
            pass

    def show_notify(text):
        try:
            page.open(ft.SnackBar(ft.Text(text, color="white"), bgcolor="#2B5278"))
        except Exception:
            traceback.print_exc()

    dialogs = []  # стек открытых диалогов: во Flet 0.28 закрывать нужно конкретный объект

    def forget_dialog(dlg):
        # диалог можно закрыть тапом мимо — тогда его надо убрать из стека, иначе «Закрыть» в следующем диалоге
        # закроет «призрака», а настоящий останется на экране
        if dlg in dialogs:
            dialogs.remove(dlg)

    def open_dialog(dlg):
        dlg.on_dismiss = lambda e, d=dlg: forget_dialog(d)
        dialogs.append(dlg)
        page.open(dlg)

    def close_dialog():
        if dialogs:
            page.close(dialogs.pop())

    def me():
        return state["user"]["username"]

    def display_name(nick):
        """Ник (отображаемое имя). @user показываем только там, где он нужен (профиль, поиск)."""
        u = state["user"]
        if u and nick == u["username"]:
            return u.get("name") or nick
        c = store.get_contact(nick)
        return (c.get("name") if c else None) or nick

    def avatar_path_of(nick):
        u = state["user"]
        if u and nick == u["username"]:
            return u.get("avatar_path")
        c = store.get_contact(nick)
        return c["avatar_path"] if c else None

    def save_user():
        store.kv_set("user", state["user"])

    def b64_image(b64, width=None, height=None, fit=None, radius=None):
        return ft.Image(src_base64=b64, width=width, height=height, fit=fit or ft.ImageFit.CONTAIN, border_radius=radius)

    def make_avatar_widget(nick, rel_path=None, radius=24):
        b64 = file_b64(rel_path) if rel_path else None
        if b64:
            d = radius * 2
            return ft.Container(
                content=b64_image(b64, width=d, height=d, fit=ft.ImageFit.COVER),
                width=d, height=d, border_radius=radius, clip_behavior=ft.ClipBehavior.ANTI_ALIAS)
        return ft.CircleAvatar(content=ft.Text((display_name(nick)[:1] or "?").upper()), bgcolor="#2B5278", color="white",
                               radius=radius)

    def confirm(title, text, on_yes):
        def yes(e):
            close_dialog()
            on_yes()
        open_dialog(ft.AlertDialog(
            title=ft.Text(title), content=ft.Text(text),
            actions=[ft.TextButton("Отмена", on_click=lambda e: close_dialog()),
                     ft.ElevatedButton("Да", on_click=yes, bgcolor="#C62828", color="white")]))

    # ------------------------------------------------------------ контакты (TOFU: ключи запоминаются при первом контакте)

    def store_contact_avatar(nick, avatar_b64, old_path):
        if not avatar_b64:
            return old_path
        try:
            data = b64d(avatar_b64)
            rel = f"{CACHE_REL}/avatar_{nick}_{hashlib.sha1(data).hexdigest()[:8]}.jpg"
            if not os.path.exists(abs_path(rel)):
                cache_write(os.path.basename(rel), data)
            if old_path and old_path != rel:
                cache_remove(old_path)
            return rel
        except Exception:
            return old_path

    def pin_contact(profile):
        """new / same / changed. При смене ключей старые остаются закреплёнными, а пользователь получает предупреждение."""
        nick = profile["username"]
        old = store.get_contact(nick)
        name = profile.get("name") or nick
        if old is None:
            avatar = store_contact_avatar(nick, profile.get("avatar_b64"), None)
            store.save_contact(nick, name, profile["enc_pub"], profile["sign_pub"], avatar)
            return "new"
        if old["enc_pub"] != profile["enc_pub"] or old["sign_pub"] != profile["sign_pub"]:
            state["key_alerts"].add(nick)
            return "changed"
        avatar = store_contact_avatar(nick, profile.get("avatar_b64"), old["avatar_path"])
        store.save_contact(nick, name, old["enc_pub"], old["sign_pub"], avatar)
        return "same"

    def get_peer_keys(nick):
        c = store.get_contact(nick)
        if c:
            return c
        res = fetch_profiles([nick])
        if res == "ERROR":
            return "ERROR"  # сеть, а не «нет такого пользователя» — handle_inbox повторит позже
        p = res.get(nick)
        if not p or not p.get("_valid"):
            return None
        pin_contact(p)
        return store.get_contact(nick)

    def refresh_contacts():
        nicks = [c["nick"] for c in store.contacts()]
        res = fetch_profiles(nicks)
        if res == "ERROR":
            return
        for nick, p in res.items():
            if p and p.get("_valid") and pin_contact(p) == "changed":
                show_notify(f"⚠ У {display_name(nick)} изменился ключ шифрования! Сверь отпечатки.")
        refresh_chats_list()
        if state["screen"] == "chat" and state["active_peer"]:
            update_peer_ui(state["active_peer"])

    # ------------------------------------------------------------ индикатор сети и статусы

    def update_net_indicator():
        if ui["net_dot"] is None or state["screen"] != "chats":
            return
        net = str(state["net"])
        ui["net_dot"].color = {"online": "#4CAF50", "connecting": "#FFA726"}.get(net, "#EF5350")
        ui["net_label"].value = {"online": "онлайн", "connecting": "переподключение…"}.get(net, "нет сети")
        safe_update()

    def refresh_chat_status():
        lbl = chat_view["status"]
        peer = chat_view["peer"]
        if lbl is None or state["screen"] != "chat" or not peer:
            return
        if typing_until.get(peer, 0) > time.time():
            lbl.value, lbl.color = "печатает...", "#64B5F6"
        elif state["peer_online"].get(peer):
            lbl.value, lbl.color = "в сети", "#4CAF50"
        else:
            lbl.value, lbl.color = "не в сети", "#8E9BA8"
        safe_update()

    TICKS = {
        ST_PENDING: (ft.Icons.SCHEDULE, "#8E9BA8"),
        ST_SENT: (ft.Icons.DONE, "#8E9BA8"),
        ST_DELIVERED: (ft.Icons.DONE_ALL, "#8E9BA8"),
        ST_READ: (ft.Icons.DONE_ALL, "#64B5F6"),
    }

    def update_tick(msg_id, status):
        icon = chat_view["ticks"].get(msg_id)
        if icon is not None:
            icon.name, icon.color = TICKS.get(status, TICKS[ST_SENT])
            safe_update()

    # ------------------------------------------------------------ отправка пакетов

    def publish_raw(topic, payload, retain=False, qos=1):
        client = state["client"]
        if not client:
            return None
        try:
            info = client.publish(topic, payload, qos=qos, retain=retain)
            return info if info.rc == mqtt.MQTT_ERR_SUCCESS else None
        except Exception:
            traceback.print_exc()
            return None

    def mark_sent(msg_id):
        if store.raise_status(msg_id, ST_SENT, me()):
            update_tick(msg_id, ST_SENT)

    def track_publish(info, msg_id):
        with mid_lock:
            if info.mid in mid_done:
                mid_done.discard(info.mid)
                done = True
            else:
                mid_map[info.mid] = msg_id
                done = False
        if done:
            mark_sent(msg_id)

    def send_ack(peer, ref_id, status):
        publish_raw(t_inbox(peer), json.dumps(build_ack(state["identity"], me(), peer, ref_id, status)).encode())

    def send_typing(peer):
        now = time.time()
        if now - typing_sent.get(peer, 0.0) < TYPING_THROTTLE:
            return
        typing_sent[peer] = now
        publish_raw(t_typing(peer), json.dumps(build_typing(state["identity"], me(), peer)).encode(), qos=0)

    def publish_status(online):
        u = state["user"]
        if not u:
            return None
        if online and u.get("hide_online"):
            online = False  # приватность: «в сети» не показываем никому
        return publish_raw(t_status(me()), json.dumps({"online": bool(online), "ts": int(time.time())}).encode(),
                           retain=True)

    def subscribe_peer(nick):
        client = state["client"]
        if client and state["net"] == "online":
            try:
                client.subscribe([(t_status(nick), 1), (t_story(nick), 0), (t_registry(nick), 1)])
            except Exception:
                traceback.print_exc()

    def unsubscribe_peer(nick):
        client = state["client"]
        if client:
            try:
                client.unsubscribe([t_status(nick), t_story(nick), t_registry(nick)])
            except Exception:
                pass
        state["peer_online"].pop(nick, None)

    # ------------------------------------------------------------ MQTT-клиент приложения

    def start_mqtt():
        if state["client"] or not state["user"]:
            return
        my_nick = me()
        q = queue.Queue()
        state["queue"] = q
        threading.Thread(target=worker_loop, args=(q,), daemon=True).start()

        def on_connect(client, userdata, flags, reason_code, properties=None):
            if getattr(reason_code, "is_failure", False):
                state["net"] = "offline"
                update_net_indicator()
                return
            state["net"] = "online"
            topics = [(t_inbox(my_nick), 1), (t_typing(my_nick), 0), (t_story(my_nick), 0)]
            for peer in set(store.chat_peers()) | {c["nick"] for c in store.contacts()}:
                topics += [(t_status(peer), 1), (t_story(peer), 0), (t_registry(peer), 1)]  # registry: аватар/ник приходят сами
            client.subscribe(topics)
            publish_status(True)
            update_net_indicator()

        def on_disconnect(client, userdata, disconnect_flags=None, reason_code=None, properties=None):
            if state["client"] is client:
                state["net"] = "connecting"  # paho переподключается сам
                update_net_indicator()

        def on_publish(client, userdata, mid, reason_code=None, properties=None):
            with mid_lock:
                msg_id = mid_map.pop(mid, None)
                if msg_id is None:
                    if len(mid_done) > 500:
                        mid_done.clear()
                    mid_done.add(mid)
                    return
            mark_sent(msg_id)

        def on_message(client, userdata, msg):
            topic = msg.topic
            nick = topic.rsplit("/", 1)[-1]
            if topic == t_inbox(my_nick):
                q.put(("inbox", msg.payload, 0))
            elif topic == t_typing(my_nick):
                q.put(("typing", msg.payload))
            elif topic.startswith(f"{TOPIC_ROOT}/status/"):
                q.put(("status", nick, msg.payload))
            elif topic.startswith(f"{TOPIC_ROOT}/stories/"):
                q.put(("story", nick, msg.payload))
            elif topic.startswith(f"{TOPIC_ROOT}/registry/"):
                q.put(("profile", nick, msg.payload))

        client = new_client(f"catchat_v3_{my_nick}", persistent=True)
        # LWT: если приложение умрёт без «до свидания», брокер сам объявит нас офлайн
        client.will_set(t_status(my_nick), json.dumps({"online": False, "ts": int(time.time())}), qos=1, retain=True)
        client.reconnect_delay_set(1, 30)
        client.on_connect, client.on_disconnect = on_connect, on_disconnect
        client.on_message, client.on_publish = on_message, on_publish
        state["net"] = "connecting"
        state["client"] = client
        client.connect_async(MQTT_HOST, MQTT_PORT, MQTT_KEEPALIVE)  # не падает, если сети нет прямо сейчас
        client.loop_start()

    def stop_mqtt():
        client, q = state["client"], state["queue"]
        if client:
            try:
                info = publish_status(False)
                if info:
                    info.wait_for_publish(2)
            except Exception:
                pass
        state["client"] = None
        state["queue"] = None
        state["net"] = "offline"
        if q:
            q.put(None)
        if client:
            try:
                client.loop_stop()
                client.disconnect()
            except Exception:
                pass

    # ------------------------------------------------------------ обработка входящих (фоновый поток)

    def worker_loop(q):
        while True:
            item = q.get()
            if item is None:
                break
            try:
                kind = item[0]
                if kind == "inbox":
                    handle_inbox(item[1], item[2] if len(item) > 2 else 0)
                elif kind == "typing":
                    handle_typing(item[1])
                elif kind == "status":
                    handle_status(item[1], item[2])
                elif kind == "story":
                    handle_story(item[1], item[2])
                elif kind == "profile":
                    handle_profile(item[1], item[2])
            except Exception:
                traceback.print_exc()

    def handle_status(nick, payload):
        if not payload or not store.get_contact(nick):
            return
        try:
            state["peer_online"][nick] = bool(json.loads(payload.decode("utf-8")).get("online"))
        except Exception:
            return
        refresh_chat_status()

    def handle_typing(payload):
        env = json.loads(payload.decode("utf-8"))
        sender = env.get("from")
        if env.get("to") != me() or not valid_nick(sender):
            return
        contact = store.get_contact(sender)
        if not contact or not verify_typing(env, contact["sign_pub"]):
            return
        if abs(time.time() - int(env["ts"])) > 30:
            return
        typing_until[sender] = time.time() + TYPING_TTL
        refresh_chat_status()
        threading.Timer(TYPING_TTL + 0.3, refresh_chat_status).start()

    def update_peer_ui(nick):
        """Подтягивает свежие аватар/ник собеседника в открытом экране."""
        if state["screen"] == "chats":
            refresh_chats_list()
        elif state["screen"] == "chat" and state["active_peer"] == nick:
            c = store.get_contact(nick)
            if c and chat_view.get("avatar_box") is not None:
                chat_view["avatar_box"].content = make_avatar_widget(nick, c["avatar_path"], radius=20)
            if chat_view.get("name_lbl") is not None:
                chat_view["name_lbl"].value = display_name(nick)
            safe_update()

    def handle_profile(nick, payload):
        """Живое обновление профиля контакта из реестра (retained-сообщение приходит и при подписке)."""
        if not payload or not valid_nick(nick) or nick == me() or not store.get_contact(nick):
            return
        try:
            prof = json.loads(payload.decode("utf-8"))
            if not isinstance(prof, dict) or prof.get("username") != nick or not verify_profile(prof):
                return
        except Exception:
            return
        if pin_contact(prof) == "changed":
            show_notify(f"⚠ У {display_name(nick)} изменился ключ шифрования! Сверь отпечатки.")
        update_peer_ui(nick)

    def handle_story(author, payload):
        if not valid_nick(author):
            return
        old = store.get_story(author)
        if not payload:  # пустой retained = история удалена
            if old:
                cache_remove(old.get("media_path"))
            store.delete_story(author)
        else:
            if payload[:1] == b"{":  # текстовая история: JSON, формат совместим со старыми версиями
                story, data = json.loads(payload.decode("utf-8")), b""
            else:  # фото/видео: бинарный кадр «метаданные + файл»
                story, data = unpack_frame(payload)
            if not isinstance(story, dict) or story.get("author") != author:
                return
            if author == me():
                pub = state["identity"]["sign_pub"]
            else:
                c = store.get_contact(author)
                if not c:
                    return
                pub = c["sign_pub"]
            kind = story.get("kind") or "text"
            if kind not in ("text", "image", "video"):
                return
            story["kind"] = kind
            story["ts"] = int(story["ts"])
            story["text"] = str(story.get("text", ""))
            if kind == "text":
                story["color"] = str(story.get("color", ""))
                ok = verify_bytes(pub, story.get("sig", ""), story_sig_data(story))
            else:
                ok = (isinstance(story.get("sha"), str) and hashlib.sha256(data).hexdigest() == story["sha"]
                      and verify_bytes(pub, story.get("sig", ""), story_sig_data_v2(story)))
            if not ok:
                return
            story["media_path"] = None
            if kind != "text":
                ext = safe_ext("x." + str(story.get("ext", "")), ".jpg" if kind == "image" else ".mp4")
                name = f"story_{author}_{story['sha'][:12]}{ext}"  # sha проверен выше — имя безопасно
                rel = f"{CACHE_REL}/{name}"
                if not os.path.exists(abs_path(rel)):
                    cache_write(name, data)
                story["media_path"] = rel
            if old and old.get("media_path") and old["media_path"] != story["media_path"]:
                cache_remove(old["media_path"])
            store.save_story(story)
        refresh_chats_list()

    def handle_inbox(payload, tries=0):
        env = json.loads(payload.decode("utf-8"))
        if env.get("v") != 3 or env.get("to") != me():
            return
        sender = env.get("from")
        if not valid_nick(sender) or sender == me():
            return
        contact = get_peer_keys(sender)
        if contact == "ERROR":  # нет связи с реестром: QoS 1 уже подтверждён брокеру, поэтому не теряем — повторим
            q_now = state["queue"]
            if tries < 5 and q_now is not None:
                threading.Timer(8.0, lambda: q_now.put(("inbox", payload, tries + 1))).start()
            return
        if not contact:
            return
        mtype = env.get("type")

        if mtype == "ack":
            if not verify_ack(env, contact["sign_pub"]):
                return
            new_status = ST_READ if env["status"] == "read" else ST_DELIVERED
            if store.raise_status(env["ref"], new_status, me()):
                update_tick(env["ref"], new_status)
            return

        if mtype not in MSG_TYPES:
            return
        msg_id = env.get("id")
        if not valid_msg_id(msg_id):  # id идёт в имя файла: '../' от контакта не пройдёт
            return
        if store.has_message(msg_id):  # повторная доставка QoS 1
            send_ack(sender, msg_id, "delivered")
            return
        try:
            plain = open_message_envelope(state["identity"], env, contact["sign_pub"])
            meta, data = unpack_frame(plain)
        except (InvalidSignature, InvalidTag, KeyError, ValueError, struct.error):
            print(f"[catchat] отброшено сообщение от @{sender}: неверная подпись или шифртекст")
            return

        text, file_path, filename = None, None, None
        if mtype == "text":
            text = str(meta.get("text", ""))
        elif mtype == "image":
            file_path = cache_write(f"{msg_id}.jpg", data)
        elif mtype == "gif":
            if not data.startswith(b"GIF8"):
                return
            file_path = cache_write(f"{msg_id}.gif", data)
        else:  # file | video
            filename = safe_filename(meta.get("filename"))
            file_path = cache_write(f"{msg_id}_{filename}", data)

        is_open = state["screen"] == "chat" and state["active_peer"] == sender
        new_chat = store.ensure_chat(sender)
        msg = {"id": msg_id, "peer": sender, "sender": sender, "type": mtype, "text": text,
               "file_path": file_path, "filename": filename, "ts": time.time(), "status": ST_SENT,
               "is_read": 1 if is_open else 0}
        store.add_message(msg)
        if new_chat:
            subscribe_peer(sender)

        send_ack(sender, msg_id, "delivered")
        if is_open and chat_view["list"] is not None:
            chat_view["list"].controls.append(build_bubble(msg))
            safe_update()
            send_ack(sender, msg_id, "read")
        else:
            show_notify(f"Новое от {display_name(sender)}: {msg_preview(msg)[:30]}")
            refresh_chats_list()

    # ------------------------------------------------------------ отправка сообщений

    def send_outgoing(peer, mtype, text=None, filename=None, data=b""):
        contact = store.get_contact(peer)
        if not contact:
            show_notify("Нет ключей собеседника. Найди его заново через поиск.")
            return False
        if not state["client"]:
            show_notify("Нет соединения — не отправлено")
            return False
        msg_id = uuid.uuid4().hex
        now = time.time()
        meta = {"text": text} if mtype == "text" else {"filename": filename}
        env = build_message_envelope(state["identity"], me(), peer, contact["enc_pub"], msg_id, mtype,
                                     pack_frame(meta, data), now)
        payload = json.dumps(env).encode("utf-8")
        if len(payload) > 1_000_000:
            show_notify("Слишком большое вложение")
            return False

        file_path = None
        if mtype == "image":
            file_path = cache_write(f"{msg_id}.jpg", data)
        elif mtype == "gif":
            file_path = cache_write(f"{msg_id}.gif", data)
        elif mtype in ("file", "video"):
            file_path = cache_write(f"{msg_id}_{safe_filename(filename)}", data)
        msg = {"id": msg_id, "peer": peer, "sender": me(), "type": mtype, "text": text, "file_path": file_path,
               "filename": filename, "ts": now, "status": ST_PENDING, "is_read": 1}
        store.add_message(msg)  # сначала в БД, чтобы on_publish не опередил запись

        info = publish_raw(t_inbox(peer), payload, qos=1)
        if info is None:
            store.delete_message(msg_id)
            cache_remove(file_path)
            show_notify("Нет соединения — не отправлено")
            return False
        track_publish(info, msg_id)
        if state["screen"] == "chat" and state["active_peer"] == peer and chat_view["list"] is not None:
            chat_view["list"].controls.append(build_bubble(msg))
            safe_update()
        return True

    def handle_chat_file(path, name):
        peer = state["active_peer"]
        if not peer:
            return
        ext = os.path.splitext(name)[1].lower()
        try:
            size = os.path.getsize(path)
        except Exception:
            show_notify("Не удалось прочитать файл")
            return
        if ext == ".gif":
            kind = "gif"
        elif ext in IMAGE_EXTS:
            kind = "image"
        elif ext in VIDEO_EXTS:
            kind = "video"
        else:
            kind = "file"

        if kind == "image":
            data = compress_image_bytes(path, max_size=900, quality=75)
            if not data:
                show_notify("Ошибка обработки фото")
                return
            send_outgoing(peer, "image", filename=safe_filename(name), data=data)
            return

        if size > MAX_FILE_BYTES:
            label = {"gif": "GIF", "video": "Видео"}.get(kind, "Файл")
            extra = " — лимит MQTT-брокера" if kind == "video" else ""
            show_notify(f"{label} слишком большой (макс {MAX_FILE_BYTES // 1000} КБ){extra}")
            return
        try:
            with open(path, "rb") as f:
                data = f.read()
        except Exception:
            traceback.print_exc()
            show_notify("Не удалось прочитать файл")
            return
        send_outgoing(peer, kind, filename=safe_filename(name), data=data)

    def save_to_downloads(rel, filename):
        try:
            os.makedirs(DOWNLOADS_DIR, exist_ok=True)
            dst = unique_path(DOWNLOADS_DIR, safe_filename(filename))
            shutil.copyfile(abs_path(rel), dst)
            show_notify(f"Сохранено: {dst}")
        except Exception:
            traceback.print_exc()
            show_notify("Ошибка сохранения файла")

    def save_gif_to_library(rel):
        """Копия в cache/gif_*.gif — «Мои GIF» не пропадают при удалении чата."""
        try:
            with open(abs_path(rel), "rb") as f:
                data = f.read()
            new_rel = cache_write(f"gif_{hashlib.sha1(data).hexdigest()[:12]}.gif", data)
            store.add_gif(new_rel)
            show_notify("GIF сохранён в «Мои GIF»")
        except Exception:
            traceback.print_exc()
            show_notify("Не удалось сохранить GIF")

    def open_image(rel, fname=None, gif=False):
        b64 = file_b64(rel)
        if not b64:
            show_notify("Файл не найден")
            return
        fname = fname or os.path.basename(rel).split("_", 1)[-1]
        actions = []
        if gif:
            actions.append(ft.TextButton("В «Мои GIF»", on_click=lambda e: save_gif_to_library(rel)))
        actions += [ft.TextButton("Сохранить", on_click=lambda e: save_to_downloads(rel, fname)),
                    ft.TextButton("Закрыть", on_click=lambda e: close_dialog())]
        open_dialog(ft.AlertDialog(
            content=ft.Container(content=b64_image(b64, width=340, fit=ft.ImageFit.CONTAIN), width=340),
            actions=actions))

    def video_widget(rel, width, height):
        """Плеер из пакета flet-video. None, если пакета нет или файл не создался."""
        if ftv is None or not rel or not os.path.exists(abs_path(rel)):
            return None
        try:
            return ft.Container(
                content=ftv.Video(expand=True, playlist=[ftv.VideoMedia(abs_path(rel))], autoplay=True,
                                  show_controls=True),
                width=width, height=height, bgcolor="black")
        except Exception:
            traceback.print_exc()
            return None

    def open_video(rel, fname="video.mp4"):
        if not rel or not os.path.exists(abs_path(rel)):
            show_notify("Файл не найден")
            return
        w = video_widget(rel, 320, 420)
        content = w or ft.Text("Встроенный плеер недоступен (не установлен пакет flet-video). "
                               "Видео можно сохранить на устройство.", size=13, width=300)
        open_dialog(ft.AlertDialog(
            content=content,
            actions=[ft.TextButton("Сохранить", on_click=lambda e: save_to_downloads(rel, fname)),
                     ft.TextButton("Закрыть", on_click=lambda e: close_dialog())]))

    # Файловый диалог (Flet 0.28): результат приходит в on_result, пикер живёт в page.overlay
    picker_cb = {"fn": None}

    def on_file_picked(e):
        fn, picker_cb["fn"] = picker_cb["fn"], None
        if not fn or not e.files:
            return
        f = e.files[0]
        if not f.path:
            show_notify("Не удалось получить путь к файлу")
            return
        page.run_thread(fn, f.path, f.name)

    file_picker = ft.FilePicker(on_result=on_file_picked)
    page.overlay.append(file_picker)
    page.update()

    def pick_file(callback, kind="any"):
        """kind: any | image | video"""
        picker_cb["fn"] = callback
        file_picker.pick_files(
            allow_multiple=False,
            file_type={"image": ft.FilePickerFileType.IMAGE,
                       "video": ft.FilePickerFileType.VIDEO}.get(kind, ft.FilePickerFileType.ANY))

    # ------------------------------------------------------------ чат

    def build_bubble(m):
        is_me = (m["sender"] == me())
        mtype = m.get("type", "text")

        if mtype in ("image", "gif"):
            b64 = file_b64(m["file_path"]) if m.get("file_path") else None
            if b64:
                content_widget = ft.Container(
                    content=b64_image(b64, width=220, radius=10),
                    on_click=lambda e, r=m["file_path"], g=(mtype == "gif"): open_image(r, gif=g))
            else:
                content_widget = ft.Text("[изображение удалено]", size=13, color="#8E9BA8")
        elif mtype == "video":
            vname = m.get("filename") or "video.mp4"
            content_widget = ft.Container(
                content=ft.Row([
                    ft.Icon(ft.Icons.PLAY_CIRCLE_FILL, size=40, color="white"),
                    ft.Column([ft.Text("Видео", size=14, color="white", weight=ft.FontWeight.BOLD),
                               ft.Text(vname, size=12, color="#B0BEC5", max_lines=1,
                                       overflow=ft.TextOverflow.ELLIPSIS)],
                              spacing=0, tight=True, expand=True),
                ], spacing=10),
                width=230, padding=6, border_radius=10, bgcolor=ft.Colors.with_opacity(0.25, "black"),
                on_click=lambda e, r=m.get("file_path"), fn=vname: open_video(r, fn))
        elif mtype == "file":
            fname = m.get("filename") or "file"
            content_widget = ft.Row([
                ft.Icon(ft.Icons.INSERT_DRIVE_FILE, color="white"),
                ft.Text(fname, size=14, color="white", expand=True),
                ft.IconButton(icon=ft.Icons.DOWNLOAD, icon_color="#64B5F6",
                              on_click=lambda e, r=m.get("file_path"), fn=fname: save_to_downloads(r, fn)),
            ], width=230)
        else:
            text = m.get("text") or ""
            # Text внутри Container не переносится сам — для длинных сообщений ограничиваем ширину
            content_widget = ft.Text(text, size=15, color="white", selectable=True,
                                     width=260 if len(text) > 28 else None)

        footer = [ft.Text(fmt_time(m["ts"]), size=10, color="#8E9BA8")]
        if is_me:
            icon_name, color = TICKS.get(m.get("status", ST_PENDING), TICKS[ST_SENT])
            tick = ft.Icon(icon_name, size=14, color=color)
            chat_view["ticks"][m["id"]] = tick
            footer.append(tick)

        bubble = ft.Container(
            content=ft.Column([content_widget,
                               ft.Row(footer, spacing=4, alignment=ft.MainAxisAlignment.END, tight=True)],
                              tight=True, spacing=3),
            bgcolor="#2B5278" if is_me else "#182533",
            padding=ft.padding.symmetric(horizontal=12, vertical=8),
            border_radius=15,
        )
        return ft.Row([bubble], alignment=ft.MainAxisAlignment.END if is_me else ft.MainAxisAlignment.START)

    def mark_chat_read(peer):
        rows = store.unread_incoming(peer, me())
        for r in rows:
            send_ack(peer, r["id"], "read")
        store.mark_read([r["id"] for r in rows])

    def show_fingerprints(peer):
        c = store.get_contact(peer)
        ident = state["identity"]
        if not c:
            return
        alert = peer in state["key_alerts"]
        open_dialog(ft.AlertDialog(
            title=ft.Text("Проверка ключей"),
            content=ft.Column([
                ft.Text("⚠ Ключ собеседника изменился! Сообщения шифруются старым, ранее проверенным ключом."
                        if alert else "Сверь отпечаток с собеседником по другому каналу — так исключается подмена.",
                        size=12, color="#EF5350" if alert else "#8E9BA8"),
                ft.Text(f"{display_name(peer)} (@{peer}):", size=12), ft.Text(fingerprint(c["enc_pub"], c["sign_pub"]), selectable=True, size=13),
                ft.Text("Твой отпечаток:", size=12),
                ft.Text(fingerprint(ident["enc_pub"], ident["sign_pub"]), selectable=True, size=13),
            ], tight=True, spacing=6),
            actions=[ft.TextButton("Закрыть", on_click=lambda e: close_dialog())]))

    @locked
    def render_chat_room(peer_nick):
        state["screen"] = "chat"
        state["active_peer"] = peer_nick
        page.clean()
        page.floating_action_button = None

        chat_list = ft.ListView(expand=True, spacing=10, auto_scroll=True, padding=15)
        chat_view.update({"list": chat_list, "peer": peer_nick, "ticks": {}})
        for m in store.messages(peer_nick):
            chat_list.controls.append(build_bubble(m))

        msg_input = ft.TextField(hint_text="Сообщение...", expand=True, border_radius=20,
                                 bgcolor="#17212B", border_color="transparent")

        def send_click(e):
            text = (msg_input.value or "").strip()
            if not text:
                return
            if send_outgoing(peer_nick, "text", text=text):
                msg_input.value = ""
                safe_update()
                try:
                    msg_input.focus()
                except Exception:
                    pass

        def on_typing(e):
            if (msg_input.value or "").strip():
                send_typing(peer_nick)

        def attach_click(e):
            def go(kind):
                close_dialog()
                pick_file(handle_chat_file, kind)
            open_dialog(ft.AlertDialog(
                title=ft.Text("Прикрепить"),
                content=ft.Column([
                    ft.TextButton("📷 Фото", on_click=lambda e: go("image")),
                    ft.TextButton("🎬 Видео (до 600 КБ)", on_click=lambda e: go("video")),
                    ft.TextButton("📎 Файл", on_click=lambda e: go("any")),
                ], tight=True, horizontal_alignment=ft.CrossAxisAlignment.START)))

        def insert_emoji(em):
            msg_input.value = (msg_input.value or "") + em
            safe_update()

        def send_gif(data, name):
            def go():
                if len(data) > MAX_FILE_BYTES:
                    show_notify(f"GIF слишком большой (макс {MAX_FILE_BYTES // 1000} КБ)")
                    return
                if send_outgoing(peer_nick, "gif", filename=safe_filename(name), data=data):
                    emoji_panel.visible = False
                    safe_update()
            page.run_thread(go)

        emoji_panel = build_emoji_panel(insert_emoji, send_gif)
        emoji_panel.visible = False

        def toggle_panel(e):
            emoji_panel.visible = not emoji_panel.visible
            safe_update()

        def do_clear():
            for rel in store.peer_files(peer_nick):
                cache_remove(rel)
            store.clear_history(peer_nick)
            render_chat_room(peer_nick)

        def do_delete():
            for rel in store.peer_files(peer_nick):
                cache_remove(rel)
            c = store.get_contact(peer_nick)
            if c:
                cache_remove(c.get("avatar_path"))
            store.delete_chat(peer_nick)
            state["key_alerts"].discard(peer_nick)
            unsubscribe_peer(peer_nick)
            render_chats_list()

        msg_input.on_submit = send_click
        msg_input.on_change = on_typing

        status_lbl = ft.Text("", size=11, color="#8E9BA8")
        chat_view["status"] = status_lbl
        contact = store.get_contact(peer_nick)
        avatar_box = ft.Container(content=make_avatar_widget(peer_nick, contact["avatar_path"] if contact else None,
                                                             radius=20))
        name_lbl = ft.Text(display_name(peer_nick), weight=ft.FontWeight.BOLD, size=16, max_lines=1,
                           overflow=ft.TextOverflow.ELLIPSIS)
        chat_view["avatar_box"], chat_view["name_lbl"] = avatar_box, name_lbl

        header = ft.Container(
            content=ft.Row([
                ft.IconButton(icon=ft.Icons.ARROW_BACK, icon_color="white", on_click=lambda e: render_chats_list()),
                ft.Container(
                    content=ft.Row([avatar_box, ft.Column([name_lbl, status_lbl], spacing=1, expand=True)],
                                   spacing=10),
                    expand=True, on_click=lambda e: open_profile(peer_nick)),  # тап по человеку = профиль
                ft.IconButton(icon=ft.Icons.LOCK, icon_color="#4CAF50", tooltip="Отпечаток ключа",
                              on_click=lambda e: show_fingerprints(peer_nick)),
                ft.IconButton(icon=ft.Icons.DELETE_SWEEP, icon_color="#8E9BA8", tooltip="Очистить историю",
                              on_click=lambda e: confirm("Очистить историю?", "Все сообщения и вложения этого чата "
                                                         "будут удалены с устройства.", do_clear)),
                ft.IconButton(icon=ft.Icons.DELETE, icon_color="#EF5350", tooltip="Удалить чат",
                              on_click=lambda e: confirm("Удалить чат?", "Чат, вложения и сохранённый ключ "
                                                         "собеседника будут удалены.", do_delete)),
            ], spacing=0),
            bgcolor="#17212B",
            padding=ft.padding.only(left=5, right=5, top=35, bottom=10),
        )

        bottom = ft.Container(
            content=ft.Column([
                ft.Row([
                    ft.IconButton(icon=ft.Icons.ATTACH_FILE, icon_color="#8E9BA8", on_click=attach_click),
                    ft.IconButton(icon=ft.Icons.EMOJI_EMOTIONS_OUTLINED, icon_color="#8E9BA8",
                                  tooltip="Эмодзи и GIF", on_click=toggle_panel),
                    msg_input,
                    ft.IconButton(icon=ft.Icons.SEND_ROUNDED, icon_color="#5288C1", on_click=send_click),
                ]),
                emoji_panel,
            ], spacing=0, tight=True),
            bgcolor="#17212B", padding=6,
        )

        parts = [header]
        if peer_nick in state["key_alerts"]:
            parts.append(ft.Container(
                content=ft.Text("⚠ Ключ собеседника изменился — нажми 🔒 и сверь отпечаток", size=12, color="white"),
                bgcolor="#B71C1C", padding=8))
        parts += [chat_list, bottom]
        page.add(*parts)
        refresh_chat_status()
        page.run_thread(mark_chat_read, peer_nick)

    # ------------------------------------------------------------ истории

    def create_story(kind, text, color, path=None, name=None):
        """Фоновый поток: готовит, подписывает и публикует историю (retained). True при успехе."""
        story = {"author": me(), "text": text, "time": datetime.now().strftime("%H:%M"),
                 "ts": int(time.time()), "kind": kind}
        try:
            if kind == "text":
                story["color"] = color
                story["sig"] = sign_bytes(state["identity"], story_sig_data(story))
                payload = json.dumps(story, ensure_ascii=False).encode("utf-8")
            else:
                if kind == "image":
                    data = compress_story_image(path)
                    if not data:
                        show_notify("Не удалось обработать фото")
                        return False
                else:
                    with open(path, "rb") as f:
                        data = f.read()
                    if len(data) > STORY_MEDIA_MAX:
                        show_notify(f"Видео слишком большое (макс {STORY_MEDIA_MAX // 1000} КБ)")
                        return False
                    story["ext"] = safe_ext(name, ".mp4").lstrip(".")
                story["color"] = ""
                story["sha"] = hashlib.sha256(data).hexdigest()
                story["sig"] = sign_bytes(state["identity"], story_sig_data_v2(story))
                payload = pack_frame(story, data)
        except Exception:
            traceback.print_exc()
            show_notify("Не удалось подготовить историю")
            return False
        if publish_raw(t_story(me()), payload, retain=True) is None:
            show_notify("Нет соединения — история не опубликована")
            return False
        handle_story(me(), payload)  # сохраняем у себя той же проверенной дорожкой, что и чужие
        return True

    def open_create_story(e):
        story_input = ft.TextField(label="Текст или подпись…", max_length=120, border_radius=12)
        selected = {"val": STORY_COLORS[0], "kind": "text", "path": None, "name": None}
        swatches = []
        media_lbl = ft.Text("", size=12, color="#64B5F6")
        ring = ft.ProgressRing(width=18, height=18, stroke_width=2, visible=False)
        publish_btn = ft.ElevatedButton("Опубликовать", bgcolor="#2B5278", color="white")

        def pick_color(col):
            selected["val"] = col
            for sw, c in zip(swatches, STORY_COLORS):
                sw.border = ft.border.all(3, "white") if c == col else None
            safe_update()

        def choose(kind):
            def got(path, name):  # фоновый поток
                ext = os.path.splitext(name)[1].lower()
                if kind == "image" and ext not in IMAGE_EXTS + (".gif",):
                    show_notify("Выбери фотографию")
                    return
                if kind == "video":
                    if ext not in VIDEO_EXTS:
                        show_notify("Выбери видеофайл")
                        return
                    if os.path.getsize(path) > STORY_MEDIA_MAX:
                        show_notify(f"Видео слишком большое (макс {STORY_MEDIA_MAX // 1000} КБ — лимит MQTT-брокера)")
                        return
                selected.update(kind=kind, path=path, name=name)
                media_lbl.value = ("📷 " if kind == "image" else "🎬 ") + name
                safe_update()
            pick_file(got, kind)

        def clear_media(e):
            selected.update(kind="text", path=None, name=None)
            media_lbl.value = ""
            safe_update()

        def do_publish():
            ok = create_story(selected["kind"], (story_input.value or "").strip(), selected["val"],
                              selected["path"], selected["name"])
            ring.visible = False
            publish_btn.disabled = False
            if ok:
                close_dialog()
                show_notify("История опубликована!")
            safe_update()

        def publish_click(e):
            if selected["kind"] == "text" and not (story_input.value or "").strip():
                return
            ring.visible = True
            publish_btn.disabled = True
            safe_update()
            page.run_thread(do_publish)

        publish_btn.on_click = publish_click
        for c in STORY_COLORS:
            swatches.append(ft.Container(width=28, height=28, bgcolor=c, border_radius=14,
                                         on_click=lambda e, col=c: pick_color(col)))
        swatches[0].border = ft.border.all(3, "white")

        open_dialog(ft.AlertDialog(
            title=ft.Text("Новая история"),
            content=ft.Column([
                story_input,
                ft.Row([ft.OutlinedButton("Фото", icon=ft.Icons.PHOTO, on_click=lambda e: choose("image")),
                        ft.OutlinedButton("Видео", icon=ft.Icons.VIDEOCAM, on_click=lambda e: choose("video"))],
                       spacing=8),
                ft.Row([media_lbl, ft.TextButton("Убрать", on_click=clear_media)], spacing=4),
                ft.Text("Цвет карточки (для текстовой истории):", size=12), ft.Row(swatches),
                ft.Text("Истории не шифруются и видны всем, у кого есть твой контакт.", size=11, color="#8E9BA8"),
            ], tight=True, width=300),
            actions=[ft.TextButton("Отмена", on_click=lambda e: close_dialog()), ring, publish_btn]))

    def view_story(s):
        kind = s.get("kind") or "text"
        author = s["author"]
        W, H = 320, 400
        if kind == "image":
            b64 = file_b64(s.get("media_path")) if s.get("media_path") else None
            media = (b64_image(b64, width=W, height=H, fit=ft.ImageFit.CONTAIN) if b64
                     else ft.Text("[файл удалён]", color="white70"))
            body = ft.Container(content=media, width=W, height=H, bgcolor="black", border_radius=16,
                                alignment=ft.alignment.center)
        elif kind == "video":
            w = video_widget(s.get("media_path"), W, H)
            body = ft.Container(
                content=w or ft.Text("Встроенный плеер недоступен (нет пакета flet-video)", color="white70",
                                     text_align=ft.TextAlign.CENTER),
                width=W, height=H, bgcolor="black", border_radius=16, alignment=ft.alignment.center)
        else:
            body = ft.Container(
                content=ft.Text(s["text"], size=22, weight=ft.FontWeight.BOLD, color="white",
                                text_align=ft.TextAlign.CENTER),
                bgcolor=s.get("color") or "#2B5278", padding=25, border_radius=20, width=W, height=H,
                alignment=ft.alignment.center)

        head = ft.Row([
            make_avatar_widget(author, avatar_path_of(author), radius=16),
            ft.Column([ft.Text(display_name(author), size=14, weight=ft.FontWeight.BOLD),
                       ft.Text(s.get("time") or "", size=11, color="#8E9BA8")], spacing=0),
        ], spacing=10)
        parts = [head, body]
        if kind != "text" and s.get("text"):
            parts.append(ft.Text(s["text"], size=15, selectable=True, width=W))

        def delete_mine():
            def go():
                publish_raw(t_story(me()), b"", retain=True)  # пустой retained стирает историю у всех
                handle_story(me(), b"")
            page.run_thread(go)

        def ask_delete_story(e):
            close_dialog()
            confirm("Удалить историю?", "Она пропадёт и у других пользователей.", delete_mine)

        actions = []
        if author == me():
            actions.append(ft.TextButton("Удалить", on_click=ask_delete_story))
        actions.append(ft.TextButton("Закрыть", on_click=lambda e: close_dialog()))
        open_dialog(ft.AlertDialog(content=ft.Column(parts, tight=True, spacing=10), actions=actions))

    # ------------------------------------------------------------ эмодзи и GIF

    def build_emoji_panel(on_emoji, on_gif):
        """Панель как в Telegram: вкладки «Эмодзи» и «GIF» (мои GIF + поиск GIPHY, если задан ключ)."""
        body = ft.Container(expand=True)

        # ---- эмодзи
        grid = ft.GridView(expand=True, max_extent=46, child_aspect_ratio=1, spacing=2, run_spacing=2)
        cat_row = ft.Row(scroll=ft.ScrollMode.AUTO, spacing=0)

        def fill_cat(i):
            grid.controls = [ft.Container(content=ft.Text(em, size=26), alignment=ft.alignment.center,
                                          on_click=lambda e, em=em: on_emoji(em))
                             for em in EMOJI_CATS[i][1]]
            for j, b in enumerate(cat_row.controls):
                b.bgcolor = "#2B5278" if j == i else None

        def show_cat(i):
            fill_cat(i)
            safe_update()

        for i, (icon, _) in enumerate(EMOJI_CATS):
            cat_row.controls.append(ft.Container(content=ft.Text(icon, size=22), border_radius=8,
                                                 padding=ft.padding.symmetric(horizontal=10, vertical=4),
                                                 on_click=lambda e, i=i: show_cat(i)))
        fill_cat(0)
        emoji_view = ft.Column([cat_row, grid], spacing=4, expand=True)

        # ---- GIF
        gif_grid = ft.GridView(expand=True, max_extent=110, child_aspect_ratio=1, spacing=4, run_spacing=4)
        gif_status = ft.Text("", size=12, color="#8E9BA8")
        gif_search = ft.TextField(hint_text="Поиск GIF…", expand=True, height=40, border_radius=20, text_size=13,
                                  content_padding=ft.padding.symmetric(horizontal=12, vertical=0),
                                  bgcolor="#0E1621", border_color="transparent", visible=bool(GIPHY_API_KEY))

        def tile(content, **kw):
            return ft.Container(content=content, border_radius=8, clip_behavior=ft.ClipBehavior.ANTI_ALIAS, **kw)

        def send_saved(rel):
            try:
                with open(abs_path(rel), "rb") as f:
                    data = f.read()
            except Exception:
                show_notify("GIF не найден")
                return
            on_gif(data, os.path.basename(rel))

        def remove_saved(rel):
            store.remove_gif(rel)
            cache_remove(rel)
            load_saved()
            safe_update()

        def load_saved():
            items = []
            for rel in store.gifs()[:30]:
                b64 = file_b64(rel)
                if not b64:
                    continue
                items.append(tile(
                    b64_image(b64, width=110, height=110, fit=ft.ImageFit.COVER),
                    on_click=lambda e, r=rel: send_saved(r),
                    on_long_press=lambda e, r=rel: confirm("Убрать GIF?", "GIF исчезнет из «Мои GIF».",
                                                          lambda: remove_saved(r))))
            gif_grid.controls = items
            gif_status.value = "" if items else "Пока пусто: нажми ＋ или сохрани GIF из чата (тап по GIF → «В Мои GIF»)."

        def add_gif_click(e):
            def handle(path, name):  # фоновый поток
                if not name.lower().endswith(".gif"):
                    show_notify("Выбери файл .gif")
                    return
                try:
                    if os.path.getsize(path) > MAX_FILE_BYTES:
                        show_notify(f"GIF слишком большой (макс {MAX_FILE_BYTES // 1000} КБ)")
                        return
                    with open(path, "rb") as f:
                        data = f.read()
                except Exception:
                    show_notify("Не удалось прочитать файл")
                    return
                rel = cache_write(f"gif_{hashlib.sha1(data).hexdigest()[:12]}.gif", data)
                store.add_gif(rel)
                load_saved()
                safe_update()
            pick_file(handle, "image")

        def send_remote(url):
            def go():
                data = giphy_download(url)
                if not data:
                    show_notify("Не удалось скачать GIF")
                    return
                on_gif(data, "giphy.gif")
            page.run_thread(go)

        def do_search(q):  # фоновый поток
            gif_status.value = "Ищем…"
            safe_update()
            try:
                results = giphy_search(q)
            except Exception:
                traceback.print_exc()
                gif_status.value = "Не удалось загрузить GIF (проверь интернет и ключ GIPHY)"
                safe_update()
                return
            gif_grid.controls = [tile(ft.Image(src=r["preview"], width=110, height=110, fit=ft.ImageFit.COVER),
                                      on_click=lambda e, u=r["url"]: send_remote(u)) for r in results]
            gif_status.value = "" if results else "Ничего не найдено"
            safe_update()

        def search_click(e):
            page.run_thread(do_search, (gif_search.value or "").strip())

        def trending_click(e):
            gif_search.value = ""
            page.run_thread(do_search, "")

        def saved_click(e):
            load_saved()
            safe_update()

        gif_search.on_submit = search_click
        has_key = bool(GIPHY_API_KEY)
        gif_view = ft.Column([
            ft.Row([gif_search,
                    ft.IconButton(icon=ft.Icons.SEARCH, icon_color="#8E9BA8", on_click=search_click, visible=has_key),
                    ft.IconButton(icon=ft.Icons.ADD, icon_color="#8E9BA8", tooltip="Добавить GIF с устройства",
                                  on_click=add_gif_click)], spacing=0),
            ft.Row([ft.TextButton("Мои GIF", on_click=saved_click),
                    ft.TextButton("В тренде", on_click=trending_click, visible=has_key)], spacing=0),
            ft.Text("" if has_key else "Поиск GIF не подключён: вставь бесплатный ключ GIPHY в GIPHY_API_KEY "
                                       "(начало main.py). Пока работают «Мои GIF».", size=11, color="#8E9BA8",
                    visible=not has_key),
            gif_status,
            gif_grid,
        ], spacing=2, expand=True)

        def show_tab(name):
            body.content = emoji_view if name == "emoji" else gif_view
            if name == "gif":
                load_saved()
            safe_update()

        body.content = emoji_view
        return ft.Container(
            content=ft.Column([
                ft.Row([ft.TextButton("😊 Эмодзи", on_click=lambda e: show_tab("emoji")),
                        ft.TextButton("GIF", on_click=lambda e: show_tab("gif"))], spacing=0),
                body,
            ], spacing=0, expand=True),
            height=300, bgcolor="#131C26", padding=6, border_radius=12)

    # ------------------------------------------------------------ профиль человека

    def open_profile(nick):
        is_self = (nick == me())
        if not is_self and not store.get_contact(nick):
            show_notify("Профиль недоступен")
            return
        avatar_box = ft.Container(content=make_avatar_widget(nick, avatar_path_of(nick), radius=60))
        name_t = ft.Text(display_name(nick), size=22, weight=ft.FontWeight.BOLD, text_align=ft.TextAlign.CENTER)
        status_t = ft.Text("это ты" if is_self else ("в сети" if state["peer_online"].get(nick) else "не в сети"),
                           size=13, color="#4CAF50" if (is_self or state["peer_online"].get(nick)) else "#8E9BA8")

        def open_avatar(e):
            p = avatar_path_of(nick)
            if p:
                close_dialog()
                open_image(p, fname=f"{nick}.jpg")

        def copy_nick(e):
            try:
                page.set_clipboard(f"@{nick}")
                show_notify("Скопировано")
            except Exception:
                pass

        def write_click(e):
            close_dialog()
            store.ensure_chat(nick)
            subscribe_peer(nick)
            render_chat_room(nick)

        def keys_click(e):
            close_dialog()
            show_fingerprints(nick)

        def refresh():  # свежий профиль прямо из реестра — аватар и ник обновятся на открытом экране
            res = fetch_profiles([nick])
            if res == "ERROR":
                return
            p = res.get(nick)
            if p and p.get("_valid"):
                pin_contact(p)
                avatar_box.content = make_avatar_widget(nick, avatar_path_of(nick), radius=60)
                name_t.value = display_name(nick)
                safe_update()
                update_peer_ui(nick)

        if not is_self:
            page.run_thread(refresh)

        actions = []
        if not is_self:
            actions.append(ft.TextButton("Ключ", icon=ft.Icons.LOCK, on_click=keys_click))
            if state["active_peer"] != nick:
                actions.append(ft.TextButton("Написать", icon=ft.Icons.CHAT, on_click=write_click))
        actions.append(ft.TextButton("Закрыть", on_click=lambda e: close_dialog()))
        open_dialog(ft.AlertDialog(
            content=ft.Column([
                ft.Container(content=avatar_box, on_click=open_avatar),
                name_t,
                ft.Row([ft.Text(f"@{nick}", size=15, color="#64B5F6", selectable=True),
                        ft.IconButton(icon=ft.Icons.CONTENT_COPY, icon_size=16, tooltip="Скопировать @user",
                                      on_click=copy_nick)], alignment=ft.MainAxisAlignment.CENTER, spacing=0),
                status_t,
            ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, tight=True, spacing=6, width=280),
            actions=actions))

    # ------------------------------------------------------------ реестр / профиль

    def build_registry_profile():
        u, ident = state["user"], state["identity"]
        p = {"v": 3, "username": u["username"], "name": u["name"], "auth": u["auth"],
             "enc_pub": ident["enc_pub"], "sign_pub": ident["sign_pub"], "key_blob": u["key_blob"],
             "privacy": {"hide_search": bool(u.get("hide_search"))}, "ts": int(time.time())}
        if u.get("terms_version"):
            p["terms"] = {"v": u["terms_version"], "ts": u.get("terms_accepted_at")}
        if u.get("avatar_path"):
            b64 = file_b64(u["avatar_path"])
            if b64:
                p["avatar_b64"] = b64
        return sign_profile(p, ident)

    def publish_profile():
        return claim_profile(build_registry_profile())

    # ------------------------------------------------------------ соглашение

    def open_terms():
        open_dialog(ft.AlertDialog(
            title=ft.Text("Пользовательское соглашение"),
            content=ft.Container(content=ft.Column([ft.Text(TERMS_TEXT, size=13, selectable=True)],
                                                   scroll=ft.ScrollMode.AUTO), width=320, height=420),
            actions=[ft.TextButton("Закрыть", on_click=lambda e: close_dialog())]))

    def terms_needed():
        return state["user"].get("terms_version") != TERMS_VERSION

    def enter_app():
        start_mqtt()
        render_chats_list()
        page.run_thread(refresh_contacts)

    def logout_and_wipe():
        stop_mqtt()
        u = state["user"] or {}
        for c in store.contacts():
            cache_remove(c.get("avatar_path"))
        for peer in store.chat_peers():
            for rel in store.peer_files(peer):
                cache_remove(rel)
        cache_remove(u.get("avatar_path"))
        store.wipe()  # иначе следующий аккаунт увидит чужую переписку и ключи
        try:  # и чужие файлы: вложения, истории, сохранённые GIF
            shutil.rmtree(CACHE_DIR, ignore_errors=True)
            os.makedirs(CACHE_DIR, exist_ok=True)
        except Exception:
            pass
        _file_b64_cached.cache_clear()
        typing_sent.clear()
        typing_until.clear()
        state.update({"user": None, "identity": None, "auth_mode": "login"})
        state["peer_online"].clear()
        state["key_alerts"].clear()
        render_auth_screen()

    def render_terms_gate():
        """Показывается, если пользователь ещё не принял текущую версию соглашения."""
        state["screen"] = "terms"
        state["active_peer"] = None
        chat_view["list"] = None
        ui["net_dot"] = ui["net_label"] = None
        page.clean()
        page.floating_action_button = None

        accept_btn = ft.ElevatedButton("Принять и продолжить", width=280, height=48, bgcolor="#2B5278",
                                       color="white", disabled=True)
        cb = ft.Checkbox(label="Я прочитал(а) и принимаю условия", value=False)

        def on_cb(e):
            accept_btn.disabled = not cb.value
            safe_update()

        def do_accept(e):
            u = state["user"]
            u["terms_version"] = TERMS_VERSION
            u["terms_accepted_at"] = int(time.time())
            save_user()
            page.run_thread(publish_profile)  # подписанная отметка о принятии уходит в профиль
            enter_app()

        cb.on_change = on_cb
        accept_btn.on_click = do_accept

        page.add(ft.Container(
            content=ft.Column([
                ft.Text("Пользовательское соглашение", size=20, weight=ft.FontWeight.BOLD),
                ft.Text("Условия изменились или ещё не приняты", size=12, color="#8E9BA8"),
                ft.Container(content=ft.Column([ft.Text(TERMS_TEXT, size=13, selectable=True)],
                                               scroll=ft.ScrollMode.AUTO),
                             expand=True, bgcolor="#131C26", padding=12, border_radius=12),
                cb,
                accept_btn,
                ft.TextButton("Не согласен — выйти из аккаунта",
                              on_click=lambda e: confirm("Выйти из аккаунта?", "Без принятия соглашения "
                                                         "пользоваться CatChat нельзя. Данные на этом устройстве "
                                                         "будут удалены.", logout_and_wipe)),
            ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=10),
            expand=True, padding=ft.padding.only(left=20, right=20, top=45, bottom=15)))

    # ------------------------------------------------------------ настройки

    @locked
    def render_settings_screen():
        state["screen"] = "settings"
        state["active_peer"] = None
        chat_view["list"] = None
        ui["net_dot"] = ui["net_label"] = None
        page.clean()
        page.floating_action_button = None
        u, ident = state["user"], state["identity"]

        def handle_avatar(path):
            data = compress_image_bytes(path, max_size=250, quality=75)
            if not data:
                show_notify("Не удалось сжать картинку")
                return
            old = u.get("avatar_path")
            u["avatar_path"] = cache_write(f"avatar_me_{hashlib.sha1(data).hexdigest()[:8]}.jpg", data)
            if old and old != u["avatar_path"]:
                cache_remove(old)
            save_user()
            ok = publish_profile()
            show_notify("Аватарка обновлена!" if ok else "Сохранено локально, но сервер не ответил")
            render_settings_screen()

        def pick_avatar(e):
            pick_file(lambda path, name: handle_avatar(path), "image")

        def toggle_hide_online(val):
            u["hide_online"] = val
            save_user()
            publish_status(not val)
            show_notify("Настройки приватности сохранены")

        def toggle_hide_search(val):
            u["hide_search"] = val
            save_user()
            page.run_thread(lambda: show_notify("Настройки приватности сохранены" if publish_profile()
                                                else "Сервер не ответил, попробуй ещё раз"))

        name_field = ft.TextField(label="Мой ник (имя в чате)", value=u.get("name") or "", width=240,
                                  border_radius=12, max_length=32)

        def save_name(e):
            new = (name_field.value or "").strip()
            if not new:
                show_notify("Ник не может быть пустым")
                return
            u["name"] = new
            save_user()
            page.run_thread(lambda: show_notify("Ник обновлён" if publish_profile()
                                                else "Сохранено локально, сервер не ответил"))

        header = ft.Container(
            content=ft.Row([
                ft.IconButton(icon=ft.Icons.ARROW_BACK, icon_color="white", on_click=lambda e: render_chats_list()),
                ft.Text("Настройки и Приватность", size=18, weight=ft.FontWeight.BOLD),
            ]),
            bgcolor="#17212B",
            padding=ft.padding.only(left=5, right=15, top=35, bottom=10),
        )

        body = ft.Column([
            ft.Container(height=15),
            make_avatar_widget(u["username"], u.get("avatar_path"), radius=48),
            ft.Text(u.get("name") or u["username"], size=20, weight=ft.FontWeight.BOLD),
            ft.Text(f"@{u['username']}", size=14, color="#64B5F6", selectable=True),
            ft.ElevatedButton("Загрузить фото из галереи (сжатие)", icon=ft.Icons.PHOTO_CAMERA, on_click=pick_avatar,
                      bgcolor="#2B5278", color="white"),
            ft.Row([name_field, ft.IconButton(icon=ft.Icons.CHECK, icon_color="#4CAF50", tooltip="Сохранить ник",
                                              on_click=save_name)], alignment=ft.MainAxisAlignment.CENTER),
            ft.Divider(height=25, color="#17212B"),
            ft.Switch(label="Скрывать статус «в сети»", value=bool(u.get("hide_online")),
                      on_change=lambda e: toggle_hide_online(e.control.value)),
            ft.Switch(label="Запретить поиск меня по @user", value=bool(u.get("hide_search")),
                      on_change=lambda e: toggle_hide_search(e.control.value)),
            ft.Divider(height=25, color="#17212B"),
            ft.Text("Мой отпечаток ключа:", size=12, color="#8E9BA8"),
            ft.Text(fingerprint(ident["enc_pub"], ident["sign_pub"]), selectable=True, size=13),
            ft.Container(height=10),
            ft.TextButton("Пользовательское соглашение", icon=ft.Icons.DESCRIPTION,
                          on_click=lambda e: open_terms()),
            ft.Text(f"Принято: версия {u.get('terms_version', '—')}. CatChat принадлежит компании {COMPANY_NAME}.",
                    size=11, color="#8E9BA8", text_align=ft.TextAlign.CENTER),
            ft.TextButton("Выйти из аккаунта", icon=ft.Icons.LOGOUT,
                          on_click=lambda e: confirm("Выйти из аккаунта?", "Чаты и вложения на этом устройстве "
                                                     "будут удалены.", logout_and_wipe)),
        ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=12, scroll=ft.ScrollMode.AUTO, expand=True)

        page.add(header, ft.Container(content=body, padding=20, expand=True))

    # ------------------------------------------------------------ поиск

    def open_search_dialog(e):
        search_field = ft.TextField(label="@user друга (например: @user)", autofocus=True, border_radius=12)
        status_lbl = ft.Text("", color="#EF5350", size=12)
        ring = ft.ProgressRing(width=18, height=18, stroke_width=2, visible=False)
        find_btn = ft.ElevatedButton("Найти", bgcolor="#2B5278", color="white")

        def set_status(text, color="#EF5350", busy=False):
            status_lbl.value, status_lbl.color = text, color
            ring.visible = busy
            find_btn.disabled = busy
            safe_update()

        def do_search(target):  # работает в фоновом потоке
            res = fetch_profiles([target])
            if res == "ERROR":
                set_status("Ошибка связи с сервером!")
                return
            p = res.get(target)
            if not p:
                set_status(f"Пользователь @{target} не найден!")
                return
            if not p.get("_valid"):
                set_status("Профиль повреждён или подделан (неверная подпись)")
                return
            if p.get("privacy", {}).get("hide_search") and not store.get_contact(target):
                set_status(f"Пользователь @{target} скрыл свой профиль!")
                return
            result = pin_contact(p)
            if result == "changed":
                show_notify(f"⚠ У {display_name(target)} изменился ключ шифрования!")
            store.ensure_chat(target)
            subscribe_peer(target)
            close_dialog()
            render_chat_room(target)

        def start_chat(e):
            target = (search_field.value or "").strip().lstrip("@").lower()
            if not target:
                return
            if target == me():
                set_status("Это твой собственный ник :)")
                return
            if not valid_nick(target):
                set_status("@user: латиница и цифры, минимум 3 символа")
                return
            set_status("Ищем пользователя...", "#64B5F6", busy=True)
            page.run_thread(do_search, target)

        find_btn.on_click = start_chat
        search_field.on_submit = start_chat
        open_dialog(ft.AlertDialog(
            title=ft.Text("Поиск по @user"),
            content=ft.Column([search_field, ft.Row([ring, status_lbl], spacing=8)], tight=True),
            actions=[ft.TextButton("Отмена", on_click=lambda e: close_dialog()), find_btn]))

    # ------------------------------------------------------------ список чатов

    @locked
    def render_chats_list():
        state["screen"] = "chats"
        state["active_peer"] = None
        chat_view["list"] = None
        page.clean()

        net_dot = ft.Icon(ft.Icons.CIRCLE, size=10, color="#EF5350")
        net_label = ft.Text("", size=11, color="#8E9BA8")
        ui["net_dot"], ui["net_label"] = net_dot, net_label

        header = ft.Container(
            content=ft.Row([
                ft.Column([ft.Text(f"🐱 CatChat {APP_VERSION}", size=20, weight=ft.FontWeight.BOLD),
                           ft.Row([net_dot, net_label], spacing=5)], spacing=0),
                ft.IconButton(icon=ft.Icons.SETTINGS, icon_color="white", tooltip="Настройки",
                              on_click=lambda e: render_settings_screen()),
            ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
            bgcolor="#17212B",
            padding=ft.padding.only(left=18, right=10, top=35, bottom=8),
        )

        for old_story in store.expired_stories():  # истории живут 24 часа — чистим вместе с файлами
            cache_remove(old_story.get("media_path"))
            store.delete_story(old_story["author"])

        contacts = {c["nick"]: c for c in store.contacts()}

        def avatar_of(nick):
            if nick == me():
                return state["user"].get("avatar_path")
            c = contacts.get(nick)
            return c["avatar_path"] if c else None

        stories_row = ft.Row(scroll=ft.ScrollMode.AUTO, spacing=12)
        stories_row.controls.append(ft.Container(
            content=ft.Column([
                ft.CircleAvatar(content=ft.Icon(ft.Icons.ADD, color="white"), bgcolor="#2B5278", radius=24),
                ft.Text("История", size=11, color="#8E9BA8"),
            ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=3),
            on_click=open_create_story))
        for s in store.fresh_stories():
            stories_row.controls.append(ft.Container(
                content=ft.Column([
                    ft.Container(content=make_avatar_widget(s["author"], avatar_of(s["author"]), radius=22),
                                 border=ft.border.all(2, "#64B5F6"), border_radius=26, padding=2),
                    ft.Text(display_name(s["author"]), size=11, color="white", width=60, max_lines=1,
                            overflow=ft.TextOverflow.ELLIPSIS, text_align=ft.TextAlign.CENTER),
                ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=2),
                on_click=lambda e, sd=s: view_story(sd)))
        stories_bar = ft.Container(content=stories_row, bgcolor="#131C26",
                                   padding=ft.padding.symmetric(horizontal=14, vertical=8))

        chats_col = ft.ListView(expand=True, spacing=2, padding=10)
        unread = store.unread_counts(me())
        items = []
        for row in store.all("SELECT peer, created FROM chats"):
            last = store.last_message(row["peer"])
            items.append((last["ts"] if last else row["created"], row["peer"], last))
        items.sort(key=lambda x: x[0], reverse=True)

        def ask_delete(peer):
            def go():
                for rel in store.peer_files(peer):
                    cache_remove(rel)
                c = store.get_contact(peer)
                if c:
                    cache_remove(c.get("avatar_path"))
                store.delete_chat(peer)
                unsubscribe_peer(peer)
                render_chats_list()
            confirm("Удалить чат?", f"Чат с {display_name(peer)} и сохранённый ключ будут удалены.", go)

        if not items:
            chats_col.controls.append(ft.Container(
                content=ft.Column([
                    ft.Text("Пока нет чатов", size=18, color="#8E9BA8"),
                    ft.Text("Нажми + внизу, чтобы найти друга по @user", size=13, color="#5C6B7A"),
                ], horizontal_alignment=ft.CrossAxisAlignment.CENTER),
                padding=40, alignment=ft.alignment.center))
        for ts, peer, last in items:
            preview = "Чат создан" if last is None else msg_preview(last)
            right = [ft.Text(fmt_time(ts) if last else "", size=12, color="#8E9BA8")]
            n = unread.get(peer, 0)
            if n:
                right.append(ft.Container(content=ft.Text(str(n), size=11, color="white"), bgcolor="#2B5278",
                                          border_radius=10, padding=ft.padding.symmetric(horizontal=7, vertical=1)))
            chats_col.controls.append(ft.Container(
                content=ft.Row([
                    ft.Container(content=make_avatar_widget(peer, avatar_of(peer), radius=24),
                                 on_click=lambda e, p=peer: open_profile(p)),  # тап по аватарке = профиль
                    ft.Column([
                        ft.Row([ft.Text(display_name(peer), weight=ft.FontWeight.BOLD, size=16, expand=True,
                                        max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                                ft.Row(right, spacing=6)], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                        ft.Text(preview, size=14, color="#8E9BA8", max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                    ], expand=True, spacing=3),
                ], spacing=12),
                padding=12, border_radius=12, bgcolor="#131C26",
                on_click=lambda e, p=peer: render_chat_room(p),
                on_long_press=lambda e, p=peer: ask_delete(p)))

        page.floating_action_button = ft.FloatingActionButton(icon=ft.Icons.ADD, bgcolor="#2B5278",
                                                              on_click=open_search_dialog)
        page.add(header, stories_bar, chats_col)
        update_net_indicator()

    # ------------------------------------------------------------ вход / регистрация

    def render_auth_screen():
        state["screen"] = "auth"
        state["active_peer"] = None
        chat_view["list"] = None
        ui["net_dot"] = ui["net_label"] = None
        page.clean()
        page.floating_action_button = None
        is_reg = (state["auth_mode"] == "register")

        name_field = ft.TextField(label="Твой ник (например: Пользователь)", width=280, border_radius=12, visible=is_reg)
        nick_field = ft.TextField(label="@user (латиницей, например: user)", width=280, border_radius=12)
        pass_field = ft.TextField(label="Пароль от аккаунта", width=280, border_radius=12,
                                  password=True, can_reveal_password=True)
        err_text = ft.Text("", color="#EF5350", size=13, text_align=ft.TextAlign.CENTER)
        terms_cb = ft.Checkbox(value=False)
        terms_row = ft.Row([
            terms_cb,
            ft.Column([ft.Text("Я принимаю условия", size=12),
                       ft.TextButton("Пользовательское соглашение", on_click=lambda e: open_terms())], spacing=0),
        ], width=280, visible=is_reg)
        ring = ft.ProgressRing(width=22, height=22, stroke_width=3, visible=False)
        action_btn = ft.ElevatedButton("Создать аккаунт" if is_reg else "Войти в аккаунт", width=280, height=48,
                               bgcolor="#2B5278", color="white")

        def switch_mode(e):
            state["auth_mode"] = "login" if is_reg else "register"
            render_auth_screen()

        switch_btn = ft.TextButton("Уже есть аккаунт? Войти" if is_reg else "Нет аккаунта? Зарегистрироваться",
                                   on_click=switch_mode)

        def busy(text):
            err_text.value, err_text.color = text, "#64B5F6"
            ring.visible = True
            action_btn.disabled = True
            safe_update()

        def fail(text):
            err_text.value, err_text.color = text, "#EF5350"
            ring.visible = False
            action_btn.disabled = False
            safe_update()

        def finish_login():
            save_user()
            store.kv_set("identity", state["identity"])
            if terms_needed():
                render_terms_gate()
            else:
                enter_app()

        def do_auth(nick, pwd, name):  # фоновый поток: тут сеть и PBKDF2
            res = fetch_profiles([nick])
            if res == "ERROR":
                fail("Нет связи с сервером!")
                return
            existing = res.get(nick)

            if is_reg:
                if existing:
                    fail(f"@{nick} уже занят! Переключись на «Войти».")
                    return
                identity = generate_identity()
                state["identity"] = identity
                state["user"] = {"username": nick, "name": name, "auth": make_password_record(pwd),
                                 "key_blob": wrap_identity(identity, pwd, nick),
                                 "hide_online": False, "hide_search": False, "avatar_path": None,
                                 "terms_version": TERMS_VERSION, "terms_accepted_at": int(time.time())}
                if not publish_profile():
                    state["user"] = state["identity"] = None
                    fail("Не удалось зарегистрировать ник, попробуй ещё раз.")
                    return
                finish_login()
                return

            if not existing:
                fail("Неверный ник или пароль!")
                return
            if not existing.get("_valid"):
                fail("Профиль в реестре повреждён или подделан.")
                return
            if not verify_password(pwd, existing.get("auth", {})):
                fail("Неверный ник или пароль!")
                return
            try:
                identity = unwrap_identity(existing["key_blob"], pwd, nick)
                if identity["enc_pub"] != existing["enc_pub"] or identity["sign_pub"] != existing["sign_pub"]:
                    raise ValueError("key mismatch")
            except Exception:
                traceback.print_exc()
                fail("Не удалось восстановить ключи шифрования.")
                return
            avatar = store_contact_avatar("me", existing.get("avatar_b64"), None)
            state["identity"] = identity
            state["user"] = {"username": nick, "name": existing.get("name") or nick, "auth": existing["auth"],
                             "key_blob": existing["key_blob"], "hide_online": False,
                             "hide_search": bool(existing.get("privacy", {}).get("hide_search")),
                             "avatar_path": avatar,
                             "terms_version": (existing.get("terms") or {}).get("v"),
                             "terms_accepted_at": (existing.get("terms") or {}).get("ts")}
            finish_login()

        def submit_auth(e):
            nick = (nick_field.value or "").strip().lstrip("@").lower()
            pwd = (pass_field.value or "").strip()
            name = (name_field.value or "").strip()
            if not valid_nick(nick):
                fail("@user — минимум 3 латинские буквы или цифры!")
                return
            if len(pwd) < 6:
                fail("Пароль должен быть минимум 6 символов!")
                return
            if is_reg and not name:
                fail("Введи свой ник!")
                return
            if is_reg and not terms_cb.value:
                fail("Чтобы зарегистрироваться, прими Пользовательское соглашение.")
                return
            busy("Соединение с сервером...")
            page.run_thread(do_auth, nick, pwd, name)

        action_btn.on_click = submit_auth
        pass_field.on_submit = submit_auth

        page.add(ft.Container(
            content=ft.Column([
                ft.Text("🐱", size=60),
                ft.Text(f"CatChat {APP_VERSION}", size=30, weight=ft.FontWeight.BOLD),
                ft.Text("Для тех, кому надоел MAX", size=14, color="#8E9BA8"),
                ft.Container(height=10),
                name_field, nick_field, pass_field, terms_row, err_text, ring, action_btn, switch_btn,
                ft.Container(height=4),
                ft.Text(f"© {COMPANY_NAME}", size=11, color="#5C6B7A"),
            ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, alignment=ft.MainAxisAlignment.CENTER,
                scroll=ft.ScrollMode.AUTO),
            expand=True, alignment=ft.alignment.center))

    # ------------------------------------------------------------ старт

    if state["user"]:
        if terms_needed():
            render_terms_gate()
        else:
            enter_app()
    else:
        render_auth_screen()


def safe_main(page: ft.Page):
    """Если при запуске что-то упало — показываем ошибку в окне (и в консоли), а не пустой экран."""
    try:
        main(page)
    except Exception:
        err = traceback.format_exc()
        print(err)
        try:
            page.clean()
            page.bgcolor = "#0E1621"
            page.add(ft.Container(
                content=ft.Column([
                    ft.Text("CatChat: ошибка при запуске", size=18, weight=ft.FontWeight.BOLD, color="#EF5350"),
                    ft.Text("Скопируй этот текст и пришли разработчику:", size=12, color="#8E9BA8"),
                    ft.Text(err, selectable=True, size=11, color="white"),
                ], scroll=ft.ScrollMode.AUTO),
                padding=20, expand=True))
            page.update()
        except Exception:
            traceback.print_exc()


ft.app(target=safe_main)
