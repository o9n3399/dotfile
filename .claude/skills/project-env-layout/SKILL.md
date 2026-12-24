---
name: project-env-layout
description: Use when a command or skill needs a per-environment credential (clickhouse, portainer, postgres, mongo, web login) — where the file lives, its keys, and how to read it safely.
category: ops
---

# Project env layout

Credentials live in the project, never in the home directory.

## Layout

`<project root>/.env/<env>/<tool>` — KEY=value lines, unquoted values. Dirs mode 700, files mode 600.

- `<env>`: `dev`, `staging`, `demo`, `uat`, `prod`, or a named stack such as `pm4`.
- `<tool>` and its standard keys:
  - `clickhouse`: CH_URL, CH_USER, CH_PASSWORD, CH_DATABASE
  - `portainer`: PORTAINER_URL, PORTAINER_ENDPOINT_ID, PORTAINER_USER, PORTAINER_PASSWORD
  - `postgres`: PGHOST, PGPORT, PGUSER, PGPASSWORD, PGDATABASE
  - `mongo`: MONGO_HOST, MONGO_PORT, MONGO_USER, MONGO_PASSWORD, MONGO_DATABASE
  - `web`: WEB_URL, WEB_USER, WEB_PASSWORD

## Finding the project root

- Nearest ancestor of the cwd that holds a `.env/` DIRECTORY (a `.env` file never counts), stopping before `$HOME` and `/`.
- Or `~/code/<project>/` when the user names a project (`chq.sh -p <project>`).

## Reading a value

- Read one key into a shell variable in the same command, never echo it:
  `U=$(grep -E '^PORTAINER_USER=' "$root/.env/$env/portainer" | cut -d= -f2-)`
- Only these shell forms name a path inside `.env/` without asking; every other form (cat, cp, tar, ln, a bare grep) asks the user first:
  - `grep -E '^KEY=' <file> | cut -d= -f2-`, optionally wrapped in `VAR=$(...)`
  - `set -a; . <file>; set +a` or `. <file>`
- Read, Grep, Write and Edit ask first on anything under `.env/`; an approved file stays open for the session.
- `chq.sh` and `portainer-log-check` already do this; reuse them instead of a new loader.

## Rules

- Never print a value, also not in replies; prefer the recipe over the Read tool on a credential file.
- In Bash other commands naming `.env/` (ls, chmod, mkdir, cat, cp) ask; a directory, variable or glob asks every time.
- Create new envs or tools with `env-init.sh [-p <project>] <env> [tool...]`: it makes the dirs (700) and placeholders (600) with every standard key empty, never overwrites an existing file and prints only created paths.
- To search for references, use the escaped form `rg "\\.env/"`.
- If a project root is a git repo, add `.env/` to its `.gitignore`.
- No fallback to `~/.config/<tool>`. A missing file means: name the expected path and keys, ask the user to fill it.
