"""Worktree-local session data. Diagnostic files store timestamps only."""
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from core.git import changes, git, head

LOCAL = Path(git("rev-parse", "--absolute-git-dir").strip()) / "dai-state"


def path(session):
    key = hashlib.sha256(session.encode()).hexdigest()
    return LOCAL / "sessions" / f"{key}.json"


def read(session):
    file = path(session)
    return json.loads(file.read_text(encoding="utf-8")) if file.is_file() else {}


def begin(session, turn, continuation, verification=None):
    file = path(session)
    file.parent.mkdir(parents=True, exist_ok=True)
    snapshot = read(session)
    if not snapshot or (snapshot["turn"] != turn and not continuation):
        snapshot = {"head": head(), "exclude": list(changes()), "verification": verification}
    snapshot["turn"] = turn
    save(session, snapshot)


def save(session, snapshot):
    file = path(session)
    temp = file.with_suffix(f".{os.getpid()}.tmp")
    temp.write_text(json.dumps(snapshot), encoding="utf-8")
    temp.replace(file)


def record(event):
    directory = LOCAL / "logs"
    directory.mkdir(parents=True, exist_ok=True)
    (directory / event).write_text(datetime.now(timezone.utc).isoformat(), encoding="ascii")
