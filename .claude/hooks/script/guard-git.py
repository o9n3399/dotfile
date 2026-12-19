#!/usr/bin/env python3
# PreToolUse guard for git-agent: exit 2 blocks the Bash call and feeds stderr back to the agent.
import json
import os
import re
import shlex
import subprocess
import sys

data = json.load(sys.stdin)
cmd = data.get("tool_input", {}).get("command", "")
cwd = data.get("cwd") or "."


def block(reason):
    print(f"Blocked by guard-git: {reason}", file=sys.stderr)
    sys.exit(2)


if re.search(r"--no-verify\b", cmd):
    block("--no-verify is not allowed; report the failing hook instead")

ASSIGN = re.compile(r"([A-Za-z_]\w*)=(['\"]?)([^\s'\"]*)\2")
PREFIX = re.compile(r"((?:[A-Za-z_]\w*=\S*\s+)+)\S")
CD = re.compile(r"(?:cd|pushd|popd)(?:\s+(['\"]?)([^\s'\"]+)\1)?")
CD_WORD = re.compile(r"\b(?:cd|pushd|popd)\b")
GIT_ENV = re.compile(r"\bGIT_(?:DIR|WORK_TREE|COMMON_DIR)\b")
SAFE_VERBS = {"stash", "log", "show", "diff", "grep", "reflog"}
VALUE_OPTS = {"-c", "--namespace", "--super-prefix", "--config-env"}
REPO_OPTS = {"--git-dir", "--work-tree"}
MOVE_VERBS = {"checkout", "switch", "reset", "rebase", "worktree", "bisect"}
SHELLS = {"sh", "bash", "zsh", "dash", "ksh"}
MAIN_REF = re.compile(r"(?:refs/)?(?:heads/)?(?:main|master)")
GIT_CONFIG_ENV = re.compile(r"\bGIT_CONFIG\w*")
READ_ONLY_VERBS = {"status", "log", "show", "diff", "rev-parse", "rev-list", "fetch", "ls-remote", "cherry", "merge-base"}
READ_ONLY_SUBS = {("remote", "get-url"), ("worktree", "list"), ("stash", "list")}
BUILTIN_VERBS = {
    "add", "am", "apply", "archive", "bisect", "blame", "branch", "bundle", "cat-file", "check-attr", "check-ignore",
    "checkout", "cherry", "cherry-pick", "clean", "clone", "commit", "commit-tree", "config", "count-objects",
    "describe", "diff", "diff-files", "diff-index", "diff-tree", "difftool", "fetch", "for-each-ref", "format-patch",
    "fsck", "gc", "grep", "hash-object", "help", "init", "log", "ls-files", "ls-remote", "ls-tree", "maintenance",
    "merge", "merge-base", "mergetool", "mv", "name-rev", "notes", "pack-refs", "prune", "pull", "push",
    "range-diff", "read-tree", "rebase", "reflog", "remote", "repack", "replace", "reset", "restore", "rev-list",
    "rev-parse", "revert", "rm", "shortlog", "show", "show-branch", "show-ref", "sparse-checkout", "stash", "status",
    "submodule", "switch", "symbolic-ref", "tag", "update-index", "update-ref", "verify-commit", "version",
    "whatchanged", "worktree", "write-tree",
}
CONFIG_READ = {"--get", "--get-all", "--get-regexp", "--get-urlmatch", "-l", "--list"}
CONFIG_ALWAYS_BLOCKED = {"--rename-section", "--remove-section", "-e", "--edit"}
CONFIG_WRITE = CONFIG_ALWAYS_BLOCKED | {"--unset", "--unset-all", "--add", "--replace-all"}
PROTECTED_KEY = re.compile(r"alias\..+|remote\..+\.(?:push|mirror)|push\..+|branch\..+\.(?:merge|remote)|include.*", re.I)
EDITOR_KEY = re.compile(r"core\.editor=[\w./-]+")
UNSAFE_CHARS = re.compile(r"[$`{]")


