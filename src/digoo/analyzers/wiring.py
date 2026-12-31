"""Unified UI wiring, Backend wiring, and Cross-layer Field Consistency analyzers.

Designed behind the pluggable `CodeAnalyzer` protocol:
  - Uses zero-dependency structural scanning by default (`stdlib`)
  - Detects and reports optional AST backend (`tree-sitter`) readiness
  - Emits typed `Diagnostic` findings with exact file/line/remediation hints
"""
from __future__ import annotations

import fnmatch
import json
import re
from pathlib import Path
from typing import Any

from digoo.analyzers.ast_backend import (
    ComponentAstBackend,
    ParsedFunction,
    extract_vue_script_and_template,
    find_truthy_assignments,
    get_ast_backend,
    strip_string_literals_preserve_len,
)
from digoo.analyzers.base import (
    detect_ast_backend,
    iter_source_files,
    strip_c_like_comments,
    strip_py_comments,
    to_camel,
    to_snake,
)
from digoo.analyzers.openapi import ENVELOPE_FIELDS, QUERY_ENVELOPE_PARAMS, find_openapi_file, validate_openapi_contract
from digoo.domain import Diagnostic, RunContext, Severity
from digoo.storage import exceptions_store, ir_store

FRONTEND_EXTS = frozenset({".vue", ".tsx", ".jsx", ".ts", ".js"})
BACKEND_EXTS = frozenset({".java", ".kt", ".py", ".go", ".ts"})
SQL_EXTS = frozenset({".sql"})

