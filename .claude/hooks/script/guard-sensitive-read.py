#!/usr/bin/env python3
# Secret guard: asks before touching a .env file and remembers approved files for the session; Read/Grep/Bash on private
# keys and certificates stay blocked; .env.example and friends stay readable. Modes (argv[1]): none = PreToolUse,
# block = PreToolUse that never asks, record = PostToolUse(Failure), end = SessionEnd.
import fnmatch
import glob
import json
import os
import re
import shlex
import sys

import secret_approval
from guard_switch import exit_if_off

exit_if_off("SECRETS")

KEY_FILE = re.compile(r"(^|[\s/'\"=])([\w.-]+\.(pem|key|p12|pfx|jks)|id_(rsa|ed25519|ecdsa))(?=$|[\s'\";|&)])")
ENV_FILE = re.compile(r"(^|[\s/'\"=<>@{,:])(\.env(\.(?!example\b|sample\b|template\b)[\w.-]+|\.(?=[*?\[{]))?)(?=$|[\s'\";|&)<>*?\[{},])")
# A variable glued in front of the name, e.g. $D.env.
ENV_AFTER_VARIABLE = re.compile(r"\$\{?\w*\}?\.env(?!\w)")
# Exclusion flags name secret files only to skip them, e.g. grep --exclude=.env or rg -g '!*.pem'.
EXCLUDE_FLAG = re.compile(r"--exclude(-dir)?=\S+|--exclude(-dir)?\s+\S+|(-g|--glob)[=\s]+['\"]?!\S+")
# Git commands that stage, commit or list a secret file without printing its contents (a deploy repo tracks .env.stg).
SAFE_GIT = re.compile(r"^\s*git\s+(-C\s+\S+\s+)?(add|commit|rm|mv|status|ls-files|check-ignore|restore\s+--staged|log|diff\s+(--cached\s+)?--(stat|name-only|name-status))\b")
# Flags that make those commands print file contents, or take a message from a file.
PATCH_FLAG = re.compile(
    r"\s(-p|--patch|-u|-U\d*|--unified|--patch-with-[\w-]+|--word-diff|--color-words|--cc|-L|-W|--function-context"
    r"|-v+|--verbose|-F|--file|-t|--template|--pathspec-from-file|--output)(?=\s|=|$)|\s-[LFU](?=\S)"
)
UNSAFE_GIT_TEXT = re.compile(r"\$\(|`|<|>(?!&\d)")
# Quoted or escaped text and comments, to tell a literal < or > from a redirect.
QUOTED = re.compile(r"""(?<![^\s;&|()])#[^\n]*|\\.|'[^']*'|"(?:\\.|[^"\\])*"|`""", re.DOTALL)
# Constructs whose quoting QUOTED cannot follow.
NESTED_QUOTING = re.compile(r"<<|\$'|\$\(|`")
NO_REDIRECT = str.maketrans("<>", "__")
# A jq object field such as {env:.env} reads a JSON key, not a file.
JQ_FIELD = re.compile(r"""([{,]\s*\w+:\s*)\.env(?=\s*[,}])""")
# Deeper globs can take longer than the hook timeout, or exhaust recursion, so they are not expanded.
MAX_GLOB_PARTS = 2
COMMAND_SPLIT = re.compile(r"(&&|\|\||(?<![<>&])&(?![>&])|[;|\n])")
# A path inside a .env/ credential directory; the documented recipes below never ask.
ENV_DIR = re.compile(r"(^|[\s/'\"=`)<>@{,:])\.env(/|$)")
ENV_PATH = r"""["']?(?:[^\s;|&)`$'"]|\$(?!\())*\.env/(?:[^\s;|&)`$'"]|\$(?!\())*["']?"""
ENV_RECIPE = re.compile(
    rf"grep\s+(-E\s+)?'\^\w+='\s+{ENV_PATH}\s*\|\s*cut\s+-d=\s+-f2-\s*\)?\s*(?=$|;|&&|\n|\|\||\))"
    rf"|(^|[;&\n]|&&)[^\S\n]*(\.|source)\s+{ENV_PATH}[^\S\n]*(?=$|;|&&|\n)"
)


