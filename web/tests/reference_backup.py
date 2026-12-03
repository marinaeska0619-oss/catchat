"""Test-only backup/SQLite reference from main.py 2455bec, without executing Flet or using its MQTT configuration."""
import os, io, re, sys, json, struct, base64, hashlib, zipfile, threading, sqlite3, time, tempfile
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
PBKDF2_ITERATIONS = 200000
SCRYPT_N, SCRYPT_R, SCRYPT_P = 32768, 8, 1
APP_VERSION = "0.9.1"
CACHE_REL = "cache"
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

def pbkdf2(password, salt, iterations=PBKDF2_ITERATIONS, dklen=32):
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations, dklen)

def _kdf_params():
    return {"kdf": "scrypt", "n": SCRYPT_N, "r": SCRYPT_R, "p": SCRYPT_P}

def derive_key(password, rec, salt=None):
    """32-байтовый ключ из пароля по параметрам записи (scrypt или старый PBKDF2)."""
    salt = salt if salt is not None else b64d(rec["salt"])
    if rec.get("kdf") == "scrypt":
        n, r, p = int(rec["n"]), int(rec["r"]), int(rec["p"])
        if not (2 ** 10 <= n <= 2 ** 17 and 1 <= r <= 16 and 1 <= p <= 4):  # защита от «бомбы» в чужом профиле
            raise ValueError("bad scrypt params")
        return Scrypt(salt=salt, length=32, n=n, r=r, p=p).derive(password.encode("utf-8"))
    it = int(rec["iter"])
    if not (10_000 <= it <= 5_000_000):
        raise ValueError("bad pbkdf2 params")
    return pbkdf2(password, salt, it)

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
        """Последние limit сообщений чата (по возрастанию времени); before — только старше этого ts."""
        if before is None:
            sql, args = "SELECT * FROM messages WHERE peer=? ORDER BY ts DESC LIMIT ?", (peer, limit)
        else:
            sql, args = "SELECT * FROM messages WHERE peer=? AND ts<? ORDER BY ts DESC LIMIT ?", (peer, before, limit)
        return [self._decode(m) for m in self.all(f"SELECT * FROM ({sql}) ORDER BY ts", args)]

    def last_message(self, peer):
        return self._decode(self.one("SELECT * FROM messages WHERE peer=? ORDER BY ts DESC LIMIT 1", (peer,)))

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
        self.run("DELETE FROM messages WHERE peer=?", (peer,))

    def delete_chat(self, peer):
        self.run("DELETE FROM messages WHERE peer=?", (peer,))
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
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("data.json", json.dumps(data, ensure_ascii=False))
        for rel in sorted(rels):
            name = os.path.basename(rel or "")
            path = abs_path(rel)
            if _SAFE_FILE_RE.fullmatch(name) and os.path.isfile(path):
                z.write(path, f"cache/{name}")
    salt, nonce = os.urandom(16), os.urandom(12)
    rec = _kdf_params()
    key = derive_key(password, rec, salt)
    header = json.dumps({**rec, "salt": b64e(salt), "nonce": b64e(nonce)}).encode("utf-8")
    ct = AESGCM(key).encrypt(nonce, buf.getvalue(), BACKUP_MAGIC + header)
    return BACKUP_MAGIC + struct.pack(">I", len(header)) + header + ct

def read_backup(blob, password):
    """(data, {имя: bytes}). ValueError — не копия CatChat; InvalidTag — неверный пароль."""
    if not blob.startswith(BACKUP_MAGIC):
        raise ValueError("not a CatChat backup")
    off = len(BACKUP_MAGIC)
    (n,) = struct.unpack(">I", blob[off:off + 4])
    header_raw = blob[off + 4:off + 4 + n]
    header = json.loads(header_raw.decode("utf-8"))
    key = derive_key(password, header)
    plain = AESGCM(key).decrypt(b64d(header["nonce"]), blob[off + 4 + n:], BACKUP_MAGIC + header_raw)
    files = {}
    with zipfile.ZipFile(io.BytesIO(plain)) as z:
        data = json.loads(z.read("data.json").decode("utf-8"))
        for info in z.infolist():
            name = info.filename
            if name.startswith("cache/") and _SAFE_FILE_RE.fullmatch(name[6:]) and info.file_size < 50_000_000:
                files[name[6:]] = z.read(info)
    return data, files

def restore_backup(data, files):
    """Сливает копию с текущей базой (ничего не перезаписывает). Возвращает число добавленных сообщений."""
    for name, raw in files.items():
        if not os.path.exists(abs_path(f"{CACHE_REL}/{name}")):
            cache_write(name, raw)
    cols = ("id", "peer", "sender", "type", "text", "file_path", "filename", "ts", "status", "is_read", "meta",
            "edited", "reactions")
    added = 0
    for m in data.get("messages") or []:
        if not isinstance(m, dict) or not valid_msg_id(m.get("id")):
            continue
        row = [m.get(c) for c in cols]
        cur = store.run(f"INSERT OR IGNORE INTO messages({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                        [x if x is not None else (0 if c in ("status", "is_read", "edited") else None)
                         for c, x in zip(cols, row)])
        added += cur.rowcount
    for c in data.get("chats") or []:
        store.run("INSERT OR IGNORE INTO chats(peer, created) VALUES (?, ?)", (c["peer"], c.get("created") or time.time()))
    for c in data.get("contacts") or []:
        if valid_nick(c.get("nick")) and not store.get_contact(c["nick"]) and c.get("enc_pub") and c.get("sign_pub"):
            store.save_contact(c["nick"], c.get("name"), c["enc_pub"], c["sign_pub"], c.get("avatar_path"), c.get("bio"))
    for g in data.get("groups") or []:
        if not store.get_group(g.get("id", "")):
            store.run("INSERT OR IGNORE INTO groups(id, name, owner, members, created, rev) VALUES (?, ?, ?, ?, ?, ?)",
                      (g["id"], g["name"], g["owner"], g["members"], g.get("created") or time.time(), g.get("rev") or 0))
    for g in data.get("gifs") or []:
        store.run("INSERT OR IGNORE INTO gifs(path, ts) VALUES (?, ?)", (g["path"], g.get("ts") or time.time()))
    return added

if __name__ == '__main__':
    x = json.load(sys.stdin)
    with tempfile.TemporaryDirectory() as directory:
        def abs_path(rel): return os.path.join(directory, rel)
        def cache_write(name, raw):
            os.makedirs(abs_path('cache'), exist_ok=True)
            with open(abs_path('cache/' + name), 'wb') as f: f.write(raw)
        store = Store(abs_path('test.db'))
        if x['action'] == 'encode':
            restore_backup(x['data'], {name: b64d(data) for name, data in x['files'].items()})
            print(json.dumps({'blob': b64e(make_backup(x['password'], x['data']['owner']))}))
        else:
            data, files = read_backup(b64d(x['blob']), x['password'])
            count = restore_backup(data, files)
            repeat = restore_backup(data, files)
            print(json.dumps({'data': data, 'files': {name: b64e(raw) for name, raw in files.items()}, 'added': count, 'repeated': repeat}))
