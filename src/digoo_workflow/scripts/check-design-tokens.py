#!/usr/bin/env python3
"""Static, exact comparison between UI design tokens and the project token layer.

No browser and no screenshots: compare the actual values recorded in the UI
design contract (`## 设计令牌（实际值）` in figma-audit.md, derived from the
default HTML design documents or the optional Figma source) with CSS custom
properties in the project's global token file(s). This is the deterministic
half of visual regression; runtime geometry is covered by check-figma-layout.py.
"""
import argparse
import re
import sys
from pathlib import Path

from digoo_workflow import paths as _digoo_paths  # noqa: E402
ROOT = _digoo_paths.project_root()
CSS_VAR_RE = re.compile(r"--([A-Za-z0-9_-]+)\s*:\s*([^;]+);")
TOKEN_SECTION = ("## 设计令牌（实际值）", "## Design Tokens (Actual Values)")


def section_any(text, titles):
    for title in titles:
        found = section(text, title)
        if found:
            return found
    return ""


def section(text, title):
    start = text.find(title)
    if start < 0:
        return ""
    end = text.find("\n## ", start + len(title))
    return text[start:end if end >= 0 else len(text)]


def table_rows(section_text):
    rows = []
    for line in section_text.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        if re.match(r"^\|[\s:|-]+\|$", stripped):
            continue
        cells = [c.strip() for c in stripped.strip("|").split("|")]
        if cells and cells[0] in ("变量", "Variable", "Token"):
            continue
        rows.append(cells)
    return rows


def parse_css(paths):
    values = {}
    for path in paths:
        if not path.is_file():
            continue
        for name, value in CSS_VAR_RE.findall(path.read_text(encoding="utf-8")):
            values[f"--{name}"] = value.strip()
    return values


def resolve(value, values, depth=0):
    if depth > 6:
        return value
    match = re.fullmatch(r"var\(\s*(--[A-Za-z0-9_-]+)\s*(?:,\s*(.*))?\)", value.strip())
    if not match:
        return value
    name, fallback = match.group(1), match.group(2)
    if name in values:
        return resolve(values[name], values, depth + 1)
    return fallback.strip() if fallback else value


def norm_value(value, kind):
    text = value.strip().strip("`").strip('"').strip("'").strip()
    text = re.sub(r"\s+", "", text.lower())
    if kind == "COLOR":
        return text
    if kind == "NUMBER":
        if re.fullmatch(r"[0-9.]+", text):
            return text + "px"
        return text
    return text


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--change", required=True)
    parser.add_argument("--root", default=None, help="Project root directory")
    parser.add_argument("--tokens", action="append", required=True,
                        help="Global token CSS file; repeatable")
    args = parser.parse_args()

    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", args.change):
        print("Invalid change-id; use lowercase kebab-case.", file=sys.stderr)
        sys.exit(2)
    root = Path(args.root).resolve() if args.root else ROOT
    base = root / "openspec/changes" / args.change / "design"
    audit = base / "figma-audit.md"
    html_tokens = base / "ui-html" / "tokens.css"
    if not audit.is_file() and not html_tokens.is_file():
        print(f"BLOCKED: missing {audit.relative_to(root)} (and no design/ui-html/tokens.css)", file=sys.stderr)
        sys.exit(2)
    token_paths = [Path(p) if Path(p).is_absolute() else root / p for p in args.tokens]
    missing_files = [str(p) for p in token_paths if not p.is_file()]
    if missing_files:
        print(f"BLOCKED: token file(s) not found: {', '.join(missing_files)}", file=sys.stderr)
        sys.exit(2)

    text = audit.read_text(encoding="utf-8") if audit.is_file() else ""
    rows = table_rows(section_any(text, TOKEN_SECTION)) if text else []
    values = parse_css(token_paths)
    errors = []
    checked = 0

    if rows:
        for cells in rows:
            if len(cells) < 4:
                errors.append(f"token row is incomplete: {cells}")
                continue
            name, kind, actual, mapping = cells[0], cells[1].upper(), cells[2], cells[3]
            var_names = re.findall(r"--[A-Za-z0-9_-]+", mapping)
            if not var_names:
                errors.append(f"{name}: no CSS variable mapping in {mapping!r}")
                continue
            for var in var_names:
                if var not in values:
                    errors.append(f"{name}: CSS variable {var} is not defined in the token file(s)")
                    continue
                if kind not in ("COLOR", "NUMBER"):
                    errors.append(f"{name}: unsupported token kind {kind}; extend the checker before using this token")
                    continue
                resolved = resolve(values[var], values)
                expected = norm_value(actual, kind)
                got = norm_value(resolved, kind)
                checked += 1
                if expected != got:
                    errors.append(
                        f"{name}: expected {expected!r} from the UI design contract, but {var} is {got!r}"
                    )
    elif html_tokens.is_file():
        # SSOT mode (lite HTML-first): compare CSS custom properties directly from design/ui-html/tokens.css
        expected_vars = parse_css([html_tokens])
        if not expected_vars:
            print(f"BLOCKED: {html_tokens.relative_to(root)} defines no CSS custom properties", file=sys.stderr)
            sys.exit(2)
        for var, raw_expected in sorted(expected_vars.items()):
            resolved_expected = resolve(raw_expected, expected_vars)
            is_color = bool(re.search(r"#[0-9a-fA-F]{3,8}\b", resolved_expected))
            is_number = bool(re.fullmatch(r"\d+(?:\.\d+)?(?:px|rem|em)?", resolved_expected.strip()))
            if not is_color and not is_number:
                continue
            kind = "COLOR" if is_color else "NUMBER"
            if var not in values:
                errors.append(f"{var}: CSS variable from ui-html/tokens.css is missing in implemented token file(s)")
                continue
            resolved_got = resolve(values[var], values)
            exp_norm = norm_value(resolved_expected, kind)
            got_norm = norm_value(resolved_got, kind)
            checked += 1
            if exp_norm != got_norm:
                errors.append(
                    f"{var}: expected {exp_norm!r} from ui-html/tokens.css, but got {got_norm!r}"
                )
        if checked == 0 and not errors:
            print(f"BLOCKED: {html_tokens.relative_to(root)} defines no color/px custom properties to verify", file=sys.stderr)
            sys.exit(2)
    else:
        print(f"BLOCKED: {TOKEN_SECTION[0]} / {TOKEN_SECTION[1]} has no token rows", file=sys.stderr)
        sys.exit(2)

    if errors:
        for err in errors:
            print("ERROR:", err)
        print(f"Design token check failed: {len(errors)} issue(s).")
        sys.exit(1)
    print(f"Design token check passed: {checked} token(s) exactly match the token layer.")


if __name__ == "__main__":
    main()
