"""Local manual updates and throttled, authenticated GitHub release checks."""
import json
from pathlib import Path
import subprocess
import sys
import time
from urllib.error import HTTPError

import deployment as deploy
from core.integrity import digest
from github_release import DEVELOPMENT, GitHub, number, release_number, repository

METADATA = deploy.RUNTIME / "update.json"
CACHE = deploy.STORE / "check.json"
HOLD = deploy.STORE / "hold"
REINSTALL = "Run python -I <DAI>/install.py <project-root> with the original --agent options."


def metadata():
    try:
        info = json.loads(METADATA.read_bytes())
        number(info["version"])
        if "repository" in info:
            repository(info["repository"])
        return info
    except (OSError, ValueError, TypeError, KeyError) as error:
        raise ValueError(f"Cannot read DAI update metadata. {REINSTALL}") from error


def options():
    from core.commit import CONFIG
    config = CONFIG.get("update", {})
    mode = config.get("mode", "auto")
    channel = config.get("channel", "stable")
    pin = config.get("version") if channel == "pinned" else None
    hours = config.get("check_interval_hours", 6)
    if mode not in ("auto", "notify", "manual", "disabled") or channel not in ("stable", "preview", "pinned"):
        raise ValueError("Unknown DAI update mode or channel")
    if type(hours) is not int or hours < 1:
        raise ValueError("check_interval_hours must be a positive integer")
    if channel == "pinned":
        release_number(pin)
    return mode, channel, pin, hours * 3600


def release(source):
    version = (source / "VERSION").read_text(encoding="utf-8").strip()
    number(version)
    return version


def development_digest(source):
    """Track installable source changes even when VERSION stays fixed."""
    files = [source / "install.py", *sorted((source / "kit").rglob("*"))]
    contents = {file.relative_to(source).as_posix(): digest(file.read_bytes())
                for file in files if file.is_file() and "__pycache__" not in file.parts}
    return digest(json.dumps(contents, sort_keys=True).encode())


def versions(report=False):
    try:
        info = json.loads(METADATA.read_bytes())
        installed = info["version"]
        number(installed)
        source = Path(info["source"])
        agents = info["agents"]
        if not source.is_absolute() or not isinstance(agents, list) or not agents or any(
            agent not in ("codex", "claude", "generic") for agent in agents
        ):
            raise ValueError("Invalid update metadata")
        if report:
            print(f"Installed: {installed}\nSource: {source}")
        if not (source / "install.py").is_file():
            raise ValueError("Cannot find DAI install.py")
        latest = release(source)
        changed = (installed == latest == DEVELOPMENT
                   and info.get("source_digest") != development_digest(source))
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ValueError(f"DAI update check unavailable: {error}. {REINSTALL}") from error
    if report:
        print(f"Latest: {latest}")
    return installed, latest, source, agents, changed


def local_update(root, dry_run):
    try:
        installed, latest, source, agents, changed = versions()
    except ValueError as error:
        sys.exit(str(error))
    if latest == installed and not changed:
        print(f"DAI {installed} is up to date.")
        return
    if number(latest) < number(installed):
        sys.exit(f"Source {latest} is older than installed {installed}. Refusing downgrade.")
    command = [sys.executable, "-I", str(source / "install.py"), str(root)]
    for agent in agents:
        command.extend(["--agent", agent])
    if dry_run:
        command.append("--dry-run")
    target = "development changes" if changed else f"{installed} -> {latest}"
    print(f"{'Preview' if dry_run else 'Update'} DAI {target} from {source}", flush=True)
    subprocess.run(command, check=True)


def cached(info, channel, pin):
    try:
        record = json.loads(CACHE.read_bytes())
        if record["key"] == [info["repository"], channel, pin]:
            return record
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return {}


def message(installed, latest, changed=False):
    if changed:
        return "DAI development changes available. Manual update: git dai update"
    if latest and number(latest) > number(installed):
        return f"DAI {installed} -> {latest} available. Manual update: git dai update"
    return ""


def notice(report=False):
    """Read local status only. Never access the network during a Git commit."""
    try:
        info = metadata()
        mode, channel, pin, _ = options()
        if mode == "disabled":
            if report:
                print(f"Installed: {info['version']}\nUpdates disabled")
            return ""
        changed = False
        if "repository" not in info:
            installed, latest, _, _, changed = versions(report)
        else:
            installed = info["version"]
            record = cached(info, channel, pin)
            latest = record.get("latest")
            if report:
                print(f"Installed: {installed}\nGitHub: {info['repository']}\nChannel: {channel} ({mode})")
                print(f"Latest (cached): {latest or 'unknown'}")
                if record.get("notice"):
                    print(record["notice"])
                if record.get("error"):
                    print(f"[WARN] Last update check: {record['error']}")
        if mode in ("auto", "notify") or report:
            return message(installed, latest, changed)
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
        if report:
            return f"[WARN] {error}"
    return ""


