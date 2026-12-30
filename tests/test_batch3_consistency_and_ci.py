"""Tests for Batch 3: spec slimming, IR semantic refinements, micro test floor, and CI config."""
from __future__ import annotations

from pathlib import Path

from conftest import sample_change_ir, write_json, write_text

from digoo.domain import GateStatus, RunContext
from digoo.gates import run_single_gate
from digoo.spec import load_workflow_spec
from digoo.storage import ir_store


def test_spec_slimming_single_ir_input_and_unified_exceptions() -> None:
    spec = load_workflow_spec()
    assert spec.validate_io_closure() == []

    # Stage 07 has exactly ONE Change IR input entry (no duplicate source='init' hack)
    s07_ir_inputs = [
        i for i in spec.stages_by_id["07-detailed-design"].inputs if i.path == ".digoo/ir/changes/<change-id>.json"
    ]
    assert len(s07_ir_inputs) == 1
    assert s07_ir_inputs[0].source == "stage"

    # Legacy footprint-delta.json / static-waivers.json removed from Stage 08/09/10 spec contracts
    for sid in ("08-implementation", "09-independent-verify", "10-acceptance"):
        st = spec.stages_by_id[sid]
        all_paths = {a.path for a in st.artifacts} | {i.path for i in st.inputs}
        assert "changes/<change-id>/evidence/footprint-delta.json" not in all_paths
        assert "changes/<change-id>/evidence/static-waivers.json" not in all_paths
        assert "changes/<change-id>/evidence/exceptions.json" in all_paths

    # Stage 08 guidance directs agents to exceptions.json
    assert any("exceptions.json" in g for g in spec.stages_by_id["08-implementation"].guidance)


def test_discovery_and_tech_stack_allow_existing_materials_without_fake_qa() -> None:
    d_disc = ir_store.validate_requirements_discovery(
        {
            "status": "CONFIRMED",
            "existing_materials": ["docs/prd-v1.md"],
            "summary": "PRD already covers all scope, edge cases, and acceptance criteria.",
            "questions_asked": [],
        },
        rel=".digoo/ir/domain.json",
        required=True,
    )
    assert d_disc == []

    # Still blocks empty questions when no existing_materials are recorded
    d_disc_bad = ir_store.validate_requirements_discovery(
        {
            "status": "CONFIRMED",
            "existing_materials": [],
            "summary": "Confirmed verbally.",
            "questions_asked": [],
        },
        rel=".digoo/ir/domain.json",
        required=True,
    )
    assert any(d.code == "IR_DISCOVERY_QUESTIONS_EMPTY" for d in d_disc_bad)

    d_tech = ir_store.validate_tech_stack_selection(
        {
            "status": "CONFIRMED",
            "existing_stack": ["pyproject.toml"],
            "summary": "Matches existing Python 3.11 + stdlib stack.",
            "choices": [{"layer": "runtime", "selection": "Python 3.11", "rationale": "existing repo"}],
            "questions_asked": [],
        },
        rel="docs/architecture/baseline-manifest.json",
        required=True,
    )
    assert d_tech == []


def test_change_ir_ac_desc_roadmap_track_and_verification_strategy(tmp_path: Path) -> None:
    cid = "sem-check"
    ch = sample_change_ir(cid, has_frontend_ui=False)
    ch["acceptance_criteria"] = [{"id": "AC-001", "description": ""}]
    ch["external_interfaces"] = [
        {"id": "EXT-001", "provider": "WeChatPay", "verification_strategy": "sandbox test merchant"}
    ]
    ch["external_interfaces_review"] = {
        "status": "CONFIRMED",
        "materials": [{"name": "Pay API", "reference": "docs/pay.md"}],
        "summary": "Sandbox verified",
        "questions_asked": [{"question": "Sandbox ready?", "answer": "Yes"}],
    }
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)
    diags = ir_store.validate_change_ir(tmp_path, cid, phase="design", has_frontend_ui=False)
    codes = {d.code for d in diags}
    assert "IR_AC_DESC_MISSING" in codes
    assert "IR_EXT_IFACE_INCOMPLETE" not in codes

    write_json(
        ir_store.roadmap_ir_path(tmp_path),
        {"changes": [{"id": "chg-bad", "track": "ultra", "dependencies": []}]},
    )
    rm_codes = {d.code for d in ir_store.validate_roadmap_ir(tmp_path)}
    assert "IR_ROADMAP_TRACK_INVALID" in rm_codes


def test_micro_non_doc_change_requires_test_runs_in_stage09(tmp_path: Path) -> None:
    cid = "micro-floor"
    ch = sample_change_ir(cid, has_frontend_ui=False)
    ch["track"] = "micro"
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)
    write_text(tmp_path / "src/logic.py", "def compute(x): return x + 1\n")
    write_json(
        tmp_path / f"changes/{cid}/evidence/independent-verification.json",
        {"builder_identity": "b1", "reviewer_identity": "r2", "verdict": "PASS"},
    )
    write_text(tmp_path / f"changes/{cid}/evidence/independent-verification.md", "# Verify\nPASS\n")

    rep = run_single_gate(
        "independent-verification",
        RunContext(root=tmp_path, change_id=cid, stage_id="09-independent-verify", track="micro"),
    )
    assert rep.status == GateStatus.FAIL
    assert "IV_TEST_RUNS_MISSING" in {d.code for d in rep.diagnostics}


def test_ci_workflow_matrix_and_smoke_checks() -> None:
    ci_text = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    for ver in ("3.10", "3.11", "3.12", "3.13"):
        assert f'"{ver}"' in ci_text
    assert "plugin build" in ci_text
    assert "spec_sha256" in ci_text
