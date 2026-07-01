# Changelog

## 0.1.2

- Rewrites public Git metadata to use the GitHub noreply address.
- Publishes a replacement ClawHub version after the privacy cleanup.
- Documents the Python 3.12 runtime requirement.
- Removes npm install metadata until the package is published on npm.

## 0.1.1

- Aligns ClawHub minimum host and plugin API metadata with the OpenClaw
  version used for the release build.

## 0.1.0

- Initial OpenClaw Sonar plugin release candidate.
- Adds `sonar_listen`, `sonar_recent`, `sonar_status`, `sonar_day`,
  `sonar_start_diary`, and `sonar_stop_diary`.
- Uses a local Python sidecar with ffmpeg recording and TensorFlow Hub YAMNet
  classification.
- Defaults the always-on diary to off for public releases.
- Keeps microphone and diary data tools optional by default; `sonar_status`
  remains available for diagnostics.
- Serializes sidecar capture/classification work and JSONL journal access.
- Adds explicit `ffmpegInputFormat` configuration for non-ALSA platforms.
