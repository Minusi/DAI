"""Exercise manual release preparation with real packages and an offline GitHub API."""
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "tools"))
import draft_release as draft

SHA = "a" * 40
REPO = "example/DAI"


class DraftRelease(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.notes = Path(temp.name) / "release-notes"
        self.notes.mkdir()
        (self.notes / "unreleased.md").write_text("첫 배포 v{{VERSION}}", encoding="utf-8")
        self.enterContext(patch.object(draft, "ROOT", self.notes.parent))
        self.enterContext(patch.dict(os.environ, GH_TOKEN="offline"))
        self.enterContext(patch.object(draft, "urlopen", self.respond))
        self.history = []
        self.tag_status = 404
        self.compare_status = "ahead"
        self.response = {}
        self.bad_asset = None
        self.writes = []
        self.summary = io.StringIO()

    def respond(self, request, timeout):
        url = request.full_url
        api = f"https://api.github.com/repos/{REPO}/"
        uploads = f"https://uploads.github.com/repos/{REPO}/releases/42/assets?name="
        self.assertEqual(request.get_header("Authorization"), "Bearer offline")
        if request.get_method() == "POST":
            self.writes.append(request)
            if url == api + "releases":
                result = dict(json.loads(request.data), id=42, html_url="https://github.com/example/DAI/draft")
                result.update(self.response)
            else:
                self.assertTrue(url.startswith(uploads), url)
                name = url[len(uploads):]
                digest = sha256(request.data).hexdigest() if name != self.bad_asset else "bad"
                result = dict(state="uploaded", name=name, size=len(request.data), digest="sha256:" + digest)
        elif url.startswith(api + "releases?per_page=100&page="):
            start = (int(url.split("=")[-1]) - 1) * 100
            result = self.history[start:start + 100]
        elif url.startswith(api + "git/ref/tags/v"):
            if self.tag_status != 200:
                raise HTTPError(url, self.tag_status, "ref", {}, None)
            result = {"ref": "exists"}
        else:
            self.assertEqual(url, api + "compare/v1.0.0..." + SHA + "?per_page=1")
            result = dict(status=self.compare_status, total_commits=2)
        return io.BytesIO(json.dumps(result).encode())

    def create(self, version="1.1.0"):
        draft.create_draft(REPO, version, SHA, self.summary)

    def test_only_main_dispatch_and_valid_version(self):
        for event, ref, version, valid in [
            ("workflow_dispatch", "refs/heads/main", "1.2.3", True),
            ("workflow_dispatch", "refs/heads/main", "v1.2.3", False),
            ("workflow_dispatch", "refs/heads/main", "0.0.0-dev", False),
            ("workflow_dispatch", "refs/heads/other", "1.2.3", False),
            ("push", "refs/heads/main", "1.2.3", False),
        ]:
            with self.subTest(event=event, ref=ref, version=version):
                env = dict(os.environ, GITHUB_EVENT_NAME=event, GITHUB_REF=ref, PACKAGE_VERSION=version)
                env.pop("GH_TOKEN", None)
                result = subprocess.run([sys.executable, "-I", str(ROOT / "tools/draft_release.py"), "--check"],
                                        env=env, capture_output=True)
                self.assertEqual(result.returncode == 0, valid, result.stderr)

    def test_first_draft_is_pinned_and_both_assets_match(self):
        original = (ROOT / "VERSION").read_bytes()
        self.create()
        create, archive, sums, installer = self.writes
        payload = json.loads(create.data)
        self.assertIs(payload["draft"], True)
        self.assertIs(payload["prerelease"], False)
        self.assertEqual(payload["target_commitish"], SHA)
        self.assertEqual(payload["tag_name"], "v1.1.0")
        self.assertEqual(payload["name"], "DAI v1.1.0")
        self.assertIn("첫 배포 v1.1.0", payload["body"])
        self.assertNotIn("/compare/", payload["body"])
        self.assertTrue(archive.full_url.endswith("?name=DAI-1.1.0.zip"))
        self.assertTrue(sums.full_url.endswith("?name=SHA256SUMS"))
        self.assertTrue(installer.full_url.endswith("?name=DAI-Setup-1.1.0.pyz"))
        self.assertIn("/download/v1.1.0/DAI-Setup-1.1.0.pyz", payload["body"])
        self.assertEqual(sums.data, f"{sha256(archive.data).hexdigest()}  DAI-1.1.0.zip\n".encode())
        self.assertIn("install.py", draft.unpack(archive.data, REPO, "1.1.0"))
        self.assertEqual((ROOT / "VERSION").read_bytes(), original)
        self.assertIn("https://github.com/example/DAI/draft", self.summary.getvalue())
        self.assertIn("Publish release", self.summary.getvalue())

    def test_preview_compares_against_last_stable_commit(self):
        self.history = [dict(tag_name="v1.0.0", draft=False, prerelease=False, published_at="2026-01-01")]
        (self.notes / "v1.1.0-rc.1.md").write_text("RC v{{VERSION}}", encoding="utf-8")
        self.create("1.1.0-rc.1")
        payload = json.loads(self.writes[0].data)
        self.assertIs(payload["prerelease"], True)
        self.assertIn("RC v1.1.0-rc.1", payload["body"])
        self.assertIn(f"/compare/v1.0.0...{SHA}", payload["body"])

    def test_missing_notes_and_identical_commit_stop_before_writes(self):
        self.history = [dict(tag_name="v1.0.0", draft=False, prerelease=False, published_at="2026-01-01")]
        with self.assertRaises(FileNotFoundError):
            self.create()
        (self.notes / "v1.1.0.md").write_text("notes", encoding="utf-8")
        self.compare_status = "identical"
        with self.assertRaises(ValueError):
            self.create()
        self.assertFalse(self.writes)

    def test_existing_draft_or_release_even_on_next_page(self):
        for is_draft in (True, False):
            self.history = [dict(tag_name="other")] * 100 + [dict(tag_name="v1.1.0", draft=is_draft)]
            with self.assertRaisesRegex(ValueError, "v1.1.0"):
                self.create()
        self.assertFalse(self.writes)

    def test_existing_tag_or_lookup_failure_stops_creation(self):
        for self.tag_status, error in [(200, ValueError), (403, HTTPError)]:
            with self.assertRaises(error):
                self.create()
        self.assertFalse(self.writes)

    def test_unexpected_release_response_blocks_uploads(self):
        for self.response in [dict(draft=False), dict(target_commitish="main"), dict(tag_name="v1.0.0")]:
            self.writes.clear()
            with self.assertRaises(ValueError):
                self.create()
            self.assertEqual(len(self.writes), 1)

    def test_bad_digest_never_reports_success(self):
        for self.bad_asset in ["DAI-1.1.0.zip", "SHA256SUMS", "DAI-Setup-1.1.0.pyz"]:
            with self.assertRaisesRegex(ValueError, "업로드"):
                self.create()
            self.assertNotIn("Publish release", self.summary.getvalue())
