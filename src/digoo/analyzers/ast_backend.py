"""Pluggable AST/structural parser backend for frontend components (Vue SFC, TS/TSX, JS/JSX).

Uses optional `tree-sitter` (+ `tree-sitter-javascript` / `tree-sitter-typescript`) when installed
via `pip install "digoo-workflow-v4[ast]"`, and falls back deterministically to the pure-stdlib
structural scanner so the core engine remains zero-dependency.
"""
from __future__ import annotations

import importlib
import importlib.util
import re
from dataclasses import dataclass, field
from typing import Any, Protocol

VUE_TEMPLATE_RE = re.compile(r"<template\b[^>]*>([\s\S]*)</template>", re.I)
VUE_SCRIPT_RE = re.compile(r"<script\b[^>]*>([\s\S]*?)</script>", re.I)
CALL_EXPR_RE = re.compile(
    r"(?<![.\w$])(?:([A-Za-z_$][\w$]*)\s*\.\s*)*([A-Za-z_$][\w$]*)\s*\("
)
_CALL_KEYWORDS = frozenset(
    {
        "if", "for", "while", "switch", "catch", "return", "throw", "new",
        "typeof", "void", "delete", "await", "yield", "import", "function",
        "super", "class", "with", "else", "try", "finally", "do",
    }
)
_JS_KEYWORDS = frozenset({"if", "for", "while", "switch", "catch", "else", "try", "finally", "do"})
FUNC_HEADER_RE = re.compile(
    r"(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s+([A-Za-z_$][\w$]*)\s*\([^)]*\)\s*(?::\s*[^{=]+)?\{"
    r"|(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*(?::\s*[^=]+)?=\s*(?:async\s*)?(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*(?::\s*[^{=]+)?=>\s*\{"
    r"|(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s+)?function\b[^{]*\{"
    r"|(?:^|\n)[ \t]*(?:async\s+)?([A-Za-z_$][\w$]*)\s*\([^)]*\)\s*(?::\s*[^{]+)?\{"
)
JSX_EVENT_RE = re.compile(r"""\b(on[A-Z]\w*)\s*=\s*\{""")
JSX_COND_RE = re.compile(r"\{\s*([A-Za-z_$][\w$]*(?:\s*(?:\?\.\s*[\w$]+|\.\s*[\w$]+))?)\s*(?:&&|\?)")
INTERACTIVE_TAG_RE = re.compile(
    r"<(?:button|el-button|a|van-button|u-button|n-button|a-button|Button)\b|(?:@|v-on:)(?:click|submit|change|input|blur|select|clear|keydown|keyup|update:modelValue|update:model-value)\b|on(?:Click|Submit|Change|Input|Blur|Select|Clear|KeyDown|KeyUp)\s*=",
    re.I,
)
ASSIGN_RE_TEMPLATE = (
    r"(?:\b{esc}\s*\.\s*value\s*=\s*([^;\n]+)"
    r"|(?<![=!<>])\b{esc}\s*=\s*(?![=>])([^;\n]+)"
    r"|\b{setter}\s*\(([^)\n]+)\))"
)
FALSY_EXPR_RE = re.compile(r"^\s*(?:null|undefined|false|0|''|\"\"|void\s+0)\s*[;,)]?\s*$", re.I)
STRING_LITERAL_RE = re.compile(r"""`(?:\\.|[^`\\])*`|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'""")


@dataclass(frozen=True)
class ParsedFunction:
    """Normalized function representation emitted by both AST and stdlib backends."""

    name: str
    body_start: int
    body_end: int
    body: str
    calls: tuple[tuple[str, int], ...] = field(default_factory=tuple)  # (callee_name, offset_in_body)


@dataclass(frozen=True)
class GuardedControl:
    """Interactive control guarded by a positive conditional expression."""

    var: str
    line: int


@dataclass(frozen=True)
class AssignmentSite:
    """Truthy assignment to a reactive variable inside a named function."""

    func_name: str
    after_pos: int  # offset within function body immediately after assignment
    func_body: str


class ComponentAstBackend(Protocol):
    name: str

    def parse_functions(self, code: str, *, suffix: str = ".ts") -> list[ParsedFunction]: ...
    def extract_calls(self, code: str, *, suffix: str = ".ts") -> list[tuple[str, int]]: ...
    def extract_jsx_event_handlers(self, code: str, *, suffix: str = ".tsx") -> set[str]: ...
    def extract_jsx_guarded_controls(self, code: str, *, suffix: str = ".tsx") -> list[GuardedControl]: ...


