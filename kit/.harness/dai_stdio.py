"""Keep DAI text streams independent of the terminal and the Windows code page."""
import sys


def configure_utf8():
    # Isolated Python (-I) ignores PYTHONIOENCODING, including in subprocesses.
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace" if stream is sys.stderr else "strict")
