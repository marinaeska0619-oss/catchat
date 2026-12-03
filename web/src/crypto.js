import { scryptAsync } from "@noble/hashes/scrypt";
import { x25519, ed25519 } from "@noble/curves/ed25519";

export const utf = new TextEncoder();
export const text = new TextDecoder();
export const bytes = (s) => utf.encode(s);
export const b64 = (a) => {
  let s = "";
  for (let i = 0; i < a.length; i += 8192)
    s += String.fromCharCode(...a.subarray(i, i + 8192));
  return btoa(s);
};
export const un64 = (s) => Uint8Array.from(atob(s), (c) => c.charCodeAt(0));
export const random = (n) => crypto.getRandomValues(new Uint8Array(n));
export const concat = (...arrays) => {
  const a = new Uint8Array(arrays.reduce((n, b) => n + b.length, 0));
  let off = 0;
  for (const b of arrays) {
    a.set(b, off);
    off += b.length;
  }
  return a;
};
export const now = () => Math.floor(Date.now() / 1000);
export const id = () =>
  Array.from(random(16), (x) => x.toString(16).padStart(2, "0")).join("");
export const canonical = (obj) => JSON.stringify(sort(obj));
function sort(v) {
  if (Array.isArray(v)) return v.map(sort);
  if (v && typeof v === "object")
    return Object.fromEntries(
      Object.keys(v)
        .sort()
        .map((k) => [k, sort(v[k])]),
    );
  return v;
}
export async function aes(key, mode, nonce, data, aad) {
  const k = await crypto.subtle.importKey("raw", key, "AES-GCM", false, [mode]);
  return new Uint8Array(
    await crypto.subtle[mode](
      { name: "AES-GCM", iv: nonce, ...(aad ? { additionalData: aad } : {}) },
      k,
      data,
    ),
  );
}
export async function derive(password, rec, salt = un64(rec.salt)) {
  if (rec.kdf === "scrypt") {
    const { n, r, p } = rec;
    if (
      !Number.isInteger(n) ||
      n < 1024 ||
      n > 131072 ||
      n & (n - 1) ||
      !Number.isInteger(r) ||
      r < 1 ||
      r > 16 ||
      !Number.isInteger(p) ||
      p < 1 ||
      p > 4
    )
      throw Error("Небезопасные параметры ключа");
    return scryptAsync(bytes(password), salt, {
      N: n,
      r,
      p,
      dkLen: 32,
      maxmem: 300 * 1024 * 1024,
      asyncTick: 10,
    });
  }
  if (!Number.isInteger(rec.iter) || rec.iter < 10000 || rec.iter > 5000000)
    throw Error("Неверный формат пароля");
  const k = await crypto.subtle.importKey(
    "raw",
    bytes(password),
    "PBKDF2",
    false,
    ["deriveBits"],
  );
  return new Uint8Array(
    await crypto.subtle.deriveBits(
      { name: "PBKDF2", hash: "SHA-256", salt, iterations: rec.iter },
      k,
      256,
    ),
  );
}
export async function identity() {
  const enc = random(32),
    sig = random(32);
  return {
    enc_priv: b64(enc),
    enc_pub: b64(x25519.getPublicKey(enc)),
    sign_priv: b64(sig),
    sign_pub: b64(ed25519.getPublicKey(sig)),
  };
}
export async function sign(ident, data) {
  return b64(ed25519.sign(data, un64(ident.sign_priv)));
}
export async function verify(pub, sig, data) {
  try {
    return ed25519.verify(un64(sig), data, un64(pub), { zip215: false });
  } catch {
    return false;
  }
}
export async function signProfile(profile, ident) {
  const { sig, _valid, ...body } = profile;
  return { ...body, sig: await sign(ident, bytes(canonical(body))) };
}
export async function verifyProfile(profile) {
  const { sig, _valid, ...body } = profile;
  return verify(body.sign_pub, sig, bytes(canonical(body)));
}
export async function createAccount(username, name, password) {
  const ident = await identity();
  const params = () => ({
    kdf: "scrypt",
    n: 32768,
    r: 8,
    p: 1,
    salt: b64(random(16)),
  });
  const auth = params();
  auth.hash = b64(await derive(password, auth));
  const blob = params();
  blob.nonce = b64(random(12));
  blob.ct = b64(
    await aes(
      await derive(password, blob),
      "encrypt",
      un64(blob.nonce),
      concat(un64(ident.enc_priv), un64(ident.sign_priv)),
      bytes(username),
    ),
  );
  const profile = await signProfile(
    {
      v: 3,
      username,
      name,
      auth,
      key_blob: blob,
      enc_pub: ident.enc_pub,
      sign_pub: ident.sign_pub,
      privacy: { hide_search: false },
      terms: { v: "1.1", ts: now() },
      ts: now(),
    },
    ident,
  );
  return { ident, profile };
}
export async function unlock(profile, password) {
  if (!(await verifyProfile(profile)))
    throw Error("Подпись профиля недействительна. Вход остановлен.");
  if (b64(await derive(password, profile.auth)) !== profile.auth.hash)
    throw Error("Неверный пароль");
  const blob = profile.key_blob;
  const raw = await aes(
    await derive(password, blob),
    "decrypt",
    un64(blob.nonce),
    un64(blob.ct),
    bytes(profile.username),
  );
  const ident = {
    enc_priv: b64(raw.slice(0, 32)),
    sign_priv: b64(raw.slice(32)),
    enc_pub: profile.enc_pub,
    sign_pub: profile.sign_pub,
  };
  // Prove that the recovered signing key matches the signed public profile.
  if (b64(x25519.getPublicKey(un64(ident.enc_priv))) !== ident.enc_pub)
    throw Error("Ключ шифрования аккаунта не совпадает");
  const proof = bytes("CatChat key check");
  if (!(await verify(ident.sign_pub, await sign(ident, proof), proof)))
    throw Error("Ключи аккаунта не совпадают");
  return ident;
}
export function frame(meta, data = new Uint8Array()) {
  const m = bytes(JSON.stringify(meta));
  const header = new Uint8Array(4);
  new DataView(header.buffer).setUint32(0, m.length);
  return concat(header, m, data);
}
export function unframe(raw) {
  if (raw.length < 4) throw Error("Повреждённое сообщение");
  const n = new DataView(raw.buffer, raw.byteOffset).getUint32(0);
  if (n > raw.length - 4) throw Error("Повреждённое сообщение");
  return {
    meta: JSON.parse(text.decode(raw.slice(4, 4 + n))),
    data: raw.slice(4 + n),
  };
}
const aad = (e) => bytes([e.from, e.to, e.id, e.type, e.ts].join("|"));
const signed = (e) =>
  bytes(
    ["CC3M", e.from, e.to, e.id, e.type, e.ts, e.eph, e.nonce, e.ct].join("|"),
  );
