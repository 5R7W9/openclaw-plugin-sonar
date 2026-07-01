import path from "node:path";
import { describe, expect, it, vi } from "vitest";
import type { SonarConfig } from "./config.js";
import { createSidecarManager } from "./sidecar-manager.js";

function config(overrides: Partial<SonarConfig> = {}): SonarConfig {
  return {
    gatewayUrl: "http://127.0.0.1:8765",
    autoStart: true,
    pythonPath: "python3",
    startupTimeoutMs: 1000,
    requestTimeoutMs: 100,
    defaultListenSeconds: 5,
    eventRetentionHours: 48,
    maxEvents: 1000,
    minConfidence: 0.25,
    ignoredCategories: ["Silence", "White noise", "Noise"],
    diaryAutoStart: false,
    diaryProbeSeconds: 1,
    diaryClassificationSeconds: 5,
    diaryIdleSleepSeconds: 2,
    diaryActivityThresholdDb: 8,
    diaryCalibrationSamples: 3,
    diaryMinTriggerIntervalSeconds: 20,
    diaryBackgroundCheckSeconds: 600,
    ffmpegInputFormat: "alsa",
    logDirectory: "~/.openclaw/sonar/events",
    ...overrides
  };
}

function fakeProcess(pid = 123) {
  return {
    pid,
    stderr: { on: vi.fn() },
    on: vi.fn(),
    unref: vi.fn()
  };
}

function controllableProcess(pid = 123) {
  const listeners = new Map<string, Array<(...args: unknown[]) => void>>();
  return {
    pid,
    stderr: { on: vi.fn() },
    on: vi.fn((event: string, listener: (...args: unknown[]) => void) => {
      listeners.set(event, [...(listeners.get(event) ?? []), listener]);
    }),
    unref: vi.fn(),
    emit(event: string, ...args: unknown[]) {
      for (const listener of listeners.get(event) ?? []) {
        listener(...args);
      }
    }
  };
}

