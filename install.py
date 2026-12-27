"""Install or update DAI in a Git working tree, preserving local policies."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

KIT = Path(__file__).resolve().parent / "kit"
sys.dont_write_bytecode = True
sys.path.insert(0, str(KIT / ".harness"))
from core import settings
from updates import development_digest, release
from github_release import DEVELOPMENT, repository
from dai_stdio import configure_utf8

ALIAS = '!python -I "$(git rev-parse --git-common-dir)/dai/run.py"'
EVENTS = ("UserPromptSubmit", "Stop")


def digest(data):
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def merge_hooks(current, agent):
    if agent == "codex":
        wanted = json.loads((KIT / ".codex/hooks.json").read_bytes())["hooks"]
    else:
        wanted = {event: [{"hooks": [{"type": "command", "command": "git dai hook",
                                      "timeout": 30}]}] for event in EVENTS}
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


def install(root, dry_run, agents, github=None):
    try:
        version = release(KIT.parent)
    except (OSError, ValueError) as error:
        sys.exit(f"Invalid DAI release: {error}")

    def git(*args):
        return subprocess.check_output(["git", *args], cwd=root).decode().strip()

    if not os.path.samefile(root, git("rev-parse", "--show-toplevel")):
        sys.exit("Specify the Git working tree root.")
    common = Path(git("rev-parse", "--path-format=absolute", "--git-common-dir")).resolve()
    hooks = (root / git("rev-parse", "--git-path", "hooks")).resolve()
    if hooks != common / "hooks" and not hooks.is_relative_to(root):
        sys.exit(f"External hooks directory. Integrate manually: {hooks}")
    if hooks.name == "_" and hooks.parent.name == ".husky":
        sys.exit("Husky manages this directory. Integrate the two launchers manually.")
    alias = git("config", "--default", "", "--get", "alias.dai")
    if alias and alias != ALIAS:
        sys.exit("Conflict: Git alias dai is already taken.")
    runtime = common / "dai"
    manifest = runtime / "installed.json"

    def read(file):
        if file.is_symlink() or file.parent.resolve() != file.parent:
            sys.exit(f"Refusing linked destination: {file}")
        return file.read_bytes() if file.exists() else b""

    previous = json.loads(read(manifest) or b"{}")
    managed, pending = {}, {}

    def plan(target, data, key=None):
        current = read(target)
        if key:
            managed[key] = digest(data)
            if target.exists():
                actual = digest(current)
                if actual not in (managed[key], previous.get(key)):
                    sys.exit(f"Conflict. Existing file left intact: {target}")
                # Preserve the clone's checkout EOL for the tracked Python launcher.
                # Git's shell hooks must still be written with LF shebangs.
                if key == ".codex/hooks/commit.py" and actual == managed[key]:
                    return
        if current != data:
            pending[target] = data

    try:
        primary = settings.primary(root)
        folder = root / ".dai"
        extra, commit = folder / "verification.toml", folder / "commit.toml"
        if primary.exists():
            config = settings.load(root)
        else:
            general = (KIT / ".dai/config.toml").read_bytes()
            plan(primary, general)
            if not extra.exists():
                plan(extra, settings.DEFAULT_VERIFICATION)
            config = settings.parse(general, read(extra), read(commit))
        if "commit" not in config:
            if commit.exists():
                sys.exit("Missing [commit] in .dai/commit.toml")
            plan(commit, (KIT / ".dai/commit.toml").read_bytes())
        policies = folder / "policies"
        create_policies = primary.parent == folder and (commit.exists() or commit in pending)
        if create_policies and (policies.is_symlink() or policies.resolve() != policies
                                or (policies.exists() and not policies.is_dir())):
            sys.exit(f"Invalid policies directory: {policies}")
        pre_commit = config.get("verification", {}).get("scope") == "all"
    except (ValueError, AttributeError) as error:
        sys.exit(f"Invalid DAI settings: {error}")

    for source in sorted(KIT.rglob("*")):
        if not source.is_file() or "__pycache__" in source.parts:
            continue
        name = source.relative_to(KIT).as_posix()
        data = source.read_bytes().replace(b"\r\n", b"\n")
        if name.startswith(".harness/"):
            plan(runtime / name.removeprefix(".harness/"), data, name)
        elif name.startswith(".githooks/"):
            if source.name != "pre-commit" or pre_commit or name in previous:
                plan(hooks / source.name, data, name)
        elif name == ".codex/hooks/commit.py" and "codex" in agents:
            plan(root / name, data, name)

    for agent, name in (("codex", ".codex/hooks.json"), ("claude", ".claude/settings.json")):
        if agent in agents:
            file = root / name
            plan(file, merge_hooks(read(file), agent))
    plan(manifest, (json.dumps(managed, indent=2, sort_keys=True) + "\n").encode())
    origin = KIT.parent / "REPOSITORY"
    if origin.exists():
        packaged = repository(origin.read_text(encoding="utf-8").strip())
        if github and github != packaged:
            sys.exit("Repository does not match this release package.")
        github = packaged
    info = {"version": version, "agents": sorted(set(agents))}
    if github:
        info["repository"] = repository(github)
    else:
        info["source"] = str(KIT.parent)
        if version == DEVELOPMENT:
            info["source_digest"] = development_digest(KIT.parent)
    plan(runtime / "update.json", (json.dumps(info, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))

    # Retire only files previously installed in the private runtime. Agent
    # settings, shared hooks and files outside the manifest are never removed.
    obsolete = {}
    for key in sorted(previous.keys() - managed.keys()):
        if not key.startswith(".harness/"):
            continue
        relative = key.removeprefix(".harness/")
        file = runtime / relative
        if (not relative or any(p in ("", ".", "..") for p in relative.split("/"))
                or ":" in relative or "\\" in relative or not file.is_relative_to(runtime)
                or relative in ("installed.json", "update.json") or file in pending):
            sys.exit(f"Invalid previous runtime path: {key}")
        data = read(file)
        if file.exists():
            if digest(data) != previous[key]:
                sys.exit(f"Conflict. Edited obsolete file left intact: {file}")
            obsolete[file] = data
    for file, data in obsolete.items():
        print("remove", file)
        if not dry_run:
            if read(file) != data:
                sys.exit(f"Conflict. File changed during update: {file}")
            file.unlink()

    if create_policies and not policies.exists():
        print("mkdir", policies)
        if not dry_run:
            policies.mkdir(parents=True)
    for file, data in pending.items():
        print("write", file)
        if not dry_run:
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(data)
    if not dry_run:
        if os.name != "nt":
            for name in managed:
                if not name.startswith(".githooks/"):
                    continue
                file = hooks / Path(name).name
                file.chmod(file.stat().st_mode | 0o111)
        if not alias:
            git("config", "--local", "alias.dai", ALIAS)
    print(f"DAI {version}: {len(pending) + len(obsolete)} files | Git hooks: {hooks}")
    print("Review agent hooks, then run git dai doctor.")


if __name__ == "__main__":
    configure_utf8()
    if sys.version_info < (3, 11):
        sys.exit("Python 3.11+ required")
    parser = argparse.ArgumentParser()
    parser.add_argument("project", type=Path)
    parser.add_argument("--agent", action="append", choices=["codex", "claude", "generic"])
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--github", metavar="OWNER/REPO", type=repository)
    args = parser.parse_args()
    install(args.project.resolve(), args.dry_run, args.agent or ["codex"], args.github)
