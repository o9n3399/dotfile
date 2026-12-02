---
description: "Redmine issues: plan → fix → test → commit develop · --push: push + staging + resolve · --to demo,uat: also pick to these branches · --no-resolve: skip resolve · --ask: ask approval/push · --lite: sonnet · --no-auto: ask open questions"
argument-hint: <issue id or URL> [<id> ...] [--ask] [--push] [--to <branch,...>] [--base <branch>] [--lite] [--no-resolve] [--no-auto]
allowed-tools:
  - Agent
  - SendMessage
  - AskUserQuestion
  - Read
---

# Dev Redmine Command

Issues: $ARGUMENTS

## Execution Contract (non-negotiable)

You are an orchestrator. Every step MUST be delegated via the Agent tool (or SendMessage to the issue's coder). You are forbidden from:

- Reading source code, editing files, or running tests, git or curl yourself
- Implementing, committing or pushing two issues at once: those steps run strictly one issue after another, so each commit holds only that issue's files. Reading and planning run in parallel across the batch (skill `parallel-issue-batch`)
- Pushing or resolving on Redmine without `--push` or an explicit `Push + resolve` answer in Step 7
- Setting a Redmine issue to `Closed` (the tester closes it)

## Flags

Strip every flag from the arguments. Each remaining token is an issue id (a number, or `…/issues/<id>` URL); drop duplicates and keep the given order.

Flags follow skill `dev-pipeline-stops`; never stop or ask outside its stop points, and never end a turn with a prose question.

- **Default (`--yes`)**: skip the plan approval (Step 3), still show the plan summary. Passing `--yes` changes nothing.
- **`--ask`**: ask the plan approval (Step 3) and the push question (Step 7).
- **`--push`**: counts as the explicit push instruction; Step 7 pushes and resolves without asking. Without `--push` or `--ask`, Step 7 keeps the commit local.
- **`--base <branch>`**: the branch backend repos work and commit on, instead of `develop` (see `/dev`). Wherever the steps below say `develop` for a backend repo, read `<base branch>`; with `--base staging`, Step 7 pushes `staging` and skips the staging pick. Only from the user's own message.
- **`--to <branch,...>`**: also promote to these branches after staging (`staging|demo|uat`, comma separated, service and web repos). Needs `--push` or a push answer; ignored otherwise. Only from the user's own message, never inferred or defaulted.
- **`--lite`**: pass `model: sonnet` on every planner and reviewer Agent call.
- **`--no-resolve`**: stop after the push, skip Step 8.
- **`--no-auto`**: asks the planner's Open Questions instead of auto-picking the recommended answer; passing `--auto` changes nothing.

## Cost Rules

Same as `/dev-fix`: one coder per phase for a phased plan, otherwise reuse the issue's first coder via SendMessage, at most two "Continue <plan-path>" nudges, full suite only on the first run and the Final Gate, scoped re-runs after fixes.

## Per-issue workflow

**Batch pipelining**: at batch start run Step 1 for every issue (one reader per issue, all in one message), then start the Step 2 planner of every issue at once in parallel (each brief scoped to its own plan file). Steps 3–8 run per issue in order: issue 2's coder starts only after issue 1's last git step (Step 6, or Step 7 when pushing) reports. Issue 1's review and tests may run while later plans are still being written. Tell the user which steps run in parallel before dispatching. An issue that stops (blocked, cannot reproduce, tests fail, user declines) is recorded as `skipped: <reason>`, its changes are left uncommitted, and the **whole batch stops there** because the next issue would share the dirty working tree. Report the remaining issues as not started.

### Step 1: Read the issue

Agent(subagent_type: general-purpose, model: sonnet, prompt: "Read Redmine issue <id> with `GET /issues/<id>.json?include=journals,attachments,children,relations` (URL and API key are in the project CLAUDE.md, header `X-Redmine-API-Key` only). Download image attachments you need to look at into the scratchpad. Collect every Figma link (`figma.com/...`) in the description, journals and attachments, keep its `node-id`, and open each one with the playwright browser (`browser_navigate`, then `browser_take_screenshot` into the scratchpad); close the browser when done. Return: subject, tracker, status, author id and name, assignee, description, the latest journals that change the requirement, attachments (name + what the mock-up or screenshot shows), each Figma link with what its frame shows (layout, fields, labels, states) and its screenshot path, or `not readable: <reason>` if it needs a login, related issues, and the service(s) the text points at. Do not change the issue.").

Pass every Figma link, its description and screenshot path to the planner (Step 2) and the ui-verifier (Step 5). A Figma link that was `not readable` is listed in the Step 3 summary, so the user knows the UI was planned from text alone.

**Fail-closed guardrail**: issue not found, `Closed`, or already `Resolved` → skip it and stop the batch for the user to decide. Never put the API key in a prompt that gets echoed into a plan file.

### Step 2: Plan

Agent(subagent_type: planner, prompt: "<Mode: bug-fix. if the tracker is Bug> Plan a fix for Redmine #<id>: <digest from Step 1>. Name the repo(s) and service(s) touched."). Capture the plan path.

**Fail-closed guardrail**: no plan path, or (Bug) no Reproduction or Root Cause → skip as in the workflow rule above.

**Open Questions**: if the planner reports blocking questions, pick the planner's recommended candidate (else the first) for each and re-run the planner with `Answers (auto-chosen; record each under ## Assumptions in the plan): <answers>` appended to the same prompt; list every auto-chosen answer in the summary. Under `--no-auto`, ask them with AskUserQuestion instead (one question each, with the planner's candidate answers as options) and re-run the planner with `Answers: <answers>`. Never approve a plan with blocking questions. A typed answer (the free-text "Other" option) is still a popup answer: record it as the user's decision and ask every remaining question with AskUserQuestion too — never switch to plain chat text unless the user dismisses the popup or asks to discuss.

