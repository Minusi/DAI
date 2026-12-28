"""Shared entry points for git dai, the Git hooks and agent sessions."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

from core import settings, state
from core.git import ROOT, changes, git, head
from core.integrity import digest
from verification import runner
from verification.plan import Plan
from verification.snapshot import candidate


def current():
    return Plan(settings.load(ROOT))


CONFIG_FILES = (".dai.toml", ".dai/config.toml", ".dai/verification.toml")


def tree_plan(tree):
    """Resolve verification rules from the same immutable tree as the files."""
    flat, nested, extra = CONFIG_FILES
    names = git("ls-tree", "--name-only", "-z", tree, "--", *CONFIG_FILES).split("\0")[:-1]
    if not names:
        return None  # Installation with only local (untracked) settings.
    if flat in names and nested in names:
        raise ValueError("Conflicting DAI settings in commit")
    data = {name: git("cat-file", "blob", f"{tree}:{name}").encode("utf-8") for name in names}
    config = settings.parse(data.get(flat, data.get(nested, b"")), data.get(extra, b""))
    return Plan(config) if settings.VERIFICATION_KEYS.intersection(config) else None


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
            runner.TRUST.write_text(plan.digest, encoding="utf-8")
            print("Trusted verification settings for this worktree")
        return
    if not plan.enabled:
        print("Verification disabled")
        return
    if opts.dry_run:
        checks = plan.select(changes(), all_checks=opts.all, name=opts.name)
        print(" -> ".join(checks) or "No matching checks")
        return
    with candidate() as snap:
        runner.execute(plan, snap, plan.select(snap.paths, all_checks=opts.all, name=opts.name))


def pre_commit():
    if os.environ.get("DAI_VERIFIED_TREE"):
        return  # DAI verifies the tree before commit and rechecks it in commit-msg.
    with candidate(staged=True) as snap:
        plan = tree_plan(snap.tree) or current()
        if plan.enabled and plan.scope == "all":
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
            or digest(hook.read_bytes()) != expected):
        raise ValueError("Missing or modified commit-msg hook. Run git dai doctor.")


def before_commit(session, record, files, status):
    plan = current()
    if record.get("verification") and record["verification"] != plan.digest:
        raise ValueError("Verification settings changed during this task. Review and start a new task.")
    if not plan.enabled and not set(CONFIG_FILES).intersection(status):
        return {}, None
    if record.get("exhausted"):
        raise ValueError("Verification retry limit reached. Report failure and stop.")
    with candidate(files) as snap:
        if snap.base != record["head"]:
            raise ValueError("HEAD changed before verification")
        tracked = tree_plan(snap.tree)
        if tracked and tracked.digest != plan.digest:
            raise ValueError("Verification settings differ from commit candidate")
        if not plan.enabled:
            return {}, None
        require_message_hook()
        selected = plan.select(snap.paths)
        checkpoint = state.fingerprint(files) if selected else None
        try:
            checks = runner.execute(plan, snap, selected)
        except (ValueError, OSError, subprocess.CalledProcessError) as error:
            if checkpoint:
                state.remember(session, record, files, checkpoint)
            if isinstance(error, runner.TrustRequired):
                raise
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
                    DAI_VERIFIED_POLICY=plan.digest), checks
