"""Shared constants, regexes, and JS/comment scanners for check-ui-wiring.py."""
from __future__ import annotations

import fnmatch
import re
from pathlib import Path

UI_COMPONENT_EXTENSIONS = {".vue", ".tsx", ".jsx", ".nvue", ".wxml"}

ALWAYS_EXCLUDED_DIRS = {
    "openspec", "node_modules", "dist", "build", ".git", "__tests__",
}

ALWAYS_EXCLUDED_FILE_GLOBS = ("*.spec.*", "*.test.*")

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

TEMPLATE_HANDLER_BIND_RE = re.compile(
    r"""(?:@click|@tap|@change|@command|@select|@current-change|@size-change|@sort-change|@selection-change|@tab-click|@tab-change|@confirm|@submit|@open|@opened|@close|@closed|@cancel|@ok|v-on:click|v-on:change|v-on:command|v-on:select|v-on:submit|v-on:open|v-on:opened|v-on:close|v-on:closed|v-on:cancel|v-on:confirm|v-on:ok|onClick|onChange|onSelect|onSubmit|onOpen|onClose|onCancel|onOk)\s*=\s*(?:["']\s*([A-Za-z_$][\w$]*)(?:\s*\([^)]*\))?\s*["']|\{\s*([A-Za-z_$][\w$]*)\s*\})"""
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
