# Security Policy

## Supported Versions

Security fixes are accepted for the latest released version.

## Reporting a Vulnerability

Please report vulnerabilities through GitHub Security Advisories when the
repository is public. If advisories are not enabled yet, open a private contact
channel with the maintainer before publishing exploit details.

Do not include private audio, local event logs, OpenClaw config files, API keys,
tokens, or personal chat transcripts in public issues.

## Privacy Boundary

OpenClaw Sonar is a local microphone tool. It does not intentionally persist raw
audio, but it does persist structured sound events such as labels, confidence,
timestamps, and loudness. Those events can still reveal presence patterns,
background activity, or sensitive household/workplace context.

Only `sonar_status` is exposed by default. Tools that read the microphone or
stored diary events are optional and should be explicitly allowlisted by the
local operator.

The sidecar listens only on loopback by default and uses a per-process token
when launched by the plugin. Keep `gatewayUrl` on `127.0.0.1` or `localhost`
unless you have reviewed the network exposure.
