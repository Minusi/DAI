"""Run with python -I tests/test_commit.py. Only touches temporary repos."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import uuid


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ".codex/hooks/commit.py"
TITLE = "[문서][탄막] 탄막 프레임워크 내용 수정"


class InstalledRepo(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="git hooks ")
        self.addCleanup(temp.cleanup)
        self.repo = Path(temp.name) / "test repo"
        self.repo.mkdir()
        self.session = uuid.uuid4().hex
        self.env = dict(os.environ, CODEX_THREAD_ID=self.session, TEMP=temp.name,
                        TMP=temp.name, TMPDIR=temp.name, GIT_CONFIG_GLOBAL=os.devnull)
        self.git("init", "-q")
        self.git("config", "user.name", "Hook Test")
        self.git("config", "user.email", "test@example.invalid")
        self.install()
        (self.repo / "src").mkdir()
        self.hooks = json.loads((self.repo / ".codex/hooks.json").read_text(encoding="utf-8"))["hooks"]

    def install(self, *args, ok=True):
        return self.command(sys.executable, "-I", str(ROOT / "install.py"), str(self.repo), *args, ok=ok)

    def command(self, *args, ok=True, cwd=None, data=None):
        result = subprocess.run(args, cwd=cwd or self.repo, env=self.env,
                                input=data, capture_output=True)
        self.assertEqual(result.returncode == 0, ok, result.stderr.decode(errors="replace"))
        return (result.stdout if ok else result.stderr).decode("utf-8").strip()

    def git(self, *args, **kwargs):
        return self.command("git", *args, **kwargs)

    def event(self, name, turn=1, **kwargs):
        payload = dict(hook_event_name=name, turn_id=str(turn), session_id=self.session, **kwargs)
        command = self.hooks[name][0]["hooks"][0]["command"]
        shell = ["powershell.exe", "-NoProfile", "-Command"] if os.name == "nt" else ["sh", "-c"]
        return json.loads(self.command(*shell, command, cwd=self.repo / "src",
                                       data=json.dumps(payload).encode()))

    def commit(self, mode, *files, ok=True):
        return self.command(sys.executable, "-I", SCRIPT, mode, "-m", TITLE, "--", *files, ok=ok)


class HookTests(InstalledRepo):
    def test_fix_doctor_detects_missing_agent_hooks(self):
        self.install("--agent", "codex", "--agent", "claude")
        for relative in (".codex/hooks.json", ".claude/settings.json"):
            path = self.repo / relative
            original = path.read_bytes()
            path.unlink()
            result = subprocess.run(["git", "dai", "doctor"], cwd=self.repo, env=self.env,
                                    capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(relative, result.stdout.decode())
            path.write_text('{"hooks":{}}', encoding="utf-8")
            self.git("dai", "doctor", ok=False)
            path.write_bytes(original)
        self.git("dai", "doctor")

    def test_fix_disabled_skip_local_reads(self):
        config = self.repo / ".dai/config.toml"
        config.write_bytes(config.read_bytes().replace(b'mode = "auto"', b'mode = "disabled"'))
        code = """
import runpy, sys
from pathlib import Path
msg = Path('.git/msg')
msg.write_text('[test][hook] message', encoding="utf-8")
reads = []
def audit(event, args):
    if event == 'open' and Path(str(args[0])).name in ('VERSION', 'install.py', 'commit.md'):
        reads.append(str(args[0]))
