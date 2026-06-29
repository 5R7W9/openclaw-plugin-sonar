from __future__ import annotations

from sonar_sidecar import classifier, recorder


def test_runtime_modules_do_not_export_test_fakes():
    assert not hasattr(classifier, "FakeClassifier")
    assert not hasattr(recorder, "FakeRecorder")
