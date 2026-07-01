import { describe, expect, it } from "vitest";
import { readFileSync } from "node:fs";
import entry, {
  createSonarPlugin,
  type SonarToolDeps
} from "./index.js";
import { getToolPluginMetadata } from "openclaw/plugin-sdk/tool-plugin";
import type { SonarConfig } from "./config.js";

const toolNames = [
  "sonar_listen",
  "sonar_recent",
  "sonar_status",
  "sonar_day",
  "sonar_start_diary",
  "sonar_stop_diary"
];

const resolvedConfig: SonarConfig = {
  gatewayUrl: "http://resolved.local:9876",
  autoStart: true,
  pythonPath: "python3",
  sidecarScript: "/tmp/sonar-sidecar.py",
  startupTimeoutMs: 1500,
  requestTimeoutMs: 3210,
  defaultListenSeconds: 5,
  eventRetentionHours: 48,
  maxEvents: 1000,
  minConfidence: 0.25,
  ignoredCategories: ["Silence"],
  diaryAutoStart: false,
  diaryProbeSeconds: 1,
  diaryClassificationSeconds: 5,
  diaryIdleSleepSeconds: 2,
  diaryActivityThresholdDb: 8,
  diaryCalibrationSamples: 3,
  diaryMinTriggerIntervalSeconds: 20,
  diaryBackgroundCheckSeconds: 600,
  ffmpegInputFormat: "alsa",
  logDirectory: "~/.openclaw/sonar/events"
};

function createToolDeps(overrides: {
  ensureRunning?: () => Promise<void>;
  health?: () => Promise<unknown>;
  listen?: (params: Record<string, unknown>) => Promise<unknown>;
  events?: (params: Record<string, unknown>) => Promise<unknown>;
  day?: (params: Record<string, unknown>) => Promise<unknown>;
  startDiary?: (params: Record<string, unknown>) => Promise<unknown>;
  stopDiary?: () => Promise<unknown>;
  status?: () => unknown;
} = {}) {
  const calls: {
    rawConfig?: Record<string, unknown>;
    managerConfig?: SonarConfig;
    clientOptions?: { gatewayUrl: string; token?: string; timeoutMs: number };
    managerCreateCount: number;
    clientCreateCount: number;
    ensureRunningCount: number;
    listenParams?: Record<string, unknown>;
    eventsParams?: Record<string, unknown>;
    dayParams?: Record<string, unknown>;
    startDiaryParams?: Record<string, unknown>;
    stopDiaryCount: number;
  } = { managerCreateCount: 0, clientCreateCount: 0, ensureRunningCount: 0, stopDiaryCount: 0 };

  const deps: SonarToolDeps = {
    resolveConfig: (raw) => {
      calls.rawConfig = raw;
      return resolvedConfig;
    },
    createSidecarManager: ({ config }) => {
      calls.managerCreateCount += 1;
      const token = `test-token-${calls.managerCreateCount}`;
      calls.managerConfig = config;
      return {
        token,
        ensureRunning: async () => {
          calls.ensureRunningCount += 1;
          await overrides.ensureRunning?.();
        },
        status: () =>
          overrides.status?.() ?? {
            gatewayUrl: resolvedConfig.gatewayUrl,
            autoStart: true,
            state: "running",
            sidecarScript: resolvedConfig.sidecarScript ?? ""
          }
      };
    },
    createSidecarClient: (options) => {
      calls.clientCreateCount += 1;
      calls.clientOptions = options;
      return {
        health: overrides.health ?? (async () => ({ ok: true })),
        listen: async (params) => {
          calls.listenParams = params;
          return overrides.listen?.(params) ?? { ok: true };
        },
        events: async (params) => {
          calls.eventsParams = params;
          return overrides.events?.(params) ?? { ok: true };
        },
        day: async (params) => {
          calls.dayParams = params;
          return overrides.day?.(params) ?? { ok: true };
        },
        startDiary: async (params) => {
          calls.startDiaryParams = params;
          return overrides.startDiary?.(params) ?? { ok: true };
        },
        stopDiary: async () => {
          calls.stopDiaryCount += 1;
          return overrides.stopDiary?.() ?? { ok: true };
        }
      };
    }
  };

  return { calls, deps };
}

function registeredTools(plugin: ReturnType<typeof createSonarPlugin>, config: Record<string, unknown> = {}) {
  const tools = new Map<
    string,
    {
      execute: (
        toolCallId: string,
        params: Record<string, unknown>,
        signal?: AbortSignal,
        onUpdate?: unknown
      ) => Promise<unknown>;
    }
  >();
  plugin.register({
    pluginConfig: config,
    registerTool: (tool: { name: string; execute: (toolCallId: string, params: Record<string, unknown>) => Promise<unknown> }) => {
      tools.set(tool.name, tool);
    }
  } as never);
  return tools;
}

function toolText(result: unknown): string {
  if (typeof result === "string") {
    return result;
  }
  if (result && typeof result === "object" && "details" in result) {
    return String((result as { details: unknown }).details);
  }
  throw new Error("tool result did not include text details");
}

