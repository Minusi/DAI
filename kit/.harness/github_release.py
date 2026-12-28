"""Read immutable GitHub release assets from a repository fixed at install time."""
import hashlib
import io
import json
import os
from pathlib import PurePosixPath
import re
import stat
import time
import urllib.parse
import urllib.request
import zipfile


DEVELOPMENT = "0.0.0-dev"


def repository(name):
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_][A-Za-z0-9_.-]*", name):
        raise ValueError("Expected GitHub OWNER/REPO")
    return name


def number(version):
    """Order local development builds before every publishable version."""
    if version == DEVELOPMENT:
        return 0, 0, 0, -1, 0
    return release_number(version)


def release_number(version):
    if version == DEVELOPMENT:
        raise ValueError("A development build cannot be used as a release")
    match = re.fullmatch(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-(alpha|beta|rc)\.(0|[1-9]\d*))?",
                         version if isinstance(version, str) else "", re.ASCII)
    if not match:
        raise ValueError("Expected VERSION in X.Y.Z or X.Y.Z-rc.N format")
    major, minor, patch, phase, index = match.groups()
    return int(major), int(minor), int(patch), ("alpha", "beta", "rc", None).index(phase), int(index or 0)


class AssetRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        url = urllib.parse.urlsplit(newurl)
        if url.scheme != "https" or url.hostname not in (
            "release-assets.githubusercontent.com", "objects.githubusercontent.com"
        ):
            raise ValueError("Unexpected GitHub asset redirect")
        # Never forward API credentials to the download host.
        return urllib.request.Request(newurl, headers={"User-Agent": "DAI"})


class GitHub:
    def __init__(self, repo, timeout=12):
        self.repo = repository(repo)
        self.deadline = time.monotonic() + timeout

    def get(self, path, limit, binary=False):
        headers = {"User-Agent": "DAI", "Accept": "application/octet-stream" if binary else "application/vnd.github+json"}
        request = urllib.request.Request(f"https://api.github.com/repos/{self.repo}/releases{path}", headers=headers)
        if token := os.getenv("DAI_GITHUB_TOKEN"):
            request.add_unredirected_header("Authorization", "Bearer " + token)
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("Release check timed out")
        with urllib.request.build_opener(AssetRedirect).open(request, timeout=min(remaining, 5)) as response:
            data = response.read(limit + 1)
        if len(data) > limit:
            raise ValueError("GitHub response exceeds size limit")
        return data if binary else json.loads(data)

    def latest(self, channel, pin=None):
        return self.candidates(channel, pin)[0]

    def candidates(self, channel, pin=None):
        """Published releases visible to this channel, in descending version order."""
        if channel == "preview":
            releases = self.get("?per_page=100", 4_000_000)
        else:
            path = f"/tags/v{pin}" if channel == "pinned" else "/latest"
            releases = [self.get(path, 1_000_000)]
        candidates = []
        for item in releases:
            tag = item.get("tag_name", "")
            if item.get("draft") or not tag.startswith("v"):
                continue
            try:
                parts = release_number(tag[1:])
            except ValueError:
                continue
            if channel == "stable" and (item.get("prerelease") or parts[3] != 3):
                continue
            if channel == "pinned" and tag != "v" + pin:
                continue
            candidates.append(item)
        if not candidates:
            raise ValueError("No matching DAI release")
        return sorted(candidates, key=lambda item: number(item["tag_name"][1:]), reverse=True)

    def asset(self, item, name, limit):
        matches = [a for a in item["assets"] if a["name"] == name and a["state"] == "uploaded"]
        if len(matches) != 1 or type(matches[0]["id"]) is not int:
            raise ValueError(f"Missing or ambiguous release asset: {name}")
        asset = matches[0]
        data = self.get(f"/assets/{asset['id']}", limit, binary=True)
        if asset.get("digest") != "sha256:" + hashlib.sha256(data).hexdigest():
            raise ValueError(f"GitHub digest mismatch: {name}")
        return data

    def package(self, item):
        if item.get("immutable") is not True:
            raise ValueError("Release is not immutable. Enable immutable releases before publishing.")
        version = item["tag_name"][1:]
        release_number(version)
        name = f"DAI-{version}.zip"
        checksums = self.asset(item, "SHA256SUMS", 4096)
        data = self.asset(item, name, 4_000_000)
        expected = f"{hashlib.sha256(data).hexdigest()}  {name}"
        if checksums.decode("utf-8").strip() != expected:
            raise ValueError("SHA256SUMS mismatch")
        return unpack(data, self.repo, version)


def unpack(data, repo, version):
    """Validate names before reading. Never extract arbitrary paths from the ZIP."""
    release_number(version)
    files = {}
    seen = set()
    total = 0
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        for entry in archive.infolist():
            path = PurePosixPath(entry.filename)
            total += entry.file_size
            if (not re.fullmatch(r"[A-Za-z0-9_./-]+", entry.filename)
                    or path.is_absolute() or ".." in path.parts or str(path) != entry.filename
                    or entry.is_dir() or entry.filename.lower() in seen
                    or stat.S_ISLNK(entry.external_attr >> 16) or total > 8_000_000 or len(files) >= 250):
                raise ValueError("Invalid release archive")
            seen.add(entry.filename.lower())
            files[entry.filename] = archive.read(entry)
    if (files.get("VERSION", b"").decode("utf-8").strip() != version
            or files.get("REPOSITORY", b"").decode("utf-8").strip() != repo):
        raise ValueError("Release identity mismatch")
    return files
