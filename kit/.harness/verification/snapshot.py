"""Build a candidate Git tree without touching the user's index."""
from contextlib import contextmanager
from dataclasses import dataclass
from functools import cached_property
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from core.git import ROOT, git, head
from verification.changes import Changes
from verification.plan import match


@dataclass(frozen=True)
class Checkout:
    root: Path
    # None means the entire index. An empty selection must never expand to all files.
    paths: frozenset[str] | None

    def path_input(self):
        assert self.paths is not None
        return b"".join(path.encode("utf-8") + b"\0" for path in sorted(self.paths))


class Snapshot:
    def __init__(self, folder, files, staged):
        self.folder = folder
        self.checkouts = {}
        self.base = head()
        self.files = files
        self.staged = staged
        self.env = dict(os.environ, GIT_INDEX_FILE=str(folder / "index"),
                        GIT_DIR=git("rev-parse", "--absolute-git-dir").strip())
        self.tree = self.capture()
        self.changes = Changes(self)
        self.paths = self.changes.paths

    def run(self, *args, root=ROOT):
        return self.raw(*args, root=root).decode("utf-8")

    def raw(self, *args, root=ROOT, stdin=None):
        env = dict(self.env, GIT_WORK_TREE=str(root))
        return subprocess.check_output(["git", "--literal-pathspecs", *args],
                                       cwd=root, env=env, input=stdin)

    def capture(self):
        if self.staged:
            tree = git("write-tree").strip()
            self.run("read-tree", tree)
            return tree
        self.run("read-tree", self.base or "--empty")
        self.run("add", "-A", "--", *(self.files or ["."]))
        return self.run("write-tree").strip()

    @cached_property
    def tracked(self):
        return set(self.run("ls-files", "-z").split("\0")[:-1])

    def checkout(self, check):
        paths = None
        if check.snapshot == "changed":
            chosen = {p for p in self.paths if p in self.tracked and check.matches([p])}
            for pattern in check.additional_files:
                if any(c in pattern for c in "*?["):
                    chosen.update(p for p in self.tracked if match(p, pattern))
                elif pattern in self.tracked:
                    chosen.add(pattern)
            paths = frozenset(chosen)
        if paths not in self.checkouts:
            root = self.folder / f"project-{len(self.checkouts)}"
            root.mkdir()
            view = Checkout(root, paths)
            if paths is None:
                self.run("checkout-index", "--all", "--force", root=root)
            elif paths:
                self.raw("checkout-index", "-z", "--stdin", root=root, stdin=view.path_input())
            self.checkouts[paths] = view
        return self.checkouts[paths]

    def check_content(self, view):
        # Ignore generated artifacts, but a formatter must not silently fix a failing candidate.
        if view.paths is None:
            self.run("add", "-u", "--", ".", root=view.root)
        elif view.paths:
            self.raw("add", "-u", "--pathspec-from-file=-", "--pathspec-file-nul",
                     root=view.root, stdin=view.path_input())
        if self.run("write-tree", root=view.root).strip() != self.tree:
            raise ValueError("Verification changed tracked snapshot files")

    def confirm(self):
        if head() != self.base or self.capture() != self.tree:
            raise ValueError("HEAD or candidate files changed during verification. Retry.")


@contextmanager
def candidate(files=None, staged=False):
    with TemporaryDirectory(prefix="dai-verify-") as temp:
        yield Snapshot(Path(temp).resolve(), files, staged)
