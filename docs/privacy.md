# Privacy Notes

OpenClaw Sonar is designed to classify local ambient sound without keeping raw
recordings. The default journal stores structured events only:

- timestamp
- sound label
- confidence
- loudness
- duration

These events are less sensitive than audio, but they are still personal data in
many environments. They can reveal whether someone is present, whether speech
occurred, whether vehicles or alarms were nearby, and when the environment was
quiet or active.

Public defaults are conservative:

- only `sonar_status` is exposed by default; microphone and diary data tools are
  optional and require explicit tool allowlisting
- `diaryAutoStart` defaults to `false`
- event retention defaults to 48 hours
- the sidecar binds to loopback by default
- non-loopback autostart is refused by the Node manager

Users who want an always-on diary should explicitly call `sonar_start_diary` or
set `diaryAutoStart: true` after reviewing the local privacy tradeoff.

The first real classification may download the YAMNet model from TensorFlow Hub.
That download retrieves model files only; local audio is not uploaded by Sonar.
