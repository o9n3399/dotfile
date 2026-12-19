---
description: "Build and verify stock repair SQL from a sheet row/range or a Redmine issue, then write it back to the sheet"
model: sonnet
argument-hint: "<sheet-url>[#row|range] | <issue id/URL>"
allowed-tools:
  - Agent
  - AskUserQuestion
  - Skill
  - Read
---

# Dev Datafix Command

Arguments: $ARGUMENTS

## Usage

`/dev-datafix <sheet-url>[#row|range]` or `/dev-datafix <issue id|URL>`

## Execution Contract (non-negotiable)

- Invoke the `stock-data-repair-sql` skill first; its rules bind every statement.
- The command orchestrates only: reading, exploring and writing happen in subagents.
- Never write to the sheet before the local verification passed.
- Never write a hostname, IP or password into a prompt, plan file or the sheet.

## Workflow

### Step 1: Parse

A sheet URL gives the sheet id and an optional row or range (`#row`, `#A5:H9`); a number or Redmine URL is an issue. Anything else: stop and say what is missing.

### Step 2: Read the input

Agent(subagent_type: general-purpose, model: sonnet): for a sheet, read the rows with `python3 -I ~/.claude/skills/sheet-issue-intake/gsheet.py <sheet_id> get '<range>'`, mapping columns by header text, never by position; a subagent cannot ask the user, so return every ambiguous header with its candidate columns instead of guessing. For an issue, read `GET /issues/<id>.json` with journals. Return one item per row: item, warehouse, lot, locator, expected vs actual quantity, note.

When the subagent returns ambiguous headers, ask the user with AskUserQuestion (this command, not a subagent) and pass the chosen mapping to Step 3 and Step 6.

### Step 3: Explore

Agent(subagent_type: general-purpose, model: sonnet): load `stock-data-repair-sql`. Run `\d` on every table first, then rebuild the flow per item, warehouse, lot and locator on the local DB and name the location whose balance is off. Return per item the target ids, the current values and the intended delta.

### Step 4: Write the SQL

Agent(subagent_type: general-purpose, model: sonnet): write `<project root>/.dev-plan/datafix/<slug>.sql` (project root = git toplevel of the repo the data belongs to, e.g. the tst workspace root; slug from the sheet or issue id): bare relative statements, one per line, no BEGIN/COMMIT, no comments. Create the directory if it is missing. Return the file path.

### Step 5: Verify locally

Agent(subagent_type: general-purpose, model: sonnet): on the local prod dump run `BEGIN; \i <file>; <verification selects>; ROLLBACK;` in one psql session with `-v ON_ERROR_STOP=1`. The wrapper stays in the run command, not in the file. Return the before and after quantities per location and the summary totals. Any error or mismatch: stop here, report it, and do not go to Step 6.

### Step 6: Write to the sheet

Agent(subagent_type: general-purpose, model: sonnet): with `gsheet.py <sheet_id> set`, write the statements of each item into its own row, one statement per line in the cell. Read the cells back with `get` and compare. Report the cells written.

### Step 7: Report

Per item: statements, verification result, sheet cells written. Note that the statements are not idempotent, and that the sheet shows the local ids: the user confirms each id on production before running.
