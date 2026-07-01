import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { spawnSync } from "node:child_process";

const args = process.argv.slice(2);

if (args.length === 0) {
  console.error("Usage: node scripts/openclaw-hermetic.mjs <openclaw args...>");
  process.exit(2);
}

const tempDir = mkdtempSync(path.join(tmpdir(), "openclaw-sonar-"));
const stateDir = path.join(tempDir, "state");
const configPath = path.join(tempDir, "openclaw.json");

try {
  writeFileSync(configPath, "{}\n", "utf8");
  const command = process.platform === "win32" ? "openclaw.cmd" : "openclaw";
  const result = spawnSync(command, args, {
    stdio: "inherit",
    env: {
      ...process.env,
      OPENCLAW_CONFIG_PATH: configPath,
      OPENCLAW_STATE_DIR: stateDir
    }
  });

  if (result.error) {
    throw result.error;
  }

  process.exitCode = result.status ?? 1;
} finally {
  rmSync(tempDir, { recursive: true, force: true });
}
