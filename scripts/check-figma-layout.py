#!/usr/bin/env python3
"""Parameterized visual regression: compare UI design geometry with runtime DOM.

Expected values come from the compact assertion table `design/figma-layout.csv`
(derived from the rendered HTML design documents by default, or from Figma
`get_design_context` / `get_metadata` for the optional/legacy Figma source).
Actual values come from the running DOM measured with Playwright at the PAGE
viewport recorded in each CSV row (falling back to the CLI viewport, default
1440x900). No screenshots are involved.

Exit codes:
  0 PASS
  1 FAIL (missing element / geometry / text / font mismatch)
  2 BLOCKED (missing inputs, Playwright unavailable, login/browser failure)
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LAYOUT_REQUIRED = [
    "page_id", "route", "element_id", "figma_node_id", "x", "y", "width", "height",
    "dom_selector", "assert_geometry", "assert_text", "tolerance_px",
    "text_content", "font_size", "font_weight", "notes",
]
PAGE_RE = re.compile(r"PAGE-\d{3}")


class Blocked(Exception):
    pass


def fail(msg, code=1):
    print(msg, file=sys.stderr)
    sys.exit(code)


def load_csv(path, required):
    if not path.is_file():
        raise Blocked(f"missing input: {path.relative_to(ROOT)}")
    with path.open(newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        fields = set(reader.fieldnames or [])
        missing = [c for c in required if c not in fields]
        if missing:
            raise Blocked(f"{path.relative_to(ROOT)} missing columns: {', '.join(missing)}")
        return [{(k or ''): (v or '').strip() for k, v in row.items()} for row in reader]


def num(value, field, where):
    try:
        return float(str(value).strip())
    except ValueError:
        raise Blocked(f"{where}: {field} must be numeric, got {value!r}")


def truthy(value):
    return str(value).strip().lower() in {"1", "true", "yes", "y", "是"}


def norm_text(value):
    return re.sub(r"\s+", " ", (value or "").strip())


def parse_viewport(raw):
    match = re.fullmatch(r"(\d+)x(\d+)", raw.strip().lower())
    if not match:
        raise Blocked(f"--viewport must look like 1440x900, got {raw!r}")
    return int(match.group(1)), int(match.group(2))


def _display_path(path: Path) -> str:
    try:
        return path.resolve().relative_to(ROOT.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def _glob_to_regex(pattern: str) -> re.Pattern:
    parts = ["^"]
    i = 0
    n = len(pattern)
    while i < n:
        if pattern[i : i + 2] == "**":
            parts.append(".*")
            i += 2
        elif pattern[i] == "*":
            parts.append("[^/]*")
            i += 1
        else:
            parts.append(re.escape(pattern[i]))
            i += 1
    parts.append("$")
    return re.compile("".join(parts), re.DOTALL)


def load_mock_routes(path: Path) -> list[dict]:
    path = Path(path)
    if not path.is_file():
        raise Blocked(f"missing mock routes file: {_display_path(path)}")
    try:
        raw_text = path.read_text(encoding="utf-8-sig")
        data = json.loads(raw_text)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise Blocked(f"invalid mock routes JSON in {_display_path(path)}: {exc}")

    if not isinstance(data, dict) or not isinstance(data.get("routes"), list):
        raise Blocked(
            f"invalid mock routes schema in {_display_path(path)}: "
            "expected top-level object with 'routes' list"
        )

    normalized: list[dict] = []
    for idx, entry in enumerate(data["routes"]):
        where = f"{_display_path(path)} routes[{idx}]"
        if not isinstance(entry, dict):
            raise Blocked(f"{where}: route entry must be an object")

        url_pattern = entry.get("url_pattern")
        if not isinstance(url_pattern, str) or not url_pattern.strip():
            raise Blocked(f"{where}: url_pattern must be a non-empty string")

        method = entry.get("method", "")
        if not isinstance(method, str):
            raise Blocked(f"{where}: method must be a string")

        pages = entry.get("pages", [])
        if not isinstance(pages, list) or any(
            not isinstance(p, str) or not PAGE_RE.fullmatch(p) for p in pages
        ):
            raise Blocked(f"{where}: pages must be a list of PAGE-NNN strings")

        required = entry.get("required", False)
        if not isinstance(required, bool):
            raise Blocked(f"{where}: required must be a boolean")

        status = entry.get("status", 200)
        if isinstance(status, bool) or not isinstance(status, int) or not (100 <= status <= 599):
            raise Blocked(f"{where}: status must be an HTTP status integer (100-599)")

        content_type = entry.get("content_type", "application/json")
        if not isinstance(content_type, str) or not content_type.strip():
            raise Blocked(f"{where}: content_type must be a non-empty string")

        body = entry.get("body", {})

        normalized.append(
            {
                "url_pattern": url_pattern.strip(),
                "method": method.strip().upper(),
                "pages": list(pages),
                "required": required,
                "status": status,
                "content_type": content_type.strip(),
                "body": body,
            }
        )
    return normalized


def match_mock_route(
    routes: list[dict], url: str, method: str, page_id: str
) -> tuple[int, dict] | None:
    req_method = (method or "").strip().upper()
    for idx, route in enumerate(routes):
        pages = route.get("pages") or []
        if pages and page_id not in pages:
            continue
        route_method = str(route.get("method", "")).strip().upper()
        if route_method and route_method != req_method:
            continue
        pattern = str(route.get("url_pattern", ""))
        if _glob_to_regex(pattern).match(url):
            return (idx, route)
    return None


def evaluate_mock_usage(
    routes: list[dict],
    matched_counts: dict[int, int],
    tested_pages: list[str],
    *,
    require_api_requests: bool = False,
) -> tuple[bool, list[str], dict]:
    total_matched = sum(matched_counts.values())
    tested_set = set(tested_pages)
    unmatched_required: list[str] = []

    for idx, route in enumerate(routes):
        if route.get("required") is True:
            route_pages = route.get("pages") or []
            applies = (not route_pages) or any(p in tested_set for p in route_pages)
            if applies and matched_counts.get(idx, 0) == 0:
                method = str(route.get("method", "")).strip().upper()
                pattern = str(route.get("url_pattern", ""))
                label = f"{method} {pattern}" if method else pattern
                unmatched_required.append(label)

    passed = True
    warnings: list[str] = []
    if unmatched_required:
        passed = False
    if require_api_requests and routes and total_matched == 0:
        passed = False
    elif routes and total_matched == 0:
        warnings.append(
            "mock_routes configured but 0 API requests matched across tested pages"
        )

    summary = {
        "count": len(routes),
        "matched_requests": total_matched,
        "unmatched_required": unmatched_required,
        "warnings": warnings,
    }
    return passed, warnings, summary


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--change", required=True)
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--viewport", default="1440x900")
    parser.add_argument("--out")
    parser.add_argument("--storage-state", default="")
    parser.add_argument("--login-account", default="")
    parser.add_argument("--login-password", default="")
    parser.add_argument("--login-path", default="/api/v1/platform/auth/login")
    parser.add_argument("--token-key", default="platform.token")
    parser.add_argument("--frame-selector", default="#app")
    parser.add_argument("--page", action="append", default=[])
    parser.add_argument("--mock-routes", default="")
    parser.add_argument("--require-api-requests", action="store_true", default=False)
    args = parser.parse_args()

    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", args.change):
        fail("Invalid change-id; use lowercase kebab-case.", 2)
    base = ROOT / "openspec/changes" / args.change / "design"
    layout_path = base / "figma-layout.csv"
    out_path = Path(args.out) if args.out else base / "evidence/figma-layout-check.json"
    if not out_path.is_absolute():
        out_path = ROOT / out_path

    default_mock_path = base / "layout-mock-routes.json"
    mock_routes_path = None
    if args.mock_routes:
        mock_routes_path = Path(args.mock_routes)
        if not mock_routes_path.is_absolute():
            mock_routes_path = ROOT / mock_routes_path
    elif default_mock_path.is_file():
        mock_routes_path = default_mock_path

    try:
        layout = load_csv(layout_path, LAYOUT_REQUIRED)
        width, height = parse_viewport(args.viewport)
        mock_routes = (
            load_mock_routes(mock_routes_path) if mock_routes_path is not None else []
        )
    except Blocked as exc:
        fail(f"BLOCKED: {exc}", 2)

    layout_by_page = {}
    for row in layout:
        pid = row["page_id"]
        if not PAGE_RE.fullmatch(pid):
            fail(f"FAIL: invalid page_id in figma-layout.csv: {pid!r}", 1)
        if not row["route"] or row["route"].upper() == "PENDING":
            fail(f"FAIL: {pid}/{row['element_id']} has no route (07 must fill it)", 1)
        if not row["dom_selector"] or row["dom_selector"].upper() == "PENDING":
            fail(f"FAIL: {pid}/{row['element_id']} has no dom_selector (07 must fill it)", 1)
        if row["assert_geometry"].upper() not in {"Y", "N"}:
            fail(f"FAIL: {pid}/{row['element_id']} assert_geometry must be Y/N", 1)
        if row["assert_text"].upper() not in {"Y", "N"}:
            fail(f"FAIL: {pid}/{row['element_id']} assert_text must be Y/N", 1)
        for field in ("x", "y", "width", "height", "tolerance_px"):
            num(row[field], field, f"{pid}/{row['element_id']}")
        # New-contract rows carry a per-page viewport so one Change can assert
        # Web (1440x900) and App/H5 (375x812) designs at their own sizes.
        viewport_raw = str(row.get("viewport", "")).strip().lower()
        if viewport_raw and viewport_raw != "pending":
            match = re.fullmatch(r"(\d+)[x×](\d+)", viewport_raw)
            if not match:
                fail(
                    f"FAIL: {pid}/{row['element_id']} viewport must look like "
                    f"1440x900 or 375x812, got {row.get('viewport')!r}",
                    1,
                )
        layout_by_page.setdefault(pid, []).append(row)
    if not layout_by_page:
        fail("FAIL: figma-layout.csv has no rows", 1)

    pages_arg = [p for p in args.page if p]
    if pages_arg:
        missing = [p for p in pages_arg if p not in layout_by_page]
        if missing:
            fail(f"FAIL: requested page(s) not in figma-layout.csv: {', '.join(missing)}", 1)
        page_ids = pages_arg
    else:
        page_ids = sorted(layout_by_page)

    try:
        from playwright.sync_api import sync_playwright
    except Exception as exc:  # noqa: BLE001
        fail(f"BLOCKED: Python Playwright is unavailable ({exc}). "
             "Install playwright and its browser, or implement an equivalent "
             "project runner and record it in design.md.", 2)

    result = {
        "change_id": args.change,
        "tool": "scripts/check-figma-layout.py",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "base_url": args.base_url,
        "viewport": {"width": width, "height": height},
        "frame_selector": args.frame_selector,
        "pages": [],
        "result": "PASS",
    }

    matched_counts: dict[int, int] = {}

    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            for pid in page_ids:
                rows = layout_by_page[pid]
                routes = {str(row.get("route", "")).strip() for row in rows if str(row.get("route", "")).strip()}
                if len(routes) != 1:
                    fail(f"FAIL: {pid} rows use inconsistent routes: {sorted(routes)}", 1)
                route = rows[0]["route"]
                url = args.base_url.rstrip("/") + (route if route.startswith("/") else "/" + route)
                viewport_raw = {
                    str(row.get("viewport", "")).strip().lower()
                    for row in rows
                    if str(row.get("viewport", "")).strip()
                    and str(row.get("viewport", "")).strip().upper() != "PENDING"
                }
                if len(viewport_raw) > 1:
                    fail(f"FAIL: {pid} rows use inconsistent viewports: {sorted(viewport_raw)}", 1)
                if viewport_raw:
                    page_width, page_height = parse_viewport(
                        next(iter(viewport_raw)).replace("×", "x")
                    )
                else:
                    page_width, page_height = width, height
                context_args = {"viewport": {"width": page_width, "height": page_height}}
                if args.storage_state:
                    context_args["storage_state"] = args.storage_state
                context = browser.new_context(**context_args)
                if args.login_account and route != "/login":
                    login_url = args.base_url.rstrip("/") + args.login_path
                    response = context.request.post(login_url, data={
                        "account": args.login_account,
                        "password": args.login_password,
                    })
                    if not response.ok:
                        fail(f"BLOCKED: login failed for {pid} (HTTP {response.status})", 2)
                    token = response.json().get("token") or response.json().get("data", {}).get("token")
                    if not token:
                        fail(f"BLOCKED: login response has no token for {pid}", 2)
                    context.add_init_script(
                        f"sessionStorage.setItem({args.token_key!r}, {token!r});"
                    )
                page = context.new_page()
                if mock_routes:
                    def _handle_route(pw_route, _pid=pid):
                        matched = match_mock_route(
                            mock_routes,
                            pw_route.request.url,
                            pw_route.request.method,
                            _pid,
                        )
                        if matched is None:
                            pw_route.continue_()
                            return
                        idx, cfg = matched
                        matched_counts[idx] = matched_counts.get(idx, 0) + 1
                        body = cfg.get("body", {})
                        body_str = (
                            body
                            if isinstance(body, str)
                            else json.dumps(body, ensure_ascii=False)
                        )
                        pw_route.fulfill(
                            status=cfg.get("status", 200),
                            content_type=cfg.get("content_type", "application/json"),
                            body=body_str,
                        )

                    page.route("**/*", _handle_route)
                page.goto(url, wait_until="networkidle")

                frame_rect = None
                if args.frame_selector:
                    frame = page.locator(args.frame_selector).first
                    if frame.count():
                        frame_rect = frame.bounding_box()
                origin_x = float(frame_rect["x"]) if frame_rect else 0.0
                origin_y = float(frame_rect["y"]) if frame_rect else 0.0

                page_result = {
                    "page_id": pid,
                    "platform": rows[0].get("platform", ""),
                    "route": route,
                    "url": url,
                    "viewport": {"width": page_width, "height": page_height},
                    "result": "PASS",
                    "element_count": len(rows),
                    "max_delta_px": 0.0,
                    "tolerance_px": max(num(row["tolerance_px"], "tolerance_px", pid) for row in rows),
                    "missing_elements": [],
                    "mismatches": [],
                    "elements": [],
                }
                for row in rows:
                    element_id = row["element_id"]
                    tol = num(row["tolerance_px"], "tolerance_px", pid)
                    selector = row["dom_selector"]
                    expected = {
                        "x": num(row["x"], "x", pid),
                        "y": num(row["y"], "y", pid),
                        "width": num(row["width"], "width", pid),
                        "height": num(row["height"], "height", pid),
                    }
                    element = {
                        "element_id": element_id,
                        "figma_node_id": row["figma_node_id"],
                        "dom_selector": selector,
                        "tolerance_px": tol,
                        "assert_geometry": truthy(row["assert_geometry"]),
                        "assert_text": truthy(row["assert_text"]),
                        "expected": expected,
                        "result": "PASS",
                        "issues": [],
                    }
                    loc = page.locator(selector).first
                    if loc.count() == 0:
                        element["result"] = "FAIL"
                        element["issues"].append("element not found")
                        page_result["missing_elements"].append(element_id)
                    else:
                        box = loc.bounding_box()
                        if box is None:
                            element["result"] = "FAIL"
                            element["issues"].append("element has no layout box")
                            page_result["missing_elements"].append(element_id)
                        else:
                            actual = {
                                "x": round(float(box["x"]) - origin_x, 2),
                                "y": round(float(box["y"]) - origin_y, 2),
                                "width": round(float(box["width"]), 2),
                                "height": round(float(box["height"]), 2),
                            }
                            element["actual"] = actual
                            delta = {
                                key: round(abs(actual[key] - expected[key]), 2)
                                for key in ("x", "y", "width", "height")
                            }
                            element["delta"] = delta
                            max_delta = max(delta.values()) if element["assert_geometry"] else 0.0
                            element["max_delta_px"] = max_delta
                            page_result["max_delta_px"] = max(page_result["max_delta_px"], max_delta)
                            if element["assert_geometry"] and max_delta > tol:
                                element["result"] = "FAIL"
                                element["issues"].append(
                                    f"geometry delta {max_delta}px exceeds tolerance {tol}px"
                                )
                            if element["assert_text"]:
                                expected_text = norm_text(row.get("text_content", ""))
                                actual_text = norm_text(loc.evaluate("el => el.textContent"))
                                element["text_expected"] = expected_text
                                element["text_actual"] = actual_text
                                if expected_text and actual_text != expected_text:
                                    element["result"] = "FAIL"
                                    element["issues"].append(
                                        f"text mismatch: expected {expected_text!r}, "
                                        f"actual {actual_text!r}"
                                    )
                            font_expected = {}
                            if row.get("font_size") and row["font_size"].upper() != "N/A":
                                size = row["font_size"].strip()
                                font_expected["font_size"] = size if "px" in size else f"{size}px"
                            if row.get("font_weight") and row["font_weight"].upper() != "N/A":
                                font_expected["font_weight"] = row["font_weight"].strip()
                            if font_expected:
                                actual_font = loc.evaluate(
                                    "el => { const s = getComputedStyle(el); "
                                    "return {font_size: s.fontSize, font_weight: s.fontWeight}; }"
                                )
                                element["font_expected"] = font_expected
                                element["font_actual"] = actual_font
                                for key, value in font_expected.items():
                                    if str(actual_font.get(key, "")) != str(value):
                                        element["result"] = "FAIL"
                                        element["issues"].append(
                                            f"{key} mismatch: expected {value!r}, "
                                            f"actual {actual_font.get(key)!r}"
                                        )
                    if element["result"] != "PASS":
                        page_result["mismatches"].append(
                            {"element_id": element_id, "issues": element["issues"]}
                        )
                        page_result["result"] = "FAIL"
                    page_result["elements"].append(element)
                if page_result["result"] != "PASS":
                    result["result"] = "FAIL"
                result["pages"].append(page_result)
                context.close()
            browser.close()
    except Exception as exc:  # noqa: BLE001
        fail(f"BLOCKED: runtime layout measurement failed ({type(exc).__name__}: {exc})", 2)

    if mock_routes_path is not None:
        mock_passed, _mock_warnings, mock_summary = evaluate_mock_usage(
            mock_routes,
            matched_counts,
            page_ids,
            require_api_requests=args.require_api_requests,
        )
        result["mock_routes"] = {
            "file": _display_path(mock_routes_path),
            **mock_summary,
        }
        if not mock_passed:
            result["result"] = "FAIL"

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    stdout_payload = {
        "change_id": args.change,
        "viewport": result["viewport"],
        "result": result["result"],
        "pages": [
            {
                "page_id": p["page_id"],
                "result": p["result"],
                "elements": p["element_count"],
                "max_delta_px": p["max_delta_px"],
                "missing_elements": p["missing_elements"],
            }
            for p in result["pages"]
        ],
        "out": str(out_path),
    }
    if "mock_routes" in result:
        stdout_payload["mock_routes"] = result["mock_routes"]
    print(json.dumps(stdout_payload, ensure_ascii=False))
    sys.exit(0 if result["result"] == "PASS" else 1)


if __name__ == "__main__":
    main()
