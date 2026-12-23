"""Static UI wiring antipattern detectors extracted from check-ui-wiring.py."""
from __future__ import annotations

import re
from pathlib import Path

from ui_wiring_core import (
    ALWAYS_EXCLUDED_DIRS,
    ALWAYS_EXCLUDED_FILE_GLOBS,
    EXPORTED_FUNC_RE,
    JS_KEYWORDS,
    QUERY_READ_RE,
    TEMPLATE_HANDLER_BIND_RE,
    UI_COMPONENT_EXTENSIONS,
    VOID_MUTATION_RE,
    candidate_api_names,
    find_function_definitions,
    matches_any_glob,
    strip_comments,
)

API_TRANSPORT_STEMS = {"request", "http", "axios", "client", "index"}
API_EXPORT_DECL_RE = re.compile(
    r"^\s*export\s+(?:(?:async\s+)?function\s+([A-Za-z_$][\w$]*)|(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=)",
    re.M,
)

SFC_TEMPLATE_RE = re.compile(r"<template\b[^>]*>([\s\S]*)</template>", re.I)
SFC_SCRIPT_RE = re.compile(r"<script\b[^>]*>([\s\S]*?)</script>", re.I)
DOM_ID_LOOKUP_RE = re.compile(
    r"""(?:\bdocument\.getElementById\(\s*['"]([A-Za-z_][\w-]*)['"]\s*\)"""
    r"""|\bdocument\.querySelector(?:All)?\(\s*['"]#([A-Za-z_][\w-]*)(?:[\s\[.:>~+,]|['"])"""
    r"""|\bbind\(\s*['"]#([A-Za-z_][\w-]*)(?:[\s\[.:>~+,]|['"])"""
    r"""|\b(?:showMask|renderForm)\(\s*['"]([A-Za-z_][\w-]*)['"])"""
)
GLOBAL_ROOT_IDS = {"app", "root", "__nuxt", "__next"}
JS_HREF_ANCHOR_RE = re.compile(r"""<a\b([^>]*\bhref\s*=\s*['"]\s*javascript:[^'"]*['"][^>]*)>""", re.I)
INLINE_CLICK_ATTR_RE = re.compile(r"""(?:@click|v-on:click|onClick)\s*=""", re.I)
CLASS_ATTR_RE = re.compile(r"""(?<![A-Za-z0-9_-])class\s*=\s*['"]([^'"]+)['"]""", re.I)
ID_ATTR_RE = re.compile(r"""(?<![A-Za-z0-9_-])id\s*=\s*['"]([^'"]+)['"]""", re.I)


def find_missing_dom_targets(stripped_files: dict[str, str]) -> list[dict]:
    """Detect imperative DOM ID lookups in SFC <script> that do not exist in <template> or dynamic script HTML."""
    findings: list[dict] = []
    for rel, text in sorted(stripped_files.items()):
        if Path(rel).suffix.lower() != ".vue":
            continue
        tpl_m = SFC_TEMPLATE_RE.search(text)
        scr_m = SFC_SCRIPT_RE.search(text)
        if not tpl_m or not scr_m:
            continue
        tpl = tpl_m.group(1)
        scr = scr_m.group(1)
        scr_offset = scr_m.start(1)
        seen: set[str] = set()
        for m in DOM_ID_LOOKUP_RE.finditer(scr):
            dom_id = m.group(1) or m.group(2) or m.group(3) or m.group(4)
            if not dom_id or dom_id in GLOBAL_ROOT_IDS or dom_id in seen:
                continue
            seen.add(dom_id)
            esc = re.escape(dom_id)
            in_tpl = bool(re.search(rf"""\bid\s*=\s*['"]{esc}['"]""", tpl))
            in_dyn = bool(
                re.search(rf"""\bid\s*=\s*['"]{esc}['"]""", scr)
                or re.search(rf"""\bid\s*:\s*['"]{esc}['"]""", scr)
                or re.search(rf"""setAttribute\(\s*['"]id['"]\s*,\s*['"]{esc}['"]""", scr)
            )
            if not in_tpl and not in_dyn:
                line_no = text.count("\n", 0, scr_offset + m.start()) + 1
                findings.append({
                    "kind": "missing_dom_target",
                    "file": rel,
                    "line": line_no,
                    "dom_id": dom_id,
                    "message": (
                        f"{rel}:{line_no}: script references DOM id #{dom_id} "
                        "which does not exist in <template> or dynamic script markup"
                    ),
                })
    return findings


EMPTY_SELECT_RE = re.compile(r"<select\b([^>]*)>\s*</select>", re.I)


