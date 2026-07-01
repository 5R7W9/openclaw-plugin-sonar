# OpenClaw Sonar

Sonar 是一个 OpenClaw 原生插件，用本机麦克风维护一份轻量的环境声日记。它不是语音转文字工具，也不保存原始录音；它只保存“什么时候听到了什么环境声、置信度多少、声音大概多响”。

现在的核心设计是：

```text
轻量哨兵常驻
  -> 发现声音变化或到达低频巡检点
  -> 唤醒 YAMNet 短暂分类
  -> 合并同类声音
  -> 写入结构化事件日志
  -> 默认 48 小时后自动清理
```

## 给 Claw 的快速规则

优先调用顺序：

1. 想知道今天/某天整体环境，调用 `sonar_day`。
2. 想看最近一段时间，调用 `sonar_recent`。
3. 想马上确认当前环境，调用 `sonar_listen`。
4. 想检查麦克风、YAMNet、日记状态，调用 `sonar_status`。
5. 需要手动开关全天日记，调用 `sonar_start_diary` 或 `sonar_stop_diary`。

Sonar 关注非文字环境声，例如键盘、敲门、音乐、风扇、车辆、警报、人群声等。它可以检测到 `Speech` 这类声音标签，但不会转写人说了什么。

公开版默认只暴露 `sonar_status`。会读取麦克风或本地日记数据的工具都是 optional，需要用户在 OpenClaw 工具 allowlist 中显式允许。

## 安装

发布到 ClawHub 后：

```bash
openclaw plugins install clawhub:openclaw-plugin-sonar
```

从 npm 安装时：

```bash
openclaw plugins install npm:openclaw-plugin-sonar
```

允许麦克风和日记工具时，在 OpenClaw 配置里显式 allow 需要的工具：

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

本地打包验证：

```bash
npm install
npm run build
npm run plugin:check
npm pack --dry-run
openclaw plugins validate --entry ./dist/index.js
```

真实分类需要 Python 运行时和 `ffmpeg`：

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r sidecar/requirements.txt
```

如果 OpenClaw 默认 `python3` 没装 TensorFlow，请把插件配置里的 `pythonPath`
指向这个虚拟环境里的 Python。

第一次真实分类会通过 TensorFlow Hub 下载 YAMNet 模型：

```text
https://tfhub.dev/google/yamnet/1
```

下载的是模型文件，不会上传本机音频。离线环境应提前准备 TensorFlow Hub 缓存，或设置 `TFHUB_CACHE_DIR` 指向预热过的缓存目录。

## 工具

### `sonar_day`

查询一天的环境声时间线。默认查今天 UTC 日期，也可以传入 `YYYY-MM-DD`。

```json
{
  "date": "2026-06-28",
  "summary": true
}
```

### `sonar_recent`

查询最近几分钟或指定时间范围内的结构化声音事件。

```json
{
  "minutes": 60,
  "summary": true
}
```

### `sonar_listen`

立即录制一个短片段并分类。适合手动确认当前环境或调试麦克风。

```json
{
  "durationSeconds": 3,
  "minConfidence": 0.25
}
```

### `sonar_status`

检查 sidecar、YAMNet、麦克风、ffmpeg、日记和依赖状态。
这个工具不会为了诊断自动启动 sidecar；如果状态是 `not_ready`，需要先显式允许并调用会使用 sidecar 的工具。

```json
{}
```

### `sonar_start_diary`

启动轻量全天环境声日记。公开版默认不会自动开启常驻日记，需要显式调用这个工具。

```json
{
  "minConfidence": 0.25
}
```

### `sonar_stop_diary`

停止环境声日记。

```json
{}
```

## 隐私边界

Sonar 不保存原始音频文件。音频只在当前哨兵探测或 YAMNet 分类窗口内保存在内存中；落盘的是 JSONL 结构化事件。

结构化事件仍然可能暴露个人环境信息，例如是否有人在、是否出现讲话声、车辆、门铃、警报、音乐或长期安静时段。公开版默认 `diaryAutoStart` 为 `false`，不会在 sidecar 启动时自动开启常驻日记；需要用户显式调用 `sonar_start_diary` 或自行配置开启。

默认日志目录是：

```text
~/.openclaw/sonar/events
```

默认只保留最近 48 小时，旧日志自动清理。

更多隐私说明见 [docs/privacy.md](docs/privacy.md)。

## 运行依赖

开发和测试 TypeScript：

```bash
npm install
npm test
npm run build
```

测试 Python sidecar：

```bash
npm run test:py
```

真实麦克风 + YAMNet 推理：

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r sidecar/requirements.txt
```

系统还需要 `ffmpeg`。

默认音频输入是 Linux ALSA：

```json5
{
  ffmpegInputFormat: "alsa",
  audioDevice: "default"
}
```

其他平台需要显式配置 ffmpeg 输入格式和设备名：

```json5
// macOS，查看设备: ffmpeg -f avfoundation -list_devices true -i ""
{
  ffmpegInputFormat: "avfoundation",
  audioDevice: ":0"
}

// PulseAudio / PipeWire pulse 兼容层
{
  ffmpegInputFormat: "pulse",
  audioDevice: "default"
}

// Windows DirectShow，设备名以本机 ffmpeg -list_devices 输出为准
{
  ffmpegInputFormat: "dshow",
  audioDevice: "audio=Microphone"
}
```

## 本地手动测试

启动 sidecar：

```bash
source .venv/bin/activate
PYTHONPATH=sidecar python -m sonar_sidecar
```

另开一个终端检查状态：

```bash
curl -s http://127.0.0.1:8765/health | python3 -m json.tool
```

立即听一下：

```bash
curl -s -X POST http://127.0.0.1:8765/listen \
  -H 'content-type: application/json' \
  -d '{"durationSeconds":3,"minConfidence":0.25}' \
  | python3 -m json.tool
```

查询今天的日记：

```bash
curl -s 'http://127.0.0.1:8765/day?summary=true' \
  | python3 -m json.tool
```

手动开关日记：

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

## 配置项

常用配置：

- `eventRetentionHours`: 事件日志保留小时数，默认 48。
- `logDirectory`: 事件日志目录，默认 `~/.openclaw/sonar/events`。
- `diaryAutoStart`: sidecar 启动时是否自动开启日记，默认 `false`。
- `diaryProbeSeconds`: 哨兵每次轻量探测时长，默认 1 秒。
- `diaryClassificationSeconds`: YAMNet 被唤醒后的分类窗口，默认 5 秒。
- `diaryIdleSleepSeconds`: 两次哨兵探测之间的休眠，默认 2 秒。
- `diaryActivityThresholdDb`: 触发分类的响度增量阈值，默认 8dB。
- `diaryBackgroundCheckSeconds`: 低频背景巡检间隔，默认 600 秒。
- `minConfidence`: 默认最低置信度，默认 `0.25`。
- `ignoredCategories`: 默认忽略 `Silence`、`White noise`、`Noise`。
- `ffmpegPath`: 自定义 ffmpeg 路径。
- `ffmpegInputFormat`: ffmpeg 输入格式，默认 `alsa`。
- `audioDevice`: 自定义麦克风设备。

## 设计备注

Sonar 现在的核心不是“监听窗口”，而是“低功耗环境声日记”。它平时只做轻量声音哨兵，有值得记录的动静才唤醒 YAMNet。这样 Claw 晚上可以直接问“今天一整天大概有什么环境声”，而 Sonar 能交出一份结构化时间线。
