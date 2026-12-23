"""Verify that inventoried UI controls are wired to real application code.

Stage 08 (and Stage 09 with ``--independent``) static wiring gate that checks
``openspec/changes/<change-id>/design/ui-actions.csv`` against real frontend
source files (excluding ``openspec/`` and ``design/figma-code/``).

Exit codes:
  0 PASS (or N/A when no UI is declared)
  1 FAIL
  2 usage / configuration error
"""
from __future__ import annotations

import argparse
import csv
import fnmatch
import json
import os
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
import gate_common  # noqa: E402

from digoo_workflow import paths as _digoo_paths  # noqa: E402
ROOT = _digoo_paths.project_root()

from ui_wiring_core import (  # noqa: E402
    ALWAYS_EXCLUDED_DIRS,
    ALWAYS_EXCLUDED_FILE_GLOBS,
    COMMENT_TOKEN_RE,
    CONCISE_ARROW_RE,
    EXPORTED_FUNC_RE,
    FUNC_DECL_RE,
    JS_KEYWORDS,
    QUERY_READ_RE,
    TEMPLATE_HANDLER_BIND_RE,
    UI_COMPONENT_EXTENSIONS,
    VOID_MUTATION_RE,
    candidate_api_names,
    extract_brace_block,
    extract_expression_body,
    find_function_definitions,
    glob_to_regex,
    matches_any_glob,
    strip_comments,
    to_camel_case,
)
from ui_wiring_detectors import (  # noqa: E402
    find_dead_javascript_links,
    find_dropped_form_fields,
    find_empty_modal_containers,
    find_fake_static_inputs,
    find_handler_api_mismatches,
    find_inline_fake_success_toasts,
    find_local_action_mutation_calls,
    find_missing_dom_targets,
    find_noop_harness_shims,
    find_orphan_api_exports,
    find_static_template_data_antipatterns,
    find_unbound_csv_handlers,
    find_unbound_template_controls,
    find_unpopulated_selects,
)
SLUG_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

SOURCE_EXTENSIONS = {
    ".vue", ".tsx", ".jsx", ".ts", ".js", ".mjs", ".cjs", ".nvue", ".wxml",
}
DESIGN_CODE_SUFFIXES = {".vue", ".tsx", ".jsx", ".js", ".ts", ".html"}

COMMON_FALLBACK_ROOTS = (
    "web/src", "frontend/src", "app/src", "mobile/src", "client/src", "src",
)

REQUIRED_CSV_COLUMNS = [
    "page_id", "element_id", "element_type", "action_type",
]
LEGACY_TARGET_COLUMNS = ("route", "operation_id")

UI_PLATFORMS = {"web", "app", "h5", "mini-program"}
UI_LANGUAGES = {"typescript", "javascript"}

RELOAD_NAVIGATE_RE = re.compile(
    r"(?:\b(?:reload|refresh|load[A-Z]\w*|fetch[A-Z]\w*|list[A-Z]\w*|"
    r"get[A-Z]\w*|query[A-Z]\w*|navigate|navigateTo|redirectTo|reLaunch|"
    r"switchTab)\s*\(|router\.(?:push|replace|go|back)\s*\()",
    re.I,
)
NAV_CONSTRUCT_RE = re.compile(
    r"(?:router\.push|router\.replace|navigateTo|redirectTo|reLaunch|"
    r"switchTab|<router-link|<nuxt-link|\bnavigate\s*\(|\bto\s*=)",
    re.I,
)

INLINE_EMPTY_HANDLER_RE = re.compile(
    r"""(?:@click|@tap|@change|@command|@select|@current-change|@size-change|@sort-change|@selection-change|@tab-click|@tab-change|@confirm|@submit|@open|@opened|@close|@closed|@cancel|@ok|v-on:click|v-on:change|v-on:command|v-on:select|v-on:submit|v-on:open|v-on:opened|v-on:close|v-on:closed|v-on:cancel|v-on:confirm|v-on:ok|onClick|onChange|onSelect|onSubmit|onOpen|onClose|onCancel|onOk)\s*=\s*(?:"""
    r""""\s*(?:async\s+)?(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*=>\s*\{\s*\}\s*"|"""
    r"""'\s*(?:async\s+)?(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*=>\s*\{\s*\}\s*'|"""
    r""""\s*(?:async\s+)?function\s*\([^)]*\)\s*\{\s*\}\s*"|"""
    r"""'\s*(?:async\s+)?function\s*\([^)]*\)\s*\{\s*\}\s*'|"""
    r"""\{\s*(?:async\s+)?(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*=>\s*\{\s*\}\s*\}|"""
    r"""\{\s*(?:async\s+)?function\s*\([^)]*\)\s*\{\s*\}\s*\})""",
    re.S,
)

