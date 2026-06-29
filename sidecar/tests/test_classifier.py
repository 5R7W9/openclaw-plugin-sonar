from __future__ import annotations

from datetime import datetime, timezone
import math

import pytest

from sonar_sidecar.errors import ModelUnavailable
from sonar_sidecar.recorder import AudioBuffer
import sonar_sidecar.classifier as classifier_module
from sonar_sidecar.classifier import TensorFlowHubYamnetClassifier


def audio_buffer() -> AudioBuffer:
    started_at = datetime(2026, 6, 27, tzinfo=timezone.utc)
    return AudioBuffer(
        samples=[0.25, -0.25, 0.0],
        sample_rate=16_000,
        started_at=started_at,
        ended_at=started_at,
        loudness_db=-18.0,
    )


class FakeTensor:
    def __init__(self, value):
        self._value = value

    def numpy(self):
        return self._value


class FakeNumpy:
    float32 = "float32"

    def __init__(self):
        self.asarray_calls: list[tuple[object, object | None]] = []

    def asarray(self, value, dtype=None):
        self.asarray_calls.append((value, dtype))
        return value

    def mean(self, values, axis=0):
        assert axis == 0
        return [sum(column) / len(column) for column in zip(*values)]

    def argsort(self, values):
        return sorted(range(len(values)), key=lambda index: values[index])


class FakeHub:
    def __init__(self, model):
        self.model = model
        self.loaded_urls: list[str] = []

    def load(self, url: str):
        self.loaded_urls.append(url)
        if isinstance(self.model, Exception):
            raise self.model
        return self.model


class FakeYamnetModel:
    def __init__(self, scores, class_map_path=None):
        self.scores = scores
        self._class_map_path = class_map_path
        self.waveforms = []

    def __call__(self, waveform):
        self.waveforms.append(waveform)
        return self.scores, "embeddings", "spectrogram"

    def class_map_path(self):
        if self._class_map_path is None:
            raise AttributeError("no class map")
        return FakeTensor(str(self._class_map_path).encode("utf-8"))


def install_fake_runtime(monkeypatch, *, model):
    fake_numpy = FakeNumpy()
    fake_hub = FakeHub(model)
    fake_tensorflow = object()
    modules = {
        "numpy": fake_numpy,
        "tensorflow": fake_tensorflow,
        "tensorflow_hub": fake_hub,
    }

    def fake_import_module(name: str):
        return modules[name]

    monkeypatch.setattr(classifier_module.importlib, "import_module", fake_import_module)
    return fake_numpy, fake_hub


def test_yamnet_classifier_raises_model_unavailable_for_import_failure(monkeypatch):
    def fake_import_module(name: str):
        raise ImportError(f"{name} missing")

    monkeypatch.setattr(classifier_module.importlib, "import_module", fake_import_module)

    classifier = TensorFlowHubYamnetClassifier()

    with pytest.raises(ModelUnavailable, match="sound classification model is not available"):
        classifier.classify(audio_buffer())


def test_yamnet_classifier_raises_model_unavailable_for_model_load_failure(monkeypatch):
    install_fake_runtime(monkeypatch, model=RuntimeError("network unavailable"))

    classifier = TensorFlowHubYamnetClassifier()

    with pytest.raises(ModelUnavailable, match="sound classification model is not available"):
        classifier.classify(audio_buffer())


def test_yamnet_classifier_status_exposes_lazy_availability(monkeypatch):
    def fake_check_python_package(name: str) -> dict:
        return {"name": name, "available": True}

    monkeypatch.setattr(
        classifier_module,
        "check_python_package",
        fake_check_python_package,
        raising=False,
    )
    classifier = TensorFlowHubYamnetClassifier()

    assert classifier.status() == {
        "name": "YAMNet",
        "loaded": False,
        "available": True,
        "runtimeDependencies": [
            {"name": "numpy", "available": True},
            {"name": "tensorflow", "available": True},
            {"name": "tensorflow_hub", "available": True},
        ],
    }


