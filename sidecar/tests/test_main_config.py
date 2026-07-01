from __future__ import annotations

import sonar_sidecar.classifier as classifier_module
from sonar_sidecar.classifier import TensorFlowHubYamnetClassifier
from sonar_sidecar.diary import DiaryController
from sonar_sidecar.__main__ import build_app
from sonar_sidecar.config import SidecarConfig
from sonar_sidecar.recorder import FfmpegRecorder
from fakes import FakeClassifier, FakeRecorder


def test_build_app_defaults_to_runtime_adapters_without_loading_runtime(monkeypatch):
    monkeypatch.setenv("OPENCLAW_SONAR_FFMPEG_PATH", "/opt/bin/ffmpeg")
    monkeypatch.setenv("OPENCLAW_SONAR_FFMPEG_INPUT_FORMAT", "avfoundation")
    monkeypatch.setenv("OPENCLAW_SONAR_AUDIO_DEVICE", "hw:1")

    def fail_import_module(name: str):
        raise AssertionError(f"build_app should not import {name}")

    monkeypatch.setattr(classifier_module.importlib, "import_module", fail_import_module)

    config, app = build_app(enable_background=False)

    assert app.config is config
    assert isinstance(app.recorder, FfmpegRecorder)
    assert app.recorder.ffmpeg_path == "/opt/bin/ffmpeg"
    assert app.recorder.input_format == "avfoundation"
    assert app.recorder.audio_device == "hw:1"
    assert isinstance(app.classifier, TensorFlowHubYamnetClassifier)
    assert isinstance(app.diary, DiaryController)
    assert app.diary.recorder is app.recorder
    assert app.diary.classifier is app.classifier
    assert app.diary.status()["running"] is False


def test_build_app_uses_explicit_test_adapters():
    recorder = FakeRecorder()
    classifier = FakeClassifier()
    config = SidecarConfig(default_listen_seconds=1, diary_auto_start=False)

    built_config, app = build_app(
        config=config,
        recorder=recorder,
        classifier=classifier,
        enable_background=False,
    )

    assert built_config is config
    assert app.recorder is recorder
    assert app.classifier is classifier
    assert app.diary.status()["running"] is False


def test_build_app_reads_openclaw_sonar_env(monkeypatch):
    monkeypatch.setenv("OPENCLAW_SONAR_HOST", "127.0.0.2")
    monkeypatch.setenv("OPENCLAW_SONAR_PORT", "9876")
    monkeypatch.setenv("OPENCLAW_SONAR_TOKEN", "dummy-token")
    monkeypatch.setenv("OPENCLAW_SONAR_DEFAULT_LISTEN_SECONDS", "7")
    monkeypatch.setenv("OPENCLAW_SONAR_EVENT_RETENTION_HOURS", "9")
    monkeypatch.setenv("OPENCLAW_SONAR_MAX_EVENTS", "250")
    monkeypatch.setenv("OPENCLAW_SONAR_MIN_CONFIDENCE", "0.6")
    monkeypatch.setenv("OPENCLAW_SONAR_IGNORED_CATEGORIES", "Silence, Fan,  ,White noise")
    monkeypatch.setenv("OPENCLAW_SONAR_FFMPEG_PATH", "/opt/bin/ffmpeg")
    monkeypatch.setenv("OPENCLAW_SONAR_FFMPEG_INPUT_FORMAT", "pulse")
    monkeypatch.setenv("OPENCLAW_SONAR_AUDIO_DEVICE", "hw:1")
    monkeypatch.setenv("OPENCLAW_SONAR_DIARY_AUTO_START", "false")
    monkeypatch.setenv("OPENCLAW_SONAR_DIARY_PROBE_SECONDS", "2")
    monkeypatch.setenv("OPENCLAW_SONAR_DIARY_CLASSIFICATION_SECONDS", "6")
    monkeypatch.setenv("OPENCLAW_SONAR_DIARY_IDLE_SLEEP_SECONDS", "3")
    monkeypatch.setenv("OPENCLAW_SONAR_DIARY_ACTIVITY_THRESHOLD_DB", "10")
    monkeypatch.setenv("OPENCLAW_SONAR_DIARY_CALIBRATION_SAMPLES", "5")
    monkeypatch.setenv("OPENCLAW_SONAR_DIARY_MIN_TRIGGER_INTERVAL_SECONDS", "30")
    monkeypatch.setenv("OPENCLAW_SONAR_DIARY_BACKGROUND_CHECK_SECONDS", "900")
    monkeypatch.setenv("OPENCLAW_SONAR_LOG_DIRECTORY", "/tmp/sonar-events")

    config, app = build_app(enable_background=False)

    assert app.config is config
    assert config.host == "127.0.0.2"
    assert config.port == 9876
    assert config.token == "dummy-token"
    assert config.default_listen_seconds == 7
    assert config.event_retention_hours == 9
    assert config.max_events == 250
    assert config.min_confidence == 0.6
    assert config.ignored_categories == ["Silence", "Fan", "White noise"]
    assert config.ffmpeg_path == "/opt/bin/ffmpeg"
    assert config.ffmpeg_input_format == "pulse"
    assert config.audio_device == "hw:1"
    assert config.diary_auto_start is False
    assert config.diary_probe_seconds == 2
    assert config.diary_classification_seconds == 6
    assert config.diary_idle_sleep_seconds == 3
    assert config.diary_activity_threshold_db == 10
    assert config.diary_calibration_samples == 5
    assert config.diary_min_trigger_interval_seconds == 30
    assert config.diary_background_check_seconds == 900
    assert config.log_directory == "/tmp/sonar-events"


