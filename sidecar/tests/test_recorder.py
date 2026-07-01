from __future__ import annotations

from datetime import datetime, timedelta, timezone
import math
import struct
import subprocess

import pytest

from sonar_sidecar.errors import CaptureFailed, MicrophoneUnavailable
from sonar_sidecar.recorder import FfmpegRecorder


def dt(seconds: int = 0) -> datetime:
    return datetime(2026, 6, 27, tzinfo=timezone.utc) + timedelta(seconds=seconds)


def completed(command: list[str], stdout: bytes = b"", stderr: bytes = b""):
    return subprocess.CompletedProcess(command, 0, stdout=stdout, stderr=stderr)


def test_ffmpeg_recorder_uses_alsa_mono_float_pcm_command():
    commands: list[list[str]] = []

    def runner(command: list[str], timeout: float | None = None):
        commands.append(command)
        return completed(command, struct.pack("<ff", 0.5, -0.5))

    recorder = FfmpegRecorder(
        ffmpeg_path="/opt/bin/ffmpeg",
        audio_device="hw:1",
        runner=runner,
    )

    audio = recorder.record(2.5, captured_at=dt())

    assert commands == [
        [
            "/opt/bin/ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "alsa",
            "-i",
            "hw:1",
            "-t",
            "2.5",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-f",
            "f32le",
            "pipe:1",
        ]
    ]
    assert audio.samples == pytest.approx([0.5, -0.5])
    assert audio.sample_rate == 16_000
    assert audio.started_at == dt()
    assert audio.ended_at == dt() + timedelta(seconds=2.5)
    assert audio.loudness_db == pytest.approx(-6.0206, abs=0.0001)


def test_ffmpeg_recorder_allows_explicit_input_format():
    commands: list[list[str]] = []

    def runner(command: list[str], timeout: float | None = None):
        commands.append(command)
        return completed(command, struct.pack("<f", 0.25))

    recorder = FfmpegRecorder(
        ffmpeg_path="/opt/bin/ffmpeg",
        input_format="avfoundation",
        audio_device=":0",
        runner=runner,
    )

    recorder.record(1, captured_at=dt())

    assert commands[0][4:8] == ["-f", "avfoundation", "-i", ":0"]


def test_ffmpeg_recorder_default_runner_uses_subprocess_without_shell(monkeypatch):
    calls: list[tuple[list[str], dict]] = []

    def fake_run(command: list[str], **kwargs):
        calls.append((command, kwargs))
        return completed(command)

    monkeypatch.setattr(subprocess, "run", fake_run)

    recorder = FfmpegRecorder(ffmpeg_path="ffmpeg", audio_device="default")
    recorder.record(1, captured_at=dt())

    assert calls
    _command, kwargs = calls[0]
    assert kwargs["stdout"] is subprocess.PIPE
    assert kwargs["stderr"] is subprocess.PIPE
    assert kwargs["check"] is False
    assert kwargs["timeout"] == 2.0
    assert "shell" not in kwargs


@pytest.mark.parametrize(
    "duration_seconds",
    [math.nan, math.inf, -math.inf, -1.0, 0.0, 15.1],
)
def test_ffmpeg_recorder_rejects_invalid_or_too_large_duration(duration_seconds):
    def runner(command: list[str], timeout: float | None = None):
        raise AssertionError("runner should not be called for invalid durations")

    with pytest.raises(CaptureFailed, match="duration_seconds"):
        FfmpegRecorder(runner=runner).record(duration_seconds, captured_at=dt())


def test_ffmpeg_recorder_allows_configured_larger_duration():
    calls: list[list[str]] = []

    def runner(command: list[str], timeout: float | None = None):
        calls.append(command)
        return completed(command)

    FfmpegRecorder(runner=runner, max_duration_seconds=30).record(20, captured_at=dt())

    assert calls[0][9] == "20"


def test_ffmpeg_recorder_maps_capture_timeout_to_capture_failed():
    def runner(command: list[str], timeout: float | None = None):
        raise subprocess.TimeoutExpired(command, timeout=timeout)

    with pytest.raises(CaptureFailed, match="audio capture timed out"):
        FfmpegRecorder(runner=runner).record(1, captured_at=dt())


def test_ffmpeg_recorder_empty_buffer_has_no_loudness():
    def runner(command: list[str], timeout: float | None = None):
        return completed(command)

    audio = FfmpegRecorder(runner=runner).record(1, captured_at=dt())

    assert audio.samples == []
    assert audio.loudness_db is None


def test_ffmpeg_recorder_silent_non_empty_buffer_uses_db_floor():
    def runner(command: list[str], timeout: float | None = None):
        return completed(command, struct.pack("<ff", 0.0, 0.0))

    audio = FfmpegRecorder(runner=runner).record(1, captured_at=dt())

    assert audio.loudness_db == -120.0


def test_ffmpeg_recorder_maps_device_failures_to_microphone_unavailable():
    def runner(command: list[str], timeout: float | None = None):
        return subprocess.CompletedProcess(
            command,
            1,
            stdout=b"",
            stderr=b"ALSA lib pcm.c: Unknown PCM missing-input",
        )

    with pytest.raises(MicrophoneUnavailable, match="microphone"):
        FfmpegRecorder(runner=runner).record(1, captured_at=dt())


def test_ffmpeg_recorder_maps_other_subprocess_failures_to_capture_failed():
    def runner(command: list[str], timeout: float | None = None):
        return subprocess.CompletedProcess(
            command,
            1,
            stdout=b"",
            stderr=b"encoder setup failed",
        )

    with pytest.raises(CaptureFailed, match="audio capture failed"):
        FfmpegRecorder(runner=runner).record(1, captured_at=dt())
