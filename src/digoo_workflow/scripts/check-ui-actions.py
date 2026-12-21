#!/usr/bin/env python3
"""Verify that every functional UI control and page lifecycle event has an action and feedback mapping.

Stage 07 inventories functional UI controls (buttons, dropdown buttons / menu
items, selects/pickers, menus, tabs, table/pagination/sort/batch controls,
switches, forms/search/reset, modals/confirm dialogs, uploads/exports, icons,
links) and page lifecycle events (`element_type=lifecycle`: `onMounted`/`onLoad`,
`onShow`/`onActivated`, `routeChange`, `onPullDownRefresh`/`onReachBottom`,
`onBeforeRouteLeave`/`onBeforeUnmount`/`onUnload`) in `design/ui-actions.csv`.
Every row must map to exactly one action:

  * navigate   -> `route` (address) plus `route_params` (input parameters)
  * api        -> `operation_id` that exists in `api/openapi.yaml`
  * local-ui   -> pure presentation state or lifecycle guard/cleanup with no
                  business API (expand/collapse, tab switch, dialog open/close,
                  local sort/filter, unsaved-change leave guard, timer cleanup);
                  the agent records it with a reason in `notes`, no user
                  confirmation needed
  * local-only -> no navigation/API but with business meaning; requires
                  explicit user confirmation (`confirmation` + `approver` +
                  `confirmed_at`)

For `dropdown` and `select` controls, `options_source` is required and declares
where the option list comes from:
  * `api:<operationId>`    -> backend API (verified against `api/openapi.yaml`)
  * `dict:<dictCode>`      -> baseline dictionary / enum
  * `static:<items>`       -> fixed static options / action items
  * `derived:<source>`     -> cascading parent field or loaded page state

For `lifecycle` rows, both `event` (e.g. `onMounted`, `onLoad`, `onShow`,
`routeChange`, `onPullDownRefresh`, `onReachBottom`, `onBeforeRouteLeave`,
`onBeforeUnmount`) and `feedback` (observable UI feedback such as loading /
skeleton, success render/toast/navigation, empty state/CTA, error toast/retry/
rollback or leave-guard confirmation) are required. Non-lifecycle rows are also
encouraged to record `feedback` and must not leave placeholders in it.

A control with no mapping must stop the stage: the agent has to present the
unmapped control to the user and record the user's confirmation. Coverage is
cross-checked against `design/figma-layout.csv` and the PAGE design code in
`design/figma-code/`.

Exit codes:
  0 PASS (or N/A when the Change has no UI)
  1 FAIL
  2 usage
"""
from __future__ import annotations

import argparse
import csv
import importlib.util
import re
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
import gate_common as gm  # noqa: E402

