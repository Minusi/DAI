"""CLI and hook entry point. No third-party dependencies."""
import json
import re
import runpy
from pathlib import Path
import subprocess
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from adapters import events
from core import commit

if __name__ == "__main__":
    try:
        args = sys.argv[1:]
        if not args or args == ["hook"]:
            print(json.dumps(events.handle(json.load(sys.stdin.buffer), "hook" if args else "codex")))
        elif args == ["doctor"]:
            runpy.run_path(str(Path(__file__).with_name("doctor.py")))
        elif args[0] in ("begin", "end"):
            if len(args) != 2 or not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_-]{0,63}", args[1]):
                sys.exit("Usage: git dai begin|end <task-id>")
            event = "UserPromptSubmit" if args[0] == "begin" else "Stop"
            result = events.handle({"hook_event_name": event, "session_id": args[1]}, "cli")
            if event == "UserPromptSubmit":
                print(result["hookSpecificOutput"]["additionalContext"])
            elif result:
                sys.exit(result["reason"])
        elif sys.argv[1] in ("hint", "check"):
            commit.message_hook(sys.argv[1], Path(sys.argv[2]))
        else:
            commit.commit(events.session_id())
    except subprocess.CalledProcessError as error:
        sys.exit(error.returncode)
