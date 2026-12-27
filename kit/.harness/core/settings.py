"""Shared settings lookup for the runtime and installer."""
import tomllib

VERIFICATION_KEYS = {"verification", "checks"}
DEFAULT_VERIFICATION = (
    b"# Add [verification] and [checks.NAME] here. No checks run by default.\n"
    b"# Review with git dai verify --list before granting trust.\n"
)


def primary(root):
    flat = root / ".dai.toml"
    nested = root / ".dai/config.toml"
    if flat.exists() and nested.exists():
        raise ValueError("Choose either .dai.toml or .dai/config.toml")
    return flat if flat.exists() else nested


def load(root):
    extra = root / ".dai/verification.toml"
    return parse(primary(root).read_bytes(), extra.read_bytes() if extra.exists() else b"")


def parse(main, verification):
    config = tomllib.loads(main.decode("utf-8"))
    if verification:
        data = tomllib.loads(verification.decode("utf-8"))
        for key in data:
            if key not in VERIFICATION_KEYS or key in config:
                raise ValueError(f"Unexpected or duplicate section in .dai/verification.toml: {key}")
        config.update(data)
    return config
