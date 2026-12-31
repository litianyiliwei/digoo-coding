"""Pure-stdlib OpenAPI contract loader & field-level 2xx response schema validator."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from digoo.domain import Diagnostic, Severity

ENVELOPE_FIELDS = frozenset({"code", "msg", "message", "ok", "success", "timestamp", "traceId", "requestId", "data"})
QUERY_ENVELOPE_PARAMS = frozenset(
    {
        "page",
        "pageNo",
        "pageNum",
        "pageSize",
        "size",
        "perPage",
        "limit",
        "offset",
        "cursor",
        "sort",
        "sortBy",
        "sortOrder",
        "sortDir",
        "order",
        "orderBy",
    }
)
VALID_QUERY_STYLES = frozenset({"form", "spaceDelimited", "pipeDelimited", "deepObject"})
HTTP_METHODS = frozenset({"get", "post", "put", "patch", "delete"})


def find_openapi_file(root: Path, change_id: str) -> Path | None:
    api_dir = Path(root) / "changes" / change_id / "api"
    for name in ("openapi.json", "openapi.yaml", "openapi.yml"):
        p = api_dir / name
        if p.is_file():
            return p
    return None


def _strip_yaml_comment(line: str) -> str:
    """Strip inline `# ...` comments outside single/double quotes."""
    in_single = False
    in_double = False
    for idx, ch in enumerate(line):
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == "#" and not in_single and not in_double:
            if idx == 0 or line[idx - 1].isspace():
                return line[:idx].rstrip()
    return line.rstrip()


def _parse_yaml_scalar(val: str) -> Any:
    v = val.strip()
    if v in ("{}", "[]"):
        return {} if v == "{}" else []
    if v.lower() == "true":
        return True
    if v.lower() == "false":
        return False
    if v.lower() in ("null", "~"):
        return None
    if v.startswith("[") and v.endswith("]"):
        return [_parse_yaml_scalar(x) for x in v[1:-1].split(",") if x.strip()]
    if (v.startswith('"') and v.endswith('"')) or (v.startswith("'") and v.endswith("'")):
        return v[1:-1]
    if v.lstrip("-").isdigit() and v not in ("", "-"):
        return int(v)
    return v


def _split_yaml_kv(text: str) -> tuple[str, str] | None:
    """Split `key: value` on the first colon outside quotes."""
    in_single = False
    in_double = False
    for idx, ch in enumerate(text):
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == ":" and not in_single and not in_double:
            if idx + 1 == len(text) or text[idx + 1].isspace():
                return text[:idx].strip().strip("'\""), text[idx + 1 :].strip()
    return None


def _parse_minimal_yaml(text: str) -> Any:
    """Zero-dep YAML subset parser supporting nested mappings, block lists, and inline values."""
    stripped = text.strip()
    if not stripped:
        return {}
    if stripped.startswith("{"):
        return json.loads(stripped)

    lines: list[tuple[int, str]] = []
    for raw_line in text.splitlines():
        cleaned = _strip_yaml_comment(raw_line)
        if not cleaned.strip():
            continue
        indent = len(cleaned) - len(cleaned.lstrip(" "))
        lines.append((indent, cleaned.strip()))

    def parse_block(idx: int, min_indent: int) -> tuple[Any, int]:
        if idx >= len(lines):
            return {}, idx
        cur_indent, cur_text = lines[idx]
        if cur_text == "-" or cur_text.startswith("- "):
            items: list[Any] = []
            while idx < len(lines):
                ind, txt = lines[idx]
                if ind < min_indent or not (txt == "-" or txt.startswith("- ")):
                    break
                rest = txt[1:].strip()
                idx += 1
                if not rest:
                    if idx < len(lines) and lines[idx][0] > ind:
                        child, idx = parse_block(idx, lines[idx][0])
                        items.append(child)
                    else:
                        items.append(None)
                else:
                    kv = _split_yaml_kv(rest)
                    if kv is not None:
                        k, v = kv
                        item_map: dict[str, Any] = {}
                        if not v:
                            if idx < len(lines) and lines[idx][0] > ind:
                                child, idx = parse_block(idx, lines[idx][0])
                                item_map[k] = child
                            else:
                                item_map[k] = {}
                        else:
                            item_map[k] = _parse_yaml_scalar(v)
                        # Consume sibling keys belonging to this list-item mapping
                        if idx < len(lines) and lines[idx][0] > ind and not (
                            lines[idx][1] == "-" or lines[idx][1].startswith("- ")
                        ):
                            sibling_indent = lines[idx][0]
                            more, idx = parse_block(idx, sibling_indent)
                            if isinstance(more, dict):
                                item_map.update(more)
                        items.append(item_map)
                    else:
                        items.append(_parse_yaml_scalar(rest))
            return items, idx

        mapping: dict[str, Any] = {}
        while idx < len(lines):
            ind, txt = lines[idx]
            if ind < min_indent or txt == "-" or txt.startswith("- "):
                break
            kv = _split_yaml_kv(txt)
            if kv is None:
                idx += 1
                continue
            k, v = kv
            idx += 1
            if not v:
                if idx < len(lines) and lines[idx][0] > ind:
                    child, idx = parse_block(idx, lines[idx][0])
                    mapping[k] = child
                elif idx < len(lines) and lines[idx][0] == ind and (
                    lines[idx][1] == "-" or lines[idx][1].startswith("- ")
                ):
                    child, idx = parse_block(idx, ind)
                    mapping[k] = child
                else:
                    mapping[k] = {}
            else:
                mapping[k] = _parse_yaml_scalar(v)
        return mapping, idx

    result, _ = parse_block(0, lines[0][0]) if lines else ({}, 0)
    return result


def load_openapi_doc(path: Path) -> dict[str, Any]:
    raw = path.read_text(encoding="utf-8")
    if path.suffix.lower() == ".json":
        data = json.loads(raw)
    else:
        data = _parse_minimal_yaml(raw)
    if not isinstance(data, dict):
        raise ValueError(f"OpenAPI top-level document must be an object: {path}")
    return data


def _resolve_ref(doc: dict[str, Any], schema: Any, seen: set[str] | None = None) -> dict[str, Any]:
    if not isinstance(schema, dict):
        return {}
    ref = schema.get("$ref")
    if not isinstance(ref, str) or not ref.startswith("#/"):
        return schema
    visited = set(seen or ())
    if ref in visited:
        return {}
    visited.add(ref)
    cur: Any = doc
    for part in ref[2:].split("/"):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return {}
    return _resolve_ref(doc, cur, visited)


def _extract_leaf_fields(doc: dict[str, Any], schema: Any, *, depth: int = 0) -> tuple[set[str], list[str]]:
    """Return `(leaf_field_names, untyped_schema_errors)` for a JSON schema node."""
    if depth > 12:
        return set(), []
    resolved = _resolve_ref(doc, schema)
    if not resolved:
        return set(), ["empty or unresolvable schema"]

    stype = str(resolved.get("type") or "")
    props = resolved.get("properties")
    if stype == "array":
        items = resolved.get("items")
        if not isinstance(items, dict) or not items:
            return set(), ["array schema has untyped items"]
        return _extract_leaf_fields(doc, items, depth=depth + 1)

    if stype == "object" or isinstance(props, dict):
        if not isinstance(props, dict) or not props:
            return set(), ["object schema lacks field-level properties"]
        fields: set[str] = set()
        errs: list[str] = []
        for fname, fschema in props.items():
            fres = _resolve_ref(doc, fschema)
            ftype = str(fres.get("type") or "")
            if fname == "data" and (ftype == "object" or isinstance(fres.get("properties"), dict) or ftype == "array"):
                sub_f, sub_e = _extract_leaf_fields(doc, fres, depth=depth + 1)
                fields.update(sub_f)
                errs.extend(f"data.{e}" for e in sub_e)
            elif ftype == "object" or isinstance(fres.get("properties"), dict):
                sub_f, sub_e = _extract_leaf_fields(doc, fres, depth=depth + 1)
                if not sub_f and sub_e:
                    errs.extend(f"{fname}: {e}" for e in sub_e)
                fields.update(sub_f)
            elif ftype == "array":
                sub_f, sub_e = _extract_leaf_fields(doc, fres, depth=depth + 1)
                errs.extend(f"{fname}[]: {e}" for e in sub_e)
                if sub_f:
                    fields.update(sub_f)
                else:
                    fields.add(fname)
            else:
                fields.add(fname)
        return fields, errs

    if stype in ("string", "integer", "number", "boolean"):
        return set(), []
    return set(), [f"untyped schema node (missing type/properties): {resolved}"]


def _validate_enum_nodes(
    doc: dict[str, Any],
    schema: Any,
    location: str,
    rel: str,
    diags: list[Diagnostic],
    *,
    depth: int = 0,
) -> None:
    """Validate that declared `enum` arrays are non-empty and duplicate-free."""
    if depth > 12:
        return
    resolved = _resolve_ref(doc, schema)
    if not resolved:
        return
    if "enum" in resolved:
        enum_vals = resolved.get("enum")
        if not isinstance(enum_vals, list) or not enum_vals:
            diags.append(
                Diagnostic(
                    "OPENAPI_INVALID_ENUM",
                    Severity.ERROR,
                    f"{location}: `enum` must be a non-empty array of allowed values.",
                    path=rel,
                    fix_hint="Declare all allowed closed-set enum values or remove `enum` and annotate a dynamic dictionary source.",
                )
            )
        else:
            seen: set[tuple[str, str]] = set()
            dups: list[str] = []
            for v in enum_vals:
                key = (type(v).__name__, json.dumps(v, sort_keys=True, ensure_ascii=False))
                if key in seen:
                    dups.append(repr(v))
                seen.add(key)
            if dups:
                diags.append(
                    Diagnostic(
                        "OPENAPI_INVALID_ENUM",
                        Severity.ERROR,
                        f"{location}: `enum` contains duplicate value(s): {', '.join(dups)}.",
                        path=rel,
                        fix_hint="Remove duplicate values from the OpenAPI `enum` list.",
                    )
                )
    stype = str(resolved.get("type") or "")
    if stype == "array" or isinstance(resolved.get("items"), dict):
        _validate_enum_nodes(doc, resolved.get("items"), f"{location}[]", rel, diags, depth=depth + 1)
    props = resolved.get("properties")
    if isinstance(props, dict):
        for fname, fschema in props.items():
            _validate_enum_nodes(doc, fschema, f"{location}.{fname}", rel, diags, depth=depth + 1)


def _collect_operation_parameters(
    doc: dict[str, Any],
    path_item: dict[str, Any],
    op: dict[str, Any],
) -> list[dict[str, Any]]:
    """Merge path-item and operation parameters (operation overrides matching `(in, name)`)."""
    merged: dict[tuple[str, str], dict[str, Any]] = {}
    order: list[tuple[str, str]] = []
    for source in (path_item.get("parameters"), op.get("parameters")):
        if not isinstance(source, list):
            continue
        for raw_param in source:
            param = _resolve_ref(doc, raw_param)
            if not param:
                continue
            pname = str(param.get("name") or "").strip()
            pin = str(param.get("in") or "").strip().lower()
            if not pname or not pin:
                continue
            key = (pin, pname)
            if key not in merged:
                order.append(key)
            merged[key] = param
    return [merged[k] for k in order]


def validate_openapi_contract(path: Path) -> tuple[list[Diagnostic], dict[str, dict[str, set[str]]]]:
    """Validate field-level 2xx JSON responses, parameter serialization/enums, and extract fields per operation."""
    rel = path.name
    try:
        doc = load_openapi_doc(path)
    except Exception as exc:
        return [Diagnostic("OPENAPI_PARSE", Severity.ERROR, str(exc), path=rel)], {}

    if str(doc.get("x-api-scope") or "").lower() == "none":
        return [], {}

    paths_obj = doc.get("paths")
    if not isinstance(paths_obj, dict) or not paths_obj:
        return [Diagnostic("OPENAPI_NO_PATHS", Severity.ERROR, "OpenAPI document declares no paths", path=rel)], {}

    diags: list[Diagnostic] = []
    operations: dict[str, dict[str, set[str]]] = {}

    for url_path, path_item in paths_obj.items():
        if not isinstance(path_item, dict):
            continue
        for method, op in path_item.items():
            if method.lower() not in HTTP_METHODS or not isinstance(op, dict):
                continue
            op_id = str(op.get("operationId") or f"{method.upper()} {url_path}")
            req_fields: set[str] = set()
            query_fields: set[str] = set()
            resp_fields: set[str] = set()

            for param in _collect_operation_parameters(doc, path_item, op):
                pname = str(param.get("name") or "").strip()
                pin = str(param.get("in") or "").strip().lower()
                if pin == "query" and pname not in ENVELOPE_FIELDS:
                    query_fields.add(pname)
                pschema_raw = param.get("schema")
                pschema = _resolve_ref(doc, pschema_raw) if pschema_raw is not None else {}
                if pschema:
                    _validate_enum_nodes(doc, pschema, f"{op_id} {pin}.{pname}", rel, diags)
                ptype = str(pschema.get("type") or "")
                if pin == "query" and "style" in param:
                    pstyle = str(param.get("style") or "").strip()
                    if pstyle not in VALID_QUERY_STYLES:
                        diags.append(
                            Diagnostic(
                                "OPENAPI_PARAM_STYLE_INVALID",
                                Severity.ERROR,
                                f"{op_id} query parameter {pname!r} has invalid style {param.get('style')!r} (expected one of: {', '.join(sorted(VALID_QUERY_STYLES))}).",
                                path=rel,
                                fix_hint="Set `style` to a valid OpenAPI 3 query style (typically `'form'`).",
                            )
                        )
                if ptype == "array" and pin in ("query", "path"):
                    items_raw = pschema.get("items")
                    items = _resolve_ref(doc, items_raw) if isinstance(items_raw, dict) else {}
                    if not items or not (items.get("type") or items.get("enum") or isinstance(items.get("properties"), dict)):
                        diags.append(
                            Diagnostic(
                                "OPENAPI_UNTYPED_PARAMETER",
                                Severity.ERROR,
                                f"{op_id} {pin} array parameter {pname!r} has missing or untyped `items` schema.",
                                path=rel,
                                fix_hint="Declare concrete `items.type` (and `items.enum` for closed sets) on array parameters.",
                            )
                        )
                if pin == "query" and ptype == "array":
                    has_style = isinstance(param.get("style"), str) and bool(str(param.get("style") or "").strip())
                    has_explode = isinstance(param.get("explode"), bool)
                    if not (has_style and has_explode):
                        missing = []
                        if not has_style:
                            missing.append("style")
                        if not has_explode:
                            missing.append("explode (boolean)")
                        diags.append(
                            Diagnostic(
                                "OPENAPI_ARRAY_PARAM_STYLE_MISSING",
                                Severity.ERROR,
                                f"{op_id} query array parameter {pname!r} must explicitly declare {' and '.join(missing)}.",
                                path=rel,
                                fix_hint="Add explicit `style: \"form\"` and `explode: true` (or matching serialization contract) so clients, generators, and backend parsers do not rely on implicit defaults.",
                            )
                        )

            req_body = op.get("requestBody")
            if isinstance(req_body, dict):
                jschema = (((req_body.get("content") or {}).get("application/json") or {}).get("schema"))
                if jschema is not None:
                    _validate_enum_nodes(doc, jschema, f"{op_id} requestBody", rel, diags)
                    rf, rerrs = _extract_leaf_fields(doc, jschema)
                    req_fields.update(f for f in rf if f not in ENVELOPE_FIELDS)
                    for e in rerrs:
                        diags.append(
                            Diagnostic(
                                "OPENAPI_UNTYPED_REQUEST",
                                Severity.ERROR,
                                f"{op_id} requestBody: {e}",
                                path=rel,
                                fix_hint="Declare concrete field-level properties in OpenAPI requestBody schema.",
                            )
                        )

            responses = op.get("responses") or {}
            has_2xx = False
            for status_code, resp in responses.items():
                if not str(status_code).startswith("2") or not isinstance(resp, dict):
                    continue
                has_2xx = True
                if str(status_code) == "204":
                    continue
                content = resp.get("content") or {}
                jschema = (content.get("application/json") or {}).get("schema")
                if jschema is None:
                    diags.append(
                        Diagnostic(
                            "OPENAPI_MISSING_RESPONSE_SCHEMA",
                            Severity.ERROR,
                            f"{op_id} HTTP {status_code} missing application/json schema",
                            path=rel,
                        )
                    )
                    continue
                _validate_enum_nodes(doc, jschema, f"{op_id} HTTP {status_code}", rel, diags)
                sf, serrs = _extract_leaf_fields(doc, jschema)
                resp_fields.update(f for f in sf if f not in ENVELOPE_FIELDS)
                for e in serrs:
                    diags.append(
                        Diagnostic(
                            "OPENAPI_UNTYPED_RESPONSE",
                            Severity.ERROR,
                            f"{op_id} HTTP {status_code}: {e}",
                            path=rel,
                            fix_hint="Replace untyped object/data schema with concrete field-level properties.",
                        )
                    )

            if not has_2xx:
                diags.append(
                    Diagnostic("OPENAPI_NO_2XX", Severity.ERROR, f"{op_id} declares no 2xx response", path=rel)
                )

            operations[op_id] = {"request": req_fields, "query": query_fields, "response": resp_fields}

    return diags, operations


def extract_operation_query_specs(
    path: Path,
    *,
    doc: dict[str, Any] | None = None,
) -> dict[str, dict[str, dict[str, Any]]]:
    """Extract compact per-operation query parameter specs (type, enum, style, explode, required).

    Returns ``{operationId: {param_name: {...}}}`` while skipping pure response envelope keys.
    Pagination/sort keys from ``QUERY_ENVELOPE_PARAMS`` are annotated with ``envelope: True``.
    """
    if doc is None:
        try:
            doc = load_openapi_doc(path)
        except Exception:
            return {}
    if str(doc.get("x-api-scope") or "").lower() == "none":
        return {}
    paths_obj = doc.get("paths")
    if not isinstance(paths_obj, dict):
        return {}

    out: dict[str, dict[str, dict[str, Any]]] = {}
    for url_path, path_item in paths_obj.items():
        if not isinstance(path_item, dict):
            continue
        for method, op in path_item.items():
            if method.lower() not in HTTP_METHODS or not isinstance(op, dict):
                continue
            op_id = str(op.get("operationId") or f"{method.upper()} {url_path}")
            params_map: dict[str, dict[str, Any]] = {}
            for param in _collect_operation_parameters(doc, path_item, op):
                pname = str(param.get("name") or "").strip()
                pin = str(param.get("in") or "").strip().lower()
                if pin != "query" or not pname or pname in ENVELOPE_FIELDS:
                    continue
                pschema_raw = param.get("schema")
                pschema = _resolve_ref(doc, pschema_raw) if pschema_raw is not None else {}
                spec_entry: dict[str, Any] = {}
                ptype = str(pschema.get("type") or "").strip()
                if ptype:
                    spec_entry["type"] = ptype
                if isinstance(pschema.get("enum"), list) and pschema["enum"]:
                    spec_entry["enum"] = list(pschema["enum"])
                if ptype == "array":
                    items_raw = pschema.get("items")
                    items = _resolve_ref(doc, items_raw) if isinstance(items_raw, dict) else {}
                    if items.get("type"):
                        spec_entry["items_type"] = str(items["type"])
                    if isinstance(items.get("enum"), list) and items["enum"]:
                        spec_entry["items_enum"] = list(items["enum"])
                    if param.get("style"):
                        spec_entry["style"] = str(param["style"])
                    if isinstance(param.get("explode"), bool):
                        spec_entry["explode"] = param["explode"]
                if param.get("required") is True:
                    spec_entry["required"] = True
                if pname in QUERY_ENVELOPE_PARAMS:
                    spec_entry["envelope"] = True
                params_map[pname] = spec_entry
            if params_map:
                out[op_id] = params_map
    return out


def extract_all_operation_summaries(
    path: Path,
    *,
    doc: dict[str, Any] | None = None,
) -> list[dict[str, str]]:
    """Return a compact index of all OpenAPI operations (`operation_id`, `method`, `path`, optional `summary`)."""
    if doc is None:
        try:
            doc = load_openapi_doc(path)
        except Exception:
            return []
    if str(doc.get("x-api-scope") or "").lower() == "none":
        return []
    paths_obj = doc.get("paths")
    if not isinstance(paths_obj, dict):
        return []
    out: list[dict[str, str]] = []
    for url_path, path_item in paths_obj.items():
        if not isinstance(path_item, dict):
            continue
        for method, op in path_item.items():
            if method.lower() not in HTTP_METHODS or not isinstance(op, dict):
                continue
            entry: dict[str, str] = {
                "operation_id": str(op.get("operationId") or f"{method.upper()} {url_path}"),
                "method": method.upper(),
                "path": str(url_path),
            }
            summ = str(op.get("summary") or "").strip()
            if summ:
                entry["summary"] = summ
            out.append(entry)
    return out


def _compact_scalar_example(val: Any, limit: int = 60) -> Any | None:
    if isinstance(val, (bool, int, float)):
        return val
    if isinstance(val, str):
        s = " ".join(val.split())
        if not s:
            return None
        return s[:limit] + ("..." if len(s) > limit else "")
    return None


def _compact_text(val: Any, limit: int) -> str:
    s = " ".join(str(val or "").split())
    if not s:
        return ""
    return s[:limit] + ("..." if len(s) > limit else "")


def _compact_schema_subset(
    doc: dict[str, Any],
    schema: Any,
    *,
    depth: int = 0,
    seen_refs: frozenset[str] = frozenset(),
) -> dict[str, Any]:
    """Return a faithful, compact JSON Schema subset preserving types, required, enums, metadata, and nesting."""
    if depth > 6 or not isinstance(schema, dict):
        return {}
    next_seen = seen_refs
    ref = schema.get("$ref")
    if isinstance(ref, str) and ref.startswith("#/"):
        if ref in seen_refs:
            return {"$ref_cycle": ref.rsplit("/", 1)[-1]}
        next_seen = seen_refs | {ref}
    resolved = _resolve_ref(doc, schema)
    if not resolved:
        return {}

    out: dict[str, Any] = {}
    for key in (
        "type",
        "format",
        "nullable",
        "minLength",
        "maxLength",
        "minimum",
        "maximum",
        "pattern",
        "readOnly",
        "writeOnly",
    ):
        if key in resolved and resolved[key] is not None:
            out[key] = resolved[key]
    title = _compact_text(resolved.get("title"), 60)
    if title:
        out["title"] = title
    desc = _compact_text(resolved.get("description"), 120)
    if desc:
        out["description"] = desc
    ex = _compact_scalar_example(resolved.get("example"))
    if ex is not None:
        out["example"] = ex
    if isinstance(resolved.get("enum"), list) and resolved["enum"]:
        out["enum"] = list(resolved["enum"])
    if isinstance(resolved.get("required"), list) and resolved["required"]:
        out["required"] = [str(r) for r in resolved["required"]]
    if "additionalProperties" in resolved:
        ap = resolved["additionalProperties"]
        if isinstance(ap, bool):
            out["additionalProperties"] = ap
        elif isinstance(ap, dict):
            sub_ap = _compact_schema_subset(doc, ap, depth=depth + 1, seen_refs=next_seen)
            if sub_ap:
                out["additionalProperties"] = sub_ap
    for comb in ("oneOf", "anyOf", "allOf"):
        raw_list = resolved.get(comb)
        if isinstance(raw_list, list) and raw_list:
            compacted = [
                c
                for c in (_compact_schema_subset(doc, item, depth=depth + 1, seen_refs=next_seen) for item in raw_list)
                if c
            ]
            if compacted:
                out[comb] = compacted
    props = resolved.get("properties")
    if isinstance(props, dict) and props:
        out["properties"] = {
            str(k): _compact_schema_subset(doc, v, depth=depth + 1, seen_refs=next_seen)
            for k, v in props.items()
        }
    items = resolved.get("items")
    if isinstance(items, dict):
        sub_items = _compact_schema_subset(doc, items, depth=depth + 1, seen_refs=next_seen)
        if sub_items:
            out["items"] = sub_items
    if "default" in resolved and resolved["default"] is not None:
        out["default"] = resolved["default"]
    return out


def slice_openapi_operation(
    path: Path,
    op_id: str,
    *,
    doc: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Extract a faithful, self-contained contract slice for one `operationId` (resolving `$ref`).

    Preserves query/path/header parameter schemas (including descriptions/examples/item constraints),
    request/response JSON Schema subsets (types, required, nested properties, body enums, items,
    additionalProperties, descriptions), non-2xx error response schemas, and security requirements.
    """
    target_id = str(op_id or "").strip()
    if not target_id:
        return None
    if doc is None:
        try:
            doc = load_openapi_doc(path)
        except Exception:
            return None
    if str(doc.get("x-api-scope") or "").lower() == "none":
        return None
    paths_obj = doc.get("paths")
    if not isinstance(paths_obj, dict):
        return None

    doc_security = doc.get("security") if isinstance(doc.get("security"), list) else None

    for url_path, path_item in paths_obj.items():
        if not isinstance(path_item, dict):
            continue
        for method, op in path_item.items():
            if method.lower() not in HTTP_METHODS or not isinstance(op, dict):
                continue
            cur_id = str(op.get("operationId") or f"{method.upper()} {url_path}")
            if cur_id != target_id:
                continue

            params_out: list[dict[str, Any]] = []
            for param in _collect_operation_parameters(doc, path_item, op):
                pname = str(param.get("name") or "").strip()
                pin = str(param.get("in") or "").strip().lower()
                if not pname or not pin:
                    continue
                pschema_raw = param.get("schema")
                pschema = _resolve_ref(doc, pschema_raw) if pschema_raw is not None else {}
                pentry: dict[str, Any] = {"name": pname, "in": pin}
                if param.get("required") is True:
                    pentry["required"] = True
                ptype = str(pschema.get("type") or "").strip()
                if ptype:
                    pentry["type"] = ptype
                if pschema.get("format"):
                    pentry["format"] = str(pschema["format"])
                if isinstance(pschema.get("enum"), list) and pschema["enum"]:
                    pentry["enum"] = list(pschema["enum"])
                if "default" in pschema and pschema["default"] is not None:
                    pentry["default"] = pschema["default"]
                pdesc = _compact_text(param.get("description") or pschema.get("description"), 120)
                if pdesc:
                    pentry["description"] = pdesc
                pex = _compact_scalar_example(param.get("example") if "example" in param else pschema.get("example"))
                if pex is not None:
                    pentry["example"] = pex
                for ckey in ("minLength", "maxLength", "minimum", "maximum", "pattern"):
                    if ckey in pschema and pschema[ckey] is not None:
                        pentry[ckey] = pschema[ckey]
                if ptype == "array":
                    items_raw = pschema.get("items")
                    items = _resolve_ref(doc, items_raw) if isinstance(items_raw, dict) else {}
                    if items.get("type"):
                        pentry["items_type"] = str(items["type"])
                    if isinstance(items.get("enum"), list) and items["enum"]:
                        pentry["items_enum"] = list(items["enum"])
                    extra_items = {
                        k: items[k]
                        for k in ("format", "minLength", "maxLength", "minimum", "maximum", "pattern")
                        if k in items and items[k] is not None
                    }
                    if extra_items:
                        pentry["items_constraints"] = extra_items
                    if param.get("style"):
                        pentry["style"] = str(param["style"])
                    if isinstance(param.get("explode"), bool):
                        pentry["explode"] = param["explode"]
                params_out.append(pentry)

            req_fields: set[str] = set()
            req_schema_subset: dict[str, Any] = {}
            req_required: bool | None = None
            req_body = op.get("requestBody")
            if isinstance(req_body, dict):
                if isinstance(req_body.get("required"), bool):
                    req_required = req_body["required"]
                content = req_body.get("content") or {}
                jschema = (content.get("application/json") or {}).get("schema")
                if jschema is None and isinstance(content, dict) and content:
                    first_media = next(iter(content.values()), None)
                    if isinstance(first_media, dict):
                        jschema = first_media.get("schema")
                if jschema is not None:
                    rf, _ = _extract_leaf_fields(doc, jschema)
                    req_fields.update(f for f in rf if f not in ENVELOPE_FIELDS)
                    req_schema_subset = _compact_schema_subset(doc, jschema)

            resp_fields: set[str] = set()
            resp_codes: list[str] = []
            resp_2xx_schemas: dict[str, dict[str, Any]] = {}
            error_responses: dict[str, dict[str, Any]] = {}
            for status_code, resp in (op.get("responses") or {}).items():
                code_s = str(status_code)
                if not isinstance(resp, dict):
                    continue
                resolved_resp = _resolve_ref(doc, resp) if "$ref" in resp else resp
                content = resolved_resp.get("content") or {}
                jschema = (content.get("application/json") or {}).get("schema")
                if code_s.startswith("2"):
                    resp_codes.append(code_s)
                    if code_s == "204":
                        continue
                    if jschema is not None:
                        sf, _ = _extract_leaf_fields(doc, jschema)
                        resp_fields.update(f for f in sf if f not in ENVELOPE_FIELDS)
                        compact_s = _compact_schema_subset(doc, jschema)
                        if compact_s:
                            resp_2xx_schemas[code_s] = compact_s
                elif code_s.startswith(("4", "5")) or code_s == "default":
                    err_entry: dict[str, Any] = {}
                    desc = str(resolved_resp.get("description") or "").strip()
                    if desc:
                        err_entry["description"] = desc[:160]
                    if jschema is not None:
                        compact_e = _compact_schema_subset(doc, jschema)
                        if compact_e:
                            err_entry["schema"] = compact_e
                    if err_entry:
                        error_responses[code_s] = err_entry

            sliced: dict[str, Any] = {
                "operation_id": cur_id,
                "method": method.upper(),
                "path": str(url_path),
            }
            if str(op.get("summary") or "").strip():
                sliced["summary"] = str(op["summary"]).strip()
            effective_security = op["security"] if "security" in op else doc_security
            if isinstance(effective_security, list):
                sliced["security"] = effective_security
            if params_out:
                sliced["parameters"] = params_out
            if req_required is not None:
                sliced["request_body_required"] = req_required
            if req_fields:
                sliced["request_body_fields"] = sorted(req_fields)
            if req_schema_subset:
                sliced["request_body_schema"] = req_schema_subset
            if resp_codes:
                sliced["response_2xx_codes"] = sorted(resp_codes)
            if resp_fields:
                sliced["response_2xx_fields"] = sorted(resp_fields)
            if resp_2xx_schemas:
                sliced["response_2xx_schemas"] = resp_2xx_schemas
            if error_responses:
                sliced["error_responses"] = error_responses
            return sliced
    return None
