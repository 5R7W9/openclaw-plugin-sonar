from __future__ import annotations

from dataclasses import dataclass, field
import ipaddress
import math
import os
from typing import Mapping


@dataclass(frozen=True)
class SidecarConfig:
    host: str = "127.0.0.1"
    port: int = 8765
    token: str | None = None
    default_listen_seconds: float = 5
    event_retention_hours: float = 48
    max_events: int = 1000
    min_confidence: float = 0.25
    ignored_categories: list[str] = field(
        default_factory=lambda: ["Silence", "White noise", "Noise"]
    )
    ffmpeg_path: str = "ffmpeg"
    ffmpeg_input_format: str = "alsa"
    audio_device: str = "default"
    diary_auto_start: bool = False
    diary_probe_seconds: float = 1
    diary_classification_seconds: float = 5
    diary_idle_sleep_seconds: float = 2
    diary_activity_threshold_db: float = 8
    diary_calibration_samples: int = 3
    diary_min_trigger_interval_seconds: float = 20
    diary_background_check_seconds: float = 600
    log_directory: str = "~/.openclaw/sonar/events"


def load_config_from_env(env: Mapping[str, str] | None = None) -> SidecarConfig:
    source = env if env is not None else os.environ
    defaults = SidecarConfig()
    return SidecarConfig(
        host=_host(source, "OPENCLAW_SONAR_HOST", defaults.host),
        port=_int(source, "OPENCLAW_SONAR_PORT", defaults.port, minimum=1, maximum=65535),
        token=_optional_string(source, "OPENCLAW_SONAR_TOKEN"),
        default_listen_seconds=_float(
            source,
            "OPENCLAW_SONAR_DEFAULT_LISTEN_SECONDS",
            defaults.default_listen_seconds,
            minimum=1,
            maximum=15,
        ),
        event_retention_hours=_float(
            source,
            "OPENCLAW_SONAR_EVENT_RETENTION_HOURS",
            defaults.event_retention_hours,
            minimum_exclusive=0,
        ),
        max_events=_int(source, "OPENCLAW_SONAR_MAX_EVENTS", defaults.max_events, minimum=1),
        min_confidence=_confidence(
            source,
            "OPENCLAW_SONAR_MIN_CONFIDENCE",
            defaults.min_confidence,
        ),
        ignored_categories=_string_list(
            source,
            "OPENCLAW_SONAR_IGNORED_CATEGORIES",
            defaults.ignored_categories,
        ),
        ffmpeg_path=_string(source, "OPENCLAW_SONAR_FFMPEG_PATH", defaults.ffmpeg_path),
        ffmpeg_input_format=_string(
            source,
            "OPENCLAW_SONAR_FFMPEG_INPUT_FORMAT",
            defaults.ffmpeg_input_format,
        ),
        audio_device=_string(source, "OPENCLAW_SONAR_AUDIO_DEVICE", defaults.audio_device),
        diary_auto_start=_bool(
            source,
            "OPENCLAW_SONAR_DIARY_AUTO_START",
            defaults.diary_auto_start,
        ),
        diary_probe_seconds=_float(
            source,
            "OPENCLAW_SONAR_DIARY_PROBE_SECONDS",
            defaults.diary_probe_seconds,
            minimum=0.1,
            maximum=15,
        ),
        diary_classification_seconds=_float(
            source,
            "OPENCLAW_SONAR_DIARY_CLASSIFICATION_SECONDS",
            defaults.diary_classification_seconds,
            minimum=1,
            maximum=15,
        ),
        diary_idle_sleep_seconds=_float(
            source,
            "OPENCLAW_SONAR_DIARY_IDLE_SLEEP_SECONDS",
            defaults.diary_idle_sleep_seconds,
            minimum=0.1,
        ),
        diary_activity_threshold_db=_float(
            source,
            "OPENCLAW_SONAR_DIARY_ACTIVITY_THRESHOLD_DB",
            defaults.diary_activity_threshold_db,
            minimum=0,
        ),
        diary_calibration_samples=_int(
            source,
            "OPENCLAW_SONAR_DIARY_CALIBRATION_SAMPLES",
            defaults.diary_calibration_samples,
            minimum=1,
        ),
        diary_min_trigger_interval_seconds=_float(
            source,
            "OPENCLAW_SONAR_DIARY_MIN_TRIGGER_INTERVAL_SECONDS",
            defaults.diary_min_trigger_interval_seconds,
            minimum=0,
        ),
        diary_background_check_seconds=_float(
            source,
            "OPENCLAW_SONAR_DIARY_BACKGROUND_CHECK_SECONDS",
            defaults.diary_background_check_seconds,
            minimum=0,
        ),
        log_directory=_string(
            source,
            "OPENCLAW_SONAR_LOG_DIRECTORY",
            defaults.log_directory,
        ),
    )


def _string(source: Mapping[str, str], key: str, fallback: str) -> str:
    value = source.get(key)
    if value is None:
        return fallback
    stripped = value.strip()
    return stripped if stripped else fallback


def _host(source: Mapping[str, str], key: str, fallback: str) -> str:
    candidate = _string(source, key, fallback)
    loopback_host = _normalize_loopback_host(candidate)
    return loopback_host if loopback_host is not None else fallback


def _normalize_loopback_host(value: str) -> str | None:
    normalized = value.strip().lower()
    if normalized == "localhost":
        return "localhost"
    if normalized.startswith("[") and normalized.endswith("]"):
        normalized = normalized[1:-1]
    try:
        address = ipaddress.ip_address(normalized)
    except ValueError:
        return None
    return str(address) if address.is_loopback else None


def _optional_string(source: Mapping[str, str], key: str) -> str | None:
    value = source.get(key)
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


def _bool(source: Mapping[str, str], key: str, fallback: bool) -> bool:
    value = source.get(key)
    if value is None:
        return fallback
    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    return fallback


def _float(
    source: Mapping[str, str],
    key: str,
    fallback: float,
    *,
    minimum: float | None = None,
    minimum_exclusive: float | None = None,
    maximum: float | None = None,
) -> float:
    value = source.get(key)
    if value is None:
        return fallback
    try:
        parsed = float(value)
    except ValueError:
        return fallback
    if not math.isfinite(parsed):
        return fallback
    if minimum is not None and parsed < minimum:
        return fallback
    if minimum_exclusive is not None and parsed <= minimum_exclusive:
        return fallback
    if maximum is not None and parsed > maximum:
        return fallback
    return parsed


def _int(
    source: Mapping[str, str],
    key: str,
    fallback: int,
    *,
    minimum: int,
    maximum: int | None = None,
) -> int:
    value = source.get(key)
    if value is None:
        return fallback
    try:
        parsed = int(value)
    except ValueError:
        return fallback
    if parsed < minimum:
        return fallback
    if maximum is not None and parsed > maximum:
        return fallback
    return parsed


def _confidence(source: Mapping[str, str], key: str, fallback: float) -> float:
    value = source.get(key)
    if value is None:
        return fallback
    try:
        parsed = float(value)
    except ValueError:
        return fallback
    return parsed if math.isfinite(parsed) and 0 <= parsed <= 1 else fallback


def _string_list(source: Mapping[str, str], key: str, fallback: list[str]) -> list[str]:
    value = source.get(key)
    if value is None:
        return list(fallback)
    entries = [entry.strip() for entry in value.split(",")]
    entries = [entry for entry in entries if entry]
    return entries if entries else list(fallback)
