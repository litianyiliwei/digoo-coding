#!/usr/bin/env python3
"""Verify backend response builders do not hardcode placeholder literals for OpenAPI fields.

Mirrors ``scripts/check-ui-wiring.py`` on the backend side: scans real backend
Service/Controller/Assembler source files (excluding tests, stubs, and seeders)
and flags Map/DTO response builders that assign hardcoded string literals (such
as ``view.put("memo", "")`` or ``view.put("type", "PROJECT")``) to business
fields declared in ``api/openapi.yaml``.

Usage:
    python scripts/check-backend-wiring.py --change <change-id>
    python scripts/check-backend-wiring.py --change <change-id> --src-root platform/agriculture-server
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHANGE_ID_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")

BACKEND_EXTENSIONS = {".java", ".kt", ".ts", ".py", ".go"}
EXCLUDED_DIR_PARTS = {
    "test", "tests", "__tests__", "target", "build", "dist", "node_modules", ".git",
}
EXCLUDED_FILE_PATTERNS = re.compile(
    r"(?:Test|Spec|Stub|Mock|Fake|Seed|Bootstrap|Demo|Fixture|InMemory|Audit)",
    re.I,
)

# Envelope / action-result / boolean-like keys that legitimately take constants
SAFE_CONSTANT_KEYS = {
    "code", "msg", "message", "ok", "success", "deleted", "sent", "granted",
    "revoked", "result", "action", "module", "logType", "eventType",
    "total", "page", "size", "count", "boundCount", "hasChildren",
    "tokenType", "grantType", "scope",
}

# Java/Kotlin/TS map.put("field", "literal") or map.put("field", "")
MAP_PUT_LITERAL_RE = re.compile(
    r"""\b(?:view|map|resp|result|dto|item|node|data|row)\s*\.\s*put\s*\(\s*"([A-Za-z_][A-Za-z0-9_]*)"\s*,\s*"([^"]*)"\s*\)"""
)

# Line & block comment stripper (preserves line count)
COMMENT_RE = re.compile(r"//[^\n]*|/\*[\s\S]*?\*/")


def strip_comments(text: str) -> str:
    def _repl(m: re.Match) -> str:
        return "\n" * m.group(0).count("\n")
    return COMMENT_RE.sub(_repl, text)


def load_openapi_response_fields(openapi_path: Path) -> tuple[bool, set[str]]:
    """Return (api_scope_none, all_response_leaf_fields)."""
    if not openapi_path.is_file():
        return True, set()
    raw = openapi_path.read_text(encoding="utf-8", errors="ignore")
    if re.search(r"^\s*x-api-scope\s*:\s*none\b", raw, re.M | re.I):
        return True, set()

    helper_path = Path(__file__).resolve().with_name("check-openapi-schema.py")
    if not helper_path.is_file():
        return False, set()
    spec = importlib.util.spec_from_file_location("_check_openapi_schema", helper_path)
    if spec is None or spec.loader is None:
        return False, set()
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    by_op = module.extract_operation_response_fields(openapi_path)
    leaf_fields: set[str] = set()
    for _op_id, (_paths, leaves) in by_op.items():
        leaf_fields.update(leaves)
    return False, leaf_fields


def resolve_backend_roots(root: Path, cli_roots: list[str]) -> list[str]:
    if cli_roots:
        return cli_roots
    found: list[str] = []
    gates_path = root / "docs" / "architecture" / "quality-gates.json"
    if gates_path.is_file():
        try:
            gates = json.loads(gates_path.read_text(encoding="utf-8"))
            stacks = gates.get("stacks", {})
            if isinstance(stacks, dict):
                for stack_name, stack_cfg in stacks.items():
                    if not isinstance(stack_cfg, dict):
                        continue
                    if any(k in stack_name.lower() for k in ("backend", "server", "api", "java")):
                        sroot = str(stack_cfg.get("root") or stack_cfg.get("cwd") or "").strip()
                        if sroot and (root / sroot).is_dir():
                            found.append(sroot)
        except (OSError, ValueError):
            pass
    if found:
        return sorted(set(found))
    # Fallback: common backend directories
    for candidate in ("backend/src", "server/src", "platform"):
        p = root / candidate
        if p.is_dir():
            if candidate == "platform":
                for sub in sorted(p.iterdir()):
                    if sub.is_dir() and any(k in sub.name.lower() for k in ("server", "backend", "api")):
                        found.append(sub.relative_to(root).as_posix())
            else:
                found.append(candidate)
    return found