def find_unpopulated_selects(stripped_files: dict[str, str]) -> list[dict]:
    """Detect empty <select></select> elements with no static <option>, v-for, or script population."""
    findings: list[dict] = []
    for rel, text in sorted(stripped_files.items()):
        if Path(rel).suffix.lower() not in UI_COMPONENT_EXTENSIONS:
            continue
        tpl_m = SFC_TEMPLATE_RE.search(text)
        scr_m = SFC_SCRIPT_RE.search(text)
        tpl = tpl_m.group(1) if tpl_m else text
        tpl_offset = tpl_m.start(1) if tpl_m else 0
        scr = scr_m.group(1) if scr_m else ""
        for m in EMPTY_SELECT_RE.finditer(tpl):
            attrs = m.group(1)
            if re.search(r"\b(?:v-html|v-bind:options|:options)\b", attrs, re.I):
                continue
            id_m = ID_ATTR_RE.search(attrs)
            ref_m = re.search(r"""\bref\s*=\s*['"]([^'"]+)['"]""", attrs, re.I)
            sel_id = id_m.group(1).strip() if id_m else ""
            sel_ref = ref_m.group(1).strip() if ref_m else ""
            populated = False
            if sel_id and re.search(rf"""['"]#?{re.escape(sel_id)}['"]""", scr):
                populated = True
            if sel_ref and re.search(rf"\b{re.escape(sel_ref)}\b", scr):
                populated = True
            if not populated:
                line_no = text.count("\n", 0, tpl_offset + m.start()) + 1
                label = f"#{sel_id}" if sel_id else "<select>"
                findings.append({
                    "kind": "unpopulated_select",
                    "file": rel,
                    "line": line_no,
                    "select_id": sel_id,
                    "message": (
                        f"{rel}:{line_no}: empty <select> {label} has no <option> children "
                        "and is never populated in <script>"
                    ),
                })
    return findings


def find_dead_javascript_links(stripped_files: dict[str, str]) -> list[dict]:
    """Detect <a href='javascript:...'> elements without inline click handlers or delegated script bindings."""
    findings: list[dict] = []
    for rel, text in sorted(stripped_files.items()):
        if Path(rel).suffix.lower() not in UI_COMPONENT_EXTENSIONS:
            continue
        scr_m = SFC_SCRIPT_RE.search(text)
        scr = scr_m.group(1) if scr_m else text
        has_delegated_nav = bool(re.search(r"\b(?:bindSidebar|addEventListener)\s*\(", scr))
        for m in JS_HREF_ANCHOR_RE.finditer(text):
            attrs = m.group(1)
            if INLINE_CLICK_ATTR_RE.search(attrs):
                continue
            id_m = ID_ATTR_RE.search(attrs)
            cls_m = CLASS_ATTR_RE.search(attrs)
            tokens: list[str] = []
            if id_m:
                tokens.append(f"#{id_m.group(1).strip()}")
                tokens.append(id_m.group(1).strip())
            if cls_m:
                for cls in cls_m.group(1).split():
                    tokens.append(f".{cls}")
            bound_in_script = has_delegated_nav or any(tok in scr for tok in tokens)
            if not bound_in_script:
                line_no = text.count("\n", 0, m.start()) + 1
                findings.append({
                    "kind": "dead_javascript_link",
                    "file": rel,
                    "line": line_no,
                    "message": (
                        f"{rel}:{line_no}: <a href='javascript:...'> has no click handler "
                        "or delegated event binding in <script>"
                    ),
                })
    return findings


TREE_CONTAINER_RE = re.compile(r"<div([^>]*\bid\s*=\s*['\"]tree['\"][^>]*)>", re.I)
TBODY_BLOCK_RE = re.compile(r"<tbody([^>]*)>([\s\S]*?)</tbody>", re.I)
ROW_ACTION_ANCHOR_RE = re.compile(
    r"<a([^>]*\bdata-(?:act|edit|perm|pick|toggle|del)\b[^>]*)>", re.I
)
MODAL_MASK_RE = re.compile(
    r"<div([^>]*\bclass\s*=\s*['\"][^'\"]*\bmask\b[^'\"]*['\"][^>]*)>", re.I
)
MODAL_VISIBILITY_ATTR_RE = re.compile(r"(?::class|v-bind:class|v-show|v-if)\s*=", re.I)
BUTTON_OPEN_TAG_RE = re.compile(r"<button([^>]*)>", re.I)