TOAST_CALL_RE = re.compile(
    r"\b(?:ElMessage(?:\.\w+)?|uni\.showToast|message\.\w+|Toast(?:\.\w+)?|alert)\s*\("
)
PLACEHOLDER_TEXT_RE = re.compile(
    r"(?:已绑定|待实现|暂未实现|敬请期待|功能开发中|\bTODO\b|\bTBD\b|\bmock\b|\bstub\b|\bplaceholder\b)",
    re.I,
)
STATE_ASSIGN_RE = re.compile(
    r"(?:\.value\s*=|\bset[A-Z]\w*\s*\(|this\.\w+\s*=|\bstate\.\w+\s*=|\b\w+\[\s*[^\]]+\s*\]\s*=)"
)

FORM_TAG_RE = re.compile(r"<(?:el-form|u-form|van-form|a-form|form)(?=[\s/>])", re.I)
INPUT_BINDING_RE = re.compile(
    r"(?:v-model(?::[\w-]+)?|:value\s*=|\bonChange\s*=|\bregister\s*\(|@input\s*=|@update:modelValue\s*=)"
)

def fail(message: str, code: int = 1) -> None:
    print(message)
    sys.exit(code)

def normalize(value) -> str:
    return (value or "").strip()

def ui_is_declared(base: Path, *, root: Path | None = None, change: str | None = None) -> bool:
    if root is not None and change:
        return bool(gate_common.resolve_ui_context(root, change).get("has_frontend_ui"))
    audit = base / "figma-audit.md"
    if audit.is_file():
        status = gate_common.parse_audit_ui_status(audit)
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
        path.suffix.lower() in DESIGN_CODE_SUFFIXES
        for path in code_dir.iterdir()
        if path.is_file()
    ):
        return True
    return False

def to_posix_rel(root_resolved: Path, raw_path: str) -> str | None:
    norm = raw_path.replace("\\", "/").strip()
    if not norm:
        return None
    p = Path(norm)
    resolved = p.resolve() if p.is_absolute() else (root_resolved / norm).resolve()
    try:
        rel = resolved.relative_to(root_resolved).as_posix()
    except ValueError:
        return None
    return rel or "."

