import flet as ft
import chat_tools as ct
import personal_sync as ps
import chat_extras as extras
import base64
import asyncio
import math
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
import zipfile
from datetime import datetime
from functools import lru_cache
from typing import Any

from PIL import Image, ImageOps
import paho.mqtt.client as mqtt

from cryptography.exceptions import InvalidSignature, InvalidTag
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ed25519, x25519
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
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
try:  # голосовые: запись и воспроизведение (пакеты flet-audio-recorder / flet-audio)
    import flet_audio_recorder as ftar
except Exception:
    ftar = None
try:
    import flet_audio as fta
except Exception:
    fta = None
try:  # разрешение на уведомления (Android 13+)
    import flet_permission_handler as fph
except Exception:
    fph = None
APP_VERSION = "1.0.0"
APP_BUILD = 10002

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


MSG_TYPES = ("text", "image", "file", "gif", "video", "voice")
CONTROL_TYPES = ("edit", "del", "react", "group", "feature")  # служебные пакеты: правка/удаление/реакция/группа
REACTIONS = ["👍", "❤️", "😂", "😮", "😢", "🔥", "🙏", "👎",
             "🥰", "😍", "🤣", "😭", "🤔", "🤯", "😎", "🥳",
             "👏", "🙌", "🤝", "💪", "🫶", "💯", "🎉", "✨",
             "🤗", "😱", "😴", "🤩", "🥹", "😡", "🤦", "✅"]
OUTBOX_RETRY = 60            # через сколько секунд повторять неподтверждённую отправку
OUTBOX_MAX_AGE = 7 * 86400   # сколько дней пытаться доставить
VOICE_MAX_SEC = 120
GROUP_MAX = 30
GROUP_NAME_MAX = 48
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
T_ADMIN = f"{TOPIC_ROOT}/admin/config"  # подписанная админом конфигурация мессенджера (retained)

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


def profile_clock(profile):
    return float(profile.get("profile_rev") or float(profile.get("ts") or 0) * 1000)


def own_profile_is_current(profile, user, identity):
    try:
        return (isinstance(profile, dict) and profile.get("username") == user.get("username")
                and profile.get("sign_pub") == identity["sign_pub"]
                and profile.get("enc_pub") == identity["enc_pub"]
                and verify_profile(profile) and math.isfinite(profile_clock(profile))
                and profile_clock(profile) >= float(user.get("profile_rev") or float(user.get("profile_ts") or 0) * 1000)
                and isinstance(profile.get("name"), str) and len(profile["name"]) <= 80
                and (not profile.get("avatar_b64") or isinstance(profile["avatar_b64"], str)
                     and len(profile["avatar_b64"]) <= 200000))
    except (ValueError, TypeError, KeyError):
        return False


def stage_chat_scroll(control, key=None):
    """Queue a zero-duration jump in the SAME Flet update, including first mount.

    Flet 0.28.3 auto_scroll always animates for one second. Its scroll_to method
    calls update() immediately, so stage its identical wire command before mount.
    """
    control.auto_scroll = False
    control._set_attr_json("method", {"n": "scroll_to", "i": uuid.uuid4().hex,
                                    "p": {"offset": None if key else -1,
                                          "key": key, "duration": 0}})


def scroll_is_at_bottom(pixels, maximum, threshold=80):
    return math.isfinite(pixels) and math.isfinite(maximum) and maximum - pixels <= threshold


def chat_is_readable(state, view, app_state, peer):
    return (state.get("screen") == "chat" and state.get("active_peer") == peer
            and view.get("peer") == peer and view.get("at_bottom", True)
            and app_state.get("fg", True))


class AnimatedEmoji(ft.Container):
    """Two local pulses only; Unicode text and protocol are unchanged."""
    def __init__(self, content):
        super().__init__(content=content, scale=1.0,
                         animate_scale=ft.Animation(240, ft.AnimationCurve.EASE_IN_OUT))
        self._alive = False

    def did_mount(self):
        self._alive = True
        self.page.run_task(self._pulse)

    def will_unmount(self):
        self._alive = False

    async def _pulse(self):
        for scale in (1.12, 1.0, 1.12, 1.0):
            await asyncio.sleep(0.26)
            if not self._alive:
                return
            try:
                self.scale = scale
                self.update()
            except (AssertionError, RuntimeError):
                return  # chat has already been unmounted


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
    if t == "voice":
        meta = m.get("meta") if isinstance(m.get("meta"), dict) else {}
        return f"🎤 Голосовое {fmt_duration(meta.get('dur', 0))}"
    return m.get("text") or ""


def fmt_duration(sec):
    try:
        sec = max(0, int(round(float(sec))))
    except Exception:
        sec = 0
    return f"{sec // 60}:{sec % 60:02d}"

APP_DIR = os.path.dirname(os.path.abspath(__file__))
ICON_PATH = os.path.join(APP_DIR, "icon.png")


def find_icon_file():
    """icon.png рядом с main.py, в assets/ или в текущей папке. None — если нигде нет (тогда берём копию из кода)."""
    for p in (ICON_PATH, os.path.join(APP_DIR, "assets", "icon.png"), os.path.join(os.getcwd(), "icon.png"),
              os.path.join(os.getcwd(), "assets", "icon.png")):
        if os.path.isfile(p):
            return p
    return None


def open_logo_source():
    """PIL-картинка логотипа: icon.png, а если его нет — встроенная копия."""
    p = find_icon_file()
    if p:
        try:
            with Image.open(p) as im:
                return im.convert("RGB")
        except Exception:
            traceback.print_exc()
    return Image.open(io.BytesIO(base64.b64decode(LOGO_EMBEDDED_B64))).convert("RGB")


def logo_source_mtime():
    p = find_icon_file()
    return os.path.getmtime(p) if p else 0


@lru_cache(maxsize=8)
def logo_b64(side=256):
    """Логотип CatChat, уменьшенный под нужный размер, в base64 (PNG)."""
    try:
        im = open_logo_source()
        im.thumbnail((side, side), Image.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, "PNG", optimize=True)
        return base64.b64encode(buf.getvalue()).decode("ascii")
    except Exception:
        return None


# ---------------------------------------------------------------- логотип под тему
LOGO_BASE_HUE = 268  # оттенок фиолетового в оригинальном icon.png


def _hex_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _hue_of(hex_color):
    import colorsys
    r, g, b = (c / 255 for c in _hex_rgb(hex_color))
    return colorsys.rgb_to_hsv(r, g, b)[0] * 360


