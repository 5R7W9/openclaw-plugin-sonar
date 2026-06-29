from __future__ import annotations

import csv
import importlib
import importlib.util
import math
from dataclasses import dataclass
from typing import Protocol, TYPE_CHECKING

from sonar_sidecar.errors import ModelUnavailable

if TYPE_CHECKING:
    from sonar_sidecar.recorder import AudioBuffer


@dataclass(frozen=True)
class Classification:
    label: str
    confidence: float

    def as_tuple(self) -> tuple[str, float]:
        return self.label, self.confidence


class Classifier(Protocol):
    def classify(self, audio: AudioBuffer) -> list[Classification]:
        ...

    def status(self) -> dict:
        ...


YAMNET_MODEL_URL = "https://tfhub.dev/google/yamnet/1"
YAMNET_RUNTIME_PACKAGES = ("numpy", "tensorflow", "tensorflow_hub")


class TensorFlowHubYamnetClassifier:
    def __init__(
        self,
        *,
        model_url: str = YAMNET_MODEL_URL,
        max_results: int = 5,
    ):
        self.model_url = model_url
        self.max_results = max(1, int(max_results))
        self._model = None
        self._labels: list[str | None] = []
        self._numpy = None

    def classify(self, audio: AudioBuffer) -> list[Classification]:
        model, labels, numpy = self._load()
        try:
            waveform = numpy.asarray(audio.samples, dtype=numpy.float32)
            outputs = model(waveform)
            scores = _tensor_value(outputs[0] if isinstance(outputs, (tuple, list)) else outputs)
            scores_array = numpy.asarray(scores)
            mean_scores = _mean_scores(_normalize_score_frames(scores_array))
            ranked_scores = sorted(
                (
                    (index, confidence)
                    for index, confidence in enumerate(mean_scores)
                    if math.isfinite(confidence)
                ),
                key=lambda item: item[1],
                reverse=True,
            )
            classifications = [
                Classification(
                    label=_label_for_index(labels, index),
                    confidence=confidence,
                )
                for index, confidence in ranked_scores[: self.max_results]
            ]
        except Exception as exc:
            raise ModelUnavailable("sound classification model is not available") from exc
        return classifications

    def status(self) -> dict:
        dependencies = [check_python_package(name) for name in YAMNET_RUNTIME_PACKAGES]
        return {
            "name": "YAMNet",
            "loaded": self._model is not None,
            "available": all(dependency["available"] for dependency in dependencies),
            "runtimeDependencies": dependencies,
        }

    def _load(self):
        if self._model is not None and self._numpy is not None:
            return self._model, self._labels, self._numpy
        try:
            numpy = importlib.import_module("numpy")
            importlib.import_module("tensorflow")
            tensorflow_hub = importlib.import_module("tensorflow_hub")
            model = tensorflow_hub.load(self.model_url)
        except Exception as exc:
            raise ModelUnavailable("sound classification model is not available") from exc

        self._model = model
        self._labels = _read_yamnet_labels(model)
        self._numpy = numpy
        return self._model, self._labels, self._numpy


def _read_yamnet_labels(model) -> list[str | None]:
    try:
        class_map_path = _tensor_value(model.class_map_path())
        if isinstance(class_map_path, bytes):
            class_map_path = class_map_path.decode("utf-8")
        with open(class_map_path, newline="", encoding="utf-8") as class_map:
            labels: list[str | None] = []
            for row in csv.DictReader(class_map):
                try:
                    index = int(row.get("index", ""))
                except ValueError:
                    continue
                label = row.get("display_name")
                if index < 0 or not label:
                    continue
                while len(labels) <= index:
                    labels.append(None)
                labels[index] = label
            return labels
    except Exception:
        return []


def check_python_package(name: str) -> dict:
    return {
        "name": name,
        "available": importlib.util.find_spec(name) is not None,
    }


def _tensor_value(value):
    if hasattr(value, "numpy"):
        return value.numpy()
    return value


def _normalize_score_frames(scores) -> list[list[float]]:
    values = _plain_value(scores)
    if not isinstance(values, (list, tuple)) or not values:
        raise ValueError("YAMNet scores must be non-empty")
    if all(_is_scalar_score(item) for item in values):
        return [[_score_to_float(item) for item in values]]

    frames: list[list[float]] = []
    class_count: int | None = None
    for frame in values:
        frame_values = _plain_value(frame)
        if not isinstance(frame_values, (list, tuple)) or not frame_values:
            raise ValueError("YAMNet scores must contain non-empty frames")
        parsed_frame = [_score_to_float(score) for score in frame_values]
        if class_count is None:
            class_count = len(parsed_frame)
        elif len(parsed_frame) != class_count:
            raise ValueError("YAMNet score frames must have consistent class counts")
        frames.append(parsed_frame)
    return frames


def _mean_scores(frames: list[list[float]]) -> list[float]:
    class_count = len(frames[0])
    return [
        sum(frame[class_index] for frame in frames) / len(frames)
        for class_index in range(class_count)
    ]


def _plain_value(value):
    value = _tensor_value(value)
    if hasattr(value, "tolist"):
        return value.tolist()
    return value


def _is_scalar_score(value) -> bool:
    try:
        _score_to_float(value)
    except (TypeError, ValueError):
        return False
    return True


def _score_to_float(value) -> float:
    value = _tensor_value(value)
    if hasattr(value, "item"):
        value = value.item()
    if isinstance(value, bool):
        raise TypeError("scores must be numeric")
    return float(value)


def _label_for_index(labels: list[str | None], index: int) -> str:
    if 0 <= index < len(labels) and labels[index]:
        return labels[index]
    return f"class_{index}"
