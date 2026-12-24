"""Pure-stdlib non-destructive migrator from Digoo v3 (Schema 2.0/3.0) to v4 (Schema 4.0)."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from digoo import __version__
from digoo.engine.ui_policy import normalize_ui_mode
from digoo.storage import ir_store, paths, state_store

STAGE_ID_MAP: dict[str, str] = {
    "01-project-bootstrap": "01-bootstrap",
    "02-requirements-analysis": "02-requirements",
    "03-project-architecture-baseline": "03-architecture",
    "04-proposal-planning": "04-roadmap",
    "05-feature-requirements": "05-feature-spec",
    "06-figma-design-review": "06-ui-review",
    "07-detailed-design": "07-detailed-design",
    "08-implementation-orchestrator": "08-implementation",
    "09-independent-verification": "09-independent-verify",
    "10-acceptance-audit": "10-acceptance",
    "PROJECT_COMPLETE": "PROJECT_COMPLETE",
    "CHANGE_COMPLETE": "CHANGE_COMPLETE",
    "ALL_STEPS_COMPLETE": "PROJECT_COMPLETE",
}


def _map_stage(raw: str) -> str:
    text = str(raw or "").strip()
    return STAGE_ID_MAP.get(text, text)


def _load_v3_state(root: Path) -> tuple[str, dict[str, Any], dict[str, dict[str, Any]]]:
    """Read legacy v3 single-file (`workflow-state.json`) or split (`workflow/state/*`)."""
    legacy_single = root / "workflow-state.json"
    legacy_split = root / "workflow" / "state" / "project.json"

    if legacy_single.is_file() and legacy_split.is_file():
        raise RuntimeError("Both workflow-state.json and workflow/state/project.json exist; resolve conflict first.")

    if legacy_single.is_file():
        raw = json.loads(legacy_single.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise RuntimeError("workflow-state.json must be a JSON object.")
        changes = raw.get("changes") if isinstance(raw.get("changes"), dict) else {}
        return "v3-legacy-single", raw, changes

    if legacy_split.is_file():
        raw = json.loads(legacy_split.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise RuntimeError("workflow/state/project.json must be a JSON object.")
        changes: dict[str, dict[str, Any]] = {}
        cdir = root / "workflow" / "state" / "changes"
        if cdir.is_dir():
            for p in sorted(cdir.glob("*.json")):
                doc = json.loads(p.read_text(encoding="utf-8"))
                if isinstance(doc, dict):
                    changes[p.stem] = doc
        return "v3-split", raw, changes

    raise RuntimeError("No Digoo v3 state found (expected workflow-state.json or workflow/state/project.json).")


def _convert_lane(raw_lane: dict[str, Any], *, default_step: str) -> dict[str, Any]:
    pending = []
    for item in raw_lane.get("pending_approvals") or []:
        if isinstance(item, dict):
            copy = dict(item)
            if "step_id" in copy:
                copy["step_id"] = _map_stage(str(copy["step_id"]))
            pending.append(copy)
        elif isinstance(item, str) and item.strip():
            pending.append({"step_id": _map_stage(item)})

    return {
        "current_step": _map_stage(str(raw_lane.get("current_step") or default_step)),
        "completed_steps": [_map_stage(str(s)) for s in (raw_lane.get("completed_steps") or [])],
        "skipped_steps": [_map_stage(str(s)) for s in (raw_lane.get("skipped_steps") or [])],
        "pending_approvals": pending,
        "blocked_items": list(raw_lane.get("blocked_items") or []),
    }


def _convert_code_layout_to_governance(root: Path, *, dry_run: bool) -> bool:
    """Seed `.digoo/ir/governance.json` from legacy `docs/architecture/code-layout.json` if absent."""
    cl_path = root / "docs" / "architecture" / "code-layout.json"
    gov_path = ir_store.governance_ir_path(root)
    if not cl_path.is_file() or gov_path.is_file():
        return False
    raw = json.loads(cl_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        return False
    strategy = str(raw.get("strategy") or "footprint")
    if strategy not in ir_store.LAYOUT_STRATEGIES:
        strategy = "footprint"
    gov_doc: dict[str, Any] = {
        "code_layout": {
            "strategy": strategy,
            "roots": raw.get("roots") if isinstance(raw.get("roots"), dict) else {},
        },
        "constraints": [],
        "decisions": [],
        "open_questions": [],
        "assumptions": [],
        "lessons": [],
    }
    if not dry_run:
        state_store.atomic_write_json(gov_path, gov_doc)
    return True


def migrate_from_v3(root: Path, *, dry_run: bool = False) -> dict[str, Any]:
    """Safely convert a Digoo v3 project into v4 Schema 4.0 split-state (non-destructive backup)."""
    base = Path(root).expanduser().resolve()
    if state_store.has_state(base):
        raise RuntimeError("Target already has .digoo/state/project.json; aborting to avoid overwriting v4 state.")

    source_kind, proj_raw, changes_raw = _load_v3_state(base)
    raw_proj_lane = proj_raw.get("project") if isinstance(proj_raw.get("project"), dict) else proj_raw

    ui_mode_norm = normalize_ui_mode(str(proj_raw.get("ui_mode") or "")) or "UNCONFIRMED"
    raw_baseline = proj_raw.get("baseline") if isinstance(proj_raw.get("baseline"), dict) else {}
    v4_project: dict[str, Any] = {
        "schema_version": state_store.SCHEMA_VERSION,
        "toolkit_version": paths.default_version_spec(__version__),
        "project_name": str(proj_raw.get("project_name") or "PENDING"),
        "track": "full",
        "approval_policy": str(proj_raw.get("approval_policy") or "standard"),
        "ui_mode": ui_mode_norm,
        "ui_platform_modes": dict(proj_raw.get("ui_platform_modes") or {}),
        "baseline": {
            "status": str(raw_baseline.get("status") or "DRAFT").upper(),
            "frozen_at": str(raw_baseline.get("frozen_at") or ""),
            "manifest_sha256": str(raw_baseline.get("manifest_sha256") or ""),
        },
        "lane": _convert_lane(raw_proj_lane, default_step="01-bootstrap"),
        "approvals_history": list(proj_raw.get("approvals_history") or []),
        "transition_history": list(proj_raw.get("transition_history") or []),
        "reopen_history": list(proj_raw.get("reopen_history") or []),
    }

    migrated_changes: dict[str, dict[str, Any]] = {}
    for cid, craw in sorted(changes_raw.items()):
        if not isinstance(craw, dict):
            continue
        safe_cid = paths.validate_change_id(cid)
        clane_raw = craw.get("lane") if isinstance(craw.get("lane"), dict) else craw
        migrated_changes[safe_cid] = {
            "schema_version": state_store.SCHEMA_VERSION,
            "change_id": safe_cid,
            "status": str(craw.get("status") or "ACTIVE").upper(),
            "track": "full",
            "ui_mode_override": normalize_ui_mode(str(craw.get("ui_mode_override") or "")),
            "started_at": str(craw.get("started_at") or state_store.now_iso()),
            "completed_at": str(craw.get("completed_at") or ""),
            "dependencies": {
                "required": list(((craw.get("dependencies") or {}).get("required")) or []),
                "waivers": list(((craw.get("dependencies") or {}).get("waivers")) or []),
            },
            "lane": _convert_lane(clane_raw, default_step="05-feature-spec"),
            "approvals_history": list(craw.get("approvals_history") or []),
            "transition_history": list(craw.get("transition_history") or []),
            "skip_history": list(craw.get("skip_history") or []),
            "reopen_history": list(craw.get("reopen_history") or []),
        }

    seeded_gov = _convert_code_layout_to_governance(base, dry_run=dry_run)
    backup_rel = ""

    if not dry_run:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        backup_path = base / ".digoo" / "backups" / f"pre-v4-migrate-{stamp}.json"
        state_store.atomic_write_json(
            backup_path,
            {"source_kind": source_kind, "project": proj_raw, "changes": changes_raw},
        )
        backup_rel = backup_path.relative_to(base).as_posix()

        state_store.save_project_state(base, v4_project)
        for cid, cdoc in migrated_changes.items():
            state_store.save_change_state(base, cid, cdoc)
        state_store.append_event(
            base,
            "migrated_from_v3",
            source_kind=source_kind,
            changes=sorted(migrated_changes),
            backup=backup_rel,
        )

    return {
        "status": "DRY_RUN" if dry_run else "MIGRATED",
        "source_kind": source_kind,
        "backup": backup_rel,
        "ui_mode": ui_mode_norm,
        "changes": sorted(migrated_changes),
        "seeded_governance_ir": seeded_gov,
        "note": "Legacy v3 files were preserved untouched; review migrated state and remove old files once verified.",
    }
