---
description: "Pentest sheet findings: plan → fix → test → commit develop · --severity high|medium|low · --priority p1|p2 · --push: push + staging + mark Fixed · --to demo,uat · --by-stt: sheet order · --ask · --lite · --no-auto"
argument-hint: "[<finding # ...>] [--severity high|medium|low] [--priority p1|p2] [--by-stt] [--ask] [--push] [--to <branch,...>] [--base <branch>] [--lite] [--no-resolve] [--no-auto]"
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
- Implementing, committing or pushing two findings at once: those steps run strictly one finding after another, so each commit holds only that finding's files. Reading and planning run in parallel across the batch (skill `parallel-issue-batch`)
- Pushing without `--push` or an explicit `Push + mark Fixed` answer in Step 7
- Writing `Retest` or `Done` to the sheet (the tester does)
- Printing or passing the service account key or a token
- Overwriting existing text in sheet columns P or Q (append only)

## Flags

Strip every flag. Each remaining token is a Finding # (column B, not STT); drop duplicates and keep the given order. Flags follow skill `dev-pipeline-stops`; never stop or ask outside its stop points, and never end a turn with a prose question.

- **`--severity high|medium|low`**: select every row of that Severity (column G) whose status is `Open`. Combine with Finding # tokens to intersect.
- **`--priority p1|p2`**: keep only rows whose Priority (column I) starts with it.
- **Default order (grouped by service)**: after selection, group rows by Service (column E) and run group by group; inside a group keep P1 before P2, then sheet order. A row whose Service is `All ...` (cross-cutting) forms its own first group. A row with several services goes in the group of its first service. **`--by-stt`**: keep exact sheet order instead. Explicit Finding # tokens without a selector flag keep the order given.
- **Default (`--yes`)**, **`--ask`**, **`--push`**, **`--to`**, **`--base`**, **`--lite`**, **`--no-auto`**: same as `/dev-redmine`. **`--no-resolve`**: skip the sheet write in Step 8 except the `In Progress` note.

## Cost Rules

Same as `/dev-fix`: one coder per phase for a phased plan, otherwise reuse the finding's first coder via SendMessage, at most two "Continue <plan-path>" nudges. Inside a service group run the full suite on the first finding and at the group's last finding, scoped re-runs in between.
- **Coder banner**: right before every coder Agent call or SendMessage, print one line per repo: `Coder → <repo> (<branch>) · <Phase N, Step k–m, or fix: <what>> · files: <the plan's files for that scope>`. When the coder reports, print `Coder done → <repo>: <files changed>` per repo, then what runs next (`next: Phase N+1 → <repo>`, `next: review`). Never only say the coder is running.

## Per-finding workflow

**Batch pipelining**: at batch start run Step 1 for every finding, then run the Step 2 planners in parallel, each brief scoped to its own plan file, **at most 8 at once**: start the next finding's planner when one reports. Never send more Agent calls than free slots, never retry a call refused by the concurrent subagent limit, and post no status line per finished plan; report progress only when a finding is committed or pushed. Order the batch by repo, so findings touching the same repo run back to back. Steps 3–8 run per finding, one at a time: the next finding's coder starts only after the previous finding's last git step (Step 6, or Step 7 when pushing) reports; take the next finding in batch order whose plan is ready, never idle waiting on one slow plan while others are ready. Finding 1's review and tests may run while later plans are still being written. Tell the user which steps run in parallel before dispatching. A finding that stops (blocked, cannot reproduce, tests fail, user declines) is recorded as `skipped: <reason>`, its changes are left uncommitted, and the **whole batch stops there**. Report the remaining findings as not started.

**Grouped promotion** (batch with `--push`): develop is pushed per finding as in Step 7, but the staging and `--to` promotion runs once per repo, not per finding: when the next finding touches another repo, or the batch ends, cherry-pick the code shas of every finished finding of that repo (oldest first) onto one worktree per target branch, run one test-runner over those worktrees, and let one git-agent push them and remove the worktrees in the same call (never a separate cleanup agent). Step 8 for those findings runs after that push. A conflict follows the Conflict stop of Step 7 and names the finding whose sha conflicted.

### Step 1: Read the finding

