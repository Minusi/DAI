"""Exercise installed DAI through real Git commands in disposable repositories."""
import json
from pathlib import Path
import sys

import test_commit


def check(name, code, options=""):
    return (f'\n[checks.{name}]\ncommand = {json.dumps(sys.executable)}\n'
            f'args = {json.dumps(["-I", "-c", code])}\n{options}\n')


class Verification(test_commit.InstalledRepo):
    def configure(self, checks, options="", split=False, trust=True):
        config = self.repo / ".dai.toml"
        if split:
            folder = self.repo / ".dai"
            folder.mkdir()
            config.rename(folder / "config.toml")
            config = folder / "verification.toml"
        with config.open("a", encoding="utf-8") as file:
            file.write("\n[verification]\n" + options + "\n" + checks)
        if trust:
            self.git("dai", "verify", "--trust")
        return config

    def test_untrusted_never_runs(self):
        marker = self.repo.parent / "executed"
        code = f"from pathlib import Path; Path({str(marker)!r}).touch()"
        config = self.configure(check("lint", code), trust=False)
        self.assertIn("--trust", self.git("dai", "verify", "--all", ok=False))
        self.assertFalse(marker.exists())
        self.git("dai", "verify", "--trust")
        with config.open("a") as file:
            file.write('required = false\n')
        self.assertIn("--trust", self.git("dai", "verify", "--all", ok=False))
        self.assertFalse(marker.exists())

    def test_blocks_new_and_amend_until_pass(self):
        self.configure(check("test", "from pathlib import Path; assert Path('src/a').read_text() == 'good', 'bad input'"))
        context = self.event("UserPromptSubmit")["hookSpecificOutput"]["additionalContext"]
        self.assertIn("git dai verify", context)
        item = self.repo / "src/a"
        item.write_text("bad")
        error = self.commit("new", "src/a", ok=False)
        self.assertIn("bad input", error)
        self.assertEqual(self.git("ls-files"), "")
        item.write_text("good")
        self.commit("new", "src/a")
        self.event("Stop")
        self.event("UserPromptSubmit", 2)
        item.write_text("bad")
        self.assertIn("FAILED", self.commit("amend", "src/a", ok=False))
        self.assertEqual(self.git("show", "HEAD:src/a"), "good")
        self.assertIn("FAILED", self.git("dai", "verify", "--report"))

    def test_verified_tree_excludes_other_staged_and_untracked(self):
        self.configure(check("isolate", "from pathlib import Path; assert not Path('user').exists(); "
                             "assert not Path('other').exists(); assert Path('src/탄막 [1]').exists()"))
        (self.repo / "user").write_text("staged")
        self.git("add", "user")
        (self.repo / "user").write_text("unstaged")
        self.git("dai", "begin", "first")
        (self.repo / "other").touch()
        (self.repo / "src/탄막 [1]").touch()
        self.git("dai", "new", "--session", "first", "-m", test_commit.TITLE, "--", "src/탄막 [1]")
        self.assertEqual(self.git("show", ":user"), "staged")
        self.assertEqual((self.repo / "user").read_text(), "unstaged")
        self.assertIn("PASSED", self.git("dai", "verify", "--report"))

    def test_generic_retry_budget(self):
        self.configure(check("bad", "raise SystemExit(1)"), "max_retries = 1")
        self.git("dai", "begin", "job")
        (self.repo / "a").touch()
        args = ("dai", "new", "--session", "job", "-m", test_commit.TITLE, "--", "a")
        for _ in range(2):
            self.assertIn("FAILED", self.git(*args, ok=False))
        self.assertIn("retry limit", self.git(*args, ok=False))
        self.git("dai", "end", "job")
        self.assertEqual(self.git("ls-files"), "")

    def test_dependency_order_globs_and_split_install(self):
        self.configure(check("test", "from pathlib import Path; assert Path('built').exists()",
                             'depends_on = ["build"]\ninclude = ["**/*.py"]\nexclude = ["src/generated/**", ".codex/**"]\nworking_directory="src"')
                       + check("build", "from pathlib import Path; Path('src/built').touch()", 'include=["*.c"]')
                       + check("doc", "raise SystemExit(1)", 'include=["**/*.md"]'), split=True)
        self.install()
        self.assertFalse((self.repo / ".dai.toml").exists())
        (self.repo / "src/generated").mkdir()
        (self.repo / "src/generated/file.py").touch()
        self.assertNotIn("test", self.git("dai", "verify", "--dry-run"))
        (self.repo / "file.py").touch()
        plan = self.git("dai", "verify", "--dry-run")
        self.assertLess(plan.index("build"), plan.index("test"))
        self.assertNotIn("doc", plan)
        self.assertIn("doc", self.git("dai", "verify", "--list"))
        self.assertIn("PASSED", self.git("dai", "verify", "test"))
        self.assertFalse((self.repo / "src/built").exists())
        self.assertIn("FAILED", self.git("dai", "verify", "--all", ok=False))

    def test_bad_dependency_and_options(self):
        file = self.configure(check("a", "pass", 'depends_on=["b"]')
                              + check("b", "pass", 'depends_on=["a"]'), trust=False)
        self.assertIn("cycle", self.git("dai", "verify", "--list", ok=False))
        file.write_bytes(file.read_bytes().replace(b'depends_on=["a"]', b'requried=false'))
        self.assertIn("requried", self.git("dai", "doctor", ok=False))

    def test_blocked_required_and_optional_timeout(self):
        self.configure(check("slow", "import time; time.sleep(8)", "required=false\ntimeout=1")
                       + check("dependent", "pass", 'depends_on=["slow"]')
                       + check("independent", "pass"), "fail_fast=false")
        self.assertIn("TIMEOUT", self.git("dai", "verify", "slow"))
        self.git("dai", "verify", "--all", ok=False)
        report = self.git("dai", "verify", "--report")
        for status in ("TIMEOUT", "SKIPPED", "PASSED"):
            self.assertIn(status, report)

    def test_rename_uses_old_and_new_path(self):
        (self.repo / "old.txt").touch()
        self.git("add", "old.txt")
        self.git("commit", "-m", test_commit.TITLE)
        self.configure(check("old", "pass", 'include=["**/*.txt"]')
                       + check("new", "pass", 'include=["**/*.md"]'))
        self.git("mv", "old.txt", "new.md")
        plan = self.git("dai", "verify", "--dry-run")
        self.assertIn("old", plan)
        self.assertIn("new", plan)

    def test_optional_pre_commit_sees_index_only(self):
        self.configure(check("staged", "from pathlib import Path; assert Path('a').read_text() == 'ok'"),
                       'scope="all"')
        self.install()
        item = self.repo / "a"
        item.write_text("bad")
        self.git("add", "a")
        item.write_text("ok")
        self.assertIn("FAILED", self.git("commit", "-m", test_commit.TITLE, ok=False))
        self.git("add", "a")
        item.write_text("bad")
        self.git("commit", "-m", test_commit.TITLE)
        self.assertEqual(self.git("show", "HEAD:a"), "ok")

    def test_change_during_check_blocks_commit(self):
        item = self.repo / "item"
        self.configure(check("mutate", f"from pathlib import Path; Path({str(item)!r}).write_text('changed')"))
        self.event("UserPromptSubmit")
        item.write_text("original")
        self.assertIn("changed", self.commit("new", "item", ok=False))
        self.assertEqual(self.git("rev-parse", "--revs-only", "HEAD"), "")

    def test_check_rewriting_tracked_snapshot_fails(self):
        self.configure(check("rewrite", "from pathlib import Path; Path('a').write_text('new')"))
        (self.repo / "a").write_text("old")
        self.assertIn("changed", self.git("dai", "verify", "--all", ok=False))
        self.assertEqual((self.repo / "a").read_text(), "old")

    def test_dry_run_does_not_write_blobs(self):
        self.configure(check("test", "pass"), trust=False)
        (self.repo / "file").write_text("temporary local input")
        blob = self.git("hash-object", "file")
        self.assertIn("test", self.git("dai", "verify", "--dry-run"))
        self.git("cat-file", "-e", blob, ok=False)

    def test_final_index_guard_and_missing_hook(self):
        self.configure(check("test", "pass"))
        hook = self.repo / ".git/hooks/pre-commit"
        hook.write_bytes(b"#!/bin/sh\ngit add extra\n")
        hook.chmod(0o755)
        self.git("dai", "begin", "job")
        (self.repo / "item").touch()
        (self.repo / "extra").touch()
        args = ("dai", "new", "--session", "job", "-m", test_commit.TITLE, "--", "item")
        self.assertIn("changed", self.git(*args, ok=False))
        self.assertEqual(self.git("rev-parse", "--revs-only", "HEAD"), "")
        (self.repo / ".git/hooks/commit-msg").unlink()
        self.assertIn("commit-msg", self.git(*args, ok=False))

    def test_default_scope_and_pre_commit_conflict(self):
        self.configure(check("lint", "raise SystemExit(1)"))
        self.git("commit", "--allow-empty", "-m", test_commit.TITLE)
        hook = self.repo / ".git/hooks/pre-commit"
        hook.write_text("my custom hook")
        self.install()
        config = self.repo / ".dai.toml"
        config.write_bytes(config.read_bytes().replace(b"[verification]", b'[verification]\nscope="all"'))
        self.assertIn("Conflict", self.install(ok=False))
        self.assertEqual(hook.read_text(), "my custom hook")

    def test_disabled_dependency_error_and_fail_fast(self):
        self.configure(check("skip", "pass", "enabled=false")
                       + check("needed", "pass", 'depends_on=["skip"]')
                       + check("last", "pass"))
        self.assertIn("blocked by skip", self.git("dai", "verify", "--all", ok=False))
        self.assertIn("fail_fast", self.git("dai", "verify", "--report"))

    def test_missing_executable_reports_error(self):
        self.configure('[checks.missing]\ncommand = "does-not-exist-DAI-test"')
        self.assertIn("ERROR", self.git("dai", "verify", "--all", ok=False))

    def test_change_to_disabled_settings_during_session(self):
        config = self.configure(check("test", "pass"))
        self.git("dai", "begin", "job")
        config.write_bytes(config.read_bytes().replace(b"[verification]", b"[verification]\nenabled=false"))
        (self.repo / "file").touch()
        self.assertIn("settings changed", self.git("dai", "new", "--session", "job", "-m",
                                                   test_commit.TITLE, "--", "file", ok=False))