def resolve_source_config(
    root: Path, cli_src_roots: list[str] | None
) -> tuple[list[str], list[str], list[str]]:
    """Resolve (source_roots, exclude_globs, api_module_globs) as repo-relative POSIX paths."""
    root_resolved = root.resolve()
    source_roots: list[str] = []
    exclude_globs: list[str] = []
    api_module_globs: list[str] = []

    qg_path = root_resolved / "docs" / "architecture" / "quality-gates.json"
    qg_roots: list[str] = []
    if qg_path.is_file():
        try:
            qg = json.loads(qg_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            fail(f"ERROR: failed to parse {qg_path}: {exc}", 2)
        stacks = qg.get("stacks") if isinstance(qg, dict) else None
        if isinstance(stacks, list):
            for stack in stacks:
                if not isinstance(stack, dict):
                    continue
                stack_root = normalize(stack.get("root", "")).replace("\\", "/").strip("/")
                ui_wiring = stack.get("ui_wiring")
                if isinstance(ui_wiring, dict):
                    for sr in ui_wiring.get("source_roots", []) or []:
                        if not isinstance(sr, str) or not sr.strip():
                            continue
                        sr_clean = sr.replace("\\", "/").strip().rstrip("/")
                        if (
                            stack_root in ("", ".")
                            or sr_clean == stack_root
                            or sr_clean.startswith(f"{stack_root}/")
                        ):
                            qg_roots.append(sr_clean)
                        elif (root_resolved / stack_root / sr_clean).exists():
                            qg_roots.append(f"{stack_root}/{sr_clean}")
                        else:
                            qg_roots.append(sr_clean)
                    for eg in ui_wiring.get("exclude_globs", []) or []:
                        if isinstance(eg, str) and eg.strip():
                            eg_clean = eg.replace("\\", "/").strip()
                            exclude_globs.append(eg_clean)
                            if (
                                stack_root not in ("", ".")
                                and not eg_clean.startswith("**/")
                                and not eg_clean.startswith(f"{stack_root}/")
                            ):
                                exclude_globs.append(f"{stack_root}/{eg_clean}")
                    for ag in ui_wiring.get("api_module_globs", []) or []:
                        if isinstance(ag, str) and ag.strip():
                            ag_clean = ag.replace("\\", "/").strip()
                            api_module_globs.append(ag_clean)
                            if stack_root and not ag_clean.startswith(f"{stack_root}/"):
                                api_module_globs.append(f"{stack_root}/{ag_clean}")
                else:
                    platform = normalize(stack.get("platform", "")).lower()
                    language = normalize(stack.get("language", "")).lower()
                    if (platform in UI_PLATFORMS or language in UI_LANGUAGES) and stack_root:
                        qg_roots.append(stack_root)

    if cli_src_roots:
        for sr in cli_src_roots:
            rel = to_posix_rel(root_resolved, sr)
            if rel is None:
                fail(
                    f"ERROR: --src-root {sr!r} is empty or escapes project root {root_resolved}",
                    2,
                )
            source_roots.append(rel)
    elif qg_roots:
        source_roots = qg_roots
    else:
        cl_path = root_resolved / "docs" / "architecture" / "code-layout.json"
        if cl_path.is_file():
            try:
                cl = json.loads(cl_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                fail(f"ERROR: failed to parse {cl_path}: {exc}", 2)
            roots_obj = cl.get("roots") if isinstance(cl, dict) else None
            if isinstance(roots_obj, dict):
                for key in ("frontend", "app", "mobile"):
                    val = roots_obj.get(key)
                    if isinstance(val, str) and val.strip():
                        source_roots.append(val.replace("\\", "/").strip().rstrip("/"))
                    elif isinstance(val, list):
                        for item in val:
                            if isinstance(item, str) and item.strip():
                                source_roots.append(item.replace("\\", "/").strip().rstrip("/"))

    if not source_roots:
        for candidate in COMMON_FALLBACK_ROOTS:
            if (root_resolved / candidate).is_dir():
                source_roots.append(candidate)
    if not source_roots:
        source_roots = ["."]

    # Deduplicate preserving order
    dedup_roots = list(dict.fromkeys(source_roots))
    dedup_excludes = list(dict.fromkeys(exclude_globs))
    dedup_api = list(dict.fromkeys(api_module_globs))
    return dedup_roots, dedup_excludes, dedup_api

def discover_source_files(
    root: Path, source_roots: list[str], exclude_globs: list[str]
) -> list[tuple[str, Path]]:
    """Return sorted list of (posix_rel_path, abs_path) for real source files."""
    root_resolved = root.resolve()
    found: dict[str, Path] = {}

    for sr in source_roots:
        base_dir = (root_resolved / sr).resolve()
        if not base_dir.is_dir():
            continue
        try:
            base_dir.relative_to(root_resolved)
        except ValueError:
            continue

        for dirpath, dirnames, filenames in os.walk(base_dir):
            dirnames[:] = [
                d for d in dirnames
                if d not in ALWAYS_EXCLUDED_DIRS
            ]
            current = Path(dirpath)
            for fname in filenames:
                fpath = current / fname
                if fpath.suffix.lower() not in SOURCE_EXTENSIONS:
                    continue
                if any(fnmatch.fnmatch(fname, pat) for pat in ALWAYS_EXCLUDED_FILE_GLOBS):
                    continue
                try:
                    rel_posix = fpath.resolve().relative_to(root_resolved).as_posix()
                except ValueError:
                    continue
                parts = rel_posix.split("/")
                if any(part in ALWAYS_EXCLUDED_DIRS for part in parts):
                    continue
                if rel_posix.startswith("design/figma-code/") or "/design/figma-code/" in rel_posix:
                    continue
                if matches_any_glob(rel_posix, exclude_globs):
                    continue
                found[rel_posix] = fpath

    return sorted(found.items(), key=lambda item: item[0])

def load_ui_actions(path: Path) -> list[dict[str, str]]:
    if not path.is_file():
        raise FileNotFoundError(f"missing ui-actions.csv: {path}")
    with path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        fields = set(reader.fieldnames or [])
        missing = [col for col in REQUIRED_CSV_COLUMNS if col not in fields]
        is_compact = "target" in fields
        if not is_compact:
            for col in LEGACY_TARGET_COLUMNS:
                if col not in fields:
                    missing.append(col)
        if missing:
            raise ValueError(f"ui-actions.csv missing columns: {', '.join(missing)}")
        rows = []
        for row in reader:
            if not any(normalize(v) for v in row.values()):
                continue
            item = {normalize(k): normalize(v) for k, v in row.items() if k is not None}
            if is_compact:
                atype = item.get("action_type", "").lower()
                target = item.get("target", "").strip()
                if atype == "api" and not item.get("operation_id") and target not in {"", "-", "N/A", "NONE"}:
                    item["operation_id"] = target
                elif atype == "navigate" and not item.get("route") and target not in {"", "-", "N/A", "NONE"}:
                    item["route"] = target.split("?", 1)[0].strip()
            rows.append(item)
        return rows

def load_openapi_paths(openapi_path: Path) -> dict[str, str]:
    """Best-effort mapping of operationId -> HTTP path from openapi.yaml."""
    if not openapi_path.is_file():
        return {}
    mapping: dict[str, str] = {}
    current_path = ""
    for line in openapi_path.read_text(encoding="utf-8", errors="replace").splitlines():
        m_path = re.match(r"^\s{2}(/[^\s:]+)\s*:", line)
        if m_path:
            current_path = m_path.group(1)
            continue
        m_op = re.search(r"operationId:\s*[\"']?([A-Za-z0-9_.\-]+)", line)
        if m_op and current_path:
            mapping[m_op.group(1)] = current_path
    return mapping

def find_matching_paren(text: str, open_idx: int) -> int | None:
    """Given index of '(', return index of matching ')' respecting JS strings."""
    n = len(text)
    if open_idx >= n or text[open_idx] != "(":
        return None
    depth = 0
    i = open_idx
    in_str: str | None = None
    while i < n:
        ch = text[i]
        if in_str is not None:
            if ch == "\\":
                i += 2
                continue
            if ch == in_str:
                in_str = None
        else:
            if ch in ("'", '"', "`"):
                in_str = ch
            elif ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0:
                    return i
        i += 1
    return None

def is_empty_handler_body(body: str) -> bool:
    """True if body contains only whitespace/semicolons or only console.log(...) calls."""
    cleaned = body.strip()
    if not cleaned:
        return True
    # Remove console.(log|info|debug|warn)(...) statements and semicolons/whitespace
    statements = [s.strip() for s in re.split(r"[;\n]+", cleaned) if s.strip()]
    if not statements:
        return True
    for stmt in statements:
        if not re.fullmatch(r"console\.(?:log|info|debug|warn)\s*\([^;]*\)", stmt):
            return False
    return True

def is_placeholder_toast_body(body: str) -> bool:
    """True if body ONLY calls toast/alert with placeholder text and has no real logic."""
    cleaned = body.strip()
    if not cleaned:
        return False
    if not TOAST_CALL_RE.search(cleaned):
        return False
    if not PLACEHOLDER_TEXT_RE.search(cleaned):
        return False
    if STATE_ASSIGN_RE.search(cleaned):
        return False
    if NAV_CONSTRUCT_RE.search(cleaned):
        return False
    # Check that there are no non-toast, non-console function calls
    for call in re.finditer(r"(?:[A-Za-z_$][\w$]*\.)*([A-Za-z_$][\w$]*)\s*\(", cleaned):
        full = call.group(0)
        if TOAST_CALL_RE.match(full) or re.match(r"console\.(?:log|info|debug|warn)\s*\(", full):
            continue
        # Another function call exists (likely an API or helper call)
        return False
    return True

def is_call_consumed(text: str, call_start: int, close_paren_idx: int) -> bool:
    """Return True if the call at [call_start..close_paren_idx] consumes its return value."""
    line_start = text.rfind("\n", 0, call_start) + 1
    prefix = text[line_start:call_start].strip()
    # Strip leading 'await'
    prefix_no_await = re.sub(r"\bawait\s*$", "", prefix).strip()

    if prefix_no_await:
        if re.search(r"(?<![=!<>])=(?!=)", prefix_no_await):
            return True
        if re.search(r"\breturn\b", prefix_no_await):
            return True
        if prefix_no_await.endswith(("(", ",", ":", "?", "[", "=>", "&&", "||", "??", "!", "+")):
            return True
        if re.search(r"\b(?:throw|yield)\s*$", prefix_no_await):
            return True

    suffix = text[close_paren_idx + 1:close_paren_idx + 80].lstrip()
    if suffix.startswith((".then(", ".", "[", "&&", "||", "??", "?", "==", "!=")):
        return True

    return False

def has_followup_reload_or_nav(text: str, close_paren_idx: int) -> bool:
    """Check if the next 1-2 statements in the same block invoke reload/refresh/navigate."""
    rest = text[close_paren_idx + 1:]
    # Stop at the end of the current statement line
    nl = rest.find("\n")
    if nl == -1:
        return False
    after_lines = rest[nl + 1:].splitlines()
    checked = 0
    for line in after_lines:
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("}"):
            break
        checked += 1
        if RELOAD_NAVIGATE_RE.search(stripped):
            return True
        if checked >= 2:
            break
    return False

def check_api_calls(
    candidates: list[str], caller_files: dict[str, str]
) -> tuple[bool, bool, list[str]]:
    """Check candidate API calls across caller_files.

    Returns (found_any_call, has_valid_consumption, locations).
    """
    found_any = False
    valid_consumption = False
    locations: list[str] = []

    for fn in candidates:
        pattern = re.compile(rf"(?<![\w$.]){re.escape(fn)}\s*\(")
        short_name = fn.rsplit(".", 1)[-1]
        is_query = bool(QUERY_READ_RE.match(short_name))
        is_void_mut = bool(VOID_MUTATION_RE.match(short_name))

        for rel, text in caller_files.items():
            for match in pattern.finditer(text):
                line_start = text.rfind("\n", 0, match.start()) + 1
                before = text[line_start:match.start()]
                # Skip function declarations
                if re.search(r"\bfunction\s+$", before):
                    continue
                open_paren = match.end() - 1
                close_paren = find_matching_paren(text, open_paren)
                if close_paren is None:
                    continue
                # Skip method shorthand declarations: fn(...) {
                after_paren = text[close_paren + 1:close_paren + 40].lstrip()
                if after_paren.startswith("{") or re.match(r"^:[^{=]+\{", after_paren):
                    continue

                found_any = True
                line_no = text.count("\n", 0, match.start()) + 1
                locations.append(f"{rel}:{line_no}")

                if is_call_consumed(text, match.start(), close_paren):
                    valid_consumption = True
                elif not is_query and (
                    is_void_mut or has_followup_reload_or_nav(text, close_paren)
                ):
                    valid_consumption = True

    return found_any, valid_consumption, locations

def check_navigate_route(route: str, files: dict[str, str]) -> bool:
    """Verify route (or its static prefix before : or {) appears in a navigation construct."""
    route = route.strip()
    if not route:
        return False
    static_prefix = re.split(r"[:{]", route, maxsplit=1)[0]
    targets = [route]
    if static_prefix and static_prefix != route:
        targets.append(static_prefix)
        trimmed = static_prefix.rstrip("/")
        if trimmed and trimmed != "/":
            targets.append(trimmed)

    for _rel, text in files.items():
        for m in NAV_CONSTRUCT_RE.finditer(text):
            window = text[m.start():m.start() + 260]
            if any(t in window for t in targets):
                return True
    return False

def load_and_validate_waivers(
    waiver_path: Path, today: str
) -> tuple[dict[tuple[str, str], dict], list[dict]]:
    """Load and validate ui-wiring-waivers.json.

    Returns (valid_map_by_page_element, validation_failures).
    """
    if not waiver_path.is_file():
        return {}, []
    try:
        data = json.loads(waiver_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return {}, [{
            "page_id": "*",
            "element_id": "*",
            "kind": "invalid_waiver_file",
            "message": f"failed to parse ui-wiring-waivers.json: {exc}",
        }]

    if not isinstance(data, dict) or not isinstance(data.get("waivers"), list):
        return {}, [{
            "page_id": "*",
            "element_id": "*",
            "kind": "invalid_waiver_file",
            "message": "ui-wiring-waivers.json must be an object with a 'waivers' list",
        }]

    valid: dict[tuple[str, str], dict] = {}
    errors: list[dict] = []
    required_fields = ("id", "page_id", "element_id", "reason", "approved_by", "expires_at")

    for idx, item in enumerate(data["waivers"]):
        if not isinstance(item, dict):
            errors.append({
                "page_id": "*",
                "element_id": "*",
                "kind": "invalid_waiver",
                "message": f"waivers[{idx}] must be an object",
            })
            continue
        wid = normalize(item.get("id", "")) or f"waivers[{idx}]"
        missing = [
            k for k in required_fields
            if not isinstance(item.get(k), str) or not item[k].strip()
        ]
        if missing:
            errors.append({
                "page_id": normalize(item.get("page_id", "")) or "*",
                "element_id": normalize(item.get("element_id", "")) or "*",
                "kind": "invalid_waiver",
                "message": f"waiver {wid} missing required field(s): {', '.join(missing)}",
            })
            continue
        expires_at = item["expires_at"].strip()
        if not DATE_RE.match(expires_at):
            errors.append({
                "page_id": item["page_id"].strip(),
                "element_id": item["element_id"].strip(),
                "kind": "invalid_waiver",
                "message": f"waiver {wid} expires_at must be YYYY-MM-DD, got {expires_at!r}",
            })
            continue
        try:
            date.fromisoformat(expires_at)
        except ValueError:
            errors.append({
                "page_id": item["page_id"].strip(),
                "element_id": item["element_id"].strip(),
                "kind": "invalid_waiver",
                "message": f"waiver {wid} expires_at is not a valid calendar date: {expires_at!r}",
            })
            continue
        if expires_at < today:
            errors.append({
                "page_id": item["page_id"].strip(),
                "element_id": item["element_id"].strip(),
                "kind": "expired_waiver",
                "message": f"waiver {wid} expired on {expires_at} (today is {today})",
            })
            continue
        key = (item["page_id"].strip(), item["element_id"].strip())
        valid[key] = {
            "id": item["id"].strip(),
            "page_id": key[0],
            "element_id": key[1],
            "reason": item["reason"].strip(),
            "approved_by": item["approved_by"].strip(),
            "expires_at": expires_at,
        }

    return valid, errors

def write_report(out_path: Path, report: dict) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--change", required=True, help="Change ID (lowercase kebab-case)")
    parser.add_argument("--root", default=str(ROOT), help="Project root directory")
    parser.add_argument(
        "--src-root",
        action="append",
        dest="src_roots",
        default=None,
        help="Explicit UI source root (repeatable)",
    )
    parser.add_argument("--out", default=None, help="Output JSON report path")
    parser.add_argument(
        "--independent",
        action="store_true",
        help="Stage 09 independent verification mode",
    )
    parser.add_argument("--identity", default="", help="Verifier identity (required with --independent)")
    parser.add_argument(
        "--builder-identity",
        default="",
        help="Builder identity (required with --independent; must differ from --identity)",
    )
    parser.add_argument("--strict", action="store_true", help="Strict mode")
    parser.add_argument(
        "--fail-on-orphan-apis",
        action="store_true",
        help="Treat unreferenced exported API functions in api_module_globs as blocking anti-patterns",
    )
    args = parser.parse_args()

    if not SLUG_RE.fullmatch(args.change):
        fail("Invalid change-id; use lowercase kebab-case.", 2)

    verifier_id = args.identity.strip()
    builder_id = args.builder_identity.strip()
    if args.independent:
        if not verifier_id or not builder_id:
            fail(
                "ERROR: --independent requires both --identity and --builder-identity to be non-empty.",
                2,
            )
        if verifier_id.lower() == builder_id.lower():
            fail(
                "ERROR: --independent requires distinct --identity and --builder-identity values.",
                2,
            )

    root = Path(args.root).resolve()
    change_dir = root / "openspec" / "changes" / args.change
    if not change_dir.is_dir():
        fail(f"Change not found: openspec/changes/{args.change}", 1)

    design_dir = change_dir / "design"
    ui_ctx = gate_common.resolve_ui_context(root, args.change)
    if not ui_ctx.get("has_frontend_ui"):
        print(f"UI wiring check skipped: no frontend UI declared for this Change (N/A, ui_mode={ui_ctx.get('effective_ui_mode')}).")
        return 0

    if args.out:
        out_p = Path(args.out)
        out_path = out_p if out_p.is_absolute() else (root / out_p)
    else:
        evidence_name = (
            "independent-ui-wiring-check.json"
            if args.independent
            else "ui-wiring-check.json"
        )
        out_path = design_dir / "evidence" / evidence_name

    try:
        actions = load_ui_actions(design_dir / "ui-actions.csv")
    except (FileNotFoundError, ValueError) as exc:
        fail(f"FAIL: {exc}", 1)

    source_roots, exclude_globs, api_module_globs = resolve_source_config(
        root, args.src_roots
    )
    discovered = discover_source_files(root, source_roots, exclude_globs)

    stripped_files: dict[str, str] = {}
    api_files: dict[str, str] = {}
    caller_files: dict[str, str] = {}
    all_func_defs: dict[str, list[dict]] = {}
    func_defs_by_name: dict[str, list[tuple[str, dict]]] = {}

    for rel, fpath in discovered:
        raw = fpath.read_text(encoding="utf-8", errors="replace")
        stripped = strip_comments(raw)
        stripped_files[rel] = stripped
        if api_module_globs and matches_any_glob(rel, api_module_globs):
            api_files[rel] = stripped
        else:
            caller_files[rel] = stripped
        defs = find_function_definitions(stripped)
        all_func_defs[rel] = defs
        for d in defs:
            func_defs_by_name.setdefault(d["name"], []).append((rel, d))

    if not api_files:
        caller_files = stripped_files

    openapi_paths = load_openapi_paths(change_dir / "api" / "openapi.yaml")

    failures: list[dict] = []
    anti_patterns: list[dict] = []
    waivers_applied: list[dict] = []

    api_count = 0
    nav_count = 0
    local_count = 0
    lifecycle_count = 0
    csv_handlers: set[str] = set()
    has_form_or_submit = False

    if len(discovered) == 0:
        failures.append({
            "page_id": "*",
            "element_id": "*",
            "kind": "no_source_files",
            "message": (
                f"UI is declared for {args.change} but 0 real source files were found "
                f"under source_roots={source_roots}"
            ),
        })

    for row in actions:
        page_id = row.get("page_id", "")
        element_id = row.get("element_id", "")
        action_type = row.get("action_type", "").lower()
        element_type = row.get("element_type", "").lower()
        event = row.get("event", "").lower()
        handler = row.get("handler", "").strip()
        if handler.upper() in ("", "N/A", "-"):
            handler = ""
        else:
            csv_handlers.add(handler)

        if element_type == "lifecycle":
            lifecycle_count += 1
        if element_type == "form" or event == "submit":
            has_form_or_submit = True

        options_source = row.get("options_source", "").strip()
        if len(discovered) > 0 and options_source.lower().startswith("api:"):
            src_op_id = options_source.split(":", 1)[1].strip()
            if src_op_id:
                src_candidates = candidate_api_names(src_op_id, api_files, openapi_paths)
                src_found, src_consumed, _src_locs = check_api_calls(src_candidates, caller_files)
                if not src_found:
                    failures.append({
                        "page_id": page_id,
                        "element_id": element_id,
                        "action_type": action_type,
                        "options_source": options_source,
                        "operation_id": src_op_id,
                        "kind": "missing_options_source_api",
                        "message": (
                            f"{page_id}/{element_id}: options_source {options_source!r} has no "
                            f"non-comment call to {src_op_id!r} (candidates: {src_candidates}) "
                            "in real source files"
                        ),
                    })
                elif not src_consumed:
                    failures.append({
                        "page_id": page_id,
                        "element_id": element_id,
                        "action_type": action_type,
                        "options_source": options_source,
                        "operation_id": src_op_id,
                        "kind": "discarded_options_source_return_value",
                        "message": (
                            f"{page_id}/{element_id}: return value of options_source API "
                            f"{src_op_id!r} is discarded at every call site"
                        ),
                    })

        if action_type == "api":
            api_count += 1
            if len(discovered) == 0:
                continue
            op_id = row.get("operation_id", "").strip()
            candidates = candidate_api_names(op_id, api_files, openapi_paths)
            found_call, valid_consumption, _locs = check_api_calls(candidates, caller_files)
            if not found_call:
                failures.append({
                    "page_id": page_id,
                    "element_id": element_id,
                    "action_type": "api",
                    "operation_id": op_id,
                    "kind": "missing_api_call",
                    "message": (
                        f"{page_id}/{element_id}: no non-comment call to {op_id!r} "
                        f"(candidates: {candidates}) found in real source files"
                    ),
                })
            elif not valid_consumption:
                failures.append({
                    "page_id": page_id,
                    "element_id": element_id,
                    "action_type": "api",
                    "operation_id": op_id,
                    "kind": "discarded_return_value",
                    "message": (
                        f"{page_id}/{element_id}: return value of {op_id!r} is discarded "
                        "at every call site"
                    ),
                })
            if handler and handler not in func_defs_by_name:
                failures.append({
                    "page_id": page_id,
                    "element_id": element_id,
                    "action_type": "api",
                    "handler": handler,
                    "kind": "missing_handler",
                    "message": (
                        f"{page_id}/{element_id}: declared handler {handler!r} "
                        "not found in real source files"
                    ),
                })

        elif action_type == "navigate":
            nav_count += 1
            if len(discovered) == 0:
                continue
            route = row.get("route", "").strip()
            if not check_navigate_route(route, stripped_files):
                failures.append({
                    "page_id": page_id,
                    "element_id": element_id,
                    "action_type": "navigate",
                    "route": route,
                    "kind": "missing_navigation",
                    "message": (
                        f"{page_id}/{element_id}: navigation to route {route!r} "
                        "not found in real source files"
                    ),
                })

        elif action_type in ("local-ui", "local-only"):
            local_count += 1
            if len(discovered) == 0:
                continue
            if handler:
                defs = func_defs_by_name.get(handler, [])
                if not defs:
                    failures.append({
                        "page_id": page_id,
                        "element_id": element_id,
                        "action_type": action_type,
                        "handler": handler,
                        "kind": "missing_handler",
                        "message": (
                            f"{page_id}/{element_id}: local handler {handler!r} "
                            "not found in real source files"
                        ),
                    })
                elif all(
                    is_empty_handler_body(d["body"]) or is_placeholder_toast_body(d["body"])
                    for _rel, d in defs
                ):
                    failures.append({
                        "page_id": page_id,
                        "element_id": element_id,
                        "action_type": action_type,
                        "handler": handler,
                        "kind": "stub_handler",
                        "message": (
                            f"{page_id}/{element_id}: local handler {handler!r} "
                            "is empty or a placeholder stub"
                        ),
                    })

        else:
            failures.append({
                "page_id": page_id,
                "element_id": element_id,
                "action_type": action_type,
                "kind": "invalid_action_type",
                "message": (
                    f"{page_id}/{element_id}: unknown action_type {action_type!r} "
                    "(expected 'api', 'navigate', 'local-ui', or 'local-only')"
                ),
            })

    # Anti-pattern checks across scanned UI files
    for rel, text in stripped_files.items():
        suffix = Path(rel).suffix.lower()
        is_ui_file = suffix in UI_COMPONENT_EXTENSIONS

        # 1. Inline empty handlers
        for m in INLINE_EMPTY_HANDLER_RE.finditer(text):
            line_no = text.count("\n", 0, m.start()) + 1
            anti_patterns.append({
                "kind": "empty_handler",
                "file": rel,
                "line": line_no,
                "message": f"{rel}:{line_no}: inline empty/no-op event handler",
            })

        # Collect template-bound handler names in this file
        bound_names: set[str] = set()
        for m in TEMPLATE_HANDLER_BIND_RE.finditer(text):
            name = m.group(1) or m.group(2)
            if name:
                bound_names.add(name)

        # 2. Declared empty handlers & placeholder toast/alert stubs
        for d in all_func_defs.get(rel, []):
            fname = d["name"]
            if fname not in csv_handlers and fname not in bound_names:
                continue
            if is_empty_handler_body(d["body"]):
                anti_patterns.append({
                    "kind": "empty_handler",
                    "file": rel,
                    "line": d["line"],
                    "handler": fname,
                    "message": f"{rel}:{d['line']}: handler {fname!r} has an empty/no-op body",
                })
            elif is_placeholder_toast_body(d["body"]):
                anti_patterns.append({
                    "kind": "placeholder_toast_stub",
                    "file": rel,
                    "line": d["line"],
                    "handler": fname,
                    "message": (
                        f"{rel}:{d['line']}: handler {fname!r} is a placeholder toast/alert stub"
                    ),
                })

        # 3. Unbound form check
        if is_ui_file and FORM_TAG_RE.search(text):
            has_non_generic_form = bool(
                re.search(r"<(?:el-form|u-form|van-form|a-form)(?=[\s/>])", text, re.I)
            )
            if (has_non_generic_form or has_form_or_submit) and not INPUT_BINDING_RE.search(text):
                form_match = FORM_TAG_RE.search(text)
                line_no = text.count("\n", 0, form_match.start()) + 1 if form_match else 1
                anti_patterns.append({
                    "kind": "unbound_form",
                    "file": rel,
                    "line": line_no,
                    "message": (
                        f"{rel}:{line_no}: form component has zero input bindings "
                        "(v-model / :value / onChange / register / @input)"
                    ),
                })

    anti_patterns.extend(find_missing_dom_targets(stripped_files))
    anti_patterns.extend(find_unpopulated_selects(stripped_files))
    anti_patterns.extend(find_dead_javascript_links(stripped_files))
    anti_patterns.extend(find_unbound_template_controls(stripped_files))
    anti_patterns.extend(find_static_template_data_antipatterns(stripped_files))
    anti_patterns.extend(find_fake_static_inputs(stripped_files))
    anti_patterns.extend(find_unbound_csv_handlers(actions, stripped_files, all_func_defs))
    anti_patterns.extend(find_empty_modal_containers(stripped_files))
    anti_patterns.extend(find_inline_fake_success_toasts(stripped_files))
    anti_patterns.extend(find_dropped_form_fields(stripped_files, all_func_defs, api_files))
    anti_patterns.extend(find_handler_api_mismatches(actions, all_func_defs, api_files, openapi_paths))
    anti_patterns.extend(find_local_action_mutation_calls(actions, all_func_defs, api_files))
    anti_patterns.extend(find_noop_harness_shims(root, source_roots))

    orphan_apis = find_orphan_api_exports(api_files, caller_files)
    if args.fail_on_orphan_apis:
        anti_patterns.extend(orphan_apis)

    # Apply waivers
    today = date.today().isoformat()
    valid_waivers, waiver_errors = load_and_validate_waivers(
        design_dir / "ui-wiring-waivers.json", today
    )
    remaining_failures: list[dict] = []
    for f in failures:
        key = (f.get("page_id", ""), f.get("element_id", ""))
        waiver = valid_waivers.get(key)
        if waiver is not None:
            waivers_applied.append({
                "waiver_id": waiver["id"],
                "page_id": waiver["page_id"],
                "element_id": waiver["element_id"],
                "reason": waiver["reason"],
                "approved_by": waiver["approved_by"],
                "expires_at": waiver["expires_at"],
                "original_failure": f,
            })
        else:
            remaining_failures.append(f)

    remaining_failures.extend(waiver_errors)

    failed_action_keys = {
        (f.get("page_id", ""), f.get("element_id", ""))
        for f in remaining_failures
        if f.get("page_id") not in ("", "*")
    }
    waived_action_keys = {
        (w["page_id"], w["element_id"])
        for w in waivers_applied
    }
    total_actions = len(actions)
    passed_actions = max(0, total_actions - len(failed_action_keys) - len(waived_action_keys))
    if len(discovered) == 0:
        passed_actions = 0

    verdict = (
        "PASS"
        if len(remaining_failures) == 0 and len(anti_patterns) == 0 and len(discovered) > 0
        else "FAIL"
    )

    report = {
        "schema_version": "1.0",
        "change_id": args.change,
        "tool": "scripts/check-ui-wiring.py",
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "independent": bool(args.independent),
        "verifier_identity": verifier_id if args.independent else "",
        "builder_identity": builder_id if args.independent else "",
        "source_roots": source_roots,
        "scanned_files": len(discovered),
        "summary": {
            "total_actions": total_actions,
            "api_actions": api_count,
            "navigate_actions": nav_count,
            "local_actions": local_count,
            "lifecycle_actions": lifecycle_count,
            "passed": passed_actions,
            "failed": len(remaining_failures),
            "anti_patterns": len(anti_patterns),
            "orphan_apis": len(orphan_apis),
            "waived": len(waivers_applied),
        },
        "failures": remaining_failures,
        "anti_patterns": anti_patterns,
        "orphan_apis": orphan_apis,
        "waivers_applied": waivers_applied,
        "verdict": verdict,
    }

    write_report(out_path, report)

    for item in remaining_failures:
        print("ERROR:", item.get("message", item))
    for item in anti_patterns:
        print("ANTI-PATTERN:", item.get("message", item))
    if not args.fail_on_orphan_apis:
        for item in orphan_apis:
            print("WARNING:", item.get("message", item))

    if verdict == "FAIL":
        print(
            f"UI wiring check FAILED: {len(remaining_failures)} failure(s), "
            f"{len(anti_patterns)} anti-pattern(s), {len(discovered)} file(s) scanned."
        )
        return 1

    print(
        f"UI wiring check PASSED: {total_actions} action(s) verified "
        f"({len(waivers_applied)} waived) across {len(discovered)} file(s)."
    )
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
