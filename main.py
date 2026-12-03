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
import subprocess
import sys
import threading
import time
import traceback
import urllib.error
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
APP_VERSION = "0.6.0"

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

# Ключ GIPHY (по приоритету):
#   1) в приложении: Настройки → GIF (GIPHY) — свой ключ, хранится на устройстве;
#   2) переменная окружения CATCHAT_GIPHY_KEY;
#   3) встроенный ключ CatChat ниже — работает у всех пользователей «из коробки».
# Ключ: https://developers.giphy.com/dashboard/ → Create an App → API.
GIPHY_DEFAULT_KEY = "0zR23g8Kiwmshm0b66qGnQsV0aKT0Cso"
GIPHY_API_KEY = (os.getenv("CATCHAT_GIPHY_KEY") or GIPHY_DEFAULT_KEY).strip()
_GIPHY_KEY_RE = re.compile(r"[A-Za-z0-9]{16,64}")


def clean_giphy_key(key):
    """Ключ GIPHY — 32 латинских символа/цифры. Заглушки и мусор считаем «ключа нет»."""
    key = (key or "").strip()
    return key if _GIPHY_KEY_RE.fullmatch(key) else ""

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
    t += ("\nПоиск GIF (если вы указали ключ GIPHY) выполняется через сервис GIPHY: он получает ваш поисковый "
          "запрос и IP-адрес и действует по собственным правилам.\n")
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

WALL_REL = "wallpapers"  # свои фоны — отдельно от cache/, чтобы не пропадали при выходе из аккаунта
os.makedirs(os.path.join(STORAGE_DIR, WALL_REL), exist_ok=True)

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


RUNTIME = {"time_24h": True}  # меняется в Настройки → Чаты


def fmt_time(ts):
    try:
        dt = datetime.fromtimestamp(ts)
        if RUNTIME["time_24h"]:
            return dt.strftime("%H:%M")
        return f"{dt.hour % 12 or 12}:{dt.minute:02d} {'AM' if dt.hour < 12 else 'PM'}"
    except Exception:
        return ""


_WEEKDAYS = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]
_MONTHS = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября",
           "ноября", "декабря"]


def day_key(ts):
    try:
        return datetime.fromtimestamp(ts).strftime("%Y-%m-%d")
    except Exception:
        return ""


def fmt_day(ts):
    """«Сегодня», «Вчера», «5 марта» или «5 марта 2025» — для разделителей в чате."""
    try:
        d = datetime.fromtimestamp(ts).date()
    except Exception:
        return ""
    today = datetime.now().date()
    delta = (today - d).days
    if delta == 0:
        return "Сегодня"
    if delta == 1:
        return "Вчера"
    text = f"{d.day} {_MONTHS[d.month - 1]}"
    return text if d.year == today.year else f"{text} {d.year}"


def fmt_list_time(ts):
    """Время в списке чатов: сегодня — ЧЧ:ММ, на этой неделе — день недели, иначе дата."""
    try:
        dt = datetime.fromtimestamp(ts)
    except Exception:
        return ""
    delta = (datetime.now().date() - dt.date()).days
    if delta <= 0:
        return fmt_time(ts)
    if delta < 7:
        return _WEEKDAYS[dt.weekday()]
    return dt.strftime("%d.%m.%y")


def fmt_size(n):
    try:
        n = int(n)
    except Exception:
        return ""
    if n < 1024:
        return f"{n} Б"
    if n < 1024 * 1024:
        return f"{n / 1024:.0f} КБ"
    return f"{n / 1024 / 1024:.1f} МБ"


def is_emoji_only(text, max_count=3):
    """True, если сообщение — 1–3 эмодзи (их показываем крупно, как в Telegram)."""
    t = (text or "").replace(" ", "")
    if not t or len(t) > 24:
        return False
    count = 0
    for ch in t:
        o = ord(ch)
        if o in (0x200D, 0xFE0F, 0xFE0E, 0x20E3) or 0x1F3FB <= o <= 0x1F3FF:
            continue  # склейки, вариации, цвет кожи
        if o >= 0x1F000 or 0x2600 <= o <= 0x27BF or 0x2190 <= o <= 0x21FF or 0x2B00 <= o <= 0x2BFF \
                or o in (0x203C, 0x2049, 0x00A9, 0x00AE, 0x2122, 0x231A, 0x231B, 0x23F0, 0x23F3):
            if 0x1F1E6 <= o <= 0x1F1FF:  # флаг — две буквы-региона
                count += 0.5
            else:
                count += 1
            continue
        return False
    return 0 < count <= max_count


def msg_preview(m):
    t = m.get("type")
    if t == "image":
        return "📷 Фотография"
    if t == "gif":
        return "🎞 GIF"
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
            ccols = {r["name"] for r in self.db.execute("PRAGMA table_info(contacts)").fetchall()}
            if "bio" not in ccols:  # «О себе» из профиля собеседника (v0.6)
                self.db.execute("ALTER TABLE contacts ADD COLUMN bio TEXT")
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

    def save_contact(self, nick, name, enc_pub, sign_pub, avatar_path, bio=None):
        self.run("INSERT OR REPLACE INTO contacts(nick, name, enc_pub, sign_pub, avatar_path, updated, bio) "
                 "VALUES (?, ?, ?, ?, ?, ?, ?)", (nick, name, enc_pub, sign_pub, avatar_path, time.time(), bio))

    def message_count(self, peer=None):
        if peer:
            return (self.one("SELECT COUNT(*) AS n FROM messages WHERE peer=?", (peer,)) or {}).get("n", 0)
        return (self.one("SELECT COUNT(*) AS n FROM messages") or {}).get("n", 0)

    def all_files(self):
        """Все вложения чатов (без «Моих GIF»)."""
        rows = self.all("SELECT file_path FROM messages WHERE file_path IS NOT NULL "
                        "AND file_path NOT IN (SELECT path FROM gifs)")
        return [r["file_path"] for r in rows]

    def clear_all_gifs(self):
        self.run("DELETE FROM gifs")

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


class GiphyError(Exception):
    """Понятное пользователю описание, почему не загрузились GIF."""


def giphy_search(query, api_key, limit=30):
    """Блокирующий вызов (только из фонового потока). [{preview, still, url}] — url подобран под лимит размера.
    Бросает GiphyError с понятным текстом (неверный ключ, лимит, нет сети)."""
    api_key = clean_giphy_key(api_key)
    if not api_key:
        raise GiphyError("Ключ GIPHY не задан. Добавь его в Настройки → GIF (GIPHY).")
    params = {"api_key": api_key, "limit": limit, "rating": "pg-13"}
    if query:
        params["q"] = query
        params["lang"] = "ru" if re.search(r"[а-яё]", query.lower()) else "en"
    url = ("https://api.giphy.com/v1/gifs/" + ("search" if query else "trending") + "?" +
           urllib.parse.urlencode(params))
    try:
        raw = _http_get(url, timeout=12)
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise GiphyError("GIPHY отклонил ключ (ошибка %d). Проверь, что скопирован API-ключ целиком." % e.code)
        if e.code == 429:
            raise GiphyError("Лимит запросов GIPHY исчерпан — подожди немного (у бесплатного ключа ~100 в час).")
        raise GiphyError(f"GIPHY ответил ошибкой {e.code}. Попробуй позже.")
    except (urllib.error.URLError, TimeoutError, OSError):
        raise GiphyError("Нет доступа к api.giphy.com. Проверь интернет (в некоторых странах GIPHY "
                         "открывается только через VPN).")
    try:
        data = json.loads(raw.decode("utf-8"))
    except Exception:
        raise GiphyError("GIPHY вернул непонятный ответ.")
    out = []
    for item in data.get("data", []) or []:
        im = item.get("images") or {}

        def rurl(key):
            return (im.get(key) or {}).get("url")

        still = rurl("fixed_width_small_still") or rurl("fixed_width_still") or rurl("fixed_height_still")
        preview = rurl("fixed_width_small") or rurl("preview_gif") or rurl("fixed_width_downsampled") or still
        send = None
        for key in ("fixed_width", "downsized", "fixed_height", "fixed_width_downsampled",
                    "fixed_height_downsampled", "fixed_width_small", "fixed_height_small", "preview_gif"):
            r = im.get(key) or {}
            try:
                size = int(r.get("size") or 0)
            except (TypeError, ValueError):
                size = 0
            if r.get("url") and 0 < size <= MAX_FILE_BYTES:
                send = r["url"]
                break
        if preview and send:
            out.append({"preview": preview, "still": still or preview, "url": send})
    return out


def _is_giphy_host(url):
    host = (urllib.parse.urlparse(url).hostname or "").lower()
    # раньше хватало endswith("giphy.com") — его проходил бы и «evilgiphy.com»
    return host == "giphy.com" or host.endswith(".giphy.com")


def giphy_download(url):
    try:
        if not _is_giphy_host(url):
            return None
        data = _http_get(url, limit=MAX_FILE_BYTES)
    except Exception:
        traceback.print_exc()
        return None
    return data if data.startswith(b"GIF8") and len(data) <= MAX_FILE_BYTES else None


def open_external(path):
    """Открыть файл программой по умолчанию (только ПК). True при успехе."""
    try:
        if sys.platform.startswith("win"):
            os.startfile(path)  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])
        return True
    except Exception:
        traceback.print_exc()
        return False


# =====================================================================
#  ОФОРМЛЕНИЕ: темы, акцентные цвета, фоны
# =====================================================================
THEMES = {
    "night": {"name": "Ночь", "mode": "dark", "bg": "#0E1621", "panel": "#17212B", "card": "#152130",
              "hover": "#1C2B3C", "input": "#0F1A26", "text": "#FFFFFF", "muted": "#8E9BA8", "faint": "#5C6B7A",
              "bubble_in": "#182533", "divider": "#1F2C3A"},
    "amoled": {"name": "AMOLED", "mode": "dark", "bg": "#000000", "panel": "#0B0B0E", "card": "#101014",
               "hover": "#1A1A20", "input": "#141418", "text": "#FFFFFF", "muted": "#9A9AA5", "faint": "#5F5F6A",
               "bubble_in": "#1A1A1F", "divider": "#1C1C22"},
    "dusk": {"name": "Сумерки", "mode": "dark", "bg": "#15131F", "panel": "#1E1B2C", "card": "#1F1C2E",
             "hover": "#29253B", "input": "#17151F", "text": "#FFFFFF", "muted": "#A39DB8", "faint": "#6B6582",
             "bubble_in": "#262238", "divider": "#2A2640"},
    "light": {"name": "Светлая", "mode": "light", "bg": "#EEF2F6", "panel": "#FFFFFF", "card": "#FFFFFF",
              "hover": "#F2F5F9", "input": "#F0F3F7", "text": "#0F1720", "muted": "#667384", "faint": "#9AA5B1",
              "bubble_in": "#FFFFFF", "divider": "#E1E7EE"},
}
# акцент: (основной, исходящее сообщение в тёмной теме, исходящее в светлой)
ACCENTS = {
    "blue": ("#3E8EDE", "#2B5278", "#D3E7FF"),
    "violet": ("#8E6CEF", "#4A3A84", "#E5DCFF"),
    "green": ("#2FB67C", "#1E5A43", "#D5F4E1"),
    "pink": ("#E05A9C", "#76304F", "#FFDCEB"),
    "orange": ("#F08A24", "#7A4716", "#FFE5CB"),
    "teal": ("#1FB5C4", "#155D66", "#D0F3F6"),
}
WALLPAPERS = {
    "ocean": ("Океан", ["#0F2027", "#203A43", "#2C5364"]),
    "night": ("Ночное небо", ["#141E30", "#243B55"]),
    "aurora": ("Сияние", ["#0B3D3A", "#1F6E5C", "#3A2C6B"]),
    "sunset": ("Закат", ["#3A1C71", "#D76D77", "#FFAF7B"]),
    "berry": ("Ягоды", ["#42275A", "#734B6D"]),
    "forest": ("Лес", ["#134E5E", "#71B280"]),
    "peach": ("Персик", ["#FFDDE1", "#EE9CA7"]),
    "sky": ("Небо", ["#E0EAFC", "#CFDEF3"]),
}
AVATAR_GRADIENTS = [("#FF8A65", "#E64A19"), ("#BA68C8", "#7B1FA2"), ("#4FC3F7", "#0288D1"),
                    ("#81C784", "#388E3C"), ("#FFD54F", "#F57F17"), ("#F06292", "#C2185B"),
                    ("#4DB6AC", "#00796B"), ("#7986CB", "#303F9F")]
DEFAULT_PREFS = {
    "notify": True,           # всплывающие уведомления о новых сообщениях
    "notify_preview": True,   # показывать текст сообщения в уведомлении
    "title_badge": True,      # число непрочитанных в заголовке окна (ПК)
    "enter_sends": True,      # Enter — отправить, Shift+Enter — новая строка (иначе Ctrl+Enter)
    "send_typing": True,      # показывать собеседнику «печатает…»
    "send_read": True,        # отправлять отметки о прочтении (синие галочки)
    "time_24h": True,
    "photo_quality": "standard",  # eco | standard | high
    "big_emoji": True,        # сообщение из 1–3 эмодзи — крупно
    "downloads_dir": None,
}
PHOTO_QUALITY = {"eco": ("Экономия", 900, 70), "standard": ("Стандарт", 1280, 78), "high": ("Высокое", 1920, 86)}
BIO_MAX = 140

DEFAULT_APPEARANCE = {"theme": "night", "accent": "blue", "wallpaper": "none", "wall_path": None,
                      "wall_dim": 0.25, "wall_blur": 0, "wall_in_list": False, "font_size": 15}