describe("openclaw-sonar plugin metadata", () => {
  it("declares the OpenClaw tool metadata", () => {
    const metadata = getToolPluginMetadata(entry);
    expect(metadata?.id).toBe("openclaw-sonar");
    expect(metadata?.tools.map((tool) => tool.name)).toEqual([
      "sonar_listen",
      "sonar_recent",
      "sonar_status",
      "sonar_day",
      "sonar_start_diary",
      "sonar_stop_diary"
    ]);
  });

  it("keeps microphone and diary data tools optional by default", () => {
    const metadata = getToolPluginMetadata(entry);
    const optionalByName = Object.fromEntries(
      metadata?.tools.map((tool) => [tool.name, tool.optional === true]) ?? []
    );
    expect(optionalByName.sonar_listen).toBe(true);
    expect(optionalByName.sonar_recent).toBe(true);
    expect(optionalByName.sonar_status).toBe(false);
    expect(optionalByName.sonar_day).toBe(true);
    expect(optionalByName.sonar_start_diary).toBe(true);
    expect(optionalByName.sonar_stop_diary).toBe(true);
  });

  it("keeps tools present when created with injected runtime dependencies", () => {
    const metadata = getToolPluginMetadata(createSonarPlugin(createToolDeps().deps));
    expect(metadata?.tools.map((tool) => tool.name)).toEqual(toolNames);
  });

  it("declares strict config fields and runtime bounds consistently with resolver", () => {
    const metadata = getToolPluginMetadata(entry);
    expect(metadata?.configSchema.additionalProperties).toBe(false);
    expect(metadata?.configSchema.properties).toMatchObject({
      ffmpegPath: { type: "string" },
      ffmpegInputFormat: { type: "string", default: "alsa" },
      audioDevice: { type: "string" },
      defaultListenSeconds: { minimum: 1, maximum: 15 },
      eventRetentionHours: { minimum: 1 },
      maxEvents: { type: "integer", minimum: 1 },
      minConfidence: { minimum: 0, maximum: 1 },
      diaryProbeSeconds: { minimum: 0.1, maximum: 15 },
      diaryClassificationSeconds: { minimum: 1, maximum: 15 },
      diaryIdleSleepSeconds: { minimum: 0.1 },
      diaryActivityThresholdDb: { minimum: 0 },
      diaryMinTriggerIntervalSeconds: { minimum: 0 },
      diaryBackgroundCheckSeconds: { minimum: 0 },
      logDirectory: { type: "string" }
    });
  });

  it("ships a native OpenClaw manifest with matching tool contracts", () => {
    const manifest = JSON.parse(readFileSync("openclaw.plugin.json", "utf-8")) as {
      enabledByDefault?: boolean;
      contracts?: { tools?: string[] };
      toolMetadata?: Record<string, { optional?: boolean }>;
    };

    expect(manifest.enabledByDefault).toBeUndefined();
    expect(manifest.contracts?.tools).toEqual(toolNames);
    expect(manifest.toolMetadata?.sonar_listen?.optional).toBe(true);
    expect(manifest.toolMetadata?.sonar_recent?.optional).toBe(true);
    expect(manifest.toolMetadata?.sonar_day?.optional).toBe(true);
    expect(manifest.toolMetadata?.sonar_start_diary?.optional).toBe(true);
    expect(manifest.toolMetadata?.sonar_stop_diary?.optional).toBe(true);
    expect(manifest.contracts?.tools).not.toContain("sonar_start_monitor");
  });
});

