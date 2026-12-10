#!/usr/bin/env python3
# Stop/SubagentStop hook: warn (never block) when lines added to JS/TS source files in this turn contain console.log
# (idea from ECC stop:check-console-log). Only added lines are checked, so old console.log calls in a touched file stay quiet.
import json
import os
import re
import subprocess
import sys

from guard_switch import exit_if_off

exit_if_off("CONSOLELOG")

SOURCE = re.compile(r"\.(ts|tsx|mts|cts|js|jsx|mjs|cjs)$")
SKIP = re.compile(r"(\.d\.ts|\.(spec|test)\.[cm]?[jt]sx?)$|/(scripts?|node_modules|dist)/")
EDIT_TOOLS = {"Edit", "Write", "MultiEdit"}
CONSOLE = re.compile(r"^\+(?!\s*(//|\*|/\*)).*\bconsole\.(log|debug)\(")
MAX_REPORTED = 15


def is_user_prompt(entry):
    if entry.get("type") != "user" or entry.get("isMeta"):
        return False
    content = entry.get("message", {}).get("content")
    if isinstance(content, str):
        return True
    return isinstance(content, list) and not any(isinstance(c, dict) and c.get("type") == "tool_result" for c in content)


def edited_files(transcript, whole_run):
    try:
        with open(transcript) as f:
            entries = [json.loads(line) for line in f if line.strip()]
    except (OSError, json.JSONDecodeError):
        return set()
    files = set()
    for entry in reversed(entries):
        if not whole_run and is_user_prompt(entry):
            break
        if entry.get("type") != "assistant":
            continue
        for block in entry.get("message", {}).get("content", []) or []:
            if isinstance(block, dict) and block.get("type") == "tool_use" and block.get("name") in EDIT_TOOLS:
                path = (block.get("input") or {}).get("file_path", "")
                if SOURCE.search(path) and not SKIP.search(path) and os.path.exists(path):
                    files.add(os.path.realpath(path))
    return files


def added_console_lines(path):
    d = os.path.dirname(path)
    git = ["git", "-C", d]
    try:
        tracked = subprocess.run(git + ["ls-files", "--error-unmatch", path], capture_output=True, timeout=10).returncode == 0
        if tracked:
            out = subprocess.run(git + ["diff", "-U0", "HEAD", "--", path], capture_output=True, text=True, timeout=10).stdout
        else:
            with open(path, errors="replace") as f:
                out = "".join("+" + line for line in f)
    except (OSError, subprocess.TimeoutExpired):
        return []
    hits, line_no = [], 1
    for line in out.splitlines():
        hunk = re.match(r"^@@ -\S+ \+(\d+)", line)
        if hunk:
            line_no = int(hunk.group(1))
            continue
        if line.startswith("+") and not line.startswith("+++"):
            if CONSOLE.search(line):
                hits.append((line_no, line[1:].strip()))
            line_no += 1
    return hits


data = json.load(sys.stdin)
subagent = data.get("hook_event_name") == "SubagentStop"
transcript = data.get("agent_transcript_path") if subagent else data.get("transcript_path")
cwd = data.get("cwd") or os.getcwd()
found = []
for path in sorted(edited_files(transcript or "", whole_run=subagent)):
    for line_no, text in added_console_lines(path):
        found.append(f"{os.path.relpath(path, cwd)}:{line_no} {text[:120]}")
if found:
    more = f"\n… and {len(found) - MAX_REPORTED} more" if len(found) > MAX_REPORTED else ""
    msg = "console.log added in source files this turn (remove it or use the project's Logger):\n" + "\n".join(found[:MAX_REPORTED]) + more
    print(json.dumps({"systemMessage": msg}))
sys.exit(0)