# =====================================================================
#  ПРИЛОЖЕНИЕ
# =====================================================================
def main(page: ft.Page):
    page.title = "CatChat"
    page.padding = 0
    is_mobile = page.platform in (ft.PagePlatform.ANDROID, ft.PagePlatform.IOS, ft.PagePlatform.ANDROID_TV)
    is_desktop = (not page.web) and not is_mobile
    TOP_PAD = 34 if is_mobile else 10  # место под статус-бар телефона
    if is_desktop:
        try:
            page.window.width = 480
            page.window.height = 820
            page.window.min_width = 360
            page.window.min_height = 560
        except Exception:
            pass

    # ------------------------------------------------------------ оформление
    appearance = dict(DEFAULT_APPEARANCE)
    appearance.update(store.kv_get("appearance") or {})
    prefs = dict(DEFAULT_PREFS)
    prefs.update(store.kv_get("prefs") or {})
    RUNTIME["time_24h"] = bool(prefs.get("time_24h", True))
    T: dict[str, Any] = {}

    def set_pref(key, value):
        prefs[key] = value
        store.kv_set("prefs", prefs)
        if key == "time_24h":
            RUNTIME["time_24h"] = bool(value)
        if key == "title_badge":
            update_title()

    def update_title():
        """(3) CatChat — число непрочитанных в заголовке окна/вкладки."""
        try:
            n = sum(store.unread_counts(me()).values()) if state.get("user") and prefs.get("title_badge") else 0
            title = f"({n}) CatChat" if n else "CatChat"
            if page.title != title:
                page.title = title
                page.update()
        except Exception:
            pass

    def apply_theme():
        th = THEMES.get(appearance.get("theme")) or THEMES["night"]
        acc = ACCENTS.get(appearance.get("accent")) or ACCENTS["blue"]
        dark = th["mode"] == "dark"
        T.clear()
        T.update(th)
        T["dark"] = dark
        T["accent"] = acc[0]
        T["bubble_out"] = acc[1] if dark else acc[2]
        T["bubble_out_text"] = "#FFFFFF" if dark else "#0F1720"
        T["link"] = "#64B5F6" if dark else acc[0]
        T["online"] = "#3DDC84"
        T["danger"] = "#EF5350"
        page.theme_mode = ft.ThemeMode.DARK if dark else ft.ThemeMode.LIGHT
        page.theme = ft.Theme(color_scheme_seed=acc[0])
        page.dark_theme = ft.Theme(color_scheme_seed=acc[0])
        page.bgcolor = th["bg"]

    def save_appearance():
        store.kv_set("appearance", appearance)

    apply_theme()
    page.update()
    print("[catchat] окно создано, строю интерфейс…")

    # ------------------------------------------------------------ состояние
    state: dict[str, Any] = {
        "user": store.kv_get("user"),
        "identity": store.kv_get("identity"),
        "screen": "auth",          # auth | terms | chats | chat | profile | settings | appearance
        "active_peer": None,
        "profile_nick": None,
        "profile_back": None,
        "client": None,
        "queue": None,
        "net": "offline",          # online | connecting | offline
        "auth_mode": "register",
        "peer_online": {},
        "key_alerts": set(),
        "chat_filter": "",
    }
    if not (state["user"] and state["identity"]):
        state["user"] = state["identity"] = None

    device_id = store.kv_get("device_id")
    if not device_id:
        device_id = uuid.uuid4().hex[:10]
        store.kv_set("device_id", device_id)

    ui: dict[str, Any] = {"net_dot": None, "net_label": None}
    chat_view: dict[str, Any] = {"list": None, "peer": None, "ticks": {}, "status": None,
                                 "avatar_box": None, "name_lbl": None, "last_day": None}
    typing_until = {}
    typing_sent = {}  # ник -> время последней отправки
    mid_lock = threading.Lock()
    mid_map, mid_done = {}, set()

    # Экраны перерисовываются и из UI, и из фоновых потоков (входящие, истории, профили).
    render_lock = threading.RLock()

    def locked(fn):
        def wrapper(*a, **kw):
            with render_lock:
                return fn(*a, **kw)
        wrapper.__name__ = fn.__name__
        return wrapper

    list_timer = {"t": None}

    def refresh_chats_list():
        """Для фоновых потоков: перерисовывает список ТОЛЬКО если пользователь сейчас на нём.
        Пачка событий (статусы, истории при подключении) склеивается в одну перерисовку."""
        def run():
            list_timer["t"] = None
            with render_lock:
                if state["screen"] == "chats":
                    render_chats_list()
        t = list_timer["t"]
        if t is not None:
            t.cancel()
        list_timer["t"] = threading.Timer(0.35, run)
        list_timer["t"].daemon = True
        list_timer["t"].start()

    # ------------------------------------------------------------ общие помощники

    def safe_update():
        try:
            page.update()
        except Exception:
            pass

    def offstage_controls():
        """Список page.overlay. Flet 0.28 сам из него ничего не удаляет — каждый открытый диалог/уведомление
        оставался там навсегда (вместе с картинками) и приложение со временем тормозило."""
        try:
            return page.overlay
        except Exception:
            return None

    def drop_from_overlay(ctrl, delay=0.8):
        def go():
            ov = offstage_controls()
            if ov is not None and ctrl in ov:
                try:
                    ov.remove(ctrl)
                    safe_update()
                except Exception:
                    pass
        tm = threading.Timer(delay, go)
        tm.daemon = True
        tm.start()

    snacks = []

    def show_notify(text, error=False):
        try:
            sb = ft.SnackBar(ft.Text(text, color="white"), bgcolor="#C62828" if error else T["bubble_out"]
                             if T["dark"] else "#2B3A4A", behavior=ft.SnackBarBehavior.FLOATING,
                             shape=ft.RoundedRectangleBorder(radius=12), duration=3500)
            snacks.append(sb)
            while len(snacks) > 3:
                drop_from_overlay(snacks.pop(0), delay=0)
            page.open(sb)
        except Exception:
            traceback.print_exc()

    dialogs = []  # стек открытых диалогов: во Flet 0.28 закрывать нужно конкретный объект

    def forget_dialog(dlg):
        if dlg in dialogs:
            dialogs.remove(dlg)
        drop_from_overlay(dlg)

    def open_dialog(dlg):
        dlg.on_dismiss = lambda e, d=dlg: forget_dialog(d)
        dlg.bgcolor = T["panel"]
        dlg.shape = ft.RoundedRectangleBorder(radius=20)
        dialogs.append(dlg)
        page.open(dlg)

    def close_dialog():
        if dialogs:
            page.close(dialogs.pop())

    def me():
        return state["user"]["username"]

    def display_name(nick):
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

    def img_src(rel):
        """Параметры источника для ft.Image. На ПК и телефоне — путь к файлу (картинка не гоняется через сокет
        в base64, это и было главной причиной тормозов на больших чатах), в веб-режиме — base64."""
        if not rel:
            return None
        p = abs_path(rel)
        if not os.path.exists(p):
            return None
        if not page.web:
            return {"src": p}
        b64 = file_b64(rel)
        return {"src_base64": b64} if b64 else None

    def file_image(rel, width=None, height=None, fit=None, radius=None):
        src = img_src(rel)
        if not src:
            return None
        return ft.Image(**src, width=width, height=height, fit=fit or ft.ImageFit.CONTAIN, border_radius=radius,
                        gapless_playback=True,
                        error_content=ft.Icon(ft.Icons.BROKEN_IMAGE_OUTLINED, color=T["muted"]))

    def initials(nick):
        name = display_name(nick).strip()
        return (name[:1] or "?").upper()

    def avatar_gradient(nick):
        h = int(hashlib.md5(nick.encode("utf-8")).hexdigest()[:4], 16)
        a, b = AVATAR_GRADIENTS[h % len(AVATAR_GRADIENTS)]
        return ft.LinearGradient(begin=ft.alignment.top_left, end=ft.alignment.bottom_right, colors=[a, b])

    def make_avatar_widget(nick, rel_path=None, radius=24, online=None):
        d = radius * 2
        img = file_image(rel_path, width=d, height=d, fit=ft.ImageFit.COVER) if rel_path else None
        if img:
            core = ft.Container(content=img, width=d, height=d, border_radius=radius,
                                clip_behavior=ft.ClipBehavior.ANTI_ALIAS)
        else:
            core = ft.Container(content=ft.Text(initials(nick), size=max(11, int(radius * 0.8)),
                                                weight=ft.FontWeight.BOLD, color="white"),
                                width=d, height=d, border_radius=radius, alignment=ft.alignment.center,
                                gradient=avatar_gradient(nick))
        if online is None:
            return core
        dot = max(10, int(radius * 0.42))
        return ft.Stack([core, ft.Container(width=dot, height=dot, border_radius=dot / 2, bgcolor=T["online"],
                                            border=ft.border.all(2, T["panel"]), right=0, bottom=0,
                                            visible=bool(online))], width=d, height=d)

    def icon_btn(icon, on_click, tooltip=None, color=None, size=22):
        return ft.IconButton(icon=icon, icon_color=color or T["muted"], icon_size=size, tooltip=tooltip,
                             on_click=on_click)

    def top_bar(controls, height_pad=8):
        return ft.Container(
            content=ft.Row(controls, spacing=4, vertical_alignment=ft.CrossAxisAlignment.CENTER),
            bgcolor=T["panel"],
            padding=ft.padding.only(left=6, right=8, top=TOP_PAD, bottom=height_pad),
            shadow=ft.BoxShadow(blur_radius=8, color=ft.Colors.with_opacity(0.18 if T["dark"] else 0.08, "black"),
                                offset=ft.Offset(0, 2)),
        )

    def primary_button(text, on_click=None, icon=None, width=None, height=46, danger=False):
        return ft.ElevatedButton(
            text, icon=icon, on_click=on_click, width=width, height=height,
            bgcolor=T["danger"] if danger else T["accent"], color="white",
            style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=14), elevation=0))

    def text_field(**kw):
        kw.setdefault("border_radius", 14)
        kw.setdefault("filled", True)
        kw.setdefault("bgcolor", T["input"])
        kw.setdefault("border_color", "transparent")
        kw.setdefault("focused_border_color", T["accent"])
        kw.setdefault("cursor_color", T["accent"])
        kw.setdefault("color", T["text"])
        return ft.TextField(**kw)

    def confirm(title, text, on_yes, yes_text="Да", danger=True):
        def yes(e):
            close_dialog()
            on_yes()
        open_dialog(ft.AlertDialog(
            title=ft.Text(title, weight=ft.FontWeight.BOLD), content=ft.Text(text, color=T["muted"]),
            actions=[ft.TextButton("Отмена", on_click=lambda e: close_dialog()),
                     ft.ElevatedButton(yes_text, on_click=yes, bgcolor=T["danger"] if danger else T["accent"],
                                       color="white")]))

    # ------------------------------------------------------------ полноэкранный слой (фото, истории)
    # Раньше фото открывалось диалогом ПОВЕРХ диалога профиля: page.close(профиль) + page.open(фото) в одном
    # обработчике. Во Flet 0.28 новый AlertDialog при открытии сам «закрывает предыдущий» (Navigator.pop),
    # пока старый ещё в анимации закрытия — из-за двойного pop снимался не тот маршрут, и окно «зависало»
    # (затемнение оставалось, кнопки не нажимались). Теперь профиль — отдельный экран, а фото/истории
    # показываются слоем в page.overlay: никаких диалогов друг на друге.
    layer = {"ctrl": None, "fab": None}

    def show_layer(body, bg_opacity=0.96):
        close_layer(update=False)
        ctrl = ft.Container(content=body, left=0, top=0, right=0, bottom=0,
                            bgcolor=ft.Colors.with_opacity(bg_opacity, "#000000"))
        fab = page.floating_action_button
        if fab is not None:
            layer["fab"] = fab
            fab.visible = False  # FAB у Scaffold рисуется поверх body — прячем, пока слой открыт
        layer["ctrl"] = ctrl
        page.overlay.append(ctrl)
        safe_update()

    def close_layer(update=True):
        ctrl = layer["ctrl"]
        layer["ctrl"] = None
        if ctrl is not None and ctrl in page.overlay:
            page.overlay.remove(ctrl)
        fab = layer["fab"]
        layer["fab"] = None
        if fab is not None:
            fab.visible = True
        if update:
            safe_update()

    def layer_button(icon, on_click, tooltip=None):
        return ft.IconButton(icon=icon, icon_color="white", tooltip=tooltip, on_click=on_click,
                             style=ft.ButtonStyle(bgcolor=ft.Colors.with_opacity(0.12, "white")))

    # ------------------------------------------------------------ контакты (TOFU)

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
        bio = str(profile.get("bio") or "")[:BIO_MAX] or None
        if old is None:
            avatar = store_contact_avatar(nick, profile.get("avatar_b64"), None)
            store.save_contact(nick, name, profile["enc_pub"], profile["sign_pub"], avatar, bio)
            return "new"
        if old["enc_pub"] != profile["enc_pub"] or old["sign_pub"] != profile["sign_pub"]:
            state["key_alerts"].add(nick)
            return "changed"
        avatar = store_contact_avatar(nick, profile.get("avatar_b64"), old["avatar_path"])
        store.save_contact(nick, name, old["enc_pub"], old["sign_pub"], avatar, bio)
        return "same"

    def get_peer_keys(nick):
        c = store.get_contact(nick)
        if c:
            return c
        res = fetch_profiles([nick])
        if res == "ERROR":
            return "ERROR"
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
                show_notify(f"⚠ У {display_name(nick)} изменился ключ шифрования! Сверь отпечатки.", error=True)
        refresh_chats_list()
        if state["screen"] == "chat" and state["active_peer"]:
            update_peer_ui(state["active_peer"])

    # ------------------------------------------------------------ индикатор сети и статусы

    def update_net_indicator():
        if ui["net_dot"] is None or state["screen"] != "chats":
            return
        net = str(state["net"])
        ui["net_dot"].bgcolor = {"online": T["online"], "connecting": "#FFA726"}.get(net, T["danger"])
        ui["net_label"].value = {"online": "в сети", "connecting": "подключение…"}.get(net, "нет соединения")
        safe_update()

    def refresh_chat_status():
        lbl = chat_view["status"]
        peer = chat_view["peer"]
        if lbl is None or state["screen"] != "chat" or not peer:
            return
        if typing_until.get(peer, 0) > time.time():
            lbl.value, lbl.color = "печатает…", T["link"]
        elif state["peer_online"].get(peer):
            lbl.value, lbl.color = "в сети", T["online"]
        else:
            lbl.value, lbl.color = "не в сети", T["muted"]
        safe_update()

    def tick_style(status):
        muted = ft.Colors.with_opacity(0.6, T["bubble_out_text"])
        return {
            ST_PENDING: (ft.Icons.SCHEDULE, muted),
            ST_SENT: (ft.Icons.DONE, muted),
            ST_DELIVERED: (ft.Icons.DONE_ALL, muted),
            ST_READ: (ft.Icons.DONE_ALL, "#4FC3F7" if T["dark"] else T["accent"]),
        }.get(status, (ft.Icons.DONE, muted))

    def update_tick(msg_id, status):
        icon = chat_view["ticks"].get(msg_id)
        if icon is not None:
            icon.name, icon.color = tick_style(status)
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
        if not prefs.get("send_typing", True):
            return  # приватность: Настройки → Конфиденциальность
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
            online = False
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
                topics += [(t_status(peer), 1), (t_story(peer), 0), (t_registry(peer), 1)]
            client.subscribe(topics)
            publish_status(True)
            update_net_indicator()

        def on_disconnect(client, userdata, disconnect_flags=None, reason_code=None, properties=None):
            if state["client"] is client:
                state["net"] = "connecting"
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

        # Раньше client_id был одинаковым на всех устройствах (catchat_v3_<ник>): если войти с ПК и телефона
        # одновременно, брокер выкидывал одно устройство при подключении другого — и так по кругу.
        client = new_client(f"catchat_v3_{my_nick}_{device_id}", persistent=True)
        client.will_set(t_status(my_nick), json.dumps({"online": False, "ts": int(time.time())}), qos=1, retain=True)
        client.reconnect_delay_set(1, 30)
        client.on_connect, client.on_disconnect = on_connect, on_disconnect
        client.on_message, client.on_publish = on_message, on_publish
        state["net"] = "connecting"
        state["client"] = client
        client.connect_async(MQTT_HOST, MQTT_PORT, MQTT_KEEPALIVE)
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
            online = bool(json.loads(payload.decode("utf-8")).get("online"))
        except Exception:
            return
        changed = state["peer_online"].get(nick) != online
        state["peer_online"][nick] = online
        refresh_chat_status()
        if changed:
            refresh_chats_list()  # зелёная точка на аватарке в списке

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
        tm = threading.Timer(TYPING_TTL + 0.3, refresh_chat_status)
        tm.daemon = True
        tm.start()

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
        if not payload or not valid_nick(nick) or nick == me() or not store.get_contact(nick):
            return
        try:
            prof = json.loads(payload.decode("utf-8"))
            if not isinstance(prof, dict) or prof.get("username") != nick or not verify_profile(prof):
                return
        except Exception:
            return
        if pin_contact(prof) == "changed":
            show_notify(f"⚠ У {display_name(nick)} изменился ключ шифрования! Сверь отпечатки.", error=True)
        update_peer_ui(nick)

    def handle_story(author, payload):
        if not valid_nick(author):
            return
        old = store.get_story(author)
        if not payload:
            if old:
                cache_remove(old.get("media_path"))
            store.delete_story(author)
        else:
            if payload[:1] == b"{":
                story, data = json.loads(payload.decode("utf-8")), b""
            else:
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
                name = f"story_{author}_{story['sha'][:12]}{ext}"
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
        if contact == "ERROR":
            q_now = state["queue"]
            if tries < 5 and q_now is not None:
                tm = threading.Timer(8.0, lambda: q_now.put(("inbox", payload, tries + 1)))
                tm.daemon = True
                tm.start()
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
        if not valid_msg_id(msg_id):
            return
        if store.has_message(msg_id):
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
        else:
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
            append_bubble(msg)
            if prefs.get("send_read", True):
                send_ack(sender, msg_id, "read")
        else:
            if prefs.get("notify", True):
                body = msg_preview(msg)[:40] if prefs.get("notify_preview", True) else "новое сообщение"
                show_notify(f"💬 {display_name(sender)}: {body}")
            refresh_chats_list()
            update_title()

    # ------------------------------------------------------------ отправка сообщений

    def send_outgoing(peer, mtype, text=None, filename=None, data=b""):
        contact = store.get_contact(peer)
        if not contact:
            show_notify("Нет ключей собеседника. Найди его заново через поиск.", error=True)
            return False
        if not state["client"]:
            show_notify("Нет соединения — не отправлено", error=True)
            return False
        msg_id = uuid.uuid4().hex
        now = time.time()
        meta = {"text": text} if mtype == "text" else {"filename": filename}
        env = build_message_envelope(state["identity"], me(), peer, contact["enc_pub"], msg_id, mtype,
                                     pack_frame(meta, data), now)
        payload = json.dumps(env).encode("utf-8")
        if len(payload) > 1_000_000:
            show_notify("Слишком большое вложение", error=True)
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
        store.add_message(msg)

        info = publish_raw(t_inbox(peer), payload, qos=1)
        if info is None:
            store.delete_message(msg_id)
            cache_remove(file_path)
            show_notify("Нет соединения — не отправлено", error=True)
            return False
        track_publish(info, msg_id)
        if state["screen"] == "chat" and state["active_peer"] == peer and chat_view["list"] is not None:
            append_bubble(msg)
        return True

    def handle_chat_file(path, name):
        peer = state["active_peer"]
        if not peer:
            return
        ext = os.path.splitext(name)[1].lower()
        try:
            size = os.path.getsize(path)
        except Exception:
            show_notify("Не удалось прочитать файл", error=True)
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
            _, side, q = PHOTO_QUALITY.get(prefs.get("photo_quality"), PHOTO_QUALITY["standard"])
            data = compress_image_bytes(path, max_size=side, quality=q)
            for side2, q2 in ((1280, 78), (900, 72), (700, 65)):  # должно влезть в лимит брокера
                if not data or len(data) <= MAX_FILE_BYTES:
                    break
                data = compress_image_bytes(path, max_size=min(side, side2), quality=min(q, q2))
            if not data:
                show_notify("Ошибка обработки фото", error=True)
                return
            send_outgoing(peer, "image", filename=safe_filename(name), data=data)
            return

        if size > MAX_FILE_BYTES:
            label = {"gif": "GIF", "video": "Видео"}.get(kind, "Файл")
            extra = " — лимит MQTT-брокера" if kind == "video" else ""
            show_notify(f"{label} слишком большой (макс {MAX_FILE_BYTES // 1000} КБ){extra}", error=True)
            return
        try:
            with open(path, "rb") as f:
                data = f.read()
        except Exception:
            traceback.print_exc()
            show_notify("Не удалось прочитать файл", error=True)
            return
        if kind == "gif" and not data.startswith(b"GIF8"):
            kind = "file"  # файл с расширением .gif, но не GIF — получатель такой отбросил бы
        send_outgoing(peer, kind, filename=safe_filename(name), data=data)

    def downloads_dir():
        d = prefs.get("downloads_dir")
        return d if d and os.path.isdir(d) else DOWNLOADS_DIR

    def save_to_downloads(rel, filename):
        try:
            target = downloads_dir()
            os.makedirs(target, exist_ok=True)
            dst = unique_path(target, safe_filename(filename))
            shutil.copyfile(abs_path(rel), dst)
            show_notify(f"Сохранено: {dst}")
        except Exception:
            traceback.print_exc()
            show_notify("Ошибка сохранения файла", error=True)

    def open_file_external(rel):
        if not rel or not os.path.exists(abs_path(rel)):
            show_notify("Файл не найден", error=True)
            return
        if not open_external(abs_path(rel)):
            show_notify("Не удалось открыть файл", error=True)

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
            show_notify("Не удалось сохранить GIF", error=True)

    # ------------------------------------------------------------ просмотр фото / GIF / видео

    def open_image(rel, fname=None, gif=False, title=None, subtitle=None):
        src = img_src(rel)
        if not src:
            show_notify("Файл не найден", error=True)
            return
        fname = fname or os.path.basename(rel).split("_", 1)[-1]
        img = ft.Image(**src, fit=ft.ImageFit.CONTAIN, gapless_playback=True,
                       error_content=ft.Icon(ft.Icons.BROKEN_IMAGE_OUTLINED, color="white54", size=48))
        viewer = ft.InteractiveViewer(content=ft.Container(content=img, alignment=ft.alignment.center, expand=True),
                                      min_scale=1, max_scale=8, boundary_margin=40, expand=True)
        buttons = []
        if gif:
            buttons.append(layer_button(ft.Icons.BOOKMARK_ADD_OUTLINED, lambda e: save_gif_to_library(rel),
                                        "В «Мои GIF»"))
        if is_desktop:
            buttons.append(layer_button(ft.Icons.OPEN_IN_NEW, lambda e: open_file_external(rel), "Открыть в программе"))
        buttons.append(layer_button(ft.Icons.DOWNLOAD, lambda e: save_to_downloads(rel, fname), "Сохранить"))
        buttons.append(layer_button(ft.Icons.CLOSE, lambda e: close_layer(), "Закрыть (Esc)"))
        head = [ft.Column([ft.Text(title or ("GIF" if gif else "Фото"), color="white", size=16,
                                   weight=ft.FontWeight.BOLD, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                           ft.Text(subtitle or "Колесо мыши / щипок — масштаб", color="white60", size=11)],
                          spacing=0, expand=True)]
        show_layer(ft.Stack([
            ft.Container(content=viewer, left=0, top=0, right=0, bottom=0,
                         padding=ft.padding.only(top=TOP_PAD + 56, bottom=16, left=8, right=8)),
            ft.Container(content=ft.Row(head + buttons, spacing=6), left=0, right=0, top=0,
                         padding=ft.padding.only(left=16, right=10, top=TOP_PAD, bottom=10),
                         gradient=ft.LinearGradient(begin=ft.alignment.top_center, end=ft.alignment.bottom_center,
                                                    colors=["#CC000000", "#00000000"])),
        ]))

    def video_widget(rel, width, height):
        """Плеер из пакета flet-video (работает в собранном приложении). None, если пакета нет."""
        if ftv is None or not rel or not os.path.exists(abs_path(rel)):
            return None
        try:
            return ft.Container(
                content=ftv.Video(expand=True, playlist=[ftv.VideoMedia(abs_path(rel))], autoplay=True,
                                  show_controls=True),
                width=width, height=height, bgcolor="black", border_radius=16,
                clip_behavior=ft.ClipBehavior.ANTI_ALIAS)
        except Exception:
            traceback.print_exc()
            return None

    def open_video(rel, fname="video.mp4"):
        if not rel or not os.path.exists(abs_path(rel)):
            show_notify("Файл не найден", error=True)
            return
        if is_desktop:
            # При запуске `python main.py` в обычном клиенте Flet нет расширения flet-video — вместо плеера был бы
            # красный «Unknown control». На ПК надёжнее открыть видео системным плеером.
            if open_external(abs_path(rel)):
                return
        W = min(int((page.width or 420) - 32), 520)
        H = min(int((page.height or 750) - 160), 720)
        w = video_widget(rel, W, H)
        content = w or ft.Container(
            content=ft.Column([ft.Icon(ft.Icons.VIDEOCAM_OFF_OUTLINED, color="white54", size=48),
                               ft.Text("Встроенный плеер недоступен. Видео можно сохранить на устройство.",
                                       color="white70", text_align=ft.TextAlign.CENTER)],
                              horizontal_alignment=ft.CrossAxisAlignment.CENTER, tight=True),
            width=W, padding=30)
        show_layer(ft.Stack([
            ft.Container(content=content, left=0, top=0, right=0, bottom=0, alignment=ft.alignment.center,
                         padding=ft.padding.only(top=TOP_PAD + 50)),
            ft.Container(content=ft.Row([ft.Text(fname, color="white", size=15, weight=ft.FontWeight.BOLD,
                                                 expand=True, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                                         layer_button(ft.Icons.DOWNLOAD, lambda e: save_to_downloads(rel, fname),
                                                      "Сохранить"),
                                         layer_button(ft.Icons.CLOSE, lambda e: close_layer(), "Закрыть")]),
                         left=0, right=0, top=0, padding=ft.padding.only(left=16, right=10, top=TOP_PAD, bottom=8)),
        ]))

    # Файловый диалог (Flet 0.28): результат приходит в on_result, пикер живёт в page.overlay
    picker_cb = {"fn": None}

    def on_file_picked(e):
        fn, picker_cb["fn"] = picker_cb["fn"], None
        if not fn or not e.files:
            return
        f = e.files[0]
        if not f.path:
            show_notify("Не удалось получить путь к файлу", error=True)
            return
        page.run_thread(fn, f.path, f.name)

    file_picker = ft.FilePicker(on_result=on_file_picked)
    page.overlay.append(file_picker)
    page.update()

    def pick_file(callback, kind="any"):
        """kind: any | image | video | gif"""
        picker_cb["fn"] = callback
        if kind == "gif":
            file_picker.pick_files(allow_multiple=False, file_type=ft.FilePickerFileType.CUSTOM,
                                   allowed_extensions=["gif"])
            return
        file_picker.pick_files(
            allow_multiple=False,
            file_type={"image": ft.FilePickerFileType.IMAGE,
                       "video": ft.FilePickerFileType.VIDEO}.get(kind, ft.FilePickerFileType.ANY))

    # ------------------------------------------------------------ чат: пузыри сообщений

    def bubble_side_pad():
        """Сколько места оставить с противоположной стороны — пузырь не шире ~75% окна и не шире 560 px."""
        w = page.width or 420
        return int(max(48, w - 600, w * 0.22))

    def date_chip(ts):
        return ft.Row([ft.Container(
            content=ft.Text(fmt_day(ts), size=12, color="white", weight=ft.FontWeight.W_500),
            bgcolor=ft.Colors.with_opacity(0.35, "black"), border_radius=12,
            padding=ft.padding.symmetric(horizontal=12, vertical=4))], alignment=ft.MainAxisAlignment.CENTER)

    def build_bubble(m):
        is_me = (m["sender"] == me())
        mtype = m.get("type", "text")
        fs = int(appearance.get("font_size") or 15)
        fg = T["bubble_out_text"] if is_me else T["text"]
        meta_color = ft.Colors.with_opacity(0.6, fg)
        media_only = False

        if mtype in ("image", "gif"):
            rel = m.get("file_path")
            img = file_image(rel, width=260, fit=ft.ImageFit.CONTAIN, radius=12) if rel else None
            if img:
                media_only = True
                layers = [img]
                if mtype == "gif":
                    layers.append(ft.Container(content=ft.Text("GIF", size=10, color="white", weight=ft.FontWeight.BOLD),
                                               bgcolor=ft.Colors.with_opacity(0.55, "black"), border_radius=6,
                                               padding=ft.padding.symmetric(horizontal=6, vertical=2), left=8, top=8))
                content_widget = ft.Container(
                    content=ft.Stack(layers) if len(layers) > 1 else img, border_radius=12,
                    clip_behavior=ft.ClipBehavior.ANTI_ALIAS, ink=True,
                    on_click=lambda e, r=rel, g=(mtype == "gif"): open_image(
                        r, gif=g, title=display_name(m["sender"]), subtitle=fmt_day(m["ts"]) + ", " + fmt_time(m["ts"])))
            else:
                content_widget = ft.Text("[изображение удалено]", size=13, color=meta_color, italic=True)
        elif mtype == "video":
            vname = m.get("filename") or "video.mp4"
            content_widget = ft.Container(
                content=ft.Row([
                    ft.Container(content=ft.Icon(ft.Icons.PLAY_ARROW_ROUNDED, size=30, color="white"),
                                 width=46, height=46, border_radius=23, bgcolor=T["accent"],
                                 alignment=ft.alignment.center),
                    ft.Column([ft.Text("Видео", size=14, color=fg, weight=ft.FontWeight.BOLD),
                               ft.Text(vname, size=12, color=meta_color, max_lines=1,
                                       overflow=ft.TextOverflow.ELLIPSIS)], spacing=0, tight=True, width=160),
                ], spacing=10, tight=True),
                padding=4, border_radius=12, ink=True,
                on_click=lambda e, r=m.get("file_path"), fn=vname: open_video(r, fn))
        elif mtype == "file":
            fname = m.get("filename") or "file"
            rel = m.get("file_path")
            try:
                size_txt = fmt_size(os.path.getsize(abs_path(rel))) if rel else ""
            except Exception:
                size_txt = "файл удалён"
            actions = [ft.IconButton(icon=ft.Icons.DOWNLOAD_ROUNDED, icon_color=fg, tooltip="Сохранить в Загрузки",
                                     on_click=lambda e, r=rel, fn=fname: save_to_downloads(r, fn))]
            if is_desktop:
                actions.insert(0, ft.IconButton(icon=ft.Icons.OPEN_IN_NEW, icon_color=fg, tooltip="Открыть",
                                                on_click=lambda e, r=rel: open_file_external(r)))
            content_widget = ft.Row([
                ft.Container(content=ft.Icon(ft.Icons.INSERT_DRIVE_FILE_ROUNDED, color="white", size=22),
                             width=42, height=42, border_radius=21, bgcolor=T["accent"],
                             alignment=ft.alignment.center),
                ft.Column([ft.Text(fname, size=14, color=fg, weight=ft.FontWeight.W_500, max_lines=2,
                                   overflow=ft.TextOverflow.ELLIPSIS),
                           ft.Text(size_txt, size=11, color=meta_color)], spacing=1, tight=True, width=150),
                *actions,
            ], spacing=8, tight=True)
        else:
            txt = m.get("text") or ""
            big = prefs.get("big_emoji", True) and is_emoji_only(txt)
            content_widget = ft.Text(txt, size=fs * 2.6 if big else fs, color=fg, selectable=True)

        footer = [ft.Text(fmt_time(m["ts"]), size=10, color=meta_color)]
        if is_me:
            icon_name, color = tick_style(m.get("status", ST_PENDING))
            tick = ft.Icon(icon_name, size=14, color=color)
            chat_view["ticks"][m["id"]] = tick
            footer.append(tick)

        r_big, r_small = 18, 5
        bubble = ft.Container(
            content=ft.Column([content_widget,
                               ft.Row(footer, spacing=3, alignment=ft.MainAxisAlignment.END, tight=True)],
                              tight=True, spacing=3,
                              horizontal_alignment=ft.CrossAxisAlignment.END),
            bgcolor=T["bubble_out"] if is_me else T["bubble_in"],
            padding=ft.padding.all(4) if media_only else ft.padding.only(left=12, right=10, top=7, bottom=5),
            border_radius=ft.border_radius.only(top_left=r_big, top_right=r_big,
                                                bottom_left=r_big if is_me else r_small,
                                                bottom_right=r_small if is_me else r_big),
            shadow=ft.BoxShadow(blur_radius=3, color=ft.Colors.with_opacity(0.15, "black"), offset=ft.Offset(0, 1)),
        )
        # Column с выравниванием даёт пузырю «мягкую» ширину: короткий текст — узкий пузырь, длинный
        # переносится по ширине окна. Раньше ширина была жёстко 260 px, и на ПК длинные сообщения были «столбиком».
        pad = bubble_side_pad()
        return ft.Container(
            content=ft.Column([bubble], horizontal_alignment=ft.CrossAxisAlignment.END if is_me
                              else ft.CrossAxisAlignment.START, spacing=0),
            padding=ft.padding.only(left=pad) if is_me else ft.padding.only(right=pad))

    def append_bubble(msg):
        with render_lock:  # входящее приходит из фонового потока — не мешаем перерисовке экрана
            lst = chat_view["list"]
            if lst is None or state["screen"] != "chat" or chat_view.get("peer") != msg["peer"]:
                return
            d = day_key(msg["ts"])
            if d != chat_view.get("last_day"):
                lst.controls.append(date_chip(msg["ts"]))
                chat_view["last_day"] = d
            lst.controls.append(build_bubble(msg))
            safe_update()

    def mark_chat_read(peer):
        rows = store.unread_incoming(peer, me())
        if prefs.get("send_read", True):
            for r in rows:
                send_ack(peer, r["id"], "read")
        store.mark_read([r["id"] for r in rows])
        update_title()

    def show_fingerprints(peer):
        c = store.get_contact(peer)
        ident = state["identity"]
        if not c:
            return
        alert = peer in state["key_alerts"]
        open_dialog(ft.AlertDialog(
            title=ft.Row([ft.Icon(ft.Icons.VERIFIED_USER, color=T["online"] if not alert else T["danger"]),
                          ft.Text("Проверка ключей", weight=ft.FontWeight.BOLD)], spacing=8),
            content=ft.Column([
                ft.Text("⚠ Ключ собеседника изменился! Сообщения шифруются старым, ранее проверенным ключом."
                        if alert else "Сверь отпечатки с собеседником по другому каналу — так исключается подмена.",
                        size=12, color=T["danger"] if alert else T["muted"]),
                ft.Container(height=4),
                ft.Text(f"{display_name(peer)} (@{peer})", size=12, color=T["muted"]),
                ft.Container(content=ft.Text(fingerprint(c["enc_pub"], c["sign_pub"]), selectable=True, size=13,
                                             font_family="monospace"),
                             bgcolor=T["input"], padding=10, border_radius=10),
                ft.Text("Твой отпечаток", size=12, color=T["muted"]),
                ft.Container(content=ft.Text(fingerprint(ident["enc_pub"], ident["sign_pub"]), selectable=True,
                                             size=13, font_family="monospace"),
                             bgcolor=T["input"], padding=10, border_radius=10),
            ], tight=True, spacing=6, width=320),
            actions=[ft.TextButton("Закрыть", on_click=lambda e: close_dialog())]))

    def wallpaper_wrap(content, for_list=False):
        """Фон чата: градиент или своя картинка + затемнение и размытие (Настройки → Оформление)."""
        a = appearance
        wid = a.get("wallpaper") or "none"
        if (for_list and not a.get("wall_in_list")) or wid == "none":
            return ft.Container(content=content, expand=True, bgcolor=T["bg"])
        outer = ft.Container(expand=True, bgcolor=T["bg"])
        if wid == "custom":
            src = img_src(a.get("wall_path"))
            if not src:
                return ft.Container(content=content, expand=True, bgcolor=T["bg"])
            outer.image = ft.DecorationImage(fit=ft.ImageFit.COVER, **src)
        elif wid in WALLPAPERS:
            outer.gradient = ft.LinearGradient(begin=ft.alignment.top_left, end=ft.alignment.bottom_right,
                                               colors=WALLPAPERS[wid][1])
        else:
            return ft.Container(content=content, expand=True, bgcolor=T["bg"])
        dim = float(a.get("wall_dim") or 0)
        inner = ft.Container(content=content, expand=True,
                             bgcolor=ft.Colors.with_opacity(dim, T["bg"]) if dim > 0 else None)
        blur = float(a.get("wall_blur") or 0)
        if blur > 0:
            inner.blur = ft.Blur(blur, blur, ft.BlurTileMode.MIRROR)
        outer.content = inner
        return outer

    # ------------------------------------------------------------ чат: экран

    @locked
    def render_chat_room(peer_nick):
        close_layer(update=False)
        state["screen"] = "chat"
        state["active_peer"] = peer_nick
        page.clean()
        page.floating_action_button = None
        fs = int(appearance.get("font_size") or 15)

        chat_list = ft.ListView(expand=True, spacing=6, auto_scroll=True,
                                padding=ft.padding.symmetric(horizontal=10, vertical=12))
        chat_view.update({"list": chat_list, "peer": peer_nick, "ticks": {}, "last_day": None})
        msgs = store.messages(peer_nick)
        for m in msgs:
            d = day_key(m["ts"])
            if d != chat_view["last_day"]:
                chat_list.controls.append(date_chip(m["ts"]))
                chat_view["last_day"] = d
            chat_list.controls.append(build_bubble(m))
        if not msgs:
            chat_list.controls.append(ft.Container(
                content=ft.Column([
                    ft.Text("👋", size=44),
                    ft.Text("Сообщений пока нет", size=15, color="white", weight=ft.FontWeight.BOLD),
                    ft.Text("Напиши первым — всё шифруется на устройствах", size=12, color="white70",
                            text_align=ft.TextAlign.CENTER),
                ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, tight=True, spacing=4),
                bgcolor=ft.Colors.with_opacity(0.35, "black"), border_radius=18, padding=20,
                margin=ft.margin.only(top=60, left=40, right=40)))

        msg_input = ft.TextField(
            hint_text="Сообщение" if prefs.get("enter_sends", True) else "Сообщение (Ctrl+Enter — отправить)",
            expand=True, multiline=True, min_lines=1, max_lines=6, shift_enter=bool(prefs.get("enter_sends", True)),
            border=ft.InputBorder.NONE, text_size=fs, color=T["text"], cursor_color=T["accent"],
            hint_style=ft.TextStyle(color=T["faint"]),
            content_padding=ft.padding.symmetric(horizontal=4, vertical=12))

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

        def insert_emoji(em):
            msg_input.value = (msg_input.value or "") + em
            safe_update()

        def send_gif(data, name):
            def go():
                if len(data) > MAX_FILE_BYTES:
                    show_notify(f"GIF слишком большой (макс {MAX_FILE_BYTES // 1000} КБ)", error=True)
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

        msg_input.on_submit = send_click
        msg_input.on_change = on_typing
        chat_view["send"] = send_click  # для Ctrl+Enter, когда Enter переносит строку

        status_lbl = ft.Text("", size=12, color=T["muted"])
        chat_view["status"] = status_lbl
        contact = store.get_contact(peer_nick)
        avatar_box = ft.Container(content=make_avatar_widget(peer_nick, contact["avatar_path"] if contact else None,
                                                             radius=20))
        name_lbl = ft.Text(display_name(peer_nick), weight=ft.FontWeight.BOLD, size=16, max_lines=1,
                           overflow=ft.TextOverflow.ELLIPSIS, color=T["text"])
        chat_view["avatar_box"], chat_view["name_lbl"] = avatar_box, name_lbl

        menu = ft.PopupMenuButton(
            icon=ft.Icons.MORE_VERT, icon_color=T["muted"], tooltip="Ещё",
            items=[
                ft.PopupMenuItem(text="Профиль", icon=ft.Icons.PERSON_OUTLINE,
                                 on_click=lambda e: open_profile(peer_nick)),
                ft.PopupMenuItem(text="Проверить ключи", icon=ft.Icons.LOCK_OUTLINE,
                                 on_click=lambda e: show_fingerprints(peer_nick)),
                ft.PopupMenuItem(),
                ft.PopupMenuItem(text="Очистить историю", icon=ft.Icons.CLEANING_SERVICES_OUTLINED,
                                 on_click=lambda e: ask_clear_history(peer_nick)),
                ft.PopupMenuItem(text="Удалить чат", icon=ft.Icons.DELETE_OUTLINE,
                                 on_click=lambda e: ask_delete_chat(peer_nick)),
            ])

        header = top_bar([
            icon_btn(ft.Icons.ARROW_BACK, lambda e: render_chats_list(), "Назад (Esc)", color=T["text"]),
            ft.Container(
                content=ft.Row([avatar_box, ft.Column([name_lbl, status_lbl], spacing=0, expand=True,
                                                      alignment=ft.MainAxisAlignment.CENTER)], spacing=10),
                expand=True, on_click=lambda e: open_profile(peer_nick), border_radius=12, ink=True,
                padding=ft.padding.symmetric(horizontal=4, vertical=2)),
            icon_btn(ft.Icons.LOCK, lambda e: show_fingerprints(peer_nick), "Отпечаток ключа",
                     color=T["danger"] if peer_nick in state["key_alerts"] else T["online"], size=20),
            menu,
        ])

        attach = ft.PopupMenuButton(
            icon=ft.Icons.ATTACH_FILE_ROUNDED, icon_color=T["muted"], tooltip="Прикрепить",
            items=[
                ft.PopupMenuItem(text="Фото", icon=ft.Icons.PHOTO_OUTLINED,
                                 on_click=lambda e: pick_file(handle_chat_file, "image")),
                ft.PopupMenuItem(text=f"Видео (до {MAX_FILE_BYTES // 1000} КБ)", icon=ft.Icons.VIDEOCAM_OUTLINED,
                                 on_click=lambda e: pick_file(handle_chat_file, "video")),
                ft.PopupMenuItem(text="GIF с устройства", icon=ft.Icons.GIF_BOX_OUTLINED,
                                 on_click=lambda e: pick_file(handle_chat_file, "gif")),
                ft.PopupMenuItem(text="Файл", icon=ft.Icons.INSERT_DRIVE_FILE_OUTLINED,
                                 on_click=lambda e: pick_file(handle_chat_file, "any")),
            ])

        composer = ft.Container(
            content=ft.Column([
                emoji_panel,
                ft.Row([
                    ft.Container(
                        content=ft.Row([
                            icon_btn(ft.Icons.EMOJI_EMOTIONS_OUTLINED, toggle_panel, "Эмодзи и GIF"),
                            msg_input,
                            attach,
                        ], spacing=0, vertical_alignment=ft.CrossAxisAlignment.END),
                        bgcolor=T["input"], border_radius=26, expand=True, padding=ft.padding.symmetric(horizontal=2)),
                    ft.Container(content=ft.Icon(ft.Icons.SEND_ROUNDED, color="white", size=22), width=48, height=48,
                                 border_radius=24, bgcolor=T["accent"], alignment=ft.alignment.center,
                                 on_click=send_click, tooltip="Отправить (Enter). Новая строка — Shift+Enter",
                                 ink=True),
                ], spacing=8, vertical_alignment=ft.CrossAxisAlignment.END),
            ], spacing=8, tight=True),
            bgcolor=T["panel"], padding=ft.padding.only(left=8, right=8, top=8, bottom=14 if is_mobile else 8),
        )

        parts = [header]
        if peer_nick in state["key_alerts"]:
            parts.append(ft.Container(
                content=ft.Row([ft.Icon(ft.Icons.WARNING_AMBER_ROUNDED, color="white", size=18),
                                ft.Text("Ключ собеседника изменился — нажми 🔒 и сверь отпечаток", size=12,
                                        color="white", expand=True)], spacing=8),
                bgcolor="#B71C1C", padding=ft.padding.symmetric(horizontal=12, vertical=8)))
        parts += [wallpaper_wrap(chat_list), composer]
        page.add(ft.Column(parts, spacing=0, expand=True))
        refresh_chat_status()
        page.run_thread(mark_chat_read, peer_nick)

    def do_clear_history(peer):
        for rel in store.peer_files(peer):
            cache_remove(rel)
        store.clear_history(peer)

    def do_delete_chat(peer):
        for rel in store.peer_files(peer):
            cache_remove(rel)
        c = store.get_contact(peer)
        if c:
            cache_remove(c.get("avatar_path"))
        store.delete_chat(peer)
        state["key_alerts"].discard(peer)
        unsubscribe_peer(peer)

    def ask_clear_history(peer):
        def go():
            do_clear_history(peer)
            if state["screen"] == "chat" and state["active_peer"] == peer:
                render_chat_room(peer)
            elif state["screen"] == "profile":
                show_notify("История очищена")
        confirm("Очистить историю?", "Все сообщения и вложения этого чата будут удалены с устройства.", go,
                yes_text="Очистить")

    def ask_delete_chat(peer):
        def go():
            do_delete_chat(peer)
            render_chats_list()
        confirm("Удалить чат?", f"Чат с {display_name(peer)}, вложения и сохранённый ключ собеседника будут "
                                "удалены с этого устройства.", go, yes_text="Удалить")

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
                        show_notify("Не удалось обработать фото", error=True)
                        return False
                else:
                    with open(path, "rb") as f:
                        data = f.read()
                    if len(data) > STORY_MEDIA_MAX:
                        show_notify(f"Видео слишком большое (макс {STORY_MEDIA_MAX // 1000} КБ)", error=True)
                        return False
                    story["ext"] = safe_ext(name, ".mp4").lstrip(".")
                story["color"] = ""
                story["sha"] = hashlib.sha256(data).hexdigest()
                story["sig"] = sign_bytes(state["identity"], story_sig_data_v2(story))
                payload = pack_frame(story, data)
        except Exception:
            traceback.print_exc()
            show_notify("Не удалось подготовить историю", error=True)
            return False
        if publish_raw(t_story(me()), payload, retain=True) is None:
            show_notify("Нет соединения — история не опубликована", error=True)
            return False
        handle_story(me(), payload)
        return True

    def open_create_story(e=None):
        story_input = text_field(label="Текст или подпись…", max_length=120, multiline=True, max_lines=3)
        selected = {"val": STORY_COLORS[0], "kind": "text", "path": None, "name": None}
        swatches = []
        media_lbl = ft.Text("", size=12, color=T["link"], expand=True, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS)
        clear_btn = ft.TextButton("Убрать", visible=False)
        ring = ft.ProgressRing(width=18, height=18, stroke_width=2, visible=False)
        publish_btn = ft.ElevatedButton("Опубликовать", bgcolor=T["accent"], color="white")

        def pick_color(col):
            selected["val"] = col
            for sw, c in zip(swatches, STORY_COLORS):
                sw.border = ft.border.all(3, "white") if c == col else None
            safe_update()

        def choose(kind):
            def got(path, name):
                ext = os.path.splitext(name)[1].lower()
                if kind == "image" and ext not in IMAGE_EXTS + (".gif",):
                    show_notify("Выбери фотографию", error=True)
                    return
                if kind == "video":
                    if ext not in VIDEO_EXTS:
                        show_notify("Выбери видеофайл", error=True)
                        return
                    if os.path.getsize(path) > STORY_MEDIA_MAX:
                        show_notify(f"Видео слишком большое (макс {STORY_MEDIA_MAX // 1000} КБ — лимит MQTT-брокера)",
                                    error=True)
                        return
                selected.update(kind=kind, path=path, name=name)
                media_lbl.value = ("📷 " if kind == "image" else "🎬 ") + name
                clear_btn.visible = True
                safe_update()
            pick_file(got, kind)

        def clear_media(e):
            selected.update(kind="text", path=None, name=None)
            media_lbl.value = ""
            clear_btn.visible = False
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
                show_notify("Напиши текст или выбери фото/видео", error=True)
                return
            ring.visible = True
            publish_btn.disabled = True
            safe_update()
            page.run_thread(do_publish)

        publish_btn.on_click = publish_click
        clear_btn.on_click = clear_media
        for c in STORY_COLORS:
            swatches.append(ft.Container(width=30, height=30, bgcolor=c, border_radius=15,
                                         on_click=lambda e, col=c: pick_color(col)))
        swatches[0].border = ft.border.all(3, "white")

        open_dialog(ft.AlertDialog(
            title=ft.Text("Новая история", weight=ft.FontWeight.BOLD),
            content=ft.Column([
                story_input,
                ft.Row([ft.OutlinedButton("Фото", icon=ft.Icons.PHOTO_OUTLINED, on_click=lambda e: choose("image")),
                        ft.OutlinedButton("Видео", icon=ft.Icons.VIDEOCAM_OUTLINED,
                                          on_click=lambda e: choose("video"))], spacing=8),
                ft.Row([media_lbl, clear_btn], spacing=4),
                ft.Text("Цвет карточки (для текстовой истории):", size=12, color=T["muted"]),
                ft.Row(swatches, spacing=8),
                ft.Text("Истории не шифруются, видны всем, у кого есть твой контакт, и живут 24 часа.", size=11,
                        color=T["muted"]),
            ], tight=True, width=320, spacing=10),
            actions=[ft.TextButton("Отмена", on_click=lambda e: close_dialog()), ring, publish_btn]))

    def view_story(s):
        """История — полноэкранным слоем (раньше — диалог, а «Удалить» открывало диалог поверх диалога)."""
        kind = s.get("kind") or "text"
        author = s["author"]
        W = min(int((page.width or 420) - 32), 460)
        H = min(int((page.height or 750) - TOP_PAD - 150), 760)
        if kind == "image":
            img = file_image(s.get("media_path"), width=W, height=H, fit=ft.ImageFit.CONTAIN)
            body = ft.Container(content=img or ft.Text("[файл удалён]", color="white70"), width=W, height=H,
                                border_radius=18, alignment=ft.alignment.center,
                                clip_behavior=ft.ClipBehavior.ANTI_ALIAS)
        elif kind == "video":
            w = video_widget(s.get("media_path"), W, H) if not is_desktop else None
            if w is None:
                w = ft.Column([
                    ft.Icon(ft.Icons.PLAY_CIRCLE_FILL, size=72, color="white"),
                    ft.Text("Нажми, чтобы открыть видео" if is_desktop else "Встроенный плеер недоступен",
                            color="white70"),
                ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, alignment=ft.MainAxisAlignment.CENTER)
            body = ft.Container(content=w, width=W, height=H, bgcolor="#111111", border_radius=18,
                                alignment=ft.alignment.center,
                                on_click=(lambda e: open_file_external(s.get("media_path"))) if is_desktop else None)
        else:
            col = s.get("color") or "#2B5278"
            body = ft.Container(
                content=ft.Text(s["text"], size=26, weight=ft.FontWeight.BOLD, color="white",
                                text_align=ft.TextAlign.CENTER, selectable=True),
                gradient=ft.LinearGradient(begin=ft.alignment.top_left, end=ft.alignment.bottom_right,
                                           colors=[col, ft.Colors.with_opacity(0.75, col)]),
                padding=28, border_radius=18, width=W, height=H, alignment=ft.alignment.center)

        def delete_mine():
            def go():
                publish_raw(t_story(me()), b"", retain=True)  # пустой retained стирает историю у всех
                handle_story(me(), b"")
            close_layer()
            page.run_thread(go)

        buttons = []
        if author == me():
            buttons.append(layer_button(ft.Icons.DELETE_OUTLINE, lambda e: confirm(
                "Удалить историю?", "Она пропадёт и у других пользователей.", delete_mine, yes_text="Удалить"),
                "Удалить"))
        buttons.append(layer_button(ft.Icons.CLOSE, lambda e: close_layer(), "Закрыть (Esc)"))
        head = ft.Row([
            make_avatar_widget(author, avatar_path_of(author), radius=18),
            ft.Column([ft.Text(display_name(author), size=15, weight=ft.FontWeight.BOLD, color="white"),
                       ft.Text(s.get("time") or "", size=11, color="white60")], spacing=0, expand=True),
            *buttons,
        ], spacing=10)
        col_parts = [body]
        if kind != "text" and s.get("text"):
            col_parts.append(ft.Text(s["text"], size=15, selectable=True, width=W, color="white",
                                     text_align=ft.TextAlign.CENTER))
        show_layer(ft.Stack([
            ft.Container(content=ft.Column(col_parts, horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                                           alignment=ft.MainAxisAlignment.CENTER, spacing=12,
                                           scroll=ft.ScrollMode.AUTO),
                         left=0, top=0, right=0, bottom=0, alignment=ft.alignment.center,
                         padding=ft.padding.only(top=TOP_PAD + 60, bottom=20)),
            ft.Container(content=head, left=0, right=0, top=0,
                         padding=ft.padding.only(left=16, right=10, top=TOP_PAD, bottom=8)),
        ]))

    # ------------------------------------------------------------ эмодзи и GIF

    def giphy_key():
        return clean_giphy_key(store.kv_get("giphy_key") or "") or clean_giphy_key(GIPHY_API_KEY)

    def build_emoji_panel(on_emoji, on_gif):
        """Панель как в Telegram: вкладки «Эмодзи» и «GIF» (мои GIF + поиск GIPHY, если задан ключ)."""
        body = ft.Container(expand=True)

        # ---- эмодзи
        grid = ft.GridView(expand=True, max_extent=46, child_aspect_ratio=1, spacing=2, run_spacing=2)
        cat_row = ft.Row(scroll=ft.ScrollMode.AUTO, spacing=2)

        def fill_cat(i):
            grid.controls = [ft.Container(content=ft.Text(em, size=26), alignment=ft.alignment.center,
                                          border_radius=8, ink=True, on_click=lambda e, em=em: on_emoji(em))
                             for em in EMOJI_CATS[i][1]]
            for j, b in enumerate(cat_row.controls):
                b.bgcolor = ft.Colors.with_opacity(0.25, T["accent"]) if j == i else None

        def show_cat(i):
            fill_cat(i)
            safe_update()

        for i, (icon, _) in enumerate(EMOJI_CATS):
            cat_row.controls.append(ft.Container(content=ft.Text(icon, size=20), border_radius=10,
                                                 padding=ft.padding.symmetric(horizontal=10, vertical=4),
                                                 on_click=lambda e, i=i: show_cat(i)))
        fill_cat(0)
        emoji_view = ft.Column([cat_row, grid], spacing=4, expand=True)

        # ---- GIF
        gif_grid = ft.GridView(expand=True, max_extent=120, child_aspect_ratio=1, spacing=4, run_spacing=4)
        gif_status = ft.Text("", size=12, color=T["muted"])
        gif_search = ft.TextField(hint_text="Поиск GIF в GIPHY…", expand=True, height=40, border_radius=20,
                                  text_size=13, content_padding=ft.padding.symmetric(horizontal=14, vertical=0),
                                  bgcolor=T["input"], filled=True, border_color="transparent", color=T["text"],
                                  prefix_icon=ft.Icons.SEARCH)
        no_key_box = ft.Container(
            content=ft.Row([
                ft.Icon(ft.Icons.INFO_OUTLINE, color=T["muted"], size=18),
                ft.Text("Поиск GIF выключен: нет ключа GIPHY. Его можно вставить в Настройки → GIF.", size=12,
                        color=T["muted"], expand=True),
                ft.TextButton("Настроить", on_click=lambda e: render_settings_screen("gif")),
            ], spacing=6),
            bgcolor=T["input"], border_radius=12, padding=ft.padding.symmetric(horizontal=10, vertical=2))
        search_row = ft.Row([gif_search], spacing=4)
        tab_btns = {}
        gif_mode = {"v": "saved"}

        def tile(content, **kw):
            return ft.Container(content=content, border_radius=10, clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
                                bgcolor=T["input"], ink=True, **kw)

        def send_saved(rel):
            try:
                with open(abs_path(rel), "rb") as f:
                    data = f.read()
            except Exception:
                show_notify("GIF не найден", error=True)
                return
            on_gif(data, os.path.basename(rel))

        def remove_saved(rel):
            store.remove_gif(rel)
            cache_remove(rel)
            load_saved()
            safe_update()

        def set_mode(m):
            gif_mode["v"] = m
            for k, b in tab_btns.items():
                b.bgcolor = ft.Colors.with_opacity(0.25, T["accent"]) if k == m else None

        def load_saved():
            set_mode("saved")
            items = [tile(ft.Column([ft.Icon(ft.Icons.ADD_PHOTO_ALTERNATE_OUTLINED, color=T["muted"]),
                                     ft.Text("Добавить", size=11, color=T["muted"])],
                                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                                    alignment=ft.MainAxisAlignment.CENTER, spacing=2),
                          on_click=add_gif_click, tooltip="Добавить GIF с устройства")]
            for rel in store.gifs()[:60]:
                img = file_image(rel, width=120, height=120, fit=ft.ImageFit.COVER)
                if not img:
                    continue
                items.append(tile(
                    img, tooltip="Нажми — отправить, долгое нажатие — убрать",
                    on_click=lambda e, r=rel: send_saved(r),
                    on_long_press=lambda e, r=rel: confirm("Убрать GIF?", "GIF исчезнет из «Мои GIF».",
                                                          lambda: remove_saved(r), yes_text="Убрать")))
            gif_grid.controls = items
            gif_status.value = "" if len(items) > 1 else "Сохраняй GIF из чата (открой GIF → 🔖) или добавь с устройства."

        def add_gif_click(e):
            def handle(path, name):
                try:
                    if os.path.getsize(path) > MAX_FILE_BYTES:
                        show_notify(f"GIF слишком большой (макс {MAX_FILE_BYTES // 1000} КБ)", error=True)
                        return
                    with open(path, "rb") as f:
                        data = f.read()
                except Exception:
                    show_notify("Не удалось прочитать файл", error=True)
                    return
                if not data.startswith(b"GIF8"):
                    show_notify("Это не GIF-файл", error=True)
                    return
                rel = cache_write(f"gif_{hashlib.sha1(data).hexdigest()[:12]}.gif", data)
                store.add_gif(rel)
                load_saved()
                safe_update()
            pick_file(handle, "gif")

        def send_remote(url):
            def go():
                gif_status.value = "Отправляем GIF…"
                safe_update()
                data = giphy_download(url)
                gif_status.value = ""
                safe_update()
                if not data:
                    show_notify("Не удалось скачать GIF", error=True)
                    return
                on_gif(data, "giphy.gif")
            page.run_thread(go)

        search_seq = {"n": 0}

        def do_search(q):
            search_seq["n"] += 1
            my_n = search_seq["n"]
            set_mode("trend" if not q else "search")
            gif_status.value = "Ищем…"
            gif_grid.controls = []
            safe_update()
            try:
                results = giphy_search(q, giphy_key())
            except GiphyError as ex:
                if my_n == search_seq["n"]:
                    gif_status.value = str(ex)
                    safe_update()
                return
            except Exception:
                traceback.print_exc()
                if my_n == search_seq["n"]:
                    gif_status.value = "Не удалось загрузить GIF"
                    safe_update()
                return
            if my_n != search_seq["n"]:
                return  # пока ждали ответ, пользователь начал другой поиск
            gif_grid.controls = [tile(ft.Image(src=r["preview"], width=120, height=120, fit=ft.ImageFit.COVER,
                                               gapless_playback=True,
                                               error_content=ft.Icon(ft.Icons.GIF, color=T["muted"])),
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

        def chip(label, key, on_click):
            b = ft.Container(content=ft.Text(label, size=12, color=T["text"]), border_radius=14,
                             padding=ft.padding.symmetric(horizontal=12, vertical=6), on_click=on_click)
            tab_btns[key] = b
            return b

        gif_search.on_submit = search_click
        gif_view = ft.Column([
            no_key_box,
            search_row,
            ft.Row([chip("Мои GIF", "saved", saved_click), chip("🔥 В тренде", "trend", trending_click)], spacing=4),
            gif_status,
            gif_grid,
        ], spacing=6, expand=True)

        tabs = {}

        def show_tab(name):
            body.content = emoji_view if name == "emoji" else gif_view
            for k, b in tabs.items():
                b.bgcolor = T["accent"] if k == name else None
                b.content.color = "white" if k == name else T["muted"]
            if name == "gif":
                has_key = bool(giphy_key())  # ключ читаем каждый раз: его могли только что ввести в настройках
                no_key_box.visible = not has_key
                search_row.visible = has_key
                tab_btns["trend"].visible = has_key
                load_saved()
            safe_update()

        for key, label in (("emoji", "😊 Эмодзи"), ("gif", "GIF")):
            tabs[key] = ft.Container(content=ft.Text(label, size=13, weight=ft.FontWeight.W_500),
                                     border_radius=16, padding=ft.padding.symmetric(horizontal=14, vertical=6),
                                     on_click=lambda e, k=key: show_tab(k))
        tabs["emoji"].bgcolor = T["accent"]
        tabs["emoji"].content.color = "white"
        tabs["gif"].content.color = T["muted"]
        body.content = emoji_view
        return ft.Container(
            content=ft.Column([ft.Row([tabs["emoji"], tabs["gif"]], spacing=4), body], spacing=6, expand=True),
            height=320, bgcolor=T["card"], padding=8, border_radius=16)

    # ------------------------------------------------------------ профиль человека (отдельный экран)

    def open_profile(nick):
        if nick != me() and not store.get_contact(nick):
            show_notify("Профиль недоступен", error=True)
            return
        back = ("chat", state["active_peer"]) if state["screen"] == "chat" and state["active_peer"] else ("chats", None)
        if state["screen"] == "profile":
            back = state["profile_back"] or ("chats", None)
        state["profile_back"] = back
        render_profile(nick)

    def profile_go_back():
        kind, peer = state.get("profile_back") or ("chats", None)
        if kind == "chat" and peer and (peer in store.chat_peers()):
            render_chat_room(peer)
        else:
            render_chats_list()

    @locked
    def render_profile(nick):
        close_layer(update=False)
        state["screen"] = "profile"
        state["profile_nick"] = nick
        state["active_peer"] = None
        chat_view["list"] = None
        page.clean()
        page.floating_action_button = None
        is_self = (nick == me())
        online = state["peer_online"].get(nick)

        avatar_box = ft.Container(content=make_avatar_widget(nick, avatar_path_of(nick), radius=64),
                                  border=ft.border.all(4, T["panel"]), border_radius=72,
                                  shadow=ft.BoxShadow(blur_radius=18, color=ft.Colors.with_opacity(0.35, "black")))
        name_t = ft.Text(display_name(nick), size=24, weight=ft.FontWeight.BOLD, text_align=ft.TextAlign.CENTER,
                         color=T["text"])

        def open_avatar(e):
            p = avatar_path_of(nick)
            if p and os.path.exists(abs_path(p)):
                open_image(p, fname=f"{nick}.jpg", title=display_name(nick), subtitle=f"@{nick}")
            else:
                show_notify("У пользователя нет фото")

        def copy_nick(e=None):
            try:
                page.set_clipboard(f"@{nick}")
                show_notify("@user скопирован")
            except Exception:
                pass

        def write_click(e):
            store.ensure_chat(nick)
            subscribe_peer(nick)
            render_chat_room(nick)

        def refresh():  # свежий профиль прямо из реестра
            res = fetch_profiles([nick])
            if res == "ERROR":
                return
            p = res.get(nick)
            if p and p.get("_valid") and state["screen"] == "profile" and state["profile_nick"] == nick:
                pin_contact(p)
                avatar_box.content = make_avatar_widget(nick, avatar_path_of(nick), radius=64)
                name_t.value = display_name(nick)
                safe_update()

        if not is_self:
            page.run_thread(refresh)

        if is_self:
            status_text, status_color = "это ты", T["online"]
        elif online:
            status_text, status_color = "в сети", T["online"]
        else:
            status_text, status_color = "не в сети", T["muted"]

        def action(icon, label, on_click, color=None):
            return ft.Container(
                content=ft.Column([ft.Icon(icon, color=color or T["accent"], size=24),
                                   ft.Text(label, size=12, color=T["text"], text_align=ft.TextAlign.CENTER)],
                                  horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=4, tight=True),
                bgcolor=T["card"], border_radius=16, padding=ft.padding.symmetric(vertical=12, horizontal=6),
                expand=True, on_click=on_click, ink=True)

        actions = []
        if is_self:
            actions += [action(ft.Icons.EDIT_OUTLINED, "Изменить", lambda e: render_settings_screen("profile")),
                        action(ft.Icons.PALETTE_OUTLINED, "Оформление", lambda e: render_appearance_screen()),
                        action(ft.Icons.CONTENT_COPY, "Копировать", copy_nick)]
        else:
            actions += [action(ft.Icons.CHAT_BUBBLE_OUTLINE, "Написать", write_click),
                        action(ft.Icons.LOCK_OUTLINE, "Ключи", lambda e: show_fingerprints(nick),
                               color=T["danger"] if nick in state["key_alerts"] else None),
                        action(ft.Icons.CONTENT_COPY, "Копировать", copy_nick)]

        def info_row(icon, title, value, on_click=None, mono=False):
            return ft.Container(
                content=ft.Row([
                    ft.Icon(icon, color=T["muted"], size=20),
                    ft.Column([ft.Text(value, size=14, color=T["text"], selectable=True,
                                       font_family="monospace" if mono else None),
                               ft.Text(title, size=11, color=T["muted"])], spacing=1, expand=True),
                ], spacing=14),
                padding=ft.padding.symmetric(horizontal=16, vertical=10), on_click=on_click)

        ident_src = state["identity"] if is_self else store.get_contact(nick)
        info = []
        bio = (state["user"].get("bio") if is_self else (store.get_contact(nick) or {}).get("bio")) or ""
        if bio:
            info.append(info_row(ft.Icons.INFO_OUTLINE, "о себе", bio))
        info.append(info_row(ft.Icons.ALTERNATE_EMAIL, "имя пользователя — нажми, чтобы скопировать", f"@{nick}",
                             on_click=copy_nick))
        if ident_src:
            fp = fingerprint(ident_src["enc_pub"], ident_src["sign_pub"])
            info.append(info_row(ft.Icons.FINGERPRINT, "отпечаток ключа шифрования", fp, mono=True))
        if not is_self:
            n_msgs = (store.one("SELECT COUNT(*) AS n FROM messages WHERE peer=?", (nick,)) or {}).get("n", 0)
            info.append(info_row(ft.Icons.FORUM_OUTLINED, "сообщений на этом устройстве", str(n_msgs)))

        cards = [ft.Container(content=ft.Column(info, spacing=0), bgcolor=T["card"], border_radius=16,
                              padding=ft.padding.symmetric(vertical=4))]
        if not is_self and nick in store.chat_peers():
            cards.append(ft.Container(content=ft.Column([
                ft.ListTile(leading=ft.Icon(ft.Icons.CLEANING_SERVICES_OUTLINED, color=T["muted"]),
                            title=ft.Text("Очистить историю", color=T["text"]),
                            on_click=lambda e: ask_clear_history(nick)),
                ft.ListTile(leading=ft.Icon(ft.Icons.DELETE_OUTLINE, color=T["danger"]),
                            title=ft.Text("Удалить чат", color=T["danger"]),
                            on_click=lambda e: ask_delete_chat(nick)),
            ], spacing=0), bgcolor=T["card"], border_radius=16))

        acc = T["accent"]
        hero = ft.Container(
            content=ft.Column([
                ft.Container(content=avatar_box, on_click=open_avatar, border_radius=72,
                             tooltip="Открыть фото"),
                name_t,
                ft.Container(content=ft.Text(status_text, size=12, color=status_color),
                             bgcolor=ft.Colors.with_opacity(0.15, status_color), border_radius=12,
                             padding=ft.padding.symmetric(horizontal=10, vertical=3)),
            ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=8),
            padding=ft.padding.only(top=8, bottom=18),
        )

        header = ft.Container(
            content=ft.Row([
                icon_btn(ft.Icons.ARROW_BACK, lambda e: profile_go_back(), "Назад (Esc)", color="white"),
                ft.Text("Мой профиль" if is_self else "Профиль", size=18, weight=ft.FontWeight.BOLD, color="white",
                        expand=True),
            ]),
            padding=ft.padding.only(left=6, right=8, top=TOP_PAD, bottom=4),
        )
        top = ft.Container(
            content=ft.Column([header, hero], spacing=0),
            gradient=ft.LinearGradient(begin=ft.alignment.top_left, end=ft.alignment.bottom_right,
                                       colors=[acc, ft.Colors.with_opacity(0.55, acc), T["bg"]]),
        )
        body = ft.Column([
            top,
            ft.Container(content=ft.Column([ft.Row(actions, spacing=10), *cards], spacing=12),
                         padding=ft.padding.symmetric(horizontal=16, vertical=4)),
            ft.Container(height=20),
        ], spacing=0, scroll=ft.ScrollMode.AUTO, expand=True, horizontal_alignment=ft.CrossAxisAlignment.STRETCH)
        page.add(ft.Container(content=body, expand=True, bgcolor=T["bg"]))

    # ------------------------------------------------------------ реестр / профиль

    def build_registry_profile():
        u, ident = state["user"], state["identity"]
        p = {"v": 3, "username": u["username"], "name": u["name"], "auth": u["auth"],
             "enc_pub": ident["enc_pub"], "sign_pub": ident["sign_pub"], "key_blob": u["key_blob"],
             "privacy": {"hide_search": bool(u.get("hide_search"))}, "ts": int(time.time())}
        if u.get("terms_version"):
            p["terms"] = {"v": u["terms_version"], "ts": u.get("terms_accepted_at")}
        if u.get("bio"):
            p["bio"] = str(u["bio"])[:BIO_MAX]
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
            title=ft.Text("Пользовательское соглашение", weight=ft.FontWeight.BOLD),
            content=ft.Container(content=ft.Column([ft.Text(TERMS_TEXT, size=13, selectable=True)],
                                                   scroll=ft.ScrollMode.AUTO), width=340, height=440),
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
        # настройки устройства (оформление, ключ GIPHY, id устройства) к аккаунту не относятся — сохраняем
        keep = {k: store.kv_get(k) for k in ("appearance", "giphy_key", "device_id", "prefs")}
        store.wipe()
        for k, v in keep.items():
            if v is not None:
                store.kv_set(k, v)
        try:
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
        state["screen"] = "terms"
        state["active_peer"] = None
        chat_view["list"] = None
        ui["net_dot"] = ui["net_label"] = None
        page.clean()
        page.floating_action_button = None

        accept_btn = primary_button("Принять и продолжить", width=300)
        accept_btn.disabled = True
        cb = ft.Checkbox(label="Я прочитал(а) и принимаю условия", value=False)

        def on_cb(e):
            accept_btn.disabled = not cb.value
            safe_update()

        def do_accept(e):
            u = state["user"]
            u["terms_version"] = TERMS_VERSION
            u["terms_accepted_at"] = int(time.time())
            save_user()
            page.run_thread(publish_profile)
            enter_app()

        cb.on_change = on_cb
        accept_btn.on_click = do_accept

        page.add(ft.Container(
            content=ft.Column([
                ft.Text("Пользовательское соглашение", size=22, weight=ft.FontWeight.BOLD, color=T["text"]),
                ft.Text("Условия изменились или ещё не приняты", size=12, color=T["muted"]),
                ft.Container(content=ft.Column([ft.Text(TERMS_TEXT, size=13, selectable=True, color=T["text"])],
                                               scroll=ft.ScrollMode.AUTO),
                             expand=True, bgcolor=T["card"], padding=14, border_radius=16),
                cb,
                accept_btn,
                ft.TextButton("Не согласен — выйти из аккаунта",
                              on_click=lambda e: confirm("Выйти из аккаунта?", "Без принятия соглашения "
                                                         "пользоваться CatChat нельзя. Данные на этом устройстве "
                                                         "будут удалены.", logout_and_wipe, yes_text="Выйти")),
            ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=10),
            expand=True, bgcolor=T["bg"], padding=ft.padding.only(left=20, right=20, top=TOP_PAD + 10, bottom=15)))

    # ------------------------------------------------------------ настройки: общие детали

    def section(title, controls, footer=None):
        col = [ft.Text(title.upper(), size=11, color=T["accent"], weight=ft.FontWeight.BOLD)] if title else []
        col.append(ft.Container(content=ft.Column(controls, spacing=0), bgcolor=T["card"], border_radius=16,
                                padding=ft.padding.symmetric(vertical=4)))
        if footer:
            col.append(ft.Text(footer, size=11, color=T["muted"]))
        return ft.Column(col, spacing=6)

    def nav_row(icon, title, subtitle=None, on_click=None, color=None, trailing=None):
        return ft.ListTile(
            leading=ft.Container(content=ft.Icon(icon, color="white", size=18), width=34, height=34,
                                 border_radius=10, bgcolor=color or T["accent"], alignment=ft.alignment.center),
            title=ft.Text(title, color=T["text"], size=15),
            subtitle=ft.Text(subtitle, color=T["muted"], size=12) if subtitle else None,
            trailing=trailing or (ft.Icon(ft.Icons.CHEVRON_RIGHT, color=T["faint"]) if on_click else None),
            on_click=on_click, content_padding=ft.padding.symmetric(horizontal=14))

    def switch_row(icon, title, subtitle, value, on_change, color=None):
        return nav_row(icon, title, subtitle, color=color,
                       trailing=ft.Switch(value=value, active_color=T["accent"],
                                          on_change=lambda e: on_change(e.control.value)))

    def screen_header(title, back):
        return top_bar([icon_btn(ft.Icons.ARROW_BACK, lambda e: back(), "Назад (Esc)", color=T["text"]),
                        ft.Text(title, size=18, weight=ft.FontWeight.BOLD, color=T["text"], expand=True)])

    def centered(content):
        """На широком окне ПК контент не растягивается на весь экран."""
        return ft.Row([ft.Container(content=content, width=min(640, max(320, (page.width or 480) - 24)))],
                      alignment=ft.MainAxisAlignment.CENTER)

    # ------------------------------------------------------------ настройки

    def dir_size(rel_dir, prefix=None, exclude_prefixes=()):
        total, count = 0, 0
        try:
            for ent in os.scandir(abs_path(rel_dir)):
                if not ent.is_file():
                    continue
                if prefix and not ent.name.startswith(prefix):
                    continue
                if any(ent.name.startswith(x) for x in exclude_prefixes):
                    continue
                total += ent.stat().st_size
                count += 1
        except Exception:
            pass
        return total, count

    dir_cb = {"fn": None}

    def on_dir_picked(e):
        fn, dir_cb["fn"] = dir_cb["fn"], None
        if fn and getattr(e, "path", None):
            fn(e.path)

    dir_picker = ft.FilePicker(on_result=on_dir_picked)
    page.overlay.append(dir_picker)
    page.update()

    SETTINGS_TITLES = {None: "Настройки", "profile": "Профиль", "notifications": "Уведомления",
                       "privacy": "Конфиденциальность", "chats": "Чаты", "gif": "GIF (GIPHY)",
                       "data": "Данные и память", "network": "Сеть и устройство",
                       "security": "Безопасность", "about": "О приложении"}

    @locked
    def render_settings_screen(sub=None):
        """Настройки как в Telegram: главный список разделов и отдельный экран у каждого раздела."""
        if sub not in SETTINGS_TITLES:
            sub = None
        close_layer(update=False)
        state["screen"] = "settings"
        state["settings_sub"] = sub
        state["active_peer"] = None
        chat_view["list"] = None
        ui["net_dot"] = ui["net_label"] = None
        page.clean()
        page.floating_action_button = None

        builders = {None: settings_main, "profile": settings_profile, "notifications": settings_notifications,
                    "privacy": settings_privacy, "chats": settings_chats, "gif": settings_gif,
                    "data": settings_data, "network": settings_network, "security": settings_security,
                    "about": settings_about}
        controls = builders[sub]()
        body = ft.Column(controls, spacing=18, horizontal_alignment=ft.CrossAxisAlignment.STRETCH)
        back = render_chats_list if sub is None else (lambda: render_settings_screen())
        page.add(ft.Column([
            screen_header(SETTINGS_TITLES[sub], back),
            ft.Container(content=ft.Column([centered(body), ft.Container(height=16)], scroll=ft.ScrollMode.AUTO,
                                           expand=True),
                         expand=True, bgcolor=T["bg"], padding=ft.padding.symmetric(horizontal=12, vertical=14)),
        ], spacing=0, expand=True))

    def rerender_settings(sub):
        """Перерисовать раздел настроек, если пользователь всё ещё на нём (вызывается и из фоновых потоков)."""
        if state["screen"] == "settings" and state.get("settings_sub") == sub:
            render_settings_screen(sub)

    def go_sub(sub):
        return lambda e: render_settings_screen(sub)

    def note(text, color=None):
        return ft.Container(content=ft.Text(text, size=12, color=color or T["muted"]),
                            padding=ft.padding.symmetric(horizontal=16, vertical=8))

    # ---------------- главный экран настроек
    def settings_main():
        u = state["user"]
        th_name = (THEMES.get(appearance.get("theme")) or THEMES["night"])["name"]
        net_txt = {"online": "подключено", "connecting": "подключение…"}.get(str(state["net"]), "нет соединения")
        privacy_bits = []
        if u.get("hide_online"):
            privacy_bits.append("онлайн скрыт")
        if not prefs.get("send_read", True):
            privacy_bits.append("без отметок о прочтении")
        if u.get("hide_search"):
            privacy_bits.append("скрыт из поиска")
        gif_txt = "поиск включён" if giphy_key() else "ключ не задан"

        profile_card = ft.Container(
            content=ft.Row([
                make_avatar_widget(u["username"], u.get("avatar_path"), radius=34),
                ft.Column([
                    ft.Text(u.get("name") or u["username"], size=20, weight=ft.FontWeight.BOLD, color=T["text"],
                            max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                    ft.Text(f"@{u['username']}", size=14, color=T["link"]),
                    ft.Text(u.get("bio") or "Добавь пару слов о себе", size=12, color=T["muted"], max_lines=1,
                            overflow=ft.TextOverflow.ELLIPSIS, italic=not u.get("bio")),
                ], spacing=1, expand=True),
                ft.Icon(ft.Icons.CHEVRON_RIGHT, color=T["faint"]),
            ], spacing=14),
            bgcolor=T["card"], border_radius=18, padding=16, ink=True, on_click=go_sub("profile"))

        return [
            profile_card,
            section("Аккаунт", [
                nav_row(ft.Icons.PERSON_OUTLINE, "Профиль", "Фото, ник, о себе", go_sub("profile"), "#3E8EDE"),
                nav_row(ft.Icons.KEY_OUTLINED, "Сменить пароль", "Пароль от аккаунта и ключей",
                        lambda e: open_change_password(), "#F08A24"),
            ]),
            section("Настройки", [
                nav_row(ft.Icons.NOTIFICATIONS_OUTLINED, "Уведомления",
                        "включены" if prefs.get("notify", True) else "выключены", go_sub("notifications"),
                        "#E05A9C"),
                nav_row(ft.Icons.LOCK_OUTLINE, "Конфиденциальность",
                        ", ".join(privacy_bits) or "всё видно собеседникам", go_sub("privacy"), "#2FB67C"),
                nav_row(ft.Icons.CHAT_BUBBLE_OUTLINE, "Чаты", "Отправка, время, фото, эмодзи", go_sub("chats"),
                        "#1FB5C4"),
                nav_row(ft.Icons.PALETTE_OUTLINED, "Оформление", f"Тема «{th_name}», фон, шрифт",
                        lambda e: render_appearance_screen(), "#8E6CEF"),
                nav_row(ft.Icons.GIF_BOX_OUTLINED, "GIF (GIPHY)", gif_txt, go_sub("gif"), "#F05454"),
                nav_row(ft.Icons.STORAGE_OUTLINED, "Данные и память", "Размер кэша, очистка, папка загрузок",
                        go_sub("data"), "#5C9DFF"),
                nav_row(ft.Icons.WIFI, "Сеть и устройство", net_txt, go_sub("network"), "#3DBE8B"),
            ]),
            section("Безопасность", [
                nav_row(ft.Icons.VERIFIED_USER_OUTLINED, "Ключи и аккаунт", "Отпечаток ключа, удаление аккаунта",
                        go_sub("security"), "#607D8B"),
            ]),
            section("Ещё", [
                nav_row(ft.Icons.INFO_OUTLINE, "О приложении", f"CatChat {APP_VERSION}", go_sub("about"), "#7986CB"),
                nav_row(ft.Icons.LOGOUT, "Выйти из аккаунта", "Чаты и вложения на этом устройстве будут удалены",
                        color=T["danger"],
                        on_click=lambda e: confirm("Выйти из аккаунта?", "Чаты и вложения на этом устройстве "
                                                   "будут удалены. Войти снова можно по @user и паролю.",
                                                   logout_and_wipe, yes_text="Выйти")),
            ]),
            ft.Text(f"CatChat {APP_VERSION} · © {COMPANY_NAME}", size=11, color=T["faint"],
                    text_align=ft.TextAlign.CENTER),
        ]

    # ---------------- профиль
    def settings_profile():
        u = state["user"]

        def handle_avatar(path):
            data = compress_image_bytes(path, max_size=512, quality=82)
            if data and len(data) > 120_000:
                data = compress_image_bytes(path, max_size=360, quality=75)
            if not data:
                show_notify("Не удалось сжать картинку", error=True)
                return
            old = u.get("avatar_path")
            u["avatar_path"] = cache_write(f"avatar_me_{hashlib.sha1(data).hexdigest()[:8]}.jpg", data)
            if old and old != u["avatar_path"]:
                cache_remove(old)
            save_user()
            ok = publish_profile()
            show_notify("Аватарка обновлена!" if ok else "Сохранено локально, но сервер не ответил", error=not ok)
            rerender_settings("profile")

        def remove_avatar():
            def go():
                old = u.get("avatar_path")
                u["avatar_path"] = None
                save_user()
                cache_remove(old)
                publish_profile()
                rerender_settings("profile")
            page.run_thread(go)

        name_field = text_field(label="Ник (имя в чатах)", value=u.get("name") or "", max_length=32)
        bio_field = text_field(label="О себе", value=u.get("bio") or "", max_length=BIO_MAX, multiline=True,
                               min_lines=2, max_lines=4, hint_text="Например: люблю котиков и кофе ☕")
        save_btn = primary_button("Сохранить", icon=ft.Icons.CHECK)

        def save(e=None):
            new_name = (name_field.value or "").strip()
            new_bio = (bio_field.value or "").strip()[:BIO_MAX]
            if not new_name:
                show_notify("Ник не может быть пустым", error=True)
                return
            u["name"], u["bio"] = new_name, new_bio
            save_user()
            save_btn.disabled = True
            safe_update()

            def go():
                ok = publish_profile()
                show_notify("Профиль сохранён" if ok else "Сохранено локально, сервер не ответил", error=not ok)
                save_btn.disabled = False
                safe_update()
            page.run_thread(go)

        save_btn.on_click = save
        name_field.on_submit = save

        def copy_user(e):
            try:
                page.set_clipboard(f"@{u['username']}")
                show_notify("@user скопирован")
            except Exception:
                pass

        has_photo = bool(u.get("avatar_path"))
        return [
            ft.Container(content=ft.Column([
                ft.Container(content=make_avatar_widget(u["username"], u.get("avatar_path"), radius=56),
                             on_click=lambda e: open_image(u["avatar_path"], fname="avatar.jpg",
                                                           title=u.get("name"), subtitle=f"@{u['username']}")
                             if has_photo else pick_file(lambda p, n: handle_avatar(p), "image"),
                             border_radius=60, tooltip="Открыть фото" if has_photo else "Выбрать фото"),
                ft.Row([
                    ft.OutlinedButton("Сменить фото" if has_photo else "Выбрать фото",
                                      icon=ft.Icons.PHOTO_CAMERA_OUTLINED,
                                      on_click=lambda e: pick_file(lambda p, n: handle_avatar(p), "image")),
                    ft.TextButton("Убрать", icon=ft.Icons.DELETE_OUTLINE, visible=has_photo,
                                  on_click=lambda e: confirm("Убрать фото?", "Аватарка пропадёт и у собеседников.",
                                                             remove_avatar, yes_text="Убрать")),
                ], alignment=ft.MainAxisAlignment.CENTER, wrap=True),
            ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=10), padding=10),
            section("Публичные данные", [
                ft.Container(content=ft.Column([name_field, bio_field, ft.Row([save_btn],
                                                alignment=ft.MainAxisAlignment.END)], spacing=10),
                             padding=ft.padding.symmetric(horizontal=14, vertical=10)),
            ], footer="Ник, фото и «о себе» видят все, кто найдёт тебя по @user."),
            section("Имя пользователя", [
                nav_row(ft.Icons.ALTERNATE_EMAIL, f"@{u['username']}", "Нажми, чтобы скопировать", copy_user,
                        trailing=ft.Icon(ft.Icons.CONTENT_COPY, color=T["faint"], size=18)),
            ], footer="@user нельзя изменить: к нему привязаны ключи шифрования."),
        ]

    # ---------------- уведомления
    def settings_notifications():
        def toggle(key):
            def h(val):
                set_pref(key, bool(val))
                rerender_settings("notifications")
            return h

        rows = [
            switch_row(ft.Icons.NOTIFICATIONS_ACTIVE_OUTLINED, "Уведомления о сообщениях",
                       "Всплывающее уведомление, когда чат не открыт", prefs.get("notify", True), toggle("notify"),
                       "#E05A9C"),
        ]
        if prefs.get("notify", True):
            rows.append(switch_row(ft.Icons.SHORT_TEXT, "Показывать текст", "Иначе — только «новое сообщение»",
                                   prefs.get("notify_preview", True), toggle("notify_preview"), "#F08A24"))
        rows.append(switch_row(ft.Icons.TAB_OUTLINED, "Счётчик в заголовке окна", "(3) CatChat — сколько непрочитанных",
                               prefs.get("title_badge", True), toggle("title_badge"), "#3E8EDE"))
        return [
            section("Сообщения", rows),
            section("", [nav_row(ft.Icons.PLAY_CIRCLE_OUTLINE, "Проверить уведомление", None,
                                 lambda e: show_notify("💬 CatChat: так выглядит уведомление"), "#2FB67C")]),
            note("Системные push-уведомления, когда приложение закрыто, пока не поддерживаются: сообщения "
                 "доставятся при следующем входе."),
        ]

    # ---------------- конфиденциальность
    def settings_privacy():
        u = state["user"]

        def toggle_hide_online(val):
            u["hide_online"] = bool(val)
            save_user()
            publish_status(not val)
            show_notify("Сохранено")

        def toggle_hide_search(val):
            u["hide_search"] = bool(val)
            save_user()
            page.run_thread(lambda: show_notify("Сохранено" if publish_profile()
                                                else "Сервер не ответил, попробуй ещё раз", error=False))

        def toggle_pref(key):
            return lambda val: (set_pref(key, bool(val)), show_notify("Сохранено"))

        return [
            section("Кто что видит", [
                switch_row(ft.Icons.VISIBILITY_OFF_OUTLINED, "Скрывать «в сети»", "Никто не увидит, что ты онлайн",
                           bool(u.get("hide_online")), toggle_hide_online, "#2FB67C"),
                switch_row(ft.Icons.PERSON_SEARCH_OUTLINED, "Запретить поиск по @user",
                           "Найти смогут только те, у кого ты уже есть", bool(u.get("hide_search")),
                           toggle_hide_search, "#F08A24"),
            ]),
            section("В переписке", [
                switch_row(ft.Icons.DONE_ALL, "Отметки о прочтении", "Синие галочки у собеседника",
                           prefs.get("send_read", True), toggle_pref("send_read"), "#3E8EDE"),
                switch_row(ft.Icons.KEYBOARD_OUTLINED, "Показывать «печатает…»", "Собеседник видит, что ты пишешь",
                           prefs.get("send_typing", True), toggle_pref("send_typing"), "#8E6CEF"),
            ], footer="Сообщения и вложения всегда шифруются сквозным шифрованием — их не может прочитать "
                      "даже сервер. Истории не шифруются."),
        ]

    # ---------------- чаты
    def settings_chats():
        def toggle_pref(key, rerender=False):
            def h(val):
                set_pref(key, bool(val))
                if rerender:
                    rerender_settings("chats")
            return h

        quality = ft.RadioGroup(
            value=prefs.get("photo_quality") or "standard",
            on_change=lambda e: (set_pref("photo_quality", e.control.value), show_notify("Сохранено")),
            content=ft.Column([
                ft.Radio(value=k, label=f"{v[0]} — до {v[1]} px", active_color=T["accent"],
                         label_style=ft.TextStyle(color=T["text"]))
                for k, v in PHOTO_QUALITY.items()], spacing=0))
        n_gifs = len(store.gifs())
        return [
            section("Отправка", [
                switch_row(ft.Icons.KEYBOARD_RETURN, "Отправлять по Enter",
                           "Новая строка — Shift+Enter" if prefs.get("enter_sends", True)
                           else "Сейчас: Enter — новая строка, Ctrl+Enter — отправить",
                           prefs.get("enter_sends", True), toggle_pref("enter_sends", True), "#1FB5C4"),
            ]),
            section("Качество фото", [ft.Container(content=quality, padding=ft.padding.symmetric(horizontal=8))],
                    footer="Чем выше качество, тем больше файл. Фото всё равно ужимается до лимита брокера "
                           f"({MAX_FILE_BYTES // 1000} КБ)."),
            section("Вид сообщений", [
                switch_row(ft.Icons.SCHEDULE, "24-часовой формат", "14:30 вместо 2:30 PM",
                           prefs.get("time_24h", True), toggle_pref("time_24h", True), "#F08A24"),
                switch_row(ft.Icons.EMOJI_EMOTIONS_OUTLINED, "Крупные эмодзи",
                           "Сообщение из 1–3 эмодзи — большим размером", prefs.get("big_emoji", True),
                           toggle_pref("big_emoji"), "#FFB300"),
                nav_row(ft.Icons.FORMAT_SIZE, "Размер шрифта и фон чата", "Настраивается в «Оформлении»",
                        lambda e: render_appearance_screen(), "#8E6CEF"),
            ]),
            section("Мои GIF", [
                nav_row(ft.Icons.DELETE_SWEEP_OUTLINED, "Очистить «Мои GIF»", f"Сохранено: {n_gifs}",
                        (lambda e: confirm("Очистить «Мои GIF»?", "Все сохранённые GIF будут удалены.",
                                           clear_my_gifs, yes_text="Очистить")) if n_gifs else None, T["danger"]),
            ]),
        ]

    def clear_my_gifs():
        for rel in store.gifs():
            cache_remove(rel)
        store.clear_all_gifs()
        show_notify("«Мои GIF» очищены")
        if state["screen"] == "settings":
            render_settings_screen(state.get("settings_sub"))

    # ---------------- GIF
    def settings_gif():
        saved_key = store.kv_get("giphy_key") or ""
        key_field = text_field(label="API-ключ GIPHY", value=saved_key, password=True, can_reveal_password=True,
                               expand=True, hint_text="32 символа латиницей")
        key_status = ft.Text("", size=12, color=T["muted"])
        if not saved_key and clean_giphy_key(GIPHY_API_KEY):
            key_status.value = "Используется встроенный ключ CatChat — поиск GIF уже работает. " \
                               "Свой ключ нужен, только если встроенный упрётся в лимит."
        elif saved_key:
            key_status.value = "Ключ сохранён. Нажми ✓, чтобы проверить его."
        key_ring = ft.ProgressRing(width=16, height=16, stroke_width=2, visible=False)

        def check_key(e=None):
            raw = (key_field.value or "").strip()
            if raw and not clean_giphy_key(raw):
                key_status.value, key_status.color = ("Ключ выглядит неправильно: нужен 32-символьный API-ключ "
                                                      "из developers.giphy.com"), T["danger"]
                safe_update()
                return
            store.kv_set("giphy_key", raw)
            if not raw:
                key_status.value, key_status.color = "Ключ удалён. Работают только «Мои GIF».", T["muted"]
                safe_update()
                return
            key_status.value, key_status.color = "Проверяем ключ…", T["muted"]
            key_ring.visible = True
            safe_update()

            def go():
                try:
                    giphy_search("cat", raw, limit=1)
                    key_status.value, key_status.color = "✓ Ключ работает — поиск GIF включён.", T["online"]
                except GiphyError as ex:
                    key_status.value, key_status.color = str(ex), T["danger"]
                except Exception:
                    key_status.value, key_status.color = "Не удалось проверить ключ", T["danger"]
                key_ring.visible = False
                safe_update()
            page.run_thread(go)
        key_field.on_submit = check_key

        return [
            section("Ключ GIPHY", [
                ft.Container(content=ft.Column([
                    ft.Row([key_field, key_ring,
                            ft.IconButton(icon=ft.Icons.CHECK_CIRCLE, icon_color=T["accent"],
                                          tooltip="Сохранить и проверить", on_click=check_key)],
                           vertical_alignment=ft.CrossAxisAlignment.CENTER),
                    key_status,
                ], spacing=4), padding=ft.padding.symmetric(horizontal=14, vertical=8)),
            ]),
            section("Как получить ключ", [
                note("1. Открой developers.giphy.com и войди (бесплатно).\n"
                     "2. Create an App → выбери API → дай любое название.\n"
                     "3. Скопируй API Key и вставь сюда, нажми ✓."),
                ft.Container(content=ft.TextButton("Открыть developers.giphy.com", icon=ft.Icons.OPEN_IN_NEW,
                                                   url="https://developers.giphy.com/dashboard/"),
                             padding=ft.padding.only(left=6, bottom=6)),
            ], footer="Без ключа работают «Мои GIF» и отправка GIF с устройства. Если пишет «нет доступа к "
                      "api.giphy.com», GIPHY может быть заблокирован у провайдера — попробуй VPN."),
        ]

    # ---------------- данные и память
    def settings_data():
        att_size, att_n = dir_size(CACHE_REL, exclude_prefixes=("avatar_", "story_", "gif_"))
        av_size, av_n = dir_size(CACHE_REL, prefix="avatar_")
        st_size, st_n = dir_size(CACHE_REL, prefix="story_")
        gif_size, gif_n = dir_size(CACHE_REL, prefix="gif_")
        wall_size, wall_n = dir_size(WALL_REL)
        try:
            db_size = os.path.getsize(DB_PATH)
        except Exception:
            db_size = 0
        total = att_size + av_size + st_size + gif_size + wall_size + db_size

        def usage_row(icon, title, size, count, color):
            return nav_row(icon, title, f"{count} файл(ов)" if count is not None else None, color=color,
                           trailing=ft.Text(fmt_size(size), color=T["muted"], size=13))

        def clear_attachments():
            def go():
                for rel in store.all_files():
                    cache_remove(rel)
                show_notify("Вложения удалены")
                rerender_settings("data")
            page.run_thread(go)

        def clear_stories():
            for s in store.fresh_stories() + store.expired_stories():
                if s.get("author") != me():
                    cache_remove(s.get("media_path"))
                    store.delete_story(s["author"])
            show_notify("Кэш историй очищен")
            rerender_settings("data")

        dl = downloads_dir()

        def choose_dir(e):
            def got(path):
                if os.path.isdir(path):
                    set_pref("downloads_dir", path)
                    show_notify("Папка сохранена")
                    rerender_settings("data")
            dir_cb["fn"] = got
            dir_picker.get_directory_path(dialog_title="Куда сохранять файлы")

        def reset_dir(e):
            set_pref("downloads_dir", None)
            rerender_settings("data")

        dl_rows = [nav_row(ft.Icons.FOLDER_OUTLINED, "Папка для сохранения", dl, color="#F08A24",
                           trailing=ft.TextButton("Изменить", on_click=choose_dir) if is_desktop else None)]
        if prefs.get("downloads_dir") and is_desktop:
            dl_rows.append(nav_row(ft.Icons.RESTART_ALT, "По умолчанию", DOWNLOADS_DIR, reset_dir, "#607D8B"))

        return [
            ft.Container(content=ft.Column([
                ft.Text(fmt_size(total), size=30, weight=ft.FontWeight.BOLD, color=T["text"]),
                ft.Text(f"занято на устройстве · сообщений: {store.message_count()}", size=12, color=T["muted"]),
            ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=2),
                bgcolor=T["card"], border_radius=18, padding=18),
            section("Что занимает место", [
                usage_row(ft.Icons.ATTACH_FILE, "Вложения чатов", att_size, att_n, "#3E8EDE"),
                usage_row(ft.Icons.ACCOUNT_CIRCLE_OUTLINED, "Аватарки", av_size, av_n, "#2FB67C"),
                usage_row(ft.Icons.AUTO_STORIES_OUTLINED, "Истории", st_size, st_n, "#E05A9C"),
                usage_row(ft.Icons.GIF_BOX_OUTLINED, "Мои GIF", gif_size, gif_n, "#F05454"),
                usage_row(ft.Icons.WALLPAPER, "Фоны", wall_size, wall_n, "#8E6CEF"),
                usage_row(ft.Icons.DATASET_OUTLINED, "База сообщений", db_size, None, "#607D8B"),
            ]),
            section("Очистка", [
                nav_row(ft.Icons.AUTO_STORIES_OUTLINED, "Очистить кэш историй", "Чужие истории загрузятся снова",
                        lambda e: clear_stories(), "#E05A9C"),
                nav_row(ft.Icons.DELETE_SWEEP_OUTLINED, "Удалить вложения всех чатов",
                        "Фото, видео и файлы. Сами сообщения останутся", color=T["danger"],
                        on_click=lambda e: confirm("Удалить все вложения?",
                                                   "Фото, GIF, видео и файлы из всех чатов будут удалены с этого "
                                                   "устройства. Вернуть их нельзя.", clear_attachments,
                                                   yes_text="Удалить")),
            ]),
            section("Сохранение файлов", dl_rows,
                    footer="Сюда попадают файлы по кнопке «Сохранить»."),
        ]

    # ---------------- сеть
    def settings_network():
        net = str(state["net"])
        color = {"online": T["online"], "connecting": "#FFA726"}.get(net, T["danger"])
        txt = {"online": "Подключено", "connecting": "Подключение…"}.get(net, "Нет соединения")
        busy = ft.ProgressRing(width=16, height=16, stroke_width=2, visible=False)

        def reconnect(e):
            busy.visible = True
            safe_update()

            def go():
                stop_mqtt()
                time.sleep(0.5)
                start_mqtt()
                time.sleep(2.5)
                rerender_settings("network")
            page.run_thread(go)

        return [
            ft.Container(content=ft.Row([
                ft.Container(width=14, height=14, border_radius=7, bgcolor=color),
                ft.Text(txt, size=18, weight=ft.FontWeight.BOLD, color=T["text"], expand=True),
                busy,
                ft.TextButton("Переподключиться", icon=ft.Icons.REFRESH, on_click=reconnect),
            ], spacing=12), bgcolor=T["card"], border_radius=18, padding=16),
            section("Сервер", [
                nav_row(ft.Icons.DNS_OUTLINED, "Брокер MQTT", f"{MQTT_HOST}:{MQTT_PORT}", color="#3DBE8B"),
                nav_row(ft.Icons.HTTPS_OUTLINED if MQTT_USE_TLS else ft.Icons.NO_ENCRYPTION_GMAILERRORRED_OUTLINED,
                        "Защищённое соединение (TLS)", "включено" if MQTT_USE_TLS else "выключено",
                        color="#2FB67C" if MQTT_USE_TLS else T["danger"]),
            ], footer="Сервер задаётся переменными окружения CATCHAT_MQTT_HOST / CATCHAT_MQTT_PORT / "
                      "CATCHAT_MQTT_TLS."),
            section("Это устройство", [
                nav_row(ft.Icons.DEVICES_OUTLINED, "ID устройства", device_id, color="#607D8B"),
                nav_row(ft.Icons.COMPUTER if is_desktop else ft.Icons.SMARTPHONE, "Платформа",
                        "веб" if page.web else str(page.platform.value if page.platform else "—"), color="#7986CB"),
            ], footer="Можно одновременно сидеть с ПК и телефона: у каждого устройства своё подключение."),
        ]

    # ---------------- безопасность
    def settings_security():
        ident = state["identity"]
        return [
            section("Мой отпечаток ключа", [
                ft.Container(content=ft.Text(fingerprint(ident["enc_pub"], ident["sign_pub"]), selectable=True,
                                             size=14, color=T["text"], font_family="monospace"),
                             padding=ft.padding.symmetric(horizontal=16, vertical=12)),
            ], footer="Сверь его с собеседником (в чате: 🔒), чтобы убедиться, что переписку никто не подменяет."),
            section("Аккаунт", [
                nav_row(ft.Icons.KEY_OUTLINED, "Сменить пароль", "Старый пароль перестанет подходить",
                        lambda e: open_change_password(), "#F08A24"),
                nav_row(ft.Icons.PERSON_REMOVE_OUTLINED, "Удалить аккаунт", "Профиль исчезнет с сервера, @user "
                        "освободится", lambda e: open_delete_account(), T["danger"]),
            ]),
        ]

    # ---------------- о приложении
    def settings_about():
        acc = T["accent"]
        return [
            ft.Container(content=ft.Column([
                ft.Container(content=ft.Text("🐱", size=40), width=80, height=80, border_radius=24,
                             alignment=ft.alignment.center,
                             gradient=ft.LinearGradient(begin=ft.alignment.top_left, end=ft.alignment.bottom_right,
                                                        colors=[acc, ft.Colors.with_opacity(0.6, acc)])),
                ft.Text("CatChat", size=24, weight=ft.FontWeight.BOLD, color=T["text"]),
                ft.Text(f"Версия {APP_VERSION}", size=13, color=T["muted"]),
            ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=6),
                bgcolor=T["card"], border_radius=18, padding=20),
            section("Информация", [
                nav_row(ft.Icons.DESCRIPTION_OUTLINED, "Пользовательское соглашение",
                        f"Принята версия {state['user'].get('terms_version', '—')}", lambda e: open_terms(),
                        "#1FB5C4"),
                nav_row(ft.Icons.BUSINESS_OUTLINED, "Разработчик", COMPANY_NAME, color="#7986CB"),
                nav_row(ft.Icons.MAIL_OUTLINE, "Связаться", CONTACT_EMAIL, color="#E05A9C",
                        trailing=ft.IconButton(icon=ft.Icons.CONTENT_COPY, icon_color=T["faint"], icon_size=18,
                                               tooltip="Скопировать",
                                               on_click=lambda e: (page.set_clipboard(CONTACT_EMAIL),
                                                                   show_notify("Скопировано")))),
            ]),
            section("Технологии", [
                note("Сквозное шифрование X25519 + AES-256-GCM, подписи Ed25519. Сообщения передаются через "
                     "MQTT-брокер и хранятся только на устройствах."),
            ]),
        ]

    # ---------------- смена пароля / удаление аккаунта (диалоги открываются с экрана, не поверх диалога)
    def open_change_password():
        cur = text_field(label="Текущий пароль", password=True, can_reveal_password=True, autofocus=True)
        new1 = text_field(label="Новый пароль (минимум 6 символов)", password=True, can_reveal_password=True)
        new2 = text_field(label="Повтори новый пароль", password=True, can_reveal_password=True)
        err = ft.Text("", size=12, color=T["danger"])
        ring = ft.ProgressRing(width=18, height=18, stroke_width=2, visible=False)
        ok_btn = ft.ElevatedButton("Сменить", bgcolor=T["accent"], color="white")

        def fail(text):
            err.value = text
            ring.visible = False
            ok_btn.disabled = False
            safe_update()

        def go(old_pwd, new_pwd):
            u = state["user"]
            if not verify_password(old_pwd, u.get("auth") or {}):
                fail("Неверный текущий пароль")
                return
            backup = (u["auth"], u["key_blob"])
            u["auth"] = make_password_record(new_pwd)
            u["key_blob"] = wrap_identity(state["identity"], new_pwd, u["username"])
            if not publish_profile():
                u["auth"], u["key_blob"] = backup
                fail("Сервер не ответил — пароль не изменён")
                return
            save_user()
            close_dialog()
            show_notify("Пароль изменён")

        def submit(e=None):
            if len(new1.value or "") < 6:
                fail("Новый пароль должен быть минимум 6 символов")
                return
            if (new1.value or "") != (new2.value or ""):
                fail("Пароли не совпадают")
                return
            err.value = ""
            ring.visible = True
            ok_btn.disabled = True
            safe_update()
            page.run_thread(go, (cur.value or "").strip(), (new1.value or "").strip())

        ok_btn.on_click = submit
        new2.on_submit = submit
        open_dialog(ft.AlertDialog(
            title=ft.Text("Смена пароля", weight=ft.FontWeight.BOLD),
            content=ft.Column([
                ft.Text("Пароль защищает и вход, и ключи шифрования. Восстановить его нельзя — запомни новый.",
                        size=12, color=T["muted"]),
                cur, new1, new2, ft.Row([ring, err], spacing=8)], tight=True, spacing=10, width=320),
            actions=[ft.TextButton("Отмена", on_click=lambda e: close_dialog()), ok_btn]))

    def open_delete_account():
        pwd = text_field(label="Пароль для подтверждения", password=True, can_reveal_password=True, autofocus=True)
        err = ft.Text("", size=12, color=T["danger"])
        ring = ft.ProgressRing(width=18, height=18, stroke_width=2, visible=False)
        del_btn = ft.ElevatedButton("Удалить навсегда", bgcolor=T["danger"], color="white")

        def fail(text):
            err.value = text
            ring.visible = False
            del_btn.disabled = False
            safe_update()

        def go(password):
            u = state["user"]
            if not verify_password(password, u.get("auth") or {}):
                fail("Неверный пароль")
                return
            nick = u["username"]
            infos = [publish_raw(t_story(nick), b"", retain=True),
                     publish_raw(t_status(nick), b"", retain=True),
                     publish_raw(t_registry(nick), b"", retain=True)]  # пустой retained = профиль удалён
            if infos[-1] is None:
                fail("Нет соединения с сервером — попробуй позже")
                return
            for info in infos:
                try:
                    if info:
                        info.wait_for_publish(5)
                except Exception:
                    pass
            if not infos[-1].is_published():
                fail("Сервер не подтвердил удаление — попробуй ещё раз")
                return
            client = state["client"]  # отключаемся без публикации «не в сети», чтобы не оставить следов
            state["client"] = None
            try:
                client.loop_stop()
                client.disconnect()
            except Exception:
                pass
            close_dialog()
            logout_and_wipe()
            show_notify("Аккаунт удалён")

        def submit(e=None):
            err.value = ""
            ring.visible = True
            del_btn.disabled = True
            safe_update()
            page.run_thread(go, (pwd.value or "").strip())

        del_btn.on_click = submit
        pwd.on_submit = submit
        open_dialog(ft.AlertDialog(
            title=ft.Text("Удалить аккаунт?", weight=ft.FontWeight.BOLD),
            content=ft.Column([
                ft.Text("Профиль и ключи будут удалены с сервера, а все данные — с этого устройства. "
                        "Войти в этот аккаунт будет нельзя, @user освободится. У собеседников переписка останется.",
                        size=12, color=T["muted"]),
                pwd, ft.Row([ring, err], spacing=8)], tight=True, spacing=10, width=320),
            actions=[ft.TextButton("Отмена", on_click=lambda e: close_dialog()), del_btn]))

    # ------------------------------------------------------------ оформление

    @locked
    def render_appearance_screen():
        close_layer(update=False)
        state["screen"] = "appearance"
        state["active_peer"] = None
        chat_view["list"] = None
        ui["net_dot"] = ui["net_label"] = None
        page.clean()
        page.floating_action_button = None

        def set_and_rerender(**kw):
            appearance.update(kw)
            save_appearance()
            apply_theme()
            render_appearance_screen()

        def sample_bubble(text, mine):
            fs = int(appearance.get("font_size") or 15)
            fg = T["bubble_out_text"] if mine else T["text"]
            return ft.Row([ft.Container(
                content=ft.Column([ft.Text(text, size=fs, color=fg),
                                   ft.Row([ft.Text("12:30", size=10, color=ft.Colors.with_opacity(0.6, fg))] +
                                          ([ft.Icon(ft.Icons.DONE_ALL, size=14, color="#4FC3F7" if T["dark"]
                                                    else T["accent"])] if mine else []),
                                          spacing=3, tight=True)],
                                  tight=True, spacing=2, horizontal_alignment=ft.CrossAxisAlignment.END),
                bgcolor=T["bubble_out"] if mine else T["bubble_in"],
                padding=ft.padding.only(left=12, right=10, top=7, bottom=5),
                border_radius=ft.border_radius.only(top_left=18, top_right=18, bottom_left=18 if mine else 5,
                                                    bottom_right=5 if mine else 18))],
                alignment=ft.MainAxisAlignment.END if mine else ft.MainAxisAlignment.START)

        def build_preview():
            content = ft.Column([
                date_chip(time.time()),
                sample_bubble("Привет! Как тебе новый фон? 🐱", False),
                sample_bubble("Огонь! Теперь чат выглядит по-моему 😎", True),
            ], spacing=8)
            return ft.Container(content=wallpaper_wrap(ft.Container(content=content, padding=14)), height=230,
                                border_radius=18, clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
                                border=ft.border.all(1, T["divider"]))

        preview_holder = ft.Container(content=build_preview())

        def refresh_preview():
            preview_holder.content = build_preview()
            safe_update()

        # ---- темы
        theme_chips = []
        for key, th in THEMES.items():
            sel = appearance.get("theme") == key
            theme_chips.append(ft.Container(
                content=ft.Column([
                    ft.Container(content=ft.Column([
                        ft.Container(height=8, width=40, bgcolor=th["bubble_in"], border_radius=4),
                        ft.Container(height=8, width=30, bgcolor=T["accent"], border_radius=4),
                    ], spacing=5, horizontal_alignment=ft.CrossAxisAlignment.END), bgcolor=th["bg"], width=70,
                        height=50, border_radius=10, padding=8, border=ft.border.all(1, th["divider"])),
                    ft.Text(th["name"], size=12, color=T["text"]),
                ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=4, tight=True),
                padding=6, border_radius=14, border=ft.border.all(2, T["accent"] if sel else "transparent"),
                on_click=lambda e, k=key: set_and_rerender(theme=k)))

        # ---- акценты
        accent_dots = []
        for key, acc in ACCENTS.items():
            sel = appearance.get("accent") == key
            accent_dots.append(ft.Container(
                content=ft.Icon(ft.Icons.CHECK, color="white", size=18) if sel else None,
                width=38, height=38, border_radius=19, bgcolor=acc[0], alignment=ft.alignment.center,
                border=ft.border.all(3, T["text"]) if sel else None,
                on_click=lambda e, k=key: set_and_rerender(accent=k)))

        # ---- фоны
        def choose_wall(wid):
            set_and_rerender(wallpaper=wid)

        def pick_custom_wall(e):
            def got(path, name):  # фоновый поток
                data = compress_image_bytes(path, max_size=1600, quality=82)
                if not data:
                    show_notify("Не удалось обработать картинку", error=True)
                    return
                rel = f"{WALL_REL}/wall_{hashlib.sha1(data).hexdigest()[:12]}.jpg"
                try:
                    with open(abs_path(rel), "wb") as f:
                        f.write(data)
                except Exception:
                    traceback.print_exc()
                    show_notify("Не удалось сохранить фон", error=True)
                    return
                old = appearance.get("wall_path")
                if old and old != rel:
                    try:
                        os.remove(abs_path(old))
                    except Exception:
                        pass
                    _file_b64_cached.cache_clear()
                appearance.update(wallpaper="custom", wall_path=rel)
                save_appearance()
                show_notify("Фон установлен")
                if state["screen"] == "appearance":
                    render_appearance_screen()
            pick_file(got, "image")

        def wall_tile(wid, label, content=None, gradient=None, image=None, on_click=None):
            sel = (appearance.get("wallpaper") or "none") == wid
            return ft.Container(
                content=ft.Column([
                    ft.Container(content=content, width=72, height=96, border_radius=12, gradient=gradient,
                                 image=image, bgcolor=T["bg"], alignment=ft.alignment.center,
                                 border=ft.border.all(3, T["accent"]) if sel else ft.border.all(1, T["divider"])),
                    ft.Text(label, size=11, color=T["text"] if sel else T["muted"], width=76, max_lines=1,
                            overflow=ft.TextOverflow.ELLIPSIS, text_align=ft.TextAlign.CENTER),
                ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=4, tight=True),
                on_click=on_click or (lambda e, w=wid: choose_wall(w)))

        walls = [wall_tile("none", "Без фона", content=ft.Icon(ft.Icons.BLOCK, color=T["faint"]))]
        for wid, (label, colors) in WALLPAPERS.items():
            walls.append(wall_tile(wid, label, gradient=ft.LinearGradient(
                begin=ft.alignment.top_left, end=ft.alignment.bottom_right, colors=colors)))
        csrc = img_src(appearance.get("wall_path"))
        if csrc:
            walls.append(wall_tile("custom", "Моё фото", image=ft.DecorationImage(fit=ft.ImageFit.COVER, **csrc)))
        walls.append(wall_tile("_pick", "Загрузить…", content=ft.Icon(ft.Icons.ADD_PHOTO_ALTERNATE_OUTLINED,
                                                                     color=T["accent"], size=28),
                               on_click=pick_custom_wall))

        def slider_changed(key, val, cast=float):
            appearance[key] = cast(val)
            save_appearance()
            refresh_preview()

        dim_slider = ft.Slider(min=0, max=0.8, divisions=16, value=float(appearance.get("wall_dim") or 0),
                               label="{value}", active_color=T["accent"],
                               on_change_end=lambda e: slider_changed("wall_dim", round(e.control.value, 2)))
        blur_slider = ft.Slider(min=0, max=20, divisions=20, value=float(appearance.get("wall_blur") or 0),
                                label="{value}", active_color=T["accent"],
                                on_change_end=lambda e: slider_changed("wall_blur", round(e.control.value)))
        font_slider = ft.Slider(min=12, max=22, divisions=10, value=int(appearance.get("font_size") or 15),
                                label="{value}", active_color=T["accent"],
                                on_change_end=lambda e: slider_changed("font_size", round(e.control.value), int))

        def toggle_in_list(val):
            appearance["wall_in_list"] = bool(val)
            save_appearance()

        def labeled(title, ctrl, hint=None):
            items = [ft.Text(title, size=13, color=T["text"])]
            if hint:
                items.append(ft.Text(hint, size=11, color=T["muted"]))
            items.append(ctrl)
            return ft.Container(content=ft.Column(items, spacing=2), padding=ft.padding.symmetric(horizontal=14,
                                                                                                vertical=6))

        def reset(e):
            appearance.clear()
            appearance.update(DEFAULT_APPEARANCE)
            save_appearance()
            apply_theme()
            render_appearance_screen()

        body = ft.Column([
            preview_holder,
            section("Тема", [ft.Container(content=ft.Row(theme_chips, wrap=True, spacing=6, run_spacing=6),
                                          padding=10)]),
            section("Акцентный цвет", [ft.Container(content=ft.Row(accent_dots, wrap=True, spacing=12,
                                                                   run_spacing=12), padding=14)]),
            section("Фон чата", [
                ft.Container(content=ft.Row(walls, wrap=True, spacing=10, run_spacing=10), padding=12),
                labeled("Затемнение фона", dim_slider, "чтобы текст хорошо читался на ярких картинках"),
                labeled("Размытие фона", blur_slider),
                switch_row(ft.Icons.VIEW_LIST_OUTLINED, "Фон и в списке чатов", "Показывать фон на главном экране",
                           bool(appearance.get("wall_in_list")), toggle_in_list, color="#1FB5C4"),
            ]),
            section("Текст", [labeled("Размер шрифта сообщений", font_slider)]),
            ft.Row([ft.TextButton("Сбросить оформление", icon=ft.Icons.RESTART_ALT, on_click=reset)],
                   alignment=ft.MainAxisAlignment.CENTER),
            ft.Container(height=10),
        ], spacing=18, horizontal_alignment=ft.CrossAxisAlignment.STRETCH)

        page.add(ft.Column([
            screen_header("Оформление", render_settings_screen),
            ft.Container(content=ft.Column([centered(body)], scroll=ft.ScrollMode.AUTO, expand=True),
                         expand=True, bgcolor=T["bg"], padding=ft.padding.symmetric(horizontal=12, vertical=14)),
        ], spacing=0, expand=True))

    # ------------------------------------------------------------ поиск

    def open_search_dialog(e=None):
        search_field = text_field(label="@user друга", prefix_text="@", autofocus=True)
        status_lbl = ft.Text("", color=T["danger"], size=12, expand=True)
        ring = ft.ProgressRing(width=18, height=18, stroke_width=2, visible=False)
        find_btn = ft.ElevatedButton("Найти", bgcolor=T["accent"], color="white", icon=ft.Icons.SEARCH)

        def set_status(text, color=None, busy=False):
            status_lbl.value, status_lbl.color = text, color or T["danger"]
            ring.visible = busy
            find_btn.disabled = busy
            safe_update()

        def do_search(target):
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
                show_notify(f"⚠ У {display_name(target)} изменился ключ шифрования!", error=True)
            store.ensure_chat(target)
            subscribe_peer(target)
            close_dialog()
            render_chat_room(target)

        def start_chat(e):
            target = (search_field.value or "").strip().lstrip("@").lower()
            if not target:
                return
            if target == me():
                set_status("Это твой собственный @user :)")
                return
            if not valid_nick(target):
                set_status("@user: латиница и цифры, минимум 3 символа")
                return
            set_status("Ищем пользователя…", T["link"], busy=True)
            page.run_thread(do_search, target)

        find_btn.on_click = start_chat
        search_field.on_submit = start_chat
        open_dialog(ft.AlertDialog(
            title=ft.Text("Новый чат", weight=ft.FontWeight.BOLD),
            content=ft.Column([
                ft.Text("Введи @user друга — его можно скопировать в профиле.", size=12, color=T["muted"]),
                search_field, ft.Row([ring, status_lbl], spacing=8)], tight=True, width=320, spacing=10),
            actions=[ft.TextButton("Отмена", on_click=lambda e: close_dialog()), find_btn]))

    # ------------------------------------------------------------ список чатов

    @locked
    def render_chats_list():
        close_layer(update=False)
        state["screen"] = "chats"
        state["active_peer"] = None
        chat_view["list"] = None
        chat_view["status"] = None
        page.clean()

        net_dot = ft.Container(width=8, height=8, border_radius=4, bgcolor=T["danger"])
        net_label = ft.Text("", size=12, color=T["muted"])
        ui["net_dot"], ui["net_label"] = net_dot, net_label

        for old_story in store.expired_stories():
            cache_remove(old_story.get("media_path"))
            store.delete_story(old_story["author"])

        contacts = {c["nick"]: c for c in store.contacts()}

        def avatar_of(nick):
            if nick == me():
                return state["user"].get("avatar_path")
            c = contacts.get(nick)
            return c["avatar_path"] if c else None

        search_field = text_field(hint_text="Поиск по чатам", prefix_icon=ft.Icons.SEARCH, height=44,
                                  content_padding=ft.padding.symmetric(horizontal=12, vertical=0),
                                  value=state.get("chat_filter") or "", text_size=14, border_radius=22)
        search_box = ft.Container(content=search_field, padding=ft.padding.only(left=12, right=12, top=4, bottom=6),
                                  bgcolor=T["panel"], visible=bool(state.get("chat_filter")))

        def toggle_search(e):
            search_box.visible = not search_box.visible
            if not search_box.visible and state.get("chat_filter"):
                state["chat_filter"] = ""
                search_field.value = ""
                fill_list()
            safe_update()
            if search_box.visible:
                try:
                    search_field.focus()
                except Exception:
                    pass

        me_nick = me()
        header = top_bar([
            ft.Container(content=make_avatar_widget(me_nick, avatar_of(me_nick), radius=19),
                         on_click=lambda e: open_profile(me_nick), border_radius=20, tooltip="Мой профиль",
                         padding=ft.padding.only(left=6)),
            ft.Container(width=6),
            ft.Column([ft.Text("CatChat", size=20, weight=ft.FontWeight.BOLD, color=T["text"]),
                       ft.Row([net_dot, net_label], spacing=6, vertical_alignment=ft.CrossAxisAlignment.CENTER)],
                      spacing=0, expand=True),
            icon_btn(ft.Icons.SEARCH, toggle_search, "Поиск по чатам"),
            icon_btn(ft.Icons.PALETTE_OUTLINED, lambda e: render_appearance_screen(), "Оформление"),
            icon_btn(ft.Icons.SETTINGS_OUTLINED, lambda e: render_settings_screen(), "Настройки"),
        ])

        # ---- истории
        stories_row = ft.Row(scroll=ft.ScrollMode.AUTO, spacing=14)
        my_story = store.get_story(me_nick)
        stories_row.controls.append(ft.Container(
            content=ft.Column([
                ft.Stack([
                    ft.Container(content=make_avatar_widget(me_nick, avatar_of(me_nick), radius=24),
                                 padding=2, border_radius=28,
                                 border=ft.border.all(2, T["accent"]) if my_story else None),
                    ft.Container(content=ft.Icon(ft.Icons.ADD, color="white", size=14), width=20, height=20,
                                 border_radius=10, bgcolor=T["accent"], alignment=ft.alignment.center,
                                 border=ft.border.all(2, T["panel"]), right=0, bottom=0),
                ], width=56, height=56),
                ft.Text("Моя история", size=11, color=T["muted"], width=66, text_align=ft.TextAlign.CENTER,
                        max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
            ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=3, tight=True),
            on_click=lambda e: view_story(my_story) if my_story else open_create_story(),
            on_long_press=lambda e: open_create_story(), tooltip="Нажми — посмотреть/создать, долго — новая"))
        for s in store.fresh_stories():
            if s["author"] == me_nick:
                continue
            stories_row.controls.append(ft.Container(
                content=ft.Column([
                    ft.Container(content=make_avatar_widget(s["author"], avatar_of(s["author"]), radius=24),
                                 padding=2, border_radius=30,
                                 border=ft.border.all(2.5, T["accent"])),
                    ft.Text(display_name(s["author"]), size=11, color=T["text"], width=66, max_lines=1,
                            overflow=ft.TextOverflow.ELLIPSIS, text_align=ft.TextAlign.CENTER),
                ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=3, tight=True),
                on_click=lambda e, sd=s: view_story(sd)))
        stories_bar = ft.Container(content=stories_row, bgcolor=T["panel"],
                                   padding=ft.padding.only(left=14, right=14, top=4, bottom=10))

        # ---- чаты
        chats_col = ft.ListView(expand=True, spacing=4, padding=ft.padding.symmetric(horizontal=8, vertical=8))
        unread = store.unread_counts(me_nick)
        items = []
        for row in store.all("SELECT peer, created FROM chats"):
            last = store.last_message(row["peer"])
            items.append((last["ts"] if last else row["created"], row["peer"], last))
        items.sort(key=lambda x: x[0], reverse=True)

        def hover(e):
            e.control.bgcolor = T["hover"] if e.data == "true" else (
                ft.Colors.with_opacity(0.82, T["card"]) if appearance.get("wall_in_list") and
                appearance.get("wallpaper") != "none" else None)
            e.control.update()

        def chat_item(ts, peer, last):
            preview = "Чат создан — напиши первым" if last is None else msg_preview(last)
            n = unread.get(peer, 0)
            meta_row = [ft.Text(fmt_list_time(ts) if last else "", size=12,
                                color=T["accent"] if n else T["muted"])]
            preview_row = []
            if last and last["sender"] == me_nick:
                icon_name, color = tick_style(last.get("status", ST_SENT))
                if color != "#4FC3F7" and color != T["accent"]:
                    color = T["muted"]
                preview_row.append(ft.Icon(icon_name, size=15, color=color))
            if typing_until.get(peer, 0) > time.time():
                preview, pcolor = "печатает…", T["link"]
            else:
                pcolor = T["muted"]
            preview_row.append(ft.Text(preview, size=14, color=pcolor, max_lines=1,
                                       overflow=ft.TextOverflow.ELLIPSIS, expand=True))
            if n:
                preview_row.append(ft.Container(content=ft.Text(str(n) if n < 100 else "99+", size=11, color="white",
                                                                weight=ft.FontWeight.BOLD),
                                                bgcolor=T["accent"], border_radius=11, alignment=ft.alignment.center,
                                                padding=ft.padding.symmetric(horizontal=7, vertical=2)))
            if peer in state["key_alerts"]:
                preview_row.append(ft.Icon(ft.Icons.WARNING_AMBER_ROUNDED, color=T["danger"], size=16))
            on_wall = appearance.get("wall_in_list") and appearance.get("wallpaper") != "none"
            item = ft.Container(
                content=ft.Row([
                    ft.Container(content=make_avatar_widget(peer, avatar_of(peer), radius=26,
                                                            online=state["peer_online"].get(peer, False)),
                                 on_click=lambda e, p=peer: open_profile(p), border_radius=28,
                                 tooltip="Профиль"),
                    ft.Column([
                        ft.Row([ft.Text(display_name(peer), weight=ft.FontWeight.BOLD, size=16, expand=True,
                                        max_lines=1, overflow=ft.TextOverflow.ELLIPSIS, color=T["text"]),
                                *meta_row], spacing=6),
                        ft.Row(preview_row, spacing=4),
                    ], expand=True, spacing=3),
                ], spacing=12),
                padding=ft.padding.symmetric(horizontal=10, vertical=10), border_radius=16,
                bgcolor=ft.Colors.with_opacity(0.82, T["card"]) if on_wall else None,
                on_click=lambda e, p=peer: render_chat_room(p),
                on_long_press=lambda e, p=peer: ask_delete_chat(p),
                on_hover=hover)
            return ft.GestureDetector(content=item, on_secondary_tap=lambda e, p=peer: ask_delete_chat(p))

        def fill_list():
            flt = (state.get("chat_filter") or "").strip().lower()
            controls = []
            for ts, peer, last in items:
                if flt and flt not in display_name(peer).lower() and flt not in peer:
                    continue
                controls.append(chat_item(ts, peer, last))
            if not items:
                controls.append(ft.Container(
                    content=ft.Column([
                        ft.Text("🐱", size=64),
                        ft.Text("Пока нет чатов", size=18, color=T["text"], weight=ft.FontWeight.BOLD),
                        ft.Text("Нажми ✎ внизу и найди друга по @user", size=13, color=T["muted"]),
                        ft.Container(height=6),
                        primary_button("Найти друга", open_search_dialog, icon=ft.Icons.PERSON_ADD_ALT_1),
                    ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=6),
                    padding=40, alignment=ft.alignment.center))
            elif not controls:
                controls.append(ft.Container(content=ft.Text("Ничего не найдено", color=T["muted"]), padding=30,
                                             alignment=ft.alignment.center))
            chats_col.controls = controls

        def on_filter(e):
            state["chat_filter"] = search_field.value or ""
            fill_list()
            safe_update()

        search_field.on_change = on_filter
        fill_list()

        page.floating_action_button = ft.FloatingActionButton(
            icon=ft.Icons.EDIT_OUTLINED, bgcolor=T["accent"], foreground_color="white", tooltip="Новый чат",
            on_click=open_search_dialog, shape=ft.RoundedRectangleBorder(radius=18))
        page.add(ft.Column([header, search_box, stories_bar, wallpaper_wrap(chats_col, for_list=True)],
                           spacing=0, expand=True))
        update_net_indicator()

    # ------------------------------------------------------------ вход / регистрация

    def render_auth_screen():
        close_layer(update=False)
        state["screen"] = "auth"
        state["active_peer"] = None
        chat_view["list"] = None
        ui["net_dot"] = ui["net_label"] = None
        page.clean()
        page.floating_action_button = None
        is_reg = (state["auth_mode"] == "register")

        name_field = text_field(label="Твой ник (как тебя будут видеть)", prefix_icon=ft.Icons.PERSON_OUTLINE,
                                visible=is_reg)
        nick_field = text_field(label="@user (латиница и цифры)", prefix_icon=ft.Icons.ALTERNATE_EMAIL)
        pass_field = text_field(label="Пароль (минимум 6 символов)", prefix_icon=ft.Icons.LOCK_OUTLINE,
                                password=True, can_reveal_password=True)
        err_text = ft.Text("", color=T["danger"], size=13, text_align=ft.TextAlign.CENTER)
        terms_cb = ft.Checkbox(value=False, active_color=T["accent"])
        terms_row = ft.Row([
            terms_cb,
            ft.Column([ft.Text("Я принимаю условия", size=12, color=T["text"]),
                       ft.TextButton("Пользовательское соглашение", on_click=lambda e: open_terms(),
                                     style=ft.ButtonStyle(padding=0))], spacing=0, tight=True),
        ], visible=is_reg)
        ring = ft.ProgressRing(width=22, height=22, stroke_width=3, visible=False, color=T["accent"])
        action_btn = primary_button("Создать аккаунт" if is_reg else "Войти", height=50)

        def switch_mode(mode):
            if state["auth_mode"] != mode:
                state["auth_mode"] = mode
                render_auth_screen()

        def seg(label, mode):
            sel = state["auth_mode"] == mode
            return ft.Container(content=ft.Text(label, size=14, weight=ft.FontWeight.W_600,
                                                color="white" if sel else T["muted"]),
                                bgcolor=T["accent"] if sel else None, border_radius=12, expand=True,
                                alignment=ft.alignment.center, padding=10, on_click=lambda e: switch_mode(mode))

        def busy(text):
            err_text.value, err_text.color = text, T["link"]
            ring.visible = True
            action_btn.disabled = True
            safe_update()

        def fail(text):
            err_text.value, err_text.color = text, T["danger"]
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

        def do_auth(nick, pwd, name):
            res = fetch_profiles([nick])
            if res == "ERROR":
                fail("Нет связи с сервером!")
                return
            existing = res.get(nick)

            if is_reg:
                if existing:
                    fail(f"@{nick} уже занят! Переключись на «Вход».")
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
                fail("Неверный @user или пароль!")
                return
            if not existing.get("_valid"):
                fail("Профиль в реестре повреждён или подделан.")
                return
            if not verify_password(pwd, existing.get("auth", {})):
                fail("Неверный @user или пароль!")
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
                             "avatar_path": avatar, "bio": str(existing.get("bio") or "")[:BIO_MAX],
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
            busy("Соединение с сервером…")
            page.run_thread(do_auth, nick, pwd, name)

        action_btn.on_click = submit_auth
        pass_field.on_submit = submit_auth
        nick_field.on_submit = lambda e: pass_field.focus()
        name_field.on_submit = lambda e: nick_field.focus()

        acc = T["accent"]
        logo = ft.Container(content=ft.Text("🐱", size=46), width=96, height=96, border_radius=30,
                            alignment=ft.alignment.center,
                            gradient=ft.LinearGradient(begin=ft.alignment.top_left, end=ft.alignment.bottom_right,
                                                       colors=[acc, ft.Colors.with_opacity(0.6, acc)]),
                            shadow=ft.BoxShadow(blur_radius=24, color=ft.Colors.with_opacity(0.45, acc),
                                                offset=ft.Offset(0, 8)))
        card = ft.Container(
            content=ft.Column([
                ft.Container(content=ft.Row([seg("Регистрация", "register"), seg("Вход", "login")], spacing=4),
                             bgcolor=T["input"], border_radius=14, padding=4),
                name_field, nick_field, pass_field, terms_row, err_text,
                ft.Row([ring], alignment=ft.MainAxisAlignment.CENTER, visible=True),
                action_btn,
            ], spacing=12, horizontal_alignment=ft.CrossAxisAlignment.STRETCH),
            bgcolor=T["card"], border_radius=24, padding=20, width=380,
            shadow=ft.BoxShadow(blur_radius=30, color=ft.Colors.with_opacity(0.25, "black"), offset=ft.Offset(0, 10)))

        page.add(ft.Container(
            content=ft.Column([
                ft.Container(height=TOP_PAD),
                logo,
                ft.Text("CatChat", size=32, weight=ft.FontWeight.BOLD, color=T["text"]),
                ft.Text("Защищённый мессенджер · сквозное шифрование", size=13, color=T["muted"]),
                ft.Container(height=8),
                card,
                ft.Container(height=4),
                ft.Text(f"v{APP_VERSION} · © {COMPANY_NAME}", size=11, color=T["faint"]),
            ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, alignment=ft.MainAxisAlignment.CENTER,
                scroll=ft.ScrollMode.AUTO, spacing=8),
            expand=True, alignment=ft.alignment.center, padding=16,
            gradient=ft.LinearGradient(begin=ft.alignment.top_center, end=ft.alignment.bottom_center,
                                       colors=[ft.Colors.with_opacity(0.22, acc), T["bg"], T["bg"]])))

    # ------------------------------------------------------------ клавиатура и закрытие окна (ПК)

    def on_key(e: ft.KeyboardEvent):
        if e.key == "Enter" and getattr(e, "ctrl", False) and state["screen"] == "chat" \
                and not prefs.get("enter_sends", True) and chat_view.get("send"):
            chat_view["send"](None)  # Ctrl+Enter — отправить, когда Enter переносит строку
            return
        if e.key != "Escape":
            return
        if layer["ctrl"] is not None:
            close_layer()
            return
        if dialogs:
            return  # диалог закрывается сам
        scr = state["screen"]
        if scr == "chat":
            render_chats_list()
        elif scr == "profile":
            profile_go_back()
        elif scr == "appearance":
            render_settings_screen()
        elif scr == "settings":
            if state.get("settings_sub"):
                render_settings_screen()
            else:
                render_chats_list()

    page.on_keyboard_event = on_key

    if is_desktop:
        def on_window_event(e):
            if e.type == ft.WindowEventType.CLOSE:
                try:
                    stop_mqtt()  # собеседники сразу видят «не в сети», а не через ~45 с по LWT
                except Exception:
                    traceback.print_exc()
                finally:
                    page.window.destroy()
        try:
            page.window.prevent_close = True
            page.window.on_event = on_window_event
            page.update()
        except Exception:
            traceback.print_exc()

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
