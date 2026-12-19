---
name: stock-data-repair-sql
description: Use when writing repair SQL for wrong stock data (item_stocks, stock_summaries, transactions, ClickHouse snapshot) that is handed over as text or a sheet, e.g. from /dev-datafix.
category: database
---

# Stock data repair SQL

Hard rules for hand-over repair statements. Generic hand-off rules live in `self-serve-data-check` (Hand-off of mutating SQL); this skill adds the stock-specific coverage.

## Rules

- Run `\d <table>` on every table you touch before writing any SQL. Never write a column name from memory.
- Relative updates only: `quantity = quantity + n` or `quantity = quantity - n`, keyed by primary key. Never set a value read from an earlier query.
- No BEGIN/COMMIT, no SQL comments, one statement per line, one item per sheet row.
- Rebuild the flow per item, warehouse, lot and locator (opening + in - out = closing) and name the location whose balance is off before writing a statement.
- A transfer receipt adds stock to the destination warehouse: check both sides before compensating on either.
- Do not set audit timestamps (`updated_at`, `updated_by`).

## Coverage

Check every one of these and say which ones the repair touches and which it leaves alone:

- `item_stocks`: the per-location rows.
- `stock_summaries` type 1 (per warehouse and item) and type 2 (per lot or locator): update each side with its own delta, then give a SELECT proving the totals match.
- `transactions`: hidden vs delete. Hide a wrong ledger row instead of deleting it unless the user asks for a delete; see the project skill `transactions-hidden-vs-delete`.
- ClickHouse snapshot: a changed balance needs the snapshot delta too; see `clickhouse-snapshot-delta-repair` and `stock-summary-ledger-drift`.
- A balance repair that leaves the ledger off by that amount: say so and ask whether reversing rows are wanted.

## Verify before handing over

- Run the statements on the local prod dump inside `BEGIN; \i <file>; <verification selects>; ROLLBACK;`. The wrapper lives in the run command, never in the file.
- The verification selects must show the corrected quantities per location and matching summary totals.
- A failed verification stops the hand-over: nothing is written to the sheet.
- Ids from a local dump may differ from production: say so once and ask the user to confirm each id on the target.
- State that the statements are not idempotent and give the expected end value per row.
