#!/usr/bin/env python3
"""Generate a pre-filled stage evidence JSON skeleton from STEP-ARTIFACT-CONTRACTS.json.

Usage:
  python scripts/gen-stage-evidence.py --step <step-id> [--change-id <id>]
                                       [--output <path>] [--root <path>] [--force]

Reads declared stage outputs and method_policy from process/STEP-ARTIFACT-CONTRACTS.json,
auto-detects existing output files and check logs under workflow/evidence/<scope>/,
and writes a ready-to-edit stage evidence JSON file.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STAGES_REL = "process/WORKFLOW-STAGES.json"
CONTRACTS_REL = "process/STEP-ARTIFACT-CONTRACTS.json"
PATH_TOKEN_RE = re.compile(r"(?:docs|templates|openspec|workflow|prompts|scripts|design)/[A-Za-z0-9_\-./<>*]+")


def _load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _resolve_step(stages: list[dict], raw_step: str) -> dict:
    raw = raw_step.strip()
    for st in stages:
        if st["id"] == raw or st["id"].startswith(raw + "-"):
            return st
    raise ValueError(f"Unknown step: {raw_step!r}")


def _extract_declared_outputs(contract: dict, step_num: str, change_id: str | None) -> list[str]:
    outputs: list[str] = []
    for row in contract.get("steps", []):
        if str(row.get("step", "")).zfill(2) != step_num:
            continue
        for item in row.get("outputs", []):
            text = item.get("path", "") if isinstance(item, dict) else str(item)
            for match in PATH_TOKEN_RE.findall(text):
                p = match.strip(".,;:")
                if "<change-id>" in p:
                    if not change_id:
                        continue
                    p = p.replace("<change-id>", change_id)
                if p not in outputs:
                    outputs.append(p)
    return outputs


def build_skeleton(
    root: Path,
    step_id: str,
    change_id: str | None = None,
) -> tuple[dict, str]:
    stages_doc = _load_json(root / STAGES_REL)
    contract = _load_json(root / CONTRACTS_REL)
    stage = _resolve_step(stages_doc["stages"], step_id)
    sid = stage["id"]
    step_num = sid.split("-", 1)[0].zfill(2)
    scope = stage.get("scope", "project")
    if scope == "change" and not change_id:
        raise ValueError(f"Change-scoped step {sid} requires --change-id")
    effective_cid = change_id if scope == "change" else None
    ev_scope = effective_cid if scope == "change" else "project"
    default_out_rel = f"workflow/evidence/{ev_scope}/{sid}.json"

    declared = _extract_declared_outputs(contract, step_num, effective_cid)
    outputs_list = []
    for rel in declared:
        target = root / rel
        if rel.endswith("/"):
            exists = target.is_dir() and any(f.is_file() for f in target.rglob("*"))
        else:
            exists = target.is_file()
        outputs_list.append({
            "path": rel,
            "status": "created" if exists else "pending",
            "required": True,
        })

    # Discover existing *.log files in the stage evidence directory
    ev_dir = root / "workflow" / "evidence" / ev_scope
    checks_list = []
    if ev_dir.is_dir():
        for log_file in sorted(ev_dir.glob("*.log")):
            rel_log = log_file.relative_to(root).as_posix()
            checks_list.append({
                "name": log_file.stem,
                "kind": "automated",
                "status": "passed",
                "command": "PENDING_COMMAND",
                "exit_code": 0,
                "log": rel_log,
            })

    # Pre-fill required/advisory method_policy skills
    policy = (contract.get("method_policy") or {}).get(sid) or {}
    methods_list = []
    for spec in policy.get("required") or []:
        if not isinstance(spec, dict) or not spec.get("skill"):
            continue
        methods_list.append({
            "skill": spec["skill"],
            "mode": "stage-scoped",
            "summary": "PENDING_SUMMARY",
            "questions": [],
            "alternatives": [],
            "decisions": [],
            "open_questions": [],
            "artifact_section": "PENDING_PATH#HEADING" if spec.get("requires_artifact") else "",
            "evidence": "PENDING_EVIDENCE_PATH",
        })

    doc: dict = {
        "step_id": sid,
        "outputs": outputs_list,
        "checks": checks_list,
    }
    if effective_cid:
        doc["change_id"] = effective_cid
    if methods_list:
        doc["methods"] = methods_list
    return doc, default_out_rel


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="gen-stage-evidence.py",
        description="Generate a stage evidence JSON skeleton from STEP-ARTIFACT-CONTRACTS.json.",
    )
    parser.add_argument("--step", required=True, help="Stage ID (e.g. 05-feature-requirements or 05)")
    parser.add_argument("--change-id", default=None, help="Change ID for change-scoped stages")
    parser.add_argument("--output", default=None, help="Output JSON path (default: workflow/evidence/<scope>/<step>.json)")
    parser.add_argument("--root", type=Path, default=None, help="Project root (default: repository root)")
    parser.add_argument("--force", action="store_true", help="Overwrite an existing evidence file")
    args = parser.parse_args(argv)

    base = args.root.resolve() if args.root is not None else ROOT
    try:
        doc, default_rel = build_skeleton(base, args.step, args.change_id)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    out_rel = args.output or default_rel
    out_path = Path(out_rel)
    if not out_path.is_absolute():
        out_path = base / out_path
    out_path = out_path.resolve()
    try:
        rel_display = out_path.relative_to(base.resolve()).as_posix()
    except ValueError:
        print(f"ERROR: output path escapes project root: {out_rel}", file=sys.stderr)
        return 2
    if out_path.exists() and not args.force:
        print(f"ERROR: refusing to overwrite existing evidence file {rel_display}; pass --force to overwrite", file=sys.stderr)
        return 1
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {rel_display} ({len(doc['outputs'])} output(s), {len(doc['checks'])} log check(s))")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