describe("openclaw-sonar tool execution", () => {
  it("reuses one runtime and token across sequential tool calls from the same plugin instance", async () => {
    const { calls, deps } = createToolDeps();
    const tools = registeredTools(createSonarPlugin(deps));

    await tools.get("sonar_listen")?.execute("listen-call", { durationSeconds: 2 });
    await tools.get("sonar_recent")?.execute("recent-call", { minutes: 5 });

    expect(calls.managerCreateCount).toBe(1);
    expect(calls.clientCreateCount).toBe(1);
    expect(calls.clientOptions?.token).toBe("test-token-1");
    expect(calls.ensureRunningCount).toBe(2);
    expect(calls.listenParams).toEqual({ durationSeconds: 2, minConfidence: undefined });
    expect(calls.eventsParams).toEqual({
      minutes: 5,
      since: undefined,
      until: undefined,
      labels: undefined,
      limit: undefined,
      summary: undefined
    });
  });

  it("wires sonar_listen through the manager and sidecar client", async () => {
    const payload = {
      ok: true,
      capturedAt: "2026-06-27T00:00:00.000Z",
      top: [{ label: "Keyboard typing", confidence: 0.82 }]
    };
    const { calls, deps } = createToolDeps({
      listen: async () => payload
    });
    const rawConfig = { gatewayUrl: "http://configured.local:8765", requestTimeoutMs: 99 };
    const tools = registeredTools(createSonarPlugin(deps), rawConfig);

    const result = await tools
      .get("sonar_listen")
      ?.execute("listen-call", { durationSeconds: 3, minConfidence: 0.7 });

    expect(toolText(result)).toBe(JSON.stringify(payload, null, 2));
    expect(calls.rawConfig).toBe(rawConfig);
    expect(calls.managerConfig).toBe(resolvedConfig);
    expect(calls.clientOptions).toEqual({
      gatewayUrl: resolvedConfig.gatewayUrl,
      token: "test-token-1",
      timeoutMs: resolvedConfig.requestTimeoutMs
    });
    expect(calls.ensureRunningCount).toBe(1);
    expect(calls.listenParams).toEqual({ durationSeconds: 3, minConfidence: 0.7 });
  });

  it("returns a formatted Sonar error when a sidecar request cannot start", async () => {
    const { calls, deps } = createToolDeps({
      ensureRunning: async () => {
        throw new Error("sidecar offline");
      }
    });
    const tools = registeredTools(createSonarPlugin(deps));

    const result = await tools.get("sonar_recent")?.execute("recent-call", { minutes: 5 });

    expect(toolText(result)).toBe("Sonar error: sidecar offline");
    expect(calls.ensureRunningCount).toBe(1);
    expect(calls.eventsParams).toBeUndefined();
  });

  it("includes manager status and sidecar health in sonar_status", async () => {
    const managerStatus = {
      gatewayUrl: resolvedConfig.gatewayUrl,
      autoStart: true,
      state: "running",
      pid: 1234,
      sidecarScript: resolvedConfig.sidecarScript
    };
    const health = {
      ok: true,
      model: { name: "YAMNet", loaded: true },
      diary: { running: true }
    };
    const { calls, deps } = createToolDeps({
      status: () => managerStatus,
      health: async () => health
    });
    const tools = registeredTools(createSonarPlugin(deps));

    const result = await tools.get("sonar_status")?.execute("status-call", {});

    expect(JSON.parse(toolText(result))).toEqual({
      manager: managerStatus,
      health
    });
    expect(calls.ensureRunningCount).toBe(0);
  });

  it("returns a clear not-ready status when sonar_status cannot reach the sidecar", async () => {
    const managerStatus = {
      gatewayUrl: resolvedConfig.gatewayUrl,
      autoStart: true,
      state: "unknown",
      sidecarScript: resolvedConfig.sidecarScript
    };
    const { calls, deps } = createToolDeps({
      status: () => managerStatus,
      health: async () => {
        throw new Error("fetch failed");
      }
    });
    const tools = registeredTools(createSonarPlugin(deps));

    const result = await tools.get("sonar_status")?.execute("status-call", {});

    expect(JSON.parse(toolText(result))).toEqual({
      manager: managerStatus,
      health: {
        ok: false,
        state: "not_ready",
        message: "Sonar sidecar is not ready. Call sonar_listen to start it, or retry shortly if another call is starting it.",
        detail: "fetch failed"
      }
    });
    expect(calls.ensureRunningCount).toBe(0);
  });

  it("wires sonar_day to the sidecar day route", async () => {
    const payload = { ok: true, events: [] };
    const { calls, deps } = createToolDeps({
      day: async () => payload
    });
    const tools = registeredTools(createSonarPlugin(deps));

    const result = await tools
      .get("sonar_day")
      ?.execute("day-call", { date: "2026-06-28", labels: ["Door"], summary: true });

    expect(toolText(result)).toBe(JSON.stringify(payload, null, 2));
    expect(calls.ensureRunningCount).toBe(1);
    expect(calls.dayParams).toEqual({
      date: "2026-06-28",
      labels: ["Door"],
      limit: undefined,
      summary: true
    });
  });

  it("wires sonar_start_diary to the sidecar start route", async () => {
    const payload = { ok: true, diary: { running: true } };
    const { calls, deps } = createToolDeps({
      startDiary: async () => payload
    });
    const tools = registeredTools(createSonarPlugin(deps));

    const result = await tools
      .get("sonar_start_diary")
      ?.execute("start-diary-call", { minConfidence: 0.5 });

    expect(toolText(result)).toBe(JSON.stringify(payload, null, 2));
    expect(calls.ensureRunningCount).toBe(1);
    expect(calls.startDiaryParams).toEqual({ minConfidence: 0.5 });
  });

  it("wires sonar_stop_diary to the sidecar stop route", async () => {
    const payload = { ok: true, diary: { running: false } };
    const { calls, deps } = createToolDeps({
      stopDiary: async () => payload
    });
    const tools = registeredTools(createSonarPlugin(deps));

    const result = await tools.get("sonar_stop_diary")?.execute("stop-diary-call", {});

    expect(toolText(result)).toBe(JSON.stringify(payload, null, 2));
    expect(calls.ensureRunningCount).toBe(1);
    expect(calls.stopDiaryCount).toBe(1);
  });
});