def find_unbound_template_controls(stripped_files: dict[str, str]) -> list[dict]:
    """Detect unbound Vue <template> menus, table row actions, modal masks, and id-bearing buttons."""
    findings: list[dict] = []
    for rel, text in sorted(stripped_files.items()):
        if Path(rel).suffix.lower() != ".vue":
            continue
        tpl_m = SFC_TEMPLATE_RE.search(text)
        if not tpl_m:
            continue
        tpl = tpl_m.group(1)
        tpl_offset = tpl_m.start(1)
        scr_m = SFC_SCRIPT_RE.search(text)
        scr = scr_m.group(1) if scr_m else ""

        # 1. Sidebar menu tree (#tree) containing .leaf items must have @click or script binding
        for m in TREE_CONTAINER_RE.finditer(tpl):
            attrs = m.group(1)
            if INLINE_CLICK_ATTR_RE.search(attrs):
                continue
            has_leaf_click = bool(
                re.search(r"<[^>]*class\s*=\s*['\"][^'\"]*\bleaf\b[^'\"]*['\"][^>]*(?:@click|v-on:click)", tpl, re.I)
            )
            has_script_bind = bool(
                re.search(r"(?:bindSidebar|#tree|\.leaf)", scr)
                and re.search(r"addEventListener|bindSidebar", scr)
            )
            if not has_leaf_click and not has_script_bind:
                line_no = text.count("\n", 0, tpl_offset + m.start()) + 1
                findings.append({
                    "kind": "unbound_menu_tree",
                    "file": rel,
                    "line": line_no,
                    "message": (
                        f"{rel}:{line_no}: sidebar menu tree '#tree' has no @click navigation "
                        "binding in <template> or <script>"
                    ),
                })

        # 2. Table row action links (<a data-act/edit/perm/toggle>) inside <tbody>
        for tb_m in TBODY_BLOCK_RE.finditer(tpl):
            tb_attrs, tb_body = tb_m.group(1), tb_m.group(2)
            if INLINE_CLICK_ATTR_RE.search(tb_attrs):
                continue
            action_anchors = list(ROW_ACTION_ANCHOR_RE.finditer(tb_body))
            if not action_anchors:
                continue
            if all(INLINE_CLICK_ATTR_RE.search(a.group(1)) for a in action_anchors):
                continue
            has_script_delegate = bool(
                re.search(r"addEventListener", scr)
                and re.search(r"data-act|data-edit|data-perm|data-toggle|#tbody", scr)
            )
            if not has_script_delegate:
                line_no = text.count("\n", 0, tpl_offset + tb_m.start()) + 1
                findings.append({
                    "kind": "unbound_table_actions",
                    "file": rel,
                    "line": line_no,
                    "message": (
                        f"{rel}:{line_no}: table row action links inside <tbody> have no "
                        "@click binding (direct or delegated)"
                    ),
                })

        # 3. Modal mask overlays (<div class="mask" id="...">) must have reactive visibility
        for m in MODAL_MASK_RE.finditer(tpl):
            attrs = m.group(1)
            if MODAL_VISIBILITY_ATTR_RE.search(attrs):
                continue
            id_m = ID_ATTR_RE.search(attrs)
            mask_id = id_m.group(1).strip() if id_m else ""
            bound_in_script = bool(
                mask_id and re.search(rf"""['"]#?{re.escape(mask_id)}['"]""", scr)
            )
            if not bound_in_script:
                line_no = text.count("\n", 0, tpl_offset + m.start()) + 1
                label = f"#{mask_id}" if mask_id else ".mask"
                findings.append({
                    "kind": "unbound_modal",
                    "file": rel,
                    "line": line_no,
                    "message": (
                        f"{rel}:{line_no}: modal container {label} has no reactive visibility "
                        "binding (:class / v-show / v-if) and is never toggled in <script>"
                    ),
                })

        # 4. Buttons with explicit id (non-disabled) or sidebar collapse icon-btn must have @click
        for m in BUTTON_OPEN_TAG_RE.finditer(tpl):
            attrs = m.group(1)
            if INLINE_CLICK_ATTR_RE.search(attrs):
                continue
            if re.search(r"\bdisabled\b", attrs, re.I):
                continue
            id_m = ID_ATTR_RE.search(attrs)
            btn_id = id_m.group(1).strip() if id_m else ""
            is_collapse_btn = bool(
                re.search(r"\bclass\s*=\s*['\"][^'\"]*\bicon-btn\b", attrs, re.I)
            )
            if not btn_id and not is_collapse_btn:
                continue
            if btn_id and re.search(rf"""['"]#?{re.escape(btn_id)}['"]""", scr):
                continue
            line_no = text.count("\n", 0, tpl_offset + m.start()) + 1
            label = f"#{btn_id}" if btn_id else ".icon-btn"
            findings.append({
                "kind": "unbound_button",
                "file": rel,
                "line": line_no,
                "message": (
                    f"{rel}:{line_no}: button {label} has no click event binding in "
                    "<template> or <script>"
                ),
            })

    return findings


REACTIVE_ARRAY_REF_RE = re.compile(
    r"\bconst\s+([A-Za-z_][A-Za-z0-9_]*)\s*=\s*ref(?:<[^()]*>)?\(\s*\[\s*\]\s*\)"
)
COMPUTED_DECL_RE = re.compile(
    r"\bconst\s+([A-Za-z_][A-Za-z0-9_]*)\s*=\s*computed\s*\("
)
FUNC_DECL_START_RE = re.compile(
    r"\b(?:async\s+)?function\s+([A-Za-z_][A-Za-z0-9_]*)\s*\("
)
IDENT_TOKEN_RE = re.compile(r"\b[A-Za-z_][A-Za-z0-9_]*\b")
IGNORED_ARRAY_STATE_RE = re.compile(
    r"^(?:selected|checked|expanded|pending|active|error|warning|toast)|Ids$",
    re.I,
)


def _extract_balanced_span(text: str, open_pos: int, open_ch: str, close_ch: str) -> str:
    depth = 0
    for idx in range(open_pos, len(text)):
        ch = text[idx]
        if ch == open_ch:
            depth += 1
        elif ch == close_ch:
            depth -= 1
            if depth == 0:
                return text[open_pos : idx + 1]
    return text[open_pos:]


