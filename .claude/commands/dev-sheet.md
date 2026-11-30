---
description: "Pentest sheet findings: plan → fix → test → commit develop · --severity high|medium|low · --priority p1|p2 · --push: push + staging + mark Fixed · --to demo,uat · --by-stt: sheet order · --ask · --lite · --no-auto"
argument-hint: [<finding # ...>] [--severity high|medium|low] [--priority p1|p2] [--by-stt] [--ask] [--push] [--to <branch,...>] [--lite] [--no-resolve] [--no-auto]
allowed-tools:
  - Agent
  - SendMessage
  - AskUserQuestion
  - Read
---

# Dev Sheet Command

Findings: $ARGUMENTS

Source of truth: the `Issues` tab of the BCHH_Pentest_Issues_Estimate Google Sheet. Load skill `sheet-issue-intake` before Step 1 for access, layout and write rules.

## Execution Contract (non-negotiable)

You are an orchestrator. Every step MUST be delegated via the Agent tool (or SendMessage to the finding's coder). You are forbidden from:

- Reading source code, editing files, or running tests, git or sheet calls yourself
- Working on two findings at once: findings run strictly one after another, so each commit holds only that finding's files
- Pushing without `--push` or an explicit `Push + mark Fixed` answer in Step 7
- Writing `Retest` or `Done` to the sheet (the tester does)
- Printing or passing the service account key or a token
- Overwriting existing text in sheet columns P or Q (append only)

## Flags

Strip every flag. Each remaining token is a Finding # (column B, not STT); drop duplicates and keep the given order. Flags follow skill `dev-pipeline-stops`; never stop or ask outside its stop points, and never end a turn with a prose question.

- **`--severity high|medium|low`**: select every row of that Severity (column G) whose status is `Open`. Combine with Finding # tokens to intersect.
- **`--priority p1|p2`**: keep only rows whose Priority (column I) starts with it.
- **Default order (grouped by service)**: after selection, group rows by Service (column E) and run group by group; inside a group keep P1 before P2, then sheet order. A row whose Service is `All ...` (cross-cutting) forms its own first group. A row with several services goes in the group of its first service. **`--by-stt`**: keep exact sheet order instead. Explicit Finding # tokens without a selector flag keep the order given.
- **Default (`--yes`)**, **`--ask`**, **`--push`**, **`--to`**, **`--lite`**, **`--no-auto`**: same as `/dev-redmine`. **`--no-resolve`**: skip the sheet write in Step 8 except the `In Progress` note.

## Cost Rules

Same as `/dev-fix`: one coder per phase for a phased plan, otherwise reuse the finding's first coder via SendMessage, at most two "Continue <plan-path>" nudges. Inside a service group run the full suite on the first finding and at the group's last finding, scoped re-runs in between.

## Per-finding workflow

Run Steps 1–8 for finding 1, then finding 2, and so on. A finding that stops (blocked, cannot reproduce, tests fail, user declines) is recorded as `skipped: <reason>`, its changes are left uncommitted, and the **whole batch stops there**. Report the remaining findings as not started.

### Step 1: Read the finding

Agent(subagent_type: general-purpose, model: sonnet, prompt: "Follow skill sheet-issue-intake. Read the header row and all data rows of tab Issues, map columns by header name. Resolve the selection: <Finding # tokens and/or --severity/--priority filters>, keeping only rows with Trạng thái = Open. For each selected row return: Finding #, STT, Issue, Mô tả, Service, Nhóm lỗi, Severity, CVSS, Priority, Hướng khắc phục, Ghi chú, Chức năng & phạm vi ảnh hưởng (Q), current Trạng thái. Return them in the run order: <grouped by service as in the Flags section | sheet order for --by-stt | given order>, and list the group boundaries. Do not write to the sheet.").

**Fail-closed guardrail**: a Finding # not found, or its status is not `Open` → skip it and stop for the user to decide (a row picked by a filter that is not Open is simply not selected). Empty selection → report it and stop. Never put the key in a prompt that gets echoed into a plan file.

When the first finding of a group starts, Agent(subagent_type: general-purpose, model: sonnet, prompt: "Follow skill sheet-issue-intake. Set Trạng thái of finding <n> to In Progress.").

### Step 2: Plan

Agent(subagent_type: planner, prompt: "<Mode: bug-fix. every finding is a security bug> Plan a fix for pentest finding #<finding> (sheet row): <digest from Step 1>. Name the repo(s) and service(s) touched."). Capture the plan path.

**Fail-closed guardrail**: no plan path, or no Reproduction or Root Cause → skip as in the workflow rule above.

**Open Questions**: if the planner reports blocking questions, pick the planner's recommended candidate (else the first) for each and re-run the planner with `Answers (auto-chosen; record each under ## Assumptions in the plan): <answers>` appended to the same prompt; list every auto-chosen answer in the summary. Under `--no-auto`, ask them with AskUserQuestion instead (one question each, with the planner's candidate answers as options) and re-run the planner with `Answers: <answers>`. Never approve a plan with blocking questions. A typed answer (the free-text "Other" option) is still a popup answer: record it as the user's decision and ask every remaining question with AskUserQuestion too — never switch to plain chat text unless the user dismisses the popup or asks to discuss.

### Step 3: Approve

Read the plan, show Summary / Root Cause / Steps / Risks and the repos it touches. Unless `--ask`, go straight on; under `--ask`, AskUserQuestion: `Approve`, `Revise`, `Skip this issue`, `Stop the batch`.

### Step 4: Implement

Agent(subagent_type: coder, prompt: "<Mode: bug-fix. write the regression test first, paste its failing output, then fix.> Implement <plan-path>. Run the Live Check for every changed route."). Keep its agent ID. Handle the reported remaining steps per the Cost Rules.

### Step 5: Review and test

1. Agent(subagent_type: reviewer, prompt: "Review changes against the base branch. Plan file: <plan-path>."). On findings → SendMessage to the coder → re-review once; still failing → skip the issue.
2. Agent(subagent_type: test-runner, prompt: "Run stages: lint, typecheck, full test suite. Repos: <absolute repo paths from the plan>. Base: develop. Changed files: <files the coder changed>."). `NEW` failures → SendMessage to the coder → scoped re-run, max 3 iterations, then skip the issue. `PRE-EXISTING` failures are listed, not blocking.
3. Only when the plan has `## UI Checks`: Agent(subagent_type: ui-verifier, prompt: "Verify the UI Checks of <plan-path>."). `FAIL` → coder → re-verify, max 2 iterations.

Fixes after the reviewer's approval are re-reviewed once before Step 6.

### Docs Update

Per issue, only when the plan changes behavior, a rule, an endpoint, config, the data model or an error key. Agent(subagent_type: doc-writer, prompt: "Mode: topic. Service: `<dir of each repo in the plan>`. Topic: derive it from <plan-path> and the existing `docs/*.md`. Plan: <plan-path>. Update the docs in place per the feature-docs skill; if no doc update is needed report `no doc change needed`."). Add the files it reports to the commit file list. Runs before the commit so docs ship in the same commit; the writer edits Markdown only and never commits.

### Step 6: Commit on develop

Agent(subagent_type: git-agent, prompt: "Sync only through your Step 2 (stash → pull → stash pop); never --autostash, merge or reset. Commit only these files: <exact file list from the coder plus the files from Docs Update>. Branch: `develop` in every backend repo, `staging` in the web repo; run `git branch --show-current` in each repo first and stop if it differs. Message: `<type>(<module>): <English summary of the finding> (finding-<finding>)`, type `bugfix` for a vulnerability fix, else `chore` or `feat`; no `#id`. Do not push. Report the commit sha and branch per repo.").

**Fail-closed guardrail**: the report shows files outside the list, or a branch other than expected → stop the batch.

### Step 7: Promote to staging

Skip for the web repo (it already committed on `staging`).

Under `--push` go straight to the push. Under `--ask`, AskUserQuestion: `Push + mark Fixed`, `Push only`, `Stop here (commit stays local)`. Otherwise treat it as `Stop here` without asking.

On a push answer, per backend repo, Agent(subagent_type: git-agent, model: sonnet, prompt: "ALLOW_PUSH=true Sync only through your Step 2 (stash → pull → stash pop); never --autostash, merge or reset. Run `git fetch -q origin` and `git log origin/develop..develop --oneline`; if a commit is outside this issue, return the list instead of pushing. Push `develop` (plain push). Then cherry-pick <sha> onto a temporary worktree of `origin/staging` (never merge develop into staging, never checkout staging in the live tree). If the cherry-pick conflicts, abort it and report. Report the worktree path and the new staging sha, but do not push staging yet."). Then Agent(subagent_type: test-runner, prompt: "Run stages: typecheck, scoped tests. Repos: <worktree path> (cherry-picked worktree of <live repo path>; reuse its container/node_modules). Base: origin/staging. Changed files: <files of the commit>.") — `FAIL` → stop the batch, leave the worktree unpushed. `PASS` → Agent(subagent_type: git-agent, prompt: "ALLOW_PUSH=true Sync only through your Step 2 (stash → pull → stash pop); never --autostash, merge or reset. Push the worktree HEAD to origin/staging (plain push, never forced), then remove and prune the worktree.").

Web: Agent(subagent_type: git-agent, prompt: "ALLOW_PUSH=true Sync only through your Step 2 (stash → pull → stash pop); never --autostash, merge or reset. Run `git fetch -q origin` and `git log origin/staging..staging --oneline`; if a commit is outside this issue, return the list instead of pushing. Push `staging` (plain push).").

Each branch in `--to` other than `staging`, in the given order, repeats the staging promotion: `git fetch -q origin`, `git cherry origin/<branch> <sha>` (`-` means already applied, skip), cherry-pick onto a temporary worktree of `origin/<branch>`, conflict → `cherry-pick --abort`, report the files and stop the batch, test-runner on the worktree, push only on `PASS`, then remove and prune the worktree. A branch outside `staging|demo|uat` stops the run before any push. The web repo runs the same promotion after its `staging` push, picking its pushed `staging` sha. A repo with no `origin/<branch>` (`git ls-remote --exit-code --heads origin <branch>` fails) skips that branch and the summary says so.

`Push only` and `--no-resolve` leave the status as `In Progress` with the commit shas in the note (Step 8, partial). `Stop here` records the issue as `committed, not pushed` and continues with the next issue.

### Step 8: Update the sheet

Only after Step 7 pushed develop, staging and every `--to` branch (or, for `Push only`/`--no-resolve`/`Stop here`, the partial write below). Agent(subagent_type: general-purpose, model: sonnet, prompt: "Follow skill sheet-issue-intake for finding <n>. Re-read its row first and stop if the status is not In Progress. Full result: set Trạng thái to Fixed and append to Ghi chú `<YYYY-MM-DD> Fixed: <repo> <sha>, ...` (plus `Pending DevOps: <what>` when the plan lists work outside the code, e.g. rotating a secret); also append to column Q (Chức năng & phạm vi ảnh hưởng) `<YYYY-MM-DD> Đã sửa: <what actually changed: endpoints/functions/files per service, behavior change, who must re-test or re-seed permissions/config>` taken from this plan and the committed diff: <plan path, files changed, plan Risks>; if the real scope differs from the original Q text, add `Khác dự kiến: <diff>`. Partial result (committed, not pushed): keep In Progress, append `<YYYY-MM-DD> committed, not pushed: <repo> <sha>` to P and leave Q unchanged. Re-read O, P and Q of the row and report their values. Never write Retest or Done, never touch other columns.").

A failed write → one retry, then report the error and continue; the code is already committed.

## Output Summary

A table, one row per finding: `Finding # | service | repo(s) | develop sha | staging sha | tests | review | sheet status`, then:

- Skipped or not-started findings with the reason
- Assumptions the default `--yes` auto-accepted, plan paths
- Pending DevOps items written to the sheet
- Pre-existing test failures
- `Created data:` from ui-verifier, if any