describe("sidecar manager", () => {
  it("uses an already healthy sidecar without spawning", async () => {
    const health = vi.fn(async () => ({ ok: true }));
    const spawn = vi.fn();
    const manager = createSidecarManager({
      config: config(),
      health,
      spawnProcess: spawn,
      randomUUID: () => "token-healthy"
    });

    await manager.ensureRunning();

    expect(health).toHaveBeenCalledWith("token-healthy");
    expect(manager.token).toBe("token-healthy");
    expect(spawn).not.toHaveBeenCalled();
    expect(manager.status()).toMatchObject({
      autoStart: true,
      gatewayUrl: "http://127.0.0.1:8765",
      pid: undefined,
      state: "running"
    });
  });

  it("throws a readable unavailable error when autostart is disabled", async () => {
    const health = vi.fn(async () => {
      throw new Error("connection refused");
    });
    const spawn = vi.fn();
    const manager = createSidecarManager({
      config: config({ autoStart: false }),
      health,
      spawnProcess: spawn,
      randomUUID: () => "token-disabled"
    });

    await expect(manager.ensureRunning()).rejects.toThrow(
      "Sonar sidecar unavailable and autoStart is disabled: connection refused"
    );
    expect(spawn).not.toHaveBeenCalled();
    expect(manager.status().state).toBe("unavailable");
  });

  it("refuses to autostart a sidecar for non-loopback gateway hosts", async () => {
    const health = vi.fn(async () => {
      throw new Error("connection refused");
    });
    const spawn = vi.fn(() => fakeProcess());
    const manager = createSidecarManager({
      config: config({
        gatewayUrl: "http://0.0.0.0:8765",
        startupTimeoutMs: 0
      }),
      health,
      spawnProcess: spawn,
      sleepMs: async () => undefined,
      nowMs: (() => {
        const values = [0, 1];
        return () => values.shift() ?? 1;
      })(),
      randomUUID: () => "token-non-loopback"
    });

    await expect(manager.ensureRunning()).rejects.toThrow(
      "Refusing to autostart Sonar sidecar for non-loopback gateway host 0.0.0.0"
    );
    expect(spawn).not.toHaveBeenCalled();
    expect(manager.status().state).toBe("unavailable");
  });

  it("spawns when health fails and autostart is true", async () => {
    let attempts = 0;
    const health = vi.fn(async () => {
      attempts += 1;
      if (attempts === 1) {
        throw new Error("unavailable");
      }
      return { ok: true };
    });
    const spawned = fakeProcess(456);
    const spawn = vi.fn(() => spawned);
    const manager = createSidecarManager({
      config: config({
        gatewayUrl: "http://127.0.0.1:9876",
        sidecarScript: "/tmp/sonar-sidecar.py",
        eventRetentionHours: 8,
        maxEvents: 50,
        minConfidence: 0.4,
        ignoredCategories: ["Keyboard typing", "Mouse click"],
        ffmpegInputFormat: "avfoundation",
        diaryAutoStart: false,
        diaryProbeSeconds: 2,
        diaryClassificationSeconds: 6,
        diaryIdleSleepSeconds: 3,
        diaryActivityThresholdDb: 10,
        diaryCalibrationSamples: 5,
        diaryMinTriggerIntervalSeconds: 30,
        diaryBackgroundCheckSeconds: 900,
        logDirectory: "/tmp/sonar-events"
      }),
      health,
      spawnProcess: spawn,
      sleepMs: async () => undefined,
      randomUUID: () => "token-started"
    });

    await manager.ensureRunning();

    expect(spawn).toHaveBeenCalledOnce();
    const [command, args, options] = spawn.mock.calls[0] as [
      string,
      string[],
      { env: Record<string, string | undefined> }
    ];
    expect(command).toBe("python3");
    expect(args).toEqual(["/tmp/sonar-sidecar.py"]);
    expect(options.env.OPENCLAW_SONAR_TOKEN).toBe("token-started");
    expect(options.env.OPENCLAW_SONAR_HOST).toBe("127.0.0.1");
    expect(options.env.OPENCLAW_SONAR_PORT).toBe("9876");
    expect(options.env.OPENCLAW_SONAR_EVENT_RETENTION_HOURS).toBe("8");
    expect(options.env.OPENCLAW_SONAR_MAX_EVENTS).toBe("50");
    expect(options.env.OPENCLAW_SONAR_MIN_CONFIDENCE).toBe("0.4");
    expect(options.env.OPENCLAW_SONAR_IGNORED_CATEGORIES).toBe("Keyboard typing,Mouse click");
    expect(options.env.OPENCLAW_SONAR_FFMPEG_INPUT_FORMAT).toBe("avfoundation");
    expect(options.env.OPENCLAW_SONAR_DIARY_AUTO_START).toBe("false");
    expect(options.env.OPENCLAW_SONAR_DIARY_PROBE_SECONDS).toBe("2");
    expect(options.env.OPENCLAW_SONAR_DIARY_CLASSIFICATION_SECONDS).toBe("6");
    expect(options.env.OPENCLAW_SONAR_DIARY_IDLE_SLEEP_SECONDS).toBe("3");
    expect(options.env.OPENCLAW_SONAR_DIARY_ACTIVITY_THRESHOLD_DB).toBe("10");
    expect(options.env.OPENCLAW_SONAR_DIARY_CALIBRATION_SAMPLES).toBe("5");
    expect(options.env.OPENCLAW_SONAR_DIARY_MIN_TRIGGER_INTERVAL_SECONDS).toBe("30");
    expect(options.env.OPENCLAW_SONAR_DIARY_BACKGROUND_CHECK_SECONDS).toBe("900");
    expect(options.env.OPENCLAW_SONAR_LOG_DIRECTORY).toBe("/tmp/sonar-events");
    expect(options.env.PYTHONUNBUFFERED).toBe("1");
    expect(spawned.unref).toHaveBeenCalledOnce();
    expect(manager.status()).toMatchObject({
      pid: 456,
      sidecarScript: "/tmp/sonar-sidecar.py",
      state: "running"
    });
  });

  it("resolves the packaged sidecar entry when no override is configured", async () => {
    const health = vi
      .fn()
      .mockRejectedValueOnce(new Error("missing"))
      .mockResolvedValueOnce({ ok: true });
    const spawn = vi.fn(() => fakeProcess());
    const manager = createSidecarManager({
      config: config(),
      health,
      spawnProcess: spawn,
      sleepMs: async () => undefined,
      randomUUID: () => "token-packaged"
    });

    await manager.ensureRunning();

    const [, args] = spawn.mock.calls[0] as [string, string[]];
    expect(args[0]).toContain(path.join("sidecar", "sonar_sidecar", "__main__.py"));
  });

  it("times out when spawned sidecar never becomes healthy", async () => {
    const health = vi.fn(async () => {
      throw new Error("still unavailable");
    });
    const spawn = vi.fn(() => fakeProcess());
    const sleepMs = vi.fn(async () => undefined);
    let now = 0;
    const manager = createSidecarManager({
      config: config({ startupTimeoutMs: 100 }),
      health,
      spawnProcess: spawn,
      sleepMs,
      nowMs: () => {
        now += 60;
        return now;
      },
      randomUUID: () => "token-timeout"
    });

    await expect(manager.ensureRunning()).rejects.toThrow(
      "Timed out waiting for Sonar sidecar to become healthy: still unavailable"
    );
    expect(spawn).toHaveBeenCalledOnce();
    expect(sleepMs).toHaveBeenCalled();
    expect(manager.status().state).toBe("unavailable");
  });

  it("clears a starting child that exits so a later ensureRunning can respawn", async () => {
    let healthAttempts = 0;
    const health = vi.fn(async () => {
      healthAttempts += 1;
      if (healthAttempts === 4) {
        return { ok: true };
      }
      throw new Error(`unavailable ${healthAttempts}`);
    });
    const spawnedProcesses = [controllableProcess(101), controllableProcess(202)];
    const spawn = vi.fn(() => {
      const next = spawnedProcesses.shift();
      if (!next) {
        throw new Error("unexpected extra spawn");
      }
      return next;
    });
    let sleepCalls = 0;
    const manager = createSidecarManager({
      config: config({ startupTimeoutMs: 1 }),
      health,
      spawnProcess: spawn,
      sleepMs: async () => {
        sleepCalls += 1;
        if (sleepCalls === 1) {
          spawn.mock.results[0]?.value.emit("exit", 1, null);
        }
      },
      nowMs: (() => {
        const values = [0, 0, 2, 0, 0];
        return () => values.shift() ?? 2;
      })(),
      randomUUID: () => "token-respawn-starting"
    });

    await expect(manager.ensureRunning()).rejects.toThrow(
      "Timed out waiting for Sonar sidecar to become healthy"
    );
    expect(manager.status()).toMatchObject({ state: "unavailable", pid: undefined });

    await manager.ensureRunning();

    expect(spawn).toHaveBeenCalledTimes(2);
    expect(manager.status()).toMatchObject({ state: "running", pid: 202 });
  });

  it("clears a running child that exits so a later ensureRunning can respawn", async () => {
    let healthAttempts = 0;
    const health = vi.fn(async () => {
      healthAttempts += 1;
      if (healthAttempts === 2 || healthAttempts === 4) {
        return { ok: true };
      }
      throw new Error(`unavailable ${healthAttempts}`);
    });
    const firstProcess = controllableProcess(303);
    const secondProcess = controllableProcess(404);
    const spawn = vi.fn().mockReturnValueOnce(firstProcess).mockReturnValueOnce(secondProcess);
    const manager = createSidecarManager({
      config: config(),
      health,
      spawnProcess: spawn,
      sleepMs: async () => undefined,
      randomUUID: () => "token-respawn-running"
    });

    await manager.ensureRunning();
    expect(manager.status()).toMatchObject({ state: "running", pid: 303 });

    firstProcess.emit("exit", 0, null);

    expect(manager.status()).toMatchObject({ state: "unavailable", pid: undefined });

    await manager.ensureRunning();

    expect(spawn).toHaveBeenCalledTimes(2);
    expect(manager.status()).toMatchObject({ state: "running", pid: 404 });
  });
});
