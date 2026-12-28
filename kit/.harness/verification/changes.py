"""Share Git data within one frozen candidate, keeping each check's view separate."""
from dataclasses import dataclass
from hashlib import file_digest, sha256
import json
from pathlib import Path
import re
from tempfile import mkdtemp


HUNK = re.compile(rb"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", re.MULTILINE)


@dataclass(frozen=True)
class Change:
    prior: str
    path: str
    status: str
    original: str | None
    regular: bool
    modified: bool


class Changes:
    def __init__(self, snapshot):
        self.diff = ["diff", "--cached", "--no-ext-diff", "--no-textconv", "--no-color", "-M"]
        if snapshot.base:
            self.diff.append(snapshot.base)
        entries = iter(snapshot.run(*self.diff, "--raw", "--no-abbrev", "-z").split("\0")[:-1])
        self.entries = []
        self.paths = set()
        for header in entries:
            old_mode, new_mode, old, new, status = header[1:].split()
            prior = next(entries)
            path = next(entries) if status.startswith("R") else prior
            self.paths.update((prior, path))
            self.entries.append(Change(prior, path, status[0], old if old_mode.startswith("100") else None,
                                       new_mode.startswith("100"), old != new))
        self.originals = {}
        self.ranges = {}

    def before(self, snapshot, oid):
        if oid not in self.originals:
            data = snapshot.raw("cat-file", "blob", oid)
            target = snapshot.folder / f"original-{oid}"
            target.write_bytes(data)
            self.originals[oid] = target, sha256(data).digest()
        else:
            # Check scripts can write to temporary files. Never reuse an altered binary or text blob.
            target, expected = self.originals[oid]
            if target.is_symlink() or not target.is_file():
                raise ValueError("Missing or replaced change original")
            with target.open("rb") as stream:
                if file_digest(stream, "sha256").digest() != expected:
                    raise ValueError("Verification modified a shared change original")
        return str(target)

    def hunks(self, snapshot, entry):
        if entry not in self.ranges:
            paths = dict.fromkeys((entry.prior, entry.path))
            patch = snapshot.raw(*self.diff, "--unified=0", "--inter-hunk-context=0", "--", *paths)
            self.ranges[entry] = [
                dict(old=[int(a), int(b or 1)], new=[int(c), int(d or 1)])
                for a, b, c, d in HUNK.findall(patch)
            ]
        return self.ranges[entry]


def manifest(snapshot, check, view):
    folder = Path(mkdtemp(prefix="changes-", dir=snapshot.folder))
    changes = snapshot.changes
    files = []
    for entry in changes.entries:
        now = check.matches([entry.path])
        if not now and not check.matches([entry.prior]):
            continue
        before = changes.before(snapshot, entry.original) if entry.original else None
        after = None
        if entry.regular and (view.paths is None or entry.path in view.paths):
            after = str(view.root / entry.path)
        hunks = changes.hunks(snapshot, entry) if entry.modified and (before or after) else []
        files.append(dict(status=entry.status, path=entry.path,
                          old_path=entry.prior if entry.status != "A" else None,
                          before=before, after=after, matches_after=now and after is not None,
                          hunks=hunks))
    data = dict(version=1, base=snapshot.base or None, tree=snapshot.tree, files=files)
    result = folder / "changes.json"
    result.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return result
