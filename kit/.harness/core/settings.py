"""Shared settings lookup for the runtime and installer."""
import tomllib


def primary(root):
    flat = root / ".dai.toml"
    nested = root / ".dai/config.toml"
    if flat.exists() and nested.exists():
        raise ValueError("Choose either .dai.toml or .dai/config.toml")
    return nested if nested.exists() else flat


def load(root):
    config = tomllib.loads(primary(root).read_text(encoding="utf-8"))
    extra = root / ".dai/verification.toml"
    if extra.exists():
        data = tomllib.loads(extra.read_text(encoding="utf-8"))
        for key in data:
            if key not in ("verification", "checks") or key in config:
                raise ValueError(f"Unexpected or duplicate section in {extra}: {key}")
        config.update(data)
    return config
