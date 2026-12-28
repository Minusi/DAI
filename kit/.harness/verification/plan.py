"""Validate the entire graph before selecting any commands."""
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import PureWindowsPath
import re


@dataclass
class Check:
    command: str
    args: list = field(default_factory=list)
    include: list = field(default_factory=lambda: ["**"])
    exclude: list = field(default_factory=list)
    depends_on: list = field(default_factory=list)
    working_directory: str = "."
    timeout: int = 300
    required: bool = True
    enabled: bool = True
    changes: bool = False
    snapshot: str = "full"
    additional_files: list = field(default_factory=list)

    def __post_init__(self):
        if not isinstance(self.command, str) or not self.command.strip():
            raise ValueError("Expected non-empty command")
        for values in (self.args, self.include, self.exclude, self.depends_on, self.additional_files):
            if not isinstance(values, list) or any(not isinstance(v, str) or "\0" in v for v in values):
                raise ValueError("Expected arrays of strings in check")
        if not self.include or any(not p or "\\" in p or p.startswith("/") or ".." in p.split("/")
                                   for p in self.include + self.exclude + self.additional_files):
            raise ValueError("Use non-empty root-relative globs with forward slashes")
        if self.snapshot not in ("full", "changed"):
            raise ValueError("Expected snapshot = full or changed")
        if self.additional_files and self.snapshot != "changed":
            raise ValueError("additional_files requires snapshot = changed")
        if any(PureWindowsPath(p).anchor for p in self.additional_files):
            raise ValueError("Use root-relative additional_files")
        if not isinstance(self.working_directory, str) or not self.working_directory:
            raise ValueError("Expected working_directory")
        path = PureWindowsPath(self.working_directory)
        if path.anchor or ".." in path.parts:
            raise ValueError("working_directory must be inside the project")
        if type(self.timeout) is not int or self.timeout < 1:
            raise ValueError("Expected positive timeout in seconds")
        if not all(type(v) is bool for v in (self.enabled, self.required, self.changes)):
            raise ValueError("Expected boolean enabled, required and changes")

    def matches(self, files):
        return any(any(match(path, p) for p in self.include)
                   and not any(match(path, p) for p in self.exclude) for path in files)


def match(path, pattern):
    parts, glob = path.split("/"), pattern.split("/")

    @lru_cache(None)
    def visit(i, j):
        if j == len(glob):
            return i == len(parts)
        if glob[j] == "**":
            return visit(i, j + 1) or (i < len(parts) and visit(i + 1, j))
        return i < len(parts) and fnmatchcase(parts[i], glob[j]) and visit(i + 1, j + 1)

    return visit(0, 0)


class Plan:
    def __init__(self, config):
        options, checks = config.get("verification", {}), config.get("checks", {})
        if not isinstance(options, dict) or not isinstance(checks, dict):
            raise ValueError("Expected verification and checks tables")
        unknown = options.keys() - {"enabled", "scope", "max_retries", "fail_fast"}
        if unknown:
            raise ValueError(f"Unknown verification options: {sorted(unknown)}")
        self.enabled = options.get("enabled", bool(checks))
        self.scope = options.get("scope", "dai")
        self.max_retries = options.get("max_retries", 3)
        self.fail_fast = options.get("fail_fast", True)
        if self.scope not in ("dai", "all"):
            raise ValueError("Expected verification.scope dai or all")
        if type(self.enabled) is not bool or type(self.fail_fast) is not bool:
            raise ValueError("Expected boolean enabled and fail_fast")
        if type(self.max_retries) is not int or self.max_retries < 0:
            raise ValueError("Expected nonnegative max_retries")
        self.checks = {}
        for name, spec in checks.items():
            if not re.fullmatch(r"[\w][\w.-]*", name):
                raise ValueError(f"Invalid check name: {name}")
            try:
                self.checks[name] = Check(**spec)
            except (TypeError, ValueError) as error:
                raise ValueError(f"checks.{name}: {error}") from error
        if self.enabled and not checks:
            raise ValueError("No checks configured for enabled verification")
        self.order = self.expand(checks)
        data = json.dumps([options, checks], separators=(",", ":"))
        self.digest = sha256(data.encode()).hexdigest()

    def expand(self, roots):
        order, active = {}, set()

        def visit(name):
            if name in active:
                raise ValueError(f"Dependency cycle at {name}")
            if name not in self.checks:
                raise ValueError(f"Unknown check: {name}")
            if name not in order:
                active.add(name)
                for dependency in self.checks[name].depends_on:
                    visit(dependency)
                active.remove(name)
                order[name] = self.checks[name]

        for root in roots:
            visit(root)
        return order

    def select(self, paths, *, all_checks=False, name=None):
        if not self.enabled:
            return {}
        if name:
            if name in self.checks and not self.checks[name].enabled:
                raise ValueError(f"Disabled check: {name}")
            return self.expand([name])
        return self.expand(key for key, check in self.checks.items()
                           if check.enabled and (all_checks or check.matches(paths)))
