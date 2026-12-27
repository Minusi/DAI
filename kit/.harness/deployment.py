"""Stage a verified runtime, preserve the installed one until its replacement passes."""
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from tempfile import TemporaryDirectory

RUNTIME = Path(__file__).resolve().parent
STORE = RUNTIME.parent / "dai-updates"
BACKUP = STORE / "previous"
PREFIX = ".harness/"


@contextmanager
def exclusive():
    """The OS releases this nonblocking lock even if the updater is interrupted."""
    STORE.mkdir(exist_ok=True)
    with (STORE / "lock").open("a+b") as handle:
        handle.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise RuntimeError("Another DAI update is in progress") from error
        yield


SESSION_IDLE_LIMIT = 24 * 60 * 60


def busy():
    common = RUNTIME.parent
    trees = [common, *(common / "worktrees").glob("*")]
    # Abandoned turns must not block updates forever. Leave snapshots intact.
    cutoff = time.time() - SESSION_IDLE_LIMIT
    for tree in trees:
        for session in (tree / "dai-state/sessions").glob("*.json"):
            try:
                if session.stat().st_mtime >= cutoff:
                    return True
            except FileNotFoundError:
                continue
    return False


def digest(data):
    return sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def inspect_runtime(runtime):
    manifest = json.loads((runtime / "installed.json").read_bytes())
    actual = {}
    for file in runtime.rglob("*"):
        if file.is_symlink():
            raise ValueError("Unexpected link in DAI runtime")
        if file.is_file():
            name = file.relative_to(runtime).as_posix()
            if name not in ("installed.json", "update.json"):
                actual[PREFIX + name] = digest(file.read_bytes())
    if actual != {k: v for k, v in manifest.items() if k.startswith(PREFIX)}:
        raise ValueError("Conflict: installed DAI files were edited. Review them before updating.")
    return manifest


def candidate(files, current, info, version):
    manifest = {k: v for k, v in current.items() if not k.startswith(PREFIX)}
    for name, expected in manifest.items():
        if digest(files.get("kit/" + name, b"")) != expected:
            raise ValueError("Launcher changed. Review the release and reinstall manually.")
    data = {}
    for path, content in files.items():
        if path.startswith("kit/" + PREFIX) and path != "kit/.harness/config.toml":
            name = path.removeprefix("kit/" + PREFIX)
            if name.lower() in ("installed.json", "update.json"):
                raise ValueError("Unexpected update metadata in archive")
            data[name] = content
            manifest[PREFIX + name] = digest(content)
    if not {"run.py", "updates.py", "doctor.py", "core/commit.py", "adapters/events.py"} <= data.keys():
        raise ValueError("Incomplete DAI runtime")
    data["installed.json"] = json.dumps(manifest, indent=2, sort_keys=True).encode() + b"\n"
    data["update.json"] = json.dumps(dict(info, version=version), indent=2, ensure_ascii=False).encode("utf-8") + b"\n"
    return data


def activate(root, data=None):
    """Called under exclusive(). Only the Git-private runtime moves."""
    if busy():
        raise RuntimeError("Active DAI sessions. Retry after they finish.")
    with TemporaryDirectory(dir=STORE) as temp:
        staged = Path(temp) / "new"
        if data is None:
            inspect_runtime(BACKUP)
            shutil.copytree(BACKUP, staged)
        else:
            for name, content in data.items():
                file = staged / name
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_bytes(content)
        inspect_runtime(staged)
        # Keep the old runtime outside the temporary directory until recovery is complete.
        saved = STORE / "recover"
        if saved.exists():
            raise RuntimeError(f"Previous recovery pending at {saved}")
        RUNTIME.rename(saved)
        try:
            staged.rename(RUNTIME)
            check = subprocess.run([sys.executable, "-I", str(RUNTIME / "doctor.py")], cwd=root,
                                   capture_output=True, timeout=6)
            if check.returncode:
                raise RuntimeError("New runtime failed git dai doctor")
            if BACKUP.exists():
                BACKUP.rename(Path(temp) / "older")
            saved.rename(BACKUP)
        except BaseException:
            if RUNTIME.exists():
                RUNTIME.rename(Path(temp) / "failed")
            saved.rename(RUNTIME)
            raise
