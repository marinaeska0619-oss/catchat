// Run against a disposable local server/data directory, never a production account.
// CATCHAT_TEST_URL=http://localhost:8001 npm run test:browser
import { chromium as playwright, expect } from "@playwright/test";
import { build } from "esbuild";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";

const staticMode = process.env.CATCHAT_STATIC_TEST === "1";
const baseURL = process.env.CATCHAT_TEST_URL || "http://localhost:8001";
let launch = { headless: true };
if (process.env.CHROMIUM_PATH)
  launch.executablePath = process.env.CHROMIUM_PATH;
else {
  try {
    const { default: chromium } = await import("@sparticuz/chromium");
    launch = {
      ...launch,
      args: chromium.args.filter(
        (a) =>
          ![
            "--single-process",
            "--disable-web-security",
            "--disable-site-isolation-trials",
          ].includes(a),
      ),
      executablePath: await chromium.executablePath(),
    };
  } catch {
    /* Standard Playwright-installed Chromium. */
  }
}
launch.args = [
  ...(launch.args || []),
  "--use-fake-ui-for-media-stream",
  "--use-fake-device-for-media-stream",
];
const browser = await playwright.launch(launch);
const contexts = [];
const errors = [];
const suffix = Date.now().toString(36);
const alice = "alice" + suffix,
  bob = "bob" + suffix;