Agent(subagent_type: general-purpose, model: sonnet, prompt: "Follow skill sheet-issue-intake. Read the header row and all data rows of tab Issues, map columns by header name. Resolve the selection: <Finding # tokens and/or --severity/--priority filters>, keeping only rows with Trạng thái = Open. For each selected row return: Finding #, STT, Issue, Mô tả, Service, Nhóm lỗi, Severity, CVSS, Priority, Hướng khắc phục, Ghi chú, Chức năng & phạm vi ảnh hưởng (Q), current Trạng thái. Return them in the run order: <grouped by service as in the Flags section | sheet order for --by-stt | given order>, and list the group boundaries. Then set Trạng thái of the first finding in that order to In Progress and touch nothing else in the sheet.").

**Fail-closed guardrail**: a Finding # not found → skip it. A named Finding # whose status is not `Open` → hold only that finding and ask the user one question for it, while the other findings' planners start; a held finding never stops or delays the others' planning, it only keeps its own coder from starting until the user answers (a row picked by a filter that is not Open is simply not selected). Empty selection → report it and stop. Never put the key in a prompt that gets echoed into a plan file.

`In Progress` rides on sheet agents that run anyway, never a separate agent: the Step 1 agent sets it on the first finding of the run, and each finding's Step 8 agent also sets it on the next finding to run (pass that Finding #). If the batch stops before Step 8, no next finding is marked.

### Step 2: Plan

Agent(subagent_type: planner, prompt: "<Mode: bug-fix. every finding is a security bug> Plan a fix for pentest finding #<finding> (sheet row): <digest from Step 1>. Name the repo(s) and service(s) touched."). Capture the plan path.

**Fail-closed guardrail**: no plan path, or no Reproduction or Root Cause → skip as in the workflow rule above.

**Open Questions**: if the planner reports blocking questions, pick the planner's recommended candidate (else the first) for each and re-run the planner with `Answers (auto-chosen; record each under ## Assumptions in the plan): <answers>` appended to the same prompt; list every auto-chosen answer in the summary. Under `--no-auto`, ask them with AskUserQuestion instead (one question each, with the planner's candidate answers as options) and re-run the planner with `Answers: <answers>`. Never approve a plan with blocking questions. A typed answer (the free-text "Other" option) is still a popup answer: record it as the user's decision and ask every remaining question with AskUserQuestion too — never switch to plain chat text unless the user dismisses the popup or asks to discuss.

### Step 3: Approve

Read the plan, show Summary / Root Cause / Steps / Risks and the repos it touches. Unless `--ask`, go straight on; under `--ask`, AskUserQuestion: `Approve`, `Revise`, `Skip this issue`, `Stop the batch`.

### Step 4: Implement

First, per finding, run the Branch Check of `/dev` on the repos its plan touches: a repo off its base is stashed if dirty, checked out to `<base branch>`, and its dev container restarted. Only a failed stash or checkout stops.


Agent(subagent_type: coder, prompt: "<Mode: bug-fix. write the regression test first, paste its failing output, then fix.> Implement <plan-path>. Run the Live Check for every changed route."). Keep its agent ID. Handle the reported remaining steps per the Cost Rules.

### Step 5: Review and test

1. Agent(subagent_type: reviewer, prompt: "Review changes against the base branch. Plan file: <plan-path>."). On findings → SendMessage to the coder → re-review once; still failing → skip the issue.
2. Agent(subagent_type: test-runner, prompt: "Run stages: lint, typecheck, full test suite. Repos: <absolute repo paths from the plan>. Base: develop. Changed files: <files the coder changed>. Known pre-existing: <PRE-EXISTING failures from earlier test-runner reports in this batch, or none>."). `NEW` failures → SendMessage to the coder → scoped re-run, max 3 iterations, then skip the issue. `PRE-EXISTING` failures are listed, not blocking.
3. Only when the plan has `## UI Checks`: Agent(subagent_type: ui-verifier, prompt: "Verify the UI Checks of <plan-path>."). `FAIL` → coder → re-verify, max 2 iterations.

Fixes after the reviewer's approval are re-reviewed once before Step 6.

### Docs Update

