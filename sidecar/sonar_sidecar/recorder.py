from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import math
import shutil
import struct
import subprocess
from typing import Callable, Protocol

from sonar_sidecar.errors import CaptureFailed, MicrophoneUnavailable


@dataclass(frozen=True)
class AudioBuffer:
    samples: list[float]
    sample_rate: int
    started_at: datetime
    ended_at: datetime
    loudness_db: float | None = None

    @property
    def duration_seconds(self) -> float:
        return (self.ended_at - self.started_at).total_seconds()


class Recorder(Protocol):
    def record(
        self,
        duration_seconds: float,
        captured_at: datetime | None = None,
    ) -> AudioBuffer:
        ...

    def status(self) -> dict:
        ...


FfmpegRunner = Callable[[list[str], float], subprocess.CompletedProcess[bytes]]


class FfmpegRecorder:
    def __init__(
        self,
        *,
        ffmpeg_path: str = "ffmpeg",
        input_format: str = "alsa",
        audio_device: str = "default",
        max_duration_seconds: float = 15.0,
        timeout_grace_seconds: float = 1.0,
        runner: FfmpegRunner | None = None,
    ):
        self.ffmpeg_path = ffmpeg_path
        self.input_format = input_format
        self.audio_device = audio_device
        self.max_duration_seconds = max_duration_seconds
        self.timeout_grace_seconds = timeout_grace_seconds
        self._runner = runner or _run_ffmpeg

    def record(
        self,
        duration_seconds: float,
        captured_at: datetime | None = None,
    ) -> AudioBuffer:
        duration = _validated_duration(duration_seconds, self.max_duration_seconds)
        started_at = _aware_utc(captured_at or datetime.now(timezone.utc), "captured_at")
        command = [
            self.ffmpeg_path,
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            self.input_format,
            "-i",
            self.audio_device,
            "-t",
            str(duration_seconds),
            "-ac",
            "1",
            "-ar",
            "16000",
            "-f",
            "f32le",
            "pipe:1",
        ]
        try:
            result = self._runner(command, duration + self.timeout_grace_seconds)
        except subprocess.TimeoutExpired as exc:
            raise CaptureFailed("audio capture timed out") from exc
        except FileNotFoundError as exc:
            raise CaptureFailed("ffmpeg executable is not available") from exc
        except OSError as exc:
            if _looks_like_microphone_error(str(exc)):
                raise MicrophoneUnavailable("microphone is not available") from exc
            raise CaptureFailed("audio capture failed") from exc

        stderr = _safe_text(result.stderr)
        if result.returncode != 0:
            if _looks_like_microphone_error(stderr):
                raise MicrophoneUnavailable("microphone is not available")
            raise CaptureFailed("audio capture failed")

        samples = _f32le_to_samples(result.stdout or b"")
        return AudioBuffer(
            samples=samples,
            sample_rate=16_000,
            started_at=started_at,
            ended_at=started_at + timedelta(seconds=duration),
            loudness_db=_rms_dbfs(samples),
        )

    def status(self) -> dict:
        return {
            "available": shutil.which(self.ffmpeg_path) is not None,
            "device": self.audio_device,
        }


def _run_ffmpeg(command: list[str], timeout: float) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=timeout,
        check=False,
    )


def _validated_duration(duration_seconds: float, max_duration_seconds: float) -> float:
    try:
        duration = float(duration_seconds)
    except (TypeError, ValueError) as exc:
        raise CaptureFailed("duration_seconds must be finite and positive") from exc
    if (
        not math.isfinite(duration)
        or duration <= 0
        or duration > max_duration_seconds
    ):
        raise CaptureFailed(
            f"duration_seconds must be greater than 0 and no more than {max_duration_seconds}"
        )
    return duration


def _f32le_to_samples(data: bytes) -> list[float]:
    if not data:
        return []
    if len(data) % 4 != 0:
        raise CaptureFailed("audio capture returned invalid samples")
    return [sample[0] for sample in struct.iter_unpack("<f", data)]


def _rms_dbfs(samples: list[float]) -> float | None:
    if not samples:
        return None
    mean_square = sum(sample * sample for sample in samples) / len(samples)
    if mean_square <= 0:
        return -120.0
    return max(20 * math.log10(math.sqrt(mean_square)), -120.0)


def _safe_text(value: bytes | str | None) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return value


def _looks_like_microphone_error(message: str) -> bool:
    lowered = message.lower()
    return any(
        marker in lowered
        for marker in (
            "alsa",
            "audio device",
            "cannot find card",
            "device or resource busy",
            "input/output error",
            "no such device",
            "unknown pcm",
        )
    )


def _aware_utc(value: datetime, field_name: str) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field_name} must be timezone-aware")
    return value.astimezone(timezone.utc)
