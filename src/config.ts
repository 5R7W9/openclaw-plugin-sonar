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

const DEFAULT_IGNORED_CATEGORIES = ["Silence", "White noise", "Noise"];

export function resolveConfig(raw: Record<string, unknown> | undefined): SonarConfig {
  return {
    gatewayUrl: readString(raw?.gatewayUrl, "http://127.0.0.1:8765"),
    autoStart: readBoolean(raw?.autoStart, true),
    pythonPath: readString(raw?.pythonPath, "python3"),
    sidecarScript: readOptionalString(raw?.sidecarScript),
    startupTimeoutMs: readPositiveInteger(raw?.startupTimeoutMs, 15000),
    requestTimeoutMs: readPositiveInteger(raw?.requestTimeoutMs, 20000),
    defaultListenSeconds: readPositiveNumber(raw?.defaultListenSeconds, 5),
    eventRetentionHours: readPositiveNumber(raw?.eventRetentionHours, 48),
    maxEvents: readPositiveNumber(raw?.maxEvents, 1000),
    minConfidence: readConfidence(raw?.minConfidence, 0.25),
    ignoredCategories: readStringArray(raw?.ignoredCategories, DEFAULT_IGNORED_CATEGORIES),
    ffmpegPath: readOptionalString(raw?.ffmpegPath),
    audioDevice: readOptionalString(raw?.audioDevice),
    diaryAutoStart: readBoolean(raw?.diaryAutoStart, false),
    diaryProbeSeconds: readPositiveNumber(raw?.diaryProbeSeconds, 1),
    diaryClassificationSeconds: readPositiveNumber(raw?.diaryClassificationSeconds, 5),
    diaryIdleSleepSeconds: readPositiveNumber(raw?.diaryIdleSleepSeconds, 2),
    diaryActivityThresholdDb: readPositiveNumber(raw?.diaryActivityThresholdDb, 8),
    diaryCalibrationSamples: readPositiveInteger(raw?.diaryCalibrationSamples, 3),
    diaryMinTriggerIntervalSeconds: readPositiveNumber(raw?.diaryMinTriggerIntervalSeconds, 20),
    diaryBackgroundCheckSeconds: readPositiveNumber(raw?.diaryBackgroundCheckSeconds, 600),
    logDirectory: readString(raw?.logDirectory, "~/.openclaw/sonar/events")
  };
}

function readString(value: unknown, fallback: string): string {
  return typeof value === "string" && value.trim().length > 0 ? value.trim() : fallback;
}

function readOptionalString(value: unknown): string | undefined {
  return typeof value === "string" && value.trim().length > 0 ? value.trim() : undefined;
}

function readBoolean(value: unknown, fallback: boolean): boolean {
  return typeof value === "boolean" ? value : fallback;
}

function readPositiveNumber(value: unknown, fallback: number): number {
  return typeof value === "number" && Number.isFinite(value) && value > 0 ? value : fallback;
}

function readPositiveInteger(value: unknown, fallback: number): number {
  return typeof value === "number" && Number.isInteger(value) && value > 0 ? value : fallback;
}

function readConfidence(value: unknown, fallback: number): number {
  return typeof value === "number" && Number.isFinite(value) && value > 0 && value <= 1
    ? value
    : fallback;
}

function readStringArray(value: unknown, fallback: string[]): string[] {
  if (!Array.isArray(value)) {
    return [...fallback];
  }
  const entries = value
    .filter((entry): entry is string => typeof entry === "string")
    .map((entry) => entry.trim())
    .filter((entry) => entry.length > 0);
  return entries.length > 0 ? entries : [...fallback];
}
