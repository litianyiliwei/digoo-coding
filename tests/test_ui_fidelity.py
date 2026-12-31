"""Tests for v4.4.0 prototype fidelity closure (Stage 06 -> 07 -> 08 -> 09)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from conftest import sample_change_ir, write_json, write_text
from digoo.cli.init_cmd import init_project
from digoo.domain import GateStatus, RunContext, TransitionError
from digoo.engine import context as ctx_engine
from digoo.engine import dag, guard
from digoo.gates.registry import run_single_gate
from digoo.spec import load_workflow_spec
from digoo.storage import ir_store, state_store


def _setup_full_ui_change(tmp_path: Path, cid: str = "ui-fidelity") -> None:
    init_project(tmp_path, project_name="FidelityDemo", track="full")
    state_store.create_change_state(tmp_path, cid, track="full")
    ch = sample_change_ir(cid, has_frontend_ui=True)
    ch["pages"] = [
        {
            "id": "PAGE-001",
            "route": "/orders",
            "title": "Orders List",
            "prototype_ref": f"changes/{cid}/design/prototype.html#orders",
            "layout_regions": ["header", "filter-bar", "data-table"],
            "states": ["loading", "empty", "error", "default"],
            "tokens_ref": "src/styles/tokens.css",
        },
        {
            "id": "PAGE-002",
            "route": "/orders/new",
            "title": "Create Order",
            "prototype_ref": f"changes/{cid}/design/prototype.html#create",
            "layout_regions": ["header", "form-card", "footer-actions"],
            "states": ["default", "submitting", "error"],
        },
    ]
    ch["ui_actions"].append(
        {
            "id": "ACT-003",
            "page_id": "PAGE-002",
            "element_id": "init",
            "element_type": "lifecycle",
            "action_type": "init",
            "handler": "initForm",
            "ac_ids": ["AC-001"],
        }
    )
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)
    write_text(
        tmp_path / f"changes/{cid}/design/ui-audit.md",
        "# UI Audit\n\n- PAGE-001\n- PAGE-002\n\n## Requirements-UI Consistency Check\nVerified.\n",
    )


def test_design_source_requires_existing_reference_or_external_uri(tmp_path: Path) -> None:
    cid = "ui-fidelity"
    _setup_full_ui_change(tmp_path, cid)
    ctx06 = RunContext(root=tmp_path, change_id=cid, stage_id="06-ui-review", track="full", has_frontend_ui=True)

    # Missing reference fails both set_design_source and ui-design-audit
    with pytest.raises(TransitionError, match="reference"):
        dag.set_design_source(tmp_path, cid, mode="user-provided")

    ch = sample_change_ir(cid, has_frontend_ui=True)
    ch["design_source"] = {"mode": "user-provided"}
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)
    assert "reference" in ctx_engine.build_stage_context(tmp_path, "06", change_id=cid)["preflight_warning"]
    r_noref = run_single_gate("ui-design-audit", ctx06)
    assert r_noref.status == GateStatus.FAIL
    assert {d.code for d in r_noref.diagnostics} == {"IR_DESIGN_SOURCE_REF_MISSING"}

    # Missing local file fails closed
    with pytest.raises(TransitionError, match="does not exist"):
        dag.set_design_source(tmp_path, cid, mode="generated", generator="html", reference="changes/ui-fidelity/design/missing.html")

    ch["design_source"] = {"mode": "generated", "generator": "html", "reference": "changes/ui-fidelity/design/missing.html"}
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)
    r_missing = run_single_gate("ui-design-audit", ctx06)
    assert r_missing.status == GateStatus.FAIL
    assert {d.code for d in r_missing.diagnostics} == {"IR_DESIGN_SOURCE_REF_NOT_FOUND"}

    # Existing local file with #anchor passes
    write_text(tmp_path / f"changes/{cid}/design/prototype.html", "<html><section id='orders'></section></html>\n")
    dag.set_design_source(
        tmp_path,
        cid,
        mode="generated",
        generator="html",
        reference=f"changes/{cid}/design/prototype.html#orders",
    )
    assert "preflight_warning" not in ctx_engine.build_stage_context(tmp_path, "06", change_id=cid)
    assert run_single_gate("ui-design-audit", ctx06).status == GateStatus.PASS

    # External URI passes without local existence check
    dag.set_design_source(tmp_path, cid, mode="user-provided", reference="https://design.example.com/abc")
    assert run_single_gate("ui-design-audit", ctx06).status == GateStatus.PASS


def test_stage08_09_context_and_design_md_carry_prototype_mapping(tmp_path: Path) -> None:
    cid = "ui-fidelity"
    _setup_full_ui_change(tmp_path, cid)
    write_text(tmp_path / f"changes/{cid}/design/prototype.html", "<html></html>\n")
    dag.set_design_source(
        tmp_path,
        cid,
        mode="generated",
        generator="html",
        reference=f"changes/{cid}/design/prototype.html",
    )
    ir_store.render_markdown_views(tmp_path, change_id=cid, respect_guard=False)

    # design.md includes UI Structure & Prototype Mapping
    design_md = (tmp_path / f"changes/{cid}/design.md").read_text(encoding="utf-8")
    assert "## UI Structure & Prototype Mapping" in design_md
    assert "PAGE-001" in design_md and "filter-bar" in design_md and "src/styles/tokens.css" in design_md
    assert "PAGE-002" in design_md and "submitting" in design_md

    # Invalid optional page fields fail validation cleanly
    bad_ir = sample_change_ir("bad-page", has_frontend_ui=True)
    bad_ir["pages"][0]["layout_regions"] = "not-a-list"
    write_json(ir_store.change_ir_path(tmp_path, "bad-page"), bad_ir)
    assert "IR_PAGE_FIELD_INVALID" in {d.code for d in ir_store.validate_ui_actions(tmp_path, "bad-page")}

    # SSOT spec threads ui-audit.md and prototype.html into Stage 08 & 09 on full track, and visual-advisory is non-advisory at binding level
    spec = load_workflow_spec()
    assert spec.validate_io_closure() == []
    s06_artifacts = {a.path for a in spec.stages_by_id["06-ui-review"].artifacts}
    s08_inputs = {i.path for i in spec.stages_by_id["08-implementation"].inputs}
    s09_inputs = {i.path for i in spec.stages_by_id["09-independent-verify"].inputs}
    assert "changes/<change-id>/design/prototype.html" in s06_artifacts
    assert "changes/<change-id>/design/ui-audit.md" in s08_inputs
    assert "changes/<change-id>/design/prototype.html" in s08_inputs
    assert "changes/<change-id>/design/ui-audit.md" in s09_inputs
    assert "changes/<change-id>/design/prototype.html" in s09_inputs
    assert "changes/<change-id>/design.md" in s09_inputs
    s09_vis = next(g for g in spec.stages_by_id["09-independent-verify"].gates if g.gate_id == "visual-advisory")
    assert s09_vis.advisory is False

    # Context bundles for Stage 08 and 09 include design_source, pages (with component_path), ui-audit.md, and prototype.html input
    ch_doc = ir_store._load_json_dict(ir_store.change_ir_path(tmp_path, cid))
    ch_doc["pages"][0]["component_path"] = "web/src/views/OrdersView.vue"
    write_json(ir_store.change_ir_path(tmp_path, cid), ch_doc)
    for st in ("08", "09"):
        bundle = ctx_engine.build_stage_context(tmp_path, st, change_id=cid)
        assert bundle["design_source"]["reference"] == f"changes/{cid}/design/prototype.html"
        assert {p["id"] for p in bundle["pages"]} == {"PAGE-001", "PAGE-002"}
        p1 = next(p for p in bundle["pages"] if p["id"] == "PAGE-001")
        assert p1["component_path"] == "web/src/views/OrdersView.vue"
        input_by_path = {i["path"]: i for i in bundle["inputs"]}
        assert f"changes/{cid}/design/ui-audit.md" in input_by_path
        proto_in = input_by_path[f"changes/{cid}/design/prototype.html"]
        assert proto_in["required"] is True and proto_in["exists"] is True
        txt = ctx_engine.format_stage_context_text(bundle)
        assert "DESIGN_SOURCE=" in txt and "PAGES=PAGE-001, PAGE-002" in txt
        assert f"[present|req] changes/{cid}/design/prototype.html" in txt

    # Custom local prototype path (with #anchor) replaces unused default prototype.html in Stage 08/09 INPUTS
    (tmp_path / f"changes/{cid}/design/prototype.html").unlink()
    write_text(tmp_path / "prototypes/custom.html", "<html><section id='orders'></section></html>\n")
    ch_doc["pages"][0]["prototype_ref"] = "prototypes/custom.html#orders"
    ch_doc["pages"][1]["prototype_ref"] = "prototypes/custom.html#create"
    write_json(ir_store.change_ir_path(tmp_path, cid), ch_doc)
    dag.set_design_source(
        tmp_path,
        cid,
        mode="user-provided",
        reference="prototypes/custom.html#orders",
    )
    for st in ("08", "09"):
        bundle = ctx_engine.build_stage_context(tmp_path, st, change_id=cid)
        input_by_path = {i["path"]: i for i in bundle["inputs"]}
        assert f"changes/{cid}/design/prototype.html" not in input_by_path
        custom_in = input_by_path["prototypes/custom.html"]
        assert custom_in["required"] is True and custom_in["exists"] is True
        assert "prototypes/custom.html#orders" in custom_in["description"]

    # Guard freezes changes/<cid>/design/prototype.html after Stage 06 approval
    cstate = state_store.load_change_state(tmp_path, cid)
    cstate["lane"]["completed_steps"] = ["05-feature-spec", "06-ui-review", "07-detailed-design"]
    cstate["lane"]["current_step"] = "08-implementation"
    state_store.save_change_state(tmp_path, cid, cstate)
    dec = guard.evaluate_write(tmp_path, f"changes/{cid}/design/prototype.html")
    assert dec.allowed is False and dec.rule == "completed-stage-frozen"


def test_multifile_prototype_directory_inputs_and_freeze(tmp_path: Path) -> None:
    cid = "multi-proto"
    _setup_full_ui_change(tmp_path, cid)
    proto_dir = tmp_path / f"changes/{cid}/design/prototype"
    write_text(proto_dir / "index.html", "<html><a href='PAGE-001-orders.html'>Orders</a></html>\n")
    write_text(proto_dir / "styles.css", ".upload-pipeline { display: flex; }\n")
    write_text(proto_dir / "PAGE-001-orders.html", "<html><body>Orders</body></html>\n")
    write_text(proto_dir / "PAGE-002-create.html", "<html><body>Create</body></html>\n")

    ch_doc = ir_store._load_json_dict(ir_store.change_ir_path(tmp_path, cid))
    ch_doc["pages"][0]["prototype_ref"] = f"changes/{cid}/design/prototype/PAGE-001-orders.html"
    ch_doc["pages"][1]["prototype_ref"] = f"changes/{cid}/design/prototype/PAGE-002-create.html"
    write_json(ir_store.change_ir_path(tmp_path, cid), ch_doc)
    dag.set_design_source(
        tmp_path,
        cid,
        mode="generated",
        generator="html",
        reference=f"changes/{cid}/design/prototype/index.html",
    )

    spec = load_workflow_spec()
    assert "changes/<change-id>/design/prototype/" in {a.path for a in spec.stages_by_id["06-ui-review"].artifacts}
    assert "changes/<change-id>/design/prototype/" in {i.path for i in spec.stages_by_id["08-implementation"].inputs}
    assert "changes/<change-id>/design/prototype/" in {i.path for i in spec.stages_by_id["09-independent-verify"].inputs}

    for st in ("08", "09"):
        bundle = ctx_engine.build_stage_context(tmp_path, st, change_id=cid)
        input_by_path = {i["path"]: i for i in bundle["inputs"]}
        # Unused single-file placeholder is omitted; dir + index.html + per-page HTML files are all present
        assert f"changes/{cid}/design/prototype.html" not in input_by_path
        assert input_by_path[f"changes/{cid}/design/prototype/"]["exists"] is True
        assert input_by_path[f"changes/{cid}/design/prototype/index.html"]["exists"] is True
        assert input_by_path[f"changes/{cid}/design/prototype/PAGE-001-orders.html"]["exists"] is True
        assert input_by_path[f"changes/{cid}/design/prototype/PAGE-002-create.html"]["exists"] is True
        txt = ctx_engine.format_stage_context_text(bundle)
        assert f"[present|opt] changes/{cid}/design/prototype/" in txt
        assert f"[present|req] changes/{cid}/design/prototype/PAGE-002-create.html" in txt

    # Guard freezes every file under changes/<cid>/design/prototype/ after Stage 06 approval
    cstate = state_store.load_change_state(tmp_path, cid)
    cstate["lane"]["completed_steps"] = ["05-feature-spec", "06-ui-review", "07-detailed-design"]
    cstate["lane"]["current_step"] = "08-implementation"
    state_store.save_change_state(tmp_path, cid, cstate)
    for rel in (
        f"changes/{cid}/design/prototype/index.html",
        f"changes/{cid}/design/prototype/styles.css",
        f"changes/{cid}/design/prototype/PAGE-001-orders.html",
    ):
        dec = guard.evaluate_write(tmp_path, rel)
        assert dec.allowed is False and dec.rule == "completed-stage-frozen"


def test_stage09_visual_check_strict_on_full_and_advisory_on_standard(tmp_path: Path) -> None:
    cid = "ui-fidelity"
    _setup_full_ui_change(tmp_path, cid)
    ch_path = ir_store.change_ir_path(tmp_path, cid)
    ch_doc = json.loads(ch_path.read_text(encoding="utf-8"))
    ch_doc["design_source"] = {"mode": "user-provided", "reference": "mcp://ui-fidelity"}
    write_json(ch_path, ch_doc)
    vis_path = tmp_path / f"changes/{cid}/evidence/visual-check.json"

    ctx_full = RunContext(root=tmp_path, change_id=cid, stage_id="09-independent-verify", track="full", has_frontend_ui=True)
    ctx_std = RunContext(root=tmp_path, change_id=cid, stage_id="09-independent-verify", track="standard", has_frontend_ui=True)

    # Full track: missing file -> hard FAIL
    r_miss_full = run_single_gate("visual-advisory", ctx_full)
    assert r_miss_full.status == GateStatus.FAIL
    assert {d.code for d in r_miss_full.diagnostics} == {"VISUAL_CHECK_MISSING"}

    # Standard track: missing file -> INFO (PASS)
    r_miss_std = run_single_gate("visual-advisory", ctx_std)
    assert r_miss_std.status == GateStatus.PASS
    assert {d.code for d in r_miss_std.diagnostics} == {"VISUAL_ADVISORY_MISSING"}

    # Full track: missing PAGE-002 + non-PASS overall_verdict -> FAIL
    write_json(
        vis_path,
        {
            "overall_verdict": "WARN",
            "checked_pages": [{"page_id": "PAGE-001", "verdict": "PASS", "mismatches": []}],
        },
    )
    r_gap = run_single_gate("visual-advisory", ctx_full)
    assert r_gap.status == GateStatus.FAIL
    assert {"VISUAL_CHECK_PAGE_MISSING", "VISUAL_CHECK_FAILED"} <= {d.code for d in r_gap.diagnostics}

    # Full track: unresolved mismatch & WAIVED without reason -> FAIL
    write_json(
        vis_path,
        {
            "overall_verdict": "PASS",
            "checked_pages": [
                {"page_id": "PAGE-001", "verdict": "PASS", "mismatches": [{"desc": "btn color", "status": "WAIVED"}]},
                {"page_id": "PAGE-002", "verdict": "PASS", "mismatches": []},
            ],
        },
    )
    r_unwaived = run_single_gate("visual-advisory", ctx_full)
    assert r_unwaived.status == GateStatus.FAIL
    assert {d.code for d in r_unwaived.diagnostics} == {"VISUAL_CHECK_DRIFT"}

    # Standard track with same mismatch -> WARN (non-blocking when run as advisory)
    r_std_warn = run_single_gate("visual-advisory", ctx_std, advisory=True)
    assert r_std_warn.status == GateStatus.WARN and r_std_warn.passed

    # Full track: all pages PASS + WAIVED with reason -> PASS
    write_json(
        vis_path,
        {
            "prototype_ref": f"changes/{cid}/design/prototype.html",
            "overall_verdict": "PASS",
            "checked_pages": [
                {
                    "page_id": "PAGE-001",
                    "verdict": "PASS",
                    "mismatches": [{"desc": "minor font weight", "status": "WAIVED", "reason": "OS fallback font"}],
                },
                {"page_id": "PAGE-002", "verdict": "PASS", "mismatches": []},
            ],
        },
    )
    assert run_single_gate("visual-advisory", ctx_full).status == GateStatus.PASS
