from __future__ import annotations

import json
from datetime import date, datetime, time, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import RLock
from typing import Any, Mapping
from urllib.parse import parse_qs, urlsplit

from sonar_sidecar import __version__
from sonar_sidecar.classifier import Classifier
from sonar_sidecar.config import SidecarConfig
from sonar_sidecar.errors import (
    CaptureFailed,
    InvalidRequest,
    MicrophoneUnavailable,
    ModelUnavailable,
    SonarError,
)
from sonar_sidecar.diary import DiaryController
from sonar_sidecar.events import EventStore, merge_classifications, summarize_events, to_iso_z
from sonar_sidecar.params import last_value, optional_float
from sonar_sidecar.recorder import Recorder

MAX_REQUEST_BODY_BYTES = 1_000_000


class SonarApp:
    def __init__(
        self,
        config: SidecarConfig,
        recorder: Recorder,
        classifier: Classifier,
        store: EventStore,
        diary: DiaryController,
        operation_lock: RLock | None = None,
    ):
        self.config = config
        self.recorder = recorder
        self.classifier = classifier
        self.store = store
        self.diary = diary
        self.operation_lock = operation_lock or diary.operation_lock

    def health(self) -> dict:
        return {
            "ok": True,
            "version": __version__,
            "model": self.classifier.status(),
            "microphone": self.recorder.status(),
            "diary": self.diary.status(),
        }

    def listen(self, request: Mapping[str, Any] | None = None) -> dict:
        duration_seconds = optional_float(
            request,
            "durationSeconds",
            default=self.config.default_listen_seconds,
        )
        if duration_seconds < 1 or duration_seconds > 15:
            raise InvalidRequest("durationSeconds must be between 1 and 15")
        min_confidence = optional_float(
            request,
            "minConfidence",
            default=self.config.min_confidence,
        )
        if min_confidence < 0 or min_confidence > 1:
            raise InvalidRequest("minConfidence must be between 0 and 1")

        with self.operation_lock:
            self._ensure_available()
            try:
                audio = self.recorder.record(duration_seconds)
            except SonarError:
                raise
            except Exception as exc:
                raise CaptureFailed("audio capture failed") from exc

            classifications = self.classifier.classify(audio)
            events = merge_classifications(
                started_at=audio.started_at,
                ended_at=audio.ended_at,
                classifications=classifications,
                min_confidence=min_confidence,
                ignored_categories=set(self.config.ignored_categories),
                loudness_db=audio.loudness_db,
            )
            self.store.add_many(events, now=audio.ended_at)
        top = sorted(
            ({"label": event.label, "confidence": event.confidence} for event in events),
            key=lambda item: item["confidence"],
            reverse=True,
        )
        return {
            "ok": True,
            "capturedAt": to_iso_z(audio.started_at),
            "durationSeconds": duration_seconds,
            "top": top,
            "events": [event.to_dict() for event in events],
            "loudnessDb": audio.loudness_db,
            "summary": summarize_events(events),
        }

    def start_diary(self, request: Mapping[str, Any] | None = None) -> dict:
        return {"ok": True, **self.diary.start(request)}

    def stop_diary(self, request: Mapping[str, Any] | None = None) -> dict:
        return {"ok": True, **self.diary.stop()}

    def events(self, query: Mapping[str, Any] | None = None) -> dict:
        include_summary = _optional_bool(query, "summary", default=False)
        minutes = optional_float(query, "minutes", default=None)
        if minutes is not None and minutes <= 0:
            raise InvalidRequest("minutes must be greater than 0")
        since = _optional_datetime(query, "since")
        until = _optional_datetime(query, "until")
        labels = _optional_labels(query, "labels")
        limit = _optional_int(query, "limit")
        if limit is not None and limit <= 0:
            raise InvalidRequest("limit must be greater than 0")

        result = self.store.query(
            minutes=minutes,
            since=since,
            until=until,
            labels=labels,
            limit=limit,
        )
        return {"ok": True, **result.to_dict(include_summary=include_summary)}

    def day(self, query: Mapping[str, Any] | None = None) -> dict:
        include_summary = _optional_bool(query, "summary", default=True)
        target_date = _optional_date(query, "date") or datetime.now(timezone.utc).date()
        since = datetime.combine(target_date, time.min, tzinfo=timezone.utc)
        until = datetime.combine(target_date, time.max, tzinfo=timezone.utc)
        labels = _optional_labels(query, "labels")
        limit = _optional_int(query, "limit")
        if limit is not None and limit <= 0:
            raise InvalidRequest("limit must be greater than 0")
        result = self.store.query(
            since=since,
            until=until,
            labels=labels,
            limit=limit,
        )
        return {
            "ok": True,
            "date": target_date.isoformat(),
            **result.to_dict(include_summary=include_summary),
        }

    def _ensure_available(self) -> None:
        if self.classifier.status().get("available") is False:
            raise ModelUnavailable("sound classification model is not available")
        if not self.recorder.status().get("available", False):
            raise MicrophoneUnavailable("microphone is not available")


