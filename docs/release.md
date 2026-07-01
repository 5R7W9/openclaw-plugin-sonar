# Release Checklist

1. Run tests and build.

   ```bash
   npm test
   npm run build
   npm run plugin:check
   PYTHONPATH=sidecar python3 -m pytest sidecar/tests
   ```

2. Validate the OpenClaw package.

   ```bash
   openclaw plugins validate --entry ./dist/index.js
   npm pack --dry-run
   ```

3. Scan dependencies and repository artifacts.

   ```bash
   npm run audit:prod
   python3 -m pip install pip-audit
   python3 -m pip_audit -r sidecar/requirements.txt

   rg -n -i "(api[_-]?key|secret|token|password|private[_-]?key|BEGIN .*PRIVATE|ghp_|github_pat|sk-)" \
     -g '!node_modules/**' -g '!.venv/**' -g '!dist/**' -g '!package-lock.json' .
   find . \
     \( -path './.git' -o -path './node_modules' -o -path './.venv' -o -path './dist' -o -path './.pytest_cache' \) -prune \
     -o \( -name '.env*' -o -name '*.pem' -o -name '*.key' -o -name '*.jsonl' -o -name '*.wav' -o -name '*.mp3' -o -name '*.flac' -o -name '*.tgz' \) -print
   ```

4. Preview ClawHub publish without uploading.

   ```bash
   clawhub package publish . \
     --family code-plugin \
     --name openclaw-plugin-sonar \
     --source-repo nx7210/openclaw-plugin-sonar \
     --source-commit "$(git rev-parse HEAD)" \
     --dry-run
   ```

5. Publish only after manually reviewing the tarball and ClawHub dry-run output.