def ast_capabilities() -> dict[str, Any]:
    """Report optional `tree-sitter` and language grammar installation status."""
    has_ts = importlib.util.find_spec("tree_sitter") is not None
    has_js = importlib.util.find_spec("tree_sitter_javascript") is not None
    has_py_ts = importlib.util.find_spec("tree_sitter_typescript") is not None
    active = "tree-sitter" if (has_ts and (has_js or has_py_ts)) else "stdlib"
    return {
        "active_backend": active,
        "tree_sitter_installed": has_ts,
        "grammars": {
            "javascript": has_js,
            "typescript": has_py_ts,
            "tsx": has_py_ts,
        },
        "install_hint": (
            ""
            if active == "tree-sitter"
            else 'Optional AST precision boost: pip install "digoo-workflow-v4[ast]"'
        ),
    }


def strip_string_literals_preserve_len(text: str) -> str:
    """Replace string/template literal contents with spaces so regex call scanning avoids string false positives."""
    def _blank(m: re.Match[str]) -> str:
        s = m.group(0)
        return s[0] + "".join("\n" if ch == "\n" else " " for ch in s[1:-1]) + s[-1]

    return STRING_LITERAL_RE.sub(_blank, text)


def _extract_brace_block(text: str, open_brace_idx: int) -> tuple[str, int]:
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


def _line_no(text: str, pos: int) -> int:
    return text.count("\n", 0, pos) + 1


def _extract_positive_guard_var(expr: str) -> str:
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


def _stdlib_extract_calls(body: str) -> list[tuple[str, int]]:
    """Extract call expressions ignoring string/template literal contents and JS keywords."""
    sanitized = strip_string_literals_preserve_len(body)
    out: list[tuple[str, int]] = []
    for m in CALL_EXPR_RE.finditer(sanitized):
        callee = m.group(2)
        if callee in _CALL_KEYWORDS:
            continue
        out.append((callee, m.start(2)))
    return out


class StdlibAstBackend:
    """Zero-dependency pure-Python structural backend."""

    name = "stdlib"

    def parse_functions(self, code: str, *, suffix: str = ".ts") -> list[ParsedFunction]:
        funcs: list[ParsedFunction] = []
        for m in FUNC_HEADER_RE.finditer(code):
            name = next((g for g in m.groups() if g), "")
            if not name or name in _JS_KEYWORDS:
                continue
            open_idx = code.find("{", m.start(), m.end())
            if open_idx < 0:
                continue
            body, close_idx = _extract_brace_block(code, open_idx)
            funcs.append(
                ParsedFunction(
                    name=name,
                    body_start=open_idx + 1,
                    body_end=close_idx,
                    body=body,
                    calls=tuple(_stdlib_extract_calls(body)),
                )
            )
        return funcs

    def extract_calls(self, code: str, *, suffix: str = ".ts") -> list[tuple[str, int]]:
        return _stdlib_extract_calls(code)

    def extract_jsx_event_handlers(self, code: str, *, suffix: str = ".tsx") -> set[str]:
        handlers: set[str] = set()
        for m in JSX_EVENT_RE.finditer(code):
            open_brace = m.end() - 1
            expr, _ = _extract_brace_block(code, open_brace)
            for tok in re.findall(r"\b([A-Za-z_$][\w$]*)\b", strip_string_literals_preserve_len(expr)):
                if tok not in _CALL_KEYWORDS:
                    handlers.add(tok)
        return handlers

    def extract_jsx_guarded_controls(self, code: str, *, suffix: str = ".tsx") -> list[GuardedControl]:
        controls: list[GuardedControl] = []
        for m in JSX_COND_RE.finditer(code):
            var = _extract_positive_guard_var(m.group(1))
            if not var:
                continue
            window = code[m.end() : m.end() + 300]
            if INTERACTIVE_TAG_RE.search(window):
                controls.append(GuardedControl(var=var, line=_line_no(code, m.start())))
        return controls


