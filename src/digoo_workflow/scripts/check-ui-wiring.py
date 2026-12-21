#!/usr/bin/env python3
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
SLUG_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

SOURCE_EXTENSIONS = {
    ".vue", ".tsx", ".jsx", ".ts", ".js", ".mjs", ".cjs", ".nvue", ".wxml",
}
UI_COMPONENT_EXTENSIONS = {".vue", ".tsx", ".jsx", ".nvue", ".wxml"}
DESIGN_CODE_SUFFIXES = {".vue", ".tsx", ".jsx", ".js", ".ts", ".html"}

ALWAYS_EXCLUDED_DIRS = {
    "openspec", "node_modules", "dist", "build", ".git", "__tests__",
}
ALWAYS_EXCLUDED_FILE_GLOBS = ("*.spec.*", "*.test.*")
COMMON_FALLBACK_ROOTS = (
    "web/src", "frontend/src", "app/src", "mobile/src", "client/src", "src",
)

REQUIRED_CSV_COLUMNS = [
    "page_id", "element_id", "element_type", "action_type",
]
LEGACY_TARGET_COLUMNS = ("route", "operation_id")

UI_PLATFORMS = {"web", "app", "h5", "mini-program"}
UI_LANGUAGES = {"typescript", "javascript"}

VOID_MUTATION_RE = re.compile(
    r"^(delete|remove|del|logout|reset|clear|revoke|cancel|close|unbind|"
    r"export|download|submit|save|create|update|add|edit|enable|disable|"
    r"toggle|assign|grant|approve|reject)",
    re.I,
)
QUERY_READ_RE = re.compile(
    r"^(list|get|fetch|query|load|search|page|detail|find|check)",
    re.I,
)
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

