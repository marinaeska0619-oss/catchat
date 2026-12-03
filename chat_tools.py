"""CatChat 1.0.0 local organization/search tools. No networking or account keys.
Native state uses the existing device SQLite; web state uses its encrypted vault.
Nothing here claims cross-device history/settings synchronization.
"""
import json
import re
from datetime import datetime

FEATURES = [
    "Закрепление чатов", "Любимые чаты", "Архивирование чатов", "Фильтр архива", "Фильтр любимых",
    "Фильтр закреплённых", "Фильтр групп", "Фильтр личных чатов", "Пометка непрочитанным", "Без звука для чата",
    "Локальные названия чатов", "Личные заметки к чату", "Цветовая метка чата", "Папка чата", "Фильтр по папке",
    "Сортировка по имени", "Сортировка по непрочитанным", "Старые чаты первыми", "Недавно открытые чаты",
    "Избранные сообщения", "Поиск по избранным", "Галерея фотографий", "Галерея видео", "Список голосовых",
    "Каталог документов", "Каталог ссылок", "Фильтр типа сообщения", "Фильтр отправителя", "Поиск от даты",
    "Поиск до даты", "Расширенный поиск текста и имён файлов", "Переход к результату", "Копировать цитату с автором",
    "Кто поставил реакции", "Подробности сообщения", "Выбор нескольких сообщений", "Копировать выбранное",
    "Экспорт выбранного в TXT", "Удаление выбранного только здесь", "Экспорт чата в TXT", "Сохранение быстрых ответов",
    "Вставка быстрых ответов", "Статистика переписки", "Плотность интерфейса", "Размер текста для чата",
    "Ширина сообщений", "Скрытие аватарок в переписке", "Режим фокуса", "Уменьшение анимаций", "Счётчик черновика",
]


def ensure_tools(value=None):
    value = value if isinstance(value, dict) else {}
    for key, default in (("chats", {}), ("bookmarks", []), ("templates", []), ("recent", []), ("appearance", {})):
        if not isinstance(value.get(key), type(default)):
            value[key] = default
    return value


def chat_options(tools, peer):
    tools = ensure_tools(tools)
    if not isinstance(tools["chats"].get(peer), dict):
        tools["chats"][peer] = {}
    return tools["chats"][peer]


def visit_chat(tools, peer):
    tools = ensure_tools(tools)
    tools["recent"] = ([peer] + [p for p in tools["recent"] if p != peer])[:12]


def filter_chats(peers, tools, names, unread, latest, query="", mode="all", folder="", sort="recent"):
    def options(p):
        return chat_options(tools, p)
    def visible(p):
        o = options(p)
        if query.lower() not in (names.get(p, p) + " " + p + " " + o.get("alias", "")).lower():
            return False
        if bool(o.get("archived")) != (mode == "archive"):
            return False
        return ((mode != "favorites" or o.get("favorite")) and (mode != "pinned" or o.get("pinned"))
                and (mode != "groups" or p.startswith("#")) and (mode != "direct" or not p.startswith("#"))
                and (mode != "unread" or unread.get(p, 0) or o.get("unread"))
                and (not folder or o.get("folder", "").lower() == folder.lower()))
    def key(p):
        o = options(p)
        value = ((o.get("alias") or names.get(p, p)).lower() if sort == "name"
                 else -max(unread.get(p, 0), int(bool(o.get("unread")))) if sort == "unread"
                 else latest.get(p, 0) if sort == "oldest" else -latest.get(p, 0))
        return (not bool(o.get("pinned")), value, p)
    return sorted([p for p in peers if visible(p)], key=key)


def message_sender(m):
    return m.get("sender") or m.get("from") or ""


def message_links(m):
    return re.findall(r"https?://[^\s<>\"']+", m.get("text") or "")[:50]


def filter_messages(messages, tools, query="", kind="all", sender="", after="", before=""):
    result = []
    for m in messages:
        day = datetime.fromtimestamp(m["ts"]).strftime("%Y-%m-%d")
        if ((query and query.lower() not in ((m.get("text") or "") + " " + (m.get("filename") or "")).lower())
                or (sender and sender.lower().lstrip("@") not in message_sender(m).lower())
                or (after and day < after) or (before and day > before)):
            continue
        if kind == "bookmarks" and m["id"] not in tools["bookmarks"]:
            continue
        if kind == "links" and not message_links(m):
            continue
        if kind not in ("all", "bookmarks", "links") and m["type"] not in (
                ("image", "gif") if kind == "image" else (kind,)):
            continue
        result.append(m)
    return result


def transcript(messages, names=None):
    names = names or {}
    lines = []
    for m in messages:
        sender = message_sender(m)
        stamp = datetime.fromtimestamp(m["ts"]).strftime("%Y-%m-%d %H:%M:%S")
        text = m.get("text") or ("[" + m["type"] + "] " + (m.get("filename") or ""))
        lines.append(f"[{stamp}] {names.get(sender, sender)}: {text}")
    return "\n\n".join(lines)


def chat_stats(messages):
    return dict(messages=len(messages), media=sum(m["type"] in ("image", "gif", "video", "voice", "file") for m in messages),
                links=sum(len(message_links(m)) for m in messages), senders=len({message_sender(m) for m in messages}))
