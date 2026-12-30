"""Regression tests covering Batch 2, 3, and 4 optimizations."""
from __future__ import annotations

import json
import sys
from pathlib import Path

from conftest import sample_baseline_manifest, sample_change_ir, sample_domain_ir, sample_roadmap_ir, write_json, write_text

from digoo.analyzers.footprint import compute_diff_snapshot
from digoo.cli import doctor as doctor_mod
from digoo.cli.init_cmd import init_project
from digoo.domain import GateStatus, RunContext
from digoo.engine import dag, guard
from digoo.gates import run_single_gate
from digoo.mcp.server import DigooMCPServer, TOOLS_SPEC
from digoo.spec import load_workflow_spec
from digoo.spec.workflow_spec import validate_raw_spec
from digoo.storage import ir_store, paths


def test_project_reopen_blocks_change_entry_and_amend_whitelist_enforced(tmp_path: Path) -> None:
    init_project(tmp_path, project_name="LaneIso", track="full")
    write_text(tmp_path / "docs/project/toolchain-report.md", "# Toolchain\nPython 3.11\n")
    dag.finish_stage(tmp_path, "01", summary="ok")
    dag.approve(tmp_path, "01", approver="alice", transition=True)
    write_json(ir_store.domain_ir_path(tmp_path), sample_domain_ir())
    ir_store.render_markdown_views(tmp_path)
    dag.finish_stage(tmp_path, "02", summary="ok")
    dag.approve(tmp_path, "02", approver="alice", transition=True)
    write_text(tmp_path / "docs/architecture/architecture.md", "# Arch\nClean.\n")
    write_json(tmp_path / "docs/architecture/baseline-manifest.json", sample_baseline_manifest())
    dag.finish_stage(tmp_path, "03", summary="ok")
    dag.approve(tmp_path, "03", approver="alice", transition=True)
    write_json(ir_store.roadmap_ir_path(tmp_path), sample_roadmap_ir())
    ir_store.render_markdown_views(tmp_path)
    dag.finish_stage(tmp_path, "04", summary="ok")
    dag.approve(tmp_path, "04", approver="alice", transition=True)
    dag.start_change(tmp_path, "order-crud")

    # Amendment whitelist allows editing only the specified file, blocking other frozen 02/03 artifacts
    dag.amend_baseline_start(
        tmp_path,
        reason="Add new field",
        change_id="order-crud",
        allowed_files=["docs/architecture/architecture.md"],
    )
    assert guard.evaluate_write(tmp_path, "docs/architecture/architecture.md").allowed is True
    assert guard.evaluate_write(tmp_path, ".digoo/ir/domain.json").allowed is False

    # Reopening Stage 03 transitions baseline away from FROZEN and blocks Change entry
    dag.reopen(tmp_path, "03", reason="revisit boundaries")
    proj = json.loads((tmp_path / ".digoo/state/project.json").read_text(encoding="utf-8"))
    assert proj["baseline"]["status"] != "FROZEN"
    errs = dag.check_entry(tmp_path, "05-feature-spec", change_id="order-crud")
    assert any("Project lane is not complete" in e for e in errs)


def test_bulk_render_preserves_frozen_design_md_and_traceability_no_fake_fallback(tmp_path: Path) -> None:
    init_project(tmp_path, project_name="RenderSafe", track="micro")
    write_text(tmp_path / "docs/project/toolchain-report.md", "# Toolchain\nPython 3.11\n")
    dag.finish_stage(tmp_path, "01", summary="ok")
    dag.approve(tmp_path, "01", approver="alice", transition=True)
    cid = "frozen-chg"
    dag.start_change(tmp_path, cid)
    ch = sample_change_ir(cid, has_frontend_ui=False)
    ch["track"] = "micro"
    ch["acceptance_criteria"] = [
        {"id": "AC-001", "description": "Unlinked AC"},
    ]
    ch["test_cases"] = [{"id": "TC-001", "ac_ids": ["AC-001"], "level": "unit", "summary": "ok"}]
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)
    ir_store.render_markdown_views(tmp_path, change_id=cid)
    dag.finish_stage(tmp_path, "07", change_id=cid, summary="ok")
    dag.approve(tmp_path, "07", change_id=cid, approver="alice", transition=True)

    des_path = tmp_path / f"changes/{cid}/design.md"
    before = des_path.read_text(encoding="utf-8")
    # Mutate IR title then run bulk render (change_id=None) -> frozen design.md must stay untouched
    ch["title"] = "Changed After Freeze"
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)
    written = ir_store.render_markdown_views(tmp_path)
    assert f"changes/{cid}/design.md" not in written
    assert des_path.read_text(encoding="utf-8") == before

    # traceability.md shows `-` instead of fabricating UI action/API links for AC-001
    tr_md = (tmp_path / f"changes/{cid}/traceability.md").read_text(encoding="utf-8")
    ac1_row = next(line for line in tr_md.splitlines() if line.startswith("| `AC-001`"))
    assert "| - |" in ac1_row