TEMPLATE_HANDLER_BIND_RE = re.compile(
    r"""(?:@click|@tap|@change|@command|@select|@current-change|@size-change|@sort-change|@selection-change|@tab-click|@tab-change|@confirm|@submit|@open|@opened|@close|@closed|@cancel|@ok|v-on:click|v-on:change|v-on:command|v-on:select|v-on:submit|v-on:open|v-on:opened|v-on:close|v-on:closed|v-on:cancel|v-on:confirm|v-on:ok|onClick|onChange|onSelect|onSubmit|onOpen|onClose|onCancel|onOk)\s*=\s*(?:["']\s*([A-Za-z_$][\w$]*)(?:\s*\([^)]*\))?\s*["']|\{\s*([A-Za-z_$][\w$]*)\s*\})"""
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

COMMENT_TOKEN_RE = re.compile(
    r"""'(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*"|`(?:\\.|[^`\\])*`|<!--[\s\S]*?-->|/\*[\s\S]*?\*/|//[^\n]*"""
)

JS_KEYWORDS = {
    "if", "for", "while", "switch", "catch", "with", "function",
    "return", "else", "try", "finally", "constructor", "class",
}

FUNC_DECL_RE = re.compile(
    r"(?:"
    r"(?:export\s+(?:default\s+)?)?(?:async\s+)?function\s+([A-Za-z_$][\w$]*)\s*\([^)]*\)\s*(?::[^{=]+)?\{"
    r"|"
    r"(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*(?::[^=]+)?=\s*(?:async\s+)?(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*(?::[^{=]+)?=>\s*\{"
    r"|"
    r"(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*(?::[^=]+)?=\s*(?:async\s+)?function\s*\([^)]*\)\s*(?::[^{=]+)?\{"
    r"|"
    r"([A-Za-z_$][\w$]*)\s*:\s*(?:async\s+)?(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*=>\s*\{"
    r"|"
    r"([A-Za-z_$][\w$]*)\s*:\s*(?:async\s+)?function\s*\([^)]*\)\s*\{"
    r"|"
    r"(?:^|\n)[ \t]*(?:async\s+)?([A-Za-z_$][\w$]*)\s*\([^)]*\)\s*(?::[^{=]+)?\{"
    r")"
)

CONCISE_ARROW_RE = re.compile(
    r"(?:"
    r"(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*(?::[^=]+)?=\s*(?:async\s+)?(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*(?::[^{=\n]+)?=>(?!\s*\{)\s*"
    r"|"
    r"([A-Za-z_$][\w$]*)\s*:\s*(?:async\s+)?(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*=>(?!\s*\{)\s*"
    r")"
)

EXPORTED_FUNC_RE = re.compile(
    r"export\s+(?:default\s+)?(?:(?:async\s+)?function\s+([A-Za-z_$][\w$]*)|(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=)"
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


def strip_comments(text: str) -> str:
    """Strip JS/TS //, /* */, and HTML <!-- --> comments while preserving strings and newlines."""
    def _replace(match: re.Match) -> str:
        token = match.group(0)
        if token[0] in ("'", '"', "`"):
            return token
        if token.startswith("//"):
            return ""
        # Preserve newlines for multi-line block / HTML comments
        return re.sub(r"[^\n]", " ", token)

    return COMMENT_TOKEN_RE.sub(_replace, text)


def glob_to_regex(pattern: str) -> re.Pattern:
    pat = pattern.replace("\\", "/").lstrip("./")
    i = 0
    n = len(pat)
    parts: list[str] = ["^"]
    while i < n:
        if pat[i:i + 3] == "**/":
            parts.append("(?:.*/)?")
            i += 3
        elif pat[i:i + 3] == "/**":
            parts.append("(?:/.*)?")
            i += 3
        elif pat[i:i + 2] == "**":
            parts.append(".*")
            i += 2
        elif pat[i] == "*":
            parts.append("[^/]*")
            i += 1
        elif pat[i] == "?":
            parts.append("[^/]")
            i += 1
        else:
            parts.append(re.escape(pat[i]))
            i += 1
    parts.append("$")
    return re.compile("".join(parts))


def matches_any_glob(rel_posix: str, globs: list[str]) -> bool:
    name = rel_posix.rsplit("/", 1)[-1]
    for g in globs:
        g_norm = g.replace("\\", "/").strip()
        if not g_norm:
            continue
        regex = glob_to_regex(g_norm)
        if regex.match(rel_posix):
            return True
        if "/" not in g_norm and fnmatch.fnmatch(name, g_norm):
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


def to_camel_case(name: str) -> str:
    parts = re.split(r"[-_]+", name)
    if len(parts) <= 1:
        return name
    return parts[0] + "".join(p[:1].upper() + p[1:] for p in parts[1:] if p)


def extract_brace_block(text: str, open_idx: int) -> tuple[str, int] | None:
    """Given index of '{', return (inner_body, close_idx) respecting JS strings."""
    n = len(text)
    if open_idx >= n or text[open_idx] != "{":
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
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    return text[open_idx + 1:i], i
        i += 1
    return None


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


def extract_expression_body(text: str, start_idx: int) -> str:
    """Extract a concise arrow-function expression body starting at start_idx."""
    n = len(text)
    i = start_idx
    paren_depth = 0
    bracket_depth = 0
    brace_depth = 0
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
                paren_depth += 1
            elif ch == ")":
                if paren_depth == 0:
                    break
                paren_depth -= 1
            elif ch == "[":
                bracket_depth += 1
            elif ch == "]":
                if bracket_depth == 0:
                    break
                bracket_depth -= 1
            elif ch == "{":
                brace_depth += 1
            elif ch == "}":
                if brace_depth == 0:
                    break
                brace_depth -= 1
            elif paren_depth == 0 and bracket_depth == 0 and brace_depth == 0:
                if ch in (";", "\n"):
                    break
        i += 1
    return text[start_idx:i].strip()


def find_function_definitions(stripped_text: str) -> list[dict]:
    """Return list of {name, body, line} for declared functions in stripped source text."""
    defs: list[dict] = []
    seen_spans: set[tuple[str, int]] = set()
    for match in FUNC_DECL_RE.finditer(stripped_text):
        name = next((g for g in match.groups() if g), None)
        if not name or name in JS_KEYWORDS:
            continue
        brace_idx = match.end() - 1
        key = (name, brace_idx)
        if key in seen_spans:
            continue
        seen_spans.add(key)
        block = extract_brace_block(stripped_text, brace_idx)
        if block is None:
            continue
        body, _ = block
        line = stripped_text.count("\n", 0, match.start()) + 1
        defs.append({"name": name, "body": body, "line": line})

    for match in CONCISE_ARROW_RE.finditer(stripped_text):
        name = next((g for g in match.groups() if g), None)
        if not name or name in JS_KEYWORDS:
            continue
        body_start = match.end()
        key = (name, body_start)
        if key in seen_spans:
            continue
        seen_spans.add(key)
        body = extract_expression_body(stripped_text, body_start)
        if not body:
            continue
        line = stripped_text.count("\n", 0, match.start()) + 1
        defs.append({"name": name, "body": body, "line": line})

    return defs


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


def candidate_api_names(
    operation_id: str,
    api_files: dict[str, str],
    openapi_paths: dict[str, str],
) -> list[str]:
    """Build candidate function names for an OpenAPI operation_id."""
    candidates: list[str] = []
    op = operation_id.strip()
    if not op:
        return candidates
    candidates.append(op)
    tail = op.rsplit(".", 1)[-1]
    if tail != op:
        candidates.append(tail)
    for base in (op, tail):
        if "-" in base or "_" in base:
            camel = to_camel_case(base)
            if camel not in candidates:
                candidates.append(camel)

    # Discover exported functions in api_module_globs referencing op or its OpenAPI path
    op_path = openapi_paths.get(op, "")
    static_path = re.split(r"[:{]", op_path, maxsplit=1)[0] if op_path else ""
    for _rel, text in api_files.items():
        defs = find_function_definitions(text)
        for d in defs:
            fname = d["name"]
            if fname in candidates:
                continue
            if op in d["body"] or (static_path and len(static_path) > 1 and static_path in d["body"]):
                candidates.append(fname)
        for m in EXPORTED_FUNC_RE.finditer(text):
            fname = m.group(1) or m.group(2)
            if not fname or fname in candidates:
                continue
            snippet = text[m.start():m.start() + 400]
            if op in snippet or (static_path and len(static_path) > 1 and static_path in snippet):
                candidates.append(fname)

    return list(dict.fromkeys(candidates))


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
