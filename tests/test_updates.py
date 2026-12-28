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
from core import integrity

REPO = "example/DAI"
DEV = "0.0.0-dev"


def zip_bytes(files):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return buffer.getvalue()


class Releases(unittest.TestCase):
    def test_managed_file_digest_compatibility(self):
        expected = sha256(b"one\ntwo\n").hexdigest()
        self.assertEqual(integrity.digest(b"one\r\ntwo\r\n"), expected)
        self.assertEqual(integrity.digest(b"one\ntwo\n"), expected)
        self.assertNotEqual(integrity.digest(b"one\rtwo\n"), expected)

    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="DAI release ")
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.repo = self.base / "project"
        self.repo.mkdir()
        self.env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull)
        self.run_command("git", "init", "-q")
        self.source = source = self.base / "source"
        shutil.copytree(ROOT / "kit", source / "kit")
        shutil.copyfile(ROOT / "install.py", source / "install.py")
        (source / "VERSION").write_text("1.2.0", encoding="utf-8")
        (source / "REPOSITORY").write_text(REPO, encoding="utf-8")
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

    def fixture(self, version="1.2.1", broken=False, corrupt=False, immutable=True,
                prerelease=False, others=()):
        files = dict(self.files, VERSION=version.encode())
        if broken:
            files["kit/.harness/doctor.py"] = b"raise SystemExit(2)"
        data = zip_bytes(files)
        digest = sha256(data).hexdigest()
        name = f"DAI-{version}.zip"
        sums = f"{digest}  {name}\n".encode()
        item = dict(tag_name="v"+version, prerelease=prerelease, immutable=immutable, assets=[
            dict(name=name, id=10, state="uploaded", digest="sha256:"+digest),
            dict(name="SHA256SUMS", id=11, state="uploaded", digest="sha256:"+sha256(sums).hexdigest())])
        (self.base / "release.json").write_text(json.dumps(item), encoding="utf-8")
        (self.base / "releases.json").write_text(json.dumps([item, *others]), encoding="utf-8")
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
    if Path('../http404').exists():
        from urllib.error import HTTPError
        raise HTTPError(path, 404, "Not Found", {}, None)
    assert self.repo == 'example/DAI'
    with open('../calls', 'a', encoding='utf-8') as f: print(path,file=f)
    if binary: return (Path('..')/path.split('/')[-1]).read_bytes()
    if path == '?per_page=100': return json.loads(Path('../releases.json').read_bytes())
    return json.loads(Path('../release.json').read_bytes())
github_release.GitHub.get=get
if sys.argv[1:] == ['test-hook']:
    sys.argv=sys.argv[:1]
    sys.stdin=io.TextIOWrapper(io.BytesIO(json.dumps(dict(hook_event_name='UserPromptSubmit',
        session_id='test',turn_id='one')).encode()), encoding='utf-8')
