"""Pure parsers extracted from check-field-consistency.py (SQL/Prisma/Markdown/OpenAPI)."""
from __future__ import annotations

import importlib.util
import json
import re
import sys
from pathlib import Path
from typing import Any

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