### Step 3: Approve

Read the plan, show Summary / Root Cause / Steps / Risks and the repos it touches. Unless `--ask`, go straight on; under `--ask`, AskUserQuestion: `Approve`, `Revise`, `Skip this issue`, `Stop the batch`.

### Step 4: Implement

First, per issue, run the Branch Check of `/dev` on the repos its plan touches: a repo off its base is stashed if dirty, checked out to `<base branch>`, and its dev container restarted. Only a failed stash or checkout stops.


Agent(subagent_type: coder, prompt: "<Mode: bug-fix. for a Bug: write the regression test first, paste its failing output, then fix.> Implement <plan-path>. Run the Live Check for every changed route."). Keep its agent ID. Handle the reported remaining steps per the Cost Rules.

### Step 5: Review and test

1. Agent(subagent_type: reviewer, prompt: "Review changes against the base branch. Plan file: <plan-path>."). On findings → SendMessage to the coder → re-review once; still failing → skip the issue.
2. Agent(subagent_type: test-runner, prompt: "Run stages: lint, typecheck, full test suite. Repos: <absolute repo paths from the plan>. Base: develop. Changed files: <files the coder changed>. Known pre-existing: <PRE-EXISTING failures from earlier test-runner reports in this batch, or none>."). `NEW` failures → SendMessage to the coder → scoped re-run, max 3 iterations, then skip the issue. `PRE-EXISTING` failures are listed, not blocking.
3. Only when the plan has `## UI Checks`: Agent(subagent_type: ui-verifier, prompt: "Verify the UI Checks of <plan-path>."). `FAIL` → coder → re-verify, max 2 iterations.

Fixes after the reviewer's approval are re-reviewed once before Step 6.

### Docs Update

Per issue, only when the plan changes behavior, a rule, an endpoint, config, the data model or an error key. Agent(subagent_type: doc-writer, prompt: "Mode: topic. Service: `<dir of each repo in the plan>`. Topic: derive it from <plan-path> and the existing `docs/*.md`. Plan: <plan-path>. Update the docs in place per the feature-docs skill; if no doc update is needed report `no doc change needed`."). Add the files it reports to the commit file list. Runs before the commit so docs ship in the same commit; the writer edits Markdown only and never commits.

### Step 6: Commit on develop

Agent(subagent_type: git-agent, prompt: "Sync only through your Step 2 (stash → pull → stash pop); never --autostash, merge or reset. Commit only these files: <exact file list from the coder plus the files from Docs Update>. Branch: `<base branch>` from the Branch Check (`develop` in backend repos, `staging` in the web repo, unless `--base`); run `git branch --show-current` in each repo first and stop if it differs. Message: `<type>(<module>) #<id>: <English summary of the issue>`, type `bugfix` for a Bug else `feat` or `chore`. Do not push. Report the commit sha and branch per repo.").

**Fail-closed guardrail**: the report shows files outside the list, or a branch other than expected → stop the batch.

### Step 7: Promote to staging

Skip for the web repo (it already committed on `staging`).

Under `--push` go straight to the push. Under `--ask`, AskUserQuestion: `Push + resolve`, `Push only`, `Stop here (commit stays local)`. Otherwise treat it as `Stop here` without asking.

