import { describe, expect, it } from "vitest";
import { resolveConfig } from "./config.js";

describe("sonar config", () => {
  it("returns task defaults when raw config is missing", () => {
    expect(resolveConfig(undefined)).toEqual({
      gatewayUrl: "http://127.0.0.1:8765",
      autoStart: true,
      pythonPath: "python3",
      startupTimeoutMs: 15000,
      requestTimeoutMs: 20000,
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
      logDirectory: "~/.openclaw/sonar/events"
    });
  });

  it("trims valid strings and keeps explicit boolean values", () => {
    expect(
      resolveConfig({
        gatewayUrl: " http://localhost:9999 ",
        autoStart: false,
        pythonPath: " /usr/bin/python3 ",
        sidecarScript: " ./sidecar.py ",
        ffmpegInputFormat: " avfoundation ",
        ignoredCategories: [" Silence ", "Keyboard typing", "  "],
        logDirectory: " /tmp/sonar-events "
      })
    ).toMatchObject({
      gatewayUrl: "http://localhost:9999",
      autoStart: false,
      pythonPath: "/usr/bin/python3",
      sidecarScript: "./sidecar.py",
      ffmpegInputFormat: "avfoundation",
      ignoredCategories: ["Silence", "Keyboard typing"],
      logDirectory: "/tmp/sonar-events"
    });
  });

  it("falls back when values are invalid", () => {
    expect(
      resolveConfig({
        gatewayUrl: " ",
        autoStart: "false",
        pythonPath: "",
        sidecarScript: " ",
        startupTimeoutMs: Number.NaN,
        requestTimeoutMs: -1,
        defaultListenSeconds: 0,
        eventRetentionHours: 0,
        maxEvents: -1000,
        minConfidence: -0.1,
        ignoredCategories: [42, "", "  "],
        diaryAutoStart: "yes",
        diaryProbeSeconds: -1,
        diaryClassificationSeconds: 0,
        diaryIdleSleepSeconds: Number.NaN,
        diaryActivityThresholdDb: Number.POSITIVE_INFINITY,
        diaryCalibrationSamples: 0.5,
        diaryMinTriggerIntervalSeconds: -20,
        diaryBackgroundCheckSeconds: -1,
        ffmpegInputFormat: " ",
        logDirectory: ""
      })
    ).toEqual({
      gatewayUrl: "http://127.0.0.1:8765",
      autoStart: true,
      pythonPath: "python3",
      startupTimeoutMs: 15000,
      requestTimeoutMs: 20000,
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
      logDirectory: "~/.openclaw/sonar/events"
    });
  });

  it("falls back when timeout values are fractional", () => {
    expect(
      resolveConfig({
        startupTimeoutMs: 0.5,
        requestTimeoutMs: 0.5
      })
    ).toMatchObject({
      startupTimeoutMs: 15000,
      requestTimeoutMs: 20000
    });
  });
});
