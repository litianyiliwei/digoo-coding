#!/usr/bin/env python3
"""Validate that every OpenAPI 2xx JSON response declares a field-level schema.

Stage 07 fail-closed gate: prevents lazy untyped response contracts such as
bare ``{}``, ``type: object`` without ``properties``, ``type: array`` with
untyped ``items: { type: object }``, or ``data: { type: object }`` inside a
standard envelope. Also exports ``extract_operation_response_fields()`` so
``check-ui-actions.py`` can cross-check ``ui-actions.csv`` ``response_fields``
against the real OpenAPI response schema.

Stdlib-only (works offline with no PyYAML dependency).

Exit codes:
  0 PASS (or skipped when ``x-api-scope: none``)
  1 FAIL
  2 usage / parse error
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

from digoo_workflow import paths as _digoo_paths  # noqa: E402
ROOT = _digoo_paths.project_root()
HTTP_METHODS = {"get", "post", "put", "patch", "delete", "head", "options"}
PRIMITIVE_TYPES = {"string", "integer", "number", "boolean", "null"}
BINARY_MEDIA_PREFIXES = (
    "application/octet-stream",
    "application/pdf",
    "application/zip",
    "application/vnd.",
    "image/",
    "audio/",
    "video/",
    "text/csv",
    "text/plain",
    "text/html",
)
NO_CONTENT_STATUSES = {"204", "205"}


# ---------------------------------------------------------------------------
# Lightweight stdlib YAML subset parser for OpenAPI 3.x specs
# ---------------------------------------------------------------------------

def _strip_inline_comment(text: str) -> str:
    """Remove trailing `# ...` comment outside single/double quotes."""
    in_single = False
    in_double = False
    escaped = False
    for idx, ch in enumerate(text):
        if escaped:
            escaped = False
            continue
        if ch == "\\" and in_double:
            escaped = True
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == "#" and not in_single and not in_double:
            if idx == 0 or text[idx - 1].isspace():
                return text[:idx].rstrip()
    return text.rstrip()


def _split_flow_items(text: str) -> list[str]:
    items: list[str] = []
    buf: list[str] = []
    depth = 0
    in_single = False
    in_double = False
    escaped = False
    for ch in text:
        if escaped:
            buf.append(ch)
            escaped = False
            continue
        if ch == "\\" and in_double:
            buf.append(ch)
            escaped = True
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
            buf.append(ch)
        elif ch == '"' and not in_single:
            in_double = not in_double
            buf.append(ch)
        elif not in_single and not in_double:
            if ch in "{[":
                depth += 1
                buf.append(ch)
            elif ch in "}]":
                depth = max(0, depth - 1)
                buf.append(ch)
            elif ch == "," and depth == 0:
                items.append("".join(buf).strip())
                buf = []
            else:
                buf.append(ch)
        else:
            buf.append(ch)
    tail = "".join(buf).strip()
    if tail:
        items.append(tail)
    return items


def _find_mapping_colon(text: str) -> int:
    """Return index of key:value separator colon outside quotes/flow brackets, or -1."""
    depth = 0
    in_single = False
    in_double = False
    escaped = False
    for idx, ch in enumerate(text):
        if escaped:
            escaped = False
            continue
        if ch == "\\" and in_double:
            escaped = True
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif not in_single and not in_double:
            if ch in "{[":
                depth += 1
            elif ch in "}]":
                depth = max(0, depth - 1)
            elif ch == ":" and depth == 0:
                if idx + 1 == len(text) or text[idx + 1].isspace():
                    return idx
    return -1


def _parse_scalar(raw: str) -> Any:
    val = raw.strip()
    if not val or val in ("~", "null", "Null", "NULL"):
        return None
    if val in ("true", "True", "TRUE"):
        return True
    if val in ("false", "False", "FALSE"):
        return False
    if len(val) >= 2 and val[0] == '"' and val[-1] == '"':
        try:
            return json.loads(val)
        except ValueError:
            return val[1:-1]
    if len(val) >= 2 and val[0] == "'" and val[-1] == "'":
        return val[1:-1].replace("''", "'")
    if val.startswith("{") and val.endswith("}"):
        inner = val[1:-1].strip()
        if not inner:
            return {}
        out: dict[str, Any] = {}
        for part in _split_flow_items(inner):
            cidx = _find_mapping_colon(part)
            if cidx < 0:
                # Also tolerate compact JSON-like `"k":v` without space after colon
                in_q = False
                for i, ch in enumerate(part):
                    if ch in ('"', "'"):
                        in_q = not in_q
                    elif ch == ":" and not in_q:
                        cidx = i
                        break
            if cidx >= 0:
                k = str(_parse_scalar(part[:cidx]))
                v = _parse_scalar(part[cidx + 1:])
                out[k] = v
        return out
    if val.startswith("[") and val.endswith("]"):
        inner = val[1:-1].strip()
        if not inner:
            return []
        return [_parse_scalar(item) for item in _split_flow_items(inner)]
    if re.fullmatch(r"-?(?:0|[1-9][0-9]*)", val):
        return int(val)
    if re.fullmatch(r"-?(?:0|[1-9][0-9]*)\.[0-9]+", val):
        return float(val)
    return val


def _tokenize_yaml_lines(text: str) -> list[tuple[int, str]]:
    tokens: list[tuple[int, str]] = []
    for raw_line in text.splitlines():
        if not raw_line.strip():
            continue
        stripped = raw_line.lstrip(" ")
        if stripped.startswith("#"):
            continue
        indent = len(raw_line) - len(stripped)
        if stripped.startswith("---"):
            continue
        content = _strip_inline_comment(stripped)
        if not content:
            continue
        tokens.append((indent, content))
    return tokens


def _parse_block(tokens: list[tuple[int, str]], idx: int, base_indent: int) -> tuple[Any, int]:
    if idx >= len(tokens):
        return None, idx
    indent, content = tokens[idx]
    if indent < base_indent:
        return None, idx
    if content == "-" or content.startswith("- "):
        return _parse_sequence(tokens, idx, indent)
    if _find_mapping_colon(content) >= 0:
        return _parse_mapping(tokens, idx, indent)
    return _parse_scalar(content), idx + 1


def _skip_block_scalar(tokens: list[tuple[int, str]], idx: int, parent_indent: int) -> tuple[str, int]:
    lines: list[str] = []
    while idx < len(tokens) and tokens[idx][0] > parent_indent:
        lines.append(tokens[idx][1])
        idx += 1
    return "\n".join(lines), idx


def _parse_sequence(tokens: list[tuple[int, str]], idx: int, seq_indent: int) -> tuple[list[Any], int]:
    items: list[Any] = []
    while idx < len(tokens):
        indent, content = tokens[idx]
        if indent < seq_indent:
            break
        if indent != seq_indent or not (content == "-" or content.startswith("- ")):
            break
        rest = content[1:].strip() if content.startswith("- ") else ""
        idx += 1
        if not rest:
            if idx < len(tokens) and tokens[idx][0] > seq_indent:
                val, idx = _parse_block(tokens, idx, tokens[idx][0])
                items.append(val)
            else:
                items.append(None)
        elif _find_mapping_colon(rest) >= 0:
            # Inline mapping starting on the `- key: val` line
            cidx = _find_mapping_colon(rest)
            k = str(_parse_scalar(rest[:cidx]))
            v_raw = rest[cidx + 1:].strip()
            item_map: dict[str, Any] = {}
            if v_raw in ("|", ">", "|-", ">-", "|+", ">+"):
                item_map[k], idx = _skip_block_scalar(tokens, idx, seq_indent)
            elif v_raw:
                item_map[k] = _parse_scalar(v_raw)
            elif idx < len(tokens) and tokens[idx][0] > seq_indent + 2:
                item_map[k], idx = _parse_block(tokens, idx, tokens[idx][0])
            else:
                item_map[k] = None
            # Continue reading sibling keys of this list-item mapping
            if idx < len(tokens) and tokens[idx][0] > seq_indent:
                child_indent = tokens[idx][0]
                if _find_mapping_colon(tokens[idx][1]) >= 0 and not tokens[idx][1].startswith("- "):
                    extra, idx = _parse_mapping(tokens, idx, child_indent)
                    if isinstance(extra, dict):
                        item_map.update(extra)
            items.append(item_map)
        else:
            items.append(_parse_scalar(rest))
    return items, idx


def _parse_mapping(tokens: list[tuple[int, str]], idx: int, map_indent: int) -> tuple[dict[str, Any], int]:
    mapping: dict[str, Any] = {}
    while idx < len(tokens):
        indent, content = tokens[idx]
        if indent < map_indent:
            break
        if indent != map_indent:
            # Stray deeper line; stop current mapping
            break
        if content == "-" or content.startswith("- "):
            break
        cidx = _find_mapping_colon(content)
        if cidx < 0:
            break
        key = str(_parse_scalar(content[:cidx]))
        val_raw = content[cidx + 1:].strip()
        idx += 1
        if val_raw in ("|", ">", "|-", ">-", "|+", ">+"):
            mapping[key], idx = _skip_block_scalar(tokens, idx, map_indent)
        elif val_raw:
            mapping[key] = _parse_scalar(val_raw)
        else:
            if idx < len(tokens) and tokens[idx][0] > map_indent:
                val, idx = _parse_block(tokens, idx, tokens[idx][0])
                mapping[key] = val
            elif idx < len(tokens) and tokens[idx][0] == map_indent and (
                tokens[idx][1] == "-" or tokens[idx][1].startswith("- ")
            ):
                # YAML allows sequence items at the same indent as the mapping key
                val, idx = _parse_sequence(tokens, idx, map_indent)
                mapping[key] = val
            else:
                mapping[key] = None
    return mapping, idx


def parse_openapi_text(text: str, *, force_stdlib: bool = False) -> dict[str, Any]:
    """Parse OpenAPI JSON or YAML text into a Python dict."""
    stripped = text.lstrip("\ufeff \t\r\n")
    if stripped.startswith("{"):
        data = json.loads(stripped)
        if not isinstance(data, dict):
            raise ValueError("OpenAPI root must be an object")
        return data
    if not force_stdlib:
        try:
            import yaml  # type: ignore
            data = yaml.safe_load(text)
            if isinstance(data, dict):
                return data
        except ImportError:
            pass
    tokens = _tokenize_yaml_lines(text)
    if not tokens:
        return {}
    doc, _ = _parse_block(tokens, 0, tokens[0][0])
    if not isinstance(doc, dict):
        raise ValueError("OpenAPI root must be a YAML mapping")
    return doc


def load_openapi(path: Path, *, force_stdlib: bool = False) -> dict[str, Any]:
    return parse_openapi_text(path.read_text(encoding="utf-8-sig"), force_stdlib=force_stdlib)


# ---------------------------------------------------------------------------
# Reference resolution & field-level schema validation
# ---------------------------------------------------------------------------

def _resolve_ref(doc: dict[str, Any], ref: str) -> Any:
    if not isinstance(ref, str) or not ref.startswith("#/"):
        return None
    parts = ref[2:].split("/")
    cur: Any = doc
    for part in parts:
        part = part.replace("~1", "/").replace("~0", "~")
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return None
    return cur


def _is_binary_media(media_type: str) -> bool:
    mt = media_type.lower().strip()
    return any(mt.startswith(prefix) for prefix in BINARY_MEDIA_PREFIXES)


def _is_json_media(media_type: str) -> bool:
    mt = media_type.lower().strip()
    return mt == "application/json" or mt.endswith("+json") or mt == "*/*"


def _schema_types(schema: dict[str, Any]) -> set[str]:
    t = schema.get("type")
    if isinstance(t, str):
        return {t.lower()}
    if isinstance(t, list):
        return {str(x).lower() for x in t}
    return set()


def _validate_schema(
    doc: dict[str, Any],
    schema: Any,
    where: str,
    errors: list[str],
    seen_refs: frozenset[str] = frozenset(),
) -> None:
    if not isinstance(schema, dict) or not schema:
        errors.append(f"{where}: response schema is empty or missing field-level definition")
        return

    ref = schema.get("$ref")
    if isinstance(ref, str):
        if ref in seen_refs:
            return
        target = _resolve_ref(doc, ref)
        if target is None:
            errors.append(f"{where}: unresolved $ref {ref!r}")
            return
        _validate_schema(doc, target, where, errors, seen_refs | {ref})
        return

    # Composition keywords: allOf / oneOf / anyOf
    has_composition = False
    for kw in ("allOf", "oneOf", "anyOf"):
        branches = schema.get(kw)
        if isinstance(branches, list) and branches:
            has_composition = True
            for i, branch in enumerate(branches):
                _validate_schema(doc, branch, f"{where}.{kw}[{i}]", errors, seen_refs)
    if has_composition:
        # Also validate sibling properties if present
        props = schema.get("properties")
        if isinstance(props, dict):
            for prop_name, prop_schema in props.items():
                _validate_schema(doc, prop_schema, f"{where}.{prop_name}", errors, seen_refs)
        return

    types = _schema_types(schema)
    non_null_types = types - {"null"}

    # Enum / const leaf
    if "enum" in schema or "const" in schema:
        return

    # Pure primitive leaf (string, integer, number, boolean, null)
    if non_null_types and non_null_types.issubset(PRIMITIVE_TYPES):
        return
    if types == {"null"}:
        return

    # Array schema
    if "array" in non_null_types or "items" in schema:
        items = schema.get("items")
        if not isinstance(items, dict) or not items:
            errors.append(f"{where}: array schema must declare concrete `items` schema")
            return
        _validate_schema(doc, items, f"{where}[]", errors, seen_refs)
        return

    # Object schema (explicit `type: object` or implicit object with/without properties)
    props = schema.get("properties")
    if isinstance(props, dict) and props:
        for prop_name, prop_schema in props.items():
            _validate_schema(doc, prop_schema, f"{where}.{prop_name}", errors, seen_refs)
        return

    # Explicit dynamic map opt-out (`x-allow-dynamic-map: true`)
    if schema.get("x-allow-dynamic-map") is True:
        add_props = schema.get("additionalProperties")
        if isinstance(add_props, dict) and add_props:
            _validate_schema(doc, add_props, f"{where}.<map-value>", errors, seen_refs)
        return

    # Reject untyped object / empty properties / additionalProperties-only escape hatch
    if "object" in non_null_types or not non_null_types:
        errors.append(
            f"{where}: object response schema must declare field-level `properties` "
            "(bare `type: object`, empty `properties: {}`, or untyped `additionalProperties` "
            "fails the Stage 07 gate)"
        )
        return


def validate_openapi_doc(doc: dict[str, Any]) -> tuple[list[str], int, bool]:
    """Validate an OpenAPI dict. Returns (errors, operation_count, skipped_none)."""
    api_scope = str(doc.get("x-api-scope") or "").strip().lower()
    paths = doc.get("paths")
    if api_scope == "none":
        if isinstance(paths, dict) and paths:
            return ["x-api-scope: none is declared but `paths` is non-empty"], 0, False
        return [], 0, True

    if not isinstance(paths, dict) or not paths:
        return ["OpenAPI `paths` is empty; define paths or set `x-api-scope: none`"], 0, False

    errors: list[str] = []
    op_count = 0

    for path_key, path_item in paths.items():
        if not isinstance(path_item, dict):
            continue
        for method, operation in path_item.items():
            if str(method).lower() not in HTTP_METHODS or not isinstance(operation, dict):
                continue
            op_count += 1
            op_id = str(operation.get("operationId") or "").strip()
            op_label = op_id or f"{str(method).upper()} {path_key}"
            if not op_id:
                errors.append(f"{op_label}: missing `operationId`")

            responses = operation.get("responses")
            if not isinstance(responses, dict) or not responses:
                errors.append(f"{op_label}: missing `responses`")
                continue

            success_codes = [
                str(code) for code in responses.keys()
                if str(code).startswith("2")
            ]
            if not success_codes:
                errors.append(f"{op_label}: missing 2xx success response")
                continue

            for status in success_codes:
                if status in NO_CONTENT_STATUSES:
                    continue
                resp = responses.get(status)
                if isinstance(resp, dict) and isinstance(resp.get("$ref"), str):
                    resolved = _resolve_ref(doc, resp["$ref"])
                    if not isinstance(resolved, dict):
                        errors.append(f"{op_label} [{status}]: unresolved response $ref {resp['$ref']!r}")
                        continue
                    resp = resolved
                if not isinstance(resp, dict):
                    errors.append(f"{op_label} [{status}]: response must be an object")
                    continue

                content = resp.get("content")
                if not isinstance(content, dict) or not content:
                    errors.append(
                        f"{op_label} [{status}]: 2xx response must declare `content` with a field-level schema "
                        "(use status 204 for no-content responses)"
                    )
                    continue

                for media_type, media_obj in content.items():
                    if not isinstance(media_obj, dict):
                        errors.append(f"{op_label} [{status}] ({media_type}): media object is empty")
                        continue
                    schema = media_obj.get("schema")
                    if _is_binary_media(str(media_type)):
                        if not isinstance(schema, dict) or not schema:
                            errors.append(f"{op_label} [{status}] ({media_type}): missing schema")
                        continue
                    if _is_json_media(str(media_type)):
                        _validate_schema(doc, schema, f"{op_label} [{status}] $", errors)

    if op_count == 0:
        errors.append("OpenAPI declares no HTTP operations under `paths` (or set `x-api-scope: none`)")
    return errors, op_count, False


# ---------------------------------------------------------------------------
# Field extraction for cross-checking ui-actions.csv `response_fields`
# ---------------------------------------------------------------------------

def _collect_schema_fields(
    doc: dict[str, Any],
    schema: Any,
    prefix: str,
    full_paths: set[str],
    leaf_names: set[str],
    seen_refs: frozenset[str] = frozenset(),
) -> None:
    if not isinstance(schema, dict):
        return
    ref = schema.get("$ref")
    if isinstance(ref, str):
        if ref in seen_refs:
            return
        target = _resolve_ref(doc, ref)
        if target is not None:
            _collect_schema_fields(doc, target, prefix, full_paths, leaf_names, seen_refs | {ref})
        return

    for kw in ("allOf", "oneOf", "anyOf"):
        branches = schema.get(kw)
        if isinstance(branches, list):
            for branch in branches:
                _collect_schema_fields(doc, branch, prefix, full_paths, leaf_names, seen_refs)

    items = schema.get("items")
    if isinstance(items, dict):
        _collect_schema_fields(doc, items, prefix, full_paths, leaf_names, seen_refs)

    props = schema.get("properties")
    if isinstance(props, dict):
        for prop_name, prop_schema in props.items():
            name = str(prop_name)
            leaf_names.add(name)
            path = f"{prefix}.{name}" if prefix else name
            full_paths.add(path)
            # Also register suffix paths after common response envelopes (e.g. `data.items.status` -> `items.status`)
            if "." in path:
                parts = path.split(".")
                for i in range(1, len(parts)):
                    full_paths.add(".".join(parts[i:]))
            _collect_schema_fields(doc, prop_schema, path, full_paths, leaf_names, seen_refs)


def extract_operation_response_fields(path: Path) -> dict[str, tuple[set[str], set[str]]]:
    """Return ``{operation_id: (normalized_paths, leaf_names)}`` from 2xx JSON responses."""
    doc = load_openapi(path)
    result: dict[str, tuple[set[str], set[str]]] = {}
    paths = doc.get("paths")
    if not isinstance(paths, dict):
        return result
    for path_item in paths.values():
        if not isinstance(path_item, dict):
            continue
        for method, operation in path_item.items():
            if str(method).lower() not in HTTP_METHODS or not isinstance(operation, dict):
                continue
            op_id = str(operation.get("operationId") or "").strip()
            if not op_id:
                continue
            full_paths: set[str] = set()
            leaf_names: set[str] = set()
            responses = operation.get("responses")
            if isinstance(responses, dict):
                for status, resp in responses.items():
                    if not str(status).startswith("2") or str(status) in NO_CONTENT_STATUSES:
                        continue
                    if isinstance(resp, dict) and isinstance(resp.get("$ref"), str):
                        resp = _resolve_ref(doc, resp["$ref"])
                    if not isinstance(resp, dict):
                        continue
                    content = resp.get("content")
                    if not isinstance(content, dict):
                        continue
                    for media_type, media_obj in content.items():
                        if not isinstance(media_obj, dict):
                            continue
                        if _is_json_media(str(media_type)):
                            _collect_schema_fields(doc, media_obj.get("schema"), "", full_paths, leaf_names)
            result[op_id] = (full_paths, leaf_names)
    return result


def extract_operation_request_fields(path: Path) -> dict[str, tuple[set[str], set[str]]]:
    """Return ``{operation_id: (normalized_paths, leaf_names)}`` from JSON requestBody schemas."""
    doc = load_openapi(path)
    result: dict[str, tuple[set[str], set[str]]] = {}
    paths = doc.get("paths")
    if not isinstance(paths, dict):
        return result
    for path_item in paths.values():
        if not isinstance(path_item, dict):
            continue
        for method, operation in path_item.items():
            if str(method).lower() not in HTTP_METHODS or not isinstance(operation, dict):
                continue
            op_id = str(operation.get("operationId") or "").strip()
            if not op_id:
                continue
            full_paths: set[str] = set()
            leaf_names: set[str] = set()
            req_body = operation.get("requestBody")
            if isinstance(req_body, dict) and isinstance(req_body.get("$ref"), str):
                req_body = _resolve_ref(doc, req_body["$ref"])
            if isinstance(req_body, dict):
                content = req_body.get("content")
                if isinstance(content, dict):
                    for media_type, media_obj in content.items():
                        if not isinstance(media_obj, dict):
                            continue
                        if _is_json_media(str(media_type)):
                            _collect_schema_fields(doc, media_obj.get("schema"), "", full_paths, leaf_names)
            result[op_id] = (full_paths, leaf_names)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("openapi", nargs="?", help="Path to openapi.yaml or openapi.json")
    parser.add_argument("--change", help="Change ID (resolves openspec/changes/<change>/api/openapi.yaml)")
    parser.add_argument("--root", default=str(ROOT), help="Project root (defaults to this package)")
    args = parser.parse_args()

    if args.openapi and args.change:
        print("Pass either <openapi> path or --change <change-id>, not both.", file=sys.stderr)
        return 2
    if args.change:
        if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", args.change):
            print("Invalid change-id; use lowercase kebab-case.", file=sys.stderr)
            return 2
        spec_path = Path(args.root).resolve() / "openspec/changes" / args.change / "api/openapi.yaml"
    elif args.openapi:
        spec_path = Path(args.openapi)
        if not spec_path.is_file():
            spec_path = Path(args.root).resolve() / args.openapi
    else:
        print("Usage: check-openapi-schema.py <openapi.yaml> | --change <change-id> [--root <dir>]", file=sys.stderr)
        return 2

    if not spec_path.is_file() or not spec_path.stat().st_size:
        print(f"ERROR: OpenAPI file not found or empty: {spec_path}")
        return 1

    try:
        doc = load_openapi(spec_path)
    except Exception as exc:
        print(f"ERROR: failed to parse OpenAPI file {spec_path}: {exc}")
        return 2

    errors, op_count, skipped = validate_openapi_doc(doc)
    if skipped:
        print("OpenAPI schema check skipped: x-api-scope: none.")
        return 0
    for err in errors:
        print("ERROR:", err)
    if errors:
        print(f"OpenAPI field-level schema check FAILED: {len(errors)} error(s) across {op_count} operation(s).")
        return 1
    print(f"OpenAPI field-level schema check passed: {op_count} operation(s) declare concrete response schemas.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
