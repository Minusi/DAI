import subprocess
from pathlib import Path

ROOT = Path(subprocess.check_output(["git", "rev-parse", "--show-toplevel"]).decode().strip())


def git(*args):
    return subprocess.check_output(["git", "--literal-pathspecs", *args], cwd=ROOT).decode("utf-8")


def head():
    # An unborn branch has no commit.
    return git("rev-parse", "--revs-only", "HEAD").strip()


def changes():
    status = git("status", "--porcelain=v1", "--no-renames", "-z", "-uall")
    return {entry[3:]: entry[:2] for entry in status.split("\0") if entry}