def split_segments(text):
    segs, cur, quote, i = [], [], None, 0
    while i < len(text):
        c = text[i]
        if quote:
            cur.append(c)
            if c == "\\" and quote == '"' and i + 1 < len(text):
                i += 1
                cur.append(text[i])
            elif c == quote:
                quote = None
        elif c == "\\" and i + 1 < len(text):
            cur.append(text[i:i + 2])
            i += 1
        elif c in "'\"":
            quote = c
            cur.append(c)
        elif c == "#" and (not cur or cur[-1].isspace()):
            i = text.find("\n", i)
            if i < 0:
                break
            continue
        elif c in ";|\n" or (c == "&" and text[i - 1:i] != ">" and text[i + 1:i + 2] != ">"):
            segs.append("".join(cur).strip())
            cur = []
        else:
            cur.append(c)
        i += 1
    segs.append("".join(cur).strip())
    return [s for s in segs if s]


def resolve(raw, base, known):
    path = re.sub(r"\$(\w+)|\$\{(\w+)\}", lambda v: known.get(v.group(1) or v.group(2), v.group(0)), raw)
    path = os.path.expanduser(os.path.expandvars(path))
    if "$" in path:
        return None
    if os.path.isabs(path):
        return path
    return base and os.path.join(base, path)


def parse_git(tokens, i, workdir, known):
    repo, raw, lost, cvals, config = workdir, None, False, set(), []
    while i < len(tokens) and tokens[i].startswith("-"):
        t = tokens[i]
        if t == "-c" and i + 1 < len(tokens):
            config.append(tokens[i + 1])
        elif t.startswith(("-c", "--config-env")):
            config.append(t if t.startswith("--") else t[2:])
        if t == "-C" and i + 1 < len(tokens):
            raw = tokens[i + 1]
            repo = resolve(raw, repo, known)
            cvals.add(i + 1)
            i += 1
        elif t.split("=", 1)[0] in REPO_OPTS:
            raw, lost = t, True
            if "=" not in t:
                i += 1
        elif t in VALUE_OPTS:
            i += 1
        i += 1
    return (None if lost else repo), raw, i, cvals, config


def read_only(verb, rest):
    return verb in READ_ONLY_VERBS or (verb, rest[0] if rest else None) in READ_ONLY_SUBS or (verb == "branch" and "--show-current" in rest)


def editor_continue(verb, rest, config):
    return (verb in ("cherry-pick", "merge", "rebase") and "--continue" in rest and bool(config)
            and all(EDITOR_KEY.fullmatch(c) for c in config) and not GIT_CONFIG_ENV.search(cmd))


def config_write_blocked(rest):
    args = set(rest)
    if args & CONFIG_READ and not args & CONFIG_WRITE:
        return False
    return bool(args & CONFIG_ALWAYS_BLOCKED) or any(PROTECTED_KEY.fullmatch(t) for t in rest if not t.startswith("-"))


def targets_main(arg):
    if arg in ("--all", "--mirror"):
        return True
    return not arg.startswith("-") and bool(MAIN_REF.fullmatch(arg.lstrip("+").rsplit(":", 1)[-1]))


def strict_main_push(segments):
    segs, known = list(segments), {}
    while segs and (a := ASSIGN.fullmatch(segs[0])) and a.group(3).startswith("/") and not UNSAFE_CHARS.search(a.group(3)):
        if a.group(1) in known:
            return None
        known[a.group(1)] = a.group(3)
        segs.pop(0)
    try:
        toks = [shlex.split(s) for s in segs]
    except ValueError:
        return None
    if not toks:
        return None
    if toks[-1][-1:] == ["2>&1"]:
        toks[-1] = toks[-1][:-1]

    def path_of(raw):
        if not all(n in known for n in re.findall(r"\$\{?(\w+)", raw)) or re.search(r"[`{]", raw):
            return None
        return resolve(raw, None, known)

    last = toks[-1]
    if len(last) != 6 or last[:2] != ["git", "-C"] or last[3:] != ["push", "origin", "HEAD:main"]:
        return None
    path = path_of(last[2])
    for t in toks[:-1]:
        if t[:2] != ["git", "-C"] or len(t) < 4 or t[3] not in ("rev-parse", "log", "status") or path_of(t[2]) != path:
            return None
        if any(UNSAFE_CHARS.search(x) for x in t[4:]):
            return None
    return path


