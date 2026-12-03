// Isolated localhost only. Test build has a disposable compiled-in verification key.
import { chromium as playwright, expect } from "@playwright/test";
import { execFileSync } from "node:child_process";
import path from "node:path";
import fs from "node:fs";
import mqtt from "mqtt";
import { build } from "esbuild";
import * as A from "../src/admin-protocol.js";
import * as C from "../src/crypto.js";

const root = path.resolve(import.meta.dirname, "../..");
const python = process.env.PYTHON || path.join(root, "web/.venv/bin/python");
const testKey = "ATAXOlyxRuE0+V7LjLr/UGYmNiRzzO7eEj5gRdM0h+s=";
const password = "Test Admin Only 912!";
function reference(action, config) {
  return JSON.parse(
    execFileSync(python, ["web/tests/reference_admin.py"], {
      cwd: root,
      input: JSON.stringify({ action, config }),
      encoding: "utf8",
    }),
  );
}
// Independent Python implementation from main verifies browser signatures and vice versa.
const ident = await A.adminIdentity(password, testKey);
await expect(A.adminIdentity("wrong", testKey)).rejects.toThrow(
  "Неверный пароль",
);
expect(A.ADMIN_PUBLIC_KEY).not.toBe(testKey);
const cfg = {
  ...A.defaults(),
  rev: 1,
  announce: {
    id: "unicode",
    title: "Новости 👋",
    text: "Встреча завтра",
    ts: 1,
  },
};
expect(await A.verifyConfig(reference("sign", cfg), testKey)).toBe(true);
expect(reference("verify", await A.signConfig(cfg, ident))).toBe(true);
const numericBans = {
  ...cfg,
  bans: {
    100: { reason: "числа", ts: 1 },
    999: { reason: "тест", ts: 2 },
    1000: { reason: "порядок", ts: 3 },
  },
};
expect(await A.verifyConfig(reference("sign", numericBans), testKey)).toBe(
  true,
);
expect(reference("verify", await A.signConfig(numericBans, ident))).toBe(true);

const forged = { ...reference("sign", cfg), maintenance: true };
expect(await A.verifyConfig(forged, testKey)).toBe(false);
expect(A.olderThan("0.9.1", "0.9.2")).toBe(true);
expect(A.olderThan("0.9.1", "0.9")).toBe(false);
expect(
  A.blockedReason({ ...cfg, bans: { user: { reason: "test" } } }, "user").kind,
).toBe("ban");
const production = (
  await build({
    entryPoints: [path.join(root, "web/src/surge-entry.js")],
    bundle: true,
    minify: true,
    write: false,
    target: "es2022",
    define: { __CATCHAT_TEST_ADMIN_KEY__: "undefined" },
  })
).outputFiles[0].text;
expect(production).not.toContain(testKey);
expect(production).not.toContain(password);
expect(production).toContain(A.ADMIN_PUBLIC_KEY);

let launch = { headless: true };
if (process.env.CHROMIUM_PATH)
  launch.executablePath = process.env.CHROMIUM_PATH;
else {
  try {
    const { default: chromium } = await import("@sparticuz/chromium");
    launch = {
      ...launch,
      executablePath: await chromium.executablePath(),
      args: chromium.args.filter(
        (a) =>
          ![
            "--single-process",
            "--disable-web-security",
            "--disable-site-isolation-trials",
          ].includes(a),
      ),
    };
  } catch {}
}
const browser = await playwright.launch(launch);
const broker = await mqtt.connectAsync("mqtt://127.0.0.1:18830", {
  username: "test-client",
  password: "test-client-only",
});
const errors = [],
  contexts = [];
