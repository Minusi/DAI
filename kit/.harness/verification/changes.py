"""Per-check changes from the frozen candidate, outside the checkout."""
import json
from pathlib import Path
import re
from tempfile import mkdtemp


HUNK = re.compile(rb"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", re.MULTILINE)


def manifest(snapshot, check, view):
    folder = Path(mkdtemp(prefix="changes-", dir=snapshot.folder))
    diff = ["diff", "--cached", "--no-ext-diff", "--no-textconv", "--no-color", "-M"]
    if snapshot.base:
        diff.append(snapshot.base)
    entries = iter(snapshot.run(*diff, "--raw", "--no-abbrev", "-z").split("\0")[:-1])
    files = []
    for header in entries:
        old_mode, new_mode, old, new, status = header[1:].split()
        prior = next(entries)
        path = next(entries) if status.startswith("R") else prior
        was, now = check.matches([prior]), check.matches([path])
        if not (was or now):
            continue
        before = after = None
        if old_mode.startswith("100"):
            target = folder / str(len(files))
            target.write_bytes(snapshot.raw("cat-file", "blob", old))
            before = str(target)
        if new_mode.startswith("100") and (view.paths is None or path in view.paths):
            after = str(view.root / path)
        hunks = []
        if old != new and (before or after):
            patch = snapshot.raw(*diff, "--unified=0", "--inter-hunk-context=0",
                                 "--", *dict.fromkeys([prior, path]))
            for a, b, c, d in HUNK.findall(patch):
                hunks.append(dict(old=[int(a), int(b or 1)], new=[int(c), int(d or 1)]))
        files.append(dict(status=status[0], path=path, old_path=prior if status[0] != "A" else None,
                          before=before, after=after, matches_after=now and after is not None,
                          hunks=hunks))
    data = dict(version=1, base=snapshot.base or None, tree=snapshot.tree, files=files)
    result = folder / "changes.json"
    result.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return result
