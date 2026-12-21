#!/usr/bin/env python3
"""Cross-layer field consistency gate: Database <-> Backend <-> OpenAPI <-> Frontend.

Validates field consistency across all three boundaries with convention-over-configuration
(DB snake_case <-> Backend/OpenAPI/Frontend camelCase) plus explicit escape hatches for
derived/transient fields and aliases declared in ``design.md`` Field Inventory or code
annotations (``@TableField``, ``@Column``, ``@Transient``, ``@JsonProperty``):

1. Design-time (``--design-only``, Stage 07):
   - Every non-envelope business field in ``api/openapi.yaml`` is accounted for in
     ``design.md`` Field Inventory with a concrete DB column or explicit
     ``DERIVED``/``TRANSIENT``/``COMPUTED``/``REQUEST_ONLY`` source.
   - Any ``table.column`` cited in Field Inventory matches inline SQL DDL in
     ``design.md`` when that table is declared there.

2. Implementation / Verification-time (Stage 08, Stage 09 ``--independent``):
   - **DB <-> Backend**: SQL ``CREATE TABLE`` / ``ALTER TABLE`` (and Prisma models)
     columns match Backend Entity/DO/PO/Model persistence fields (supporting
     ``snake_case`` <-> ``camelCase`` and explicit column annotations).
   - **OpenAPI <-> Backend DTO**: Every contracted OpenAPI business request/response
     field exists on a Backend DTO/VO/Record/Request/Response model (or via
     ``@JsonProperty`` / Pydantic alias / Field Inventory alias).
   - **OpenAPI <-> Frontend**: Every field bound in ``design/ui-actions.csv``
     (``request_fields``/``response_fields``) exists in frontend source, and frontend
     form/table/API-type bindings have no naming/case drift against OpenAPI.

Stdlib-only (zero external dependencies).

Exit codes:
  0 PASS (or N/A when no active API / SQL / UI contract applies)
  1 FAIL
  2 usage / configuration error
"""
from __future__ import annotations

import argparse
import csv
import importlib.util
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from digoo_workflow import paths as _digoo_paths  # noqa: E402
ROOT = _digoo_paths.project_root()
CHANGE_ID_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")

EXCLUDED_DIRS = {
    ".git", "node_modules", "dist", "build", "target", ".venv", "venv",
    "__pycache__", "openspec", "test", "tests", "__tests__", "_trash",
}
EXCLUDED_FILE_RE = re.compile(
    r"(?:\.spec\.|\.test\.|(?:Test|Spec|Stub|Mock|Fake|Fixture|InMemory)\.(?:java|kt|ts|tsx|js|jsx|py|go)$)",
    re.I,
)

SQL_EXTENSIONS = {".sql"}
BACKEND_EXTENSIONS = {".java", ".kt", ".py", ".go", ".ts"}
FRONTEND_EXTENSIONS = {".vue", ".tsx", ".jsx", ".ts", ".js", ".nvue"}

ENVELOPE_FIELDS = {
    "code", "msg", "message", "data", "list", "records", "rows", "items",
    "total", "page", "pageNo", "pageSize", "size", "pages", "current",
    "ok", "success", "timestamp", "traceId", "requestId", "errors",
}

UI_ONLY_ALLOWLIST = {
    "index", "selection", "action", "actions", "operation", "operations",
    "confirmPassword", "keyword", "keywords", "search", "query", "page",
    "pageNo", "pageSize", "size", "total", "loading", "visible", "disabled",
    "checked", "selected", "active", "expanded", "label", "value", "key",
    "children", "slot", "type", "title", "placeholder",
}

DERIVED_MARKER_RE = re.compile(
    r"\b(?:DERIVED|COMPUTED|TRANSIENT|VIRTUAL|REQUEST_ONLY|CLIENT_ONLY|AGGREGATE|JOIN|CALCULATED|CONSTANT|N/A)\b|"
    r"(?:派生|计算|非持久化|瞬态|仅请求|汇总|关联统计)",
    re.I,
)
PLACEHOLDER_RE = re.compile(r"^(?:|-|—|todo|tbd|pending|<[^>]+>|\?)$", re.I)

