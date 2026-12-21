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

from digoo_workflow import paths as _digoo_paths  # noqa: E402
ROOT = _digoo_paths.project_root()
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

# Line & block comment strippers (preserve string literals and line count)
CLIK_COMMENT_OR_STRING_RE = re.compile(
    r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|(//[^\n]*|/\*[\s\S]*?\*/)'
)
PY_COMMENT_OR_STRING_RE = re.compile(
    r'"""[\s\S]*?"""|\'\'\'[\s\S]*?\'\'\'|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|(#[^\n]*)'
)

# Java/Kotlin/TS map.put("field", "literal") on response/view/dto/map variables
MAP_PUT_LITERAL_RE = re.compile(
    r"""\b(?:(?:view|map|resp|response|result|dto|vo|item|node|data|row|record|entry|payload|body|out)|[A-Za-z_][A-Za-z0-9_]*(?:View|Map|Resp|Response|Result|Dto|DTO|Vo|VO|Item|Node|Data|Row|Record|Entry|Payload|Body|Out))\s*\.\s*put\s*\(\s*"([A-Za-z_][A-Za-z0-9_]*)"\s*,\s*"([^"]*)"\s*\)"""
)

# Java Map.entry("field", "literal")
MAP_ENTRY_LITERAL_RE = re.compile(
    r"""\bMap\s*\.\s*entry\s*\(\s*"([A-Za-z_][A-Za-z0-9_]*)"\s*,\s*"([^"]*)"\s*\)"""
)

# Java Map.of("k1", "v1", ...) with non-nested arguments
MAP_OF_CALL_RE = re.compile(r"\bMap\s*\.\s*of\s*\(([^()]*)\)")
QUOTED_STR_RE = re.compile(r'^"((?:\\.|[^"\\])*)"$')

# Java/Kotlin DTO/VO/View/Response setters: resp.setMemo(""), groupView.setType("PROJECT")
DTO_SETTER_LITERAL_RE = re.compile(
    r"""\b(?:(?:view|resp|response|dto|vo|item|node|row|record|payload)|[A-Za-z_][A-Za-z0-9_]*(?:View|Resp|Response|Dto|DTO|Vo|VO|Item|Node|Row|Record|Payload))\s*\.\s*set([A-Z][A-Za-z0-9_]*)\s*\(\s*"([^"]*)"\s*\)"""
)

# Python/Go/JS/TS dict/map subscript assignment: view["memo"] = "", resp['type'] = 'PROJECT'
SUBSCRIPT_LITERAL_RE = re.compile(
    r"""\b(?:(?:view|resp|response|result|dto|vo|item|node|data|row|record|payload|out)|[A-Za-z_][A-Za-z0-9_]*(?:View|Resp|Response|Result|Dto|DTO|Vo|VO|Item|Node|Data|Row|Record|Payload|Out))\s*\[\s*["']([A-Za-z_][A-Za-z0-9_]*)["']\s*\]\s*=\s*["']([^"']*)["']"""
)

# Java/Kotlin DTO/VO/View/Response builder chain: GroupView.builder().type("PROJECT").memo("").build()
DTO_BUILDER_CHAIN_RE = re.compile(
    r"\b[A-Za-z_][A-Za-z0-9_]*(?:View|Resp|Response|Dto|DTO|Vo|VO)\s*\.\s*builder\s*\(\s*\)(.*?)(?:\.\s*build\s*\(\s*\)|;)",
    re.S,
)
BUILDER_FIELD_LITERAL_RE = re.compile(
    r"""\.\s*([a-z][A-Za-z0-9_]*)\s*\(\s*"([^"]*)"\s*\)"""
)

# Untyped Map<String, Object/Any/?> response builder methods in Java/Kotlin
UNTYPED_MAP_METHOD_RE = re.compile(
    r"(?:public|protected|private)\s+(?:static\s+)?(?:(?:List|Set|Collection|ResponseEntity|CommonResult|PageResult|ApiResponse|Result|R)\s*<\s*)*"
    r"(?:Map|LinkedHashMap|HashMap)\s*<\s*String\s*,\s*(?:Object|Any|\?)\s*>(?:\s*>)*\s+"
    r"([A-Za-z_][A-Za-z0-9_]*)\s*\([^)]*\)\s*\{"
)
ANY_MAP_PUT_KEY_RE = re.compile(r"""\.\s*put\s*\(\s*"([A-Za-z_][A-Za-z0-9_]*)"\s*,""")

# Direct DB entity (DO/PO/Entity) exposure in Spring/JAX-RS controller request/response contracts
REQUEST_BODY_ENTITY_RE = re.compile(
    r"@RequestBody\b(?:\s*@\w+(?:\([^)]*\))?)*\s+(?:final\s+)?(?:(?:List|Set|Collection)\s*<\s*)?([A-Z][A-Za-z0-9_]*(?:DO|PO|Entity))\b"
)
MAPPING_RETURN_ENTITY_RE = re.compile(
    r"@(?:Get|Post|Put|Patch|Delete|Request)Mapping\b(?:\([^)]*\))?(?:\s*@\w+(?:\([^)]*\))?)*\s+"
    r"(?:public|protected)\s+(?:(?:List|Set|Collection|ResponseEntity|CommonResult|PageResult|ApiResponse|Result|R)\s*<\s*)*"
    r"([A-Z][A-Za-z0-9_]*(?:DO|PO|Entity))\b"
)

REMEDIATION_GUIDANCE = (
    "Bind every OpenAPI response field to persisted domain/entity/query-projection data "
    "(add a DB column + migration + mapper field if the attribute is not persisted yet), "
    "or narrow api/openapi.yaml if the field is out of scope; never hardcode placeholder literals."
)
UNTYPED_MAP_REMEDIATION = (
    "Replace untyped Map<String, Object> business response builders with a dedicated typed Response DTO/VO "
    "(or Java record) matching api/openapi.yaml, mapped from persisted domain objects."
)
ENTITY_EXPOSURE_REMEDIATION = (
    "Use dedicated typed Request/Response DTO/VO classes matching api/openapi.yaml instead of exposing "
    "DB entity classes (*DO/*PO/*Entity) directly in controller request/response signatures."
)


def strip_comments(text: str, suffix: str = ".java") -> str:
    pattern = PY_COMMENT_OR_STRING_RE if suffix.lower() == ".py" else CLIK_COMMENT_OR_STRING_RE

    def _repl(m: re.Match) -> str:
        comment = m.group(1)
        if comment is None:
            return m.group(0)
        return "\n" * comment.count("\n")

    return pattern.sub(_repl, text)


def _split_top_level_args(arg_str: str) -> list[str]:
    args: list[str] = []
    cur: list[str] = []
    in_quote: str | None = None
    escape = False
    for ch in arg_str:
        if escape:
            cur.append(ch)
            escape = False
            continue
        if in_quote:
            cur.append(ch)
            if ch == "\\":
                escape = True
            elif ch == in_quote:
                in_quote = None
            continue
        if ch in ('"', "'"):
            in_quote = ch
            cur.append(ch)
        elif ch == ",":
            args.append("".join(cur).strip())
            cur = []
        else:
            cur.append(ch)
    tail = "".join(cur).strip()
    if tail:
        args.append(tail)
    return args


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


def _is_backend_stack_entry(stack_name: str, stack_cfg: dict) -> bool:
    platform = str(stack_cfg.get("platform") or "").strip().lower()
    if platform in ("backend", "server", "api"):
        return True
    if platform in ("web", "app", "h5", "mini-program", "frontend", "mobile", "client"):
        return False
    lang = str(stack_cfg.get("language") or "").strip().lower()
    if any(k in stack_name.lower() for k in ("backend", "server", "api", "java", "kotlin", "go", "python")):
        return True
    return lang in ("java", "kotlin", "go", "python")


def resolve_backend_roots(root: Path, cli_roots: list[str]) -> list[str]:
    if cli_roots:
        return cli_roots
    found: list[str] = []
    gates_path = root / "docs" / "architecture" / "quality-gates.json"
    if gates_path.is_file():
        try:
            gates = json.loads(gates_path.read_text(encoding="utf-8"))
            stacks = gates.get("stacks")
            if isinstance(stacks, list):
                for stack_cfg in stacks:
                    if not isinstance(stack_cfg, dict):
                        continue
                    stack_name = str(stack_cfg.get("id") or stack_cfg.get("name") or "")
                    if _is_backend_stack_entry(stack_name, stack_cfg):
                        sroot = str(stack_cfg.get("root") or stack_cfg.get("cwd") or "").strip()
                        if sroot and (root / sroot).is_dir():
                            found.append(sroot)
            elif isinstance(stacks, dict):
                for stack_name, stack_cfg in stacks.items():
                    if not isinstance(stack_cfg, dict):
                        continue
                    if _is_backend_stack_entry(stack_name, stack_cfg):
                        sroot = str(stack_cfg.get("root") or stack_cfg.get("cwd") or "").strip()
                        if sroot and (root / sroot).is_dir():
                            found.append(sroot)
        except (OSError, ValueError):
            pass
    if found:
        return sorted(set(found))
    # Fallback: common backend directories
    for primary, secondary in (("backend/src", "backend"), ("server/src", "server")):
        if (root / primary).is_dir():
            found.append(primary)
        elif (root / secondary).is_dir():
            found.append(secondary)
    platform_dir = root / "platform"
    if platform_dir.is_dir():
        for sub in sorted(platform_dir.iterdir()):
            if sub.is_dir() and any(k in sub.name.lower() for k in ("server", "backend", "api")):
                found.append(sub.relative_to(root).as_posix())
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


WIRING_CONSTANT_WAIVER_RE = re.compile(
    r"(?://|#|/\*)\s*@wiring-constant\s*:\s*([^\r\n*]+)",
    re.I,
)
WIRING_WAIVER_PLACEHOLDERS = {"", "-", "—", "todo", "tbd", "pending", "n/a"}


def _waived_constant_lines(raw_text: str) -> set[int]:
    """Collect 1-based line numbers explicitly waived via `@wiring-constant: <reason>`."""
    waived: set[int] = set()
    for idx, line in enumerate(raw_text.splitlines(), 1):
        m = WIRING_CONSTANT_WAIVER_RE.search(line)
        if not m:
            continue
        reason = m.group(1).strip()
        if reason.casefold() in WIRING_WAIVER_PLACEHOLDERS:
            continue
        waived.add(idx)
        # If the waiver is on a standalone comment line, also waive the immediately following code line.
        prefix = line[: m.start()].strip()
        if not prefix:
            waived.add(idx + 1)
    return waived


def find_hardcoded_response_fields(
    files: dict[str, str],
    openapi_leaf_fields: set[str],
) -> list[dict]:
    findings: list[dict] = []
    seen: set[tuple[str, int, str]] = set()
    checkable = openapi_leaf_fields - SAFE_CONSTANT_KEYS
    if not checkable:
        return findings

    def _record(
        rel: str,
        line_no: int,
        field_name: str,
        literal_val: str,
        pattern_kind: str,
        waived_lines: set[int],
    ) -> None:
        if field_name not in checkable or line_no in waived_lines:
            return
        key = (rel, line_no, field_name)
        if key in seen:
            return
        seen.add(key)
        findings.append({
            "kind": "hardcoded_response_field",
            "pattern": pattern_kind,
            "file": rel,
            "line": line_no,
            "field": field_name,
            "literal": literal_val,
            "remediation": REMEDIATION_GUIDANCE,
            "message": (
                f"{rel}:{line_no}: response builder ({pattern_kind}) hardcodes literal {literal_val!r} "
                f"for OpenAPI response field {field_name!r} instead of reading persisted domain data "
                "(for legitimate domain defaults, annotate with `// @wiring-constant: <reason>`)"
            ),
        })

    for rel, raw_text in sorted(files.items()):
        suffix = Path(rel).suffix.lower()
        waived_lines = _waived_constant_lines(raw_text)
        stripped = strip_comments(raw_text, suffix)

        for m in MAP_PUT_LITERAL_RE.finditer(stripped):
            line_no = stripped.count("\n", 0, m.start()) + 1
            _record(rel, line_no, m.group(1), m.group(2), "map_put", waived_lines)

        for m in MAP_ENTRY_LITERAL_RE.finditer(stripped):
            line_no = stripped.count("\n", 0, m.start()) + 1
            _record(rel, line_no, m.group(1), m.group(2), "map_entry", waived_lines)

        for m in MAP_OF_CALL_RE.finditer(stripped):
            args_list = _split_top_level_args(m.group(1))
            if len(args_list) >= 2 and len(args_list) % 2 == 0:
                line_no = stripped.count("\n", 0, m.start()) + 1
                for idx in range(0, len(args_list), 2):
                    km = QUOTED_STR_RE.match(args_list[idx])
                    vm = QUOTED_STR_RE.match(args_list[idx + 1])
                    if km and vm:
                        _record(rel, line_no, km.group(1), vm.group(1), "map_of", waived_lines)

        for m in DTO_SETTER_LITERAL_RE.finditer(stripped):
            raw_prop = m.group(1)
            field_name = raw_prop[0].lower() + raw_prop[1:]
            line_no = stripped.count("\n", 0, m.start()) + 1
            _record(rel, line_no, field_name, m.group(2), "dto_setter", waived_lines)

        for m in SUBSCRIPT_LITERAL_RE.finditer(stripped):
            line_no = stripped.count("\n", 0, m.start()) + 1
            _record(rel, line_no, m.group(1), m.group(2), "map_subscript", waived_lines)

        for bm in DTO_BUILDER_CHAIN_RE.finditer(stripped):
            chain_text = bm.group(1)
            chain_offset = bm.start(1)
            for fm in BUILDER_FIELD_LITERAL_RE.finditer(chain_text):
                line_no = stripped.count("\n", 0, chain_offset + fm.start()) + 1
                _record(rel, line_no, fm.group(1), fm.group(2), "dto_builder", waived_lines)

        if suffix in {".java", ".kt"}:
            # Flag untyped Map<String, Object> methods that populate >=2 OpenAPI business fields
            for mm in UNTYPED_MAP_METHOD_RE.finditer(stripped):
                body_start = mm.end()
                depth = 1
                pos = body_start
                while pos < len(stripped) and depth > 0:
                    ch = stripped[pos]
                    if ch == "{":
                        depth += 1
                    elif ch == "}":
                        depth -= 1
                    pos += 1
                body = stripped[body_start : pos - 1] if depth == 0 else stripped[body_start : body_start + 2000]
                matched_fields = sorted({
                    km.group(1) for km in ANY_MAP_PUT_KEY_RE.finditer(body) if km.group(1) in checkable
                })
                if len(matched_fields) >= 2:
                    line_no = stripped.count("\n", 0, mm.start()) + 1
                    method_name = mm.group(1)
                    findings.append({
                        "kind": "untyped_map_response",
                        "pattern": "untyped_map_return",
                        "file": rel,
                        "line": line_no,
                        "method": method_name,
                        "fields": matched_fields,
                        "remediation": UNTYPED_MAP_REMEDIATION,
                        "message": (
                            f"{rel}:{line_no}: method {method_name}() returns untyped Map<String, Object> "
                            f"populating OpenAPI fields {matched_fields}; use a dedicated typed Response DTO/VO or record"
                        ),
                    })

            # Flag direct DB entity exposure (*DO/*PO/*Entity) in controller @RequestBody or @*Mapping return types
            for em in REQUEST_BODY_ENTITY_RE.finditer(stripped):
                line_no = stripped.count("\n", 0, em.start()) + 1
                entity_type = em.group(1)
                findings.append({
                    "kind": "entity_in_api_contract",
                    "pattern": "request_body_entity",
                    "file": rel,
                    "line": line_no,
                    "entity": entity_type,
                    "remediation": ENTITY_EXPOSURE_REMEDIATION,
                    "message": (
                        f"{rel}:{line_no}: @RequestBody directly accepts DB entity {entity_type}; "
                        f"use a dedicated typed Request DTO matching api/openapi.yaml"
                    ),
                })

            for em in MAPPING_RETURN_ENTITY_RE.finditer(stripped):
                line_no = stripped.count("\n", 0, em.start()) + 1
                entity_type = em.group(1)
                findings.append({
                    "kind": "entity_in_api_contract",
                    "pattern": "mapping_return_entity",
                    "file": rel,
                    "line": line_no,
                    "entity": entity_type,
                    "remediation": ENTITY_EXPOSURE_REMEDIATION,
                    "message": (
                        f"{rel}:{line_no}: controller endpoint directly returns DB entity {entity_type}; "
                        f"map persisted data into a dedicated typed Response DTO/VO matching api/openapi.yaml"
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
    parser.add_argument("--independent", action="store_true",
                        help="Run in Stage 09 independent verification mode (requires distinct --identity and --builder-identity)")
    parser.add_argument("--identity", default=None, help="Verifier/runner identity")
    parser.add_argument("--builder-identity", default=None, help="Stage 08 builder identity (for --independent)")
    args = parser.parse_args(argv)

    if not CHANGE_ID_RE.match(args.change):
        print(f"ERROR: invalid change id: {args.change!r}", file=sys.stderr)
        return 2

    if args.independent:
        ident = (args.identity or "").strip()
        bident = (args.builder_identity or "").strip()
        if not ident or not bident:
            print("ERROR: --independent requires non-empty --identity and --builder-identity", file=sys.stderr)
            return 2
        if ident == bident:
            print(f"ERROR: independent verifier identity {ident!r} must differ from builder identity", file=sys.stderr)
            return 2

    root = Path(args.root).resolve()
    change_dir = root / "openspec" / "changes" / args.change
    openapi_path = change_dir / "api" / "openapi.yaml"
    default_name = "independent-backend-wiring-check.json" if args.independent else "backend-wiring-check.json"
    out_path = (
        Path(args.out)
        if args.out
        else change_dir / "design" / "evidence" / default_name
    )

    api_scope_none, leaf_fields = load_openapi_response_fields(openapi_path)
    if api_scope_none or not leaf_fields:
        report: dict = {
            "schema_version": "1.0",
            "change_id": args.change,
            "tool": "scripts/check-backend-wiring.py",
            "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "independent": bool(args.independent),
            "verdict": "N/A",
            "scanned_files": 0,
            "findings": [],
        }
        if args.identity:
            report["identity"] = args.identity.strip()
        if args.builder_identity:
            report["builder_identity"] = args.builder_identity.strip()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print("Backend wiring check N/A (no OpenAPI response fields).")
        return 0

    src_roots = resolve_backend_roots(root, args.src_roots)
    files = discover_backend_files(root, src_roots)
    findings = find_hardcoded_response_fields(files, leaf_fields)
    verdict = "PASS" if not findings else "FAIL"

    hardcoded_count = sum(1 for f in findings if f.get("kind") == "hardcoded_response_field")
    untyped_map_count = sum(1 for f in findings if f.get("kind") == "untyped_map_response")
    entity_exposure_count = sum(1 for f in findings if f.get("kind") == "entity_in_api_contract")

    report = {
        "schema_version": "1.0",
        "change_id": args.change,
        "tool": "scripts/check-backend-wiring.py",
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "independent": bool(args.independent),
        "source_roots": src_roots,
        "scanned_files": len(files),
        "summary": {
            "hardcoded_response_fields": hardcoded_count,
            "untyped_map_responses": untyped_map_count,
            "entity_in_api_contracts": entity_exposure_count,
        },
        "findings": findings,
        "verdict": verdict,
    }
    if args.identity:
        report["identity"] = args.identity.strip()
    if args.builder_identity:
        report["builder_identity"] = args.builder_identity.strip()
    if findings:
        guidance_parts: list[str] = []
        if hardcoded_count:
            guidance_parts.append(REMEDIATION_GUIDANCE)
        if untyped_map_count:
            guidance_parts.append(UNTYPED_MAP_REMEDIATION)
        if entity_exposure_count:
            guidance_parts.append(ENTITY_EXPOSURE_REMEDIATION)
        report["guidance"] = " ".join(guidance_parts)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    for item in findings:
        print("ANTI-PATTERN:", item["message"])
    if verdict == "FAIL":
        print("REMEDIATION:", report["guidance"])
        print(f"Backend wiring check FAILED: {len(findings)} finding(s) across {len(files)} file(s).")
        return 1
    print(f"Backend wiring check PASSED: 0 backend wiring anti-patterns across {len(files)} file(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
