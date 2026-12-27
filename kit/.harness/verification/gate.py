"""Shared entry points for git dai, the Git hooks and agent sessions."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys

from core import settings, state
from core.git import ROOT, changes, git, head
from verification import runner
from verification.plan import Plan
from verification.snapshot import candidate


def current():
    return Plan(settings.load(ROOT))


def command(args):
    parser = argparse.ArgumentParser(prog="git dai verify")
    action = parser.add_mutually_exclusive_group()
    for mode in ("list", "report", "trust", "all"):
        action.add_argument("--" + mode, action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("name", nargs="?")
    opts = parser.parse_args(args)
    if (opts.name and opts.all) or ((opts.list or opts.report or opts.trust)
                                   and (opts.name or opts.dry_run)):
        parser.error("Choose a single action")
    if opts.report:
        return runner.display()
    plan = current()
    if opts.list or opts.trust:
        for name, check in plan.order.items():
            print(name, json.dumps(vars(check), ensure_ascii=False))
        if opts.trust:
            runner.STORE.mkdir(parents=True, exist_ok=True)
            runner.TRUST.write_text(plan.digest, encoding="ascii")
            print("Trusted verification settings for this worktree")
        return
    if not plan.enabled:
        print("Verification disabled")
        return
    if opts.dry_run:
        checks = plan.select(changes(), all_checks=opts.all, name=opts.name)
        print(" -> ".join(checks) or "No matching checks")
        return
    runner.require_trust(plan)
    with candidate() as snap:
        runner.execute(plan, snap, plan.select(snap.paths, all_checks=opts.all, name=opts.name))


def pre_commit():
    plan = current()
    if plan.enabled and plan.scope == "all" and not os.environ.get("DAI_VERIFIED_TREE"):
        with candidate(staged=True) as snap:
            runner.execute(plan, snap, plan.select(snap.paths))


def check_index():
    expected = os.environ.get("DAI_VERIFIED_TREE")
    if expected and (git("write-tree").strip() != expected
                     or head() != os.environ.get("DAI_VERIFIED_BASE", "")
                     or current().digest != os.environ.get("DAI_VERIFIED_POLICY")):
        raise ValueError("Commit tree, HEAD or verification settings changed after verification")


def require_message_hook():
    hooks = ROOT / git("rev-parse", "--git-path", "hooks").strip()
    hook = hooks / "commit-msg"
    manifest = Path(__file__).resolve().parents[1] / "installed.json"
    expected = json.loads(manifest.read_bytes()).get(".githooks/commit-msg")
    if (not hook.is_file() or not os.access(hook, os.X_OK)
            or sha256(hook.read_bytes().replace(b"\r\n", b"\n")).hexdigest() != expected):
        raise ValueError("Missing or modified commit-msg hook. Run git dai doctor.")


def before_commit(session, record, files):
    plan = current()
    if record.get("verification") and record["verification"] != plan.digest:
        raise ValueError("Verification settings changed during this task. Review and start a new task.")
    if not plan.enabled:
        return {}
    if record.get("exhausted"):
        raise ValueError("Verification retry limit reached. Report failure and stop.")
    runner.require_trust(plan)
    require_message_hook()
    with candidate(files) as snap:
        if snap.base != record["head"]:
            raise ValueError("HEAD changed before verification")
        try:
            runner.execute(plan, snap, plan.select(snap.paths))
        except (ValueError, OSError, subprocess.CalledProcessError):
            failed = record.get("failures", 0) + 1
            record.update(failures=failed, exhausted=failed > plan.max_retries)
            state.save(session, record)
            if record["exhausted"]:
                print("Verification retry limit reached. Report failure and stop.", file=sys.stderr)
            else:
                print(f"Retries remaining: {plan.max_retries + 1 - failed}", file=sys.stderr)
            raise
        if current().digest != plan.digest:
            raise ValueError("Verification settings changed during verification")
        require_message_hook()
        return dict(DAI_VERIFIED_TREE=snap.tree, DAI_VERIFIED_BASE=snap.base,
                    DAI_VERIFIED_POLICY=plan.digest)
