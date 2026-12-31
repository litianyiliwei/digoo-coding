"""Pure, explicit-root DAG workflow state machine supporting adaptive tracks (full/standard/micro).

Zero global `ROOT` variables, zero `subprocess` chains, fail-closed transitions.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from digoo.analyzers.footprint import git_head_commit
from digoo.domain import GateReport, RunContext, Severity, StageGateFailureError, StateError, TransitionError
from digoo.engine import conditions, handoff
from digoo.spec import load_workflow_spec
from digoo.storage import ir_store, paths, state_store


def _active_condition_flags(root: Path, change_id: str | None) -> dict[str, bool]:
    return conditions.resolve_flags(root, change_id)


def set_design_source(
    root: Path,
    change_id: str,
    *,
    mode: str,
    generator: str = "",
    mcp_server: str = "",
    reference: str = "",
) -> dict[str, Any]:
    """Record Stage 06 prototype decision in Change IR when the Change involves frontend page development."""
    cid = paths.validate_change_id(change_id)
    if state_store.has_state(root) and state_store.change_state_path(root, cid).is_file():
        cdoc = state_store.load_change_state(root, cid)
        if str(cdoc.get("status") or "").upper() != "ACTIVE":
            raise TransitionError(f"Cannot set design_source on non-ACTIVE Change {cid!r} (status={cdoc.get('status')!r}).")
        lane = cdoc.get("lane") or {}
        cur_step = str(lane.get("current_step") or "")
        track_id = str(cdoc.get("track") or "full")
        allowed_steps = {"05-feature-spec", "06-ui-review"} if track_id == "full" else {"05-feature-spec", "07-detailed-design"}
        if cur_step and cur_step not in allowed_steps:
            raise TransitionError(
                f"Cannot modify design_source during stage {cur_step!r}; "
                f"allowed only in {', '.join(sorted(allowed_steps))} (reopen first if changing an approved prototype)."
            )
        pending = [
            p.get("step_id") if isinstance(p, dict) else p
            for p in (lane.get("pending_approvals") or [])
            if p
        ]
        if pending:
            raise TransitionError(
                f"Cannot modify design_source while stage {pending} is awaiting review; reopen first."
            )
    norm_mode = str(mode or "").strip().lower().replace("_", "-")
    if norm_mode not in ir_store.PROTOTYPE_SOURCES:
        raise TransitionError(
            f"Invalid design source mode {mode!r}; expected 'user-provided' or 'generated'."
        )
    ds: dict[str, str] = {"mode": norm_mode}
    if norm_mode == "generated":
        norm_gen = str(generator or "").strip().lower().replace("_", "-")
        if norm_gen not in ir_store.PROTOTYPE_GENERATORS:
            raise TransitionError(
                f"mode='generated' requires --generator 'mcp' or 'html' (got {generator!r})."
            )
        ds["generator"] = norm_gen
        if norm_gen == "mcp":
            srv = str(mcp_server or "").strip()
            if not srv:
                raise TransitionError(
                    "mode='generated' with generator='mcp' requires non-empty --mcp-server."
                )
            ds["mcp_server"] = srv
    ref = str(reference or "").strip()
    if not ref:
        raise TransitionError(
            "design_source requires non-empty --reference (prototype file path, URL, or design frame ID)."
        )
    if not ir_store.is_external_design_ref(ref):
        target_part = ref.split("#", 1)[0].split("?", 1)[0]
        if target_part and not (Path(root) / target_part).exists():
            raise TransitionError(
                f"Prototype reference path does not exist: {ref!r}. "
                "Provide an existing workspace-relative file path or an external URI (e.g. https://, mcp://)."
            )
    ds["reference"] = ref

    ir_path = ir_store.change_ir_path(root, cid)
    if not ir_path.is_file():
        raise TransitionError(f"Missing Change IR: {ir_store.IR_CHANGES_DIR_REL}/{cid}.json")
    ch = json.loads(ir_path.read_text(encoding="utf-8"))
    ch["design_source"] = ds
    state_store.atomic_write_json(ir_path, ch)
    state_store.append_event(root, "design_source_set", change_id=cid, design_source=ds)
    return ds


def freeze_baseline(root: Path) -> dict[str, Any]:
    """Freeze the project architecture baseline (idempotent if already frozen)."""
    proj = state_store.load_project_state(root)
    mpath = Path(root) / "docs" / "architecture" / "baseline-manifest.json"
    if not mpath.is_file():
        raise TransitionError("Cannot freeze baseline: missing docs/architecture/baseline-manifest.json")
    mdoc = json.loads(mpath.read_text(encoding="utf-8"))
    if not isinstance(mdoc, dict):
        raise TransitionError("Cannot freeze baseline: baseline-manifest.json must be a JSON object")
    mdoc.pop("ui_mode", None)
    cur_sha = paths.sha256_file(mpath)
    if (
        str((proj.get("baseline") or {}).get("status") or "").upper() == "FROZEN"
        and str(mdoc.get("status") or "").upper() == "FROZEN"
        and str((proj.get("baseline") or {}).get("manifest_sha256") or "") == cur_sha
    ):
        return proj

    mdoc["status"] = "FROZEN"
    mdoc["frozen_at"] = state_store.now_iso()
    state_store.atomic_write_json(mpath, mdoc)

    new_sha = paths.sha256_file(mpath)
    gov_cons_sha = ir_store.compute_frozen_constraints_sha256(ir_store.load_governance_ir(root))
    existing_history = list((proj.get("baseline") or {}).get("amendments_history") or [])
    existing_waiver = (proj.get("baseline") or {}).get("quality_gates_waiver")
    proj["baseline"] = {
        "status": "FROZEN",
        "frozen_at": mdoc["frozen_at"],
        "manifest_sha256": new_sha,
    }
    if gov_cons_sha:
        proj["baseline"]["frozen_constraints_sha256"] = gov_cons_sha
    if existing_history:
        proj["baseline"]["amendments_history"] = existing_history
    if existing_waiver:
        proj["baseline"]["quality_gates_waiver"] = existing_waiver
    state_store.save_project_state(root, proj)
    state_store.append_event(root, "baseline_frozen", manifest_sha256=new_sha)
    return proj


def set_approval_policy(root: Path, policy: str) -> dict[str, Any]:
    """Explicitly configure project-level approval_policy (`standard` | `auto-low-risk`)."""
    norm = str(policy or "").strip().lower()
    if norm not in ("standard", "auto-low-risk"):
        raise TransitionError(f"Invalid approval_policy {policy!r}; expected 'standard' or 'auto-low-risk'.")
    proj = state_store.load_project_state(root)
    proj["approval_policy"] = norm
    state_store.save_project_state(root, proj)
    state_store.append_event(root, "approval_policy_updated", approval_policy=norm)
    return {"approval_policy": norm}


def approve_quality_gates_waiver(
    root: Path,
    *,
    approver: str,
    reason: str,
) -> dict[str, Any]:
    """Record an approved project-level quality-gates waiver in protected state & event log."""
    if not str(approver or "").strip():
        raise TransitionError("approve_quality_gates_waiver requires a non-empty approver")
    if not str(reason or "").strip():
        raise TransitionError("approve_quality_gates_waiver requires a non-empty reason")
    proj = state_store.load_project_state(root)
    bl = dict(proj.get("baseline") or {})
    waiver = {
        "status": "APPROVED",
        "approver": approver.strip(),
        "reason": reason.strip(),
        "approved_at": state_store.now_iso(),
    }
    bl["quality_gates_waiver"] = waiver
    proj["baseline"] = bl
    state_store.save_project_state(root, proj)
    state_store.append_event(
        root,
        "quality_gates_waiver_approved",
        approver=waiver["approver"],
        reason=waiver["reason"],
    )
    return waiver


def _manifest_semantic_sha256(doc: dict[str, Any]) -> str:
    """Hash baseline-manifest.json excluding volatile metadata fields (`status`, `frozen_at`)."""
    semantic = {k: v for k, v in doc.items() if k not in ("status", "frozen_at")}
    payload = json.dumps(semantic, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def amend_baseline_start(
    root: Path,
    *,
    reason: str,
    change_id: str | None = None,
    allowed_files: list[str] | None = None,
) -> dict[str, Any]:
    """Enter controlled UNDER_AMENDMENT mode to write back approved baseline updates (Stage 10)."""
    if not str(reason or "").strip():
        raise TransitionError("amend-baseline start requires a non-empty --reason")
    proj = state_store.load_project_state(root)
    bl = dict(proj.get("baseline") or {})
    if str(bl.get("status") or "").upper() != "FROZEN":
        raise TransitionError(
            f"Cannot start baseline amendment when baseline status is {bl.get('status')!r} (expected 'FROZEN')."
        )
    cid = paths.validate_change_id(change_id) if change_id else None
    cleaned_files = [
        str(p).strip().replace("\\", "/")
        for p in (allowed_files or [])
        if str(p).strip()
    ]
    mpath_cur = Path(root) / "docs" / "architecture" / "baseline-manifest.json"
    prev_sem_sha = ""
    if mpath_cur.is_file():
        try:
            prev_sem_sha = _manifest_semantic_sha256(json.loads(mpath_cur.read_text(encoding="utf-8")))
        except Exception:
            prev_sem_sha = ""
    amend_rec: dict[str, Any] = {
        "started_at": state_store.now_iso(),
        "reason": reason.strip(),
        "change_id": cid or "",
        "prev_manifest_sha256": str(bl.get("manifest_sha256") or ""),
        "prev_semantic_sha256": prev_sem_sha,
    }
    if cleaned_files:
        amend_rec["allowed_files"] = cleaned_files
    bl["status"] = "UNDER_AMENDMENT"
    bl["amendment"] = amend_rec
    proj["baseline"] = bl
    state_store.save_project_state(root, proj)
    state_store.append_event(root, "baseline_amendment_started", change_id=cid, reason=reason.strip())
    return proj["baseline"]


def amend_baseline_finish(
    root: Path,
    *,
    approver: str,
    summary: str,
    change_id: str | None = None,
) -> dict[str, Any]:
    """Validate updated baseline artifacts and re-freeze baseline after Stage 10 write-back."""
    if not str(approver or "").strip():
        raise TransitionError("amend-baseline finish requires a non-empty --approver")
    if not str(summary or "").strip():
        raise TransitionError("amend-baseline finish requires a non-empty --summary")
    proj = state_store.load_project_state(root)
    bl = dict(proj.get("baseline") or {})
    if str(bl.get("status") or "").upper() != "UNDER_AMENDMENT":
        raise TransitionError(
            f"Cannot finish baseline amendment when baseline status is {bl.get('status')!r} (expected 'UNDER_AMENDMENT')."
        )
    # Fail closed if edited baseline IR or architecture docs are invalid
    errors: list[str] = []
    if ir_store.domain_ir_path(root).is_file():
        errors.extend(d.message for d in ir_store.validate_domain_ir(root) if d.severity == Severity.ERROR)
    if ir_store.governance_ir_path(root).is_file():
        errors.extend(d.message for d in ir_store.validate_governance_ir(root) if d.severity == Severity.ERROR)
    from digoo.gates import run_single_gate

    arch_rep = run_single_gate("architecture-baseline", RunContext(root=Path(root).resolve(), stage_id="03-architecture"))
    if not arch_rep.passed:
        errors.extend(d.message for d in arch_rep.diagnostics if d.severity == Severity.ERROR)
    if errors:
        raise TransitionError("Baseline amendment validation failed:\n - " + "\n - ".join(errors))

    mpath = Path(root) / "docs" / "architecture" / "baseline-manifest.json"
    mdoc = json.loads(mpath.read_text(encoding="utf-8"))
    new_sem_sha = _manifest_semantic_sha256(mdoc)
    mdoc.pop("ui_mode", None)
    mdoc["status"] = "FROZEN"
    mdoc["frozen_at"] = state_store.now_iso()
    state_store.atomic_write_json(mpath, mdoc)
    new_sha = paths.sha256_file(mpath)

    active = bl.pop("amendment", None) or {}
    cid = paths.validate_change_id(change_id) if change_id else (active.get("change_id") or None)
    history = list(bl.get("amendments_history") or [])
    history.append(
        {
            "started_at": active.get("started_at", ""),
            "finished_at": mdoc["frozen_at"],
            "reason": active.get("reason", ""),
            "summary": summary.strip(),
            "approver": approver.strip(),
            "change_id": cid or "",
            "prev_manifest_sha256": active.get("prev_manifest_sha256", ""),
            "manifest_sha256": new_sha,
            "prev_semantic_sha256": active.get("prev_semantic_sha256", ""),
            "semantic_sha256": new_sem_sha,
        }
    )
    new_gov_cons_sha = ir_store.compute_frozen_constraints_sha256(ir_store.load_governance_ir(root))
    proj["baseline"] = {
        "status": "FROZEN",
        "frozen_at": mdoc["frozen_at"],
        "manifest_sha256": new_sha,
        "amendments_history": history,
    }
    if new_gov_cons_sha:
        proj["baseline"]["frozen_constraints_sha256"] = new_gov_cons_sha
    state_store.save_project_state(root, proj)
    state_store.append_event(
        root,
        "baseline_amendment_finished",
        change_id=cid,
        approver=approver.strip(),
        summary=summary.strip(),
        manifest_sha256=new_sha,
    )
    return proj["baseline"]


def append_roadmap_change(root: Path, entry: dict[str, Any], *, approver: str) -> dict[str, Any]:
    """Append a new Change node to `.digoo/ir/roadmap.json` without reopening Stage 04."""
    if not str(approver or "").strip():
        raise TransitionError("append-roadmap requires a non-empty --approver")
    if not isinstance(entry, dict):
        raise TransitionError("Roadmap entry must be a JSON object")
    cid = paths.validate_change_id(str(entry.get("id") or ""))
    rm_path = ir_store.roadmap_ir_path(root)
    if not rm_path.is_file():
        raise TransitionError("Missing .digoo/ir/roadmap.json; finish Stage 04 first.")
    original = json.loads(rm_path.read_text(encoding="utf-8"))
    changes = list(original.get("changes") or [])
    if any(isinstance(c, dict) and c.get("id") == cid for c in changes):
        raise TransitionError(f"Change {cid!r} already exists in roadmap.json; append-roadmap only adds new Changes.")

    candidate = dict(original)
    new_entry = dict(entry)
    new_entry["id"] = cid
    changes.append(new_entry)
    candidate["changes"] = changes

    # Validate atomically via temporary rollback if invalid
    state_store.atomic_write_json(rm_path, candidate)
    diags = [d for d in ir_store.validate_roadmap_ir(root) if d.severity == Severity.ERROR]
    if diags:
        state_store.atomic_write_json(rm_path, original)
        raise TransitionError(
            "Invalid roadmap append:\n - " + "\n - ".join(d.message for d in diags)
        )

    ir_store.render_markdown_views(root)
    state_store.append_event(root, "roadmap_change_appended", change_id=cid, approver=approver.strip())
    return new_entry


def next_step(root: Path) -> dict[str, Any]:
    """Compute the single safe next runnable stage(s) across project and Change lanes."""
    spec = load_workflow_spec()
    proj = state_store.load_project_state(root)
    proj_lane = proj["lane"]
    proj_track = spec.track(str(proj.get("track") or "full"))

    proj_pending = list(proj_lane.get("pending_approvals") or [])
    proj_blocked = list(proj_lane.get("blocked_items") or [])
    if proj_pending or proj_blocked:
        return {
            "status": "BLOCKED",
            "scope": "project",
            "current_step": proj_lane.get("current_step"),
            "pending_approvals": proj_pending,
            "blocked_items": proj_blocked,
            "blocks_all_changes": True,
        }

    cur_proj = str(proj_lane.get("current_step") or "")
    if cur_proj in proj_track.project_stages:
        st = spec.stages_by_id[cur_proj]
        awaiting_tx = proj_lane.get("approved_awaiting_transition")
        if awaiting_tx == st.id:
            return {
                "status": "AWAITING_TRANSITION",
                "scope": "project",
                "track": proj_track.id,
                "next_step": st.id,
                "title": st.title,
                "role_skill": st.role_skill,
                "commands": {
                    "transition": f"digoo workflow transition --step {st.id}",
                },
            }
        return {
            "status": "READY",
            "scope": "project",
            "track": proj_track.id,
            "next_step": st.id,
            "title": st.title,
            "role_skill": st.role_skill,
            "session_boundary": st.session_boundary,
            "human_approval_required": st.human_approval_required,
            "risk_level": st.risk_level,
            "baseline_status": str((proj.get("baseline") or {}).get("status") or ""),
            "commands": {
                "context": f"digoo context --stage {st.code}",
                "check": f"digoo check stage --step {st.id}",
                "finish": f'digoo workflow finish-stage --step {st.id} --summary "<summary>" --reviewer-focus "<focus>"',
            },
        }

    # Project lane finished -> evaluate Change lanes
    runnable: list[dict[str, Any]] = []
    blocked_changes: list[dict[str, Any]] = []
    completed_changes: list[str] = []

    for cid, cdoc in state_store.load_all_changes(root).items():
        status = str(cdoc.get("status") or "").upper()
        if status == "ABANDONED":
            continue
        if status == "ACCEPTED":
            completed_changes.append(cid)
            continue
        clane = cdoc["lane"]
        cpending = list(clane.get("pending_approvals") or [])
        cblocked = list(clane.get("blocked_items") or [])
        if cpending or cblocked:
            blocked_changes.append(
                {
                    "change_id": cid,
                    "current_step": clane.get("current_step"),
                    "pending_approvals": cpending,
                    "blocked_items": cblocked,
                }
            )
            continue
        cur = str(clane.get("current_step") or "")
        if cur in spec.stages_by_id:
            st = spec.stages_by_id[cur]
            awaiting_tx = clane.get("approved_awaiting_transition")
            if awaiting_tx == st.id:
                runnable.append(
                    {
                        "change_id": cid,
                        "track": str(cdoc.get("track") or proj_track.id),
                        "status": "AWAITING_TRANSITION",
                        "next_step": st.id,
                        "title": st.title,
                        "role_skill": st.role_skill,
                        "commands": {
                            "transition": f"digoo workflow transition --step {st.id} --change-id {cid}",
                        },
                    }
                )
            else:
                runnable.append(
                    {
                        "change_id": cid,
                        "track": str(cdoc.get("track") or proj_track.id),
                        "next_step": st.id,
                        "title": st.title,
                        "role_skill": st.role_skill,
                        "session_boundary": st.session_boundary,
                        "human_approval_required": st.human_approval_required,
                        "risk_level": st.risk_level,
                        "commands": {
                            "context": f"digoo context --stage {st.code} --change-id {cid}",
                            "check": f"digoo check stage --step {st.id} --change-id {cid}",
                            "finish": f'digoo workflow finish-stage --step {st.id} --change-id {cid} --summary "<summary>" --reviewer-focus "<focus>"',
                        },
                    }
                )

    if runnable:
        return {
            "status": "READY",
            "scope": "change",
            "runnable_changes": runnable,
            "blocked_changes": blocked_changes,
            "completed_changes": completed_changes,
        }
    if blocked_changes:
        return {
            "status": "BLOCKED",
            "scope": "change",
            "blocked_changes": blocked_changes,
            "completed_changes": completed_changes,
        }
    return {
        "status": "IDLE",
        "scope": "project",
        "message": 'No active Change lanes. Start one with `digoo workflow start-change --change-id <id>`.',
        "completed_changes": completed_changes,
    }


def start_change(
    root: Path,
    change_id: str,
    *,
    track: str | None = None,
) -> dict[str, Any]:
    """Start a new isolated Change lane, enforcing project-lane completion and roadmap dependencies."""
    cid = paths.validate_change_id(change_id)
    spec = load_workflow_spec()
    proj = state_store.load_project_state(root)
    proj_track = spec.track(str(proj.get("track") or "full"))
    proj_lane = proj["lane"]

    if proj_lane.get("pending_approvals") or proj_lane.get("blocked_items"):
        raise TransitionError("Cannot start Change while project lane has pending approvals or blockers.")
    if proj_lane.get("current_step") != "PROJECT_COMPLETE":
        raise TransitionError(
            f"Project lane is not complete (current_step={proj_lane.get('current_step')!r}); "
            "finish all project stages before starting a Change."
        )
    if "03-architecture" in proj_track.project_stages:
        if str((proj.get("baseline") or {}).get("status") or "").upper() != "FROZEN":
            raise TransitionError(
                "Architecture baseline must be FROZEN before starting a Change (`digoo workflow freeze-baseline`)."
            )

    effective_track = track or proj_track.id
    spec.track(effective_track)

    # Enforce roadmap dependencies when `.digoo/ir/roadmap.json` exists
    deps: list[str] = []
    rm_path = ir_store.roadmap_ir_path(root)
    if rm_path.is_file():
        rm = json.loads(rm_path.read_text(encoding="utf-8"))
        matched = next((c for c in (rm.get("changes") or []) if isinstance(c, dict) and c.get("id") == cid), None)
        if matched is None and effective_track == "full":
            raise TransitionError(f"Change {cid!r} is not declared in .digoo/ir/roadmap.json.")
        if matched:
            deps = [str(d) for d in (matched.get("dependencies") or [])]
            if not track and matched.get("track"):
                effective_track = str(matched["track"])

    # Prevent cross-track deadlocks: target Change track's required project stages must be covered by project track
    eff_track_spec = spec.track(effective_track)
    missing_proj_stages = [
        sid for sid in eff_track_spec.project_stages if sid not in set(proj_track.project_stages)
    ]
    if missing_proj_stages:
        raise TransitionError(
            f"Cannot start {effective_track!r} Change {cid!r} on {proj_track.id!r} project: "
            f"project track is missing required baseline stage(s): {', '.join(missing_proj_stages)}."
        )

    all_changes = state_store.load_all_changes(root)
    unmet = [
        dep
        for dep in deps
        if str((all_changes.get(dep) or {}).get("status") or "").upper() != "ACCEPTED"
    ]
    if unmet:
        raise TransitionError(f"Unmet roadmap dependencies (must be ACCEPTED first): {', '.join(unmet)}")

    cdoc = state_store.create_change_state(
        root,
        cid,
        track=effective_track,
        dependencies=deps,
        base_commit=git_head_commit(root),
    )
    ir_store.scaffold_sample_change_ir(root, cid, track=effective_track)
    return cdoc


def check_entry(root: Path, stage_token: str, *, change_id: str | None = None) -> list[str]:
    """Fail-closed entry guard: checks dependencies, pending approvals, and incoming SHA-256 handoff."""
    spec = load_workflow_spec()
    stage = spec.resolve_stage(stage_token)
    proj = state_store.load_project_state(root)
    proj_lane = proj["lane"]
    errors: list[str] = []

    if stage.scope == "project":
        lane = proj_lane
        track_id = str(proj.get("track") or "full")
        cid = None
    else:
        if not change_id:
            return [f"Stage {stage.id} is change-scoped and requires --change-id"]
        cid = paths.validate_change_id(change_id)
        if proj_lane.get("pending_approvals") or proj_lane.get("blocked_items"):
            errors.append("Project lane has pending approvals or blockers (blocks all Change lanes).")
        if str(proj_lane.get("current_step") or "") != "PROJECT_COMPLETE":
            errors.append(
                f"Project lane is not complete (current_step={proj_lane.get('current_step')!r}); "
                "finish or re-approve project stages before advancing Change lanes."
            )
        cdoc = state_store.load_change_state(root, cid)
        if str(cdoc.get("status") or "").upper() != "ACTIVE":
            errors.append(f"Change {cid!r} is not ACTIVE (status={cdoc.get('status')!r}).")
        lane = cdoc["lane"]
        track_id = str(cdoc.get("track") or proj.get("track") or "full")

    if lane.get("pending_approvals"):
        errors.append(f"Pending approvals exist: {lane['pending_approvals']}")
    if lane.get("blocked_items"):
        errors.append(f"Blocked items exist: {lane['blocked_items']}")
    if lane.get("current_step") != stage.id:
        errors.append(f"current_step is {lane.get('current_step')!r}, expected {stage.id!r}")

    if stage.scope == "change":
        # Verify frozen baseline manifest has not drifted outside amend-baseline at EVERY Change stage entry
        proj_track_spec = spec.track(str(proj.get("track") or "full"))
        baseline = proj.get("baseline") or {}
        if (
            "03-architecture" in proj_track_spec.project_stages
            and str(baseline.get("status") or "").upper() == "FROZEN"
        ):
            expected_sha = str(baseline.get("manifest_sha256") or "").strip()
            mpath = Path(root) / "docs" / "architecture" / "baseline-manifest.json"
            if not mpath.is_file():
                errors.append("Frozen baseline manifest is missing: docs/architecture/baseline-manifest.json")
            elif expected_sha:
                actual_sha = paths.sha256_file(mpath)
                if actual_sha != expected_sha:
                    errors.append(
                        "Frozen baseline-manifest.json drifted outside amend-baseline "
                        f"(expected={expected_sha[:12]}, actual={actual_sha[:12]})."
                    )
        # Verify frozen HARD constraints inside volatile governance.json have not drifted
        pinned_cons_sha = str(baseline.get("frozen_constraints_sha256") or "").strip()
        if str(baseline.get("status") or "").upper() == "FROZEN" and pinned_cons_sha:
            actual_cons_sha = ir_store.compute_frozen_constraints_sha256(ir_store.load_governance_ir(root))
            if actual_cons_sha != pinned_cons_sha:
                errors.append(
                    "Frozen HARD constraints in .digoo/ir/governance.json drifted outside amend-baseline "
                    f"(expected={pinned_cons_sha[:12]}, actual={(actual_cons_sha or 'empty')[:12]})."
                )

    deps = spec.track_dependencies(track_id, stage.id)
    for dep_id in deps:
        dep_stage = spec.stages_by_id[dep_id]
        dep_lane = proj_lane if dep_stage.scope == "project" else lane
        completed = set(dep_lane.get("completed_steps") or [])
        skipped = set(dep_lane.get("skipped_steps") or [])
        if dep_id not in completed and dep_id not in skipped:
            errors.append(f"Predecessor stage not completed: {dep_id}")
        elif dep_stage.scope == stage.scope:
            # Verify incoming SHA-256 handoff manifest within the same lane
            mpath = handoff.handoff_manifest_path(root, dep_id, stage.id, cid)
            errors.extend(handoff.verify_handoff_manifest(root, mpath))

    return errors


def finish_stage(
    root: Path,
    stage_token: str,
    *,
    summary: str,
    change_id: str | None = None,
    options: dict[str, Any] | None = None,
    reviewer_focus: str = "",
) -> dict[str, Any]:
    """Atomic end-of-stage sequence: render allowed views -> in-process gates -> SHA-256 review packet -> handoff md."""
    if not str(summary or "").strip():
        raise TransitionError("finish-stage requires a non-empty --summary")

    spec = load_workflow_spec()
    stage = spec.resolve_stage(stage_token)
    entry_errors = check_entry(root, stage.id, change_id=change_id)
    if entry_errors:
        raise TransitionError("Stage entry check failed:\n - " + "\n - ".join(entry_errors))

    proj = state_store.load_project_state(root)
    cid = paths.validate_change_id(change_id) if stage.scope == "change" and change_id else None
    track_id = str(proj.get("track") or "full")
    if cid:
        cdoc = state_store.load_change_state(root, cid)
        track_id = str(cdoc.get("track") or track_id)

    # 0. Auto-render allowed derived Markdown views (respects stage guard) to prevent stale-view retries
    if stage.code in ("02", "03", "04", "05", "06", "07"):
        try:
            ir_store.render_markdown_views(Path(root).resolve(), change_id=cid, respect_guard=True)
        except Exception:
            pass
    elif stage.code == "09" and cid:
        try:
            handoff.render_independent_verification_markdown(Path(root).resolve(), cid)
        except Exception:
            pass

    # 1. Run all declarative gates in-process
    from digoo.gates import run_stage_gates

    ctx = RunContext(
        root=Path(root).resolve(),
        change_id=cid,
        stage_id=stage.id,
        track=track_id,
        has_frontend_ui=ir_store.change_has_frontend_ui(root, cid),
        options=dict(options or {}),
    )
    reports: list[GateReport] = run_stage_gates(ctx)
    failed = [r for r in reports if not r.passed]
    if failed:
        details = "; ".join(f"{r.gate_id}: {r.summary or r.reason}" for r in failed)
        raise StageGateFailureError(
            f"Stage {stage.id} gates failed ({len(failed)}): {details}",
            reports=list(reports),
            stage_id=stage.id,
            change_id=cid,
            track=track_id,
        )

    # 2. Collect and hash artifacts
    flags = _active_condition_flags(root, cid)
    artifacts, missing = handoff.collect_stage_artifacts(root, spec, stage.id, cid, active_flags=flags)
    if missing:
        raise TransitionError(f"Missing required stage artifacts: {', '.join(missing)}")

    # 3. Write single unified review/evidence packet and Markdown handoff (no duplicate <stage>.json)
    pkt_path = handoff.write_review_packet(
        root, stage.id, summary, artifacts, reports, change_id=cid, reviewer_focus=reviewer_focus
    )
    ev_path = pkt_path
    md_path = handoff.render_handoff_markdown(
        root, stage.id, summary, artifacts, reports, change_id=cid, reviewer_focus=reviewer_focus
    )

    # 4. Freeze lane in pending_approvals
    pending_entry = {
        "step_id": stage.id,
        "requested_at": state_store.now_iso(),
        "summary": summary.strip(),
        "review_packet": pkt_path.relative_to(Path(root).resolve()).as_posix(),
    }
    if stage.scope == "project":
        proj["lane"]["pending_approvals"] = [pending_entry]
        state_store.save_project_state(root, proj)
    else:
        assert cid is not None
        cdoc = state_store.load_change_state(root, cid)
        cdoc["lane"]["pending_approvals"] = [pending_entry]
        state_store.save_change_state(root, cid, cdoc)

    state_store.append_event(root, "review_requested", change_id=cid, step_id=stage.id, summary=summary.strip())

    # Optional policy: auto-approve low-risk, non-independent stages ONLY when explicitly opted in
    proj_track_default = spec.track(str(proj.get("track") or "full")).approval_policy
    policy = str(proj.get("approval_policy") or proj_track_default or "standard").strip().lower()
    if (
        policy == "auto-low-risk"
        and stage.risk_level == "low"
        and not stage.independent_session_required
    ):
        auto_res = approve(root, stage.id, approver="policy:auto-low-risk", change_id=cid, transition=True)
        auto_out: dict[str, Any] = {
            "stage_id": stage.id,
            "change_id": cid,
            "status": "AUTO_APPROVED",
            "current_step": auto_res["current_step"],
            "auto_skipped": auto_res.get("auto_skipped") or [],
            "evidence": ev_path.relative_to(Path(root).resolve()).as_posix(),
            "review_packet": pkt_path.relative_to(Path(root).resolve()).as_posix(),
            "handoff_report": md_path.relative_to(Path(root).resolve()).as_posix(),
            "gates": [r.to_dict() for r in reports],
            "artifacts": artifacts,
        }
        if auto_res.get("next_session_boundary"):
            auto_out["next_session_boundary"] = auto_res["next_session_boundary"]
        return auto_out

    return {
        "stage_id": stage.id,
        "change_id": cid,
        "status": "AWAITING_APPROVAL",
        "evidence": ev_path.relative_to(Path(root).resolve()).as_posix(),
        "review_packet": pkt_path.relative_to(Path(root).resolve()).as_posix(),
        "handoff_report": md_path.relative_to(Path(root).resolve()).as_posix(),
        "gates": [r.to_dict() for r in reports],
        "artifacts": artifacts,
    }


def _advance_lane(
    root: Path,
    spec: Any,
    doc: dict[str, Any],
    stage: Any,
    track_id: str,
    cid: str | None,
    approver: str,
    artifacts: list[dict[str, Any]],
) -> list[str]:
    lane = doc["lane"]
    auto_skipped: list[str] = []
    if stage.id not in lane["completed_steps"]:
        lane["completed_steps"].append(stage.id)
    lane.pop("approved_awaiting_transition", None)
    next_id = spec.next_stage_in_track(track_id, stage.id)
    if next_id is not None:
        handoff.write_handoff_manifest(
            root, stage.id, next_id, artifacts, approver=approver, change_id=cid
        )
        # Stage 06 check (full track): execute when Change involves frontend page development;
        # otherwise directly complete/skip Stage 06 and advance to Stage 07.
        if next_id == "06-ui-review" and cid:
            if not ir_store.change_has_frontend_ui(root, cid):
                skip_reason = "No frontend page development declared in requirements; Stage 06 auto-completed"
                lane.setdefault("skipped_steps", []).append(next_id)
                doc.setdefault("skip_history", []).append(
                    {"step_id": next_id, "at": state_store.now_iso(), "reason": skip_reason}
                )
                after_skip = spec.next_stage_in_track(track_id, next_id)
                if after_skip:
                    handoff.write_handoff_manifest(
                        root,
                        next_id,
                        after_skip,
                        [],
                        skipped=True,
                        skip_reason=skip_reason,
                        change_id=cid,
                    )
                auto_skipped.append(next_id)
                next_id = after_skip

    if next_id is not None:
        lane["current_step"] = next_id
    else:
        if stage.scope == "project":
            lane["current_step"] = "PROJECT_COMPLETE"
        else:
            lane["current_step"] = "CHANGE_COMPLETE"
            doc["status"] = "ACCEPTED"
            doc["completed_at"] = state_store.now_iso()

    doc.setdefault("transition_history", []).append(
        {
            "from": stage.id,
            "to": lane["current_step"],
            "at": state_store.now_iso(),
            "approver": approver,
            "auto_skipped": auto_skipped,
        }
    )
    return auto_skipped


def approve(
    root: Path,
    stage_token: str,
    *,
    approver: str,
    change_id: str | None = None,
    transition: bool = True,
) -> dict[str, Any]:
    """Record explicit human approval, verify pinned hashes, and optionally advance to next stage."""
    if not str(approver or "").strip():
        raise TransitionError("approve requires a non-empty --approver")

    spec = load_workflow_spec()
    stage = spec.resolve_stage(stage_token)
    proj = state_store.load_project_state(root)
    cid = paths.validate_change_id(change_id) if stage.scope == "change" and change_id else None

    if stage.scope == "project":
        doc = proj
        track_id = str(proj.get("track") or "full")
    else:
        if not cid:
            raise TransitionError(f"Stage {stage.id} requires --change-id")
        doc = state_store.load_change_state(root, cid)
        track_id = str(doc.get("track") or proj.get("track") or "full")

    lane = doc["lane"]
    pending = [p for p in (lane.get("pending_approvals") or []) if isinstance(p, dict) and p.get("step_id") == stage.id]
    if not pending:
        raise TransitionError(f"No pending review found for stage {stage.id}; run `digoo workflow finish-stage` first.")

    pkt_path = handoff.review_packet_path(root, stage.id, cid)
    if not pkt_path.is_file():
        raise TransitionError(f"Missing review packet: {pkt_path}")
    pkt = json.loads(pkt_path.read_text(encoding="utf-8"))
    artifacts = pkt.get("artifacts") or []
    hash_errors = handoff.verify_artifact_hashes(root, artifacts)
    if hash_errors:
        raise TransitionError("Review packet integrity failed:\n - " + "\n - ".join(hash_errors))

    # Record approval (pin review packet SHA-256 in protected state & event log)
    pkt_sha = paths.sha256_file(pkt_path)
    lane["pending_approvals"] = [
        p for p in (lane.get("pending_approvals") or []) if not (isinstance(p, dict) and p.get("step_id") == stage.id)
    ]
    approval_record = {
        "step_id": stage.id,
        "approver": approver.strip(),
        "approved_at": state_store.now_iso(),
        "review_packet": pkt_path.relative_to(Path(root).resolve()).as_posix(),
        "review_packet_sha256": pkt_sha,
    }
    doc.setdefault("approvals_history", []).append(approval_record)

    auto_skipped: list[str] = []
    if transition:
        auto_skipped = _advance_lane(root, spec, doc, stage, track_id, cid, approver.strip(), artifacts)
    else:
        lane["approved_awaiting_transition"] = stage.id

    if stage.scope == "project":
        state_store.save_project_state(root, doc)
        # Auto-freeze baseline on Stage 03 approval transition
        if transition and stage.id == "03-architecture":
            mpath = Path(root) / "docs" / "architecture" / "baseline-manifest.json"
            if mpath.is_file() and str((doc.get("baseline") or {}).get("status") or "").upper() != "FROZEN":
                freeze_baseline(root)
    else:
        assert cid is not None
        state_store.save_change_state(root, cid, doc)
        if transition and str(doc.get("status") or "").upper() == "ACCEPTED":
            rm_path = ir_store.roadmap_ir_path(root)
            if rm_path.is_file():
                try:
                    rm_doc = json.loads(rm_path.read_text(encoding="utf-8"))
                    changed = False
                    for entry in rm_doc.get("changes") or []:
                        if isinstance(entry, dict) and entry.get("id") == cid:
                            if entry.get("status") != "ACCEPTED":
                                entry["status"] = "ACCEPTED"
                                changed = True
                    if changed:
                        state_store.atomic_write_json(rm_path, rm_doc)
                except Exception:
                    pass

    state_store.append_event(
        root,
        "stage_approved",
        change_id=cid,
        step_id=stage.id,
        approver=approver.strip(),
        review_packet_sha256=pkt_sha,
        next_step=lane["current_step"],
        auto_skipped=auto_skipped,
        transitioned=transition,
    )
    cur_step = lane["current_step"]
    res_app: dict[str, Any] = {
        "approved_step": stage.id,
        "change_id": cid,
        "approver": approver.strip(),
        "current_step": cur_step,
        "auto_skipped": auto_skipped,
        "transitioned": transition,
    }
    if transition and cur_step in spec.stages_by_id:
        res_app["next_session_boundary"] = spec.stages_by_id[cur_step].session_boundary
    return res_app


def transition_stage(root: Path, stage_token: str, *, change_id: str | None = None) -> dict[str, Any]:
    """Complete a deferred transition for a stage approved with `--no-transition`."""
    spec = load_workflow_spec()
    stage = spec.resolve_stage(stage_token)
    proj = state_store.load_project_state(root)
    cid = paths.validate_change_id(change_id) if stage.scope == "change" and change_id else None

    if stage.scope == "project":
        doc = proj
        track_id = str(proj.get("track") or "full")
    else:
        if not cid:
            raise TransitionError(f"Stage {stage.id} requires --change-id")
        doc = state_store.load_change_state(root, cid)
        track_id = str(doc.get("track") or proj.get("track") or "full")

    lane = doc["lane"]
    if lane.get("current_step") != stage.id or lane.get("approved_awaiting_transition") != stage.id:
        raise TransitionError(
            f"Stage {stage.id} is not awaiting deferred transition "
            f"(current_step={lane.get('current_step')!r}, approved_awaiting_transition={lane.get('approved_awaiting_transition')!r})."
        )

    approvals = [a for a in (doc.get("approvals_history") or []) if isinstance(a, dict) and a.get("step_id") == stage.id]
    if not approvals:
        raise TransitionError(f"No approval record found for stage {stage.id}.")
    approver = str(approvals[-1].get("approver") or "").strip()

    pkt_path = handoff.review_packet_path(root, stage.id, cid)
    if not pkt_path.is_file():
        raise TransitionError(f"Missing review packet: {pkt_path}")
    pkt = json.loads(pkt_path.read_text(encoding="utf-8"))
    artifacts = pkt.get("artifacts") or []
    hash_errors = handoff.verify_artifact_hashes(root, artifacts)
    if hash_errors:
        raise TransitionError("Review packet integrity failed:\n - " + "\n - ".join(hash_errors))

    auto_skipped = _advance_lane(root, spec, doc, stage, track_id, cid, approver, artifacts)

    if stage.scope == "project":
        state_store.save_project_state(root, doc)
        if stage.id == "03-architecture":
            mpath = Path(root) / "docs" / "architecture" / "baseline-manifest.json"
            if mpath.is_file() and str((doc.get("baseline") or {}).get("status") or "").upper() != "FROZEN":
                freeze_baseline(root)
    else:
        assert cid is not None
        state_store.save_change_state(root, cid, doc)

    state_store.append_event(
        root,
        "stage_transitioned",
        change_id=cid,
        step_id=stage.id,
        approver=approver,
        next_step=lane["current_step"],
        auto_skipped=auto_skipped,
    )
    cur_step = lane["current_step"]
    res_tx: dict[str, Any] = {
        "transitioned_from": stage.id,
        "change_id": cid,
        "approver": approver,
        "current_step": cur_step,
        "auto_skipped": auto_skipped,
    }
    if cur_step in spec.stages_by_id:
        res_tx["next_session_boundary"] = spec.stages_by_id[cur_step].session_boundary
    return res_tx


def reopen(root: Path, stage_token: str, *, reason: str, change_id: str | None = None) -> dict[str, Any]:
    """Reopen a pending-review or previously completed stage with an audit trail."""
    if not str(reason or "").strip():
        raise TransitionError("reopen requires a non-empty --reason")
    spec = load_workflow_spec()
    stage = spec.resolve_stage(stage_token)
    proj = state_store.load_project_state(root)
    cid = paths.validate_change_id(change_id) if stage.scope == "change" and change_id else None

    if stage.scope == "project":
        doc = proj
        ordered = spec.track(str(proj.get("track") or "full")).project_stages
    else:
        if not cid:
            raise TransitionError(f"Stage {stage.id} requires --change-id")
        doc = state_store.load_change_state(root, cid)
        ordered = spec.track(str(doc.get("track") or proj.get("track") or "full")).change_stages
        if str(doc.get("status") or "").upper() == "ACCEPTED":
            doc["status"] = "ACTIVE"
            doc["completed_at"] = ""

    if stage.id not in ordered:
        raise TransitionError(f"Stage {stage.id} is not in this lane's track")

    lane = doc["lane"]
    idx = ordered.index(stage.id)
    drop_set = set(ordered[idx:])
    lane["completed_steps"] = [s for s in lane.get("completed_steps") or [] if s not in drop_set]
    lane["skipped_steps"] = [s for s in lane.get("skipped_steps") or [] if s not in drop_set]
    lane["pending_approvals"] = []
    lane.pop("approved_awaiting_transition", None)
    lane["current_step"] = stage.id

    doc.setdefault("reopen_history", []).append(
        {"step_id": stage.id, "at": state_store.now_iso(), "reason": reason.strip()}
    )
    if stage.scope == "project" and stage.id in ("02-requirements", "03-architecture"):
        bl = dict(doc.get("baseline") or {})
        if str(bl.get("status") or "").upper() == "FROZEN":
            bl["status"] = "REOPENED"
            bl["reopened_at"] = state_store.now_iso()
            doc["baseline"] = bl

    invalidated_changes: list[str] = []
    if stage.scope == "project":
        state_store.save_project_state(root, doc)
        # Cascade-invalidate Change lanes whose track depends on the reopened project stage
        for other_cid, cdoc in state_store.load_all_changes(root).items():
            if str(cdoc.get("status") or "").upper() == "ABANDONED":
                continue
            ctrack = spec.track(str(cdoc.get("track") or proj.get("track") or "full"))
            if stage.id not in ctrack.project_stages:
                continue
            clane = cdoc.get("lane") or {}
            if (
                not clane.get("completed_steps")
                and not clane.get("skipped_steps")
                and not clane.get("pending_approvals")
                and clane.get("current_step") == ctrack.change_stages[0]
                and str(cdoc.get("status") or "").upper() != "ACCEPTED"
            ):
                continue
            clane["completed_steps"] = []
            clane["skipped_steps"] = []
            clane["pending_approvals"] = []
            clane.pop("approved_awaiting_transition", None)
            clane["current_step"] = ctrack.change_stages[0]
            cdoc["lane"] = clane
            if str(cdoc.get("status") or "").upper() == "ACCEPTED":
                cdoc["status"] = "ACTIVE"
                cdoc["completed_at"] = ""
            cdoc.setdefault("reopen_history", []).append(
                {
                    "step_id": ctrack.change_stages[0],
                    "at": state_store.now_iso(),
                    "reason": f"Cascaded from project stage {stage.id} reopen: {reason.strip()}",
                }
            )
            state_store.save_change_state(root, other_cid, cdoc)
            state_store.append_event(
                root,
                "change_invalidated_by_project_reopen",
                change_id=other_cid,
                project_step=stage.id,
                reset_to=ctrack.change_stages[0],
                reason=reason.strip(),
            )
            invalidated_changes.append(other_cid)
    else:
        assert cid is not None
        state_store.save_change_state(root, cid, doc)

    state_store.append_event(root, "stage_reopened", change_id=cid, step_id=stage.id, reason=reason.strip())
    result: dict[str, Any] = {"reopened_step": stage.id, "change_id": cid, "current_step": stage.id}
    if invalidated_changes:
        result["invalidated_changes"] = invalidated_changes
    return result


def skip_stage(root: Path, stage_token: str, *, change_id: str, reason: str) -> dict[str, Any]:
    """Explicitly skip a conditional stage (e.g. Stage 06) with full audit manifest."""
    if not str(reason or "").strip():
        raise TransitionError("skip-stage requires --reason")
    spec = load_workflow_spec()
    stage = spec.resolve_stage(stage_token)
    if not stage.conditional:
        raise TransitionError(f"Stage {stage.id} is not conditional and cannot be skipped.")
    cid = paths.validate_change_id(change_id)
    if stage.id == "06-ui-review" and ir_store.change_has_frontend_ui(root, cid):
        raise TransitionError(
            "Cannot skip Stage 06 (06-ui-review) when Change declares has_frontend_ui=true. "
            "Set design_source and complete ui-audit.md, or update requirements in Stage 05 first."
        )
    cdoc = state_store.load_change_state(root, cid)
    lane = cdoc["lane"]
    if lane.get("current_step") != stage.id:
        raise TransitionError(f"Cannot skip {stage.id}: current_step is {lane.get('current_step')!r}")

    track_id = str(cdoc.get("track") or "full")
    next_id = spec.next_stage_in_track(track_id, stage.id)
    lane.setdefault("skipped_steps", []).append(stage.id)
    lane["pending_approvals"] = []
    lane["current_step"] = next_id or "CHANGE_COMPLETE"
    cdoc.setdefault("skip_history", []).append({"step_id": stage.id, "at": state_store.now_iso(), "reason": reason.strip()})
    if next_id:
        handoff.write_handoff_manifest(root, stage.id, next_id, [], skipped=True, skip_reason=reason.strip(), change_id=cid)
    state_store.save_change_state(root, cid, cdoc)
    state_store.append_event(root, "stage_skipped", change_id=cid, step_id=stage.id, reason=reason.strip(), next_step=lane["current_step"])
    return {"skipped_step": stage.id, "change_id": cid, "current_step": lane["current_step"]}


def abandon_change(root: Path, change_id: str, *, reason: str) -> dict[str, Any]:
    if not str(reason or "").strip():
        raise TransitionError("abandon-change requires --reason")
    cid = paths.validate_change_id(change_id)
    cdoc = state_store.load_change_state(root, cid)
    cdoc["status"] = "ABANDONED"
    cdoc["abandoned_at"] = state_store.now_iso()
    cdoc["abandon_reason"] = reason.strip()
    cdoc["lane"]["pending_approvals"] = []
    state_store.save_change_state(root, cid, cdoc)
    state_store.append_event(root, "change_abandoned", change_id=cid, reason=reason.strip())
    return {"change_id": cid, "status": "ABANDONED", "reason": reason.strip()}


def prepare_builder_evidence(
    root: Path,
    change_id: str,
    *,
    builder_identity: str,
    smoke_evidence: dict[str, Any] | None = None,
    base_ref: str | None = None,
) -> dict[str, Any]:
    """Auto-populate `changes/<change-id>/evidence/builder-verification.json` from the live diff
    and engine `test-execution-receipt.json` (eliminating error-prone manual transcription).
    """
    from digoo.analyzers.footprint import compute_diff_snapshot
    from digoo.gates.verify import derive_tc_results_from_receipt, receipt_path

    if not str(builder_identity or "").strip():
        raise TransitionError("prepare-builder-evidence requires non-empty --builder")
    cid = paths.validate_change_id(change_id)
    base = Path(root).resolve()
    snap = compute_diff_snapshot(base, base_ref=base_ref, change_id=cid)

    ev_path = base / "changes" / cid / "evidence" / "builder-verification.json"
    existing: dict[str, Any] = {}
    if ev_path.is_file():
        try:
            loaded = json.loads(ev_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                existing = loaded
        except Exception:
            existing = {}

    rp = receipt_path(base, cid, "08-implementation")
    rec: dict[str, Any] = {}
    if rp.is_file():
        try:
            loaded_rec = json.loads(rp.read_text(encoding="utf-8"))
            if isinstance(loaded_rec, dict):
                rec = loaded_rec
        except Exception:
            rec = {}

    overall_ok = str(rec.get("overall_status") or "PASS").upper() == "PASS" if rec else True
    smoke_status = str(rec.get("smoke_status") or existing.get("smoke_status") or "NOT_CONFIGURED").upper()
    tc_results = derive_tc_results_from_receipt(
        base,
        cid,
        rec,
        existing_results=existing.get("tc_results") if isinstance(existing.get("tc_results"), list) else None,
    )

    doc: dict[str, Any] = {
        "verdict": "PASS" if overall_ok else "FAIL",
        "builder_identity": builder_identity.strip(),
        "diff_sha256": snap["diff_sha256"],
        "smoke_status": smoke_status,
    }
    if rec:
        doc["receipt_ref"] = rp.relative_to(base).as_posix()
    if smoke_evidence is not None:
        doc["smoke_evidence"] = smoke_evidence
    elif isinstance(existing.get("smoke_evidence"), dict):
        doc["smoke_evidence"] = existing["smoke_evidence"]
    if tc_results:
        doc["tc_results"] = tc_results

    state_store.atomic_write_json(ev_path, doc)
    state_store.append_event(
        base,
        "builder_evidence_prepared",
        change_id=cid,
        builder_identity=builder_identity.strip(),
        diff_sha256=snap["diff_sha256"],
        verdict=doc["verdict"],
    )
    return doc


def prepare_verifier_evidence(
    root: Path,
    change_id: str,
    *,
    reviewer_identity: str,
    mode: str = "",
    target: str = "",
    base_ref: str | None = None,
) -> dict[str, Any]:
    """Auto-populate `changes/<change-id>/evidence/independent-verification.json` from the protected
    Stage 09 receipt, Stage 08 builder pin, live `diff_sha256`, and Change IR skeletons.
    """
    from digoo.analyzers.footprint import compute_diff_snapshot
    from digoo.gates.verify import derive_tc_results_from_receipt, receipt_path

    rev = str(reviewer_identity or "").strip()
    if not rev:
        raise TransitionError("prepare-verifier-evidence requires non-empty --reviewer")
    cid = paths.validate_change_id(change_id)
    base = Path(root).resolve()

    bv_path = base / "changes" / cid / "evidence" / "builder-verification.json"
    bv_doc: dict[str, Any] = {}
    if bv_path.is_file():
        try:
            loaded_bv = json.loads(bv_path.read_text(encoding="utf-8"))
            if isinstance(loaded_bv, dict):
                bv_doc = loaded_bv
        except Exception:
            bv_doc = {}
    builder = str(bv_doc.get("builder_identity") or "").strip()
    if builder and rev.lower() == builder.lower():
        raise TransitionError(
            f"reviewer_identity ({rev!r}) must differ from Stage 08 builder_identity ({builder!r})."
        )

    ev_path = base / "changes" / cid / "evidence" / "independent-verification.json"
    existing: dict[str, Any] = {}
    if ev_path.is_file():
        try:
            loaded_ev = json.loads(ev_path.read_text(encoding="utf-8"))
            if isinstance(loaded_ev, dict):
                existing = loaded_ev
        except Exception:
            existing = {}

    snap = compute_diff_snapshot(base, base_ref=base_ref, change_id=cid)
    rp = receipt_path(base, cid, "09-independent-verify")
    rec: dict[str, Any] = {}
    if rp.is_file():
        try:
            loaded_rec = json.loads(rp.read_text(encoding="utf-8"))
            if isinstance(loaded_rec, dict):
                rec = loaded_rec
        except Exception:
            rec = {}

    if rec:
        overall_verdict = "PASS" if str(rec.get("overall_status") or "").upper() == "PASS" else "FAIL"
    else:
        overall_verdict = "PENDING"
    doc: dict[str, Any] = {
        "verdict": overall_verdict,
        "builder_identity": builder or str(existing.get("builder_identity") or ""),
        "reviewer_identity": rev,
        "diff_sha256": snap["diff_sha256"],
    }
    if rec:
        doc["receipt_ref"] = rp.relative_to(base).as_posix()
        if rec.get("smoke_status"):
            doc["smoke_status"] = str(rec["smoke_status"]).upper()
    elif existing.get("smoke_status"):
        doc["smoke_status"] = str(existing["smoke_status"]).upper()

    # Derive test_runs from protected Stage 09 receipt commands when present
    if isinstance(existing.get("test_runs"), list) and existing["test_runs"]:
        doc["test_runs"] = list(existing["test_runs"])
    elif isinstance(rec.get("commands"), list) and rec["commands"]:
        doc["test_runs"] = [
            {
                "name": f"{c.get('stack_id', 'stack')}:{c.get('layer', 'test')}",
                "status": str(c.get("status") or "PASS").upper(),
            }
            for c in rec["commands"]
            if isinstance(c, dict)
        ]

    tc_results = derive_tc_results_from_receipt(
        base,
        cid,
        rec,
        existing_results=existing.get("tc_results") if isinstance(existing.get("tc_results"), list) else None,
    )
    if tc_results:
        doc["tc_results"] = tc_results

    # Load Change IR for external_interfaces[] and user_journeys[] skeletons
    ch_doc: dict[str, Any] = {}
    ir_path = ir_store.change_ir_path(base, cid)
    if ir_path.is_file():
        try:
            loaded_ch = json.loads(ir_path.read_text(encoding="utf-8"))
            if isinstance(loaded_ch, dict):
                ch_doc = loaded_ch
        except Exception:
            ch_doc = {}

    # Preserve or seed verification_env
    existing_venv = existing.get("verification_env") if isinstance(existing.get("verification_env"), dict) else {}
    venv: dict[str, Any] = dict(existing_venv)
    if mode.strip():
        venv["mode"] = mode.strip()
    if target.strip():
        venv["target"] = target.strip()
    if venv or mode.strip() or target.strip() or ch_doc.get("external_interfaces"):
        venv.setdefault("mode", "")
        venv.setdefault("used_stubs", False)
        venv.setdefault("target", "")
        ext_ifaces = [e for e in (ch_doc.get("external_interfaces") or []) if isinstance(e, dict) and e.get("id")]
        if ext_ifaces:
            existing_ext = {
                str(x.get("id") or "").strip(): x
                for x in (venv.get("external_interface_checks") or [])
                if isinstance(x, dict) and x.get("id")
            }
            merged_ext: list[dict[str, Any]] = []
            for e in ext_ifaces:
                eid = str(e["id"]).strip()
                if eid in existing_ext:
                    merged_ext.append(existing_ext[eid])
                else:
                    merged_ext.append(
                        {
                            "id": eid,
                            "mode": venv.get("mode") or "sandbox",
                            "target": "",
                            "used_stubs": False,
                            "verdict": "",
                        }
                    )
            venv["external_interface_checks"] = merged_ext
        doc["verification_env"] = venv

    # Preserve or seed journey_checks[] for frontend UI Changes
    has_ui = ir_store.change_has_frontend_ui(base, cid)
    jrns = [j for j in (ch_doc.get("user_journeys") or []) if isinstance(j, dict) and j.get("id")]
    if has_ui and jrns:
        existing_jc = {
            str(x.get("journey_id") or "").strip(): x
            for x in (existing.get("journey_checks") or [])
            if isinstance(x, dict) and x.get("journey_id")
        }
        tc_file_by_id = {
            str(r.get("tc_id") or "").strip(): str(r.get("test_file") or "").strip()
            for r in tc_results
            if isinstance(r, dict) and r.get("tc_id") and r.get("test_file")
        }
        merged_jc: list[dict[str, Any]] = []
        for j in jrns:
            jid = str(j["id"]).strip()
            if jid in existing_jc:
                merged_jc.append(existing_jc[jid])
            else:
                v_file = next(
                    (tc_file_by_id[str(t).strip()] for t in (j.get("verified_by_tc_ids") or []) if str(t).strip() in tc_file_by_id),
                    "",
                )
                merged_jc.append(
                    {
                        "journey_id": jid,
                        "reachability_trace": "",
                        "verified_by_test_file": v_file,
                        "verdict": "",
                    }
                )
        doc["journey_checks"] = merged_jc

    state_store.atomic_write_json(ev_path, doc)
    state_store.append_event(
        base,
        "verifier_evidence_prepared",
        change_id=cid,
        reviewer_identity=rev,
        diff_sha256=snap["diff_sha256"],
        verdict=doc["verdict"],
    )
    return doc
