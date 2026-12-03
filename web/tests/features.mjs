// Six browser features, isolated localhost only; no deployment or production accounts.
import { chromium as playwright, expect } from "@playwright/test";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import mqtt from "mqtt";
import { zipSync } from "fflate";
import * as C from "../src/crypto.js";
import { REACTIONS, emojiOnly } from "../src/emoji.js";
import * as H from "../src/history-transfer.js";
expect(REACTIONS).toHaveLength(32);
expect(new Set(REACTIONS).size).toBe(32);
for (const text of ["❤️", "👍🏽", "👨‍👩‍👧‍👦", "🇳🇱", "1️⃣", "😂 🥰 👍"])
  expect(emojiOnly(text).length).toBeGreaterThan(0);
for (const text of ["", "hello 😂", "123", "<img src=x>", "😀😀😀😀", "\u200D"])
  expect(emojiOnly(text)).toEqual([]);
const root = path.resolve(import.meta.dirname, "../..");
const python = process.env.PYTHON || path.join(root, "web/.venv/bin/python");
const backupPassword = "Separate Transfer Password 912!",
  accountPassword = "Account Password Only 912!";
const suffix = Date.now().toString(36),
  owner = "device" + suffix,
  friend = "friend" + suffix,
  second = "second" + suffix;
const peer1 = await C.createAccount(friend, "Первый чат", accountPassword),
  peer2 = await C.createAccount(second, "Второй чат", accountPassword);
const vault = {
  messages: Array.from({ length: 125 }, (_, i) => ({
    id: C.id(),
    peer: friend,
    from: owner,
    type: "text",
    text: "Из приложения " + i,
    ts: C.now() - 1000 + i,
    status: "read",
    read: true,
    reactions: {},
  })),
  peers: [friend, second],
  contacts: { [friend]: peer1.profile, [second]: peer2.profile },
  groups: {},
  stories: {},
  outbox: [],
  cursor: 0,
  settings: { read: true, typing: true, notifications: false },
  drafts: {},
};
vault.messages.push({
  id: C.id(),
  peer: second,
  from: owner,
  type: "file",
  text: "",
  filename: "native.txt",
  data: C.b64(C.bytes("native private attachment")),
  ts: C.now() - 10,
  status: "delivered",
  read: true,
  reactions: { [second]: "👍" },
  reply: { id: vault.messages[0].id, sender: owner, preview: "Первое" },
});
function reference(input) {
  return JSON.parse(
    execFileSync(python, ["web/tests/reference_backup.py"], {
      cwd: root,
      input: JSON.stringify(input),
      env: { ...process.env, LD_LIBRARY_PATH: "" },
      encoding: "utf8",
    }),
  );
}
const exported = H.exportHistory(vault, owner, "0.9.1");
const native = reference({
  action: "encode",
  data: exported.data,
  files: Object.fromEntries(
    Object.entries(exported.files).map(([k, v]) => [k, C.b64(v)]),
  ),
  password: backupPassword,
});
const browserBlob = await H.encodeBackup(
  exported.data,
  exported.files,
  backupPassword,
);
const nativeRead = reference({
  action: "decode",
  blob: C.b64(browserBlob),
  password: backupPassword,
});
expect(nativeRead.added).toBe(126);
expect(nativeRead.repeated).toBe(0);
expect(
  Object.values(nativeRead.files)
    .map(C.un64)
    .map((v) => C.text.decode(v)),
).toContain("native private attachment");
const decoded = await H.decodeBackup(
  C.un64(native.blob),
  backupPassword,
  owner,
);
expect(H.mergeHistory(vault, decoded, owner).duplicates).toBe(126);
await expect(
  H.decodeBackup(browserBlob, "Wrong password", owner),
).rejects.toThrow(/пароль|повреждён/);
await expect(
  H.decodeBackup(browserBlob, backupPassword, "otheraccount"),
).rejects.toThrow(/другому аккаунту/);
const tampered = browserBlob.slice();
tampered[tampered.length - 2] ^= 1;
await expect(H.decodeBackup(tampered, backupPassword, owner)).rejects.toThrow(
  /повреждён/,
);
const conflicting = structuredClone(vault);
conflicting.contacts[friend].enc_pub = C.b64(C.random(32));
expect(() => H.mergeHistory(conflicting, decoded, owner)).toThrow(/Ключ/);
expect(vault.messages).toHaveLength(126);
async function encryptedZip(packed) {
  const nonce = C.random(12),
    params = {
      kdf: "scrypt",
      n: 32768,
      r: 8,
      p: 1,
      salt: C.b64(C.random(16)),
      nonce: C.b64(nonce),
    };
  const magic = C.bytes("CCBAK1\n"),
    header = C.bytes(JSON.stringify(params)),
    length = new Uint8Array(4);
  new DataView(length.buffer).setUint32(0, header.length);
  return C.concat(
    magic,
    length,
    header,
    await C.aes(
      await C.derive(backupPassword, params),
      "encrypt",
      nonce,
      packed,
      C.concat(magic, header),
    ),
  );
}
await expect(
  H.decodeBackup(
    await encryptedZip(
      zipSync({
        "data.json": C.bytes(JSON.stringify(exported.data)),
        "cache/../escape.txt": C.bytes("bad"),
      }),
    ),
    backupPassword,
    owner,
  ),
).rejects.toThrow(/Небезопасный путь/);
const bomb = zipSync({ "data.json": C.bytes(JSON.stringify(exported.data)) });
for (let i = 0; i < bomb.length - 30; i++)
  if (new DataView(bomb.buffer).getUint32(i, true) === 0x02014b50) {
    new DataView(bomb.buffer).setUint32(i + 24, 100000000, true);
    break;
  }
