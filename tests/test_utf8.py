"""Reproduce redirected Windows streams even on a UTF-8 host."""
import json
from pathlib import Path
import sys

import test_commit


# Python -I ignores PYTHONIOENCODING. Change the actual streams before each entry point.
LEGACY_STDIO = """
import runpy, sys
for stream in (sys.stdin, sys.stdout, sys.stderr):
    stream.reconfigure(encoding="cp1252")
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name="__main__")
"""


class Utf8IO(test_commit.InstalledRepo):
    def legacy(self, script, *args, **kwargs):
        return self.command(sys.executable, "-I", "-c", LEGACY_STDIO, str(script), *args, **kwargs)

    def test_install_and_doctor_redirected(self):
        project = self.repo.parent / "한글 프로젝트"
        project.mkdir()
        self.git("init", "-q", cwd=project)
        install = test_commit.ROOT / "install.py"
        self.assertIn(project.name, self.legacy(install, str(project), "--dry-run"))
        self.assertIn(project.name, self.legacy(install, str(project)))
        for entry in [(".git/dai/doctor.py",), (test_commit.SCRIPT, "doctor"), (".git/dai/run.py", "doctor")]:
            with self.subTest(entry=entry):
                output = self.legacy(*entry, cwd=project)
                self.assertIn("[문서][설치] 설치 절차 수정", output)

    def test_hook_input_output_and_errors(self):
        event = dict(hook_event_name="UserPromptSubmit", session_id="세션", turn_id="첫 요청")
        payload = json.dumps(event, ensure_ascii=False).encode("utf-8")
        output = self.legacy(test_commit.SCRIPT, data=payload)
        self.assertIn("커밋", output)
        self.assertIn("커밋", json.loads(output)["hookSpecificOutput"]["additionalContext"])
        state, = (self.repo / ".git/dai-state/sessions").glob("*.json")
        self.assertEqual(json.loads(state.read_text(encoding="utf-8"))["turn"], event["turn_id"])
        message = self.repo / "message"
        message.write_text("invalid", encoding="utf-8")
        self.assertIn("커밋 제목 형식", self.legacy(test_commit.SCRIPT, "check", str(message), ok=False))

    def test_verification_log_and_error(self):
        self.env.update(PYTHONUTF8="0", PYTHONIOENCODING="cp1252")
        config = self.repo / ".dai/verification.toml"
        config.write_text('[verification]\n[checks.demo]\n'
                          f'command = {json.dumps(sys.executable)}\n'
                          """args = ["-c", "import sys; sys.exit('한글 오류')"]\n""", encoding="utf-8")
        self.git("dai", "verify", "--trust")
        self.assertIn("한글 오류", self.git("dai", "verify", "--all", ok=False))
        log, = (self.repo / ".git/dai-state/verification").glob("run-*/1.log")
        self.assertEqual(log.read_text(encoding="utf-8").strip(), "한글 오류")

    def test_release_tools_redirected(self):
        tools = test_commit.ROOT / "tools"
        dest = self.repo / "배포"
        args = ("--repository", "example/DAI")
        output = self.legacy(tools / "package.py", *args, "--version", "1.2.3", "--out", str(dest))
        self.assertEqual(Path(output), dest / "DAI-1.2.3.zip")
        error = self.legacy(tools / "release_notes.py", *args, "--tag", "v1.2.3", "--잘못된옵션", ok=False)
        self.assertIn("--잘못된옵션", error)
