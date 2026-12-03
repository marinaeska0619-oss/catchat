// CatChat 0.9.1 main.py wire format. Only the PUBLIC verification key is shipped.
import * as C from "./crypto.js";
import { ed25519 } from "@noble/curves/ed25519";

export const APP_VERSION = "0.9.1";
// esbuild replaces the test key at build time; never read a key from public-config/localStorage.
export const ADMIN_PUBLIC_KEY =
  typeof __CATCHAT_TEST_ADMIN_KEY__ !== "undefined"
    ? __CATCHAT_TEST_ADMIN_KEY__
    : "udflj+dtolRzi8A+7slzjicMHBQO/IkbE1cmhLeNEsA=";
export const ADMIN_TOPIC = "catchat/v3/admin/config";
export const RESERVED_NICKS = new Set([
  "admin",
  "administrator",
  "admins",
  "root",
  "catchat",
  "support",
  "moderator",
  "system",
  "official",
  "developer",
]);
export const defaults = () => ({
  rev: 0,
  maintenance: false,
  maintenance_text: "",
  registration_open: true,
  min_version: "",
  announce: null,
  bans: {},
});
export function bodyOf(cfg) {
  return Object.fromEntries(
    Object.entries(cfg).filter(([key]) => key !== "sig"),
  );
}
// Python json.dumps(sort_keys=True) orders even all-numeric nick keys lexically.
// Sorting into a JS object then JSON.stringify would silently reorder those keys.
export function canonicalConfig(value) {
  if (Array.isArray(value))
    return "[" + value.map(canonicalConfig).join(",") + "]";
  if (value && typeof value === "object") {
    const compare = (a, b) => {
      const left = Array.from(a, (c) => c.codePointAt(0)),
        right = Array.from(b, (c) => c.codePointAt(0));
      for (let i = 0; i < Math.min(left.length, right.length); i++)
        if (left[i] !== right[i]) return left[i] - right[i];
      return left.length - right.length;
    };
    return (
      "{" +
      Object.keys(value)
        .sort(compare)
        .map((key) => JSON.stringify(key) + ":" + canonicalConfig(value[key]))
        .join(",") +
      "}"
    );
  }
  return JSON.stringify(value);
}
export async function verifyConfig(cfg, publicKey = ADMIN_PUBLIC_KEY) {
  return Boolean(
    cfg &&
    typeof cfg === "object" &&
    !Array.isArray(cfg) &&
    cfg.type === "catchat-admin" &&
    Number.isSafeInteger(cfg.rev) &&
    cfg.rev >= 0 &&
    typeof cfg.sig === "string" &&
    (await C.verify(publicKey, cfg.sig, C.bytes(canonicalConfig(bodyOf(cfg))))),
  );
}
export function normalize(cfg) {
  const out = { ...defaults(), ...cfg };
  out.bans =
    out.bans && typeof out.bans === "object" && !Array.isArray(out.bans)
      ? out.bans
      : {};
  out.announce =
    out.announce &&
    typeof out.announce === "object" &&
    !Array.isArray(out.announce)
      ? out.announce
      : null;
  return out;
}
export async function adminIdentity(password, publicKey = ADMIN_PUBLIC_KEY) {
  const seed = await C.derive(
    password,
    { kdf: "scrypt", n: 32768, r: 8, p: 1 },
    C.bytes("catchat-admin-v1"),
  );
  const pub = C.b64(ed25519.getPublicKey(seed));
  if (pub !== publicKey) {
    seed.fill(0);
    throw Error("Неверный пароль администратора");
  }
  const ident = { sign_priv: C.b64(seed), sign_pub: pub };
  seed.fill(0);
  return ident;
}
export async function signConfig(cfg, ident) {
  const body = { ...bodyOf(cfg), type: "catchat-admin" };
  return { ...body, sig: await C.sign(ident, C.bytes(canonicalConfig(body))) };
}
export const isBanned = (cfg, nick) =>
  typeof nick === "string" && Object.hasOwn(cfg.bans || {}, nick);
export function versionTuple(value) {
  const parts = String(value || "")
    .trim()
    .split(".")
    .slice(0, 3)
    .map((x) => Number(x.match(/^\d+/)?.[0] || 0));
  return [...parts, 0, 0, 0].slice(0, 3);
}
export function olderThan(current, minimum) {
  const a = versionTuple(current),
    b = versionTuple(minimum);
  for (let i = 0; i < 3; i++) if (a[i] !== b[i]) return a[i] < b[i];
  return false;
}
export function blockedReason(cfg, nick, version = APP_VERSION) {
  if (isBanned(cfg, nick))
    return {
      kind: "ban",
      title: "Аккаунт заблокирован",
      text: `Администратор заблокировал @${nick}. Причина: ${String(cfg.bans[nick]?.reason || "нарушение правил")}`,
    };
  if (cfg.min_version && olderThan(version, cfg.min_version))
    return {
      kind: "update",
      title: "Нужно обновить CatChat",
      text: `Требуется версия ${cfg.min_version} или новее. Текущая веб-версия: ${version}. Обновите страницу после публикации новой сборки.`,
    };
  if (cfg.maintenance)
    return {
      kind: "maintenance",
      title: "Технические работы",
      text: String(
        cfg.maintenance_text ||
          "CatChat временно недоступен. Подключение восстановится автоматически.",
      ),
    };
  return null;
}
