"""Render the release body from a versioned change list and GitHub release pages."""
import argparse
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "kit/.harness"))
from github_release import release_number, repository
from dai_stdio import configure_utf8


def previous_release(pages):
    published = (item for page in pages for item in page
                 if item["published_at"] and not item["draft"] and not item["prerelease"])
    return max(published, key=lambda item: item["published_at"], default=None)


def space_paragraphs(markdown):
    """Space prose and list blocks once, leaving headings and fenced code intact."""
    lines = []
    fence = None
    paragraph = False
    # A final empty line also closes a paragraph at the end of the notes.
    for line in (markdown + "\n").split("\n"):
        if fence:
            lines.append(line)
            if fence.fullmatch(line):
                fence = None
            continue

        opening = re.match(r" {0,3}(`{3,}|~{3,})", line)
        heading = re.match(r" {0,3}#{1,6}(?:\s|$)", line)
        if paragraph and (not line.strip() or heading or opening):
            text = re.sub(r"(?:<br\s*/?>\s*)+$", "", lines[-1].rstrip(), flags=re.I)
            lines[-1] = text + "<br><br>"
            lines.append("")
            paragraph = False
        if not line.strip():
            if lines and lines[-1]:
                lines.append("")
            continue
        if opening:
            marker = opening[1]
            fence = re.compile(r" {0,3}" + marker + marker[0] + r"*\s*")
        paragraph = not (heading or opening)
        lines.append(line)
    return "\n".join(lines).rstrip("\n")


def render_notes(source, version, repo, previous=None, *, target=None):
    release_number(version)
    repository(repo)
    changes = source.removeprefix("\ufeff").replace("\r\n", "\n").strip()
    if not changes:
        raise ValueError("Write the changes for this version before publishing")
    if re.search(r"^##[ \t]+(주요 기능|편의 기능|시스템 요구 사항|실행 방법|다운로드 및 실행|다운로드 및 설치|전체 변경 내역)[ \t]*$", changes, re.M):
        raise ValueError("Include only changes, without product or download sections")
    changes = changes.replace("{{VERSION}}", version)
    changes = re.sub(r"^##[ \t]+업데이트 안내[ \t]*$", "## 참고 사항", changes, flags=re.M)
    if "{{" in changes or "}}" in changes:
        raise ValueError("Unknown placeholder in release notes")

    installer = f"DAI-Setup-{version}.pyz"
    url = f"https://github.com/{repo}/releases/download/v{version}/{installer}"
    sections = [
        changes,
        "## 다운로드 및 설치",
        f"1. [**DAI 설치 도우미**]({url})를 내려받아 여세요. ZIP은 따로 받을 필요가 없습니다.\n"
        "2. Git 프로젝트 폴더와 에이전트를 선택하고 **설치**를 누르세요.\n"
        "3. 설치가 끝나면 에이전트에서 훅을 검토하고 승인한 뒤 새 세션을 시작하세요.",
        "파일이 열리지 않으면 다운로드 폴더의 터미널에서 실행하세요.",
        f"```sh\npython -I {installer}\n```",
    ]
    if previous:
        base = previous["tag_name"]
        release_number(base.removeprefix("v"))
        if not base.startswith("v") or base == f"v{version}":
            raise ValueError(f"Invalid previous release tag: {base}")
        comparison = f"{base}...v{version}"
        # A draft has no tag yet. Link to the commit that the reviewer will publish.
        head = target or f"v{version}"
        sections.append(f"**전체 변경 내역** — [{comparison}](https://github.com/{repo}/compare/{base}...{head})")
    return space_paragraphs("\n\n".join(sections))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repository", required=True)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--history", type=Path, help="JSON pages from gh api --paginate --slurp")
    parser.add_argument("--preview", action="store_true", help="Read unreleased.md for local preview only")
    args = parser.parse_args()
    version = args.tag.removeprefix("v")
    if not args.tag.startswith("v"):
        parser.error("Release tags must start with v")
    try:
        release_number(version)
        path = ROOT / "release-notes" / ("unreleased.md" if args.preview else f"{args.tag}.md")
        source = path.read_text(encoding="utf-8-sig")
        pages = json.loads(args.history.read_bytes()) if args.history else []
        body = render_notes(source, version, args.repository, previous_release(pages))
    except (OSError, ValueError) as error:
        parser.error(f"{args.tag}: {error}")
    sys.stdout.buffer.write((body + "\n").encode("utf-8"))


if __name__ == "__main__":
    configure_utf8()
    main()
