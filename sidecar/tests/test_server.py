from __future__ import annotations

import json
import socket
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

import pytest

from sonar_sidecar import __version__
from sonar_sidecar.classifier import Classification
from sonar_sidecar.config import SidecarConfig
from sonar_sidecar.diary import DiaryController
from sonar_sidecar.errors import InvalidRequest
from sonar_sidecar.events import EventStore
from fakes import FakeClassifier, FakeRecorder
from sonar_sidecar.recorder import AudioBuffer
from sonar_sidecar.server import SonarApp, create_http_server


def make_app(
    config: SidecarConfig | None = None,
    *,
    recorder: FakeRecorder | None = None,
    classifier: FakeClassifier | None = None,
) -> SonarApp:
    effective_config = config or SidecarConfig()
    store = EventStore(
        retention_hours=effective_config.event_retention_hours,
        max_events=effective_config.max_events,
    )
    effective_recorder = recorder or FakeRecorder(
        samples=[0.1, -0.1],
        loudness_db=-31.5,
        sample_rate=16_000,
    )
    effective_classifier = classifier or FakeClassifier(
        [
            Classification("Silence", 0.99),
            Classification("Keyboard typing", 0.82),
            Classification("White noise", 0.77),
            Classification("Mouse click", 0.35),
            Classification("Speech", 0.2),
        ]
    )
    diary = DiaryController(
        effective_config,
        effective_recorder,
        effective_classifier,
        store,
        enable_background=False,
    )
    return SonarApp(effective_config, effective_recorder, effective_classifier, store, diary)


def read_raw_http(server, request_bytes: bytes) -> tuple[int, dict, bytes]:
    with socket.create_connection(server.server_address, timeout=2) as sock:
        sock.settimeout(2)
        sock.sendall(request_bytes)
        sock.shutdown(socket.SHUT_WR)
        response = b""
        while True:
            chunk = sock.recv(4096)
            if not chunk:
                break
            response += chunk

    head, body = response.split(b"\r\n\r\n", 1)
    status_code = int(head.splitlines()[0].split()[1])
    payload = json.loads(body.decode("utf-8"))
    return status_code, payload, body


def request_json(url: str, payload: dict | None = None) -> dict:
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    headers = {} if payload is None else {"Content-Type": "application/json"}
    request = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(request, timeout=2) as response:
        return json.loads(response.read().decode("utf-8"))


class LazySuccessfulClassifier:
    def classify(self, audio):
        return [Classification("Keyboard typing", 0.9)]

    def status(self) -> dict:
        return {"name": "LazyYAMNet", "loaded": False, "available": True}


class BlockingRecorder:
    def __init__(self):
        self.first_entered = threading.Event()
        self.release_first = threading.Event()
        self.second_entered = threading.Event()
        self._lock = threading.Lock()
        self._calls = 0

    def record(
        self,
        duration_seconds: float,
        captured_at: datetime | None = None,
    ) -> AudioBuffer:
        with self._lock:
            self._calls += 1
            call_number = self._calls
        if call_number == 1:
            self.first_entered.set()
            assert self.release_first.wait(2), "first recording was not released"
        else:
            self.second_entered.set()
        started_at = captured_at or datetime(2026, 6, 27, tzinfo=timezone.utc)
        return AudioBuffer(
            samples=[0.1, -0.1],
            sample_rate=16_000,
            started_at=started_at,
            ended_at=started_at + timedelta(seconds=duration_seconds),
            loudness_db=-30.0,
        )

    def status(self) -> dict:
        return {"available": True, "device": "blocking"}


def test_health_reports_fake_model_microphone_and_diary_without_duplicate_diagnostics():
    payload = make_app(SidecarConfig(ffmpeg_path="/custom/ffmpeg")).health()

    assert payload["ok"] is True
    assert payload["version"] == __version__
    assert payload["model"] == {"name": "FakeYAMNet", "loaded": True}
    assert payload["microphone"] == {"available": True, "device": "fake"}
    assert payload["diary"]["running"] is False
    assert "diagnostics" not in payload


def test_listen_allows_lazy_classifier_to_load_during_classify():
    app = make_app(classifier=LazySuccessfulClassifier())

    payload = app.listen({"durationSeconds": 1, "minConfidence": 0.25})

    assert payload["ok"] is True
    assert [entry["label"] for entry in payload["top"]] == ["Keyboard typing"]


def test_listen_filters_top_labels_and_stores_events():
    app = make_app()

    payload = app.listen({"durationSeconds": 2, "minConfidence": 0.25})

    assert payload["ok"] is True
    assert payload["durationSeconds"] == 2
    assert payload["loudnessDb"] == -31.5
    assert [entry["label"] for entry in payload["top"]] == ["Keyboard typing", "Mouse click"]
    assert [event["label"] for event in payload["events"]] == ["Keyboard typing", "Mouse click"]
    assert "Silence" not in payload["summary"]


