"""Build a deterministic release from the distribution files only."""
import argparse
import hashlib
from pathlib import Path
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "kit/.harness"))
from github_release import release_number, repository


def build(repo, tag, destination):
    version = (ROOT / "VERSION").read_text(encoding="ascii").strip()
    release_number(version)
    if tag != f"v{version}":
        raise ValueError(f"Tag {tag} does not match VERSION {version}")
    files = {"REPOSITORY": (repository(repo) + "\n").encode()}
    for path in [ROOT / "install.py", ROOT / "README.md", ROOT / "VERSION", *(ROOT / "kit").rglob("*")]:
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
    print(package)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--repository", required=True)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--out", type=Path, default=ROOT / "dist")
    args = parser.parse_args()
    try:
        build(args.repository, args.tag, args.out)
    except ValueError as error:
        parser.error(str(error))