def test_build_app_falls_back_for_invalid_openclaw_sonar_env(monkeypatch):
    monkeypatch.setenv("OPENCLAW_SONAR_HOST", " ")
    monkeypatch.setenv("OPENCLAW_SONAR_PORT", "not-a-port")
    monkeypatch.setenv("OPENCLAW_SONAR_TOKEN", " ")
    monkeypatch.setenv("OPENCLAW_SONAR_DEFAULT_LISTEN_SECONDS", "16")
    monkeypatch.setenv("OPENCLAW_SONAR_EVENT_RETENTION_HOURS", "0")
    monkeypatch.setenv("OPENCLAW_SONAR_MAX_EVENTS", "0")
    monkeypatch.setenv("OPENCLAW_SONAR_MIN_CONFIDENCE", "2")
    monkeypatch.setenv("OPENCLAW_SONAR_IGNORED_CATEGORIES", " , , ")
    monkeypatch.setenv("OPENCLAW_SONAR_FFMPEG_PATH", " ")
    monkeypatch.setenv("OPENCLAW_SONAR_FFMPEG_INPUT_FORMAT", " ")
    monkeypatch.setenv("OPENCLAW_SONAR_AUDIO_DEVICE", " ")
    monkeypatch.setenv("OPENCLAW_SONAR_DIARY_AUTO_START", "maybe")
    monkeypatch.setenv("OPENCLAW_SONAR_DIARY_PROBE_SECONDS", "16")
    monkeypatch.setenv("OPENCLAW_SONAR_DIARY_CLASSIFICATION_SECONDS", "16")
    monkeypatch.setenv("OPENCLAW_SONAR_DIARY_IDLE_SLEEP_SECONDS", "0")
    monkeypatch.setenv("OPENCLAW_SONAR_DIARY_ACTIVITY_THRESHOLD_DB", "-1")
    monkeypatch.setenv("OPENCLAW_SONAR_DIARY_CALIBRATION_SAMPLES", "0")
    monkeypatch.setenv("OPENCLAW_SONAR_DIARY_MIN_TRIGGER_INTERVAL_SECONDS", "-1")
    monkeypatch.setenv("OPENCLAW_SONAR_DIARY_BACKGROUND_CHECK_SECONDS", "-1")
    monkeypatch.setenv("OPENCLAW_SONAR_LOG_DIRECTORY", " ")

    config, _app = build_app(enable_background=False)

    assert config.host == "127.0.0.1"
    assert config.port == 8765
    assert config.token is None
    assert config.default_listen_seconds == 5
    assert config.event_retention_hours == 48
    assert config.max_events == 1000
    assert config.min_confidence == 0.25
    assert config.ignored_categories == ["Silence", "White noise", "Noise"]
    assert config.ffmpeg_path == "ffmpeg"
    assert config.ffmpeg_input_format == "alsa"
    assert config.audio_device == "default"
    assert config.diary_auto_start is False
    assert config.diary_probe_seconds == 1
    assert config.diary_classification_seconds == 5
    assert config.diary_idle_sleep_seconds == 2
    assert config.diary_activity_threshold_db == 8
    assert config.diary_calibration_samples == 3
    assert config.diary_min_trigger_interval_seconds == 20
    assert config.diary_background_check_seconds == 600
    assert config.log_directory == "~/.openclaw/sonar/events"


def test_build_app_accepts_zero_for_zero_minimum_diary_env(monkeypatch):
    monkeypatch.setenv("OPENCLAW_SONAR_DIARY_ACTIVITY_THRESHOLD_DB", "0")
    monkeypatch.setenv("OPENCLAW_SONAR_DIARY_MIN_TRIGGER_INTERVAL_SECONDS", "0")
    monkeypatch.setenv("OPENCLAW_SONAR_DIARY_BACKGROUND_CHECK_SECONDS", "0")

    config, _app = build_app(enable_background=False)

    assert config.diary_activity_threshold_db == 0
    assert config.diary_min_trigger_interval_seconds == 0
    assert config.diary_background_check_seconds == 0


def test_build_app_falls_back_to_loopback_for_non_loopback_host(monkeypatch):
    monkeypatch.setenv("OPENCLAW_SONAR_HOST", "192.168.1.42")

    config, _app = build_app(enable_background=False)

    assert config.host == "127.0.0.1"