def test_events_returns_stored_events_and_summary_after_listen():
    app = make_app()
    app.listen({"durationSeconds": 2, "minConfidence": 0.25})

    payload = app.events({"summary": True, "limit": 5})

    assert payload["ok"] is True
    assert [event["label"] for event in payload["events"]] == ["Keyboard typing", "Mouse click"]
    assert "Keyboard typing" in payload["summary"]


def test_listen_and_diary_tick_share_one_recording_slot():
    recorder = BlockingRecorder()
    classifier = FakeClassifier([Classification("Keyboard typing", 0.9)])
    config = SidecarConfig(
        diary_probe_seconds=1,
        diary_calibration_samples=1,
        diary_min_trigger_interval_seconds=0,
    )
    app = make_app(config, recorder=recorder, classifier=classifier)
    app.diary.start(now=datetime(2026, 6, 27, tzinfo=timezone.utc))

    listen_thread = threading.Thread(
        target=lambda: app.listen({"durationSeconds": 1, "minConfidence": 0.25}),
    )
    listen_thread.start()
    assert recorder.first_entered.wait(2), "listen did not start recording"

    tick_thread = threading.Thread(target=app.diary.tick_once)
    tick_thread.start()
    try:
        assert recorder.second_entered.wait(0.05) is False
    finally:
        recorder.release_first.set()
        listen_thread.join(timeout=2)
        tick_thread.join(timeout=2)

    assert not listen_thread.is_alive()
    assert not tick_thread.is_alive()
    assert recorder.second_entered.is_set() is True


def test_listen_rejects_invalid_numeric_values():
    app = make_app()

    with pytest.raises(InvalidRequest, match="durationSeconds"):
        app.listen({"durationSeconds": "slow"})


@pytest.mark.parametrize("bad_float", ["NaN", "Infinity", "-Infinity"])
def test_listen_rejects_non_finite_duration_seconds(bad_float):
    app = make_app()

    with pytest.raises(InvalidRequest, match="durationSeconds"):
        app.listen({"durationSeconds": bad_float})


@pytest.mark.parametrize("bad_float", ["NaN", "Infinity", "-Infinity"])
def test_listen_rejects_non_finite_min_confidence(bad_float):
    app = make_app()

    with pytest.raises(InvalidRequest, match="minConfidence"):
        app.listen({"durationSeconds": 1, "minConfidence": bad_float})


@pytest.mark.parametrize("duration_seconds", [0.5, 16])
def test_listen_rejects_duration_outside_supported_range(duration_seconds):
    app = make_app()

    with pytest.raises(InvalidRequest, match="durationSeconds"):
        app.listen({"durationSeconds": duration_seconds})


def test_events_rejects_invalid_iso_datetimes():
    app = make_app()

    with pytest.raises(InvalidRequest, match="since"):
        app.events({"since": "yesterday"})


@pytest.mark.parametrize("bad_float", ["NaN", "Infinity", "-Infinity"])
def test_events_rejects_non_finite_minutes(bad_float):
    app = make_app()

    with pytest.raises(InvalidRequest, match="minutes"):
        app.events({"minutes": bad_float})


