// Compatible with main.py 0.9.1 make_backup/read_backup/restore_backup.
// Password-encrypted, manually transferred files; no plaintext history on a broker.
import { zipSync, unzipSync } from "fflate";
import * as C from "./crypto.js";

const MAGIC = C.bytes("CCBAK1\n");
const MAX = 50_000_000,
  EXPANDED_MAX = 80_000_000;
const nick = (value) =>
  typeof value === "string" && /^[a-z0-9]{3,32}$/.test(value);
const id = (value) =>
  typeof value === "string" && /^[A-Za-z0-9]{8,64}$/.test(value);
const peer = (value) =>
  nick(value) ||
  (typeof value === "string" && value[0] === "#" && id(value.slice(1)));
const safeName = (value) =>
  typeof value === "string" &&
  /^[A-Za-z0-9._-]{1,160}$/.test(value) &&
  ![".", ".."].includes(value);
const record = (value) =>
  value && typeof value === "object" && !Array.isArray(value);
const parse = (value) =>
  typeof value === "string" ? JSON.parse(value) : value;
const validKey = (value) => {
  try {
    return typeof value === "string" && C.un64(value).length === 32;
  } catch {
    return false;
  }
};
function boundedRows(value, label) {
  if (!Array.isArray(value) || value.length > 100000)
    throw Error("Некорректный раздел копии: " + label);
  return value;
}
export async function encodeBackup(data, files, password) {
  if (password.length < 12 || password.length > 256)
    throw Error("Пароль копии: от 12 до 256 символов");
  const entries = { "data.json": C.bytes(JSON.stringify(data)) };
  let size = entries["data.json"].length;
  for (const [name, raw] of Object.entries(files)) {
    if (!safeName(name) || !(raw instanceof Uint8Array))
      throw Error("Некорректное вложение");
    size += raw.length;
    if (size > EXPANDED_MAX)
      throw Error("Копия слишком большая (до 80 МБ без сжатия)");
    entries["cache/" + name] = raw;
  }
  if (entries["data.json"].length > 10_000_000)
    throw Error("Слишком много сообщений в одной копии");
  const packed = zipSync(entries, { level: 6 });
  if (packed.length > MAX - 8192)
    throw Error("Копия слишком большая (до 50 МБ)");
  const salt = C.random(16),
    nonce = C.random(12);
  const params = {
    kdf: "scrypt",
    n: 32768,
    r: 8,
    p: 1,
    salt: C.b64(salt),
    nonce: C.b64(nonce),
  };
  const header = C.bytes(JSON.stringify(params)),
    length = new Uint8Array(4);
  new DataView(length.buffer).setUint32(0, header.length);
  const key = await C.derive(password, params);
  try {
    return C.concat(
      MAGIC,
      length,
      header,
      await C.aes(key, "encrypt", nonce, packed, C.concat(MAGIC, header)),
    );
  } finally {
    key.fill(0);
    packed.fill(0);
  }
}
export async function decodeBackup(raw, password, owner) {
  if (
    !(raw instanceof Uint8Array) ||
    raw.length > MAX ||
    raw.length < MAGIC.length + 4 + 16 ||
    !MAGIC.every((b, i) => raw[i] === b)
  )
    throw Error("Это не копия CatChat .ccbak или файл слишком большой");
  const off = MAGIC.length,
    n = new DataView(raw.buffer, raw.byteOffset + off, 4).getUint32(0);
  if (n < 2 || n > 4096 || off + 4 + n + 16 > raw.length)
    throw Error("Повреждённый заголовок копии");
  const header = raw.slice(off + 4, off + 4 + n),
    params = JSON.parse(C.text.decode(header));
  if (
    !record(params) ||
    C.un64(params.salt).length !== 16 ||
    C.un64(params.nonce).length !== 12
  )
    throw Error("Неверный формат ключа копии");
  const key = await C.derive(password, params);
  let packed;
  try {
    packed = await C.aes(
      key,
      "decrypt",
      C.un64(params.nonce),
      raw.slice(off + 4 + n),
      C.concat(MAGIC, header),
    );
  } catch {
    throw Error("Неверный пароль копии или файл повреждён");
  } finally {
    key.fill(0);
  }
  let total = 0,
    count = 0;
  let entries;
  try {
    entries = unzipSync(packed, {
      filter(entry) {
        if (
          ++count > 5000 ||
          !Number.isSafeInteger(entry.originalSize) ||
          entry.originalSize < 0
        )
          throw Error("Слишком много файлов в копии");
        total += entry.originalSize;
        if (
          total > EXPANDED_MAX ||
          entry.originalSize > MAX ||
          (entry.name === "data.json" && entry.originalSize > 10_000_000)
        )
          throw Error("Копия превышает безопасный размер");
        if (
          entry.name !== "data.json" &&
          !(entry.name.startsWith("cache/") && safeName(entry.name.slice(6)))
        )
          throw Error("Небезопасный путь внутри копии");
        return true;
      },
    });
  } finally {
    packed.fill(0);
  }
  if (!entries["data.json"]) throw Error("В копии нет данных переписки");
  const data = JSON.parse(C.text.decode(entries["data.json"]));
  if (!record(data) || data.v !== 1 || data.owner !== owner)
    throw Error("Копия принадлежит другому аккаунту или имеет другой формат");
  const files = Object.fromEntries(
    Object.entries(entries)
      .filter(([name]) => name.startsWith("cache/"))
      .map(([name, bytes]) => [name.slice(6), bytes]),
  );
  return { data, files };
}
export function exportHistory(vault, owner, version) {
  const files = Object.create(null);
  const messages = vault.messages.map((m) => {
    let path = null;
    if (m.data) {
      const ext = String(m.filename || "")
        .split(".")
        .at(-1)
        .toLowerCase()
        .replace(/[^a-z0-9]/g, "")
        .slice(0, 5);
      const name =
        m.id +
        "." +
        (ext ||
          (m.type === "image" ? "jpg" : m.type === "voice" ? "webm" : "bin"));
      if (!id(m.id)) throw Error("Некорректный ID сообщения");
      files[name] = C.un64(m.data);
      path = "cache/" + name;
    }
    return {
      id: m.id,
      peer: m.peer,
      sender: m.from,
      type: m.type,
      text: m.text || "",
      file_path: path,
      filename: m.filename || null,
      ts: m.ts,
      status:
        ["pending", "sent", "delivered", "read"].indexOf(m.status) < 0
          ? 0
          : ["pending", "sent", "delivered", "read"].indexOf(m.status),
      is_read: m.read ? 1 : 0,
      meta: JSON.stringify({
        ...(m.transferMeta || {}),
        ...(m.reply ? { reply: m.reply } : {}),
      }),
      edited: m.edited ? 1 : 0,
      reactions: JSON.stringify(m.reactions || {}),
    };
  });
  const contacts = Object.entries(vault.contacts).map(([name, c]) => ({
    nick: name,
    name: c.name || name,
    enc_pub: c.enc_pub,
    sign_pub: c.sign_pub,
    bio: c.bio || "",
    avatar_path: null,
    updated: C.now(),
  }));
  const groups = Object.entries(vault.groups).map(([gid, g]) => ({
    id: gid,
    name: g.name,
    owner: g.owner,
    members: JSON.stringify(g.members),
    created: g.created || C.now(),
    rev: g.rev || 0,
  }));
  return {
    data: {
      v: 1,
      owner,
      app: version,
      ts: C.now(),
      messages,
      contacts,
      groups,
      chats: vault.peers.map((p) => ({ peer: p, created: C.now() })),
      gifs: [],
    },
    files,
  };
}
// Prepare on a clone and commit only after explicit user confirmation. Existing rows win.
export function mergeHistory(vault, imported, owner) {
  const { data, files } = imported;
  if (data.owner !== owner) throw Error("Копия другого аккаунта");
  const next = structuredClone(vault),
    ids = new Set(next.messages.map((m) => m.id));
  let added = 0,
    duplicates = 0,
    missingFiles = 0;
  for (const c of boundedRows(data.contacts || [], "contacts")) {
    if (
      !record(c) ||
      !nick(c.nick) ||
      !validKey(c.enc_pub) ||
      !validKey(c.sign_pub)
    )
      throw Error("Некорректный контакт в копии");
    const old = Object.hasOwn(next.contacts, c.nick)
      ? next.contacts[c.nick]
      : null;
    if (old && (old.enc_pub !== c.enc_pub || old.sign_pub !== c.sign_pub))
      throw Error("Ключ @" + c.nick + " отличается. Импорт остановлен.");
    // A backup's public key pins are NOT a fabricated signed registry profile.
    if (!old)
      next.contacts[c.nick] = {
        username: c.nick,
        name: String(c.name || c.nick).slice(0, 80),
        bio: String(c.bio || "").slice(0, 300),
        enc_pub: c.enc_pub,
        sign_pub: c.sign_pub,
        _backup: true,
      };
  }
  for (const g of boundedRows(data.groups || [], "groups")) {
    const members = parse(g.members);
    if (
      !record(g) ||
      !id(g.id) ||
      !nick(g.owner) ||
      !Array.isArray(members) ||
      members.length > 30 ||
      !members.every(nick) ||
      !members.includes(owner) ||
      !members.includes(g.owner)
    )
      throw Error("Некорректная группа в копии");
    if (!Object.hasOwn(next.groups, g.id))
      next.groups[g.id] = {
        name: String(g.name || "Группа").slice(0, 80),
        owner: g.owner,
        members: [...new Set(members)],
        rev: Number.isSafeInteger(g.rev) && g.rev >= 0 ? g.rev : 0,
        created: Number(g.created) || C.now(),
      };
  }
  for (const m of boundedRows(data.messages || [], "messages")) {
    if (
      !record(m) ||
      !id(m.id) ||
      !peer(m.peer) ||
      !nick(m.sender) ||
      !Number.isFinite(m.ts) ||
      m.ts < 0 ||
      !["text", "image", "gif", "video", "voice", "file", "service"].includes(
        m.type,
      )
    )
      throw Error("Некорректное сообщение в копии");
    if (ids.has(m.id)) {
      duplicates++;
      continue;
    }
    if (m.peer.startsWith("#") && !Object.hasOwn(next.groups, m.peer.slice(1)))
      throw Error("В копии отсутствует группа сообщения");
    if (!m.peer.startsWith("#") && ![owner, m.peer].includes(m.sender))
      throw Error("Неверный отправитель в личном чате копии");
    const meta = parse(m.meta || {}),
      reactions = parse(m.reactions || {});
    if (!record(meta) || !record(reactions))
      throw Error("Повреждены метаданные сообщения");
    let raw = null;
    if (m.file_path) {
      const name = String(m.file_path).split(/[\\/]/).at(-1);
      if (!safeName(name)) throw Error("Небезопасное имя вложения");
      raw = Object.hasOwn(files, name) ? files[name] : null;
      if (!raw) missingFiles++;
    }
    let reply;
    if (record(meta.reply) && id(meta.reply.id) && nick(meta.reply.sender))
      reply = {
        id: meta.reply.id,
        sender: meta.reply.sender,
        preview: String(meta.reply.preview || "").slice(0, 120),
      };
    next.messages.push({
      id: m.id,
      peer: m.peer,
      from: m.sender,
      type: m.type,
      text: String(m.text || "").slice(0, 10000),
      filename: String(m.filename || "file").slice(0, 160),
      data: raw ? C.b64(raw) : null,
      ts: m.ts,
      status: ["pending", "sent", "delivered", "read"][m.status] || "pending",
      read: Boolean(m.is_read),
      edited: Boolean(m.edited),
      reactions: Object.fromEntries(
        Object.entries(reactions).filter(
          ([key, value]) =>
            nick(key) && typeof value === "string" && value.length <= 32,
        ),
      ),
      reply,
      imported: true,
      missingFile: Boolean(m.file_path && !raw),
      transferMeta: meta,
    });
    ids.add(m.id);
    added++;
    if (!next.peers.includes(m.peer)) next.peers.push(m.peer);
  }
  for (const chat of boundedRows(data.chats || [], "chats"))
    if (
      record(chat) &&
      peer(chat.peer) &&
      (!chat.peer.startsWith("#") ||
        Object.hasOwn(next.groups, chat.peer.slice(1))) &&
      !next.peers.includes(chat.peer)
    )
      next.peers.push(chat.peer);
  return { vault: next, added, duplicates, missingFiles };
}
