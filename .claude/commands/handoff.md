---
description: "Write a handoff file so a fresh claude can continue after an account switch · [note]"
argument-hint: "[note]"
allowed-tools:
  - Read
  - Write
  - Bash(ls *)
  - Bash(mkdir -p *)
  - Bash(git status *)
  - Bash(git -C * status *)
  - Bash(git -C * check-ignore *)
  - Bash(git branch *)
---

# Handoff Command

Write the working context of this session to `<root>/.dev-plan/handoff.md` so a fresh claude session (no owning account, so no account chooser) can continue.

## Steps

1. Resolve `<root>`: the nearest directory upward from the cwd that holds `.dev-plan` or `.git` (file or dir), found with `ls -d` while walking up; if none, the cwd. Run `mkdir -p <root>/.dev-plan`.
2. Gather the current plan: the latest `.dev-plan/*.md` except `handoff.md`, with its unchecked `- [ ]` steps.
3. Gather `git status --short` for each repo touched in this session.
4. Overwrite `<root>/.dev-plan/handoff.md`, concise, with these sections:
   - Goal / task
   - Plan: path and unchecked steps
   - Decisions made
   - Files changed (git status per repo)
   - Commands/tests run and last results
   - Open questions
   - Next step (exact)
   - User note: `$ARGUMENTS` (omit when empty)
5. Never write tokens, passwords, `.env` values or credential file contents.
6. If `<root>` is a git repo, run `git -C <root> check-ignore -q .dev-plan/handoff.md`; when it fails, warn the user that `.dev-plan/handoff.md` is not gitignored and must not be committed.
7. End with: quit this session, then run `csw --handoff` (or `cswh`).
