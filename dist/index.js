import { Type } from "typebox";
import { defineToolPlugin } from "openclaw/plugin-sdk/tool-plugin";
import { resolveConfig } from "./config.js";
import { createSidecarClient } from "./sidecar-client.js";
import { createSidecarManager } from "./sidecar-manager.js";
const defaultDeps = {
    resolveConfig,
    createSidecarManager,
    createSidecarClient
};
const configSchema = Type.Object({
    gatewayUrl: Type.Optional(Type.String({ default: "http://127.0.0.1:8765" })),
    autoStart: Type.Optional(Type.Boolean({ default: true })),
    pythonPath: Type.Optional(Type.String({ default: "python3" })),
    sidecarScript: Type.Optional(Type.String()),
    startupTimeoutMs: Type.Optional(Type.Integer({ default: 15000, minimum: 1 })),
    requestTimeoutMs: Type.Optional(Type.Integer({ default: 20000, minimum: 1 })),
    defaultListenSeconds: Type.Optional(Type.Number({ default: 5, minimum: 1, maximum: 15 })),
    eventRetentionHours: Type.Optional(Type.Number({ default: 48, minimum: 1 })),
    maxEvents: Type.Optional(Type.Integer({ default: 1000, minimum: 1 })),
    minConfidence: Type.Optional(Type.Number({ default: 0.25, minimum: 0, maximum: 1 })),
    ignoredCategories: Type.Optional(Type.Array(Type.String(), { default: ["Silence", "White noise", "Noise"] })),
    ffmpegPath: Type.Optional(Type.String()),
    ffmpegInputFormat: Type.Optional(Type.String({ default: "alsa" })),
    audioDevice: Type.Optional(Type.String()),
    diaryAutoStart: Type.Optional(Type.Boolean({ default: false })),
    diaryProbeSeconds: Type.Optional(Type.Number({ default: 1, minimum: 0.1, maximum: 15 })),
    diaryClassificationSeconds: Type.Optional(Type.Number({ default: 5, minimum: 1, maximum: 15 })),
    diaryIdleSleepSeconds: Type.Optional(Type.Number({ default: 2, minimum: 0.1 })),
    diaryActivityThresholdDb: Type.Optional(Type.Number({ default: 8, minimum: 0 })),
    diaryCalibrationSamples: Type.Optional(Type.Integer({ default: 3, minimum: 1 })),
    diaryMinTriggerIntervalSeconds: Type.Optional(Type.Number({ default: 20, minimum: 0 })),
    diaryBackgroundCheckSeconds: Type.Optional(Type.Number({ default: 600, minimum: 0 })),
    logDirectory: Type.Optional(Type.String({ default: "~/.openclaw/sonar/events" }))
}, { additionalProperties: false });
export function createSonarPlugin(deps = defaultDeps) {
    const runtime = createSonarRuntimeAccessors(deps);
    return defineToolPlugin({
        id: "openclaw-sonar",
        name: "Sonar",
        description: "Sense local non-verbal ambient sounds through a managed YAMNet sidecar.",
        configSchema,
        tools: (tool) => [
            tool({
                name: "sonar_listen",
                label: "Sonar Listen",
                description: "Record a short local microphone sample and classify ambient non-speech sounds.",
                optional: true,
                parameters: Type.Object({
                    durationSeconds: Type.Optional(Type.Number({ minimum: 1, maximum: 15 })),
                    minConfidence: Type.Optional(Type.Number({ minimum: 0, maximum: 1 }))
                }),
                async execute(params, config) {
                    return runtime.listen(params, config);
                }
            }),
            tool({
                name: "sonar_recent",
                label: "Sonar Recent",
                description: "Query recent structured ambient sound events from the Sonar diary.",
                optional: true,
                parameters: Type.Object({
                    minutes: Type.Optional(Type.Number({ minimum: 1, maximum: 360 })),
                    since: Type.Optional(Type.String()),
                    until: Type.Optional(Type.String()),
                    labels: Type.Optional(Type.Array(Type.String())),
                    limit: Type.Optional(Type.Number({ minimum: 1, maximum: 200 })),
                    summary: Type.Optional(Type.Boolean())
                }),
                async execute(params, config) {
                    return runtime.recent(params, config);
                }
            }),
            tool({
                name: "sonar_status",
                label: "Sonar Status",
                description: "Report sidecar, model, microphone, diary, and dependency status.",
                parameters: Type.Object({}),
                async execute(params, config) {
                    return runtime.status(params, config);
                }
            }),
            tool({
                name: "sonar_day",
                label: "Sonar Day",
                description: "Query one UTC day of structured ambient sound events from the lightweight diary.",
                optional: true,
                parameters: Type.Object({
                    date: Type.Optional(Type.String()),
                    labels: Type.Optional(Type.Array(Type.String())),
                    limit: Type.Optional(Type.Number({ minimum: 1, maximum: 500 })),
                    summary: Type.Optional(Type.Boolean())
                }),
                async execute(params, config) {
                    return runtime.day(params, config);
                }
            }),
            tool({
                name: "sonar_start_diary",
                label: "Sonar Start Diary",
                description: "Start the lightweight always-on ambient sound diary.",
                optional: true,
                parameters: Type.Object({
                    minConfidence: Type.Optional(Type.Number({ minimum: 0, maximum: 1 }))
                }),
                async execute(params, config) {
                    return runtime.startDiary(params, config);
                }
            }),
            tool({
                name: "sonar_stop_diary",
                label: "Sonar Stop Diary",
                description: "Stop the lightweight always-on ambient sound diary.",
                optional: true,
                parameters: Type.Object({}),
                async execute(params, config) {
                    return runtime.stopDiary(params, config);
                }
            })
        ]
    });
}
export default createSonarPlugin();
export function createSonarRuntimeAccessors(deps = defaultDeps) {
    let cachedRuntime;
    function getRuntime(rawConfig) {
        const config = deps.resolveConfig(rawConfig);
        const cacheKey = JSON.stringify(config);
        if (!cachedRuntime || cachedRuntime.cacheKey !== cacheKey) {
            cachedRuntime = {
                cacheKey,
                runtime: createSonarRuntime(config, deps)
            };
        }
        return cachedRuntime.runtime;
    }
    async function executeSidecarRequest(rawConfig, request) {
        try {
            const runtime = getRuntime(rawConfig);
            await runtime.manager.ensureRunning();
            const payload = await request(runtime);
            return formatToolResult(payload);
        }
        catch (error) {
            return `Sonar error: ${formatError(error)}`;
        }
    }
    return {
        listen: (params, rawConfig) => executeSidecarRequest(rawConfig, ({ client }) => client.listen({
            durationSeconds: params.durationSeconds,
            minConfidence: params.minConfidence
        })),
        recent: (params, rawConfig) => executeSidecarRequest(rawConfig, ({ client }) => client.events({
            minutes: params.minutes,
            since: params.since,
            until: params.until,
            labels: params.labels,
            limit: params.limit,
            summary: params.summary
        })),
        day: (params, rawConfig) => executeSidecarRequest(rawConfig, ({ client }) => client.day({
            date: params.date,
            labels: params.labels,
            limit: params.limit,
            summary: params.summary
        })),
        status: async (_params, rawConfig) => {
            try {
                const { manager, client } = getRuntime(rawConfig);
                try {
                    const health = await client.health();
                    return formatToolResult({
                        manager: manager.status(),
                        health
                    });
                }
                catch (error) {
                    const managerStatus = manager.status();
                    const healthState = managerStatus.state === "starting" ? "starting" : "not_ready";
                    return formatToolResult({
                        manager: managerStatus,
                        health: {
                            ok: false,
                            state: healthState,
                            message: healthState === "starting"
                                ? "Sonar sidecar is starting; retry shortly."
                                : "Sonar sidecar is not ready. Call sonar_listen to start it, or retry shortly if another call is starting it.",
                            detail: formatError(error)
                        }
                    });
                }
            }
            catch (error) {
                return `Sonar error: ${formatError(error)}`;
            }
        },
        startDiary: (params, rawConfig) => executeSidecarRequest(rawConfig, ({ client }) => client.startDiary({
            minConfidence: params.minConfidence
        })),
        stopDiary: (_params, rawConfig) => executeSidecarRequest(rawConfig, ({ client }) => client.stopDiary())
    };
}
function createSonarRuntime(config, deps) {
    const manager = deps.createSidecarManager({ config });
    const client = deps.createSidecarClient({
        gatewayUrl: config.gatewayUrl,
        token: manager.token,
        timeoutMs: config.requestTimeoutMs
    });
    return { manager, client };
}
function formatToolResult(payload) {
    return typeof payload === "string" ? payload : JSON.stringify(payload, null, 2);
}
function formatError(error) {
    return error instanceof Error ? error.message : String(error);
}
