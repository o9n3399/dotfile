---
description: "Redmine issues: plan → fix → test → commit develop, reusing an up-to-date plan · --plan-only: read + plan, no code · --push: push + staging + resolve · --to demo,uat: also pick to these branches · --no-resolve: skip resolve · --ask: ask approval/push · --lite: sonnet · --no-auto: ask open questions · --notion: track the deploy on the Notion Deploy Tracking DB"
argument-hint: <issue id or URL> [<id> ...] [--plan-only] [--ask] [--push] [--to <branch,...>] [--base <branch>] [--lite] [--no-resolve] [--no-auto] [--notion]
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
- **`--plan-only`**: run Steps 1–3 for every issue, then stop: no Branch Check, coder, review, tests, docs, commit, push, Redmine or Notion change. `--ask`, `--push`, `--to`, `--no-resolve` and `--notion` have no effect with it; say so if one was passed.
- **`--ask`**: ask the plan approval (Step 3) and the push question (Step 7).
- **`--push`**: counts as the explicit push instruction; Step 7 pushes and resolves without asking. Without `--push` or `--ask`, Step 7 keeps the commit local.
- **`--base <branch>`**: the branch backend repos work and commit on, instead of `develop` (see `/dev`). Wherever the steps below say `develop` for a backend repo, read `<base branch>`; with `--base staging`, Step 7 pushes `staging` and skips the staging pick. Only from the user's own message.
- **`--to <branch,...>`**: also promote to these branches after staging (`staging|demo|uat`, comma separated, service and web repos). Needs `--push` or a push answer; ignored otherwise. Only from the user's own message, never inferred or defaulted.
- **`--lite`**: pass `model: sonnet` on every planner and reviewer Agent call.
- **`--no-resolve`**: stop after the push, skip Step 8.
- **`--no-auto`**: asks the planner's Open Questions instead of auto-picking the recommended answer; passing `--auto` changes nothing.
- **`--notion`**: run Step 9 (track the deploy on Notion). Off by default; only from the user's own message.

## Cost Rules

Same as `/dev-fix`: one coder per phase for a phased plan, otherwise reuse the issue's first coder via SendMessage, at most two "Continue <plan-path>" nudges, full suite only on the first run and the Final Gate, scoped re-runs after fixes.
- **Coder banner**: right before every coder Agent call or SendMessage, print one line per repo: `Coder → <repo> (<branch>) · <Phase N, Step k–m, or fix: <what>> · files: <the plan's files for that scope>`. When the coder reports, print `Coder done → <repo>: <files changed>` per repo, then what runs next (`next: Phase N+1 → <repo>`, `next: review`). Never only say the coder is running.

## Per-issue workflow

**Batch pipelining**: at batch start run Step 1 for every issue (one reader per issue, all in one message), and start each issue's Step 2 planner (if its Plan check needs one) as soon as its own reader reports, without waiting for the other readers, a Step 1 hold or any question to the user; planners run in parallel, each brief scoped to its own plan file, **at most 8 at once**: start the next issue's planner when one reports. Never send more Agent calls than free slots, never retry a call refused by the concurrent subagent limit, and post no status line per finished plan; report progress only when a issue is committed or pushed. Order the batch by repo, so issues touching the same repo run back to back. Steps 3–8 run per issue, one at a time: the next issue's coder starts only after the previous issue's last git step (Step 6, or Step 7 when pushing) reports; take the next issue in batch order whose plan is ready, never idle waiting on one slow plan while others are ready. Issue 1's review and tests may run while later plans are still being written. Tell the user which steps run in parallel before dispatching. An issue that stops (blocked, cannot reproduce, tests fail, user declines) is recorded as `skipped: <reason>`, its changes are left uncommitted, and the **whole batch stops there** because the next issue would share the dirty working tree. Report the remaining issues as not started.