const password = "Correct Horse Battery 123!";
const root = path.resolve(import.meta.dirname, "../..");
const python = process.env.PYTHON || path.join(root, "web/.venv/bin/python");
function py(code, input) {
  return JSON.parse(
    execFileSync(python, ["-c", code], {
      cwd: root,
      input: JSON.stringify(input),
      encoding: "utf8",
    }),
  );
}
try {
  const a = await browser.newContext({
    baseURL,
    viewport: { width: 1440, height: 1000 },
    permissions: ["microphone"],
  });
  contexts.push(a);
  const b = await browser.newContext({
    baseURL,
    viewport: { width: 390, height: 844 },
    isMobile: true,
  });
  contexts.push(b);
  const pa = await a.newPage(),
    pb = await b.newPage();
  for (const page of [pa, pb]) {
    page.on("pageerror", (e) => errors.push(e.message));
    if (staticMode)
      page.on("request", (request) => {
        if (new URL(request.url()).pathname.startsWith("/api/"))
          errors.push("Static build called HTTP API");
      });
    page.on("console", (m) => {
      if (m.type() === "error") console.error("PAGE:", m.text());
    });
  }
  await pa.goto("/");
  await expect(pa.locator("#auth-form")).toBeVisible();
  // Brand imagery must use the owner's actual asset, not a replacement SVG.
  await expect(pa.locator(".brand-logo")).toHaveCount(3);
  for (const image of await pa.locator(".brand-logo").all()) {
    await expect(image).toHaveAttribute("src", "/icon.png");
    await expect(image).toHaveJSProperty("naturalWidth", 1024);
  }
  async function checkDownloads(page) {
    const section = page.getByRole("region", { name: "Скачать CatChat" });
    await expect(section).toBeVisible();
    for (const [platform, filename] of [
      ["Android", "CatChat_1.0.0.apk"],
      ["Windows", "CatChat_1.0.0_Setup.exe"],
    ]) {
      const link = section.getByRole("link", {
        name: `Скачать для ${platform}`,
        exact: true,
      });
      await expect(link).toBeVisible();
      await expect(link).toContainText("1.0.0");
      await expect(link).toHaveAttribute(
        "href",
        `https://github.com/marinaeska0619-oss/catchat/releases/download/catchat-downloads-v1/${filename}`,
      );
      await expect(link).toHaveAttribute("target", "_blank");
      await expect(link).toHaveAttribute("rel", "noopener noreferrer");
      const box = await link.boundingBox();
      expect(box.x).toBeGreaterThanOrEqual(0);
      expect(box.x + box.width).toBeLessThanOrEqual(page.viewportSize().width);
    }
    await expect(section.locator('a[href$=".idsig"]')).toHaveCount(0);
    await expect(section.locator('a[href*="/releases/tag/"]')).toHaveCount(0);
    await expect(section).not.toContainText("Скачивание с GitHub");
    await expect(page.locator("#mqtt-settings")).toHaveCount(0);
    await expect(page.locator("body")).not.toContainText(/MQTT/i);
  }
  await expect(pa).toHaveTitle("CatChat 1.0.0 — мессенджер");
  if (staticMode) {
    const response = await pa.request.get("/version.json");
    expect(response.ok()).toBe(true);
    const info = await response.json();
    expect(info.version).toBe("1.0.0");
    expect(info.build).toMatch(/^[a-f0-9]{24}$/);
    expect(await pa.evaluate(() => globalThis.CATCHAT_BUILD)).toEqual(info);
  }
  await expect(pa.locator("h1")).not.toContainText("издалека");
  await checkDownloads(pa);
  fs.mkdirSync(path.join(root, "web/.data"), { recursive: true });
  await pa.screenshot({ path: path.join(root, "web/.data/auth-desktop.png") });
  await pb.goto("/");
  await expect(pb.locator("#auth-form")).toBeVisible();
  await checkDownloads(pb);
  await pb.screenshot({ path: path.join(root, "web/.data/auth-mobile.png") });
  async function register(page, nick, name) {
    await page.locator("[data-mode=register]").click();
    await page.locator("[name=name]").fill(name);
    await page.locator("[name=username]").fill(nick);
    await page.locator("[name=password]").fill(password);
    await page.locator("[name=terms]").check();
    await page.locator(".auth-submit").click();
    try {
      await expect(page.locator("#new-chat")).toBeVisible({ timeout: 30000 });
    } catch (e) {
      console.error("AUTH:", await page.locator("#auth-error").textContent());
      throw e;
    }
  }
  await register(pa, alice, "Алиса");
  await register(pb, bob, "Боб");
  for (const page of [pa, pb])
    await expect(page.locator("body")).not.toContainText(/MQTT/i);
  await pa.screenshot({
    path: path.join(root, "web/.data/messenger-desktop.png"),
  });
  async function find(page, nick) {
    await page.locator("#new-chat").click();
    await page.locator("[name=nick]").fill(nick);
    await page.locator("#find-form .primary").click();
    await expect(page.locator("#start-chat")).toBeVisible();
    await page.locator("#start-chat").click();
  }
  await find(pa, bob);
  await pa.locator("#draft").fill("Привет, Боб! 🐱");
  await pa.locator("#send").click();
  await expect(pb.locator('[data-peer="' + alice + '"]')).toBeVisible({
    timeout: 20000,
  });
  await pb.locator('[data-peer="' + alice + '"]').click();
  await expect(pb.locator("#messages")).toContainText("Привет, Боб! 🐱");
  await pb.locator("#draft").fill("Привет, Алиса! Всё работает.");
  await pb.locator("#send").click();
  await expect(pa.locator("#messages")).toContainText("Всё работает.", {
    timeout: 15000,
  });
  await expect(pa.locator(".message-meta .read").first()).toBeVisible({
    timeout: 15000,
  });
  // Edit and react via actual UI.
  await pa.locator(".mine .message-options").first().click();
  await pa.locator("#edit-action").click();
  await pa.locator("#edit-form textarea").fill("Отредактировано 🐾");
  await pa.locator("#edit-form .primary").click();
  await expect(pb.locator("#messages")).toContainText("Отредактировано 🐾", {
    timeout: 15000,
  });
  await pb.locator(".message-row:not(.mine) .message-options").first().click();
  await pb.locator('[data-react="❤️"]').click();
  await expect(pa.locator(".reactions")).toContainText("❤️", {
    timeout: 15000,
  });
  // Encrypted attachment delivery.
  await pa.locator("#attachment").setInputFiles({
    name: "hello.txt",
    mimeType: "text/plain",
    buffer: Buffer.from("private attachment"),
  });
  await expect(pa.locator("#attachment-preview")).toContainText("hello.txt");
  await expect(pb.locator(".file-card")).toHaveCount(0);
  await pa.locator("#confirm-attachment").click();
  await expect(pb.locator(".file-card")).toContainText("hello.txt", {
    timeout: 15000,
  });
  await pa.screenshot({ path: path.join(root, "web/.data/chat-desktop.png") });
  await pb.screenshot({ path: path.join(root, "web/.data/chat-mobile.png") });
  expect(
    await pb.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
  ).toBeTruthy();
  // Reply, microphone recording, and deletion also cross the encrypted transport.
  await pb.locator(".message-row:not(.mine) .message-options").first().click();
  await pb.locator("#reply-action").click();
  await pb.locator("#draft").fill("Ответ на ваше сообщение");
  await pb.locator("#send").click();
  await expect(pa.locator(".reply-preview")).toContainText("Отредактировано", {
    timeout: 15000,
  });
  await pa.locator("#record").click();
  await expect(pa.locator("#record")).toHaveClass(/recording/);
  await pa.waitForTimeout(1400);
  await pa.locator("#record").click();
  await expect(pb.locator("audio")).toBeVisible({ timeout: 15000 });
  await pa.locator("#draft").fill("Удаляемое сообщение");
  await pa.locator("#send").click();
  await expect(pb.locator("#messages")).toContainText("Удаляемое сообщение", {
    timeout: 15000,
  });
  await pa
    .locator(".message-row")
    .filter({ hasText: "Удаляемое сообщение" })
    .locator(".message-options")
    .click();
  await pa.locator("#delete-action").click();
  await expect(pb.locator("#messages")).not.toContainText(
    "Удаляемое сообщение",
    { timeout: 15000 },
  );
  await expect(pa.locator(".rail-logo img")).toHaveAttribute(
    "src",
    "/icon.png",
  );
  // Groups are real fan-out encrypted messages, not placeholder conversations.
  await pa.locator("#nav-group").click();
  await pa.locator("#group-form [name=name]").fill("Наши выходные");
  await pa.locator("#group-form [name=members]").fill(bob);
  await pa.locator("#group-form .primary").click();
  await expect(pa.locator("#contact-head")).toContainText("Наши выходные");
  await pa.locator("#draft").fill("Привет группе");
  await pa.locator("#send").click();
  await pb.locator("#back").click();
  await expect(
    pb.locator(".chat-top strong").filter({ hasText: "Наши выходные" }),
  ).toBeVisible({ timeout: 15000 });
  await pb.locator(".chat-item").filter({ hasText: "Наши выходные" }).click();
  await expect(pb.locator("#messages")).toContainText("Привет группе", {
    timeout: 15000,
  });
  // Signed public story and settings.
  await pa.locator("#add-story").click();
  await pa.locator("#story-form textarea").fill("Хороший день ☀️");
  await pa.locator("#story-form .primary").click();
  await pb.locator("#back").click();
  await expect(pb.locator('[data-story="' + alice + '"]')).toBeVisible({
    timeout: 15000,
  });
  await pb.locator('[data-story="' + alice + '"]').click();
  await expect(pb.locator(".story-view")).toContainText("Хороший день");
  await pb.locator("[data-close]").click();
  // Binary story signatures must match the original Python v2 story format.
  await pa.locator("#add-story").click();
  await pa.locator("#story-form textarea").fill("Фото дня");
  await pa.locator("#story-form [name=media]").setInputFiles({
    name: "pixel.png",
    mimeType: "image/png",
    buffer: Buffer.from(
      "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/kZkAAAAASUVORK5CYII=",
      "base64",
    ),
  });
  await pa.locator("#story-form .primary").click();
  await expect(pa.locator("#modal")).not.toBeVisible();
  await expect(async () => {
    if (await pb.locator("#modal").isVisible())
      await pb.locator("[data-close]").click();
    await pb.locator('[data-story="' + alice + '"]').click();
    await expect(pb.locator(".story-view")).toContainText("Фото дня");
    await expect(pb.locator(".story-view img")).toBeVisible();
  }).toPass({ timeout: 15000 });
  await pb.locator("[data-close]").click();
  await pa.locator("#nav-settings").click();
  await checkDownloads(pa);
  await pa.locator("#profile-form [name=bio]").fill("Люблю котов");
  await pa.locator("#profile-form .primary").click();
  await expect(pa.locator("#modal")).not.toBeVisible();
  // Browser backup contains ciphertext, never the clear message text.
  await pa.locator("#nav-settings").click();
  const downloading = pa.waitForEvent("download");
  await pa.locator("#backup").click();
  const downloaded = await downloading;
  const backup = JSON.parse(fs.readFileSync(await downloaded.path(), "utf8"));
  expect(backup.owner).toBe(alice);
  expect(JSON.stringify(backup)).not.toContain("Отредактировано");
  expect(backup.vault.ct.length).toBeGreaterThan(100);
  await pa.locator("[data-close]").click();
  // Prove that the JavaScript cryptography matches the untouched Python protocol.
  const result = await build({
    entryPoints: [path.join(root, "web/src/crypto.js")],
    bundle: true,
    write: false,
    format: "iife",
    globalName: "CC",
    target: "es2022",
  });
  await pa.route("**/crypto-test.js", (route) =>
    route.fulfill({
      contentType: "application/javascript",
      body: result.outputFiles[0].text,
    }),
  );
  await pa.addScriptTag({ url: "/crypto-test.js" });
  const keys = await pa.evaluate(async () => {
    const i = await CC.identity();
    const account = await CC.createAccount(
      "interop",
      "Совместимость",
      "a long password 123!",
    );
    return { i, ...account };
  });
  const pythonResult = py(
    `import json,sys\nfrom web import protocol as p\nx=json.load(sys.stdin)\ni=p.generate_identity()\nassert p.verify_profile(x['profile'])\nassert p.unwrap_identity(x['profile']['key_blob'],'a long password 123!','interop')==x['ident']\ne=p.build_message_envelope(i,'python','browser',x['i']['enc_pub'],'abcdef123456','text',p.pack_frame({'text':'Python → JS 🐱'}),1234)\nprint(json.dumps({'identity':i,'env':e,'profile':p.sign_profile({'username':'python','name':'Python','enc_pub':i['enc_pub'],'sign_pub':i['sign_pub'],'auth':p.make_password_record('python pass 123'),'key_blob':p.wrap_identity(i,'python pass 123','python')},i)}))`,
    keys,
  );
  const interoperable = await pa.evaluate(
    async ({ keys, r }) => {
      const incoming = await CC.decrypt(keys.i, r.env, r.identity.sign_pub);
      const unlocked = await CC.unlock(r.profile, "python pass 123");
      const env = await CC.encrypt(
        keys.i,
        "browser",
        "python",
        r.identity.enc_pub,
        "text",
        CC.frame({ text: "JS → Python 🐾" }),
        "123456abcdef",
      );
      return { incoming: incoming.meta, unlocked, env };
    },
    { keys, r: pythonResult },
  );
  expect(interoperable.incoming.text).toBe("Python → JS 🐱");
  expect(interoperable.unlocked).toEqual(pythonResult.identity);
  expect(
    py(
      `import json,sys\nfrom web import protocol as p\nx=json.load(sys.stdin)\nm,d=p.unpack_frame(p.open_message_envelope(x['identity'],x['env'],x['pub']))\nprint(json.dumps(m))`,
      {
        identity: pythonResult.identity,
        env: interoperable.env,
        pub: keys.i.sign_pub,
      },
    ).text,
  ).toBe("JS → Python 🐾");
  if (staticMode) {
    // The broker queues QoS 1 ciphertext for the same persistent tab session.
    await pb.evaluate(() => {
      const c = globalThis.CATCHAT_STATIC_TRANSPORT.client;
      c.options.reconnectPeriod = 0;
      c.stream.destroy();
    });
    await expect(pb.locator("#network")).toHaveText("Не в сети", {
      timeout: 10000,
    });
    await pa.locator('[data-peer="' + bob + '"]').click();
    await pa.locator("#draft").fill("Доставка после отключения");
    await pa.locator("#send").click();
    await expect(pa.locator(".mine .message-meta").last()).not.toContainText(
      "◷",
      { timeout: 10000 },
    );
    await pb.evaluate(() => {
      const c = globalThis.CATCHAT_STATIC_TRANSPORT.client;
      c.options.reconnectPeriod = 3000;
      c.reconnect();
    });
    await expect(pb.locator("#network")).toHaveText("В сети", {
      timeout: 15000,
    });
    await pb.locator('[data-peer="' + alice + '"]').click();
    await expect(pb.locator("#messages")).toContainText(
      "Доставка после отключения",
      { timeout: 15000 },
    );
    // Actual Python/paho peer over TCP ↔ browser MQTT.js over WebSocket.
    const browserProfile = await pa.evaluate(
      async (nick) =>
        globalThis.CATCHAT_STATIC_TRANSPORT.api("profile/" + nick),
      alice,
    );
    const peerNick = "python" + suffix;
    const seed = JSON.parse(
      execFileSync(python, ["-m", "web.tests.mqtt_interop"], {
        cwd: root,
        input: JSON.stringify({
          action: "seed",
          nick: peerNick,
          browser_nick: alice,
          browser_profile: browserProfile,
        }),
        encoding: "utf8",
        timeout: 20000,
      }),
    );
    await expect(pa.locator('[data-peer="' + peerNick + '"]')).toBeVisible({
      timeout: 15000,
    });
    await pa.locator('[data-peer="' + peerNick + '"]').click();
    await expect(pa.locator("#messages")).toContainText(
      "Python MQTT → browser 🐱",
    );
    await pa.locator("#draft").fill("Browser → Python MQTT 🐾");
    await pa.locator("#send").click();
    await expect(pa.locator("#messages")).toContainText(
      "Browser → Python MQTT 🐾",
    );
    // Wait for PUBACK so the offline Python session has its queued reply.
    await expect(pa.locator(".mine .message-meta")).not.toContainText("◷", {
      timeout: 10000,
    });
    const reply = JSON.parse(
      execFileSync(python, ["-m", "web.tests.mqtt_interop"], {
        cwd: root,
        input: JSON.stringify({
          action: "receive",
          nick: peerNick,
          identity: seed.identity,
          browser_nick: alice,
          browser_profile: browserProfile,
        }),
        encoding: "utf8",
        timeout: 20000,
      }),
    );
    expect(reply.text).toBe("Browser → Python MQTT 🐾");
  }
  // The connection label uses the requested wording and recovers after outage.
  await expect(pa.locator("#network")).toHaveText("В сети");
  if (staticMode) {
    await pa.evaluate(() => {
      const client = globalThis.CATCHAT_STATIC_TRANSPORT.client;
      client.options.reconnectPeriod = 0;
      client.stream.destroy();
    });
  } else {
    await pa.route("**/api/events?*", (route) =>
      route.fulfill({
        status: 503,
        contentType: "application/json",
        body: JSON.stringify({ detail: "Test outage" }),
      }),
    );
  }
  await expect(pa.locator("#network")).toHaveText("Не в сети", {
    timeout: 10000,
  });
  await expect(pa.locator("#network")).toHaveClass(/offline/);
  if (staticMode) {
    await pa.evaluate(() => {
      const client = globalThis.CATCHAT_STATIC_TRANSPORT.client;
      client.options.reconnectPeriod = 3000;
      client.reconnect();
    });
  } else await pa.unroute("**/api/events?*");
  await expect(pa.locator("#network")).toHaveText("В сети", { timeout: 15000 });
  await expect(pa.locator("#network")).not.toHaveClass(/offline/);
  // Reload requires the password again and restores the encrypted local vault.
  await pa.reload();
  await pa.locator("[name=username]").fill(alice);
  await pa.locator("[name=password]").fill("wrong password 123!");
  await pa.locator(".auth-submit").click();
  await expect(pa.locator("#auth-error")).toContainText("Неверный пароль", {
    timeout: 15000,
  });
  await pa.locator("[name=password]").fill(password);
  await pa.locator(".auth-submit").click();
  await expect(pa.locator("#new-chat")).toBeVisible({ timeout: 30000 });
  await pa.locator('[data-peer="' + bob + '"]').click();
  await expect(pa.locator("#messages")).toContainText("Отредактировано 🐾");
  if (staticMode) {
    // Same account in another tab must not evict the first connection.
    const second = await a.newPage();
    await second.goto("/");
    await second.locator("[name=username]").fill(alice);
    await second.locator("[name=password]").fill(password);
    await second.locator(".auth-submit").click();
    await expect(second.locator("#new-chat")).toBeVisible({ timeout: 30000 });
    await expect(pa.locator("#network")).toHaveText("В сети");
    const one = await pa.evaluate(
      () => globalThis.CATCHAT_STATIC_TRANSPORT.client.options.clientId,
    );
    const two = await second.evaluate(
      () => globalThis.CATCHAT_STATIC_TRANSPORT.client.options.clientId,
    );
    expect(one).not.toBe(two);
    await second.close();
  }
  expect(errors).toEqual([]);
  console.log(
    "PASS: desktop/mobile registration, encrypted messaging, read receipts, edits, reactions, attachments, groups, stories, profile, encrypted persistence and bidirectional Python/JS crypto compatibility.",
  );
} catch (e) {
  console.error("BROWSER TEST FAILED:", e);
  console.error("Page errors:", errors);
  throw e;
} finally {
  for (const c of contexts) await c.close().catch(() => {});
  await browser.close().catch(() => {});
}