def report():
    if status := notice(report=True):
        print(status)


def automatic_candidate(channel, installed, candidates):
    """Select from newest to oldest. Development builds require explicit migration."""
    if installed == DEVELOPMENT:
        return None
    old = number(installed)
    for item in candidates:
        new = release_number(item["tag_name"][1:])
        if new <= old:
            break
        if channel == "preview":
            if old[0] == new[0]:
                return item
        elif old[:2] == new[:2] and old[3] == new[3] == 3 and not item.get("prerelease"):
            # Stable and pinned installations only accept final patch updates automatically.
            return item
    return None


def remote(root, info, *, auto=False, check=False, dry_run=False):
    mode, channel, pin, interval = options()
    if mode == "disabled":
        if auto:
            return ""
        raise ValueError("DAI updates are disabled")
    if auto and mode == "manual":
        return ""
    installed = info["version"]
    now = int(time.time())
    record = cached(info, channel, pin)
    if auto and (0 <= now - record.get("at", -interval) < interval or deploy.busy()):
        return message(installed, record.get("latest"))
    client = GitHub(info["repository"])
    record = {"key": [client.repo, channel, pin], "at": now}
    try:
        candidates = client.candidates(channel, pin)
        item = candidates[0]
        latest = item["tag_name"][1:]
        record["latest"] = latest
        new, old = number(latest), number(installed)
        if new <= old:
            if not auto and not check and new < old:
                raise ValueError("Refusing downgrade. Use git dai rollback for the previous installation.")
            return "" if auto else f"DAI {installed} is up to date (release {latest})."
        status = message(installed, latest)
        if check or (auto and mode != "auto"):
            return status
        if auto:
            item = automatic_candidate(channel, installed, candidates)
            if item is None:
                return status
        target = item["tag_name"][1:]
        if auto and HOLD.exists() and HOLD.read_text(encoding="utf-8").strip() == target:
            return status
        manifest = deploy.inspect_runtime(deploy.RUNTIME)
        files = client.package(item)
        data = deploy.candidate(files, manifest, info, target)
        if dry_run:
            changed = [name for name, contents in data.items()
                       if not (deploy.RUNTIME / name).exists() or (deploy.RUNTIME / name).read_bytes() != contents]
            return f"Preview DAI {installed} -> {target}: " + ", ".join(sorted(changed))
        deploy.activate(root, data)
        HOLD.unlink(missing_ok=True)
        result = f"Updated DAI {installed} -> {target}."
        if target != latest:
            result += "\n" + message(target, latest)
        return result
    except HTTPError as error:
        # /latest also returns 404 before the first publication. Keep failed
        # downloads, pinned lookups and explicit installs as errors.
        if (error.code == 404 and installed == DEVELOPMENT and channel == "stable"
                and "latest" not in record and (auto or check)):
            record["notice"] = "No accessible GitHub release. Check publication and repository access."
            return "" if auto else record["notice"]
        record["error"] = f"GitHub HTTP {error.code}"
        if error.code == 404:
            raise ValueError("No accessible GitHub release. Check publication, channel and repository access.") from error
        raise
    except Exception as error:
        record["error"] = type(error).__name__
        raise
    finally:
        if not dry_run:
            temp = CACHE.with_suffix(".tmp")
            temp.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
            temp.replace(CACHE)


def automatic(root):
    """Never let network or release failures block an agent or pollute hook JSON."""
    try:
        if options()[0] in ("manual", "disabled"):
            return ""
        info = metadata()
        if "repository" not in info:
            return notice()
        with deploy.exclusive():
            return remote(root, metadata(), auto=True)
    except Exception:
        return ""


def command(root, args):
    try:
        info = metadata()
        if args == ["rollback"]:
            with deploy.exclusive():
                if not deploy.BACKUP.is_dir():
                    raise ValueError("No previous GitHub runtime available")
                deploy.inspect_runtime(deploy.RUNTIME)
                previous = json.loads((deploy.BACKUP / "update.json").read_bytes())
                if previous.get("repository") != info.get("repository"):
                    raise ValueError("Backup is from another repository")
                number(previous["version"])
                deploy.activate(root)
                HOLD.write_text(info["version"], encoding="utf-8")
                print(f"Restored DAI {previous['version']}")
            return
        if args[1:] not in ([], ["--check"], ["--dry-run"]):
            raise ValueError("Usage: git dai update [--check|--dry-run]")
        if options()[0] == "disabled":
            raise ValueError("DAI updates are disabled")
        with deploy.exclusive():
            if "repository" in info:
                print(remote(root, metadata(), check="--check" in args, dry_run="--dry-run" in args))
            elif "--check" in args:
                installed, latest, _, _, changed = versions()
                print(message(installed, latest, changed) or f"DAI {installed} is up to date.")
            else:
                local_update(root, "--dry-run" in args)
    except Exception as error:
        sys.exit(f"DAI update failed: {error}")
