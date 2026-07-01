# OpenClaw Sonar

## Commands

```bash
npm test
npm run build
npm run plugin:check
PYTHONPATH=sidecar python3 -m pytest sidecar/tests
openclaw plugins validate --entry ./dist/index.js
npm pack --dry-run
```

## Architecture

- `src/` registers the OpenClaw tool plugin and manages the sidecar process.
- `sidecar/sonar_sidecar/` runs the local HTTP server, recorder, classifier,
  diary, event store, and JSONL journal.
- `dist/` is the published JavaScript entrypoint loaded by OpenClaw.

## Release Safety

Do not publish or push from automation unless explicitly asked. Before release,
scan for secrets and local artifacts, then run the full command set above.
