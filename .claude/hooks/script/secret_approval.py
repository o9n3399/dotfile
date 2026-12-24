# Per-session memory of the secret files the user approved, one file per entry so parallel hooks need no lock.
import hashlib
import json
import os
import shutil
import tempfile
import time

ROOT = os.path.expanduser("~/.cache/claude-secret-approval")
STALE_SECONDS = 7 * 24 * 3600


def _digest(value):
    return hashlib.sha256(value.encode("utf-8", "surrogatepass")).hexdigest()


def _valid(*ids):
    return all(isinstance(i, str) and i for i in ids)


def _session_dir(session_id):
    return os.path.join(ROOT, _digest(session_id))


def _entry(session_id, kind, key):
    return os.path.join(_session_dir(session_id), f"{kind}-{_digest(key)}.json")


def _write(path, value):
    directory = os.path.dirname(path)
    os.makedirs(ROOT, mode=0o700, exist_ok=True)
    os.makedirs(directory, mode=0o700, exist_ok=True)
    handle, temp = tempfile.mkstemp(dir=directory)
    with os.fdopen(handle, "w") as f:
        json.dump(value, f)
    os.replace(temp, path)


def _read(path):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def add_pending(session_id, tool_use_id, paths):
    if not _valid(session_id, tool_use_id):
        return
    clean_stale()
    try:
        _write(_entry(session_id, "pending", tool_use_id), {"paths": paths})
    except OSError:
        pass


def promote(session_id, tool_use_id):
    if not _valid(session_id, tool_use_id):
        return
    pending = _entry(session_id, "pending", tool_use_id)
    data = _read(pending)
    paths = data.get("paths") if isinstance(data, dict) else None
    if not isinstance(paths, list) or not _valid(*paths):
        return
    try:
        for path in paths:
            _write(_entry(session_id, "approved", path), path)
        os.remove(pending)
    except OSError:
        pass


def is_approved(session_id, path):
    return _valid(session_id, path) and _read(_entry(session_id, "approved", path)) == path


def end_session(session_id):
    if _valid(session_id):
        shutil.rmtree(_session_dir(session_id), ignore_errors=True)


def clean_stale():
    try:
        with os.scandir(ROOT) as entries:
            for entry in entries:
                if entry.is_dir(follow_symlinks=False) and time.time() - entry.stat().st_mtime > STALE_SECONDS:
                    shutil.rmtree(entry.path, ignore_errors=True)
    except OSError:
        pass
