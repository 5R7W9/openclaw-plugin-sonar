from datetime import datetime, timezone, timedelta

import pytest

from sonar_sidecar.events import SoundEvent, EventStore, merge_classifications


def dt(seconds: int) -> datetime:
    return datetime(2026, 6, 27, tzinfo=timezone.utc) + timedelta(seconds=seconds)


def test_sound_event_normalizes_aware_datetimes_to_utc_and_serializes_z():
    plus_eight = timezone(timedelta(hours=8))
    event = SoundEvent(
        datetime(2026, 6, 27, 8, 0, 0, tzinfo=plus_eight),
        datetime(2026, 6, 27, 8, 0, 2, tzinfo=plus_eight),
        "Door",
        0.7,
        "yamnet",
        -22.0,
    )

    assert event.started_at.tzinfo is timezone.utc
    assert event.ended_at.tzinfo is timezone.utc
    assert event.to_dict()["startedAt"] == "2026-06-27T00:00:00Z"
    assert event.to_dict()["endedAt"] == "2026-06-27T00:00:02Z"


def test_sound_event_rejects_naive_datetimes():
    with pytest.raises(ValueError, match="started_at"):
        SoundEvent(datetime(2026, 6, 27, 0, 0, 0), dt(1), "Door", 0.7, "yamnet")
    with pytest.raises(ValueError, match="ended_at"):
        SoundEvent(dt(0), datetime(2026, 6, 27, 0, 0, 1), "Door", 0.7, "yamnet")


def test_event_store_rejects_naive_runtime_datetimes():
    store = EventStore(retention_hours=6, max_events=10)
    event = SoundEvent(dt(0), dt(1), "Door", 0.7, "yamnet")
    naive = datetime(2026, 6, 27, 0, 0, 30)

    with pytest.raises(ValueError, match="now"):
        store.add(event, now=naive)
    with pytest.raises(ValueError, match="now"):
        store.query(now=naive, minutes=1)
    with pytest.raises(ValueError, match="since"):
        store.query(since=naive)
    with pytest.raises(ValueError, match="until"):
        store.query(until=naive)


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"retention_hours": -1, "max_events": 10}, "retention_hours"),
        ({"retention_hours": 1, "max_events": 0}, "max_events"),
        ({"retention_hours": 1, "max_events": 10, "merge_gap_seconds": -1}, "merge_gap_seconds"),
    ],
)
def test_event_store_rejects_invalid_constructor_parameters(kwargs, message):
    with pytest.raises(ValueError, match=message):
        EventStore(**kwargs)


def test_event_store_filters_recent_minutes():
    store = EventStore(retention_hours=6, max_events=10)
    store.add(SoundEvent(dt(0), dt(1), "Keyboard typing", 0.8, "yamnet", -30.0))
    store.add(SoundEvent(dt(65), dt(66), "Door", 0.7, "yamnet", -22.0))
    store.add(SoundEvent(dt(80), dt(81), "Footsteps", 0.6, "yamnet", -28.0))

    result = store.query(now=dt(90), minutes=0.5)

    assert [event.label for event in result.events] == ["Door", "Footsteps"]
    assert "Door" in result.summary
    assert "Footsteps" in result.summary


def test_event_store_applies_limit_to_most_recent_matches():
    store = EventStore(retention_hours=6, max_events=10)
    store.add(SoundEvent(dt(0), dt(1), "Keyboard typing", 0.8, "yamnet", -30.0))
    store.add(SoundEvent(dt(10), dt(11), "Door", 0.7, "yamnet", -22.0))
    store.add(SoundEvent(dt(20), dt(21), "Footsteps", 0.6, "yamnet", -28.0))

    result = store.query(now=dt(20), limit=2)

    assert [event.label for event in result.events] == ["Door", "Footsteps"]


