from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from sonar_sidecar.recorder import AudioBuffer


@dataclass(frozen=True)
class SentinelDecision:
    triggered: bool
    reason: str
    loudness_db: float
    baseline_db: float | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "triggered": self.triggered,
            "reason": self.reason,
            "loudnessDb": self.loudness_db,
            "baselineDb": self.baseline_db,
        }


class SoundSentinel:
    def __init__(
        self,
        *,
        activity_threshold_db: float = 8.0,
        calibration_samples: int = 3,
        background_check_seconds: float = 600.0,
        min_trigger_interval_seconds: float = 20.0,
        quiet_adaptation_rate: float = 0.05,
    ):
        self.activity_threshold_db = max(float(activity_threshold_db), 0.0)
        self.calibration_samples = max(int(calibration_samples), 1)
        self.background_check = timedelta(seconds=max(float(background_check_seconds), 0.0))
        self.min_trigger_interval = timedelta(seconds=max(float(min_trigger_interval_seconds), 0.0))
        self.quiet_adaptation_rate = min(max(float(quiet_adaptation_rate), 0.0), 1.0)
        self._baseline_db: float | None = None
        self._samples_seen = 0
        self._last_trigger_at: datetime | None = None
        self._last_background_check_at: datetime | None = None

    def observe(self, audio: AudioBuffer, *, now: datetime | None = None) -> SentinelDecision:
        observed_at = _aware_utc(now or audio.ended_at)
        loudness_db = audio.loudness_db if audio.loudness_db is not None else -120.0

        if self._samples_seen < self.calibration_samples:
            self._add_calibration_sample(loudness_db)
            return SentinelDecision(False, "calibrating", loudness_db, self._baseline_db)

        baseline = self._baseline_db if self._baseline_db is not None else loudness_db
        if self._in_cooldown(observed_at) and loudness_db - baseline >= self.activity_threshold_db:
            return SentinelDecision(False, "cooldown", loudness_db, baseline)

        if loudness_db - baseline >= self.activity_threshold_db:
            self._last_trigger_at = observed_at
            return SentinelDecision(True, "activity", loudness_db, baseline)

        if self._background_check_due(observed_at):
            self._last_background_check_at = observed_at
            self._last_trigger_at = observed_at
            return SentinelDecision(True, "background_check", loudness_db, baseline)

        self._adapt_quiet_baseline(loudness_db)
        return SentinelDecision(False, "quiet", loudness_db, self._baseline_db)

    def status(self) -> dict[str, Any]:
        return {
            "baselineDb": self._baseline_db,
            "samplesSeen": self._samples_seen,
            "activityThresholdDb": self.activity_threshold_db,
            "backgroundCheckSeconds": self.background_check.total_seconds(),
            "minTriggerIntervalSeconds": self.min_trigger_interval.total_seconds(),
        }

    def _add_calibration_sample(self, loudness_db: float) -> None:
        if self._baseline_db is None:
            self._baseline_db = loudness_db
        else:
            total = self._baseline_db * self._samples_seen + loudness_db
            self._baseline_db = total / (self._samples_seen + 1)
        self._samples_seen += 1

    def _adapt_quiet_baseline(self, loudness_db: float) -> None:
        if self._baseline_db is None:
            self._baseline_db = loudness_db
            return
        self._baseline_db = (
            self._baseline_db * (1.0 - self.quiet_adaptation_rate)
            + loudness_db * self.quiet_adaptation_rate
        )

    def _in_cooldown(self, observed_at: datetime) -> bool:
        if self._last_trigger_at is None:
            return False
        return observed_at - self._last_trigger_at < self.min_trigger_interval

    def _background_check_due(self, observed_at: datetime) -> bool:
        if self.background_check.total_seconds() <= 0:
            return False
        if self._last_background_check_at is None:
            return True
        return observed_at - self._last_background_check_at >= self.background_check


def _aware_utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("sentinel timestamps must be timezone-aware")
    return value.astimezone(timezone.utc)
