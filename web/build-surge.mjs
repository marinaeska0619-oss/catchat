import { build } from "esbuild";
import { readFile, mkdir, writeFile, copyFile, rm } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { createHash } from "node:crypto";
import { APP_VERSION } from "./src/admin-protocol.js";

const here = path.dirname(fileURLToPath(import.meta.url));
const test = process.argv.includes("--test");
// The source is read, never executed or modified. The owner explicitly opted
// into public MQTT credentials. No source credentials are printed in logs.
const source = await readFile(path.join(here, "../main.py"), "utf8");
function desktopDefault(name, env) {
  if (process.env[env] !== undefined) return process.env[env];
  const match = source.match(
    new RegExp(
      "^" + name + ' = os\\.getenv\\("' + env + '", ("(?:[^"\\\\]|\\\\.)*")\\)',
      "m",
    ),
  );
  if (!match)
    throw Error(`Cannot read ${name} default; configure ${env} explicitly.`);
  return JSON.parse(match[1]);
}
const url =
  process.env.CATCHAT_PUBLIC_MQTT_URL ||
  `wss://${desktopDefault("MQTT_HOST", "CATCHAT_MQTT_HOST")}:8084/mqtt`;
const parsed = new URL(url);
if (
  parsed.protocol !== "wss:" &&
  !(
    test &&
    parsed.protocol === "ws:" &&
    ["localhost", "127.0.0.1", "[::1]"].includes(parsed.hostname)
  )
)
  throw Error("Production MQTT URL must use wss://");
const config = {
  url,
  username: desktopDefault("MQTT_USERNAME", "CATCHAT_MQTT_USER"),
  password: desktopDefault("MQTT_PASSWORD", "CATCHAT_MQTT_PASSWORD"),
  ...(test ? { testOnly: true } : {}),
};
const output = path.join(here, test ? ".data/surge-test" : "surge-dist");
await rm(output, { recursive: true, force: true });
await mkdir(path.join(output, "static"), { recursive: true });
await build({
  entryPoints: [path.join(here, "src/surge-entry.js")],
  bundle: true,
  define: {
    __CATCHAT_TEST_ADMIN_KEY__: test
      ? JSON.stringify("ATAXOlyxRuE0+V7LjLr/UGYmNiRzzO7eEj5gRdM0h+s=")
      : "undefined",
  },
  minify: true,
  target: "es2022",
  platform: "browser",
  outfile: path.join(output, "static/app.js"),
  legalComments: "eof",
});
await copyFile(
  path.join(here, "static/style.css"),
  path.join(output, "static/style.css"),
);
await copyFile(path.join(here, "../icon.png"), path.join(output, "icon.png"));
await copyFile(
  path.join(here, "static/THIRD_PARTY_LICENSES.txt"),
  path.join(output, "static/THIRD_PARTY_LICENSES.txt"),
);
await writeFile(
  path.join(output, "public-config.js"),
  "// Public MQTT client credentials. Never add management API keys here.\n" +
    "globalThis.CATCHAT_MQTT_CONFIG = " +
    JSON.stringify(config, null, 2) +
    ";\n",
);
let html = await readFile(path.join(here, "static/index.html"), "utf8");
for (const name of ["app.js", "style.css"]) {
  const digest = createHash("sha256")
    .update(await readFile(path.join(output, "static", name)))
    .digest("hex")
    .slice(0, 16);
  html = html.replace(`/static/${name}`, `/static/${name}?v=${digest}`);
}
const configVersion = createHash("sha256")
  .update(JSON.stringify(config))
  .digest("hex")
  .slice(0, 16);