# Standard comment strippers
SQL_COMMENT_RE = re.compile(r"--[^\n]*|/\*[\s\S]*?\*/")
CLIK_COMMENT_OR_STR_RE = re.compile(
    r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|`(?:\\.|[^`\\])*`|(//[^\n]*|/\*[\s\S]*?\*/)'
)
PY_COMMENT_OR_STR_RE = re.compile(
    r'"""[\s\S]*?"""|\'\'\'[\s\S]*?\'\'\'|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|(#[^\n]*)'
)
HTML_COMMENT_RE = re.compile(r"<!--[\s\S]*?-->")


def to_snake(name: str) -> str:
    s1 = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1_\2", name.strip())
    s2 = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", s1)
    return s2.replace("-", "_").lower()


def norm_key(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def strip_clik_comments(text: str) -> str:
    return CLIK_COMMENT_OR_STR_RE.sub(
        lambda m: ("\n" * m.group(1).count("\n")) if m.group(1) else m.group(0),
        text,
    )


def strip_py_comments(text: str) -> str:
    return PY_COMMENT_OR_STR_RE.sub(lambda m: "" if m.group(1) else m.group(0), text)


def _load_openapi_module():
    path = Path(__file__).resolve().parent / "check-openapi-schema.py"
    spec = importlib.util.spec_from_file_location("check_openapi_schema_fc", path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_openapi_contract_fields(openapi_path: Path) -> tuple[bool, set[str], set[str]]:
    """Return ``(api_scope_none, request_leaf_fields, response_leaf_fields)``."""
    if not openapi_path.is_file():
        return True, set(), set()
    raw = openapi_path.read_text(encoding="utf-8", errors="replace")
    if re.search(r"x-api-scope:\s*none\b", raw):
        return True, set(), set()
    mod = _load_openapi_module()
    req_by_op = mod.extract_operation_request_fields(openapi_path)
    resp_by_op = mod.extract_operation_response_fields(openapi_path)

    req_fields: set[str] = set()
    resp_fields: set[str] = set()
    for _, leaf_names in req_by_op.values():
        for name in leaf_names:
            if name and name not in ENVELOPE_FIELDS:
                req_fields.add(name)
    for _, leaf_names in resp_by_op.values():
        for name in leaf_names:
            if name and name not in ENVELOPE_FIELDS:
                resp_fields.add(name)
    return False, req_fields, resp_fields


# ---------------------------------------------------------------------------
# 1. Field Inventory & Alias parsing (design.md + optional field-aliases.json)
# ---------------------------------------------------------------------------

def _extract_markdown_tables(text: str) -> list[tuple[list[str], list[list[str]]]]:
    tables: list[tuple[list[str], list[list[str]]]] = []
    lines = text.splitlines()
    i = 0
    while i < len(lines) - 1:
        s0 = lines[i].strip()
        s1 = lines[i + 1].strip()
        if s0.startswith("|") and re.match(r"^\|[\s:|-]+\|$", s1):
            headers = [c.strip() for c in s0.strip("|").split("|")]
            rows: list[list[str]] = []
            j = i + 2
            while j < len(lines) and lines[j].strip().startswith("|"):
                cells = [c.strip() for c in lines[j].strip().strip("|").split("|")]
                rows.append(cells)
                j += 1
            tables.append((headers, rows))
            i = j
        else:
            i += 1
    return tables


def _col_idx(headers: list[str], *keywords: str) -> int:
    for idx, h in enumerate(headers):
        low = h.strip().casefold()
        for kw in keywords:
            if kw.casefold() in low:
                return idx
    return -1


def parse_field_inventory(design_md: Path, aliases_json: Path) -> dict[str, Any]:
    """Parse Field Inventory / ID Vocabulary tables in design.md and optional field-aliases.json."""
    info: dict[str, Any] = {
        "has_table": False,
        "documented_api_fields": set(),  # API / field names accounted for with non-placeholder source
        "missing_source_fields": [],     # (field, raw_source)
        "db_refs": [],                   # (table_lower, col_lower, label)
        "derived_fields": set(),         # field names (raw + snake) marked DERIVED/TRANSIENT
        "api_to_backend": {},            # api_field -> set[backend_field]
        "api_to_frontend": {},           # api_field -> set[frontend_field]
        "backend_to_db": {},             # backend_field -> set[db_col_lower]
        "frontend_aliases": set(),       # extra allowed frontend field names
    }
    if design_md.is_file():
        text = design_md.read_text(encoding="utf-8", errors="replace")
        for headers, rows in _extract_markdown_tables(text):
            entity_i = _col_idx(headers, "entity", "实体")
            field_i = _col_idx(headers, "backend field", "后端字段", "field", "字段")
            db_i = _col_idx(headers, "db column", "derived source", "数据库列", "库表", "列/来源", "db")
            api_i = _col_idx(headers, "api path", "openapi", "api field", "接口字段", "api")
            fe_i = _col_idx(headers, "frontend field", "前端字段", "frontend")

            is_inventory = (db_i >= 0 and (field_i >= 0 or api_i >= 0))
            is_id_vocab = (db_i >= 0 and api_i >= 0 and fe_i >= 0)
            if not (is_inventory or is_id_vocab):
                continue
            info["has_table"] = True
            for cells in rows:
                def at(i: int) -> str:
                    return cells[i].strip().strip("`").strip() if 0 <= i < len(cells) else ""

                entity = at(entity_i)
                bfield = at(field_i)
                db_src = at(db_i)
                api_raw = at(api_i)
                fe_raw = at(fe_i)

                # Extract leaf field names from API Path like `data.items[].userName` or `userName`
                api_candidates: list[str] = []
                if api_raw and not PLACEHOLDER_RE.match(api_raw):
                    for part in re.split(r"[,;、/\s]+", api_raw):
                        part = part.strip().strip("`")
                        if not part or part.upper() in {"N/A", "NONE"}:
                            continue
                        leaf = part.split(".")[-1].replace("[]", "").strip()
                        if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", leaf):
                            api_candidates.append(leaf)
                if not api_candidates and bfield and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", bfield):
                    api_candidates.append(bfield)

                if not api_candidates and not bfield:
                    continue

                if PLACEHOLDER_RE.match(db_src):
                    for af in api_candidates or [bfield]:
                        info["missing_source_fields"].append((af, db_src))
                    continue

                is_derived = bool(DERIVED_MARKER_RE.search(db_src))
                for af in api_candidates:
                    info["documented_api_fields"].add(af)
                    if is_derived:
                        info["derived_fields"].add(af)
                        info["derived_fields"].add(to_snake(af))
                    if bfield and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", bfield):
                        info["api_to_backend"].setdefault(af, set()).add(bfield)
                    if fe_raw and not PLACEHOLDER_RE.match(fe_raw):
                        for fe_tok in re.split(r"[,;、\s]+", fe_raw):
                            fe_tok = fe_tok.strip().strip("`")
                            if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", fe_tok):
                                info["api_to_frontend"].setdefault(af, set()).add(fe_tok)
                                info["frontend_aliases"].add(fe_tok)

                if is_derived and bfield:
                    info["derived_fields"].add(bfield)
                    info["derived_fields"].add(to_snake(bfield))

                # Extract explicit table.column references from db_src
                if not is_derived:
                    tc_matches = re.findall(r"\b([A-Za-z_][A-Za-z0-9_]*)\.([A-Za-z_][A-Za-z0-9_]*)\b", db_src)
                    for tbl, col in tc_matches:
                        info["db_refs"].append((tbl.lower(), col.lower(), f"{entity or tbl}.{bfield or col}"))
                        if bfield:
                            info["backend_to_db"].setdefault(bfield, set()).add(col.lower())
                    if not tc_matches and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", db_src) and bfield:
                        info["backend_to_db"].setdefault(bfield, set()).add(db_src.lower())

    if aliases_json.is_file():
        try:
            doc = json.loads(aliases_json.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            doc = {}
        if isinstance(doc, dict):
            for f in doc.get("derived_fields", []) or []:
                if isinstance(f, str) and f.strip():
                    info["derived_fields"].add(f.strip())
                    info["derived_fields"].add(to_snake(f.strip()))
                    info["documented_api_fields"].add(f.strip())
            for api_f, be_f in (doc.get("api_to_backend") or {}).items():
                vals = be_f if isinstance(be_f, list) else [be_f]
                for v in vals:
                    if isinstance(v, str) and v.strip():
                        info["api_to_backend"].setdefault(api_f, set()).add(v.strip())
            for api_f, fe_f in (doc.get("api_to_frontend") or {}).items():
                vals = fe_f if isinstance(fe_f, list) else [fe_f]
                for v in vals:
                    if isinstance(v, str) and v.strip():
                        info["api_to_frontend"].setdefault(api_f, set()).add(v.strip())
                        info["frontend_aliases"].add(v.strip())
            for be_f, col in (doc.get("backend_to_db") or {}).items():
                vals = col if isinstance(col, list) else [col]
                for v in vals:
                    if isinstance(v, str) and v.strip():
                        info["backend_to_db"].setdefault(be_f, set()).add(v.strip().lower())
    return info


# ---------------------------------------------------------------------------
# 2. SQL DDL & Prisma Schema Parser
# ---------------------------------------------------------------------------

SQL_CONSTRAINT_STARTERS = {
    "primary", "unique", "key", "index", "constraint", "foreign",
    "check", "fulltext", "spatial", "partition", "with", "period",
}


def _split_top_level_commas(body: str) -> list[str]:
    parts: list[str] = []
    buf: list[str] = []
    depth = 0
    in_quote: str | None = None
    for ch in body:
        if in_quote:
            buf.append(ch)
            if ch == in_quote:
                in_quote = None
            continue
        if ch in ("'", '"', "`"):
            in_quote = ch
            buf.append(ch)
        elif ch == "(":
            depth += 1
            buf.append(ch)
        elif ch == ")":
            depth = max(0, depth - 1)
            buf.append(ch)
        elif ch == "," and depth == 0:
            parts.append("".join(buf).strip())
            buf = []
        else:
            buf.append(ch)
    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    return parts


def _clean_sql_ident(raw: str) -> str:
    ident = raw.strip().strip("`\"[]")
    if "." in ident:
        ident = ident.split(".")[-1].strip("`\"[]")
    return ident.lower()


def _find_matching_paren(text: str, open_pos: int) -> int:
    depth = 0
    in_quote: str | None = None
    for i in range(open_pos, len(text)):
        ch = text[i]
        if in_quote:
            if ch == in_quote:
                in_quote = None
            continue
        if ch in ("'", '"', "`"):
            in_quote = ch
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return i
    return -1


def parse_sql_text(sql_text: str, tables: dict[str, set[str]]) -> None:
    cleaned = SQL_COMMENT_RE.sub(" ", sql_text)
    create_re = re.compile(
        r"\bCREATE\s+(?:TEMP(?:ORARY)?\s+)?TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?([`\"\[\]\w.]+)\s*\(",
        re.I,
    )
    for m in create_re.finditer(cleaned):
        tbl = _clean_sql_ident(m.group(1))
        open_idx = m.end() - 1
        close_idx = _find_matching_paren(cleaned, open_idx)
        if close_idx < 0:
            continue
        body = cleaned[open_idx + 1:close_idx]
        cols = tables.setdefault(tbl, set())
        for item in _split_top_level_commas(body):
            item = item.strip()
            if not item:
                continue
            first_match = re.match(r"^([`\"\[\]A-Za-z_][`\"\[\]A-Za-z0-9_]*)\b", item)
            if not first_match:
                continue
            col_ident = first_match.group(1).strip("`\"[]")
            if col_ident.lower() in SQL_CONSTRAINT_STARTERS:
                continue
            cols.add(col_ident.lower())

    # ALTER TABLE statements
    alter_re = re.compile(r"\bALTER\s+TABLE\s+(?:IF\s+EXISTS\s+)?([`\"\[\]\w.]+)\s+([^;]+)", re.I)
    for m in alter_re.finditer(cleaned):
        tbl = _clean_sql_ident(m.group(1))
        clauses = _split_top_level_commas(m.group(2))
        cols = tables.setdefault(tbl, set())
        for cl in clauses:
            cl_s = cl.strip()
            m_add = re.match(
                r"^ADD\s+(?:COLUMN\s+)?(?:IF\s+NOT\s+EXISTS\s+)?([`\"\[\]A-Za-z_][`\"\[\]A-Za-z0-9_]*)\b",
                cl_s,
                re.I,
            )
            if m_add:
                ident = m_add.group(1).strip("`\"[]").lower()
                if ident not in SQL_CONSTRAINT_STARTERS:
                    cols.add(ident)
                continue
            m_rename = re.match(
                r"^RENAME\s+(?:COLUMN\s+)?([`\"\[\]A-Za-z_][`\"\[\]A-Za-z0-9_]*)\s+TO\s+([`\"\[\]A-Za-z_][`\"\[\]A-Za-z0-9_]*)",
                cl_s,
                re.I,
            )
            if m_rename:
                old_c = m_rename.group(1).strip("`\"[]").lower()
                new_c = m_rename.group(2).strip("`\"[]").lower()
                cols.discard(old_c)
                cols.add(new_c)
                continue
            m_change = re.match(
                r"^CHANGE\s+(?:COLUMN\s+)?([`\"\[\]A-Za-z_][`\"\[\]A-Za-z0-9_]*)\s+([`\"\[\]A-Za-z_][`\"\[\]A-Za-z0-9_]*)",
                cl_s,
                re.I,
            )
            if m_change:
                old_c = m_change.group(1).strip("`\"[]").lower()
                new_c = m_change.group(2).strip("`\"[]").lower()
                cols.discard(old_c)
                cols.add(new_c)
                continue
            m_drop = re.match(
                r"^DROP\s+(?:COLUMN\s+)?(?:IF\s+EXISTS\s+)?([`\"\[\]A-Za-z_][`\"\[\]A-Za-z0-9_]*)",
                cl_s,
                re.I,
            )
            if m_drop:
                cols.discard(m_drop.group(1).strip("`\"[]").lower())


def parse_prisma_text(prisma_text: str, tables: dict[str, set[str]]) -> None:
    cleaned = strip_clik_comments(prisma_text)
    for m in re.finditer(r"\bmodel\s+([A-Za-z_][A-Za-z0-9_]*)\s*\{([^}]*)\}", cleaned, re.S):
        model_name = m.group(1)
        body = m.group(2)
        m_map = re.search(r'@@map\(\s*"([^"]+)"\s*\)', body)
        tbl = (m_map.group(1) if m_map else to_snake(model_name)).lower()
        cols = tables.setdefault(tbl, set())
        for line in body.splitlines():
            line = line.strip()
            if not line or line.startswith("@") or line.startswith("//"):
                continue
            mf = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)\s+([A-Za-z_][A-Za-z0-9_?\[\]]*)", line)
            if not mf:
                continue
            fname, ftype = mf.group(1), mf.group(2)
            # Skip relation fields pointing to another model array or @relation
            if ftype.endswith("[]") or "@relation(" in line:
                continue
            mc = re.search(r'@map\(\s*"([^"]+)"\s*\)', line)
            cols.add((mc.group(1) if mc else fname).lower())
            cols.add(to_snake(mc.group(1) if mc else fname))


