"""Pure, explicit-root DAG workflow state machine supporting adaptive tracks (full/standard/micro).

Zero global `ROOT` variables, zero `subprocess` chains, fail-closed transitions.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from digoo.domain import GateReport, RunContext, StateError, TransitionError
from digoo.engine import handoff
from digoo.engine.ui_policy import normalize_ui_mode, resolve_ui_capabilities
from digoo.spec import load_workflow_spec
from digoo.storage import ir_store, paths, state_store


def _active_condition_flags(root: Path, change_id: str | None) -> dict[str, bool]:
    ui_caps = resolve_ui_capabilities(root, change_id)
    has_api = False
    if change_id:
        cdir = Path(root) / "changes" / change_id / "api"
        has_api = any((cdir / name).is_file() for name in ("openapi.json", "openapi.yaml", "openapi.yml"))
    has_qg = (Path(root) / "docs" / "architecture" / "quality-gates.json").is_file()
    has_gov = ir_store.governance_ir_path(root).is_file()
    return {
        "has_frontend_ui": ui_caps.has_frontend_ui,
        "has_visual_design": ui_caps.has_visual_design,
        "has_visual_fidelity_checks": ui_caps.has_visual_fidelity_checks,
        "has_api": has_api,
        "has_quality_gates": has_qg,
        "has_governance_ir": has_gov,
    }


def set_ui_mode(
    root: Path,
    mode: str,
    *,
    platform_modes: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Explicitly record the project's confirmed UI strategy."""
    norm = normalize_ui_mode(mode)
    if not norm:
        raise TransitionError(
            f"Invalid ui_mode {mode!r}; expected one of design-first, design-prototype-reuse, "
            "requirements-direct, mixed, no-ui."
        )
    proj = state_store.load_project_state(root)
    proj["ui_mode"] = norm
    if platform_modes is not None:
        cleaned: dict[str, str] = {}
        for k, v in platform_modes.items():
            nv = normalize_ui_mode(v)
            if not nv:
                raise TransitionError(f"Invalid platform ui_mode {v!r} for platform {k!r}")
            cleaned[k.lower()] = nv
        proj["ui_platform_modes"] = cleaned
    state_store.save_project_state(root, proj)
    state_store.append_event(root, "ui_mode_set", ui_mode=norm, platform_modes=proj["ui_platform_modes"])

    # Sync into baseline-manifest.json if present
    mpath = Path(root) / "docs" / "architecture" / "baseline-manifest.json"
    if mpath.is_file():
        try:
            mdoc = json.loads(mpath.read_text(encoding="utf-8"))
            if isinstance(mdoc, dict):
                mdoc["ui_mode"] = norm
                if platform_modes is not None:
                    mdoc["ui_platform_modes"] = proj["ui_platform_modes"]
                state_store.atomic_write_json(mpath, mdoc)
        except Exception:
            pass
    return proj


