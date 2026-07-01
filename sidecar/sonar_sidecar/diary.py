from __future__ import annotations

from datetime import datetime, timezone
from threading import Event, RLock, Thread
from typing import Any, Mapping

from sonar_sidecar.classifier import Classifier
from sonar_sidecar.config import SidecarConfig
from sonar_sidecar.errors import InvalidRequest, MicrophoneUnavailable, ModelUnavailable
from sonar_sidecar.events import EventStore, merge_classifications, summarize_events, to_iso_z
from sonar_sidecar.params import optional_float
from sonar_sidecar.recorder import Recorder
from sonar_sidecar.sentinel import SoundSentinel


class DiaryController:
    def __init__(
        self,
        config: SidecarConfig,
        recorder: Recorder,
        classifier: Classifier,
        store: EventStore,
        *,
        sentinel: SoundSentinel | None = None,
        enable_background: bool = True,
        operation_lock: RLock | None = None,
    ):
        self.config = config
        self.recorder = recorder
        self.classifier = classifier
        self.store = store
        self.sentinel = sentinel or SoundSentinel(
            activity_threshold_db=config.diary_activity_threshold_db,
            calibration_samples=config.diary_calibration_samples,
            background_check_seconds=config.diary_background_check_seconds,
            min_trigger_interval_seconds=config.diary_min_trigger_interval_seconds,
        )
        self._enable_background = enable_background
        self.operation_lock = operation_lock or RLock()
        self._running = False
        self._started_at: datetime | None = None
        self._min_confidence = config.min_confidence
        self._generation = 0
        self._last_error: str | None = None
        self._last_probe_at: datetime | None = None
        self._last_trigger_at: datetime | None = None
        self._stop_event: Event | None = None
        self._worker_thread: Thread | None = None
        self._lock = RLock()

    def start(
        self,
        request: Mapping[str, Any] | None = None,
        *,
        now: datetime | None = None,
    ) -> dict:
        current_time = _aware_utc(now or datetime.now(timezone.utc), "now")
        min_confidence = optional_float(
            request,
            "minConfidence",
            default=self.config.min_confidence,
        )
        if min_confidence < 0 or min_confidence > 1:
            raise InvalidRequest("minConfidence must be between 0 and 1")
        with self._lock:
            if not self._running:
                self._running = True
                self._generation += 1
                self._started_at = current_time
                self._min_confidence = min_confidence
                self._last_error = None
            if now is None:
                self._ensure_background_loop_locked()
            return self._status_payload_locked()

    def stop(self) -> dict:
        with self._lock:
            self._clear_locked()
            return self._status_payload_locked()

    def status(self) -> dict:
        with self._lock:
            return self._status_payload_locked()

    def tick_once(self, *, now: datetime | None = None) -> dict:
        current_time = _aware_utc(now or datetime.now(timezone.utc), "now")
        with self._lock:
            if not self._running:
                return {"ok": True, **self._status_payload_locked()}
            generation = self._generation
            min_confidence = self._min_confidence

        with self.operation_lock:
            self._ensure_recorder_available()
            probe = self.recorder.record(self.config.diary_probe_seconds, captured_at=current_time)
            decision = self.sentinel.observe(probe, now=probe.ended_at)
            with self._lock:
                self._last_probe_at = probe.ended_at

            if not decision.triggered:
                with self._lock:
                    status = self._status_payload_locked()
                return {
                    "ok": True,
                    "decision": decision.to_dict(),
                    "events": [],
                    "summary": summarize_events([]),
                    **status,
                }

            self._ensure_available()
            audio = self.recorder.record(
                self.config.diary_classification_seconds,
                captured_at=probe.ended_at,
            )
            classifications = self.classifier.classify(audio)
            events = merge_classifications(
                started_at=audio.started_at,
                ended_at=audio.ended_at,
                classifications=classifications,
                min_confidence=min_confidence,
                ignored_categories=set(self.config.ignored_categories),
                loudness_db=audio.loudness_db,
            )
            with self._lock:
                if self._running and self._generation == generation:
                    self.store.add_many(events, now=audio.ended_at)
                    self._last_trigger_at = audio.ended_at
                    returned_events = events
                else:
                    returned_events = []
                status = self._status_payload_locked()
        return {
            "ok": True,
            "decision": decision.to_dict(),
            "events": [event.to_dict() for event in returned_events],
            "summary": summarize_events(returned_events),
            **status,
        }

    def _status_payload_locked(self) -> dict:
        payload: dict[str, Any] = {
            "running": self._running,
            "sentinel": self.sentinel.status(),
        }
        if self._running:
            payload.update(
                {
                    "startedAt": to_iso_z(self._started_at),
                    "minConfidence": self._min_confidence,
                    "probeSeconds": self.config.diary_probe_seconds,
                    "classificationSeconds": self.config.diary_classification_seconds,
                    "idleSleepSeconds": self.config.diary_idle_sleep_seconds,
                    "lastProbeAt": to_iso_z(self._last_probe_at),
                    "lastTriggerAt": to_iso_z(self._last_trigger_at),
                    "lastError": self._last_error,
                }
            )
        return payload

    def _ensure_background_loop_locked(self) -> None:
        if not self._enable_background:
            return
        if self._worker_thread is not None and self._worker_thread.is_alive():
            return
        stop_event = Event()
        generation = self._generation
        worker = Thread(
            target=self._run_background_loop,
            args=(generation, stop_event),
            daemon=True,
            name="openclaw-sonar-diary",
        )
        self._stop_event = stop_event
        self._worker_thread = worker
        worker.start()

    def _run_background_loop(self, generation: int, stop_event: Event) -> None:
        while not stop_event.is_set():
            with self._lock:
                if not self._running or self._generation != generation:
                    return
            try:
                self.tick_once()
                with self._lock:
                    if self._generation == generation:
                        self._last_error = None
            except Exception as exc:
                with self._lock:
                    if self._running and self._generation == generation:
                        self._last_error = str(exc)
            if stop_event.wait(self.config.diary_idle_sleep_seconds):
                return

    def _clear_locked(self) -> None:
        if self._running:
            self._generation += 1
        if self._stop_event is not None:
            self._stop_event.set()
        self._running = False
        self._started_at = None
        self._min_confidence = self.config.min_confidence

    def _ensure_available(self) -> None:
        if self.classifier.status().get("available") is False:
            raise ModelUnavailable("sound classification model is not available")
        self._ensure_recorder_available()

    def _ensure_recorder_available(self) -> None:
        if not self.recorder.status().get("available", False):
            raise MicrophoneUnavailable("microphone is not available")


def _aware_utc(value: datetime, field_name: str) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise InvalidRequest(f"{field_name} must be timezone-aware")
    return value.astimezone(timezone.utc)
