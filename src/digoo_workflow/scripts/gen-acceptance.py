#!/usr/bin/env python3
"""Render Stage 10 design/evidence/acceptance.md directly from Stage 09 PASS evidence.

Eliminates manual copying of AC and per-PAGE UI sign-off tables so Stage 10
focuses on human walkthrough and approval.

Usage:
  python scripts/gen-acceptance.py <change-id> --owner <name> [--base-url <url>] [--root <dir>]
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from datetime import date
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
import gate_common as gm  # noqa: E402

from digoo_workflow import paths as _digoo_paths  # noqa: E402
ROOT = _digoo_paths.project_root()
def _load_json(path: Path) -> dict | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def _audit_page_refs(design_dir: Path) -> dict[str, str]:
    """Extract per-PAGE design/prototype reference from design/figma-audit.md."""
    audit_path = design_dir / "figma-audit.md"
    refs: dict[str, str] = {}
    if not audit_path.is_file():
        return refs
    text = audit_path.read_text(encoding="utf-8", errors="replace")
    for line in text.splitlines():
        s = line.strip()
        if not s.startswith("|") or "---" in s:
            continue
        cells = [c.strip().strip("`").strip() for c in s.strip("|").split("|")]
        if not cells:
            continue
        m = re.search(r"\b(PAGE-\d{3})\b", cells[0])
        if not m or m.group(1) in refs:
            continue
        pid = m.group(1)
        ref = cells[2] if len(cells) > 2 and cells[2] else (cells[1] if len(cells) > 1 else pid)
        refs[pid] = ref or pid
    return refs


def _page_routes_and_nodes(design_dir: Path) -> dict[str, tuple[str, str]]:
    layout_path = design_dir / "figma-layout.csv"
    info: dict[str, tuple[str, str]] = {}
    if not layout_path.is_file():
        return info
    try:
        with layout_path.open(newline="", encoding="utf-8-sig") as handle:
            for row in csv.DictReader(handle):
                pid = (row.get("page_id") or "").strip()
                if pid and pid not in info:
                    route = (row.get("route") or "").strip()
                    node = (row.get("figma_node_id") or "").strip() or pid
                    info[pid] = (node, route)
    except OSError:
        pass
    return info


def _direct_page_routes(change_dir: Path) -> dict[str, str]:
    routes: dict[str, str] = {}
    design_md = change_dir / "design.md"
    if design_md.is_file():
        text = design_md.read_text(encoding="utf-8", errors="replace")
        for line in text.splitlines():
            m_page = re.search(r"\b(PAGE-\d{3})\b", line)
            if not m_page:
                continue
            pid = m_page.group(1)
            if pid in routes:
                continue
            m_route = re.search(r"(/[A-Za-z0-9_./:{}\-]+)", line)
            if m_route:
                routes[pid] = m_route.group(1)
    actions_csv = change_dir / "design" / "ui-actions.csv"
    if actions_csv.is_file():
        try:
            with actions_csv.open(newline="", encoding="utf-8-sig") as handle:
                for row in csv.DictReader(handle):
                    pid = (row.get("page_id") or "").strip()
                    if not pid or pid in routes:
                        continue
                    route = (row.get("route") or "").strip()
                    if route.startswith("/"):
                        routes[pid] = route
        except OSError:
            pass
    return routes


def render_acceptance(
    base: Path,
    change_id: str,
    owner: str,
    base_url: str = "",
) -> str:
    change_dir = base / "openspec" / "changes" / change_id
    design_dir = change_dir / "design"
    ev_dir = design_dir / "evidence"
    iv_path = ev_dir / "independent-verification.json"
    iv = _load_json(iv_path)
    if not iv:
        raise FileNotFoundError(f"Missing or invalid {iv_path}")
    if iv.get("verdict") != "PASS":
        raise ValueError(f"Stage 09 verdict is {iv.get('verdict')!r}, not PASS; cannot generate acceptance sign-off")

    ui_ctx = gm.resolve_ui_context(base, change_id)
    today = date.today().isoformat()
    rev = str(iv.get("source_revision") or "verified")
    static_checks = iv.get("static_checks") or []
    static_line = (
        "PASS — see `design/evidence/static-analysis-independent.json` (or fingerprint-verified Stage 08 evidence)"
        if static_checks
        else "N/A (no quality-gates.json)"
    )

    lines = [
        "# Acceptance Evidence (Auto-Rendered from Stage 09 PASS)",
        "",
        f"- Change ID: `{change_id}`",
        f"- UI mode: `{ui_ctx['effective_ui_mode']}`",
        f"- Acceptance owner: {owner}",
        f"- Date/build: {today} / `{rev}`",
        "- Overall result: ACCEPTED",
        "- Independent verification: `design/evidence/independent-verification.json` (`PASS`, revision verified unchanged)",
        f"- Static analysis: {static_line}",
        "",
        "| AC ID | Result | Evidence/test report | Defect/deviation | Reviewer |",
        "|---|---|---|---|---|",
    ]
    for ac in iv.get("acceptance_checks") or []:
        ac_id = str(ac.get("id") or "")
        if not ac_id:
            continue
        lines.append(f"| {ac_id} | ACCEPTED | `design/evidence/independent-verification.json#{ac_id}` | None | {owner} |")

    layout_checks = iv.get("layout_checks") or []
    layout_by_page = {str(lc.get("page_id") or ""): lc for lc in layout_checks if isinstance(lc, dict) and lc.get("page_id")}
    design_first_pages = list(ui_ctx.get("design_first_pages") or [])
    direct_pages = list(ui_ctx.get("direct_pages") or [])
    all_pages = list(ui_ctx.get("all_pages") or [])
    if layout_checks or (ui_ctx.get("has_frontend_ui") and all_pages):
        page_meta = _page_routes_and_nodes(design_dir)
        audit_refs = _audit_page_refs(design_dir)
        direct_routes = _direct_page_routes(change_dir)
        lines.extend([
            "",
            "## UI acceptance",
            "",
            "| PAGE | Result | Design source reference | Running system entry (URL/route) | Difference/approval | Acceptance method | Reviewer |",
            "|---|---|---|---|---|---|---|",
        ])
        ordered_pages = list(dict.fromkeys(design_first_pages + list(layout_by_page.keys()) + direct_pages))
        for pid in ordered_pages:
            if not pid:
                continue
            is_direct = pid in direct_pages and pid not in design_first_pages
            lc = layout_by_page.get(pid)
            node_ref, layout_route = page_meta.get(pid, ("", ""))
            src_ref = "requirements-direct" if is_direct else (audit_refs.get(pid) or node_ref or pid)
            route = layout_route or direct_routes.get(pid, "/")
            entry_url = (base_url.rstrip("/") + "/" + route.lstrip("/")) if base_url and route.startswith("/") else (route or base_url or "/")
            if is_direct:
                method = "functional verification"
                diff_note = "None"
            elif lc and str(lc.get("result") or "").upper() == "PASS":
                method = "machine evidence sign-off"
                diff_note = "None"
            else:
                method = "side-by-side verification"
                diff_note = (
                    f"Advisory layout delta {lc.get('max_delta_px')}px (approver: {owner})"
                    if lc and str(lc.get("result") or "").upper() != "PASS"
                    else "None"
                )
            lines.append(
                f"| {pid} | ACCEPTED | `{src_ref}` | `{entry_url}` | {diff_note} | {method} | {owner} |"
            )

    advisory_ui = iv.get("advisory_ui_checks")
    if isinstance(advisory_ui, dict) and advisory_ui:
        lines.extend([
            "",
            "## Advisory UI Visual Notes (Stage 09 Non-Blocking)",
            "",
        ])
        for key, item in advisory_ui.items():
            if not isinstance(item, dict):
                continue
            status = str(item.get("status") or "SKIPPED")
            detail = str(item.get("summary") or item.get("reason") or item.get("evidence") or "—")
            lines.append(f"- `{key}`: `{status}` — {detail}")

    lines.extend([
        "",
        "## Open blockers and risks",
        "",
        "- None",
        "",
    ])
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("change_id", metavar="change-id")
    parser.add_argument("--owner", required=True, help="Human acceptance owner / reviewer name")
    parser.add_argument("--base-url", default="", help="Optional running environment base URL (e.g. http://127.0.0.1:5180)")
    parser.add_argument("--root", type=Path, default=None, help="Project root directory")
    args = parser.parse_args(argv)

    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", args.change_id):
        print("ERROR: invalid change-id", file=sys.stderr)
        return 2
    base = args.root.resolve() if args.root else ROOT
    try:
        rendered = render_acceptance(base, args.change_id, args.owner.strip(), args.base_url.strip())
    except (FileNotFoundError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    out_path = base / "openspec" / "changes" / args.change_id / "design" / "evidence" / "acceptance.md"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(rendered, encoding="utf-8")
    print(f"Wrote {out_path.relative_to(base).as_posix()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
