"""Offline checks for the Markdown used in GitHub release drafts."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "tools"))
import release_notes as notes

REPO = "example/DAI"


class ReleaseNotes(unittest.TestCase):
    def test_first_release(self):
        body = notes.render_notes("DAI v{{VERSION}}\n\n## 새로운 기능\n\n- 검증", "1.0.0", REPO)
        self.assertTrue(body.startswith("DAI v1.0.0<br><br>\n\n## 새로운 기능\n\n- 검증<br><br>\n\n## 다운로드 및 설치"))
        self.assertIn("https://github.com/example/DAI/releases/download/v1.0.0/DAI-Setup-1.0.0.pyz", body)
        self.assertNotIn("/path/to/project", body)
        self.assertTrue(body.endswith("<br><br>\n\n```sh\npython -I DAI-Setup-1.0.0.pyz\n```"))
        self.assertNotIn("전체 변경 내역", body)

    def test_patch_preserves_only_supplied_sections(self):
        body = notes.render_notes("\ufeff## 수정 사항\r\n- 수정\r\n\r\n## 업데이트 안내\r\n- 업데이트 안내", "1.0.1", REPO)
        self.assertTrue(body.startswith("## 수정 사항\n- 수정<br><br>\n\n## 참고 사항\n- 업데이트 안내<br><br>\n\n## 다운로드 및 설치"))
        self.assertNotIn("새로운 기능", body)

    def test_paragraph_spacing_is_idempotent(self):
        source = "첫 줄\n둘째 줄<br><br>\n\n\n- 하나\n- 둘\n## 예시\n\n```sh\necho a\n\necho b\n```\n\n끝"
        expected = ("첫 줄\n둘째 줄<br><br>\n\n- 하나\n- 둘<br><br>\n\n## 예시\n\n"
                    "```sh\necho a\n\necho b\n```\n\n끝<br><br>")
        self.assertEqual(notes.space_paragraphs(source), expected)
        self.assertEqual(notes.space_paragraphs(expected), expected)

    def test_invalid_notes(self):
        for source in ("  \r\n", "{{UNKNOWN}}", "## 주요 기능", "## 편의 기능", "## 시스템 요구 사항",
                       "## 실행 방법", "- 수정\n\n## 다운로드 및 실행", "## 다운로드 및 설치", "## 전체 변경 내역"):
            with self.subTest(source=source), self.assertRaises(ValueError):
                notes.render_notes(source, "1.0.0", REPO)

    def test_no_stable_release(self):
        self.assertIsNone(notes.previous_release([[]]))
        self.assertIsNone(notes.previous_release([[dict(published_at=None), dict(
            published_at="2026-01-01", draft=False, prerelease=True)]]))

    def test_versioned_cli_and_paginated_comparison(self):
        def item(tag, date, **flags):
            return dict(tag_name=tag, published_at=date, draft=False, prerelease=False) | flags

        pages = [[item("v3.0.0", "2026-04-01", draft=True), item("v2.0.0-beta.1", "2026-03-01", prerelease=True)],
                 [item("v1.0.1", "2026-02-01"), item("v1.0.0", "2026-01-01")]]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            history = root / "releases.json"
            history.write_text(json.dumps(pages), encoding="utf-8")
            directory = root / "release-notes"
            directory.mkdir()
            (directory / "unreleased.md").write_text("Draft", encoding="utf-8")
            for file in ("tools/release_notes.py", "kit/.harness/github_release.py", "kit/.harness/dai_stdio.py"):
                (root / file).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / file, root / file)
            cmd = [sys.executable, "-I", str(root / "tools/release_notes.py"), "--repository", REPO,
                   "--tag", "v2.0.0-rc.1", "--history", str(history)]
            self.assertTrue(subprocess.check_output([*cmd, "--preview"]).startswith(b"Draft<br><br>\n\n"))
            missing = subprocess.run(cmd, capture_output=True)
            self.assertNotEqual(missing.returncode, 0)
            self.assertIn(b"v2.0.0-rc.1.md", missing.stderr)
            (directory / "v2.0.0-rc.1.md").write_text("DAI v{{VERSION}}", encoding="utf-8")
            body = subprocess.check_output(cmd).decode("utf-8")
        self.assertTrue(body.startswith("DAI v2.0.0-rc.1<br><br>\n\n## 다운로드 및 설치"))
        self.assertIn("/download/v2.0.0-rc.1/DAI-Setup-2.0.0-rc.1.pyz", body)
        self.assertTrue(body.endswith("\n\n**전체 변경 내역** — [v1.0.1...v2.0.0-rc.1]"
                                      "(https://github.com/example/DAI/compare/v1.0.1...v2.0.0-rc.1)<br><br>\n"))