OPERATORS = "();<>|&\n"
SEPARATORS = set(";|&()\n")
PLAIN_PATH = re.compile(r"(~/)?[\w@%+,./-]+")
SUBSTITUTION = re.compile(r"\$\(|`|<\(|>\(|<<")
# Words that change where a relative path points, or that run it somewhere else.
INDIRECT = {
    "cd", "chdir", "pushd", "popd", "chroot", "nsenter", "su", "sudo", "ln", "find", "fd", "fdfind", "xargs", "parallel",
    "eval", "ssh", "scp", "rsync", "sh", "bash", "zsh", "dash", "ksh", "fish",
}
CONTAINER_TOOLS = {"docker", "podman", "kubectl"}
CONTAINER_ACTIONS = {"exec", "run", "cp"}
SCOPE_FLAGS = ("-C", "-g", "--glob", "--iglob", "--include")
RECORD_CALL = re.compile(r"guard-sensitive-read\.py['\"]?\s+['\"]?record\b")
EDIT_TOOLS = {"Write", "Edit", "MultiEdit"}
GLOB_CHARS = re.compile(r"[*?\[{]")
EXPANDED_CHARS = re.compile(r"[*?\[\]{},@]")
QUOTED_OPERATOR = re.compile(r"""(['"])[;&|()\n]*\1|\\[;&|()]""")
# Commands that may mention the approval state or record mode because they cannot write or run it.
MENTION_COMMANDS = {"rg", "grep", "head", "tail", "wc"}
MENTION_GIT = {"add", "commit", "diff", "grep", "log", "status"}
WRITING_FLAGS = ("--pre", "--output", "--open-files-in-pager", "-O")
# shlex costs seconds per megabyte and a hook that times out does not block, so longer commands are never tokenized.
SHORT_COMMAND = 20_000
# The start of a glob that could expand to .env, e.g. .* or .en?
ENV_GLOB_START = re.compile(r"(^|[\s/=<>@{,:])\.(en?)?[*?\[{]")


def real(path):
    try:
        return os.path.realpath(path)
    except (OSError, ValueError):
        return path


def is_key(path):
    return bool(KEY_FILE.search(" " + os.path.basename(path)))


def is_env(path):
    parts = os.path.normpath(path).split(os.sep)
    return bool(ENV_FILE.search(" " + parts[-1])) or ".env" in parts[:-1]


def names_env(text):
    text = JQ_FIELD.sub(r"\1", text)
    return bool(ENV_FILE.search(text) or ENV_DIR.search(text) or ENV_AFTER_VARIABLE.search(text))


def split_backticks(cmd):
    return QUOTED.sub(lambda m: m[0].replace("`", " ") if m[0][0] in "`\"" else m[0], cmd)


def braces(word):
    match = re.search(r"\{([^{},]*,[^{}]*)\}", word)
    if not match:
        return [word]
    options = match[1].split(",")
    if len(options) ** word.count("{") > 64:
        return [re.sub(r"\{[^{}]*\}", "*", word)]
    return [w for o in options for w in braces(word[:match.start()] + o + word[match.end():])]


def part_names_env(part):
    # A bare * or ** would match every name, so only a part that spells something counts.
    return part.startswith((".", "*")) and bool(part.strip("*")) and any(
        fnmatch.fnmatchcase(name, part) for name in (".env", ".env.stg")
    )


def glob_names_env(pattern):
    return not pattern.startswith("!") and any(
        part_names_env(part) for expanded in braces(pattern) for part in expanded.split("/")
    )


# Shell globs that reach an existing env file without spelling its name, e.g. .e* or .[e]nv.
def glob_hits_env(pattern, cwd):
    for expanded in braces(pattern):
        if not GLOB_CHARS.search(expanded):
            continue
        parts = expanded.split("/")
        if sum(bool(GLOB_CHARS.search(p)) for p in parts) > MAX_GLOB_PARTS:
            # A shell wildcard matches a leading dot only when the dot is written.
            if any(p.startswith(".") and part_names_env(p) for p in parts):
                return True
        elif any(is_env(real(m)) for m in glob.glob(os.path.join(glob.escape(cwd), os.path.expanduser(expanded)))):
            return True
    return False