**Grouped promotion** (batch with `--push`): develop is pushed per issue as in Step 7, but the staging and `--to` promotion runs once per repo, not per issue: when the next issue touches another repo, or the batch ends, cherry-pick the code shas of every finished issue of that repo (oldest first) onto one worktree per target branch, run one test-runner over those worktrees, and let one git-agent push them and remove the worktrees in the same call (never a separate cleanup agent). Step 8 for those issues runs after that push. A conflict follows the Conflict stop of Step 7 and names the issue whose sha conflicted.

### Step 1: Read the issue

Agent(subagent_type: general-purpose, model: sonnet, prompt: "Read Redmine issue <id> with `GET /issues/<id>.json?include=journals,attachments,children,relations` (URL and API key are in the project CLAUDE.md, header `X-Redmine-API-Key` only). Download image attachments you need to look at into the scratchpad. Collect every Figma link (`figma.com/...`) in the description, journals and attachments, keep its `node-id`, and open each one with the playwright browser (`browser_navigate`, then `browser_take_screenshot` into the scratchpad); close the browser when done. Return: `updated_on`, subject, tracker, status, author id and name, assignee, description, the latest journals that change the requirement, attachments (name + what the mock-up or screenshot shows), each Figma link with what its frame shows (layout, fields, labels, states) and its screenshot path, or `not readable: <reason>` if it needs a login, related issues, and the service(s) the text points at. Then do the Plan check: <paste the Plan check rule below>. Do not change the issue, any plan or any code.").

**Plan check** (paste it into every reader brief): look for plans of this issue in `.dev-plan/*.md` of the project root and of every repo the issue touches: a file named `<id>-*.md`, or one whose title, Summary or `Redmine:` line says it is for `#<id>`. A plan that only mentions the issue as related does not count. Read every match whole and compare it with the issue: description, acceptance criteria, children, attachments, Figma frames and each journal that changes the requirement. When the plan's `Redmine:` line holds an `updated_on`, only what the journals added after it needs comparing; status, assignee, time or commit-note changes are not requirement changes. Start the report with the line `Plan: <none | stale | complete> <path(s)>`, then `Steps: <checked>/<total>` per plan:
- `none`: no plan for this issue
- `stale`: list each requirement the plan lacks or contradicts, quoting the issue. Also stale: no Steps, a `Not yet explored` section, an unanswered blocking Open Question, (Bug) no Reproduction or Root Cause, or a file it changes no longer exists in the repo (unless marked `(new)`). When unsure whether a requirement is covered, report `stale` and name it
- `complete`: every requirement maps to a step or an explicit non-goal; several plans count together when they cover the issue between them
- For `stale` and `complete` also report, per repo, `git log --all --oneline --grep '#<id>'` with the branches holding each sha (`git branch -a --contains`), and any uncommitted file the plan lists

Pass every Figma link, its description and screenshot path to the planner (Step 2) and the ui-verifier (Step 5). A Figma link that was `not readable` is listed in the Step 3 summary, so the user knows the UI was planned from text alone.

**Fail-closed guardrail**: issue not found or `Closed` → skip it. Already `Resolved` → hold only that issue: start its planner anyway, briefed to first check with `git branch -r --contains` whether the fix named in the journals is on develop, staging and every `--to` branch, and ask the user one question for it while the other issues keep planning. A held issue never stops or delays the other issues' readers and planners; it only keeps its own coder from starting until the user answers. Never put the API key in a prompt that gets echoed into a plan file.

### Step 2: Plan

Route on the reader's `Plan:` line and tell the user the result in one line per issue (`#<id>: new plan`, `#<id>: updating <path>, missing: <items>`, `#<id>: plan complete, skipping the planner`):

