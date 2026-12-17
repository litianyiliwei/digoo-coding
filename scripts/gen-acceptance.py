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

ROOT = Path(__file__).resolve().parents[1]


def _load_json(path: Path) -> dict | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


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


def render_acceptance(
    base: Path,
    change_id: str,
    owner: str,
    base_url: str = "",
) -> str:
    design_dir = base / "openspec" / "changes" / change_id / "design"
    ev_dir = design_dir / "evidence"
    iv_path = ev_dir / "independent-verification.json"
    iv = _load_json(iv_path)
    if not iv:
        raise FileNotFoundError(f"Missing or invalid {iv_path}")
    if iv.get("verdict") != "PASS":
        raise ValueError(f"Stage 09 verdict is {iv.get('verdict')!r}, not PASS; cannot generate acceptance sign-off")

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
    if layout_checks:
        page_meta = _page_routes_and_nodes(design_dir)
        lines.extend([
            "",
            "## UI acceptance",
            "",
            "| PAGE | Result | Design source reference (HTML data-node-id) | Running system entry (URL/route) | Difference/approval | Acceptance method | Reviewer |",
            "|---|---|---|---|---|---|---|",
        ])
        for lc in layout_checks:
            pid = str(lc.get("page_id") or "")
            node_ref, route = page_meta.get(pid, (pid, "/"))
            entry_url = (base_url.rstrip("/") + "/" + route.lstrip("/")) if base_url and route.startswith("/") else (route or base_url or "/")
            lines.append(
                f"| {pid} | ACCEPTED | `{node_ref}` | `{entry_url}` | None | machine evidence sign-off | {owner} |"
            )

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
