"""CLI and hook entry point. No third-party dependencies."""
import json
from pathlib import Path
import subprocess
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from adapters import codex
from core import commit

if __name__ == "__main__":
    try:
        if len(sys.argv) == 1:
            print(json.dumps(codex.handle(json.load(sys.stdin.buffer))))
        elif sys.argv[1] in ("hint", "check"):
            commit.message_hook(sys.argv[1], Path(sys.argv[2]))
        else:
            commit.commit(codex.session_id())
    except subprocess.CalledProcessError as error:
        sys.exit(error.returncode)
