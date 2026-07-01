from __future__ import annotations

from threading import RLock

from sonar_sidecar.classifier import Classifier, TensorFlowHubYamnetClassifier
from sonar_sidecar.config import SidecarConfig, load_config_from_env
from sonar_sidecar.diary import DiaryController
from sonar_sidecar.events import EventStore
from sonar_sidecar.journal import JsonlEventJournal
from sonar_sidecar.recorder import FfmpegRecorder, Recorder
from sonar_sidecar.server import SonarApp, run_server


def build_app(
    *,
    config: SidecarConfig | None = None,
    recorder: Recorder | None = None,
    classifier: Classifier | None = None,
    enable_background: bool = True,
) -> tuple[SidecarConfig, SonarApp]:
    config = config or load_config_from_env()
    operation_lock = RLock()
    journal = JsonlEventJournal(
        config.log_directory,
        retention_hours=config.event_retention_hours,
        max_events=config.max_events,
    )
    store = EventStore(
        retention_hours=config.event_retention_hours,
        max_events=config.max_events,
        journal=journal,
    )
    recorder = recorder or FfmpegRecorder(
        ffmpeg_path=config.ffmpeg_path,
        input_format=config.ffmpeg_input_format,
        audio_device=config.audio_device,
    )
    classifier = classifier or TensorFlowHubYamnetClassifier()
    diary = DiaryController(
        config,
        recorder,
        classifier,
        store,
        enable_background=enable_background,
        operation_lock=operation_lock,
    )
    app = SonarApp(config, recorder, classifier, store, diary, operation_lock=operation_lock)
    if config.diary_auto_start:
        app.start_diary({})
    return config, app


def main() -> None:
    config, app = build_app()
    run_server(app, config.host, config.port)


if __name__ == "__main__":
    main()
