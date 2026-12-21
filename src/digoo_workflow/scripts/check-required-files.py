#!/usr/bin/env python3
"""Verify required project baseline files exist and scan for unfilled template placeholders.

Usage:
  python scripts/check-required-files.py [--strict] [--root <path>]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
try:
    import gate_common as gm  # noqa: E402
except ImportError:
    gm = None  # standalone fallback when copied without gate_common.py

from digoo_workflow import paths as _digoo_paths  # noqa: E402
ROOT = _digoo_paths.project_root()
_FALLBACK_LITE_OPTIONAL = ("rd-matrix.csv", "reference-research.md")


def _governance_profile(root: Path) -> str:
    if gm is not None:
        return gm.get_governance_profile(root)
    return "unified"


def _is_optional(rel: str) -> bool:
    if gm is not None:
        return gm.is_optional_artifact_path(rel)
    return any(opt in rel for opt in _FALLBACK_LITE_OPTIONAL)


def _ui_mode(root: Path) -> str:
    if gm is not None:
        return gm.get_project_ui_mode(root)[0]
    manifest = root / "docs" / "architecture" / "baseline-manifest.json"
    if manifest.is_file():
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("ui_mode"):
                return str(data["ui_mode"]).strip().lower()
        except Exception:
            pass
    return "design-first"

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
    ui_mode = _ui_mode(root)
    checked_consolidated: set[str] = set()
    for rel in REQUIRED_FILES:
        path = root / rel
        if rel.startswith("process/") and not path.is_file():
            try:
                path = _digoo_paths.toolkit_asset(rel)
            except (ValueError, FileNotFoundError):
                pass
        if not path.is_file() or path.stat().st_size == 0:
            if _is_optional(rel):
                continue
            if ui_mode == "no-ui" and rel == "docs/architecture/frontend-conventions.md":
                continue
            replacement = gm.consolidated_replacement(rel, root) if gm is not None else None
            if replacement:
                rep_path = root / replacement
                if replacement not in checked_consolidated and rep_path.is_file() and rep_path.stat().st_size > 0:
                    checked_consolidated.add(replacement)
                    try:
                        rep_content = rep_path.read_text(encoding="utf-8", errors="replace")
                    except OSError as exc:
                        print(f"ERROR READ: {replacement}: {exc}")
                        missing = True
                    else:
                        if has_placeholder(rep_content):
                            print(f"WARN PLACEHOLDER: {replacement}")
                            placeholders = True
                continue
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