def parse_actions(segments):
    assigned, prefixed = {}, set()
    for s in segments:
        if a := ASSIGN.fullmatch(s):
            assigned[a.group(1)] = assigned.get(a.group(1), 0) + 1
        if p := PREFIX.match(s):
            prefixed.update(re.findall(r"([A-Za-z_]\w*)=", p.group(1)))
    known, workdir, cds, pulled, moved, actions = {}, cwd, 0, False, False, []
    for s in segments:
        if a := ASSIGN.fullmatch(s):
            name, _, value = a.groups()
            if assigned[name] == 1 and name not in prefixed and "$" not in value and "`" not in value:
                known[name] = value
        elif (c := CD.fullmatch(s)) or (not s.startswith("git") and CD_WORD.search(s)):
            cds += 1
            plain = c and c.group(2) and c.group(2) != "-" and cds == 1
            workdir = resolve(c.group(2), workdir, known) if plain else None
        else:
            try:
                orig = shlex.split(s)
            except ValueError:
                orig = []
                if re.search(r"\bgit\b", s) and re.search(r"\b(?:push|commit)\b", s):
                    block("could not parse the git command; write one plain git command per call")
            tokens = [re.sub(r"^\$?[({]+", "", t) for t in orig]
            if tokens:
                tokens[-1] = tokens[-1].rstrip(")}")
            first = next((t for t in tokens if not re.fullmatch(r"[A-Za-z_]\w*=.*", t)), "")
            if re.search(r"\bgit\b", cmd) and (
                first == "eval"
                or (os.path.basename(first) in SHELLS and any(re.fullmatch(r"-[A-Za-z]*c[A-Za-z]*", t) for t in tokens))
                or (first == "xargs" and "git" in tokens)
            ):
                block("eval, sh -c, bash -c and xargs git are not allowed; write the plain git command")
            # a renamed or copied git binary is not recognized: this guards against mistakes, it is not a sandbox
            gi = next((k for k, t in enumerate(tokens) if os.path.basename(t) == "git"), None)
            if gi is None:
                if re.search(r"\bgit\b.*\bpush\b", s):
                    block("could not parse the git command; write one plain git command per call")
                continue
            repo, raw, vi, cvals, config = parse_git(tokens, gi + 1, workdir, known)
            if GIT_ENV.search(cmd):
                repo = None
            verb, rest = (tokens[vi], tokens[vi + 1:]) if vi < len(tokens) else (None, [])
            message = set()
            if verb == "commit":
                message = {k + 1 for k in range(vi + 1, len(orig)) if re.fullmatch(r"-[A-Za-z]*m|--message", orig[k])}
                message |= {k for k in range(vi + 1, len(orig)) if orig[k].startswith("--message=")}
            checked = range(gi + 1, len(orig) if verb in ("commit", "push") else min(vi + 1, len(orig)))
            if any(UNSAFE_CHARS.search(orig[k]) for k in checked if k not in cvals | message):
                block("git commands may not contain $, backticks or braces except a leading NAME=/abs/path variable used as -C; "
                      "write literal values")
            if verb is not None and verb not in BUILTIN_VERBS:
                block(f"unknown git verb {verb} (possible alias); use a built-in git command")
            if verb == "config" and config_write_blocked(rest):
                block("git config may not set alias.*, remote.*.push, remote.*.mirror, push.*, branch.*.merge, "
                      "branch.*.remote or include* keys")
            if (config or GIT_CONFIG_ENV.search(cmd)) and not read_only(verb, rest) and not editor_continue(verb, rest, config):
                block("-c, --config-env and GIT_CONFIG* are only allowed on read-only git commands")
            if verb in MOVE_VERBS:
                moved = True
            if verb == "pull":
                pulled = pulled or "--ff-only" in rest
            elif verb in ("commit", "push"):
                if moved:
                    block("checkout, switch, reset, rebase, worktree or bisect before a commit or push in the same command; "
                          "run them as separate calls")
                actions.append((verb, repo, raw or "(cd, pushd or GIT_DIR)", rest, pulled))
            elif verb not in SAFE_VERBS and any(re.search(r"\b(?:push|commit)\b", t) for t in tokens[gi + 1:] if not t.startswith("-")):
                block("could not tell whether this git command pushes or commits; write the plain "
                      "git -C /abs/worktree push|commit form")
    return actions