def discover_backend_files(root: Path, src_roots: list[str]) -> dict[str, str]:
    files: dict[str, str] = {}
    root_resolved = root.resolve()
    for sr in src_roots:
        base = (root / sr).resolve()
        if not base.is_dir() or not base.is_relative_to(root_resolved):
            continue
        for p in sorted(base.rglob("*")):
            if not p.is_file() or p.suffix.lower() not in BACKEND_EXTENSIONS:
                continue
            rel = p.relative_to(root_resolved).as_posix()
            parts = set(p.relative_to(base).parts[:-1])
            if parts & EXCLUDED_DIR_PARTS:
                continue
            if EXCLUDED_FILE_PATTERNS.search(p.stem):
                continue
            try:
                files[rel] = p.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
    return files


def find_hardcoded_response_fields(
    files: dict[str, str],
    openapi_leaf_fields: set[str],
) -> list[dict]:
    findings: list[dict] = []
    checkable = openapi_leaf_fields - SAFE_CONSTANT_KEYS
    if not checkable:
        return findings

    for rel, raw_text in sorted(files.items()):
        stripped = strip_comments(raw_text)
        for m in MAP_PUT_LITERAL_RE.finditer(stripped):
            field_name = m.group(1)
            literal_val = m.group(2)
            if field_name not in checkable:
                continue
            line_no = stripped.count("\n", 0, m.start()) + 1
            findings.append({
                "kind": "hardcoded_response_field",
                "file": rel,
                "line": line_no,
                "field": field_name,
                "literal": literal_val,
                "message": (
                    f"{rel}:{line_no}: response builder hardcodes literal {literal_val!r} "
                    f"for OpenAPI response field {field_name!r} instead of reading persisted domain data"
                ),
            })
    return findings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--change", required=True, help="OpenSpec Change id (kebab-case slug)")
    parser.add_argument("--root", default=str(ROOT), help="Repository root")
    parser.add_argument("--src-root", action="append", default=[], dest="src_roots",
                        help="Backend source root (repeatable)")
    parser.add_argument("--out", default=None, help="Output JSON report path")
    args = parser.parse_args(argv)

    if not CHANGE_ID_RE.match(args.change):
        print(f"ERROR: invalid change id: {args.change!r}", file=sys.stderr)
        return 2

    root = Path(args.root).resolve()
    change_dir = root / "openspec" / "changes" / args.change
    openapi_path = change_dir / "api" / "openapi.yaml"
    out_path = (
        Path(args.out)
        if args.out
        else change_dir / "design" / "evidence" / "backend-wiring-check.json"
    )

    api_scope_none, leaf_fields = load_openapi_response_fields(openapi_path)
    if api_scope_none or not leaf_fields:
        report = {
            "schema_version": "1.0",
            "change_id": args.change,
            "tool": "scripts/check-backend-wiring.py",
            "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "verdict": "N/A",
            "scanned_files": 0,
            "findings": [],
        }
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print("Backend wiring check N/A (no OpenAPI response fields).")
        return 0

    src_roots = resolve_backend_roots(root, args.src_roots)
    files = discover_backend_files(root, src_roots)
    findings = find_hardcoded_response_fields(files, leaf_fields)
    verdict = "PASS" if not findings else "FAIL"

    report = {
        "schema_version": "1.0",
        "change_id": args.change,
        "tool": "scripts/check-backend-wiring.py",
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source_roots": src_roots,
        "scanned_files": len(files),
        "summary": {
            "hardcoded_response_fields": len(findings),
        },
        "findings": findings,
        "verdict": verdict,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    for item in findings:
        print("ANTI-PATTERN:", item["message"])
    if verdict == "FAIL":
        print(f"Backend wiring check FAILED: {len(findings)} finding(s) across {len(files)} file(s).")
        return 1
    print(f"Backend wiring check PASSED: 0 hardcoded response fields across {len(files)} file(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
