"""Unified Digoo v4 CLI — thin direct interface over the pure-Python library engine."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from digoo import __version__
from digoo.analyzers.footprint import check_change_footprint, check_slice_overlap, compute_diff_snapshot
from digoo.cli import doctor as doctor_mod
from digoo.cli import init_cmd, migrate, worktree
from digoo.domain import DigooError, RunContext, Severity, StageGateFailureError
from digoo.engine import context as ctx_engine
from digoo.engine import dag, guard
from digoo.gates import list_registered_gates, run_single_gate, run_stage_gates
from digoo.gates.registry import summarize_gate_reports
from digoo.mcp import serve_stdio
from digoo.plugins import TARGETS, build_target, install_plugins, status_plugins, uninstall_plugins
from digoo.spec import load_workflow_spec
from digoo.storage import ir_store, paths, state_store


def _print_stage_check_summary(summary: dict[str, Any]) -> None:
    """Render folded stage-gate diagnostics once, plus a compact deduplicated PRIORITY_FIXES index."""
    print(f"STAGE_CHECK step={summary['stage_id']} track={summary['track']} status={summary['status']}")
    for chk in summary["checks"]:  # type: ignore[union-attr]
        warn_tag = ""
        if chk.get("blocking_warn"):
            warn_tag = " [BLOCKING WARN]"
        elif chk["status"] == "WARN" and chk["advisory"]:
            warn_tag = " [ADVISORY]"
        print(
            f"  [{chk['status']}]{warn_tag} {chk['id']} ({chk['duration_ms']:.1f}ms): {chk['summary']}"
        )
        for d in chk.get("diagnostics") or []:
            loc = f" ({d['path']}:{d['line']})" if d.get("path") else ""
            print(f"      - [{d['severity'].upper()}][{d['code']}]{loc} {d['message']}")
            if d.get("fix_hint"):
                print(f"        HINT: {d['fix_hint']}")
        if chk.get("info_omitted"):
            print(f"      - [INFO] ... and {chk['info_omitted']} more informational notice(s)")
    if not summary.get("passed") and summary.get("priority_fixes"):
        print("PRIORITY_FIXES:")
        for idx, pf in enumerate(summary["priority_fixes"], start=1):  # type: ignore[arg-type]
            gid = str(pf.get("gate_id") or "").strip()
            code = str(pf.get("code") or "")
            tag = f"{gid}/{code}" if gid else code
            cnt = int(pf.get("count") or 1)
            cnt_part = f" (x{cnt})" if cnt > 1 else ""
            print(f"  {idx}. [{tag}]{cnt_part} {pf['message']}")


def _compact_finish_payload(res: dict[str, Any]) -> dict[str, Any]:
    gates = res.get("gates") or []
    compact: dict[str, Any] = {
        "stage_id": res["stage_id"],
        "change_id": res["change_id"],
        "status": res["status"],
        "review_packet": res["review_packet"],
        "handoff_report": res["handoff_report"],
        "artifact_count": len(res.get("artifacts") or []),
        "gates_passed": sum(
            1
            for g in gates
            if g.get("status") in ("PASS", "SKIP", "PLANNED")
            or (g.get("advisory") and g.get("status") == "WARN")
        ),
        "gates_total": len(gates),
    }
    if res.get("current_step"):
        compact["current_step"] = res["current_step"]
    if res.get("next_session_boundary"):
        compact["next_session_boundary"] = res["next_session_boundary"]
    if res.get("auto_skipped"):
        compact["auto_skipped"] = res["auto_skipped"]
    return compact


def _emit(payload: Any, *, as_json: bool) -> None:
    if as_json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    elif isinstance(payload, str):
        print(payload.rstrip())
    else:
        print(json.dumps(payload, indent=2, ensure_ascii=False))


def _resolve_root(explicit: str | None) -> Path:
    return paths.project_root(explicit=explicit)


def _cmd_init(args: argparse.Namespace) -> int:
    res = init_cmd.init_project(
        Path(args.project),
        project_name=args.name,
        track=args.track,
        lang=args.lang,
        approval_policy=getattr(args, "approval_policy", None) or None,
    )
    _emit(res, as_json=args.json)
    return 0


def _cmd_doctor(args: argparse.Namespace) -> int:
    root = _resolve_root(args.root)
    res = doctor_mod.run_doctor(root)
    if args.json:
        _emit(res, as_json=True)
    else:
        print(f"DIGOO_DOCTOR status={res['status']} root={res['root']}")
        for c in res["checks"]:
            print(f"  [{c['status']}] {c['id']}: {c['detail']}")
    return 0 if res["status"] == "OK" else 1


def _cmd_spec(args: argparse.Namespace) -> int:
    spec = load_workflow_spec()
    if args.spec_cmd == "overview":
        print(spec.render_overview_markdown(), end="")
        return 0
    if args.spec_cmd == "validate":
        reg = set(list_registered_gates())
        missing = sorted({g.gate_id for st in spec.stages for g in st.gates if g.gate_id not in reg})
        if missing:
            print(f"ERROR: Spec references unregistered gates: {', '.join(missing)}", file=sys.stderr)
            return 1
        closure_errors = spec.validate_io_closure()
        if closure_errors:
            print("ERROR: Spec I/O closure check failed:", file=sys.stderr)
            for err in closure_errors:
                print(f" - {err}", file=sys.stderr)
            return 1
        _emit(
            {
                "status": "VALID",
                "spec_version": spec.spec_version,
                "stages": len(spec.stages),
                "tracks": sorted(spec.tracks),
                "registered_gates": len(reg),
                "io_closure": "OK",
            },
            as_json=True,
        )
        return 0
    return 2


def _cmd_next_step(args: argparse.Namespace) -> int:
    root = _resolve_root(args.root)
    paths.check_toolkit_version(root)
    res = dag.next_step(root)
    _emit(res, as_json=args.json)
    return 3 if res.get("status") == "BLOCKED" else 0


def _cmd_context(args: argparse.Namespace) -> int:
    root = _resolve_root(args.root)
    paths.check_toolkit_version(root)
    spec = load_workflow_spec()
    stage = spec.resolve_stage(args.stage)
    cid = args.change_id or None
    if stage.scope == "change" and not cid:
        raise DigooError(f"Stage {stage.id} is change-scoped and requires --change-id")
    extract = [x.strip() for x in (args.extract_ids or "").split(",") if x.strip()] or None
    bundle = ctx_engine.build_stage_context(
        root,
        stage.id,
        change_id=cid,
        extract_ids=extract,
        page_id=args.page_id or None,
        journey_id=args.journey_id or None,
        op_id=getattr(args, "op_id", "") or None,
        ac_id=getattr(args, "ac_id", "") or None,
    )
    if args.json:
        _emit(bundle, as_json=True)
    else:
        print(ctx_engine.format_stage_context_text(bundle), end="")
    return 0


def _cmd_workflow(args: argparse.Namespace) -> int:
    root = _resolve_root(args.root)
    paths.check_toolkit_version(root)
    sub = args.wf_cmd

    if sub == "status":
        proj = state_store.load_project_state(root)
        changes = state_store.load_all_changes(root)
        _emit({"project": proj, "changes": changes}, as_json=True)
        return 0

    if sub == "set-design-source":
        ds = dag.set_design_source(
            root,
            args.change_id,
            mode=args.mode,
            generator=args.generator,
            mcp_server=args.mcp_server,
            reference=args.reference,
        )
        _emit({"change_id": args.change_id, "design_source": ds}, as_json=True)
        return 0

    if sub == "freeze-baseline":
        proj = dag.freeze_baseline(root)
        _emit(proj["baseline"], as_json=True)
        return 0

    if sub == "set-policy":
        res = dag.set_approval_policy(root, args.policy)
        _emit(res, as_json=True)
        return 0

    if sub == "amend-baseline":
        if args.action == "start":
            allowed_files = [x.strip() for x in (getattr(args, "allowed_file", None) or []) if x.strip()] or None
            res = dag.amend_baseline_start(
                root,
                reason=args.reason,
                change_id=args.change_id or None,
                allowed_files=allowed_files,
            )
        else:
            res = dag.amend_baseline_finish(
                root,
                approver=args.approver,
                summary=args.summary,
                change_id=args.change_id or None,
            )
        _emit(res, as_json=True)
        return 0

    if sub == "append-roadmap":
        if args.file:
            entry = json.loads(Path(args.file).read_text(encoding="utf-8"))
        else:
            deps = [x.strip() for x in (args.deps or "").split(",") if x.strip()]
            plats = [x.strip() for x in (args.platforms or "").split(",") if x.strip()]
            entry = {
                "id": args.id,
                "title": args.title or args.id,
                "milestone": args.milestone or "-",
                "track": args.track or "full",
                "dependencies": deps,
            }
            if plats:
                entry["target_platforms"] = plats
            if args.has_frontend_ui is not None:
                entry["has_frontend_ui"] = args.has_frontend_ui == "true"
        res = dag.append_roadmap_change(root, entry, approver=args.approver)
        _emit(res, as_json=True)
        return 0

    if sub == "diff-snapshot":
        snap = compute_diff_snapshot(
            root,
            base_ref=args.base_ref or None,
            change_id=args.change_id or None,
        )
        _emit(snap, as_json=True)
        return 0

    if sub == "prepare-builder-evidence":
        smoke_ev = None
        if args.smoke_evidence:
            smoke_ev = json.loads(args.smoke_evidence)
            if not isinstance(smoke_ev, dict):
                raise ValueError("--smoke-evidence must be a JSON object")
        doc = dag.prepare_builder_evidence(
            root,
            args.change_id,
            builder_identity=args.builder,
            smoke_evidence=smoke_ev,
            base_ref=args.base_ref or None,
        )
        _emit(doc, as_json=True)
        return 0

    if sub == "prepare-verifier-evidence":
        doc = dag.prepare_verifier_evidence(
            root,
            args.change_id,
            reviewer_identity=args.reviewer,
            mode=args.mode,
            target=args.target,
            base_ref=args.base_ref or None,
        )
        _emit(doc, as_json=True)
        return 0

    if sub == "transition":
        res = dag.transition_stage(root, args.step, change_id=args.change_id or None)
        _emit(res, as_json=True)
        return 0

    if sub == "start-change":
        cdoc = dag.start_change(
            root,
            args.change_id,
            track=args.track or None,
        )
        _emit(cdoc, as_json=True)
        return 0

    if sub == "check-entry":
        errs = dag.check_entry(root, args.step, change_id=args.change_id or None)
        if errs:
            _emit({"status": "BLOCKED", "errors": errs}, as_json=True)
            return 1
        _emit({"status": "OK", "step": args.step, "change_id": args.change_id or None}, as_json=True)
        return 0

    if sub == "finish-stage":
        opts: dict[str, Any] = {}
        if getattr(args, "base_ref", ""):
            opts["base_ref"] = args.base_ref
        if getattr(args, "rerun", False):
            opts["rerun"] = True
        try:
            res = dag.finish_stage(
                root,
                args.step,
                summary=args.summary,
                change_id=args.change_id or None,
                options=opts,
                reviewer_focus=getattr(args, "reviewer_focus", "") or "",
            )
        except StageGateFailureError as exc:
            summary = summarize_gate_reports(
                exc.reports,  # type: ignore[arg-type]
                stage_id=exc.stage_id,
                change_id=exc.change_id,
                track=exc.track,
            )
            _print_stage_check_summary(summary)
            return 1
        _emit(_compact_finish_payload(res), as_json=True)
        return 0

    if sub == "approve":
        res = dag.approve(
            root,
            args.step,
            approver=args.approver,
            change_id=args.change_id or None,
            transition=bool(args.transition),
        )
        _emit(res, as_json=True)
        return 0

    if sub == "reopen":
        res = dag.reopen(root, args.step, reason=args.reason, change_id=args.change_id or None)
        _emit(res, as_json=True)
        return 0

    if sub == "skip-stage":
        res = dag.skip_stage(root, args.step, change_id=args.change_id, reason=args.reason)
        _emit(res, as_json=True)
        return 0

    if sub == "abandon-change":
        res = dag.abandon_change(root, args.change_id, reason=args.reason)
        _emit(res, as_json=True)
        return 0

    return 2


def _cmd_ir(args: argparse.Namespace) -> int:
    root = _resolve_root(args.root)
    paths.check_toolkit_version(root)
    sub = args.ir_cmd

    if sub == "validate":
        diags = []
        if ir_store.domain_ir_path(root).is_file():
            diags.extend(ir_store.validate_domain_ir(root))
        if ir_store.roadmap_ir_path(root).is_file():
            diags.extend(ir_store.validate_roadmap_ir(root))
        if ir_store.governance_ir_path(root).is_file():
            diags.extend(ir_store.validate_governance_ir(root))
        if args.change_id:
            diags.extend(
                ir_store.validate_change_ir(
                    root,
                    args.change_id,
                    phase=args.phase,
                    has_frontend_ui=ir_store.change_has_frontend_ui(root, args.change_id),
                )
            )
        has_err = any(d.severity == Severity.ERROR for d in diags)
        _emit(
            {"status": "FAIL" if has_err else "PASS", "diagnostics": [d.to_dict() for d in diags]},
            as_json=True,
        )
        return 1 if has_err else 0

    if sub == "query":
        ids = [x.strip() for x in args.ids.split(",") if x.strip()]
        res = ir_store.query_ir_by_ids(root, ids, change_id=args.change_id or None)
        _emit(res, as_json=True)
        return 0

    if sub == "render":
        written = ir_store.render_markdown_views(root, change_id=args.change_id or None)
        _emit({"rendered": written}, as_json=True)
        return 0

    if sub == "scaffold":
        res = ir_store.scaffold_project_artifacts(root, stage=args.stage)
        _emit(res, as_json=True)
        return 0

    return 2


def _cmd_check(args: argparse.Namespace) -> int:
    sub = args.check_cmd
    if sub == "list":
        _emit({"gates": list_registered_gates()}, as_json=True)
        return 0

    root = _resolve_root(args.root)
    paths.check_toolkit_version(root)
    cid = getattr(args, "change_id", None) or None

    if sub == "gate":
        proj = state_store.load_project_state(root) if state_store.has_state(root) else {}
        ctx = RunContext(
            root=root,
            change_id=cid,
            track=str(proj.get("track") or "full"),
            has_frontend_ui=ir_store.change_has_frontend_ui(root, cid),
        )
        rep = run_single_gate(args.gate_id, ctx)
        _emit(rep.to_dict(), as_json=True)
        return 0 if rep.passed else 1

    if sub == "stage":
        spec = load_workflow_spec()
        stage = spec.resolve_stage(args.step)
        proj = state_store.load_project_state(root) if state_store.has_state(root) else {}
        track = str(proj.get("track") or "full")
        if cid and state_store.change_state_path(root, cid).is_file():
            track = str(state_store.load_change_state(root, cid).get("track") or track)
        opts = {"skip_tests": bool(args.skip_tests)}
        if getattr(args, "base_ref", ""):
            opts["base_ref"] = args.base_ref
        ctx = RunContext(
            root=root,
            change_id=cid,
            stage_id=stage.id,
            track=track,
            has_frontend_ui=ir_store.change_has_frontend_ui(root, cid),
            options=opts,
        )
        if not getattr(args, "preview", False) and not bool(args.dry_run) and state_store.has_state(root):
            entry_errors = dag.check_entry(root, stage.id, change_id=cid)
            if entry_errors:
                payload = {
                    "stage_id": stage.id,
                    "change_id": cid,
                    "track": track,
                    "status": "BLOCKED",
                    "entry_errors": entry_errors,
                    "checks": [],
                }
                if args.json:
                    _emit(payload, as_json=True)
                else:
                    print(f"STAGE_CHECK step={stage.id} track={track} status=BLOCKED")
                    for err in entry_errors:
                        print(f"  - [ENTRY_BLOCKED] {err}")
                return 1
        reports = run_stage_gates(ctx, dry_run=bool(args.dry_run))
        summary = summarize_gate_reports(
            reports,
            stage_id=stage.id,
            change_id=cid,
            track=track,
            dry_run=bool(args.dry_run),
        )
        failed = not bool(summary["passed"])
        if args.json:
            payload = {
                "stage_id": stage.id,
                "change_id": cid,
                "track": track,
                "status": summary["status"],
                "checks": [r.to_dict() for r in reports],
            }
            _emit(payload, as_json=True)
        else:
            _print_stage_check_summary(summary)
        return 1 if failed else 0

    return 2


def _cmd_ci_check(args: argparse.Namespace) -> int:
    root = _resolve_root(args.root)
    paths.check_toolkit_version(root)
    errors: list[str] = []
    base_ref = getattr(args, "base_ref", "") or None

    if not state_store.has_state(root):
        errors.append("Missing .digoo/state/project.json")
    else:
        if ir_store.domain_ir_path(root).is_file():
            errors.extend(d.message for d in ir_store.validate_domain_ir(root) if d.severity == Severity.ERROR)
        if ir_store.roadmap_ir_path(root).is_file():
            errors.extend(d.message for d in ir_store.validate_roadmap_ir(root) if d.severity == Severity.ERROR)
        if ir_store.governance_ir_path(root).is_file():
            errors.extend(d.message for d in ir_store.validate_governance_ir(root) if d.severity == Severity.ERROR)
        proj_ci = state_store.load_project_state(root)
        bl_ci = proj_ci.get("baseline") or {}
        pinned_cons_ci = str(bl_ci.get("frozen_constraints_sha256") or "").strip()
        if str(bl_ci.get("status") or "").upper() == "FROZEN" and pinned_cons_ci:
            actual_cons_ci = ir_store.compute_frozen_constraints_sha256(ir_store.load_governance_ir(root))
            if actual_cons_ci != pinned_cons_ci:
                errors.append(
                    "Frozen HARD constraints in .digoo/ir/governance.json drifted outside amend-baseline "
                    f"(expected={pinned_cons_ci[:12]}, actual={(actual_cons_ci or 'empty')[:12]})."
                )

        if args.change_id:
            cid = paths.validate_change_id(args.change_id)
            cdoc = state_store.load_change_state(root, cid)
            if str(cdoc.get("status") or "").upper() == "ABANDONED":
                errors.append(f"Change {cid} is ABANDONED")
            lane = cdoc["lane"]
            if ir_store.change_ir_path(root, cid).is_file():
                completed = set(lane.get("completed_steps") or [])
                phase = "design" if "07-detailed-design" in completed or lane.get("current_step") != "05-feature-spec" else "requirements"
                spec = load_workflow_spec()
                track_spec = spec.track(str(cdoc.get("track") or "full"))
                has_ui = ir_store.change_has_frontend_ui(root, cid)
                errors.extend(
                    d.message
                    for d in ir_store.validate_change_ir(
                        root,
                        cid,
                        phase=phase,
                        ac_budget=track_spec.ac_budget,
                        max_pages=track_spec.max_pages,
                        max_ui_actions=track_spec.max_ui_actions,
                        has_frontend_ui=has_ui,
                        require_prototype_consistency=(
                            has_ui and track_spec.id == "full" and "06-ui-review" in completed
                        ),
                    )
                    if d.severity == Severity.ERROR
                )
            if base_ref:
                errors.extend(
                    d.message
                    for d in check_change_footprint(root, cid, base_ref=base_ref, require_delta_approval=True)
                    if d.severity == Severity.ERROR
                )
            if "09-independent-verify" in (lane.get("completed_steps") or []) or cdoc.get("status") == "ACCEPTED":
                ctrack = str(cdoc.get("track") or "full")
                has_ui = ir_store.change_has_frontend_ui(root, cid)
                has_api = ir_store.change_has_api(root, cid)
                ci_opts = {"base_ref": base_ref} if base_ref else {}
                ctx09 = RunContext(
                    root=root,
                    change_id=cid,
                    stage_id="09-independent-verify",
                    track=ctrack,
                    has_frontend_ui=has_ui,
                    options=ci_opts,
                )
                gates_to_run = ["independent-verification", "test-evidence-integrity"]
                if has_ui:
                    gates_to_run.extend(["ui-wiring", "visual-advisory"])
                if has_api:
                    gates_to_run.extend(["backend-wiring", "field-consistency-code"])
                for gid in gates_to_run:
                    rep = run_single_gate(gid, ctx09)
                    errors.extend(d.message for d in rep.diagnostics if d.severity == Severity.ERROR)

            overlaps = check_slice_overlap(root, focus_change_id=cid)
            if overlaps and args.strict_overlap:
                errors.extend(d.message for d in overlaps)
        elif args.strict_overlap:
            overlaps = check_slice_overlap(root)
            errors.extend(d.message for d in overlaps)

    payload = {"status": "FAIL" if errors else "PASS", "errors": errors}
    _emit(payload, as_json=True)
    return 1 if errors else 0


def _cmd_guard(args: argparse.Namespace, *, stdin_text: str | None = None) -> int:
    raw = stdin_text if stdin_text is not None else sys.stdin.read()
    if not raw or not raw.strip():
        return 0
    try:
        payload = json.loads(raw)
    except Exception:
        return 0
    if not isinstance(payload, dict):
        return 0

    target, payload_cwd = guard.extract_hook_target(payload, args.adapter)
    if not target:
        return 0
    root = paths.project_root(explicit=args.root, cwd=Path(payload_cwd) if payload_cwd else None)
    content = guard.extract_hook_content(payload, target, root)
    decision = guard.evaluate_write(root, target, content=content)
    if not decision.allowed:
        print(guard.format_hook_response(decision, args.adapter))
    return 0


def _cmd_plugin(args: argparse.Namespace) -> int:
    sub = args.plugin_cmd
    if sub == "status":
        _emit(status_plugins(), as_json=True)
        return 0
    if sub == "build":
        out_root = Path(args.out).resolve()
        selected = list(TARGETS) if args.all else [t.strip() for t in (args.targets or "").split(",") if t.strip()]
        if not selected:
            selected = list(TARGETS)
        built = {t: build_target(t, out_root / t, lang=args.lang) for t in selected}
        _emit({"out": str(out_root), "targets": built}, as_json=True)
        return 0
    if sub == "install":
        selected = list(TARGETS) if args.all else [t.strip() for t in (args.targets or "").split(",") if t.strip()]
        if not selected:
            raise DigooError("Specify --all or --targets <csv>")
        res = install_plugins(selected, lang=args.lang)
        _emit({"installed": res, "version": __version__}, as_json=True)
        return 0
    if sub == "uninstall":
        selected = list(TARGETS) if args.all else [t.strip() for t in (args.targets or "").split(",") if t.strip()]
        if not selected:
            raise DigooError("Specify --all or --targets <csv>")
        res = uninstall_plugins(selected)
        _emit({"uninstalled": res}, as_json=True)
        return 0
    return 2


def _cmd_migrate(args: argparse.Namespace) -> int:
    root = _resolve_root(args.root)
    res = migrate.migrate_from_v3(root, dry_run=bool(args.dry_run))
    _emit(res, as_json=True)
    return 0


def _cmd_worktree(args: argparse.Namespace) -> int:
    root = _resolve_root(args.root)
    if args.wt_cmd == "add":
        res = worktree.worktree_add(
            root,
            args.change_id,
            target_dir=Path(args.path) if args.path else None,
            branch=args.branch or None,
        )
        _emit(res, as_json=True)
        return 0
    if args.wt_cmd == "list":
        _emit({"worktrees": worktree.worktree_list(root)}, as_json=True)
        return 0
    if args.wt_cmd == "remove":
        res = worktree.worktree_remove(root, args.change_id, force=bool(args.force))
        _emit(res, as_json=True)
        return 0
    return 2


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="digoo",
        description=f"Digoo v{__version__} — Spec-driven, MCP-native AI R&D workflow governance engine.",
    )
    sub = p.add_subparsers(dest="cmd")

    sub.add_parser("version", help="Show version and SSOT spec info")

    p_init = sub.add_parser("init", help="Initialize a clean v4 split-state project")
    p_init.add_argument("--project", default=".")
    p_init.add_argument("--name", default="PENDING")
    p_init.add_argument("--track", choices=("full", "standard", "micro"), default="full")
    p_init.add_argument("--lang", choices=("en", "zh"), default="en")
    p_init.add_argument("--approval-policy", choices=("standard", "auto-low-risk"), default=None)
    p_init.add_argument("--json", action="store_true")

    p_doc = sub.add_parser("doctor", help="Inspect runtime, project state, IR, plugins, and toolchain health")
    p_doc.add_argument("--root", default=None)
    p_doc.add_argument("--json", action="store_true")

    p_spec = sub.add_parser("spec", help="Inspect or validate the single-source workflow specification")
    sp_spec = p_spec.add_subparsers(dest="spec_cmd")
    sp_spec.add_parser("overview")
    sp_spec.add_parser("validate")

    p_ns = sub.add_parser("next-step", help="Show the single safe next runnable stage")
    p_ns.add_argument("--root", default=None)
    p_ns.add_argument("--json", action="store_true")

    p_ctx = sub.add_parser("context", help="Load minimal stage context bundle and optional IR slice")
    p_ctx.add_argument("--stage", required=True)
    p_ctx.add_argument("--change-id", default="")
    p_ctx.add_argument("--extract-ids", default="")
    p_ctx.add_argument("--page-id", default="", help="Optional PAGE-00N filter to keep Stage 07-09 context lean")
    p_ctx.add_argument("--journey-id", default="", help="Optional JRN-00N filter to scope pages/actions/prototype slice")
    p_ctx.add_argument("--op-id", default="", help="Optional OpenAPI operationId filter for backend/full-stack task slicing")
    p_ctx.add_argument("--ac-id", default="", help="Optional AC-00N filter to slice linked actions, APIs, and test cases")
    p_ctx.add_argument("--root", default=None)
    p_ctx.add_argument("--json", action="store_true")

    p_wf = sub.add_parser("workflow", help="Manage DAG state machine transitions and approvals")
    p_wf.add_argument("--root", default=None)
    sp_wf = p_wf.add_subparsers(dest="wf_cmd")

    sp_wf.add_parser("status")

    w_ds = sp_wf.add_parser("set-design-source")
    w_ds.add_argument("--change-id", required=True)
    w_ds.add_argument("--mode", required=True, help="user-provided | generated")
    w_ds.add_argument("--generator", default="", help="Required when --mode=generated: mcp | html")
    w_ds.add_argument("--mcp-server", default="", help="Required when --generator=mcp: MCP server/tool name")
    w_ds.add_argument("--reference", default="", help="Prototype file path, URL, or design frame ID (required for Stage 06)")

    sp_wf.add_parser("freeze-baseline")

    w_sp = sp_wf.add_parser("set-policy", help="Set project approval_policy (`standard` | `auto-low-risk`)")
    w_sp.add_argument("--policy", choices=("standard", "auto-low-risk"), required=True)

    w_am = sp_wf.add_parser("amend-baseline", help="Enter or finish controlled UNDER_AMENDMENT baseline write-back")
    w_am.add_argument("--action", choices=("start", "finish"), required=True)
    w_am.add_argument("--reason", default="")
    w_am.add_argument("--approver", default="")
    w_am.add_argument("--summary", default="")
    w_am.add_argument("--change-id", default="")
    w_am.add_argument(
        "--allowed-file",
        action="append",
        default=[],
        help="Optional project-relative file/prefix allowed during UNDER_AMENDMENT (repeatable).",
    )

    w_rm = sp_wf.add_parser("append-roadmap", help="Append a new Change node to roadmap.json without reopening Stage 04")
    w_rm.add_argument("--approver", required=True)
    w_rm.add_argument("--file", default="")
    w_rm.add_argument("--id", default="")
    w_rm.add_argument("--title", default="")
    w_rm.add_argument("--milestone", default="")
    w_rm.add_argument("--track", choices=("full", "standard", "micro"), default="full")
    w_rm.add_argument("--deps", default="")
    w_rm.add_argument("--platforms", default="")
    w_rm.add_argument("--has-frontend-ui", choices=("true", "false"), default=None)

    w_dsnap = sp_wf.add_parser("diff-snapshot", help="Compute deterministic diff_sha256 for Stage 08 -> 09 pinning")
    w_dsnap.add_argument("--change-id", default="")
    w_dsnap.add_argument("--base-ref", default="")

    w_pbe = sp_wf.add_parser(
        "prepare-builder-evidence",
        help="Auto-populate builder-verification.json from test-execution-receipt.json and live diff_sha256",
    )
    w_pbe.add_argument("--change-id", required=True)
    w_pbe.add_argument("--builder", required=True, help="Builder identity string")
    w_pbe.add_argument("--smoke-evidence", default="", help="Optional JSON object string for smoke_evidence")
    w_pbe.add_argument("--base-ref", default="")

    w_pve = sp_wf.add_parser(
        "prepare-verifier-evidence",
        help="Auto-populate independent-verification.json from independent-test-receipt.json, live diff_sha256, and Change IR skeletons",
    )
    w_pve.add_argument("--change-id", required=True)
    w_pve.add_argument("--reviewer", required=True, help="Independent reviewer identity (must differ from builder)")
    w_pve.add_argument("--mode", default="", help="Optional verification_env.mode (real|local-live|staging|sandbox|production-canary)")
    w_pve.add_argument("--target", default="", help="Optional verification_env.target URL/environment")
    w_pve.add_argument("--base-ref", default="")

    w_tx = sp_wf.add_parser("transition", help="Advance a stage previously approved with --no-transition")
    w_tx.add_argument("--step", required=True)
    w_tx.add_argument("--change-id", default="")

    w_sc = sp_wf.add_parser("start-change")
    w_sc.add_argument("--change-id", required=True)
    w_sc.add_argument("--track", choices=("full", "standard", "micro"), default="")

    w_ce = sp_wf.add_parser("check-entry")
    w_ce.add_argument("--step", required=True)
    w_ce.add_argument("--change-id", default="")

    w_fs = sp_wf.add_parser("finish-stage")
    w_fs.add_argument("--step", required=True)
    w_fs.add_argument("--change-id", default="")
    w_fs.add_argument("--summary", required=True)
    w_fs.add_argument("--reviewer-focus", default="", help="Concise reviewer focus points written directly into handoff/review packet")
    w_fs.add_argument("--base-ref", default="")
    w_fs.add_argument("--rerun", action="store_true", help="Force re-running quality-tests instead of reusing a matching PASS receipt")

    w_ap = sp_wf.add_parser("approve")
    w_ap.add_argument("--step", required=True)
    w_ap.add_argument("--change-id", default="")
    w_ap.add_argument("--approver", required=True)
    w_ap.add_argument("--transition", action="store_true", default=True)
    w_ap.add_argument("--no-transition", dest="transition", action="store_false")

    w_ro = sp_wf.add_parser("reopen")
    w_ro.add_argument("--step", required=True)
    w_ro.add_argument("--change-id", default="")
    w_ro.add_argument("--reason", required=True)

    w_sk = sp_wf.add_parser("skip-stage")
    w_sk.add_argument("--step", required=True)
    w_sk.add_argument("--change-id", required=True)
    w_sk.add_argument("--reason", required=True)

    w_ab = sp_wf.add_parser("abandon-change")
    w_ab.add_argument("--change-id", required=True)
    w_ab.add_argument("--reason", required=True)

    p_ir = sub.add_parser("ir", help="Validate, precision-query, or render Canonical IR")
    p_ir.add_argument("--root", default=None)
    sp_ir = p_ir.add_subparsers(dest="ir_cmd")
    ir_val = sp_ir.add_parser("validate")
    ir_val.add_argument("--change-id", default="")
    ir_val.add_argument("--phase", choices=("requirements", "design"), default="design")
    ir_q = sp_ir.add_parser("query")
    ir_q.add_argument("--ids", required=True)
    ir_q.add_argument("--change-id", default="")
    ir_r = sp_ir.add_parser("render")
    ir_r.add_argument("--change-id", default="")
    ir_sc = sp_ir.add_parser("scaffold", help="Create non-destructive starter IR templates for Stages 02-04")
    ir_sc.add_argument("--stage", default="all", help="02 | 03 | 04 | all")

    p_chk = sub.add_parser("check", help="Run declarative stage gates or individual gates in-process")
    p_chk.add_argument("--root", default=None)
    sp_chk = p_chk.add_subparsers(dest="check_cmd")
    sp_chk.add_parser("list")
    ck_st = sp_chk.add_parser("stage")
    ck_st.add_argument("--step", required=True)
    ck_st.add_argument("--change-id", default="")
    ck_st.add_argument("--dry-run", action="store_true")
    ck_st.add_argument("--skip-tests", action="store_true")
    ck_st.add_argument("--preview", action="store_true", help="Skip stage entry check (preview gates only)")
    ck_st.add_argument("--base-ref", default="")
    ck_st.add_argument("--json", action="store_true")
    ck_gt = sp_chk.add_parser("gate")
    ck_gt.add_argument("gate_id")
    ck_gt.add_argument("--change-id", default="")

    p_ci = sub.add_parser("ci-check", help="Fail-closed CI verification for repo and optional Change PR")
    p_ci.add_argument("--root", default=None)
    p_ci.add_argument("--change-id", default="")
    p_ci.add_argument("--base-ref", default="")
    p_ci.add_argument("--strict-overlap", action="store_true")

    p_gd = sub.add_parser("guard", help="Multi-agent PreToolUse stage-boundary write guard")
    p_gd.add_argument("--adapter", choices=guard.ADAPTERS, default="claude-code")
    p_gd.add_argument("--root", default=None)

    p_mcp = sub.add_parser("mcp", help="Run pure-stdlib JSON-RPC 2.0 stdio MCP server")
    p_mcp.add_argument("--root", default=None)

    p_pl = sub.add_parser("plugin", help="Generate/install/inspect/uninstall 7-agent thin plugins on demand")
    sp_pl = p_pl.add_subparsers(dest="plugin_cmd")
    sp_pl.add_parser("status")
    for name in ("install", "build"):
        sp = sp_pl.add_parser(name)
        sp.add_argument("--all", action="store_true")
        sp.add_argument("--targets", default="")
        sp.add_argument("--lang", choices=("en", "zh"), default="en")
        if name == "build":
            sp.add_argument("--out", default="dist/plugins")
    pl_un = sp_pl.add_parser("uninstall")
    pl_un.add_argument("--all", action="store_true")
    pl_un.add_argument("--targets", default="")

    p_mig = sub.add_parser("migrate-from-v3", help="Safely migrate a Digoo v3 project state to v4 Schema 4.0")
    p_mig.add_argument("--root", default=None)
    p_mig.add_argument("--dry-run", action="store_true")

    p_wt = sub.add_parser("worktree", help="Manage isolated git worktrees for parallel Changes")
    p_wt.add_argument("--root", default=None)
    sp_wt = p_wt.add_subparsers(dest="wt_cmd")
    wt_a = sp_wt.add_parser("add")
    wt_a.add_argument("change_id")
    wt_a.add_argument("--path", default="")
    wt_a.add_argument("--branch", default="")
    sp_wt.add_parser("list")
    wt_r = sp_wt.add_parser("remove")
    wt_r.add_argument("change_id")
    wt_r.add_argument("--force", action="store_true")

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.cmd:
        parser.print_help()
        return 0
    try:
        if args.cmd == "version":
            spec = load_workflow_spec()
            print(f"digoo {__version__} (spec v{spec.spec_version}, sha256:{spec.raw_sha256[:12]})")
            return 0
        if args.cmd == "init":
            return _cmd_init(args)
        if args.cmd == "doctor":
            return _cmd_doctor(args)
        if args.cmd == "spec":
            return _cmd_spec(args)
        if args.cmd == "next-step":
            return _cmd_next_step(args)
        if args.cmd == "context":
            return _cmd_context(args)
        if args.cmd == "workflow":
            return _cmd_workflow(args)
        if args.cmd == "ir":
            return _cmd_ir(args)
        if args.cmd == "check":
            return _cmd_check(args)
        if args.cmd == "ci-check":
            return _cmd_ci_check(args)
        if args.cmd == "guard":
            return _cmd_guard(args)
        if args.cmd == "mcp":
            return serve_stdio(_resolve_root(args.root))
        if args.cmd == "plugin":
            return _cmd_plugin(args)
        if args.cmd == "migrate-from-v3":
            return _cmd_migrate(args)
        if args.cmd == "worktree":
            return _cmd_worktree(args)
        parser.print_help()
        return 2
    except (DigooError, ValueError, RuntimeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