class TreeSitterAstBackend:
    """Optional real CST/AST backend powered by `tree-sitter` (>= 0.23) and JS/TS grammars."""

    name = "tree-sitter"

    def __init__(self, *, ts_mod: Any = None, languages: dict[str, Any] | None = None) -> None:
        self._ts = ts_mod if ts_mod is not None else importlib.import_module("tree_sitter")
        self._languages: dict[str, Any] = dict(languages) if languages is not None else {}
        self._fallback = StdlibAstBackend()
        if not self._languages:
            self._load_default_languages()

    def _load_default_languages(self) -> None:
        Language = self._ts.Language
        try:
            js_mod = importlib.import_module("tree_sitter_javascript")
            js_lang = Language(js_mod.language())
            self._languages[".js"] = js_lang
            self._languages[".jsx"] = js_lang
        except Exception:
            pass
        try:
            ts_lang_mod = importlib.import_module("tree_sitter_typescript")
            self._languages[".ts"] = Language(ts_lang_mod.language_typescript())
            self._languages[".tsx"] = Language(ts_lang_mod.language_tsx())
        except Exception:
            pass

    def _parser_for(self, suffix: str) -> Any | None:
        ext = suffix.lower()
        lang = self._languages.get(ext)
        if lang is None:
            lang = self._languages.get(".tsx") or self._languages.get(".ts") or self._languages.get(".js")
        if lang is None:
            return None
        try:
            return self._ts.Parser(lang)
        except TypeError:
            p = self._ts.Parser()
            p.set_language(lang)
            return p

    def _parse_tree(self, code: str, suffix: str) -> tuple[Any | None, bytes]:
        parser = self._parser_for(suffix)
        raw = code.encode("utf-8")
        if parser is None:
            return None, raw
        return parser.parse(raw), raw

    @staticmethod
    def _node_text(node: Any, raw: bytes) -> str:
        return raw[node.start_byte : node.end_byte].decode("utf-8", errors="replace")

    @classmethod
    def _callee_from_call_node(cls, call_node: Any, raw: bytes) -> str:
        fn = call_node.child_by_field_name("function")
        if fn is None:
            return ""
        if fn.type == "identifier":
            return cls._node_text(fn, raw)
        if fn.type == "member_expression":
            prop = fn.child_by_field_name("property")
            if prop is not None:
                return cls._node_text(prop, raw)
        return ""

    @classmethod
    def _collect_calls_in_node(cls, root_node: Any, raw: bytes, base_byte: int) -> list[tuple[str, int]]:
        calls: list[tuple[str, int]] = []
        stack = [root_node]
        while stack:
            node = stack.pop()
            if node.type == "call_expression":
                callee = cls._callee_from_call_node(node, raw)
                if callee and callee not in _CALL_KEYWORDS:
                    calls.append((callee, max(0, node.start_byte - base_byte)))
            stack.extend(reversed(getattr(node, "children", ())))
        calls.sort(key=lambda pair: pair[1])
        return calls

    def parse_functions(self, code: str, *, suffix: str = ".ts") -> list[ParsedFunction]:
        tree, raw = self._parse_tree(code, suffix)
        if tree is None:
            return self._fallback.parse_functions(code, suffix=suffix)

        funcs: list[ParsedFunction] = []
        stack = [tree.root_node]
        while stack:
            node = stack.pop()
            ntype = node.type
            if ntype in ("function_declaration", "method_definition"):
                name_node = node.child_by_field_name("name")
                body_node = node.child_by_field_name("body")
                if name_node is not None and body_node is not None:
                    fname = self._node_text(name_node, raw)
                    btext = self._node_text(body_node, raw)
                    bcalls = self._collect_calls_in_node(body_node, raw, body_node.start_byte)
                    funcs.append(
                        ParsedFunction(
                            name=fname,
                            body_start=body_node.start_byte,
                            body_end=body_node.end_byte,
                            body=btext,
                            calls=tuple(bcalls),
                        )
                    )
            elif ntype == "variable_declarator":
                name_node = node.child_by_field_name("name")
                val_node = node.child_by_field_name("value")
                if name_node is not None and val_node is not None and val_node.type in ("arrow_function", "function_expression", "function"):
                    body_node = val_node.child_by_field_name("body")
                    if body_node is not None:
                        fname = self._node_text(name_node, raw)
                        btext = self._node_text(body_node, raw)
                        bcalls = self._collect_calls_in_node(body_node, raw, body_node.start_byte)
                        funcs.append(
                            ParsedFunction(
                                name=fname,
                                body_start=body_node.start_byte,
                                body_end=body_node.end_byte,
                                body=btext,
                                calls=tuple(bcalls),
                            )
                        )
            stack.extend(reversed(getattr(node, "children", ())))
        return funcs

    def extract_calls(self, code: str, *, suffix: str = ".ts") -> list[tuple[str, int]]:
        tree, raw = self._parse_tree(code, suffix)
        if tree is None:
            return self._fallback.extract_calls(code, suffix=suffix)
        return self._collect_calls_in_node(tree.root_node, raw, 0)

    def extract_jsx_event_handlers(self, code: str, *, suffix: str = ".tsx") -> set[str]:
        tree, raw = self._parse_tree(code, suffix)
        if tree is None:
            return self._fallback.extract_jsx_event_handlers(code, suffix=suffix)
        handlers: set[str] = set()
        stack = [tree.root_node]
        while stack:
            node = stack.pop()
            if node.type == "jsx_attribute":
                children = list(getattr(node, "children", ()))
                if len(children) >= 2:
                    attr_name = self._node_text(children[0], raw)
                    if re.match(r"^on[A-Z]\w*$", attr_name):
                        val_text = "".join(self._node_text(c, raw) for c in children[1:])
                        for tok in re.findall(r"\b([A-Za-z_$][\w$]*)\b", strip_string_literals_preserve_len(val_text)):
                            if tok not in _CALL_KEYWORDS:
                                handlers.add(tok)
            stack.extend(reversed(getattr(node, "children", ())))
        return handlers

    def extract_jsx_guarded_controls(self, code: str, *, suffix: str = ".tsx") -> list[GuardedControl]:
        tree, raw = self._parse_tree(code, suffix)
        if tree is None:
            return self._fallback.extract_jsx_guarded_controls(code, suffix=suffix)
        controls: list[GuardedControl] = []
        stack = [tree.root_node]
        while stack:
            node = stack.pop()
            if node.type in ("binary_expression", "conditional_expression"):
                full_text = self._node_text(node, raw)
                if "&&" in full_text or "?" in full_text:
                    left_node = node.child_by_field_name("left") or node.child_by_field_name("condition")
                    right_node = node.child_by_field_name("right") or node.child_by_field_name("consequence")
                    if left_node is not None and right_node is not None:
                        var = _extract_positive_guard_var(self._node_text(left_node, raw))
                        right_txt = self._node_text(right_node, raw)
                        if var and INTERACTIVE_TAG_RE.search(right_txt):
                            line = node.start_point[0] + 1 if hasattr(node, "start_point") else _line_no(code, node.start_byte)
                            controls.append(GuardedControl(var=var, line=line))
            stack.extend(reversed(getattr(node, "children", ())))
        return controls


