# Changelog

## 0.1.0

- Initial OpenClaw Sonar plugin release candidate.
- Adds `sonar_listen`, `sonar_recent`, `sonar_status`, `sonar_day`,
  `sonar_start_diary`, and `sonar_stop_diary`.
- Uses a local Python sidecar with ffmpeg recording and TensorFlow Hub YAMNet
  classification.
- Defaults the always-on diary to off for public releases.