def set_design_source(
    root: Path,
    change_id: str,
    *,
    mode: str,
    generator: str = "",
    mcp_server: str = "",
    reference: str = "",
) -> dict[str, Any]:
    """Record Stage 06 prototype decision in Change IR for design-first UI scope."""
    cid = paths.validate_change_id(change_id)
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
    if ref:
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
    """Freeze the project architecture baseline after confirming ui_mode."""
    proj = state_store.load_project_state(root)
    if not normalize_ui_mode(str(proj.get("ui_mode") or "")):
        raise TransitionError(
            "Cannot freeze baseline while ui_mode is UNCONFIRMED; run `digoo workflow set-ui-mode --mode <mode>` first."
        )
    mpath = Path(root) / "docs" / "architecture" / "baseline-manifest.json"
    if not mpath.is_file():
        raise TransitionError("Cannot freeze baseline: missing docs/architecture/baseline-manifest.json")
    mdoc = json.loads(mpath.read_text(encoding="utf-8"))
    mdoc["ui_mode"] = proj["ui_mode"]
    mdoc["status"] = "FROZEN"
    mdoc["frozen_at"] = state_store.now_iso()
    state_store.atomic_write_json(mpath, mdoc)

    proj["baseline"] = {
        "status": "FROZEN",
        "frozen_at": mdoc["frozen_at"],
        "manifest_sha256": paths.sha256_file(mpath),
    }
    state_store.save_project_state(root, proj)
    state_store.append_event(root, "baseline_frozen", manifest_sha256=proj["baseline"]["manifest_sha256"])
    return proj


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
        return {
            "status": "READY",
            "scope": "project",
            "track": proj_track.id,
            "next_step": st.id,
            "title": st.title,
            "role_skill": st.role_skill,
            "ui_mode": str(proj.get("ui_mode") or "UNCONFIRMED"),
            "commands": {
                "context": f"digoo context --stage {st.code}",
                "check": f"digoo check stage --step {st.id}",
                "finish": f'digoo workflow finish-stage --step {st.id} --summary "<summary>"',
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
            ui_caps = resolve_ui_capabilities(root, cid)
            runnable.append(
                {
                    "change_id": cid,
                    "track": str(cdoc.get("track") or proj_track.id),
                    "next_step": st.id,
                    "title": st.title,
                    "role_skill": st.role_skill,
                    "ui_mode": ui_caps.effective_ui_mode,
                    "commands": {
                        "context": f"digoo context --stage {st.code} --change-id {cid}",
                        "check": f"digoo check stage --step {st.id} --change-id {cid}",
                        "finish": f'digoo workflow finish-stage --step {st.id} --change-id {cid} --summary "<summary>"',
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
    ui_mode_override: str = "",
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

    override = ""
    if ui_mode_override:
        override = normalize_ui_mode(ui_mode_override)
        if not override:
            raise TransitionError(f"Invalid --ui-mode override: {ui_mode_override!r}")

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
            if not override and matched.get("ui_mode"):
                override = normalize_ui_mode(str(matched["ui_mode"]))
            if not track and matched.get("track"):
                effective_track = str(matched["track"])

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
        ui_mode_override=override,
        dependencies=deps,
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
) -> dict[str, Any]:
    """Atomic end-of-stage sequence: in-process gates -> stage evidence -> SHA-256 review packet -> handoff md."""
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

    # 1. Run all declarative gates in-process
    from digoo.gates import run_stage_gates

    ui_caps = resolve_ui_capabilities(root, cid)
    ctx = RunContext(
        root=Path(root).resolve(),
        change_id=cid,
        stage_id=stage.id,
        track=track_id,
        ui_caps=ui_caps,
        options=dict(options or {}),
    )
    reports: list[GateReport] = run_stage_gates(ctx)
    failed = [r for r in reports if not r.passed]
    if failed:
        details = "; ".join(f"{r.gate_id}: {r.summary or r.reason}" for r in failed)
        raise TransitionError(f"Stage {stage.id} gates failed ({len(failed)}): {details}")

    # 2. Collect and hash artifacts
    flags = _active_condition_flags(root, cid)
    artifacts, missing = handoff.collect_stage_artifacts(root, spec, stage.id, cid, active_flags=flags)
    if missing:
        raise TransitionError(f"Missing required stage artifacts: {', '.join(missing)}")

    # 3. Write evidence, review packet, and Markdown handoff
    ev_path = handoff.write_stage_evidence(root, stage.id, reports, artifacts, change_id=cid)
    pkt_path = handoff.write_review_packet(root, stage.id, summary, artifacts, reports, change_id=cid)
    md_path = handoff.render_handoff_markdown(root, stage.id, summary, artifacts, reports, change_id=cid)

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

    # Record approval
    lane["pending_approvals"] = [
        p for p in (lane.get("pending_approvals") or []) if not (isinstance(p, dict) and p.get("step_id") == stage.id)
    ]
    approval_record = {
        "step_id": stage.id,
        "approver": approver.strip(),
        "approved_at": state_store.now_iso(),
        "review_packet": pkt_path.relative_to(Path(root).resolve()).as_posix(),
    }
    doc.setdefault("approvals_history", []).append(approval_record)

    auto_skipped: list[str] = []
    next_id: str | None = None
    if transition:
        if stage.id not in lane["completed_steps"]:
            lane["completed_steps"].append(stage.id)
        next_id = spec.next_stage_in_track(track_id, stage.id)
        if next_id is not None:
            handoff.write_handoff_manifest(
                root, stage.id, next_id, artifacts, approver=approver.strip(), change_id=cid
            )
            # Auto-skip Stage 06 when resolved UI strategy has no visual design
            if next_id == "06-ui-review" and cid:
                ui_caps = resolve_ui_capabilities(root, cid)
                if not ui_caps.has_visual_design:
                    skip_reason = f"Auto-skipped Stage 06 (ui_mode={ui_caps.effective_ui_mode})"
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
                "approver": approver.strip(),
                "auto_skipped": auto_skipped,
            }
        )

    if stage.scope == "project":
        state_store.save_project_state(root, doc)
    else:
        assert cid is not None
        state_store.save_change_state(root, cid, doc)

    state_store.append_event(
        root,
        "stage_approved",
        change_id=cid,
        step_id=stage.id,
        approver=approver.strip(),
        next_step=lane["current_step"],
        auto_skipped=auto_skipped,
    )
    return {
        "approved_step": stage.id,
        "change_id": cid,
        "approver": approver.strip(),
        "current_step": lane["current_step"],
        "auto_skipped": auto_skipped,
    }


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
    lane["current_step"] = stage.id

    doc.setdefault("reopen_history", []).append(
        {"step_id": stage.id, "at": state_store.now_iso(), "reason": reason.strip()}
    )

    if stage.scope == "project":
        state_store.save_project_state(root, doc)
    else:
        assert cid is not None
        state_store.save_change_state(root, cid, doc)

    state_store.append_event(root, "stage_reopened", change_id=cid, step_id=stage.id, reason=reason.strip())
    return {"reopened_step": stage.id, "change_id": cid, "current_step": stage.id}


def skip_stage(root: Path, stage_token: str, *, change_id: str, reason: str) -> dict[str, Any]:
    """Explicitly skip a conditional stage (e.g. Stage 06) with full audit manifest."""
    if not str(reason or "").strip():
        raise TransitionError("skip-stage requires --reason")
    spec = load_workflow_spec()
    stage = spec.resolve_stage(stage_token)
    if not stage.conditional:
        raise TransitionError(f"Stage {stage.id} is not conditional and cannot be skipped.")
    cid = paths.validate_change_id(change_id)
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
