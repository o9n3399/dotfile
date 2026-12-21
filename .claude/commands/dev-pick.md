---
description: "Cherry-pick issue commits onto staging|demo|uat|main in a worktree · -p tst|bchh: one project · --push: push after pick (default no push) · --notion: track pushed picks on Notion"
model: sonnet
argument-hint: "<issue-id>... <branch> [-p project] [--push] [--notion]"
allowed-tools:
  - Bash
  - Agent
  - Skill
  - AskUserQuestion
---

# Dev Pick Command

Arguments: $ARGUMENTS

## Usage

`/dev-pick <issue-id>... <branch> [-p <project>] [--push] [--notion]`

| Argument | Meaning |
|----------|---------|
| `<issue-id>...` | One or more Redmine ids (`20626`, `#20626`). Commits are matched by `#<id>` in the message. Required. |
| `<branch>` | Target: `staging`, `demo`, `uat` or `main`. Required. |
| `-p <project>` | Scan only `tst` or `bchh`. Default: both. |
| `--push` | Push the target branch after a clean pick, with the skill's ahead-list check. Default: no push. |
| `--notion` | After a push, upsert each pushed issue into the Notion Deploy Tracking database (Step 5). Needs `--push`. |

Examples:

- `/dev-pick 20626 staging`: pick, no push.
- `/dev-pick 20626 20627 demo -p tst`: two issues, tst only.
- `/dev-pick 20626 staging --push`: pick and push.
- `/dev-pick 20626 main -p tst --push`: pick onto main and push.
- `/dev-pick 20626 main -p tst --push --notion`: pick onto main, push, record the deploy on Notion.

## Execution Contract (non-negotiable)

- Never `git switch`/`checkout` a live tree and never tell the git-agent to; all picking happens in a worktree from `origin/<branch>`.
- Never include `ALLOW_PUSH=true` unless `--push` is in the arguments.
- Conflicts follow the Promote conflict rule of `/dev-redmine` Step 7: conflicted doc files (`*.md`) keep the target's version (`git rm` when the target lacks them); a conflicted `package-lock.json` keeps the target's lock and runs `npm install --package-lock-only --ignore-scripts`, or is removed when the target deleted it; when only these conflict, continue the pick; anything else → `cherry-pick --abort` (or `reset --hard` in the worktree after a `--no-commit` pick), list the files, stop. This command runs no tests, so a pick with a regenerated lock is never pushed, even under `--push`: report `lockfile regenerated` and the worktree path for a test run first. Never resolve a source-file conflict.
- `main` is prod: Step 2b and the user's answer come before any chain commit is picked. Every push line in a brief uses the literal absolute worktree path printed by `git worktree add`, never `$W`, `~` or `cd <path> &&`.
- Skip `docs(...)` commits of the issue (doc-only commits stay on develop); list them as skipped.
- Target branch must be one of `staging`, `demo`, `uat`, `main`. Anything else (including `develop`, `master`): stop and say so.

## Workflow

### Step 1: Parse

Issue ids are the numeric tokens, the branch is the one of `staging|demo|uat|main`, `-p <project>` is optional, `--push` is optional. If the ids or the branch are missing, stop and say what is missing.

### Step 2: Find what is missing

Run once: `"$HOME/script/issue-branch" --fetch --missing <branch> --pick <ids> [-p <project>]`.

- A repo whose develop cell is `local` has unpushed commits; list it as skipped, do not pick it.
- If nothing is missing, report that and stop.

### Step 2b: Prerequisite chain (only for `main`)

Per repo and per picked sha, run with Bash (read-only): `git -C <repo> log --oneline --no-merges --cherry-pick --right-only origin/main...<sha>~1 -- <files of sha>`. Drop the picked shas and `docs(...)` commits from the result. All empty → go to Step 3.

A non-empty chain → one AskUserQuestion naming each repo and its chain commits:

- `Skip repos with a missing chain, pick the rest (Recommended)`
- `Pick the chain`: chain oldest first, then the issue shas, same worktree
- `Pick only the issue commits`: may conflict
- `Stop`

Pass the answer to Step 3: a skipped repo is listed as skipped and gets no brief.

### Step 3: Brief the git-agent

Invoke the `git-branch-promotion` skill first, then use the Agent tool (one call covering every repo, never one agent per repo: it loops over the repos in order, and a repo with a conflict stays unpushed while the others go on):

- subagent_type: git-agent
- prompt: repo path, branch, the `cherry-pick` shas from Step 2 (oldest first), the worktree recipe from the skill (`git cherry origin/<branch> <sha>` check first, worktree from `origin/<branch>`, one pick per commit), the verbatim sync block from the skill, and the conflict rule above. Without `--push`, stop after the picks and report the worktree path and `git log origin/<branch>..HEAD --oneline`. With `--push`, also add the skill's ahead-list stop-and-ask step and the staging push skeleton. For `main`, also state that the user named `main` in `/dev-pick`, so these worktree cherry-picks are the git-agent's allowed `main` exception; include the `git fetch -q origin` + `git log origin/main..HEAD --oneline` ahead-list check, and the push line `git -C <literal absolute worktree path> push origin HEAD:main` (exactly this line, no `ALLOW_PUSH=true` prefix or other words on the command line; the brief itself carries the exact token `ALLOW_PUSH=true` as text), with the path copied from the `git worktree add` output (never `$W`, `~` or `cd`), plus the Step 2b chain commits when the user chose `Pick the chain`.

### Step 4: Report

Per repo: picked shas, skipped (already applied or local-only), conflicts, worktree path. Add a `Notion` column under `--notion`. Remind the user that typecheck and tests on the worktree are not run by this command.

### Step 5: Track on Notion (only with `--notion`)

Skipped without `--push`. Per issue with at least one repo pushed in this run (conflicts, local-only and skipped issues get no row). Agent(subagent_type: general-purpose, model: sonnet, prompt: "Upsert Redmine #<id> into the Notion database `1498eabe-33c9-4214-8745-e86f1457b475` (Deploy Tracking). Use the `mcp__notion__*` tools; if they return 401 or cannot see the database, call the REST API with curl through `zsh -ic` and `Authorization: Bearer $NOTION_TOKEN`, `Notion-Version: 2022-06-28` — never print or echo the token. Find the row whose `Redmine Link` contains `/issues/<id>`; update it if found, else create one. Fields: `Issue` (title) = subject from `GET /issues/<id>.json`; `Redmine Link` = issue URL without query string; `Redmine Status` = the status from that same call; `Project` (select) = <project>, empty if none fits; `Services` (multi_select) = union of the existing values and <service dir names of the pushed repos, web repo as `web`>; `Environment` (multi_select) = union of the existing values and the branches pushed in this run mapped staging→stg, demo→demo, uat→uat, main→prod, sorted dev, stg, demo, uat, prod (other values last); `Deploy Date` = today; `Status` = `Deployed` when every picked repo pushed, else `Failed`; `Notes` = commit shas per repo and branch, appended to the existing text, each rich-text item at most 2000 chars; drop any \"<env> pending\" text for an environment now deployed. Leave `Deployed By` and `Deploy ID` untouched. Report created/updated, the page URL and the final Environment and Services.").

A Notion failure is reported in the summary and never stops the batch; the code is already pushed.