async function msgKey(priv, pub, eph, recipient) {
  const shared = x25519.getSharedSecret(priv, pub);
  const k = await crypto.subtle.importKey("raw", shared, "HKDF", false, [
    "deriveBits",
  ]);
  return new Uint8Array(
    await crypto.subtle.deriveBits(
      {
        name: "HKDF",
        hash: "SHA-256",
        salt: new Uint8Array(),
        info: concat(bytes("CatChat v3 msg"), eph, recipient),
      },
      k,
      256,
    ),
  );
}
export async function encrypt(ident, from, to, pub, type, plain, mid = id(), sentAt = now()) {
  const env = { v: 3, id: mid, from, to, type, ts: sentAt };
  const ephemeral = random(32);
  const eph = x25519.getPublicKey(ephemeral);
  const recipient = un64(pub),
    nonce = random(12);
  const k = await msgKey(ephemeral, recipient, eph, recipient);
  env.eph = b64(eph);
  env.nonce = b64(nonce);
  env.ct = b64(await aes(k, "encrypt", nonce, plain, aad(env)));
  env.sig = await sign(ident, signed(env));
  return env;
}
export async function decrypt(ident, env, pub) {
  if (!(await verify(pub, env.sig, signed(env))))
    throw Error("Подпись сообщения недействительна");
  const eph = un64(env.eph),
    recipient = un64(ident.enc_pub);
  const k = await msgKey(un64(ident.enc_priv), eph, eph, recipient);
  return unframe(
    await aes(k, "decrypt", un64(env.nonce), un64(env.ct), aad(env)),
  );
}
export async function control(ident, from, to, type, ref, status) {
  const e = { v: 3, type, from, to, ts: now() };
  if (type === "ack") {
    e.ref = ref;
    e.status = status;
  }
  e.sig = await sign(ident, controlData(e));
  return e;
}
export const controlData = (e) =>
  bytes(
    e.type === "ack"
      ? ["CC3A", e.from, e.to, e.ref, e.status, e.ts].join("|")
      : ["CC3T", e.from, e.to, e.ts].join("|"),
  );
export async function vaultKey(ident) {
  return new Uint8Array(
    await crypto.subtle.digest(
      "SHA-256",
      concat(un64(ident.enc_priv), bytes("CatChat browser vault v1")),
    ),
  );
}
export async function seal(key, data) {
  const nonce = random(12);
  return {
    nonce: b64(nonce),
    ct: b64(await aes(key, "encrypt", nonce, bytes(JSON.stringify(data)))),
  };
}
export async function unseal(key, data) {
  return JSON.parse(
    text.decode(await aes(key, "decrypt", un64(data.nonce), un64(data.ct))),
  );
}
export async function fingerprint(profile) {
  const raw = new Uint8Array(
    await crypto.subtle.digest(
      "SHA-256",
      concat(un64(profile.enc_pub), un64(profile.sign_pub)),
    ),
  );
  return Array.from(raw.slice(0, 16), (x) => x.toString(16).padStart(2, "0"))
    .join("")
    .toUpperCase()
    .match(/.{4}/g)
    .join(" ");
}
