"""Integrity of managed text files across LF and CRLF checkouts."""
from hashlib import sha256


def digest(data: bytes) -> str:
    """Keep the installed.json format stable. Never normalize release archives."""
    return sha256(data.replace(b"\r\n", b"\n")).hexdigest()
