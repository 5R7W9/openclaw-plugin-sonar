from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import RLock
from typing import Iterable

from sonar_sidecar.events import (
    EventQueryResult,
    SoundEvent,
    coalesce_events,
    event_in_range,
    event_from_dict,
    normalize_aware_datetime,
    summarize_events,
)


class JsonlEventJournal:
    def __init__(
        self,
        directory: str | Path,
        *,
        retention_hours: float,
        max_events: int,
        merge_gap_seconds: float = 1.5,
    ):
        if retention_hours < 0:
            raise ValueError("retention_hours must be greater than or equal to 0")
        if max_events <= 0:
            raise ValueError("max_events must be greater than 0")
        self.directory = Path(directory).expanduser()
        self.retention = timedelta(hours=retention_hours)
        self.max_events = max_events
        self.merge_gap = timedelta(seconds=max(merge_gap_seconds, 0.0))
        self._lock = RLock()

    def add_many(self, events: Iterable[SoundEvent], now: datetime | None = None) -> None:
        with self._lock:
            new_events = list(events)
            if not new_events:
                return
            self.directory.mkdir(parents=True, exist_ok=True)
            grouped: dict[str, list[SoundEvent]] = {}
            for event in new_events:
                grouped.setdefault(_file_key(event.started_at), []).append(event)
            for key, grouped_events in grouped.items():
                with self._path_for_key(key).open("a", encoding="utf-8") as handle:
                    for event in grouped_events:
                        handle.write(json.dumps(event.to_dict(), ensure_ascii=False, allow_nan=False))
                        handle.write("\n")
            effective_now = (
                normalize_aware_datetime(now, "now")
                if now is not None
                else max(event.ended_at for event in new_events)
            )
            self.prune(effective_now)

    def query(
        self,
        now: datetime | None = None,
        minutes: float | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
        labels: list[str] | None = None,
        limit: int | None = None,
    ) -> EventQueryResult:
        with self._lock:
            effective_now = (
                normalize_aware_datetime(now, "now") if now is not None else datetime.now(timezone.utc)
            )
            effective_since = normalize_aware_datetime(since, "since") if since is not None else None
            effective_until = normalize_aware_datetime(until, "until") if until is not None else None
            if minutes is not None:
                effective_since = effective_now - timedelta(minutes=minutes)
                effective_until = effective_until or effective_now

            label_set = {label.lower() for label in labels or []}
            events = [
                event for event in coalesce_events(self._read_events(), self.merge_gap)
                if event_in_range(event, effective_since, effective_until)
                and (not label_set or event.label.lower() in label_set)
            ]
            if limit is not None:
                events = events[-limit:]
            return EventQueryResult(events=events, summary=summarize_events(events))

    def prune(self, now: datetime) -> None:
        with self._lock:
            if not self.directory.exists():
                return
            effective_now = normalize_aware_datetime(now, "now")
            cutoff = effective_now - self.retention
            retained = [
                event for event in self._read_events()
                if event.ended_at > cutoff
            ][-self.max_events:]
            self._rewrite(retained)

    def _read_events(self) -> list[SoundEvent]:
        if not self.directory.exists():
            return []
        events: list[SoundEvent] = []
        for path in sorted(self.directory.glob("*.jsonl")):
            with path.open("r", encoding="utf-8") as handle:
                for line in handle:
                    stripped = line.strip()
                    if not stripped:
                        continue
                    try:
                        payload = json.loads(stripped)
                        if isinstance(payload, dict):
                            events.append(event_from_dict(payload))
                    except (json.JSONDecodeError, KeyError, TypeError, ValueError):
                        continue
        return sorted(events, key=lambda event: (event.started_at, event.ended_at, event.label))

    def _rewrite(self, events: list[SoundEvent]) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        for path in self.directory.glob("*.jsonl"):
            path.unlink()
        grouped: dict[str, list[SoundEvent]] = {}
        for event in events:
            grouped.setdefault(_file_key(event.started_at), []).append(event)
        for key, grouped_events in grouped.items():
            path = self._path_for_key(key)
            tmp_path = path.with_suffix(".jsonl.tmp")
            with tmp_path.open("w", encoding="utf-8") as handle:
                for event in grouped_events:
                    handle.write(json.dumps(event.to_dict(), ensure_ascii=False, allow_nan=False))
                    handle.write("\n")
            tmp_path.replace(path)

    def _path_for_key(self, key: str) -> Path:
        return self.directory / f"{key}.jsonl"


def _file_key(value: datetime) -> str:
    return value.astimezone(timezone.utc).strftime("%Y-%m-%d")