def in_state_dir(path):
    root = real(secret_approval.ROOT)
    return path == root or path.startswith(root + os.sep)


def block(target):
    print(f"Blocked by guard-sensitive-read: {target} may hold secrets — read variable names from .env.example and code instead", file=sys.stderr)
    sys.exit(2)


def block_self_approval():
    print("Blocked by guard-sensitive-read: only the user approves access to secret files; leave the approval state alone", file=sys.stderr)
    sys.exit(2)


# Both checks return (targets, unresolved): real paths to approve, or names to show when they cannot be pinned down.
def check_file(tool, tool_input, cwd):
    path = tool_input.get("path" if tool == "Grep" else "file_path") or (cwd if tool == "Grep" else "")
    glob_filter = tool_input.get("glob", "") if tool == "Grep" else ""
    if not path:
        return [], False
    joined = os.path.join(cwd, os.path.expanduser(path))
    resolved = real(joined)
    forms = (os.path.normpath(joined), resolved)
    env = any(map(is_env, forms))
    if tool in EDIT_TOOLS:
        if in_state_dir(resolved):
            block_self_approval()
        if any(map(is_key, forms)) and not env:
            return [], False
    elif any(map(is_key, forms)):
        block(path)
    elif KEY_FILE.search(" " + glob_filter):
        block(glob_filter)
    targets = [resolved] if env else []
    unresolved = env and os.path.isdir(resolved)
    if not glob_filter.startswith("!") and (names_env(" " + glob_filter) or glob_names_env(glob_filter)):
        return targets or [glob_filter], True
    return targets, unresolved


def tokenize(cmd):
    lexer = shlex.shlex(cmd.replace("\\\n", ""), posix=True, punctuation_chars=OPERATORS)
    lexer.whitespace = " \t\r"
    lexer.whitespace_split = True
    lexer.commenters = ""
    return list(lexer)


def split_commands(tokens):
    commands = [[]]
    for token in tokens:
        if set(token) <= SEPARATORS:
            commands.append([])
        else:
            commands[-1].append(token)
    return commands


def only_mentions(tokens):
    def harmless(command):
        if not command:
            return True
        name, rest = command[0], command[1:]
        if any(w.startswith(WRITING_FLAGS) for w in rest):
            return False
        return name in MENTION_COMMANDS or name == "git" and bool(rest) and rest[0] in MENTION_GIT

    return all(map(harmless, split_commands(tokens)))


