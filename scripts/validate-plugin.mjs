import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { spawnSync } from "node:child_process";

const tempDir = mkdtempSync(path.join(tmpdir(), "openclaw-sonar-"));
const configPath = path.join(tempDir, "openclaw.json");

try {
  writeFileSync(configPath, "{}\n", "utf8");
  const command = process.platform === "win32" ? "openclaw.cmd" : "openclaw";
  const result = spawnSync(command, ["plugins", "validate", "--entry", "./dist/index.js"], {
    stdio: "inherit",
    env: { ...process.env, OPENCLAW_CONFIG_PATH: configPath }
  });
  process.exit(result.status ?? 1);
} finally {
  rmSync(tempDir, { recursive: true, force: true });
}
