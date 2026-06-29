import type { SonarConfig } from "./config.js";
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
export type SpawnProcess = (command: string, args: string[], options: SpawnOptions) => ManagedProcess;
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
export declare function createSidecarManager(options: SidecarManagerOptions): SidecarManager;
