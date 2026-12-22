---
name: test-detect
description: Detect and run a project's lint, typecheck and test commands, reporting only failures
user-invocable: false
---

# Test Detect Skill

## Task

Find the right verification commands for the current project and run them in a fixed order.

## Instructions

1. **Detect**: run `bash ~/.claude/skills/test-detect/script/detect.sh` from the repo root. Commands in the project's `CLAUDE.md` override detected ones.
   - `container: <name> ...` line → run every command inside that container exactly as the line says (`docker exec -u <uid>:<gid> -w <dest> <name> ...`). Never run host `node_modules` binaries for that repo.
   - Lint line saying the script has `--fix` → never run the lint script; run the linter check-only on the changed files.
2. **Run the stages** the prompt names (e.g. `Run stages: typecheck, full test suite`), else all, in this order:
   1. lint
   2. typecheck — `tsc --noEmit --incremental false`; plain `--noEmit` with `incremental` in tsconfig still writes `dist/tsconfig.tsbuildinfo` (TS5033 EACCES in a container)
   3. tests scoped to changed files (prompt's `Changed files`, else `git diff --name-only <base>`)
   4. full test suite
   Run every requested stage even when an earlier one fails; skip test stages only when typecheck has `NEW` errors (say so under `Not run`).
3. **One Bash call per stage**: run, keep the full log in the scratchpad, and print only the exit code and a filtered excerpt in the same call:
   ```bash
   log=<scratchpad>/<repo>-<stage>.log; <cmd> >"$log" 2>&1; echo "EXIT=$?"; grep -nE 'error|Error|FAIL|✕|failed' "$log" | head -40
   ```
   Read more of the log only when the excerpt lacks a file:line.
4. **Always run once**: add run-once flags so nothing hangs (e.g. `CI=true`, `--watchAll=false`, `vitest run`).
5. **Worktree or copy**: test it in the repo's existing dev container with `run-copy.sh`, never in a new container. Take the container name and dest from `detect.sh` run in the live repo.
   ```bash
   bash ~/.claude/skills/test-detect/script/run-copy.sh -c <container> -s <copy> -l <scratchpad> [-d <dest>] [-S all|lint|typecheck|test] [-w N] [-p <tsconfig>] [-f <file>]... [-- <jest args>]
   ```
   Use a 600000 ms Bash timeout. Exit 0 `PASS`, 1 `FAIL`, 2 `SETUP_ERROR`, 3 `ENV_MISSING`, 4 `LOCKED`.
   - On exit 1 or 3, grep the printed log for the excerpt. Exit 3 can hide real failures: a non-zero lint or typecheck, a `FAIL` line or a `LOAD_FAILED` without `missing env` still goes through the Origin check and can make the result `FAIL`.
   - Typecheck uses `tsconfig.build.json` when the copy has it, else `tsconfig.json`; when the memory sheet or project typecheck command names another file, pass it with `-p`.
   - On `LOCKED`, wait and retry once, then report it: copies of one repo run one after another.
   - Lint: pass each changed, still existing `.ts` file with `-f <path relative to the copy>`; eslint runs check-only on exactly those, and without `-f` it prints `lint: not run`. npm workspaces and `file:` dependencies are unsupported.
6. **Worker budget**: every jest run gets `--maxWorkers` (`-w` for `run-copy.sh`), and the sum over concurrent runs is at most cores - 1. One repo gets cores - 1; N repos get `floor((cores - 1) / N)` each, minimum 1.
7. **No duplicate runs**: clean trees with the same `git rev-parse HEAD^{tree}` need one run; report it for both.

## Expected Output

```
Result: PASS | FAIL | ENV_MISSING | SETUP_ERROR | LOCKED
Ran: <command list>
Scope: <unit | mocked | e2e | live API — list each that ran>; Not run: <the rest, with reason>

Failures:
- Command: <command>
  Location: <file:line>
  Origin: NEW | PRE-EXISTING
  Error: <≤20 lines excerpt>
```

`Result: FAIL` if any `NEW` failure exists, else `ENV_MISSING` if any suite could not load on a missing env var; only `PRE-EXISTING` failures → `PASS`, still listed. A run ending in `SETUP_ERROR` or a still-`LOCKED` retry is reported as that result with its message, never `PASS` (`FAIL` still wins).

**Origin**: a failure is `PRE-EXISTING` when its file:line is outside the diff (`git diff -U0 <base> -- <file>` shows no hunk covering it), else `NEW`.
Base: the branch in the prompt, else `origin/develop` if it exists, else `origin/HEAD`.
Never use `git stash` or checkout to compare — the working tree holds uncommitted work.
- A suite that failed to load on a missing env var is `ENV_MISSING`, never `PRE-EXISTING`.
- A baseline run covers only the failing spec files, never the full suite. Its source is `git archive <base>` unpacked in the scratchpad.
- A timeout failure under load is run again alone, once, before it is tagged.

## Gotchas

- `PASS` without e2e or a live API call only proves the mocks agree with the code — say so via `Scope`
- Watch mode (`jest --watch`, bare `vitest`) never exits — always use run-once mode
- Tests needing DB/docker/network that fail on connection: report `ENV_MISSING`, don't start services
- Monorepos: run commands in the package that changed, not the root, unless root scripts exist
- Never install by hand or in the live repo: `run-copy.sh` links the live install when its installed versions match the copy's lockfile, else installs its own
