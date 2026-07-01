#!/usr/bin/env bash
set -euo pipefail

npm ci
npm test
npm run build
npm run plugin:check

python3 -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip
pip install -r sidecar/requirements.txt

echo "OpenClaw Sonar is built. Set the plugin pythonPath to: $PWD/.venv/bin/python"
echo "Default audio capture uses ffmpegInputFormat=alsa and audioDevice=default."
