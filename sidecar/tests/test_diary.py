from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sonar_sidecar.classifier import Classification
from sonar_sidecar.config import SidecarConfig
from sonar_sidecar.diary import DiaryController
from sonar_sidecar.events import EventStore
from sonar_sidecar.recorder import AudioBuffer
from fakes import FakeClassifier


def dt(seconds: int) -> datetime:
    return datetime(2026, 6, 27, tzinfo=timezone.utc) + timedelta(seconds=seconds)


class SequenceRecorder:
    def __init__(self, loudness_values: list[float]):
        self.loudness_values = list(loudness_values)
        self.calls: list[float] = []

    def record(
        self,
        duration_seconds: float,
        captured_at: datetime | None = None,
    ) -> AudioBuffer:
        self.calls.append(duration_seconds)
        loudness = self.loudness_values.pop(0) if self.loudness_values else -60.0
        started_at = captured_at or dt(0)
        return AudioBuffer(
            samples=[0.1, -0.1],
            sample_rate=16_000,
            started_at=started_at,
            ended_at=started_at + timedelta(seconds=duration_seconds),
            loudness_db=loudness,
        )

    def status(self) -> dict:
        return {"available": True, "device": "sequence"}


def make_diary(
    loudness_values: list[float],
    *,
    classifier: FakeClassifier | None = None,
) -> tuple[DiaryController, EventStore, SequenceRecorder, FakeClassifier]:
    config = SidecarConfig(
        diary_auto_start=False,
        diary_probe_seconds=1,
        diary_classification_seconds=3,
        diary_activity_threshold_db=8,
        diary_calibration_samples=1,
        diary_min_trigger_interval_seconds=0,
        diary_background_check_seconds=600,
        min_confidence=0.25,
    )
    store = EventStore(retention_hours=config.event_retention_hours, max_events=config.max_events)
    recorder = SequenceRecorder(loudness_values)
    effective_classifier = classifier or FakeClassifier([Classification("Door", 0.9)])
    diary = DiaryController(
        config,
        recorder,
        effective_classifier,
        store,
        enable_background=False,
    )
    return diary, store, recorder, effective_classifier


def test_diary_quiet_tick_only_updates_sentinel_without_classifying():
    diary, store, recorder, classifier = make_diary([-60.0])
    diary.start(now=dt(0))

    result = diary.tick_once(now=dt(0))

    assert result["ok"] is True
    assert result["decision"]["triggered"] is False
    assert recorder.calls == [1]
    assert store.query(now=dt(1)).events == []
    assert classifier.loaded is True


def test_diary_activity_tick_records_classified_events():
    diary, store, recorder, _classifier = make_diary([-60.0, -45.0, -44.0])
    diary.start(now=dt(0))
    diary.tick_once(now=dt(0))

    result = diary.tick_once(now=dt(2))

    assert result["ok"] is True
    assert result["decision"]["reason"] == "activity"
    assert recorder.calls == [1, 1, 3]
    assert [event["label"] for event in result["events"]] == ["Door"]
    assert [event.label for event in store.query(now=dt(10)).events] == ["Door"]


def test_diary_start_and_stop_are_idempotent():
    diary, _store, _recorder, _classifier = make_diary([-60.0])

    first = diary.start(now=dt(0))
    second = diary.start(now=dt(10))
    stopped = diary.stop()
    stopped_again = diary.stop()

    assert first["running"] is True
    assert second["startedAt"] == first["startedAt"]
    assert stopped["running"] is False
    assert stopped_again["running"] is False
