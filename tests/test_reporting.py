"""Exercise reporting through the installed CLI and agent adapters."""
import json
from pathlib import Path
import sys
import unittest

import test_commit


class Reporting(test_commit.InstalledRepo):
    def setUp(self):
        super().setUp()
        home = self.repo.parent.resolve() / "personal home"
        self.env.update(HOME=str(home), USERPROFILE=str(home))
        self.personal = home / ".dai/reporting.toml"
        self.personal.parent.mkdir(parents=True)
        self.project = self.repo / ".dai/reporting.toml"

    def write(self, file, options):
        file.write_text("[reporting]\n" + options + "\n", encoding="utf-8")

    @unittest.skipUnless(sys.platform == "win32", "Windows 8.3 paths")
    def test_short_home_path_reads_personal_settings(self):
        import ctypes
        self.write(self.personal, 'style="tui"')
        home = self.personal.parents[1]
        short = ctypes.create_unicode_buffer(32768)
        length = ctypes.windll.kernel32.GetShortPathNameW(str(home), short, len(short))
        self.assertTrue(0 < length < len(short))
        if Path(short.value) == home:
            self.skipTest("8.3 file names disabled on this volume")
        self.env.update(HOME=short.value, USERPROFILE=short.value)
        result = self.git("dai", "doctor")
        self.assertIn("Reporting: tui", result)
        self.assertNotIn("Ignoring personal reporting.toml", result)

    def test_linked_home_ignores_personal_settings(self):
        self.write(self.personal, 'style="tui"')
        home = self.personal.parents[1]
        link = home.with_name("linked home")
        if sys.platform == "win32":
            import _winapi
            _winapi.CreateJunction(str(home), str(link))
            self.addCleanup(link.rmdir)
        else:
            link.symlink_to(home, target_is_directory=True)
        self.env.update(HOME=str(link), USERPROFILE=str(link))
        result = self.git("dai", "doctor")
        self.assertIn("Ignoring personal reporting.toml", result)
        self.assertIn("Reporting: default", result)

    def test_linked_personal_settings_are_ignored(self):
        target = self.personal.parents[1] / "outside"
        target.mkdir()
        self.write(target / "reporting.toml", 'style="tui"')
        try:
            self.personal.symlink_to(target / "reporting.toml")
        except OSError as error:
            if getattr(error, "winerror", None) != 1314:
                raise
            # Without symlink privileges, exercise a junction at .dai instead.
            import _winapi
            self.personal.parent.rmdir()
            _winapi.CreateJunction(str(target), str(self.personal.parent))
            self.addCleanup(self.personal.parent.rmdir)
        result = self.git("dai", "doctor")
        self.assertIn("Ignoring personal reporting.toml: linked settings", result)
        self.assertIn("Reporting: default", result)

    def test_precedence_and_agent_guidance(self):
        self.assertFalse(self.project.exists())
        self.assertIn("[DAI Reporting: default]", self.git("dai", "begin", "first"))
        self.write(self.project, 'style="custom"\n[reporting.custom]\ninstructions="표로 보고"')
        self.assertIn("표로 보고", self.git("dai", "begin", "second"))
        self.write(self.personal, 'style="tui"')
        payload = json.dumps(dict(hook_event_name="UserPromptSubmit", session_id="other")).encode()
        generic = json.loads(self.command("git", "dai", "hook", data=payload))
        for data in (self.event("UserPromptSubmit"), generic):
            context = data["hookSpecificOutput"]["additionalContext"]
            self.assertIn("[DAI Reporting: tui]", context)
            self.assertNotIn("표로 보고", context)
        self.assertIn("Reporting: tui", self.git("dai", "doctor"))
        self.write(self.project, 'enabled=false\nstyle="default"')
        self.assertNotIn("DAI Reporting", self.git("dai", "begin", "off"))
        self.write(self.personal, 'enabled=true\nstyle="tui"')
        self.assertIn("[DAI Reporting: tui]", self.git("dai", "begin", "on"))

    def test_tui_uses_committed_changes_and_only_amend_delta(self):
        self.write(self.personal, 'style="tui"')
        self.git("dai", "begin", "initial")
        (self.repo / "src/old.txt").write_bytes(b"rename")
        (self.repo / "src/remove.txt").write_bytes(b"remove")
        (self.repo / "keep").write_bytes(b"keep")
        (self.repo / "other").touch()
        self.git("add", "other")
        result = self.git("dai", "new", "--session", "initial", "-m", test_commit.TITLE,
                          "--", "src/old.txt", "src/remove.txt", "keep")
        summary = result.split("[DAI Reporting: tui]")[-1]
        self.assertIn("NEW 3", summary)
        self.assertIn("└── src/", summary)
        self.assertNotIn("other", summary)
        self.git("dai", "begin", "feedback")
        (self.repo / "src/old.txt").rename(self.repo / "src/새 이름.txt")
        (self.repo / "src/remove.txt").unlink()
        result = self.git("dai", "amend", "--session", "feedback", "-m", test_commit.TITLE,
                          "--", "src/old.txt", "src/새 이름.txt", "src/remove.txt")
        summary = result.split("[DAI Reporting: tui]")[-1]
        self.assertIn("amend " + self.git("rev-parse", "HEAD")[:12], summary)
        self.assertIn("새 이름.txt  RENAMED ← src/old.txt", summary)
        self.assertIn("remove.txt  DELETED", summary)
        self.assertNotIn("keep", summary)
        self.assertEqual(self.git("diff", "--cached", "--name-only"), "other")

    def test_disabled_and_small_change(self):
        self.write(self.personal, "enabled=false")
        self.git("dai", "begin", "one")
        (self.repo / "x").write_bytes(b"one")
        result = self.git("dai", "new", "--session", "one", "-m", test_commit.TITLE, "--", "x")
        self.assertNotIn("DAI Reporting", result)
        self.write(self.personal, 'style="tui"')
        self.git("dai", "begin", "two")
        (self.repo / "x").write_bytes(b"two")
        result = self.git("dai", "new", "--session", "two", "-m", test_commit.TITLE, "--", "x")
        self.assertIn("MODIFIED  x", result)
        self.assertNotIn("└──", result)

    def test_invalid_settings_are_advisory(self):
        self.write(self.project, 'style="tui"')
        self.write(self.personal, 'style="unknown"')
        context = self.git("dai", "begin", "task")
        self.assertIn("[DAI WARN]", context)
        self.assertIn("[DAI Reporting: tui]", context)
        (self.repo / "x").touch()
        self.git("dai", "new", "--session", "task", "-m", test_commit.TITLE, "--", "x")
        self.write(self.personal, 'style="custom"')
        self.assertIn("Reporting: default", self.git("dai", "doctor"))

    def test_checks_belong_to_current_attempt(self):
        (self.repo / ".dai/verification.toml").write_text(
            f'[checks.check]\ncommand={json.dumps(sys.executable)}\n'
            """args=["-I","-c","from pathlib import Path; assert Path('x').stat().st_size"]\n"""
            'include=["x"]\n', encoding="utf-8")
        self.git("dai", "verify", "--trust")
        self.git("dai", "begin", "first")
        (self.repo / "x").touch()
        args = ("dai", "new", "--session", "first", "-m", test_commit.TITLE, "--", "x")
        self.assertIn("[FAILED]", self.git(*args, ok=False))
        (self.repo / "x").write_bytes(b"ok")
        self.assertIn("Verification | PASSED 1", self.git(*args))
        self.git("dai", "begin", "second")
        (self.repo / "y").touch()
        report = self.git("dai", "new", "--session", "second", "-m", test_commit.TITLE, "--", "y")
        self.assertIn("Verification | NO MATCH", report)
        self.assertNotIn("PASSED 1", report)
