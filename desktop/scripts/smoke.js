// Smoke tests must never start or replace the person's normal service.
const { spawnSync } = require("node:child_process");
const fs = require("node:fs"), os = require("node:os"), path = require("node:path");
const home = fs.mkdtempSync(path.join(os.tmpdir(), "freehand-service-smoke-"));
const [binary, ...args] = process.argv.slice(2);
const env = { ...process.env, FREEHAND_HOME: home, FREEHAND_DESKTOP_SMOKE: "1", FREEHAND_WEB_IDLE_S: "2" };
if (binary) delete env.FREEHAND_BIN;  // packaged smoke must exercise the bundled executable
const result = spawnSync(binary || require("electron"), binary ? args : ["."],
  { env, stdio: "inherit", timeout: 90000 });
async function cleanup() {
  // Wait before removing web.json: the daemon needs it until it releases its log on Windows.
  const deadline = Date.now() + 15000;
  while (fs.existsSync(path.join(home, "web.json")) && Date.now() < deadline) {
    await new Promise((resolve) => setTimeout(resolve, 200));
  }
  await fs.promises.rm(home, { recursive: true, force: true, maxRetries: 10, retryDelay: 250 });
}
cleanup().then(() => { process.exitCode = result.status ?? 1; })
  .catch((error) => { console.error(error.message); process.exitCode = 1; });
