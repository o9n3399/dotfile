import os
import sys

OFF_VALUES = {"off", "0", "false", "no"}
# Read on every hook call, so a long-running session picks it up without a restart (env vars are fixed at process start).
OFF_FILE = os.path.expanduser("~/.claude/hooks/guard-off")


def exit_if_off(name):
    """Let a guard be disabled per session or per project, e.g. CLAUDE_GUARD_SECRETS=off in a test repo's settings env."""
    if os.environ.get(f"CLAUDE_GUARD_{name}", "").strip().lower() in OFF_VALUES:
        sys.exit(0)
    try:
        with open(OFF_FILE) as f:
            if name in {line.strip().upper() for line in f}:
                sys.exit(0)
    except OSError:
        pass