Per issue, only when the plan changes behavior, a rule, an endpoint, config, the data model or an error key. Agent(subagent_type: doc-writer, prompt: "Mode: topic. Service: `<dir of each repo in the plan>`. Topic: derive it from <plan-path> and the existing `docs/*.md`. Plan: <plan-path>. Update the docs in place per the feature-docs skill; if no doc update is needed report `no doc change needed`."). Add the files it reports to the commit file list. Runs before the commit so docs ship in the same commit; the writer edits Markdown only and never commits.

### Step 6: Commit on develop

Agent(subagent_type: git-agent, prompt: "Sync only through your Step 2 (stash → pull → stash pop); never --autostash, merge or reset. Commit only these files: <exact file list from the coder plus the files from Docs Update>. Branch: `<base branch>` from the Branch Check (`develop` in backend repos, `staging` in the web repo, unless `--base`); run `git branch --show-current` in each repo first and stop if it differs. Message: `<type>(<module>): <English summary of the finding> (finding-<finding>)`, type `bugfix` for a vulnerability fix, else `chore` or `feat`; no `#id`. Doc files (`*.md`: `README.md`, `CLAUDE.md`, `docs/**`) go in a second commit after it, `docs(<module>): <summary> (finding-<finding>)`. Do not push. Report the code sha, the docs sha (or none) and the branch per repo."). Step 7 promotes only the code sha; the docs commit stays on develop.

**Fail-closed guardrail**: the report shows files outside the list, or a branch other than expected → stop the batch.

### Step 7: Promote to staging

Skip for the web repo (it already committed on `staging`).

Under `--push` go straight to the push. Under `--ask`, AskUserQuestion: `Push + mark Fixed`, `Push only`, `Stop here (commit stays local)`. Otherwise treat it as `Stop here` without asking.

On a push answer, Agent(subagent_type: git-agent, model: sonnet, prompt: "ALLOW_PUSH=true Sync only through your Step 2 (stash → pull → stash pop); never --autostash, merge or reset. Run `git fetch -q origin` and `git log origin/develop..develop --oneline`; if a commit is outside this issue, return the list instead of pushing. Push `develop` (plain push). Then cherry-pick <sha> onto a temporary worktree of `origin/staging` (never merge develop into staging, never checkout staging in the live tree). On a conflict apply the Promote conflict rule below. Report the worktree path, `lockfile regenerated` if it applied, and the new staging sha, but do not push staging yet."). Then Agent(subagent_type: test-runner, prompt: "Run stages: typecheck, scoped tests. Repos: <worktree path> (cherry-picked worktree of <live repo path>; reuse its container/node_modules). Base: origin/staging. Changed files: <files of the commit>. Known pre-existing: <batch list>. Never create, remove or prune worktrees; the git-agent cleans up.") — `FAIL` → stop the batch, leave the worktree unpushed. `PASS` → Agent(subagent_type: git-agent, prompt: "ALLOW_PUSH=true Sync only through your Step 2 (stash → pull → stash pop); never --autostash, merge or reset. Push the worktree HEAD to origin/staging (plain push, never forced). Then, in this same agent, as separate Bash calls: `git -C <live repo> worktree remove <worktree>` and `git -C <live repo> worktree prune` (never `--force`)."). Push, remove and prune are one agent call, never separate agents. With several backend repos, each of these three calls covers all of them, never one agent per repo: one git-agent loops over the repos, one test-runner lists every worktree, one git-agent pushes each `PASS` worktree and cleans up. A repo that fails stays unpushed while the others go on.

Web: Agent(subagent_type: git-agent, prompt: "ALLOW_PUSH=true Sync only through your Step 2 (stash → pull → stash pop); never --autostash, merge or reset. Run `git fetch -q origin` and `git log origin/staging..staging --oneline`; if a commit is outside this issue, return the list instead of pushing. Push `staging` (plain push).").

