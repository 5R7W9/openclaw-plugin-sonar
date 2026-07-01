const DEFAULT_IGNORED_CATEGORIES = ["Silence", "White noise", "Noise"];
export function resolveConfig(raw) {
    return {
        gatewayUrl: readString(raw?.gatewayUrl, "http://127.0.0.1:8765"),
        autoStart: readBoolean(raw?.autoStart, true),
        pythonPath: readString(raw?.pythonPath, "python3"),
        sidecarScript: readOptionalString(raw?.sidecarScript),
        startupTimeoutMs: readPositiveInteger(raw?.startupTimeoutMs, 15000),
        requestTimeoutMs: readPositiveInteger(raw?.requestTimeoutMs, 20000),
        defaultListenSeconds: readBoundedNumber(raw?.defaultListenSeconds, 5, 1, 15),
        eventRetentionHours: readPositiveNumber(raw?.eventRetentionHours, 48),
        maxEvents: readPositiveInteger(raw?.maxEvents, 1000),
        minConfidence: readConfidence(raw?.minConfidence, 0.25),
        ignoredCategories: readStringArray(raw?.ignoredCategories, DEFAULT_IGNORED_CATEGORIES),
        ffmpegPath: readOptionalString(raw?.ffmpegPath),
        ffmpegInputFormat: readString(raw?.ffmpegInputFormat, "alsa"),
        audioDevice: readOptionalString(raw?.audioDevice),
        diaryAutoStart: readBoolean(raw?.diaryAutoStart, false),
        diaryProbeSeconds: readBoundedNumber(raw?.diaryProbeSeconds, 1, 0.1, 15),
        diaryClassificationSeconds: readBoundedNumber(raw?.diaryClassificationSeconds, 5, 1, 15),
        diaryIdleSleepSeconds: readBoundedNumber(raw?.diaryIdleSleepSeconds, 2, 0.1),
        diaryActivityThresholdDb: readBoundedNumber(raw?.diaryActivityThresholdDb, 8, 0),
        diaryCalibrationSamples: readPositiveInteger(raw?.diaryCalibrationSamples, 3),
        diaryMinTriggerIntervalSeconds: readBoundedNumber(raw?.diaryMinTriggerIntervalSeconds, 20, 0),
        diaryBackgroundCheckSeconds: readBoundedNumber(raw?.diaryBackgroundCheckSeconds, 600, 0),
        logDirectory: readString(raw?.logDirectory, "~/.openclaw/sonar/events")
    };
}
function readString(value, fallback) {
    return typeof value === "string" && value.trim().length > 0 ? value.trim() : fallback;
}
function readOptionalString(value) {
    return typeof value === "string" && value.trim().length > 0 ? value.trim() : undefined;
}
function readBoolean(value, fallback) {
    return typeof value === "boolean" ? value : fallback;
}
function readPositiveNumber(value, fallback) {
    return typeof value === "number" && Number.isFinite(value) && value > 0 ? value : fallback;
}
function readPositiveInteger(value, fallback) {
    return typeof value === "number" && Number.isInteger(value) && value > 0 ? value : fallback;
}
function readBoundedNumber(value, fallback, minimum, maximum) {
    if (typeof value !== "number" || !Number.isFinite(value)) {
        return fallback;
    }
    if (value < minimum) {
        return fallback;
    }
    if (maximum !== undefined && value > maximum) {
        return fallback;
    }
    return value;
}
function readConfidence(value, fallback) {
    return typeof value === "number" && Number.isFinite(value) && value >= 0 && value <= 1
        ? value
        : fallback;
}
function readStringArray(value, fallback) {
    if (!Array.isArray(value)) {
        return [...fallback];
    }
    const entries = value
        .filter((entry) => typeof entry === "string")
        .map((entry) => entry.trim())
        .filter((entry) => entry.length > 0);
    return entries.length > 0 ? entries : [...fallback];
}
