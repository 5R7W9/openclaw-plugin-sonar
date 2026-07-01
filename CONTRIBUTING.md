# Contributing

## Development

```bash
npm install
npm test
npm run build
npm run plugin:check
PYTHONPATH=sidecar python3 -m pytest sidecar/tests
```

For real microphone classification, create a Python environment and install the
runtime dependencies:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r sidecar/requirements.txt
```

The test suite does not require TensorFlow or microphone access.

## Pull Requests

- Keep changes scoped.
- Update tests when behavior changes.
- Run `npm run plugin:check` after changing plugin metadata, config schema, or
  tool declarations.
- Do not commit `.venv`, `node_modules`, raw audio, JSONL event logs, local
  OpenClaw config, tokens, or machine-specific paths.
- Run `npm pack --dry-run` before release-facing changes.
