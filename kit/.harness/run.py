"""CLI and hook entry point. No third-party dependencies."""
import json
import re
import runpy
from pathlib import Path
import subprocess
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from dai_stdio import configure_utf8

configure_utf8()

from verification import gate
from adapters import events
from core import commit
from core.git import ROOT
import updates

if __name__ == "__main__":
    try:
        args = sys.argv[1:]
        if not args or args == ["hook"]:
            event = json.loads(sys.stdin.read().removeprefix("\ufeff"))
            print(json.dumps(events.handle(event, "hook" if args else "codex"), ensure_ascii=False))
        elif args[0] == "migrate":
            from core import migrate
            migrate.command(ROOT, args[1:])
        elif args[0] == "verify":
            gate.command(args[1:])
        elif args == ["pre-commit"]:
            gate.pre_commit()
        elif args == ["doctor"]:
            runpy.run_path(str(Path(__file__).with_name("doctor.py")))
        elif args == ["version"]:
            updates.report()
        elif args[0] == "update" or args == ["rollback"]:
            updates.command(ROOT, args)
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
            if args[0] == "check" and (notice := updates.notice()):
                print(notice, file=sys.stderr)
            if args[0] == "check":
                gate.check_index()
            commit.message_hook(sys.argv[1], Path(sys.argv[2]))
        else:
            commit.commit(events.session_id())
    except (ValueError, OSError) as error:
        sys.exit(f"DAI: {error}")
    except subprocess.CalledProcessError as error:
        sys.exit(error.returncode)