def find_static_template_data_antipatterns(stripped_files: dict[str, str]) -> list[dict]:
    """Detect Vue SFCs that fetch API data in <script> but still render static prototype rows/unrendered list state."""
    findings: list[dict] = []
    for rel, text in sorted(stripped_files.items()):
        if not rel.lower().endswith(".vue"):
            continue
        tpl_m = SFC_TEMPLATE_RE.search(text)
        if not tpl_m:
            continue
        tpl = tpl_m.group(1)
        tpl_offset = tpl_m.start(1)
        scr_m = SFC_SCRIPT_RE.search(text)
        scr = scr_m.group(1) if scr_m else ""
        scr_offset = scr_m.start(1) if scr_m else 0
        if not scr:
            continue

        # 1. Static hardcoded <tr> rows inside <tbody> without v-for when <script> calls async APIs
        if re.search(r"\bawait\b", scr):
            for m in TBODY_BLOCK_RE.finditer(tpl):
                attrs, body = m.group(1), m.group(2)
                if re.search(r"\bv-for\s*=", body, re.I):
                    continue
                tr_count = len(re.findall(r"<tr(?=[\s>])", body, re.I))
                looks_like_data_table = bool(
                    re.search(
                        r"""\b(?:id\s*=\s*['"]tbody['"]|data-i\s*=|data-act\s*=|data-edit\s*=)""",
                        attrs + " " + body,
                        re.I,
                    )
                )
                if tr_count >= 3 or (tr_count >= 2 and looks_like_data_table):
                    line_no = text.count("\n", 0, tpl_offset + m.start()) + 1
                    findings.append({
                        "kind": "static_table_rows",
                        "file": rel,
                        "line": line_no,
                        "message": (
                            f"{rel}:{line_no}: <tbody> contains {tr_count} hardcoded static <tr> rows "
                            "without v-for while <script> fetches async API data; replace static "
                            "prototype rows with reactive v-for rendering"
                        ),
                    })

        # 2. Array ref([]) populated in <script setup> but never rendered in <template> (directly or via computed/helper)
        if re.search(r"<script\b[^>]*\bsetup\b", text, re.I):
            rendered_symbols = set(IDENT_TOKEN_RE.findall(tpl))
            symbol_deps: dict[str, set[str]] = {}
            for cm in COMPUTED_DECL_RE.finditer(scr):
                cname = cm.group(1)
                span = _extract_balanced_span(scr, cm.end() - 1, "(", ")")
                symbol_deps.setdefault(cname, set()).update(IDENT_TOKEN_RE.findall(span))
            # Propagate template-referenced symbols backwards through computed definitions only
            # (event handlers like @click="loadOrgs" populate state but do NOT render it)
            for _ in range(4):
                added = False
                for sym, deps in symbol_deps.items():
                    if sym in rendered_symbols:
                        before = len(rendered_symbols)
                        rendered_symbols.update(deps)
                        if len(rendered_symbols) > before:
                            added = True
                if not added:
                    break

            for rm in REACTIVE_ARRAY_REF_RE.finditer(scr):
                var_name = rm.group(1)
                if IGNORED_ARRAY_STATE_RE.search(var_name):
                    continue
                if not re.search(rf"\b{re.escape(var_name)}\.value\s*=", scr):
                    continue
                if var_name not in rendered_symbols:
                    line_no = text.count("\n", 0, scr_offset + rm.start()) + 1
                    findings.append({
                        "kind": "unrendered_api_state",
                        "file": rel,
                        "line": line_no,
                        "message": (
                            f"{rel}:{line_no}: reactive list state {var_name!r} is populated in "
                            "<script> but never rendered in <template> (directly or via computed); "
                            "API responses will not refresh the UI"
                        ),
                    })

    return findings


def find_fake_static_inputs(stripped_files: dict[str, str]) -> list[dict]:
    """Flag static non-input tags (e.g. <span>请输入手机号</span>) used as fake inputs in templates."""
    findings: list[dict] = []
    fake_input_re = re.compile(
        r"<(?P<tag>span|div|p|text|view)\b(?P<attrs>[^>]*)>\s*"
        r"(?P<text>(?:请输入|请设置|请填写|搜索)[^<{]{1,24})\s*</(?P=tag)>",
        re.I,
    )
    placeholder_class_re = re.compile(r"""\bclass\s*=\s*['"][^'"]*\b(?:ph|fin|placeholder|input)\b""", re.I)

    for rel, text in sorted(stripped_files.items()):
        if Path(rel).suffix.lower() not in UI_COMPONENT_EXTENSIONS:
            continue
        tpl_m = SFC_TEMPLATE_RE.search(text)
        if not tpl_m:
            continue
        tpl = tpl_m.group(1)
        tpl_offset = tpl_m.start(1)
        for m in fake_input_re.finditer(tpl):
            attrs = m.group("attrs") or ""
            label = m.group("text").strip()
            # Match either explicit placeholder/input class or <span>/<text> containing "请输入..."/"请设置..."
            if m.group("tag").lower() in ("span", "text") or placeholder_class_re.search(attrs):
                if re.search(r"(?:@click|@tap|v-model)", attrs, re.I):
                    continue
                line_no = text.count("\n", 0, tpl_offset + m.start()) + 1
                findings.append({
                    "kind": "fake_static_input",
                    "file": rel,
                    "line": line_no,
                    "message": (
                        f"{rel}:{line_no}: static <{m.group('tag')}> renders input placeholder "
                        f"{label!r} without a real <input>/<textarea>/form-field binding"
                    ),
                })
    return findings


