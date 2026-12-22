#!/usr/bin/env python3
"""Enforce v3 toolkit/project layout ownership.

Toolkit mode: the repository contains v3 toolkit package/plugin content only
(no project outputs, no state, no OpenSpec artifacts, no retired prompts/).
Project mode: the repository is a clean v3 business project initialized with
`digoo init` (contains workflow-state.json and project-owned paths, with NO
legacy v2 vendored toolkit files and NO managed-block requirements).
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from digoo_workflow import paths as _digoo_paths  # noqa: E402

ROOT = _digoo_paths.project_root()

TOOLKIT_ROOT_ENTRIES = {
    "pyproject.toml",
    "src",
    "tests",
    "plugins",
    ".claude-plugin",
    ".codex-plugin",
    "process",
    ".github",
    ".gitignore",
    ".gitattributes",
    "README.md",
    "README-zh.md",
    "LICENSE",
    "AGENTS.md",
    "AGENTS-zh.md",
    "VERSION",
    ".superpowers",
    "_trash",
    ".git",
}

TOOLKIT_FORBIDDEN_ENTRIES = (
    "docs",
    "openspec",
    "workflow",
    "design",
    "workflow-state.json",
    "toolkit-lock.json",
    "prompts",
)

LEGACY_VENDORED_MARKERS = (
    "toolkit-lock.json",
    "scripts/workflow.py",
    ".claude/skills/workflow-orchestrator",
    "process/WORKFLOW-STAGES.json",
)

PROJECT_ROOT_BUILTINS = {
    "README.md",
    "README-zh.md",
    "LICENSE",
    ".gitattributes",
    ".gitignore",
    "AGENTS.md",
    "AGENTS-zh.md",
    "project-extensions.json",
    "workflow-state.json",
    ".toolkit-upgrade.lock",
    ".env.example",
    "Makefile",
    "Dockerfile",
    "docker-compose.yml",
    "compose.yml",
    "compose.yaml",
    "package.json",
    "package-lock.json",
    "pnpm-lock.yaml",
    "yarn.lock",
    "pyproject.toml",
    "requirements.txt",
    "Pipfile",
    "Pipfile.lock",
    "poetry.lock",
    "go.mod",
    "go.sum",
    "Cargo.toml",
    "Cargo.lock",
    "Gemfile",
    "Gemfile.lock",
    ".github",
    "docs",
    "openspec",
    "workflow",
    "design",
    "src",
    "tests",
    ".superpowers",
    "_trash",
    ".git",
}
PROJECT_DOCS_CHILDREN = {"product", "architecture", "adr", "project"}
PROJECT_OPENSPEC_CHILDREN = {"config.yaml", "changes", "specs"}


def load_json(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def git_tracked_paths() -> set[str] | None:
    """Tracked paths relative to ROOT, or None outside a readable Git work tree."""
    try:
        result = subprocess.run(
            ["git", "-C", str(ROOT), "ls-files", "-z"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    except OSError:
        return None
    if result.returncode != 0:
        return None
    return {path for path in result.stdout.split("\0") if path}


def git_ignored(relpath: str) -> bool:
    try:
        result = subprocess.run(
            ["git", "-C", str(ROOT), "check-ignore", "-q", "--", relpath],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    except OSError:
        return False
    return result.returncode == 0


def in_repository(relpath: str, tracked: set[str] | None) -> bool:
    """Whether a layout entry belongs to the repository.

    Untracked paths that Git ignores (node_modules, .venv, dist) are local
    artifacts, not repository content. Outside Git, keep scanning everything.
    """
    if tracked is None:
        return True
    prefix = relpath.rstrip("/") + "/"
    if relpath in tracked or any(path.startswith(prefix) for path in tracked):
        return True
    return not git_ignored(relpath)


def declared_docs_children(paths: set[str]) -> set[str]:
    children = set()
    for declared in paths:
        parts = [part for part in declared.replace("\\", "/").split("/") if part]
        if len(parts) >= 2 and parts[0] == "docs":
            children.add(parts[1])
    return children


def extensions() -> dict:
    data = load_json(ROOT / "project-extensions.json") or {}
    return {"root": set(data.get("root") or []), "paths": set(data.get("paths") or [])}


def detect_mode(root: Path) -> str:
    """Detect toolkit vs project mode for --mode auto."""
    if (root / "src" / "digoo_workflow").is_dir():
        return "toolkit"
    pyproject = root / "pyproject.toml"
    if pyproject.is_file():
        try:
            text = pyproject.read_text(encoding="utf-8", errors="replace")
            if "digoo-workflow" in text:
                return "toolkit"
        except OSError:
            pass
    return "project"


def check_toolkit_mode() -> list[str]:
    errors: list[str] = []
    tracked = git_tracked_paths()
    for forbidden in TOOLKIT_FORBIDDEN_ENTRIES:
        if (ROOT / forbidden).exists():
            errors.append(f"project-only or retired path present in toolkit repository: {forbidden}")
    forbidden_set = set(TOOLKIT_FORBIDDEN_ENTRIES)
    for entry in sorted(ROOT.iterdir()):
        if entry.name in forbidden_set:
            continue
        if not in_repository(entry.name, tracked):
            continue
        if entry.name not in TOOLKIT_ROOT_ENTRIES:
            errors.append(f"root entry not allowed in toolkit mode: {entry.name}")
    return errors


def check_project_mode() -> list[str]:
    errors: list[str] = []
    from digoo_workflow import state_store

    try:
        layout = state_store.detect_layout(ROOT)
    except state_store.StateConflictError as exc:
        errors.append(str(exc))
    else:
        if layout == "missing":
            errors.append(
                "missing workflow-state.json or workflow/state/project.json "
                "(initialize project with: digoo init)"
            )

    flagged_legacy_roots: set[str] = set()
    for marker in LEGACY_VENDORED_MARKERS:
        if (ROOT / marker).exists():
            errors.append(
                f"legacy v2 vendored artifact detected: {marker} (Run: digoo migrate-from-vendor)"
            )
            flagged_legacy_roots.add(marker.split("/", 1)[0])

    ext = extensions()
    tracked = git_tracked_paths()
    for entry in sorted(ROOT.iterdir()):
        name = entry.name
        if not in_repository(name, tracked):
            continue
        if name in PROJECT_ROOT_BUILTINS or name in ext["root"] or name in flagged_legacy_roots:
            continue
        errors.append(
            f"root entry is not built-in project-root or declared: {name} "
            f'(declare it in project-extensions.json: {{"root": ["{name}"]}})'
        )

    docs = ROOT / "docs"
    if docs.is_dir():
        allowed_docs = PROJECT_DOCS_CHILDREN | declared_docs_children(ext["paths"])
        for child in sorted(docs.iterdir()):
            relpath = f"docs/{child.name}"
            if not in_repository(relpath, tracked):
                continue
            if child.name not in allowed_docs:
                errors.append(
                    f"docs child not allowed in project mode: {relpath} "
                    f'(declare it in project-extensions.json: {{"paths": ["{relpath}"]}})'
                )

    openspec = ROOT / "openspec"
    if openspec.is_dir():
        for child in sorted(openspec.iterdir()):
            if child.name not in PROJECT_OPENSPEC_CHILDREN:
                errors.append(f"openspec child not allowed in project mode: openspec/{child.name}")

    return errors


def main(argv: list[str]) -> int:
    global ROOT
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["toolkit", "project", "auto"], default="auto")
    parser.add_argument(
        "--root",
        type=Path,
        default=None,
        help="Repository root directory (default: digoo project_root())",
    )
    args = parser.parse_args(argv)
    prev_root = ROOT
    ROOT = args.root.resolve() if args.root is not None else _digoo_paths.project_root()
    try:
        mode = detect_mode(ROOT) if args.mode == "auto" else args.mode
        errors = check_project_mode() if mode == "project" else check_toolkit_mode()
        if errors:
            print("LAYOUT_FAILED")
            for error in errors:
                print(" - " + error)
            return 1
        print(f"LAYOUT_OK ({mode})")
        return 0
    finally:
        ROOT = prev_root


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
