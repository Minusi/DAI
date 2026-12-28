"""Shared commit conventions and Git safeguards."""
import argparse
import os
from pathlib import Path
import re
import subprocess
import sys

from core import reporting, state, settings
from verification import gate
from core.git import ROOT, changes, git, head

BASE = Path(__file__).resolve().parents[1]
try:
    CONFIG = settings.load(ROOT)
except (OSError, ValueError) as error:
    sys.exit(f"Invalid DAI settings: {error}")
if not isinstance(CONFIG.get("commit"), dict) or not isinstance(CONFIG["commit"].get("message"), dict):
    sys.exit("Missing [commit] or [commit.message]. Check .dai/commit.toml or the legacy settings.")
COMMIT = CONFIG["commit"]
MESSAGE = COMMIT["message"]
FORMAT = MESSAGE["format"]
FIELDS = ("{part}", "{category}", "{summary}")
if any(FORMAT.count(key) != 1 for key in FIELDS) or not FORMAT.endswith("{summary}"):
    sys.exit("format requires {part}, {category} and a final {summary}.")
if not MESSAGE["suggested_parts"] or not all(isinstance(p, str) and p.strip() for p in MESSAGE["suggested_parts"]):
    sys.exit("suggested_parts requires at least one part.")
if not all(isinstance(flag, bool) for flag in (
    COMMIT["enabled"], COMMIT["auto_commit"], COMMIT["auto_amend"],
    MESSAGE["allow_custom_parts"], CONFIG["diagnostics"]["enabled"]
)):
    sys.exit("Expected boolean commit and diagnostics flags.")

DISPLAY = FORMAT.format(part="파트", category="카테고리", summary="수정 내용")
EXAMPLE = FORMAT.format(part=MESSAGE["suggested_parts"][0],
                        category=MESSAGE["example_category"], summary=MESSAGE["example_summary"])
FIELD = r"[^\[\]\s](?:[^\[\]\r\n]*[^\[\]\s])?"
PATTERN = re.escape(FORMAT)
for key in FIELDS:
    expression = r"\S.*" if key == "{summary}" else FIELD
    PATTERN = PATTERN.replace(re.escape(key), f"(?P<{key[1:-1]}>{expression})")


def validate(title):
    match = re.fullmatch(PATTERN, title)
    if not match:
        sys.exit(f"커밋 제목 형식: {DISPLAY}\n예시: {EXAMPLE}")
    if not MESSAGE["allow_custom_parts"] and match["part"] not in MESSAGE["suggested_parts"]:
        sys.exit("허용된 파트: " + ", ".join(MESSAGE["suggested_parts"]))


def message_hook(mode, file):
    if not COMMIT["enabled"]:
        return
    if mode == "hint":
        with file.open("ab") as target:
            subprocess.run(["git", "stripspace", "--comment-lines"], check=True,
                           input=f"{DISPLAY}\n예시: {EXAMPLE}\n".encode(), stdout=target)
        return
    flags = [] if os.getenv("GIT_EDITOR") == ":" else ["--strip-comments"]
    data = subprocess.check_output(["git", "stripspace", *flags], input=file.read_bytes())
    validate(data.decode("utf-8").partition("\n")[0])


def policy(session=None):
    if not COMMIT["enabled"] or not COMMIT["auto_commit"]:
        return "이 프로젝트에서 자동 커밋과 자동 amend는 꺼져 있다."
    extra = f" --session {session}" if session else ""
    parts = ", ".join(MESSAGE["suggested_parts"])
    kind = "권장" if MESSAGE["allow_custom_parts"] else "허용"
    modes = "직전 작업 피드백은 new 대신 amend를 쓸 수 있다." if COMMIT["auto_amend"] else "amend를 사용하지 않는다."
    return (
        (BASE / "policies/commit.md").read_text(encoding="utf-8")
        + f'\n루트에서 git dai new{extra} -m "{DISPLAY}" -- 파일경로 ... 를 사용한다.\n'
        + f'{kind} 파트는 {parts}이다. 제목 언어는 {MESSAGE["language"]}다. {modes}'
    )


def guard(snapshot, mode):
    current = head()
    if snapshot.get("branch") is not None and snapshot["branch"] != git("branch", "--show-current").strip():
        sys.exit("작업 중 브랜치가 변경되었습니다.")
    if snapshot["head"] != current:
        sys.exit("작업 중 HEAD가 변경되었습니다. 커밋 내역을 확인하세요.")
    git_dir = Path(git("rev-parse", "--absolute-git-dir").strip())
    if any((git_dir / name).exists() for name in (
        "MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply", "sequencer"
    )):
        sys.exit("진행 중인 Git 작업이 있어 자동 커밋을 중단합니다.")
    marker = git_dir / "codex-last-commit"
    options = []
    if mode == "amend":
        if not current or not marker.exists() or marker.read_text(encoding="utf-8").strip() != current:
            sys.exit("하네스가 만든 직전 커밋만 amend할 수 있습니다.")
        if git("for-each-ref", "--contains", current, "--format=%(refname)", "refs/remotes", "refs/tags"):
            sys.exit("원격 추적 브랜치나 태그에 포함된 커밋은 amend할 수 없습니다.")
        options.append("--amend")
    return marker, options


def commit(session):
    if not COMMIT["enabled"] or not COMMIT["auto_commit"]:
        sys.exit("자동 커밋이 비활성화되어 있습니다.")
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["new", "amend"])
    parser.add_argument("-m", "--message", required=True)
    parser.add_argument("--session", default=session)
    parser.add_argument("files", nargs="+")
    args = parser.parse_intermixed_args()
    validate(args.message.partition("\n")[0])
    snapshot = state.read(args.session) if args.session else {}
    if not snapshot:
        sys.exit("작업 시작 기록이 없습니다. git dai doctor 로 확인하세요.")
    if args.mode == "amend" and not COMMIT["auto_amend"]:
        sys.exit("자동 amend가 비활성화되어 있습니다.")
    marker, options = guard(snapshot, args.mode)
    status = changes()
    files = [name.replace(os.sep, "/") for name in args.files]
    protected = set(snapshot["exclude"]) - set(snapshot.get("retry_files", []))
    for name in files:
        if name not in status or name in protected:
            sys.exit(f"기존 변경이거나 새 변경 파일이 아닙니다: {name}")
    os.utime(state.path(args.session))
    verified, checks = gate.before_commit(args.session, snapshot, files, status)
    if verified:
        guard(snapshot, args.mode)
    untracked = [name for name in files if status[name] == "??"]
    if untracked:
        git("add", "--intent-to-add", "--", *untracked)
    # --only keeps unrelated staged changes out of the commit.
    result = git("commit", "--only", *options, "-m", args.message, "--", *files, extra_env=verified)
    revision = head()
    marker.write_text(revision + "\n", encoding="utf-8")
    state.pending(args.session).unlink(missing_ok=True)
    print(result)
    reporting.completed(args.mode, snapshot["head"], revision, checks)