const baseURL = process.env.CATCHAT_TEST_URL || "http://localhost:8002";
let revision = Date.now();
let current = A.defaults();
const seenConfigs = [];
await broker.subscribeAsync(A.ADMIN_TOPIC);
broker.on("message", (topic, payload) => {
  if (topic === A.ADMIN_TOPIC && payload.length) {
    try {
      seenConfigs.push(JSON.parse(payload));
    } catch {}
  }
});
async function publish(patch = {}) {
  current = { ...current, ...patch, rev: ++revision, ts: C.now() };
  const signed = reference("sign", current);
  await broker.publishAsync(A.ADMIN_TOPIC, JSON.stringify(signed), {
    qos: 1,
    retain: true,
  });
  return signed;
}
async function page(mobile = false) {
  const context = await browser.newContext({
    baseURL,
    viewport: mobile
      ? { width: 390, height: 844 }
      : { width: 1280, height: 1000 },
  });
  contexts.push(context);
  const p = await context.newPage();
  p.on("pageerror", (e) => errors.push(e.message));
  p.on("request", (r) => {
    if (new URL(r.url()).pathname.startsWith("/api/"))
      errors.push("Unexpected backend API");
  });
  await p.goto("/");
  await expect(p.locator("#auth-form")).toBeVisible();
  return p;
}
async function login(p, nick, pass, register = false) {
  await p.locator(`[data-mode=${register ? "register" : "login"}]`).click();
  if (register) {
    await p.locator("[name=name]").fill(nick);
    await p.locator("[name=terms]").check();
  }
  await p.locator("[name=username]").fill(nick);
  await p.locator("[name=password]").fill(pass);
  await p.locator(".auth-submit").click();
}
try {
  await publish();
  const user = await page(),
    other = await page(true),
    admin = await page();
  const nick = "ecosystem" + Date.now().toString(36),
    userPassword = "Browser Account 912!";
  await login(user, nick, userPassword, true);
  await expect(user.locator("#new-chat")).toBeVisible({ timeout: 30000 });
  await login(other, "root", userPassword, true);
  await expect(other.locator("#auth-error")).toContainText("зарезервирован", {
    timeout: 10000,
  });
  await login(admin, "admin", "Wrong Admin Password");
  await expect(admin.locator("#auth-error")).toContainText(
    "Неверный пароль администратора",
  );
  await expect(admin.locator(".admin-layout")).toHaveCount(0);
  await login(admin, "admin", password);
  await expect(admin.locator("#admin-stats")).toContainText("Профили:", {
    timeout: 20000,
  });
  await expect(admin.locator(`[data-admin-user=${nick}]`)).toBeVisible({
    timeout: 10000,
  });

  // A forged high revision must neither block the UI nor poison cached revisions.
  const signed = await publish();
  await broker.publishAsync(
    A.ADMIN_TOPIC,
    JSON.stringify({ ...signed, rev: signed.rev + 999999, maintenance: true }),
    { qos: 1, retain: true },
  );
  await user.waitForTimeout(1800);
  await expect(user.locator("#new-chat")).toBeVisible();
  expect(
    await user.evaluate(
      () => globalThis.CATCHAT_STATIC_TRANSPORT.adminConfig.maintenance,
    ),
  ).toBe(false);
  await publish({
    announce: {
      id: "new-ann",
      title: "Новости CatChat",
      text: "Проверка экосистемы <script>не HTML</script>",
      ts: C.now(),
    },
  });
  await expect(user.locator("#announcement")).toContainText("Новости CatChat", {
    timeout: 10000,
  });
  await expect(user.locator("#announcement script")).toHaveCount(0);
  await user.locator("#dismiss-announcement").click();
  await expect(user.locator("#announcement")).not.toBeVisible();
  await user.reload();
  await login(user, nick, userPassword);
  await expect(user.locator("#new-chat")).toBeVisible({ timeout: 20000 });
  await expect(user.locator("#announcement")).not.toBeVisible();

  await publish({ registration_open: false });
  // Anonymous clients learn updates before a registration attempt as well.
  await other.evaluate(() =>
    globalThis.CATCHAT_STATIC_TRANSPORT.refreshAdmin(),
  );
  await expect(other.locator("#admin-auth-note")).toContainText(
    "Регистрация временно закрыта",
  );
  await login(other, "closed" + Date.now().toString(36), userPassword, true);
  await expect(other.locator("#auth-error")).toContainText(
    "Регистрация временно закрыта",
  );
  await publish({ maintenance: true, maintenance_text: "Плановые работы" });
  await expect(user.locator("#blocked-screen")).toContainText(
    "Плановые работы",
    { timeout: 10000 },
  );
  expect(
    await user.evaluate(async () => {
      try {
        await globalThis.CATCHAT_STATIC_TRANSPORT.api("publish", {
          body: JSON.stringify({
            kind: "stories",
            peer: globalThis.CATCHAT_STATIC_TRANSPORT.nick,
            payload: "",
          }),
        });
        return false;
      } catch (error) {
        return error.status === 403;
      }
    }),
  ).toBe(true);
  await expect(admin.locator("#admin-stats")).toBeVisible();
  // Old, correctly signed configuration must not undo a block.
  await broker.publishAsync(A.ADMIN_TOPIC, JSON.stringify(signed), {
    qos: 1,
    retain: true,
  });
  await user.waitForTimeout(1800);
  await expect(user.locator("#blocked-screen")).toBeVisible();
  await publish({ maintenance: false, min_version: "1.0.1" });
  await expect(user.locator("#blocked-screen")).toContainText(
    "Нужно обновить",
    { timeout: 10000 },
  );
  await publish({ min_version: "0.9.1", registration_open: true });
  await expect(user.locator("#new-chat")).toBeVisible({ timeout: 10000 });

  // Browser admin signs the same wire format that the Python 0.9.1 reference verifies.
  await admin.locator(`[data-admin-user=${nick}]`).click();
  await expect(admin.locator("#admin-ban-reason")).toBeVisible();
  await admin.locator("#admin-ban-reason").fill("Тестовая блокировка");
  await admin.locator("#admin-ban").click();
  await expect(user.locator("#blocked-screen")).toContainText(
    "Тестовая блокировка",
    { timeout: 10000 },
  );
  await expect
    .poll(() =>
      seenConfigs.some((c) => c.bans?.[nick]?.reason === "Тестовая блокировка"),
    )
    .toBe(true);
  const banConfig = seenConfigs.findLast((c) => c.bans?.[nick]);
  expect(reference("verify", banConfig)).toBe(true);
  current = A.bodyOf(banConfig);
  revision = Math.max(revision, banConfig.rev);
  await user.reload();
  await login(user, nick, userPassword);
  await expect(user.locator("#auth-error")).toContainText("заблокирован");
  await admin.locator(`[data-admin-user=${nick}]`).click();
  await admin.locator("#admin-ban").click();
  await expect(admin.locator(`[data-admin-user=${nick}]`)).not.toContainText(
    "Заблокирован",
    { timeout: 10000 },
  );
  const unbanConfig = seenConfigs.findLast((c) => c.rev > banConfig.rev);
  expect(reference("verify", unbanConfig)).toBe(true);
  current = A.bodyOf(unbanConfig);
  revision = Math.max(revision, unbanConfig.rev);
  await login(user, nick, userPassword);
  await expect(user.locator("#new-chat")).toBeVisible({ timeout: 20000 });

  await admin.locator('[data-admin-tab="announce"]').click();
  await admin.locator("[name=title]").fill("Объявление из веб-панели");
  await admin.locator("[name=text]").fill("Работает с APK и EXE");
  await admin.locator("#admin-announce .primary").click();
  await expect(user.locator("#announcement")).toContainText(
    "Объявление из веб-панели",
    { timeout: 10000 },
  );
  await admin.locator("#admin-remove-announce").click();
  await expect(user.locator("#announcement")).not.toBeVisible({
    timeout: 10000,
  });
  await admin.locator('[data-admin-tab="control"]').click();
  await admin.locator("[name=maintenance]").check();
  await admin.locator("[name=maintenance_text]").fill("Из веб-панели");
  await admin.locator("#admin-control .primary").click();
  await expect(user.locator("#blocked-screen")).toContainText("Из веб-панели", {
    timeout: 10000,
  });
  await admin.locator("[name=maintenance]").uncheck();
  await admin.locator("#admin-control .primary").click();
  await expect(user.locator("#new-chat")).toBeVisible({ timeout: 10000 });

  // Story and registry moderation use retained tombstones, not fabricated local-only changes.
  await user.locator("#add-story").click();
  await user.locator("#story-form textarea").fill("История для удаления");
  await user.locator("#story-form .primary").click();
  await expect
    .poll(() =>
      admin.evaluate(
        (n) => globalThis.CATCHAT_STATIC_TRANSPORT.adminStories.has(n),
        nick,
      ),
    )
    .toBe(true);
  await admin.locator('[data-admin-tab="users"]').click();
  await admin.locator(`[data-admin-user=${nick}]`).click();
  admin.once("dialog", (d) => d.accept());
  await admin.locator("#admin-clear-story").click();
  await expect
    .poll(() =>
      admin.evaluate(
        (n) => globalThis.CATCHAT_STATIC_TRANSPORT.adminStories.has(n),
        nick,
      ),
    )
    .toBe(false);
  await expect
    .poll(() =>
      user.evaluate((n) => {
        const event = globalThis.CATCHAT_STATIC_TRANSPORT.retained.get(
          "catchat/v3/stories/" + n,
        );
        return event?.body;
      }, nick),
    )
    .toBe("");
  await user.waitForTimeout(1800);
  await user.locator("#nav-stories").click();
  await expect(user.locator(`[data-view=${nick}]`)).toHaveCount(0);
  await user.locator("[data-close]").click();
  const tempNick = "remove" + Date.now().toString(36);
  await login(other, tempNick, userPassword, true);
  await expect(other.locator("#new-chat")).toBeVisible({ timeout: 20000 });
  await expect(admin.locator(`[data-admin-user=${tempNick}]`)).toBeVisible({
    timeout: 10000,
  });
  await admin.locator(`[data-admin-user=${tempNick}]`).click();
  admin.once("dialog", (d) => d.accept());
  await admin.locator("#admin-delete-user").click();
  await expect(admin.locator(`[data-admin-user=${tempNick}]`)).toHaveCount(0, {
    timeout: 10000,
  });

  // No private administrator material in browser persistence; leaving drops it from memory.
  expect(
    await admin.evaluate(() =>
      JSON.stringify({ ...localStorage, ...sessionStorage }),
    ),
  ).not.toContain(ident.sign_priv);
  await admin.locator("#admin-exit").click();
  await expect(admin.locator("#auth-form")).toBeVisible();
  expect(
    await admin.evaluate(
      () => globalThis.CATCHAT_STATIC_TRANSPORT.adminIdentity,
    ),
  ).toBeNull();
  await user.locator("#nav-settings").click();
  for (let i = 0; i < 7; i++) await user.locator("#web-version").click();
  await expect(user.locator("#admin-password-form")).toBeVisible();
  await user.locator("#admin-password-form [name=password]").fill(password);
  await user.locator("#admin-password-form .primary").click();
  await expect(user.locator("#admin-stats")).toBeVisible({ timeout: 20000 });
  await user.locator("#admin-exit").click();
  await expect(user.locator("#new-chat")).toBeVisible({ timeout: 20000 });
  expect(
    await user.evaluate(
      () => globalThis.CATCHAT_STATIC_TRANSPORT.adminIdentity,
    ),
  ).toBeNull();
  await user.locator("#nav-settings").click();
  await user.locator("#accent-setting").selectOption("violet");
  await user.locator("#logo-tint-setting").check();
  await expect(user.locator("html")).toHaveAttribute("data-accent", "violet");
  await expect(user.locator("html")).toHaveClass(/logo-tinted/);
  await user.locator("[data-close]").click();
  // Progressive history, stable composer nodes, and browser notification behavior.
  const ownProfile = await user.evaluate(
    (n) => globalThis.CATCHAT_STATIC_TRANSPORT.profiles.get(n),
    nick,
  );
  const ownIdentity = await C.unlock(ownProfile, userPassword);
  const historyNick = "history" + Date.now().toString(36),
    secondNick = "second" + Date.now().toString(36);
  const historyAccount = await C.createAccount(
    historyNick,
    "История",
    userPassword,
  );
  const secondAccount = await C.createAccount(
    secondNick,
    "Второй чат",
    userPassword,
  );
  for (const account of [historyAccount, secondAccount])
    await broker.publishAsync(
      "catchat/v3/registry/" + account.profile.username,
      JSON.stringify(account.profile),
      { qos: 1, retain: true },
    );
  const vault = {
    messages: Array.from({ length: 125 }, (_, i) => ({
      id: C.id(),
      peer: historyNick,
      from: nick,
      type: "text",
      text: "История " + i,
      ts: C.now() - 1000 + i,
      status: "read",
      read: true,
      reactions: {},
    })),
    contacts: {
      [historyNick]: historyAccount.profile,
      [secondNick]: secondAccount.profile,
    },
    peers: [historyNick, secondNick],
    groups: {},
    stories: {},
    outbox: [],
    cursor: 0,
    settings: { read: true, typing: true, notifications: false },
  };
  const backup = {
    format: "catchat-web-v1",
    owner: nick,
    vault: await C.seal(await C.vaultKey(ownIdentity), vault),
  };
  await user.locator("#nav-settings").click();
  user.once("dialog", (d) => d.accept());
  await user
    .locator("#restore")
    .setInputFiles({
      name: "history.json",
      mimeType: "application/json",
      buffer: Buffer.from(JSON.stringify(backup)),
    });
  await expect(user.locator(`[data-peer=${historyNick}]`)).toBeVisible({
    timeout: 10000,
  });
  await user.locator(`[data-peer=${historyNick}]`).click();
  await expect(user.locator(".message-row")).toHaveCount(60);
  await user.locator("#load-older").click();
  await expect(user.locator(".message-row")).toHaveCount(120);
  await user.locator("#load-older").click();
  await expect(user.locator(".message-row")).toHaveCount(125);
  await expect(user.locator("#load-older")).toHaveCount(0);
  await user.evaluate(() => {
    document.querySelector("#composer").__kept = true;
  });
  await user.locator(`[data-peer=${secondNick}]`).click();
  expect(
    await user.evaluate(() => document.querySelector("#composer").__kept),
  ).toBe(true);
  await user.locator(`[data-peer=${historyNick}]`).click();
  await expect(user.locator(".message-row")).toHaveCount(60);
  await user.locator("#message-search").click();
  await user.locator("#message-filter").fill("История 0");
  await expect(user.locator("#messages")).toContainText("История 0");
  await user.locator("#close-filter").click();
  await user.locator(".message-options").last().click();
  await expect(user.locator("#modal")).toHaveClass(/message-sheet/);
  await user.locator("[data-close]").click();
  await user.locator("#nav-chats").click();
  await user.evaluate(() => {
    window.__testNotifications = [];
    class TestNotification {
      static permission = "granted";
      static async requestPermission() {
        return "granted";
      }
      constructor(title, options) {
        this.title = title;
        this.options = options;
        window.__testNotifications.push(this);
      }
      close() {
        this.closed = true;
      }
    }
    window.Notification = TestNotification;
  });
  await user.locator("#nav-settings").click();
  await user.locator("#test-notification").click();
  await expect
    .poll(() => user.evaluate(() => window.__testNotifications.length))
    .toBe(1);
  await user.locator("#notification-setting").check();
  await user.locator("[data-close]").click();
  const envelope = await C.encrypt(
    historyAccount.ident,
    historyNick,
    nick,
    ownProfile.enc_pub,
    "text",
    C.frame({ text: "Новое для уведомления" }),
  );
  await broker.publishAsync(
    "catchat/v3/inbox/" + nick,
    JSON.stringify(envelope),
    { qos: 1 },
  );
  await expect
    .poll(() => user.evaluate(() => window.__testNotifications.length), {
      timeout: 10000,
    })
    .toBe(2);
  expect(
    await user.evaluate(() => window.__testNotifications.at(-1).options.body),
  ).toBe("Новое зашифрованное сообщение");
  await user.evaluate(() => window.__testNotifications.at(-1).onclick());
  await expect(user.locator("#contact-head")).toContainText("История");
  expect(
    await user.evaluate(() => window.__testNotifications.at(-1).closed),
  ).toBe(true);
  // Embedded original logo, not an emoji, survives a missing image file.
  const fallback = await page(true);
  await fallback.route("**/icon.png", (route) => route.abort());
  await fallback.reload();
  await expect(fallback.locator(".small-logo img")).toHaveAttribute(
    "src",
    /^data:image\/png;base64,/,
  );
  await expect(fallback.locator(".small-logo img")).toHaveJSProperty(
    "naturalWidth",
    150,
  );
  // Original logo remains visible on small screens, downloads stay usable.
  await fallback.screenshot({
    path: path.join(root, "web/.data/ecosystem-mobile.png"),
    fullPage: true,
  });
  expect(errors).toEqual([]);
  console.log(
    "PASS: Python/browser admin signatures, forgery/replay rejection, reserved names, registration gate, announcements/dismissal, live ban/unban, maintenance, version block, admin UI and memory-only key lifecycle.",
  );
} finally {
  const latest = seenConfigs
    .filter((c) => reference("verify", c))
    .sort((a, b) => b.rev - a.rev)[0];
  revision = Math.max(revision, latest?.rev || 0);
  current = A.defaults();
  await publish();
  await broker.endAsync();
  await browser.close();
}
