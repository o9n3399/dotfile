---
name: dev-pipeline-stops
description: Use when running a /dev* command (dev, dev-fix, dev-refactor, dev-redmine, dev-implement, dev-plan, dev-explore, dev-review, dev-test, dev-ui-verify) and deciding whether to stop and ask the user or go on, or which flags apply.
---

# Dev pipeline stops

A `/dev*` run goes end to end. It stops only at the points below, and every stop is an AskUserQuestion popup. Never end a turn with a prose question or a "next step: `/dev-x`" suggestion — run the next step of the flow instead.

**Channel sessions**: when the turn came in through a `<channel>` tag (Discord, Telegram), never call AskUserQuestion — the channel guard rejects it and nobody sees the popup. Ask the same stop with the channel's `reply` tool instead: the question, numbered options with the Recommended one first, then end the turn and take the user's next channel message as the answer (a number or free text). Once any `<channel>` message has reached the session, every later stop uses `reply`, even a turn typed in the terminal. Keep one question open at a time: never send a second numbered question while one is unanswered; merge them into one. A bare number while two questions are open is ambiguous: ask again, never apply it to both. A push, promote or Redmine/sheet status change needs an option that names it explicitly; silence or "not told to hold" never counts as yes. Wording `AskUserQuestion` in a command step means this reply in a channel session.

## Stop points

1. Plan approval — only under `--ask` and in `/dev-plan`; at most once per plan. After `Revise`, ask again only if the plan's Steps or Risks changed.
2. Blocking Open Questions from the planner or explorer (auto-answered with the recommended candidate unless `--no-auto`).
3. Ship — only under `--ask`.
4. Branch Check: stashing or checking out a repo to its base failed. A repo off its base is switched automatically: stashed if dirty (an untracked `.dev-plan/` is never stashed), a clean scratchpad or `/tmp` worktree holding the base removed, checked out, dev container restarted.
5. Migration, DB delete or write, a write on synced live data, a real secret in the diff.
6. A loop ran out of iterations with CRITICAL/HIGH findings that change behavior, `NEW` test failures, or UI `FAIL`.
7. `ENV_MISSING` / `NO_TESTS_DETECTED` / `SETUP_ERROR` / `LOCKED` from test-runner.
8. A promotion cherry-pick conflict the Promote conflict rule cannot resolve.

Not stop points — list them in the summary and go on: format- or doc-only findings left after the loop, LOW findings, `PRE-EXISTING` failures, ui-verifier `ENV_MISSING`, the next step of the flow.

## Flags (same meaning in every command)

- **default = `--yes`**: skip plan approval (still show the plan summary) and ship as `Commit only`. Passing `--yes` changes nothing. `/dev-plan` and `/dev-explore` are excluded — they always end with a popup.
- **`--ask`**: ask plan approval and Ship.
- **default auto-answer**: pick the recommended answer to Open Questions and record them under `## Assumptions`. Passing `--auto` changes nothing.
- **`--no-auto`**: ask Open Questions as popups instead.
- **`--plan-only`** (`/dev-redmine`): read the issues and write or update their plans, then stop before any code, git or Redmine change. The ship flags have no effect with it.
- **`--push`**: ship as `Commit + push + promote staging` (service repos; web: `Commit + push <base>`). In `/dev-redmine` it means push + resolve. Never inferred from anything but the user's own message.
- **`--base <branch>`**: the branch every repo works and commits on, instead of `develop`/`staging`; the Branch Check checks it out. Never inferred from anything but the user's own message.
- **`--to <branch,...>`**: extra promotion branches (`staging|demo|uat`) after the staging pick, service and web repos (web picks its pushed `staging` sha; a repo without `origin/<branch>` skips it). Needs `--push` or a push answer. Never inferred from anything but the user's own message.

## Standard options

| Stop | Options |
|---|---|
| Plan approval | `Approve` / `Revise` / `Cancel` |
| Ship (`/dev`, `/dev-fix`) | `Commit only` / `Commit + push <base>` / `Commit + push + promote staging` / `Stop (leave uncommitted)` |
| Ship (`/dev-redmine`) | `Push + resolve` / `Push only` / `Stop here (commit stays local)` |
| Loop out of iterations | `Keep fixing` / `Accept and continue` / `Stop` |
| Branch Check failed | `I switched it, re-check` / `Continue on <current>` / `Cancel` |
| Promote conflict (`/dev-redmine`, `/dev-sheet`), with the develop commits the target lacks | `Pick the chain` / `I merge it myself, go on` / `Push develop only` / `Stop` |
| Standalone check failed (`/dev-review`, `/dev-test`, `/dev-ui-verify`) | `Send to coder + re-run` / `Stop` |