- `none` → Agent(subagent_type: planner, prompt: "<Mode: bug-fix. if the tracker is Bug> Plan a fix for Redmine #<id>: <digest from Step 1>. Save it as `.dev-plan/<id>-<slug>.md` with the line `Redmine: #<id>, updated_on <updated_on>` right under the title. Name the repo(s) and service(s) touched."). Capture the plan path.
- `stale` → Agent(subagent_type: planner, prompt: "<Mode: bug-fix. if the tracker is Bug> Update the existing plan <path> in place for Redmine #<id>; do not write a second plan. Missing or changed: <items from the Plan check>. Issue: <digest from Step 1>. Keep checked steps as they are; add new unchecked steps for new work, also when it changes something a checked step built. Set the line under the title to `Redmine: #<id>, updated_on <updated_on>`."). Capture the plan path.
- `complete` → no planner; the existing path is the plan path (several paths: run Steps 3–5 over them in phase or file-name order).

A `Resolved` issue held in Step 1 keeps its planner brief from there, whatever the `Plan:` line says.

**Fail-closed guardrail**: no `Plan:` or `Steps:` line in the reader's report → ask that reader once via SendMessage for the Plan check, never assume `none`. No plan path, or (Bug) no Reproduction or Root Cause → skip as in the workflow rule above.

**Open Questions**: if the planner reports blocking questions, pick the planner's recommended candidate (else the first) for each and re-run the planner with `Answers (auto-chosen; record each under ## Assumptions in the plan): <answers>` appended to the same prompt; list every auto-chosen answer in the summary. Under `--no-auto`, ask them with AskUserQuestion instead (one question each, with the planner's candidate answers as options) and re-run the planner with `Answers: <answers>`. Never approve a plan with blocking questions. A typed answer (the free-text "Other" option) is still a popup answer: record it as the user's decision and ask every remaining question with AskUserQuestion too — never switch to plain chat text unless the user dismisses the popup or asks to discuss.

### Step 3: Approve

Read the plan, show Summary / Root Cause / Steps / Risks and the repos it touches. Unless `--ask`, go straight on; under `--ask`, AskUserQuestion: `Approve`, `Revise`, `Skip this issue`, `Stop the batch`.

Under `--plan-only`, the issue ends here: record it as `planned: <path>`, never ask and never start Step 4. A `Resolved` issue is planned without the Step 1 question; the summary names it.

Where a plan with checked steps resumes:

- Unchecked steps left → Step 4; when some are already checked the coder prompt becomes "Continue <plan-path> from the first unchecked step." If the issue already has code commits on `<base branch>`, add "Commits <shas> exist: first tick the steps they already cover."
- Every step checked, with uncommitted files of the plan → Step 5
- Every step checked and the code committed on `<base branch>` → Step 7 with those shas; without a push answer record it as `already implemented: <shas>`
- Every step checked but no code commit on `<base branch>` and no changed file → the ticks are wrong: Step 4 with "Verify each step of <plan-path> against the code and implement what is missing."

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

Agent(subagent_type: git-agent, prompt: "Sync only through your Step 2 (stash → pull → stash pop); never --autostash, merge or reset. Commit only these files: <exact file list from the coder plus the files from Docs Update>. Branch: `<base branch>` from the Branch Check (`develop` in backend repos, `staging` in the web repo, unless `--base`); run `git branch --show-current` in each repo first and stop if it differs. Message: `<type>(<module>) #<id>: <English summary of the issue>`, type `bugfix` for a Bug else `feat` or `chore`. Doc files (`*.md`: `README.md`, `CLAUDE.md`, `docs/**`) go in a second commit after it, `docs(<module>) #<id>: <summary>`. Do not push. Report the code sha, the docs sha (or none) and the branch per repo."). Step 7 promotes only the code sha; the docs commit stays on develop.

**Fail-closed guardrail**: the report shows files outside the list, or a branch other than expected → stop the batch.

### Step 7: Promote to staging

Skip for the web repo (it already committed on `staging`).

Under `--push` go straight to the push. Under `--ask`, AskUserQuestion: `Push + resolve`, `Push only`, `Stop here (commit stays local)`. Otherwise treat it as `Stop here` without asking.

