"""Migration using the installed CLI and real Git indexes."""
import sys
import tomllib

import test_commit


class Migration(test_commit.InstalledRepo):
    def setUp(self):
        super().setUp()
        self.flat = self.repo / ".dai.toml"
        self.folder = self.repo / ".dai"
        self.main = self.folder / "config.toml"
        self.extra = self.folder / "verification.toml"
        self.commit_config = self.folder / "commit.toml"

    def legacy(self):
        if self.main.exists():
            self.flat.write_bytes(self.commit_config.read_bytes() + b"\n" + self.main.read_bytes())
            self.main.unlink()
            self.commit_config.unlink()
            (self.folder / "policies").rmdir()
            self.extra.unlink()
            self.folder.rmdir()

    def test_new_layout_and_repeat(self):
        self.assertTrue(self.main.is_file())
        self.assertFalse(self.flat.exists())
        self.assertEqual(tomllib.loads(self.extra.read_text(encoding="utf-8")), {})
        self.assertIn("Verification disabled", self.git("dai", "doctor"))
        self.assertIn("already", self.git("dai", "migrate"))
        self.assertIn("0 files", self.install())

    def test_legacy_reinstall_preview_and_preserve_index(self):
        self.legacy()
        self.git("add", ".dai.toml")
        self.git("commit", "-m", test_commit.TITLE)
        self.flat.write_bytes(self.flat.read_bytes() + b"\n# staged\n")
        self.git("add", ".dai.toml")
        before = self.git("ls-files", "--stage")
        original = self.flat.read_bytes() + b"# local\n"
        self.flat.write_bytes(original)
        self.install()
        self.assertFalse(self.folder.exists())
        self.assertIn("config.toml", self.git("dai", "migrate", "--dry-run"))
        self.assertFalse(self.folder.exists())
        self.assertEqual(self.flat.read_bytes(), original)
        self.git("dai", "migrate", cwd=self.repo / "src")
        self.assertEqual(self.git("ls-files", "--stage"), before)
        self.assertFalse(self.flat.exists())
        self.assertEqual(self.commit_config.read_bytes() + self.main.read_bytes(), original)
        self.assertTrue((self.folder / "policies").is_dir())
        self.assertTrue(self.extra.exists())
        self.assertIn("already", self.git("dai", "migrate"))

    def test_split_preserves_comments_multiline_and_trust(self):
        self.legacy()
        source = ('verification.max_retries = 2\n# 기타 설정\n'
                  'note = """multi\n[checks.not_a_table]\nline"""\n'
                  + self.flat.read_text(encoding="utf-8")
                  + '\n# 검사\n["checks".unit]\ncommand = "python"\n'
                    'args = [\n "-I", "-c", "print(42)"\n] # args\n'
                    '[custom]\nkey = "기타"\n')
        self.flat.write_bytes(source.replace("\n", "\r\n").encode())
        self.git("dai", "verify", "--trust")
        self.git("dai", "migrate")
        main = tomllib.loads(self.main.read_text(encoding="utf-8"))
        extra = tomllib.loads(self.extra.read_text(encoding="utf-8"))
        self.assertEqual(set(extra), {"verification", "checks"})
        commit = tomllib.loads(self.commit_config.read_text(encoding="utf-8"))
        self.assertEqual(main | extra | commit, tomllib.loads(source))
        self.assertNotIn("commit", main)
        self.assertNotIn("checks", main)
        self.assertIn(b"# args\r\n", self.extra.read_bytes())
        self.assertIn("기타 설정", self.main.read_text(encoding="utf-8"))
        self.assertIn("PASSED", self.git("dai", "verify", "--all"))

    def test_keep_existing_verification_and_other_files(self):
        self.legacy()
        self.folder.mkdir()
        data = b"# existing\n[verification]\nenabled = false\n"
        self.extra.write_bytes(data)
        other = self.folder / "keep"
        other.touch()
        self.git("dai", "migrate")
        self.assertEqual(self.extra.read_bytes(), data)
        self.assertTrue(other.exists())

    def test_refuse_conflicting_files(self):
        self.legacy()
        original = self.flat.read_bytes() + b"\n[verification]\nenabled=false\n"
        self.flat.write_bytes(original)
        self.folder.mkdir()
        data = b"[verification]\nenabled=true\n"
        self.extra.write_bytes(data)
        self.assertIn("duplicate", self.git("dai", "migrate", ok=False))
        self.assertEqual(self.flat.read_bytes(), original)
        self.assertEqual(self.extra.read_bytes(), data)
        self.main.write_bytes(b"keep")
        self.assertIn("Choose", self.git("dai", "migrate", ok=False))
        self.assertEqual(self.main.read_bytes(), b"keep")

    def test_invalid_plan_leaves_source_untouched(self):
        self.legacy()
        data = self.flat.read_bytes() + b'\n[checks.test]\ncommand="python"\ndepends_on=["undefined"]\n'
        self.flat.write_bytes(data)
        self.assertIn("Unknown check", self.git("dai", "migrate", ok=False))
        self.assertEqual(self.flat.read_bytes(), data)
        self.assertFalse(self.folder.exists())

    def test_rollback_after_doctor_failure(self):
        self.legacy()
        original = self.flat.read_bytes()
        (self.repo / ".git/hooks/commit-msg").write_text("modified", encoding="utf-8")
        self.assertIn("doctor", self.git("dai", "migrate", ok=False))
        self.assertEqual(self.flat.read_bytes(), original)
        self.assertFalse(self.folder.exists())

    def test_existing_nested_inline_and_disjoint_settings(self):
        self.legacy()
        self.folder.mkdir()
        self.flat.rename(self.main)
        self.main.write_bytes(self.main.read_bytes() + b'\n[checks.test]\ncommand = "python"\n')
        self.extra.write_bytes(b"verification.max_retries = 1\n")
        self.git("dai", "migrate")
        settings = tomllib.loads(self.extra.read_text(encoding="utf-8"))
        self.assertEqual(settings["verification"]["max_retries"], 1)
        self.assertIn("test", settings["checks"])
        self.assertNotIn(b"[checks", self.main.read_bytes())
        self.assertIn("already", self.git("dai", "migrate"))

    def test_fix_backup_survives_second_failure(self):
        self.legacy()
        original = self.flat.read_bytes()
        (self.repo / ".git/hooks/commit-msg").write_text("modified", encoding="utf-8")
        code = """
import runpy, sys
from pathlib import Path
from unittest.mock import patch
rename = Path.rename
# Git returns a long path even when Windows started Python under an 8.3 alias.
original_path = (Path.cwd() / '.dai.toml').resolve()
def fail_restore(self, target):
    if target.resolve() == original_path:
        raise PermissionError('restore blocked')
    return rename(self, target)
sys.argv = ['run.py', 'migrate']
with patch.object(Path, 'rename', fail_restore):
    runpy.run_path('.git/dai/run.py', run_name='__main__')
"""
        error = self.command(sys.executable, "-I", "-c", code, ok=False)
        backup = self.repo / ".git/dai-state/migration-backup/.dai.toml"
        self.assertIn("migration-backup", error)
        self.assertEqual(backup.read_bytes(), original)
        self.flat.write_bytes(original)
        self.assertIn("migration-backup", self.git("dai", "migrate", ok=False))
        self.assertEqual(backup.read_bytes(), original)
