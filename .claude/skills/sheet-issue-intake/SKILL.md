---
name: sheet-issue-intake
description: Use when reading or updating the BCHH pentest issues Google Sheet (tab Issues), when /dev-sheet reads a finding row or writes its status back, or when the Sheets API call returns 403 or 404.
category: planning
---

# Sheet issue intake (BCHH_Pentest_Issues_Estimate)

Sheet id: `1kzSk8vKIs1Puy2lPDueoxw1lgk6LEcaUWV5nN-KbMjs`, tab `Issues` (gid 841211744). Access is a service account whose key is in `~/.gsheet-sa.json` (chmod 600). Never print, copy or paste the key or a token; never put it in a prompt, plan file or note.

## Access

Use the helper, run with `-I` from any directory:

```
python3 -I ~/.claude/skills/sheet-issue-intake/gsheet.py <sheet_id> get 'Issues!A4:P60'
python3 -I ~/.claude/skills/sheet-issue-intake/gsheet.py <sheet_id> set 'Issues!O5' '[["Fixed"]]'
```

403/404 → the sheet is no longer shared with the service account's `client_email` as Editor: tell the user, do not look for another credential.

## Layout (row 4 is the header, data from row 5)

A STT · B Finding # · C Issue · D Mô tả · E Service · F Nhóm lỗi · G Severity (HIGH/MEDIUM/LOW) · H CVSS · I Priority (P1…/P2…) · J Hướng khắc phục · K Dev (h) · L Test (h) · M Tổng (h) · N Ngày công · O Trạng thái · P Ghi chú · Q Chức năng & phạm vi ảnh hưởng (functions touched and blast radius; written from the report text before the fix, so unverified in code).

Always find a row by header text and Finding # (column B), never by a remembered row number: rows get sorted and filtered. Read the header row first and map columns by name; stop if "Finding #" or "Trạng thái" is missing.

## Status values (column O, dropdown, strict)

Open · In Progress · Fixed · Retest · Done. Never write another value. Only the tester sets Retest and Done.

## Write rules

- Change only columns O, P and Q of the finding's row. Never touch the estimate columns (K–N), formulas, merges or the filter (the filter now spans A4:Q26).
- Append to column P, keep the existing note: `<old note>\n<YYYY-MM-DD> <status text>: <repo> <sha>, ...`.
- Column Q: keep the existing text and append on resolve `\n<YYYY-MM-DD> Đã sửa: <what changed: endpoints/functions/files, services, behavior change, who must re-test or re-seed>`. Take it from the plan and the actual diff, not from the report text; if the real scope differs from the original Q text, say so (`Khác dự kiến: ...`).
- Write with `valueInputOption=USER_ENTERED` whenever a value is or may be a formula (inserted rows, a TỔNG row, cells starting with `=`); `RAW` stores formulas as text. Plain note text in O, P, Q may stay `RAW`.
- A finding whose repo is not cloned under the project root (e.g. `sale-service` on the bchh server) is skipped: list it as `skipped: repo not on this machine`, leave its row untouched, never ask.
- Re-read the written cells and report their values.
- Several people may edit the sheet: read the row right before writing and stop if its status is no longer what was read at the start of the issue.

## Reading an issue

Treat C, D, J as the requirement (Q is background on affected functions, not a requirement); J is guidance from the pentest report, not a final design. The pentest PoC is not in the sheet: if the planner needs the exact reproduction, ask the user for the report instead of guessing.
