#!/usr/bin/env python3
# PreToolUse(Bash) guard: block `git commit` whose subject is not `type(scope)[ #id]: subject` (idea from ECC pre-commit quality check).
# Only messages given inline (-m, or a heredoc fed to -m/-F) are checked; editor, -F <file>, -C and --no-edit commits pass.
import json
import re
import sys

from guard_switch import exit_if_off

exit_if_off("COMMITMSG")

COMMIT = re.compile(r"\bgit\s+(?:-C\s+\S+\s+|-c\s+\S+\s+)*commit\b")
HEREDOC = re.compile(r"<<-?\s*(['\"]?)(\w+)\1[^\n]*\n(.*?)\n\s*\2\b", re.S)
QUOTED_M = re.compile(r"(?:^|\s)(?:-[a-zA-Z]*m|--message)(?:\s+|=)(\"(?:[^\"\\]|\\.)*\"|'[^']*')", re.S)
BARE_M = re.compile(r"(?:^|\s)(?:-[a-zA-Z]*m|--message)(?:\s+|=)([^\s\"'$][^\s;&|]*)")
TYPES = "feat|fix|bugfix|hotfix|refactor|perf|test|docs|build|ci|chore|style|revert"
SUBJECT = re.compile(rf"^({TYPES})\([^()\s][^()]*\)!? ?(#\d+ ?)?: \S")
EXEMPT = re.compile(r"^(Merge |Revert \"|fixup! |squash! |amend! )")


def subject_of(cmd):
    tail = cmd[COMMIT.search(cmd).end():]
    if re.search(r"(?:^|\s)(-C|-c|--reuse-message|--reedit-message|--no-edit|--fixup|--squash)\b", tail.split("\n", 1)[0]):
        return None
    m = QUOTED_M.search(tail)
    if m:
        body = m.group(1)[1:-1]
        doc = HEREDOC.search(body)
        text = doc.group(3) if doc else body.replace('\\"', '"')
    elif re.search(r"(?:^|\s)(?:-F|--file)(?:\s+|=)-(?:\s|$)", tail) and HEREDOC.search(tail):
        text = HEREDOC.search(tail).group(3)
    else:
        m = BARE_M.search(tail)
        if not m:
            return None
        text = m.group(1)
    for line in text.splitlines():
        if line.strip():
            return line.strip()
    return ""


cmd = json.load(sys.stdin).get("tool_input", {}).get("command", "")
if not COMMIT.search(cmd):
    sys.exit(0)
subject = subject_of(cmd)
if subject is None or EXEMPT.match(subject) or SUBJECT.match(subject):
    sys.exit(0)
print(
    f"Blocked by guard-commit-msg: commit subject {subject!r} is not `type(scope): subject` "
    "(scope required; a Redmine id goes before the colon: `bugfix(ticket) #21643: ...`). "
    f"Allowed types: {TYPES.replace('|', ', ')}. Fix the message and commit again; "
    "if the user really wants this message, they can rerun with CLAUDE_GUARD_COMMITMSG=off.",
    file=sys.stderr,
)
sys.exit(2)
