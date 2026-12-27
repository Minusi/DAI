"""Install or update DAI in a Git working tree, preserving local policies."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

KIT = Path(__file__).resolve().parent / "kit"
CUSTOM = {".harness/config.toml", ".harness/policies/commit.md"}
MANIFEST = ".harness/installed.json"
HOOKS = ("commit-msg", "prepare-commit-msg")


def digest(data):
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def merge_hooks(current):
    wanted = json.loads((KIT / ".codex/hooks.json").read_bytes())["hooks"]
    config = json.loads(current) if current else {}
    events = config.setdefault("hooks", {})
    for event, groups in wanted.items():
        existing = events.setdefault(event, [])
        command = groups[0]["hooks"][0]["command"]
        matches = [h for group in existing for h in group["hooks"]
                   if h.get("command") == command]
        if len(matches) > 1:
            sys.exit(f"Duplicate DAI command for {event}")
        if not matches:
            existing.extend(groups)
    if current and config == json.loads(current):
        return current
    return (json.dumps(config, ensure_ascii=False, indent=2) + "\n").encode()


def install(root, dry_run):
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=root).decode().strip()

    if not os.path.samefile(root, git("rev-parse", "--show-toplevel")):
        sys.exit("Specify the Git working tree root.")
    hook_dir = (root / git("rev-parse", "--git-path", "hooks")).resolve()
    default = Path(git("rev-parse", "--path-format=absolute", "--git-common-dir")) / "hooks"
    standard = root / ".githooks"
    # Do not redirect Git away from installed LFS or other hooks.
    activate = hook_dir == default.resolve() and not any(
        file.is_file() and not file.name.endswith(".sample") and file.name not in HOOKS
        for file in hook_dir.glob("*")
    ) and not any((hook_dir / name).exists() for name in HOOKS)
    if activate:
        hook_dir = standard
    if hook_dir != default.resolve() and not hook_dir.is_relative_to(root):
        sys.exit(f"External hooks directory. Integrate manually: {hook_dir}")
    if hook_dir.name == "_" and hook_dir.parent.name == ".husky":
        sys.exit("Husky manages this hooks directory. Integrate the two launchers manually.")

    def read(file):
        if file.is_symlink() or file.parent.resolve() != file.parent:
            sys.exit(f"Refusing linked destination: {file}")
        return file.read_bytes() if file.exists() else b""

    previous = json.loads(read(root / MANIFEST) or b'{"files":{}}')["files"]
    managed = {}
    pending = {}
    executable = []
    for source in sorted(KIT.rglob("*")):
        if not source.is_file() or "__pycache__" in source.parts:
            continue
        name = source.relative_to(KIT).as_posix()
        target = root / name
        if name.startswith(".githooks/"):
            target = hook_dir / source.name
            executable.append(target)
        current = read(target)
        data = source.read_bytes().replace(b"\r\n", b"\n")
        if name == ".codex/hooks.json":
            data = merge_hooks(current)
        elif name in CUSTOM:
            if target.exists():
                continue
        else:
            managed[name] = digest(data)
            if target.exists() and digest(current) not in (digest(data), previous.get(name)):
                sys.exit(f"Conflict. Existing file left intact: {target}")
        if current != data:
            pending[target] = data

    for name, lines in {
        ".gitignore": ["/.harness-local/"],
        ".gitattributes": [".githooks/* text eol=lf", ".codex/hooks.json text eol=lf",
                           ".codex/hooks/*.py text eol=lf", ".harness/** text eol=lf"],
    }.items():
        file = root / name
        data = read(file)
        missing = [line.encode() for line in lines if line.encode() not in data.splitlines()]
        if missing:
            sep = b"\r\n" if b"\r\n" in data else b"\n"
            prefix = sep if data and not data.endswith(b"\n") else b""
            pending[file] = data + prefix + sep.join(missing) + sep

    manifest = (json.dumps({"files": managed}, indent=2, sort_keys=True) + "\n").encode()
    if read(root / MANIFEST) != manifest:
        pending[root / MANIFEST] = manifest
    for file, data in pending.items():
        print("write", file)
        if not dry_run:
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(data)
    if not dry_run:
        for file in executable:
            if os.name != "nt":
                file.chmod(file.stat().st_mode | 0o111)
        if activate:
            git("config", "--local", "core.hooksPath", ".githooks")
    print(f"DAI: {len(pending)} files | Git hooks: {hook_dir}")
    print("Check /hooks in a new local Codex session. Run python -I .harness/doctor.py.")


if __name__ == "__main__":
    if sys.version_info < (3, 11):
        sys.exit("Python 3.11+ required")
    parser = argparse.ArgumentParser()
    parser.add_argument("project", type=Path)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    install(args.project.resolve(), args.dry_run)