On a push answer, Agent(subagent_type: git-agent, model: sonnet, prompt: "ALLOW_PUSH=true Sync only through your Step 2 (stash → pull → stash pop); never --autostash, merge or reset. Run `git fetch -q origin` and `git log origin/develop..develop --oneline`; if a commit is outside this issue, return the list instead of pushing. Push `develop` (plain push). Then cherry-pick <sha> onto a temporary worktree of `origin/staging` (never merge develop into staging, never checkout staging in the live tree). On a conflict apply the Promote conflict rule below. Report the worktree path, `lockfile regenerated` if it applied, and the new staging sha, but do not push staging yet."). Then Agent(subagent_type: test-runner, prompt: "Run stages: typecheck, scoped tests. Repos: <worktree path> (cherry-picked worktree of <live repo path>; reuse its container/node_modules). Base: origin/staging. Changed files: <files of the commit>. Known pre-existing: <batch list>. Never create, remove or prune worktrees; the git-agent cleans up.") — `FAIL` → stop the batch, leave the worktree unpushed. `PASS` → Agent(subagent_type: git-agent, prompt: "ALLOW_PUSH=true Sync only through your Step 2 (stash → pull → stash pop); never --autostash, merge or reset. Push the worktree HEAD to origin/staging (plain push, never forced). Then, in this same agent, as separate Bash calls: `git -C <live repo> worktree remove <worktree>` and `git -C <live repo> worktree prune` (never `--force`)."). Push, remove and prune are one agent call, never separate agents. With several backend repos, each of these three calls covers all of them, never one agent per repo: one git-agent loops over the repos, one test-runner lists every worktree, one git-agent pushes each `PASS` worktree and cleans up. A repo that fails stays unpushed while the others go on.

Web: Agent(subagent_type: git-agent, prompt: "ALLOW_PUSH=true Sync only through your Step 2 (stash → pull → stash pop); never --autostash, merge or reset. Run `git fetch -q origin` and `git log origin/staging..staging --oneline`; if a commit is outside this issue, return the list instead of pushing. Push `staging` (plain push).").

Branches in `--to` other than `staging` are promoted together, in three agent calls in total, not three per branch or per repo: (1) the git-agent that pushes staging also, for each branch in the given order, runs `git fetch -q origin`, `git cherry origin/<branch> <sha>` (`-` means already applied, skip), and cherry-picks onto its own temporary worktree of `origin/<branch>`, applying the Promote conflict rule; (2) one test-runner covers every worktree (`Repos:` lists them all); (3) one git-agent pushes each `PASS` worktree (plain push), then removes and prunes every worktree with `git -C <live repo>`. A failed test or a conflict the rule cannot resolve leaves that branch unpushed; a failed test stops the batch after this step, a conflict goes to the Conflict stop below. A branch outside `staging|demo|uat` stops the run before any push. The web repo runs the same promotion after its `staging` push, picking its pushed `staging` sha. A repo with no `origin/<branch>` (`git ls-remote --exit-code --heads origin <branch>` fails) skips that branch and the summary says so.

