from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
from threading import RLock
from typing import Iterable, Protocol

from sonar_sidecar.classifier import Classification


@dataclass(frozen=True)
class SoundEvent:
    started_at: datetime
    ended_at: datetime
    label: str
    confidence: float
    source: str
    loudness_db: float | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "started_at", normalize_aware_datetime(self.started_at, "started_at"))
        object.__setattr__(self, "ended_at", normalize_aware_datetime(self.ended_at, "ended_at"))

    def to_dict(self) -> dict:
        return {
            "startedAt": to_iso_z(self.started_at),
            "endedAt": to_iso_z(self.ended_at),
            "label": self.label,
            "confidence": self.confidence,
            "source": self.source,
            "loudnessDb": self.loudness_db,
        }


@dataclass(frozen=True)
class EventQueryResult:
    events: list[SoundEvent]
    summary: str

    def to_dict(self, include_summary: bool = True) -> dict:
        payload = {"events": [event.to_dict() for event in self.events]}
        if include_summary:
            payload["summary"] = self.summary
        return payload


class EventJournal(Protocol):
    def add_many(self, events: Iterable[SoundEvent], now: datetime | None = None) -> None:
        ...

    def query(
        self,
        now: datetime | None = None,
        minutes: float | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
        labels: list[str] | None = None,
        limit: int | None = None,
    ) -> EventQueryResult:
        ...

    def prune(self, now: datetime) -> None:
        ...


class EventStore:
    def __init__(
        self,
        retention_hours: float,
        max_events: int,
        merge_gap_seconds: float = 1.5,
        journal: EventJournal | None = None,
    ):
        if retention_hours < 0:
            raise ValueError("retention_hours must be greater than or equal to 0")
        if max_events <= 0:
            raise ValueError("max_events must be greater than 0")
        if merge_gap_seconds < 0:
            raise ValueError("merge_gap_seconds must be greater than or equal to 0")
        self.retention = timedelta(hours=retention_hours)
        self.max_events = max_events
        self.merge_gap = timedelta(seconds=merge_gap_seconds)
        self.journal = journal
        self._events: list[SoundEvent] = []
        self._lock = RLock()

    def add(self, event: SoundEvent, now: datetime | None = None) -> None:
        self.add_many([event], now=now)

    def add_many(self, events: Iterable[SoundEvent], now: datetime | None = None) -> None:
        new_events = list(events)
        if not new_events:
            return
        current_now = normalize_aware_datetime(now, "now") if now is not None else None
        effective_now = current_now or max(event.ended_at for event in new_events)
        with self._lock:
            self._events.extend(new_events)
            self._events = coalesce_events(self._events, self.merge_gap)
            self._prune(effective_now)
        if self.journal is not None:
            self.journal.add_many(new_events, now=effective_now)

    def query(
        self,
        now: datetime | None = None,
        minutes: float | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
        labels: list[str] | None = None,
        limit: int | None = None,
    ) -> EventQueryResult:
        effective_now = (
            normalize_aware_datetime(now, "now")
            if now is not None
            else datetime.now(timezone.utc)
        )
        effective_until = normalize_aware_datetime(until, "until") if until is not None else None
        effective_since = normalize_aware_datetime(since, "since") if since is not None else None
        if minutes is not None:
            anchor = effective_now
            effective_since = anchor - timedelta(minutes=minutes)
            effective_until = effective_until or anchor
        if self.journal is not None:
            self.journal.prune(effective_now)
            return self.journal.query(
                now=effective_now,
                since=effective_since,
                until=effective_until,
                labels=labels,
                limit=limit,
            )
        with self._lock:
            self._prune(effective_now)
            snapshot = list(self._events)

        label_set = {label.lower() for label in labels or []}
        events = [
            event for event in snapshot
            if event_in_range(event, effective_since, effective_until)
            and (not label_set or event.label.lower() in label_set)
        ]
        if limit is not None:
            events = events[-limit:]
        return EventQueryResult(events=events, summary=summarize_events(events))

    def _prune(self, now: datetime) -> None:
        cutoff = now - self.retention
        self._events = [event for event in self._events if event.ended_at >= cutoff]
        if len(self._events) > self.max_events:
            self._events = self._events[-self.max_events:]


def coalesce_events(events: list[SoundEvent], merge_gap: timedelta) -> list[SoundEvent]:
    merged: list[SoundEvent] = []
    for event in sorted(events, key=lambda item: (item.started_at, item.ended_at, item.label)):
        previous_index = _find_previous_mergeable_index(merged, event, merge_gap)
        if previous_index is None:
            merged.append(event)
            continue
        merged[previous_index] = _merge_events(merged[previous_index], event)
    return sorted(merged, key=lambda item: item.started_at)


def _find_previous_mergeable_index(
    events: list[SoundEvent],
    event: SoundEvent,
    merge_gap: timedelta,
) -> int | None:
    for index in range(len(events) - 1, -1, -1):
        previous = events[index]
        if previous.label != event.label:
            continue
        if event.started_at - previous.ended_at <= merge_gap:
            return index
        return None
    return None


def _merge_events(previous: SoundEvent, event: SoundEvent) -> SoundEvent:
    representative = event if event.confidence >= previous.confidence else previous
    return SoundEvent(
        started_at=min(previous.started_at, event.started_at),
        ended_at=max(previous.ended_at, event.ended_at),
        label=event.label,
        confidence=max(previous.confidence, event.confidence),
        source=representative.source,
        loudness_db=representative.loudness_db,
    )


def merge_classifications(
    started_at: datetime,
    ended_at: datetime,
    classifications: Iterable[Classification | tuple[str, float]],
    min_confidence: float,
    ignored_categories: set[str],
    loudness_db: float | None,
) -> list[SoundEvent]:
    ignored = {category.lower() for category in ignored_categories}
    events: list[SoundEvent] = []
    for item in classifications:
        label, confidence = item.as_tuple() if isinstance(item, Classification) else item
        if confidence < min_confidence:
            continue
        if label.lower() in ignored:
            continue
        events.append(SoundEvent(started_at, ended_at, label, confidence, "yamnet", loudness_db))
    return events


def event_from_dict(payload: dict) -> SoundEvent:
    return SoundEvent(
        started_at=parse_iso_datetime(str(payload["startedAt"]), "startedAt"),
        ended_at=parse_iso_datetime(str(payload["endedAt"]), "endedAt"),
        label=str(payload["label"]),
        confidence=float(payload["confidence"]),
        source=str(payload["source"]),
        loudness_db=(
            None
            if payload.get("loudnessDb") is None
            else float(payload.get("loudnessDb"))
        ),
    )


def summarize_events(events: list[SoundEvent]) -> str:
    if not events:
        return "No ambient sound events matched the query."
    counts: dict[str, int] = {}
    for event in events:
        counts[event.label] = counts.get(event.label, 0) + 1
    ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    labels = ", ".join(label for label, _count in ranked[:5])
    return f"Ambient sounds detected: {labels}."


def event_in_range(event: SoundEvent, since: datetime | None, until: datetime | None) -> bool:
    if since is not None and event.ended_at < since:
        return False
    if until is not None and event.started_at > until:
        return False
    return True


def normalize_aware_datetime(value: datetime, field_name: str) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field_name} must be timezone-aware")
    return value.astimezone(timezone.utc)


def parse_iso_datetime(value: str, field_name: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{field_name} must be an ISO datetime") from exc
    return normalize_aware_datetime(parsed, field_name)


def to_iso_z(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