sys.addaudithook(audit)
sys.argv=['run.py','check',str(msg)]
runpy.run_path('.git/dai/run.py', run_name='__main__')
assert not reads, reads
"""
        self.command(sys.executable, "-I", "-c", code)
        self.assertNotIn("Latest:", self.git("dai", "version"))

    def test_titles_and_editor(self):
        msg = self.repo / ".git" / "message"
        msg.touch()
        self.git("hook", "run", "prepare-commit-msg", "--", str(msg))
        self.assertIn("# 예시: [문서][설치] 설치 절차 수정", msg.read_text(encoding="utf-8"))
        for title in ["잘못된 제목", "[게임] 설명", "[][ABC] 제목", "[A][ ] 제목",
                      "[A][B]제목", "[A][B]  ", "[A][B][C] 제목", "잘못\n" + TITLE]:
            with self.subTest(title=title):
                msg.write_text(title, encoding="utf-8")
                self.assertIn("[파트][카테고리]", self.git("hook", "run", "commit-msg",
                                                      "--", str(msg), ok=False))
        self.git("commit", "--allow-empty", "-m", "[기타][새 분류] 변경 사항", "-m", "본문")
        self.git("commit", "--amend", "-m", "bad", ok=False)
        self.assertEqual(self.git("log", "-1", "--format=%s"), "[기타][새 분류] 변경 사항")

    def test_turn_and_amend(self):
        user = self.repo / "user.txt"
        user.write_text("staged", encoding="utf-8")
        self.git("add", "user.txt")
        user.write_text("unstaged", encoding="utf-8")
        self.assertIn("amend", self.event("UserPromptSubmit")["hookSpecificOutput"]["additionalContext"])
        # A Codex tool call can have its own sandbox and temporary directory.
        other_temp = self.repo.parent / "tool temp"
        other_temp.mkdir()
        self.env.update(TEMP=str(other_temp), TMP=str(other_temp), TMPDIR=str(other_temp))
        self.assertNotIn("sessions/", self.git("status", "--porcelain"))
        self.assertIn("기존 변경", self.commit("new", "user.txt", ok=False))
        item = "src/탄막 [1].txt"
        (self.repo / item).write_text("first", encoding="utf-8")
        reminder = self.event("Stop")
        self.assertEqual(reminder["decision"], "block")
        self.event("UserPromptSubmit", prompt=reminder["reason"])
        self.commit("new", item)
        self.assertEqual(self.event("Stop", stop_hook_active=True), {})
        self.assertEqual(self.git("-c", "core.quotePath=false", "ls-tree", "--name-only", "-r", "HEAD"), item)
        self.event("UserPromptSubmit", 2)
        (self.repo / item).write_text("second", encoding="utf-8")
        self.commit("amend", item)
        self.assertEqual(self.event("Stop", 2), {})
        self.assertEqual(self.git("rev-list", "--count", "HEAD"), "1")
        self.assertEqual(self.git("show", "HEAD:" + item), "second")
        self.assertEqual(self.git("show", ":user.txt"), "staged")
        self.assertEqual(user.read_text(encoding="utf-8"), "unstaged")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.event("UserPromptSubmit", 3)
        (self.repo / item).write_text("third", encoding="utf-8")
        self.assertIn("원격", self.commit("amend", item, ok=False))
        self.commit("new", item)
        self.assertEqual(self.git("rev-list", "--count", "HEAD"), "2")

    def test_manual_commit_and_no_retry_loop(self):
        self.git("commit", "--allow-empty", "-m", TITLE)
        self.event("UserPromptSubmit")
        (self.repo / "new.txt").write_text("test", encoding="utf-8")
        self.assertIn("하네스", self.commit("amend", "new.txt", ok=False))
        self.assertEqual(self.event("Stop", 2), {})
        self.assertEqual(self.event("Stop")["decision"], "block")
        self.assertEqual(self.event("Stop", stop_hook_active=True), {})
        self.assertEqual(self.event("Stop"), {})

    def test_head_changes_during_turn(self):
        self.event("UserPromptSubmit")
        self.git("commit", "--allow-empty", "-m", TITLE)
        (self.repo / "new.txt").write_text("test", encoding="utf-8")
        self.assertIn("HEAD", self.commit("new", "new.txt", ok=False))
        self.assertEqual(self.git("rev-list", "--count", "HEAD"), "1")


    def test_updates_preserve_customizations_and_conflicts(self):
        settings = self.repo / ".dai/commit.toml"
        settings.write_text(settings.read_text(encoding="utf-8").replace(
            "[{part}][{category}] {summary}", "{part}({category}) {summary}"), encoding="utf-8")
        other = self.repo / ".codex/hooks.json"
        config = json.loads(other.read_bytes())
        config["hooks"]["Stop"].append({"hooks": [{"type":"command", "command":"other"}]})
        other.write_text(json.dumps(config), encoding="utf-8")
        self.assertIn("0 files", self.install())
        self.assertEqual(json.loads(other.read_bytes()), config)
        self.assertIn("파트(카테고리)", self.event("UserPromptSubmit")["hookSpecificOutput"]["additionalContext"])
        self.git("commit", "--allow-empty", "-m", TITLE, ok=False)
        self.git("commit", "--allow-empty", "-m", "web(api) new work")
        run = self.repo / SCRIPT
        run.write_text("custom", encoding="utf-8")
        self.assertIn("Conflict", self.install(ok=False))
        self.assertEqual(run.read_text(encoding="utf-8"), "custom")

    def local_release(self, *agents):
        source = self.repo.parent / "DAI 원본"
        source.mkdir()
        shutil.copytree(ROOT / "kit", source / "kit")
        shutil.copyfile(ROOT / "install.py", source / "install.py")
        (source / "VERSION").write_text("1.9.0\n", encoding="utf-8")
        self.command(sys.executable, "-I", str(source / "install.py"), str(self.repo), *agents)
        (source / "VERSION").write_text("1.10.0\n", encoding="utf-8")
        return source

    def test_detect_then_manually_update(self):
        source = self.local_release("--agent", "codex", "--agent", "claude")
        runtime = self.repo / ".git/dai"
        policy = runtime / "policies/commit.md"
        before = policy.read_bytes()
        (source / "kit/.harness/policies/commit.md").write_bytes(before + b"\nnew policy\n")
        settings = self.repo / ".dai/config.toml"
        customized = settings.read_bytes() + b"\n# custom\n"
        settings.write_bytes(customized)
        version = self.git("dai", "version")
        self.assertIn("Installed: 1.9.0", version)
        self.assertIn("Latest: 1.10.0", version)
        self.assertIn("git dai update", self.event("UserPromptSubmit")["hookSpecificOutput"]["additionalContext"])
        self.assertEqual(self.event("Stop"), {})
        self.assertIn("git dai update", self.git("dai", "begin", "test"))
        self.assertIn("git dai update", self.git("dai", "doctor"))
        self.assertIn("commit.md", self.git("dai", "update", "--dry-run"))
        self.assertEqual(self.git("dai", "version"), version)
        self.assertEqual(policy.read_bytes(), before)
        self.git("dai", "update", cwd=self.repo / "src")
        self.assertIn("Installed: 1.10.0", self.git("dai", "version"))
        self.assertIn("new policy", policy.read_text(encoding="utf-8"))
        self.assertEqual(settings.read_bytes(), customized)
        self.assertNotIn("git dai update", self.git("dai", "begin", "next"))
        self.assertIn("up to date", self.git("dai", "update"))
        self.assertIn("Codex Stop registered once", self.git("dai", "doctor"))
        self.assertIn("Claude Stop registered once", self.git("dai", "doctor"))

    def test_update_errors_do_not_break_hooks(self):
        source = self.local_release()
        (self.repo / SCRIPT).write_text("local edits", encoding="utf-8")
        self.assertIn("Conflict", self.git("dai", "update", ok=False))
        self.assertIn("Installed: 1.9.0", self.git("dai", "version"))
        (source / "VERSION").write_text("1.8.0", encoding="utf-8")
        self.assertNotIn("git dai update", self.git("dai", "begin", "older"))
        self.git("dai", "update", ok=False)
        (source / "VERSION").write_text("invalid", encoding="utf-8")
        self.git("dai", "update", ok=False)
        self.git("commit", "--allow-empty", "-m", TITLE)
        source.rename(self.repo.parent / "moved")
        self.assertIn("Installed: 1.9.0", self.git("dai", "version"))
        self.assertIn("install.py", self.git("dai", "update", ok=False))
        self.assertNotIn("git dai update", self.git("dai", "begin", "offline"))
        self.git("commit", "--allow-empty", "-m", TITLE)

    def test_generic_commit_notice_and_reinstall(self):
        self.repo = self.repo.parent / "generic"
        self.repo.mkdir()
        self.git("init", "-q")
        self.local_release("--agent", "generic")
        msg = self.repo / ".git/message"
        msg.write_text(TITLE, encoding="utf-8")

        def commit_notice():
            result = subprocess.run(["git", "hook", "run", "commit-msg", "--", str(msg)],
                                    cwd=self.repo, env=self.env, capture_output=True, check=True)
            return result.stderr.decode("utf-8")

        self.assertIn("git dai update", commit_notice())
        self.git("dai", "update")
        self.assertNotIn("git dai update", commit_notice())
        self.assertEqual(self.git("ls-files", "--others").splitlines(),
                         [".dai/commit.toml", ".dai/config.toml", ".dai/verification.toml"])
        metadata = self.repo / ".git/dai/update.json"
        metadata.unlink()
        self.assertIn("install.py", self.git("dai", "update", ok=False))
        self.assertNotIn("git dai update", commit_notice())
        self.install("--agent", "generic")
        self.assertTrue(metadata.is_file())
        self.assertIn("up to date", self.git("dai", "update"))

    def test_sessions_and_diagnostics(self):
        self.event("UserPromptSubmit", prompt="private-text")
        previous = self.session
        self.session = uuid.uuid4().hex
        self.event("UserPromptSubmit", 2)
        self.event("Stop", 2)
        active = list((self.repo / ".git/dai-state/sessions").glob("*.json"))
        self.assertEqual(len(active), 1)
        self.session = previous
        self.event("Stop")
        self.assertFalse(active[0].exists())
        for log in (self.repo / ".git/dai-state/logs").iterdir():
            self.assertNotIn("private-text", log.read_text(encoding="utf-8"))
        report = self.command(sys.executable, "-I", SCRIPT, "doctor")
        self.assertIn("[PASS] Stop last event:", report)

    def test_existing_pre_push_survives(self):
        folder = self.repo / ".git/hooks"
        folder.mkdir(exist_ok=True)
        hook = folder / "pre-push"
        hook.write_text("original", encoding="utf-8")
        self.install()
        self.assertEqual(hook.read_text(encoding="utf-8"), "original")
        self.assertTrue((folder / "commit-msg").exists())
        self.git("commit", "--allow-empty", "-m", "invalid", ok=False)
        self.git("commit", "--allow-empty", "-m", TITLE)

    def test_install_into_existing_project(self):
        project = self.repo.parent / "기존 프로젝트"
        project.mkdir()
        self.command("git", "init", "-q", cwd=project)
        (project / ".codex").mkdir()
        hook = {"hooks": [{"type": "command", "command": "other"}]}
        config = project / ".codex/hooks.json"
        config.write_text(json.dumps({"hooks": {"Stop": [hook]}}), encoding="utf-8")
        ignore = project / ".gitignore"
        ignore.write_bytes(b"build/")
        cmd = [sys.executable, "-I", str(ROOT / "install.py"), str(project)]
        self.command(*cmd, "--dry-run")
        self.assertFalse((project / ".harness").exists())
        self.assertEqual(ignore.read_bytes(), b"build/")
        self.command(*cmd)
        self.assertIn("0 files", self.command(*cmd))
        self.assertEqual(ignore.read_bytes(), b"build/")
        handlers = json.loads(config.read_bytes())["hooks"]["Stop"]
        self.assertEqual(len(handlers), 2)
        self.assertEqual(handlers[0], hook)

    def test_amend_disabled_and_existing_files_preserved(self):
        settings = self.repo / ".dai/commit.toml"
        settings.write_text(settings.read_text(encoding="utf-8").replace(
            "auto_amend = true", "auto_amend = false"), encoding="utf-8")
        self.event("UserPromptSubmit")
        item = self.repo / "file.txt"
        item.write_text("v1", encoding="utf-8")
        self.commit("new", item.name)
        self.event("Stop")
        self.event("UserPromptSubmit", 2)
        item.write_text("v2", encoding="utf-8")
        self.assertIn("비활성화", self.commit("amend", item.name, ok=False))
        self.assertEqual(self.git("show", "HEAD:file.txt"), "v1")
        self.assertEqual(item.read_text(encoding="utf-8"), "v2")

    def test_disabled_automation(self):
        file = self.repo / ".dai/commit.toml"
        file.write_text(file.read_text(encoding="utf-8").replace(
            "auto_commit = true", "auto_commit = false"), encoding="utf-8")
        self.event("UserPromptSubmit")
        (self.repo / "notes.md").write_text("work", encoding="utf-8")
        self.commit("new", "notes.md", ok=False)
        self.assertEqual(self.event("Stop"), {})

    def test_generic_and_claude_without_codex(self):
        project = self.repo.parent / "generic project"
        project.mkdir()
        self.repo = project
        self.git("init", "-q")
        self.git("config", "user.name", "DAI")
        self.git("config", "user.email", "test@example.invalid")
        self.install("--agent", "generic")
        self.assertEqual(self.git("ls-files", "--others").splitlines(),
                         [".dai/commit.toml", ".dai/config.toml", ".dai/verification.toml"])
        self.assertIn("git dai new --session test1", self.git("dai", "begin", "test1"))
        item = project / "notes.txt"
        item.write_text("first", encoding="utf-8")
        self.git("dai", "new", "--session", "test1", "-m", TITLE, "--", item.name)
        self.git("dai", "end", "test1")
        self.install("--agent", "claude")
        self.assertFalse((project / ".codex").exists())
        handlers = json.loads((project / ".claude/settings.json").read_bytes())["hooks"]

        def send(event):
            cmd = handlers[event][0]["hooks"][0]["command"]
            self.assertEqual(cmd, "git dai hook")
            data = json.dumps({"session_id": "abc123", "hook_event_name": event}).encode()
            return json.loads(self.command(*cmd.split(), cwd=project, data=data))

        context = send("UserPromptSubmit")["hookSpecificOutput"]["additionalContext"]
        session = context.split("--session ")[1].split()[0]
        item.write_text("second", encoding="utf-8")
        self.git("dai", "amend", "--session", session, "-m", TITLE, "--", item.name)
        self.assertEqual(send("Stop"), {})
        self.assertEqual(self.git("rev-list", "--count", "HEAD"), "1")
        self.assertIn("Claude Stop registered once", self.git("dai", "doctor"))

    def test_default_project_files(self):
        self.event("UserPromptSubmit")
        self.event("Stop")
        self.assertEqual(set(self.git("ls-files", "--others").splitlines()),
                         {SCRIPT, ".dai/commit.toml", ".dai/config.toml", ".dai/verification.toml",
                          ".codex/hooks.json"})
        self.assertTrue((self.repo / ".git/hooks/commit-msg").is_file())
        self.assertIn("0 files", self.install())


if __name__ == "__main__":
    unittest.main(verbosity=2)