def test_sound_event_to_dict_payload_shape():
    event = SoundEvent(dt(0), dt(1), "Door", 0.7, "yamnet", -22.0)

    assert event.to_dict() == {
        "startedAt": "2026-06-27T00:00:00Z",
        "endedAt": "2026-06-27T00:00:01Z",
        "label": "Door",
        "confidence": 0.7,
        "source": "yamnet",
        "loudnessDb": -22.0,
    }


def test_event_query_result_to_dict_payload_shape_and_summary_toggle():
    store = EventStore(retention_hours=6, max_events=10)
    store.add(SoundEvent(dt(0), dt(1), "Door", 0.7, "yamnet", -22.0))

    result = store.query(now=dt(1))

    assert result.to_dict() == {
        "events": [
            {
                "startedAt": "2026-06-27T00:00:00Z",
                "endedAt": "2026-06-27T00:00:01Z",
                "label": "Door",
                "confidence": 0.7,
                "source": "yamnet",
                "loudnessDb": -22.0,
            }
        ],
        "summary": "Ambient sounds detected: Door.",
    }
    assert result.to_dict(include_summary=False) == {
        "events": [
            {
                "startedAt": "2026-06-27T00:00:00Z",
                "endedAt": "2026-06-27T00:00:01Z",
                "label": "Door",
                "confidence": 0.7,
                "source": "yamnet",
                "loudnessDb": -22.0,
            }
        ],
    }


def test_add_many_accepts_iterables_and_applies_store_rules():
    store = EventStore(retention_hours=1, max_events=10)
    events = (
        SoundEvent(started, ended, label, 0.8, "yamnet", -30.0)
        for started, ended, label in [
            (dt(0), dt(1), "Old"),
            (dt(200), dt(201), "Recent"),
            (dt(3700), dt(3701), "New"),
        ]
    )

    store.add_many(events, now=dt(3701))

    result = store.query(now=dt(3701))
    assert [event.label for event in result.events] == ["Recent", "New"]


def test_event_store_filters_labels_and_time_range():
    store = EventStore(retention_hours=6, max_events=10)
    store.add(SoundEvent(dt(0), dt(1), "Keyboard typing", 0.8, "yamnet", -30.0))
    store.add(SoundEvent(dt(10), dt(11), "Door", 0.7, "yamnet", -22.0))

    result = store.query(now=dt(12), since=dt(5), until=dt(12), labels=["Door"])

    assert len(result.events) == 1
    assert result.events[0].label == "Door"


def test_merge_classifications_drops_ignored_and_low_confidence_labels():
    events = merge_classifications(
        started_at=dt(0),
        ended_at=dt(2),
        classifications=[
            ("Silence", 0.99),
            ("Noise", 0.91),
            ("Keyboard typing", 0.82),
            ("Speech", 0.2),
        ],
        min_confidence=0.25,
        ignored_categories={"Silence", "White noise", "Noise"},
        loudness_db=-31.0,
    )

    assert [event.label for event in events] == ["Keyboard typing"]


def test_adjacent_same_label_events_are_merged():
    store = EventStore(retention_hours=6, max_events=10, merge_gap_seconds=2)
    store.add(SoundEvent(dt(0), dt(2), "Keyboard typing", 0.7, "yamnet", -33.0))
    store.add(SoundEvent(dt(3), dt(5), "Keyboard typing", 0.9, "yamnet", -30.0))

    result = store.query(now=dt(5))

    assert len(result.events) == 1
    assert result.events[0].started_at == dt(0)
    assert result.events[0].ended_at == dt(5)
    assert result.events[0].confidence == 0.9
    assert result.events[0].loudness_db == -30.0


def test_out_of_order_overlapping_same_label_events_preserve_full_interval():
    store = EventStore(retention_hours=6, max_events=10, merge_gap_seconds=2)
    store.add(SoundEvent(dt(10), dt(12), "Door", 0.4, "yamnet", -40.0))
    store.add(SoundEvent(dt(0), dt(15), "Door", 0.9, "yamnet", -20.0))

    result = store.query(now=dt(15))

    assert len(result.events) == 1
    assert result.events[0].started_at == dt(0)
    assert result.events[0].ended_at == dt(15)
    assert result.events[0].confidence == 0.9
    assert result.events[0].loudness_db == -20.0