def get_ast_backend(prefer: str = "auto") -> ComponentAstBackend:
    """Return the active AST backend (`tree-sitter` when installed and requested, else `stdlib`)."""
    if prefer == "stdlib":
        return StdlibAstBackend()
    caps = ast_capabilities()
    if caps["active_backend"] == "tree-sitter":
        try:
            return TreeSitterAstBackend()
        except Exception:
            pass
    return StdlibAstBackend()


def find_truthy_assignments(funcs: list[ParsedFunction], var: str) -> list[AssignmentSite]:
    """Return truthy assignment sites for reactive variable `var` across parsed functions."""
    esc = re.escape(var)
    setter_name = f"set{var[:1].upper()}{var[1:]}"
    assign_re = re.compile(ASSIGN_RE_TEMPLATE.format(esc=esc, setter=re.escape(setter_name)))
    sites: list[AssignmentSite] = []
    for fn in funcs:
        sanitized = strip_string_literals_preserve_len(fn.body)
        for am in assign_re.finditer(sanitized):
            rhs = next((fn.body[am.start(i) : am.end(i)] for i in (1, 2, 3) if am.group(i) is not None), "")
            if FALSY_EXPR_RE.match(rhs):
                continue
            sites.append(AssignmentSite(func_name=fn.name, after_pos=am.end(), func_body=fn.body))
    return sites


def extract_vue_script_and_template(text: str) -> tuple[str, int, str]:
    """Return `(template_inner, template_inner_offset, joined_scripts)` for a Vue SFC."""
    tpl_m = VUE_TEMPLATE_RE.search(text)
    tpl = tpl_m.group(1) if tpl_m else ""
    tpl_off = tpl_m.start(1) if tpl_m else 0
    script = "\n".join(sm.group(1) for sm in VUE_SCRIPT_RE.finditer(text))
    return tpl, tpl_off, script
