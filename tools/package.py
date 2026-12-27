"""Build a deterministic release from the distribution files only."""
import argparse
import hashlib
import io
from pathlib import Path
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "kit/.harness"))
from github_release import release_number, repository
from dai_stdio import configure_utf8


def build_setup(repo, version):
    """Pack the wizard with the same release verification code the updater uses."""
    repository(repo)
    release_number(version)
    files = {"__main__.py": f"from setup_dai import main\nmain({repo!r}, {version!r})\n".encode("utf-8")}
    for path in (ROOT / "tools/setup_dai.py", ROOT / "kit/.harness/github_release.py",
                 ROOT / "kit/.harness/dai_stdio.py"):
        files[path.name] = path.read_bytes().replace(b"\r\n", b"\n")
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        for name, data in files.items():
            archive.writestr(zipfile.ZipInfo(name), data, compress_type=zipfile.ZIP_DEFLATED)
    return output.getvalue()


def build(repo, tag, destination):
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    release_number(version)
    if tag != f"v{version}":
        raise ValueError(f"Tag {tag} does not match VERSION {version}")
    return build_version(repo, version, destination)


def build_version(repo, version, destination):
    """Stamp the distribution only. Keep the checkout at its development version."""
    release_number(version)
    files = {"REPOSITORY": (repository(repo) + "\n").encode(), "VERSION": (version + "\n").encode("utf-8")}
    for path in [ROOT / "install.py", ROOT / "README.md", *(ROOT / "kit").rglob("*")]:
        if path.is_symlink():
            raise ValueError(f"Release contains link: {path}")
        if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc":
            files[path.relative_to(ROOT).as_posix()] = path.read_bytes().replace(b"\r\n", b"\n")
    destination.mkdir(parents=True, exist_ok=True)
    package = destination / f"DAI-{version}.zip"
    with zipfile.ZipFile(package, "w") as archive:
        for name in sorted(files):
            archive.writestr(zipfile.ZipInfo(name), files[name], compress_type=zipfile.ZIP_DEFLATED)
    checksum = hashlib.sha256(package.read_bytes()).hexdigest()
    (destination / "SHA256SUMS").write_bytes(f"{checksum}  {package.name}\n".encode())
    return package


if __name__ == "__main__":
    configure_utf8()
    parser = argparse.ArgumentParser()
    parser.add_argument("--repository", required=True)
    versions = parser.add_mutually_exclusive_group(required=True)
    versions.add_argument("--tag", help="Require a matching checkout VERSION")
    versions.add_argument("--version", help="Set the version inside the ZIP only")
    parser.add_argument("--out", type=Path, default=ROOT / "dist")
    args = parser.parse_args()
    try:
        if args.version is not None:
            print(build_version(args.repository, args.version, args.out))
        else:
            print(build(args.repository, args.tag, args.out))
    except ValueError as error:
        parser.error(str(error))
