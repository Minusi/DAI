"""Build a DAI release for manual review. No publish or tag operation."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "kit/.harness"))
from dai_stdio import configure_utf8
from package import build_setup, build_version
from release_notes import previous_release, render_notes
from github_release import release_number, repository, unpack


def api(repo, path, *, payload=None, asset=None):
    host = "api.github.com"
    content_type = "application/json"
    data = None
    if payload is not None:
        data = json.dumps(payload).encode()
    if asset is not None:
        host = "uploads.github.com"
        data = asset
        content_type = "application/zip" if path.endswith(".zip") else "application/octet-stream"
    request = Request(f"https://{host}/repos/{repo}/{path}", data=data, headers={
        "Accept": "application/vnd.github+json", "Content-Type": content_type, "User-Agent": "DAI-release",
    })
    request.add_unredirected_header("Authorization", "Bearer " + os.environ["GH_TOKEN"])
    with urlopen(request, timeout=30) as response:
        return json.load(response)


def release_history(repo, tag):
    pages = []
    while True:
        page = api(repo, f"releases?per_page=100&page={len(pages) + 1}")
        if any(item["tag_name"] == tag for item in page):
            raise ValueError(f"{tag} 릴리스 또는 초안이 이미 있습니다. 기존 내용을 유지합니다.")
        pages.append(page)
        if len(page) < 100:
            return pages


def check_tag(repo, tag):
    # GitHub ignores target_commitish when a tag already exists.
    try:
        api(repo, f"git/ref/tags/{tag}")
    except HTTPError as error:
        if error.code != 404:
            raise
    else:
        raise ValueError(f"{tag} 태그가 이미 있습니다. 새 버전을 선택하세요.")


def prepare_assets(repo, version):
    with tempfile.TemporaryDirectory() as folder:
        archive = build_version(repo, version, Path(folder))
        data = archive.read_bytes()
        sums = archive.with_name("SHA256SUMS").read_bytes()
    if len(data) > 4_000_000 or sums != f"{sha256(data).hexdigest()}  {archive.name}\n".encode():
        raise ValueError("ZIP 크기 또는 SHA256SUMS를 확인하세요.")
    unpack(data, repo, version)
    return {archive.name: data, "SHA256SUMS": sums, f"DAI-Setup-{version}.pyz": build_setup(repo, version)}


def create_draft(repo, version, sha, summary):
    repository(repo)
    release_number(version)
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise ValueError("Expected the workflow commit SHA")
    tag = "v" + version
    history = release_history(repo, tag)
    previous = previous_release(history)
    path = ROOT / "release-notes" / f"{tag}.md"
    if not path.exists() and not any(r["published_at"] for page in history for r in page):
        path = path.with_name("unreleased.md")
    body = render_notes(path.read_text(encoding="utf-8-sig"), version, repo, previous, target=sha)
    url = f"https://github.com/{repo}"
    print(f"## DAI {tag} 배포 전 확인\n\n대상 [main {sha[:8]}]({url}/commit/{sha}) · {path.name}\n", file=summary)
    if previous:
        base = previous["tag_name"]
        comparison = f"compare/{base}...{sha}"
        diff = api(repo, comparison + "?per_page=1")
        print(f"[{base} 이후 변경 내역]({url}/{comparison}) ({diff['total_commits']}건)\n", file=summary)
        if diff["status"] == "identical":
            raise ValueError("직전 정식 릴리스와 동일한 커밋입니다.")
    else:
        print("비교할 이전 정식 릴리스가 없습니다.\n", file=summary)

    assets = prepare_assets(repo, version)
    check_tag(repo, tag)
    preview = "-" in version
    release = api(repo, "releases", payload={
        "tag_name": tag, "target_commitish": sha, "name": f"DAI {tag}", "body": body,
        "draft": True, "prerelease": preview,
    })
    if (release["draft"] is not True or release["target_commitish"] != sha
            or release["tag_name"] != tag or release["prerelease"] is not preview):
        raise ValueError("초안 상태와 대상 커밋, 태그를 확인하세요. 파일을 첨부하지 않았습니다.")
    print(f"[DAI {tag} 초안 검토]({release['html_url']})\n", file=summary)
    for name, data in assets.items():
        uploaded = api(repo, f"releases/{release['id']}/assets?name={name}", asset=data)
        if (uploaded["state"] != "uploaded" or uploaded["name"] != name or uploaded["size"] != len(data)
                or uploaded["digest"] != "sha256:" + sha256(data).hexdigest()):
            raise ValueError(f"{name} 업로드 검증 실패. 초안을 발행하지 마세요.")
        print(f"- {name} · SHA-256 확인 완료", file=summary)
    print("\n릴리스 노트와 첨부 파일을 검토하고 **Enable release immutability** 설정을 확인한 뒤 "
          "**Publish release**를 직접 누르세요.", file=summary)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="Validate the dispatch without GitHub access")
    args = parser.parse_args()
    if os.environ["GITHUB_EVENT_NAME"] != "workflow_dispatch" or os.environ["GITHUB_REF"] != "refs/heads/main":
        parser.error("main 브랜치에서 Run workflow로만 실행할 수 있습니다.")
    version = os.environ["PACKAGE_VERSION"]
    try:
        release_number(version)
        if not args.check:
            with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
                create_draft(os.environ["GITHUB_REPOSITORY"], version, os.environ["GITHUB_SHA"], summary)
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    configure_utf8()
    main()
