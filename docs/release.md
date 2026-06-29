# Release Checklist

1. Run tests and build.

   ```bash
   npm test
   npm run build
   PYTHONPATH=sidecar python3 -m pytest sidecar/tests
   ```

2. Validate the OpenClaw package.

   ```bash
   openclaw plugins validate --entry ./dist/index.js
   npm pack --dry-run
   ```

3. Scan the repository.

   ```bash
   rg -n -i "(api[_-]?key|secret|token|password|private[_-]?key|BEGIN .*PRIVATE|ghp_|github_pat|sk-)" .
   find . -name '.env*' -o -name '*.pem' -o -name '*.key' -o -name '*.jsonl' -o -name '*.wav'
   ```

4. Preview ClawHub publish without uploading.

   ```bash
   clawhub package publish . --family code-plugin --name openclaw-plugin-sonar --dry-run
   ```

5. Publish only after manually reviewing the tarball and ClawHub dry-run output.
