from __future__ import annotations

from datetime import datetime, timedelta, timezone
from threading import Event, Thread

from sonar_sidecar.events import SoundEvent
from sonar_sidecar.journal import JsonlEventJournal


def dt(seconds: int) -> datetime:
    return datetime(2026, 6, 27, tzinfo=timezone.utc) + timedelta(seconds=seconds)


def test_jsonl_event_journal_persists_events_for_fresh_queries(tmp_path):
    journal = JsonlEventJournal(tmp_path, retention_hours=48, max_events=100)
    journal.add_many(
        [
            SoundEvent(dt(0), dt(2), "Keyboard typing", 0.8, "yamnet", -30.0),
            SoundEvent(dt(3), dt(5), "Keyboard typing", 0.9, "yamnet", -28.0),
        ],
        now=dt(5),
    )

    fresh_journal = JsonlEventJournal(tmp_path, retention_hours=48, max_events=100)
    result = fresh_journal.query(now=dt(5), minutes=1)

    assert len(result.events) == 1
    assert result.events[0].label == "Keyboard typing"
    assert result.events[0].started_at == dt(0)
    assert result.events[0].ended_at == dt(5)
    assert result.events[0].confidence == 0.9


def test_jsonl_event_journal_prunes_events_older_than_retention(tmp_path):
    journal = JsonlEventJournal(tmp_path, retention_hours=48, max_events=100)
    old = datetime(2026, 6, 25, tzinfo=timezone.utc)
    recent = datetime(2026, 6, 27, tzinfo=timezone.utc)
    journal.add_many(
        [
            SoundEvent(old, old + timedelta(seconds=1), "Old fan", 0.8, "yamnet", -35.0),
            SoundEvent(recent, recent + timedelta(seconds=1), "Door", 0.7, "yamnet", -20.0),
        ],
        now=recent + timedelta(seconds=1),
    )

    journal.prune(now=recent + timedelta(seconds=1))
    result = journal.query(now=recent + timedelta(seconds=1))

    assert [event.label for event in result.events] == ["Door"]


def test_jsonl_event_journal_enforces_max_events(tmp_path):
    journal = JsonlEventJournal(tmp_path, retention_hours=48, max_events=2)
    journal.add_many(
        [
            SoundEvent(dt(0), dt(1), "First", 0.8, "yamnet", -30.0),
            SoundEvent(dt(2), dt(3), "Second", 0.8, "yamnet", -30.0),
            SoundEvent(dt(4), dt(5), "Third", 0.8, "yamnet", -30.0),
        ],
        now=dt(5),
    )

    journal.prune(now=dt(5))
    result = journal.query(now=dt(5))

    assert [event.label for event in result.events] == ["Second", "Third"]


def test_jsonl_event_journal_serializes_public_operations(tmp_path):
    journal = JsonlEventJournal(tmp_path, retention_hours=48, max_events=100)
    first_event = SoundEvent(dt(0), dt(1), "First", 0.8, "yamnet", -30.0)
    second_event = SoundEvent(dt(2), dt(3), "Second", 0.8, "yamnet", -30.0)
    journal.add_many([first_event], now=dt(1))

    lock = journal._lock
    locked = lock.acquire(blocking=False)
    assert locked is True

    completed = Event()
    worker = Thread(target=lambda: (journal.add_many([second_event], now=dt(3)), completed.set()))
    worker.start()
    try:
        assert completed.wait(0.05) is False
    finally:
        lock.release()
    worker.join(timeout=2)

    assert completed.is_set() is True
    assert [event.label for event in journal.query(now=dt(3)).events] == ["First", "Second"]
