// Local builds have no Developer ID team to match Electron's frameworks. Release builds stay hardened/notarized.
const { spawnSync } = require("node:child_process");
const args = [require.resolve("electron-builder/cli.js"), "--dir", "--config.extraMetadata.freehandDevelopment=true"];
if (process.platform === "darwin") args.push("--config.mac.identity=-", "--config.mac.notarize=false",
  "--config.mac.hardenedRuntime=false");
// A running Windows app and its background service keep their build files open.
if (process.platform === "win32" && !process.argv.some(arg => arg.includes("directories.output"))) {
  const stamp = new Date().toISOString().slice(0, 19).replaceAll(":", "-");
  args.push(`--config.directories.output=dist/${require("../package.json").version}-${stamp}`);
}
const result = spawnSync(process.execPath, [...args, ...process.argv.slice(2)], { stdio: "inherit" });
process.exit(result.status ?? 1);