Branches in `--to` other than `staging` are promoted together, in three agent calls in total, not three per branch or per repo: (1) the git-agent that pushes staging also, for each branch in the given order, runs `git fetch -q origin`, `git cherry origin/<branch> <sha>` (`-` means already applied, skip), and cherry-picks onto its own temporary worktree of `origin/<branch>`, applying the Promote conflict rule; (2) one test-runner covers every worktree (`Repos:` lists them all); (3) one git-agent pushes each `PASS` worktree (plain push), then removes and prunes every worktree with `git -C <live repo>`. A failed test or a conflict the rule cannot resolve leaves that branch unpushed; a failed test stops the batch after this step, a conflict goes to the Conflict stop below. A branch outside `staging|demo|uat` stops the run before any push. The web repo runs the same promotion after its `staging` push, picking its pushed `staging` sha. A repo with no `origin/<branch>` (`git ls-remote --exit-code --heads origin <branch>` fails) skips that branch and the summary says so.

**Promote conflict rule** (paste it into every cherry-pick brief): read `git diff --name-only --diff-filter=U`. Doc files (`*.md`: `README.md`, `CLAUDE.md`, `docs/**`) keep the target branch's version: `git checkout --ours -- <file>` when `git cat-file -e HEAD:<file>` succeeds, else `git rm -q -- <file>`. `package-lock.json` files: when the target has the lock, keep it with `git checkout --ours -- <lock>`, run `npm install --package-lock-only --ignore-scripts` in that lock's directory of the worktree (inside the service container if the project's `CLAUDE.md` says so) and `git add <lock>`; when the target deleted it, `git rm -q -- <lock>`. When every conflicted file is one of these, `git add` the kept docs and run `git -c core.editor=true cherry-pick --continue`; report `docs kept from target: <files>` and `lockfile regenerated` when they applied; the test-runner step then gates the push as usual. Any other conflicted file (including `package.json`) → undo the pick and report the files: `git cherry-pick --abort`, or `git reset --hard` in the worktree when the pick used `--no-commit` (`--abort` fails with exit 128 there). Never resolve source-file conflicts by hand.

**Conflict stop** (staging or a `--to` branch): the cherry-pick agent reports the conflicted files and the develop commits the target lacks on them, `git -C <repo> log --oneline --cherry-pick --right-only origin/<branch>...<sha>~1 -- <conflicted files>`. Before the next finding, AskUserQuestion naming the repo, branch and those commits: `Pick the chain` (cherry-pick them oldest first, then <sha>, in the same worktree; same test gate and push), `I merge it myself, go on` (Step 8 runs for the branches already pushed), `Push develop only`, `Stop`. When the user later says the manual merge is done, append the target branch shas to the finding's Ghi chú.

`Push only` and `--no-resolve` leave the status as `In Progress` with the commit shas in the note (Step 8, partial). `Stop here` records the issue as `committed, not pushed` and continues with the next issue.

### Step 8: Update the sheet

Only after Step 7 pushed develop, staging and every `--to` branch (or, for `Push only`/`--no-resolve`/`Stop here`, the partial write below). Agent(subagent_type: general-purpose, model: sonnet, prompt: "Follow skill sheet-issue-intake for finding <n>. Re-read its row first and stop if the status is not In Progress. Full result: set Trạng thái to Fixed and append to Ghi chú `<YYYY-MM-DD> Fixed: <repo> <sha>, ...` (plus `Pending DevOps: <what>` when the plan lists work outside the code, e.g. rotating a secret); also append to column Q (Chức năng & phạm vi ảnh hưởng) `<YYYY-MM-DD> Đã sửa: <what actually changed: endpoints/functions/files per service, behavior change, who must re-test or re-seed permissions/config>` taken from this plan and the committed diff: <plan path, files changed, plan Risks>; if the real scope differs from the original Q text, add `Khác dự kiến: <diff>`. Partial result (committed, not pushed): keep In Progress, append `<YYYY-MM-DD> committed, not pushed: <repo> <sha>` to P and leave Q unchanged. Then, when a next finding <next n> is given, set its Trạng thái to In Progress (only if it is still Open). Re-read O, P and Q of the row(s) and report their values. Never write Retest or Done, never touch other columns.").

A failed write → one retry, then report the error and continue; the code is already committed.

## Output Summary

A table, one row per finding: `Finding # | service | repo(s) | develop sha | staging sha | tests | review | sheet status`, then:

- Skipped or not-started findings with the reason
- Assumptions the default `--yes` auto-accepted, plan paths
- Pending DevOps items written to the sheet
- Pre-existing test failures
- `Created data:` from ui-verifier, if any