**Promote conflict rule** (paste it into every cherry-pick brief): read `git diff --name-only --diff-filter=U`. Doc files (`*.md`: `README.md`, `CLAUDE.md`, `docs/**`) keep the target branch's version: `git checkout --ours -- <file>` when `git cat-file -e HEAD:<file>` succeeds, else `git rm -q -- <file>`. `package-lock.json` files: when the target has the lock, keep it with `git checkout --ours -- <lock>`, run `npm install --package-lock-only --ignore-scripts` in that lock's directory of the worktree (inside the service container if the project's `CLAUDE.md` says so) and `git add <lock>`; when the target deleted it, `git rm -q -- <lock>`. When every conflicted file is one of these, `git add` the kept docs and run `git -c core.editor=true cherry-pick --continue`; report `docs kept from target: <files>` and `lockfile regenerated` when they applied; the test-runner step then gates the push as usual. Any other conflicted file (including `package.json`) → undo the pick and report the files: `git cherry-pick --abort`, or `git reset --hard` in the worktree when the pick used `--no-commit` (`--abort` fails with exit 128 there). Never resolve source-file conflicts by hand.

**Conflict stop** (staging or a `--to` branch): the cherry-pick agent reports the conflicted files and the develop commits the target lacks on them, `git -C <repo> log --oneline --cherry-pick --right-only origin/<branch>...<sha>~1 -- <conflicted files>`. Before the next issue, AskUserQuestion naming the repo, branch and those commits: `Pick the chain` (cherry-pick them oldest first, then <sha>, in the same worktree; same test gate and push), `I merge it myself, go on` (Steps 8 and 9 run for the branches already pushed), `Push develop only`, `Stop`. When the user later says the manual merge is done, add a Redmine note with the target branch shas and, under `--notion`, add those branches to the Notion row's Environment.

`Push only` and `--no-resolve` skip Step 8. `Stop here` records the issue as `committed, not pushed` and continues with the next issue.

### Step 8: Resolve on Redmine

Only after Step 7 pushed develop, staging and every `--to` branch. Agent(subagent_type: general-purpose, model: sonnet, prompt: "Follow the redmine-resolve skill for issue <id>: status Resolved, assign per the skill (author if a Tester, else a project tester from the members cache — never ask), fill root cause category/process, root cause analysis and correct actions from the plan and commit shas, set due_date and estimated_hours if empty (estimate from the work: Defect ≥ 1h, Task/other ≥ 2h; work done: <plan path, repos and files changed>), add a note in Vietnamese with root cause, action, commit shas per repo and how it was verified. Never put the API key, passwords or internal hostnames in the note. Read the issue again afterwards and report status, assignee (and which rule picked them), estimate with its basis, any child issue touched, and the four fields.").

A failed PUT (422 etc.) → one retry with the missing fields, then report the error and continue; the code is already pushed.

### Step 9: Track on Notion (only with `--notion`)

Per issue, after Step 8 (or after Step 7 when Step 8 is skipped), only when Step 7 pushed at least one branch; `committed, not pushed` and skipped issues get no row. Agent(subagent_type: general-purpose, model: sonnet, prompt: "Upsert Redmine #<id> into the Notion database `1498eabe-33c9-4214-8745-e86f1457b475` (Deploy Tracking — Issue × Environment × Service). Use the `mcp__notion__*` tools; if they return 401 or cannot see the database, call the REST API with curl through `zsh -ic` and `Authorization: Bearer $NOTION_TOKEN`, `Notion-Version: 2022-06-28` — never print or echo the token. Find the row whose `Redmine Link` contains `/issues/<id>`; update it if found, else create one. Fields: `Issue` (title) = <Redmine subject>; `Redmine Link` = <issue URL without query string>; `Project` (select) = <project: one of avenue|smc|smc4|tst|fujix|saint, from the repo path or project CLAUDE.md; leave empty and say so if none fits>; `Services` (multi_select) = union of the existing values and <service dir names from the plan, web repo as `web`>; `Environment` (multi_select) = union of the existing values and the branches pushed in this run mapped develop→dev, staging→stg, demo→demo, uat→uat, sorted dev, stg, demo, uat, prod (other values last); `Deploy Date` = today; `Status` = `Deployed` when every intended branch pushed, else `Failed`; `Notes` = commit shas per repo and branch, appended to the existing text on update. Leave `Deployed By` and `Deploy ID` untouched. Report created/updated, the page URL and the final Environment and Services.").

A Notion failure is reported in the summary and never stops the batch; the code is already pushed.

## Output Summary

Under `--plan-only`, a table `#id | repo(s) | plan | new / updated / reused | steps | open questions or assumptions` instead, and nothing about commits or tests.

Otherwise a table, one row per issue: `#id | repo(s) | develop sha | staging sha | tests | review | Redmine status` (plus `| Notion` under `--notion`), then:

- Per issue: plan path and whether it was new, updated (what was missing) or reused
- Skipped or not-started issues with the reason
- Assumptions the user approved or the default `--yes` auto-accepted, plan paths
- Pre-existing test failures
- `Created data:` from ui-verifier, if any
