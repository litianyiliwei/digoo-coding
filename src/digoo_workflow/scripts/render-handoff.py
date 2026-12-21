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


def _resolve_stage(stages: list[dict], raw_step: str) -> tuple[dict, dict | None]:
    raw = raw_step.strip()
    for idx, st in enumerate(stages):
        if st["id"] == raw or st["id"].startswith(raw + "-"):
            nxt = stages[idx + 1] if idx + 1 < len(stages) else None
            return st, nxt
    raise ValueError(f"Unknown stage: {raw_step!r}")


def _section_any(text: str, *titles: str) -> str:
    for title in titles:
        start = text.find(title)
        if start >= 0:
            end = text.find("\n## ", start + len(title))
            return text[start:end if end >= 0 else len(text)]
    return ""


def _parse_md_table(section_text: str) -> tuple[list[str], list[list[str]]]:
    header: list[str] = []
    rows: list[list[str]] = []
    for line in section_text.splitlines():
        s = line.strip()
        if not s.startswith("|"):
            continue
        if re.match(r"^\|[\s:|-]+\|$", s):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if not header:
            header = cells
        else:
            rows.append(cells)
    return header, rows


def _extract_stage06_consistency_summary(base: Path, change_id: str) -> list[str]:
    """Extract Requirements-UI consistency review summary for Stage 06 user review."""
    design_dir = base / "openspec" / "changes" / change_id / "design"
    audit_path = design_dir / "figma-audit.md"
    if not audit_path.is_file():
        return []
    audit_text = audit_path.read_text(encoding="utf-8", errors="replace")
    if re.search(r"^- (?:设计来源状态|Design source status)[:：]\s*(?:N/A|DIRECT_FROM_REQUIREMENTS)\s*$", audit_text, re.M | re.I):
        return []

    source_sec = _section_any(audit_text, "## 设计来源与选择", "## Design Source and Selection")
    m_src = re.search(r"^- (?:设计来源|Design source(?: selection)?)[:：]\s*(.+)$", source_sec, re.M | re.I)
    design_source = m_src.group(1).strip() if m_src else "—"
    pages = gm.extract_audit_pages(audit_path)

    # Locate review report (explicit Review evidence path, default ui-review.md, or inline)
    review_path: Path | None = None
    ui_sec = _section_any(audit_text, "## UI 评审", "## UI Review")
    m_ev = re.search(r"^- (?:评审证据|Review evidence)[:：]\s*(.+)$", ui_sec, re.M | re.I)
    if m_ev:
        raw = m_ev.group(1).strip().split("(", 1)[0].strip().strip("`").strip()
        if raw.lower() in {"inline", "self"} or raw.endswith("figma-audit.md"):
            review_path = audit_path
        else:
            for cand in (design_dir / raw, base / raw, design_dir / raw.removeprefix("design/")):
                if cand.is_file():
                    review_path = cand
                    break
    if review_path is None:
        for cand in (
            design_dir / "evidence" / "ui-review.md",
            base / "workflow" / "evidence" / change_id / "06-figma-ui-review.md",
            base / "workflow" / "evidence" / "06-figma-ui-review.md",
            audit_path,
        ):
            if cand.is_file():
                txt = cand.read_text(encoding="utf-8", errors="replace")
                if "## Requirements-UI Consistency Check" in txt or "## 需求与 UI 一致性检查" in txt:
                    review_path = cand
                    break

    review_text = review_path.read_text(encoding="utf-8", errors="replace") if review_path else ""
    m_overall = re.search(r"^- (?:总体一致性结论|Overall consistency)[:：]\s*`?([A-Za-z_]+)`?\s*$", review_text, re.M | re.I)
    overall = m_overall.group(1).strip().upper() if m_overall else "NOT_RECORDED"

    cons_sec = _section_any(review_text, "## 需求与 UI 一致性检查", "## Requirements-UI Consistency Check")
    _, cons_rows = _parse_md_table(cons_sec)
    disc_sec = _section_any(review_text, "## 差异与评审决策", "## Discrepancies & Decisions")
    _, disc_rows = _parse_md_table(disc_sec)
    if not disc_rows:
        diff_sec = _section_any(audit_text, "## 差异与待确认", "## Differences and Pending Confirmation")
        _, disc_rows = _parse_md_table(diff_sec)

    review_rel = (
        review_path.relative_to(base).as_posix()
        if review_path and review_path.is_relative_to(base)
        else (review_path.name if review_path else "N/A")
    )
    out = [
        "## Requirements-UI Consistency Review (For User Sign-Off)",
        f"- Design source: {design_source} | Pages: {', '.join(pages) if pages else 'None'}",
        f"- Overall consistency: `{overall}` | Review report: `{review_rel}`",
    ]
    if cons_rows:
        out.append("| Dimension | Status | Findings / Discrepancy |")
        out.append("|---|---|---|")
        for r in cons_rows:
            dim = r[0] if len(r) > 0 else "—"
            status = r[3] if len(r) > 3 else (r[1] if len(r) > 1 else "—")
            finding = r[4] if len(r) > 4 else (r[-1] if len(r) > 2 else "—")
            out.append(f"| {dim} | {status} | {finding} |")
    real_diffs = [
        r for r in disc_rows
        if any(c.strip().strip("`").lower() not in {"", "-", "—", "none", "n/a", "无"} for c in r)
    ]
    if real_diffs:
        out.append("")
        out.append("### Discrepancies Requiring User Confirmation")
        out.append("| Diff ID | Dimension | Requirement vs UI | Impact | Decision / Disposition |")
        out.append("|---|---|---|---|---|")
        for r in real_diffs:
            padded = (r + ["—"] * 5)[:5]
            out.append(f"| {padded[0]} | {padded[1]} | {padded[2]} | {padded[3]} | {padded[4]} |")
    else:
        out.append("- Discrepancies: None")
    out.append("")
    return out


