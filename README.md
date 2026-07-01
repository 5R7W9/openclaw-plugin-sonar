# OpenClaw Sonar

OpenClaw Sonar is an OpenClaw native plugin that uses a local microphone to keep a lightweight ambient sound diary. It is not a speech-to-text tool and it does not persist raw audio. It stores structured events such as the time, sound label, confidence, and approximate loudness.

The core loop is:

```text
lightweight sentinel stays active
  -> notices sound changes or reaches a low-frequency background check
  -> wakes YAMNet for a short classification window
  -> merges adjacent events with the same label
  -> writes structured JSONL event logs
  -> prunes old events after 48 hours by default
```

## Quick Tool Rules

Recommended tool order:

1. Use `sonar_day` for a full-day timeline.
2. Use `sonar_recent` for recent events or a specific time window.
3. Use `sonar_listen` to classify the current room immediately.
4. Use `sonar_status` to check microphone, ffmpeg, YAMNet, sidecar, and diary status.
5. Use `sonar_start_diary` or `sonar_stop_diary` to manually control the diary.

Sonar focuses on non-text ambient sounds such as keyboards, knocks, music, fans, vehicles, alarms, and crowd noise. YAMNet can emit labels such as `Speech`, but Sonar does not transcribe spoken words.

The public default only exposes `sonar_status`. Tools that read microphone input or stored diary events are optional and must be explicitly allowlisted by the local operator.

## Install

After the package is published to ClawHub:

```bash
openclaw plugins install clawhub:openclaw-plugin-sonar
```

From npm:

```bash
openclaw plugins install npm:openclaw-plugin-sonar
```

To allow microphone and diary tools, explicitly allow the tools you want in your OpenClaw config:

```json5
{
  tools: {
    allow: [
      "sonar_listen",
      "sonar_recent",
      "sonar_day",
      "sonar_start_diary",
      "sonar_stop_diary"
    ]
  }
}
```

Local package validation:

```bash
npm install
npm run build
npm run plugin:check
npm pack --dry-run
openclaw plugins validate --entry ./dist/index.js
```

Real classification requires Python and `ffmpeg`:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r sidecar/requirements.txt
```

If OpenClaw's default `python3` does not have TensorFlow installed, set the plugin `pythonPath` config to the Python inside this virtual environment.

The first real classification may download the YAMNet model from TensorFlow Hub:

```text
https://tfhub.dev/google/yamnet/1
```

That download retrieves model files only. Sonar does not upload local audio. Offline environments should prepare the TensorFlow Hub cache ahead of time or set `TFHUB_CACHE_DIR` to a prewarmed cache directory.

## Tools

### `sonar_day`

Query a full UTC day of structured ambient sound events. Defaults to today's UTC date, or accepts `YYYY-MM-DD`.

```json
{
  "date": "2026-06-28",
  "summary": true
}
```

### `sonar_recent`

Query recent structured sound events by relative minutes or an explicit time range.

```json
{
  "minutes": 60,
  "summary": true
}
```

### `sonar_listen`

Record and classify a short local microphone sample. This is useful for manual checks and microphone debugging.

```json
{
  "durationSeconds": 3,
  "minConfidence": 0.25
}
```

### `sonar_status`

Check sidecar, YAMNet, microphone, ffmpeg, diary, and dependency status.

This tool does not start the sidecar just to diagnose it. If the status is `not_ready`, explicitly allow and call a sidecar-backed tool first.

```json
{}
```

### `sonar_start_diary`

Start the lightweight ambient sound diary. The public default does not auto-start the diary; this tool must be called explicitly unless the local operator enables `diaryAutoStart`.

```json
{
  "minConfidence": 0.25
}
```

### `sonar_stop_diary`

Stop the ambient sound diary.

```json
{}
```

## Privacy Boundary

Sonar does not persist raw audio. Audio lives in memory only for the current sentinel probe or YAMNet classification window. The persisted data is structured JSONL event data.

Structured events can still reveal private context, including presence patterns, speech-like activity, vehicles, doorbells, alarms, music, or long quiet periods. The public default keeps `diaryAutoStart` set to `false`; users must explicitly call `sonar_start_diary` or opt into auto-start.

Default event directory:

```text
~/.openclaw/sonar/events
```

Events are retained for 48 hours by default and pruned automatically.

See [docs/privacy.md](docs/privacy.md) for more detail.

## Runtime Requirements

TypeScript development and tests:

```bash
npm install
npm test
npm run build
```

Python sidecar tests:

```bash
npm run test:py
```

Real microphone capture and YAMNet inference:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r sidecar/requirements.txt
```