def find_unbound_csv_handlers(
    actions: list[dict[str, str]],
    stripped_files: dict[str, str],
    all_func_defs: dict[str, list[dict]],
) -> list[dict]:
    """Flag CSV-declared UI handlers that are defined in <script> but never bound in any <template>."""
    findings: list[dict] = []
    has_ui_templates = False
    directly_bound: set[str] = set()
    func_bodies: dict[str, list[str]] = {}

    for rel, text in stripped_files.items():
        for d in all_func_defs.get(rel, []):
            func_bodies.setdefault(d["name"], []).append(d.get("body", ""))
        if Path(rel).suffix.lower() not in UI_COMPONENT_EXTENSIONS:
            continue
        tpl_m = SFC_TEMPLATE_RE.search(text)
        if not tpl_m:
            continue
        has_ui_templates = True
        tpl = tpl_m.group(1)
        for m in TEMPLATE_HANDLER_BIND_RE.finditer(tpl):
            name = m.group(1) or m.group(2)
            if name:
                directly_bound.add(name)
        # Also catch template expressions like @click="foo()" or @keyup.enter="foo"
        for m in re.finditer(
            r"""(?:@[\w.-]+|v-on:[\w.-]+|on[A-Z]\w*)\s*=\s*(?:["']([^"']+)["']|\{([^}]+)\})""",
            tpl,
        ):
            expr = m.group(1) or m.group(2) or ""
            for ident in IDENT_TOKEN_RE.findall(expr):
                if ident not in JS_KEYWORDS:
                    directly_bound.add(ident)

    if not has_ui_templates:
        return findings

    # Propagate reachability: if a template-bound handler calls another handler, mark it reachable.
    reachable = set(directly_bound)
    for _ in range(4):
        added = False
        for caller in list(reachable):
            for body in func_bodies.get(caller, []):
                for ident in IDENT_TOKEN_RE.findall(body):
                    if ident in func_bodies and ident not in reachable:
                        reachable.add(ident)
                        added = True
        if not added:
            break

    seen_handlers: set[str] = set()
    for row in actions:
        element_type = row.get("element_type", "").strip().lower()
        if element_type == "lifecycle":
            continue
        handler = row.get("handler", "").strip()
        if not handler or handler in seen_handlers:
            continue
        if handler not in func_bodies:
            # Missing handler is already reported by the primary CSV check.
            continue
        if handler not in reachable:
            seen_handlers.add(handler)
            findings.append({
                "kind": "unbound_csv_handler",
                "page_id": row.get("page_id", "").strip(),
                "element_id": row.get("element_id", "").strip(),
                "handler": handler,
                "message": (
                    f"{row.get('page_id', '').strip()}/{row.get('element_id', '').strip()}: "
                    f"handler {handler!r} is defined in script but never bound in any UI <template>"
                ),
            })
    return findings


def find_empty_modal_containers(stripped_files: dict[str, str]) -> list[dict]:
    """Flag empty list/tree/table placeholder containers inside modals/drawers (e.g. <div id='pk-rows'></div>)."""
    findings: list[dict] = []
    empty_container_re = re.compile(
        r"<(?P<tag>div|ul|tbody)\b(?P<attrs>[^>]*\b(?:id|class)\s*=\s*['\"][^'\"]*"
        r"(?:pk-tree|pk-rows|modal-list|picker-list|picker-tree|member-list|tree-body|rows-body)"
        r"[^'\"]*['\"][^>]*)>\s*</(?P=tag)>",
        re.I,
    )
    id_attr_re = re.compile(r"""\bid\s*=\s*['"]([^'"]+)['"]""", re.I)

    for rel, text in sorted(stripped_files.items()):
        if Path(rel).suffix.lower() not in UI_COMPONENT_EXTENSIONS:
            continue
        tpl_m = SFC_TEMPLATE_RE.search(text)
        if not tpl_m:
            continue
        tpl = tpl_m.group(1)
        tpl_offset = tpl_m.start(1)
        scr_m = SFC_SCRIPT_RE.search(text)
        scr = scr_m.group(1) if scr_m else ""
        for m in empty_container_re.finditer(tpl):
            attrs = m.group("attrs") or ""
            id_m = id_attr_re.search(attrs)
            dom_id = id_m.group(1) if id_m else ""
            # If script imperatively writes to this element by ID, skip here
            if dom_id and re.search(rf"""['"]#?{re.escape(dom_id)}['"]""", scr):
                continue
            line_no = text.count("\n", 0, tpl_offset + m.start()) + 1
            findings.append({
                "kind": "empty_modal_container",
                "file": rel,
                "line": line_no,
                "message": (
                    f"{rel}:{line_no}: empty modal/picker container <{m.group('tag')}> "
                    f"({dom_id or 'unnamed'}) has no reactive v-for or child content"
                ),
            })
    return findings


