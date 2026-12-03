// Requires the isolated static-server test process (see SURGE.md).
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import path from "node:path";
const cwd = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const env = {
  ...process.env,
  CATCHAT_MQTT_USER: "test-client",
  CATCHAT_MQTT_PASSWORD: "test-client-only",
  CATCHAT_PUBLIC_MQTT_URL: "ws://localhost:9001/mqtt",
  CATCHAT_STATIC_TEST: "1",
  CATCHAT_TEST_URL: process.env.CATCHAT_TEST_URL || "http://localhost:8002",
};
execFileSync(process.execPath, ["build-surge.mjs", "--test"], {
  cwd,
  env,
  stdio: "inherit",
});
execFileSync(process.execPath, ["tests/browser.mjs"], {
  cwd,
  env,
  stdio: "inherit",
});

execFileSync(process.execPath, ["tests/admin.mjs"], {
  cwd,
  env,
  stdio: "inherit",
});

execFileSync(process.execPath, ["tests/features.mjs"], {
  cwd,
  env,
  stdio: "inherit",
});

execFileSync(process.execPath, ["tests/workspace.mjs"], {cwd, env, stdio: "inherit"});

execFileSync(process.execPath, ["tests/next.mjs"], {cwd, env, stdio: "inherit"});
