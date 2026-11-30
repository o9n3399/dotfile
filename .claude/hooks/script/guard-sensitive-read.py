#!/usr/bin/env python3
# PreToolUse guard: block Read/Bash access to secret files (.env, private keys, certificates); .env.example and friends stay readable.
import json
import os
import re
import sys

from guard_switch import exit_if_off

exit_if_off("SECRETS")

SECRET_FILE = re.compile(r"(^|[\s/'\"=])(\.env(\.(?!example\b|sample\b|template\b)[\w.-]+)?|[\w.-]+\.(pem|key|p12|pfx|jks)|id_(rsa|ed25519|ecdsa))(?=$|[\s'\";|&)])")
# Exclusion flags name secret files only to skip them, e.g. grep --exclude=.env or rg -g '!*.pem'.
EXCLUDE_FLAG = re.compile(r"--exclude(-dir)?=\S+|--exclude(-dir)?\s+\S+|(-g|--glob)[=\s]+['\"]?!\S+")
# Git commands that stage, commit or list a secret file without printing its contents (a deploy repo tracks .env.stg).
SAFE_GIT = re.compile(r"^\s*git\s+(-C\s+\S+\s+)?(add|commit|rm|mv|status|ls-files|check-ignore|restore\s+--staged|log|diff\s+(--cached\s+)?--(stat|name-only|name-status))\b")
PATCH_FLAG = re.compile(r"\s(-p|--patch|-u)(\s|$)")


def block(target):
    print(f"Blocked by guard-sensitive-read: {target} may hold secrets — read variable names from .env.example and code instead", file=sys.stderr)
    sys.exit(2)


data = json.load(sys.stdin)
tool_input = data.get("tool_input", {})

if data.get("tool_name") == "Read":
    path = tool_input.get("file_path", "")
    if SECRET_FILE.search(" " + os.path.basename(path)):
        block(path)
else:
    cmd = EXCLUDE_FLAG.sub(" ", tool_input.get("command", ""))
    for segment in re.split(r"&&|\|\||[;|\n]", cmd):
        match = SECRET_FILE.search(segment)
        if match and not (SAFE_GIT.match(segment) and not PATCH_FLAG.search(segment)):
            block(match.group(2))

sys.exit(0)