def _extract_stage09_advisory_ui(base: Path, change_id: str) -> list[str]:
    """Summarize non-blocking advisory UI visual checks from Stage 09 verification JSON."""
    iv_path = base / "openspec" / "changes" / change_id / "design" / "evidence" / "independent-verification.json"
    iv = _load_json(iv_path)
    if not iv:
        return []
    notes: list[str] = []
    adv = iv.get("advisory_ui_checks")
    if isinstance(adv, dict):
        for key in ("figma_layout", "design_tokens"):
            item = adv.get(key)
            if isinstance(item, dict):
                status = str(item.get("status") or item.get("result") or "SKIPPED")
                detail = str(item.get("summary") or item.get("reason") or item.get("evidence") or "").strip()
                notes.append(f"[Advisory UI / {key}] {status}" + (f" — {detail}" if detail else ""))
    elif isinstance(adv, list):
        for item in adv:
            if isinstance(item, dict):
                name = str(item.get("name") or item.get("check") or "ui-visual")
                status = str(item.get("status") or item.get("result") or "SKIPPED")
                detail = str(item.get("summary") or item.get("reason") or item.get("evidence") or "").strip()
                notes.append(f"[Advisory UI / {name}] {status}" + (f" — {detail}" if detail else ""))
    return notes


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
    stages_path = base / "process" / "WORKFLOW-STAGES.json"
    if not stages_path.is_file():
        stages_path = _digoo_paths.toolkit_asset("process/WORKFLOW-STAGES.json")
    stages_doc = _load_json(stages_path)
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
    ui_mode = gm.resolve_ui_context(base, effective_cid)["effective_ui_mode"]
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
        f"- Skill: `{stage.get('skill', '—')}` | Scope: `{effective_cid or 'project'}` | Governance: `{profile}` | UI mode: `{ui_mode}`",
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
    all_warnings = list(warnings)
    if sid == "09-independent-verification" and effective_cid:
        all_warnings.extend(_extract_stage09_advisory_ui(base, effective_cid))
    if all_warnings:
        for w in all_warnings:
            lines.append(f"- {w}")
    else:
        lines.append("- None")
    lines.append("")

    if sid == "06-figma-design-review" and effective_cid:
        lines.extend(_extract_stage06_consistency_summary(base, effective_cid))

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