from digoo_workflow import paths as _digoo_paths  # noqa: E402
ROOT = _digoo_paths.project_root()
LEGACY_REQUIRED_COLUMNS = [
    "page_id", "element_id", "figma_node_id", "element_type", "label", "event",
    "action_type", "route", "route_params", "operation_id", "handler", "test_id",
    "confirmation", "approver", "confirmed_at", "notes",
]
COMPACT_REQUIRED_COLUMNS = [
    "page_id", "element_id", "element_type", "label", "event",
    "action_type", "target", "feedback", "notes",
]
REQUIRED_COLUMNS = COMPACT_REQUIRED_COLUMNS
INLINE_CONFIRMED_RE = re.compile(
    r"(?:CONFIRMED|APPROVED|用户已确认|已确认)[:：]\s*([^@\s,;]+)\s*@\s*(\d{4}-\d{2}-\d{2})",
    re.I,
)
ELEMENT_TYPES = {
    "button", "dropdown", "select", "menu", "tab", "icon", "link",
    "form", "table", "pagination", "switch", "modal", "upload", "lifecycle", "other",
}
OPTIONS_SOURCE_TYPES = {"dropdown", "select"}
OPTIONS_SOURCE_RE = re.compile(r"^(api|dict|static|derived):(.+)$", re.I)
ACTION_TYPES = {"navigate", "api", "local-ui", "local-only"}
NONE_PARAMS = {"none", "无", "{}", "[]", "-"}
PLACEHOLDER = re.compile(r"\bTODO\b|\bTBD\b|PENDING|待确认|待补充|\[填充\]")
PAGE_RE = re.compile(r"PAGE-\d{3}")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
ROUTE_RE = re.compile(r"(/[A-Za-z0-9_./:{}()\-\*]*|[A-Za-z][A-Za-z0-9_.:-]*)")
INTERACTIVE_HINT = re.compile(
    r"按钮|下拉按钮|下拉菜单|下拉框|下拉|选择框|选择器|级联选择|菜单项|菜单|标签页|选项卡|"
    r"开关|分页器|分页|上传按钮|导出按钮|弹窗|对话框|抽屉|确认框|取消按钮|确定按钮|关闭按钮|图标|链接|控件|操作入口|"
    r"button|dropdown|select|picker|cascader|menu-item|menu|tab|switch|pagination|upload|modal|dialog|drawer|popconfirm|icon|link|control",
    re.I,
)
NON_INTERACTIVE = re.compile(r"非交互|装饰|decorative|non-interactive", re.I)
CODE_SUFFIXES = {".vue", ".tsx", ".jsx", ".js", ".ts", ".html"}
TAG_RE = re.compile(r"<[A-Za-z][^<>]*>", re.S)


def fail(message: str, code: int = 1) -> None:
    print(message)
    sys.exit(code)


def has_placeholder(value: str) -> bool:
    return bool(PLACEHOLDER.search(value or ""))


def normalize(value) -> str:
    return (value or "").strip()


def is_confirmed(value: str) -> bool:
    text = normalize(value).lower()
    if not text:
        return False
    if any(word in text for word in ("待", "未", "pending", "unconfirmed", "tbd")):
        return False
    return any(word in text for word in ("用户已确认", "已确认", "confirmed", "approved"))


def normalize_action_row(row: dict[str, str], *, compact: bool) -> dict[str, str]:
    """Normalize compact 12-column rows (with `target`) into canonical fields for checking."""
    out = dict(row)
    if not out.get("figma_node_id") and out.get("element_id"):
        out["figma_node_id"] = out["element_id"]
    if compact:
        atype = out.get("action_type", "").lower()
        target = out.get("target", "").strip()
        if atype == "api" and not out.get("operation_id") and target and target not in {"-", "N/A", "NONE"}:
            out["operation_id"] = target
        elif atype == "navigate" and not out.get("route") and target and target not in {"-", "N/A", "NONE"}:
            if "?" in target:
                base_route, query = target.split("?", 1)
                out["route"] = base_route.strip()
                out["route_params"] = out.get("route_params") or query.strip() or "NONE"
            else:
                out["route"] = target
                path_params = re.findall(r":([A-Za-z0-9_]+)|\{([A-Za-z0-9_]+)\}", target)
                extracted = [a or b for a, b in path_params]
                out["route_params"] = out.get("route_params") or ("; ".join(extracted) if extracted else "NONE")
        elif atype == "local-only" and not out.get("confirmation"):
            m = INLINE_CONFIRMED_RE.search(out.get("notes", ""))
            if m:
                out["confirmation"] = "CONFIRMED"
                out["approver"] = out.get("approver") or m.group(1).strip()
                out["confirmed_at"] = out.get("confirmed_at") or m.group(2).strip()
    return out


def load_actions_csv(path: Path) -> tuple[list[dict[str, str]], bool]:
    """Load ui-actions.csv accepting either compact (12-col `target`) or legacy (16-20 col) schemas."""
    if not path.is_file():
        raise FileNotFoundError(f"missing ui-actions.csv: {path}")
    with path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        fields = set(reader.fieldnames or [])
        is_compact = "target" in fields
        required = COMPACT_REQUIRED_COLUMNS if is_compact else LEGACY_REQUIRED_COLUMNS
        missing = [column for column in required if column not in fields]
        if missing:
            raise ValueError(f"ui-actions.csv missing columns: {', '.join(missing)}")
        rows = [
            normalize_action_row(
                {normalize(key): normalize(value) for key, value in row.items() if key is not None},
                compact=is_compact,
            )
            for row in reader
            if any(normalize(v) for v in row.values())
        ]
        return rows, is_compact