def create_http_server(app: SonarApp, host: str, port: int) -> ThreadingHTTPServer:
    class SonarRequestHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self._dispatch("GET")

        def do_POST(self) -> None:
            self._dispatch("POST")

        def log_message(self, format: str, *args: Any) -> None:
            return

        def _dispatch(self, method: str) -> None:
            try:
                if not self._authorized():
                    self._write_json(
                        401,
                        {
                            "ok": False,
                            "error": {
                                "code": "unauthorized",
                                "message": "Unauthorized",
                            },
                        },
                    )
                    return

                parsed = urlsplit(self.path)
                if method == "GET" and parsed.path == "/health":
                    self._write_json(200, app.health())
                    return
                if method == "GET" and parsed.path == "/events":
                    self._write_json(200, app.events(parse_qs(parsed.query)))
                    return
                if method == "GET" and parsed.path == "/day":
                    self._write_json(200, app.day(parse_qs(parsed.query)))
                    return
                if method == "POST" and parsed.path == "/listen":
                    self._write_json(200, app.listen(self._read_body()))
                    return
                if method == "POST" and parsed.path == "/diary/start":
                    self._write_json(200, app.start_diary(self._read_body()))
                    return
                if method == "POST" and parsed.path == "/diary/stop":
                    self._write_json(200, app.stop_diary(self._read_body()))
                    return

                self._write_json(
                    404,
                    {
                        "ok": False,
                        "error": {
                            "code": "not_found",
                            "message": "Route not found",
                        },
                    },
                )
            except SonarError as exc:
                self._write_json(exc.status, exc.to_dict())
            except Exception:
                self._write_json(
                    500,
                    {
                        "ok": False,
                        "error": {
                            "code": "internal_error",
                            "message": "Internal server error",
                        },
                    },
                )

        def _authorized(self) -> bool:
            if not app.config.token:
                return True
            authorization = self.headers.get("Authorization", "")
            sonar_token = self.headers.get("X-Sonar-Token", "")
            openclaw_sonar_token = self.headers.get("x-openclaw-sonar-token", "")
            return (
                authorization == f"Bearer {app.config.token}"
                or sonar_token == app.config.token
                or openclaw_sonar_token == app.config.token
            )

        def _read_body(self) -> dict:
            content_length_header = self.headers.get("Content-Length", "0") or "0"
            try:
                content_length = int(content_length_header)
            except ValueError as exc:
                raise InvalidRequest("Content-Length must be an integer") from exc
            if content_length < 0:
                raise InvalidRequest("Content-Length must be greater than or equal to 0")
            if content_length > MAX_REQUEST_BODY_BYTES:
                raise InvalidRequest(
                    f"Content-Length must be less than or equal to {MAX_REQUEST_BODY_BYTES}"
                )
            if content_length == 0:
                return {}
            raw_body = self.rfile.read(content_length)
            if len(raw_body) != content_length:
                raise InvalidRequest("request body ended before Content-Length bytes were read")
            try:
                decoded_body = raw_body.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise InvalidRequest("request body must be UTF-8") from exc
            try:
                payload = json.loads(decoded_body)
            except json.JSONDecodeError as exc:
                raise InvalidRequest("request body must be valid JSON") from exc
            if not isinstance(payload, dict):
                raise InvalidRequest("request body must be a JSON object")
            return payload

        def _write_json(self, status: int, payload: dict) -> None:
            body = json.dumps(payload, allow_nan=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    return ThreadingHTTPServer((host, port), SonarRequestHandler)


def run_server(app: SonarApp, host: str, port: int) -> None:
    server = create_http_server(app, host, port)
    try:
        server.serve_forever()
    finally:
        server.server_close()


def _optional_int(values: Mapping[str, Any] | None, key: str) -> int | None:
    if values is None or key not in values:
        return None
    value = last_value(values[key], None)
    if value is None:
        return None
    if isinstance(value, bool):
        raise InvalidRequest(f"{key} must be an integer")
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise InvalidRequest(f"{key} must be an integer") from exc
    if str(value).strip() not in {str(parsed), f"+{parsed}"}:
        raise InvalidRequest(f"{key} must be an integer")
    return parsed


def _optional_bool(
    values: Mapping[str, Any] | None,
    key: str,
    *,
    default: bool,
) -> bool:
    if values is None or key not in values:
        return default
    value = last_value(values[key], default)
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"1", "true", "yes", "on"}:
            return True
        if normalized in {"0", "false", "no", "off"}:
            return False
    raise InvalidRequest(f"{key} must be a boolean")


def _optional_datetime(values: Mapping[str, Any] | None, key: str) -> datetime | None:
    if values is None or key not in values:
        return None
    value = last_value(values[key], None)
    if value in (None, ""):
        return None
    if not isinstance(value, str):
        raise InvalidRequest(f"{key} must be an ISO datetime")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise InvalidRequest(f"{key} must be an ISO datetime") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise InvalidRequest(f"{key} must include a timezone")
    return parsed.astimezone(timezone.utc)


def _optional_date(values: Mapping[str, Any] | None, key: str) -> date | None:
    if values is None or key not in values:
        return None
    value = last_value(values[key], None)
    if value in (None, ""):
        return None
    if not isinstance(value, str):
        raise InvalidRequest(f"{key} must be an ISO date")
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise InvalidRequest(f"{key} must be an ISO date") from exc


def _optional_labels(values: Mapping[str, Any] | None, key: str) -> list[str] | None:
    if values is None or key not in values:
        return None
    raw = values[key]
    items = raw if isinstance(raw, list) else [raw]
    labels: list[str] = []
    for item in items:
        if not isinstance(item, str):
            raise InvalidRequest(f"{key} must be a comma separated string or list")
        labels.extend(label.strip() for label in item.split(",") if label.strip())
    return labels or None
