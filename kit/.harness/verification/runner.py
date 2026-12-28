"""Sequential verification with dependency blocking and private logs."""
from datetime import datetime, timezone
import json
import os
import signal
import subprocess
import sys
from pathlib import Path
from tempfile import mkdtemp
from time import monotonic

from core.state import LOCAL
from verification.changes import manifest

STORE = LOCAL / "verification"
LATEST = STORE / "latest.json"
TRUST = STORE / "trust"


def trusted(plan):
    return TRUST.is_file() and TRUST.read_text(encoding="utf-8").strip() == plan.digest


def terminate(process):
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                           capture_output=True, timeout=10)
        else:
            os.killpg(process.pid, signal.SIGKILL)
    except (OSError, subprocess.TimeoutExpired):
        pass
    if process.poll() is None:
        process.kill()


def invoke(snapshot, check, log, view):
    root = view.root
    env = {k: v for k, v in os.environ.items()
           if not k.startswith("GIT_") and k not in ("DAI_GITHUB_TOKEN", "DAI_CHANGES")}
    env["GIT_CEILING_DIRECTORIES"] = str(root.parent)
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    with log.open("wb") as output:
        try:
            if check.changes:
                env["DAI_CHANGES"] = str(manifest(snapshot, check, view))
            cwd = (root / check.working_directory).resolve(strict=True)
            if not cwd.is_relative_to(root):
                raise ValueError("working_directory escapes verification directory")
            env["PWD"] = str(cwd)
            with subprocess.Popen([check.command, *check.args], cwd=cwd, env=env,
                                  stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT,
                                  start_new_session=os.name != "nt") as process:
                try:
                    code = process.wait(check.timeout)
                except subprocess.TimeoutExpired:
                    terminate(process)
                    return "TIMEOUT", None
                return ("PASSED" if code == 0 else "FAILED"), code
        except (OSError, ValueError) as error:
            output.write(str(error).encode("utf-8"))
            return "ERROR", None


def describe(result):
    status = result["status"]
    extra = result.get("reason") or ""
    if result.get("code") is not None:
        extra = f'exit {result["code"]}'
    if "snapshot_files" in result:
        count = result["snapshot_files"]
        extra += f" [changed snapshot: {count} {'file' if count == 1 else 'files'}]"
    return f'[{status}] {result["name"]} ({result["seconds"]:.2f}s) {extra}'.rstrip()


def display():
    if not LATEST.exists():
        raise ValueError("No verification report yet")
    report = json.loads(LATEST.read_bytes())
    print(report["time"], report["tree"], report["directory"])
    for result in report["results"]:
        print(describe(result))
    if report.get("error"):
        print(report["error"])


class TrustRequired(ValueError):
    """A pending user decision does not consume the retry budget."""


def execute(plan, snapshot, selected):
    if selected and not trusted(plan):
        raise TrustRequired("Review commands and project code, then run git dai verify --trust")
    STORE.mkdir(parents=True, exist_ok=True)
    folder = Path(mkdtemp(prefix="run-", dir=STORE))
    results = {}
    report = dict(time=datetime.now(timezone.utc).isoformat(), tree=snapshot.tree,
                  directory=str(folder), results=[], passed=False)
    failed = False
    try:
        if not selected:
            print("[SKIPPED] No matching checks")
        for name, check in selected.items():
            start = monotonic()
            blocked = [dep for dep in check.depends_on if results[dep] != "PASSED"]
            log = folder / f"{len(results) + 1}.log"
            status, code, reason = "SKIPPED", None, ""
            view = None
            if not check.enabled:
                reason = "disabled"
            elif failed and plan.fail_fast:
                reason = "fail_fast"
            elif blocked:
                reason = "blocked by " + ", ".join(blocked)
            else:
                view = snapshot.checkout(check)
                status, code = invoke(snapshot, check, log, view)
            results[name] = status
            item = dict(name=name, status=status, required=check.required, reason=reason,
                        code=code, seconds=round(monotonic() - start, 3))
            if view is not None and view.paths is not None:
                item["snapshot_files"] = len(view.paths)
            report["results"].append(item)
            bad = status != "PASSED"
            stream = sys.stderr if bad and check.required else sys.stdout
            print(describe(item), file=stream, flush=True)
            if bad and log.exists():
                with log.open("rb") as file:
                    file.seek(max(0, log.stat().st_size - 3000))
                    print(file.read().decode("utf-8", errors="replace"), file=stream)
                print(f"Log: {log}", file=stream)
            if bad and check.required and check.enabled:
                failed = True
            if view is not None and not (failed and plan.fail_fast):
                snapshot.check_content(view)
        if failed:
            raise ValueError("Required verification failed")
        snapshot.confirm()
        report["passed"] = True
        return report["results"]
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        report["error"] = str(error)
        raise
    finally:
        temp = folder / "report.json"
        temp.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        latest = folder / "latest.tmp"
        latest.write_bytes(temp.read_bytes())
        latest.replace(LATEST)
