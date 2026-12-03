#!/usr/bin/env python3
"""Verify required project baseline files exist and scan for unfilled template placeholders.

Usage:
  python scripts/check-required-files.py [--strict] [--root <path>]
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

REQUIRED_FILES = [
    "docs/product/requirements-analysis.md",
    "docs/product/glossary.md",
    "docs/product/workflows.md",
    "docs/product/data-objects.csv",
    "docs/product/rd-matrix.csv",
    "docs/product/business-rules.md",
    "docs/product/acceptance-policy.md",
    "docs/product/open-questions.md",
    "docs/product/BASELINE-BRIEF.md",
    "docs/product/BASELINE-INDEX.md",
    "docs/product/reference-research.md",
    "docs/product/role-permission-matrix.csv",
    "docs/product/change-sizing.md",
    "docs/product/decisions.md",
    "docs/product/assumptions.md",
    "docs/product/lessons.md",
    "docs/product/id-conventions.md",
    "docs/architecture/system-context.md",
    "docs/architecture/technology-decisions.md",
    "docs/architecture/containers-and-deployment.md",
    "docs/architecture/data-flows.md",
    "docs/architecture/logical-erd.md",
    "docs/architecture/domain-boundaries.md",
    "docs/architecture/api-conventions.md",
    "docs/architecture/frontend-conventions.md",
    "docs/architecture/test-strategy.md",
    "docs/architecture/baseline-status.md",
    "docs/architecture/baseline-manifest.json",
    "docs/architecture/constraint-registry.json",
    "docs/project/baseline-audit-report.md",
    "process/TEMPLATE-POLICY.md",
    "process/OUTPUT-TEMPLATE-MATRIX.csv",
]

INLINE_CODE_RE = re.compile(r"`[^`]*`")
PLACEHOLDER_RE = re.compile(
    r"TODO(:|\b)|TBD|\[填充\]|^\s*(待补充|待填写)([\s（(：:]|$)",
    re.MULTILINE,
)


def has_placeholder(text: str) -> bool:
    stripped = INLINE_CODE_RE.sub("", text)
    return PLACEHOLDER_RE.search(stripped) is not None


def check_required_files(root: Path, *, strict: bool = False) -> int:
    missing = False
    placeholders = False
    for rel in REQUIRED_FILES:
        path = root / rel
        if not path.is_file() or path.stat().st_size == 0:
            print(f"ERROR MISSING: {rel}")
            missing = True
            continue
        if rel.startswith("process/"):
            continue
        try:
            content = path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            print(f"ERROR READ: {rel}: {exc}")
            missing = True
            continue
        if has_placeholder(content):
            print(f"WARN PLACEHOLDER: {rel}")
            placeholders = True
    if missing:
        print("Required baseline files missing/empty.", file=sys.stderr)
        return 1
    if strict and placeholders:
        print(
            "Strict mode failed: baseline templates still contain placeholders.",
            file=sys.stderr,
        )
        return 1
    print("Required baseline file presence check passed.")
    if placeholders:
        print(
            "Warning: placeholders remain. Use --strict to enforce a fully populated baseline."
        )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="check-required-files.py",
        description="Check required baseline files and scan for unfilled placeholders.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="fail if any non-process baseline artifact contains template placeholders",
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=None,
        help="project root directory (default: repository root)",
    )
    args = parser.parse_args(argv)
    base = args.root.resolve() if args.root is not None else ROOT
    return check_required_files(base, strict=args.strict)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