EMPTY_HANDLER_RE = re.compile(
    r"""(?:@(?:click|submit|change|input|blur|select|clear|keydown|keyup|update:modelValue|update:model-value)|on(?:Click|Submit|Change|Input|Blur|Select|Clear|KeyDown|KeyUp))\s*=\s*(?:["']\s*(?:async\s+)?(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*=>\s*\{\s*\}\s*["']|\{\s*(?:async\s+)?(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*=>\s*\{\s*\}\s*\})"""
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
NAV_CALL_RE = re.compile(
    r"\b(?:router\s*\.\s*(?:push|replace)|navigate|history\s*\.\s*push|uni\s*\.\s*(?:navigateTo|redirectTo|reLaunch)|window\s*\.\s*location\s*\.\s*(?:assign|replace))\s*\("
)
LOCAL_IMPORT_RE = re.compile(r"""(?:import|from)\s+(?:[^'"]+\s+from\s+)?['"](\.[^'"]+)['"]""")
VUE_TEMPLATE_RE = re.compile(r"<template\b[^>]*>([\s\S]*)</template>", re.I)
VUE_SCRIPT_RE = re.compile(r"<script\b[^>]*>([\s\S]*?)</script>", re.I)
INTERACTIVE_TAG_RE = re.compile(
    r"<(?:button|el-button|a|van-button|u-button|n-button|a-button|Button)\b|(?:@|v-on:)(?:click|submit|change|input|blur|select|clear|keydown|keyup|update:modelValue|update:model-value)\b|on(?:Click|Submit|Change|Input|Blur|Select|Clear|KeyDown|KeyUp)\s*=",
    re.I,
)
VUE_VIF_TAG_RE = re.compile(r"<([a-zA-Z][\w-]*)\b([^>]*\bv-if\s*=\s*([\"'])([^\"']+)\3[^>]*)>")
JSX_COND_RE = re.compile(r"\{\s*([A-Za-z_$][\w$]*(?:\s*(?:\?\.\s*[\w$]+|\.\s*[\w$]+))?)\s*(?:&&|\?)")
FALSY_EXPR_RE = re.compile(r"^\s*(?:null|undefined|false|0|''|\"\"|void\s+0)\s*[;,)]?\s*$", re.I)
FUNC_HEADER_RE = re.compile(
    r"(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s+([A-Za-z_$][\w$]*)\s*\([^)]*\)\s*(?::\s*[^{=]+)?\{"
    r"|(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*(?::\s*[^=]+)?=\s*(?:async\s*)?(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*(?::\s*[^{=]+)?=>\s*\{"
    r"|(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s+)?function\b[^{]*\{"
    r"|(?:^|\n)[ \t]*(?:async\s+)?([A-Za-z_$][\w$]*)\s*\([^)]*\)\s*(?::\s*[^{]+)?\{"
)
_JS_KEYWORDS = frozenset({"if", "for", "while", "switch", "catch", "else", "try", "finally", "do"})


def _line_no(text: str, pos: int) -> int:
    return text.count("\n", 0, pos) + 1


def _load_change_doc(root: Path, change_id: str | None) -> dict[str, Any]:
    if not change_id:
        return {}
    ir_path = ir_store.change_ir_path(root, change_id)
    if not ir_path.is_file():
        return {}
    try:
        doc = json.loads(ir_path.read_text(encoding="utf-8"))
        return doc if isinstance(doc, dict) else {}
    except Exception:
        return {}


def _load_static_waivers(
    ch_doc: dict[str, Any],
    *,
    root: Path | None = None,
    change_id: str | None = None,
) -> list[dict[str, str]]:
    """Load APPROVED static-analyzer waivers from unified `exceptions.json` and legacy waiver sources.

    REQUESTED (unapproved) waivers never suppress static-analysis findings.
    """
    if root is not None and change_id:
        entries, _ = exceptions_store.load_all_exceptions(root, change_id, ch_doc=ch_doc)
        return [
            {
                "rule": e["rule"],
                "path": e["path"],
                "reason": e["reason"],
                "approver": e["approved_by"],
            }
            for e in entries
            if (
                e["kind"] == "static_waiver"
                and e["rule"]
                and e["path"]
                and e["reason"]
                and e["status"] == "APPROVED"
                and e["approved_by"]
            )
        ]
    out: list[dict[str, str]] = []
    for w in ch_doc.get("static_waivers") or []:
        if not isinstance(w, dict):
            continue
        rule = str(w.get("rule") or "").strip()
        path = str(w.get("path") or "").strip().replace("\\", "/")
        reason = str(w.get("reason") or "").strip()
        approver = str(w.get("approver") or w.get("reviewer") or "").strip()
        status = str(w.get("status") or "").strip().upper()
        if rule and path and reason and approver and status == "APPROVED":
            out.append({"rule": rule, "path": path, "reason": reason, "approver": approver})
    return out


def _matches_glob(rel: str, pattern: str) -> bool:
    norm = rel.replace("\\", "/")
    p = pattern.replace("\\", "/").strip()
    if not p:
        return False
    if p == "*":
        return True
    if p.endswith("/**"):
        prefix = p[:-3].rstrip("/")
        return norm == prefix or norm.startswith(prefix + "/")
    if p.endswith("/"):
        return norm.startswith(p)
    return norm == p or fnmatch.fnmatch(norm, p)


def _is_waived(waivers: list[dict[str, str]], code: str, rel_path: str) -> bool:
    if not waivers:
        return False
    code_up = code.upper()
    for w in waivers:
        wr = w["rule"].upper()
        # Wildcard rule "*" is forbidden so waivers must explicitly name the rule ID.
        if wr == code_up:
            if not rel_path or _matches_glob(rel_path, w["path"]):
                return True
    return False


def _filter_by_slice_or_fallback(root: Path, ch_doc: dict[str, Any], files: list[Path]) -> list[Path]:
    """Narrow scanning to Change Implementation Slice when matching source files exist."""
    sl = ch_doc.get("slice") or {}
    patterns = [str(p) for p in (list(sl.get("owned") or []) + list(sl.get("integration") or [])) if str(p).strip()]
    if not patterns:
        return files
    matched = [p for p in files if any(_matches_glob(p.relative_to(root).as_posix(), pat) for pat in patterns)]
    return matched if matched else files


def _extract_brace_block(text: str, open_brace_idx: int) -> tuple[str, int]:
    """Return `(body_inside_braces, close_brace_idx)` starting at `{` (comment-stripped JS/TS)."""
    depth = 0
    in_str: str | None = None
    i = open_brace_idx
    n = len(text)
    while i < n:
        ch = text[i]
        if in_str:
            if ch == "\\":
                i += 2
                continue
            if ch == in_str:
                in_str = None
        else:
            if ch in ("'", '"', "`"):
                in_str = ch
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    return text[open_brace_idx + 1 : i], i
        i += 1
    return text[open_brace_idx + 1 :], n


def _iter_named_functions(text: str) -> list[tuple[str, int, int, str]]:
    """Return list of `(name, body_start, body_end, body_text)` for JS/TS functions."""
    funcs: list[tuple[str, int, int, str]] = []
    for m in FUNC_HEADER_RE.finditer(text):
        name = next((g for g in m.groups() if g), "")
        if not name or name in _JS_KEYWORDS:
            continue
        open_idx = text.find("{", m.start(), m.end())
        if open_idx < 0:
            continue
        body, close_idx = _extract_brace_block(text, open_idx)
        funcs.append((name, open_idx + 1, close_idx, body))
    return funcs


def _extract_function_body(text: str, handler_name: str) -> str | None:
    for name, _, _, body in _iter_named_functions(text):
        if name == handler_name:
            return body
    return None


def _resolve_local_imports(root: Path, src_file: Path, text: str) -> list[Path]:
    """Resolve 1-hop relative JS/TS/Vue imports under `root`."""
    resolved: list[Path] = []
    seen: set[Path] = set()
    root_res = root.resolve()
    for m in LOCAL_IMPORT_RE.finditer(text):
        spec = m.group(1).strip()
        if not spec.startswith("."):
            continue
        base_target = (src_file.parent / spec)
        candidates = [base_target]
        if not base_target.suffix:
            candidates.extend(
                base_target.with_suffix(ext) for ext in (".ts", ".js", ".tsx", ".jsx", ".vue")
            )
            candidates.extend(base_target / f"index{ext}" for ext in (".ts", ".js", ".tsx", ".jsx"))
        for cand in candidates:
            try:
                rc = cand.resolve()
                rc.relative_to(root_res)
            except Exception:
                continue
            if rc.is_file() and rc not in seen:
                seen.add(rc)
                resolved.append(rc)
                break
    return resolved


def _is_handler_bound_in_template(
    raw_text: str,
    handler: str,
    is_vue: bool,
    *,
    ast_backend: ComponentAstBackend | None = None,
    suffix: str = ".tsx",
) -> bool:
    """Return True if `handler` appears inside a template event handler binding."""
    esc = re.escape(handler)
    if is_vue:
        tpl, _, _ = extract_vue_script_and_template(raw_text)
        target_tpl = tpl if tpl else raw_text
        if re.search(rf"""(?:@|v-on:)[\w.:-]+\s*=\s*(?:"[^"]*\b{esc}\b[^"]*"|'[^']*\b{esc}\b[^']*')""", target_tpl):
            return True
    backend = ast_backend if ast_backend is not None else get_ast_backend()
    return handler in backend.extract_jsx_event_handlers(raw_text, suffix=suffix)


def _extract_vue_element_block(tpl: str, tag: str, start_idx: int) -> str:
    """Return substring from tag start to its matching closing tag (best-effort)."""
    # Self-closing tag
    gt_idx = tpl.find(">", start_idx)
    if gt_idx < 0:
        return tpl[start_idx:]
    if tpl[gt_idx - 1 : gt_idx] == "/":
        return tpl[start_idx : gt_idx + 1]
    tag_esc = re.escape(tag)
    token_re = re.compile(rf"<(/?){tag_esc}\b([^>]*)>", re.I)
    depth = 1
    for m in token_re.finditer(tpl, gt_idx + 1):
        is_close = bool(m.group(1))
        self_close = m.group(2).rstrip().endswith("/")
        if is_close:
            depth -= 1
            if depth == 0:
                return tpl[start_idx : m.end()]
        elif not self_close:
            depth += 1
    return tpl[start_idx : min(len(tpl), start_idx + 400)]


def _extract_positive_guard_var(expr: str) -> str:
    """Extract root identifier for a positive (non-negated) conditional guard."""
    s = expr.strip()
    if s.startswith("!") or re.match(r"^(?:null|undefined|false)\b", s):
        return ""
    m = re.match(r"^(?:Boolean\s*\(\s*)?([A-Za-z_$][\w$]*)", s)
    if not m:
        return ""
    ident = m.group(1)
    if ident in ("true", "false", "null", "undefined", "typeof", "Object", "Array"):
        return ""
    return ident


def _check_unreachable_after_nav(
    rel: str,
    raw_text: str,
    cleaned_text: str,
    waivers: list[dict[str, str]],
    *,
    ast_backend: ComponentAstBackend | None = None,
) -> list[Diagnostic]:
    """Detect interactive controls behind `v-if="X"` / `{X && ...}` where every truthy write to X immediately navigates away."""
    if _is_waived(waivers, "UI_UNREACHABLE_AFTER_NAV", rel):
        return []
    backend = ast_backend if ast_backend is not None else get_ast_backend()
    suffix = Path(rel).suffix.lower() or ".tsx"
    is_vue = suffix == ".vue"
    guarded_vars: list[tuple[str, int]] = []

    if is_vue:
        tpl, tpl_off, script_text = extract_vue_script_and_template(cleaned_text)
        if not tpl:
            return []
        for m in VUE_VIF_TAG_RE.finditer(tpl):
            tag = m.group(1)
            cond = m.group(4)
            var = _extract_positive_guard_var(cond)
            if not var:
                continue
            block = _extract_vue_element_block(tpl, tag, m.start())
            if INTERACTIVE_TAG_RE.search(block):
                guarded_vars.append((var, _line_no(cleaned_text, tpl_off + m.start())))
        parse_suffix = ".ts"
    else:
        for gc in backend.extract_jsx_guarded_controls(cleaned_text, suffix=suffix):
            guarded_vars.append((gc.var, gc.line))
        script_text = cleaned_text
        parse_suffix = suffix

    if not guarded_vars or not script_text:
        return []

    funcs = backend.parse_functions(script_text, suffix=parse_suffix)
    if not funcs:
        return []

    diags: list[Diagnostic] = []
    seen_vars: set[str] = set()
    for var, line_no in guarded_vars:
        if var in seen_vars:
            continue
        truthy_sites = find_truthy_assignments(funcs, var)
        if not truthy_sites:
            continue
        nav_funcs: list[str] = []
        all_navigate = True
        for site in truthy_sites:
            tail_sanitized = strip_string_literals_preserve_len(site.func_body[site.after_pos :])
            if NAV_CALL_RE.search(tail_sanitized):
                if site.func_name not in nav_funcs:
                    nav_funcs.append(site.func_name)
            else:
                all_navigate = False
                break
        if all_navigate and nav_funcs:
            seen_vars.add(var)
            diags.append(
                Diagnostic(
                    "UI_UNREACHABLE_AFTER_NAV",
                    Severity.ERROR,
                    f"Interactive control guarded by `{var}` appears unreachable: every truthy assignment to `{var}` (in {', '.join(nav_funcs)}) immediately navigates away.",
                    path=rel,
                    line=line_no,
                    fix_hint="Trigger follow-up API inside the same handler's orchestration sequence, delay navigation until after user interaction, or move the button to the destination page.",
                )
            )
    return diags


def _op_match_candidates(op_id: str) -> set[str]:
    return {c for c in (op_id, to_snake(op_id), to_camel(op_id)) if c}


def _check_orchestration_chain(
    action: dict[str, Any],
    handler: str,
    primary_text: str,
    helper_text: str,
    rel: str,
    waivers: list[dict[str, str]],
    *,
    ast_backend: ComponentAstBackend | None = None,
    suffix: str = ".ts",
) -> list[Diagnostic]:
    """Verify multi-API `operation_sequence[]` steps are called in order inside `handler` (or its 1-hop helpers)."""
    seq = action.get("operation_sequence")
    if not isinstance(seq, list):
        return []
    ops = [str(x).strip() for x in seq if str(x).strip()]
    if not ops:
        return []
    backend = ast_backend if ast_backend is not None else get_ast_backend()
    parse_text = extract_vue_script_and_template(primary_text)[2] if suffix.lower() == ".vue" else primary_text
    parse_suffix = ".ts" if suffix.lower() == ".vue" else suffix
    aid = str(action.get("id") or action.get("element_id") or "action")

    primary_funcs = backend.parse_functions(parse_text, suffix=parse_suffix)
    target_fn: ParsedFunction | None = next((fn for fn in primary_funcs if fn.name == handler), None)
    if target_fn is None:
        return []

    helper_funcs: dict[str, ParsedFunction] = {fn.name: fn for fn in primary_funcs}
    for fn in backend.parse_functions(helper_text, suffix=".ts"):
        helper_funcs.setdefault(fn.name, fn)

    positions: list[tuple[str, int]] = []
    missing: list[str] = []

    for op in ops:
        cands = _op_match_candidates(op)
        direct_pos = next((pos for callee, pos in target_fn.calls if callee in cands), None)
        if direct_pos is not None:
            positions.append((op, direct_pos))
            continue
        # Search 1-hop helpers invoked inside `target_fn`
        found_pos: int | None = None
        for callee, call_pos in target_fn.calls:
            if callee == handler:
                continue
            hfn = helper_funcs.get(callee)
            if hfn is not None and any(hc in cands for hc, _ in hfn.calls):
                found_pos = call_pos
                break
        if found_pos is not None:
            positions.append((op, found_pos))
        else:
            missing.append(op)

    diags: list[Diagnostic] = []
    if missing and not _is_waived(waivers, "UI_ORCHESTRATION_STEP_MISSING", rel):
        diags.append(
            Diagnostic(
                "UI_ORCHESTRATION_STEP_MISSING",
                Severity.ERROR,
                f"UI action {aid!r} handler {handler!r} declares operation_sequence {ops}, but does not invoke: {', '.join(missing)}.",
                path=rel,
                fix_hint=f"Call {', '.join(missing)} inside `{handler}` (or a helper invoked by it) to complete the orchestration chain.",
            )
        )
    if len(positions) >= 2 and not _is_waived(waivers, "UI_ORCHESTRATION_ORDER_MISMATCH", rel):
        for prev, curr in zip(positions, positions[1:]):
            if curr[1] < prev[1]:
                diags.append(
                    Diagnostic(
                        "UI_ORCHESTRATION_ORDER_MISMATCH",
                        Severity.ERROR,
                        f"UI action {aid!r} handler {handler!r} invokes {curr[0]!r} before {prev[0]!r} (expected sequence: {ops}).",
                        path=rel,
                        fix_hint=f"Reorder API calls inside `{handler}` to match operation_sequence {ops}.",
                    )
                )
                break
    return diags


def _extract_marker_needle(marker: str) -> str:
    """Extract comparable needle from `dom_marker` (e.g. `data-testid="foo"` -> `foo`)."""
    m = marker.strip()
    attr_m = re.match(r"""^[\w:-]+\s*=\s*["']([^"']+)["']$""", m)
    return attr_m.group(1).strip() if attr_m else m


def _check_page_controls_and_query_params(
    root: Path,
    change_id: str,
    ch: dict[str, Any],
    pages: list[dict[str, Any]],
    actions: list[dict[str, Any]],
    page_comp_map: dict[str, Path],
    raw_by_path: dict[Path, str],
    cleaned_by_path: dict[Path, str],
    waivers: list[dict[str, str]],
    *,
    track: str = "full",
) -> list[Diagnostic]:
    """Verify declared `pages[].controls[]` bind in page component templates and cover OpenAPI query params."""
    diags: list[Diagnostic] = []
    # Collect approved ux_deviations[].waived_params[] (only entries with approved_by)
    waived_params: set[str] = set()
    for uxd in ch.get("ux_deviations") or []:
        if not isinstance(uxd, dict) or not str(uxd.get("approved_by") or "").strip():
            continue
        for wp in uxd.get("waived_params") or []:
            if str(wp).strip():
                waived_params.add(str(wp).strip())

    # Load OpenAPI query params per operationId when present
    op_query_params: dict[str, set[str]] = {}
    oa = find_openapi_file(root, change_id)
    if oa is not None:
        _, ops = validate_openapi_contract(oa)
        for op_id, meta in ops.items():
            qset = (meta.get("query") or set()) - QUERY_ENVELOPE_PARAMS - ENVELOPE_FIELDS
            if qset:
                op_query_params[op_id] = qset

    actions_by_page: dict[str, list[dict[str, Any]]] = {}
    for act in actions:
        pid = str(act.get("page_id") or "").strip()
        if pid:
            actions_by_page.setdefault(pid, []).append(act)

    for page in pages:
        pid = str(page.get("id") or "").strip()
        if not pid:
            continue
        comp_file = page_comp_map.get(pid)
        comp_rel = comp_file.relative_to(root).as_posix() if comp_file is not None else ""
        comp_raw = ""
        comp_clean = ""
        comp_tpl = ""
        scope_corpus = ""
        if comp_file is not None:
            comp_raw = raw_by_path.get(comp_file) or comp_file.read_text(encoding="utf-8", errors="replace")
            comp_clean = cleaned_by_path.get(comp_file) or strip_c_like_comments(comp_raw)
            if comp_file.suffix.lower() == ".vue":
                tpl, _, _ = extract_vue_script_and_template(comp_raw)
                comp_tpl = tpl if tpl else comp_raw
            else:
                comp_tpl = comp_raw
            helper_parts: list[str] = []
            for hf in _resolve_local_imports(root, comp_file, comp_clean):
                hclean = cleaned_by_path.get(hf)
                if hclean is None:
                    hclean = strip_c_like_comments(hf.read_text(encoding="utf-8", errors="replace"))
                helper_parts.append(hclean)
            scope_corpus = comp_clean + ("\n" + "\n".join(helper_parts) if helper_parts else "")

        raw_controls = page.get("controls")
        has_controls = isinstance(raw_controls, list) and len(raw_controls) > 0
        controls = [c for c in (raw_controls or []) if isinstance(c, dict)]
        declared_params: set[str] = {
            str(x).strip() for x in (page.get("non_ui_params") or []) if str(x).strip()
        } | waived_params

        if comp_file is not None:
            for ctrl in controls:
                cid_label = str(ctrl.get("id") or ctrl.get("label") or "control").strip()
                marker = str(ctrl.get("dom_marker") or "").strip()
                qparam = str(ctrl.get("binds_query_param") or "").strip()
                clabel = str(ctrl.get("label") or "").strip()
                if qparam:
                    declared_params.add(qparam)

                if marker and not _is_waived(waivers, "UI_CONTROL_MARKER_MISSING", comp_rel):
                    needle = _extract_marker_needle(marker)
                    if needle and needle not in comp_tpl:
                        diags.append(
                            Diagnostic(
                                "UI_CONTROL_MARKER_MISSING",
                                Severity.ERROR,
                                f"Page {pid} control {cid_label!r} dom_marker {marker!r} not found in template of {comp_rel}.",
                                path=comp_rel,
                                fix_hint=f"Render the control with `{marker}` in `{comp_rel}` template.",
                            )
                        )
                if qparam and not _is_waived(waivers, "UI_CONTROL_PARAM_UNBOUND", comp_rel):
                    # Strictly check the page component itself (never helper_text / API client wrappers)
                    if not re.search(rf"\b{re.escape(qparam)}\b", comp_clean):
                        diags.append(
                            Diagnostic(
                                "UI_CONTROL_PARAM_UNBOUND",
                                Severity.ERROR,
                                f"Page {pid} control {cid_label!r} query param {qparam!r} is not bound inside page component {comp_rel} (API wrapper files do not count).",
                                path=comp_rel,
                                fix_hint=f"Add a real filter/input control binding `{qparam}` directly in `{comp_rel}`.",
                            )
                        )
                if not marker and not qparam and clabel and not _is_waived(waivers, "UI_CONTROL_LABEL_NOT_FOUND", comp_rel):
                    if clabel not in comp_tpl:
                        diags.append(
                            Diagnostic(
                                "UI_CONTROL_LABEL_NOT_FOUND",
                                Severity.INFO,
                                f"Page {pid} control {cid_label!r} label {clabel!r} not visibly found in template of {comp_rel}.",
                                path=comp_rel,
                                fix_hint="Add `dom_marker` or `binds_query_param` on the control, or verify it renders in the component template.",
                            )
                        )

                raw_enums = ctrl.get("options_enum")
                if isinstance(raw_enums, list) and raw_enums and not _is_waived(waivers, "UI_CONTROL_ENUM_MISSING", comp_rel):
                    missing_opts = [
                        str(opt)
                        for opt in raw_enums
                        if str(opt).strip() and not re.search(rf"\b{re.escape(str(opt).strip())}\b", scope_corpus)
                    ]
                    if missing_opts:
                        diags.append(
                            Diagnostic(
                                "UI_CONTROL_ENUM_MISSING",
                                Severity.ERROR,
                                f"Page {pid} control {cid_label!r} is missing enum option(s) in {comp_rel} (and its 1-hop imports): {', '.join(missing_opts)}.",
                                path=comp_rel,
                                fix_hint=f"Render all declared options_enum values ({', '.join(str(x) for x in raw_enums)}) or record an approved ux_deviations[] entry.",
                            )
                        )
        else:
            for ctrl in controls:
                qparam = str(ctrl.get("binds_query_param") or "").strip()
                if qparam:
                    declared_params.add(qparam)

        # OpenAPI business query params -> frontend page control coverage check
        if op_query_params:
            required_params = ir_store.page_required_query_params(actions_by_page.get(pid, []), op_query_params)
            eff_track = str(track or ch.get("track") or "full").strip().lower()
            for qp in required_params:
                if qp in declared_params or _is_waived(waivers, "UI_QUERY_PARAM_UNCONTROLLED", comp_rel or pid):
                    continue
                if has_controls:
                    diags.append(
                        Diagnostic(
                            "UI_QUERY_PARAM_UNCONTROLLED",
                            Severity.ERROR,
                            f"Page {pid} calls operation with OpenAPI query param {qp!r}, which is missing from pages[].controls[] and non_ui_params[].",
                            path=f".digoo/ir/changes/{change_id}.json",
                            fix_hint=f"Add a control with binds_query_param='{qp}' to page {pid} controls[], list '{qp}' in non_ui_params[] / approved ux_deviations[].waived_params[], or set ui_actions[].fixed_params on non-filter summary widgets.",
                        )
                    )
                elif comp_file is None or not re.search(rf"\b{re.escape(qp)}\b", comp_clean):
                    diags.append(
                        Diagnostic(
                            "UI_QUERY_PARAM_UNCONTROLLED",
                            Severity.ERROR if eff_track == "full" else Severity.WARN,
                            f"Page {pid} calls operation with OpenAPI query param {qp!r}, which is neither declared in pages[].controls[]/non_ui_params[] nor bound in {comp_rel or pid}.",
                            path=comp_rel or f".digoo/ir/changes/{change_id}.json",
                            fix_hint=f"Bind `{qp}` in `{comp_rel or pid}` and declare pages[].controls[], list `{qp}` in non_ui_params[], or set ui_actions[].fixed_params on non-filter widgets.",
                        )
                    )
                elif eff_track == "full":
                    diags.append(
                        Diagnostic(
                            "UI_QUERY_PARAM_UNCONTROLLED",
                            Severity.WARN,
                            f"Page {pid} references OpenAPI query param {qp!r} in {comp_rel}, but pages[].controls[] is empty so template/enum binding cannot be machine-verified.",
                            path=f".digoo/ir/changes/{change_id}.json",
                            fix_hint=f"Declare `{qp}` in page {pid} controls[] (binds_query_param) or non_ui_params[].",
                        )
                    )
    return diags


class UIWiringAnalyzer:
    name = "ui-wiring"

    def __init__(self, *, ast_backend: ComponentAstBackend | None = None) -> None:
        self.ast_backend: ComponentAstBackend = ast_backend if ast_backend is not None else get_ast_backend()
        self.backend = self.ast_backend.name

    def analyze(self, ctx: RunContext) -> list[Diagnostic]:
        assert ctx.change_id
        ir_path = ir_store.change_ir_path(ctx.root, ctx.change_id)
        if not ir_path.is_file():
            return [Diagnostic("UI_WIRING_NO_IR", Severity.ERROR, "Missing Change IR for ui-wiring check")]
        ch = json.loads(ir_path.read_text(encoding="utf-8"))
        waivers = _load_static_waivers(ch, root=ctx.root, change_id=ctx.change_id)
        actions = [a for a in (ch.get("ui_actions") or []) if isinstance(a, dict)]
        if not actions:
            return []

        page_comp_map: dict[str, Path] = {}
        for p in ch.get("pages") or []:
            if isinstance(p, dict) and p.get("id") and p.get("component_path"):
                cand = ctx.root / str(p["component_path"]).strip()
                if cand.is_file():
                    page_comp_map[str(p["id"]).strip()] = cand

        src_roots = ctx.options.get("frontend_roots") or ir_store.load_code_layout_roots(ctx.root).get("frontend")
        files = _filter_by_slice_or_fallback(ctx.root, ch, iter_source_files(ctx.root, FRONTEND_EXTS, src_roots=src_roots))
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
        raw_by_path: dict[Path, str] = {}
        cleaned_by_path: dict[Path, str] = {}
        for path in files:
            rel = path.relative_to(ctx.root).as_posix()
            raw = path.read_text(encoding="utf-8", errors="replace")
            cleaned = strip_c_like_comments(raw)
            raw_by_path[path] = raw
            cleaned_by_path[path] = cleaned
            corpus_parts.append(cleaned)

            for m in EMPTY_HANDLER_RE.finditer(cleaned):
                if _is_waived(waivers, "UI_EMPTY_HANDLER", rel):
                    continue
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
                if _is_waived(waivers, "UI_FAKE_TOAST", rel):
                    continue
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
            if path.suffix.lower() in (".vue", ".tsx", ".jsx"):
                diags.extend(_check_unreachable_after_nav(rel, raw, cleaned, waivers, ast_backend=self.ast_backend))

        corpus = "\n".join(corpus_parts)
        for act in actions:
            handler = str(act.get("handler") or "").strip()
            aid = str(act.get("id") or act.get("element_id") or "action")
            pid = str(act.get("page_id") or "").strip()
            elem_type = str(act.get("element_type") or "").strip().lower()
            comp_file = page_comp_map.get(pid)

            if comp_file is not None:
                comp_rel = comp_file.relative_to(ctx.root).as_posix()
                comp_raw = raw_by_path.get(comp_file)
                comp_clean = cleaned_by_path.get(comp_file)
                if comp_raw is None:
                    comp_raw = comp_file.read_text(encoding="utf-8", errors="replace")
                    comp_clean = strip_c_like_comments(comp_raw)
                assert comp_clean is not None
                helper_files = _resolve_local_imports(ctx.root, comp_file, comp_clean)
                helper_parts = []
                for hf in helper_files:
                    hclean = cleaned_by_path.get(hf)
                    if hclean is None:
                        hclean = strip_c_like_comments(hf.read_text(encoding="utf-8", errors="replace"))
                    helper_parts.append(hclean)
                helper_text = "\n".join(helper_parts)
                scope_corpus = comp_clean + ("\n" + helper_text if helper_text else "")
            else:
                comp_rel = ""
                comp_raw = ""
                comp_clean = corpus
                helper_text = corpus
                scope_corpus = corpus

            if handler:
                if not re.search(rf"\b{re.escape(handler)}\b", scope_corpus):
                    diags.append(
                        Diagnostic(
                            "UI_HANDLER_MISSING",
                            Severity.ERROR,
                            f"Declared UI action {aid!r} handler {handler!r} not found in {'page component ' + comp_rel if comp_rel else 'frontend source'}.",
                            path=comp_rel,
                            fix_hint=f"Implement and bind `{handler}` in the frontend page/component.",
                        )
                    )
                else:
                    if (
                        comp_file is not None
                        and elem_type != "lifecycle"
                        and comp_file.suffix.lower() in (".vue", ".tsx", ".jsx")
                        and not _is_waived(waivers, "UI_HANDLER_UNBOUND_IN_TEMPLATE", comp_rel)
                        and not _is_handler_bound_in_template(
                            comp_raw,
                            handler,
                            comp_file.suffix.lower() == ".vue",
                            ast_backend=self.ast_backend,
                            suffix=comp_file.suffix.lower(),
                        )
                    ):
                        diags.append(
                            Diagnostic(
                                "UI_HANDLER_UNBOUND_IN_TEMPLATE",
                                Severity.ERROR,
                                f"UI action {aid!r} handler {handler!r} is defined but not bound to any template event attribute in {comp_rel}.",
                                path=comp_rel,
                                fix_hint=f"Bind `{handler}` to the element event (e.g. `@click=\"{handler}\"` or `onClick={{{handler}}}`).",
                            )
                        )
                    diags.extend(
                        _check_orchestration_chain(
                            act,
                            handler,
                            comp_clean,
                            helper_text,
                            comp_rel,
                            waivers,
                            ast_backend=self.ast_backend,
                            suffix=comp_file.suffix.lower() if comp_file is not None else ".ts",
                        )
                    )

            for fld in list(act.get("request_fields") or []) + list(act.get("response_fields") or []):
                fname = str(fld).strip()
                if fname and not re.search(rf"\b{re.escape(fname)}\b", scope_corpus):
                    diags.append(
                        Diagnostic(
                            "UI_FIELD_DROPPED",
                            Severity.ERROR,
                            f"Declared UI action {aid!r} field {fname!r} is not bound in {'page component ' + comp_rel if comp_rel else 'frontend source'}.",
                            path=comp_rel,
                            fix_hint=f"Bind `{fname}` in form v-model/state or API payload/view rendering.",
                        )
                    )

        pages = [p for p in (ch.get("pages") or []) if isinstance(p, dict) and p.get("id")]
        if pages:
            diags.extend(
                _check_page_controls_and_query_params(
                    ctx.root,
                    ctx.change_id,
                    ch,
                    pages,
                    actions,
                    page_comp_map,
                    raw_by_path,
                    cleaned_by_path,
                    waivers,
                    track=ctx.track,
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

        ch = _load_change_doc(ctx.root, ctx.change_id)
        waivers = _load_static_waivers(ch, root=ctx.root, change_id=ctx.change_id)
        be_roots = ctx.options.get("backend_roots") or ir_store.load_code_layout_roots(ctx.root).get("backend")
        files = _filter_by_slice_or_fallback(ctx.root, ch, iter_source_files(ctx.root, BACKEND_EXTS, src_roots=be_roots))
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
                    if key in response_fields and not is_waived(m.start()) and not _is_waived(waivers, "BACKEND_HARDCODED_RESPONSE", rel):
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
                if camel in response_fields and not is_waived(m.start()) and not _is_waived(waivers, "BACKEND_HARDCODED_SETTER", rel):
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
                if _is_waived(waivers, "BACKEND_UNTYPED_MAP", rel):
                    continue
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
                if _is_waived(waivers, "BACKEND_ENTITY_EXPOSURE", rel):
                    continue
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
        contract_fields = {
            f
            for op in ops.values()
            for f in (op["request"] | op["response"] | (op.get("query", set()) - QUERY_ENVELOPE_PARAMS))
        } - ENVELOPE_FIELDS
        if not contract_fields:
            return []

        ir_path = ir_store.change_ir_path(ctx.root, ctx.change_id)
        if not ir_path.is_file():
            return [Diagnostic("FIELD_CONSISTENCY_NO_IR", Severity.ERROR, "Missing Change IR for field consistency check")]
        ch = json.loads(ir_path.read_text(encoding="utf-8"))
        waivers = _load_static_waivers(ch, root=ctx.root, change_id=ctx.change_id)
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

        # Code mode: verify DTO fields exist in slice DTO/contract backend files (avoiding unrelated repo-wide matches)
        be_roots = ctx.options.get("backend_roots") or ir_store.load_code_layout_roots(ctx.root).get("backend")
        all_be_files = iter_source_files(ctx.root, BACKEND_EXTS, src_roots=be_roots)
        sl = ch.get("slice") or {}
        slice_patterns = [str(p) for p in (list(sl.get("owned") or []) + list(sl.get("integration") or [])) if str(p).strip()]
        slice_be_files = [
            p for p in all_be_files if any(_matches_glob(p.relative_to(ctx.root).as_posix(), pat) for pat in slice_patterns)
        ] if slice_patterns else []
        backend_files = slice_be_files if slice_be_files else all_be_files
        dto_name_re = re.compile(r"(?:dto|vo|query|request|response|req|resp|model|schema|payload|params)", re.I)
        dto_files = [p for p in backend_files if dto_name_re.search(p.stem)]
        dto_search_files = dto_files if dto_files else backend_files
        sql_files = iter_source_files(ctx.root, SQL_EXTS)
        backend_text = "\n".join(p.read_text(encoding="utf-8", errors="replace") for p in dto_search_files)
        sql_text = "\n".join(p.read_text(encoding="utf-8", errors="replace") for p in sql_files)

        if backend_files:
            for field_name, m in sorted(by_api.items()):
                dto_field = str(m.get("dto_field") or field_name).strip()
                candidates = {dto_field, to_snake(dto_field), to_camel(dto_field)}
                if not any(re.search(rf"\b{re.escape(c)}\b", backend_text) for c in candidates if c):
                    if not _is_waived(waivers, "FIELD_DTO_MISSING", f".digoo/ir/changes/{ctx.change_id}.json"):
                        diags.append(
                            Diagnostic(
                                "FIELD_DTO_MISSING",
                                Severity.ERROR,
                                f"Contracted DTO field {dto_field!r} (for API field {field_name!r}) not found in backend source.",
                                fix_hint=f"Add typed DTO property `{dto_field}` matching OpenAPI.",
                            )
                        )

        if sql_files:
            # Extract per-table SQL snippets (CREATE/ALTER TABLE blocks) so `table.column`
            # mappings check the matching table when DDL is present instead of unrelated tables.
            table_sql: dict[str, str] = {}
            for stmt in re.split(r";", sql_text):
                tm = re.search(
                    r"\b(?:CREATE|ALTER)\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?(?:[`\"\[\]\w]+\.)?[`\"\[]?([A-Za-z_]\w*)[`\"\]]?",
                    stmt,
                    re.I,
                )
                if tm:
                    tkey = tm.group(1).lower()
                    table_sql[tkey] = table_sql.get(tkey, "") + "\n" + stmt

            for field_name, m in sorted(by_api.items()):
                db_col = str(m.get("db_column") or "").strip()
                if not db_col or db_col.upper() in DERIVED_SOURCES:
                    continue
                if "." in db_col:
                    table_name, col_only = db_col.rsplit(".", 1)
                    table_key = table_name.split(".")[-1].strip().strip("`\"[]").lower()
                    search_corpus = table_sql.get(table_key, sql_text)
                    scope_label = f"table '{table_key}'" if table_key in table_sql else "SQL schema/migrations"
                else:
                    col_only = db_col
                    search_corpus = sql_text
                    scope_label = "SQL schema/migrations"
                if not re.search(rf"\b{re.escape(col_only)}\b", search_corpus, re.I):
                    if not _is_waived(waivers, "FIELD_SQL_COLUMN_MISSING", f".digoo/ir/changes/{ctx.change_id}.json"):
                        diags.append(
                            Diagnostic(
                                "FIELD_SQL_COLUMN_MISSING",
                                Severity.ERROR,
                                f"Mapped DB column {db_col!r} (for API field {field_name!r}) not found in {scope_label}.",
                                fix_hint=f"Add column `{col_only}` to SQL migration or mark field as DERIVED.",
                            )
                        )

        return diags
