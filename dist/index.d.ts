import { resolveConfig } from "./config.js";
import { createSidecarClient } from "./sidecar-client.js";
import { createSidecarManager } from "./sidecar-manager.js";
export interface SonarToolDeps {
    resolveConfig: typeof resolveConfig;
    createSidecarManager: typeof createSidecarManager;
    createSidecarClient: typeof createSidecarClient;
}
interface SonarListenParams {
    durationSeconds?: number;
    minConfidence?: number;
}
interface SonarRecentParams {
    minutes?: number;
    since?: string;
    until?: string;
    labels?: string[];
    limit?: number;
    summary?: boolean;
}
interface SonarStartDiaryParams {
    minConfidence?: number;
}
interface SonarDayParams {
    date?: string;
    labels?: string[];
    limit?: number;
    summary?: boolean;
}
export declare function createSonarPlugin(deps?: SonarToolDeps): import("openclaw/plugin-sdk/tool-plugin").DefinedToolPluginEntry;
declare const _default: import("openclaw/plugin-sdk/tool-plugin").DefinedToolPluginEntry;
export default _default;
export declare function createSonarRuntimeAccessors(deps?: SonarToolDeps): {
    listen: (params: SonarListenParams, rawConfig: unknown) => Promise<string>;
    recent: (params: SonarRecentParams, rawConfig: unknown) => Promise<string>;
    day: (params: SonarDayParams, rawConfig: unknown) => Promise<string>;
    status: (_params: object, rawConfig: unknown) => Promise<string>;
    startDiary: (params: SonarStartDiaryParams, rawConfig: unknown) => Promise<string>;
    stopDiary: (_params: object, rawConfig: unknown) => Promise<string>;
};