def test_waiver_anti_wildcard_self_sign_secret_scan_and_dangling_ac_ref(tmp_path: Path) -> None:
    cid = "waiver-sec"
    ch = sample_change_ir(cid, has_frontend_ui=False)
    ch["test_cases"].append({"id": "TC-999", "ac_ids": ["AC-404"], "level": "unit", "summary": "dangling"})
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)
    ir_diags = ir_store.validate_change_ir(tmp_path, cid, phase="design", has_frontend_ui=False)
    assert "IR_TC_AC_REF" in {d.code for d in ir_diags}

    write_json(
        tmp_path / f"changes/{cid}/evidence/static-waivers.json",
        {
            "waivers": [
                {"rule": "*", "path": "src/a.py", "reason": "blanket", "reviewer": "r2"},
                {"rule": "BACKEND_UNTYPED_MAP", "path": "src/b.py", "reason": "self", "reviewer": "b1"},
            ]
        },
    )
    write_json(
        tmp_path / f"changes/{cid}/evidence/independent-verification.json",
        {
            "builder_identity": "b1",
            "reviewer_identity": "r2",
            "verdict": "PASS",
            "verification_env": {"mode": "local-live", "used_stubs": False, "target": "sk-1234567890abcdefghijklmnop"},
        },
    )
    write_text(tmp_path / f"changes/{cid}/evidence/independent-verification.md", "# Verify\nPASS\n")
    rep = run_single_gate(
        "independent-verification",
        RunContext(root=tmp_path, change_id=cid, stage_id="09-independent-verify", track="micro"),
    )
    codes = {d.code for d in rep.diagnostics}
    assert "STATIC_WAIVER_WILDCARD_FORBIDDEN" in codes
    assert "STATIC_WAIVER_SELF_SIGNED" in codes
    assert "IV_SECRET_LEAK" in codes


def test_non_git_snapshot_fallback_mcp_tools_and_spec_negative_checks(tmp_path: Path) -> None:
    # 1. Non-Git directory fallback detects code changes instead of returning empty hash
    write_text(tmp_path / "src/app.py", "print(1)\n")
    s1 = compute_diff_snapshot(tmp_path)
    assert s1["snapshot_mode"] == "directory-fallback"
    assert s1["changed_files"] == ["src/app.py"]
    write_text(tmp_path / "src/app.py", "print(2)\n")
    s2 = compute_diff_snapshot(tmp_path)
    assert s2["diff_sha256"] != s1["diff_sha256"]

    # 2. MCP exposes new ergonomic tools while keeping `approve` forbidden
    tool_names = {t["name"] for t in TOOLS_SPEC}
    assert {
        "digoo_start_change",
        "digoo_set_design_source",
        "digoo_prepare_builder_evidence",
        "digoo_ir_validate",
    } <= tool_names
    assert "digoo_approve" not in tool_names

    srv = DigooMCPServer(tmp_path)
    out, is_err = srv._call_tool("digoo_ir_validate", {})
    assert not is_err and out["status"] == "PASS"

    # 3. Spec negative validation catches unknown `when`, unknown `tracks`, and wrong scope in track
    spec = load_workflow_spec()
    bad_raw = json.loads(
        (Path(__file__).resolve().parents[1] / "src/digoo/spec/data/workflow.spec.json").read_text(encoding="utf-8")
    )
    bad_raw["stages"][0]["gates"].append({"gate_id": "toolchain", "when": "typo_flag"})
    bad_raw["stages"][1]["inputs"][0]["tracks"] = ["unknown-track"]
    bad_raw["tracks"]["micro"]["project_stages"].append("07-detailed-design")
    errs = validate_raw_spec(bad_raw)
    assert any("typo_flag" in e for e in errs)
    assert any("unknown-track" in e for e in errs)
    assert any("scope='change'" in e for e in errs)
    assert ".digoo/ir/governance.json" in spec.volatile_artifacts

    # 4. Doctor runs cleanly and reports derived status
    init_project(tmp_path, project_name="DocTest", track="micro")
    doc_res = doctor_mod.run_doctor(tmp_path)
    assert doc_res["status"] == "OK"
    assert paths.sha256_path(tmp_path / "src")


def test_stage01_02_09_substantive_checks(tmp_path: Path) -> None:
    # Stage 01 toolchain warns when no version-like string exists
    write_text(tmp_path / "docs/project/toolchain-report.md", "# Toolchain\nEverything looks fine.\n")
    r_tc = run_single_gate("toolchain", RunContext(root=tmp_path, stage_id="01-bootstrap"))
    assert "TOOLCHAIN_NO_VERSION" in {d.code for d in r_tc.diagnostics}

    # Stage 02 catches unknown flow node next ref, missing BR statement, missing DO owner & materials warning
    dom = sample_domain_ir()
    dom["requirements_discovery"].pop("existing_materials", None)
    dom["flows"][0]["nodes"][0]["next"] = "NODE-999"
    dom["data_objects"][0]["owner"] = ""
    dom["business_rules"][0]["statement"] = ""
    write_json(ir_store.domain_ir_path(tmp_path), dom)
    d_codes = {d.code for d in ir_store.validate_domain_ir(tmp_path)}
    assert {
        "IR_NODE_NEXT_REF",
        "IR_DO_OWNER_MISSING",
        "IR_BR_STATEMENT_MISSING",
        "IR_DISCOVERY_MATERIALS_UNRECORDED",
    } <= d_codes

    # Stage 09 rejects PASS test_runs contradicting a FAIL protected independent receipt
    cid = "iv-contra"
    from digoo.gates.verify import receipt_path

    write_json(
        receipt_path(tmp_path, cid, "09-independent-verify"),
        {"overall_status": "FAIL", "stage_id": "09-independent-verify", "diff_sha256": ""},
    )
    write_json(
        tmp_path / f"changes/{cid}/evidence/independent-verification.json",
        {
            "builder_identity": "b1",
            "reviewer_identity": "r2",
            "verdict": "PASS",
            "test_runs": [{"name": "pytest", "status": "PASS"}],
        },
    )
    write_text(tmp_path / f"changes/{cid}/evidence/independent-verification.md", "# Verify\nPASS\n")
    r_iv = run_single_gate(
        "independent-verification",
        RunContext(root=tmp_path, change_id=cid, stage_id="09-independent-verify", track="micro"),
    )
    assert "IV_RECEIPT_CONTRADICTION" in {d.code for d in r_iv.diagnostics}