def test_yamnet_classifier_status_reports_missing_runtime_without_loading_model(monkeypatch):
    def fake_check_python_package(name: str) -> dict:
        return {"name": name, "available": name != "tensorflow"}

    def fail_import_module(name: str):
        raise AssertionError(f"status should not import {name}")

    monkeypatch.setattr(
        classifier_module,
        "check_python_package",
        fake_check_python_package,
        raising=False,
    )
    monkeypatch.setattr(classifier_module.importlib, "import_module", fail_import_module)

    classifier = TensorFlowHubYamnetClassifier()

    assert classifier.status() == {
        "name": "YAMNet",
        "loaded": False,
        "available": False,
        "runtimeDependencies": [
            {"name": "numpy", "available": True},
            {"name": "tensorflow", "available": False},
            {"name": "tensorflow_hub", "available": True},
        ],
    }


def test_yamnet_classifier_averages_scores_and_returns_top_results(
    monkeypatch,
    tmp_path,
):
    class_map = tmp_path / "yamnet_class_map.csv"
    class_map.write_text(
        "index,mid,display_name\n"
        "0,/m/zero,Silence\n"
        "1,/m/one,Keyboard typing\n"
        "2,/m/two,Mouse click\n",
        encoding="utf-8",
    )
    model = FakeYamnetModel(
        [
            [0.10, 0.70, 0.20],
            [0.40, 0.20, 0.80],
        ],
        class_map_path=class_map,
    )
    fake_numpy, fake_hub = install_fake_runtime(monkeypatch, model=model)

    classifier = TensorFlowHubYamnetClassifier(max_results=2)
    results = classifier.classify(audio_buffer())

    assert fake_hub.loaded_urls == ["https://tfhub.dev/google/yamnet/1"]
    assert model.waveforms == [[0.25, -0.25, 0.0]]
    assert fake_numpy.asarray_calls[0] == ([0.25, -0.25, 0.0], "float32")
    assert [result.label for result in results] == ["Mouse click", "Keyboard typing"]
    assert [result.confidence for result in results] == pytest.approx([0.5, 0.45])


def test_yamnet_classifier_uses_index_column_for_unsorted_class_map(
    monkeypatch,
    tmp_path,
):
    class_map = tmp_path / "yamnet_class_map.csv"
    class_map.write_text(
        "index,mid,display_name\n"
        "2,/m/two,Mouse click\n"
        "0,/m/zero,Silence\n"
        "1,/m/one,Keyboard typing\n",
        encoding="utf-8",
    )
    model = FakeYamnetModel([[0.10, 0.20, 0.90]], class_map_path=class_map)
    install_fake_runtime(monkeypatch, model=model)

    classifier = TensorFlowHubYamnetClassifier(max_results=1)

    assert [result.as_tuple() for result in classifier.classify(audio_buffer())] == [
        ("Mouse click", 0.9)
    ]


def test_yamnet_classifier_falls_back_to_index_labels_when_class_map_is_unavailable(
    monkeypatch,
):
    model = FakeYamnetModel([[0.15, 0.9]])
    install_fake_runtime(monkeypatch, model=model)

    classifier = TensorFlowHubYamnetClassifier(max_results=1)

    assert [result.as_tuple() for result in classifier.classify(audio_buffer())] == [
        ("class_1", 0.9)
    ]


def test_yamnet_classifier_normalizes_1d_scores_as_single_frame(monkeypatch):
    model = FakeYamnetModel([0.15, 0.9])
    install_fake_runtime(monkeypatch, model=model)

    classifier = TensorFlowHubYamnetClassifier(max_results=1)

    assert [result.as_tuple() for result in classifier.classify(audio_buffer())] == [
        ("class_1", 0.9)
    ]


def test_yamnet_classifier_maps_empty_scores_to_model_unavailable(monkeypatch):
    model = FakeYamnetModel([])
    install_fake_runtime(monkeypatch, model=model)

    classifier = TensorFlowHubYamnetClassifier()

    with pytest.raises(ModelUnavailable, match="sound classification model is not available"):
        classifier.classify(audio_buffer())


def test_yamnet_classifier_skips_non_finite_scores(monkeypatch):
    model = FakeYamnetModel([[0.8, math.nan, math.inf], [0.2, math.nan, math.inf]])
    install_fake_runtime(monkeypatch, model=model)

    classifier = TensorFlowHubYamnetClassifier(max_results=3)
    results = classifier.classify(audio_buffer())

    assert [result.as_tuple() for result in results] == [("class_0", 0.5)]