await expect(
  H.decodeBackup(await encryptedZip(bomb), backupPassword, owner),
).rejects.toThrow(/безопасный размер/);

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
const context = await browser.newContext({
  baseURL: process.env.CATCHAT_TEST_URL || "http://localhost:8002",
  viewport: { width: 1280, height: 1000 },
});
const page = await context.newPage(),
  errors = [];
page.on("pageerror", (e) => errors.push(e.message));
page.on("console", (m) => {
  if (["error", "warning"].includes(m.type()))
    console.error("FEATURE PAGE:", m.text());
});
page.on("request", (r) => {
  if (new URL(r.url()).pathname.startsWith("/api/"))
    errors.push("Unexpected backend request");
});
const broker = await mqtt.connectAsync("mqtt://127.0.0.1:18830", {
  username: "test-client",
  password: "test-client-only",
});
async function login(register = false) {
  await expect(page.locator("#auth-form")).toBeVisible();
  if (register) {
    await page.locator("[data-mode=register]").click();
    await page.locator("[name=name]").fill("Мои устройства");
    await page.locator("[name=terms]").check();
  }
  await page.locator("[name=username]").fill(owner);
  await page.locator("[name=password]").fill(accountPassword);
  await page.locator(".auth-submit").click();
  await expect(page.locator("#new-chat")).toBeVisible({ timeout: 30000 });
}
async function transfer(importing, password = backupPassword) {
  await page.locator("#nav-settings").click();
  await page.locator("#transfer-history").click();
  if (importing) await page.locator("#transfer-mode").selectOption("import");
  await page.locator("#transfer-form [name=password]").fill(password);
  if (!importing)
    await page.locator("#transfer-form [name=repeat]").fill(password);
}
try {
  for (const account of [peer1, peer2])
    await broker.publishAsync(
      "catchat/v3/registry/" + account.profile.username,
      JSON.stringify(account.profile),
      { qos: 1, retain: true },
    );
  await page.goto("/");
  await login(true);
  await transfer(true, "Wrong password");
  await page.locator("#transfer-file").setInputFiles({
    name: "native.ccbak",
    mimeType: "application/octet-stream",
    buffer: Buffer.from(C.un64(native.blob)),
  });
  await page.locator("#transfer-submit").click();
  await expect(page.locator("#transfer-error")).toContainText(
    /пароль|повреждён/,
  );
  await page.locator("#transfer-form [name=password]").fill(backupPassword);
  page.once("dialog", (d) => d.accept());
  await page.locator("#transfer-submit").click();
  await expect(page.locator(`[data-peer=${friend}]`)).toBeVisible({
    timeout: 15000,
  });
  await page.locator(`[data-peer=${friend}]`).click();
  await expect(page.locator(".message-row")).toHaveCount(60);
  // Inspect in the click's own task: waiting for an animation would mask the bug.
  async function assertInstantOpen(peer) {
    const position = await page.evaluate((peer) => {
      document.querySelector(`[data-peer="${peer}"]`).click();
      const area = document.querySelector("#message-area");
      return {
        gap: area.scrollHeight - area.clientHeight - area.scrollTop,
        behavior: getComputedStyle(area).scrollBehavior,
        pageY: scrollY,
      };
    }, peer);
    expect(position.gap).toBeLessThanOrEqual(2);
    expect(position.behavior).toBe("auto");
    expect(position.pageY).toBe(0);
  }
  await assertInstantOpen(second);
  await assertInstantOpen(friend);
  await page.setViewportSize({ width: 390, height: 844 });
  await assertInstantOpen(second);
  await assertInstantOpen(friend);
  await page.setViewportSize({ width: 1280, height: 1000 });

  await page.locator("#draft").fill("Черновик только первого чата");
  await page.locator(".message-options").last().click();
  await page.locator("#reply-action").click();
  await page.locator(`[data-peer=${second}]`).click();
  await expect(page.locator("#draft")).toHaveValue("");
  await page.locator("#draft").fill("Черновик второго чата");
  await page.locator(`[data-peer=${friend}]`).click();
  await expect(page.locator("#draft")).toHaveValue(
    "Черновик только первого чата",
  );
  await expect(page.locator("#reply-bar")).toContainText("Из приложения");
  await page.waitForTimeout(500);
  const persisted = await page.evaluate(async () => {
    const db = await new Promise((resolve) => {
      const r = indexedDB.open("catchat-web");
      r.onsuccess = () => resolve(r.result);
    });
    return new Promise((resolve) => {
      const r = db.transaction("vaults").objectStore("vaults").getAll();
      r.onsuccess = () => {
        resolve(JSON.stringify(r.result));
        db.close();
      };
    });
  });
  expect(persisted).not.toContain("Черновик");
  expect(
    await page.evaluate(() =>
      JSON.stringify({ ...localStorage, ...sessionStorage }),
    ),
  ).not.toContain("Черновик");
  await page.reload();
  await login();
  await page.locator(`[data-peer=${friend}]`).click();
  await expect(page.locator("#draft")).toHaveValue(
    "Черновик только первого чата",
  );
  await expect(page.locator("#reply-bar")).toContainText("Из приложения");

  await page.locator("#message-area").evaluate((el) => {
    el.scrollTop = 0;
  });
  await page.waitForTimeout(300);
  const ownProfile = await page.evaluate(
    (n) => globalThis.CATCHAT_STATIC_TRANSPORT.profiles.get(n),
    owner,
  );
  const env = await C.encrypt(
    peer1.ident,
    friend,
    owner,
    ownProfile.enc_pub,
    "text",
    C.frame({ text: "Новое пока читаю историю" }),
  );
  await broker.publishAsync("catchat/v3/inbox/" + owner, JSON.stringify(env), {
    qos: 1,
  });
  await expect(page.locator("#jump-count")).toHaveText("1", { timeout: 15000 });
  await expect(page.locator("#jump-latest")).toBeVisible();
  expect(
    await page.locator("#message-area").evaluate((el) => el.scrollTop),
  ).toBeLessThan(100);
  await page.locator("#jump-unread").click();
  await expect(page.locator("#unread-divider")).toContainText(
    "Новые сообщения",
  );
  if (await page.locator("#jump-latest").isVisible())
    await page.locator("#jump-latest").click();
  await expect(page.locator("#jump-latest")).not.toBeVisible();
  await page.locator("#attachment").setInputFiles({
    name: "preview.txt",
    mimeType: "text/plain",
    buffer: Buffer.from("new attachment"),
  });
  await expect(page.locator("#attachment-preview")).toContainText(
    "preview.txt",
  );
  await page.locator("#cancel-attachment").click();
  await expect(page.locator("#messages")).not.toContainText("preview.txt");
  // One publish failure: ciphertext remains queued; retry uses the existing message ID.
  await page.evaluate(() => {
    const client = globalThis.CATCHAT_STATIC_TRANSPORT.client,
      send = client.publishAsync.bind(client);
    let fail = true;
    client.publishAsync = (...args) => {
      if (fail && args[0].includes("/inbox/")) {
        fail = false;
        return Promise.reject(Error("simulated failure"));
      }
      return send(...args);
    };
  });
  await page.locator("#attachment").setInputFiles({
    name: "preview.txt",
    mimeType: "text/plain",
    buffer: Buffer.from("new attachment"),
  });
  await page.locator("#confirm-attachment").click();
  await expect(page.locator(".retry-message")).toBeVisible({ timeout: 15000 });
  const mid = await page.locator(".retry-message").getAttribute("data-retry");
  await page.locator(".retry-message").click();
  await expect(page.locator(".retry-message")).toHaveCount(0, {
    timeout: 15000,
  });
  await expect(page.locator(`[data-mid="${mid}"] .file-card`)).toContainText(
    "preview.txt",
  );
  await expect(
    page.locator(".file-card").filter({ hasText: "preview.txt" }),
  ).toHaveCount(1);

  await transfer(false);
  const downloading = page.waitForEvent("download");
  await page.locator("#transfer-submit").click();
  const file = await downloading;
  const raw = fs.readFileSync(await file.path());
  expect(raw.toString()).not.toContain("Черновик");
  const actual = reference({
    action: "decode",
    blob: C.b64(raw),
    password: backupPassword,
  });
  expect(actual.added).toBe(128);
  expect(actual.repeated).toBe(0);
  expect(actual.data.owner).toBe(owner);
  await page.locator("[data-close]").click();
  await transfer(true);
  await page.locator("#transfer-file").setInputFiles({
    name: "native.ccbak",
    mimeType: "application/octet-stream",
    buffer: Buffer.from(C.un64(native.blob)),
  });
  page.once("dialog", (d) => {
    expect(d.message()).toContain("Добавить сообщений: 0");
    d.accept();
  });
  await page.locator("#transfer-submit").click();
  await expect(page.locator("#modal")).not.toBeVisible();

  // Extended reactions in BOTH directions, including removal and persistence.
  await page.locator(`[data-peer=${friend}]`).click();
  const targetID = env.id;
  const target = page.locator(`[data-mid="${targetID}"]`);
  const incomingReaction = await C.encrypt(
    peer1.ident,
    friend,
    owner,
    ownProfile.enc_pub,
    "react",
    C.frame({ ref: targetID, emoji: "🥳" }),
  );
  await broker.publishAsync(
    "catchat/v3/inbox/" + owner,
    JSON.stringify(incomingReaction),
    { qos: 1 },
  );
  await expect(target.locator(".reactions")).toContainText("🥳");
  await broker.subscribeAsync("catchat/v3/inbox/" + friend);
  const outgoingReactions = [];
  const listenReaction = (topic, payload) => {
    if (topic !== "catchat/v3/inbox/" + friend) return;
    const packet = JSON.parse(payload.toString());
    if (packet.type === "react") outgoingReactions.push(packet);
  };
  broker.on("message", listenReaction);
  for (const [index, emoji] of ["🫶", ""].entries()) {
    await target.locator("[data-options]").click();
    await expect(page.locator("[data-react]")).toHaveCount(32);
    const button = page.locator('[data-react="🫶"]');
    await expect(button).toHaveAttribute("aria-pressed", String(index === 1));
    const overflow = await page
      .locator(".reaction-picker")
      .evaluate((el) => el.scrollWidth > el.clientWidth);
    expect(overflow).toBe(false);
    await button.click();
    await expect(page.locator("#modal")).not.toBeVisible();
    await expect.poll(() => outgoingReactions.length).toBeGreaterThan(index);
    const plain = await C.decrypt(
      peer1.ident,
      outgoingReactions[index],
      ownProfile.sign_pub,
    );
    expect(plain.meta.emoji).toBe(emoji);
  }
  broker.off("message", listenReaction);
  await expect(target.locator(".reactions")).toHaveText("🥳");
  // Unicode-only messages animate locally, with an explicit off switch and OS fallback.
  const emojiEnvelope = await C.encrypt(
    peer1.ident,
    friend,
    owner,
    ownProfile.enc_pub,
    "text",
    C.frame({ text: "😂 ❤️ 👍🏽" }),
  );
  await broker.publishAsync(
    "catchat/v3/inbox/" + owner,
    JSON.stringify(emojiEnvelope),
    { qos: 1 },
  );
  const animated = page.locator(
    `[data-mid="${emojiEnvelope.id}"] .animated-emoji`,
  );
  await expect(animated).toHaveCount(3);
  expect(
    await animated.first().evaluate((el) => getComputedStyle(el).animationName),
  ).toBe("emoji-wiggle");
  await page.emulateMedia({ reducedMotion: "reduce" });
  expect(
    await animated.first().evaluate((el) => getComputedStyle(el).animationName),
  ).toBe("none");
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await page.locator("#nav-settings").click();
  await page.locator("#emoji-animation-setting").uncheck();
  await page.locator("[data-close]").click();
  expect(
    await animated.first().evaluate((el) => getComputedStyle(el).animationName),
  ).toBe("none");
  await page.reload();
  await login();
  await page.locator(`[data-peer=${friend}]`).click();
  await expect(target.locator(".reactions")).toHaveText("🥳");
  expect(
    await animated.first().evaluate((el) => getComputedStyle(el).animationName),
  ).toBe("none");
  await page.locator("#nav-settings").click();
  await expect(page.locator("#emoji-animation-setting")).not.toBeChecked();
  await page.locator("#emoji-animation-setting").check();
  await page.locator("[data-close]").click();
  await page.screenshot({
    path: path.join(root, "web/.data/emoji-reactions.png"),
  });

  // Real service worker/manifest/cache behavior, not merely an install-looking button.
  await expect
    .poll(
      () => page.evaluate(() => Boolean(navigator.serviceWorker.controller)),
      { timeout: 15000 },
    )
    .toBe(true);
  const manifest = await (
    await context.request.get("/manifest.webmanifest")
  ).json();
  expect(manifest.display).toBe("standalone");
  expect(manifest.icons.map((x) => x.sizes)).toEqual(["192x192", "512x512"]);
  const cached = await page.evaluate(async () => {
    const keys = await caches.keys();
    return (
      await Promise.all(
        keys.map(async (k) =>
          (await (await caches.open(k)).keys()).map((r) => r.url),
        ),
      )
    ).flat();
  });
  expect(cached.some((url) => url.endsWith("/index.html"))).toBe(true);
  expect(
    cached.some((url) => /\/api\/|version\.json|\.ccbak|inbox/.test(url)),
  ).toBe(false);
  await page.evaluate(() => {
    const event = new Event("beforeinstallprompt", { cancelable: true });
    event.prompt = async () => {
      window.__installPrompted = true;
    };
    event.userChoice = Promise.resolve({ outcome: "accepted" });
    window.dispatchEvent(event);
  });
  await expect(page.locator("#install-app")).toBeVisible();
  await page.locator("#install-app").click();
  expect(await page.evaluate(() => window.__installPrompted)).toBe(true);
  await page.route("**/version.json", (route) =>
    route.fulfill({
      contentType: "application/json",
      body: JSON.stringify({ build: "a".repeat(24), version: "new" }),
    }),
  );
  await page.locator(`[data-peer=${friend}]`).click();
  await page.locator("#draft").fill("Сохранить перед обновлением");
  await page.locator("#check-update").click();
  await expect(page.locator("#site-update")).toBeVisible();
  await page.locator("#dismiss-update").click();
  await expect(page.locator("#site-update")).not.toBeVisible();
  await page.locator("#check-update").click();
  await expect(page.locator("#site-update")).toBeVisible();
  await page.locator("#apply-update").click();
  await expect(page.locator("#auth-form")).toBeVisible({ timeout: 15000 });
  await page.unroute("**/version.json");
  await login();
  await page.locator(`[data-peer=${friend}]`).click();
  await expect(page.locator("#draft")).toHaveValue(
    "Сохранить перед обновлением",
  );
  await context.setOffline(true);
  await page.reload();
  await expect(page.locator("#auth-form")).toBeVisible({ timeout: 15000 });
  await expect(page.locator("body")).not.toContainText("MQTT");
  await context.setOffline(false);
  await page.screenshot({
    path: path.join(root, "web/.data/features-offline-shell.png"),
    fullPage: true,
  });
  expect(errors).toEqual([]);
  console.log(
    "PASS: 32 bidirectional reactions/toggle/reload, Unicode emoji/animation/preference/reduced motion, instant desktop/mobile chat opening; encrypted per-chat/reply drafts and reload; unread divider/count/jump without false read; file preview/cancel/queued retry; real PWA/offline shell/install hook/update preservation; Python APK/EXE .ccbak bidirectional import/export, merge, tamper/password/owner/key/path/size checks.",
  );
} catch (error) {
  console.error(
    "FEATURE DIAGNOSTIC",
    await page.evaluate(() => ({
      area: (() => {
        const a = document.querySelector("#message-area");
        return (
          a && {
            top: a.scrollTop,
            height: a.scrollHeight,
            client: a.clientHeight,
          }
        );
      })(),
      hasMessage: document
        .querySelector("#messages")
        ?.textContent.includes("Новое пока"),
      rows: document.querySelectorAll(".message-row").length,
      jump: document.querySelector("#jump-count")?.textContent,
      queue: globalThis.CATCHAT_STATIC_TRANSPORT.queue.map((e) => e.topic),
      cursor: globalThis.CATCHAT_STATIC_TRANSPORT.sequence,
      warning: document.querySelector("#toast")?.textContent,
    })),
  );
  await page.screenshot({
    path: path.join(root, "web/.data/features-failure.png"),
    fullPage: true,
  });
  throw error;
} finally {
  await broker.endAsync();
  await browser.close();
}