def test_http_server_enforces_token_and_dispatches_known_routes():
    app = make_app(SidecarConfig(token="dummy-token"))
    server = create_http_server(app, "127.0.0.1", 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        base_url = f"http://{server.server_address[0]}:{server.server_address[1]}"

        with pytest.raises(urllib.error.HTTPError) as missing_token:
            urllib.request.urlopen(f"{base_url}/health", timeout=2)
        assert missing_token.value.code == 401

        health_request = urllib.request.Request(
            f"{base_url}/health",
            headers={"Authorization": "Bearer dummy-token"},
        )
        with urllib.request.urlopen(health_request, timeout=2) as response:
            payload = json.loads(response.read().decode("utf-8"))
        assert payload["ok"] is True
        assert payload["version"] == __version__

        compatible_header_request = urllib.request.Request(
            f"{base_url}/health",
            headers={"x-openclaw-sonar-token": "dummy-token"},
        )
        with urllib.request.urlopen(compatible_header_request, timeout=2) as response:
            payload = json.loads(response.read().decode("utf-8"))
        assert payload["ok"] is True

        unknown_request = urllib.request.Request(
            f"{base_url}/missing",
            headers={"X-Sonar-Token": "dummy-token"},
        )
        with pytest.raises(urllib.error.HTTPError) as missing_route:
            urllib.request.urlopen(unknown_request, timeout=2)
        assert missing_route.value.code == 404
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


@pytest.mark.parametrize(
    ("request_bytes", "message"),
    [
        (
            b"POST /listen HTTP/1.1\r\n"
            b"Host: localhost\r\n"
            b"Content-Length: nope\r\n"
            b"\r\n",
            "Content-Length",
        ),
        (
            b"POST /listen HTTP/1.1\r\n"
            b"Host: localhost\r\n"
            b"Content-Length: -1\r\n"
            b"\r\n",
            "Content-Length",
        ),
        (
            b"POST /listen HTTP/1.1\r\n"
            b"Host: localhost\r\n"
            b"Content-Length: 1\r\n"
            b"\r\n"
            b"\xff",
            "UTF-8",
        ),
    ],
)
def test_http_server_rejects_invalid_request_bodies(request_bytes, message):
    app = make_app()
    server = create_http_server(app, "127.0.0.1", 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        status_code, payload, _body = read_raw_http(server, request_bytes)

        assert status_code == 400
        assert payload["ok"] is False
        assert payload["error"]["code"] == "invalid_request"
        assert message in payload["error"]["message"]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_http_server_maps_non_finite_response_payload_to_safe_error():
    app = make_app(
        recorder=FakeRecorder(samples=[0.1], loudness_db=float("nan"), sample_rate=16_000),
        classifier=FakeClassifier([Classification("Keyboard typing", 0.9)]),
    )
    server = create_http_server(app, "127.0.0.1", 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        request_bytes = (
            b"POST /listen HTTP/1.1\r\n"
            b"Host: localhost\r\n"
            b"Content-Length: 22\r\n"
            b"\r\n"
            b'{"durationSeconds": 1}'
        )

        status_code, payload, body = read_raw_http(server, request_bytes)

        assert status_code == 500
        assert payload["ok"] is False
        assert payload["error"]["code"] == "internal_error"
        assert b"NaN" not in body
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_http_server_accepts_future_openclaw_sonar_token_header():
    app = make_app(SidecarConfig(token="dummy-token"))
    server = create_http_server(app, "127.0.0.1", 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        base_url = f"http://{server.server_address[0]}:{server.server_address[1]}"
        request = urllib.request.Request(
            f"{base_url}/health",
            headers={"x-openclaw-sonar-token": "dummy-token"},
        )

        with urllib.request.urlopen(request, timeout=2) as response:
            payload = json.loads(response.read().decode("utf-8"))

        assert payload["ok"] is True
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_http_diary_start_schedules_background_capture_and_stop_halts_writes():
    app = make_app(
        SidecarConfig(
            default_listen_seconds=1,
            diary_probe_seconds=1,
            diary_classification_seconds=1,
            diary_calibration_samples=1,
            diary_min_trigger_interval_seconds=0,
            diary_background_check_seconds=600,
        ),
        classifier=FakeClassifier([Classification("Keyboard typing", 0.9)]),
    )
    server = create_http_server(app, "127.0.0.1", 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        base_url = f"http://{server.server_address[0]}:{server.server_address[1]}"

        started = request_json(f"{base_url}/diary/start", {"minConfidence": 0.25})

        assert started["ok"] is True
        assert started["running"] is True

        app.diary.tick_once()
        app.diary.tick_once()
        events_payload = request_json(f"{base_url}/events?summary=true")

        assert [event["label"] for event in events_payload["events"]] == ["Keyboard typing"]

        stopped = request_json(f"{base_url}/diary/stop", {})
        assert stopped["ok"] is True
        assert stopped["running"] is False

        stopped_count = len(request_json(f"{base_url}/events")["events"])
        time.sleep(0.15)

        assert len(request_json(f"{base_url}/events")["events"]) == stopped_count
    finally:
        app.diary.stop()
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_http_monitor_routes_are_removed():
    app = make_app()
    server = create_http_server(app, "127.0.0.1", 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        base_url = f"http://{server.server_address[0]}:{server.server_address[1]}"

        with pytest.raises(urllib.error.HTTPError) as missing_route:
            request_json(f"{base_url}/monitor/start", {"durationMinutes": 1})

        assert missing_route.value.code == 404
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_day_returns_current_utc_date_timeline():
    app = make_app()
    app.listen({"durationSeconds": 2, "minConfidence": 0.25})
    today = datetime.now(timezone.utc).date().isoformat()

    payload = app.day({"date": today, "summary": True})

    assert payload["ok"] is True
    assert payload["date"] == today
    assert [event["label"] for event in payload["events"]] == ["Keyboard typing", "Mouse click"]
    assert "Keyboard typing" in payload["summary"]