def themed_logo_file(side=128, accent=None, light=False):
    """Тот же логотип, перекрашенный под акцентный цвет темы; для светлой темы — светлый фон.
    Готовые картинки кэшируются в CACHE_DIR (logo_<цвет>_<фон>_<размер>.png)."""
    try:
        tag = f"{(accent or 'orig').lstrip('#').lower()}_{'l' if light else 'd'}_{side}"
        dst = os.path.join(CACHE_DIR, f"logo_{tag}.png")
        if os.path.exists(dst) and os.path.getmtime(dst) >= logo_source_mtime():
            return dst
        from PIL import ImageDraw, ImageFilter
        base = open_logo_source()
        base.thumbnail((side, side), Image.LANCZOS)
        shift = int(round((_hue_of(accent) - LOGO_BASE_HUE) % 360 / 360 * 255)) if accent else 0
        accent = accent or "#8E6CEF"  # для светлого фона оригинала — лёгкий фиолетовый
        h, sat, v = base.convert("HSV").split()
        h = h.point(lambda x: (x + shift) % 256)
        out = Image.merge("HSV", (h, sat, v)).convert("RGB")
        if light:
            # маска «фона»: заливка от углов по тёмным пикселям (котик-пузырь яркий, заливка в него не заходит)
            mask = v.point(lambda x: 255 if x < 150 else 0).convert("L")
            fill = Image.new("L", mask.size, 0)
            for corner in ((0, 0), (side - 1, 0), (0, side - 1), (side - 1, side - 1)):
                tmp = mask.copy()
                ImageDraw.floodfill(tmp, corner, 128)
                fill = Image.composite(Image.new("L", mask.size, 255), fill,
                                       tmp.point(lambda x: 255 if x == 128 else 0))
            k = max(3, (side // 28) | 1)  # «закрытие» маски: убираем тонкие светлые штрихи текстуры фона
            fill = fill.filter(ImageFilter.MaxFilter(k)).filter(ImageFilter.MinFilter(k))
            fill = fill.filter(ImageFilter.GaussianBlur(max(1, side // 128)))
            ar, ag, ab = _hex_rgb(accent)
            top = tuple(int(255 * 0.86 + c * 0.14) for c in (ar, ag, ab))
            bottom = tuple(int(255 * 0.62 + c * 0.38) for c in (ar, ag, ab))
            grad = Image.new("RGB", out.size)
            gd = ImageDraw.Draw(grad)
            for y in range(side):
                k = y / max(1, side - 1)
                gd.line([(0, y), (side, y)], fill=tuple(int(top[i] * (1 - k) + bottom[i] * k) for i in range(3)))
            out = Image.composite(grad, out, fill)
        out.save(dst, "PNG", optimize=True)
        return dst
    except Exception:
        traceback.print_exc()
        return None


# ---------------------------------------------------------------- системные уведомления
class SystemNotifier:
    """Настоящие уведомления ОС (шторка Android, «тосты» Windows, Центр уведомлений macOS, notify-send).
    Работают, пока процесс приложения жив (в т.ч. свёрнутым). Все вызовы — в фоновом потоке."""

    CHANNEL = "catchat_messages"

    def __init__(self, platform_name):
        self.platform = platform_name
        self.ctx = None
        self.lock = threading.Lock()
        self.ids = {}
        self.failed = False
        self.last_error = ""
        self.last_sent = 0

    def _id(self, key):
        if key not in self.ids:
            self.ids[key] = 1000 + len(self.ids)
        return self.ids[key]

    def show(self, key, title, body, icon_path=None):
        if self.failed:
            return
        threading.Thread(target=self._show_safe, args=(key, title, body, icon_path), daemon=True).start()

    def cancel(self, key):
        if self.platform != "android" or key not in self.ids or self.ctx is None:
            return
        threading.Thread(target=self._cancel_safe, args=(key,), daemon=True).start()

    def _show_safe(self, key, title, body, icon_path):
        with self.lock:
            try:
                if self.platform == "android":
                    self._android(key, title, body, icon_path)
                elif sys.platform.startswith("win"):
                    self._windows(title, body, icon_path)
                elif sys.platform == "darwin":
                    subprocess.Popen(["osascript", "-e", "on run argv", "-e",
                                      "display notification (item 2 of argv) with title (item 1 of argv)",
                                      "-e", "end run", title, body])
                elif sys.platform.startswith("linux"):
                    args = ["notify-send", "-a", "CatChat"] + (["-i", icon_path] if icon_path else []) + [title, body]
                    subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                self.last_error = ""
                self.last_sent = time.time()
            except Exception as ex:
                self.last_error = type(ex).__name__ + ": " + str(ex)
                traceback.print_exc()

    # --- Android: только классы android.* через pyjnius (свои Java-классы не нужны)
    def _android_context(self):
        if self.ctx is not None:
            return self.ctx
        from jnius import autoclass
        ctx = None
        try:
            ctx = autoclass("android.app.ActivityThread").currentApplication()
        except Exception:
            pass
        if ctx is None:
            host = os.getenv("MAIN_ACTIVITY_HOST_CLASS_NAME")
            if host:
                ctx = autoclass(host).mActivity
        self.ctx = ctx
        return ctx

    def _android(self, key, title, body, icon_path):
        try:
            from jnius import autoclass, cast
        except Exception:
            raise RuntimeError("В APK нет pyjnius: уведомления Android недоступны")
        ctx = self._android_context()
        if ctx is None:
            raise RuntimeError("Не найден Android Context")
        String = autoclass("java.lang.String")
        sdk = autoclass("android.os.Build$VERSION").SDK_INT
        nm = cast("android.app.NotificationManager", ctx.getSystemService(String("notification")))
        if sdk >= 33 and ctx.checkSelfPermission(String("android.permission.POST_NOTIFICATIONS")) != 0:
            raise RuntimeError("Android запретил уведомления. Разреши их в системных настройках CatChat.")
        if sdk >= 24 and not nm.areNotificationsEnabled():
            raise RuntimeError("Уведомления CatChat выключены в настройках Android")
        Builder = autoclass("android.app.Notification$Builder")
        if sdk >= 26:
            previous = nm.getNotificationChannel(String(self.CHANNEL))
            if previous is not None and previous.getImportance() == 0:
                raise RuntimeError("Канал «Сообщения» заблокирован. Включи его в настройках CatChat.")
            channel = autoclass("android.app.NotificationChannel")(String(self.CHANNEL), String("Сообщения"), 4)
            channel.enableVibration(True)
            channel.setShowBadge(True)
            nm.createNotificationChannel(channel)
            b = Builder(ctx, String(self.CHANNEL))
        else:
            b = Builder(ctx)
            b.setPriority(1)
            b.setDefaults(-1)
        try:  # монохромный значок для строки состояния (цветная иконка приложения там была бы белым квадратом)
            small = autoclass("android.R$drawable").sym_action_chat
        except Exception:
            small = ctx.getApplicationInfo().icon
        b.setSmallIcon(small)
        try:
            b.setColor(0xFF8E6CEF - (1 << 32))  # фиолетовый акцент значка (ARGB как знаковый int)
        except Exception:
            pass
        b.setContentTitle(String(title))
        b.setContentText(String(body))
        b.setStyle(autoclass("android.app.Notification$BigTextStyle")().bigText(String(body)))
        b.setAutoCancel(True)
        b.setShowWhen(True)
        b.setWhen(int(time.time() * 1000))
        b.setCategory(String("msg"))
        if icon_path and os.path.exists(icon_path):
            try:
                bmp = autoclass("android.graphics.BitmapFactory").decodeFile(String(icon_path))
                if bmp is not None:
                    b.setLargeIcon(bmp)
            except Exception:
                pass
        try:  # тап по уведомлению — открыть приложение (существующую задачу)
            intent = ctx.getPackageManager().getLaunchIntentForPackage(ctx.getPackageName())
            if intent is not None:
                intent.addFlags(0x00200000 | 0x20000000)  # RESET_TASK_IF_NEEDED | SINGLE_TOP
                pi = autoclass("android.app.PendingIntent").getActivity(ctx, 0, intent, 0x04000000 | 0x08000000)
                b.setContentIntent(pi)
        except Exception:
            traceback.print_exc()
        nm.notify(self._id(key), b.build())

    def _cancel_safe(self, key):
        with self.lock:
            try:
                from jnius import autoclass, cast
                String = autoclass("java.lang.String")
                nm = cast("android.app.NotificationManager", self.ctx.getSystemService(String("notification")))
                nm.cancel(self.ids[key])
            except Exception:
                pass

    # --- Windows: «тост» через WinRT из PowerShell (без сторонних пакетов)
    WIN_APP_ID = "CatChat.Telephone.Desktop"
    WIN_PS = (
        "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime]"
        " > $null; [Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime]"
        " > $null; $ErrorActionPreference = 'Stop';"
        r" $p = 'HKCU:\Software\Classes\AppUserModelId\' + $env:CC_APPID;"
        " New-Item -Path $p -Force > $null;"
        " New-ItemProperty -Path $p -Name DisplayName -Value 'CatChat' -PropertyType String -Force > $null;"
        " $x = New-Object Windows.Data.Xml.Dom.XmlDocument; $x.LoadXml($env:CC_TOAST);"
        " $t = New-Object Windows.UI.Notifications.ToastNotification $x;"
        " [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($env:CC_APPID).Show($t)")

    def _windows(self, title, body, icon_path):
        from xml.sax.saxutils import escape, quoteattr
        img = (f'<image placement="appLogoOverride" hint-crop="circle" src={quoteattr("file:///" + icon_path.replace(os.sep, "/"))}/>'
               if icon_path else "")
        xml = (f'<toast><visual><binding template="ToastGeneric"><text>{escape(title)}</text>'
               f'<text>{escape(body)}</text>{img}</binding></visual>'
               f'<audio src="ms-winsoundevent:Notification.IM"/></toast>')
        env = dict(os.environ, CC_TOAST=xml, CC_APPID=self.WIN_APP_ID)
        result = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                          "-WindowStyle", "Hidden", "-Command", self.WIN_PS], env=env,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=20,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if result.returncode:
            raise RuntimeError("Windows Toast: " + result.stderr.decode(errors="replace")[:500])


@lru_cache(maxsize=32)
def path_b64(path):
    with open(path, "rb") as f:
        return base64.b64encode(f.read()).decode("ascii")


def windows_icon_path():
    """.ico для заголовка окна на Windows (Flet там принимает только .ico)."""
    try:
        dst = os.path.join(CACHE_DIR, "app_icon.ico")
        if not os.path.exists(dst) or os.path.getmtime(dst) < logo_source_mtime():
            open_logo_source().convert("RGBA").save(dst, sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128),
                                                                (256, 256)])
        return dst
    except Exception:
        return None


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


# v0.7: пароль → ключ через scrypt (память-ёмкий, подбирать на видеокартах в сотни раз дороже PBKDF2).
# Хэш пароля и зашифрованные ключи лежат в открытом реестре (нужны для входа с другого устройства),
# поэтому стойкость KDF здесь — главная защита от подбора пароля офлайн.
SCRYPT_N, SCRYPT_R, SCRYPT_P = 2 ** 15, 8, 1
MIN_PASSWORD = 8


def _kdf_params():
    return {"kdf": "scrypt", "n": SCRYPT_N, "r": SCRYPT_R, "p": SCRYPT_P}


def derive_key(password, rec, salt=None):
    """32-байтовый ключ из пароля по параметрам записи (scrypt или старый PBKDF2)."""
    salt = salt if salt is not None else b64d(rec["salt"])
    if rec.get("kdf") == "scrypt":
        n, r, p = int(rec["n"]), int(rec["r"]), int(rec["p"])
        if not (2 ** 10 <= n <= 2 ** 17 and n & (n - 1) == 0 and 1 <= r <= 16 and 1 <= p <= 4
                and n * r <= 524288 and n * p <= 131072):  # защита от «бомбы» в чужом профиле
            raise ValueError("bad scrypt params")
        return Scrypt(salt=salt, length=32, n=n, r=r, p=p).derive(password.encode("utf-8"))
    it = int(rec["iter"])
    if not (10_000 <= it <= 5_000_000):
        raise ValueError("bad pbkdf2 params")
    return pbkdf2(password, salt, it)


def needs_kdf_upgrade(rec):
    return isinstance(rec, dict) and rec.get("kdf") != "scrypt"


def make_password_record(password):
    salt = os.urandom(16)
    rec = _kdf_params()
    rec.update({"salt": b64e(salt)})
    rec["hash"] = b64e(derive_key(password, rec, salt))
    return rec


def verify_password(password, rec):
    try:
        calc = derive_key(password, rec)
        return hmac.compare_digest(calc, b64d(rec["hash"]))
    except Exception:
        return False


def password_strength(pw):
    """(0..4, подпись, цвет) — подсказка при регистрации и смене пароля."""
    pw = pw or ""
    if len(pw) < MIN_PASSWORD:
        return 0, f"слишком короткий (минимум {MIN_PASSWORD})", "#E53935"
    kinds = sum(bool(re.search(rx, pw)) for rx in (r"[a-zа-яё]", r"[A-ZА-ЯЁ]", r"\d", r"[^\w\s]"))
    common = pw.lower() in ("12345678", "123456789", "password", "qwertyui", "11111111", "iloveyou", "qwerty123",
                            "1234567890", "password1", "йцукенгш")
    score = 1 + (len(pw) >= 10) + (kinds >= 2) + (len(pw) >= 14 or (kinds >= 3 and len(pw) >= 12))
    if common or len(set(pw)) <= 3:
        score = 1
    score = min(score, 4)
    return score, ["", "слабый", "средний", "хороший", "отличный"][score], \
        ["#E53935", "#E53935", "#FB8C00", "#7CB342", "#2E7D32"][score]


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
    blob = _kdf_params()
    key = derive_key(password, blob, salt)
    plain = b64d(identity["enc_priv"]) + b64d(identity["sign_priv"])
    ct = AESGCM(key).encrypt(nonce, plain, username.encode("utf-8"))
    blob.update({"salt": b64e(salt), "nonce": b64e(nonce), "ct": b64e(ct)})
    return blob


def unwrap_identity(blob, password, username):
    key = derive_key(password, blob)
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
CREATE TABLE IF NOT EXISTS outbox (
    id TEXT NOT NULL, to_nick TEXT NOT NULL, mtype TEXT NOT NULL, frame TEXT, ts REAL NOT NULL,
    last REAL NOT NULL DEFAULT 0, tries INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (id, to_nick)
);
CREATE TABLE IF NOT EXISTS groups (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, owner TEXT NOT NULL, members TEXT NOT NULL, created REAL NOT NULL,
    rev INTEGER NOT NULL DEFAULT 0
);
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
            mcols = {r["name"] for r in self.db.execute("PRAGMA table_info(messages)").fetchall()}
            for col, ddl in (("meta", "TEXT"), ("edited", "INTEGER NOT NULL DEFAULT 0"), ("reactions", "TEXT")):
                if col not in mcols:  # v0.7: ответы/пересылка/группы, правки, реакции
                    self.db.execute(f"ALTER TABLE messages ADD COLUMN {col} {ddl}")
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
        row = dict(m)
        meta = row.get("meta")
        row["meta"] = json.dumps(meta, ensure_ascii=False) if isinstance(meta, dict) and meta else None
        cur = self.run(
            "INSERT OR IGNORE INTO messages(id, peer, sender, type, text, file_path, filename, ts, status, is_read, "
            "meta) VALUES (:id, :peer, :sender, :type, :text, :file_path, :filename, :ts, :status, :is_read, :meta)",
            row)
        return cur.rowcount > 0

    @staticmethod
    def _decode(m):
        if m is None:
            return None
        for col in ("meta", "reactions"):
            try:
                m[col] = json.loads(m[col]) if m.get(col) else {}
            except Exception:
                m[col] = {}
        return m

    def get_message(self, msg_id):
        return self._decode(self.one("SELECT * FROM messages WHERE id=?", (msg_id,)))

    def edit_message(self, msg_id, text):
        self.run("UPDATE messages SET text=?, edited=1 WHERE id=?", (text, msg_id))

    def set_reactions(self, msg_id, reactions):
        self.run("UPDATE messages SET reactions=? WHERE id=?",
                 (json.dumps(reactions, ensure_ascii=False) if reactions else None, msg_id))

    # --- очередь неподтверждённых отправок (повтор, пока получатель не пришлёт «доставлено»)
    def outbox_add(self, msg_id, to_nick, mtype, frame_b64, ts):
        self.run("INSERT OR IGNORE INTO outbox(id, to_nick, mtype, frame, ts) VALUES (?, ?, ?, ?, ?)",
                 (msg_id, to_nick, mtype, frame_b64, ts))

    def outbox_done(self, msg_id, to_nick):
        return self.run("DELETE FROM outbox WHERE id=? AND to_nick=?", (msg_id, to_nick)).rowcount > 0

    def outbox_drop(self, msg_id):
        self.run("DELETE FROM outbox WHERE id=?", (msg_id,))

    def outbox_touch(self, msg_id, to_nick):
        self.run("UPDATE outbox SET last=?, tries=tries+1 WHERE id=? AND to_nick=?", (time.time(), msg_id, to_nick))

    def outbox_rows(self, to_nick=None, older_than=None):
        sql, args = "SELECT * FROM outbox WHERE 1=1", []
        if to_nick:
            sql += " AND to_nick=?"
            args.append(to_nick)
        if older_than is not None:
            sql += " AND last<?"
            args.append(older_than)
        return self.all(sql + " ORDER BY ts", args)

    def outbox_pending(self, msg_id):
        return self.all("SELECT to_nick FROM outbox WHERE id=?", (msg_id,))

    # --- группы (peer в таблицах chats/messages = "#<id>")
    def get_group(self, gid):
        g = self.one("SELECT * FROM groups WHERE id=?", (gid,))
        if g:
            try:
                g["members"] = [x for x in json.loads(g["members"]) if isinstance(x, str)]
            except Exception:
                g["members"] = []
        return g

    def save_group(self, g):
        self.run("INSERT OR REPLACE INTO groups(id, name, owner, members, created, rev) VALUES (?, ?, ?, ?, ?, ?)",
                 (g["id"], g["name"], g["owner"], json.dumps(sorted(set(g["members"]))), g.get("created") or time.time(),
                  int(g.get("rev") or 0)))

    def delete_group(self, gid):
        self.run("DELETE FROM groups WHERE id=?", (gid,))

    def has_message(self, msg_id):
        return self.one("SELECT 1 AS x FROM messages WHERE id=?", (msg_id,)) is not None

    def delete_message(self, msg_id):
        self.run("DELETE FROM messages WHERE id=?", (msg_id,))

    def messages(self, peer, limit=300, before=None):
        """Stable (ts, id) cursor; a legacy timestamp cursor is still accepted."""
        where, args = "peer=?", [peer]
        if isinstance(before, (tuple, list)) and len(before) == 2:
            where += " AND (ts<? OR (ts=? AND id<?))"
            args.extend([before[0], before[0], before[1]])
        elif before is not None:
            where += " AND ts<?"
            args.append(before)
        args.append(limit)
        sql = f"SELECT * FROM messages WHERE {where} ORDER BY ts DESC, id DESC LIMIT ?"
        return [self._decode(m) for m in self.all(f"SELECT * FROM ({sql}) ORDER BY ts, id", args)]

    def last_message(self, peer):
        return self._decode(self.one("SELECT * FROM messages WHERE peer=? ORDER BY ts DESC, id DESC LIMIT 1", (peer,)))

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
        return self.all("SELECT id, sender FROM messages WHERE peer=? AND is_read=0 AND sender<>?", (peer, me))

    def mark_read(self, ids):
        for i in ids:
            self.run("UPDATE messages SET is_read=1 WHERE id=?", (i,))

    def peer_files(self, peer):
        rows = self.all("SELECT file_path FROM messages WHERE peer=? AND file_path IS NOT NULL "
                        "AND file_path NOT IN (SELECT path FROM gifs)", (peer,))
        return [r["file_path"] for r in rows]

    def clear_history(self, peer):
        with self.lock, self.db:
            ids = {r["id"] for r in self.db.execute("SELECT id FROM messages WHERE peer=?", (peer,))}
            self.db.execute("DELETE FROM outbox WHERE id IN (SELECT id FROM messages WHERE peer=?)", (peer,))
            # Pending edits/reactions also reference the deleted messages. Keep unrelated
            # chats and group-leave/sync controls intact (they have no message ref).
            for row in self.db.execute("SELECT id, to_nick, frame FROM outbox WHERE frame IS NOT NULL").fetchall():
                try:
                    meta, _ = unpack_frame(b64d(row["frame"]))
                    if isinstance(meta, dict) and isinstance(meta.get("ref"), str) and meta["ref"] in ids:
                        self.db.execute("DELETE FROM outbox WHERE id=? AND to_nick=?", (row["id"], row["to_nick"]))
                except (ValueError, TypeError, struct.error):
                    pass
            self.db.execute("DELETE FROM messages WHERE peer=?", (peer,))

    def delete_chat(self, peer):
        self.clear_history(peer)
        self.run("DELETE FROM chats WHERE peer=?", (peer,))
        if peer.startswith("#"):
            self.delete_group(peer[1:])
        else:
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
        for t in ("kv", "chats", "contacts", "messages", "stories", "gifs", "outbox", "groups"):
            self.run(f"DELETE FROM {t}")


store = Store(DB_PATH)


# =====================================================================
#  РЕЗЕРВНАЯ КОПИЯ: zip (data.json + файлы), зашифрованный паролем (scrypt + AES-GCM)
# =====================================================================
BACKUP_MAGIC = b"CCBAK1\n"
_SAFE_FILE_RE = re.compile(r"[A-Za-z0-9._\-]{1,160}")


def make_backup(password, owner):
    """bytes зашифрованной копии переписки владельца `owner` (сообщения, чаты, контакты, группы, вложения)."""
    data = {"v": 1, "owner": owner, "app": APP_VERSION, "ts": int(time.time()),
            "messages": store.all("SELECT * FROM messages"), "chats": store.all("SELECT * FROM chats"),
            "contacts": store.all("SELECT * FROM contacts"), "groups": store.all("SELECT * FROM groups"),
            "gifs": store.all("SELECT * FROM gifs")}
    rels = {m["file_path"] for m in data["messages"] if m.get("file_path")}
    rels |= {c["avatar_path"] for c in data["contacts"] if c.get("avatar_path")}
    rels |= {g["path"] for g in data["gifs"]}
    buf = io.BytesIO()
    raw_json = json.dumps(data, ensure_ascii=False).encode("utf-8")
    if len(raw_json) > BACKUP_JSON_MAX or len(rels) >= BACKUP_ENTRY_MAX:
        raise ValueError("Копия слишком большая")
    expanded = len(raw_json)
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("data.json", raw_json)
        for rel in sorted(rels):
            name = os.path.basename(rel or "")
            path = abs_path(rel)
            if backup_cache_path(rel) and backup_safe_name(name) and os.path.isfile(path):
                expanded += os.path.getsize(path)
                if expanded > BACKUP_EXPANDED_MAX:
                    raise ValueError("Копия слишком большая")
                z.write(path, f"cache/{name}")
    if len(buf.getbuffer()) > BACKUP_MAX_BYTES - 8192:
        raise ValueError("Копия слишком большая")
    salt, nonce = os.urandom(16), os.urandom(12)
    rec = _kdf_params()
    key = derive_key(password, rec, salt)
    header = json.dumps({**rec, "salt": b64e(salt), "nonce": b64e(nonce)}).encode("utf-8")
    ct = AESGCM(key).encrypt(nonce, buf.getvalue(), BACKUP_MAGIC + header)
    return BACKUP_MAGIC + struct.pack(">I", len(header)) + header + ct


BACKUP_MAX_BYTES = 50_000_000
BACKUP_EXPANDED_MAX = 80_000_000
BACKUP_JSON_MAX = 10_000_000
BACKUP_ENTRY_MAX = 5000


def backup_safe_name(name):
    return isinstance(name, str) and name not in (".", "..") and _SAFE_FILE_RE.fullmatch(name) is not None


def backup_cache_path(value):
    if value is None or value == "":
        return True
    return (isinstance(value, str) and value.startswith(CACHE_REL + "/")
            and backup_safe_name(value[len(CACHE_REL) + 1:]))


def validate_backup(data, files, owner=None):
    """Validate the ENTIRE import before any file/SQLite mutation. No historical signatures are implied."""
    if (not isinstance(data, dict) or data.get("v") != 1 or not valid_nick(data.get("owner"))
            or (owner is not None and data["owner"] != owner)):
        raise ValueError("Копия другого аккаунта или неподдерживаемый формат")
    if not isinstance(files, dict) or len(files) >= BACKUP_ENTRY_MAX:
        raise ValueError("Слишком много вложений")
    total = 0
    for name, raw in files.items():
        if not backup_safe_name(name) or not isinstance(raw, bytes):
            raise ValueError("Небезопасное имя вложения")
        total += len(raw)
        if total > BACKUP_EXPANDED_MAX:
            raise ValueError("Копия слишком большая")
    def peer(value):
        return valid_nick(value) or (isinstance(value, str) and value.startswith("#") and valid_msg_id(value[1:]))
    def number(value):
        return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
    def key(value):
        try:
            return isinstance(value, str) and len(base64.b64decode(value, validate=True)) == 32
        except (ValueError, TypeError):
            return False
    def rows(section):
        result = data.get(section, [])
        if not isinstance(result, list) or len(result) > 100000 or not all(isinstance(r, dict) for r in result):
            raise ValueError("Повреждённый раздел: " + section)
        return result
    for m in rows("messages"):
        if (not valid_msg_id(m.get("id")) or not peer(m.get("peer"))
                or not (valid_nick(m.get("sender")) or m.get("sender") == "~")
                or m.get("type") not in (*MSG_TYPES, "service") or not number(m.get("ts"))
                or m.get("status", 0) not in (0, 1, 2, 3) or m.get("is_read", 0) not in (0, 1)
                or m.get("edited", 0) not in (0, 1) or not backup_cache_path(m.get("file_path"))):
            raise ValueError("Повреждённое сообщение")
        for field in ("text", "filename"):
            if m.get(field) is not None and not isinstance(m[field], str):
                raise ValueError("Повреждённый текст сообщения")
        for field in ("meta", "reactions"):
            value = m.get(field)
            if value:
                value = json.loads(value) if isinstance(value, str) else value
                if not isinstance(value, dict):
                    raise ValueError("Повреждённые данные сообщения")
                if field == "reactions" and any(not valid_nick(who) or not isinstance(em, str) or len(em) > 32
                                                for who, em in value.items()):
                    raise ValueError("Повреждённые реакции")
    for c in rows("chats"):
        if not peer(c.get("peer")) or not number(c.get("created", 0)):
            raise ValueError("Повреждённый чат")
    for c in rows("contacts"):
        if (not valid_nick(c.get("nick")) or not key(c.get("enc_pub")) or not key(c.get("sign_pub"))
                or not backup_cache_path(c.get("avatar_path"))
                or any(c.get(f) is not None and not isinstance(c[f], str) for f in ("name", "bio"))):
            raise ValueError("Повреждённый контакт")
    for g in rows("groups"):
        members = json.loads(g["members"]) if isinstance(g.get("members"), str) else g.get("members")
        if (not valid_msg_id(g.get("id")) or not valid_nick(g.get("owner"))
                or not isinstance(g.get("name"), str) or not isinstance(members, list)
                or len(members) > GROUP_MAX or not all(valid_nick(m) for m in members)
                or not number(g.get("created", 0)) or not isinstance(g.get("rev", 0), int)):
            raise ValueError("Повреждённая группа")
    for g in rows("gifs"):
        if not g.get("path") or not backup_cache_path(g["path"]) or not number(g.get("ts", 0)):
            raise ValueError("Повреждённый GIF")


def read_backup(blob, password):
    """Bounded, authenticated .ccbak; old scrypt/PBKDF2 copies stay compatible."""
    off = len(BACKUP_MAGIC)
    if (not isinstance(blob, bytes) or len(blob) > BACKUP_MAX_BYTES or len(blob) < off + 4 + 16
            or not blob.startswith(BACKUP_MAGIC)):
        raise ValueError("not a CatChat backup or too large")
    (n,) = struct.unpack(">I", blob[off:off + 4])
    if not 2 <= n <= 4096 or off + 4 + n + 16 > len(blob):
        raise ValueError("bad backup header length")
    header_raw = blob[off + 4:off + 4 + n]
    header = json.loads(header_raw.decode("utf-8"))
    if (not isinstance(header, dict) or len(b64d(header.get("salt", ""))) != 16
            or len(b64d(header.get("nonce", ""))) != 12):
        raise ValueError("bad backup salt/nonce")
    key = derive_key(password, header)
    plain = AESGCM(key).decrypt(b64d(header["nonce"]), blob[off + 4 + n:], BACKUP_MAGIC + header_raw)
    files = {}
    with zipfile.ZipFile(io.BytesIO(plain)) as z:
        entries = z.infolist()
        if (len(entries) > BACKUP_ENTRY_MAX or len({e.filename for e in entries}) != len(entries)
                or sum(e.file_size for e in entries) > BACKUP_EXPANDED_MAX):
            raise ValueError("unsafe backup archive size/duplicates")
        for info in entries:
            name = info.filename
            if (info.file_size > BACKUP_MAX_BYTES or
                    not (name == "data.json" or name.startswith("cache/") and backup_safe_name(name[6:]))):
                raise ValueError("unsafe backup path/entry size")
            if name == "data.json" and info.file_size > BACKUP_JSON_MAX:
                raise ValueError("too much backup JSON")
        data = json.loads(z.read("data.json").decode("utf-8"))
        for info in entries:
            if info.filename.startswith("cache/"):
                files[info.filename[6:]] = z.read(info)
    validate_backup(data, files)
    return data, files


def restore_backup(data, files, owner=None):
    """Merge IDs atomically; validate first, retain local messages and pinned keys."""
    validate_backup(data, files, owner)
    with store.lock:
        for c in data.get("contacts", []):
            old = store.get_contact(c["nick"])
            if old and (old["enc_pub"] != c["enc_pub"] or old["sign_pub"] != c["sign_pub"]):
                raise ValueError("Ключ контакта @" + c["nick"] + " отличается от сохранённого")
        for name, raw in files.items():
            target = abs_path(f"{CACHE_REL}/{name}")
            # Existing cache names belong to local history; never overwrite them.
            if not os.path.exists(target):
                with open(target, "xb") as f:
                    f.write(raw)
        cols = ("id", "peer", "sender", "type", "text", "file_path", "filename", "ts", "status", "is_read", "meta",
                "edited", "reactions")
        added = 0
        with store.db:
            for m in data.get("messages", []):
                row = []
                for c in cols:
                    value = m.get(c)
                    if c in ("meta", "reactions") and isinstance(value, dict):
                        value = json.dumps(value, ensure_ascii=False)
                    row.append(value if value is not None else (0 if c in ("status", "is_read", "edited") else None))
                cur = store.db.execute(f"INSERT OR IGNORE INTO messages({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", row)
                added += cur.rowcount
                store.db.execute("INSERT OR IGNORE INTO chats(peer, created) VALUES (?, ?)", (m["peer"], m["ts"]))
            for c in data.get("chats", []):
                store.db.execute("INSERT OR IGNORE INTO chats(peer, created) VALUES (?, ?)", (c["peer"], c.get("created") or time.time()))
            for c in data.get("contacts", []):
                store.db.execute("INSERT OR IGNORE INTO contacts(nick, name, enc_pub, sign_pub, avatar_path, updated, bio) "
                                 "VALUES (?, ?, ?, ?, ?, ?, ?)",
                                 (c["nick"], c.get("name"), c["enc_pub"], c["sign_pub"], c.get("avatar_path"), time.time(), c.get("bio")))
            for g in data.get("groups", []):
                members = g["members"] if isinstance(g["members"], str) else json.dumps(g["members"])
                store.db.execute("INSERT OR IGNORE INTO groups(id, name, owner, members, created, rev) VALUES (?, ?, ?, ?, ?, ?)",
                                 (g["id"], g["name"], g["owner"], members, g.get("created") or time.time(), g.get("rev") or 0))
            for g in data.get("gifs", []):
                store.db.execute("INSERT OR IGNORE INTO gifs(path, ts) VALUES (?, ?)", (g["path"], g.get("ts") or time.time()))
    return added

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


# =====================================================================
#  РЕЖИМ РАЗРАБОТЧИКА / АДМИН-ПАНЕЛЬ
# =====================================================================
# Вход: ник «admin» + пароль администратора (или 7 нажатий на версию в «О приложении»).
# Пароля в коде нет: из него scrypt-ом выводится ключ подписи Ed25519, а в коде лежит только его
# ОТКРЫТАЯ часть. Все команды админа (бан, техработы, объявления…) подписываются этим ключом,
# и каждое приложение проверяет подпись — подделать команду без пароля нельзя.
ADMIN_NICK = "admin"
RESERVED_NICKS = {"admin", "administrator", "admins", "root", "catchat", "support", "moderator", "system",
                  "official", "developer"}
ADMIN_SALT = b"catchat-admin-v1"
ADMIN_SIGN_PUB = "udflj+dtolRzi8A+7slzjicMHBQO/IkbE1cmhLeNEsA="
RELEASES_URL = "https://github.com/marinaeska0619-oss/catchat/releases"
ADMIN_DEFAULT_CFG = {"rev": 0, "maintenance": False, "maintenance_text": "", "registration_open": True,
                     "min_version": "", "announce": None, "bans": {}}


def admin_identity(password):
    """Ключ админа из пароля. None — если пароль неверный (открытый ключ не совпал)."""
    try:
        seed = Scrypt(salt=ADMIN_SALT, length=32, n=2 ** 15, r=8, p=1).derive((password or "").encode("utf-8"))
        pub = b64e(_pub_raw(ed25519.Ed25519PrivateKey.from_private_bytes(seed).public_key()))
    except Exception:
        return None
    if not hmac.compare_digest(pub, ADMIN_SIGN_PUB):
        return None
    return {"sign_priv": b64e(seed), "sign_pub": pub}


def admin_cfg_body(cfg):
    return {k: v for k, v in cfg.items() if k != "sig"}


def sign_admin_cfg(cfg, admin_ident):
    cfg = dict(cfg)
    cfg["type"] = "catchat-admin"
    cfg["sig"] = sign_bytes(admin_ident, canonical(admin_cfg_body(cfg)))
    return cfg


def verify_admin_cfg(cfg):
    return (isinstance(cfg, dict) and cfg.get("type") == "catchat-admin" and isinstance(cfg.get("rev"), int)
            and isinstance(cfg.get("sig"), str)
            and verify_bytes(ADMIN_SIGN_PUB, cfg["sig"], canonical(admin_cfg_body(cfg))))


def normalize_admin_cfg(cfg):
    out = dict(ADMIN_DEFAULT_CFG)
    out.update({k: v for k, v in (cfg or {}).items() if k in ADMIN_DEFAULT_CFG or k in ("sig", "type", "ts")})
    if not isinstance(out.get("bans"), dict):
        out["bans"] = {}
    if out.get("announce") is not None and not isinstance(out["announce"], dict):
        out["announce"] = None
    return out


def version_tuple(v):
    parts = []
    for x in str(v or "").strip().split("."):
        m = re.match(r"\d+", x)
        parts.append(int(m.group()) if m else 0)
    return tuple(parts + [0] * (3 - len(parts)))[:3] if parts else (0, 0, 0)


def fetch_admin_cfg(timeout=4.0):
    """Разово прочитать конфигурацию админа с брокера (для экрана входа). None — если её нет/нет связи."""
    got = {}
    done = threading.Event()

    def on_connect(c, u, f, rc, p=None):
        c.subscribe(T_ADMIN, 1)

    def on_subscribe(c, u, mid, rc_list, p=None):
        threading.Timer(1.2, done.set).start()  # retained приходит сразу; если нет за 1.2 с — его нет

    def on_message(c, u, msg):
        if msg.topic == T_ADMIN and msg.payload:
            try:
                cfg = json.loads(msg.payload.decode("utf-8"))
                if verify_admin_cfg(cfg):
                    got["cfg"] = cfg
            except Exception:
                pass
        done.set()

    c = new_client()
    try:
        c.on_connect, c.on_subscribe, c.on_message = on_connect, on_subscribe, on_message
        c.connect(MQTT_HOST, MQTT_PORT, 10)
        c.loop_start()
        done.wait(timeout)
        return got.get("cfg")
    except Exception:
        return None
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
    "notify_in_app": False,   # системное уведомление и тогда, когда приложение открыто (но открыт другой чат)
    "title_badge": True,      # число непрочитанных в заголовке окна (ПК)
    "enter_sends": True,      # Enter — отправить, Shift+Enter — новая строка (иначе Ctrl+Enter)
    "send_typing": True,      # показывать собеседнику «печатает…»
    "send_read": True,        # отправлять отметки о прочтении (синие галочки)
    "time_24h": True,
    "photo_quality": "standard",  # eco | standard | high
    "animated_emoji": True,   # короткая локальная анимация, отключается в настройках
    "big_emoji": True,        # сообщение из 1–3 эмодзи — крупно
    "downloads_dir": None,
}
PHOTO_QUALITY = {"eco": ("Экономия", 900, 70), "standard": ("Стандарт", 1280, 78), "high": ("Высокое", 1920, 86)}
BIO_MAX = 140

DEFAULT_APPEARANCE = {"theme": "night", "accent": "blue", "wallpaper": "none", "wall_path": None,
                      "wall_dim": 0.25, "wall_blur": 0, "wall_in_list": False, "font_size": 15,
                      "logo_tint": False}  # logo_tint — перекрашивать логотип в акцентный цвет


# =====================================================================
#  ПРИЛОЖЕНИЕ
# =====================================================================
def main(page: ft.Page):
    page.title = f"CatChat {APP_VERSION}"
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
            if sys.platform.startswith("win") and windows_icon_path():
                page.window.icon = windows_icon_path()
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
        if state.get("user"):
            look = tools_state()["appearance"]
            look["theme"] = appearance.get("theme", "night")
            look["accent"] = appearance.get("accent", "blue")
            save_tools()

    apply_theme()
    page.update()
    print(f"[catchat] версия {APP_VERSION}: окно создано, строю интерфейс…")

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

    # ---- системные уведомления и «приложение на экране / свёрнуто»
    notifier = None if page.web else SystemNotifier("android" if page.platform == ft.PagePlatform.ANDROID else "desktop")
    app_state = {"fg": True}
    pending_notes: dict[str, int] = {}
    perm = {"ctrl": None, "auto_started": False}
    permission_lock = threading.RLock()

    def request_android_permission(kind, automatic=False):
        """Serialize OS dialogs. Remember automatic prompts per installation, not account."""
        if page.platform != ft.PagePlatform.ANDROID or page.web:
            return True
        if fph is None:
            return False
        with permission_lock:
            if perm["ctrl"] is None:
                perm["ctrl"] = fph.PermissionHandler()
                page.overlay.append(perm["ctrl"])
                safe_update()
            handler = perm["ctrl"]
            permission = getattr(fph.PermissionType, kind)
            status = handler.check_permission(permission, wait_timeout=10)
            if status == fph.PermissionStatus.GRANTED:
                return True
            if status in (fph.PermissionStatus.PERMANENTLY_DENIED, fph.PermissionStatus.RESTRICTED):
                return False  # Android requires a manual change in system settings.
            # A timeout is not a denial: do not launch another dialog while its result is unknown.
            if status is None:
                return False
            key = "android_permission_prompted_" + kind.lower()
            if automatic and store.kv_get(key, False):
                return False
            status = handler.request_permission(permission, wait_timeout=60)
            if status is not None:
                store.kv_set(key, True)
            return status == fph.PermissionStatus.GRANTED

    def ask_android_permissions():
        """Run only after the first screen is mounted; never block login or require settings."""
        if page.platform != ft.PagePlatform.ANDROID or page.web or perm["auto_started"]:
            return
        perm["auto_started"] = True
        def run():
            for kind in ("NOTIFICATION", "MICROPHONE", "CAMERA"):
                try:
                    request_android_permission(kind, automatic=True)
                except Exception:
                    traceback.print_exc()  # Failure of one permission must not skip the others.
        page.run_thread(run)

    def ask_notification_permission(force=False, after=None):
        """Test notifications wait for permission; explicit actions may retry a previous denial."""
        if page.platform != ft.PagePlatform.ANDROID or page.web:
            if after:
                after()
            return
        def run():
            try:
                granted = request_android_permission("NOTIFICATION", automatic=not force)
                if granted and after:
                    after()
                elif not granted and force:
                    show_notify("Разреши уведомления CatChat в настройках телефона", error=True)
            except Exception:
                traceback.print_exc()
                if force:
                    show_notify("Не удалось запросить разрешение уведомлений", error=True)
        page.run_thread(run)

    def set_foreground(fg):
        app_state["fg"] = fg
        if fg and state.get("screen") == "chat" and state.get("active_peer"):
            clear_notes(state["active_peer"])
            page.run_thread(mark_chat_read, state["active_peer"])

    def on_lifecycle(e):
        st = getattr(e, "state", None)
        if st in (ft.AppLifecycleState.RESUME, ft.AppLifecycleState.SHOW):
            set_foreground(True)
        elif st in (ft.AppLifecycleState.PAUSE, ft.AppLifecycleState.HIDE, ft.AppLifecycleState.INACTIVE,
                    ft.AppLifecycleState.DETACH):
            set_foreground(False)

    page.on_app_lifecycle_state_change = on_lifecycle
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
                on_list = state["screen"] == "chats"
                in_side = state["screen"] == "chat" and is_wide() and layout["left"] is not None
                if not (on_list or in_side):
                    return
                fn = ui.get("chats_refresh")
                try:
                    if fn:  # обновляем только содержимое списка (и колонку слева на ПК), экран не пересобираем
                        fn()
                        safe_update()
                    elif on_list:
                        render_chats_list()
                except Exception:
                    traceback.print_exc()
                    if on_list:
                        render_chats_list()
        t = list_timer["t"]
        if t is not None:
            t.cancel()
        list_timer["t"] = threading.Timer(0.35, run)
        list_timer["t"].daemon = True
        list_timer["t"].start()

    # ------------------------------------------------------------ раскладка как в Telegram Desktop
    # На широком окне ПК список чатов — узкая колонка слева, открытый чат — справа.
    # На телефоне и в узком окне — как раньше: список и чат по очереди на весь экран.
    layout: dict[str, Any] = {"left": None, "wide": None, "right": None, "root": None}

    # Все экраны живут внутри одного AnimatedSwitcher: при переходах старый экран плавно гаснет,
    # новый проявляется — вместо «моргания» от page.clean() + page.add().
    stage = ft.AnimatedSwitcher(content=ft.Container(expand=True), duration=200, reverse_duration=140,
                                transition=ft.AnimatedSwitcherTransition.FADE,
                                switch_in_curve=ft.AnimationCurve.EASE_OUT_CUBIC,
                                switch_out_curve=ft.AnimationCurve.EASE_IN, expand=True)

    def begin_screen():
        page.floating_action_button = None

    def show_screen(ctrl):
        if len(page.controls) != 1 or page.controls[0] is not stage:
            page.controls[:] = [stage]
        if ctrl is not layout["root"]:
            layout["root"] = None if not getattr(ctrl, "data", None) == "two_pane" else ctrl
        stage.content = ctrl
        page.update()

    def pane_mounted():
        """Двухпанельный экран уже на месте — можно менять только правую часть, без пересборки."""
        return (is_wide() and layout["root"] is not None and stage.content is layout["root"]
                and layout["right"] is not None and ui.get("chats_refresh") is not None)
    WIDE_MIN = 860

    def is_wide():
        if not is_mobile and state.get("screen") == "chat" and tools_state()["appearance"].get("focus"):
            return False
        w, h = page.width or 0, page.height or 0
        if is_mobile:  # планшет / складной телефон: две панели, но не на телефоне в альбомной ориентации
            return w >= 900 and h >= 560
        return w >= WIDE_MIN

    def left_width():
        return int(min(440, max(320, (page.width or 1000) * 0.3)))

    def two_pane(left, right):
        left_box = ft.Container(content=left, width=left_width(), bgcolor=T["panel"])
        layout["left"] = left_box
        layout["right"] = ft.AnimatedSwitcher(content=right, duration=180, reverse_duration=120, expand=True,
                                              transition=ft.AnimatedSwitcherTransition.FADE,
                                              switch_in_curve=ft.AnimationCurve.EASE_OUT_CUBIC,
                                              switch_out_curve=ft.AnimationCurve.EASE_IN)
        root = ft.Row([left_box, ft.Container(width=1, bgcolor=T["divider"]), layout["right"]],
                      spacing=0, expand=True, vertical_alignment=ft.CrossAxisAlignment.STRETCH, data="two_pane")
        layout["root"] = root
        return root

    def swap_right(ctrl):
        """ПК/планшет: открыть другой чат — меняется только правая панель, список слева остаётся на месте."""
        layout["right"].content = ctrl
        try:
            ui["chats_refresh"]()  # подсветка выбранного чата, счётчики
        except Exception:
            traceback.print_exc()
        page.update()

    def on_resized(e):
        wide = is_wide()
        if layout["wide"] is None or wide == layout["wide"]:
            return
        if state["screen"] == "chats":
            render_chats_list()
        elif state["screen"] == "chat" and state["active_peer"]:
            render_chat_room(state["active_peer"])

    page.on_resized = on_resized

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
            with render_lock:  # снимаем контрол с оверлея только между перерисовками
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
            with render_lock:  # не даём снэкбару пересечься с перерисовкой из другого потока
                try:
                    page.open(sb)
                except AssertionError:
                    time.sleep(0.05)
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
        if dlg.shape is None:
            dlg.shape = ft.RoundedRectangleBorder(radius=20)
        dialogs.append(dlg)
        page.open(dlg)

    def close_dialog():
        if dialogs:
            page.close(dialogs.pop())

    def me():
        return state["user"]["username"]

    tools_cache = {"owner": None, "value": None}

    personal_timer = {"timer": None, "busy": False}
    personal_lock = threading.RLock()

    def personal_changed():
        if not state.get("identity") or not state.get("user"):
            return
        with personal_lock:
            t = tools_state()
            device = store.kv_get("personal_device")
            if not device:
                device = uuid.uuid4().hex
                store.kv_set("personal_device", device)
            if not ps.capture(t, device):
                return
            if personal_timer["timer"]:
                personal_timer["timer"].cancel()
            owner = me()
            def publish():
                if not state.get("user") or me() != owner:
                    return
                try:
                    with personal_lock:
                        state["user"]["personal"] = ps.seal(tools_state(), state["identity"])
                        store.kv_set("tools_v1_" + owner, tools_state())
                    publish_profile()
                except Exception as ex:
                    print("[personal-sync]", type(ex).__name__)
                    show_notify("Личные настройки сохранены здесь; синхронизация пока недоступна", error=True)
            personal_timer["timer"] = threading.Timer(1.2, publish)
            personal_timer["timer"].daemon = True
            personal_timer["timer"].start()

    def receive_personal(blob):
        if not blob:
            return
        with personal_lock:
            t = tools_state()
            remote = ps.unseal(blob, state["identity"])
            changed = ps.merge(t, remote)
            store.kv_set("tools_v1_" + me(), t)
            # Re-publish only when we really have additional local records, not on echoes.
            union = t.get("_sync", {}).get("records", {})
            if union != remote["records"]:
                state["user"]["personal"] = ps.seal(t, state["identity"])
                owner = me()
                def republish():
                    if state.get("user") and me() == owner:
                        publish_profile()
                timer = threading.Timer(1.2, republish)
                timer.daemon = True
                timer.start()
            if changed:
                look = t.get("appearance", {})
                if look.get("theme") in ("night", "light"):
                    appearance["theme"] = look["theme"]
                    store.kv_set("appearance", appearance)
                    apply_theme()
                if look.get("accent") in ACCENTS or look.get("accent") == "default":
                    appearance["accent"] = "green" if look["accent"] == "default" else look["accent"]
                    store.kv_set("appearance", appearance)
                    apply_theme()
                refresh_chats_list()
                if state.get("screen") == "chat" and state.get("active_peer"):
                    render_chat_room(state["active_peer"])
                safe_update()

    def pin_state(peer):
        return store.kv_get("pins_v1_" + peer, {})

    def set_pin(mid):
        m = store.get_message(mid)
        if not m:
            return
        g = group_of(m["peer"])
        if g and g["owner"] != me():
            show_notify("В группе закрепляет только владелец", error=True)
            return
        pins = pin_state(m["peer"])
        enabled = not pins.get(mid, {}).get("enabled")
        stamp = [int(time.time()), uuid.uuid4().hex]
        extras.pin_change(pins, mid, enabled, stamp)
        store.kv_set("pins_v1_" + m["peer"], pins)
        send_control(m["peer"], "feature", dict(action="pin", ref=mid, enabled=enabled), control_id=stamp[1], control_ts=stamp[0])
        show_notify("Сообщение закреплено" if enabled else "Закрепление снято")

    def show_pins(peer):
        rows = [store.get_message(mid) for mid, record in pin_state(peer).items() if record.get("enabled")]
        rows = [m for m in rows if m and m["peer"] == peer]
        def jump(m):
            close_dialog()
            scroll_to_message(m["id"])
        open_dialog(ft.AlertDialog(title=ft.Text("Закреплённые сообщения"), content=ft.Column([
            ft.TextButton(msg_preview(m)[:100], on_click=lambda e, m=m: jump(m)) for m in rows
        ] or [ft.Text("Пока пусто")], tight=True, scroll=ft.ScrollMode.AUTO, width=330),
            actions=[ft.TextButton("Закрыть", on_click=lambda e: close_dialog())]))

    def receive_feature(sender, peer, meta, env):
        ref = meta.get("ref")
        if not valid_msg_id(ref):
            return
        m = store.get_message(ref)
        if not m or m["peer"] != peer:
            return
        if meta.get("action") == "vote":
            poll = (m.get("meta") or {}).get("poll")
            if extras.apply_vote(poll, sender, meta.get("option"), [int(env["ts"]), env["id"]]):
                store.run("UPDATE messages SET meta=? WHERE id=?", (json.dumps(m["meta"], ensure_ascii=False), ref))
                rebuild_bubble(ref)
        elif meta.get("action") == "pin":
            g = group_of(peer)
            if g and g["owner"] != sender:
                return
            pins = pin_state(peer)
            # The signed envelope supplies the clock; never trust an arbitrary future payload stamp.
            if extras.pin_change(pins, ref, meta.get("enabled") is True, [int(env["ts"]), env["id"]]):
                store.kv_set("pins_v1_" + peer, pins)

    def vote_poll(mid, option):
        m = store.get_message(mid)
        if not m:
            return
        poll = (m.get("meta") or {}).get("poll")
        stamp = [int(time.time()), uuid.uuid4().hex]
        if extras.apply_vote(poll, me(), option, stamp):
            store.run("UPDATE messages SET meta=? WHERE id=?", (json.dumps(m["meta"], ensure_ascii=False), mid))
            send_control(m["peer"], "feature", dict(action="vote", ref=mid, option=option), control_id=stamp[1], control_ts=stamp[0])
            rebuild_bubble(mid)

    def poll_widget(m, fg):
        poll = m["meta"]["poll"]
        votes = poll.get("votes", {})
        counts = [sum(v.get("option") == i for v in votes.values()) for i in range(len(poll["options"]))]
        return ft.Column([ft.Text(poll["question"], color=fg, weight=ft.FontWeight.BOLD, size=16),
            ft.Text("Зашифрованный опрос · не анонимный", size=10, color=fg),
            *[ft.OutlinedButton(f"{option} · {counts[i]}", on_click=lambda e, i=i: vote_poll(m["id"], i))
              for i, option in enumerate(poll["options"])]], spacing=6, tight=True)

    def create_poll(peer):
        if not is_group(peer):
            show_notify("Опросы доступны в группах", error=True)
            return
        question = text_field(label="Вопрос", max_length=200)
        options = text_field(label="Варианты, каждый с новой строки (2–10)", multiline=True, min_lines=3, max_lines=8, max_length=1000)
        def send(e):
            poll = dict(question=(question.value or "").strip(), options=[x.strip() for x in (options.value or "").splitlines() if x.strip()])
            if not extras.metadata(dict(poll=poll), time.time()).get("poll"):
                show_notify("Нужны вопрос и 2–10 вариантов до 100 символов", error=True)
                return
            if send_outgoing(peer, "text", text="Опрос: " + poll["question"], meta=dict(poll=poll)):
                close_dialog()
        open_dialog(ft.AlertDialog(title=ft.Text("Опрос в группе"), content=ft.Column([question, options], tight=True, width=340),
            actions=[ft.TextButton("Отмена", on_click=lambda e: close_dialog()), ft.TextButton("Отправить", on_click=send)]))

    def schedule_message(peer):
        text = text_field(label="Сообщение", multiline=True, max_length=10000, value=(chat_view.get("input").value or "") if chat_view.get("input") else "")
        when = text_field(label="Местное время: ГГГГ-ММ-ДД ЧЧ:ММ", value=datetime.fromtimestamp(time.time()+3600).strftime("%Y-%m-%d %H:%M"))
        def add(e):
            try:
                at = datetime.strptime(when.value, "%Y-%m-%d %H:%M").timestamp()
                if at <= time.time() or not (text.value or "").strip():
                    raise ValueError()
            except ValueError:
                show_notify("Укажи будущую дату и текст", error=True)
                return
            jobs = store.kv_get("schedule_" + me(), [])
            jobs.append(dict(id=uuid.uuid4().hex, peer=peer, text=text.value, at=at))
            store.kv_set("schedule_" + me(), jobs)
            close_dialog()
            show_notify("Запланировано. Отправится, когда это устройство запущено и подключено.")
        jobs = store.kv_get("schedule_" + me(), [])
        def cancel(mid):
            store.kv_set("schedule_" + me(), [j for j in store.kv_get("schedule_" + me(), []) if j["id"] != mid])
            close_dialog()
            schedule_message(peer)
        open_dialog(ft.AlertDialog(title=ft.Text("Отложенная отправка"), content=ft.Column([
            text, when, ft.Text("Очередь только на этом устройстве. После закрытия отправка задержится до следующего запуска.", size=11),
            *[ft.TextButton(datetime.fromtimestamp(j["at"]).strftime("%d.%m %H:%M") + " · " + j["text"][:35] + " · Отменить",
                on_click=lambda e, mid=j["id"]: cancel(mid)) for j in jobs if j["peer"] == peer]
        ], tight=True, scroll=ft.ScrollMode.AUTO, width=350), actions=[ft.TextButton("Закрыть", on_click=lambda e: close_dialog()), ft.TextButton("Запланировать", on_click=add)]))

    def extra_settings(peer):
        opt = tools_options(peer)
        ttl = ft.Dropdown(label="Удалять новые сообщения через", value=str(opt.get("ttl", 0)), options=[
            ft.dropdown.Option(str(n), label) for n, label in [(0, "Не удалять"), (60, "1 минуту"), (3600, "1 час"), (86400, "24 часа"), (604800, "7 дней")]])
        q = tools_state().get("quiet", {})
        enabled = ft.Checkbox(label="Тихие часы", value=bool(q.get("enabled")))
        start = text_field(label="С ЧЧ:ММ", value=f"{q.get('start',1320)//60:02}:{q.get('start',1320)%60:02}")
        end = text_field(label="До ЧЧ:ММ", value=f"{q.get('end',480)//60:02}:{q.get('end',480)%60:02}")
        def apply(e):
            try:
                def minute(field):
                    value = datetime.strptime(field.value, "%H:%M")
                    return value.hour*60+value.minute
                tools_state()["quiet"] = dict(enabled=bool(enabled.value), start=minute(start), end=minute(end))
                opt["ttl"] = int(ttl.value)
            except ValueError:
                show_notify("Время: ЧЧ:ММ", error=True)
                return
            save_tools()
            close_dialog()
        open_dialog(ft.AlertDialog(title=ft.Text("Тишина и исчезновение"), content=ft.Column([
            ttl, ft.Text("Срок отсчитывается от отправки. Старые клиенты, экспорт и скриншоты могут сохранить копии. Удаление с чужих устройств не гарантируется.", size=12),
            enabled, start, end], tight=True, width=350), actions=[ft.TextButton("Отмена", on_click=lambda e: close_dialog()), ft.TextButton("Сохранить", on_click=apply)]))

    def verify_qr(peer):
        if is_group(peer):
            show_notify("Выбери отдельного участника группы", error=True)
            return
        contact = store.get_contact(peer)
        own = dict(username=me(), enc_pub=state["identity"]["enc_pub"], sign_pub=state["identity"]["sign_pub"])
        if not contact:
            return
        code = ps.verification_payload(own, dict(username=peer, enc_pub=contact["enc_pub"], sign_pub=contact["sign_pub"]))
        import qrcode
        qr = qrcode.make(code);buf = io.BytesIO();qr.save(buf, format="PNG")
        scanned = text_field(label="Вставить содержимое QR с другого устройства", max_length=90)
        result = ft.Text(size=13)
        def check(e):
            match = hmac.compare_digest((scanned.value or "").strip(), code)
            result.value = "Ключи совпадают" if match else "Ключи НЕ совпадают — не доверяй контакту"
            result.color = "#66BB6A" if match else "#EF5350"
            safe_update()
        open_dialog(ft.AlertDialog(title=ft.Text("Проверка ключей по QR"), content=ft.Column([
            ft.Image(src_base64=b64e(buf.getvalue()), width=240, height=240),
            ft.Text("Покажи код контакту по доверенному каналу. Считай его QR камерой/сканером телефона и вставь результат здесь; одинаковый код подтверждает обе пары ключей, но не личность без доверенного канала.", size=11),
            ft.TextButton("Копировать код", on_click=lambda e: page.set_clipboard(code)), scanned, result], tight=True, scroll=ft.ScrollMode.AUTO, width=350),
            actions=[ft.TextButton("Закрыть", on_click=lambda e: close_dialog()), ft.TextButton("Сравнить", on_click=check)]))

    def edit_chat_note(peer):
        opt = tools_options(peer)
        alias = text_field(label="Название для меня", value=opt.get("alias", ""), max_length=80)
        folder = text_field(label="Папка", value=opt.get("folder", ""), max_length=40)
        note = text_field(label="Личная заметка", value=opt.get("note", ""), multiline=True, min_lines=3, max_lines=5, max_length=4000)
        def save(e):
            opt.update(alias=(alias.value or "").strip(), folder=(folder.value or "").strip(), note=note.value or "")
            save_tools()
            close_dialog()
            if chat_view.get("name_lbl") is not None and chat_view.get("peer") == peer:
                chat_view["name_lbl"].value = display_name(peer)
            refresh_chats_list()
            safe_update()
        open_dialog(ft.AlertDialog(title=ft.Text("Заметка к чату"), content=ft.Container(width=340,
            content=ft.Column([alias, folder, note], tight=True, spacing=16, scroll=ft.ScrollMode.AUTO)),
            actions=[ft.TextButton("Отмена", on_click=lambda e: close_dialog()), ft.TextButton("Сохранить", on_click=save)]))

    def toggle_chat_mute(peer):
        opt = tools_options(peer)
        opt["muted"] = not opt.get("muted")
        save_tools()
        show_notify("Уведомления выключены для этого чата" if opt["muted"] else "Уведомления включены")

    def media_library(peer):
        query = text_field(hint_text="Поиск по тексту или файлу", text_size=14)
        kind = ft.Dropdown(label="Раздел", value="image", text_size=14, options=[ft.dropdown.Option(k,label) for k,label in
            [("image","Фото"),("video","Видео"),("voice","Голосовые"),("file","Файлы"),("links","Ссылки"),("bookmarks","Избранное"),("all","Вся история")]])
        results = ft.Column(spacing=6, scroll=ft.ScrollMode.AUTO, expand=True)
        rows = [store._decode(r) for r in store.all("SELECT * FROM messages WHERE peer=? ORDER BY ts DESC,id DESC", (peer,))]
        def jump(mid):
            close_dialog()
            scroll_to_message(mid)
        def fill(e=None):
            matches = ct.filter_messages(rows, tools_state(), query.value or "", kind.value)
            results.controls = [ft.ListTile(title=ft.Text((m.get("text") or m.get("filename") or msg_preview(m))[:120], max_lines=2, overflow=ft.TextOverflow.ELLIPSIS),
                subtitle=ft.Text(fmt_day(m["ts"]) + " · " + display_name(m["sender"]), size=11),
                leading=ft.Icon(ft.Icons.INSERT_DRIVE_FILE_OUTLINED if m["type"] == "file" else ft.Icons.CHAT_BUBBLE_OUTLINE),
                on_click=lambda e, mid=m["id"]: jump(mid)) for m in matches[:150]] or [ft.Text("Здесь пока пусто", color=T["muted"])]
            safe_update()
        query.on_change = fill
        kind.on_change = fill
        open_dialog(ft.AlertDialog(title=ft.Text("Медиа и файлы"), content=ft.Container(width=370,
            height=min(480,max(260,(page.height or 750)-220)), content=ft.Column([query,kind,results], spacing=14)),
            actions=[ft.TextButton("Закрыть", on_click=lambda e: close_dialog())]))
        fill()

    def advanced_menu(peer):
        def go(fn):
            close_dialog()
            fn(peer)
        open_dialog(ft.AlertDialog(title=ft.Text("Возможности чата"), content=ft.Column([
            ft.TextButton(label, on_click=lambda e, fn=fn: go(fn)) for label, fn in [
                ("Закреплённые сообщения", show_pins), ("Создать опрос", create_poll), ("Отложить сообщение", schedule_message),
                ("Тихие часы и исчезающие сообщения", extra_settings), ("QR-проверка ключей", verify_qr), ("Видеокружочек", record_circle)]
        ], tight=True, width=310), actions=[ft.TextButton("Закрыть", on_click=lambda e: close_dialog())]))

    circle_session = {"recorder": None, "closed": None}

    def record_circle(peer):
        if page.platform != ft.PagePlatform.ANDROID:
            def picked(path, name):
                with open(path, 'rb') as source:
                    data = source.read(600001)
                if len(data)>600000:
                    show_notify("Кружочек должен быть до 600 КБ", error=True)
                    return
                confirm("Отправить видеокружочек?", "Видео будет показано в круглой рамке. Держи лицо в центре.",
                    lambda: send_outgoing(peer, "video", filename=safe_filename(name), data=data, meta=dict(circle=True)), danger=False, yes_text="Отправить")
            pick_file(picked, "video")
            return
        if circle_session["recorder"]:
            return
        from android_circle import CircleRecorder
        status = ft.Text("Разреши камеру и микрофон. Запись до 40 секунд, лицо держи по центру.", size=13)
        done = ft.TextButton("Остановить и посмотреть", disabled=True)
        session = CircleRecorder()
        circle_session["recorder"] = session
        closed = threading.Event()
        circle_session["closed"] = closed
        def cancel(e=None):
            closed.set();session.stop(cancel=True);circle_session["recorder"] = None;close_dialog()
        def stop(e=None):
            if closed.is_set():
                return
            closed.set()
            path = session.stop()
            circle_session["recorder"] = None
            close_dialog()
            if not path:
                show_notify("Запись не получилась или превысила лимит. Попробуй короче.", error=True)
                return
            preview = video_widget(path, 250, 250)
            def discard():
                try:os.remove(path)
                except OSError:pass
            def send(e):
                with open(path, "rb") as f:data=f.read(600001)
                if send_outgoing(peer, "video", filename="circle.mp4", data=data, meta=dict(circle=True)):
                    close_dialog();discard()
            dlg = ft.AlertDialog(title=ft.Text("Видеокружочек — предпросмотр"), content=ft.Column([
                ft.Container(preview, border_radius=999, clip_behavior=ft.ClipBehavior.ANTI_ALIAS) if preview else ft.Text("Предпросмотр недоступен"),
                ft.Text("Ничего не отправлено до подтверждения.", size=12)], tight=True, width=280),
                actions=[ft.TextButton("Удалить", on_click=lambda e: (discard(),close_dialog())), ft.TextButton("Отправить", on_click=send)])
            open_dialog(dlg)
        done.on_click = stop
        dialog = ft.AlertDialog(modal=True, title=ft.Text("Запись кружочка"), content=ft.Column([
            ft.Icon(ft.Icons.VIDEOCAM, size=90), status], tight=True, width=310), actions=[ft.TextButton("Отмена", on_click=cancel),done])
        open_dialog(dialog)
        def work():
            try:
                for permission in ("CAMERA", "MICROPHONE"):
                    if not request_android_permission(permission):
                        raise RuntimeError("Разреши камеру и микрофон в настройках телефона")
                if closed.is_set():return
                path=abs_path(f"{CACHE_REL}/circle_record_{uuid.uuid4().hex}.mp4")
                session.start(path)
                if closed.is_set():
                    session.stop(cancel=True)
                    return
                done.disabled=False
                for i in range(39):
                    if closed.wait(1):return
                    status.value=f"● Запись {i+1} / 40 с. Предпросмотр будет после остановки.";safe_update()
                stop()
            except Exception as ex:
                session.stop(cancel=True);circle_session["recorder"]=None
                status.value="Не удалось начать запись: "+str(ex);done.disabled=True;safe_update()
        page.run_thread(work)

    def next_tick():
        if not state.get("user") or not state.get("identity"):
            return
        now = time.time()
        for row in store.all("SELECT id,meta FROM messages WHERE meta LIKE '%expires_at%'"):
            try:
                if extras.expired(json.loads(row["meta"]), now):
                    remove_message_local(row["id"])
            except (ValueError, TypeError):pass
        if state.get("net") != "online" or blocked_reason():
            return
        jobs = store.kv_get("schedule_" + me(), [])
        kept=[]
        for job in jobs:
            if job["at"]<=now and (store.has_message(job["id"]) or send_outgoing(job["peer"], "text", text=job["text"], message_id=job["id"])):
                continue
            kept.append(job)
        if kept != jobs:
            store.kv_set("schedule_" + me(), kept)

    def back_inside(e=None):
        if circle_session["recorder"]:
            if circle_session.get("closed"):circle_session["closed"].set()
            circle_session["recorder"].stop(cancel=True)
            circle_session["recorder"] = None
        if dialogs:
            close_dialog()
        elif layer["ctrl"] is not None:
            close_layer()
        elif state.get("screen") == "chat":
            stash_native_draft();render_chats_list()
        elif state.get("screen") not in ("chats", "auth"):
            render_chats_list() if state.get("user") else render_auth_screen()
        elif page.views:
            page.views[-1].confirm_pop(True)


    def tools_state():
        owner = state["user"]["username"] if state.get("user") else ""
        if tools_cache["owner"] != owner or tools_cache["value"] is None:
            tools_cache.update(owner=owner, value=ct.ensure_tools(store.kv_get("tools_v1_" + owner)))
        return tools_cache["value"]

    def tools_options(peer):
        return ct.chat_options(tools_state(), peer or "")

    def save_tools():
        if state.get("user"):
            personal_changed()
            store.kv_set("tools_v1_" + me(), tools_state())

    def stash_native_draft():
        field, peer = chat_view.get("input"), chat_view.get("peer")
        if field is not None and peer and state.get("user"):
            tools_state().setdefault("drafts", {})[peer] = (field.value or "")[:10000]
            counter = chat_view.get("draft_counter")
            if counter is not None:
                counter.value = f"{len(field.value or '')} / 10000"
            save_tools()

    def open_tools(peer=None):
        t = tools_state()
        opt = tools_options(peer)
        rows = [store._decode(m) for m in store.all("SELECT * FROM messages" +
                (" WHERE peer=?" if peer else "") + " ORDER BY ts, id", (peer,) if peer else ())]
        selected, results = set(), []
        names = {c["nick"]: display_name(c["nick"]) for c in store.contacts()}
        names[me()] = display_name(me())
        def dropdown(label, values, value):
            return ft.Dropdown(label=label, value=str(value), options=[ft.dropdown.Option(str(k), label) for k, label in values],
                               text_size=13, color=T["text"], border_color=T["divider"])
        mode = dropdown("Показывать", [("all", "Все, кроме архива"), ("archive", "Архив"), ("favorites", "Любимые"),
            ("pinned", "Закреплённые"), ("groups", "Группы"), ("direct", "Личные"), ("unread", "Непрочитанные")], t.get("mode", "all"))
        order = dropdown("Порядок", [("recent", "Новые сверху"), ("oldest", "Старые сверху"),
            ("name", "По имени"), ("unread", "Непрочитанные сверху")], t.get("sort", "recent"))
        folder_filter = text_field(label="Папка-фильтр (пусто — все)", value=t.get("folder", ""), max_length=40)
        recent = dropdown("Недавние чаты", [(p, display_name(p)) for p in t["recent"] if p in store.chat_peers()], "")
        def open_recent(e):
            if recent.value:
                close_dialog()
                render_chat_room(recent.value)
        recent.on_change = open_recent
        switches = {k: ft.Checkbox(label=label, value=bool(opt.get(k))) for k, label in
                    [("pinned", "Закрепить"), ("favorite", "Любимый"), ("archived", "В архиве"),
                     ("unread", "Пометить непрочитанным"), ("muted", "Без уведомлений")]}
        alias = text_field(label="Личное название", value=opt.get("alias", ""), max_length=80)
        folder = text_field(label="Папка чата", value=opt.get("folder", ""), max_length=40)
        color = dropdown("Цвет метки", [("", "Без метки"), ("#78b79c", "Зелёный"), ("#779edb", "Синий"),
            ("#b68dd4", "Фиолетовый"), ("#dfac68", "Оранжевый")], opt.get("color", ""))
        notes = text_field(label="Личные заметки", value=opt.get("note", ""), max_length=4000, multiline=True, min_lines=2, max_lines=5)
        def apply_organization(e):
            t.update(mode=mode.value, sort=order.value, folder=(folder_filter.value or "").strip())
            if peer:
                opt.update({k: c.value for k, c in switches.items()})
                opt.update(alias=(alias.value or "").strip(), folder=(folder.value or "").strip(),
                           note=notes.value or "", color=color.value)
            save_tools()
            close_dialog()
            refresh_chats_list()
        organization = ft.Column([mode, order, folder_filter, recent,
            *([ft.Row(list(switches.values()), wrap=True), alias, folder, color, notes] if peer else []),
            primary_button("Сохранить организацию", apply_organization)], spacing=12, scroll=ft.ScrollMode.AUTO)
        # Full local history: the visible chat page remains paginated separately.
        query = text_field(label="Текст или имя файла", max_length=200)
        kind = dropdown("Раздел", [("all", "Все сообщения"), ("bookmarks", "Избранные"), ("image", "Фото / GIF"),
            ("video", "Видео"), ("voice", "Голосовые"), ("file", "Документы"), ("links", "Ссылки"), ("text", "Текст")], "all")
        sender = text_field(label="Отправитель @user", max_length=32)
        after = text_field(label="С даты: ГГГГ-ММ-ДД", max_length=10)
        before = text_field(label="До даты: ГГГГ-ММ-ДД", max_length=10)
        stats = ft.Text(size=12, color=T["muted"])
        result_list = ft.Column(spacing=8)
        def jump_message(m):
            close_dialog()
            render_chat_room(m["peer"])
            scroll_to_message(m["id"])
        def toggle_bookmark(mid):
            if mid in t["bookmarks"]:
                t["bookmarks"].remove(mid)
            else:
                t["bookmarks"].append(mid)
            save_tools()
            fill_results()
        def fill_results():
            controls = []
            for m in results[:500]:
                def choose(e, mid=m["id"]):
                    selected.add(mid) if e.control.value else selected.discard(mid)
                body = [ft.Text(display_name(m["sender"]) + " · " + datetime.fromtimestamp(m["ts"]).strftime("%d.%m.%Y %H:%M:%S"),
                                size=11, color=T["muted"])]
                if m["type"] in ("image", "gif") and m.get("file_path"):
                    img = file_image(m["file_path"], width=170, height=100, fit=ft.ImageFit.CONTAIN)
                    if img:
                        body.append(img)
                body.append(ft.Text((m.get("text") or m.get("filename") or m["type"])[:1000], size=13, color=T["text"], selectable=True))
                for link in ct.message_links(m):
                    body.append(ft.TextButton(link[:100], url=link))
                body.append(ft.Row([ft.TextButton("К сообщению", on_click=lambda e, m=m: jump_message(m)),
                    ft.TextButton("★ Убрать" if m["id"] in t["bookmarks"] else "☆ В избранное",
                                  on_click=lambda e, mid=m["id"]: toggle_bookmark(mid))], wrap=True))
                controls.append(ft.Container(content=ft.Row([ft.Checkbox(value=m["id"] in selected, on_change=choose),
                    ft.Column(body, expand=True, spacing=2)], vertical_alignment=ft.CrossAxisAlignment.START),
                    bgcolor=T["card"], border_radius=12, padding=8))
            if len(results) > 500:
                controls.append(ft.Text("Первые 500 результатов. Уточни фильтр; экспорт включает весь выбор.", size=12, color=T["muted"]))
            result_list.controls = controls
            safe_update()
        def find(e=None):
            for field in (after, before):
                if field.value:
                    try:
                        datetime.strptime(field.value, "%Y-%m-%d")
                    except ValueError:
                        show_notify("Дата: ГГГГ-ММ-ДД", error=True)
                        return
            results[:] = ct.filter_messages(rows, t, query.value or "", kind.value, sender.value or "", after.value or "", before.value or "")
            selected.clear()
            v = ct.chat_stats(rows)
            stats.value = f"Найдено: {len(results)} · Всего: {v['messages']} · Медиа: {v['media']} · Ссылок: {v['links']} · Участников: {v['senders']}"
            fill_results()
        result_position = {"n": -1}
        def navigate(delta):
            if results:
                result_position["n"] = (result_position["n"] + delta) % len(results)
                jump_message(results[result_position["n"]])
        def select_all(e):
            selected.update(m["id"] for m in results)
            fill_results()
        def selected_rows():
            return [m for m in rows if m["id"] in selected]
        def copy_selected(e):
            page.set_clipboard(ct.transcript(selected_rows(), names))
            show_notify("Выбранное скопировано")
        def export_text(chosen):
            if not chosen:
                return
            text = ct.transcript(chosen, names)
            def write():
                target = downloads_dir()
                os.makedirs(target, exist_ok=True)
                dest = unique_path(target, "CatChat-history.txt")
                with open(dest, "w", encoding="utf-8") as f:
                    f.write(text)
                show_notify("TXT сохранён: " + dest)
            confirm("Экспорт открытого текста", "TXT не зашифрован. Сохранить на своём устройстве?", write,
                    yes_text="Сохранить", danger=False)
        def delete_selected(e):
            if not selected:
                return
            ids = set(selected)
            def remove():
                for mid in ids:
                    remove_message_local(mid)
                t["bookmarks"] = [mid for mid in t["bookmarks"] if mid not in ids]
                save_tools()
            confirm("Удалить только здесь?", f"Выбрано: {len(ids)}. У получателей останутся копии.", remove)
        search = ft.Column([query, kind, sender, ft.Row([ft.Container(after, expand=True), ft.Container(before, expand=True)]),
            ft.Row([ft.TextButton("Найти", on_click=find), ft.TextButton("← Результат", on_click=lambda e: navigate(-1)),
                    ft.TextButton("Результат →", on_click=lambda e: navigate(1)), ft.TextButton("Выбрать найденные", on_click=select_all)], wrap=True),
            stats, ft.Row([ft.TextButton("Копировать выбор", on_click=copy_selected), ft.TextButton("Выбор в TXT", on_click=lambda e: export_text(selected_rows())),
                          ft.TextButton("Чат в TXT", on_click=lambda e: export_text(rows)), ft.TextButton("Удалить здесь", on_click=delete_selected)], wrap=True),
            result_list], spacing=10, scroll=ft.ScrollMode.AUTO)
        kind.on_change = find
        a = t["appearance"]
        density = dropdown("Плотность", [("normal", "Обычная"), ("compact", "Компактная"), ("relaxed", "Просторная")], a.get("density", "normal"))
        font = dropdown("Текст чата", [(14, "Мелкий"), (16, "Обычный"), (18, "Крупный"), (20, "Очень крупный")], opt.get("font", 16))
        width = dropdown("Ширина сообщений", [(65, "Узкая"), (78, "Обычная"), (92, "Широкая")], a.get("width", 78))
        look_switches = {k: ft.Checkbox(label=label, value=bool(a.get(k))) for k, label in
                         [("hideAvatars", "Скрыть аватарки в переписке"), ("focus", "Фокус: скрыть список на ПК"), ("reduceMotion", "Уменьшить анимации")]}
        def apply_look(e):
            a.update(density=density.value, width=int(width.value), **{k: c.value for k, c in look_switches.items()})
            if peer:
                opt["font"] = int(font.value)
            stash_native_draft()
            save_tools()
            close_dialog()
            stage.duration = 0 if a.get("reduceMotion") else 200
            stage.reverse_duration = 0 if a.get("reduceMotion") else 140
            if state["screen"] == "chat" and state["active_peer"]:
                render_chat_room(state["active_peer"])
            else:
                render_chats_list()
        template = text_field(label="Новый быстрый ответ", max_length=500)
        template_list = ft.Column(spacing=4)
        def insert_template(text):
            field = chat_view.get("input")
            if field is not None and peer:
                field.value = ((field.value or "") + text)[:10000]
                stash_native_draft()
                close_dialog()
                safe_update()
        def remove_template(index):
            t["templates"].pop(index)
            save_tools()
            show_templates()
            safe_update()
        def show_templates():
            template_list.controls = [ft.Row([ft.TextButton(text, on_click=lambda e, text=text: insert_template(text), expand=True),
                ft.IconButton(icon=ft.Icons.CLOSE, tooltip="Убрать ответ", on_click=lambda e, i=i: remove_template(i))])
                for i, text in enumerate(t["templates"])]
        def add_template(e):
            text = (template.value or "").strip()
            if text and text not in t["templates"] and len(t["templates"]) < 30:
                t["templates"].append(text)
                template.value = ""
                save_tools()
                show_templates()
                safe_update()
        show_templates()
        look = ft.Column([density, font, width, *look_switches.values(), primary_button("Применить вид", apply_look),
                          ft.Text("Быстрые ответы", size=18, color=T["text"]), template,
                          ft.TextButton("Сохранить ответ", on_click=add_template), template_list,
                          ft.Text("Вставка не отправляет сообщение.", size=12, color=T["muted"])], spacing=10, scroll=ft.ScrollMode.AUTO)
        tabs = ft.Tabs(tabs=[ft.Tab(text="Чаты", content=organization), ft.Tab(text="Медиа и поиск", content=search),
                            ft.Tab(text="Вид и ответы", content=look)], selected_index=0, expand=True)
        open_dialog(ft.AlertDialog(title=ft.Text("Пространство чата" if peer else "Мои чаты"),
            content=ft.Container(content=ft.Column([ft.Text("Личные настройки синхронизируются зашифрованно.", size=12, color=T["muted"]), tabs], expand=True),
                                 width=min(700, (page.width or 420)-48), height=min(620, max(280, (page.height or 750)-170))),
            actions=[ft.TextButton("Закрыть", on_click=lambda e: close_dialog())]))
        find()

    def toggle_message_bookmark(mid):
        t = tools_state()
        if mid in t["bookmarks"]:
            t["bookmarks"].remove(mid)
        else:
            t["bookmarks"].append(mid)
        save_tools()
        show_notify("Избранное обновлено")

    def show_message_details(m):
        reactions = "\n".join(em + " " + display_name(who) for who, em in (m.get("reactions") or {}).items()) or "Нет"
        size = os.path.getsize(abs_path(m["file_path"])) if m.get("file_path") and os.path.isfile(abs_path(m["file_path"])) else 0
        open_dialog(ft.AlertDialog(title=ft.Text("Подробности сообщения"), content=ft.Column([
            ft.Text("Автор: " + display_name(m["sender"]), selectable=True),
            ft.Text(datetime.fromtimestamp(m["ts"]).strftime("%d.%m.%Y %H:%M:%S")),
            ft.Text("ID: " + m["id"], selectable=True), ft.Text("Тип: " + m["type"] + " · Статус: " + str(m.get("status", ""))),
            ft.Text((m.get("filename") or "Без вложения") + f" · {size} байт"), ft.Text("Реакции:\n" + reactions),
        ], width=320, tight=True, scroll=ft.ScrollMode.AUTO), actions=[ft.TextButton("Закрыть", on_click=lambda e: close_dialog())]))

    def display_name(nick):
        alias = tools_options(nick).get("alias") if state.get("user") else None
        if alias:
            return alias
        if isinstance(nick, str) and nick.startswith("#"):
            g = store.get_group(nick[1:])
            return g["name"] if g else "Группа"
        u = state["user"]
        if u and nick == u["username"]:
            return u.get("name") or nick
        c = store.get_contact(nick)
        return (c.get("name") if c else None) or nick

    def avatar_path_of(nick):
        if isinstance(nick, str) and nick.startswith("#"):
            return None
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
        elif nick.startswith("#"):
            core = ft.Container(content=ft.Icon(ft.Icons.GROUPS_ROUNDED, size=int(radius * 1.1), color="white"),
                                width=d, height=d, border_radius=radius, alignment=ft.alignment.center,
                                gradient=avatar_gradient(nick))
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

    def app_logo(size=96, shadow=False):
        """Логотип CatChat: icon.png рядом с программой, а если его нет — встроенная копия."""
        radius = int(size * 0.24)
        side = 256 if size > 64 else 128
        # по умолчанию — оригинальные цвета icon.png (в светлой теме — на светлом фоне);
        # «Логотип в цвет темы» в Оформлении перекрашивает котика в акцентный цвет
        tint = T.get("accent") if appearance.get("logo_tint") else None
        path = themed_logo_file(side, tint, not T.get("dark", True))
        if path and not page.web:
            src = {"src": path}
        elif path:
            src = {"src_base64": path_b64(path)}
        else:
            # даже без Pillow и без icon.png — встроенная копия логотипа (эмодзи больше не показываем)
            src = {"src_base64": logo_b64(side) or "".join(LOGO_EMBEDDED_B64.split())}
        acc = T["accent"]
        sh = ft.BoxShadow(blur_radius=24, color=ft.Colors.with_opacity(0.45, acc), offset=ft.Offset(0, 8)) \
            if shadow else None
        if src:
            return ft.Container(content=ft.Image(**src, width=size, height=size, fit=ft.ImageFit.COVER,
                                                 gapless_playback=True),
                                width=size, height=size, border_radius=radius, shadow=sh,
                                clip_behavior=ft.ClipBehavior.ANTI_ALIAS)
        return ft.Container(content=ft.Text("🐱", size=int(size * 0.48)), width=size, height=size,
                            border_radius=radius, alignment=ft.alignment.center, shadow=sh,
                            gradient=ft.LinearGradient(begin=ft.alignment.top_left, end=ft.alignment.bottom_right,
                                                       colors=[acc, ft.Colors.with_opacity(0.6, acc)]))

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

    def strength_meter(field):
        """Полоска надёжности пароля под полем ввода (обновляется при наборе)."""
        bar = ft.ProgressBar(value=0, height=4, border_radius=2, color=T["danger"], bgcolor=T["input"])
        lbl = ft.Text("", size=11, color=T["muted"])
        box = ft.Column([bar, lbl], spacing=2, visible=False)

        def upd(e=None):
            pw = field.value or ""
            score, label, color = password_strength(pw)
            box.visible = bool(pw)
            bar.value, bar.color = max(0.08, score / 4), color
            lbl.value, lbl.color = f"Надёжность: {label}", color
            safe_update()

        prev = field.on_change

        def on_change(e):
            upd()
            if prev:
                prev(e)
        field.on_change = on_change
        return box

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
        ctrl = ft.Container(content=body, left=0, top=0, right=0, bottom=0, opacity=0,
                            animate_opacity=ft.Animation(180, ft.AnimationCurve.EASE_OUT),
                            bgcolor=ft.Colors.with_opacity(bg_opacity, "#000000"))
        fab = page.floating_action_button
        if fab is not None:
            layer["fab"] = fab
            fab.visible = False  # FAB у Scaffold рисуется поверх body — прячем, пока слой открыт
        layer["ctrl"] = ctrl
        page.overlay.append(ctrl)
        safe_update()

        def fade_in():  # отдельным обновлением, чтобы Flutter успел нарисовать прозрачный кадр и проявил слой
            with render_lock:
                if layer["ctrl"] is ctrl:
                    ctrl.opacity = 1
                    safe_update()
        tm = threading.Timer(0.04, fade_in)
        tm.daemon = True
        tm.start()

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
        if ui["net_dot"] is None or not (state["screen"] == "chats" or (state["screen"] == "chat" and is_wide())):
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
        if peer.startswith("#"):
            g = store.get_group(peer[1:])
            n = len(g["members"]) if g else 0
            if not g or me() not in g["members"]:
                lbl.value, lbl.color = "ты не участник группы", T["danger"]
            else:
                online = sum(1 for x in g["members"] if x != me() and state["peer_online"].get(x))
                lbl.value = f"{n} участник{'а' if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14 else 'ов' if n % 10 != 1 or n % 100 == 11 else ''}"
                lbl.value += f", {online} в сети" if online else ""
                lbl.color = T["muted"]
            safe_update()
            return
        if is_banned(peer):
            lbl.value, lbl.color = "заблокирован администратором", T["danger"]
        elif typing_until.get(peer, 0) > time.time():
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
        if not prefs.get("send_typing", True) or not valid_nick(peer):
            return  # приватность: Настройки → Конфиденциальность; в группах «печатает» не шлём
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
        if client and state["net"] == "online" and valid_nick(nick):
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
            topics = [(t_inbox(my_nick), 1), (t_typing(my_nick), 0), (t_story(my_nick), 0),
                      (t_registry(my_nick), 1), (T_ADMIN, 1)]  # свой профиль — чтобы заметить подмену/удаление и восстановить
            for peer in set(store.chat_peers()) | {c["nick"] for c in store.contacts()}:
                if valid_nick(peer):
                    topics += [(t_status(peer), 1), (t_story(peer), 0), (t_registry(peer), 1)]
            client.subscribe(topics)
            publish_status(True)
            update_net_indicator()
            threading.Thread(target=flush_outbox, kwargs={"force": True}, daemon=True).start()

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
            elif topic == T_ADMIN:
                q.put(("admin", msg.payload))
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
                elif kind == "admin":
                    handle_admin_payload(item[1])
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
        if online and changed:
            flush_outbox(nick, force=True)  # собеседник появился — сразу дошлём неподтверждённое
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
            refresh_chat_status()

    def handle_profile(nick, payload):
        if nick == me():
            heal_own_profile(payload)
            return
        if not payload or not valid_nick(nick) or not store.get_contact(nick):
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

    def apply_own_profile(profile):
        u, ident = state.get("user"), state.get("identity")
        if not u or not ident:
            return False
        if own_profile_is_current(profile, dict(u, profile_rev=0, profile_ts=0), ident) and profile.get("personal"):
            try:
                receive_personal(profile["personal"])
                u["personal"] = ps.seal(tools_state(), ident)
            except Exception:
                show_notify("Не удалось проверить личные настройки с другого устройства", error=True)
        if not own_profile_is_current(profile, u, ident):
            return False
        old = u.get("avatar_path")
        avatar = store_contact_avatar(me(), profile.get("avatar_b64"), old) if profile.get("avatar_b64") else None
        u.update(name=profile["name"], bio=str(profile.get("bio") or "")[:BIO_MAX], avatar_path=avatar,
                 profile_ts=profile.get("ts", 0), profile_rev=profile.get("profile_rev", 0),
                 hide_search=bool((profile.get("privacy") or {}).get("hide_search")))
        for field in ("auth", "key_blob"):
            if isinstance(profile.get(field), dict):
                u[field] = profile[field]
        save_user()
        if old and old != avatar:
            cache_remove(old)
        photo = ui.get("self_photo")
        if photo is not None:
            photo.content = make_avatar_widget(me(), avatar, radius=34)
        refresh_chats_list()
        safe_update()
        return True

    def heal_own_profile(payload):
        """Пароль брокера общий, поэтому кто угодно может стереть или подменить запись в реестре.
        Мы подписаны на свой профиль: если там пусто или чужой ключ — сразу публикуем свой заново."""
        if state.get("deleting") or not state["user"] or not state["identity"] or is_banned(me()):
            return
        ok = False
        if payload:
            try:
                prof = json.loads(payload.decode("utf-8"))
                ok = (isinstance(prof, dict) and prof.get("username") == me()
                      and prof.get("enc_pub") == state["identity"]["enc_pub"]
                      and prof.get("sign_pub") == state["identity"]["sign_pub"] and verify_profile(prof))
            except Exception:
                ok = False
        if ok:
            apply_own_profile(prof)
            return
        if time.time() - state.get("heal_ts", 0) < 20:
            return
        state["heal_ts"] = time.time()
        if publish_profile():
            show_notify("🛡 Твой профиль в реестре был стёрт или подменён — восстановлен", error=True)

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

    _GID_RE = re.compile(r"[a-f0-9]{16,32}")

    def system_notify(peer, title, body, sender=None, force=False):
        """Системное уведомление (шторка / «тост»). Внутри приложения полосок снизу больше не показываем."""
        if notifier is None or not prefs.get("notify", True) or tools_options(peer).get("muted") or ps.quiet_now(tools_state().get("quiet")):
            return
        if app_state["fg"] and not force:
            if state["screen"] == "chat" and state["active_peer"] == peer:
                return  # чат и так открыт перед глазами
            if not prefs.get("notify_in_app", False):
                return
        n = pending_notes[peer] = pending_notes.get(peer, 0) + 1
        if n > 1:
            title = f"{title} ({n})"
        icon = None
        c = store.get_contact(sender) if sender and not is_group(sender) else None
        if c and c.get("avatar_path") and os.path.exists(abs_path(c["avatar_path"])):
            icon = abs_path(c["avatar_path"])
        else:
            icon = themed_logo_file(128, T.get("accent") if appearance.get("logo_tint") else None, False)
        notifier.show(peer, title, body, icon)

    def clear_notes(peer):
        if pending_notes.pop(peer, None) and notifier is not None:
            notifier.cancel(peer)

    def notify_incoming(peer, sender, msg):
        body = msg_preview(msg)[:120] if prefs.get("notify_preview", True) else "Новое сообщение"
        if is_group(peer):
            title, body = display_name(peer), f"{display_name(sender)}: {body}"
        else:
            title = display_name(sender)
        system_notify(peer, title, body, sender)

    def rebuild_bubble(msg_id):
        """Перерисовывает один пузырь (после правки/реакции), не трогая остальной чат."""
        with render_lock:
            wrap = chat_view.get("bubbles", {}).get(msg_id)
            if wrap is None or chat_view["list"] is None:
                return
            m = store.get_message(msg_id)
            if m is None:
                chat_view["bubbles"].pop(msg_id, None)
                if wrap in chat_view["list"].controls:
                    chat_view["list"].controls.remove(wrap)
            else:
                wrap.content = build_bubble(m).content
                chat_view["bubbles"][msg_id] = wrap  # build_bubble записал туда новый (отдельный) контейнер
            safe_update()

    def remove_message_local(msg_id):
        m = store.get_message(msg_id)
        if not m:
            return
        if m.get("file_path") and m["file_path"] not in store.gifs():
            cache_remove(m["file_path"])
        store.delete_message(msg_id)
        store.outbox_drop(msg_id)
        rebuild_bubble(msg_id)
        refresh_chats_list()

    def apply_group_sync(sender, gid, meta, g):
        members = [x for x in (meta.get("members") or []) if isinstance(x, str) and valid_nick(x)][:GROUP_MAX]
        name = str(meta.get("name") or "Группа").strip()[:GROUP_NAME_MAX] or "Группа"
        rev = int(meta.get("rev") or 0)
        if g is None:
            if sender != meta.get("owner") or sender not in members or me() not in members:
                return
        elif sender != g["owner"] or rev <= int(g.get("rev") or 0):
            return
        peer = "#" + gid
        new_chat = store.ensure_chat(peer)
        old_members = set(g["members"]) if g else set()
        store.save_group({"id": gid, "name": name, "owner": sender, "members": members,
                          "created": g["created"] if g else time.time(), "rev": rev})
        for nick in members:  # заранее подтягиваем ключи участников, чтобы им можно было писать
            if nick != me() and not store.get_contact(nick):
                get_peer_keys(nick)
        if g is None:
            add_service(peer, f"{display_name(sender)} создаёт группу «{name}»")
            notify_incoming(peer, sender, {"type": "text", "text": "тебя добавили в группу"})
        else:
            if name != g["name"]:
                add_service(peer, f"{display_name(sender)}: новое название «{name}»")
            for nick in sorted(set(members) - old_members):
                add_service(peer, f"{display_name(sender)} добавляет {display_name(nick)}")
            for nick in sorted(old_members - set(members)):
                add_service(peer, "Тебя удалили из группы" if nick == me()
                            else f"{display_name(sender)} удаляет {display_name(nick)}")
        if new_chat or state["screen"] == "chats":
            refresh_chats_list()
        if state["screen"] == "chat" and state["active_peer"] == peer:
            update_peer_ui(peer)

    def apply_group_leave(sender, gid, g):
        if not g or sender not in g["members"]:
            return
        g["members"] = [x for x in g["members"] if x != sender]
        if g["owner"] == sender and g["members"]:
            g["owner"] = sorted(g["members"])[0]  # одинаково у всех: следующий владелец — первый по алфавиту
        store.save_group(g)
        add_service("#" + gid, f"{display_name(sender)} покидает группу")
        refresh_chats_list()

    def handle_inbox(payload, tries=0):
        env = json.loads(payload.decode("utf-8"))
        if env.get("v") != 3 or env.get("to") != me():
            return
        sender = env.get("from")
        if not valid_nick(sender) or sender == me():
            return
        if is_banned(sender):
            return  # заблокирован администратором — сообщения не принимаем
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
            store.outbox_done(env["ref"], sender)
            new_status = ST_READ if env["status"] == "read" else ST_DELIVERED
            if store.raise_status(env["ref"], new_status, me()):
                update_tick(env["ref"], new_status)
            return

        if mtype not in MSG_TYPES and mtype not in CONTROL_TYPES:
            return
        msg_id = env.get("id")
        if not valid_msg_id(msg_id):
            return
        if mtype in MSG_TYPES and store.has_message(msg_id):
            send_ack(sender, msg_id, "delivered")  # повтор из outbox отправителя — просто подтверждаем
            return
        try:
            plain = open_message_envelope(state["identity"], env, contact["sign_pub"])
            meta, data = unpack_frame(plain)
        except (InvalidSignature, InvalidTag, KeyError, ValueError, struct.error):
            print(f"[catchat] отброшено сообщение от @{sender}: неверная подпись или шифртекст")
            return
        if not isinstance(meta, dict):
            return

        # --- группа?
        peer = sender
        gid = meta.get("group")
        if gid is not None:
            if not isinstance(gid, str) or not _GID_RE.fullmatch(gid):
                return
            g = store.get_group(gid)
            if mtype == "group":
                if meta.get("action") == "leave":
                    apply_group_leave(sender, gid, g)
                else:
                    apply_group_sync(sender, gid, meta, g)
                send_ack(sender, msg_id, "delivered")
                return
            if g is None or sender not in g["members"] or me() not in g["members"]:
                send_ack(sender, msg_id, "delivered")  # чужая/старая группа — подтверждаем, чтобы не слали снова
                return
            peer = "#" + gid
        elif mtype == "group":
            return

        if mtype == "feature":
            receive_feature(sender, peer, meta, env)
            send_ack(sender, msg_id, "delivered")
            return
        safe_extra = extras.metadata(meta, env["ts"])
        if extras.expired(safe_extra, time.time()):
            send_ack(sender, msg_id, "delivered")
            return
        # --- служебные пакеты
        if mtype in ("edit", "del", "react"):
            send_ack(sender, msg_id, "delivered")
            ref = meta.get("ref")
            target = store.get_message(ref) if valid_msg_id(ref) else None
            if not target or target["peer"] != peer:
                return
            if mtype == "edit":
                if target["sender"] != sender or target["type"] != "text":
                    return
                text = str(meta.get("text", ""))[:10_000]
                if text:
                    store.edit_message(ref, text)
                    rebuild_bubble(ref)
                    refresh_chats_list()
            elif mtype == "del":
                if target["sender"] == sender:
                    remove_message_local(ref)
            else:
                emoji = str(meta.get("emoji") or "")
                reactions = dict(target.get("reactions") or {})
                if emoji in REACTIONS:
                    reactions[sender] = emoji
                else:
                    reactions.pop(sender, None)
                store.set_reactions(ref, reactions)
                rebuild_bubble(ref)
                if emoji in REACTIONS and target["sender"] == me() and not (
                        state["screen"] == "chat" and state["active_peer"] == peer):
                    system_notify(peer, display_name(sender),
                                  f"{emoji} к сообщению «{msg_preview(target)[:40]}»", sender)
            return

        # --- обычное сообщение
        text, file_path, filename = None, None, None
        if mtype == "text":
            text = str(meta.get("text", ""))
        elif mtype == "image":
            file_path = cache_write(f"{msg_id}.jpg", data)
        elif mtype == "gif":
            if not data.startswith(b"GIF8"):
                return
            file_path = cache_write(f"{msg_id}.gif", data)
        elif mtype == "voice":
            filename = safe_filename(meta.get("filename") or "voice.m4a")
            file_path = cache_write(f"{msg_id}{safe_ext(filename, '.m4a')}", data)
        else:
            filename = safe_filename(meta.get("filename"))
            file_path = cache_write(f"{msg_id}_{filename}", data)
        keep = safe_extra
        if isinstance(meta.get("reply"), dict):
            r = meta["reply"]
            keep["reply"] = {"id": str(r.get("id", ""))[:64], "sender": str(r.get("sender", ""))[:32],
                             "preview": str(r.get("preview", ""))[:120]}
        if meta.get("fwd"):
            keep["fwd"] = str(meta["fwd"])[:64]
        if mtype == "voice":
            try:
                keep["dur"] = max(0, min(int(meta.get("dur", 0)), 3600))
            except Exception:
                keep["dur"] = 0
        if gid:
            keep["group"] = gid

        is_open = state["screen"] == "chat" and state["active_peer"] == peer
        is_read = chat_is_readable(state, chat_view, app_state, peer)
        new_chat = store.ensure_chat(peer)
        msg = {"id": msg_id, "peer": peer, "sender": sender, "type": mtype, "text": text,
               "file_path": file_path, "filename": filename, "ts": time.time(), "status": ST_SENT,
               "is_read": 1 if is_read else 0, "meta": keep, "edited": 0, "reactions": {}}
        store.add_message(msg)
        if new_chat and not gid:
            subscribe_peer(sender)

        send_ack(sender, msg_id, "delivered")
        if is_open and chat_view["list"] is not None:
            append_bubble(msg)
            if is_read and prefs.get("send_read", True):
                send_ack(sender, msg_id, "read")
            if not is_read:
                update_title()
                notify_incoming(peer, sender, msg)
        else:
            notify_incoming(peer, sender, msg)
            refresh_chats_list()
            update_title()

    # ------------------------------------------------------------ группы: действия владельца/участника

    def group_sync(g, extra=()):
        """Рассылает актуальный состав группы (всем текущим + `extra`, например удалённым)."""
        meta = {"action": "sync", "name": g["name"], "owner": g["owner"], "members": g["members"], "rev": g["rev"]}
        to = sorted((set(g["members"]) | set(extra)) - {me()})
        return send_control("#" + g["id"], "group", meta, recipients=to)

    def create_group(name, members):
        gid = uuid.uuid4().hex[:20]
        g = {"id": gid, "name": name[:GROUP_NAME_MAX], "owner": me(),
             "members": sorted(set(members) | {me()}), "created": time.time(), "rev": 1}
        store.save_group(g)
        store.ensure_chat("#" + gid)
        add_service("#" + gid, f"Ты создаёшь группу «{g['name']}»")
        group_sync(g)
        return "#" + gid

    def group_update(peer, name=None, add=(), remove=()):
        g = group_of(peer)
        if not g or g["owner"] != me():
            return False
        old = set(g["members"])
        if name:
            g["name"] = name[:GROUP_NAME_MAX]
        g["members"] = sorted((old | set(add)) - set(remove) | {me()})[:GROUP_MAX]
        g["rev"] = int(g.get("rev") or 0) + 1
        store.save_group(g)
        for n in sorted(set(add) - old):
            add_service(peer, f"Ты добавляешь {display_name(n)}")
        for n in sorted(set(remove) & old):
            add_service(peer, f"Ты удаляешь {display_name(n)}")
        group_sync(g, extra=set(remove))
        return True

    def group_leave(peer):
        g = group_of(peer)
        if not g:
            return
        if me() in g["members"]:
            send_control(peer, "group", {"action": "leave"})
        g["members"] = [x for x in g["members"] if x != me()]
        store.save_group(g)

    # ------------------------------------------------------------ отправка сообщений (через очередь outbox)
    # Каждое исходящее сообщение кладётся в outbox по строке на получателя. Строка удаляется, когда получатель
    # пришлёт подписанное «доставлено». Пока подтверждения нет — повторяем (при подключении, когда собеседник
    # появился в сети, и раз в минуту). Получатель отбрасывает дубли по id и просто подтверждает их ещё раз.
    # Так сообщения не теряются, даже если сессия на брокере истекла или собеседник зашёл с нового устройства.

    flush_lock = threading.Lock()

    def is_group(peer):
        return isinstance(peer, str) and peer.startswith("#")

    def group_of(peer):
        return store.get_group(peer[1:]) if is_group(peer) else None

    def peer_recipients(peer):
        """Кому реально уходит пакет: [ник] для лички, участники (кроме меня) для группы; None — нельзя."""
        if is_group(peer):
            g = group_of(peer)
            if not g or me() not in g["members"]:
                return None
            return [m for m in g["members"] if m != me() and valid_nick(m)]
        return [peer] if store.get_contact(peer) else None

    def deliver(msg_id, to_nick, mtype, frame, ts, track=True):
        """Шифрует frame для одного получателя и публикует. Может ходить в сеть за ключами — только фон!"""
        contact = store.get_contact(to_nick)
        if not contact:
            contact = get_peer_keys(to_nick)
            if not isinstance(contact, dict):
                return None
        env = build_message_envelope(state["identity"], me(), to_nick, contact["enc_pub"], msg_id, mtype, frame, ts)
        info = publish_raw(t_inbox(to_nick), json.dumps(env).encode("utf-8"), qos=1)
        if info is not None:
            store.outbox_touch(msg_id, to_nick)
            if track:
                track_publish(info, msg_id)
        return info

    def build_frame(m):
        """Восстанавливает зашифровываемое содержимое сообщения из базы (для повторной отправки)."""
        meta = dict(m.get("meta") or {})
        data = b""
        if m["type"] == "text":
            meta["text"] = m.get("text") or ""
        else:
            meta["filename"] = m.get("filename")
            rel = m.get("file_path")
            if not rel or not os.path.exists(abs_path(rel)):
                return None
            with open(abs_path(rel), "rb") as f:
                data = f.read()
        return pack_frame(meta, data)

    def flush_outbox(to_nick=None, force=False):
        if not state["client"] or state["net"] != "online" or not state["user"]:
            return
        if not flush_lock.acquire(blocking=False):
            return
        try:
            now = time.time()
            for row in store.outbox_rows(to_nick, None if force else now - OUTBOX_RETRY):
                if not state["client"]:
                    break
                if now - row["ts"] > OUTBOX_MAX_AGE:
                    store.outbox_done(row["id"], row["to_nick"])
                    continue
                if row["frame"]:
                    frame = b64d(row["frame"])
                else:
                    m = store.get_message(row["id"])
                    frame = build_frame(m) if m else None
                    if frame is None:
                        store.outbox_done(row["id"], row["to_nick"])
                        continue
                deliver(row["id"], row["to_nick"], row["mtype"], frame, row["ts"], track=not row["frame"])
        except Exception:
            traceback.print_exc()
        finally:
            flush_lock.release()

    def outbox_loop():
        while True:
            time.sleep(5)
            try:
                next_tick()
                flush_outbox()
            except Exception:
                traceback.print_exc()

    threading.Thread(target=outbox_loop, daemon=True).start()

    def send_outgoing(peer, mtype, text=None, filename=None, data=b"", meta=None, message_id=None):
        if not is_group(peer) and is_banned(peer):
            show_notify("Пользователь заблокирован администратором", error=True)
            return False
        recipients = peer_recipients(peer)
        if recipients and is_group(peer):
            recipients = [r for r in recipients if not is_banned(r)]
        if recipients is None:
            show_notify("Ты больше не участник этой группы" if is_group(peer)
                        else "Нет ключей собеседника. Найди его заново через поиск.", error=True)
            return False
        if not recipients:
            show_notify("В группе пока нет других участников — добавь кого-нибудь", error=True)
            return False
        msg_id = message_id or uuid.uuid4().hex
        now = time.time()
        meta = {k: v for k, v in (meta or {}).items() if v}
        ttl = tools_options(peer).get("ttl", 0)
        if ttl in extras.TTLS and ttl:
            meta["ttl"] = ttl
        safe_meta = extras.metadata(meta, now)
        meta.update(safe_meta)
        if is_group(peer):
            meta["group"] = peer[1:]
        frame_meta = dict(meta)
        if mtype == "text":
            frame_meta["text"] = text
        else:
            frame_meta["filename"] = filename
        frame = pack_frame(frame_meta, data)
        if len(frame) * 4 / 3 + 1500 > 1_000_000:
            show_notify("Слишком большое вложение", error=True)
            return False

        file_path = None
        if mtype == "image":
            file_path = cache_write(f"{msg_id}.jpg", data)
        elif mtype == "gif":
            file_path = cache_write(f"{msg_id}.gif", data)
        elif mtype == "voice":
            file_path = cache_write(f"{msg_id}{safe_ext(filename or '', '.m4a')}", data)
        elif mtype in ("file", "video"):
            file_path = cache_write(f"{msg_id}_{safe_filename(filename)}", data)
        msg = {"id": msg_id, "peer": peer, "sender": me(), "type": mtype, "text": text, "file_path": file_path,
               "filename": filename, "ts": now, "status": ST_PENDING, "is_read": 1, "meta": meta,
               "edited": 0, "reactions": {}}
        store.add_message(msg)
        for r in recipients:
            store.outbox_add(msg_id, r, mtype, None, now)
        if state["screen"] == "chat" and state["active_peer"] == peer and chat_view["list"] is not None:
            append_bubble(msg)
        if not state["client"] or state["net"] != "online":
            show_notify("Нет соединения — сообщение уйдёт, когда появится сеть")
        else:
            page.run_thread(lambda: [deliver(msg_id, r, mtype, frame, now) for r in recipients])
        return True

    def send_control(peer, ctype, meta, recipients=None, control_id=None, control_ts=None):
        """Служебный пакет (правка, удаление, реакция, группа) — тоже через outbox, чтобы точно дошёл."""
        recipients = recipients if recipients is not None else (peer_recipients(peer) or [])
        if not recipients:
            return False
        meta = dict(meta)
        if is_group(peer):
            meta["group"] = peer[1:]
        msg_id = control_id or uuid.uuid4().hex
        now = control_ts if control_ts is not None else time.time()
        frame = pack_frame(meta)
        for r in recipients:
            store.outbox_add(msg_id, r, ctype, b64e(frame), now)
        if state["client"] and state["net"] == "online":
            page.run_thread(lambda: [deliver(msg_id, r, ctype, frame, now, track=False) for r in recipients])
        return True

    def add_service(peer, text):
        """Локальная служебная строка в чате («Аня добавила Борю»)."""
        m = {"id": uuid.uuid4().hex, "peer": peer, "sender": "~", "type": "service", "text": text,
             "file_path": None, "filename": None, "ts": time.time(), "status": ST_READ, "is_read": 1}
        store.add_message(m)
        append_bubble(m)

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
            send_outgoing(peer, "image", filename=safe_filename(name), data=data, meta=take_reply_meta())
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
        send_outgoing(peer, kind, filename=safe_filename(name), data=data, meta=take_reply_meta())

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
        if is_wide() and state["screen"] == "chat":
            w -= left_width() + 1  # чат занимает только правую часть окна
        width = max(65, min(92, int(tools_state()["appearance"].get("width", 78))))
        return int(max(24, w - 700, w * (1 - width / 100)))

    def date_chip(ts):
        return ft.Row([ft.Container(
            content=ft.Text(fmt_day(ts), size=12, color="white", weight=ft.FontWeight.W_500),
            bgcolor=ft.Colors.with_opacity(0.35, "black"), border_radius=12,
            padding=ft.padding.symmetric(horizontal=12, vertical=4))], alignment=ft.MainAxisAlignment.CENTER)

    def build_bubble(m):
        mtype = m.get("type", "text")
        if mtype == "service":
            wrap = ft.Container(content=ft.Row([ft.Container(
                content=ft.Text(m.get("text") or "", size=12, color="white", text_align=ft.TextAlign.CENTER),
                bgcolor=ft.Colors.with_opacity(0.35, "black"), border_radius=12,
                padding=ft.padding.symmetric(horizontal=12, vertical=4))], alignment=ft.MainAxisAlignment.CENTER,
                wrap=True), key=m["id"])
            chat_view.setdefault("bubbles", {})[m["id"]] = wrap
            return wrap
        is_me = (m["sender"] == me())
        meta = m.get("meta") if isinstance(m.get("meta"), dict) else {}
        fs = int(tools_options(m["peer"]).get("font") or appearance.get("font_size") or 15)
        fg = T["bubble_out_text"] if is_me else T["text"]
        meta_color = ft.Colors.with_opacity(0.6, fg)
        accent_line = "#FFFFFF" if is_me and T["dark"] else T["accent"]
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
        elif mtype == "video" and (m.get("meta") or {}).get("circle"):
            player = video_widget(m.get("file_path"), 220, 220)
            if player and ftv:
                player.content.autoplay = False
                player.content.fit = ft.BoxFit.COVER
                player.border_radius = 999
                content_widget = player
            else:
                content_widget = ft.Container(ft.Icon(ft.Icons.PLAY_CIRCLE_OUTLINE, size=80, color=fg),
                    width=190, height=190, border_radius=999, bgcolor=T["accent"],
                    alignment=ft.alignment.center, on_click=lambda e: open_video(m.get("file_path")))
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
        elif mtype == "voice":
            content_widget = voice_widget(m, fg, meta_color)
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
            if big and prefs.get("animated_emoji", True) and not tools_state()["appearance"].get("reduceMotion"):
                content_widget = AnimatedEmoji(content_widget)

        if (m.get("meta") or {}).get("poll"):
            content_widget = poll_widget(m, fg)
        top = []
        if is_group(m["peer"]) and not is_me:  # в группе подписываем автора входящих
            ga, _ = AVATAR_GRADIENTS[int(hashlib.md5(m["sender"].encode()).hexdigest()[:4], 16) % len(AVATAR_GRADIENTS)]
            top.append(ft.Container(content=ft.Text(display_name(m["sender"]), size=13, weight=ft.FontWeight.BOLD,
                                                    color=ga), on_click=lambda e, n=m["sender"]: open_profile(n),
                                    padding=ft.padding.only(left=4 if media_only else 0)))
        if meta.get("fwd"):
            top.append(ft.Row([ft.Icon(ft.Icons.SHORTCUT_ROUNDED, size=14, color=accent_line),
                               ft.Text(f"Переслано от {meta['fwd']}", size=12, italic=True, color=accent_line)],
                              spacing=4, tight=True))
        rp = meta.get("reply")
        if isinstance(rp, dict):
            top.append(ft.Container(
                content=ft.Column([
                    ft.Text(display_name(rp.get("sender") or "") if rp.get("sender") else "Сообщение", size=12,
                            weight=ft.FontWeight.BOLD, color=accent_line, max_lines=1),
                    ft.Text(rp.get("preview") or "", size=12, color=meta_color, max_lines=2,
                            overflow=ft.TextOverflow.ELLIPSIS),
                ], spacing=0, tight=True),
                border=ft.border.only(left=ft.BorderSide(3, accent_line)), border_radius=4,
                bgcolor=ft.Colors.with_opacity(0.08, fg), padding=ft.padding.only(left=8, right=8, top=3, bottom=3),
                on_click=lambda e, rid=rp.get("id"): scroll_to_message(rid), ink=True))

        footer = []
        if m.get("edited"):
            footer.append(ft.Text("изменено", size=10, italic=True, color=meta_color))
        footer.append(ft.Text(fmt_time(m["ts"]), size=10, color=meta_color))
        if is_me:
            icon_name, color = tick_style(m.get("status", ST_PENDING))
            tick = ft.Icon(icon_name, size=14, color=color)
            chat_view["ticks"][m["id"]] = tick
            footer.append(tick)

        body = top + [content_widget]
        reactions = m.get("reactions") if isinstance(m.get("reactions"), dict) else {}
        if reactions:
            counts = {}
            for who, em in reactions.items():
                counts.setdefault(em, []).append(who)
            chips = []
            for em, who in sorted(counts.items(), key=lambda x: -len(x[1])):
                mine = me() in who
                chips.append(ft.Container(
                    content=ft.Text(f"{em} {len(who)}" if len(who) > 1 or is_group(m["peer"]) else em, size=13,
                                    color=fg),
                    bgcolor=ft.Colors.with_opacity(0.28 if mine else 0.1, accent_line), border_radius=12,
                    border=ft.border.all(1, accent_line) if mine else None,
                    padding=ft.padding.symmetric(horizontal=7, vertical=2),
                    tooltip=", ".join(display_name(w) for w in who),
                    on_click=lambda e, x=em: toggle_reaction(m["id"], x)))
            body.append(ft.Row(chips, spacing=4, wrap=True, tight=True))
        body.append(ft.Row(footer, spacing=3, alignment=ft.MainAxisAlignment.END, tight=True))

        r_big, r_small = 18, 5
        bubble = ft.Container(
            content=ft.Column(body, tight=True, spacing=3, horizontal_alignment=ft.CrossAxisAlignment.END
                              if not top else ft.CrossAxisAlignment.START),
            bgcolor=T["bubble_out"] if is_me else T["bubble_in"],
            padding=ft.padding.all(4) if media_only else ft.padding.only(left=12, right=10, top=7, bottom=5),
            border_radius=ft.border_radius.only(top_left=r_big, top_right=r_big,
                                                bottom_left=r_big if is_me else r_small,
                                                bottom_right=r_small if is_me else r_big),
            shadow=ft.BoxShadow(blur_radius=3, color=ft.Colors.with_opacity(0.15, "black"), offset=ft.Offset(0, 1)),
            on_long_press=lambda e: open_message_menu(m["id"]),
        )
        bubble = ft.GestureDetector(content=bubble, on_secondary_tap=lambda e: open_message_menu(m["id"]))
        # Column с выравниванием даёт пузырю «мягкую» ширину: короткий текст — узкий пузырь, длинный
        # переносится по ширине окна. Раньше ширина была жёстко 260 px, и на ПК длинные сообщения были «столбиком».
        pad = bubble_side_pad()
        row = [bubble]
        if is_group(m["peer"]) and not is_me and not tools_state()["appearance"].get("hideAvatars"):
            row = [ft.Container(content=make_avatar_widget(m["sender"], avatar_path_of(m["sender"]), radius=15),
                                on_click=lambda e, n=m["sender"]: open_profile(n), margin=ft.margin.only(right=6)),
                   ft.Column([bubble], spacing=0, expand=True, horizontal_alignment=ft.CrossAxisAlignment.START)]
            inner = ft.Row(row, vertical_alignment=ft.CrossAxisAlignment.END, spacing=0)
        else:
            inner = ft.Column(row, horizontal_alignment=ft.CrossAxisAlignment.END if is_me
                              else ft.CrossAxisAlignment.START, spacing=0)
        wrap = ft.Container(content=inner, key=m["id"],
                            padding=ft.padding.only(left=pad) if is_me else ft.padding.only(right=pad))
        chat_view.setdefault("bubbles", {})[m["id"]] = wrap
        return wrap

    # ------------------------------------------------------------ история чата порциями
    # Раньше при открытии чата строились сразу 300 пузырей — на телефоне это заметная пауза.
    # Теперь сначала HISTORY_PAGE последних, остальное — кнопкой «Показать ранние сообщения».
    HISTORY_PAGE = 40

    def older_button():
        return ft.Container(
            content=ft.Container(
                content=ft.Row([ft.Icon(ft.Icons.HISTORY_ROUNDED, size=16, color="white"),
                                ft.Text("Показать ранние сообщения", size=13, color="white")],
                               spacing=6, tight=True),
                bgcolor=ft.Colors.with_opacity(0.35, "black"), border_radius=14, ink=True,
                padding=ft.padding.symmetric(horizontal=14, vertical=7), on_click=lambda e: load_older()),
            alignment=ft.alignment.center, data="older", padding=ft.padding.only(bottom=4))

    @locked
    def load_older(count=HISTORY_PAGE, update=True):
        """Подгрузить более ранние сообщения в начало открытого чата. True — если что-то добавилось."""
        lst, peer = chat_view.get("list"), chat_view.get("peer")
        if lst is None or state["screen"] != "chat" or chat_view.get("oldest_ts") is None:
            return False
        older = store.messages(peer, count, before=(chat_view["oldest_ts"], chat_view["oldest_id"]))
        if lst.controls and getattr(lst.controls[0], "data", None) == "older":
            lst.controls.pop(0)
        if not older:
            if update:
                safe_update()
            return False
        head, last_day = [], None
        for m in older:
            d = day_key(m["ts"])
            if d != last_day:
                head.append(date_chip(m["ts"]))
                last_day = d
            head.append(build_bubble(m))
        if last_day == chat_view.get("first_day") and lst.controls:
            lst.controls.pop(0)  # дата уже есть у подгруженной части — не дублируем
        if len(older) >= count:
            head.insert(0, older_button())
        lst.controls[0:0] = head
        anchor_id = chat_view.get("oldest_id")
        chat_view["oldest_ts"] = older[0]["ts"]
        chat_view["oldest_id"] = older[0]["id"]
        chat_view["first_day"] = day_key(older[0]["ts"])
        lst.auto_scroll = False
        chat_view["at_bottom"] = False
        if update:
            stage_chat_scroll(lst, key=anchor_id)
            safe_update()
        return True

    def scroll_to_message(msg_id):
        lst = chat_view.get("list")
        if lst is not None and msg_id and msg_id not in chat_view.get("bubbles", {}) and store.has_message(msg_id):
            for _ in range(50):  # цитата на старое сообщение — догружаем историю, пока не найдём
                if msg_id in chat_view.get("bubbles", {}) or not load_older(update=False):
                    break
            safe_update()
        if lst is None or not msg_id or msg_id not in chat_view.get("bubbles", {}):
            show_notify("Сообщение не найдено (возможно, удалено)")
            return
        try:
            lst.scroll_to(key=msg_id, duration=0 if tools_state()["appearance"].get("reduceMotion") else 350)
        except Exception:
            pass

    # ------------------------------------------------------------ голосовые: воспроизведение
    AudioCls = fta.Audio if fta else getattr(ft, "Audio", None)
    voice = {"id": None, "ctrl": None, "dur": 0, "state": None}

    def voice_widget(m, fg, meta_color):
        meta = m.get("meta") if isinstance(m.get("meta"), dict) else {}
        playing = voice["id"] == m["id"] and voice["state"] == "playing"
        icon = ft.Icon(ft.Icons.PAUSE_ROUNDED if playing else ft.Icons.PLAY_ARROW_ROUNDED, color="white", size=28)
        bar = ft.ProgressBar(value=0, width=150, height=4, color=fg, bgcolor=ft.Colors.with_opacity(0.25, fg),
                             border_radius=2)
        lbl = ft.Text(fmt_duration(meta.get("dur", 0)), size=11, color=meta_color)
        chat_view.setdefault("voice_ui", {})[m["id"]] = (icon, bar, lbl, meta.get("dur", 0))
        speed = ft.TextButton(f"{tools_state().get('voice_rate', 1)}×", on_click=lambda e: cycle_voice_rate(e))
        return ft.Row([
            ft.Container(content=icon, width=44, height=44, border_radius=22, bgcolor=T["accent"],
                         alignment=ft.alignment.center, ink=True, on_click=lambda e: toggle_voice(m["id"]),
                         tooltip="Слушать"),
            ft.Column([ft.Row([ft.Icon(ft.Icons.MIC_ROUNDED, size=14, color=meta_color), bar], spacing=4, tight=True),
                       lbl], spacing=4, tight=True), speed,
        ], spacing=10, tight=True)

    def cycle_voice_rate(e):
        t = tools_state()
        rates = [1, 1.5, 2]
        t["voice_rate"] = rates[(rates.index(t.get("voice_rate", 1)) + 1) % 3]
        e.control.text = str(t["voice_rate"]) + "×"
        if voice.get("ctrl"):
            voice["ctrl"].playback_rate = t["voice_rate"]
        store.kv_set("tools_v1_" + me(), t)
        safe_update()

    def voice_ui_update(pos_ms=None):
        ui_ = chat_view.get("voice_ui", {}).get(voice["id"])
        if not ui_:
            return
        icon, bar, lbl, dur = ui_
        icon.name = ft.Icons.PAUSE_ROUNDED if voice["state"] == "playing" else ft.Icons.PLAY_ARROW_ROUNDED
        total = (voice["dur"] or dur * 1000) or 1
        if pos_ms is not None:
            bar.value = max(0.0, min(1.0, pos_ms / total))
            lbl.value = f"{fmt_duration(pos_ms / 1000)} / {fmt_duration(total / 1000)}"
        if voice["state"] in ("completed", "stopped"):
            bar.value = 0
            lbl.value = fmt_duration(dur)
        safe_update()

    def stop_voice():
        ctrl = voice["ctrl"]
        old = voice["id"]
        voice.update({"id": None, "ctrl": None, "state": None, "dur": 0})
        if ctrl is not None:
            try:
                ctrl.release()
            except Exception:
                pass
            if ctrl in page.overlay:
                page.overlay.remove(ctrl)
        ui_ = chat_view.get("voice_ui", {}).get(old)
        if ui_:
            ui_[0].name, ui_[1].value, ui_[2].value = ft.Icons.PLAY_ARROW_ROUNDED, 0, fmt_duration(ui_[3])
        safe_update()

    def toggle_voice(msg_id):
        m = store.get_message(msg_id)
        if not m or not m.get("file_path") or not os.path.exists(abs_path(m["file_path"])):
            show_notify("Файл голосового не найден", error=True)
            return
        if voice["id"] == msg_id and voice["ctrl"] is not None:
            try:
                if voice["state"] == "playing":
                    voice["ctrl"].pause()
                    voice["state"] = "paused"
                else:
                    voice["ctrl"].resume()
                    voice["state"] = "playing"
            except Exception:
                traceback.print_exc()
            voice_ui_update()
            return
        stop_voice()
        if AudioCls is None:
            open_file_external(m["file_path"])  # нет плеера во Flet — открываем системным
            return

        def on_state(e):
            st = getattr(getattr(e, "state", None), "value", None) or str(e.data)
            voice["state"] = st
            voice_ui_update()
            if st == "completed":
                tools_state().setdefault("voice_positions", {}).pop(msg_id, None)
                store.kv_set("tools_v1_" + me(), tools_state())
                stop_voice()

        def on_pos(e):
            pos = getattr(e, "position", None) or int(e.data or 0)
            tools_state().setdefault("voice_positions", {})[msg_id] = pos
            store.kv_set("tools_v1_" + me(), tools_state())
            voice_ui_update(pos)

        def on_dur(e):
            voice["dur"] = getattr(e, "duration", None) or int(e.data or 0)

        kw = {"src_base64": file_b64(m["file_path"])} if page.web else {"src": abs_path(m["file_path"])}
        def on_loaded(e):
            pos = tools_state().get("voice_positions", {}).get(msg_id, 0)
            if pos:voice["ctrl"].seek(pos)
        ctrl = AudioCls(autoplay=True, playback_rate=tools_state().get("voice_rate", 1), on_loaded=on_loaded,
                        on_state_changed=on_state, on_position_changed=on_pos, on_duration_changed=on_dur, **kw)
        voice.update({"id": msg_id, "ctrl": ctrl, "state": "playing", "dur": 0})
        page.overlay.append(ctrl)
        voice_ui_update()

    # ------------------------------------------------------------ действия с сообщением

    def toggle_reaction(msg_id, emoji):
        m = store.get_message(msg_id)
        if not m:
            return
        reactions = dict(m.get("reactions") or {})
        if reactions.get(me()) == emoji:
            reactions.pop(me(), None)
            emoji = ""
        else:
            reactions[me()] = emoji
        store.set_reactions(msg_id, reactions)
        rebuild_bubble(msg_id)
        if m["sender"] == "~":
            return
        send_control(m["peer"], "react", {"ref": msg_id, "emoji": emoji})

    def start_reply(msg_id):
        m = store.get_message(msg_id)
        if m and m["type"] != "service" and chat_view.get("set_mode"):
            chat_view["set_mode"]("reply", m)

    def copy_message(m):
        page.set_clipboard(m.get("text") or "")
        show_notify("Текст скопирован")

    def delete_for_all(m):
        def go():
            if send_control(m["peer"], "del", {"ref": m["id"]}) or not peer_recipients(m["peer"]):
                remove_message_local(m["id"])
        confirm("Удалить у всех?", "Сообщение исчезнет и у собеседника" + (", и у всех участников группы" if
                is_group(m["peer"]) else "") + ". Если он сейчас не в сети — удалится, когда он появится.",
                go, yes_text="Удалить")

    def open_message_menu(msg_id):
        m = store.get_message(msg_id)
        if not m or m["type"] == "service":
            return
        mine = m["sender"] == me()
        can_send = peer_recipients(m["peer"]) is not None

        def act(fn):
            def h(e):
                close_dialog()
                fn()
            return h

        def item(icon, text, fn, color=None):
            return ft.ListTile(leading=ft.Icon(icon, color=color or T["muted"]),
                               title=ft.Text(text, color=color or T["text"]), on_click=act(fn), dense=True)

        my_r = (m.get("reactions") or {}).get(me())
        emoji_row = ft.Row([ft.Container(content=ft.Text(em, size=24), padding=6, border_radius=20, ink=True,
                                         bgcolor=ft.Colors.with_opacity(0.25, T["accent"]) if em == my_r else None,
                                         on_click=act(lambda x=em: toggle_reaction(m["id"], x)))
                            for em in REACTIONS], wrap=True, spacing=2, alignment=ft.MainAxisAlignment.CENTER)
        items = [
            item(ft.Icons.PUSH_PIN_OUTLINED, "Закрепить / открепить для участников", lambda: set_pin(m["id"])),
            item(ft.Icons.STAR_OUTLINE, "Избранное: добавить / убрать", lambda: toggle_message_bookmark(m["id"])),
            item(ft.Icons.INFO_OUTLINE, "Подробности и реакции", lambda: show_message_details(m)),
            item(ft.Icons.FORMAT_QUOTE, "Копировать цитату с автором", lambda: page.set_clipboard(ct.transcript([m], {m["sender"]: display_name(m["sender"])}))),
            item(ft.Icons.TUNE_ROUNDED, "Медиа и поиск", lambda: media_library(m["peer"])),
        ]
        if can_send:
            items.append(item(ft.Icons.REPLY_ROUNDED, "Ответить", lambda: start_reply(m["id"])))
        if m["type"] == "text":
            items.append(item(ft.Icons.COPY_ROUNDED, "Копировать", lambda: copy_message(m)))
        if mine and m["type"] == "text" and can_send:
            items.append(item(ft.Icons.EDIT_OUTLINED, "Изменить", lambda: chat_view["set_mode"]("edit", m)))
        items.append(item(ft.Icons.SHORTCUT_ROUNDED, "Переслать", lambda: open_forward(m)))
        if m["type"] in ("file", "video", "image", "gif", "voice") and m.get("file_path"):
            items.append(item(ft.Icons.DOWNLOAD_ROUNDED, "Сохранить в Загрузки",
                              lambda: save_to_downloads(m["file_path"], m.get("filename") or
                                                        os.path.basename(m["file_path"]))))
        items.append(item(ft.Icons.DELETE_OUTLINE, "Удалить у меня", lambda: remove_message_local(m["id"]),
                          T["danger"]))
        if mine and can_send:
            items.append(item(ft.Icons.DELETE_FOREVER_OUTLINED, "Удалить у всех", lambda: delete_for_all(m),
                              T["danger"]))
        body = [emoji_row if can_send else ft.Container(), ft.Divider(height=1, color=T["divider"]), *items]
        if is_mobile:  # телефон: меню выезжает снизу (как в Telegram), его можно смахнуть вниз
            open_dialog(ft.BottomSheet(
                content=ft.Container(content=ft.Column(body, tight=True, spacing=0, scroll=ft.ScrollMode.AUTO),
                                     padding=ft.padding.only(left=8, right=8, bottom=12)),
                show_drag_handle=True, enable_drag=True, use_safe_area=True, is_scroll_controlled=True,
                shape=ft.RoundedRectangleBorder(radius=ft.border_radius.only(top_left=22, top_right=22)),
                animation_style=ft.AnimationStyle(duration=260, reverse_duration=180)))
            return
        open_dialog(ft.AlertDialog(
            content=ft.Column(body, tight=True, spacing=0, width=320, scroll=ft.ScrollMode.AUTO),
            content_padding=ft.padding.symmetric(horizontal=8, vertical=12)))

    def open_forward(m):
        chats = []
        for peer in store.chat_peers():
            if peer != m["peer"] and peer_recipients(peer):
                last = store.last_message(peer)
                chats.append((last["ts"] if last else 0, peer))
        chats.sort(reverse=True)
        if not chats:
            show_notify("Некуда пересылать — нет других чатов", error=True)
            return

        def go(peer):
            close_dialog()

            def work():
                data = b""
                if m["type"] != "text":
                    rel = m.get("file_path")
                    if not rel or not os.path.exists(abs_path(rel)):
                        show_notify("Файл не найден — переслать нельзя", error=True)
                        return
                    with open(abs_path(rel), "rb") as f:
                        data = f.read()
                fwd = (m.get("meta") or {}).get("fwd") or display_name(m["sender"])
                extra = {"fwd": fwd}
                if m["type"] == "voice":
                    extra["dur"] = (m.get("meta") or {}).get("dur", 0)
                if send_outgoing(peer, m["type"], text=m.get("text"), filename=m.get("filename"), data=data,
                                 meta=extra):
                    show_notify(f"Переслано: {display_name(peer)}")
            page.run_thread(work)

        tiles = [ft.ListTile(leading=make_avatar_widget(p, avatar_path_of(p), radius=18),
                             title=ft.Text(display_name(p), color=T["text"]), on_click=lambda e, p=p: go(p), dense=True)
                 for _, p in chats[:40]]
        open_dialog(ft.AlertDialog(
            title=ft.Text("Переслать в…", weight=ft.FontWeight.BOLD),
            content=ft.Column(tiles, tight=True, scroll=ft.ScrollMode.AUTO, width=320, height=min(420, 56 * len(tiles))),
            actions=[ft.TextButton("Отмена", on_click=lambda e: close_dialog())]))

    def append_bubble(msg):
        with render_lock:
            lst = chat_view["list"]
            if lst is None or state["screen"] != "chat" or chat_view.get("peer") != msg["peer"]:
                return
            follow = chat_view.get("at_bottom", True) or msg["sender"] == me()
            d = day_key(msg["ts"])
            if d != chat_view.get("last_day"):
                lst.controls.append(date_chip(msg["ts"]))
                chat_view["last_day"] = d
            lst.controls.append(build_bubble(msg))
            if follow:
                stage_chat_scroll(lst)
                chat_view["at_bottom"] = True
            jump = chat_view.get("jump")
            if jump is not None:
                jump.visible = not follow
            safe_update()
        if is_wide():
            refresh_chats_list()

    def mark_chat_read(peer):
        if not chat_is_readable(state, chat_view, app_state, peer):
            return
        rows = store.unread_incoming(peer, me())
        if prefs.get("send_read", True):
            for r in rows:
                if valid_nick(r["sender"]):
                    send_ack(r["sender"], r["id"], "read")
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

    def take_reply_meta():
        """{"reply": …} для отправляемого сообщения, если включён режим ответа."""
        if chat_view.get("mode") != "reply" or not chat_view.get("mode_msg"):
            return {}
        m = chat_view["mode_msg"]
        if chat_view.get("set_mode"):
            chat_view["set_mode"](None)
        return {"reply": {"id": m["id"], "sender": m["sender"], "preview": msg_preview(m)[:120]}}

    RecCls = ftar.AudioRecorder if ftar else getattr(ft, "AudioRecorder", None)
    recorder = {"ctrl": None}

    def recorder_available():
        return RecCls is not None

    def get_recorder():
        if RecCls is None:
            return None
        if recorder["ctrl"] is None:
            enc_enum = ftar.AudioEncoder if ftar else getattr(ft, "AudioEncoder", None)
            kw = {"audio_encoder": enc_enum.AACLC} if enc_enum else {}
            ctrl = RecCls(bit_rate=32000, sample_rate=22050, channels_num=1, **kw)  # ~4 КБ/с — 2 минуты ≈ 500 КБ
            page.overlay.append(ctrl)
            page.update()
            recorder["ctrl"] = ctrl
        return recorder["ctrl"]

    @locked
    def render_chat_room(peer_nick):
        stash_native_draft()
        ct.visit_chat(tools_state(), peer_nick)
        tools_options(peer_nick)["unread"] = False
        save_tools()
        close_layer(update=False)
        state["screen"] = "chat"
        state["active_peer"] = peer_nick
        begin_screen()
        page.floating_action_button = None
        fs = int(appearance.get("font_size") or 15)

        density = tools_state()["appearance"].get("density", "normal")
        chat_list = ft.ListView(expand=True, spacing={"compact": 3, "normal": 6, "relaxed": 12}.get(density, 6), auto_scroll=False,
                                on_scroll_interval=150,
                                padding=ft.padding.symmetric(horizontal=10, vertical=12))
        stage_chat_scroll(chat_list)
        stop_voice()
        chat_view.update({"list": chat_list, "peer": peer_nick, "ticks": {}, "last_day": None, "bubbles": {},
                          "voice_ui": {}, "mode": None, "mode_msg": None, "at_bottom": True})
        grp = group_of(peer_nick)
        can_send = peer_recipients(peer_nick) is not None
        msgs = store.messages(peer_nick, HISTORY_PAGE)
        for m in msgs:
            d = day_key(m["ts"])
            if d != chat_view["last_day"]:
                chat_list.controls.append(date_chip(m["ts"]))
                chat_view["last_day"] = d
            chat_list.controls.append(build_bubble(m))
        chat_view["oldest_ts"] = msgs[0]["ts"] if msgs else None
        chat_view["oldest_id"] = msgs[0]["id"] if msgs else None
        chat_view["first_day"] = day_key(msgs[0]["ts"]) if msgs else None
        if len(msgs) >= HISTORY_PAGE:
            chat_list.controls.insert(0, older_button())
        if not msgs:
            chat_list.controls.append(ft.Container(
                content=ft.Column([
                    app_logo(64),
                    ft.Container(height=4),
                    ft.Text("Сообщений пока нет", size=15, color="white", weight=ft.FontWeight.BOLD),
                    ft.Text("Напиши первым — всё шифруется на устройствах", size=12, color="white70",
                            text_align=ft.TextAlign.CENTER),
                ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, tight=True, spacing=4),
                bgcolor=ft.Colors.with_opacity(0.35, "black"), border_radius=18, padding=20,
                margin=ft.margin.only(top=60, left=40, right=40)))

        def jump_latest(e=None):
            if chat_view.get("list") is not chat_list:
                return
            chat_view["at_bottom"] = True
            stage_chat_scroll(chat_list)
            jump_button.visible = False
            safe_update()
            page.run_thread(mark_chat_read, peer_nick)

        jump_button = ft.TextButton("К последним сообщениям ↓", visible=False, on_click=jump_latest)
        chat_view["jump"] = jump_button

        def on_chat_scroll(e):
            if chat_view.get("list") is not chat_list or state.get("active_peer") != peer_nick:
                return
            bottom = scroll_is_at_bottom(e.pixels, e.max_scroll_extent)
            changed = bottom != chat_view.get("at_bottom", True)
            chat_view["at_bottom"] = bottom
            jump_button.visible = not bottom
            if changed:
                safe_update()
                if bottom:
                    page.run_thread(mark_chat_read, peer_nick)

        chat_list.on_scroll = on_chat_scroll
        draft_count = ft.Text(size=10, color=T["muted"])
        msg_input = ft.TextField(
            value=tools_state().get("drafts", {}).get(peer_nick, ""), max_length=10000,
            hint_text="Сообщение" if prefs.get("enter_sends", True) else "Сообщение (Ctrl+Enter — отправить)",
            expand=True, multiline=True, min_lines=1, max_lines=6, shift_enter=bool(prefs.get("enter_sends", True)),
            border=ft.InputBorder.NONE, text_size=fs, color=T["text"], cursor_color=T["accent"],
            hint_style=ft.TextStyle(color=T["faint"]),
            content_padding=ft.padding.symmetric(horizontal=4, vertical=12))

        chat_view["input"] = msg_input
        chat_view["draft_counter"] = draft_count
        draft_count.value = f"{len(msg_input.value or '')} / 10000"
        # ---- режим ответа / правки (полоска над полем ввода)
        mode_title = ft.Text("", size=13, weight=ft.FontWeight.BOLD, color=T["accent"], max_lines=1)
        mode_text = ft.Text("", size=12, color=T["muted"], max_lines=1, overflow=ft.TextOverflow.ELLIPSIS)
        mode_icon = ft.Icon(ft.Icons.REPLY_ROUNDED, color=T["accent"], size=22)
        mode_bar = ft.Container(visible=False, padding=ft.padding.only(left=10, right=2, top=2, bottom=2))

        def set_mode(kind, m=None):
            chat_view["mode"], chat_view["mode_msg"] = (kind, m) if m else (None, None)
            mode_bar.visible = bool(m)
            if m and kind == "reply":
                mode_icon.name = ft.Icons.REPLY_ROUNDED
                mode_title.value = f"Ответ {display_name(m['sender'])}"
                mode_text.value = msg_preview(m)[:100]
            elif m and kind == "edit":
                mode_icon.name = ft.Icons.EDIT_OUTLINED
                mode_title.value = "Редактирование"
                mode_text.value = (m.get("text") or "")[:100]
                msg_input.value = m.get("text") or ""
            else:
                mode_title.value = mode_text.value = ""
                if chat_view.get("was_edit"):
                    msg_input.value = ""
            chat_view["was_edit"] = kind == "edit" and bool(m)
            safe_update()
            try:
                msg_input.focus()
            except Exception:
                pass

        chat_view["set_mode"] = set_mode
        mode_bar.content = ft.Row([mode_icon, ft.Container(width=2, height=34, bgcolor=T["accent"]),
                                   ft.Column([mode_title, mode_text], spacing=0, expand=True, tight=True),
                                   icon_btn(ft.Icons.CLOSE_ROUNDED, lambda e: set_mode(None), "Отмена")],
                                  spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER)

        def send_click(e):
            text = (msg_input.value or "").strip()
            if not text:
                return
            if chat_view.get("mode") == "edit":
                m = store.get_message(chat_view["mode_msg"]["id"])
                if m and text != m.get("text"):
                    store.edit_message(m["id"], text)
                    rebuild_bubble(m["id"])
                    send_control(peer_nick, "edit", {"ref": m["id"], "text": text})
                set_mode(None)
                msg_input.value = ""
                safe_update()
                return
            if send_outgoing(peer_nick, "text", text=text, meta=take_reply_meta()):
                msg_input.value = ""
                stash_native_draft()
                draft_count.value = "0 / 10000"
                set_mode(None)
                safe_update()
                try:
                    msg_input.focus()
                except Exception:
                    pass

        def on_typing(e):
            draft_count.value = f"{len(msg_input.value or '')} / 10000"
            stash_native_draft()
            safe_update()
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
                if send_outgoing(peer_nick, "gif", filename=safe_filename(name), data=data, meta=take_reply_meta()):
                    emoji_panel.visible = False
                    set_mode(None)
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

        if grp:
            menu_items = [ft.PopupMenuItem(text="О группе", icon=ft.Icons.GROUPS_OUTLINED,
                                           on_click=lambda e: open_profile(peer_nick))]
        else:
            menu_items = [ft.PopupMenuItem(text="Профиль", icon=ft.Icons.PERSON_OUTLINE,
                                           on_click=lambda e: open_profile(peer_nick)),
                          ft.PopupMenuItem(text="Проверить ключи", icon=ft.Icons.LOCK_OUTLINE,
                                           on_click=lambda e: show_fingerprints(peer_nick))]
        menu = ft.PopupMenuButton(
            icon=ft.Icons.MORE_VERT, icon_color=T["muted"], tooltip="Ещё",
            items=menu_items + [
                ft.PopupMenuItem(text="Медиа и файлы", icon=ft.Icons.PERM_MEDIA_OUTLINED, on_click=lambda e: media_library(peer_nick)),
                ft.PopupMenuItem(text="Закреплённые", icon=ft.Icons.PUSH_PIN_OUTLINED, on_click=lambda e: show_pins(peer_nick)),
                ft.PopupMenuItem(text="Заметка и папка", icon=ft.Icons.EDIT_NOTE, on_click=lambda e: edit_chat_note(peer_nick)),
                ft.PopupMenuItem(text="Включить уведомления" if tools_options(peer_nick).get("muted") else "Без уведомлений",
                    icon=ft.Icons.NOTIFICATIONS_NONE, on_click=lambda e: toggle_chat_mute(peer_nick)),
                *([ft.PopupMenuItem(text="Создать опрос", icon=ft.Icons.POLL_OUTLINED, on_click=lambda e: create_poll(peer_nick))] if grp and can_send else []),
                *([ft.PopupMenuItem(text="Отложить сообщение", icon=ft.Icons.SCHEDULE, on_click=lambda e: schedule_message(peer_nick))] if can_send else []),
                ft.PopupMenuItem(),
                ft.PopupMenuItem(text="Очистить историю", icon=ft.Icons.CLEANING_SERVICES_OUTLINED,
                                 on_click=lambda e: ask_clear_history(peer_nick)),
                ft.PopupMenuItem(text="Покинуть группу" if grp else "Удалить чат", icon=ft.Icons.DELETE_OUTLINE,
                                 on_click=lambda e: ask_delete_chat(peer_nick)),
            ])

        header = top_bar([
            icon_btn(ft.Icons.CLOSE_ROUNDED if is_wide() else ft.Icons.ARROW_BACK, lambda e: render_chats_list(),
                     "Закрыть чат (Esc)" if is_wide() else "Назад (Esc)", color=T["text"]),
            ft.Container(
                content=ft.Row([avatar_box, ft.Column([name_lbl, status_lbl], spacing=0, expand=True,
                                                      alignment=ft.MainAxisAlignment.CENTER)], spacing=10),
                expand=True, on_click=lambda e: open_profile(peer_nick), border_radius=12, ink=True,
                padding=ft.padding.symmetric(horizontal=4, vertical=2)),
            icon_btn(ft.Icons.LOCK, lambda e: show_fingerprints(peer_nick), "Отпечаток ключа",
                     color=T["danger"] if peer_nick in state["key_alerts"] else T["online"], size=20)
            if not grp else ft.Container(),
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

        # ---- голосовое: запись
        rec_lbl = ft.Text("0:00", size=15, color=T["text"], weight=ft.FontWeight.W_500)
        rec_dot = ft.Container(width=12, height=12, border_radius=6, bgcolor=T["danger"])
        rec_state = {"on": False, "t0": 0.0, "path": None}

        def rec_ticker():
            while rec_state["on"]:
                el = time.time() - rec_state["t0"]
                rec_lbl.value = f"{fmt_duration(el)} / {fmt_duration(VOICE_MAX_SEC)}"
                rec_dot.opacity = 1.0 if int(el * 2) % 2 == 0 else 0.3
                safe_update()
                if el >= VOICE_MAX_SEC:
                    finish_rec(True)
                    break
                time.sleep(0.5)

        def start_rec(e):
            def work():
                ctrl = get_recorder()
                if ctrl is None:
                    show_notify("Запись голоса на этом устройстве недоступна", error=True)
                    return
                try:
                    if not request_android_permission("MICROPHONE") or not ctrl.has_permission():
                        show_notify("Нет доступа к микрофону — разреши его в настройках системы", error=True)
                        return
                    path = abs_path(f"{CACHE_REL}/rec_{uuid.uuid4().hex[:10]}.m4a")
                    if not ctrl.start_recording(path):
                        raise RuntimeError("recorder did not start")
                except Exception:
                    traceback.print_exc()
                    show_notify("Не удалось начать запись. Проверь микрофон.", error=True)
                    return
                rec_state.update(on=True, t0=time.time(), path=path)
                input_row.visible, rec_row.visible = False, True
                safe_update()
                threading.Thread(target=rec_ticker, daemon=True).start()
            page.run_thread(work)

        def finish_rec(send):
            if not rec_state["on"]:
                return
            rec_state["on"] = False
            dur = time.time() - rec_state["t0"]
            input_row.visible, rec_row.visible = True, False
            safe_update()

            def work():
                out = None
                try:
                    out = recorder["ctrl"].stop_recording()
                except Exception:
                    traceback.print_exc()
                path = out if out and not str(out).startswith("blob:") and os.path.exists(out) else rec_state["path"]
                try:
                    data = open(path, "rb").read() if send and dur >= 0.8 and os.path.exists(path) else b""
                except Exception:
                    data = b""
                try:
                    os.remove(path)
                except Exception:
                    pass
                if not send:
                    return
                if not data:
                    show_notify("Слишком короткое голосовое", error=True)
                    return
                if len(data) > MAX_FILE_BYTES:
                    show_notify("Голосовое слишком большое", error=True)
                    return
                meta = take_reply_meta()
                meta["dur"] = int(round(dur))
                if send_outgoing(peer_nick, "voice", filename="voice.m4a", data=data, meta=meta):
                    set_mode(None)
            page.run_thread(work)

        rec_row = ft.Row([
            icon_btn(ft.Icons.DELETE_OUTLINE, lambda e: finish_rec(False), "Отменить", color=T["danger"]),
            rec_dot, rec_lbl, ft.Text("идёт запись…", size=13, color=T["muted"], expand=True),
            ft.Container(content=ft.Icon(ft.Icons.SEND_ROUNDED, color="white", size=22), width=48, height=48,
                         border_radius=24, bgcolor=T["accent"], alignment=ft.alignment.center,
                         on_click=lambda e: finish_rec(True), tooltip="Отправить голосовое", ink=True),
        ], spacing=8, visible=False, vertical_alignment=ft.CrossAxisAlignment.CENTER)
        voice_ok = not page.web and recorder_available()
        input_row = ft.Row([
            ft.Container(
                content=ft.Row([
                    icon_btn(ft.Icons.EMOJI_EMOTIONS_OUTLINED, toggle_panel, "Эмодзи и GIF"),
                    msg_input,
                    attach,
                    icon_btn(ft.Icons.VIDEOCAM_OUTLINED, lambda e: record_circle(peer_nick), "Записать кружочек"),
                    icon_btn(ft.Icons.MIC_NONE_ROUNDED, start_rec, f"Голосовое (до {VOICE_MAX_SEC // 60} мин)")
                    if voice_ok else ft.Container(),
                ], spacing=0, vertical_alignment=ft.CrossAxisAlignment.END),
                bgcolor=T["input"], border_radius=26, expand=True, padding=ft.padding.symmetric(horizontal=2)),
            ft.Container(content=ft.Icon(ft.Icons.SEND_ROUNDED, color="white", size=22), width=48, height=48,
                         border_radius=24, bgcolor=T["accent"], alignment=ft.alignment.center,
                         on_click=send_click, tooltip="Отправить (Enter). Новая строка — Shift+Enter",
                         ink=True),
        ], spacing=8, vertical_alignment=ft.CrossAxisAlignment.END)
        if can_send:
            composer_body = [jump_button, emoji_panel, mode_bar, input_row, rec_row]
        else:
            composer_body = [jump_button, ft.Container(content=ft.Text("Ты больше не участник этой группы", color=T["muted"],
                                                          text_align=ft.TextAlign.CENTER), padding=12,
                                          alignment=ft.alignment.center)]
        composer = ft.Container(
            content=ft.Column(composer_body, spacing=8, tight=True),
            bgcolor=T["panel"], padding=ft.padding.only(left=8, right=8, top=8, bottom=14 if is_mobile else 8),
        )

        parts = [header]
        if peer_nick in state["key_alerts"]:
            parts.append(ft.Container(
                content=ft.Row([ft.Icon(ft.Icons.WARNING_AMBER_ROUNDED, color="white", size=18),
                                ft.Text("Ключ собеседника изменился — нажми 🔒 и сверь отпечаток", size=12,
                                        color="white", expand=True)], spacing=8),
                bgcolor="#B71C1C", padding=ft.padding.symmetric(horizontal=12, vertical=8)))
        drag = {"edge": False}
        def drag_start(e):drag["edge"] = getattr(e, "local_x", 999) < 28
        def drag_end(e):
            if is_mobile and drag["edge"] and getattr(e, "primary_velocity", 0) > 650:
                back_inside()
        area = ft.GestureDetector(content=chat_list, expand=True, on_horizontal_drag_start=drag_start,
                                  on_horizontal_drag_end=drag_end) if is_mobile else chat_list
        parts += [wallpaper_wrap(area), composer]
        chat_col = ft.Column(parts, spacing=0, expand=True)
        clear_notes(peer_nick)
        layout["wide"] = is_wide()
        if layout["wide"] and pane_mounted():
            swap_right(chat_col)
        elif layout["wide"]:
            show_screen(two_pane(build_chats_pane(), chat_col))
        else:
            layout["left"] = None
            show_screen(chat_col)
        refresh_chat_status()
        page.run_thread(mark_chat_read, peer_nick)

    def do_clear_history(peer):
        for rel in store.peer_files(peer):
            cache_remove(rel)
        store.clear_history(peer)

    def do_delete_chat(peer):
        if is_group(peer):
            group_leave(peer)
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
        if is_group(peer):
            g = group_of(peer)
            member = bool(g and me() in g["members"])
            confirm("Покинуть группу?" if member else "Удалить группу?",
                    (f"Ты выйдешь из «{display_name(peer)}», а история удалится с этого устройства." if member
                     else "История группы удалится с этого устройства."), go,
                    yes_text="Покинуть" if member else "Удалить")
            return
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
        if is_group(nick):
            back = ("chat", state["active_peer"]) if state["screen"] == "chat" and state["active_peer"] else ("chats", None)
            state["profile_back"] = back
            render_group_info(nick)
            return
        if nick != me() and not store.get_contact(nick):
            show_notify("Профиль недоступен", error=True)
            return
        back = ("chat", state["active_peer"]) if state["screen"] == "chat" and state["active_peer"] else ("chats", None)
        if state["screen"] in ("profile", "group"):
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
        begin_screen()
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
        show_screen(ft.Container(content=body, expand=True, bgcolor=T["bg"]))

    # ------------------------------------------------------------ реестр / профиль

    def build_registry_profile():
        u, ident = state["user"], state["identity"]
        p = {"v": 3, "username": u["username"], "name": u["name"], "auth": u["auth"],
             "enc_pub": ident["enc_pub"], "sign_pub": ident["sign_pub"], "key_blob": u["key_blob"],
             "privacy": {"hide_search": bool(u.get("hide_search"))}, "ts": u.get("profile_ts") or int(time.time()),
             "profile_rev": u.get("profile_rev") or 0}
        if u.get("personal"):
            p["personal"] = u["personal"]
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
        state["user"]["profile_ts"] = int(time.time())
        state["user"]["profile_rev"] = max(int(time.time() * 1000), int(profile_clock(state["user"])) + 1)
        save_user()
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
        if state["user"].get("personal"):
            try:receive_personal(state["user"]["personal"])
            except Exception:traceback.print_exc()
        personal_changed()
        start_mqtt()
        render_chats_list()
        if blocked_reason():
            apply_admin_effects()  # бан / техработы / старая версия — по последней известной конфигурации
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
        keep = {k: store.kv_get(k) for k in ("appearance", "giphy_key", "device_id", "prefs",
                "android_permission_prompted_notification", "android_permission_prompted_microphone",
                "android_permission_prompted_camera")}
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
        state.update({"user": None, "identity": None, "auth_mode": "login", "deleting": False})
        state["peer_online"].clear()
        state["key_alerts"].clear()
        render_auth_screen()

    def render_terms_gate():
        state["screen"] = "terms"
        state["active_peer"] = None
        chat_view["list"] = None
        ui["net_dot"] = ui["net_label"] = None
        begin_screen()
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

        show_screen(ft.Container(
            content=ft.Column([
                app_logo(72),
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
        begin_screen()
        page.floating_action_button = None

        builders = {None: settings_main, "profile": settings_profile, "notifications": settings_notifications,
                    "privacy": settings_privacy, "chats": settings_chats, "gif": settings_gif,
                    "data": settings_data, "network": settings_network, "security": settings_security,
                    "about": settings_about}
        controls = builders[sub]()
        body = ft.Column(controls, spacing=18, horizontal_alignment=ft.CrossAxisAlignment.STRETCH)
        back = render_chats_list if sub is None else (lambda: render_settings_screen())
        show_screen(ft.Column([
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
                ft.Container(content=make_avatar_widget(u["username"], u.get("avatar_path"), radius=34),
                             on_click=lambda e: open_profile(u["username"]), border_radius=36,
                             tooltip="Мой профиль"),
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
            ft.TextButton("Дополнительные настройки чатов", on_click=lambda e: open_tools()),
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
    def refresh_own_profile(e=None):
        def work():
            result = fetch_profiles([me()])
            profile = result.get(me()) if isinstance(result, dict) else None
            if not profile or not apply_own_profile(profile):
                show_notify("Не удалось получить проверенный профиль", error=True)
            else:
                rerender_settings("profile")
                show_notify("Профиль обновлён с другого устройства")
        page.run_thread(work)

    def settings_profile():
        u = state["user"]
        opened_fields = (u.get("name"), u.get("bio"), u.get("avatar_path"))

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
            if (u.get("name"), u.get("bio"), u.get("avatar_path")) != opened_fields:
                show_notify("Профиль изменён на другом устройстве. Открой настройки заново.", error=True)
                return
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
                nonlocal opened_fields
                ok = publish_profile()
                opened_fields = (u.get("name"), u.get("bio"), u.get("avatar_path"))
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
            ft.TextButton("Обновить профиль с другого устройства", on_click=refresh_own_profile),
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
    def test_notification(e=None):
        if notifier is None:
            show_notify("В браузере системные уведомления недоступны", error=True)
            return
        ask_notification_permission(force=True, after=lambda: notifier.show("__test__", "CatChat", "Так выглядит уведомление о новом сообщении",
                      themed_logo_file(128, T.get("accent") if appearance.get("logo_tint") else None, False)))

    def notification_diagnostics(e=None):
        def settings(e):
            if perm.get("ctrl"):
                perm["ctrl"].open_app_settings()
            else:
                ask_notification_permission(force=True)
        text = "Уведомления доступны только пока процесс CatChat жив. После принудительной остановки Android доставки без push-службы нет. Отключи ограничение батареи для CatChat в системных настройках, если ОС останавливает его в фоне."
        if notifier:
            text += "\nПоследняя ошибка: " + (notifier.last_error or "не зафиксирована")
            text += "\nПоследняя отправка: " + (datetime.fromtimestamp(notifier.last_sent).strftime("%H:%M:%S") if notifier.last_sent else "ещё нет")
        open_dialog(ft.AlertDialog(title=ft.Text("Диагностика уведомлений"), content=ft.Text(text, selectable=True, width=340),
            actions=[ft.TextButton("Разрешения ОС", on_click=settings), ft.TextButton("Закрыть", on_click=lambda e: close_dialog())]))

    def settings_notifications():
        def toggle(key):
            def h(val):
                set_pref(key, bool(val))
                rerender_settings("notifications")
            return h

        rows = [
            switch_row(ft.Icons.NOTIFICATIONS_ACTIVE_OUTLINED, "Уведомления о сообщениях",
                       "Системные уведомления, когда CatChat свёрнут", prefs.get("notify", True), toggle("notify"),
                       "#E05A9C"),
        ]
        if prefs.get("notify", True):
            rows.append(switch_row(ft.Icons.SHORT_TEXT, "Показывать текст", "Иначе — только «новое сообщение»",
                                   prefs.get("notify_preview", True), toggle("notify_preview"), "#F08A24"))
            rows.append(switch_row(ft.Icons.APP_SHORTCUT_OUTLINED, "Когда приложение открыто",
                                   "Уведомлять о сообщениях из других чатов", prefs.get("notify_in_app", False),
                                   toggle("notify_in_app"), "#8E6CEF"))
        rows.append(switch_row(ft.Icons.TAB_OUTLINED, "Счётчик в заголовке окна", "(3) CatChat — сколько непрочитанных",
                               prefs.get("title_badge", True), toggle("title_badge"), "#3E8EDE"))
        return [
            ft.TextButton("Диагностика и разрешения уведомлений", on_click=notification_diagnostics),
            section("Сообщения", rows),
            section("", [nav_row(ft.Icons.PLAY_CIRCLE_OUTLINE, "Проверить уведомление", None, test_notification,
                                 "#2FB67C")]),
            note("Уведомления приходят, пока CatChat запущен — открыт или свёрнут. Если приложение полностью "
                 "закрыто (смахнуто из недавних или выгружено системой), сообщения дождутся следующего входа. "
                 "На Android разреши CatChat уведомления и отключи для него экономию батареи."),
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
                switch_row(ft.Icons.EMOJI_EMOTIONS_OUTLINED, "Анимированные смайлики",
                           "Две короткие пульсации вместо постоянного движения",
                           prefs.get("animated_emoji", True), toggle_pref("animated_emoji"), "#FFB300"),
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
            section("Резервная копия", [
                nav_row(ft.Icons.BACKUP_OUTLINED, "Создать резервную копию",
                        "Сообщения, вложения, контакты и группы — в один зашифрованный файл",
                        lambda e: open_backup_export(), "#2FB67C"),
                nav_row(ft.Icons.RESTORE_ROUNDED, "Восстановить из копии",
                        "Файл .ccbak — объединится с текущей перепиской", lambda e: open_backup_import(), "#3E8EDE"),
            ], footer="История хранится только на устройствах. Копия защищена паролем (scrypt + AES-256-GCM) — без "
                      "него её не прочитать. Перенеси файл на новое устройство и восстанови после входа."),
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
            *([section("Рекомендация", [
                nav_row(ft.Icons.SHIELD_OUTLINED, "Усилить защиту пароля",
                        "Аккаунт создан в старой версии: ключи защищены слабее. Смени пароль (можно на тот же) — "
                        "будет использоваться scrypt", lambda e: open_change_password(), "#E53935"),
            ])] if needs_kdf_upgrade(state["user"].get("auth")) else []),
            section("Аккаунт", [
                nav_row(ft.Icons.KEY_OUTLINED, "Сменить пароль", "Старый пароль перестанет подходить",
                        lambda e: open_change_password(), "#F08A24"),
                nav_row(ft.Icons.PERSON_REMOVE_OUTLINED, "Удалить аккаунт", "Профиль исчезнет с сервера, @user "
                        "освободится", lambda e: open_delete_account(), T["danger"]),
            ]),
        ]

    # ---------------- о приложении
    dev_taps = {"n": 0, "t": 0.0}

    def version_tap(e):
        """Как в Android: 7 нажатий на версию → «Режим разработчика»."""
        now = time.time()
        dev_taps["n"] = dev_taps["n"] + 1 if now - dev_taps["t"] < 1.5 else 1
        dev_taps["t"] = now
        left = 7 - dev_taps["n"]
        if left <= 0:
            dev_taps["n"] = 0
            ask_admin_password(lambda: render_settings_screen("about"))
        elif left <= 3:
            show_notify(f"До режима разработчика: {left}")

    def settings_about():
        return [
            ft.Container(content=ft.Column([
                app_logo(80),
                ft.Text("CatChat", size=24, weight=ft.FontWeight.BOLD, color=T["text"]),
                ft.Container(content=ft.Text(f"Версия {APP_VERSION}", size=13, color=T["muted"]),
                             on_click=version_tap, padding=ft.padding.symmetric(horizontal=10, vertical=4),
                             border_radius=10),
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
    def backup_password_dialog(title, hint, on_ok, confirm_twice):
        p1 = text_field(label="Пароль копии", password=True, can_reveal_password=True, autofocus=True)
        p2 = text_field(label="Повтори пароль", password=True, can_reveal_password=True, visible=confirm_twice)
        err = ft.Text("", size=12, color=T["danger"])
        ring = ft.ProgressRing(width=18, height=18, stroke_width=2, visible=False)
        ok_btn = ft.ElevatedButton("Готово", bgcolor=T["accent"], color="white")

        def fail(text):
            err.value = text
            ring.visible = False
            ok_btn.disabled = False
            safe_update()

        def submit(e=None):
            pw = p1.value or ""
            if confirm_twice and len(pw) < MIN_PASSWORD:
                fail(f"Минимум {MIN_PASSWORD} символов")
                return
            if confirm_twice and pw != (p2.value or ""):
                fail("Пароли не совпадают")
                return
            err.value = ""
            ring.visible, ok_btn.disabled = True, True
            safe_update()
            page.run_thread(on_ok, pw, fail)

        ok_btn.on_click = submit
        (p2 if confirm_twice else p1).on_submit = submit
        open_dialog(ft.AlertDialog(
            title=ft.Text(title, weight=ft.FontWeight.BOLD),
            content=ft.Column([ft.Text(hint, size=12, color=T["muted"]), p1, p2, ft.Row([ring, err], spacing=8)],
                              tight=True, spacing=10, width=320),
            actions=[ft.TextButton("Отмена", on_click=lambda e: close_dialog()), ok_btn]))

    def open_backup_export():
        def go(pw, fail):
            try:
                blob = make_backup(pw, me())
                target = downloads_dir()
                os.makedirs(target, exist_ok=True)
                dst = unique_path(target, f"CatChat-{me()}-{datetime.now().strftime('%Y-%m-%d')}.ccbak")
                with open(dst, "wb") as f:
                    f.write(blob)
            except Exception:
                traceback.print_exc()
                fail("Не удалось создать копию")
                return
            close_dialog()
            show_notify(f"Копия сохранена ({fmt_size(len(blob))}): {dst}")
        backup_password_dialog("Резервная копия", "Придумай пароль для файла копии (можно тот же, что от аккаунта). "
                               "Без него копию не восстановить.", go, True)

    def open_backup_import():
        def picked(path, name):
            try:
                with open(path, "rb") as f:
                    blob = f.read(BACKUP_MAX_BYTES + 1)
                if len(blob) > BACKUP_MAX_BYTES:
                    show_notify("Копия слишком большая (до 50 МБ)", error=True)
                    return
            except Exception:
                show_notify("Не удалось прочитать файл", error=True)
                return
            if not blob.startswith(BACKUP_MAGIC):
                show_notify("Это не резервная копия CatChat (.ccbak)", error=True)
                return

            def go(pw, fail):
                try:
                    data, files = read_backup(blob, pw)
                except InvalidTag:
                    fail("Неверный пароль копии")
                    return
                except Exception:
                    traceback.print_exc()
                    fail("Файл копии повреждён")
                    return
                if data.get("owner") != me():
                    fail(f"Это копия другого аккаунта (@{data.get('owner')})")
                    return
                try:
                    added = restore_backup(data, files, owner=me())
                except (ValueError, OSError, sqlite3.Error) as exc:
                    fail(str(exc) if isinstance(exc, ValueError) else "Не удалось сохранить копию. Проверь свободное место.")
                    return
                close_dialog()
                show_notify(f"Восстановлено сообщений: {added}")
                rerender_settings("data")
            backup_password_dialog("Восстановление", f"Файл: {name}. Введи пароль, который задавал при создании копии.",
                                   go, False)
        pick_file(picked, "any")

    def open_change_password():
        cur = text_field(label="Текущий пароль", password=True, can_reveal_password=True, autofocus=True)
        new1 = text_field(label=f"Новый пароль (минимум {MIN_PASSWORD} символов)", password=True,
                          can_reveal_password=True)
        meter = strength_meter(new1)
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
            if len((new1.value or "").strip()) < MIN_PASSWORD:
                fail(f"Новый пароль должен быть минимум {MIN_PASSWORD} символов")
                return
            if password_strength(new1.value)[0] < 2:
                fail("Пароль слишком простой — добавь цифры, заглавные буквы или знаки")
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
                cur, new1, meter, new2, ft.Row([ring, err], spacing=8)], tight=True, spacing=10, width=320),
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
            state["deleting"] = True  # не «самовосстанавливать» профиль, который мы сами стираем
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
        begin_screen()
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

        def toggle_logo_tint(val):
            appearance["logo_tint"] = bool(val)
            save_appearance()
            render_appearance_screen()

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
            section("Логотип", [
                ft.Container(content=ft.Row([app_logo(44), ft.Text("Так логотип выглядит в приложении", size=13,
                                                                     color=T["muted"], expand=True)], spacing=12),
                             padding=ft.padding.only(left=14, right=14, top=10, bottom=4)),
                switch_row(ft.Icons.COLOR_LENS_OUTLINED, "Логотип в цвет темы",
                           "Выкл — оригинальные цвета icon.png", bool(appearance.get("logo_tint")),
                           toggle_logo_tint, color="#8E6CEF"),
            ]),
            ft.Row([ft.TextButton("Сбросить оформление", icon=ft.Icons.RESTART_ALT, on_click=reset)],
                   alignment=ft.MainAxisAlignment.CENTER),
            ft.Container(height=10),
        ], spacing=18, horizontal_alignment=ft.CrossAxisAlignment.STRETCH)

        show_screen(ft.Column([
            screen_header("Оформление", render_settings_screen),
            ft.Container(content=ft.Column([centered(body)], scroll=ft.ScrollMode.AUTO, expand=True),
                         expand=True, bgcolor=T["bg"], padding=ft.padding.symmetric(horizontal=12, vertical=14)),
        ], spacing=0, expand=True))

    # ------------------------------------------------------------ группы: экраны

    def member_picker(exclude=()):
        """Чекбоксы с контактами + поле «добавить по @user». Возвращает (виджет, функция → список ников)."""
        picked = {}
        col = ft.Column(spacing=0, scroll=ft.ScrollMode.AUTO)
        box = ft.Container(content=col, padding=0)
        empty = ft.Text("Контактов пока нет — добавь людей по @user ниже", size=12, color=T["muted"])

        def resize():
            box.height = min(240, max(46, 46 * len(picked)))
            box.visible, empty.visible = bool(picked), not picked

        def add_row(nick, checked=False):
            if nick in picked or nick in exclude or nick == me():
                return
            cb = ft.Checkbox(value=checked, active_color=T["accent"])
            picked[nick] = cb
            col.controls.append(ft.Row([cb, make_avatar_widget(nick, avatar_path_of(nick), radius=16),
                                        ft.Column([ft.Text(display_name(nick), color=T["text"], size=14, max_lines=1),
                                                   ft.Text("@" + nick, color=T["muted"], size=11)],
                                                  spacing=0, tight=True, expand=True)], spacing=8))

        for c in sorted(store.contacts(), key=lambda c: display_name(c["nick"]).lower()):
            add_row(c["nick"])
        nick_field = text_field(label="Добавить по @user", prefix_text="@", height=48, text_size=14,
                                content_padding=ft.padding.symmetric(horizontal=12, vertical=8), expand=True)
        status = ft.Text("", size=12, color=T["danger"])

        def add_by_nick(e):
            target = (nick_field.value or "").strip().lstrip("@").lower()
            if not valid_nick(target) or target == me():
                status.value = "Неверный @user"
                safe_update()
                return
            status.value, status.color = "Ищем…", T["link"]
            safe_update()

            def work():
                c = get_peer_keys(target)
                if not isinstance(c, dict):
                    status.value, status.color = ("Нет связи с сервером" if c == "ERROR"
                                                  else f"@{target} не найден"), T["danger"]
                elif target in exclude:
                    status.value, status.color = "Уже в группе", T["danger"]
                else:
                    if target in picked:
                        picked[target].value = True
                    else:
                        add_row(target, True)
                        resize()
                    status.value, status.color = f"Добавлен @{target}", T["online"]
                    nick_field.value = ""
                safe_update()
            page.run_thread(work)

        nick_field.on_submit = add_by_nick
        resize()
        widget = ft.Column([
            box, empty,
            ft.Row([nick_field, icon_btn(ft.Icons.PERSON_ADD_ALT_1, add_by_nick, "Добавить", color=T["accent"])],
                   spacing=4),
            status,
        ], tight=True, spacing=6)
        return widget, lambda: [n for n, cb in picked.items() if cb.value]

    def open_create_group(e=None):
        close_dialog()
        name_field = text_field(label="Название группы", max_length=GROUP_NAME_MAX, autofocus=True)
        picker, get_members = member_picker()
        err = ft.Text("", size=12, color=T["danger"])

        def create(e):
            name = (name_field.value or "").strip()
            members = get_members()
            if not name:
                err.value = "Введи название"
            elif not members:
                err.value = "Выбери хотя бы одного участника"
            elif len(members) + 1 > GROUP_MAX:
                err.value = f"Максимум {GROUP_MAX} участников"
            else:
                close_dialog()
                peer = create_group(name, members)
                render_chat_room(peer)
                return
            safe_update()

        open_dialog(ft.AlertDialog(
            title=ft.Text("Новая группа", weight=ft.FontWeight.BOLD),
            content=ft.Column([name_field, ft.Text("Участники", size=13, color=T["muted"]), picker, err],
                              tight=True, width=340, spacing=8, scroll=ft.ScrollMode.AUTO),
            actions=[ft.TextButton("Отмена", on_click=lambda e: close_dialog()),
                     ft.ElevatedButton("Создать", bgcolor=T["accent"], color="white", on_click=create)]))

    def open_group_add(peer):
        g = group_of(peer)
        if not g:
            return
        picker, get_members = member_picker(exclude=set(g["members"]))

        def add(e):
            members = get_members()
            if members:
                if len(g["members"]) + len(members) > GROUP_MAX:
                    show_notify(f"Максимум {GROUP_MAX} участников", error=True)
                    return
                group_update(peer, add=members)
            close_dialog()
            render_group_info(peer)

        open_dialog(ft.AlertDialog(
            title=ft.Text("Добавить участников", weight=ft.FontWeight.BOLD),
            content=ft.Column([picker], tight=True, width=340, scroll=ft.ScrollMode.AUTO),
            actions=[ft.TextButton("Отмена", on_click=lambda e: close_dialog()),
                     ft.ElevatedButton("Добавить", bgcolor=T["accent"], color="white", on_click=add)]))

    def open_group_rename(peer):
        g = group_of(peer)
        field = text_field(label="Название", value=g["name"] if g else "", max_length=GROUP_NAME_MAX, autofocus=True)

        def save(e):
            name = (field.value or "").strip()
            close_dialog()
            if name and g and name != g["name"]:
                group_update(peer, name=name)
            render_group_info(peer)

        field.on_submit = save
        open_dialog(ft.AlertDialog(
            title=ft.Text("Название группы", weight=ft.FontWeight.BOLD), content=ft.Container(field, width=320),
            actions=[ft.TextButton("Отмена", on_click=lambda e: close_dialog()),
                     ft.ElevatedButton("Сохранить", bgcolor=T["accent"], color="white", on_click=save)]))

    @locked
    def render_group_info(peer):
        close_layer(update=False)
        g = group_of(peer)
        if not g:
            render_chats_list()
            return
        state["screen"] = "group"
        state["profile_nick"] = peer
        begin_screen()
        page.floating_action_button = None
        owner = g["owner"] == me()
        member = me() in g["members"]

        def member_row(nick):
            tags = []
            if nick == g["owner"]:
                tags.append(ft.Container(content=ft.Text("владелец", size=11, color=T["accent"]),
                                         border=ft.border.all(1, T["accent"]), border_radius=8,
                                         padding=ft.padding.symmetric(horizontal=6, vertical=1)))
            if owner and nick != me():
                tags.append(icon_btn(ft.Icons.PERSON_REMOVE_OUTLINED,
                                     lambda e, n=nick: confirm("Удалить из группы?",
                                                               f"{display_name(n)} больше не будет получать сообщения "
                                                               "этой группы.",
                                                               lambda: (group_update(peer, remove=[n]),
                                                                        render_group_info(peer)),
                                                               yes_text="Удалить"),
                                     "Удалить из группы", color=T["danger"], size=20))
            online = state["peer_online"].get(nick) if nick != me() else True
            return ft.Container(
                content=ft.Row([make_avatar_widget(nick, avatar_path_of(nick), radius=20, online=bool(online)),
                                ft.Column([ft.Text(display_name(nick) + (" (ты)" if nick == me() else ""),
                                                   color=T["text"], size=15, weight=ft.FontWeight.W_500),
                                           ft.Text("@" + nick, color=T["muted"], size=12)],
                                          spacing=0, expand=True, tight=True),
                                *tags], spacing=12),
                padding=ft.padding.symmetric(horizontal=12, vertical=8), border_radius=12, ink=True,
                on_click=(lambda e, n=nick: open_profile(n)) if nick != me() else None)

        members = sorted(g["members"], key=lambda n: (n != me(), n != g["owner"], display_name(n).lower()))
        actions = []
        if owner and member:
            actions += [nav_row(ft.Icons.PERSON_ADD_ALT_1, "Добавить участников", None,
                                lambda e: open_group_add(peer), T["accent"]),
                        nav_row(ft.Icons.EDIT_OUTLINED, "Изменить название", None,
                                lambda e: open_group_rename(peer), "#8E6CEF")]
        actions += [nav_row(ft.Icons.CHAT_OUTLINED, "Открыть чат", None, lambda e: render_chat_room(peer), "#2FB67C"),
                    nav_row(ft.Icons.CLEANING_SERVICES_OUTLINED, "Очистить историю", None,
                            lambda e: ask_clear_history(peer), "#607D8B"),
                    nav_row(ft.Icons.LOGOUT, "Покинуть группу" if member else "Удалить группу", None,
                            lambda e: ask_delete_chat(peer), T["danger"])]
        body = ft.Column([
            ft.Container(content=ft.Column([
                make_avatar_widget(peer, None, radius=48),
                ft.Text(g["name"], size=22, weight=ft.FontWeight.BOLD, color=T["text"], text_align=ft.TextAlign.CENTER),
                ft.Text(f"Группа · участников: {len(g['members'])}" if member else "Ты больше не участник",
                        size=13, color=T["muted"]),
                ft.Text("Каждое сообщение шифруется отдельно для каждого участника", size=11, color=T["faint"],
                        text_align=ft.TextAlign.CENTER),
            ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=6), padding=18, bgcolor=T["card"],
                border_radius=18),
            section("Действия", actions),
            section(f"Участники ({len(members)})", [member_row(n) for n in members]),
        ], spacing=14)
        show_screen(ft.Column([
            screen_header("О группе", profile_go_back),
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
            actions=[ft.TextButton("Новая группа", icon=ft.Icons.GROUP_ADD_OUTLINED, on_click=open_create_group),
                     ft.TextButton("Отмена", on_click=lambda e: close_dialog()), find_btn]))

    # ------------------------------------------------------------ список чатов

    @locked
    def render_chats_list():
        stash_native_draft()
        close_layer(update=False)
        state["screen"] = "chats"
        state["active_peer"] = None
        chat_view["list"] = None
        chat_view["status"] = None
        chat_view["set_mode"] = None
        stop_voice()
        begin_screen()
        layout["wide"] = is_wide()
        if layout["wide"] and pane_mounted():
            swap_right(chat_placeholder())
        elif layout["wide"]:
            show_screen(two_pane(build_chats_pane(), chat_placeholder()))
        else:
            layout["left"] = None
            show_screen(build_chats_pane())
        update_net_indicator()
        update_title()

    def chat_placeholder():
        return wallpaper_wrap(ft.Container(
            content=ft.Column([
                ft.Container(content=app_logo(96, shadow=True), opacity=0.92),
                ft.Container(content=ft.Text("Выбери, кому хочешь написать", size=13, color="white"),
                             bgcolor=ft.Colors.with_opacity(0.35, "black"), border_radius=14,
                             padding=ft.padding.symmetric(horizontal=14, vertical=6)),
            ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=14, tight=True),
            alignment=ft.alignment.center, expand=True))

    def build_chats_pane():
        """Колонка со списком чатов (шапка, поиск, истории, чаты). На ПК — левая часть окна."""
        wide = is_wide()
        compact = tools_state()["appearance"].get("density") == "compact" or (not is_mobile and tools_state()["appearance"].get("density") != "relaxed")  # ПК: плотные строки как в Telegram Desktop; телефон: чуть крупнее под палец
        # размеры строки списка: (радиус аватарки, имя, превью, отступ по вертикали, расстояние между строками)
        av_r, name_fs, prev_fs, pad_v, row_gap = (24, 15, 13, 6, 1) if compact else (25, 16, 14, 7, 0)
        net = str(state["net"])  # сразу рисуем реальное состояние, а не «красную точку» до первого события сети
        net_dot = ft.Container(width=8, height=8, border_radius=4, animate=ft.Animation(300, ft.AnimationCurve.EASE_OUT),
                               bgcolor={"online": T["online"], "connecting": "#FFA726"}.get(net, T["danger"]))
        net_label = ft.Text({"online": "в сети", "connecting": "подключение…"}.get(net, "нет соединения"),
                            size=12, color=T["muted"])
        ui["net_dot"], ui["net_label"] = net_dot, net_label

        contacts = {}

        def reload_contacts():
            for old_story in store.expired_stories():
                cache_remove(old_story.get("media_path"))
                store.delete_story(old_story["author"])
            contacts.clear()
            contacts.update({c["nick"]: c for c in store.contacts()})

        reload_contacts()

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
            ft.Container(width=6),
            app_logo(32),
            ft.Container(width=4),
            ft.Column([ft.Text("CatChat", size=20, weight=ft.FontWeight.BOLD, color=T["text"]),
                       ft.Row([net_dot, net_label], spacing=6, vertical_alignment=ft.CrossAxisAlignment.CENTER)],
                      spacing=0, expand=True),
            icon_btn(ft.Icons.SEARCH, toggle_search, "Поиск по чатам"),
            icon_btn(ft.Icons.PALETTE_OUTLINED, lambda e: render_appearance_screen(), "Оформление"),
            icon_btn(ft.Icons.SETTINGS_OUTLINED, lambda e: render_settings_screen(), "Настройки"),
        ])

        # ---- объявление администратора (плашка сверху, закрывается у каждого отдельно)
        ann_box = ft.Container(visible=False, padding=ft.padding.only(left=10, right=10, top=8, bottom=2),
                               bgcolor=T["panel"])

        def fill_announce():
            ann = admin_cfg.get("announce") or None
            if not ann or store.kv_get("announce_seen") == ann.get("id"):
                ann_box.visible = False
                return

            def dismiss(e, aid=ann.get("id")):
                store.kv_set("announce_seen", aid)
                ann_box.visible = False
                safe_update()
            ann_box.visible = True
            ann_box.content = ft.Container(
                content=ft.Row([
                    ft.Container(content=ft.Icon(ft.Icons.CAMPAIGN_ROUNDED, color="white", size=20), width=36,
                                 height=36, border_radius=12, bgcolor=T["accent"], alignment=ft.alignment.center),
                    ft.Column([
                        ft.Text(ann.get("title") or "Объявление CatChat", size=14, weight=ft.FontWeight.BOLD,
                                color=T["text"]),
                        ft.Text(ann.get("text") or "", size=13, color=T["text"], selectable=True,
                                visible=bool(ann.get("text"))),
                    ], spacing=2, expand=True, tight=True),
                    ft.IconButton(icon=ft.Icons.CLOSE_ROUNDED, icon_size=18, icon_color=T["muted"], tooltip="Скрыть",
                                  on_click=dismiss),
                ], spacing=10, vertical_alignment=ft.CrossAxisAlignment.START),
                bgcolor=ft.Colors.with_opacity(0.14, T["accent"]), border_radius=16,
                padding=ft.padding.only(left=10, top=10, bottom=10, right=2),
                border=ft.border.all(1, ft.Colors.with_opacity(0.3, T["accent"])))

        fill_announce()

        # ---- истории
        stories_row = ft.Row(scroll=ft.ScrollMode.AUTO, spacing=14)

        def fill_stories():
            stories_row.controls = []
            my_story = store.get_story(me_nick)
            add_story_items(my_story)

        def add_story_items(my_story):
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
        fill_stories()
        stories_bar = ft.Container(content=stories_row, bgcolor=T["panel"],
                                   padding=ft.padding.only(left=14, right=14, top=4, bottom=10))

        # ---- чаты
        chats_col = ft.ListView(expand=True, spacing=row_gap, padding=ft.padding.symmetric(horizontal=6, vertical=4))
        unread = {}
        items = []

        def reload_items():
            unread.clear()
            unread.update(store.unread_counts(me_nick))
            items.clear()
            for row in store.all("SELECT peer, created FROM chats"):
                last = store.last_message(row["peer"])
                items.append((last["ts"] if last else row["created"], row["peer"], last))
            items.sort(key=lambda x: x[0], reverse=True)

        reload_items()

        sel_bg = ft.Colors.with_opacity(0.22, T["accent"])

        def hover(e):
            if e.control.data == "sel":
                return
            e.control.bgcolor = T["hover"] if e.data == "true" else (
                ft.Colors.with_opacity(0.82, T["card"]) if appearance.get("wall_in_list") and
                appearance.get("wallpaper") != "none" else None)
            e.control.update()

        def chat_item(ts, peer, last):
            preview = "Чат создан — напиши первым" if last is None else msg_preview(last)
            if last and is_group(peer) and last["sender"] not in ("~", me_nick):
                preview = f"{display_name(last['sender'])}: {preview}"
            elif last and is_group(peer) and last["sender"] == me_nick:
                preview = f"Ты: {preview}"
            opt = tools_options(peer)
            n = max(unread.get(peer, 0), int(bool(opt.get("unread"))))
            meta_row = [ft.Text(fmt_list_time(ts) if last else "", size=12,
                                color=T["accent"] if n else T["muted"])]
            preview_row = []
            if last and last["sender"] == me_nick and not is_group(peer):
                icon_name, color = tick_style(last.get("status", ST_SENT))
                if color != "#4FC3F7" and color != T["accent"]:
                    color = T["muted"]
                preview_row.append(ft.Icon(icon_name, size=15, color=color))
            if typing_until.get(peer, 0) > time.time():
                preview, pcolor = "печатает…", T["link"]
            else:
                pcolor = T["muted"]
            preview_row.append(ft.Text(preview, size=prev_fs, color=pcolor, max_lines=1,
                                       overflow=ft.TextOverflow.ELLIPSIS, expand=True))
            if n:
                preview_row.append(ft.Container(content=ft.Text(str(n) if n < 100 else "99+", size=11, color="white",
                                                                weight=ft.FontWeight.BOLD),
                                                bgcolor=T["accent"], border_radius=11, alignment=ft.alignment.center,
                                                padding=ft.padding.symmetric(horizontal=7, vertical=2)))
            if peer in state["key_alerts"]:
                preview_row.append(ft.Icon(ft.Icons.WARNING_AMBER_ROUNDED, color=T["danger"], size=16))
            on_wall = appearance.get("wall_in_list") and appearance.get("wallpaper") != "none"
            selected = state["screen"] == "chat" and peer == state["active_peer"]
            item = ft.Container(
                content=ft.Row([
                    ft.Container(content=make_avatar_widget(peer, avatar_of(peer), radius=av_r,
                                                            online=None if is_group(peer) else
                                                            state["peer_online"].get(peer, False)),
                                 on_click=lambda e, p=peer: open_profile(p), border_radius=28,
                                 tooltip="Профиль"),
                    ft.Column([
                        ft.Row([ft.Text(("⌁ " if opt.get("pinned") else "") + ("☆ " if opt.get("favorite") else "") + display_name(peer), weight=ft.FontWeight.BOLD, size=name_fs,
                                        expand=True, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS, color=T["text"]),
                                *meta_row], spacing=6),
                        ft.Row(preview_row, spacing=4),
                    ], expand=True, spacing=2),
                ], spacing=10 if compact else 12),
                padding=ft.padding.symmetric(horizontal=8, vertical=pad_v),
                border_radius=12, data="sel" if selected else None,
                border=ft.border.only(left=ft.BorderSide(3, opt["color"])) if re.fullmatch(r"#[a-fA-F0-9]{6}", opt.get("color") or "") else None,
                bgcolor=sel_bg if selected else (ft.Colors.with_opacity(0.82, T["card"]) if on_wall else None),
                ink=is_mobile, animate=ft.Animation(150, ft.AnimationCurve.EASE_OUT),
                on_click=lambda e, p=peer: render_chat_room(p),
                on_long_press=lambda e, p=peer: edit_chat_note(p),
                on_hover=hover)
            return ft.GestureDetector(content=item, on_secondary_tap=lambda e, p=peer: edit_chat_note(p))

        def fill_list():
            flt = (state.get("chat_filter") or "").strip().lower()
            controls = []
            t = tools_state()
            ordered = ct.filter_chats([p for _, p, _ in items], t,
                {p: display_name(p) for _, p, _ in items}, unread, {p: ts for ts, p, _ in items},
                flt, t.get("mode", "all"), t.get("folder", ""), t.get("sort", "recent"))
            by_peer = {p: (ts, last) for ts, p, last in items}
            for peer in ordered:
                ts, last = by_peer[peer]
                controls.append(chat_item(ts, peer, last))
            if not items:
                controls.append(ft.Container(
                    content=ft.Column([
                        app_logo(88),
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

        def refresh_in_place():
            """Обновить список, не пересобирая экран: на телефоне это в разы дешевле, чем page.clean()+add."""
            reload_contacts()
            fill_announce()
            fill_stories()
            reload_items()
            fill_list()

        ui["chats_refresh"] = refresh_in_place

        col = ft.Column([header, ann_box, search_box, stories_bar, wallpaper_wrap(chats_col, for_list=True)],
                        spacing=0, expand=True)
        fab = 52 if wide else 58
        new_btn = ft.Container(content=ft.Icon(ft.Icons.EDIT_OUTLINED, color="white", size=22 if wide else 24),
                               width=fab, height=fab, border_radius=18, bgcolor=T["accent"],
                               alignment=ft.alignment.center, ink=True, tooltip="Новый чат",
                               on_click=open_search_dialog, right=16, bottom=16 if wide else 22,
                               shadow=ft.BoxShadow(blur_radius=10, color=ft.Colors.with_opacity(0.35, "black"),
                                                   offset=ft.Offset(0, 3)))
        return ft.Stack([col, new_btn], expand=True)

    # ------------------------------------------------------------ режим разработчика: конфигурация от админа
    def load_admin_cfg():
        cfg = store.kv_get("admin_cfg")
        return normalize_admin_cfg(cfg) if verify_admin_cfg(cfg) else dict(ADMIN_DEFAULT_CFG)

    admin_cfg: dict[str, Any] = load_admin_cfg()

    def accept_admin_cfg(cfg):
        """Принять подписанную конфигурацию, если она новее текущей. True — если что-то поменялось."""
        if not verify_admin_cfg(cfg) or cfg["rev"] <= admin_cfg.get("rev", 0):
            return False
        store.kv_set("admin_cfg", cfg)
        admin_cfg.clear()
        admin_cfg.update(normalize_admin_cfg(cfg))
        return True

    def is_banned(nick):
        return isinstance(nick, str) and nick in (admin_cfg.get("bans") or {})

    def blocked_reason():
        """(вид, заголовок, текст) — если пользоваться приложением сейчас нельзя."""
        u = state.get("user")
        if u and is_banned(u["username"]):
            why = (admin_cfg["bans"].get(u["username"]) or {}).get("reason") or "нарушение правил"
            return "ban", "Аккаунт заблокирован", f"Администратор CatChat заблокировал @{u['username']}.\nПричина: {why}"
        if admin_cfg.get("min_version") and version_tuple(APP_VERSION) < version_tuple(admin_cfg["min_version"]):
            return ("update", "Нужно обновить CatChat",
                    f"Эта версия ({APP_VERSION}) больше не поддерживается. Установи версию "
                    f"{admin_cfg['min_version']} или новее.")
        if admin_cfg.get("maintenance"):
            return ("maintenance", "Технические работы",
                    admin_cfg.get("maintenance_text") or "Мессенджер ненадолго недоступен. Скоро всё заработает!")
        return None

    def apply_admin_effects():
        """Вызывается при новой конфигурации: блок/разблок экрана, баннер объявления, метки «заблокирован»."""
        with render_lock:
            if not state.get("user") or state["screen"] in ("auth", "admin"):
                return
            r = blocked_reason()
            if r and state["screen"] != "blocked":
                render_blocked(*r)
            elif r and state["screen"] == "blocked" and state.get("blocked_kind") != r[0]:
                render_blocked(*r)
            elif not r and state["screen"] == "blocked":
                render_chats_list()
            elif not r:
                refresh_chats_list()
                refresh_chat_status()

    def handle_admin_payload(payload):
        if not payload:
            return
        try:
            cfg = json.loads(payload.decode("utf-8"))
        except Exception:
            return
        if accept_admin_cfg(cfg):
            apply_admin_effects()

    def render_blocked(kind, title, text):
        close_layer(update=False)
        state["screen"] = "blocked"
        state["blocked_kind"] = kind
        state["active_peer"] = None
        chat_view["list"] = None
        stop_voice()
        begin_screen()
        icon = {"ban": ft.Icons.BLOCK_ROUNDED, "update": ft.Icons.SYSTEM_UPDATE_ROUNDED}.get(
            kind, ft.Icons.CONSTRUCTION_ROUNDED)
        color = {"ban": T["danger"], "update": T["accent"]}.get(kind, "#F08A24")
        actions = []
        if kind == "update":
            actions.append(primary_button("Скачать обновление", lambda e: page.launch_url(RELEASES_URL),
                                          icon=ft.Icons.DOWNLOAD_ROUNDED, width=260))
        if kind == "ban":
            actions.append(primary_button("Выйти из аккаунта", lambda e: confirm(
                "Выйти из аккаунта?", "Данные на этом устройстве будут удалены.", logout_and_wipe, yes_text="Выйти"),
                icon=ft.Icons.LOGOUT, width=260, danger=True))
        if kind == "maintenance":
            actions.append(ft.Row([ft.ProgressRing(width=16, height=16, stroke_width=2, color=color),
                                   ft.Text("Экран откроется сам, когда работы закончатся", size=12,
                                           color=T["muted"])], tight=True, spacing=8))
        actions.append(ft.TextButton("Режим разработчика", on_click=lambda e: ask_admin_password(
            lambda: render_blocked(*(blocked_reason() or (kind, title, text)))),
            style=ft.ButtonStyle(color=T["faint"])))
        show_screen(ft.Container(
            content=ft.Column([
                app_logo(88, shadow=True),
                ft.Container(height=6),
                ft.Container(content=ft.Icon(icon, color="white", size=26), width=48, height=48, border_radius=24,
                             bgcolor=color, alignment=ft.alignment.center),
                ft.Text(title, size=22, weight=ft.FontWeight.BOLD, color=T["text"], text_align=ft.TextAlign.CENTER),
                ft.Text(text, size=14, color=T["muted"], text_align=ft.TextAlign.CENTER),
                ft.Container(height=6),
                *actions,
            ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, alignment=ft.MainAxisAlignment.CENTER,
                spacing=10, tight=True, scroll=ft.ScrollMode.AUTO),
            expand=True, alignment=ft.alignment.center, padding=ft.padding.only(left=28, right=28, top=TOP_PAD),
            gradient=ft.LinearGradient(begin=ft.alignment.top_center, end=ft.alignment.bottom_center,
                                       colors=[ft.Colors.with_opacity(0.18, color), T["bg"], T["bg"]])))

    # ------------------------------------------------------------ админ-панель
    admin_ctx: dict[str, Any] = {"ident": None, "client": None, "users": {}, "status": {}, "stories": set(),
                                 "cfg": None, "net": "offline", "tab": "overview", "back": None, "timer": None,
                                 "query": ""}

    def ask_admin_password(back):
        """Диалог «Режим разработчика»: пароль администратора → админ-панель."""
        pwd = text_field(label="Пароль администратора", password=True, can_reveal_password=True, autofocus=True)
        err = ft.Text("", size=12, color=T["danger"])
        ring = ft.ProgressRing(width=18, height=18, stroke_width=2, visible=False)

        def go(e=None):
            ring.visible, err.value = True, ""
            safe_update()

            def work():
                ident = admin_identity(pwd.value or "")
                ring.visible = False
                if not ident:
                    err.value = "Неверный пароль"
                    safe_update()
                    return
                close_dialog()
                render_admin_panel(ident, back)
            threading.Thread(target=work, daemon=True).start()

        pwd.on_submit = go
        open_dialog(ft.AlertDialog(
            title=ft.Row([ft.Icon(ft.Icons.DEVELOPER_MODE_ROUNDED, color=T["accent"]),
                          ft.Text("Режим разработчика", weight=ft.FontWeight.BOLD)], spacing=8),
            content=ft.Column([ft.Text("Доступ только для администратора CatChat.", size=13, color=T["muted"]),
                               pwd, ft.Row([ring, err], spacing=8)], tight=True, spacing=10, width=320),
            actions=[ft.TextButton("Отмена", on_click=lambda e: close_dialog()),
                     ft.TextButton("Войти", on_click=go)]))

    def admin_schedule_refresh():
        """Из MQTT-потока: перерисовать панель не чаще раза в 0.6 с."""
        if admin_ctx["timer"] is not None:
            return

        def run():
            admin_ctx["timer"] = None
            with render_lock:
                if state["screen"] == "admin" and admin_ctx.get("fill"):
                    try:
                        admin_ctx["fill"]()
                        safe_update()
                    except Exception:
                        traceback.print_exc()
        admin_ctx["timer"] = threading.Timer(0.6, run)
        admin_ctx["timer"].daemon = True
        admin_ctx["timer"].start()

    def admin_start_client():
        admin_stop_client()
        admin_ctx.update({"users": {}, "status": {}, "stories": set(), "cfg": dict(admin_cfg)})

        def on_connect(c, u, f, rc, p=None):
            if getattr(rc, "is_failure", False):
                admin_ctx["net"] = "offline"
            else:
                admin_ctx["net"] = "online"
                c.subscribe([(f"{TOPIC_ROOT}/registry/+", 1), (f"{TOPIC_ROOT}/status/+", 1),
                             (f"{TOPIC_ROOT}/stories/+", 0), (T_ADMIN, 1)])
            admin_schedule_refresh()

        def on_disconnect(c, u, f=None, rc=None, p=None):
            admin_ctx["net"] = "connecting"
            admin_schedule_refresh()

        def on_message(c, u, msg):
            topic, nick = msg.topic, msg.topic.rsplit("/", 1)[-1]
            try:
                if topic == T_ADMIN:
                    if msg.payload:
                        cfg = json.loads(msg.payload.decode("utf-8"))
                        if verify_admin_cfg(cfg) and cfg["rev"] >= (admin_ctx["cfg"] or {}).get("rev", 0):
                            admin_ctx["cfg"] = normalize_admin_cfg(cfg)
                            accept_admin_cfg(cfg)
                elif topic.startswith(f"{TOPIC_ROOT}/registry/"):
                    if not msg.payload:
                        admin_ctx["users"].pop(nick, None)
                    else:
                        prof = json.loads(msg.payload.decode("utf-8"))
                        if isinstance(prof, dict):
                            prof["_valid"] = bool(verify_profile(prof) and prof.get("username") == nick)
                            admin_ctx["users"][nick] = prof
                elif topic.startswith(f"{TOPIC_ROOT}/status/"):
                    if msg.payload:
                        admin_ctx["status"][nick] = json.loads(msg.payload.decode("utf-8"))
                    else:
                        admin_ctx["status"].pop(nick, None)
                elif topic.startswith(f"{TOPIC_ROOT}/stories/"):
                    (admin_ctx["stories"].add if msg.payload else admin_ctx["stories"].discard)(nick)
            except Exception:
                pass
            admin_schedule_refresh()

        c = new_client(f"catchat_admin_{device_id}_{uuid.uuid4().hex[:6]}")
        c.on_connect, c.on_disconnect, c.on_message = on_connect, on_disconnect, on_message
        c.reconnect_delay_set(1, 15)
        admin_ctx["client"] = c
        admin_ctx["net"] = "connecting"
        c.connect_async(MQTT_HOST, MQTT_PORT, MQTT_KEEPALIVE)
        c.loop_start()

    def admin_stop_client():
        c = admin_ctx.get("client")
        admin_ctx["client"] = None
        if c is not None:
            try:
                c.loop_stop()
                c.disconnect()
            except Exception:
                pass

    def admin_publish(topic, payload, retain=True):
        c = admin_ctx.get("client")
        if c is None or admin_ctx["net"] != "online":
            show_notify("Нет связи с брокером", error=True)
            return False
        try:
            info = c.publish(topic, payload, qos=1, retain=retain)
            info.wait_for_publish(6)
            return info.is_published()
        except Exception:
            traceback.print_exc()
            return False

    def admin_update_cfg(mutate, done_text="Сохранено и разослано всем"):
        """Изменить конфигурацию, подписать ключом админа и разослать (retained)."""
        cur = normalize_admin_cfg(admin_ctx["cfg"] or admin_cfg)
        new = json.loads(json.dumps(admin_cfg_body(cur)))
        mutate(new)
        new["rev"] = max(int(cur.get("rev", 0)) + 1, int(time.time() * 1000))
        new["ts"] = int(time.time())
        signed = sign_admin_cfg(new, admin_ctx["ident"])

        def work():
            if admin_publish(T_ADMIN, json.dumps(signed, ensure_ascii=False).encode("utf-8")):
                admin_ctx["cfg"] = normalize_admin_cfg(signed)
                if accept_admin_cfg(signed):
                    apply_admin_effects()
                show_notify(done_text)
                admin_schedule_refresh()
            else:
                show_notify("Не удалось отправить — проверь соединение", error=True)
        threading.Thread(target=work, daemon=True).start()

    def admin_exit():
        admin_stop_client()
        admin_ctx["ident"] = None
        admin_ctx["fill"] = None
        back = admin_ctx.get("back") or render_auth_screen
        admin_ctx["back"] = None
        back()

    def fmt_seen(ts):
        if not ts:
            return "давно"
        d = time.time() - ts
        if d < 60:
            return "только что"
        if d < 3600:
            return f"{int(d // 60)} мин назад"
        if d < 86400:
            return f"{int(d // 3600)} ч назад"
        return datetime.fromtimestamp(ts).strftime("%d.%m.%Y")

    def admin_user_dialog(nick):
        prof = admin_ctx["users"].get(nick) or {"username": nick}
        cfg = normalize_admin_cfg(admin_ctx["cfg"] or admin_cfg)
        banned = nick in cfg["bans"]
        st = admin_ctx["status"].get(nick) or {}
        reason = text_field(label="Причина блокировки", value="", visible=not banned)

        def do_ban(e):
            close_dialog()
            why = (reason.value or "").strip()[:200] or "нарушение правил"
            admin_update_cfg(lambda c: c["bans"].__setitem__(nick, {"reason": why, "ts": int(time.time())}),
                             f"@{nick} заблокирован")

        def do_unban(e):
            close_dialog()
            admin_update_cfg(lambda c: c["bans"].pop(nick, None), f"@{nick} разблокирован")

        def do_clear_story(e):
            close_dialog()
            threading.Thread(target=lambda: show_notify(
                "История удалена" if admin_publish(t_story(nick), b"") else "Не удалось", error=False),
                daemon=True).start()

        def do_delete():
            def work():
                ok = admin_publish(t_registry(nick), b"") and admin_publish(t_status(nick), b"")
                admin_publish(t_story(nick), b"")
                show_notify(f"@{nick} удалён из реестра" if ok else "Не удалось", error=not ok)
            threading.Thread(target=work, daemon=True).start()

        rows = [
            ft.Row([make_admin_avatar(prof, 28),
                    ft.Column([ft.Text(prof.get("name") or nick, size=18, weight=ft.FontWeight.BOLD, color=T["text"]),
                               ft.Text(f"@{nick}", color=T["link"], size=13)], spacing=0, expand=True)], spacing=12),
            ft.Text(prof.get("bio") or "", size=12, color=T["muted"], visible=bool(prof.get("bio"))),
            ft.Text(("🟢 в сети" if st.get("online") else f"⚪ был(а) {fmt_seen(st.get('ts'))}")
                    + f" · профиль обновлён {fmt_seen(prof.get('ts'))}", size=12, color=T["muted"]),
        ]
        if prof.get("enc_pub") and prof.get("sign_pub"):
            rows.append(ft.Text("Отпечаток: " + fingerprint(prof["enc_pub"], prof["sign_pub"]), size=11,
                                color=T["faint"], selectable=True, font_family="monospace"))
        if not prof.get("_valid", True):
            rows.append(ft.Text("⚠ Подпись профиля неверна — возможно, подделка", size=12, color=T["danger"]))
        if banned:
            b = cfg["bans"][nick]
            rows.append(ft.Text(f"⛔ Заблокирован {fmt_seen(b.get('ts'))}: {b.get('reason') or '—'}", size=13,
                                color=T["danger"]))
        rows.append(reason)
        actions = [ft.TextButton("Закрыть", on_click=lambda e: close_dialog())]
        if nick in admin_ctx["stories"]:
            actions.insert(0, ft.TextButton("Удалить историю", on_click=do_clear_story))
        actions.insert(0, ft.TextButton("Удалить из реестра", style=ft.ButtonStyle(color=T["danger"]),
                                        on_click=lambda e: (close_dialog(), confirm(
                                            f"Удалить @{nick} из реестра?",
                                            "Профиль исчезнет из поиска, ник освободится. Если пользователь не "
                                            "заблокирован, его приложение может восстановить профиль при входе.",
                                            do_delete, yes_text="Удалить"))))
        actions.insert(0, ft.TextButton("Разблокировать", on_click=do_unban) if banned else
                       ft.TextButton("Заблокировать", on_click=do_ban, style=ft.ButtonStyle(color=T["danger"])))
        open_dialog(ft.AlertDialog(content=ft.Column(rows, tight=True, spacing=8, width=360,
                                                     scroll=ft.ScrollMode.AUTO),
                                   actions=actions, actions_alignment=ft.MainAxisAlignment.END))

    def make_admin_avatar(prof, radius):
        nick = prof.get("username") or "?"
        b64 = prof.get("avatar_b64")
        d = radius * 2
        if b64 and isinstance(b64, str) and len(b64) < 400_000:
            return ft.Container(content=ft.Image(src_base64=b64, width=d, height=d, fit=ft.ImageFit.COVER),
                                width=d, height=d, border_radius=radius, clip_behavior=ft.ClipBehavior.ANTI_ALIAS)
        name = (prof.get("name") or nick).strip() or nick
        return ft.Container(content=ft.Text(name[:1].upper(), size=int(radius * 0.8), weight=ft.FontWeight.BOLD,
                                            color="white"),
                            width=d, height=d, border_radius=radius, alignment=ft.alignment.center,
                            gradient=avatar_gradient(nick))

    def render_admin_panel(ident, back=None):
        """Админ-панель: статистика, пользователи (бан/разбан/удаление), объявления, техработы и версии."""
        close_layer(update=False)
        first = admin_ctx.get("ident") is None or state["screen"] != "admin"
        admin_ctx["ident"] = ident
        if back is not None:
            admin_ctx["back"] = back
        state["screen"] = "admin"
        begin_screen()
        if first or admin_ctx.get("client") is None:
            admin_start_client()

        net_dot = ft.Container(width=8, height=8, border_radius=4, bgcolor="#FFA726")
        net_label = ft.Text("подключение…", size=12, color=T["muted"])
        body = ft.Column(expand=True, spacing=14, scroll=ft.ScrollMode.AUTO)
        tabs_row = ft.Row(spacing=6, scroll=ft.ScrollMode.AUTO)
        TABS = [("overview", "Обзор", ft.Icons.INSIGHTS_ROUNDED), ("users", "Пользователи", ft.Icons.PEOPLE_ALT_ROUNDED),
                ("announce", "Объявление", ft.Icons.CAMPAIGN_ROUNDED), ("control", "Управление", ft.Icons.TUNE_ROUNDED)]

        def set_tab(t):
            admin_ctx["tab"] = t
            fill()
            safe_update()

        def stat(icon, value, label, color):
            return ft.Container(
                content=ft.Column([
                    ft.Container(content=ft.Icon(icon, color="white", size=18), width=34, height=34, border_radius=10,
                                 bgcolor=color, alignment=ft.alignment.center),
                    ft.Text(str(value), size=26, weight=ft.FontWeight.BOLD, color=T["text"]),
                    ft.Text(label, size=12, color=T["muted"]),
                ], spacing=4, tight=True),
                bgcolor=T["card"], border_radius=18, padding=14, col={"xs": 6, "md": 4, "lg": 3})

        def user_row(nick):
            prof = admin_ctx["users"].get(nick) or {"username": nick}
            st = admin_ctx["status"].get(nick) or {}
            cfg = normalize_admin_cfg(admin_ctx["cfg"] or admin_cfg)
            badges = []
            if nick in cfg["bans"]:
                badges.append(ft.Container(content=ft.Text("БАН", size=10, color="white", weight=ft.FontWeight.BOLD),
                                           bgcolor=T["danger"], border_radius=6,
                                           padding=ft.padding.symmetric(horizontal=6, vertical=1)))
            if not prof.get("_valid", True):
                badges.append(ft.Icon(ft.Icons.GPP_BAD_OUTLINED, color=T["danger"], size=16, tooltip="Подпись неверна"))
            if nick in admin_ctx["stories"]:
                badges.append(ft.Icon(ft.Icons.AUTO_STORIES_OUTLINED, color=T["accent"], size=16, tooltip="Есть история"))
            online = bool(st.get("online"))
            return ft.Container(
                content=ft.Row([
                    ft.Stack([make_admin_avatar(prof, 22),
                              ft.Container(width=11, height=11, border_radius=6, bgcolor=T["online"], right=0, bottom=0,
                                           border=ft.border.all(2, T["card"]), visible=online)], width=44, height=44),
                    ft.Column([
                        ft.Row([ft.Text(prof.get("name") or nick, size=15, weight=ft.FontWeight.BOLD, color=T["text"],
                                        max_lines=1, overflow=ft.TextOverflow.ELLIPSIS, expand=True), *badges],
                               spacing=6),
                        ft.Text(f"@{nick} · " + ("в сети" if online else f"был(а) {fmt_seen(st.get('ts'))}"),
                                size=12, color=T["online"] if online else T["muted"], max_lines=1),
                    ], spacing=1, expand=True),
                    ft.Icon(ft.Icons.CHEVRON_RIGHT, color=T["faint"]),
                ], spacing=12),
                padding=ft.padding.symmetric(horizontal=12, vertical=8), border_radius=14, ink=True,
                on_click=lambda e, n=nick: admin_user_dialog(n), data=f"user:{nick}")

        def sorted_users():
            def key(n):
                st = admin_ctx["status"].get(n) or {}
                return (not st.get("online"), -(st.get("ts") or 0), n)
            return sorted(admin_ctx["users"].keys(), key=key)

        def fill():
            net = admin_ctx["net"]
            net_dot.bgcolor = {"online": T["online"], "connecting": "#FFA726"}.get(net, T["danger"])
            net_label.value = {"online": "брокер подключён", "connecting": "подключение…"}.get(net, "нет связи")
            tab = admin_ctx["tab"]
            tabs_row.controls = [
                ft.Container(content=ft.Row([ft.Icon(ic, size=16, color="white" if t == tab else T["muted"]),
                                             ft.Text(lbl, size=13, color="white" if t == tab else T["text"])],
                                            spacing=6, tight=True),
                             bgcolor=T["accent"] if t == tab else T["card"], border_radius=20, ink=True,
                             padding=ft.padding.symmetric(horizontal=14, vertical=8),
                             on_click=lambda e, tt=t: set_tab(tt), animate=ft.Animation(160))
                for t, lbl, ic in TABS]
            cfg = normalize_admin_cfg(admin_ctx["cfg"] or admin_cfg)
            users = admin_ctx["users"]
            online = sum(1 for n in users if (admin_ctx["status"].get(n) or {}).get("online"))
            if tab == "overview":
                state_txt = ("🛠 Идут техработы" if cfg["maintenance"] else "✅ Работает") + \
                    ("" if cfg["registration_open"] else " · регистрация закрыта")
                recent = sorted(users, key=lambda n: -((admin_ctx["status"].get(n) or {}).get("ts") or 0))[:6]
                body.controls = [
                    ft.ResponsiveRow([
                        stat(ft.Icons.PEOPLE_ALT_ROUNDED, len(users), "пользователей", "#3E8EDE"),
                        stat(ft.Icons.CIRCLE, online, "сейчас в сети", "#2FB67C"),
                        stat(ft.Icons.AUTO_STORIES_ROUNDED, len(admin_ctx["stories"]), "активных историй", "#E05A9C"),
                        stat(ft.Icons.BLOCK_ROUNDED, len(cfg["bans"]), "заблокировано", "#EF5350"),
                    ], spacing=10, run_spacing=10),
                    section("Состояние", [
                        nav_row(ft.Icons.HEALTH_AND_SAFETY_OUTLINED, state_txt, "Режим мессенджера",
                                color="#F08A24"),
                        nav_row(ft.Icons.CAMPAIGN_OUTLINED, (cfg["announce"] or {}).get("title") or "Нет объявления",
                                "Объявление для всех", color="#8E6CEF", on_click=lambda e: set_tab("announce")),
                        nav_row(ft.Icons.SYSTEM_UPDATE_OUTLINED, cfg["min_version"] or "не задана",
                                f"Минимальная версия · у тебя {APP_VERSION}", color="#1FB5C4",
                                on_click=lambda e: set_tab("control")),
                    ]),
                    section("Недавняя активность", [user_row(n) for n in recent] or
                            [ft.Container(content=ft.Text("Пока никого — данные приходят с брокера…",
                                                          color=T["muted"]), padding=16)]),
                ]
            elif tab == "users":
                q = (admin_ctx.get("query") or "").strip().lower()
                search = text_field(hint_text="Поиск по нику или имени", prefix_icon=ft.Icons.SEARCH,
                                    value=admin_ctx.get("query") or "", height=46,
                                    content_padding=ft.padding.symmetric(horizontal=12, vertical=0))

                def on_q(e):
                    admin_ctx["query"] = search.value or ""
                    lst.controls = rows_for(admin_ctx["query"])
                    safe_update()

                def rows_for(qq):
                    qq = (qq or "").strip().lower()
                    out = [user_row(n) for n in sorted_users()
                           if not qq or qq in n or qq in str((users.get(n) or {}).get("name") or "").lower()]
                    return out or [ft.Container(content=ft.Text("Никого не найдено", color=T["muted"]), padding=16)]
                search.on_change = on_q
                lst = ft.Column(rows_for(q), spacing=2)
                body.controls = [search, ft.Container(content=lst, bgcolor=T["card"], border_radius=16, padding=4),
                                 note(f"Всего: {len(users)} · в сети: {online}. Нажми на пользователя — "
                                      f"блокировка, удаление истории или профиля.")]
            elif tab == "announce":
                ann = cfg["announce"] or {}
                title = text_field(label="Заголовок", value=ann.get("title") or "", max_length=80)
                text = text_field(label="Текст объявления", value=ann.get("text") or "", multiline=True,
                                  min_lines=3, max_lines=8, max_length=1000)

                def publish(e):
                    if not (title.value or "").strip() and not (text.value or "").strip():
                        show_notify("Напиши заголовок или текст", error=True)
                        return
                    a = {"id": uuid.uuid4().hex[:12], "title": (title.value or "").strip()[:80],
                         "text": (text.value or "").strip()[:1000], "ts": int(time.time())}
                    admin_update_cfg(lambda c: c.__setitem__("announce", a), "Объявление опубликовано")

                body.controls = [
                    section("Новое объявление", [ft.Container(content=ft.Column([title, text], spacing=10),
                                                              padding=12)]),
                    ft.Row([primary_button("Опубликовать для всех", publish, icon=ft.Icons.SEND_ROUNDED),
                            ft.OutlinedButton("Снять объявление", icon=ft.Icons.DELETE_OUTLINE,
                                              disabled=not cfg["announce"],
                                              on_click=lambda e: admin_update_cfg(
                                                  lambda c: c.__setitem__("announce", None), "Объявление снято"))],
                           wrap=True, spacing=10),
                    note("Объявление появится плашкой сверху списка чатов у всех пользователей "
                         "(и у тех, кто зайдёт позже). Каждый может закрыть его у себя."),
                ]
                if ann:
                    body.controls.insert(0, ft.Container(
                        content=ft.Column([ft.Text("Сейчас показывается:", size=11, color=T["muted"]),
                                           ft.Text(ann.get("title") or "", weight=ft.FontWeight.BOLD, color=T["text"]),
                                           ft.Text(ann.get("text") or "", size=13, color=T["text"])], spacing=3),
                        bgcolor=ft.Colors.with_opacity(0.14, T["accent"]), border_radius=14, padding=12))
            elif tab == "control":
                mt = text_field(label="Текст для пользователей во время техработ", value=cfg["maintenance_text"],
                                multiline=True, min_lines=2, max_lines=4, max_length=300)
                mv = text_field(label="Минимальная версия приложения", value=cfg["min_version"],
                                hint_text=f"например {APP_VERSION}; пусто — без ограничения")

                def save(e):
                    v = (mv.value or "").strip()
                    if v and not re.fullmatch(r"\d+(\.\d+){0,2}", v):
                        show_notify("Версия в формате 1.2.3", error=True)
                        return
                    if v and version_tuple(v) > version_tuple(APP_VERSION):
                        pass  # админ может требовать версию новее своей — это нормально
                    txt = (mt.value or "").strip()[:300]
                    admin_update_cfg(lambda c: c.update({"maintenance_text": txt, "min_version": v}))

                def toggle(key):
                    return lambda val: admin_update_cfg(lambda c: c.__setitem__(key, bool(val)))

                def clear_stories():
                    def work():
                        n = sum(1 for nick in list(admin_ctx["stories"]) if admin_publish(t_story(nick), b""))
                        show_notify(f"Удалено историй: {n}")
                    threading.Thread(target=work, daemon=True).start()

                body.controls = [
                    section("Режим работы", [
                        switch_row(ft.Icons.CONSTRUCTION_ROUNDED, "Технические работы",
                                   "Все, кроме админа, видят экран техработ", cfg["maintenance"], toggle("maintenance"),
                                   "#F08A24"),
                        switch_row(ft.Icons.PERSON_ADD_ALT_1_OUTLINED, "Регистрация открыта",
                                   "Выключи, чтобы новые аккаунты нельзя было создать", cfg["registration_open"],
                                   toggle("registration_open"), "#2FB67C"),
                    ]),
                    section("Тексты и версии", [ft.Container(content=ft.Column([mt, mv], spacing=10), padding=12)]),
                    ft.Row([primary_button("Сохранить и разослать", save, icon=ft.Icons.SAVE_ROUNDED)]),
                    section("Опасная зона", [
                        nav_row(ft.Icons.AUTO_DELETE_OUTLINED, "Удалить все истории",
                                f"Сейчас активных: {len(admin_ctx['stories'])}", color=T["danger"],
                                on_click=lambda e: confirm("Удалить все истории?",
                                                           "Истории всех пользователей исчезнут с брокера.",
                                                           clear_stories, yes_text="Удалить")),
                    ]),
                    note("Команды подписываются ключом администратора — приложения принимают их только с верной "
                         "подписью. Блокировка и техработы действуют в официальном приложении CatChat."),
                ]

        admin_ctx["fill"] = fill
        fill()
        header = top_bar([
            icon_btn(ft.Icons.ARROW_BACK, lambda e: admin_exit(), "Выйти из админ-панели (Esc)", color=T["text"]),
            ft.Container(content=ft.Icon(ft.Icons.ADMIN_PANEL_SETTINGS_ROUNDED, color="white", size=20), width=36,
                         height=36, border_radius=12, bgcolor=T["accent"], alignment=ft.alignment.center),
            ft.Container(width=4),
            ft.Column([ft.Text("Админ-панель", size=18, weight=ft.FontWeight.BOLD, color=T["text"]),
                       ft.Row([net_dot, net_label], spacing=6)], spacing=0, expand=True),
            icon_btn(ft.Icons.REFRESH_ROUNDED, lambda e: (admin_start_client(), set_tab(admin_ctx["tab"])),
                     "Переподключиться"),
        ])
        show_screen(ft.Column([
            header,
            ft.Container(content=tabs_row, padding=ft.padding.only(left=12, right=12, top=10, bottom=2)),
            ft.Container(content=body, expand=True, padding=ft.padding.only(left=12, right=12, top=8, bottom=8)),
        ], spacing=0, expand=True))

    # ------------------------------------------------------------ вход / регистрация

    def render_auth_screen():
        close_layer(update=False)
        state["screen"] = "auth"
        state["active_peer"] = None
        chat_view["list"] = None
        ui["net_dot"] = ui["net_label"] = None
        begin_screen()
        page.floating_action_button = None
        is_reg = (state["auth_mode"] == "register")

        name_field = text_field(label="Твой ник (как тебя будут видеть)", prefix_icon=ft.Icons.PERSON_OUTLINE,
                                visible=is_reg)
        nick_field = text_field(label="@user (латиница и цифры)", prefix_icon=ft.Icons.ALTERNATE_EMAIL)
        pass_field = text_field(label=f"Пароль (минимум {MIN_PASSWORD} символов)" if is_reg else "Пароль",
                                prefix_icon=ft.Icons.LOCK_OUTLINE, password=True, can_reveal_password=True)
        pass_meter = strength_meter(pass_field) if is_reg else ft.Container()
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

            cfg = fetch_admin_cfg(3.0)
            if cfg and accept_admin_cfg(cfg):
                pass
            if is_banned(nick):
                fail("Этот аккаунт заблокирован администратором.")
                return
            if is_reg:
                if not admin_cfg.get("registration_open", True):
                    fail("Регистрация временно закрыта администратором.")
                    return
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
                             "profile_ts": existing.get("ts", 0), "profile_rev": existing.get("profile_rev", 0),
                             "personal": existing.get("personal"),
                             "terms_version": (existing.get("terms") or {}).get("v"),
                             "terms_accepted_at": (existing.get("terms") or {}).get("ts")}
            if needs_kdf_upgrade(existing.get("auth")) or needs_kdf_upgrade(existing.get("key_blob")):
                # старый аккаунт (PBKDF2) — тихо переводим на scrypt, пока пароль у нас в руках
                u = state["user"]
                old = (u["auth"], u["key_blob"])
                u["auth"] = make_password_record(pwd)
                u["key_blob"] = wrap_identity(identity, pwd, nick)
                if not publish_profile():
                    u["auth"], u["key_blob"] = old
            finish_login()

        def submit_auth(e):
            nick = (nick_field.value or "").strip().lstrip("@").lower()
            pwd = (pass_field.value or "").strip()
            name = (name_field.value or "").strip()
            if nick == ADMIN_NICK and not is_reg:  # режим разработчика: вход в админ-панель
                busy("Проверка ключа администратора…")

                def admin_login():
                    ident = admin_identity(pwd)
                    if not ident:
                        fail("Неверный пароль администратора!")
                        return
                    render_admin_panel(ident, render_auth_screen)
                page.run_thread(admin_login)
                return
            if is_reg and nick in RESERVED_NICKS:
                fail(f"@{nick} зарезервирован — выбери другой ник")
                return
            if not valid_nick(nick):
                fail("@user — минимум 3 латинские буквы или цифры!")
                return
            if is_reg and len(pwd) < MIN_PASSWORD:
                fail(f"Пароль должен быть минимум {MIN_PASSWORD} символов!")
                return
            if is_reg and password_strength(pwd)[0] < 2:
                fail("Пароль слишком простой — добавь цифры, заглавные буквы или знаки")
                return
            if len(pwd) < 6:
                fail("Неверный @user или пароль!")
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
        logo = app_logo(110, shadow=True)
        card = ft.Container(
            content=ft.Column([
                ft.Container(content=ft.Row([seg("Регистрация", "register"), seg("Вход", "login")], spacing=4),
                             bgcolor=T["input"], border_radius=14, padding=4),
                name_field, nick_field, pass_field, pass_meter, terms_row, err_text,
                ft.Row([ring], alignment=ft.MainAxisAlignment.CENTER, visible=True),
                action_btn,
            ], spacing=12, horizontal_alignment=ft.CrossAxisAlignment.STRETCH),
            bgcolor=T["card"], border_radius=24, padding=20, width=380,
            shadow=ft.BoxShadow(blur_radius=30, color=ft.Colors.with_opacity(0.25, "black"), offset=ft.Offset(0, 10)))

        show_screen(ft.Container(
            content=ft.Column([
                ft.Container(height=TOP_PAD),
                logo,
                ft.Text("CatChat", size=32, weight=ft.FontWeight.BOLD, color=T["text"]),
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
        if scr == "admin":
            admin_exit()
            return
        if scr == "chat" and chat_view.get("mode") and chat_view.get("set_mode"):
            chat_view["set_mode"](None)  # Esc сначала отменяет ответ/правку
        elif scr == "chat":
            render_chats_list()
        elif scr in ("profile", "group"):
            profile_go_back()
        elif scr == "appearance":
            render_settings_screen()
        elif scr == "settings":
            if state.get("settings_sub"):
                render_settings_screen()
            else:
                render_chats_list()

    page.on_keyboard_event = on_key
    if is_mobile and page.views:
        page.views[-1].can_pop = False
        page.views[-1].on_confirm_pop = back_inside
    page.on_view_pop = back_inside

    if is_desktop:
        def on_window_event(e):
            if e.type in (ft.WindowEventType.FOCUS, ft.WindowEventType.RESTORE):
                set_foreground(True)
            elif e.type in (ft.WindowEventType.BLUR, ft.WindowEventType.MINIMIZE):
                set_foreground(False)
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
    ask_android_permissions()


# Копия icon.png (384×384, JPEG) прямо в коде: логотип есть, даже если рядом с main.py нет icon.png
# (например, скопировали только main.py). Если icon.png лежит рядом — берётся он.
LOGO_EMBEDDED_B64 = (
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAMCAgMCAgMDAwMEAwMEBQgFBQQEBQoHBwYIDAoMDAsKCwsNDhIQDQ4RDgsLEBYQERMUFRUVDA8XGB"
    "YUGBIUFRT/2wBDAQMEBAUEBQkFBQkUDQsNFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBT/wgARCAGA"
    "AYADASIAAhEBAxEB/8QAHAABAQEAAgMBAAAAAAAAAAAAAAECAwQFBgcI/8QAGwEAAwADAQEAAAAAAAAAAAAAAAECAwQFBgf/2gAMAwEAAhADEA"
    "AAAfzaOpqgAAAAAAAAAAAAAAAQBYtE0tCzTatMaaYq0TStqtNbpk0034caOMUIsAUIAKCFCLAFCLAKCAEAGqJpacrTJbppppsWxVdWqybaYrVO"
    "WrfhRzcQAAWALAWALAACwABYAI2W0KtCqDTTTS01WiaV0rTGloW6pytWS21XgVnKwiglgKAgFAQoJYCwCAAxpbJobWbY0oNTViyt2q2t1QttNp"
    "aC6smlqi1v1+HIwAAAAKgAAAIBAUtEttNRkt2yaaYq2KrpVY01TaWiatttNW1AaV1Laz1scfXWUEAoBFAQEeXH4d+1eXLl/Et+qfLJxq1SAFum"
    "mlpqtCq6ae+VXoev03wbm1+bb5Loa+pNLbuiy1SltGLRNNOvWBxdUALAsUIsBAM/pD83ftrJm73FXa3e98T+u9zVj8LP0n+dtHS62voPuLPh+v"
    "0b37v8x6/TPjqf5419n9TF6Leb7Pb8d9E6/h/S9rU6/X7W50vkn3z4F5Dg7rWvrS3Q1WmWhLdVWdrVeqjhaawABUgWAJVHL+8fxP8AtbPs+Mzb"
    "1ttUS7HZ8VxQu90uv19m99fPBt5dcXH19jL3Hjevd+xeD6PBmya6+ev0dhxuTNXsPwD718Y8nwfFaXl6irbtlbW6bmmna3Tv08cHngAgAwWhVp"
    "+1/sP8e/sPNs+OsnT2bxOvkNcDr58l6+eDZy6684NjNeCdfYyb684M+W9edfayM65Lmb1vHzvKfIPsnx7zPN8DqXmyttOabqppoqatdrdF+ljg"
    "cwQAoWqZayLGe7/rX032Pa25w54OpscnX4+DYy76+eDYy3rzr7ObfDjr7GTXDjg2Mu+vjGe2ryVgnJeXDzM71vFy/J/JPqPZ4Gt8ALz+hdNXkm"
    "23Ut0qmmnctO/Sonn+QNUS2tyqwaonvfo36PK+q+JdXt9HfXz19zLrgxw7Oe8GOPYyXgzwZ8uus6+zkvDGa5u7Wm5Nbxc2cl5MHKm7y4uZPN+I"
    "7OrofKfVvsvxvieobqt27UpbSi13NXRfoTTg8VVplrJdVk1VGf19+Qf2hn2PH8OOD0HS1wTg2c16+eDYy/OvSOHx3i+J9r8r87979p3NcU8FvZ"
    "vP79e9ojRx4X2D5zp831b3P5x5Hxun993rl9rws8l5MHOnK5cXN5Pzv+m/zLyfXcltfpWlLVobV0XFrv0K1weEW0NWhNLZLa3xfsX8efqrc29d"
    "fi4/R9TfXzwbObXBng2MnrvqX0bi1cfX7CdK9/KfaOv5vj+v/Y/nvcx6PvPX7Ha7PO+We3e08vO0c8t5c/Hzy3lxc7PLc4tDyP5m/Rf520Pf8t"
    "W/WXTauatTlV2Wu/Ql3wvPZ2rZbSW11F1Rj7/8D98zZvpPN1+D2Xf7HBnr7Ga8GZsWutmtOTXJi5vrt9k5OfyfWub2Pkxc6cl5b5k5byYeZOTX"
    "Lj52eSzHoOpzQyeJ+L+5eoc/6s1bl7LbSuWhzTRUtFeiWuJ5xVoW0qVqjO27MzkzT+8+F9G+k+q7/Fx+J8p3d7XI3j0nJeTDzJyuTBy5yXlxcz"
    "PJrkwc2cl5MXMct5cfOlMeozPG2XvcvyPV9N6xy55sf02W15LVqmlgFdAHott4nnVabluqM61aJVyUNUY979HzkyfYfG+N9p9j0uHyHiOfa0vK"
    "cnX7mny3JeTBzHJeTDzHJeXDzM82tYucueBYOfr9Xiy1fIcvouv2J85z2NT6g0uXeam3bSpgkQFSh6Ta43nlumTS2Kt0ttiNUS6VfD7P69B/au"
    "j6/wC1em0+DnnLu8nm7PU5tbmd3n6PJrc3vcnSuHndvj4KY5nuduM3R7vpXzfS9V7N6prmx+6m2s23LdOpbVQiVEkKEoHpmreT51VtltDVlg3d"
    "TQ6ooS+yte978r4/0Pnpzc3kTm54PnXpnG636J7f5r1jf6V4fzkF998H8j5J3vbvU9cp2uDn3cu7LbeRpp1NCdhKBAAAiB+pLeb56VuiaGGrdy"
    "228tShWmY+s/KsVH3vxfxbky6X0L0bj5cPQ4+XVvcl1Xkmrp1LqmRbXUrVXNK6tsTSpUohKAAimgR6lq3n+fVWLVUq5KChWm2rS5daq87tdNNP"
    "IrVZJq13NqU0jvVzurVVSiQiKEEoCBUoiGLKn6ut0fPqtUpTstomrt1m7rqXWqvOtV3NWvJLdu861ovNtdzTVVm6pedUOwQCJQEoBAWAsQVALm"
    "h62rT4arQXTJq121dOpbp2rVUtryLa7aaLLXZa6m5ooQqgCAoAgLAQMITASwMBevK1eE006aadTdrtWqqatdzTTyTTbuatKltq5bSlooChAVBL"
    "nQAyBAAlgWUEAWACh6/prW4i3buatqppp3NW1crTyNXRU0rtWquW1NVLgHAFgKygiwAAASgigigigigig//EAC0QAAIBBAECBQQCAwEBAAAAAA"
    "ABAgMEBREGEBITFCAwQAchMVAVIiNgcDI1/9oACAEBAAEFAv0mvZ1/q2v1uv3Gv9d16Nf8l2b9jXs/g3v2dfDw+KrZzI4rjuO4/Qv8LjMzT5Nw"
    "K4w0fewfEq+TVraWGIje2VlmqWRx9TGXnyvpdilRsqsu+eijcHMOBqS9zjnFElc3uyTKVXw6nMbVV7FfJZgbT+N451o1uw5pwpX5Rtq1xVs+B5"
    "q7Lf6XVSn9NcbAXAMLElwHCsq/TvGSLj6byLrhWWtSrQq0KnGeMqxLu68RuQ5DkVqfncTH7+1r36FLx691/SHop1ew8xCBK7ZO4myU2xscjxGj"
    "zdSJ5+aP5GLVxdOqNkmOXTGMq0/BrfI47T8bP3r9LY5DkSkNkpDkOQ5DY2OQ5DZ+RIx5l4eHl/kcQW+U3fobGxschschyHIbGxsbJSGz8iQkWH"
    "55AtZz5HEHrlN51bGxsbHIchsbGxyHIchyGzQkaNGPX35D/wDe+Rwmwq33JrqW22bHIlIchschzHIchyHIlIcjexI0IS6Y9/25PaTtc16dfC/B"
    "wrBLBYSc+6TY5DkNjY5DkNjkSkOQ5DZ+RI0JCRo0UpeHPkGOWYxXx+F4hZjP3dZjY2SY5DkOQ5DY2SY2NjZoS6JGhI0aEjH1NPk2O/j8t8b6ZW"
    "Pg4qrU75uQ5DkNjkOQxsciUhsb6JCEt9NCRoSNFJ9k+aWvi41fFZx6j5DjLkOQ5DY2NnIORVKVeGXvqU8Rlv5S3cjuPyaEumWyaxlCeVvKk8Dn"
    "Z1a6EjQkJCRk6XmsHH4svxV/w2jY5DZJjkORkoSp5I4mmqjfSeesYOnyCxk9GjlkJeKY6EqmQ0JCRoSEihHvoQ/HxH9i8n/hbGxyHIbGzL4elk"
    "muLVe61tqVlQNbMriJ46WJw88lNfjRdWVK+oT4fW7sNgaWMaRo0JGhItn/AEh9/Rr2tetrat63nMFGp3wchyGxyHIbN7NFTujTxXIIVTkGVoXF"
    "tx7LULW3y3IoUlQ7pUtGhISEhISNEn2xqz8tiaa0viM4ZeeZ4/CXhzchsbJSHI/Jroi9wdtfTssDbWVS8wNtfTx+BtbCpoSEhI0JCXWo++XKrn"
    "y2Fj118Jo4Xf8AlMpkYdlSnV74uRKQ2JdNCEuiRoSNGhI0JCXWc+xWdPuny698zk10XxFJwla3qzOO7nSn4qmtiXTQkJGhISNCQjQkJGuspdqb"
    "dSV5dxw2O26kvjaMBlf4u6yFHZGTi4SU0aNdEuiQkaNCQkJGuspdinNzdnQ0ciy38reJfIaMDly5tPDf4dKqmJCQkJCQkaNGjQl6J1khvZa23e"
    "+T51NRj8poxGf/AK17RijohNwIV0yP3EhISEjQkJdNkqyRKo5dLe0M/wAl0oR+Prrro0YrO1Mcqc6GRpSp9kkiP2I1ZIVYVVCqRFUieKh1x1pM"
    "b30p0JVCq6GNo5jktXJEYiXydeho4fS/zV/vWSEhCQjXoUXIjaykThQsaeQ5jTplxc176qoGvi69GvVgLTyeI/8AUkhIoWpHK4yo4eVqitIs8p"
    "En5akTzOLty45jZUy55df1ypOpcTUBL9Bg8PLJ17mrsSKdvKRLwbCjmeSTyC7DwzsOw8IUDsFAS/RcYuaU8ZUpUaZVzWNtS75gyvcVryqomuuj"
    "X6Zx2eGjsFESNejXs6+Xrro17C/S66a95fN1016NejXr0aNfptfsF+v1/wAM1+k16dehfpf/xAApEQACAgEDAwMEAwEAAAAAAAAAAQIDEQQQEg"
    "UgMRMhMBQiQEEjMkJg/9oACAEDAQE/Af8Av/SY1jvjFyeEfTSxkax8ta99pRTHFo4sVcj05HCS/RCDm8IqqUUccmpjifcu+rfAoiQonBEa0hRJ"
    "S4mpeZduBd9W6iJCQkJCRKxRLLSU+UuxLZLvrWNkhISEhI8E7Cy0stIXff7mNsbJd8VliQkJCQkJHgssLLSy0stHd7mmn6taZgwY2x3VLLEhIS"
    "LLJuXk0zc602TsjDyyd6fhk7MkvBZaWWk7To1nOqSEtsGDHdR5MCQkS0tcnyaHJQWEX2K1GceCy0t1MmsZJ2llo5ZZ0GP8UmIwYEu+p4kJCR4J"
    "2llxOwneWWFlpZaOTZXHkzpdHo6aKf79xGPi01nqROSRZYWWFlpZYWWE7Cdg/cSydJ0P1FmX4QkY2x8NdjrfJHrc1kssLLCywssLLSdmdsGh0F"
    "mqniKNLpoaatQh83gtngstLLCcyT5GCFM7HiKNF0Kc/uu9kUaeFEeFaMfM2kssvuyxtyeIlHS+cc2sl0OEv9C6BX+5FfRNNHz7lOmqp/pHAltj"
    "4sdllfqR4i6fD/TKtPXV/VCRgwJGPnwYMCQkYMGDHz43wIX4S3SMGNsfgYMbJbYMfiJbpbY+f//EACwRAAICAQMDAgYBBQAAAAAAAAECABEDBB"
    "ASIDAxEyEFIjNAQVEyFCNQUmD/2gAIAQIBAT8B/wAfXdrorqA7tdFdFSvtqgHcGNquV0VuAT4n9NkrlUqAdxBbVAK9plw/ldwpnE/qVUVSxoTS"
    "6MKLaenyFTUp6eWtq7eAfPucKsbiYVH4ipAk9BD5Ex6VENiKs8T4iP7sreuutsH1NgIqxVirAsCxVl1C015vJ2q306WeUCxVirFWBYFgWEwmEz"
    "XL83LuVcx46EVYFgWBYqwCoTCYTCZlHNag/XbwryeKsCwLM+oytlJJnw52zYFZ5kzYsH1GqJqMeb6bXNdmbDgZ08zT6nKuUNcJhMJh9nPZG2l+"
    "pAsVYFj/AA3T5W5sIAuJaXwJrsum1en9S/ceP3NFk02l0/O/c+f3Gp1o/mJpMGJuSiEwmeY38zK3reujEeLgxRyAeKsAqXC0Omw8/U4+8ODFz5"
    "8feFoTCdv4jlF9/fqroqVPhuoDrwaFeMJhaEwmFpcJ2VeUzvZ4LAKHZAlbI7Ym5rNJrVzLRjr/AKxrHmEwmEwmAXAn7mXPXyrFHZrpFqbWaHM2"
    "RfmjNGqECFZQEbMix8zP7CBexUrYbVtVzTL6STJmVI+odz8s9XJPUyS2PmBIB2a3HQDxNiHUZDPdvPYvtD7euxe9/wDAVtX2P//EAEMQAAECAg"
    "QJCAgDCAMAAAAAAAECAwAEERIhMRATIkBBUWFxgQUgMDJSYqGxI0JQcpHB0eEkNHMUQ1OCg5Cy8WPi8P/aAAgBAQAGPwL+w6zJsddZ6xuSNJhK"
    "GWEKXpecTWWqCiYlGlnthNVY4iFTMqTNyQv7be/69Ol+YJlpQ3H1l7vrFViXaQe0oVlHjBS60inQ4hNCkwuXdvTcR6w153M8oqGW6rFIPdF/j5"
    "QTgoV8YXPclN0G9yVT5p+nSpm+UEbUS6vNX0ihJ44AfjDU0BlMqqE90/fzzuQYuKWATvNp8+ZQboXP8noomr3GU/vNo2+cYpplbjnYQkkxbKiW"
    "TrfXV8L4/EcoITsabJ84y5mac3VU/KLUzB/rfaOrMj+t9oyJiab3lKvlH4efQrY63R5RSGEzA1sLreEVHGltr7Kk0GEzk8imYvbZPqbTtghN2k"
    "8yZavKmTRvH+s6ab7agn4mKouFnNoNogkWE30C+LBHWi84bzHXi0RabRdSIssHNSNtEON9lRT45zyajXMt/wCUDfmp3xOp1PK8855L/XEJzVUT"
    "36pznkr9dMJzVUT36mcyWLGSwsPLOpIgZqoRMFfVeONQdYOcpW6miamPSO7BoTFOahQjIFL7WW3t1jOGUrFZln0znC4fGiKvE5vV4iHKooad9K"
    "jjf45vMzh6zzlQe6n7mCc3BhmYHWZXV4H75vIN6cSFnebfnzzKypqFPXc006hFYTTtPeVSIJIquosUB588Gis6uxIMVjMuA900CBLTJrVuo5pp"
    "1HnzaNOKJ4i35ZsYbbFyUJT4c+ZCr8YcEyv1aAOOGjGKVuTFBcUnaU4ZZfqUEccEslHWxg56k60kZulXunn1wcW8LK2vfGW+gJ7otgNNCgDxw1"
    "hlS5uVq2GKxyZcHKVr2DCWnk0pOq8R6OYbKO8CDGMKsa+bK1F27nqO/NjEq72mEnwgHoVFCaywLE6zCkzhS0vQqigQJdhWNJIJULoVLTBxRCqQ"
    "o3QlEipLrhvVRSIQVpqrIFI1HoSYmHOyyo+Gb4k9ZhZRwNo+cKbPRVyC2vSpGmAsVnHBcV6IK1AtrN6kaYxiQXHBcpejoggQWxe8oI4XnNywo0"
    "ImU1f5tEBQ0xtzXbFbVAYSciXFX+bTm4Uk0KFoIhD/AK5sWNSo2iKRmdJjbC3zaU2IHaVBUo0qJpJzghz8u7YvZtisn/cUiLMzrqs36ICWz+Ga"
    "sR3u9nSZOYVZc0s6NkEgbxFkZVnT2W4ASNwhUhLKpFzzg/xzxMvOK2IePkfrFKcNtnR2W4aVfCFSsirYt8eSfrnwacGOluzpTujGsLC07Lxvig"
    "4dcXc26NWHUIx0wsNo1m87oLLALErq9Ze/6ewJxzQGwnx+0HorBFtkYx9xLSe04YKJFuur+K6LOAjGzDinV61ewUqUKFvnGHdognDSocIKf2xm"
    "sLLbIyH2Ve64Iso4Kj/tGW8yn3nBFs20fcyo9Cy6+duSIIaqSqe4KT8TFd1anF9pZpPsKsuyWb65192KP/UYNUY19wNI7StO6CxLgsy2ntL3/T"
    "m3exhLBaUvIWSUk306YpcdaR7yxH5gOHUyK0VZOXDf/I7afhGMfcU6vWr2bd/YA//EACkQAQACAQIEBgMBAQEAAAAAAAEAERAhMSBBUWEwQHGB"
    "kaGxwfDx0eH/2gAIAQEAAT8h8CuKvI1wmAZqGSKleaeAOCpUCoF8FQMhAxXmb4A4QvBwqxVyqlYrzocYM1N8bQMBDztcFYCsGnAZMKgZqV5kMV"
    "kLwF8NSpvArIZCpXmQ4QwHBvktKlQhhvAgYCPlThIEISocIcBirgeeIFSuEITeVAvFQwErG82geSc1gMhcCoGAqVmpuyqgYCVioGAwHkUnOoB2"
    "bwTaHAQErFVwBGtzUBspySoFyoeVUdmq2DqvYJVSNEJ627ehpFgQ0F6ShmprhVodpudnuGKuGQlYM1nWYhRp9rsd3tcB84S+uWs0h/Qzut/p0l"
    "Hi17JNh6wlQhDNZqHjM3iS3LV+dI6ObGFPx/8AqVASzdHqf5+PTNSqhgzVZvlXR3wP869JebTs9HpLVVtmpOm3onviotj4hslQJUCErNYqHiqh"
    "Zp57J/8ANgumHQvY9IKP0OP6dPy3ZA7SEvcDSVqg5L9n0iAev/aUQkvedg/KGfJ1/EAaehv+Y3TOwfhA29EV90/iXwTyH2U/U1ljV6z0YaD2F/"
    "v05euyotXuSrHfL1Pgos+4VB6ysBgMVKwWwHisbv8ADh+4QNJK+hkw/wDgZpLzKh9XWX2g9Zbaj0m/N7zuTuR2RejOTT66zlJ9NIk3PUCekeSy"
    "7ru8D2rLrdtb0Yq2/wAcjAVg4QwHi1NF7CfRmp3JwGLgnikJR93ysDQ9gYX8ztCVwEqVUCBgPBubyse7f8x6+6GHx27qfxByA/TPcR9EM1gLwE"
    "CV4dYJylkel+YKffhfG/63ikWGGQRb7c1erPohgwHWEDAQgQPADFZQO0Xb+2j3lT5lsAjPf4n6u4iGcAQMFSjnNGB1/Ejo2SsECpWQSsV4FYqV"
    "h0Wyhhy7f9UPysdFzz13B5d4IBYMgIIbcBFzWV+ej7T7CGsC4QIEqBCEqVAvhDFcATbHodkX2fkiN2/ELl3JdKcrr47cgMBgEGAqt2gZ+UzY5H"
    "taVAlQLlQJWQlcAYDNXAlQCtX/ALH/AE+J3CZVxV06OHhtYGAYwQwDAIbp7BNbk/3yHzDKgQOGoEDFXKrhDAVOqVoV9ofEK+ubfsiX+ArrDCw5"
    "I3swzd3Luw7OJhbQwAgFLHZu69iMETlTexLtfSn/AKF9YJZDgAae2iwNRKgSsEqECViuGoECBUqCw6kGwAB6DgR0ZVK9Zzx/rzts+nH/AK+9f4"
    "xmsU3g1bp8wrZNLYTt2hG+n5df4wRCqmuzb9ELOQMgsHb5sYKB0hAlSoGAzWKyFwIGamgvSC2tE9hDj+uCVdolh6D9wp6lUYUdqld11YFyoRLv"
    "SpWdTKUyf4kf5AUAoCghaPc1A6E6neXeoNH6hFFIatA9B+8JBgmAZypf4mjcISoQFwOGskBKxUCbykdZU7b78AfsZ3w4qSrjIh2cl7RoQAcvOP"
    "Z6JOTs8qtg6ty8C26r3Ho3EAtvR7HVYrva7ZqQg4iAFJ2wl56fI2/7KA7Vgm0CVmpUDFXAxtioGKmiFcWuP6t/hG64o45wEBDrGTrua9xCT3Bj"
    "7Cb/AEo17iCtzTv2G0LcEBku2G6s1hKqOnZ/wPmDSBcIQcASoEC4ErIZrIHNZuwNf3PebWtj6zVnZucMIEIGAMBgEmAcJCt9kR3/AKh2ZberX9"
    "T2g0wMVmuCpWaxUqViomhpuQmzNLwNbl7/APfRi9pWgkP4wjZwBDIDMDEEMoKS8BIJ6WtAlcorHN2P36EteedzXVYGAhgLlSvAMhN4GG0vVtd/"
    "y9v4nWTzrk6z5+HWWDdzIEIIDAGQIOAOUyNj8SwPxE7BfJTrL5tfuOfu5dvWVQJVwlQIHHWKyECVmpZDqi3n8vbp8RqU+iC3KmaLqdeXGAAQSQ"
    "YIVnQNbryjK1tiftZnMVA79n7fbrKiBUCVeAgcdQxUC5UCVWQlTeaMPYh2H9P+par31o2fSJoSnvNidOk2NeUFmpwgBkrKBrpOrM3vboQFaC2I"
    "odu/Z6wbPW/tU/nSUkCBWN5UDhvNSsBAlcBDghMLwuRb5/6/E7lK0L0HKIusmK2xr0nRvVOv8WN6ntOo+p1D8QHqzo/KbR8ImpV9Zc5d3GP/AH"
    "O3oOb6Q55aNvkcjs+5p8BUCECvCCVAyQMmFY0JrU3H3bwfQ6ZwYBAQMMe1WOaj0az0osL9Dn7S1Pa0h+19/iM0nmbdjodiUQpCc4EqVKrwauVK"
    "4C0CozeFMhhm3ks8tv1194+oN4rdi4t6h+nrK6qWHT2Uph1v63zmrJHYlW9HqINep6L9y6vDkVfRLE5da/ufqCBZ/afiP2rdPyMqlMqpVwlYrw"
    "6gYrAQjAuBXA4REvH6w7v0TaaL0o2OiW7RLaveJhrzNewc3sRrV0T/AIj/AFCfSfEK8prgDk+MJiUwMBDWVCVUvw6xWAyEqVwBcSGwD4J2Dr09"
    "oy3jmb9wHXrVXzt9xI9wPxjT8xs88+69OntKIQErAtAgSpWCVCErxwgTabwJUrgqBcqdJDoITThIqBAhFQgVKxUCpUPIAhg4mVCKlYEVKgVgJ6"
    "Q0mrJKlXNsV5AIYCVK4KxUqEVNUCVcqVKlXKgQKm+awqV5OsBwVAhAQ+WA640SpWCKlVgJUqGAiq8lUOKoEqBAgQAlQOApAlYCVN5UrF+HfC+D"
    "UDASoFw0lQgYDAzWAgebCVAlQMVeA4A6yrhkYCB5ipWAlSoEDFYDFYCoFysBmpXiHDXg1AgYCBioFyshcIHAStYEDjfBvF+AECBUqBKlYCVkMH"
    "CDxb8gEqEVKgYIrIlQMVAlSpUrgqVK4KlSpUqVKlSpUqVKlSpUqVP/2gAMAwEAAgADAAAAEPXbTTTfTffffef2eyBiA73davedefcededceX64"
    "u3wnTGaxtPffXbXbfbfW5FPBkww5ryeI2teVYXQeVac84YaBqDl90hkyEXfffZfffbxeicqiRpzxUih5uvaXQWRdDbIT4/vblye1lfMk+vfdWd"
    "W2FZGjrrI/TOZWOTS0LPbfTW1Q08niG0z2fYwZ2RsYk/fbaTbI11QnUn8gfnHLsu75W/Z/dG8cTBCdQbHwAHd14qGKpBOcv0LbsWKTsaj+EumJ"
    "Rh038t7WRix5lDggPmsa27hcVLn4WF1B6SLl3CeiGTCcMvDSzUga3mrjUEQZuN/ioIaI1KEq/MoKvl5UuaZVIJcp3bv3Kb6aR1D+QcusN7jinY"
    "t/BKZp4zCD6gATSZi/YiD1OnBuRNpnjYrXXpAuosXE1aZz4/4o+5Fu9kAPMAgQzkPb1k9Tadu79DXu/hVMIUQEQ/Yx+3jtnvzyBBQZPMZQSBCy"
    "YhBLnKlTdjS9pyRv3g4UBIF0zVKkxvejwUbN0KFozQDG+WPbPUziQCc6GOddVahAywV//wBn13kthG9Ggf1kcor48EX/APd51x9x/8QAKREBAQ"
    "EAAgEDBAAGAwAAAAAAAQAREDEhIEFRMGFxkUCBobHR4cHw8f/aAAgBAwEBPxD+CDb8QZyH18tznywZ/BZLBdQbBxnAQfV6njrqD59OQR9MLqfM"
    "fe7gD05Bt1B6wVwvBuyLGC3kNsywBIwixiCDkPXtq66jZnITokX2p7HBB06MMYNvmLOAgh6zt1HmQsPKCe0joXvMIzggzjIIgz1ZPxPm76ve5X"
    "SxvkiML7tpcBtnAHqMC2zbBvL48jh2jDDi+7F+SIGeI+UF5PMHOXXGQWZnO4WnAodb7vBv78GBdsV76iGogRwC2z1Qi5VGP6u0OD8Re5k/gMta"
    "t9zgymY9kf3/AOcGeI1EPhdS7BwF3kcVW7kr2ukFfe14Rx8NrvhxYT5E4v5D+8I1HAz4u7q78WZxn/e2BtbwfMQeLxZEOkwZt8rwYTOyASAPP9"
    "zr+mQiB7wbBdWbdWcA9wefs7sGe9l78PZym9u4SfJnXmUx95/Hx/OzAImeIgZwHoDJYPOMcvnzL6FHXiNe4UD8T3fYIUvB2/L8wQWenOAy2CDI"
    "XyLfnAEc6j7bQxWYPw3u/wCP5/qD4A/75jEG3U+vywQZwq6CR2z1q/EumF6D2/N0D/X+7Z5f1/ud0v5P+IXC/A/5sYMidcZPIcdx8uNs2Jk5Ld"
    "Rugz+/74QQOAgQBLxvDzsGwWcENRNOEhCECzJY4z0hBnHcQIIgyEQEZEJbvjjbfUBwGwgg4AEag2JkEFnD9EPmIQOAIhqCDYMst+mEEHiDgCDg"
    "DLyjq69G876v/8QAJBEAAwACAgICAgMBAAAAAAAAAAEREDEhQSBRYXEw8KHR4YH/2gAIAQIBAT8Q/KlRIShskEqJJIlwkJflSokaFzhKmhLsSI"
    "JC/GhBdnhL3hewvggkJCRAn40hRvCUEmxCUSEhUIJQhPwpCVEoJU0JU1oS7ZBIVYIksQn4GODgTNmie8L2N8IkGsSi9cOD5PaLg3hI35yghEgh"
    "+4jXDEro9DCvoTQLyuf39gkY64Zcw+RBISol4wSKKaNlERogjSQp7QtFJSw8IQR/YhCcCCXil7FRo4/r5NlynkFjTTFJ/ekQSo1EQRMJCQvY2J"
    "QYCxHAgvjUtiVwsoyFEroS9DSWEsJCQlDZIKiRLUI45ZhCc4U4Ji2sJBB6EspXEEJdkhPwacpUbirUht6559xykxorVcKUI3HTVSnPquURh3Wq"
    "m26TyqwLEzDehKEomIlMenHkt/fcbV+4T9EaXwa82+z018/6f2jj0l8f6cc1Jpm1/rlufRXnG22iGpIPCDNCoXAlSFwJ53v7KiU5HOLRPyn8/Y"
    "nFPlO/78IW7stX60LTbDXBC+iC9sJCENDsBp/3/wBE81rBxDc4xE5fIz6C1aEIBL2NKHL4QlMpCRQQSoobV/IuN5KchtDO0OlDNCXJUneR5ZMO"
    "vZrKQuRBKISuxISOWoz4eEaEfaHuxD7EvWIdnSiJ7EoNpHCG6N5VCjgSggkKhITNFtnEsSNtlhoX7L9j2wjbIiUOuBuaGXwQSEhBKmhLsajqEM"
    "TI6vRJISIliGtm+WPovNISEhFiEvJCYSykaPljdH4TCEoJCCVLBP2J4oplTlwi8cjflcpCWUJCU2bFwW6EofZs0Xxfml2S6EjRKaI2LjWIXKws"
    "PyjEhI+hRhVsg/gg3cP8f//EACkQAQACAgEEAgEFAQADAAAAAAEAESExQRBRYXGBkaEgMLHB0fBA4fH/2gAIAQEAAT8QqJKlSpUqV0JAr3KlSi"
    "MBKlfsOuhLvoFwBNwKgZhmVbgXqUQLgQowZO0C2iaKgYWZMKf+cs9SglXAvoEsGNjiADAgLqFDE7sA9E3glPuWeIFagkz/AOU31t30DvKgVFgA"
    "4lm4ECoEDghSAc/VwWeAgNIU3N6g7zN+v2K/XXWup1czUWVKJSwKgWwLhTMC2iVsCyBxAcwIDMv5S3LuBxKM8wL6gUSu8Bf27/dXoJgBAuaIQF"
    "wcuYF6gpAuuJtlBBcC9TwSjcC5QJawKmoPbCzhr/xbly+lmWyVUIqBUWQqJtAqBAuGKhGmdQHSUIECckD6lcBApzCzkqV+mutdalda61F630oz"
    "0Cgm/MKl+ZVYCcjuBnBNEC8uodkKMcwA3Nh1CmiFduYHtAJXeUwBglGXfaMD4m37p+hel3PxMntArUC2vuUBKuDUEy7lnUFEEzDUCFsC8EqtZZ"
    "zv1AVgUeYW8VABrM15YcmpZQSoeIAe4Fxb/wDAW+n56Bq9Sq3UB9Sq8svfMCwB5gn1A8QO8C4FTuQX4IXgFEKV/Mb0lUYIJYMYhXE0qQsl2ECo"
    "EaVEZVfvrUVeggQxgODbOVJWLghv6lrsX0FOWGWiBtMuIEKPcMrfqA+CAwCdyb1KtwtAvEK+WdwlRNsPBO50DP6yYOtdFqLiBii2ragrRTs3Nw"
    "LioHCG9ECuI+pcsyzsQrAvoeyGfUpuguAe4gsg6tqbhR2bqBR5gXMPcLbiQAMQf8yu0MsyrgUdDLUCv13+lai8wwEVZRMD3DXLQZSBXhp98oGt"
    "6rHna6tgmPcwPyncZ+bwe0VH28exDJxXiHJBipeYHad+FvBDBBe4CwKmW4DGglZXHn8xPo7ILuD5cwv0o8QvxJb7QAX8ile6gqzXjDjhE4mWoA"
    "PPeCt/UXipk0ylgV5hbxAqcwtMNQP216PELmKEyoQ9omqGz8IRoWWI2I5JgKN4LT4gbgMIGwtO0N77zizVYYGIWcQEA2ssrH5gCVfiGsQOTAuL"
    "RuoWtij7Nqccj9wIO1nQMV/yjiKiK2rlWXQi9Hdb/wB+IYZIPa9vQV7QcIAzLe0MsbljMMQ9JriVW4WgVBLjXLBWDL+xXRa6XAc4FhjEy63D3b"
    "9QKZTAXeLjBK8uf/X+JV7yIDq09HfpAtChRDSKKvGQh/OTOvSDvSNU9E/iUVHkj6Q+5WF+7fwIqGO/9whC8aoH2n5gvJik+yYPLa7NUFpXyv8A"
    "YAK+iJvoVKNWA48FjdgoFRy5768fzAPebZmkCkKh8z90ShMUuEBWujV+5R7gXMIc2BNhwSuDXeP59/sLF6Xc2EEKxh3gqVAQ7DQfQRYtw0TRc2"
    "5Zit+niIg1WG7usfa5UD+6VgdgdiERzHlxXdvbG4R6Y1df3SHCDgghiB92/hmKbTaNvdZp9VHSQtH29iE8wC8xG61BW7mmW6zmi/5ZuIaf9GpS"
    "3UATKwUQO8CBXuVnzKS3LAX1LalcfrXoZ6mTcFiwB3BX8Sz/AJL/AOzLKG9xY4Tlbh8rNmZspmNzMu/iYXMu1ADLmeeb84mKcV14mdbBLOpqjv"
    "mzv++IQSij6X/aGjEz3NY5gV7gX0H2gPeZPfEyF+5XBM/n9S9NnQeEKalL8QxpZ+Nb+pafhfxNpVZY6LZXglD5hmbl6m5T56ezMZlYzyyi25bf"
    "EyNR78xS2UlSipwXf/MEQYfsJ/cFdKhARB2IFTLMHmFnUDggVrff9FxemtzELPaBUGPEqAQUfmU/ufBv6T6lJmWcwRc/MrNx3mUrmWXm5vm5uY"
    "3JMjTMW5syR804lKI3PM2dDDcvu9f5jGBg+sf9QYHUO0ECvcpzGR4mCBjt4mLP5gv1OxKH9C/oyZg1jmFssFjk1WNxNrQPAFV7oJy+DBLcCH/e"
    "oI5zM9riB4QLabhN5l95xK1zUC2m5Y3PNNuYbdJAvcx7jOhxKfMqOqmMJ9pA3yCj/JFGKaGNoPIIeDvDCoQXgh35ZbGHxDS34lZlPmGlwKc1Cl"
    "YlX1XosBZQIFtQBNqjjBnxHYlVmHpZgzC/HnJ+MQTsrXY4Jl3MSz0oJt69caZXzcqvMp5nNqXC8S1puK+kt4lRqponYJU6haqpk8XJ3OSEaIbV"
    "/DsECPSJ4QUUFSx6Zwn2wU+YLcQpCLHjozXS2BULeIAELlXxBq3JAsjTrHWeHFdoYMzkfOD+5XzN2SYWVDTKeY0Mquj3M7NS5q7gHMzrZXbcWx"
    "cybZSdKzjpsTNeumhqZ3D9fc/h+5RUAGgmn0H0ko+Cc+iFPUbwIYAagVRnzBP+wKMSqlm4W4jFuGZTnqG4oTN2IBHDMybSJnarw/VzI+Er1xOQ"
    "su5lg5+Zl3iGG5lq4liYeWI3awTTLDDqVRN2IL5nd3MpzKFmjbDvv06DMu9yyLVEEeN3rn8Q8iYRlOvoT8paTCZbZdd64hb6gSrYHBD5y3mdiM"
    "IEKWBUC5VE28vmBU3uY6FaIFY4Jhb0fn8IJLpa1NvaW6m8uoRmqYBFtmKEva8FVGCJb4AN4nxAcZtLqXYyUOOETtKB7y+4kPBKuLi8E5O9DQun"
    "nIY5UIu8Lu+AVATXN8BgsQxgxteG7xYGOir4lFYuWcTBqJivneEH5hgJyXCnlmbzCzDHlnZBcEFHSPDEC8Es+oFQLgSqgph6I+TOE4dUD5ISSg"
    "zgB/U57jt56daqJbMt2bBFO8tdqt4FT5Bialdkz7psHyW+46ubgUqgbzBUjJ/TGMLPJLDpKO33eDzAYaKyJzKsViAoJFeABfKj6lBElB9gFPQj"
    "8QGTAtnqUkTEetRRlYQMmR+hf3H5gB9QXqUYPuFmiYS1twQLyahm/qbMwLh2Ym4QGZTP/olB/ktO0CjHEqo3LcRdiy+oYNsf8G5UOZRyzyMxbl"
    "v+zPtj6TcHmsC64DYYyTMHspjwIB8sSiTl3hbcrXxQERcxBYhS0jhJiWnRalx5OzpPMDU/IU133HhdW74hxhQDABQEf0lex0qPT8D6bRsYTjUE"
    "HkCL6YtxnIbvIq+U2mMFwyqup42pn7ssrGZXu5SRntZ3wH/I2jpzBRBcKHmYLdxdoJxmVWjMrUrGdSrfEMIGYFuJ4syg8wpVwL8QtqU7lUZnDR"
    "PxBXmVnCHkRn3zBmGXw8y83LV7ieneaoPpTsAJ+Ro+ZYdcDDyWbnffsybodqisrkprAHdh1SfoC9MDvv3JcZbRHjVeoxgPLg2AL5ED8DZLkxFl"
    "QTTiaMZ6PhgUXcPnBj3xDY7c91H5EXsgiragVx9wOH3PHUMMfcDsSkhy5gl8TwZmmCiuBxAhL3BPEogZmWoH6Qpn3mT8ZihQapo9z/Sbp3phcx"
    "S6Y/fEb2xOMjxwunvM5JwL+7CL5wzPES8PcAB85TiorK7NT7oIvmr7zP8AsLb7kAfNXEVu5Q3LangmK4jLtQDQmnNxi8oPZ/wh6QK2/wBYUVq4"
    "vgQBg1KN67QUSr8SvqVmjM3/AMw6CluCVC0qBUt9dCjbC28QOCYD6mBSm1Jr/P48awcBwdPyfxAvAxebv8y5W0nllzLG2XnieKHRKYZqG45lWo"
    "TLnvMfSvZzzD2JdFEYz2WD57wkVMBeV/6v7mh3o4a0+PzoQLgWd/EpcZZWuWFAuVf+QL9QrniAVKuowJ7hTcq58Qrl3AuFMSsLuXEACqi0yRA6"
    "WUsIeRB+IHTxkvrwLQ8MMlMXu/EIJhwjtdmPUTDbllXE5uhbWJdOxLOMTBqV+pSGJ3yWTWViUMx8IZuNcAaOV7EGi1Bv0R6vJCfuLy8kd/qhuU"
    "e1X5jmiBRMmIA8sSss5EPHMwgb6MqvMrMBYFQd/qBZKrUdy77QLY3P/rKsnM1CdcY3VrPZHunsQgVkWnZTYHnGb5IyTDs1Gqg2bI4xmPPviYj6"
    "lsw66dddpjOYj6lHEDbLHMqpdHLobYgejgaJaUKwUCm1LrHLogtTsIXDHoHYDumJzA5h8EHaFLrL6mS2WGvmepX6RsqAK5gcsPEPe/Ms1qFb4n"
    "lldyFs8T0mUOYKAPh3lzdPYlJiArTnyD+oYUWklZVw8n+QUErwnVMnRCHKjXTvxPHDFEWKbfuW9X0n+x25OWJwRdGXwvjxzCtotgKuXNl6t1TE"
    "UXLKXmd3UF4EDt9wa8TBrEqzpUrqU3BfMrtCkseIAln+Qh6zEo8zJkm14DsRLveGoQSat8WuuhfocNYZLUNjKwvK1n6ZepDCYJFDN38kCB/sIh"
    "KJpG5bmsdDDrPRu4z0NTWIqMRYUA5WD0HwYPuGo69YhNCNAZVgkRKNx5f8olHGr8Vr8Ij13QyxVFSjiDtllVvUDlg7QtioB5/qGJfS+gZxDluH"
    "0hiKuSeCGX9wlXA7Eu3mCjBl2yr6AJ4lp4ht80mBeVOPPHZg/p19yXK8Pwso05BpOJbuF7d+UqBQ8P7JdVw94bIbzDsXPFpd/uT/AA6pWfzoJS"
    "B4f7F7R3Vwtv8AMXEt8e/RzB6uwW+wufEPcskRpPxbO5XdgAYK8SjiBmiBRnK8QbvMsxBmj7gCLnrUrMojqVi4F4lMMMSg7dKKzBepT67zRjBN"
    "s5klLqEUN94byhl9OIxjD6UCvkpb4JorXQGs4h40w2XtwSUPiUNpKZ5kMQsi9skqM+Q/zWV4CwfXszyPyFTymB4+bTs68QELiX2mw4htwYmCn5"
    "nLfzCp2INOxDRxFX9bBKBAhaVUC4FTY4ghYqZlz2IH1KqWepQYmkscYxiJQ+wxSiZaNERAicARgIBYtDv/AMxGMzokRppA8jTCgO6tP0T7MZH8"
    "Mr2y8Q/mDIbZqvhmkf0V9cfmBiru/wDL+BMcfLxPzV8CbGVgvkX4h7GYB1Dkhs4mHFEMsnxDZf1C7cumL1f0sPtPsnMyh2CWwV2uKKrnAgX6jK"
    "xmLGOmgIE77/JHuO0ilCmAaFgBwUAeCKgFvYIGuzyM/Uwbdc47DPgFl4pHaLyN/Y55OolVolVtZ7oiLAPRUvuX7Limh8CI1iEcQjRKBioZgPmB"
    "WDcppZZZglgr33gMuehb63+lYwpubh3QFcSrj5lVHJLctQy1KVmXK+4k5GpjojZGbPDY4GVZKcVAyKt/DGH4c5Q8UofMW2zAQvOF+X0mFjmSHY"
    "aHgBCpiHtwQZV7QAEAW4INYKh8wpC2Vogi4x5gL1bCjvMEF6wQpFj+j6ldFblddsCpZ6lJXHaVFWmWoZQjb4idDvi+neI7QKWHnJGPJ3omrEPC"
    "syjBKYXanZ3KfLKcu+0EwA4lgrcKmdxM1iCbrXeBGbb9TLbqGI56BcrrXXf6LrHE7ufEFRw4guBRAf8A3OIDWYTJhRlmUx2jh2hfWu8L/wCzfU"
    "PrC2An/tQPqf8A0lcD5hpjLA+HdlKdiBeCDNEeULC4HygfLCm4vTf7PMWD0H35g9dLWYcwjOYHfM8yzAhX3COZwcEL+u0KOxADUH6Qr4IbM7uI"
    "eohhQUSneJgXiA7QOCBTW3tD7QVr5WWdQRUOl9Vn11vqsddaxfE3Am4GcSjmbgcdC8ta4lGtz5WAZgKc5Yw39IVerYbHLBTCBXuX7+pnnggQYt"
    "njbLnOJy4IZUa7yhrUpVuAmDsRomXrUr9LDo6gZmCbZqCagDzAuB9QJUqYmdx3LqA0YhsAwfcBwCwTUA6qGaPmUQCBeDLCHdn394AKrEq+MQTm"
    "BM4uVy12gTywyt44lcv10X+g/StdGbxLel5Oq7lUeIECVDG4doI9yrbAvwT4ZgZ12nwIAQt4IDT7n0QPqWYMEKNTLm6lYuFv+Q7IFc5eIt53Ox"
    "ApxuLUKbz1vzDpcvotS7jqXLI7631qEqiG5ZC5icHMM5XstgA53Dk/iVqPeS2B/wBUCBXvtBq4PglZbDcC9wJx8wOK+Zy8ynwcyvqaj1uHVYZj"
    "OZqLf7JaACBmYbdwt6h4T7O84yvcCnGfMBueujUPtA+4Yty9EEYHaUOYGb4lWFYrvDIfxCm/qVzF6jmLDfSujNJdS4n7QmWpTl3O7Amp0TD2IF"
    "2BjvChgnwIAqBcCWMagrB9xlHiAFQzzUoDdsFbhBPbKPLDEXpcX9C761cMEahUf2hE8SjW5scwtKXMCGfqZPaGDEs3AGGVcqK0uCBZgohfMNwL"
    "YZwah2qWMC4YGjqtQ6B0piVBroXxCLX7qvghwIzxbAGAthQusxbttYHifZDtlalVLW2CTBKd5YXdH5IRa5xC2hCEmWT4gncSUkpjBFoHiUynqF"
    "IphDlLS3RYlniXlu0s8S0tLS0//9k="
)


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


if __name__ == "__main__":
    ft.app(target=safe_main)
