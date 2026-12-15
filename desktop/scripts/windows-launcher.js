const fs = require("node:fs");
const path = require("node:path");
const { execFileSync } = require("node:child_process");

module.exports = function afterAllArtifactBuild({ outDir, platformToTargets }) {
  if (process.platform !== "win32" || ![...platformToTargets.keys()].some(p => p.nodeName === "win32")) return;
  const dist = path.resolve(__dirname, "../dist");
  const target = path.join(outDir, "win-unpacked", "Freehand.exe");
  fs.accessSync(target);
  fs.mkdirSync(dist, { recursive: true });
  const launcher = path.join(dist, "Freehand.exe");
  const source = path.join(__dirname, "Launcher.cs");
  if (!fs.existsSync(launcher) || fs.statSync(source).mtimeMs > fs.statSync(launcher).mtimeMs) {
    const compiler = path.join(process.env.SystemRoot, "Microsoft.NET/Framework64/v4.0.30319/csc.exe");
    const icon = path.join(outDir, ".icon-ico", "icon.ico");
    execFileSync(compiler, ["/nologo", "/target:winexe", `/win32icon:${icon}`, `/out:${launcher}`, source],
      { stdio: "inherit" });
  }
  const latest = path.join(dist, "Freehand.latest");
  const temp = `${latest}.${process.pid}.tmp`;
  fs.writeFileSync(temp, path.relative(dist, target));
  fs.renameSync(temp, latest);
  console.log(`  • Windows launcher: ${launcher}`);
};
