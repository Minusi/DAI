"""Exercise the distribution ZIP from outside the source tree in isolated Git projects."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
TITLE = "[게임][테스트] 프로젝트 호환성 확인"


class PortableInstall(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="DAI transfer ")
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
                        CODEX_HOME=str(self.base / "codex"), GIT_TERMINAL_PROMPT="0")
        self.env.pop("DAI_GITHUB_TOKEN", None)
        self.command(sys.executable, "-I", ROOT / "tools/package.py", "--repository", "example/DAI",
                     "--version", "0.1.0", "--out", self.base)
        self.archive = self.base / "DAI-0.1.0.zip"
        digest = sha256(self.archive.read_bytes()).hexdigest()
        self.assertEqual((self.base / "SHA256SUMS").read_text(encoding="utf-8").strip(),
                         f"{digest}  {self.archive.name}")

    def command(self, *args, cwd=None, ok=True, data=None):
        result = subprocess.run(args, env=self.env, cwd=cwd or self.base, input=data, capture_output=True)
        self.assertEqual(result.returncode == 0, ok, (result.stdout + result.stderr).decode("utf-8", "replace"))
        return result.stdout.decode("utf-8").strip()

    def git(self, repo, *args, **kwargs):
        return self.command("git", *args, cwd=repo, **kwargs)

    def install(self, repo, *agents):
        # Only the installed files survive. No dependency on the build tree or unpack location.
        with tempfile.TemporaryDirectory(dir=self.base, prefix="배포 폴더 ") as temp:
            with zipfile.ZipFile(self.archive) as archive:
                archive.extractall(temp)
            flags = [arg for agent in agents for arg in ("--agent", agent)]
            self.command("python", "-I", Path(temp) / "install.py", repo, *flags)
        self.git(repo, "config", "user.name", "DAI Test")
        self.git(repo, "config", "user.email", "dai@example.invalid")
        info = self.git(repo, "dai", "version")
        self.assertIn("Installed: 0.1.0", info)
        self.assertIn("GitHub: example/DAI", info)
        self.git(repo, "dai", "doctor")

    def test_shared_settings_new_clone_and_worktree(self):
        repo = self.base / "한글 & spaces [1]"
        self.git(self.base, "init", "-q", repo)
        self.git(repo, "config", "core.autocrlf", "input")
        self.install(repo, "codex", "claude")
        config = repo / ".dai/config.toml"
        config.write_bytes(config.read_bytes().replace(b'mode = "auto"', b'mode = "manual"'))
        (repo / ".dai/verification.toml").write_text(
            '[checks.smoke]\ncommand = "python"\nargs = ["-I", "-c", "print(42)"]\n', encoding="utf-8")
        (repo / ".dai/policies/team.md").write_text("공유 지침", encoding="utf-8")
        self.git(repo, "add", ".")
        self.git(repo, "commit", "-qm", TITLE)

        clone = self.base / "다른 PC"
        self.git(self.base, "-c", "core.autocrlf=true", "clone", "-q", "--no-local", repo, clone)
        self.git(clone, "config", "core.autocrlf", "true")
        launcher = clone / ".codex/hooks/commit.py"
        original = launcher.read_bytes()
        self.assertIn(b"\r\n", original)
        self.install(clone, "codex", "claude")
        self.assertEqual(launcher.read_bytes(), original)
        self.assertEqual(self.git(clone, "status", "--porcelain"), "")
        self.git(clone, "dai", "verify", "--all", ok=False)
        self.git(clone, "dai", "verify", "--trust")
        self.assertIn("PASSED", self.git(clone, "dai", "verify", "--all"))
        for command in [("git", "dai", "hook"), ("python", "-I", ".codex/hooks/commit.py")]:
            event = json.dumps(dict(hook_event_name="UserPromptSubmit", session_id="smoke")).encode("utf-8")
            output = self.command(*command, cwd=clone, data=event)
            self.assertIn("공유 지침", json.loads(output)["hookSpecificOutput"]["additionalContext"])

        linked = self.base / "작업 트리"
        self.git(clone, "worktree", "add", "-qb", "work", linked)
        self.git(linked, "dai", "doctor")
        self.git(linked, "dai", "verify", "--all", ok=False)
        self.git(linked, "dai", "verify", "--trust")
        self.git(linked, "dai", "begin", "work")
        item = "내용 [1].txt"
        (linked / item).write_text("성공", encoding="utf-8")
        self.git(linked, "dai", "new", "--session", "work", "-m", TITLE, "--", item)
        self.assertEqual(self.git(linked, "show", "HEAD:" + item), "성공")
        self.assertEqual(self.git(clone, "status", "--porcelain"), "")

    def test_custom_hook_directory_and_existing_project(self):
        repo = self.base / "existing"
        self.git(self.base, "init", "-q", repo)
        self.git(repo, "config", "core.hooksPath", "tools/my hooks")
        hooks = repo / "tools/my hooks"
        hooks.mkdir(parents=True)
        other = hooks / "pre-push"
        other.write_bytes(b"#!/bin/sh\nexit 0\n")
        self.install(repo, "generic")
        self.assertEqual(other.read_bytes(), b"#!/bin/sh\nexit 0\n")
        self.assertFalse((repo / ".codex").exists())
        self.git(repo, "commit", "--allow-empty", "-m", "invalid", ok=False)
        self.git(repo, "commit", "--allow-empty", "-m", TITLE)
        self.assertEqual(self.git(repo, "log", "-1", "--format=%s"), TITLE)
