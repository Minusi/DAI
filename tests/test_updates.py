"""Offline release tests using the actual installer and an in-memory GitHub transport."""
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "kit/.harness"))
import github_release as gh
import deployment

REPO = "example/DAI"
VERSION = (ROOT / "VERSION").read_text().strip()


def zip_bytes(files):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return buffer.getvalue()


class Releases(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="DAI release ")
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.repo = self.base / "project"
        self.repo.mkdir()
        self.env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull)
        self.run_command("git", "init", "-q")
        source = self.base / "source"
        shutil.copytree(ROOT / "kit", source / "kit")
        shutil.copyfile(ROOT / "install.py", source / "install.py")
        (source / "VERSION").write_text("1.2.0")
        (source / "REPOSITORY").write_text(REPO)
        self.run_command(sys.executable, "-I", str(source / "install.py"), str(self.repo))
        self.files = {file.relative_to(source).as_posix(): file.read_bytes()
                      for file in source.rglob("*") if file.is_file()}
        self.runtime = self.repo / ".git/dai"
        self.store = self.repo / ".git/dai-updates"
        self.config = self.repo / ".dai/config.toml"

    def run_command(self, *args, ok=True):
        result = subprocess.run(args, cwd=self.repo, env=self.env, capture_output=True)
        output = (result.stdout + result.stderr).decode("utf-8", errors="replace")
        self.assertEqual(result.returncode == 0, ok, output)
        return output

    def fixture(self, version="1.2.1", broken=False, corrupt=False, immutable=True):
        files = dict(self.files, VERSION=version.encode())
        if broken:
            files["kit/.harness/doctor.py"] = b"raise SystemExit(2)"
        data = zip_bytes(files)
        digest = sha256(data).hexdigest()
        name = f"DAI-{version}.zip"
        sums = f"{digest}  {name}\n".encode()
        item = dict(tag_name="v"+version, immutable=immutable, assets=[
            dict(name=name, id=10, state="uploaded", digest="sha256:"+digest),
            dict(name="SHA256SUMS", id=11, state="uploaded", digest="sha256:"+sha256(sums).hexdigest())])
        (self.base / "release.json").write_text(json.dumps(item))
        (self.base / "10").write_bytes(data + b"broken" if corrupt else data)
        (self.base / "11").write_bytes(sums)

    def simulate(self, *args, ok=True, hook=False):
        code = """
import sys, json, runpy, io
from pathlib import Path
sys.dont_write_bytecode=True
sys.path.insert(0, str(Path('.git/dai').resolve()))
import github_release
def get(self, path, limit, binary=False):
    assert self.repo == 'example/DAI'
    with open('../calls','a') as f: print(path,file=f)
    if binary: return (Path('..')/path.split('/')[-1]).read_bytes()
    return json.loads(Path('../release.json').read_bytes())
github_release.GitHub.get=get
if sys.argv[1:] == ['test-hook']:
    sys.argv=sys.argv[:1]
    sys.stdin=io.TextIOWrapper(io.BytesIO(json.dumps(dict(hook_event_name='UserPromptSubmit',
        session_id='test',turn_id='one')).encode()))
runpy.run_path('.git/dai/run.py',run_name='__main__')
"""
        return self.run_command(sys.executable, "-I", "-c", code, *(["test-hook"] if hook else args), ok=ok)

    def version(self):
        return json.loads((self.runtime / "update.json").read_bytes())["version"]

    def calls(self):
        return (self.base / "calls").read_text().splitlines()

    def expire(self):
        path = self.store / "check.json"
        cache = json.loads(path.read_bytes())
        cache["at"] -= 21600
        path.write_text(json.dumps(cache))

    def test_check_preview_patch_rollback_and_hold(self):
        self.fixture()
        config = self.config.read_bytes()
        self.assertIn("available", self.simulate("update", "--check"))
        self.assertIn("Preview", self.simulate("update", "--dry-run"))
        self.assertEqual(self.version(), "1.2.0")
        self.expire()
        context = json.loads(self.simulate(hook=True))["hookSpecificOutput"]["additionalContext"]
        self.assertIn("Updated DAI", context)
        self.assertEqual(self.version(), "1.2.1")
        self.assertEqual(self.config.read_bytes(), config)
        self.assertEqual(json.loads((self.runtime / "update.json").read_bytes())["repository"], REPO)
        self.simulate("rollback", ok=False)
        self.clear_sessions()
        self.simulate("rollback")
        self.assertEqual(self.version(), "1.2.0")
        self.expire()
        self.simulate(hook=True)
        self.assertEqual(self.version(), "1.2.0")

    def clear_sessions(self):
        for file in (self.repo / ".git/dai-state/sessions").glob("*.json"):
            file.unlink()

    def test_six_hours_and_minor_manual_only(self):
        self.fixture("1.3.0")
        for _ in range(2):
            json.loads(self.simulate(hook=True))
            self.clear_sessions()
        self.assertEqual(self.calls(), ["/latest"])
        self.expire()
        self.simulate(hook=True)
        self.assertEqual(self.calls(), ["/latest", "/latest"])
        self.assertEqual(self.version(), "1.2.0")
        self.clear_sessions()
        self.simulate("update")
        self.assertEqual(self.version(), "1.3.0")

    def test_update_lock_and_no_network_from_commit(self):
        self.fixture()
        with patch.object(deployment, "STORE", self.store), deployment.exclusive():
            self.assertIn("in progress", self.simulate("update", ok=False))
            json.loads(self.simulate(hook=True))
        self.clear_sessions()
        msg = self.repo / ".git/message"
        msg.write_text("[DAI][Test] Local validation", encoding="utf-8")
        self.simulate("check", str(msg))
        self.assertFalse((self.base / "calls").exists())
        self.assertEqual(self.version(), "1.2.0")
        self.simulate("update")
        self.assertEqual(self.version(), "1.2.1")

    def test_reject_downgrade_and_untrusted_redirect(self):
        self.fixture("1.1.9")
        self.assertIn("downgrade", self.simulate("update", ok=False))
        self.assertEqual(self.calls(), ["/latest"])
        handler = gh.AssetRedirect()
        with self.assertRaises(ValueError):
            handler.redirect_request(None, None, 302, "", {}, "https://example.org/file")
        redirect = handler.redirect_request(None, None, 302, "", {}, "https://release-assets.githubusercontent.com/x")
        self.assertFalse(redirect.has_header("Authorization"))

    def test_offline_and_active_session(self):
        json.loads(self.simulate(hook=True))
        self.assertEqual(self.calls(), ["/latest"])
        self.fixture()
        self.expire()
        self.simulate(hook=True)
        self.assertEqual(self.calls(), ["/latest"])
        self.assertEqual(self.version(), "1.2.0")

    def test_reject_corruption_mutable_and_restore_after_failure(self):
        for kwargs, message in [({"corrupt": True}, "digest"), ({"immutable": False}, "immutable"),
                                ({"broken": True}, "doctor")]:
            with self.subTest(**kwargs):
                self.fixture(**kwargs)
                self.assertIn(message, self.simulate("update", ok=False))
                self.assertEqual(self.version(), "1.2.0")
                self.simulate("doctor")
        self.fixture()
        (self.runtime / "policies/commit.md").write_text("user edits")
        self.assertIn("Conflict", self.simulate("update", ok=False))

    def test_modes_and_pin(self):
        self.fixture()
        template = self.config.read_text(encoding="utf-8")
        for mode in ("disabled", "manual", "notify"):
            self.config.write_text(template.replace('mode = "auto"', f'mode = "{mode}"'), encoding="utf-8")
            json.loads(self.simulate(hook=True))
            self.clear_sessions()
            self.assertEqual(self.version(), "1.2.0")
        self.assertEqual(self.calls(), ["/latest"])
        self.config.write_text(template.replace('channel = "stable"', 'channel = "pinned"\nversion = "1.2.1"'),
                               encoding="utf-8")
        self.simulate("update", "--check")
        self.assertEqual(self.calls()[-1], "/tags/v1.2.1")

    def test_package_and_archive_safety(self):
        cmd = [sys.executable, "-I", str(ROOT / "tools/package.py"), "--repository", REPO,
               "--out", str(self.base), "--tag"]
        self.run_command(*cmd, "wrong", ok=False)
        self.run_command(*cmd, "v"+VERSION)
        data = (self.base / f"DAI-{VERSION}.zip").read_bytes()
        files = gh.unpack(data, REPO, VERSION)
        self.assertIn("install.py", files)
        self.assertNotIn(".git/config", files)
        self.assertIn(sha256(data).hexdigest(), (self.base / "SHA256SUMS").read_text())
        extracted = self.base / "reinstall"
        with zipfile.ZipFile(io.BytesIO(data)) as package:
            package.extractall(extracted)
        self.run_command(sys.executable, "-I", str(extracted / "install.py"), str(self.repo))
        self.assertEqual(self.version(), VERSION)
        self.assertIn("GitHub: " + REPO, self.run_command("git", "dai", "version"))
        with self.assertRaises(ValueError):
            gh.unpack(data, "other/repo", VERSION)
        with self.assertRaises(ValueError):
            gh.unpack(zip_bytes({"../outside": b"x"}), REPO, VERSION)

    def test_preview_and_version_order(self):
        api = gh.GitHub(REPO)
        with patch.object(api, "get", return_value=[dict(tag_name="v1.1.1"),dict(tag_name="v1.2.0-rc.2"),
                                                  dict(tag_name="v2.0.0", draft=True)]):
            self.assertEqual(api.latest("preview")["tag_name"], "v1.2.0-rc.2")
        self.assertLess(gh.number("1.2.0-rc.2"), gh.number("1.2.0"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
