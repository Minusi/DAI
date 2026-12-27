"""First-install wizard shipped as a standalone Python zip application."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from urllib.error import HTTPError
from zipfile import BadZipFile

from dai_stdio import configure_utf8
from github_release import GitHub

AGENTS = {"Codex": ("codex",), "Claude Code": ("claude",),
          "Codex + Claude Code": ("codex", "claude"), "Git / CLI": ("generic",)}
ERRORS = (ValueError, OSError, RuntimeError, BadZipFile)


def command(root, *args):
    executable = shutil.which(args[0])
    if not executable:
        raise ValueError(f"{args[0]} 명령을 찾을 수 없습니다. Git과 Python 3.11 이상을 설치하고 PATH를 확인하세요.")
    result = subprocess.run([executable, *args[1:]], cwd=root, capture_output=True, stdin=subprocess.DEVNULL)
    if result.returncode:
        detail = result.stderr or result.stdout
        raise ValueError(detail.decode("utf-8", "replace").strip() or f"{args[0]} 실행 실패")
    return result.stdout.decode("utf-8").strip()


def install(repo, version, project, agents):
    root = Path(project).expanduser().resolve()
    if not root.is_dir():
        raise ValueError("설치할 프로젝트 폴더를 선택하세요.")
    if not (root / ".git").exists() or not os.path.samefile(root, command(root, "git", "rev-parse", "--show-toplevel")):
        raise ValueError("Git 저장소의 최상위 폴더를 선택하세요. 아직 Git을 사용하지 않는 폴더라면 먼저 Git을 초기화하세요.")
    command(root, "python", "-I", "-c",
            "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 'Python 3.11+ required')")
    client = GitHub(repo, timeout=60)
    try:
        item = client.latest("pinned", version)
        if item["tag_name"] != "v" + version or item.get("draft"):
            raise ValueError("요청한 버전과 배포본이 다릅니다.")
        files = client.package(item)
    except HTTPError as error:
        raise ValueError(f"GitHub에서 v{version}을 받지 못했습니다. 발행 여부와 접근 권한을 확인하세요 (HTTP {error.code}).") from error
    if "install.py" not in files:
        raise ValueError("설치 파일을 찾을 수 없습니다.")
    with tempfile.TemporaryDirectory(prefix="DAI-setup-") as temp:
        for name, data in files.items():
            path = Path(temp) / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        flags = [arg for agent in agents for arg in ("--agent", agent)]
        command(root, "python", "-I", str(Path(temp) / "install.py"), str(root), *flags)
    try:
        command(root, "git", "dai", "doctor")
    except ValueError as error:
        raise ValueError(f"설치 후 진단에 실패했습니다. 프로젝트에서 git dai doctor를 실행하세요.\n{error}") from error
    message = f"DAI v{version} 설치 및 진단 완료\n{root}"
    if set(agents) != {"generic"}:
        message += "\n에이전트에서 훅을 검토하고 승인한 뒤 새 세션을 시작하세요."
    return message


def wizard(repo, version):
    try:
        import tkinter as tk
        from tkinter import filedialog, messagebox, ttk
    except ImportError:
        return False
    try:
        window = tk.Tk()
    except tk.TclError:
        return False
    window.title(f"DAI v{version} 설치")
    frame = ttk.Frame(window, padding=20)
    frame.grid(sticky="nsew")
    window.columnconfigure(0, weight=1)
    frame.columnconfigure(0, weight=1)
    project = tk.StringVar()
    agent = tk.StringVar(value="Codex")
    status = tk.StringVar(value="Git 프로젝트의 최상위 폴더를 선택하세요.")
    ttk.Label(frame, text="프로젝트 폴더").grid(row=0, column=0, sticky="w")
    field = ttk.Entry(frame, textvariable=project, width=48)
    field.grid(row=1, column=0, sticky="ew", pady=6)

    def browse():
        path = filedialog.askdirectory(parent=window, mustexist=True, title="Git 프로젝트 선택")
        if path:
            project.set(path)

    choose = ttk.Button(frame, text="찾아보기", command=browse)
    choose.grid(row=1, column=1, padx=(8, 0))
    ttk.Label(frame, text="사용할 에이전트").grid(row=2, column=0, sticky="w", pady=(8, 0))
    select = ttk.Combobox(frame, textvariable=agent, values=list(AGENTS), state="readonly")
    select.grid(row=3, column=0, sticky="ew", pady=6)
    ttk.Label(frame, textvariable=status).grid(row=4, column=0, sticky="w", pady=(14, 0))

    def finish(task):
        if not task.done():
            window.after(100, finish, task)
            return
        try:
            result = task.result()
        except Exception as error:
            window.protocol("WM_DELETE_WINDOW", window.destroy)
            choose.configure(state="normal")
            field.configure(state="normal")
            start.configure(state="normal")
            select.configure(state="readonly")
            status.set("설치 결과를 확인한 뒤 다시 시도하세요.")
            messagebox.showerror("DAI 설치 확인", str(error), parent=window)
            return
        messagebox.showinfo("설치 완료", result, parent=window)
        window.destroy()

    def submit():
        if not project.get().strip():
            browse()
        if not project.get().strip():
            return
        for control in (choose, start, select, field):
            control.configure(state="disabled")
        window.protocol("WM_DELETE_WINDOW", lambda: None)
        status.set("다운로드, 무결성 검사 및 설치 진행 중…")
        task = worker.submit(install, repo, version, project.get(), AGENTS[agent.get()])
        window.after(100, finish, task)

    start = ttk.Button(frame, text="설치", command=submit)
    start.grid(row=4, column=1, padx=(8, 0), pady=(14, 0))
    with ThreadPoolExecutor(max_workers=1) as worker:
        window.mainloop()
    return True


def main(repo, version):
    configure_utf8()
    if sys.version_info < (3, 11):
        sys.exit("Python 3.11+ required")
    parser = argparse.ArgumentParser(description=f"DAI v{version} 설치")
    parser.add_argument("project", nargs="?", type=Path)
    parser.add_argument("--agent", action="append", choices=["codex", "claude", "generic"])
    args = parser.parse_args()
    try:
        if args.project is None:
            if not args.agent and wizard(repo, version):
                return
            folder = input("Git 프로젝트 폴더 경로 (취소하려면 Enter): ").strip().strip('"')
            if not folder:
                return
            args.project = Path(folder)
            if not args.agent:
                labels = list(AGENTS)
                for i, name in enumerate(labels, start=1):
                    print(f"{i}. {name}")
                answer = input("에이전트 번호 [1]: ").strip() or "1"
                if answer not in ("1", "2", "3", "4"):
                    raise ValueError("에이전트 번호가 올바르지 않습니다.")
                args.agent = AGENTS[labels[int(answer) - 1]]
        print(install(repo, version, args.project, args.agent or ["codex"]))
    except EOFError:
        parser.error("터미널에서 설치할 Git 프로젝트 경로를 지정하세요.")
    except ERRORS as error:
        parser.error(str(error))
