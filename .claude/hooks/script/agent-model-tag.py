#!/usr/bin/env python3
# PreToolUse(Agent) hook: prefixes the description with the subagent's model so the running-subagent title shows it.
# updatedInput replaces the whole tool input, so every field is copied; any failure exits 0 silently and never blocks the call.
import json
import os
import re
import sys

TYPE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]*(:[A-Za-z0-9_][A-Za-z0-9_.-]*)?")
FAMILY = re.compile(r"opus|sonnet|haiku|fable", re.I)


def short(value):
    match = FAMILY.search(value)
    return match.group(0).lower() if match else value.strip()


def frontmatter_model(path):
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except (OSError, ValueError):
        return ""
    if not lines or lines[0].strip() != "---":
        return ""
    for line in lines[1:]:
        if line.strip() == "---":
            break
        match = re.match(r"^model:\s*(.*)$", line)
        if match:
            return match.group(1).strip().strip("\"'").strip()
    return ""


def plugin_agent_files(plugin, agent, cwd, home):
    with open(os.path.join(home, ".claude", "plugins", "installed_plugins.json"), encoding="utf-8") as f:
        plugins = json.load(f).get("plugins", {})
    entries = [e for key, items in plugins.items() if key.startswith(plugin + "@") for e in items]
    entries.sort(key=lambda e: e.get("projectPath") != cwd)
    return [os.path.join(e["installPath"], "agents", agent + ".md") for e in entries if e.get("installPath")]


def agent_model(subagent_type, cwd, home):
    if not isinstance(subagent_type, str) or ".." in subagent_type or not TYPE.fullmatch(subagent_type):
        return ""
    if ":" in subagent_type:
        plugin, agent = subagent_type.split(":", 1)
        try:
            paths = plugin_agent_files(plugin, agent, cwd, home)
        except (OSError, ValueError, AttributeError, TypeError, KeyError):
            return ""
    else:
        paths = [os.path.join(base, ".claude", "agents", subagent_type + ".md") for base in (cwd, home)]
    return next((m for m in map(frontmatter_model, paths) if m), "")


def resolve(data):
    tool_input = data["tool_input"]
    cwd = data.get("cwd") or os.getcwd()
    home = os.path.expanduser("~")
    explicit = tool_input.get("model")
    model = (
        (explicit if isinstance(explicit, str) else "").strip()
        or agent_model(tool_input.get("subagent_type"), cwd, home)
        or os.environ.get("CLAUDE_CODE_SUBAGENT_MODEL", "").strip()
        or "inherit"
    )
    return short(model)


try:
    data = json.load(sys.stdin)
    tool_input = data.get("tool_input")
    desc = tool_input.get("description") if isinstance(tool_input, dict) else None
    if data.get("tool_name") != "Agent" or not isinstance(desc, str) or not desc or desc.startswith("["):
        sys.exit(0)
    out = json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "allow",
            "updatedInput": {**tool_input, "description": f"[{resolve(data)}] {desc}"},
        }
    })
except Exception:
    sys.exit(0)

print(out)
sys.exit(0)
