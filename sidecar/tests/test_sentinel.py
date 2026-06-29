from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sonar_sidecar.recorder import AudioBuffer
from sonar_sidecar.sentinel import SoundSentinel


def dt(seconds: int) -> datetime:
    return datetime(2026, 6, 27, tzinfo=timezone.utc) + timedelta(seconds=seconds)


def audio(start: int, loudness_db: float) -> AudioBuffer:
    return AudioBuffer(
        samples=[0.0],
        sample_rate=16_000,
        started_at=dt(start),
        ended_at=dt(start + 1),
        loudness_db=loudness_db,
    )


def test_sentinel_calibrates_quiet_background_without_triggering():
    sentinel = SoundSentinel(activity_threshold_db=8, calibration_samples=2)

    first = sentinel.observe(audio(0, -60.0))
    second = sentinel.observe(audio(2, -59.0))

    assert first.triggered is False
    assert second.triggered is False
    assert sentinel.status()["baselineDb"] == -59.5


def test_sentinel_triggers_when_sound_rises_above_background():
    sentinel = SoundSentinel(activity_threshold_db=8, calibration_samples=1)
    sentinel.observe(audio(0, -60.0))

    decision = sentinel.observe(audio(2, -45.0))

    assert decision.triggered is True
    assert decision.reason == "activity"
    assert decision.baseline_db == -60.0
    assert decision.loudness_db == -45.0


def test_sentinel_respects_trigger_cooldown_for_repeated_activity():
    sentinel = SoundSentinel(
        activity_threshold_db=8,
        calibration_samples=1,
        min_trigger_interval_seconds=20,
    )
    sentinel.observe(audio(0, -60.0))
    first = sentinel.observe(audio(2, -45.0))
    second = sentinel.observe(audio(10, -44.0))

    assert first.triggered is True
    assert second.triggered is False
    assert second.reason == "cooldown"


def test_sentinel_triggers_low_frequency_background_check():
    sentinel = SoundSentinel(
        activity_threshold_db=8,
        calibration_samples=1,
        background_check_seconds=60,
        min_trigger_interval_seconds=0,
    )
    sentinel.observe(audio(0, -50.0))
    first = sentinel.observe(audio(61, -50.0))
    second = sentinel.observe(audio(90, -50.0))

    assert first.triggered is True
    assert first.reason == "background_check"
    assert second.triggered is False
