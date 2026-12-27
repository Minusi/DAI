"""Run the generated zip application without network or a live GitHub release."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from draft_release import prepare_assets

# Import the actual client from the .pyz and replace only its HTTP transport.
OFFLINE = """
import json, runpy, sys
from pathlib import Path
sys.argv = sys.argv[1:]
sys.path.insert(0, sys.argv[0])
import github_release
def get(self, path, limit, binary=False):
    assert self.repo == 'example/DAI'
    if not binary:
        assert path == '/tags/v1.2.3-rc.1'
        return json.loads(Path('release.json').read_bytes())
    assert path in ('/assets/1','/assets/2')
    return Path(path.rsplit('/', 1)[-1]).read_bytes()
github_release.GitHub.get = get
runpy.run_path(sys.argv[0], run_name='__main__')
"""


class Setup(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="DAI setup ")
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.root = self.base / "설치할 프로젝트"
        self.env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, CODEX_HOME=str(self.base / "codex"))
        subprocess.run(["git", "init", "-q", self.root], env=self.env, check=True)
        files = prepare_assets("example/DAI", "1.2.3-rc.1")
        self.app = self.base / "DAI-Setup-1.2.3-rc.1.pyz"
        self.app.write_bytes(files.pop(self.app.name))
        self.release = dict(tag_name="v1.2.3-rc.1", immutable=True, draft=False, assets=[])
        for i, (name, data) in enumerate(files.items(), 1):
            (self.base / str(i)).write_bytes(data)
            self.release["assets"].append(dict(id=i, name=name, digest="sha256:" + sha256(data).hexdigest(),
                                               state="uploaded"))

    def launch(self, *args, ok=True):
        (self.base / "release.json").write_text(json.dumps(self.release), encoding="utf-8")
        p = subprocess.run([sys.executable, "-I", "-c", OFFLINE, self.app, self.root, *args],
                           cwd=self.base, env=self.env, capture_output=True)
        output = (p.stdout + p.stderr).decode("utf-8")
        self.assertEqual(p.returncode == 0, ok, output)
        return output

    def test_install_and_diagnose_from_standalone_file(self):
        subprocess.run([sys.executable, "-I", self.app, "--help"], cwd=self.base, capture_output=True, check=True)
        self.assertIn("설치 및 진단 완료", self.launch("--agent", "claude", "--agent", "codex"))
        meta = json.loads((self.root / ".git/dai/update.json").read_bytes())
        self.assertEqual(meta["version"], "1.2.3-rc.1")
        self.assertEqual(meta["repository"], "example/DAI")
        self.assertEqual(meta["agents"], ["claude", "codex"])
        self.assertFalse((self.root / "install.py").exists())

    def test_refuse_unpublished_wrong_or_mutable_release(self):
        for change in (dict(draft=True), dict(tag_name="v9.0.0"), dict(immutable=False)):
            with self.subTest(change=change):
                original = self.release
                self.release = original | change
                self.launch(ok=False)
                self.assertFalse((self.root / ".dai").exists())
                self.release = original

    def test_corruption_stops_install_before_any_write(self):
        for index in ("1", "2"):
            path = self.base / index
            original = path.read_bytes()
            path.write_bytes(original + b"corrupt")
            self.assertIn("digest mismatch", self.launch(ok=False))
            self.assertFalse((self.root / ".git/dai").exists())
            path.write_bytes(original)

    def test_hook_conflict_is_visible_and_preserved(self):
        hook = self.root / ".git/hooks/commit-msg"
        hook.parent.mkdir(exist_ok=True)
        hook.write_bytes(b"custom")
        self.assertIn("Conflict", self.launch(ok=False))
        self.assertEqual(hook.read_bytes(), b"custom")

    def test_subdirectory_does_not_trigger_install_in_parent(self):
        self.root = self.root / "src"
        self.root.mkdir()
        self.assertIn("최상위 폴더", self.launch(ok=False))
        self.assertFalse((self.root.parent / ".dai").exists())
