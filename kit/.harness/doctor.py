"""Read-only installation and event check. Does not grant hook trust."""
import json
import os
from pathlib import Path
import sys
import tomllib

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from dai_stdio import configure_utf8

configure_utf8()

from core.git import ROOT, git
from core import integrity
from core.commit import CONFIG, EXAMPLE, validate
from verification import runner
from verification.plan import Plan
from core import policies, reporting, state
import updates

errors = []


def report(label, valid, warning=False):
    level = "PASS" if valid else ("WARN" if warning else "FAIL")
    if level == "FAIL":
        errors.append(label)
    print(f"[{level}] {label}")


report("Git root", Path(git("rev-parse", "--show-toplevel").strip()).resolve() == ROOT)
updates.report()
validate(EXAMPLE)
report("Commit format: " + EXAMPLE, True)
hooks = ROOT / git("rev-parse", "--git-path", "hooks").strip()
runtime = Path(__file__).resolve().parent
manifest = json.loads((runtime / "installed.json").read_bytes())
for name, digest in manifest.items():
    if name.startswith(".githooks/"):
        file = hooks / Path(name).name
    elif name.startswith(".harness/"):
        file = runtime / name.removeprefix(".harness/")
    else:
        file = ROOT / name
    valid = file.is_file() and integrity.digest(file.read_bytes()) == digest
    if name.startswith(".githooks/"):
        valid = valid and os.access(file, os.X_OK)
    if not valid:
        report(str(file), False)
report("Installed files", not errors)
documents, problems = policies.load(ROOT, CONFIG)
for problem in problems:
    report(problem, False)
if not problems:
    report(f"Project policies ({len(documents)}): " + ", ".join(documents), True)
options, warnings = reporting.load()
for warning in warnings:
    report(warning, False, True)
report("Reporting: " + (options.style if options.enabled else "disabled"), True)
try:
    plan = Plan(CONFIG)
except ValueError as error:
    sys.exit(f"Invalid verification: {error}")
if plan.enabled:
    report(f"Verification settings ({len(plan.checks)} checks, scope={plan.scope})", True)
    report("Verification trust (review git dai verify --list)", runner.trusted(plan), True)
    if plan.scope == "all":
        report("Pre-commit integration (rerun installer)", ".githooks/pre-commit" in manifest)
else:
    report("Verification disabled", True)

home = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex"))
try:
    trust = tomllib.loads((home / "config.toml").read_text(encoding="utf-8")).get("hooks", {}).get("state", {})
except (OSError, tomllib.TOMLDecodeError):
    trust = {}
try:
    agents = updates.metadata()["agents"]
    if not isinstance(agents, list) or not agents or not set(agents) <= {"codex", "claude", "generic"}:
        raise ValueError("Invalid installed agent list")
except (OSError, TypeError, ValueError, KeyError) as error:
    sys.exit(f"Cannot verify agent registrations: {error}")
for event, key in (("UserPromptSubmit", "user_prompt_submit"), ("Stop", "stop")):
    for agent, config_path, command in (
        ("Codex", ".codex/hooks.json", 'python -I "$(git rev-parse --show-toplevel)/.codex/hooks/commit.py"'),
        ("Claude", ".claude/settings.json", "git dai hook"),
    ):
        if agent.lower() not in agents:
            continue
        file = ROOT / config_path
        try:
            config = json.loads(file.read_bytes())["hooks"]
            entries = [(i, j) for i, group in enumerate(config[event])
                       for j, handler in enumerate(group["hooks"])
                       if handler.get("type") == "command" and handler.get("command") == command]
        except (OSError, ValueError, TypeError, AttributeError, KeyError):
            entries = []
        report(f"{agent} {event} registered once ({config_path})", len(entries) == 1)
        if agent == "Codex" and entries:
            trusted = any(trust.get(f"{file}:{key}:{i}:{j}", {}).get("trusted_hash") for i, j in entries)
            report(f"{event} trust record (verify in /hooks)", trusted, True)
    if CONFIG["diagnostics"]["enabled"]:
        log = state.LOCAL / "logs" / event
        report(f"{event} last event: " + (log.read_text(encoding="utf-8") if log.exists() else "not observed"), log.exists(), True)
sys.exit(bool(errors))