def find_inline_fake_success_toasts(stripped_files: dict[str, str]) -> list[dict]:
    """Flag inline template handlers that emit a toast without calling any real action/API function."""
    findings: list[dict] = []
    inline_evt_re = re.compile(
        r"""(?:@click|@tap|@confirm|@submit|v-on:click)(?:\.[A-Za-z0-9_-]+)*\s*=\s*(?:"([^"]+)"|'([^']+)')"""
    )
    success_toast_re = re.compile(
        r"\b(?:ElMessage\.success|message\.success|Toast\.success|uni\.showToast)\s*\("
    )
    info_toast_re = re.compile(
        r"\b(?:ElMessage\.(?:info|warning)|message\.(?:info|warning)|Toast\.(?:info|warning))\s*\("
    )
    func_call_re = re.compile(r"\b([A-Za-z_$][\w$]*)\s*\(")
    ignored_calls = {
        "ElMessage", "message", "Toast", "uni", "success", "info", "warning",
        "error", "showToast", "Boolean", "String", "Number", "Array",
    }

    for rel, text in sorted(stripped_files.items()):
        if Path(rel).suffix.lower() not in UI_COMPONENT_EXTENSIONS:
            continue
        tpl_m = SFC_TEMPLATE_RE.search(text)
        if not tpl_m:
            continue
        tpl = tpl_m.group(1)
        tpl_offset = tpl_m.start(1)
        for m in inline_evt_re.finditer(tpl):
            expr = (m.group(1) or m.group(2) or "").strip()
            is_success = bool(success_toast_re.search(expr))
            is_info = bool(info_toast_re.search(expr))
            if not is_success and not is_info:
                continue
            calls = [
                c for c in func_call_re.findall(expr)
                if c not in ignored_calls and c not in JS_KEYWORDS
            ]
            # Allow info/warning toasts if paired with real state mutation (e.g. `foo = bar`)
            has_state_assign = bool(re.search(r"(?<![=!<>])=(?!=)", expr))
            if not calls and (is_success or not has_state_assign):
                line_no = text.count("\n", 0, tpl_offset + m.start()) + 1
                kind = "inline_fake_success_toast" if is_success else "inline_placeholder_toast"
                label = "success toast" if is_success else "placeholder info/warning toast"
                findings.append({
                    "kind": kind,
                    "file": rel,
                    "line": line_no,
                    "message": (
                        f"{rel}:{line_no}: inline event handler shows a {label} "
                        "without calling any real action/API function"
                    ),
                })
    return findings


def find_dropped_form_fields(
    stripped_files: dict[str, str],
    all_func_defs: dict[str, list[dict]],
    api_files: dict[str, str],
) -> list[dict]:
    """Flag v-model form fields bound in <template> that are silently omitted when submitting to a mutation API."""
    findings: list[dict] = []
    api_names = collect_api_function_names(api_files)
    mutation_names = {name for name in api_names if is_mutation_api_name(name)}
    if not mutation_names:
        return findings

    vmodel_field_re = re.compile(
        r"""\bv-model(?:\.[A-Za-z0-9_-]+)*\s*=\s*["']([A-Za-z_$][\w$]*)\.([A-Za-z_$][\w$]*)["']"""
    )
    client_only_fields = {
        "confirmPassword", "passwordConfirm", "rePassword", "agree", "agreed",
        "agreement", "captchaChecked", "rememberMe",
    }

    for rel, text in sorted(stripped_files.items()):
        if Path(rel).suffix.lower() not in UI_COMPONENT_EXTENSIONS:
            continue
        tpl_m = SFC_TEMPLATE_RE.search(text)
        scr_m = SFC_SCRIPT_RE.search(text)
        if not tpl_m or not scr_m:
            continue
        tpl = tpl_m.group(1)
        tpl_offset = tpl_m.start(1)

        # Collect form object -> {field: line_no} from template v-model bindings
        form_fields: dict[str, dict[str, int]] = {}
        for m in vmodel_field_re.finditer(tpl):
            obj_name, field_name = m.group(1), m.group(2)
            if field_name in client_only_fields:
                continue
            line_no = text.count("\n", 0, tpl_offset + m.start()) + 1
            form_fields.setdefault(obj_name, {}).setdefault(field_name, line_no)

        if not form_fields:
            continue

        file_funcs = all_func_defs.get(rel, [])
        if not file_funcs:
            continue

        # Identify functions in this file that call a mutation API
        mutation_funcs: list[dict] = []
        for fn in file_funcs:
            body = fn.get("body", "")
            if any(re.search(rf"\b{re.escape(mname)}\s*\(", body) for mname in mutation_names):
                mutation_funcs.append(fn)

        if not mutation_funcs:
            continue

        for obj_name, fields_map in sorted(form_fields.items()):
            if len(fields_map) < 2:
                continue
            # Find mutation functions that reference this form object
            relevant_bodies = [
                fn.get("body", "")
                for fn in mutation_funcs
                if re.search(rf"\b{re.escape(obj_name)}\b", fn.get("body", ""))
            ]
            if not relevant_bodies:
                continue
            combined = "\n".join(relevant_bodies)
            # If the form object is spread or passed whole (e.g., `...form`, `save(form)`, `Object.assign(..., form)`), all fields are sent
            if re.search(rf"\.\.\.\s*{re.escape(obj_name)}\b", combined):
                continue
            if re.search(rf"\(\s*{re.escape(obj_name)}(?:\.value)?\s*(?:,|\))", combined):
                continue
            # Otherwise check each v-model bound field is referenced in the submit handler(s)
            dropped = [
                (fname, lno)
                for fname, lno in fields_map.items()
                if not re.search(rf"\b{re.escape(obj_name)}(?:\.value)?\.{re.escape(fname)}\b", combined)
            ]
            if dropped:
                dropped_names = ", ".join(f"{obj_name}.{f}" for f, _ in dropped)
                first_line = dropped[0][1]
                findings.append({
                    "kind": "dropped_form_field",
                    "file": rel,
                    "line": first_line,
                    "form_object": obj_name,
                    "dropped_fields": [f for f, _ in dropped],
                    "message": (
                        f"{rel}:{first_line}: form object {obj_name!r} binds editable v-model field(s) "
                        f"[{dropped_names}] in <template> that are never included in any mutation API submit handler"
                    ),
                })
    return findings