def check_bash(cmd, cwd):
    mentions = "claude-secret-approval" in cmd or bool(RECORD_CALL.search(cmd))
    joined_lines = cmd.replace("\\\n", "")
    stripped = ENV_RECIPE.sub(" ", EXCLUDE_FLAG.sub(" ", joined_lines))
    parts = COMMAND_SPLIT.split(stripped)
    # Same length as stripped, so each part is found at the same offset. A removed flag could have taken a quote along.
    masked = stripped
    if stripped == joined_lines and not NESTED_QUOTING.search(stripped):
        masked = QUOTED.sub(lambda m: m[0] if m[0].startswith("#") else m[0].translate(NO_REDIRECT), stripped)
    offset = 0
    for index, part in enumerate(parts):
        end = offset + len(part)
        safe = SAFE_GIT.match(part) and not PATCH_FLAG.search(part) and not UNSAFE_GIT_TEXT.search(masked[offset:end])
        if index % 2 == 0 and safe:
            parts[index] = ""
        offset = end
    segments = parts[::2]
    for segment in segments:
        match = KEY_FILE.search(segment)
        if match:
            block(match.group(2))

    # A live backtick runs what follows it, so it must not stick to a file name.
    kept = split_backticks("".join(parts))
    if len(cmd) > SHORT_COMMAND:
        if "claude-secret-approval" in kept or RECORD_CALL.search(kept) or in_state_dir(real(cwd)):
            block_self_approval()
        bare = re.sub(r"""['"\\]""", "", kept)
        if names_env(bare) or ENV_GLOB_START.search(bare) or is_env(cwd + os.sep + "x"):
            return [".env"], True
        return [], False
    try:
        tokens, readable = tokenize(kept), True
    except ValueError:
        tokens, readable = kept.split(), False
    words = {os.path.basename(t) for t in tokens}
    unresolved = (
        not readable
        or bool(SUBSTITUTION.search(cmd) or QUOTED_OPERATOR.search(kept))
        or bool(words & INDIRECT or words & CONTAINER_TOOLS and words & CONTAINER_ACTIONS)
    )

    def locate(word):
        return os.path.join(cwd, os.path.expanduser(word) if word.startswith("~/") else word)

    targets = []
    touches_state = False
    elsewhere = False
    for command in split_commands(tokens):
        for index, token in enumerate(command):
            value = token.removeprefix("--env-file=")
            path = locate(value)
            resolved = real(path)
            touches_state = touches_state or in_state_dir(resolved)
            exists = os.path.exists(path)
            if exists and (KEY_FILE.search(" " + value) or is_key(resolved)):
                block(value)
            assigned = token.partition("=")[2]
            if (
                token.startswith(SCOPE_FLAGS)
                or assigned and os.path.isdir(locate(assigned))
                # A leading "." is the source command, not a directory argument.
                or index and token and os.path.isdir(path)
            ):
                elsewhere = True

            named = names_env(" " + value) or bool(re.match(r"-[A-Za-z]\.env", value))
            quoted = f"'{value}'" in cmd or f'"{value}"' in cmd
            if not (named or exists and is_env(resolved) or not quoted and glob_hits_env(value, cwd)):
                continue
            plain = PLAIN_PATH.fullmatch(value)
            if (
                not plain
                or EXPANDED_CHARS.search(value)
                or value.startswith("-")
                or value.endswith("/")
                or os.path.isdir(path)
            ):
                unresolved = True
            targets.append(resolved if plain else ".env")

    if (mentions or touches_state) and not (
        readable and not SUBSTITUTION.search(cmd) and ">" not in cmd and only_mentions(tokens)
    ):
        block_self_approval()
    if not targets and (names_env(kept) or any(map(names_env, segments))):
        return [".env"], True
    return targets, bool(targets) and (unresolved or elsewhere)


def ask(tool, targets, unresolved):
    action = "run command" if tool == "Bash" else "edit" if tool in EDIT_TOOLS else "read"
    scope = (
        "The exact files cannot be determined, so this is asked every time."
        if unresolved
        else "If approved, these files are not asked about again in this session."
    )
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "ask",
            "permissionDecisionReason": f"guard-sensitive-read: {action} {', '.join(targets)}. May hold secrets. {scope}",
        }
    }))


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    data = json.load(sys.stdin)
    session_id = data.get("session_id")
    tool_use_id = data.get("tool_use_id")

    if mode == "record":
        if data.get("hook_event_name") in ("PostToolUse", "PostToolUseFailure"):
            secret_approval.promote(session_id, tool_use_id)
        return
    if mode == "end":
        secret_approval.end_session(session_id)
        return

    tool = data.get("tool_name")
    tool_input = data.get("tool_input", {})
    cwd = data.get("cwd") or os.getcwd()
    try:
        if tool == "Bash":
            targets, unresolved = check_bash(tool_input.get("command", ""), cwd)
        else:
            targets, unresolved = check_file(tool, tool_input, cwd)
    except Exception:
        # A crashed hook does not block the call.
        text = " ".join(map(str, tool_input.values()))
        if ".env" not in text and not ENV_GLOB_START.search(text):
            raise
        targets, unresolved = [".env"], True

    targets = list(dict.fromkeys(targets))
    if targets and mode == "block":
        block(", ".join(targets))
    if not unresolved:
        targets = [t for t in targets if not secret_approval.is_approved(session_id, t)]
    if not targets:
        return
    if not unresolved:
        secret_approval.add_pending(session_id, tool_use_id, targets)
    ask(tool, targets, unresolved)


main()