def test_interleaved_same_label_events_are_merged_and_remain_time_ordered():
    store = EventStore(retention_hours=6, max_events=10, merge_gap_seconds=2)
    store.add_many(
        [
            SoundEvent(dt(0), dt(2), "Keyboard typing", 0.7, "yamnet", -33.0),
            SoundEvent(dt(0), dt(2), "Speech", 0.6, "yamnet", -29.0),
            SoundEvent(dt(3), dt(5), "Keyboard typing", 0.9, "yamnet", -30.0),
            SoundEvent(dt(3), dt(5), "Speech", 0.8, "yamnet", -25.0),
        ]
    )

    result = store.query(now=dt(5))

    assert [(event.label, event.started_at, event.ended_at) for event in result.events] == [
        ("Keyboard typing", dt(0), dt(5)),
        ("Speech", dt(0), dt(5)),
    ]
    assert [event.confidence for event in result.events] == [0.9, 0.8]
    assert [event.loudness_db for event in result.events] == [-30.0, -25.0]


def test_add_many_does_not_expose_partial_batch_to_queries():
    store = EventStore(retention_hours=6, max_events=10, merge_gap_seconds=0)
    observed_labels: list[list[str]] = []

    def events_with_mid_batch_query():
        yield SoundEvent(dt(0), dt(1), "First", 0.8, "yamnet", -30.0)
        observed_labels.append([event.label for event in store.query().events])
        yield SoundEvent(dt(2), dt(3), "Second", 0.7, "yamnet", -32.0)

    store.add_many(events_with_mid_batch_query(), now=dt(3))

    assert observed_labels == [[]]
    assert [event.label for event in store.query(now=dt(3)).events] == ["First", "Second"]


def test_retention_prunes_by_count():
    store = EventStore(retention_hours=1, max_events=2)
    store.add(SoundEvent(dt(0), dt(1), "Old", 0.8, "yamnet", -30.0), now=dt(0))
    store.add(SoundEvent(dt(10), dt(11), "Mid", 0.8, "yamnet", -30.0), now=dt(10))
    store.add(SoundEvent(dt(20), dt(21), "New", 0.8, "yamnet", -30.0), now=dt(20))

    result = store.query(now=dt(20))

    assert [event.label for event in result.events] == ["Mid", "New"]


def test_retention_prunes_by_age():
    store = EventStore(retention_hours=1, max_events=10)
    store.add(SoundEvent(dt(0), dt(1), "Old", 0.8, "yamnet", -30.0), now=dt(0))
    store.add(SoundEvent(dt(200), dt(201), "Recent", 0.8, "yamnet", -30.0), now=dt(200))
    store.add(SoundEvent(dt(3700), dt(3701), "New", 0.8, "yamnet", -30.0), now=dt(3701))

    result = store.query(now=dt(3701))

    assert [event.label for event in result.events] == ["Recent", "New"]


def test_query_with_now_prunes_events_older_than_retention_without_new_writes():
    store = EventStore(retention_hours=1, max_events=10)
    store.add(SoundEvent(dt(0), dt(1), "Old", 0.8, "yamnet", -30.0), now=dt(1))

    result = store.query(now=dt(3700))

    assert result.events == []
    assert store.query().events == []


def test_query_without_now_prunes_events_older_than_retention_against_current_time():
    current_time = datetime.now(timezone.utc)
    old_start = current_time - timedelta(hours=2, seconds=1)
    old_end = current_time - timedelta(hours=2)
    store = EventStore(retention_hours=1, max_events=10)
    store.add(SoundEvent(old_start, old_end, "Old", 0.8, "yamnet", -30.0), now=old_end)

    result = store.query()

    assert result.events == []
    assert store.query(now=current_time).events == []