def _collect_reachable_body(start_name: str, func_bodies: dict[str, list[str]]) -> str:
    """Collect a handler body plus the bodies of helpers it reaches (depth ≤ 5)."""
    visited: set[str] = set()
    queue = [start_name]
    chunks: list[str] = []
    depth = 0
    while queue and depth < 5:
        next_queue: list[str] = []
        for fname in queue:
            if fname in visited:
                continue
            visited.add(fname)
            for body in func_bodies.get(fname, []):
                chunks.append(body)
                for ident in IDENT_TOKEN_RE.findall(body):
                    if ident in func_bodies and ident not in visited:
                        next_queue.append(ident)
        queue = next_queue
        depth += 1
    return "\n".join(chunks)


def collect_api_function_names(api_files: dict[str, str]) -> set[str]:
    """Collect function names exported by API modules that a handler could call."""
    names: set[str] = set()
    for _rel, text in api_files.items():
        for d in find_function_definitions(text):
            if d.get("name"):
                names.add(d["name"])
        for m in EXPORTED_FUNC_RE.finditer(text):
            name = m.group(1) or m.group(2)
            if name:
                names.add(name)
    return names


def find_handler_api_mismatches(
    actions: list[dict[str, str]],
    all_func_defs: dict[str, list[dict]],
    api_files: dict[str, str],
    openapi_paths: dict[str, str],
) -> list[dict]:
    """Verify each CSV api-action handler (or its transitive callees) actually calls its declared operation_id."""
    findings: list[dict] = []
    func_bodies: dict[str, list[str]] = {}
    for _rel, defs in all_func_defs.items():
        for d in defs:
            func_bodies.setdefault(d["name"], []).append(d.get("body", ""))

    seen_pairs: set[tuple[str, str]] = set()
    for row in actions:
        if row.get("action_type", "").strip() != "api":
            continue
        handler = row.get("handler", "").strip()
        op_id = row.get("operation_id", "").strip()
        if not handler or not op_id or handler not in func_bodies:
            continue
        pair = (handler, op_id)
        if pair in seen_pairs:
            continue
        seen_pairs.add(pair)
        candidates = candidate_api_names(op_id, api_files, openapi_paths)
        combined_body = _collect_reachable_body(handler, func_bodies)
        if not combined_body:
            continue
        matched = any(
            re.search(rf"\b{re.escape(cand)}\s*\(", combined_body)
            for cand in candidates
        )
        if not matched:
            findings.append({
                "kind": "handler_api_mismatch",
                "page_id": row.get("page_id", "").strip(),
                "element_id": row.get("element_id", "").strip(),
                "handler": handler,
                "operation_id": op_id,
                "message": (
                    f"{row.get('page_id', '').strip()}/{row.get('element_id', '').strip()}: "
                    f"handler {handler!r} never calls declared API {op_id!r} "
                    f"(candidates: {candidates}) directly or via helper functions"
                ),
            })
    return findings


def is_mutation_api_name(name: str) -> bool:
    """Classify an API module function as a server-side mutation rather than a query.

    Local-ui handlers may legitimately fetch option lists while opening a form;
    the design still expresses those reads through select ``options_source``
    rows. A handler that writes through an API, however, is a server-backed
    action that must be declared as an ``api`` row. Unknown names fail closed
    (mutation) unless they read like a query.
    """
    return bool(VOID_MUTATION_RE.match(name)) or not bool(QUERY_READ_RE.match(name))


