"""Move project settings to .dai/ without staging or executing project commands."""
import argparse
from contextlib import ExitStack
from pathlib import Path
import shutil
import subprocess
import sys
import tomllib

from core import settings, state
import deployment
from verification.plan import Plan


def split(source):
    """Keep original TOML text, including comments, quoting and multiline values."""
    main, commit, globals_, tables = [], [], [], []
    pending = statement = ""
    section = None
    target = main
    for line in source.decode("utf-8").splitlines(keepends=True):
        if not statement and (not line.strip() or line.lstrip().startswith("#")):
            pending += line
            continue
        statement += line
        # The complete document was already parsed. An incomplete logical
        # statement here can only need more lines (e.g. an array or string).
        try:
            parsed = tomllib.loads(statement)
        except tomllib.TOMLDecodeError:
            continue
        if statement.lstrip().startswith("["):
            section = next(iter(parsed))
        key = section if section is not None else next(iter(parsed))
        if key == "commit":
            target = commit
        elif key in settings.VERIFICATION_KEYS:
            target = globals_ if section is None else tables
        else:
            target = main
        target.append(pending + statement)
        pending = statement = ""
    if statement:
        raise ValueError("Could not safely split TOML statements")
    target.append(pending)
    return tuple("".join(part).encode() for part in (main, commit, globals_, tables))


def combine(parts):
    result = b""
    for part in parts:
        if not part:
            continue
        if result and not result.endswith(b"\n"):
            result += b"\n"
        result += part
    return result


def prepare(root):
    folder = root / ".dai"
    source = settings.primary(root)
    main = folder / "config.toml"
    extra = folder / "verification.toml"
    commit = folder / "commit.toml"
    paths = (root / ".dai.toml", main, extra, commit)
    for path in (folder, *paths):
        if path.is_symlink() or path.resolve() != path:
            raise ValueError(f"Refusing linked settings: {path}")
    before = {path: path.read_bytes() if path.exists() else None for path in paths}
    original = before[source]
    existing = before[extra]
    config = settings.parse(original, existing, before[commit])
    plan = Plan(config)
    primary, inline, keys, tables = split(original)
    commit_data = combine((before[commit], inline)) if inline else before[commit]
    verification = existing
    if keys or tables:
        # Dotted root assignments must precede any explicit table header.
        verification = combine((keys, existing, tables))
    elif existing is None:
        verification = settings.DEFAULT_VERIFICATION
    result = settings.parse(primary, verification, commit_data)
    if result != config or Plan(result).digest != plan.digest:
        raise ValueError("Migration would change settings or verification trust")
    after = {paths[0]: None, main: primary, extra: verification, commit: commit_data}
    return before, after


def apply(root, before, after):
    folder = root / ".dai"
    changed = [path for path in before if before[path] != after[path]]
    # Keep originals outside automatic temp cleanup, including on a failed rollback.
    backup = state.LOCAL / "migration-backup"
    if backup.exists() or backup.is_symlink():
        raise ValueError(f"Previous migration recovery pending: {backup}")
    backup.mkdir(parents=True)
    try:
        write_and_check(root, folder, backup, before, after, changed)
    except BaseException as error:
        if any(backup.iterdir()):
            raise ValueError(f"Restore incomplete. Recover original settings from {backup}: {error}") from error
        backup.rmdir()
        raise
    for path in changed:
        if before[path] is not None:
            (backup / path.name).unlink()
    backup.rmdir()


def restore(saved, destination):
    if destination.exists() or destination.is_symlink():
        raise ValueError(f"Restore path occupied: {destination}")
    saved.rename(destination)


def write_and_check(root, folder, backup, before, after, changed):
    with ExitStack() as undo:
        if not folder.exists():
            folder.mkdir()
            undo.callback(folder.rmdir)
        for path in changed:
            if before[path] is None:
                continue
            if path.is_symlink() or path.read_bytes() != before[path]:
                raise ValueError(f"Settings changed during migration: {path}")
            saved = backup / path.name
            path.rename(saved)
            undo.callback(restore, saved, path)
        for path in changed:
            if after[path] is None:
                continue
            with path.open("xb") as file:
                undo.callback(path.unlink, missing_ok=True)
                file.write(after[path])
            saved = backup / path.name
            if not saved.exists():
                saved = backup / (".dai.toml" if before[root / ".dai.toml"] is not None else "config.toml")
            if saved.exists():
                shutil.copymode(saved, path)
        policies = folder / "policies"
        if not policies.exists():
            policies.mkdir()
            undo.callback(policies.rmdir)
        expected = settings.parse(after[folder / "config.toml"], after[folder / "verification.toml"],
                                  after[folder / "commit.toml"])
        if settings.load(root) != expected:
            raise ValueError("Migrated settings did not match the preview")
        doctor = Path(__file__).resolve().parents[1] / "doctor.py"
        result = subprocess.run([sys.executable, "-I", str(doctor)], cwd=root)
        if result.returncode:
            raise ValueError("git dai doctor failed. Restoring original settings.")
        undo.pop_all()


def run(root, dry_run):
    before, after = prepare(root)
    if before == after:
        print("DAI settings already use the expanded layout.")
        return
    for path, data in after.items():
        if before[path] != data:
            print("remove" if data is None else "write", path.relative_to(root).as_posix(), flush=True)
    if not (root / ".dai/policies").exists():
        print("mkdir .dai/policies", flush=True)
    if not dry_run:
        apply(root, before, after)
        print("Migrated DAI settings. Review git status. Nothing was staged.")


def command(root, args):
    parser = argparse.ArgumentParser(prog="git dai migrate")
    parser.add_argument("--dry-run", action="store_true")
    options = parser.parse_args(args)
    if options.dry_run:
        return run(root, True)
    try:
        with deployment.exclusive():
            run(root, False)
    except RuntimeError as error:
        raise ValueError(str(error)) from error