def load_csv(path: Path, required: list[str], label: str) -> list[dict[str, str]]:
    if not path.is_file():
        raise FileNotFoundError(f"missing {label}: {path}")
    with path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        fields = set(reader.fieldnames or [])
        missing = [column for column in required if column not in fields]
        if missing:
            raise ValueError(f"{label} missing columns: {', '.join(missing)}")
        return [
            {normalize(key): normalize(value) for key, value in row.items() if key is not None}
            for row in reader
        ]


def load_csv_columns(path: Path) -> set[str]:
    if not path.is_file():
        return set()
    with path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.reader(handle)
        header = next(reader, [])
        return {normalize(col) for col in header if col is not None}


def openapi_response_fields(path: Path) -> dict[str, tuple[set[str], set[str]]]:
    helper_path = Path(__file__).resolve().with_name("check-openapi-schema.py")
    if not helper_path.is_file():
        return {}
    spec = importlib.util.spec_from_file_location("_check_openapi_schema", helper_path)
    if spec is None or spec.loader is None:
        return {}
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    try:
        return module.extract_operation_response_fields(path)
    except Exception:
        return {}


def openapi_request_fields(path: Path) -> dict[str, tuple[set[str], set[str]]]:
    helper_path = Path(__file__).resolve().with_name("check-openapi-schema.py")
    if not helper_path.is_file():
        return {}
    spec = importlib.util.spec_from_file_location("_check_openapi_schema", helper_path)
    if spec is None or spec.loader is None:
        return {}
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    try:
        return module.extract_operation_request_fields(path)
    except Exception:
        return {}


def parse_response_field_tokens(raw: str) -> list[str]:
    tokens: list[str] = []
    for part in re.split(r"[;|,]", raw or ""):
        token = part.strip()
        if not token:
            continue
        if token.startswith("$."):
            token = token[2:]
        token = token.replace("[]", "")
        token = re.sub(r"\.\.+", ".", token).strip(".")
        if token:
            tokens.append(token)
    return tokens


def ui_is_declared(base: Path, *, root: Path | None = None, change: str | None = None) -> bool:
    if root is not None and change:
        return bool(gm.resolve_ui_context(root, change).get("has_frontend_ui"))
    audit = base / "figma-audit.md"
    if audit.is_file():
        status = gm.parse_audit_ui_status(audit)
        if status == "no-ui":
            return False
        if status in ("design-first", "requirements-direct"):
            return True
    if (base / "ui-actions.csv").is_file():
        return True
    if (base / "figma-layout.csv").is_file():
        return True
    code_dir = base / "figma-code"
    if code_dir.is_dir() and any(
        path.suffix.lower() in CODE_SUFFIXES for path in code_dir.iterdir() if path.is_file()
    ):
        return True
    return False


DROPDOWN_CONTAINER_RE = re.compile(
    r"<(el-|van-|u-|uni-|a-)?dropdown(?=[\s/>])", re.I
)
DROPDOWN_ITEM_RE = re.compile(
    r"<(el-|van-|u-|uni-|a-)?dropdown-item(?=[\s/>])", re.I
)