The host also needs `ffmpeg`.

Default audio capture uses Linux ALSA:

```json5
{
  ffmpegInputFormat: "alsa",
  audioDevice: "default"
}
```

Other platforms should explicitly configure the ffmpeg input format and device:

```json5
// macOS. List devices with: ffmpeg -f avfoundation -list_devices true -i ""
{
  ffmpegInputFormat: "avfoundation",
  audioDevice: ":0"
}

// PulseAudio or the PipeWire pulse compatibility layer.
{
  ffmpegInputFormat: "pulse",
  audioDevice: "default"
}

// Windows DirectShow. Use the device name shown by local ffmpeg device listing.
{
  ffmpegInputFormat: "dshow",
  audioDevice: "audio=Microphone"
}
```

## Manual Sidecar Testing

Start the sidecar:

```bash
source .venv/bin/activate
PYTHONPATH=sidecar python -m sonar_sidecar
```

Check status from another terminal:

```bash
curl -s http://127.0.0.1:8765/health | python3 -m json.tool
```

Listen once:

```bash
curl -s -X POST http://127.0.0.1:8765/listen \
  -H 'content-type: application/json' \
  -d '{"durationSeconds":3,"minConfidence":0.25}' \
  | python3 -m json.tool
```

Query today's diary:

```bash
curl -s 'http://127.0.0.1:8765/day?summary=true' \
  | python3 -m json.tool
```

Manually start and stop the diary:

```bash
curl -s -X POST http://127.0.0.1:8765/diary/start \
  -H 'content-type: application/json' \
  -d '{"minConfidence":0.25}' \
  | python3 -m json.tool

curl -s -X POST http://127.0.0.1:8765/diary/stop \
  -H 'content-type: application/json' \
  -d '{}' \
  | python3 -m json.tool
```

## Configuration

Common options:

- `eventRetentionHours`: event retention window in hours. Default: `48`.
- `logDirectory`: event log directory. Default: `~/.openclaw/sonar/events`.
- `diaryAutoStart`: whether the sidecar starts the diary automatically. Default: `false`.
- `diaryProbeSeconds`: lightweight sentinel probe duration. Default: `1`.
- `diaryClassificationSeconds`: YAMNet classification window after a trigger. Default: `5`.
- `diaryIdleSleepSeconds`: sleep between sentinel probes. Default: `2`.
- `diaryActivityThresholdDb`: loudness increase needed to trigger classification. Default: `8`.
- `diaryBackgroundCheckSeconds`: low-frequency background check interval. Default: `600`.
- `minConfidence`: default confidence threshold. Default: `0.25`.
- `ignoredCategories`: labels ignored by default: `Silence`, `White noise`, and `Noise`.
- `ffmpegPath`: custom ffmpeg executable path.
- `ffmpegInputFormat`: ffmpeg input format. Default: `alsa`.
- `audioDevice`: custom microphone device.

## Design Notes

Sonar is centered on a low-power ambient sound diary, not a permanent classification window. It normally runs a lightweight sentinel and only wakes YAMNet when there is something worth recording. This lets OpenClaw answer questions such as "what did the room sound like today?" with a structured timeline instead of raw recordings.