def parse_design_inline_sql(design_md: Path) -> dict[str, set[str]]:
    tables: dict[str, set[str]] = {}
    if not design_md.is_file():
        return tables
    text = design_md.read_text(encoding="utf-8", errors="replace")
    for block in re.findall(r"```sql\s*([\s\S]*?)```", text, re.I):
        parse_sql_text(block, tables)
    return tables


# ---------------------------------------------------------------------------
# 3. Backend Entity & DTO/VO/Record Parsers
# ---------------------------------------------------------------------------

def _extract_brace_block(text: str, open_brace_idx: int) -> str:
    depth = 0
    in_str: str | None = None
    esc = False
    for i in range(open_brace_idx, len(text)):
        ch = text[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == in_str:
                in_str = None
            continue
        if ch in ('"', "'"):
            in_str = ch
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[open_brace_idx + 1:i]
    return ""


def _top_level_class_lines(body: str) -> list[str]:
    """Return lines inside a class body at brace depth 0 (ignoring method bodies)."""
    out: list[str] = []
    depth = 0
    for line in body.splitlines():
        if depth == 0:
            out.append(line)
        opens = line.count("{")
        closes = line.count("}")
        depth = max(0, depth + opens - closes)
    return out


def extract_backend_entities_and_dtos(
    files: list[Path], root: Path
) -> tuple[list[dict[str, Any]], set[str], dict[str, list[str]]]:
    """Return ``(entities, dto_fields, dto_locations)``."""
    entities: list[dict[str, Any]] = []
    dto_fields: set[str] = set()
    dto_locations: dict[str, list[str]] = {}

    def record_dto(field_name: str, rel: str) -> None:
        if not field_name or field_name == "serialVersionUID":
            return
        dto_fields.add(field_name)
        locs = dto_locations.setdefault(field_name, [])
        if rel not in locs and len(locs) < 5:
            locs.append(rel)

    for path in files:
        suffix = path.suffix.lower()
        raw = path.read_text(encoding="utf-8", errors="replace")
        rel = path.relative_to(root).as_posix()

        if suffix in {".java", ".kt"}:
            cleaned = strip_clik_comments(raw)

            # 1) Java records: public record FooResp(Long id, @JsonProperty("user_name") String userName)
            for m_rec in re.finditer(r"\brecord\s+([A-Z][A-Za-z0-9_]*)\s*\(([^)]*)\)", cleaned, re.S):
                params = _split_top_level_commas(m_rec.group(2))
                for p in params:
                    p = p.strip()
                    if not p:
                        continue
                    jp = re.search(r'@JsonProperty\s*\(\s*(?:value\s*=\s*)?"([^"]+)"', p)
                    if jp:
                        record_dto(jp.group(1), rel)
                    fn = re.search(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*$", p)
                    if fn:
                        record_dto(fn.group(1), rel)

            # 2) Classes (Entity vs DTO/VO/Request/Response)
            class_re = re.compile(
                r"((?:@[A-Za-z_][A-Za-z0-9_.]*(?:\s*\([^)]*\))?\s*)*)"
                r"(?:public\s+|protected\s+|private\s+)?(?:abstract\s+|final\s+|static\s+|data\s+)?class\s+"
                r"([A-Z][A-Za-z0-9_]*)[^{]*\{",
                re.S,
            )
            for m_cls in class_re.finditer(cleaned):
                ann_block = m_cls.group(1)
                cls_name = m_cls.group(2)
                body = _extract_brace_block(cleaned, m_cls.end() - 1)
                top_lines = _top_level_class_lines(body)

                tbl_match = (
                    re.search(r'@TableName\s*\(\s*(?:value\s*=\s*)?"([^"]+)"', ann_block)
                    or re.search(r'@Table\s*\([^)]*name\s*=\s*"([^"]+)"', ann_block)
                )
                is_entity_ann = bool(tbl_match or re.search(r"@Entity\b", ann_block))
                is_entity_name = bool(re.search(r"(?:DO|PO|Entity)$", cls_name))
                is_entity = is_entity_ann or is_entity_name

                inferred_table = ""
                if tbl_match:
                    inferred_table = tbl_match.group(1).lower()
                elif is_entity:
                    stripped = re.sub(r"(?:DO|PO|Entity)$", "", cls_name)
                    inferred_table = to_snake(stripped) if stripped else to_snake(cls_name)

                entity_fields: list[dict[str, Any]] = []
                pending_anns: list[str] = []
                for line in top_lines:
                    s = line.strip()
                    if not s:
                        continue
                    if s.startswith("@"):
                        pending_anns.append(s)
                        # Handle inline annotation + field on same line
                        rest = re.sub(r"^(?:@[A-Za-z_][A-Za-z0-9_.]*(?:\s*\([^)]*\))?\s*)+", "", s).strip()
                        if not rest:
                            continue
                        s = rest
                    if "(" in s and not re.search(r"=\s*new\b", s):
                        # Method signature, reset annotations
                        pending_anns = []
                        continue
                    # Java field declaration: private String userName;
                    mf = re.match(
                        r"^(?:(?:private|protected|public)\s+)?(static\s+|final\s+|transient\s+)*"
                        r"(?:[A-Za-z_][A-Za-z0-9_.<>,\s\[\]?]+?)\s+([a-zA-Z_][A-Za-z0-9_]*)\s*(?:=[^;]+)?;$",
                        s,
                    )
                    if not mf:
                        # Kotlin val/var field
                        mf_kt = re.match(r"^(?:(?:private|protected|public)\s+)?(?:val|var)\s+([a-zA-Z_][A-Za-z0-9_]*)\s*:", s)
                        if not mf_kt:
                            pending_anns = []
                            continue
                        fname = mf_kt.group(1)
                        mods = ""
                    else:
                        mods = mf.group(1) or ""
                        fname = mf.group(2)

                    ann_joined = " ".join(pending_anns)
                    pending_anns = []
                    if "static" in mods or "final" in mods or "transient" in mods or fname == "serialVersionUID":
                        continue

                    if is_entity:
                        if re.search(r"@Transient\b|@TableField\s*\([^)]*exist\s*=\s*false", ann_joined):
                            continue
                        m_col = (
                            re.search(r'@TableField\s*\(\s*(?:value\s*=\s*)?"([^"]+)"', ann_joined)
                            or re.search(r'@Column\s*\([^)]*name\s*=\s*"([^"]+)"', ann_joined)
                        )
                        explicit_col = m_col.group(1).lower() if m_col else ""
                        entity_fields.append({
                            "field": fname,
                            "explicit_column": explicit_col,
                            "inferred_column": explicit_col or to_snake(fname),
                        })
                    else:
                        jp = (
                            re.search(r'@JsonProperty\s*\(\s*(?:value\s*=\s*)?"([^"]+)"', ann_joined)
                            or re.search(r'@SerializedName\s*\(\s*(?:value\s*=\s*)?"([^"]+)"', ann_joined)
                            or re.search(r'@JSONField\s*\([^)]*name\s*=\s*"([^"]+)"', ann_joined)
                        )
                        record_dto(jp.group(1) if jp else fname, rel)
                        record_dto(fname, rel)

                if is_entity and entity_fields:
                    entities.append({
                        "class_name": cls_name,
                        "table": inferred_table,
                        "explicit_table": bool(tbl_match),
                        "file": rel,
                        "fields": entity_fields,
                    })

        elif suffix == ".py":
            cleaned = strip_py_comments(raw)
            py_cls_re = re.compile(r"^class\s+([A-Za-z_][A-Za-z0-9_]*)\s*(?:\(([^)]*)\))?\s*:", re.M)
            matches = list(py_cls_re.finditer(cleaned))
            for idx, m_cls in enumerate(matches):
                cls_name = m_cls.group(1)
                bases = m_cls.group(2) or ""
                start = m_cls.end()
                end = matches[idx + 1].start() if idx + 1 < len(matches) else len(cleaned)
                body = cleaned[start:end]

                m_tbl = re.search(r'__tablename__\s*=\s*["\']([^"\']+)["\']', body) or re.search(
                    r'db_table\s*=\s*["\']([^"\']+)["\']', body
                )
                if m_tbl:
                    efields: list[dict[str, Any]] = []
                    for line in body.splitlines():
                        ls = line.strip()
                        if ls.startswith("def ") or ls.startswith("class ") or ls.startswith("__"):
                            continue
                        mc = re.match(r"^([a-zA-Z_][A-Za-z0-9_]*)\s*(?::[^=]+)?=\s*(?:mapped_column|Column|models\.\w+Field)\s*\(([^)]*)\)", ls)
                        if mc:
                            fname = mc.group(1)
                            args_str = mc.group(2)
                            m_cn = re.search(r'(?:name|db_column)\s*=\s*["\']([^"\']+)["\']', args_str) or re.match(r'^\s*["\']([^"\']+)["\']', args_str)
                            ecol = m_cn.group(1).lower() if m_cn else ""
                            efields.append({
                                "field": fname,
                                "explicit_column": ecol,
                                "inferred_column": ecol or to_snake(fname),
                            })
                    if efields:
                        entities.append({
                            "class_name": cls_name,
                            "table": m_tbl.group(1).lower(),
                            "explicit_table": True,
                            "file": rel,
                            "fields": efields,
                        })
                elif re.search(r"BaseModel|TypedDict|Schema|DTO|Resp|Req", bases + " " + cls_name):
                    for line in body.splitlines():
                        ls = line.strip()
                        if ls.startswith(("def ", "class ", "@", "model_config")):
                            continue
                        mf = re.match(r"^([a-zA-Z_][A-Za-z0-9_]*)\s*:", ls)
                        if mf:
                            fname = mf.group(1)
                            if fname.startswith("_"):
                                continue
                            m_al = re.search(r'alias\s*=\s*["\']([^"\']+)["\']', ls)
                            record_dto(m_al.group(1) if m_al else fname, rel)
                            record_dto(fname, rel)

        elif suffix == ".go":
            cleaned = strip_clik_comments(raw)
            for m_st in re.finditer(r"\btype\s+([A-Z][A-Za-z0-9_]*)\s+struct\s*\{([^}]*)\}", cleaned, re.S):
                for line in m_st.group(2).splitlines():
                    m_tag = re.search(r'json:"([A-Za-z_][A-Za-z0-9_]*)', line)
                    if m_tag and m_tag.group(1) != "-":
                        record_dto(m_tag.group(1), rel)

        elif suffix == ".ts":
            cleaned = strip_clik_comments(raw)
            # TypeORM @Entity
            for m_cls in re.finditer(
                r'(@Entity\s*\([^)]*\)\s*(?:export\s+)?class\s+([A-Z][A-Za-z0-9_]*)[^{]*)\{',
                cleaned,
                re.S,
            ):
                header = m_cls.group(1)
                cls_name = m_cls.group(2)
                body = _extract_brace_block(cleaned, m_cls.end() - 1)
                m_tn = re.search(r'@Entity\s*\(\s*["\']([^"\']+)["\']', header)
                tbl = (m_tn.group(1) if m_tn else to_snake(re.sub(r"Entity$", "", cls_name))).lower()
                efields = []
                pending = ""
                for line in _top_level_class_lines(body):
                    s = line.strip()
                    if s.startswith("@"):
                        pending += " " + s
                        continue
                    if "@Column" in pending or "@Primary" in pending:
                        mf = re.match(r"^([a-zA-Z_][A-Za-z0-9_]*)\s*[?!]?\s*:", s)
                        if mf:
                            mc = re.search(r'name\s*:\s*["\']([^"\']+)["\']', pending)
                            ecol = mc.group(1).lower() if mc else ""
                            efields.append({
                                "field": mf.group(1),
                                "explicit_column": ecol,
                                "inferred_column": ecol or to_snake(mf.group(1)),
                            })
                    pending = ""
                if efields:
                    entities.append({
                        "class_name": cls_name,
                        "table": tbl,
                        "explicit_table": bool(m_tn),
                        "file": rel,
                        "fields": efields,
                    })
            # TS interfaces / types in backend roots
            for m_if in re.finditer(r"\b(?:interface|type)\s+[A-Z][A-Za-z0-9_]*\s*(?:=\s*)?\{([^}]*)\}", cleaned, re.S):
                for line in m_if.group(1).splitlines():
                    mf = re.match(r"^\s*(?:readonly\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*\??\s*:", line)
                    if mf:
                        record_dto(mf.group(1), rel)

    return entities, dto_fields, dto_locations


# ---------------------------------------------------------------------------
# 4. Frontend Source Field Extractor
# ---------------------------------------------------------------------------

def extract_frontend_fields(
    files: list[Path], root: Path
) -> tuple[set[str], list[tuple[str, str, int, str]]]:
    """Return ``(all_referenced_fields, strict_bound_fields)``.

    ``strict_bound_fields`` lists ``(field_name, rel_path, line_no, kind)`` for
    explicit template/form/API-type bindings where typos or snake/camel drift
    indicate a real contract mismatch.
    """
    all_fields: set[str] = set()
    strict_bound: list[tuple[str, str, int, str]] = []

    prop_re = re.compile(r'<(?:el-table-column|a-table-column|van-field|el-form-item)\b[^>]*\b(?:prop|data-index)\s*=\s*["\']([A-Za-z_][A-Za-z0-9_]*)["\']')
    vmodel_re = re.compile(
        r'\bv-model(?:\.[a-z]+)*\s*=\s*["\'](?:form|formData|editForm|createForm|queryForm|searchForm|model|payload|detail|dialogForm)\.([A-Za-z_][A-Za-z0-9_]*)["\']'
    )
    dot_access_re = re.compile(r"\.([A-Za-z_][A-Za-z0-9_]*)\b")
    obj_key_re = re.compile(r"(?:^|[{,\s])([A-Za-z_][A-Za-z0-9_]*)\s*\??\s*:")
    iface_block_re = re.compile(r"\b(?:interface|type)\s+[A-Z][A-Za-z0-9_]*\s*(?:=\s*)?\{([^}]*)\}", re.S)

    for path in files:
        raw = path.read_text(encoding="utf-8", errors="replace")
        rel = path.relative_to(root).as_posix()
        no_html_c = HTML_COMMENT_RE.sub("", raw)
        cleaned = strip_clik_comments(no_html_c)
        is_api_or_type = bool(re.search(r"(?:^|/)(?:api|apis|types|models|schemas|services)/|(?:Api|Types|Model)\.(?:ts|js)$", rel, re.I))

        for m in dot_access_re.finditer(cleaned):
            all_fields.add(m.group(1))
        for m in obj_key_re.finditer(cleaned):
            all_fields.add(m.group(1))
        for m in re.finditer(r'\b(?:prop|data-index)\s*=\s*["\']([A-Za-z_][A-Za-z0-9_]*)["\']', no_html_c):
            all_fields.add(m.group(1))
        for m in re.finditer(r"\{\s*([^}]+)\s*\}", cleaned):
            for tok in re.findall(r"\b([A-Za-z_][A-Za-z0-9_]*)\b", m.group(1)):
                all_fields.add(tok)

        for lineno, line in enumerate(no_html_c.splitlines(), 1):
            for m in prop_re.finditer(line):
                strict_bound.append((m.group(1), rel, lineno, "table_or_form_prop"))
            for m in vmodel_re.finditer(line):
                strict_bound.append((m.group(1), rel, lineno, "v_model_form_field"))

        if is_api_or_type and path.suffix.lower() in {".ts", ".tsx"}:
            for m_if in iface_block_re.finditer(cleaned):
                base_line = cleaned[:m_if.start()].count("\n") + 1
                for offset, line in enumerate(m_if.group(1).splitlines()):
                    mf = re.match(r"^\s*(?:readonly\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*\??\s*:", line)
                    if mf:
                        strict_bound.append((mf.group(1), rel, base_line + offset, "api_ts_interface"))

    return all_fields, strict_bound


# ---------------------------------------------------------------------------
# 5. Root Discovery & File Collection
# ---------------------------------------------------------------------------

def _iter_files(roots: list[Path], extensions: set[str], *, extra_names: set[str] | None = None) -> list[Path]:
    seen: set[Path] = set()
    out: list[Path] = []
    for base in roots:
        if not base.exists():
            continue
        candidates = [base] if base.is_file() else sorted(base.rglob("*"))
        for p in candidates:
            if not p.is_file():
                continue
            rp = p.resolve()
            if rp in seen:
                continue
            parts = set(p.parts)
            if parts & EXCLUDED_DIRS:
                continue
            if EXCLUDED_FILE_RE.search(p.name):
                continue
            if p.suffix.lower() in extensions or (extra_names and p.name in extra_names):
                seen.add(rp)
                out.append(p)
    return out


def discover_roots(
    root: Path,
    *,
    sql_args: list[str],
    backend_args: list[str],
    frontend_args: list[str],
) -> tuple[list[Path], list[Path], list[Path]]:
    sql_roots: list[Path] = [Path(p) if Path(p).is_absolute() else (root / p) for p in sql_args]
    be_roots: list[Path] = [Path(p) if Path(p).is_absolute() else (root / p) for p in backend_args]
    fe_roots: list[Path] = [Path(p) if Path(p).is_absolute() else (root / p) for p in frontend_args]

    gates_path = root / "docs" / "architecture" / "quality-gates.json"
    if gates_path.is_file() and (not be_roots or not fe_roots):
        try:
            doc = json.loads(gates_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            doc = {}
        for stack in (doc.get("stacks") or []):
            if not isinstance(stack, dict):
                continue
            lang = str(stack.get("language") or "").lower()
            plat = str(stack.get("platform") or "").lower()
            sroot = str(stack.get("root") or "").strip()
            if not sroot:
                continue
            target = root / sroot
            if not target.exists():
                continue
            if plat in {"web", "app", "h5", "mini-program"} or lang in {"javascript"}:
                if not frontend_args:
                    fe_roots.append(target)
            elif lang in {"java", "kotlin", "python", "go"} or plat in {"backend", "server", "api"}:
                if not backend_args:
                    be_roots.append(target)
            elif lang == "typescript":
                # Check whether it looks like frontend or backend
                if (target / "src" / "views").is_dir() or (target / "src" / "pages").is_dir():
                    if not frontend_args:
                        fe_roots.append(target)
                else:
                    if not backend_args:
                        be_roots.append(target)

    layout_path = root / "docs" / "architecture" / "code-layout.json"
    if layout_path.is_file() and (not be_roots or not fe_roots):
        try:
            ldoc = json.loads(layout_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            ldoc = {}
        roots_map = ldoc.get("roots") if isinstance(ldoc, dict) else None
        if isinstance(roots_map, dict):
            for key, val in roots_map.items():
                if not isinstance(val, str) or not val.strip():
                    continue
                target = root / val.strip()
                if not target.exists():
                    continue
                klow = key.lower()
                if any(w in klow for w in ("web", "front", "app", "mobile", "h5", "mini", "ui")):
                    if not frontend_args:
                        fe_roots.append(target)
                elif any(w in klow for w in ("back", "server", "api", "service", "java", "py")):
                    if not backend_args:
                        be_roots.append(target)

    if not be_roots:
        for cand in ("backend", "server", "api", "platform", "src/main"):
            p = root / cand
            if p.exists():
                be_roots.append(p)
    if not fe_roots:
        for cand in ("web", "frontend", "app", "mobile", "client"):
            p = root / cand
            if p.exists():
                fe_roots.append(p)
    if not sql_roots:
        for cand in ("sql", "db", "database", "migrations", "prisma", *be_roots):
            p = cand if isinstance(cand, Path) else (root / cand)
            if p.exists():
                sql_roots.append(p)

    return sql_roots, be_roots, fe_roots


def load_ui_action_fields(ui_actions_csv: Path) -> tuple[set[str], set[str], set[str]]:
    """Return ``(request_fields, response_fields, handlers)`` from ui-actions.csv."""
    req_f: set[str] = set()
    resp_f: set[str] = set()
    handlers: set[str] = set()
    if not ui_actions_csv.is_file():
        return req_f, resp_f, handlers
    with ui_actions_csv.open(newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            if (row.get("action_type") or "").strip().lower() != "api":
                continue
            h = (row.get("handler") or "").strip()
            if h:
                handlers.add(h)
            for col, target in (("request_fields", req_f), ("response_fields", resp_f)):
                raw = (row.get(col) or "").strip()
                if not raw or raw.upper() in {"NONE", "N/A", "-"}:
                    continue
                for part in re.split(r"[;,\s]+", raw):
                    part = part.strip().strip("`")
                    if not part or part.upper() in {"NONE", "N/A"}:
                        continue
                    leaf = part.split(".")[-1].replace("[]", "").strip()
                    if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", leaf) and leaf not in ENVELOPE_FIELDS:
                        target.add(leaf)
    return req_f, resp_f, handlers


def load_slice_owned_prefixes(design_md: Path) -> list[str]:
    if not design_md.is_file():
        return []
    text = design_md.read_text(encoding="utf-8", errors="replace")
    m = re.search(r"###\s+(?:Implementation Slice|实现切片)([\s\S]*?)(?:\n### |\n## |\Z)", text)
    if not m:
        return []
    prefixes: list[str] = []
    for line in m.group(1).splitlines():
        if re.search(r"Owned paths|Integration paths|归属路径|集成路径", line, re.I):
            val = line.split(":", 1)[-1] if ":" in line else line.split("：", 1)[-1]
            for tok in re.split(r"[;,、\s]+", val):
                tok = tok.strip().strip("`").strip("/")
                if not tok or tok.upper().startswith("N/A") or tok in {"+", "none"}:
                    continue
                if "/" in tok:
                    prefixes.append(tok)
    return prefixes


def find_closest_match(name: str, pool: set[str]) -> str:
    nk = norm_key(name)
    for cand in sorted(pool):
        if norm_key(cand) == nk and cand != name:
            return cand
    return ""


def _resolve_entity_table(entity: dict[str, Any], sql_tables: dict[str, set[str]]) -> str:
    tbl = entity["table"]
    if tbl in sql_tables:
        return tbl
    if not entity["explicit_table"]:
        # Match common prefix tables like sys_<tbl>, biz_<tbl>, t_<tbl>
        matches = [t for t in sql_tables if t.endswith("_" + tbl)]
        if len(matches) == 1:
            return matches[0]
    return ""


# ---------------------------------------------------------------------------
# Main Verification Entrypoint
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Validate DB <-> Backend <-> OpenAPI <-> Frontend field consistency.")
    p.add_argument("--change", required=True, help="Change ID.")
    p.add_argument("--root", default=str(ROOT), help="Project root directory.")
    p.add_argument("--design-only", action="store_true", help="Stage 07 mode: verify OpenAPI <-> design.md Field Inventory (& inline SQL).")
    p.add_argument("--sql-root", action="append", default=[], help="Explicit SQL/migration directory or file.")
    p.add_argument("--backend-root", action="append", default=[], help="Explicit backend source directory.")
    p.add_argument("--frontend-root", action="append", default=[], help="Explicit frontend source directory.")
    p.add_argument("--out", default="", help="Override evidence JSON output path.")
    p.add_argument("--independent", action="store_true", help="Stage 09 independent verification mode.")
    p.add_argument("--identity", default="", help="Verifier identity (required with --independent).")
    p.add_argument("--builder-identity", default="", help="Builder identity (required with --independent).")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    change = args.change.strip()
    if not CHANGE_ID_RE.fullmatch(change):
        print(f"ERROR: invalid change-id {change!r}", file=sys.stderr)
        return 2
    if args.independent:
        if not args.identity.strip() or not args.builder_identity.strip():
            print("ERROR: --independent requires --identity and --builder-identity", file=sys.stderr)
            return 2
        if args.identity.strip() == args.builder_identity.strip():
            print("ERROR: --independent verifier identity must differ from --builder-identity", file=sys.stderr)
            return 2

    root = Path(args.root).resolve()
    change_dir = root / "openspec" / "changes" / change
    design_md = change_dir / "design.md"
    design_dir = change_dir / "design"
    openapi_path = change_dir / "api" / "openapi.yaml"
    ui_actions_csv = design_dir / "ui-actions.csv"
    aliases_json = design_dir / "field-aliases.json"

    api_scope_none, openapi_req_fields, openapi_resp_fields = load_openapi_contract_fields(openapi_path)
    openapi_all_fields = openapi_req_fields | openapi_resp_fields
    inv = parse_field_inventory(design_md, aliases_json)

    findings: list[dict[str, Any]] = []

    # ---- Stage 07 Design-Only Mode ----
    if args.design_only:
        if api_scope_none or not openapi_all_fields:
            print("Field consistency design check: N/A (no active HTTP API fields).")
            return 0
        if not design_md.is_file():
            print(f"ERROR: missing design.md: {design_md.relative_to(root)}")
            return 1
        inline_sql_tables = parse_design_inline_sql(design_md)
        all_sql_cols = {col for cols in inline_sql_tables.values() for col in cols}

        if inv["has_table"]:
            for mf, raw_src in inv["missing_source_fields"]:
                findings.append({
                    "layer": "design_field_inventory",
                    "rule": "placeholder_db_source",
                    "field": mf,
                    "message": f"Field Inventory entry {mf!r} has empty/placeholder DB Column / Derived Source ({raw_src!r}); specify table.column or DERIVED(<expr>).",
                })
            if inline_sql_tables:
                for tbl, col, label in inv["db_refs"]:
                    if tbl in inline_sql_tables and col not in inline_sql_tables[tbl]:
                        close = find_closest_match(col, inline_sql_tables[tbl])
                        hint = f" (did you mean {close!r}?)" if close else ""
                        findings.append({
                            "layer": "design_sql_to_inventory",
                            "rule": "db_column_missing_in_design_sql",
                            "table": tbl,
                            "column": col,
                            "message": f"Field Inventory ({label}) references {tbl}.{col}, which is not in design.md SQL table `{tbl}`{hint}.",
                        })

        # Convention-over-configuration: OpenAPI fields matching an inline SQL DDL
        # snake_case column pass automatically; Field Inventory is only required for
        # aliases, DERIVED/REQUEST_ONLY fields, or when no inline SQL DDL covers them.
        doc_norm = {norm_key(f): f for f in inv["documented_api_fields"]}
        sql_norm = {norm_key(c): c for c in all_sql_cols}
        unmapped: list[str] = []
        convention_matched = 0
        for af in sorted(openapi_all_fields):
            if af in inv["documented_api_fields"]:
                continue
            if to_snake(af) in all_sql_cols or af.lower() in all_sql_cols:
                convention_matched += 1
                continue
            unmapped.append(af)

        if unmapped:
            if not inv["has_table"] and not inline_sql_tables:
                findings.append({
                    "layer": "design_field_inventory",
                    "rule": "missing_field_inventory_table",
                    "message": (
                        "design.md has neither inline SQL DDL nor a Field Inventory table mapping OpenAPI fields "
                        "to DB columns or DERIVED sources (add ```sql CREATE TABLE ...``` and/or a Field Inventory "
                        "table for aliases/DERIVED/REQUEST_ONLY fields)"
                    ),
                })
            else:
                for af in unmapped:
                    suggestion = doc_norm.get(norm_key(af)) or sql_norm.get(norm_key(af))
                    hint = f" (did you mean {suggestion!r} vs {af!r}?)" if suggestion else ""
                    findings.append({
                        "layer": "design_field_inventory",
                        "rule": "openapi_field_missing_from_inventory",
                        "field": af,
                        "message": (
                            f"OpenAPI field {af!r} matches no inline SQL DDL column (snake_case `{to_snake(af)}`) "
                            f"and is not documented in design.md Field Inventory{hint}; "
                            "add the SQL column or bind it in Field Inventory to `table.column` / `DERIVED(...)` / `REQUEST_ONLY`."
                        ),
                    })

        if findings:
            for item in findings:
                print(f"ERROR [{item['layer']}]: {item['message']}")
            print(f"Field consistency design check FAILED: {len(findings)} issue(s).")
            return 1
        print(
            f"Field consistency design check PASSED: {len(openapi_all_fields)} OpenAPI field(s) verified "
            f"({convention_matched} via inline SQL convention, {len(openapi_all_fields) - convention_matched} via Field Inventory)."
        )
        return 0

    # ---- Stage 08 / 09 Full Source Code Mode ----
    sql_roots, be_roots, fe_roots = discover_roots(
        root,
        sql_args=args.sql_root,
        backend_args=args.backend_root,
        frontend_args=args.frontend_root,
    )
    sql_files = _iter_files(sql_roots, SQL_EXTENSIONS, extra_names={"schema.prisma"})
    be_files = _iter_files(be_roots, BACKEND_EXTENSIONS)
    fe_files = _iter_files(fe_roots, FRONTEND_EXTENSIONS)

    sql_tables: dict[str, set[str]] = {}
    for sf in sql_files:
        txt = sf.read_text(encoding="utf-8", errors="replace")
        if sf.name == "schema.prisma":
            parse_prisma_text(txt, sql_tables)
        else:
            parse_sql_text(txt, sql_tables)

    entities, dto_fields, _dto_locs = extract_backend_entities_and_dtos(be_files, root)
    fe_all_fields, fe_strict_bound = extract_frontend_fields(fe_files, root)
    ui_req_fields, ui_resp_fields, _ui_handlers = load_ui_action_fields(ui_actions_csv)
    slice_prefixes = load_slice_owned_prefixes(design_md)

    # Layer 1: DB Schema <-> Backend Entities & Field Inventory
    checked_entities = 0
    if sql_tables:
        for ent in entities:
            resolved_tbl = _resolve_entity_table(ent, sql_tables)
            if not resolved_tbl:
                if ent["explicit_table"]:
                    findings.append({
                        "layer": "db_to_backend",
                        "rule": "sql_table_missing_for_entity",
                        "file": ent["file"],
                        "entity": ent["class_name"],
                        "table": ent["table"],
                        "message": (
                            f"Backend entity {ent['class_name']} ({ent['file']}) maps to table `{ent['table']}`, "
                            "which was not found in scanned SQL/Prisma migrations."
                        ),
                    })
                continue
            checked_entities += 1
            table_cols = sql_tables[resolved_tbl]
            for fobj in ent["fields"]:
                fname = fobj["field"]
                if fname in inv["derived_fields"] or to_snake(fname) in inv["derived_fields"]:
                    continue
                candidates = {fobj["inferred_column"], fname.lower()}
                if fobj["explicit_column"]:
                    candidates = {fobj["explicit_column"]}
                if fname in inv["backend_to_db"]:
                    candidates |= inv["backend_to_db"][fname]
                if not (candidates & table_cols):
                    close = find_closest_match(fobj["inferred_column"], table_cols)
                    hint = f" (did you mean column {close!r}?)" if close else ""
                    findings.append({
                        "layer": "db_to_backend",
                        "rule": "db_column_missing_for_entity_field",
                        "file": ent["file"],
                        "entity": ent["class_name"],
                        "field": fname,
                        "table": resolved_tbl,
                        "expected_column": fobj["inferred_column"],
                        "message": (
                            f"Backend entity {ent['class_name']}.{fname} ({ent['file']}) expects column "
                            f"`{resolved_tbl}.{fobj['inferred_column']}`, not found in SQL DDL{hint}. "
                            "Add the migration column, annotate @TableField/@Column, or mark @Transient / DERIVED."
                        ),
                    })

        # Also validate explicit table.column refs from Field Inventory against actual SQL DDL
        for tbl, col, label in inv["db_refs"]:
            if tbl in sql_tables and col not in sql_tables[tbl]:
                close = find_closest_match(col, sql_tables[tbl])
                hint = f" (did you mean {close!r}?)" if close else ""
                findings.append({
                    "layer": "db_to_backend",
                    "rule": "db_column_missing_for_field_inventory",
                    "table": tbl,
                    "column": col,
                    "message": f"Field Inventory ({label}) references `{tbl}.{col}`, which does not exist in SQL DDL{hint}.",
                })

    # Layer 2: OpenAPI <-> Backend DTO/VO/Record
    checked_openapi_be = 0
    if not api_scope_none and openapi_all_fields and be_files and dto_fields:
        for af in sorted(openapi_all_fields):
            checked_openapi_be += 1
            allowed_be = {af} | set(inv["api_to_backend"].get(af, set()))
            if not (allowed_be & dto_fields):
                close = find_closest_match(af, dto_fields)
                hint = f" (found {close!r} in backend DTO — casing/naming drift!)" if close else ""
                findings.append({
                    "layer": "openapi_to_backend_dto",
                    "rule": "backend_dto_missing_openapi_field",
                    "field": af,
                    "message": (
                        f"OpenAPI field {af!r} is missing from backend DTO/VO/Record models{hint}. "
                        "Align backend DTO property name or add @JsonProperty / alias."
                    ),
                })

    # Layer 3: OpenAPI / ui-actions.csv <-> Frontend Source
    checked_fe_fields = 0
    if not api_scope_none and openapi_all_fields and fe_files:
        ui_contract_fields = (ui_req_fields | ui_resp_fields) & openapi_all_fields
        for uf in sorted(ui_contract_fields):
            checked_fe_fields += 1
            allowed_fe = {uf} | set(inv["api_to_frontend"].get(uf, set()))
            if not (allowed_fe & fe_all_fields):
                close = find_closest_match(uf, fe_all_fields)
                hint = f" (found {close!r} in frontend code — naming/casing drift!)" if close else ""
                findings.append({
                    "layer": "openapi_to_frontend",
                    "rule": "frontend_missing_contract_field",
                    "field": uf,
                    "message": (
                        f"Contracted UI field {uf!r} (from ui-actions.csv / openapi.yaml) was not found in frontend source{hint}."
                    ),
                })

        # Reverse drift check on explicit frontend table/form/API-type bindings
        openapi_norm_map = {norm_key(f): f for f in openapi_all_fields}
        allowed_exact = openapi_all_fields | ENVELOPE_FIELDS | UI_ONLY_ALLOWLIST | inv["frontend_aliases"]
        seen_drift: set[tuple[str, str]] = set()
        for fname, rel, lineno, kind in fe_strict_bound:
            if fname in allowed_exact:
                continue
            # 1) Exact case/snake_case collision with any OpenAPI field -> ALWAYS a drift bug!
            collided = openapi_norm_map.get(norm_key(fname))
            if collided and collided != fname:
                key = (rel, fname)
                if key not in seen_drift:
                    seen_drift.add(key)
                    findings.append({
                        "layer": "openapi_to_frontend",
                        "rule": "frontend_field_naming_drift",
                        "file": rel,
                        "line": lineno,
                        "field": fname,
                        "expected": collided,
                        "message": (
                            f"Frontend {kind} at {rel}:{lineno} uses {fname!r}, which drifts from "
                            f"OpenAPI/backend contract field {collided!r}."
                        ),
                    })
                continue
            # 2) For Change-owned frontend files (or when no slice filter and <= 20 frontend files),
            # flag undeclared table prop / form v-model fields not in OpenAPI or aliases
            in_scope = (
                any(rel.startswith(p) for p in slice_prefixes)
                if slice_prefixes
                else (len(fe_files) <= 20)
            )
            if in_scope and kind in {"table_or_form_prop", "v_model_form_field"}:
                key = (rel, fname)
                if key not in seen_drift:
                    seen_drift.add(key)
                    findings.append({
                        "layer": "openapi_to_frontend",
                        "rule": "frontend_undeclared_contract_field",
                        "file": rel,
                        "line": lineno,
                        "field": fname,
                        "message": (
                            f"Frontend {kind} at {rel}:{lineno} binds {fname!r}, which is not declared in "
                            "api/openapi.yaml or design.md Field Inventory aliases."
                        ),
                    })

    applicable = bool((sql_tables and (entities or inv["db_refs"])) or (not api_scope_none and openapi_all_fields and (be_files or fe_files)))
    verdict = "N/A" if not applicable else ("FAIL" if findings else "PASS")

    ev_default = (
        design_dir / "evidence" / ("independent-field-consistency-check.json" if args.independent else "field-consistency-check.json")
    )
    out_path = Path(args.out) if args.out else ev_default
    out_path.parent.mkdir(parents=True, exist_ok=True)
    payload: dict[str, Any] = {
        "schema_version": "1.0",
        "change_id": change,
        "independent": bool(args.independent),
        "checked_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "verdict": verdict,
        "summary": {
            "sql_tables": len(sql_tables),
            "entities_checked": checked_entities,
            "openapi_fields_checked_backend": checked_openapi_be,
            "ui_contract_fields_checked_frontend": checked_fe_fields,
            "finding_count": len(findings),
        },
        "findings": findings,
    }
    if args.independent:
        payload["verifier_identity"] = args.identity.strip()
        payload["builder_identity"] = args.builder_identity.strip()
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if findings:
        for item in findings:
            print(f"ERROR [{item['layer']}]: {item['message']}")
        print(f"Field consistency check FAILED ({len(findings)} finding(s)); evidence: {out_path.relative_to(root).as_posix()}")
        return 1
    print(
        f"Field consistency check {verdict}: "
        f"sql_tables={len(sql_tables)}, entities={checked_entities}, "
        f"openapi_backend={checked_openapi_be}, frontend={checked_fe_fields}; "
        f"evidence: {out_path.relative_to(root).as_posix()}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