On a push answer, Agent(subagent_type: git-agent, model: sonnet, prompt: "ALLOW_PUSH=true Sync only through your Step 2 (stash → pull → stash pop); never --autostash, merge or reset. Run `git fetch -q origin` and `git log origin/develop..develop --oneline`; if a commit is outside this issue, return the list instead of pushing. Push `develop` (plain push). Then cherry-pick <sha> onto a temporary worktree of `origin/staging` (never merge develop into staging, never checkout staging in the live tree). On a conflict apply the Promote conflict rule below. Report the worktree path, `lockfile regenerated` if it applied, and the new staging sha, but do not push staging yet."). Then Agent(subagent_type: test-runner, prompt: "Run stages: typecheck, scoped tests. Repos: <worktree path> (cherry-picked worktree of <live repo path>; reuse its container/node_modules). Base: origin/staging. Changed files: <files of the commit>. Known pre-existing: <batch list>. Never create, remove or prune worktrees; the git-agent cleans up.") — `FAIL` → stop the batch, leave the worktree unpushed. `PASS` → Agent(subagent_type: git-agent, prompt: "ALLOW_PUSH=true Sync only through your Step 2 (stash → pull → stash pop); never --autostash, merge or reset. Push the worktree HEAD to origin/staging (plain push, never forced). Then, in this same agent, as separate Bash calls: `git -C <live repo> worktree remove <worktree>` and `git -C <live repo> worktree prune` (never `--force`)."). Push, remove and prune are one agent call, never separate agents. With several backend repos, each of these three calls covers all of them, never one agent per repo: one git-agent loops over the repos, one test-runner lists every worktree, one git-agent pushes each `PASS` worktree and cleans up. A repo that fails stays unpushed while the others go on.

Web: Agent(subagent_type: git-agent, prompt: "ALLOW_PUSH=true Sync only through your Step 2 (stash → pull → stash pop); never --autostash, merge or reset. Run `git fetch -q origin` and `git log origin/staging..staging --oneline`; if a commit is outside this issue, return the list instead of pushing. Push `staging` (plain push).").

Branches in `--to` other than `staging` are promoted together, in three agent calls in total, not three per branch or per repo: (1) the git-agent that pushes staging also, for each branch in the given order, runs `git fetch -q origin`, `git cherry origin/<branch> <sha>` (`-` means already applied, skip), and cherry-picks onto its own temporary worktree of `origin/<branch>`, applying the Promote conflict rule; (2) one test-runner covers every worktree (`Repos:` lists them all); (3) one git-agent pushes each `PASS` worktree (plain push), then removes and prunes every worktree with `git -C <live repo>`. A failed test or a conflict the rule cannot resolve leaves that branch unpushed and stops the batch after this step. A branch outside `staging|demo|uat` stops the run before any push. The web repo runs the same promotion after its `staging` push, picking its pushed `staging` sha. A repo with no `origin/<branch>` (`git ls-remote --exit-code --heads origin <branch>` fails) skips that branch and the summary says so.

**Promote conflict rule** (paste it into every cherry-pick brief): if `git diff --name-only --diff-filter=U` lists only `package-lock.json` files, keep the target branch's lock with `git checkout --ours -- <lock>`, run `npm install --package-lock-only --ignore-scripts` in that lock's directory of the worktree (inside the service container if the project's `CLAUDE.md` says so), `git add <lock>`, then `git -c core.editor=true cherry-pick --continue`; the test-runner step then gates the push as usual. Any other conflicted file (including `package.json`) → undo the pick and report the files: `git cherry-pick --abort`, or `git reset --hard` in the worktree when the pick used `--no-commit` (`--abort` fails with exit 128 there). Never resolve source-file conflicts by hand.

`Push only` and `--no-resolve` skip Step 8. `Stop here` records the issue as `committed, not pushed` and continues with the next issue.

### Step 8: Resolve on Redmine

Only after Step 7 pushed develop, staging and every `--to` branch. Agent(subagent_type: general-purpose, model: sonnet, prompt: "Follow the redmine-resolve skill for issue <id>: status Resolved, assign per the skill (author if a Tester, else a project tester from the members cache — never ask), fill root cause category/process, root cause analysis and correct actions from the plan and commit shas, set due_date and estimated_hours if empty (estimate from the work: Defect ≥ 1h, Task/other ≥ 2h; work done: <plan path, repos and files changed>), add a note in Vietnamese with root cause, action, commit shas per repo and how it was verified. Never put the API key, passwords or internal hostnames in the note. Read the issue again afterwards and report status, assignee (and which rule picked them), estimate with its basis, any child issue touched, and the four fields.").

A failed PUT (422 etc.) → one retry with the missing fields, then report the error and continue; the code is already pushed.

## Output Summary

A table, one row per issue: `#id | repo(s) | develop sha | staging sha | tests | review | Redmine status`, then:

- Skipped or not-started issues with the reason
- Assumptions the user approved or the default `--yes` auto-accepted, plan paths
- Pre-existing test failures
- `Created data:` from ui-verifier, if any
