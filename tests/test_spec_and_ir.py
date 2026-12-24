"""Tests for Single Source of Truth workflow spec and Canonical IR engine."""
from __future__ import annotations

from pathlib import Path

from conftest import sample_change_ir, sample_domain_ir, sample_roadmap_ir, write_json
from digoo.gates import list_registered_gates
from digoo.spec import load_workflow_spec
from digoo.storage import ir_store


def test_ssot_spec_all_declared_gates_are_registered() -> None:
    spec = load_workflow_spec()
    assert len(spec.stages) == 10
    assert set(spec.tracks) == {"full", "standard", "micro"}

    registered = set(list_registered_gates())
    declared = {g.gate_id for st in spec.stages for g in st.gates}
    assert declared <= registered

    # Track-aware producer/consumer I/O closure must be 100% green
    assert spec.validate_io_closure() == []

    overview = spec.render_overview_markdown()
    assert "`micro`" in overview
    assert "`09-independent-verify`" in overview
    assert "| Inputs |" in overview


def test_context_filters_inputs_by_track(tmp_path: Path) -> None:
    from digoo.cli.init_cmd import init_project
    from digoo.engine import context as ctx_engine

    init_project(tmp_path, project_name="TrackCtx", track="micro")
    bundle_micro = ctx_engine.build_stage_context(tmp_path, "07", change_id="hotfix-a")
    micro_paths = {i["path"] for i in bundle_micro["inputs"]}
    assert "docs/architecture/architecture.md" not in micro_paths
    assert "AGENTS.md" in micro_paths
    assert ".digoo/ir/changes/hotfix-a.json" in micro_paths

    # Guard protects alt_paths (openapi.yaml) and newly declared footprint-delta.json
    from digoo.engine import dag, guard
    from digoo.storage import state_store

    state_store.create_change_state(tmp_path, "hotfix-a", track="micro")
    # Current step is 07-detailed-design -> future Stage 08 footprint-delta.json is blocked!
    d_delta = guard.evaluate_write(tmp_path, "changes/hotfix-a/evidence/footprint-delta.json")
    assert not d_delta.allowed and d_delta.rule == "future-stage-write"
    # Current step is 07-detailed-design -> openapi.yaml (alt_path) is allowed while open
    assert guard.evaluate_write(tmp_path, "changes/hotfix-a/api/openapi.yaml").allowed
    # On Stage 01 (project lane), Change Stage 07 openapi.yaml is blocked when checked directly
    proj = tmp_path / "other"
    init_project(proj, project_name="GuardAlt", track="full")
    assert dag.next_step(proj)["next_step"] == "01-bootstrap"


def test_domain_ir_validation_and_error_detection(tmp_path: Path) -> None:
    write_json(ir_store.domain_ir_path(tmp_path), sample_domain_ir())
    assert ir_store.validate_domain_ir(tmp_path) == []

    bad = sample_domain_ir()
    bad["business_rules"][0]["data_objects"] = ["DO-999"]
    bad["flows"][0]["nodes"][0]["role"] = "ROLE-MISSING"
    write_json(ir_store.domain_ir_path(tmp_path), bad)
    codes = {d.code for d in ir_store.validate_domain_ir(tmp_path)}
    assert {"IR_BR_DO_REF", "IR_NODE_ROLE_REF"} <= codes


def test_roadmap_ir_detects_dependency_cycles(tmp_path: Path) -> None:
    write_json(ir_store.roadmap_ir_path(tmp_path), sample_roadmap_ir())
    assert ir_store.validate_roadmap_ir(tmp_path) == []

    cyclic = {
        "changes": [
            {"id": "alpha", "dependencies": ["beta"]},
            {"id": "beta", "dependencies": ["alpha"]},
        ]
    }
    write_json(ir_store.roadmap_ir_path(tmp_path), cyclic)
    codes = {d.code for d in ir_store.validate_roadmap_ir(tmp_path)}
    assert "IR_ROADMAP_CYCLE" in codes


def test_change_ir_validates_ac_budget_page_init_and_rendering(tmp_path: Path) -> None:
    write_json(ir_store.domain_ir_path(tmp_path), sample_domain_ir())
    write_json(ir_store.roadmap_ir_path(tmp_path), sample_roadmap_ir())
    write_json(ir_store.change_ir_path(tmp_path, "order-crud"), sample_change_ir())

    assert ir_store.validate_change_ir(tmp_path, "order-crud", phase="design", has_frontend_ui=True) == []

    # Precision ID slicing
    sliced = ir_store.query_ir_by_ids(tmp_path, ["DO-001", "AC-001", "NOPE-999"], change_id="order-crud")
    assert set(sliced["matched"]) == {"DO-001", "AC-001"}
    assert sliced["missing"] == ["NOPE-999"]

    # Deterministic Markdown view rendering
    rendered = ir_store.render_markdown_views(tmp_path)
    assert "docs/product/requirements.md" in rendered
    assert "docs/product/roadmap.md" in rendered
    assert "changes/order-crud/proposal.md" in rendered
    assert "changes/order-crud/design.md" in rendered
    assert "DO-001" in (tmp_path / "docs/product/requirements.md").read_text(encoding="utf-8")

    # Removing lifecycle init action must fail closed for UI changes
    broken = sample_change_ir()
    broken["ui_actions"] = [a for a in broken["ui_actions"] if a["element_type"] != "lifecycle"]
    write_json(ir_store.change_ir_path(tmp_path, "order-crud"), broken)
    codes = {
        d.code
        for d in ir_store.validate_change_ir(tmp_path, "order-crud", phase="design", has_frontend_ui=True)
    }
    assert "IR_PAGE_INIT_MISSING" in codes
