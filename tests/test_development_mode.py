"""Tests for Stage 03 & Stage 07 greenfield vs existing-code confirmation and understanding gates."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from conftest import (
    sample_baseline_manifest,
    sample_change_ir,
    sample_development_mode,
    sample_domain_ir,
    sample_roadmap_ir,
    write_json,
    write_text,
)
from digoo.cli.init_cmd import init_project
from digoo.domain import TransitionError
from digoo.engine import context as ctx_engine
from digoo.engine import dag
from digoo.spec import load_workflow_spec
from digoo.storage import ir_store


def test_workflow_spec_declares_development_mode_for_stages_03_and_07() -> None:
    spec = load_workflow_spec()
    s03 = spec.stages_by_id["03-architecture"]
    s07 = spec.stages_by_id["07-detailed-design"]

    assert any(i.path == "external:development-mode-confirmation" for i in s03.inputs)
    assert any("development_mode" in g and "codebase_understanding" in g for g in s03.guidance)
    assert any(i.path == "external:development-mode-confirmation" for i in s07.inputs)
    assert any("development_mode" in g and "codebase_understanding" in g for g in s07.guidance)
    assert spec.validate_io_closure() == []


def test_validate_development_mode_rules() -> None:
    rel = "docs/architecture/baseline-manifest.json"
    assert "DEV_MODE_MISSING" in {d.code for d in ir_store.validate_development_mode(None, rel=rel, required=True)}
    assert ir_store.validate_development_mode(None, rel=rel, required=False) == []
    assert "DEV_MODE_FORMAT" in {d.code for d in ir_store.validate_development_mode("existing", rel=rel, required=True)}

    bad = {
        "mode": "hybrid",
        "status": "DRAFT",
        "summary": "",
        "questions_asked": [{"question": "Greenfield or existing?", "answer": ""}],
    }
    codes = {d.code for d in ir_store.validate_development_mode(bad, rel=rel, required=True)}
    assert {
        "DEV_MODE_VALUE_INVALID",
        "DEV_MODE_UNCONFIRMED",
        "DEV_MODE_SUMMARY_MISSING",
        "DEV_MODE_QUESTION_INVALID",
    } <= codes

    empty_qs = sample_development_mode("greenfield")
    empty_qs["questions_asked"] = []
    assert "DEV_MODE_QUESTIONS_EMPTY" in {
        d.code for d in ir_store.validate_development_mode(empty_qs, rel=rel, required=True)
    }

    placeholder_dm = sample_development_mode("greenfield")
    placeholder_dm["summary"] = "TBD after kickoff"
    assert "IR_PLACEHOLDER" in {
        d.code for d in ir_store.validate_development_mode(placeholder_dm, rel=rel, required=True)
    }

    # greenfield passes without codebase_understanding
    assert ir_store.validate_development_mode(sample_development_mode("greenfield"), rel=rel, required=True) == []

    # existing REQUIRES completed codebase_understanding
    ex_missing = sample_development_mode("existing")
    del ex_missing["codebase_understanding"]
    assert "CODEBASE_UNDERSTANDING_MISSING" in {
        d.code for d in ir_store.validate_development_mode(ex_missing, rel=rel, required=True)
    }

    ex_bad_format = sample_development_mode("existing")
    ex_bad_format["codebase_understanding"] = "looked at code"
    assert "CODEBASE_UNDERSTANDING_FORMAT" in {
        d.code for d in ir_store.validate_development_mode(ex_bad_format, rel=rel, required=True)
    }

    ex_incomplete = sample_development_mode("existing")
    ex_incomplete["codebase_understanding"] = {
        "status": "IN_PROGRESS",
        "reviewed_paths": [],
        "summary": "",
        "key_findings": [""],
    }
    inc_codes = {d.code for d in ir_store.validate_development_mode(ex_incomplete, rel=rel, required=True)}
    assert {
        "CODEBASE_UNDERSTANDING_INCOMPLETE",
        "CODEBASE_UNDERSTANDING_PATHS_EMPTY",
        "CODEBASE_UNDERSTANDING_SUMMARY_MISSING",
        "CODEBASE_UNDERSTANDING_FIELD_INVALID",
    } <= inc_codes

    assert ir_store.validate_development_mode(sample_development_mode("existing"), rel=rel, required=True) == []


def test_stage03_and_stage07_enforce_development_mode_preflight_gate_render_and_handoff(tmp_path: Path) -> None:
    init_project(tmp_path, project_name="DevModeDemo", track="full")
    write_text(tmp_path / "docs/project/toolchain-report.md", "# Toolchain\nPython 3.11\n")
    dag.finish_stage(tmp_path, "01", summary="ok")
    dag.approve(tmp_path, "01", approver="alice", transition=True)

    write_json(ir_store.domain_ir_path(tmp_path), sample_domain_ir())
    ir_store.render_markdown_views(tmp_path)
    dag.finish_stage(tmp_path, "02", summary="ok")
    dag.approve(tmp_path, "02", approver="alice", transition=True)

    # Stage 03 preflight warns before baseline-manifest.json records development_mode
    ctx03_before = ctx_engine.build_stage_context(tmp_path, "03")
    assert "development_mode" in ctx03_before["preflight_warning"]
    assert "codebase_understanding" in ctx03_before["preflight_warning"]

    # Missing development_mode blocks finish_stage("03")
    write_text(tmp_path / "docs/architecture/architecture.md", "# Arch\nModular monolith.\n")
    no_dm_manifest = sample_baseline_manifest()
    del no_dm_manifest["development_mode"]
    write_json(tmp_path / "docs/architecture/baseline-manifest.json", no_dm_manifest)
    with pytest.raises(TransitionError, match="architecture-baseline"):
        dag.finish_stage(tmp_path, "03", summary="try without dev mode")

    # mode=existing without codebase_understanding also blocks finish_stage("03")
    ex_manifest = sample_baseline_manifest()
    ex_no_cu = sample_development_mode("existing")
    del ex_no_cu["codebase_understanding"]
    ex_manifest["development_mode"] = ex_no_cu
    write_json(tmp_path / "docs/architecture/baseline-manifest.json", ex_manifest)
    assert "development_mode" in ctx_engine.build_stage_context(tmp_path, "03")["preflight_warning"]
    with pytest.raises(TransitionError, match="architecture-baseline"):
        dag.finish_stage(tmp_path, "03", summary="try existing without understanding")

    # Completed mode=existing clears warning and surfaces in handoff report
    ex_manifest["development_mode"] = sample_development_mode("existing", reviewed_paths=["src/app/main.py"])
    ex_manifest["external_interfaces_review"] = {
        "status": "DEFERRED_TO_STAGE_07",
        "reason": "Third-party specs reviewed per Change in Stage 07.",
    }
    write_json(tmp_path / "docs/architecture/baseline-manifest.json", ex_manifest)
    assert "preflight_warning" not in ctx_engine.build_stage_context(tmp_path, "03")
    res03 = dag.finish_stage(tmp_path, "03", summary="Arch baseline ready")
    handoff03 = (tmp_path / res03["handoff_report"]).read_text(encoding="utf-8")
    assert "## Development Mode" in handoff03
    assert "`existing`" in handoff03
    assert "src/app/main.py" in handoff03
    dag.approve(tmp_path, "03", approver="alice", transition=True)

    write_json(ir_store.roadmap_ir_path(tmp_path), sample_roadmap_ir())
    ir_store.render_markdown_views(tmp_path)
    dag.finish_stage(tmp_path, "04", summary="ok")
    dag.approve(tmp_path, "04", approver="alice", transition=True)

    # Stage 05 does NOT require development_mode yet
    dag.start_change(tmp_path, "order-crud")
    ch = sample_change_ir("order-crud", has_frontend_ui=False)
    del ch["development_mode"]
    write_json(ir_store.change_ir_path(tmp_path, "order-crud"), ch)
    ir_store.render_markdown_views(tmp_path, change_id="order-crud")
    assert ir_store.validate_change_ir(tmp_path, "order-crud", phase="requirements", has_frontend_ui=False) == []
    dag.finish_stage(tmp_path, "05", change_id="order-crud", summary="ok")
    dag.approve(tmp_path, "05", change_id="order-crud", approver="alice", transition=True)

    # Stage 06 is auto-skipped when has_frontend_ui=False; Stage 07 warns for BOTH missing
    # development_mode and deferred external_interfaces_review
    ctx07_warn = ctx_engine.build_stage_context(tmp_path, "07", change_id="order-crud")
    assert "development_mode" in ctx07_warn["preflight_warning"]
    assert "external_interfaces_review" in ctx07_warn["preflight_warning"]
    assert "DEV_MODE_MISSING" in {
        d.code for d in ir_store.validate_change_ir(tmp_path, "order-crud", phase="design", has_frontend_ui=False)
    }

    # Completing both clears warning, passes gate, renders design.md, and populates handoff report
    ch["development_mode"] = sample_development_mode("existing", reviewed_paths=["src/orders/service.py"])
    ch["external_interfaces_review"] = {"status": "NONE", "reason": "Uses local DB only."}
    write_json(ir_store.change_ir_path(tmp_path, "order-crud"), ch)
    ir_store.render_markdown_views(tmp_path, change_id="order-crud")
    assert "preflight_warning" not in ctx_engine.build_stage_context(tmp_path, "07", change_id="order-crud")
    assert ir_store.validate_change_ir(tmp_path, "order-crud", phase="design", has_frontend_ui=False) == []

    design_md = (tmp_path / "changes/order-crud/design.md").read_text(encoding="utf-8")
    assert "## Development Mode" in design_md
    assert "### Existing Codebase Understanding" in design_md
    assert "src/orders/service.py" in design_md

    res07 = dag.finish_stage(tmp_path, "07", change_id="order-crud", summary="Detailed design confirmed")
    handoff07 = (tmp_path / res07["handoff_report"]).read_text(encoding="utf-8")
    assert "## Development Mode" in handoff07
    assert "src/orders/service.py" in handoff07


def test_stage07_micro_track_and_scaffolds_include_development_mode(tmp_path: Path) -> None:
    proj_dir = tmp_path / "proj"
    ir_store.scaffold_project_artifacts(proj_dir, stage="03")
    manifest = json.loads((proj_dir / "docs/architecture/baseline-manifest.json").read_text(encoding="utf-8"))
    assert "development_mode" in manifest
    assert manifest["development_mode"]["mode"] == ""

    micro_dir = tmp_path / "micro"
    ch_path = ir_store.scaffold_sample_change_ir(micro_dir, "hotfix-1", track="micro")
    ch_doc = json.loads(ch_path.read_text(encoding="utf-8"))
    assert "development_mode" in ch_doc
    assert "requirements_discovery" not in ch_doc

    # Micro Stage 07 design phase still enforces development_mode
    ch_no_dm = sample_change_ir("hotfix-2", has_frontend_ui=False)
    del ch_no_dm["development_mode"]
    write_json(ir_store.change_ir_path(micro_dir, "hotfix-2"), ch_no_dm)
    assert "DEV_MODE_MISSING" in {
        d.code for d in ir_store.validate_change_ir(micro_dir, "hotfix-2", phase="design", has_frontend_ui=False)
    }
