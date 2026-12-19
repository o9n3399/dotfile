#!/usr/bin/env python3
# PreToolUse guard: block Read/Grep/Bash access to secret files (.env, private keys, certificates); .env.example and friends stay readable.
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
# A path inside a .env/ credential directory; only the documented recipes below may name one.
ENV_DIR = re.compile(r"(^|[\s/'\"=`)])\.env(/|$)")
ENV_PATH = r"""["']?(?:[^\s;|&)`$'"]|\$(?!\())*\.env/(?:[^\s;|&)`$'"]|\$(?!\())*["']?"""
ENV_RECIPE = re.compile(
    rf"grep\s+(-E\s+)?'\^\w+='\s+{ENV_PATH}\s*\|\s*cut\s+-d=\s+-f2-\s*\)?\s*(?=$|;|&&|\n|\|\||\))"
    rf"|(^|[;&\n]|&&)\s*(\.|source)\s+{ENV_PATH}\s*(?=$|;|&&|\n)"
)


def in_env_dir(path):
    return any(".env" in os.path.normpath(p).split(os.sep) for p in (path, os.path.realpath(path)))


def block(target):
    print(f"Blocked by guard-sensitive-read: {target} may hold secrets — read variable names from .env.example and code instead", file=sys.stderr)
    sys.exit(2)


data = json.load(sys.stdin)
tool_input = data.get("tool_input", {})

if data.get("tool_name") == "Read":
    path = tool_input.get("file_path", "")
    for p in (path, os.path.realpath(path)):
        if SECRET_FILE.search(" " + os.path.basename(p)) or ".env" in os.path.normpath(p).split(os.sep)[:-1]:
            block(path)
elif data.get("tool_name") == "Grep":
    path = tool_input.get("path", "")
    glob = tool_input.get("glob", "")
    if path and (in_env_dir(path) or SECRET_FILE.search(" " + os.path.basename(path))):
        block(path)
    if glob and (ENV_DIR.search(" " + glob) or SECRET_FILE.search(" " + glob)):
        block(glob)
else:
    cmd = EXCLUDE_FLAG.sub(" ", tool_input.get("command", ""))
    cmd = ENV_RECIPE.sub(" ", cmd)
    for segment in re.split(r"&&|\|\||[;|\n]", cmd):
        match = SECRET_FILE.search(segment) or ENV_DIR.search(segment)
        if match and not (SAFE_GIT.match(segment) and not PATCH_FLAG.search(segment)):
            block(match.group(2) or segment.strip())

sys.exit(0)
