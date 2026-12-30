"""Regression tests locking down Batch 1 P0 security & integrity findings."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from conftest import sample_baseline_manifest, sample_change_ir, sample_domain_ir, sample_roadmap_ir, write_json, write_text

from digoo.cli.init_cmd import init_project
from digoo.domain import GateStatus, RunContext, TransitionError
from digoo.engine import dag, guard, handoff
from digoo.gates import run_single_gate
from digoo.gates.verify import derive_tc_results_from_receipt, receipt_path, run_quality_gates_config
from digoo.spec import load_workflow_spec
from digoo.storage import ir_store, paths


def _advance_full_to_stage06(tmp_path: Path, cid: str = "order-crud") -> None:
    init_project(tmp_path, project_name="P0Sec", track="full")
    write_text(tmp_path / "docs/project/toolchain-report.md", "# Toolchain\nPython 3.11\n")
    dag.finish_stage(tmp_path, "01", summary="ok")
    dag.approve(tmp_path, "01", approver="alice", transition=True)

    write_json(ir_store.domain_ir_path(tmp_path), sample_domain_ir())
    ir_store.render_markdown_views(tmp_path)
    dag.finish_stage(tmp_path, "02", summary="ok")
    dag.approve(tmp_path, "02", approver="alice", transition=True)

    write_text(tmp_path / "docs/architecture/architecture.md", "# Arch\nClean.\n")
    write_json(tmp_path / "docs/architecture/baseline-manifest.json", sample_baseline_manifest())
    write_json(
        tmp_path / "docs/architecture/quality-gates.json",
        {"stacks": [{"id": "web", "kind": "frontend", "path": ".", "component_test_cmd": f'"{sys.executable}" -c "print(1)"'}]},
    )
    dag.finish_stage(tmp_path, "03", summary="ok")
    dag.approve(tmp_path, "03", approver="alice", transition=True)

    write_json(ir_store.roadmap_ir_path(tmp_path), sample_roadmap_ir())
    ir_store.render_markdown_views(tmp_path)
    dag.finish_stage(tmp_path, "04", summary="ok")
    dag.approve(tmp_path, "04", approver="alice", transition=True)

    dag.start_change(tmp_path, cid)
    write_json(ir_store.change_ir_path(tmp_path, cid), sample_change_ir(cid, has_frontend_ui=True))
    ir_store.render_markdown_views(tmp_path, change_id=cid)
    dag.finish_stage(tmp_path, "05", change_id=cid, summary="ok")
    dag.approve(tmp_path, "05", change_id=cid, approver="alice", transition=True)


def test_forged_receipt_rejected_and_protected_under_state_dir(tmp_path: Path) -> None:
    """P0: receipts live in protected .digoo/state/receipts/ and forged receipts cannot be reused."""
    cid = "forged-rec"
    init_project(tmp_path, project_name="ForgeTest", track="micro")
    rp = receipt_path(tmp_path, cid, "08-implementation")
    rel = rp.relative_to(tmp_path).as_posix()
    assert rel.startswith(".digoo/state/receipts/")
    assert guard.evaluate_write(tmp_path, rel).allowed is False

    fail_cmd = f'"{sys.executable}" -c "import sys; sys.exit(1)"'
    write_json(
        tmp_path / "docs/architecture/quality-gates.json",
        {"stacks": [{"id": "be", "kind": "backend", "path": ".", "test_cmd": fail_cmd}]},
    )
    # Plant a forged PASS receipt missing engine_signed / quality_gates_sha256 / commands
    write_json(rp, {"overall_status": "PASS", "stage_id": "08-implementation", "diff_sha256": "", "commands": []})
    diags = run_quality_gates_config(tmp_path, change_id=cid, stage_id="08-implementation", track="micro")
    assert any(d.code == "TOOLCHAIN_CMD_FAILED" for d in diags)


def test_zero_execution_stacks_and_failed_or_empty_reports_fail_closed(tmp_path: Path) -> None:
    """P0: empty stacks, report failed>0, report total==0 all FAIL; derive does not blindly mark PASS."""
    cid = "zero-exec"
    write_json(tmp_path / "docs/architecture/quality-gates.json", {"stacks": []})
    d_empty = run_quality_gates_config(tmp_path, change_id=cid, stage_id="08-implementation", track="micro")
    assert any(d.code == "QG_EMPTY_COMMANDS" for d in d_empty)

    # Exit code 0 with failed=1 in Vitest JSON report -> TOOLCHAIN_REPORT_FAILED
    bad_rep = (
        "import json, pathlib; pathlib.Path('r.json').write_text(json.dumps("
        "{'numTotalTests': 1, 'numPassedTests': 0, 'numFailedTests': 1, 'testResults': []}))"
    )
    write_json(
        tmp_path / "docs/architecture/quality-gates.json",
        {
            "stacks": [
                {
                    "id": "be",
                    "kind": "backend",
                    "path": ".",
                    "test_cmd": f'"{sys.executable}" -c "{bad_rep}"',
                    "test_report_path": "r.json",
                }
            ]
        },
    )
    d_fail = run_quality_gates_config(tmp_path, change_id=cid, stage_id="08-implementation", track="micro", rerun=True)
    assert any(d.code == "TOOLCHAIN_REPORT_FAILED" for d in d_fail)

    # Exit code 0 with total=0 in Vitest JSON report -> TOOLCHAIN_REPORT_EMPTY
    zero_rep = (
        "import json, pathlib; pathlib.Path('r.json').write_text(json.dumps("
        "{'numTotalTests': 0, 'numPassedTests': 0, 'numFailedTests': 0, 'testResults': []}))"
    )
    write_json(
        tmp_path / "docs/architecture/quality-gates.json",
        {
            "stacks": [
                {
                    "id": "be",
                    "kind": "backend",
                    "path": ".",
                    "test_cmd": f'"{sys.executable}" -c "{zero_rep}"',
                    "test_report_path": "r.json",
                }
            ]
        },
    )
    d_zero = run_quality_gates_config(tmp_path, change_id=cid, stage_id="08-implementation", track="micro", rerun=True)
    assert any(d.code == "TOOLCHAIN_REPORT_EMPTY" for d in d_zero)

    # derive_tc_results_from_receipt must NOT mark status=PASS when report has no matching test
    ch = sample_change_ir(cid, has_frontend_ui=True)
    ch["test_cases"] = [{"id": "TC-900", "ac_ids": ["AC-001"], "level": "component", "summary": "Missing report"}]
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)
    write_text(tmp_path / "web/src/Foo.spec.ts", "it('TC-900', () => {});\n")
    derived = derive_tc_results_from_receipt(tmp_path, cid, {"commands": []})
    assert derived and derived[0]["status"] == "PENDING"


def test_directory_and_custom_prototype_hashed_and_frozen_after_stage06(tmp_path: Path) -> None:
    """P0: directory prototype/ and custom design_source.reference are SHA-256 hashed and guard-frozen."""
    cid = "order-crud"
    _advance_full_to_stage06(tmp_path, cid)

    write_text(tmp_path / f"changes/{cid}/design/prototype/index.html", "<html>v1</html>")
    write_text(tmp_path / "refs/custom-ui.html", "<html>custom v1</html>")
    write_text(
        tmp_path / f"changes/{cid}/design/ui-audit.md",
        "# UI Audit\n- PAGE-001\n\n## Requirements-UI Consistency Check\nOK.\n",
    )
    dag.set_design_source(tmp_path, cid, mode="user-provided", reference="refs/custom-ui.html")

    spec = load_workflow_spec()
    collected, missing = handoff.collect_stage_artifacts(
        tmp_path, spec, "06-ui-review", cid, active_flags={"has_frontend_ui": True}
    )
    assert missing == []
    by_path = {a["path"]: a for a in collected}
    assert f"changes/{cid}/design/prototype/" in by_path
    assert by_path[f"changes/{cid}/design/prototype/"]["is_dir"] is True
    assert len(by_path[f"changes/{cid}/design/prototype/"]["sha256"]) == 64
    assert "refs/custom-ui.html" in by_path
    assert by_path["refs/custom-ui.html"]["sha256"] == paths.sha256_file(tmp_path / "refs/custom-ui.html")

    # Mutating a file inside prototype/ changes its tree hash and fails verify_artifact_hashes
    write_text(tmp_path / f"changes/{cid}/design/prototype/index.html", "<html>tampered</html>")
    errs = handoff.verify_artifact_hashes(tmp_path, collected)
    assert any("prototype/" in e for e in errs)
    write_text(tmp_path / f"changes/{cid}/design/prototype/index.html", "<html>v1</html>")

    dag.finish_stage(tmp_path, "06", change_id=cid, summary="ok")
    dag.approve(tmp_path, "06", change_id=cid, approver="alice", transition=True)

    # Custom reference is now frozen by guard, AND set_design_source is blocked in Stage 07+
    dec = guard.evaluate_write(tmp_path, "refs/custom-ui.html")
    assert dec.allowed is False and dec.rule == "completed-stage-frozen"
    with pytest.raises(TransitionError, match="Cannot modify design_source"):
        dag.set_design_source(tmp_path, cid, mode="user-provided", reference="mcp://other")


def test_ui_change_cannot_manually_skip_stage06_and_stage07_requires_design_source(tmp_path: Path) -> None:
    """P0: manual skip-stage 06 blocked when has_frontend_ui=true; Stage 07 rejects missing design_source on full."""
    cid = "order-crud"
    _advance_full_to_stage06(tmp_path, cid)

    with pytest.raises(TransitionError, match="Cannot skip Stage 06"):
        dag.skip_stage(tmp_path, "06", change_id=cid, reason="trying to bypass")

    # Even if someone forces Stage 07 without design_source on full UI track, change-contract fails
    r07 = run_single_gate(
        "change-contract",
        RunContext(root=tmp_path, change_id=cid, stage_id="07-detailed-design", track="full", has_frontend_ui=True),
    )
    assert r07.status == GateStatus.FAIL
    assert "DESIGN_SOURCE_MISSING" in {d.code for d in r07.diagnostics}
