"""Project instructions and split commit settings across installed adapters."""
import json
import os
import tomllib

import test_commit


class ProjectPolicies(test_commit.InstalledRepo):
    def setUp(self):
        super().setUp()
        self.folder = self.repo / ".dai"
        self.main = self.folder / "config.toml"
        self.commit_config = self.folder / "commit.toml"
        self.policies = self.folder / "policies"

    def test_split_install_and_custom_title(self):
        config = tomllib.loads(self.main.read_text(encoding="utf-8"))
        self.assertNotIn("commit", config)
        self.assertTrue(self.policies.is_dir())
        self.assertEqual(list(self.policies.iterdir()), [])
        original = self.commit_config.read_bytes()
        self.assertEqual(set(tomllib.loads(original.decode())), {"commit"})
        custom = original.replace(b"[{part}][{category}] {summary}", b"{part}({category}) {summary}")
        self.commit_config.write_bytes(custom)
        self.assertIn("0 files", self.install())
        self.assertEqual(self.commit_config.read_bytes(), custom)
        self.assertIn("파트(카테고리)", self.git("dai", "begin", "task"))
        self.git("commit", "--allow-empty", "-m", test_commit.TITLE, ok=False)
        self.git("commit", "--allow-empty", "-m", "docs(api) new")
        self.assertFalse((self.repo / ".git/dai/commit.toml").exists())

    def test_shared_policy_in_all_adapters_and_reload(self):
        self.policies.mkdir(exist_ok=True)
        later = self.policies / "20-team.md"
        later.write_text("팀 지침", encoding="utf-8")
        earlier = self.policies / "10-code.md"
        earlier.write_text("코드 지침", encoding="utf-8-sig")
        (self.policies / "ignore.txt").write_text("ignore-this", encoding="utf-8")
        (self.policies / "empty.md").write_text(" ", encoding="utf-8")
        self.install("--agent", "codex", "--agent", "claude")
        cli = self.git("dai", "begin", "job")
        codex = self.event("UserPromptSubmit")["hookSpecificOutput"]["additionalContext"]
        request = json.dumps(dict(hook_event_name="UserPromptSubmit", session_id="other")).encode()
        claude = json.loads(self.command("git", "dai", "hook", data=request))
        for context in (cli, codex, claude["hookSpecificOutput"]["additionalContext"]):
            self.assertIn("git dai new", context)
            self.assertIn("10-code.md", context)
            self.assertEqual(context.count("코드 지침"), 1)
            self.assertLess(context.index("코드 지침"), context.index("팀 지침"))
            self.assertNotIn("ignore-this", context)
            self.assertNotIn("empty.md", context)
        self.assertIn("10-code.md", self.git("dai", "doctor"))
        earlier.write_text("새 지침", encoding="utf-8")
        later.unlink()
        context = self.git("dai", "begin", "next")
        self.assertIn("새 지침", context)
        self.assertNotIn("팀 지침", context)

    def test_independent_switches(self):
        self.policies.mkdir(exist_ok=True)
        (self.policies / "rules.md").write_text("unique-policy", encoding="utf-8")
        path = self.commit_config if self.commit_config.exists() else self.main
        path.write_bytes(path.read_bytes().replace(b"auto_commit = true", b"auto_commit = false"))
        context = self.git("dai", "begin", "off")
        self.assertIn("unique-policy", context)
        self.assertNotIn("git dai new", context)
        self.main.write_bytes(self.main.read_bytes().replace(b"[policies]\nenabled = true",
                                                           b"[policies]\nenabled = false"))
        self.assertNotIn("unique-policy", self.git("dai", "begin", "disabled"))

    def test_policy_read_failures_do_not_hide_core_guidance(self):
        self.policies.mkdir(exist_ok=True)
        (self.policies / "bad.md").write_bytes(b"\xff")
        context = self.git("dai", "begin", "job")
        self.assertIn("git dai new", context)
        self.assertIn("bad.md", context)
        self.git("dai", "doctor", ok=False)

    def test_linked_policy_never_injected(self):
        self.policies.mkdir(exist_ok=True)
        outside = self.repo.parent / "outside.md"
        outside.write_text("private text", encoding="utf-8")
        try:
            os.symlink(outside, self.policies / "link.md")
        except OSError as error:
            if getattr(error, "winerror", None) != 1314:
                raise
            # Windows may restrict symlinks. Exercise a linked directory instead.
            import _winapi
            target = self.repo.parent / "outside"
            target.mkdir()
            outside.rename(target / "rule.md")
            self.policies.rmdir()
            _winapi.CreateJunction(str(target), str(self.policies))
            self.addCleanup(self.policies.rmdir)
        self.assertNotIn("private text", self.git("dai", "begin", "job"))
        self.git("dai", "doctor", ok=False)

    def test_legacy_nested_commit_migration(self):
        if self.commit_config.exists():
            self.main.write_bytes(self.commit_config.read_bytes() + b"\n" + self.main.read_bytes())
            self.commit_config.unlink()
        original = self.main.read_bytes().replace(b'auto_amend = true', b'auto_amend = false # custom')
        self.main.write_bytes(original)
        self.policies.mkdir(exist_ok=True)
        rule = self.policies / "custom.md"
        rule.write_bytes(b"keep-me")
        self.install()
        self.assertFalse(self.commit_config.exists())
        self.assertIn("commit.toml", self.git("dai", "migrate", "--dry-run"))
        self.assertEqual(self.main.read_bytes(), original)
        self.git("dai", "migrate")
        self.assertIn(b"false # custom", self.commit_config.read_bytes())
        self.assertNotIn(b"[commit", self.main.read_bytes())
        self.assertIn("already", self.git("dai", "migrate"))
        self.assertEqual(rule.read_bytes(), b"keep-me")
        self.assertIn("keep-me", self.git("dai", "begin", "job"))

    def test_reject_duplicate_and_unrelated_sections(self):
        if not self.commit_config.exists():
            self.commit_config.write_bytes(b"[commit]\nenabled = false\n")
        else:
            self.main.write_bytes(self.main.read_bytes() + b"\n[commit]\nenabled = false\n")
        original = self.commit_config.read_bytes()
        self.assertIn("duplicate", self.git("dai", "migrate", ok=False))
        self.assertEqual(self.commit_config.read_bytes(), original)
        self.commit_config.write_bytes(b"[checks.test]\ncommand='unused'\n")
        self.assertIn("commit.toml", self.git("dai", "doctor", ok=False))
