import { spawn } from "node:child_process";
import { randomUUID as createRandomUUID } from "node:crypto";
import { isIP } from "node:net";
import path from "node:path";
import { fileURLToPath } from "node:url";
import type { SonarConfig } from "./config.js";
import { createSidecarClient } from "./sidecar-client.js";

export type SidecarManagerState = "unknown" | "starting" | "running" | "unavailable";

export interface SidecarManagerStatus {
  gatewayUrl: string;
  autoStart: boolean;
  state: SidecarManagerState;
  pid?: number;
  sidecarScript: string;
}

export interface SidecarManager {
  readonly token: string;
  ensureRunning(): Promise<void>;
  status(): SidecarManagerStatus;
}

export interface SidecarManagerOptions {
  config: SonarConfig;
  health?: (token: string) => Promise<unknown>;
  spawnProcess?: SpawnProcess;
  sleepMs?: (durationMs: number) => Promise<void>;
  randomUUID?: () => string;
  nowMs?: () => number;
}

export type SpawnProcess = (
  command: string,
  args: string[],
  options: SpawnOptions
) => ManagedProcess;

export interface SpawnOptions {
  env: Record<string, string | undefined>;
  stdio: ["ignore", "ignore", "pipe"];
  detached: boolean;
}

export interface ManagedProcess {
  pid?: number;
  stderr?: {
    on(event: "data", listener: (chunk: unknown) => void): unknown;
  };
  on(event: string, listener: (...args: unknown[]) => void): unknown;
  unref?(): void;
}

const STARTUP_POLL_MS = 100;

export function createSidecarManager(options: SidecarManagerOptions): SidecarManager {
  const { config } = options;
  const token = (options.randomUUID ?? createRandomUUID)();
  const sleepMs = options.sleepMs ?? defaultSleep;
  const nowMs = options.nowMs ?? Date.now;
  const spawnProcess = options.spawnProcess ?? spawn;
  const sidecarScript = config.sidecarScript ?? resolvePackagedSidecarScript();
  const health = options.health ?? (() => createDefaultHealthProbe(config, token));
  let state: SidecarManagerState = "unknown";
  let childProcess: ManagedProcess | undefined;
  let lastStartupError: unknown;
  let stderrTail = "";

  async function ensureRunning(): Promise<void> {
    const initialHealth = await probeHealth(health, token);
    if (initialHealth.ok) {
      state = "running";
      return;
    }

    lastStartupError = initialHealth.error;
    if (!config.autoStart) {
      state = "unavailable";
      throw new Error(
        `Sonar sidecar unavailable and autoStart is disabled: ${formatError(initialHealth.error)}`
      );
    }

    const gateway = parseGateway(config.gatewayUrl);
    if (!isLoopbackHost(gateway.host)) {
      state = "unavailable";
      throw new Error(
        `Refusing to autostart Sonar sidecar for non-loopback gateway host ${gateway.host}. Use 127.0.0.1 or localhost.`
      );
    }

    if (!childProcess) {
      state = "starting";
      const spawnedProcess = spawnProcess(config.pythonPath, [sidecarScript], {
        env: buildSpawnEnv(config, token, sidecarScript),
        stdio: ["ignore", "ignore", "pipe"],
        detached: true
      });
      childProcess = spawnedProcess;
      spawnedProcess.stderr?.on("data", (chunk) => {
        stderrTail = tail(`${stderrTail}${String(chunk)}`, 500);
      });
      spawnedProcess.on("exit", (code, signal) => {
        markProcessUnavailable(spawnedProcess, processExitError(code, signal));
      });
      spawnedProcess.on("error", (error) => {
        markProcessUnavailable(spawnedProcess, error);
      });
      spawnedProcess.unref?.();
    }

    const startedAt = nowMs();
    while (nowMs() - startedAt <= config.startupTimeoutMs) {
      const healthResult = await probeHealth(health, token);
      if (healthResult.ok) {
        state = "running";
        return;
      }
      lastStartupError = healthResult.error;
      await sleepMs(STARTUP_POLL_MS);
    }

    state = "unavailable";
    const detail = stderrTail.trim() || formatError(lastStartupError);
    throw new Error(`Timed out waiting for Sonar sidecar to become healthy: ${detail}`);
  }

  return {
    token,
    ensureRunning,
    status: () => ({
      gatewayUrl: config.gatewayUrl,
      autoStart: config.autoStart,
      state,
      pid: childProcess?.pid,
      sidecarScript
    })
  };

  function markProcessUnavailable(process: ManagedProcess, reason: unknown): void {
    if (childProcess !== process) {
      return;
    }
    childProcess = undefined;
    lastStartupError = reason;
    if (state === "starting" || state === "running") {
      state = "unavailable";
    }
  }
}

function createDefaultHealthProbe(config: SonarConfig, token: string): Promise<unknown> {
  return createSidecarClient({
    gatewayUrl: config.gatewayUrl,
    token,
    timeoutMs: config.requestTimeoutMs
  }).health();
}