html = html.replace(
  '<script src="/static/app.js',
  `<script src="/public-config.js?v=${configVersion}" defer></script>\n    <script src="/static/app.js`,
);
// Static hosts do not run our Python security middleware: ship a CSP in HTML.
html = html.replace(
  '<meta charset="utf-8" />',
  `<meta charset="utf-8" />
    <meta http-equiv="Content-Security-Policy" content="default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; media-src 'self' blob: data:; connect-src 'self' wss:${test ? " ws://localhost:9001 ws://127.0.0.1:9001" : ""}; worker-src 'self' blob:; object-src 'none'; base-uri 'self'" />`,
);
let licenses = await readFile(
  path.join(here, "static/THIRD_PARTY_LICENSES.txt"),
  "utf8",
);
const visited = new Set();
async function appendLicenses(name, parent = here) {
  let folder = path.join(parent, "node_modules", name),
    pkg;
  try {
    pkg = JSON.parse(await readFile(path.join(folder, "package.json"), "utf8"));
  } catch {
    folder = path.join(here, "node_modules", name);
    pkg = JSON.parse(await readFile(path.join(folder, "package.json"), "utf8"));
  }
  if (visited.has(folder)) return;
  visited.add(folder);
  for (const file of [
    "LICENSE",
    "LICENSE.md",
    "LICENSE.txt",
    "license",
    "license.md",
    "LICENSE-MIT",
  ]) {
    try {
      licenses +=
        "\n\n--- " +
        pkg.name +
        " " +
        pkg.version +
        " ---\n" +
        (await readFile(path.join(folder, file), "utf8"));
      break;
    } catch {}
  }
  for (const dependency of Object.keys(pkg.dependencies || {}))
    await appendLicenses(dependency, folder);
}
await appendLicenses("mqtt");
await appendLicenses("qrcode");
await appendLicenses("jsqr");
await writeFile(path.join(output, "static/THIRD_PARTY_LICENSES.txt"), licenses);
const workerTemplate = await readFile(
  path.join(here, "sw-template.js"),
  "utf8",
);
const buildID = createHash("sha256")
  .update(html)
  .update(await readFile(path.join(output, "static/app.js")))
  .update(await readFile(path.join(output, "static/style.css")))
  .update(workerTemplate)
  .update(await readFile(fileURLToPath(import.meta.url)))
  .update(await readFile(path.join(output, "icon.png")))
  .update(await readFile(path.join(here, "static/pwa-192.png")))
  .update(await readFile(path.join(here, "static/pwa-512.png")))
  .digest("hex")
  .slice(0, 24);
const version = { build: buildID, version: APP_VERSION };
await writeFile(path.join(output, "version.json"), JSON.stringify(version));
await writeFile(
  path.join(output, "build-info.js"),
  "globalThis.CATCHAT_BUILD=" + JSON.stringify(version) + ";\n",
);
await writeFile(
  path.join(output, "manifest.webmanifest"),
  JSON.stringify({
    id: "/",
    name: "CatChat",
    short_name: "CatChat",
    lang: "ru",
    start_url: "/",
    scope: "/",
    display: "standalone",
    background_color: "#111319",
    theme_color: "#111319",
    description: "Сообщения, файлы и групповые чаты",
    icons: [192, 512].map((size) => ({
      src: `/pwa-${size}.png`,
      sizes: `${size}x${size}`,
      type: "image/png",
      purpose: "any",
    })),
  }),
);
for (const size of [192, 512])
  await copyFile(
    path.join(here, `static/pwa-${size}.png`),
    path.join(output, `pwa-${size}.png`),
  );
html = html.replace(
  '<link rel="icon"',
  '<link rel="manifest" href="/manifest.webmanifest">\n    <link rel="apple-touch-icon" href="/pwa-192.png">\n    <link rel="icon"',
);
html = html.replace(
  '<script src="/public-config.js',
  `<script src="/build-info.js?v=${buildID}" defer></script>\n    <script src="/public-config.js`,
);
const shell = [
  "/",
  "/index.html",
  "/icon.png",
  "/pwa-192.png",
  "/pwa-512.png",
  "/manifest.webmanifest",
  `/build-info.js?v=${buildID}`,
  `/public-config.js?v=${configVersion}`,
  ...[...html.matchAll(/(?:src|href)="(\/static\/[^" ]+)"/g)].map(
    (match) => match[1],
  ),
];
await writeFile(
  path.join(output, "sw.js"),
  workerTemplate
    .replace("__CACHE_NAME__", JSON.stringify("catchat-shell-" + buildID))
    .replace("__ASSETS__", JSON.stringify(shell)),
);
await writeFile(path.join(output, "index.html"), html);
await writeFile(path.join(output, "404.html"), html);
console.log(`Static site built: ${path.relative(here, output)}/`);
console.log(
  "MQTT client credentials are PUBLIC in public-config.js, as requested.",
);
console.log("Only deploy this generated directory, never the repository root.");
