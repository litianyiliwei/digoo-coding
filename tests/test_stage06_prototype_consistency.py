"""Tests for Stage 06 prototype-vs-requirements reconciliation and item-by-item user confirmation."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from conftest import (
    sample_baseline_manifest,
    sample_change_ir,
    sample_domain_ir,
    sample_prototype_consistency_review,
    sample_roadmap_ir,
    write_json,
    write_text,
)
from digoo.cli.init_cmd import init_project
from digoo.cli.main import main as cli_main
from digoo.domain import GateStatus, RunContext, TransitionError
from digoo.engine import context as ctx_engine
from digoo.engine import dag, guard
from digoo.gates import run_single_gate
from digoo.spec import load_workflow_spec
from digoo.storage import ir_store


def _advance_full_to_stage06(tmp_path: Path, cid: str = "order-crud") -> None:
    init_project(tmp_path, project_name="ProtoReconcileDemo", track="full")
    write_text(tmp_path / "docs/project/toolchain-report.md", "# Toolchain\nPython 3.11\n")
    dag.finish_stage(tmp_path, "01", summary="ok")
    dag.approve(tmp_path, "01", approver="alice", transition=True)

    write_json(ir_store.domain_ir_path(tmp_path), sample_domain_ir())
    ir_store.render_markdown_views(tmp_path)
    dag.finish_stage(tmp_path, "02", summary="ok")
    dag.approve(tmp_path, "02", approver="alice", transition=True)

    write_text(tmp_path / "docs/architecture/architecture.md", "# Arch\nModular monolith.\n")
    write_json(tmp_path / "docs/architecture/baseline-manifest.json", sample_baseline_manifest())
    dag.finish_stage(tmp_path, "03", summary="ok")
    dag.approve(tmp_path, "03", approver="alice", transition=True)

    write_json(ir_store.roadmap_ir_path(tmp_path), sample_roadmap_ir())
    ir_store.render_markdown_views(tmp_path)
    dag.finish_stage(tmp_path, "04", summary="ok")
    dag.approve(tmp_path, "04", approver="alice", transition=True)

    dag.start_change(tmp_path, cid)
    ch = sample_change_ir(cid, has_frontend_ui=True)
    # Stage 05 MUST NOT require prototype_consistency_review yet
    del ch["prototype_consistency_review"]
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)
    ir_store.render_markdown_views(tmp_path, change_id=cid)
    dag.finish_stage(tmp_path, "05", change_id=cid, summary="Stage 05 requirements approved")
    res05 = dag.approve(tmp_path, "05", change_id=cid, approver="alice", transition=True)
    assert res05["current_step"] == "06-ui-review"


def test_workflow_spec_declares_stage06_reconciliation_inputs_and_guidance() -> None:
    spec = load_workflow_spec()
    s06 = spec.stages_by_id["06-ui-review"]

    input_paths = {i.path for i in s06.inputs}
    assert ".digoo/ir/domain.json" in input_paths
    assert "docs/product/requirements.md" in input_paths
    assert "external:prototype-consistency-confirmation" in input_paths
    assert any("grouped numbered checklist" in g.lower() for g in s06.guidance)
    assert any("prototype_consistency_review" in g for g in s06.guidance)
    assert spec.validate_io_closure() == []


def test_validate_prototype_consistency_review_unit_rules(tmp_path: Path) -> None:
    cid = "order-crud"
    rel = f".digoo/ir/changes/{cid}.json"
    proto_rel = f"changes/{cid}/design/prototype.html"
    write_text(tmp_path / proto_rel, "<html><body><form><textarea name='memo'></textarea></form></body></html>\n")
    write_json(tmp_path / rel, sample_change_ir(cid, has_frontend_ui=True))
    write_text(tmp_path / f"changes/{cid}/design/ui-audit.md", "# Audit\nPAGE-001\n")

    # Missing / format / placeholder checks
    assert "PROTO_CONSISTENCY_MISSING" in {
        d.code for d in ir_store.validate_prototype_consistency_review(None, rel=rel, required=True)
    }
    assert ir_store.validate_prototype_consistency_review(None, rel=rel, required=False) == []
    assert "PROTO_CONSISTENCY_FORMAT" in {
        d.code for d in ir_store.validate_prototype_consistency_review("CONSISTENT", rel=rel, required=True)
    }

    bad_top = {
        "status": "INCONSISTENT",
        "checked_against": [],
        "summary": "",
        "checked_dimensions": [""],
    }
    top_codes = {d.code for d in ir_store.validate_prototype_consistency_review(bad_top, rel=rel, required=True)}
    assert {
        "PROTO_CONSISTENCY_NOT_CONSISTENT",
        "PROTO_CONSISTENCY_SUMMARY_MISSING",
        "PROTO_CONSISTENCY_SOURCES_MISSING",
        "PROTO_CONSISTENCY_FIELD_INVALID",
        "PROTO_CONSISTENCY_DISCREPANCIES_INVALID",
    } <= top_codes

    placeholder_doc = sample_prototype_consistency_review(cid)
    placeholder_doc["summary"] = "TODO verify after Stage 07"
    assert "IR_PLACEHOLDER" in {
        d.code for d in ir_store.validate_prototype_consistency_review(placeholder_doc, rel=rel, required=True)
    }

    # Zero-discrepancy CONSISTENT passes cleanly
    assert (
        ir_store.validate_prototype_consistency_review(
            sample_prototype_consistency_review(cid), rel=rel, root=tmp_path, change_id=cid, required=True
        )
        == []
    )

    # Discrepancy validation: rejects unconfirmed, deferred/waived, unresolved, missing/unsafe/mismatched artifacts
    ds = {"mode": "generated", "generator": "html", "reference": proto_rel}
    bad_items = {
        "status": "CONSISTENT",
        "checked_against": [rel],
        "summary": "Tried to bypass unresolved items.",
        "discrepancies": [
            "not-an-object",
            {
                "id": "DIFF-001",
                "dimension": "",
                "requirement_desc": "",
                "prototype_desc": "Missing memo input",
                "question": "Add memo?",
                "user_answer": "",
                "resolution": "DEFER",
                "modified_artifacts": [],
                "status": "OPEN",
            },
            {
                "id": "DIFF-001",  # duplicate id
                "requirement_desc": "DO-001 requires memo",
                "prototype_desc": "No memo field",
                "question": "Update prototype?",
                "user_answer": "Yes, update prototype.",
                "resolution": "UPDATE_PROTOTYPE",
                "modified_artifacts": [f"changes/{cid}/design/ui-audit.md"],  # audit alone does not update prototype!
                "status": "RESOLVED",
            },
            {
                "id": "DIFF-002",
                "requirement_desc": "AC-001 single step",
                "prototype_desc": "Two step dialog",
                "question": "Update requirements?",
                "answer": "Yes, update requirements.",  # alias `answer` accepted
                "resolution": "UPDATE_REQUIREMENTS",
                "modified_artifacts": [proto_rel],  # wrong side: missing Canonical IR!
                "status": "RESOLVED",
            },
            {
                "id": "DIFF-003",
                "requirement_desc": "Role check",
                "prototype_desc": "Extra export button",
                "question": "Fix both?",
                "user_answer": "Update both.",
                "resolution": "UPDATE_BOTH",
                "modified_artifacts": ["../escape.html", f"changes/{cid}/design/missing.html"],
                "status": "RESOLVED",
            },
        ],
    }
    codes = {
        d.code
        for d in ir_store.validate_prototype_consistency_review(
            bad_items, rel=rel, root=tmp_path, change_id=cid, design_source=ds, required=True
        )
    }
    assert {
        "PROTO_DISCREPANCY_FORMAT",
        "PROTO_DISCREPANCY_ID",
        "PROTO_DISCREPANCY_FIELD_INVALID",
        "PROTO_DISCREPANCY_DESC_MISSING",
        "PROTO_DISCREPANCY_UNCONFIRMED",
        "PROTO_DISCREPANCY_RESOLUTION_INVALID",
        "PROTO_DISCREPANCY_UNRESOLVED",
        "PROTO_DISCREPANCY_ARTIFACTS_MISSING",
        "PROTO_DISCREPANCY_PROTO_ARTIFACT_MISSING",
        "PROTO_DISCREPANCY_REQ_ARTIFACT_MISSING",
        "PROTO_DISCREPANCY_ARTIFACT_UNSAFE",
        "PROTO_DISCREPANCY_ARTIFACT_NOT_FOUND",
    } <= codes

    # Valid UPDATE_PROTOTYPE (with #anchor), UPDATE_PROTOTYPE (external URI), UPDATE_REQUIREMENTS, and UPDATE_BOTH pass
    valid_items = {
        "status": "CONSISTENT",
        "checked_against": [rel, f"changes/{cid}/proposal.md"],
        "summary": "Confirmed and resolved all 3 discrepancies one by one with user.",
        "discrepancies": [
            {
                "id": "DIFF-001",
                "dimension": "fields-and-data",
                "requirement_ref": "DO-001",
                "prototype_ref": f"{proto_rel}#memo",
                "requirement_desc": "DO-001 requires optional memo field.",
                "prototype_desc": "Prototype omitted memo field.",
                "question": "Add memo input to prototype or remove from DO-001?",
                "user_answer": "Add optional memo input to prototype.",
                "resolution": "UPDATE_PROTOTYPE",
                "modified_artifacts": [f"{proto_rel}#memo", f"changes/{cid}/design/ui-audit.md"],
                "status": "RESOLVED",
            },
            {
                "id": "DIFF-002",
                "dimension": "flows-and-actions",
                "requirement_ref": "AC-001",
                "requirement_desc": "Single-step submit without confirmation dialog.",
                "prototype_desc": "Prototype adds confirmation summary modal.",
                "question": "Keep confirmation modal and update AC-001, or remove modal?",
                "user_answer": "Keep confirmation modal and update Change IR AC-001.",
                "resolution": "UPDATE_REQUIREMENTS",
                "modified_artifacts": [rel],
                "status": "RESOLVED",
            },
            {
                "id": "DIFF-003",
                "dimension": "states-and-copy",
                "requirement_desc": "Empty state copy says 'No orders'.",
                "prototype_desc": "Empty state shows CTA 'Import CSV'.",
                "question": "Remove out-of-scope CSV CTA and align empty copy?",
                "user_answer": "Update external prototype and refine AC copy in Change IR.",
                "resolution": "UPDATE_BOTH",
                "modified_artifacts": ["mcp://file/orders#empty", rel],
                "status": "RESOLVED",
            },
        ],
    }
    assert (
        ir_store.validate_prototype_consistency_review(
            valid_items, rel=rel, root=tmp_path, change_id=cid, design_source=ds, required=True
        )
        == []
    )


def test_stage06_blocks_finish_until_discrepancies_confirmed_modified_and_consistent(tmp_path: Path, capsys) -> None:
    cid = "order-crud"
    _advance_full_to_stage06(tmp_path, cid)

    proto_rel = f"changes/{cid}/design/prototype.html"
    audit_rel = f"changes/{cid}/design/ui-audit.md"
    ir_rel = f".digoo/ir/changes/{cid}.json"
    prop_rel = f"changes/{cid}/proposal.md"

    write_text(tmp_path / proto_rel, "<html><body><form id='orders'><input name='crop_name'/></form></body></html>\n")
    write_text(
        tmp_path / audit_rel,
        "# UI Audit\n\n- PAGE-001\n\n## Requirements-UI Consistency Check\nChecking discrepancies.\n",
    )
    dag.set_design_source(tmp_path, cid, mode="generated", generator="html", reference=proto_rel)

    # 1. After prototype is created, Stage 06 preflight warns that reconciliation is incomplete,
    #    and finish_stage("06") is blocked!
    ctx06_before = ctx_engine.build_stage_context(tmp_path, "06", change_id=cid)
    assert "prototype_consistency_review" in ctx06_before["preflight_warning"]
    assert "grouped numbered checklist" in ctx06_before["preflight_warning"]
    with pytest.raises(TransitionError, match="ui-design-audit"):
        dag.finish_stage(tmp_path, "06", change_id=cid, summary="Try closing before checking consistency")

    # 2. Recording INCONSISTENT with open discrepancies still blocks Stage 06 and surfaces open IDs in preflight
    ch = json.loads(ir_store.change_ir_path(tmp_path, cid).read_text(encoding="utf-8"))
    ch["prototype_consistency_review"] = {
        "status": "INCONSISTENT",
        "checked_against": [ir_rel, prop_rel, ".digoo/ir/domain.json"],
        "summary": "Found 2 discrepancies; confirming item by item with user.",
        "discrepancies": [
            {
                "id": "DIFF-001",
                "dimension": "fields-and-data",
                "requirement_desc": "DO-001 includes optional memo field.",
                "prototype_desc": "Prototype omits memo field.",
                "question": "Should we add memo field to prototype or remove from requirements?",
                "user_answer": "",
                "resolution": "UPDATE_PROTOTYPE",
                "modified_artifacts": [],
                "status": "OPEN",
            },
            {
                "id": "DIFF-002",
                "dimension": "acceptance-criteria",
                "requirement_desc": "Only AC-001 is defined.",
                "prototype_desc": "Prototype includes inline status badge after save.",
                "question": "Keep status badge in prototype and add AC-002?",
                "user_answer": "",
                "resolution": "UPDATE_REQUIREMENTS",
                "modified_artifacts": [],
                "status": "OPEN",
            },
        ],
    }
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)

    ctx06_open = ctx_engine.build_stage_context(tmp_path, "06", change_id=cid)
    assert "DIFF-001" in ctx06_open["preflight_warning"]
    assert "DIFF-002" in ctx06_open["preflight_warning"]
    with pytest.raises(TransitionError, match="ui-design-audit"):
        dag.finish_stage(tmp_path, "06", change_id=cid, summary="Still inconsistent")

    # 3. Guard allows updating BOTH prototype.html and mutable Stage 05 Change IR / proposal.md during Stage 06,
    #    while continuing to block premature future Stage 07 design.md writes.
    assert guard.evaluate_write(tmp_path, proto_rel).allowed is True
    assert guard.evaluate_write(tmp_path, ir_rel).allowed is True
    assert guard.evaluate_write(tmp_path, prop_rel).allowed is True
    assert guard.evaluate_write(tmp_path, f"changes/{cid}/design.md").allowed is False

    # 4. User confirms DIFF-001 (modify prototype) and DIFF-002 (update requirements -> add AC-002).
    #    First test: updating Change IR with AC-002 WITHOUT running `digoo ir render` catches stale proposal.md!
    write_text(
        tmp_path / proto_rel,
        "<html><body><form id='orders'><input name='crop_name'/><textarea name='memo'></textarea><span class='status'>SAVED</span></form></body></html>\n",
    )
    ch["acceptance_criteria"].append({"id": "AC-002", "description": "Order displays SAVED status badge after creation."})
    ch["test_cases"][0]["ac_ids"] = ["AC-001", "AC-002"]
    ch["prototype_consistency_review"] = {
        "status": "CONSISTENT",
        "checked_against": [ir_rel, prop_rel, ".digoo/ir/domain.json"],
        "summary": "Confirmed 2 discrepancies one by one with user, modified prototype and requirements, and verified full consistency.",
        "discrepancies": [
            {
                "id": "DIFF-001",
                "dimension": "fields-and-data",
                "requirement_ref": "DO-001",
                "prototype_ref": f"{proto_rel}#orders",
                "requirement_desc": "DO-001 includes optional memo field.",
                "prototype_desc": "Prototype omitted memo field.",
                "question": "Add memo textarea to prototype or remove memo from requirements?",
                "user_answer": "Add optional memo textarea to prototype.",
                "resolution": "UPDATE_PROTOTYPE",
                "modified_artifacts": [proto_rel, audit_rel],
                "status": "RESOLVED",
            },
            {
                "id": "DIFF-002",
                "dimension": "acceptance-criteria",
                "requirement_ref": "AC-002",
                "prototype_ref": f"{proto_rel}#orders",
                "requirement_desc": "Requirements did not mention inline status badge.",
                "prototype_desc": "Prototype displays SAVED status badge after creation.",
                "question": "Keep status badge and add AC-002 to requirements, or remove from prototype?",
                "user_answer": "Keep status badge and add AC-002 to requirements.",
                "resolution": "UPDATE_REQUIREMENTS",
                "modified_artifacts": [ir_rel, prop_rel],
                "status": "RESOLVED",
            },
        ],
    }
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)

    ctx06_gate = RunContext(root=tmp_path, change_id=cid, stage_id="06-ui-review", track="full", has_frontend_ui=True)
    r_stale = run_single_gate("ui-design-audit", ctx06_gate)
    assert r_stale.status == GateStatus.FAIL
    assert "PROTO_CONSISTENCY_PROPOSAL_STALE" in {d.code for d in r_stale.diagnostics}

    # Also catches broken requirement edits (e.g. invalid DO ref introduced while updating requirements)
    ch["data_object_refs"] = ["DO-999"]
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)
    r_bad_req = run_single_gate("ui-design-audit", ctx06_gate)
    assert "IR_CHANGE_DO_REF" in {d.code for d in r_bad_req.diagnostics}
    ch["data_object_refs"] = ["DO-001"]
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)

    # 5. Render proposal.md so Change IR and proposal.md are in sync -> also verify editing an existing
    #    AC description without re-rendering triggers PROTO_CONSISTENCY_PROPOSAL_STALE
    rendered = ir_store.render_markdown_views(tmp_path, change_id=cid)
    assert prop_rel in rendered
    assert f"changes/{cid}/design.md" not in rendered  # still guarded in Stage 06!
    assert "AC-002" in (tmp_path / prop_rel).read_text(encoding="utf-8")

    ch["acceptance_criteria"][0]["description"] = "Admin creates an order with optional memo and sees it persisted after reload."
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)
    r_desc_stale = run_single_gate("ui-design-audit", ctx06_gate)
    assert r_desc_stale.status == GateStatus.FAIL
    assert "PROTO_CONSISTENCY_PROPOSAL_STALE" in {d.code for d in r_desc_stale.diagnostics}

    ir_store.render_markdown_views(tmp_path, change_id=cid)
    assert "preflight_warning" not in ctx_engine.build_stage_context(tmp_path, "06", change_id=cid)
    assert run_single_gate("ui-design-audit", ctx06_gate).status == GateStatus.PASS

    # IR ID slicing also finds DIFF-001 and DIFF-002
    qres = ir_store.query_ir_by_ids(tmp_path, ["DIFF-001", "DIFF-002"], change_id=cid)
    assert set(qres["matched"]) == {"DIFF-001", "DIFF-002"}

    res06 = dag.finish_stage(tmp_path, "06", change_id=cid, summary="Prototype & requirements fully aligned")
    handoff06 = (tmp_path / res06["handoff_report"]).read_text(encoding="utf-8")
    assert "## Prototype-Requirements Consistency Review" in handoff06
    assert "DIFF-001" in handoff06 and "UPDATE_PROTOTYPE" in handoff06
    assert "DIFF-002" in handoff06 and "UPDATE_REQUIREMENTS" in handoff06
    assert "`CONSISTENT`" in handoff06

    res06_app = dag.approve(tmp_path, "06", change_id=cid, approver="alice", transition=True)
    assert res06_app["current_step"] == "07-detailed-design"

    # 6. Stage 07 design.md renders reconciliation log and Stage 07/ci-check enforce consistency on full UI track
    ir_store.render_markdown_views(tmp_path, change_id=cid)
    design_md = (tmp_path / f"changes/{cid}/design.md").read_text(encoding="utf-8")
    assert "Prototype-Requirements Consistency" in design_md
    assert "### Prototype-Requirements Reconciliation Log" in design_md
    assert "DIFF-001" in design_md and "DIFF-002" in design_md

    # Removing prototype_consistency_review fails Stage 07 change-contract AND ci-check on full UI track
    del ch["prototype_consistency_review"]
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)
    r07 = run_single_gate(
        "change-contract",
        RunContext(root=tmp_path, change_id=cid, stage_id="07-detailed-design", track="full", has_frontend_ui=True),
    )
    assert r07.status == GateStatus.FAIL
    assert "PROTO_CONSISTENCY_MISSING" in {d.code for d in r07.diagnostics}

    rc_ci = cli_main(["ci-check", "--root", str(tmp_path), "--change-id", cid])
    assert rc_ci == 1
    assert "prototype_consistency_review" in capsys.readouterr().out


def test_standard_track_ui_change_does_not_require_stage06_prototype_consistency(tmp_path: Path) -> None:
    cid = "std-ui"
    init_project(tmp_path, project_name="StdUi", track="standard")
    ch = sample_change_ir(cid, has_frontend_ui=True)
    ch["track"] = "standard"
    del ch["prototype_consistency_review"]
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)
    write_text(tmp_path / f"changes/{cid}/design.md", "# Detailed Design\nReady.\n")

    r07_std = run_single_gate(
        "change-contract",
        RunContext(root=tmp_path, change_id=cid, stage_id="07-detailed-design", track="standard", has_frontend_ui=True),
    )
    assert r07_std.status == GateStatus.PASS