async function probeHealth(
  health: (token: string) => Promise<unknown>,
  token: string
): Promise<{ ok: true } | { ok: false; error: unknown }> {
  try {
    const payload = await health(token);
    if (isRecord(payload) && "ok" in payload && payload.ok !== true) {
      return { ok: false, error: new Error("health response was not ok") };
    }
    return { ok: true };
  } catch (error) {
    return { ok: false, error };
  }
}

function buildSpawnEnv(
  config: SonarConfig,
  token: string,
  sidecarScript: string
): Record<string, string | undefined> {
  const { host, port } = parseGateway(config.gatewayUrl);
  const sidecarPackageRoot = path.dirname(path.dirname(sidecarScript));
  const existingPythonPath = process.env.PYTHONPATH;
  const pythonPath = existingPythonPath
    ? `${sidecarPackageRoot}${path.delimiter}${existingPythonPath}`
    : sidecarPackageRoot;
  const env: Record<string, string | undefined> = {
    ...process.env,
    PYTHONPATH: pythonPath,
    PYTHONUNBUFFERED: "1",
    OPENCLAW_SONAR_TOKEN: token,
    OPENCLAW_SONAR_HOST: host,
    OPENCLAW_SONAR_PORT: String(port),
    OPENCLAW_SONAR_DEFAULT_LISTEN_SECONDS: String(config.defaultListenSeconds),
    OPENCLAW_SONAR_EVENT_RETENTION_HOURS: String(config.eventRetentionHours),
    OPENCLAW_SONAR_MAX_EVENTS: String(config.maxEvents),
    OPENCLAW_SONAR_MIN_CONFIDENCE: String(config.minConfidence),
    OPENCLAW_SONAR_IGNORED_CATEGORIES: config.ignoredCategories.join(","),
    OPENCLAW_SONAR_FFMPEG_INPUT_FORMAT: config.ffmpegInputFormat,
    OPENCLAW_SONAR_DIARY_AUTO_START: String(config.diaryAutoStart),
    OPENCLAW_SONAR_DIARY_PROBE_SECONDS: String(config.diaryProbeSeconds),
    OPENCLAW_SONAR_DIARY_CLASSIFICATION_SECONDS: String(config.diaryClassificationSeconds),
    OPENCLAW_SONAR_DIARY_IDLE_SLEEP_SECONDS: String(config.diaryIdleSleepSeconds),
    OPENCLAW_SONAR_DIARY_ACTIVITY_THRESHOLD_DB: String(config.diaryActivityThresholdDb),
    OPENCLAW_SONAR_DIARY_CALIBRATION_SAMPLES: String(config.diaryCalibrationSamples),
    OPENCLAW_SONAR_DIARY_MIN_TRIGGER_INTERVAL_SECONDS: String(config.diaryMinTriggerIntervalSeconds),
    OPENCLAW_SONAR_DIARY_BACKGROUND_CHECK_SECONDS: String(config.diaryBackgroundCheckSeconds),
    OPENCLAW_SONAR_LOG_DIRECTORY: config.logDirectory
  };

  if (config.ffmpegPath) {
    env.OPENCLAW_SONAR_FFMPEG_PATH = config.ffmpegPath;
  }
  if (config.audioDevice) {
    env.OPENCLAW_SONAR_AUDIO_DEVICE = config.audioDevice;
  }
  return env;
}

function parseGateway(gatewayUrl: string): { host: string; port: number } {
  const url = new URL(gatewayUrl);
  const defaultPort = url.protocol === "https:" ? 443 : 80;
  return {
    host: url.hostname || "127.0.0.1",
    port: Number(url.port || defaultPort)
  };
}

function isLoopbackHost(host: string): boolean {
  const normalized = host.toLowerCase().replace(/^\[(.*)\]$/, "$1");
  if (normalized === "localhost") {
    return true;
  }
  const ipVersion = isIP(normalized);
  if (ipVersion === 4) {
    return normalized.startsWith("127.");
  }
  if (ipVersion === 6) {
    return normalized === "::1";
  }
  return false;
}

function resolvePackagedSidecarScript(): string {
  const packageRoot = path.join(path.dirname(fileURLToPath(import.meta.url)), "..");
  return path.join(packageRoot, "sidecar", "sonar_sidecar", "__main__.py");
}

function defaultSleep(durationMs: number): Promise<void> {
  return new Promise((resolve) => {
    setTimeout(resolve, durationMs);
  });
}

function formatError(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

function processExitError(code: unknown, signal: unknown): Error {
  const codeDetail = code === null || code === undefined ? "" : ` code ${String(code)}`;
  const signalDetail = signal === null || signal === undefined ? "" : ` signal ${String(signal)}`;
  return new Error(`sidecar process exited${codeDetail}${signalDetail}`);
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function tail(value: string, maxLength: number): string {
  return value.length > maxLength ? value.slice(value.length - maxLength) : value;
}
