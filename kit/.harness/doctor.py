"""Read-only installation and event check. Does not grant hook trust."""
import hashlib
import json
import os
from pathlib import Path
import sys
import tomllib

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from core.git import ROOT, git
from core.commit import CONFIG, EXAMPLE, validate
from core import state
from adapters.codex import session_id

errors = []


def report(label, valid, warning=False):
    level = "PASS" if valid else ("WARN" if warning else "FAIL")
    if level == "FAIL":
        errors.append(label)
    print(f"[{level}] {label}")


report("Git root", Path(git("rev-parse", "--show-toplevel").strip()).resolve() == ROOT)
validate(EXAMPLE)
report("Commit format: " + EXAMPLE, True)
hooks = ROOT / git("rev-parse", "--git-path", "hooks").strip()
manifest = json.loads((ROOT / ".harness/installed.json").read_bytes())
for name, digest in manifest["files"].items():
    file = hooks / Path(name).name if name.startswith(".githooks/") else ROOT / name
    valid = file.is_file() and hashlib.sha256(file.read_bytes().replace(b"\r\n", b"\n")).hexdigest() == digest
    report(str(file), valid and (not name.startswith(".githooks/") or os.access(file, os.X_OK)))

file = ROOT / ".codex/hooks.json"
config = json.loads(file.read_bytes())["hooks"] if file.exists() else {}
home = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex"))
try:
    trust = tomllib.loads((home / "config.toml").read_text(encoding="utf-8")).get("hooks", {}).get("state", {})
except (OSError, tomllib.TOMLDecodeError):
    trust = {}
for event, key in (("UserPromptSubmit", "user_prompt_submit"), ("Stop", "stop")):
    entries = [(i, j) for i, group in enumerate(config.get(event, []))
               for j, handler in enumerate(group["hooks"])
               if ".codex/hooks/commit.py" in handler.get("command", "")]
    report(f"{event} registered once", len(entries) == 1)
    trusted = any(trust.get(f"{file}:{key}:{i}:{j}", {}).get("trusted_hash") for i, j in entries)
    report(f"{event} trust record (verify current status in /hooks)", trusted, True)
    if CONFIG["diagnostics"]["enabled"]:
        log = state.LOCAL / "logs" / event
        report(f"{event} last event: " + (log.read_text() if log.exists() else "not observed"), log.exists(), True)
if session_id():
    report("Active snapshot for this Codex thread", state.path(session_id()).exists(), True)
sys.exit(bool(errors))
