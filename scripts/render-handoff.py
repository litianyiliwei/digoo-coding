#!/usr/bin/env python3
"""Render a concise stage handoff report directly from evidence and review-packet JSON.

Eliminates manual re-typing of output lists, gate commands, exit codes, advisory
warnings, and baseline metadata so agents only author key decisions, risks, and
open questions for the human reviewer.

Usage:
  python scripts/render-handoff.py --step <step-id> [--change-id <id>]
                                   [--evidence <path>] [--out <path>] [--root <dir>]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
import gate_common as gm  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def _load_json(path: Path) -> dict | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def _resolve_stage(stages: list[dict], raw_step: str) -> tuple[dict, dict | None]:
    raw = raw_step.strip()
    for idx, st in enumerate(stages):
        if st["id"] == raw or st["id"].startswith(raw + "-"):
            nxt = stages[idx + 1] if idx + 1 < len(stages) else None
            return st, nxt
    raise ValueError(f"Unknown stage: {raw_step!r}")


def _extract_impact_fields(impact_path: Path) -> tuple[str, str]:
    if not impact_path.is_file():
        return "N/A", "N/A"
    text = impact_path.read_text(encoding="utf-8", errors="replace")
    m_cls = re.search(r"^- (?:本 Change 基线分类|This Change baseline classification)[:：]\s*(\S+)", text, re.M)
    m_con = re.search(r"^- (?:总体结论|Overall conclusion)[:：]\s*(\S+)", text, re.M)
    return (m_cls.group(1) if m_cls else "N/A"), (m_con.group(1) if m_con else "N/A")


def render_report(
    base: Path,
    step_id: str,
    change_id: str | None = None,
    evidence_override: str | None = None,
) -> str:
    stages_doc = _load_json(base / "process" / "WORKFLOW-STAGES.json")
    if not stages_doc or not isinstance(stages_doc.get("stages"), list):
        raise ValueError("Missing or invalid process/WORKFLOW-STAGES.json")
    stage, next_stage = _resolve_stage(stages_doc["stages"], step_id)
    sid = stage["id"]
    scope = stage.get("scope", "project")
    if scope == "change" and not change_id:
        raise ValueError(f"Change-scoped step {sid} requires --change-id")
    effective_cid = change_id if scope == "change" else None
    ev_scope = effective_cid if effective_cid else "project"

    ev_rel = evidence_override or f"workflow/evidence/{ev_scope}/{sid}.json"
    ev_path = (base / ev_rel).resolve() if not Path(ev_rel).is_absolute() else Path(ev_rel).resolve()
    evidence = _load_json(ev_path)
    if evidence is None:
        raise FileNotFoundError(f"Stage evidence not found or invalid: {ev_rel}")

    packet = _load_json(base / "workflow" / "evidence" / ev_scope / f"{sid}-review.json") or {}
    manifest = _load_json(base / "docs" / "architecture" / "baseline-manifest.json") or {}
    profile = gm.get_governance_profile(base)
    baseline_ver = str(manifest.get("overall_version") or manifest.get("version") or "N/A")
    baseline_status = str(manifest.get("status") or "N/A")

    outputs = evidence.get("outputs") or []
    active_outputs = [o for o in outputs if isinstance(o, dict) and o.get("status") != "n/a"]
    waived_outputs = [o for o in outputs if isinstance(o, dict) and o.get("status") == "n/a"]
    checks = packet.get("checks") or evidence.get("checks") or []
    warnings = packet.get("warnings") or []
    summary = str(packet.get("summary") or "").strip()

    lines: list[str] = [
        f"# Stage Handoff Report: {sid}",
        "",
        f"- Skill: `{stage.get('skill', '—')}` | Scope: `{effective_cid or 'project'}` | Profile: `{profile}`",
        f"- Baseline: `{baseline_ver}` ({baseline_status})",
    ]
    if effective_cid:
        cls_val, con_val = _extract_impact_fields(
            base / "openspec" / "changes" / effective_cid / "design" / "baseline-impact.md"
        )
        lines.append(f"- Baseline impact: `{cls_val}` / `{con_val}`")
    if summary:
        lines.append(f"- Review summary: {summary}")
    lines.append("")

    lines.append("## 1. Outputs Produced")
    if active_outputs:
        lines.append("| Path | Status |")
        lines.append("|---|---|")
        for o in active_outputs:
            lines.append(f"| `{o.get('path', '')}` | {o.get('status', '')} |")
    else:
        lines.append("- None")
    if waived_outputs:
        waived_names = ", ".join(f"`{Path(str(o.get('path', ''))).name or o.get('path', '')}`" for o in waived_outputs)
        lines.append(f"- Waived / N/A ({len(waived_outputs)}): {waived_names}")
    lines.append("")

    lines.append("## 2. Automated Checks & Exit Codes")
    if checks:
        lines.append("| Check | Status | Exit | Log / Evidence |")
        lines.append("|---|---|---:|---|")
        for c in checks:
            if not isinstance(c, dict):
                continue
            lines.append(
                f"| {c.get('name', '—')} | {c.get('status', '—')} | {c.get('exit_code', '—')} | `{c.get('log') or c.get('evidence') or '—'}` |"
            )
    else:
        lines.append("- None recorded")
    lines.append("")

    lines.append("## 3. Advisory Warnings (Non-Blocking)")
    if warnings:
        for w in warnings:
            lines.append(f"- {w}")
    else:
        lines.append("- None")
    lines.append("")

    next_id = next_stage["id"] if next_stage else "COMPLETE"
    lines.append("## 4. Next-Stage Handoff")
    lines.append(f"- Next stage: `{next_id}`")
    lines.append(f"- Evidence: `{ev_rel}`")
    lines.append("")

    lines.append("## Reviewer Focus (AI-authored summary)")
    lines.append("- Key decisions & trade-offs: <1–3 bullets>")
    lines.append("- Assumptions / risks / deviations: <none or concise bullets>")
    lines.append("- Questions requiring user approval/decision: <none or explicit questions>")
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--step", required=True, help="Stage ID (e.g. 07-detailed-design or 07)")
    parser.add_argument("--change-id", default=None, help="Change ID for change-scoped stages")
    parser.add_argument("--evidence", default=None, help="Optional explicit evidence JSON path")
    parser.add_argument("--out", default=None, help="Optional output markdown file path (prints to stdout when omitted)")
    parser.add_argument("--root", type=Path, default=None, help="Project root (defaults to repository root)")
    args = parser.parse_args(argv)

    base = args.root.resolve() if args.root is not None else ROOT
    try:
        rendered = render_report(base, args.step, args.change_id, args.evidence)
    except (FileNotFoundError, ValueError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    if args.out:
        out_path = Path(args.out)
        out_path = (base / out_path).resolve() if not out_path.is_absolute() else out_path.resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(rendered, encoding="utf-8")
        print(f"Wrote {out_path.relative_to(base).as_posix() if out_path.is_relative_to(base) else out_path}")
    else:
        print(rendered, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