runpy.run_path('.git/dai/run.py',run_name='__main__')
"""
        return self.run_command(sys.executable, "-I", "-c", code, *(["test-hook"] if hook else args), ok=ok)

    def version(self):
        return json.loads((self.runtime / "update.json").read_bytes())["version"]

    def calls(self):
        return (self.base / "calls").read_text(encoding="utf-8").splitlines()

    def expire(self):
        path = self.store / "check.json"
        cache = json.loads(path.read_bytes())
        cache["at"] -= 21600
        path.write_text(json.dumps(cache), encoding="utf-8")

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

    def test_stable_six_hours_and_minor_manual_only(self):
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

    def preview(self):
        self.config.write_bytes(self.config.read_bytes().replace(
            b'channel = "stable"', b'channel = "preview"'))

    def test_preview_minor_and_prerelease_sequence(self):
        self.preview()
        for version, pre in (("1.3.0", False), ("1.3.1", True), ("1.4.0-alpha.1", True),
                             ("1.4.0-beta.2", True), ("1.4.0-rc.1", True), ("1.4.0", False)):
            with self.subTest(version=version):
                self.fixture(version, prerelease=pre)
                self.assertIn("Updated DAI", self.simulate(hook=True))
                self.assertEqual(self.version(), version)
                self.clear_sessions()
                self.expire()
        self.fixture("1.4.0-rc.2", prerelease=True)
        self.simulate(hook=True)
        self.assertEqual(self.version(), "1.4.0")
        self.assertEqual(self.calls()[-1], "?per_page=100")

    def test_preview_major_notice_and_compatible_release(self):
        self.preview()
        self.fixture("2.0.0-alpha.1", prerelease=True)
        self.assertIn("Manual update", self.simulate(hook=True))
        self.assertEqual(self.calls(), ["?per_page=100"])
        self.assertEqual(self.version(), "1.2.0")
        self.clear_sessions()
        self.expire()
        self.fixture("1.5.0-rc.1", prerelease=True, others=[
            dict(tag_name="v2.0.0"), dict(tag_name="v1.6.0", draft=True), dict(tag_name="v1.4.0")])
        context = self.simulate(hook=True)
        self.assertEqual(self.version(), "1.5.0-rc.1")
        self.assertIn("1.5.0-rc.1 -> 2.0.0", context)
        self.assertIn("Latest (cached): 2.0.0", self.simulate("version"))
        self.assertIn("1.5.0-rc.1 -> 2.0.0", self.simulate("update", "--check"))

    def test_preview_preserves_development_installation(self):
        self.install_dev()
        self.preview()
        self.fixture("0.2.0-beta.1", prerelease=True)
        self.assertIn("Manual update", self.simulate(hook=True))
        self.assertEqual(self.version(), DEV)
        self.assertEqual(self.calls(), ["?per_page=100"])
        self.clear_sessions()
        self.simulate("update")
        self.assertEqual(self.version(), "0.2.0-beta.1")
        self.expire()
        self.fixture("0.3.0")
        self.simulate(hook=True)
        self.assertEqual(self.version(), "0.3.0")

    def test_preview_rollback_hold_and_notify_only(self):
        self.preview()
        self.fixture("1.3.0-beta.1", prerelease=True)
        auto = self.config.read_bytes()
        self.config.write_bytes(auto.replace(b'mode = "auto"', b'mode = "notify"'))
        self.assertIn("Manual update", self.simulate(hook=True))
        self.assertEqual(self.version(), "1.2.0")
        self.config.write_bytes(auto)
        self.clear_sessions()
        self.expire()
        self.simulate(hook=True)
        self.assertEqual(self.version(), "1.3.0-beta.1")
        self.clear_sessions()
        self.simulate("rollback")
        self.expire()
        self.simulate(hook=True)
        self.assertEqual(self.version(), "1.2.0")
        self.assertEqual(self.calls().count("/assets/10"), 1)

    def test_pinned_only_auto_installs_stable_patch(self):
        template = self.config.read_bytes()
        for version, pre in (("1.3.0", False), ("1.2.1-rc.1", True), ("1.2.1", True), ("1.2.1", False)):
            with self.subTest(version=version, prerelease=pre):
                self.config.write_bytes(template.replace(b'channel = "stable"',
                    f'channel = "pinned"\nversion = "{version}"'.encode()))
                self.fixture(version, prerelease=pre)
                self.simulate(hook=True)
                self.assertEqual(self.version(), "1.2.1" if (version, pre) == ("1.2.1", False) else "1.2.0")
                self.clear_sessions()
                self.expire()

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
        (self.runtime / "policies/commit.md").write_text("user edits", encoding="utf-8")
        self.assertIn("Conflict", self.simulate("update", ok=False))

    def test_fix_abandoned_session_does_not_block_update(self):
        self.fixture("1.3.0")
        self.simulate("begin", "abandoned")
        session, = (self.repo / ".git/dai-state/sessions").glob("*.json")
        self.assertIn("Active DAI sessions", self.simulate("update", ok=False))
        os.utime(session, (1000000, 1000000))
        self.simulate("update")
        self.assertEqual(self.version(), "1.3.0")
        self.assertTrue(session.exists())

    def test_fix_remove_only_unmodified_obsolete_modules(self):
        source = self.source / "kit/.harness/obsolete.py"
        source.write_bytes(b"# original")
        self.install_dev(local=True)
        target = self.runtime / "obsolete.py"
        source.unlink()
        self.assertIn("obsolete.py", self.simulate("update", "--dry-run"))
        self.assertTrue(target.exists())
        target.write_bytes(b"# local")
        self.assertIn("Conflict", self.simulate("update", ok=False))
        self.assertEqual(target.read_bytes(), b"# local")
        target.write_bytes(b"# original")
        self.simulate("update")
        self.assertFalse(target.exists())
        deployment.inspect_runtime(self.runtime)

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

    def install_dev(self, local=False):
        (self.source / "VERSION").write_text(DEV, encoding="utf-8")
        if local:
            (self.source / "REPOSITORY").unlink()
        self.run_command(sys.executable, "-I", str(self.source / "install.py"), str(self.repo))
        self.assertIn("Installed: " + DEV, self.run_command("git", "dai", "version"))
        self.run_command("git", "dai", "doctor")

    def test_dev_local_change_without_version_bump(self):
        self.install_dev(local=True)
        self.assertIn("up to date", self.simulate("update", "--check"))
        policy = self.runtime / "policies/commit.md"
        previous = policy.read_bytes()
        (self.source / "kit/.harness/policies/commit.md").write_bytes(previous + b"\nnew policy\n")
        self.assertIn("git dai update", self.simulate("version"))
        self.assertIn("available", self.simulate("update", "--check"))
        self.assertIn("commit.md", self.simulate("update", "--dry-run"))
        self.assertEqual(policy.read_bytes(), previous)
        self.simulate("update")
        self.assertEqual(policy.read_bytes(), previous + b"\nnew policy\n")
        self.assertEqual(self.version(), DEV)
        self.assertIn("up to date", self.simulate("update"))
        (self.source / "VERSION").write_text("0.1.0", encoding="utf-8")
        self.simulate("update")
        self.assertEqual(self.version(), "0.1.0")
        (self.source / "VERSION").write_text(DEV, encoding="utf-8")
        self.assertIn("downgrade", self.simulate("update", ok=False))

    def test_dev_first_release_manual_and_rollback(self):
        self.install_dev()
        self.fixture("0.0.1")
        context = json.loads(self.simulate(hook=True))["hookSpecificOutput"]["additionalContext"]
        self.assertIn(DEV + " -> 0.0.1", context)
        self.assertEqual(self.calls(), ["/latest"])
        self.assertEqual(self.version(), DEV)
        self.clear_sessions()
        self.simulate("update")
        self.assertEqual(self.version(), "0.0.1")
        self.simulate("rollback")
        self.assertEqual(self.version(), DEV)

    def test_dev_before_publication(self):
        (self.base / "http404").touch()
        self.assertIn("No accessible", self.simulate("update", "--check", ok=False))
        self.install_dev()
        self.assertIn("No accessible", self.simulate("update", "--check"))
        self.assertIn("No accessible", self.simulate("version"))
        self.assertIn("No accessible", self.simulate("update", ok=False))
        self.assertEqual(self.version(), DEV)

    def test_dev_is_never_a_release(self):
        self.assertLess(gh.number(DEV), gh.number("0.0.0-alpha.0"))
        for version in ("0.0.1-dev", "0.0.0-dev.1", "dev"):
            with self.assertRaises(ValueError):
                gh.number(version)
        api = gh.GitHub(REPO)
        item = dict(tag_name="v"+DEV, immutable=True)
        with patch.object(api, "get", return_value=[item]):
            with self.assertRaises(ValueError):
                api.latest("preview")
        with self.assertRaises(ValueError):
            api.package(item)
        self.config.write_bytes(self.config.read_bytes().replace(
            b'channel = "stable"', b'channel = "pinned"\nversion = "0.0.0-dev"'))
        self.assertIn("development", self.simulate("update", "--check", ok=False))
        self.assertFalse((self.base / "calls").exists())

    def test_package_and_archive_safety(self):
        version = "1.2.0"
        shutil.copytree(ROOT / "tools", self.source / "tools")
        shutil.copyfile(ROOT / "README.md", self.source / "README.md")
        cmd = [sys.executable, "-I", str(self.source / "tools/package.py"), "--repository", REPO,
               "--out", str(self.base), "--tag"]
        (self.source / "VERSION").write_text(DEV, encoding="utf-8")
        self.assertIn("development", self.run_command(*cmd, "v"+DEV, ok=False))
        self.assertFalse((self.base / f"DAI-{DEV}.zip").exists())
        (self.source / "VERSION").write_text(version, encoding="utf-8")
        self.run_command(*cmd, "wrong", ok=False)
        self.run_command(*cmd, "v"+version)
        data = (self.base / f"DAI-{version}.zip").read_bytes()
        files = gh.unpack(data, REPO, version)
        self.assertIn("install.py", files)
        self.assertNotIn(".git/config", files)
        self.assertIn(sha256(data).hexdigest(), (self.base / "SHA256SUMS").read_text(encoding="utf-8"))
        extracted = self.base / "reinstall"
        with zipfile.ZipFile(io.BytesIO(data)) as package:
            package.extractall(extracted)
        self.run_command(sys.executable, "-I", str(extracted / "install.py"), str(self.repo))
        self.assertEqual(self.version(), version)
        self.assertIn("GitHub: " + REPO, self.run_command("git", "dai", "version"))
        with self.assertRaises(ValueError):
            gh.unpack(data, "other/repo", version)
        with self.assertRaises(ValueError):
            gh.unpack(zip_bytes({"../outside": b"x"}), REPO, version)

    def test_preview_and_version_order(self):
        api = gh.GitHub(REPO)
        for item in (dict(tag_name="v1.2.1", prerelease=True), dict(tag_name="v1.2.1-rc.1")):
            with patch.object(api, "get", return_value=item):
                with self.assertRaisesRegex(ValueError, "No matching"):
                    api.latest("stable")
        with patch.object(api, "get", return_value=[dict(tag_name="v1.1.1"),dict(tag_name="v1.2.0-rc.2"),
                                                  dict(tag_name="v2.0.0", draft=True)]):
            self.assertEqual(api.latest("preview")["tag_name"], "v1.2.0-rc.2")
        self.assertLess(gh.number("1.2.0-rc.2"), gh.number("1.2.0"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