if re.search(r"\bgit\b", cmd) and re.search(r"(?:\$\(|`)\s*(?:[^§)]*[;&|]\s*)?git\b", cmd):
    block("git inside command substitution or backticks is not allowed; write plain git commands")

SEGMENTS = split_segments(cmd)
ACTIONS = parse_actions(SEGMENTS)
for verb, repo, raw, _, _ in ACTIONS:
    if repo is None:
        block(f"could not resolve the repo path {raw}; write the literal worktree path: git -C /abs/worktree {verb} ...")


def git_out(repo, *args, timeout=10):
    return subprocess.run(["git", "-C", repo or ".", *args], capture_output=True, text=True, timeout=timeout)


def behind_upstream(repo):
    if git_out(repo, "rev-parse", "--abbrev-ref", "@{u}").returncode != 0:
        return 0
    try:
        if git_out(repo, "fetch", "-q", timeout=30).returncode != 0:
            return 0
    except subprocess.TimeoutExpired:
        return 0
    out = git_out(repo, "rev-list", "--count", "HEAD..@{u}").stdout.strip()
    return int(out) if out.isdigit() else 0


commits = [a for a in ACTIONS if a[0] == "commit"]
for _, repo, _, _, synced in commits:
    n = 0 if synced else behind_upstream(repo)
    if n:
        block(f"{repo} is {n} commit(s) behind its upstream. Sync before committing (git-agent Step 2: "
              "`git stash push -u` if dirty, `git pull --ff-only` or `--rebase` if you have local commits, `git stash pop`); "
              "it is allowed even when the brief says \"Do NOT run git pull\". On a conflict, do not commit: report it.")


if commits and re.search(r"co-authored-by", cmd, re.I):
    block("Co-Authored-By lines are not allowed in commit messages")

for _, repo, _, _, _ in commits:
    if git_out(repo, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip() in ("main", "master"):
        block("committing on main/master is not allowed; run `git switch -c <type>/<slug>` first")

pushes = [a for a in ACTIONS if a[0] == "push"]
if pushes and re.search(r"(\s--force(-with-lease)?\b|\s-f\b|\s\+\S)", cmd):
    block("force push is not allowed")
for _, push_repo, _, args, _ in pushes:
    if any(targets_main(t) for t in args):
        detached = git_out(push_repo, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip() == "HEAD"
        if len(ACTIONS) != 1 or strict_main_push(SEGMENTS) != push_repo or not detached:
            block("pushing to main/master is only allowed as the single command `git -C /abs/worktree push origin HEAD:main` "
                  "from a detached /dev-pick worktree; write the literal worktree path")
        continue
    branch = git_out(push_repo, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    if branch in ("main", "master"):
        block(f"current branch is {branch}; create a feature branch first")

if re.search(r"\bgit\s+(reset\s+--hard|clean\s+-\w*f|branch\s+-D)\b", cmd):
    block("destructive git command is not allowed")

sys.exit(0)
