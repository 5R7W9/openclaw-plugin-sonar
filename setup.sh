#!/usr/bin/env bash
set -euo pipefail

npm install
npm test
npm run build

python3 -m venv .venv
. .venv/bin/activate
pip install -r sidecar/requirements.txt

echo "OpenClaw Sonar is built. Set the plugin pythonPath to: $PWD/.venv/bin/python"
