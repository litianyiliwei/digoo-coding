"""Pure-stdlib OpenAPI contract loader & field-level 2xx response schema validator."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from digoo.domain import Diagnostic, Severity

ENVELOPE_FIELDS = frozenset({"code", "msg", "message", "ok", "success", "timestamp", "traceId", "requestId", "data"})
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


def validate_openapi_contract(path: Path) -> tuple[list[Diagnostic], dict[str, dict[str, set[str]]]]:
    """Validate field-level 2xx JSON responses and extract request/response business fields per operation."""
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
            resp_fields: set[str] = set()

            req_body = op.get("requestBody")
            if isinstance(req_body, dict):
                jschema = (((req_body.get("content") or {}).get("application/json") or {}).get("schema"))
                if jschema is not None:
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

            operations[op_id] = {"request": req_fields, "response": resp_fields}

    return diags, operations
