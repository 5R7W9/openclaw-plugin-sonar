from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Iterable

from sonar_sidecar.classifier import Classification
from sonar_sidecar.errors import CaptureFailed
from sonar_sidecar.recorder import AudioBuffer


class FakeClassifier:
    def __init__(
        self,
        classifications: Iterable[Classification | tuple[str, float]] | None = None,
        *,
        name: str = "FakeYAMNet",
        loaded: bool = True,
    ):
        self.classifications = [
            item if isinstance(item, Classification) else Classification(item[0], item[1])
            for item in (
                classifications
                if classifications is not None
                else [Classification("Keyboard typing", 0.8)]
            )
        ]
        self.name = name
        self.loaded = loaded

    def classify(self, audio: AudioBuffer) -> list[Classification]:
        return list(self.classifications)

    def status(self) -> dict:
        return {"name": self.name, "loaded": self.loaded}


class FakeRecorder:
    def __init__(
        self,
        samples: Iterable[float] | None = None,
        *,
        loudness_db: float | None = -30.0,
        sample_rate: int = 16_000,
        available: bool = True,
        device: str = "fake",
    ):
        self.samples = list(samples if samples is not None else [0.0])
        self.loudness_db = loudness_db
        self.sample_rate = sample_rate
        self.available = available
        self.device = device

    def record(
        self,
        duration_seconds: float,
        captured_at: datetime | None = None,
    ) -> AudioBuffer:
        if not self.available:
            raise CaptureFailed("microphone capture failed")
        started_at = _aware_utc(captured_at or datetime.now(timezone.utc), "captured_at")
        return AudioBuffer(
            samples=list(self.samples),
            sample_rate=self.sample_rate,
            started_at=started_at,
            ended_at=started_at + timedelta(seconds=duration_seconds),
            loudness_db=self.loudness_db,
        )

    def status(self) -> dict:
        return {"available": self.available, "device": self.device}


def _aware_utc(value: datetime, field_name: str) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field_name} must be timezone-aware")
    return value.astimezone(timezone.utc)
