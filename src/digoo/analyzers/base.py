"""Pluggable CodeAnalyzer protocol, backend discovery, and shared source scanning."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Protocol

from digoo.domain import Diagnostic, RunContext

EXCLUDED_DIRS = frozenset(
    {
        ".git",
        ".digoo",
        "changes",
        "docs",
        "node_modules",
        "dist",
        "build",
        "target",
        ".venv",
        "venv",
        "__pycache__",
        ".pytest_cache",
        "test",
        "tests",
        "__tests__",
    }
)
EXCLUDED_FILE_RE = re.compile(
    r"(?:\.spec\.|\.test\.|(?:Test|Spec|Stub|Mock|Fake|Fixture|Seed|InMemory)\.(?:java|kt|ts|tsx|js|jsx|py|go)$)",
    re.I,
)


class CodeAnalyzer(Protocol):
    """Protocol implemented by both zero-dep stdlib and optional AST analyzers."""

    name: str
    backend: str

    def analyze(self, ctx: RunContext) -> list[Diagnostic]: ...


def detect_ast_backend() -> str:
    """Return 'tree-sitter' when optional AST backend + JS/TS grammar are installed, else 'stdlib'."""
    from digoo.analyzers.ast_backend import ast_capabilities

    return str(ast_capabilities()["active_backend"])


def iter_source_files(root: Path, extensions: frozenset[str], *, src_roots: list[str] | None = None) -> list[Path]:
    """Deterministically enumerate non-test production source files under `root`."""
    base = Path(root).resolve()
    search_roots = [base / r for r in src_roots if (base / r).exists()] if src_roots else [base]
    found: list[Path] = []
    seen: set[Path] = set()
    for sr in search_roots:
        for path in sorted(sr.rglob("*"), key=lambda p: p.as_posix()):
            if not path.is_file() or path in seen:
                continue
            if path.suffix.lower() not in extensions:
                continue
            rel_parts = path.relative_to(base).parts
            if any(part in EXCLUDED_DIRS for part in rel_parts[:-1]):
                continue
            if EXCLUDED_FILE_RE.search(path.name):
                continue
            seen.add(path)
            found.append(path)
    return found


def strip_c_like_comments(text: str) -> str:
    """Strip // and /* */ comments while preserving string literals and line numbers."""
    pattern = re.compile(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|(//[^\n]*|/\*[\s\S]*?\*/)')
    return pattern.sub(lambda m: "\n" * m.group(1).count("\n") if m.group(1) else m.group(0), text)


def strip_py_comments(text: str) -> str:
    pattern = re.compile(r'"""[\s\S]*?"""|\'\'\'[\s\S]*?\'\'\'|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|(#[^\n]*)')
    return pattern.sub(lambda m: "" if m.group(1) else m.group(0), text)


def to_snake(name: str) -> str:
    s1 = re.sub(r"(.)([A-Z][a-z]+)", r"\1_\2", name)
    return re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", s1).lower()


def to_camel(name: str) -> str:
    parts = [p for p in name.split("_") if p]
    if not parts:
        return name
    return parts[0] + "".join(p[:1].upper() + p[1:] for p in parts[1:])
