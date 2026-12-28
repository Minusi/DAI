"""Build a candidate Git tree without touching the user's index."""
from contextlib import contextmanager
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from core.git import ROOT, git, head


class Snapshot:
    def __init__(self, folder, files, staged):
        self.root = folder / "project"
        self.base = head()
        self.files = files
        self.staged = staged
        self.env = dict(os.environ, GIT_INDEX_FILE=str(folder / "index"),
                        GIT_DIR=git("rev-parse", "--absolute-git-dir").strip())
        self.tree = self.capture()
        self.paths = self.run("diff", "--cached", "--no-renames", "--name-only", "-z").split("\0")[:-1]

    def run(self, *args, root=ROOT):
        return self.raw(*args, root=root).decode("utf-8")

    def raw(self, *args, root=ROOT):
        env = dict(self.env, GIT_WORK_TREE=str(root))
        return subprocess.check_output(["git", "--literal-pathspecs", *args],
                                       cwd=root, env=env)

    def capture(self):
        if self.staged:
            tree = git("write-tree").strip()
            self.run("read-tree", tree)
            return tree
        self.run("read-tree", self.base or "--empty")
        self.run("add", "-A", "--", *(self.files or ["."]))
        return self.run("write-tree").strip()

    def checkout(self):
        self.root.mkdir()
        self.run("checkout-index", "--all", "--force", root=self.root)

    def check_content(self):
        # Ignore generated artifacts, but a formatter must not silently fix a failing candidate.
        self.run("add", "-u", "--", ".", root=self.root)
        if self.run("write-tree", root=self.root).strip() != self.tree:
            raise ValueError("Verification changed tracked snapshot files")

    def confirm(self):
        if head() != self.base or self.capture() != self.tree:
            raise ValueError("HEAD or candidate files changed during verification. Retry.")


@contextmanager
def candidate(files=None, staged=False):
    with TemporaryDirectory(prefix="dai-verify-") as temp:
        yield Snapshot(Path(temp).resolve(), files, staged)
