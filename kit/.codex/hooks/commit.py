"""Stable Codex entry point for DAI."""
import runpy
from pathlib import Path

runpy.run_path(str(Path(__file__).resolve().parents[2] / ".harness/run.py"), run_name="__main__")
