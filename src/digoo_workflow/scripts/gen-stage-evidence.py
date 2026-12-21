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

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
import gate_common as gm  # noqa: E402

from digoo_workflow import paths as _digoo_paths  # noqa: E402
ROOT = _digoo_paths.project_root()
STAGES_REL = "process/WORKFLOW-STAGES.json"
CONTRACTS_REL = "process/STEP-ARTIFACT-CONTRACTS.json"
PATH_TOKEN_RE = re.compile(r"(?:docs|templates|openspec|workflow|prompts|scripts|design)/[A-Za-z0-9_\-./<>*]+")
FILE_TOKEN_RE = re.compile(r"^[A-Za-z0-9_.\-]+\.[A-Za-z0-9]{2,5}$")


def _load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _resolve_step(stages: list[dict], raw_step: str) -> dict:
    raw = raw_step.strip()
    for st in stages:
        if st["id"] == raw or st["id"].startswith(raw + "-"):
            return st
    raise ValueError(f"Unknown step: {raw_step!r}")


def _extract_declared_outputs(contract: dict, step_num: str, change_id: str | None, *, field: str = "outputs") -> list[str]:
    outputs: list[str] = []
    for row in contract.get("steps", []):
        if str(row.get("step", "")).zfill(2) != step_num:
            continue
        for item in row.get(field, []):
            text = item.get("path", "") if isinstance(item, dict) else str(item)
            matches = PATH_TOKEN_RE.findall(text)
            if matches:
                for match in matches:
                    p = match.strip(".,;:")
                    if "<change-id>" in p:
                        if not change_id:
                            continue
                        p = p.replace("<change-id>", change_id)
                    if p not in outputs:
                        outputs.append(p)
            else:
                first = re.split(r"[\s(（]+", text.strip())[0] if text.strip() else ""
                if FILE_TOKEN_RE.match(first) and first not in outputs:
                    outputs.append(first)
    return outputs


VISUAL_UI_MARKERS = (
    "figma-audit.md",
    "figma-layout.csv",
    "figma-code/",
    "figma-assets/",
    "ui-html/",
    "figma-layout-check.json",
    "06-figma-ui-review.md",
)
FRONTEND_UI_MARKERS = (
    "ui-actions.csv",
    "ui-wiring-check.json",
    "frontend-conventions.md",
)


def build_skeleton(
    root: Path,
    step_id: str,
    change_id: str | None = None,
    *,
    with_methods: bool = False,
) -> tuple[dict, str]:
    stages_path = root / STAGES_REL
    if not stages_path.is_file():
        stages_path = _digoo_paths.toolkit_asset(STAGES_REL)
    contracts_path = root / CONTRACTS_REL
    if not contracts_path.is_file():
        contracts_path = _digoo_paths.toolkit_asset(CONTRACTS_REL)
    stages_doc = _load_json(stages_path)
    contract = _load_json(contracts_path)
    stage = _resolve_step(stages_doc["stages"], step_id)
    sid = stage["id"]
    step_num = sid.split("-", 1)[0].zfill(2)
    scope = stage.get("scope", "project")
    if scope == "change" and not change_id:
        raise ValueError(f"Change-scoped step {sid} requires --change-id")
    effective_cid = change_id if scope == "change" else None
    ev_scope = effective_cid if scope == "change" else "project"
    default_out_rel = f"workflow/evidence/{ev_scope}/{sid}.json"

    ui_ctx = gm.resolve_ui_context(root, effective_cid)
    try:
        layout_strategy = gm.strategy(root=root)
    except RuntimeError:
        layout_strategy = "none"

    declared = _extract_declared_outputs(contract, step_num, effective_cid, field="outputs")
    optional_declared = _extract_declared_outputs(contract, step_num, effective_cid, field="optional_outputs")
    outputs_list = []
    added_paths: set[str] = set()
    added_consolidated: set[str] = set()
    for rel in declared:
        target = root / rel
        if rel.endswith("/"):
            exists = target.is_dir() and any(f.is_file() for f in target.rglob("*"))
        else:
            exists = target.is_file()
        if exists:
            added_paths.add(rel)
            outputs_list.append({
                "path": rel,
                "status": "created",
                "required": True,
            })
        elif gm.consolidated_replacement(rel, root):
            rep = gm.consolidated_replacement(rel, root)
            assert rep is not None
            if rep not in added_consolidated and rep not in added_paths:
                added_consolidated.add(rep)
                added_paths.add(rep)
                outputs_list.append({
                    "path": rep,
                    "status": "created",
                    "required": True,
                })
            outputs_list.append({
                "path": rel,
                "status": "n/a",
                "required": False,
                "waiver_reason": f"consolidated into {rep} under unified governance",
            })
        elif gm.split_replacement_satisfied(rel, root):
            splits = gm.split_replacement_satisfied(rel, root)
            for sp in splits:
                if sp not in added_paths:
                    added_paths.add(sp)
                    outputs_list.append({
                        "path": sp,
                        "status": "created",
                        "required": True,
                    })
            outputs_list.append({
                "path": rel,
                "status": "n/a",
                "required": False,
                "waiver_reason": f"satisfied by split baseline files ({', '.join(splits)})",
            })
        elif gm.is_optional_artifact_path(rel):
            outputs_list.append({
                "path": rel,
                "status": "n/a",
                "required": False,
                "waiver_reason": "optional under unified governance",
            })
        elif not ui_ctx["has_visual_design"] and any(m in rel for m in VISUAL_UI_MARKERS):
            outputs_list.append({
                "path": rel,
                "status": "n/a",
                "required": False,
                "waiver_reason": f"not applicable under ui_mode={ui_ctx['effective_ui_mode']}",
            })
        elif not ui_ctx["has_frontend_ui"] and any(m in rel for m in FRONTEND_UI_MARKERS):
            outputs_list.append({
                "path": rel,
                "status": "n/a",
                "required": False,
                "waiver_reason": f"not applicable under ui_mode={ui_ctx['effective_ui_mode']}",
            })
        elif layout_strategy in ("footprint", "none") and (
            rel.endswith("capabilities.csv") or rel.endswith("modules.csv")
        ):
            outputs_list.append({
                "path": rel,
                "status": "n/a",
                "required": False,
                "waiver_reason": f"registry gate skipped under strategy={layout_strategy}",
            })
        else:
            outputs_list.append({
                "path": rel,
                "status": "pending",
                "required": True,
            })
    # Include opt-in / legacy split outputs ONLY when actually created on disk (avoid N/A spam).
    for rel in optional_declared:
        if rel in added_paths:
            continue
        target = root / rel
        if rel.endswith("/"):
            exists = target.is_dir() and any(f.is_file() for f in target.rglob("*"))
        else:
            exists = target.is_file()
        if exists:
            added_paths.add(rel)
            outputs_list.append({
                "path": rel,
                "status": "created",
                "required": False,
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

    # Method-evidence blocks are opt-in under unified governance; pass --with-methods to pre-fill stubs.
    policy = (contract.get("method_policy") or {}).get(sid) or {}
    methods_list = []
    if with_methods:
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
    parser.add_argument("--with-methods", action="store_true", help="Pre-fill optional method_policy stubs")
    args = parser.parse_args(argv)

    base = args.root.resolve() if args.root is not None else ROOT
    try:
        doc, default_rel = build_skeleton(base, args.step, args.change_id, with_methods=args.with_methods)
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
