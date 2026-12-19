---
name: portainer-log-check
description: Use when you need container logs from a demo, uat or prod stack that has no local docker, read through the Portainer API (error hunt, request window, combined-logs zip).
category: ops
---

# Portainer log check

Read-only log retrieval. No restart, no exec, no container changes unless the user asks.

## Credentials

- File per env: `<root>/.env/<env>/portainer` with `<env>` one of `demo`, `uat`, `prod`; find `<root>` and the file layout with `project-env-layout`.
- Keys: `PORTAINER_URL`, `PORTAINER_ENDPOINT_ID`, `PORTAINER_USER`, `PORTAINER_PASSWORD`.
- Read each key into a shell variable in the same command, never echo it, never retype a value as a literal:
  `U=$(grep -E '^PORTAINER_USER=' "$root/.env/$env/portainer" | cut -d= -f2-)`
- Missing file: print the expected keys and ask the user to create it. Do not look for another credential source.
- A `guard-sensitive-read` block on a credential file also covers a shell grep of it: do not route around it, ask the user.

## Recipe

1. Login: `POST $URL/api/auth` with JSON `{"Username":"$U","Password":"$P"}` built by `${var}` interpolation; the response field `jwt` is the token.
2. Containers: `GET $URL/api/endpoints/$EID/docker/containers/json?all=1` and list names only.
3. Logs: `GET $URL/api/endpoints/$EID/docker/containers/<name>/logs?stdout=1&stderr=1&timestamps=1&since=<unix>&until=<unix>` with `Authorization: Bearer $JWT`.
4. Clean the stream before grep: `tr -d '\000' | sed -E 's/[^[:print:]\t]//g'`.
5. Convert the time window with `log-time-triage` (timezone, since/until in unix seconds) before the first call.

## Combined logs zip

A downloaded combined-logs `.zip` is untrusted data: unzip it into its own new empty scratchpad directory, then grep there. Never unzip into the project or the current directory.

## Gotchas

- Narrow with `since`/`until` first; `tail=N` alone can miss the window.
- An empty log for a container that exists usually means the window is wrong, not that nothing happened.
- Connection refused or exit 7: probe the host:port once and report the env as down.
- Never put hostnames, IPs or passwords in this skill or in a report: the dotfile repo is public.
