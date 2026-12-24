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


def _parse_minimal_yaml(text: str) -> Any:
    """Zero-dep fallback parser for basic block-indented OpenAPI YAML (or JSON)."""
    stripped = text.strip()
    if not stripped:
        return {}
    if stripped.startswith("{"):
        return json.loads(stripped)

    # Minimal indentation-based YAML subset parser (key: value, nested maps, inline {} / [])
    root: dict[str, Any] = {}
    stack: list[tuple[int, dict[str, Any]]] = [(-1, root)]
    for raw_line in text.splitlines():
        if not raw_line.strip() or raw_line.lstrip().startswith("#"):
            continue
        indent = len(raw_line) - len(raw_line.lstrip(" "))
        line = raw_line.strip()
        if ":" not in line:
            continue
        key, _, val = line.partition(":")
        key = key.strip().strip("'\"")
        val = val.strip()
        while len(stack) > 1 and indent <= stack[-1][0]:
            stack.pop()
        parent = stack[-1][1]
        if not val:
            child: dict[str, Any] = {}
            parent[key] = child
            stack.append((indent, child))
        elif val in ("{}", "[]"):
            parent[key] = {} if val == "{}" else []
        elif val.lower() in ("true", "false"):
            parent[key] = val.lower() == "true"
        elif val.startswith("[") and val.endswith("]"):
            inner = [x.strip().strip("'\"") for x in val[1:-1].split(",") if x.strip()]
            parent[key] = inner
        else:
            parent[key] = val.strip("'\"")
    return root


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