def find_local_action_mutation_calls(
    actions: list[dict[str, str]],
    all_func_defs: dict[str, list[dict]],
    api_files: dict[str, str],
) -> list[dict]:
    """Flag local-ui / local-only rows whose handler reaches a mutating API function.

    A handler that writes through an API is a server-backed action even when the
    row says ``local-ui``; the contract and the code drift apart and downstream
    review (Stage 09) starts from the wrong premise. Treat it as a wiring
    failure: the row must be declared as ``api`` with its operation_id and
    response_fields, or the API call must move to its own api row. Query-only
    calls (``list*``/``get*``/``fetch*``...) are allowed because modal openers
    commonly hydrate form options.
    """
    findings: list[dict] = []
    func_bodies: dict[str, list[str]] = {}
    for _rel, defs in all_func_defs.items():
        for d in defs:
            func_bodies.setdefault(d["name"], []).append(d.get("body", ""))
    api_names = collect_api_function_names(api_files)
    mutation_names = {name for name in api_names if is_mutation_api_name(name)}
    if not mutation_names:
        return findings
    seen: set[tuple[str, str]] = set()
    for row in actions:
        action_type = row.get("action_type", "").strip().lower()
        if action_type not in ("local-ui", "local-only"):
            continue
        handler = row.get("handler", "").strip()
        if not handler or handler not in func_bodies or handler in api_names:
            continue
        page_id = row.get("page_id", "").strip()
        element_id = row.get("element_id", "").strip()
        key = (page_id, element_id)
        if key in seen:
            continue
        seen.add(key)
        body = _collect_reachable_body(handler, func_bodies)
        if not body:
            continue
        hits = sorted(
            name
            for name in mutation_names
            if re.search(rf"\b{re.escape(name)}\s*\(", body)
        )
        if not hits:
            continue
        findings.append({
            "kind": "local_action_mutation_call",
            "page_id": page_id,
            "element_id": element_id,
            "handler": handler,
            "api_functions": hits,
            "message": (
                f"{page_id}/{element_id}: handler {handler!r} calls mutating API function(s) {hits} "
                f"but the row declares action_type={action_type!r}; declare it as api with "
                "operation_id/response_fields, or move the API call to its own api row"
            ),
        })
    return findings



def find_noop_harness_shims(root: Path, source_roots: list[str]) -> list[dict]:
    """Flag empty no-op navigation or toast implementations inside sibling harness/ preview shells."""
    findings: list[dict] = []
    noop_shim_re = re.compile(
        r"\b(navigateTo|redirectTo|reLaunch|navigateBack|showToast)\s*(?::\s*(?:async\s+)?function)?\s*\([^)]*\)\s*\{\s*\}"
    )
    checked_dirs: set[Path] = set()
    root_resolved = root.resolve()

    for sr in source_roots:
        sr_path = (root_resolved / sr).resolve()
        # Look for sibling harness/ next to src/ (e.g. platform/agriculture-app/harness)
        candidates = [sr_path.parent / "harness", sr_path / "harness"]
        for cand in candidates:
            if not cand.is_dir() or cand in checked_dirs:
                continue
            checked_dirs.add(cand)
            for p in sorted(cand.rglob("*")):
                if not p.is_file() or p.suffix.lower() not in {".ts", ".js", ".mjs"}:
                    continue
                if any(part in ALWAYS_EXCLUDED_DIRS for part in p.parts):
                    continue
                if matches_any_glob(p.name, list(ALWAYS_EXCLUDED_FILE_GLOBS)):
                    continue
                try:
                    raw = p.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    continue
                stripped = strip_comments(raw)
                rel = p.relative_to(root_resolved).as_posix()
                for m in noop_shim_re.finditer(stripped):
                    line_no = stripped.count("\n", 0, m.start()) + 1
                    findings.append({
                        "kind": "noop_harness_shim",
                        "file": rel,
                        "line": line_no,
                        "handler": m.group(1),
                        "message": (
                            f"{rel}:{line_no}: preview harness shim {m.group(1)!r} has an empty "
                            "no-op body; browser preview clicks will produce no navigation or toast"
                        ),
                    })
    return findings


def find_orphan_api_exports(
    api_files: dict[str, str],
    caller_files: dict[str, str],
) -> list[dict]:
    """Find exported API helpers in api_files that are never referenced in non-test source files."""
    orphans: list[dict] = []
    if not api_files or not caller_files:
        return orphans
    caller_corpus = "\n".join(caller_files.values())
    for rel, text in sorted(api_files.items()):
        if Path(rel).stem.lower() in API_TRANSPORT_STEMS:
            continue
        other_api_corpus = "\n".join(
            other_text for other_rel, other_text in api_files.items() if other_rel != rel
        )
        for m in API_EXPORT_DECL_RE.finditer(text):
            symbol = m.group(1) or m.group(2)
            if not symbol:
                continue
            sym_re = re.compile(rf"\b{re.escape(symbol)}\b")
            if sym_re.search(caller_corpus) or sym_re.search(other_api_corpus):
                continue
            line_no = text.count("\n", 0, m.start()) + 1
            orphans.append({
                "kind": "orphan_api_export",
                "file": rel,
                "line": line_no,
                "symbol": symbol,
                "message": (
                    f"{rel}:{line_no}: exported API function {symbol!r} is never referenced "
                    "in non-test frontend source files"
                ),
            })
    return orphans