def is_control_tag(tag: str, *, has_dropdown_items: bool = False) -> bool:
    lower = tag.lower()
    if re.search(r"<(el-|van-|u-|uni-|a-)?button(?=[\s/>])", lower):
        return True
    if re.search(
        r"<(el-|van-|u-|uni-|a-)?(select|data-select|dropdown-item|picker|cascader|tree-select)(?=[\s/>])",
        lower,
    ):
        return True
    if DROPDOWN_CONTAINER_RE.search(lower):
        # Avoid double-counting a wrapper <el-dropdown> when its child <el-dropdown-item>
        # elements are already inventoried individually.
        return not has_dropdown_items
    if re.search(
        r"<(el-|van-|u-|uni-|a-)?(menu-item|sidebar-item|tab-pane|switch|pagination|upload|popconfirm)(?=[\s/>])",
        lower,
    ):
        return True
    if re.search(r"<(router-link|nuxt-link|el-link|routerlink)(?=[\s/>])", lower):
        return True
    if re.search(r"<link(?=[\s/>])", lower) and not re.search(r"rel\s*=\s*[\"']?(?:stylesheet|icon|preload|preconnect)", lower):
        return True
    if re.search(r"<a\b", lower) and "href" in lower:
        return True
    if any(
        marker in lower
        for marker in (
            "@click", "@tap", "@change", "@command", "@select",
            "@current-change", "@size-change", "@sort-change", "@selection-change",
            "@tab-click", "@tab-change", "@confirm", "@submit",
            "@open", "@opened", "@close", "@closed", "@cancel", "@ok",
            "v-on:click", "v-on:change", "v-on:command", "v-on:select", "v-on:submit",
            "v-on:open", "v-on:opened", "v-on:close", "v-on:closed", "v-on:cancel", "v-on:confirm", "v-on:ok",
            "onclick=", "onclick={", "onchange=", "onchange={",
            "onselect=", "onselect={", "onsubmit=", "onsubmit={",
            "onopen=", "onopen={", "onclose=", "onclose={", "oncancel=", "oncancel={", "onok=", "onok={",
        )
    ):
        return True
    return False


def design_code_controls(path: Path) -> int:
    text = path.read_text(encoding="utf-8", errors="replace")
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    has_dropdown_items = bool(DROPDOWN_ITEM_RE.search(text))
    return sum(
        1
        for tag in TAG_RE.finditer(text)
        if is_control_tag(tag.group(0), has_dropdown_items=has_dropdown_items)
    )


