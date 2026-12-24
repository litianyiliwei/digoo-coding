"""Unified UI wiring, Backend wiring, and Cross-layer Field Consistency analyzers.

Designed behind the pluggable `CodeAnalyzer` protocol:
  - Uses zero-dependency structural scanning by default (`stdlib`)
  - Detects and reports optional AST backend (`tree-sitter`) readiness
  - Emits typed `Diagnostic` findings with exact file/line/remediation hints
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from digoo.analyzers.base import (
    detect_ast_backend,
    iter_source_files,
    strip_c_like_comments,
    strip_py_comments,
    to_camel,
    to_snake,
)
from digoo.analyzers.openapi import ENVELOPE_FIELDS, find_openapi_file, validate_openapi_contract
from digoo.domain import Diagnostic, RunContext, Severity
from digoo.storage import ir_store

FRONTEND_EXTS = frozenset({".vue", ".tsx", ".jsx", ".ts", ".js"})
BACKEND_EXTS = frozenset({".java", ".kt", ".py", ".go", ".ts"})
SQL_EXTS = frozenset({".sql"})

EMPTY_HANDLER_RE = re.compile(
    r"""(?:@click|@submit|@change|onClick|onSubmit|onChange)\s*=\s*(?:["']\s*(?:async\s+)?(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*=>\s*\{\s*\}\s*["']|\{\s*(?:async\s+)?(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*=>\s*\{\s*\}\s*\})"""
)
FAKE_TOAST_RE = re.compile(
    r"""(?:ElMessage(?:\.\w+)?|uni\.showToast|message\.\w+|Toast(?:\.\w+)?|alert)\s*\([^)]*(?:已绑定|待实现|暂未实现|敬请期待|功能开发中|\bTODO\b|\bTBD\b|\bmock\b|\bstub\b)""",
    re.I,
)
MAP_PUT_LITERAL_RE = re.compile(
    r"""\b(?:view|map|resp|response|result|dto|vo|item|payload|[A-Za-z_]\w*(?:View|Resp|Response|Dto|DTO|Vo|VO))\s*\.\s*put\s*\(\s*"([A-Za-z_]\w*)"\s*,\s*"([^"]*)"\s*\)"""
)
DTO_SETTER_LITERAL_RE = re.compile(
    r"""\b(?:view|resp|response|dto|vo|[A-Za-z_]\w*(?:View|Resp|Response|Dto|DTO|Vo|VO))\s*\.\s*set([A-Z][A-Za-z0-9_]*)\s*\(\s*"([^"]*)"\s*\)"""
)
SUBSCRIPT_LITERAL_RE = re.compile(
    r"""\b(?:view|resp|response|result|dto|vo|payload|[A-Za-z_]\w*(?:View|Resp|Dto|Vo))\s*\[\s*["']([A-Za-z_]\w*)["']\s*\]\s*=\s*["']([^"']*)["']"""
)
UNTYPED_MAP_METHOD_RE = re.compile(
    r"""(?:public|protected)\s+(?:(?:List|ResponseEntity|ApiResponse|Result|R)\s*<\s*)*(?:Map|HashMap|LinkedHashMap)\s*<\s*String\s*,\s*(?:Object|Any|\?)\s*>"""
)
ENTITY_CONTROLLER_RE = re.compile(
    r"""(?:@RequestBody|@(?:Get|Post|Put|Patch|Delete)Mapping(?:\([^)]*\))?)\s+(?:public\s+)?(?:(?:List|ResponseEntity|ApiResponse|Result|R)\s*<\s*)*([A-Z][A-Za-z0-9_]*(?:DO|PO|Entity))\b"""
)
WIRING_WAIVER_RE = re.compile(r"(?://|#)\s*@wiring-constant\s*:")
SAFE_CONSTANT_KEYS = frozenset({"code", "msg", "message", "ok", "success", "status", "action", "tokenType"})
DERIVED_SOURCES = frozenset({"DERIVED", "TRANSIENT", "COMPUTED", "REQUEST_ONLY"})


def _line_no(text: str, pos: int) -> int:
    return text.count("\n", 0, pos) + 1


class UIWiringAnalyzer:
    name = "ui-wiring"

    def __init__(self) -> None:
        self.backend = detect_ast_backend()

    def analyze(self, ctx: RunContext) -> list[Diagnostic]:
        assert ctx.change_id
        ir_path = ir_store.change_ir_path(ctx.root, ctx.change_id)
        if not ir_path.is_file():
            return [Diagnostic("UI_WIRING_NO_IR", Severity.ERROR, "Missing Change IR for ui-wiring check")]
        ch = json.loads(ir_path.read_text(encoding="utf-8"))
        actions = [a for a in (ch.get("ui_actions") or []) if isinstance(a, dict)]
        if not actions:
            return []

        src_roots = ctx.options.get("frontend_roots") or ir_store.load_code_layout_roots(ctx.root).get("frontend")
        files = iter_source_files(ctx.root, FRONTEND_EXTS, src_roots=src_roots)
        if not files:
            return [
                Diagnostic(
                    "UI_WIRING_NO_SOURCE",
                    Severity.ERROR,
                    "Frontend UI declared in Change IR, but no frontend source files found.",
                    fix_hint="Implement real frontend views/components under web/src, frontend/src, or src/.",
                )
            ]

        diags: list[Diagnostic] = []
        corpus_parts: list[str] = []
        for path in files:
            rel = path.relative_to(ctx.root).as_posix()
            raw = path.read_text(encoding="utf-8", errors="replace")
            cleaned = strip_c_like_comments(raw)
            corpus_parts.append(cleaned)

            for m in EMPTY_HANDLER_RE.finditer(cleaned):
                diags.append(
                    Diagnostic(
                        "UI_EMPTY_HANDLER",
                        Severity.ERROR,
                        "Empty inline UI event handler detected (Potemkin control).",
                        path=rel,
                        line=_line_no(cleaned, m.start()),
                        fix_hint="Wire the event handler to real state/API/navigation logic.",
                    )
                )
            for m in FAKE_TOAST_RE.finditer(cleaned):
                diags.append(
                    Diagnostic(
                        "UI_FAKE_TOAST",
                        Severity.ERROR,
                        f"Placeholder/fake toast detected: {m.group(0)[:60]}",
                        path=rel,
                        line=_line_no(cleaned, m.start()),
                        fix_hint="Replace placeholder toast with real behavior.",
                    )
                )

        corpus = "\n".join(corpus_parts)
        for act in actions:
            handler = str(act.get("handler") or "").strip()
            aid = str(act.get("id") or act.get("element_id") or "action")
            if handler and not re.search(rf"\b{re.escape(handler)}\b", corpus):
                diags.append(
                    Diagnostic(
                        "UI_HANDLER_MISSING",
                        Severity.ERROR,
                        f"Declared UI action {aid!r} handler {handler!r} not found in frontend source.",
                        fix_hint=f"Implement and bind `{handler}` in the frontend page/component.",
                    )
                )
            for fld in list(act.get("request_fields") or []) + list(act.get("response_fields") or []):
                fname = str(fld).strip()
                if fname and not re.search(rf"\b{re.escape(fname)}\b", corpus):
                    diags.append(
                        Diagnostic(
                            "UI_FIELD_DROPPED",
                            Severity.ERROR,
                            f"Declared UI action {aid!r} field {fname!r} is not bound in frontend source.",
                            fix_hint=f"Bind `{fname}` in form v-model/state or API payload/view rendering.",
                        )
                    )
        return diags


class BackendWiringAnalyzer:
    name = "backend-wiring"

    def __init__(self) -> None:
        self.backend = detect_ast_backend()

    def analyze(self, ctx: RunContext) -> list[Diagnostic]:
        assert ctx.change_id
        oa = find_openapi_file(ctx.root, ctx.change_id)
        if oa is None:
            return []
        _, ops = validate_openapi_contract(oa)
        response_fields = {f for op in ops.values() for f in op["response"]} - ENVELOPE_FIELDS - SAFE_CONSTANT_KEYS
        if not response_fields:
            return []

        be_roots = ctx.options.get("backend_roots") or ir_store.load_code_layout_roots(ctx.root).get("backend")
        files = iter_source_files(ctx.root, BACKEND_EXTS, src_roots=be_roots)
        diags: list[Diagnostic] = []
        for path in files:
            rel = path.relative_to(ctx.root).as_posix()
            raw = path.read_text(encoding="utf-8", errors="replace")
            raw_lines = raw.splitlines()
            cleaned = strip_py_comments(raw) if path.suffix.lower() == ".py" else strip_c_like_comments(raw)

            def is_waived(pos: int) -> bool:
                ln = _line_no(cleaned, pos)
                line_txt = raw_lines[ln - 1] if 0 < ln <= len(raw_lines) else ""
                return bool(WIRING_WAIVER_RE.search(line_txt))

            for pattern, kind in (
                (MAP_PUT_LITERAL_RE, "Map.put"),
                (SUBSCRIPT_LITERAL_RE, "dict/map subscript"),
            ):
                for m in pattern.finditer(cleaned):
                    key, val = m.group(1), m.group(2)
                    if key in response_fields and not is_waived(m.start()):
                        diags.append(
                            Diagnostic(
                                "BACKEND_HARDCODED_RESPONSE",
                                Severity.ERROR,
                                f"Hardcoded literal {val!r} assigned to OpenAPI field {key!r} via {kind}.",
                                path=rel,
                                line=_line_no(cleaned, m.start()),
                                fix_hint="Bind field from persisted entity/query or add `// @wiring-constant: <reason>` if intentional.",
                            )
                        )

            for m in DTO_SETTER_LITERAL_RE.finditer(cleaned):
                prop = m.group(1)
                camel = prop[:1].lower() + prop[1:]
                if camel in response_fields and not is_waived(m.start()):
                    diags.append(
                        Diagnostic(
                            "BACKEND_HARDCODED_SETTER",
                            Severity.ERROR,
                            f"Hardcoded literal {m.group(2)!r} assigned to OpenAPI field {camel!r} via setter.",
                            path=rel,
                            line=_line_no(cleaned, m.start()),
                            fix_hint="Map from domain entity/query or add `// @wiring-constant: <reason>`.",
                        )
                    )

            for m in UNTYPED_MAP_METHOD_RE.finditer(cleaned):
                diags.append(
                    Diagnostic(
                        "BACKEND_UNTYPED_MAP",
                        Severity.ERROR,
                        "Untyped Map<String, Object> business response builder detected.",
                        path=rel,
                        line=_line_no(cleaned, m.start()),
                        fix_hint="Return a strongly-typed Response DTO/VO matching OpenAPI.",
                    )
                )

            for m in ENTITY_CONTROLLER_RE.finditer(cleaned):
                diags.append(
                    Diagnostic(
                        "BACKEND_ENTITY_EXPOSURE",
                        Severity.ERROR,
                        f"Direct DB entity {m.group(1)!r} exposed in controller signature.",
                        path=rel,
                        line=_line_no(cleaned, m.start()),
                        fix_hint="Use dedicated typed Request/Response DTOs instead of *DO/*PO/*Entity.",
                    )
                )

        return diags


class FieldConsistencyAnalyzer:
    name = "field-consistency"

    def __init__(self, *, mode: str = "code") -> None:
        self.mode = mode  # "design" | "code"
        self.backend = detect_ast_backend()

    def analyze(self, ctx: RunContext) -> list[Diagnostic]:
        assert ctx.change_id
        oa = find_openapi_file(ctx.root, ctx.change_id)
        if oa is None:
            return []
        _, ops = validate_openapi_contract(oa)
        contract_fields = {f for op in ops.values() for f in (op["request"] | op["response"])} - ENVELOPE_FIELDS
        if not contract_fields:
            return []

        ir_path = ir_store.change_ir_path(ctx.root, ctx.change_id)
        if not ir_path.is_file():
            return [Diagnostic("FIELD_CONSISTENCY_NO_IR", Severity.ERROR, "Missing Change IR for field consistency check")]
        ch = json.loads(ir_path.read_text(encoding="utf-8"))
        mappings = [m for m in (ch.get("field_mappings") or []) if isinstance(m, dict)]
        by_api = {str(m.get("api_field") or ""): m for m in mappings if m.get("api_field")}

        diags: list[Diagnostic] = []
        for field_name in sorted(contract_fields):
            if field_name not in by_api:
                diags.append(
                    Diagnostic(
                        "FIELD_UNMAPPED_DESIGN",
                        Severity.ERROR,
                        f"OpenAPI field {field_name!r} is missing from Change IR field_mappings[].",
                        path=f".digoo/ir/changes/{ctx.change_id}.json",
                        fix_hint=f"Map {field_name!r} to a table.column or DERIVED/REQUEST_ONLY in field_mappings[].",
                    )
                )
            else:
                src = str(by_api[field_name].get("db_column") or "").strip()
                if not src:
                    diags.append(
                        Diagnostic(
                            "FIELD_EMPTY_SOURCE",
                            Severity.ERROR,
                            f"field_mappings[{field_name!r}] has empty db_column.",
                            path=f".digoo/ir/changes/{ctx.change_id}.json",
                        )
                    )

        if self.mode == "design":
            return diags

        # Code mode: verify DTO fields exist in backend source and non-derived DB columns appear in SQL/backend
        be_roots = ctx.options.get("backend_roots") or ir_store.load_code_layout_roots(ctx.root).get("backend")
        backend_files = iter_source_files(ctx.root, BACKEND_EXTS, src_roots=be_roots)
        sql_files = iter_source_files(ctx.root, SQL_EXTS)
        backend_text = "\n".join(p.read_text(encoding="utf-8", errors="replace") for p in backend_files)
        sql_text = "\n".join(p.read_text(encoding="utf-8", errors="replace") for p in sql_files)

        if backend_files:
            for field_name, m in sorted(by_api.items()):
                dto_field = str(m.get("dto_field") or field_name).strip()
                candidates = {dto_field, to_snake(dto_field), to_camel(dto_field)}
                if not any(re.search(rf"\b{re.escape(c)}\b", backend_text) for c in candidates if c):
                    diags.append(
                        Diagnostic(
                            "FIELD_DTO_MISSING",
                            Severity.ERROR,
                            f"Contracted DTO field {dto_field!r} (for API field {field_name!r}) not found in backend source.",
                            fix_hint=f"Add typed DTO property `{dto_field}` matching OpenAPI.",
                        )
                    )

        if sql_files:
            for field_name, m in sorted(by_api.items()):
                db_col = str(m.get("db_column") or "").strip()
                if not db_col or db_col.upper() in DERIVED_SOURCES:
                    continue
                col_only = db_col.split(".")[-1]
                if not re.search(rf"\b{re.escape(col_only)}\b", sql_text, re.I):
                    diags.append(
                        Diagnostic(
                            "FIELD_SQL_COLUMN_MISSING",
                            Severity.ERROR,
                            f"Mapped DB column {db_col!r} (for API field {field_name!r}) not found in SQL schema/migrations.",
                            fix_hint=f"Add column `{col_only}` to SQL migration or mark field as DERIVED.",
                        )
                    )

        return diags
