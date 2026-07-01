export interface SonarConfig {
    gatewayUrl: string;
    autoStart: boolean;
    pythonPath: string;
    sidecarScript?: string;
    startupTimeoutMs: number;
    requestTimeoutMs: number;
    defaultListenSeconds: number;
    eventRetentionHours: number;
    maxEvents: number;
    minConfidence: number;
    ignoredCategories: string[];
    ffmpegPath?: string;
    ffmpegInputFormat: string;
    audioDevice?: string;
    diaryAutoStart: boolean;
    diaryProbeSeconds: number;
    diaryClassificationSeconds: number;
    diaryIdleSleepSeconds: number;
    diaryActivityThresholdDb: number;
    diaryCalibrationSamples: number;
    diaryMinTriggerIntervalSeconds: number;
    diaryBackgroundCheckSeconds: number;
    logDirectory: string;
}
export declare function resolveConfig(raw: Record<string, unknown> | undefined): SonarConfig;
