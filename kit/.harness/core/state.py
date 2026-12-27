"""Worktree-local session data. Diagnostic files store timestamps only."""
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from core.git import ROOT, changes, git, head

LOCAL = Path(git("rev-parse", "--absolute-git-dir").strip()) / "dai-state"


def path(session):
    key = hashlib.sha256(session.encode()).hexdigest()
    return LOCAL / "sessions" / f"{key}.json"


def read(session):
    file = path(session)
    return json.loads(file.read_text(encoding="utf-8")) if file.is_file() else {}


def fingerprint(files):
    """Identify the precise working and staged versions seen before a failed check."""
    digest = hashlib.sha256()
    digest.update(git("ls-files", "--stage", "-z", "--", *files).encode())
    for name in files:
        item = ROOT / name
        try:
            if item.is_symlink():
                return None
            if not item.exists():
                digest.update(b"deleted")
                continue
            if not item.is_file():
                return None
            with item.open("rb") as stream:
                digest.update(item.stat().st_mode.to_bytes(4, "big"))
                digest.update(hashlib.file_digest(stream, "sha256").digest())
        except OSError:
            return None
    return digest.hexdigest()


def pending(session):
    return LOCAL / "failed" / path(session).name


def remember(session, record, files, checkpoint):
    file = pending(session)
    file.parent.mkdir(parents=True, exist_ok=True)
    write(file, dict(head=record["head"], branch=record.get("branch"),
                     verification=record.get("verification"), files=files, fingerprint=checkpoint))


def resume(session, snapshot):
    file = pending(session)
    if not file.is_file():
        return []
    previous = json.loads(file.read_bytes())
    file.unlink(missing_ok=True)
    if any(previous.get(k) != snapshot[k] for k in ("head", "branch", "verification")):
        return []
    files = previous["files"]
    if set(files) <= set(snapshot["exclude"]) and fingerprint(files) == previous["fingerprint"]:
        return files
    return []


def begin(session, turn, continuation, verification=None):
    file = path(session)
    file.parent.mkdir(parents=True, exist_ok=True)
    snapshot = read(session)
    if not snapshot or (snapshot["turn"] != turn and not continuation):
        snapshot = {"head": head(), "branch": git("branch", "--show-current").strip(),
                    "exclude": list(changes()), "verification": verification}
        snapshot["retry_files"] = resume(session, snapshot)
    snapshot["turn"] = turn
    save(session, snapshot)
    return snapshot


def save(session, snapshot):
    write(path(session), snapshot)


def write(file, snapshot):
    temp = file.with_suffix(f".{os.getpid()}.tmp")
    temp.write_text(json.dumps(snapshot, ensure_ascii=False), encoding="utf-8")
    temp.replace(file)


def record(event):
    directory = LOCAL / "logs"
    directory.mkdir(parents=True, exist_ok=True)
    (directory / event).write_text(datetime.now(timezone.utc).isoformat(), encoding="utf-8")