def openapi_operation_ids(path: Path) -> tuple[set[str], bool]:
    text = path.read_text(encoding="utf-8")
    ids = set(re.findall(r"operationId:\s*[\"']?([A-Za-z0-9_.\-]+)", text))
    api_scope_none = bool(re.search(r"x-api-scope:\s*none", text, re.I))
    return ids, api_scope_none


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--change", required=True)
    parser.add_argument("--root", default=str(ROOT), help="Project root (defaults to this package)")
    parser.add_argument("--strict", action="store_true")
    args = parser.parse_args()

    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", args.change):
        fail("Invalid change-id; use lowercase kebab-case.", 2)
    root = Path(args.root).resolve()
    base = root / "openspec/changes" / args.change / "design"
    if not (root / "openspec/changes" / args.change).is_dir():
        fail(f"Change not found: openspec/changes/{args.change}")

    ui_ctx = gm.resolve_ui_context(root, args.change)
    if not ui_ctx.get("has_frontend_ui"):
        print(f"UI action check skipped: no frontend UI declared for this Change (N/A, ui_mode={ui_ctx.get('effective_ui_mode')}).")
        return 0

    actions_path = base / "ui-actions.csv"
    try:
        actions, is_compact_schema = load_actions_csv(actions_path)
    except (FileNotFoundError, ValueError) as exc:
        fail(f"FAIL: {exc}")
    if not actions:
        fail("FAIL: UI Change must inventory at least one functional control in design/ui-actions.csv")
    action_cols = load_csv_columns(actions_path)
    has_response_fields_col = "response_fields" in action_cols
    has_request_fields_col = "request_fields" in action_cols

    errors: list[str] = []
    warnings: list[str] = []

    try:
        layout = load_csv(
            base / "figma-layout.csv",
            ["page_id", "element_id", "figma_node_id", "dom_selector", "notes"],
            "figma-layout.csv",
        )
    except (FileNotFoundError, ValueError):
        layout = []

    openapi = base.parent / "api" / "openapi.yaml"
    operation_ids: set[str] = set()
    api_scope_none = False
    op_response_fields: dict[str, tuple[set[str], set[str]]] = {}
    op_request_fields: dict[str, tuple[set[str], set[str]]] = {}
    if openapi.is_file():
        operation_ids, api_scope_none = openapi_operation_ids(openapi)
        if not api_scope_none:
            op_response_fields = openapi_response_fields(openapi)
            op_request_fields = openapi_request_fields(openapi)

    test_cases_path = base / "test-cases.csv"
    test_cases_text = (
        test_cases_path.read_text(encoding="utf-8") if test_cases_path.is_file() else ""
    )

    seen: set[tuple[str, str]] = set()
    rows_by_page: dict[str, int] = {}
    lifecycle_by_page: dict[str, int] = {}
    pages_in_actions: set[str] = set()
    known_pages = {
        row.get("page_id", "") for row in layout if PAGE_RE.fullmatch(row.get("page_id", ""))
    }
    for pid in gm.extract_design_pages(base.parent / "design.md"):
        known_pages.add(pid)
    for pid in gm.extract_audit_pages(base / "figma-audit.md"):
        known_pages.add(pid)
    code_dir = base / "figma-code"
    if code_dir.is_dir():
        for path in code_dir.iterdir():
            if path.is_file() and path.suffix.lower() in CODE_SUFFIXES:
                match = PAGE_RE.search(path.name)
                if match:
                    known_pages.add(match.group(0))
    html_dir = base / "ui-html"
    html_page_files: list[Path] = []
    if html_dir.is_dir():
        for path in sorted(html_dir.rglob("*.html")):
            if path.name.lower() == "index.html":
                continue
            match = PAGE_RE.search(path.name)
            if match:
                known_pages.add(match.group(0))
                html_page_files.append(path)
    for row in actions:
        page = row.get("page_id", "")
        element = row.get("element_id", "")
        where = f"{page or '?'}/{element or '?'}"
        if not PAGE_RE.fullmatch(page):
            errors.append(f"{where}: page_id must look like PAGE-001")
        elif known_pages and page not in known_pages:
            errors.append(
                f"{where}: page_id {page} is not declared in figma-audit.md, figma-layout.csv, figma-code/, ui-html/, or design.md; "
                "use a frozen/declared PAGE ID"
            )
        if not element:
            errors.append(f"{where}: element_id is required")
        key = (page, element)
        if key in seen:
            errors.append(f"{where}: duplicate row (each control is inventoried once)")
        seen.add(key)
        if PAGE_RE.fullmatch(page):
            pages_in_actions.add(page)

        label = row.get("label", "")
        if not label or has_placeholder(label):
            errors.append(f"{where}: label is required (use the UI text or accessible name)")
        element_type = row.get("element_type", "").lower()
        if element_type not in ELEMENT_TYPES:
            errors.append(f"{where}: element_type must be one of {', '.join(sorted(ELEMENT_TYPES))}")

        if element_type == "lifecycle":
            lifecycle_by_page[page] = lifecycle_by_page.get(page, 0) + 1
            event = row.get("event", "")
            if not event or event.upper() in ("N/A", "-") or has_placeholder(event):
                errors.append(
                    f"{where}: lifecycle row requires a concrete `event` "
                    "(e.g. onMounted, onLoad, onShow, onActivated, routeChange, "
                    "onPullDownRefresh, onReachBottom, onBeforeRouteLeave, onBeforeUnmount)"
                )
            feedback = row.get("feedback", "")
            if not feedback or feedback.upper() in ("N/A", "-") or has_placeholder(feedback):
                errors.append(
                    f"{where}: lifecycle row requires `feedback` "
                    "(describe loading/success/empty/error/retry or guard feedback)"
                )
        else:
            rows_by_page[page] = rows_by_page.get(page, 0) + 1
            feedback = row.get("feedback", "")
            if feedback and has_placeholder(feedback):
                errors.append(
                    f"{where}: feedback contains a placeholder; describe concrete UI feedback or leave empty"
                )

        options_source = row.get("options_source", "")
        if element_type in OPTIONS_SOURCE_TYPES:
            if not options_source or options_source.upper() in ("N/A", "-") or has_placeholder(options_source):
                errors.append(
                    f"{where}: {element_type} control requires `options_source` "
                    "(use api:<operationId>, dict:<dictCode>, static:<items>, or derived:<source>)"
                )
            else:
                src_match = OPTIONS_SOURCE_RE.fullmatch(options_source)
                if not src_match or not src_match.group(2).strip():
                    errors.append(
                        f"{where}: invalid options_source {options_source!r}; "
                        "use api:<operationId>, dict:<dictCode>, static:<items>, or derived:<source>"
                    )
                elif src_match.group(1).lower() == "api":
                    src_op_id = src_match.group(2).strip()
                    if not openapi.is_file():
                        errors.append(
                            f"{where}: options_source {options_source!r} requires api/openapi.yaml "
                            f"so operation_id {src_op_id!r} can be verified"
                        )
                    elif api_scope_none:
                        errors.append(
                            f"{where}: options_source calls API {src_op_id!r} "
                            "but openapi.yaml declares x-api-scope: none"
                        )
                    elif src_op_id not in operation_ids:
                        errors.append(
                            f"{where}: options_source operation_id {src_op_id!r} "
                            "is not defined in api/openapi.yaml"
                        )
        elif options_source and options_source.upper() not in ("N/A", "-"):
            src_match = OPTIONS_SOURCE_RE.fullmatch(options_source)
            if src_match and src_match.group(1).lower() == "api":
                src_op_id = src_match.group(2).strip()
                if not openapi.is_file():
                    errors.append(
                        f"{where}: options_source {options_source!r} requires api/openapi.yaml "
                        f"so operation_id {src_op_id!r} can be verified"
                    )
                elif api_scope_none:
                    errors.append(
                        f"{where}: options_source calls API {src_op_id!r} "
                        "but openapi.yaml declares x-api-scope: none"
                    )
                elif src_op_id not in operation_ids:
                    errors.append(
                        f"{where}: options_source operation_id {src_op_id!r} "
                        "is not defined in api/openapi.yaml"
                    )

        action_type = row.get("action_type", "").lower()
        if action_type not in ACTION_TYPES:
            errors.append(
                f"{where}: '{label or element}' has no navigation/API mapping; "
                "record action_type=navigate/api/local-ui/local-only. If it has business "
                "meaning but neither, prompt the user to confirm and record the confirmation."
            )
            continue

        if action_type == "local-ui":
            if not row.get("notes") or has_placeholder(row.get("notes", "")):
                errors.append(
                    f"{where}: local-ui action requires a reason in `notes` "
                    "(which presentation state it toggles)"
                )

        elif action_type == "navigate":
            route = row.get("route", "")
            params = row.get("route_params", "")
            if not route or has_placeholder(route) or not ROUTE_RE.fullmatch(route):
                errors.append(f"{where}: navigate action requires a concrete route (address) in `route`")
            if not params or has_placeholder(params):
                errors.append(
                    f"{where}: navigate action requires `route_params` (input parameters); "
                    "write NONE when the route takes no parameters"
                )
            elif params.lower() in NONE_PARAMS and (":" in route or "{" in route):
                errors.append(
                    f"{where}: route {route!r} declares path parameters; "
                    "list the actual input parameters in route_params instead of NONE"
                )

        elif action_type == "api":
            operation_id = row.get("operation_id", "")
            if not operation_id or has_placeholder(operation_id):
                errors.append(f"{where}: api action requires `operation_id` (the API being called)")
            elif not openapi.is_file():
                errors.append(
                    f"{where}: api action requires api/openapi.yaml so operation_id "
                    f"{operation_id!r} can be verified"
                )
            elif api_scope_none:
                errors.append(
                    f"{where}: action calls API {operation_id!r} but openapi.yaml declares x-api-scope: none"
                )
            elif operation_id not in operation_ids:
                errors.append(
                    f"{where}: operation_id {operation_id!r} is not defined in api/openapi.yaml"
                )
            else:
                resp_fields_raw = row.get("response_fields", "")
                if has_placeholder(resp_fields_raw):
                    errors.append(
                        f"{where}: response_fields contains a placeholder; list OpenAPI response "
                        "field paths (e.g. data.items[].id; data.total) or NONE for void mutations"
                    )
                elif not resp_fields_raw:
                    if has_response_fields_col:
                        msg = (
                            f"{where}: api action requires `response_fields` binding "
                            "(list consumed OpenAPI 2xx response fields, or NONE for void mutations)"
                        )
                        (errors if args.strict else warnings).append(msg)
                elif resp_fields_raw.lower() not in (NONE_PARAMS | {"n/a"}):
                    full_paths, leaf_names = op_response_fields.get(operation_id, (set(), set()))
                    if not full_paths and not leaf_names:
                        errors.append(
                            f"{where}: response_fields {resp_fields_raw!r} cannot be verified because "
                            f"operation_id {operation_id!r} declares no field-level 2xx JSON response schema in api/openapi.yaml"
                        )
                    else:
                        for token in parse_response_field_tokens(resp_fields_raw):
                            if token not in full_paths and token not in leaf_names:
                                sample = ", ".join(sorted(full_paths)[:8])
                                errors.append(
                                    f"{where}: response_fields references {token!r} which is not declared "
                                    f"in OpenAPI 2xx response schema for operation_id {operation_id!r} "
                                    f"(declared: {sample or 'none'})"
                                )
                req_fields_raw = row.get("request_fields", "")
                req_full_paths, req_leaf_names = op_request_fields.get(operation_id, (set(), set()))
                if has_placeholder(req_fields_raw):
                    errors.append(
                        f"{where}: request_fields contains a placeholder; list submitted OpenAPI "
                        "requestBody field paths (e.g. id; name; type; leader; memo) or NONE"
                    )
                elif not req_fields_raw:
                    if has_request_fields_col and (req_full_paths or req_leaf_names):
                        msg = (
                            f"{where}: api action calls {operation_id!r} which declares a JSON requestBody "
                            "in api/openapi.yaml; list submitted fields in `request_fields` (or NONE)"
                        )
                        (errors if args.strict else warnings).append(msg)
                elif req_fields_raw.lower() not in (NONE_PARAMS | {"n/a"}):
                    if not req_full_paths and not req_leaf_names:
                        errors.append(
                            f"{where}: request_fields {req_fields_raw!r} cannot be verified because "
                            f"operation_id {operation_id!r} declares no field-level JSON requestBody schema in api/openapi.yaml"
                        )
                    else:
                        for token in parse_response_field_tokens(req_fields_raw):
                            if token not in req_full_paths and token not in req_leaf_names:
                                sample = ", ".join(sorted(req_full_paths)[:8])
                                errors.append(
                                    f"{where}: request_fields references {token!r} which is not declared "
                                    f"in OpenAPI requestBody schema for operation_id {operation_id!r} "
                                    f"(declared: {sample or 'none'})"
                                )

        elif action_type == "local-only":
            if not is_confirmed(row.get("confirmation", "")):
                errors.append(
                    f"{where}: '{label or element}' has neither navigation (route + params) "
                    "nor an API call; prompt the user to confirm, then record "
                    "confirmation/approver/confirmed_at"
                )
            elif not row.get("approver") or has_placeholder(row["approver"]):
                errors.append(f"{where}: confirmed local-only action requires the `approver` name")
            elif not DATE.fullmatch(row.get("confirmed_at", "")):
                errors.append(f"{where}: confirmed local-only action requires `confirmed_at` as YYYY-MM-DD")
            if not row.get("notes") or has_placeholder(row.get("notes", "")):
                errors.append(f"{where}: local-only action requires a reason in `notes`")

        test_id = row.get("test_id", "")
        if test_id and test_id.upper() != "N/A":
            if not test_cases_path.is_file():
                errors.append(f"{where}: test_id {test_id!r} cannot be verified without design/test-cases.csv")
            elif test_id not in test_cases_text:
                errors.append(f"{where}: test_id {test_id!r} is not registered in design/test-cases.csv")

    # Coverage: interactive elements visible in the geometry assertion table.
    covered = {(row.get("page_id", ""), row.get("element_id", "")) for row in actions}
    covered_nodes = {row.get("figma_node_id", "") for row in actions if row.get("figma_node_id")}
    for row in layout:
        hint_source = " ".join(
            [row.get("notes", ""), row.get("text_content", "")]
        )
        if not INTERACTIVE_HINT.search(hint_source) or NON_INTERACTIVE.search(hint_source):
            continue
        page, element = row.get("page_id", ""), row.get("element_id", "")
        if (page, element) in covered or row.get("figma_node_id", "") in covered_nodes:
            continue
        message = (
            f"{page}/{element}: this assertion-table element looks interactive but has no "
            "ui-actions.csv row; map it to route+params or operationId, or record a "
            "user-confirmed local-only action"
        )
        (errors if args.strict else warnings).append(message)

    # Coverage: controls present in target-framework design code (or ui-html/ in HTML-first lite mode).
    code_dir = base / "figma-code"
    checked_code_pages: set[str] = set()
    if code_dir.is_dir():
        for path in sorted(code_dir.iterdir()):
            if not path.is_file() or path.suffix.lower() not in CODE_SUFFIXES:
                continue
            match = PAGE_RE.search(path.name)
            if not match:
                continue
            page = match.group(0)
            checked_code_pages.add(page)
            detected = design_code_controls(path)
            if detected <= 0:
                continue
            inventoried = rows_by_page.get(page, 0)
            if detected > inventoried:
                message = (
                    f"{page}: design code {path.name} has {detected} interactive control(s) "
                    f"but ui-actions.csv inventories {inventoried}; enumerate every functional "
                    "button/dropdown/select/menu/tab/switch/pagination/upload/icon/link and map "
                    "route+params, operationId, local-ui, or a user-confirmed local-only action"
                )
                (errors if args.strict else warnings).append(message)
    for path in html_page_files:
        match = PAGE_RE.search(path.name)
        if not match:
            continue
        page = match.group(0)
        if page in checked_code_pages:
            continue
        detected = design_code_controls(path)
        if detected <= 0:
            continue
        inventoried = rows_by_page.get(page, 0)
        if detected > inventoried:
            message = (
                f"{page}: HTML design {path.relative_to(base).as_posix()} has {detected} interactive control(s) "
                f"but ui-actions.csv inventories {inventoried}; enumerate every functional interaction "
                "(button/dropdown/select/menu/tab/switch/pagination/upload/modal/icon/link)"
            )
            (errors if args.strict else warnings).append(message)

    # Page initialization / lifecycle coverage: HARD in compact schema or HTML-first Changes
    # (every UI page must explicitly declare page data initialization or local-ui static reason);
    # advisory for legacy 16-column Figma fixtures.
    target_pages_for_lifecycle = sorted(known_pages | pages_in_actions) if (is_compact_schema or html_page_files) else sorted(pages_in_actions)
    for page in target_pages_for_lifecycle:
        if lifecycle_by_page.get(page, 0) == 0:
            msg = (
                f"{page}: no page lifecycle event row (element_type=lifecycle) in ui-actions.csv; "
                "inventory page data initialization (onMounted/onLoad/onShow/routeChange) with its "
                "API or explicit local-ui reason and UI feedback"
            )
            if args.strict and (is_compact_schema or html_page_files):
                errors.append(msg)
            else:
                warnings.append(msg)

    for warning in warnings:
        print("WARN:", warning)
    for error in errors:
        print("ERROR:", error)
    if errors:
        print(f"UI action check failed: {len(errors)} issue(s).")
        return 1

    lifecycle_total = sum(lifecycle_by_page.values())
    print(
        "UI action check passed: "
        f"{len(actions)} row(s) ({len(actions) - lifecycle_total} control(s), "
        f"{lifecycle_total} lifecycle event(s)) mapped to navigate/api/local-ui/local-only; "
        f"{len(layout)} assertion row(s) cross-checked."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
