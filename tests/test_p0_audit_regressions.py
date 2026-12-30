"""Negative regression tests solidifying all 6 P0 audit findings."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from conftest import (
    sample_baseline_manifest,
    sample_change_ir,
    sample_domain_ir,
    sample_roadmap_ir,
    write_json,
    write_text,
)

from digoo.analyzers.footprint import compute_diff_snapshot
from digoo.cli.init_cmd import init_project
from digoo.domain import GateStatus, RunContext, TransitionError
from digoo.engine import dag, guard, handoff
from digoo.gates import run_single_gate
from digoo.gates.verify import _parse_test_report, receipt_path, run_quality_gates_config
from digoo.storage import ir_store, paths, state_store


def _advance_full_project_baseline(root: Path) -> None:
    init_project(root, project_name="P0Audit", track="full")
    write_text(root / "docs/project/toolchain-report.md", "# Toolchain\nPython 3.11\n")
    dag.finish_stage(root, "01", summary="ok")
    dag.approve(root, "01", approver="alice", transition=True)
    write_json(ir_store.domain_ir_path(root), sample_domain_ir())
    ir_store.render_markdown_views(root)
    dag.finish_stage(root, "02", summary="ok")
    dag.approve(root, "02", approver="alice", transition=True)
    write_text(root / "docs/architecture/architecture.md", "# Arch\nClean.\n")
    write_json(root / "docs/architecture/baseline-manifest.json", sample_baseline_manifest())
    dag.finish_stage(root, "03", summary="ok")
    dag.approve(root, "03", approver="alice", transition=True)
    write_json(ir_store.roadmap_ir_path(root), sample_roadmap_ir())
    ir_store.render_markdown_views(root)
    dag.finish_stage(root, "04", summary="ok")
    dag.approve(root, "04", approver="alice", transition=True)


def _advance_to_stage_08(root: Path, cid: str) -> None:
    _advance_full_project_baseline(root)
    dag.start_change(root, cid)
    ch = sample_change_ir(cid, has_frontend_ui=False)
    ch["track"] = "full"
    write_json(ir_store.change_ir_path(root, cid), ch)
    ir_store.render_markdown_views(root, change_id=cid)
    dag.finish_stage(root, "05", change_id=cid, summary="spec ok")
    dag.approve(root, "05", change_id=cid, approver="alice", transition=True)
    # No UI -> Stage 06 auto-skipped to Stage 07
    ir_store.render_markdown_views(root, change_id=cid)
    dag.finish_stage(root, "07", change_id=cid, summary="design ok")
    dag.approve(root, "07", change_id=cid, approver="alice", transition=True)


def test_p0_1_baseline_manifest_frozen_no_self_waiver_and_all_change_entries_verified(tmp_path: Path) -> None:
    cid = "order-crud"
    _advance_to_stage_08(tmp_path, cid)

    # 1. Stage 08 cannot write frozen baseline-manifest.json
    dec = guard.evaluate_write(tmp_path, "docs/architecture/baseline-manifest.json")
    assert not dec.allowed
    assert dec.rule == "completed-stage-frozen"

    # 2. Raw self-waiver in baseline-manifest.json does NOT bypass quality-gates check
    manifest = json.loads((tmp_path / "docs/architecture/baseline-manifest.json").read_text(encoding="utf-8"))
    manifest["quality_gates_waiver"] = {"reason": "builder self waiver"}
    write_json(tmp_path / "docs/architecture/baseline-manifest.json", manifest)
    diags = run_quality_gates_config(
        tmp_path, change_id=cid, stage_id="08-implementation", has_frontend_ui=False, track="full"
    )
    assert any(d.code == "QG_CONFIG_MISSING" for d in diags)

    # 3. Baseline SHA drift MUST be caught at Stage 08 entry (not just the first Change stage)
    errs08 = dag.check_entry(tmp_path, "08-implementation", change_id=cid)
    assert any("drifted outside amend-baseline" in e for e in errs08)

    # 4. Approved waiver via protected state/event log DOES pass
    dag.approve_quality_gates_waiver(tmp_path, approver="tech-lead", reason="External hardware rig runs tests")
    assert (
        run_quality_gates_config(
            tmp_path, change_id=cid, stage_id="08-implementation", has_frontend_ui=False, track="full"
        )
        == []
    )


def test_p0_2_digoo_evidence_protected_and_approval_packet_sha_pinned(tmp_path: Path) -> None:
    cid = "order-crud"
    _advance_to_stage_08(tmp_path, cid)

    for rel in (
        f".digoo/evidence/changes/{cid}/07-detailed-design-review.json",
        f".digoo/evidence/changes/{cid}/07-detailed-design-handoff.md",
        f".digoo/evidence/changes/{cid}/handoff-07-detailed-design--08-implementation.json",
    ):
        dec = guard.evaluate_write(tmp_path, rel)
        assert not dec.allowed, f"Expected guard to block {rel}"
        assert dec.rule == "protected-state-dir"

    # Tampering with review packet AND handoff manifest fails against protected state approval pin
    pkt_path = handoff.review_packet_path(tmp_path, "07-detailed-design", cid)
    pkt_doc = json.loads(pkt_path.read_text(encoding="utf-8"))
    pkt_doc["summary"] = "TAMPERED"
    state_store.atomic_write_json(pkt_path, pkt_doc)
    new_pkt_sha = paths.sha256_file(pkt_path)

    hm_path = handoff.handoff_manifest_path(tmp_path, "07-detailed-design", "08-implementation", cid)
    hm_doc = json.loads(hm_path.read_text(encoding="utf-8"))
    hm_doc["review_packet_sha256"] = new_pkt_sha  # attacker updated handoff too!
    state_store.atomic_write_json(hm_path, hm_doc)

    errs = handoff.verify_handoff_manifest(tmp_path, hm_path)
    assert any("protected state approval pin" in e for e in errs)


def test_p0_3_stage09_requires_tc_results_and_report_parser_filters_skipped_and_untruncated(tmp_path: Path) -> None:
    cid = "ui-tc"
    ch = sample_change_ir(cid, has_frontend_ui=True)
    ch["test_cases"] = [
        {"id": "TC-001", "ac_ids": ["AC-001"], "level": "component", "polarity": "positive", "summary": "renders"},
    ]
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)
    write_json(tmp_path / f"changes/{cid}/evidence/independent-verification.json", {"verdict": "PASS"})
    rep = run_single_gate(
        "test-evidence-integrity",
        RunContext(root=tmp_path, change_id=cid, stage_id="09-independent-verify", track="full", has_frontend_ui=True),
    )
    assert rep.status == GateStatus.FAIL
    assert "TC_RESULTS_MISSING" in {d.code for d in rep.diagnostics}

    # JUnit XML: skipped tests are excluded from passed & tests
    junit_xml = tmp_path / "junit.xml"
    junit_xml.write_text(
        '<testsuite tests="3" failures="0" errors="0" skipped="1">'
        '<testcase name="TC-001 ok"/>'
        '<testcase name="TC-002 skipped"><skipped/></testcase>'
        '<testcase name="TC-003 pass"/>'
        "</testsuite>",
        encoding="utf-8",
    )
    parsed_junit = _parse_test_report(junit_xml)
    assert parsed_junit is not None
    assert parsed_junit["passed"] == 2
    assert parsed_junit["skipped"] == 1
    assert parsed_junit["tests"] == ["TC-001 ok", "TC-003 pass"]

    # Vitest JSON: pending/skipped excluded, >200 passing tests NOT truncated
    vitest_json = tmp_path / "vitest.json"
    assertions = [
        {"fullName": f"TC-{i:04d} passes", "status": "passed"} for i in range(1, 211)
    ] + [
        {"fullName": "TC-SKIP pending", "status": "pending"},
        {"fullName": "TC-TODO todo", "status": "todo"},
        {"fullName": "TC-SKIP2 skipped", "status": "skipped"},
    ]
    vitest_json.write_text(
        json.dumps(
            {
                "numTotalTests": 213,
                "numPassedTests": 210,
                "numFailedTests": 0,
                "numPendingTests": 2,
                "numTodoTests": 1,
                "testResults": [{"assertionResults": assertions}],
            }
        ),
        encoding="utf-8",
    )
    parsed_vt = _parse_test_report(vitest_json)
    assert parsed_vt is not None
    assert len(parsed_vt["tests"]) == 210
    assert parsed_vt["skipped"] == 3
    assert "TC-0210 passes" in parsed_vt["tests"]
    assert not any("SKIP" in t or "TODO" in t for t in parsed_vt["tests"])

    # Playwright JSON: skipped specs excluded from tests
    pw_json = tmp_path / "pw.json"
    pw_json.write_text(
        json.dumps(
            {
                "stats": {"expected": 1, "unexpected": 0, "skipped": 1},
                "suites": [
                    {
                        "specs": [
                            {"title": "TC-PW-PASS", "tests": [{"status": "expected", "results": [{"status": "passed"}]}]},
                            {"title": "TC-PW-SKIP", "tests": [{"status": "skipped", "results": [{"status": "skipped"}]}]},
                        ]
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    parsed_pw = _parse_test_report(pw_json)
    assert parsed_pw is not None
    assert parsed_pw["passed"] == 1
    assert parsed_pw["skipped"] == 1
    assert parsed_pw["tests"] == ["TC-PW-PASS"]


def test_p0_4_ir_render_respects_guard_and_never_overwrites_frozen_views(tmp_path: Path) -> None:
    cid = "order-crud"
    _advance_full_project_baseline(tmp_path)
    dag.start_change(tmp_path, cid)
    ch = sample_change_ir(cid, has_frontend_ui=False)
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)

    # In Stage 05, render MUST write proposal.md only (NOT future-stage design.md or traceability.md)
    written_05 = ir_store.render_markdown_views(tmp_path, change_id=cid)
    assert f"changes/{cid}/proposal.md" in written_05
    assert f"changes/{cid}/design.md" not in written_05
    assert f"changes/{cid}/traceability.md" not in written_05
    assert not (tmp_path / f"changes/{cid}/design.md").exists()
    assert not (tmp_path / f"changes/{cid}/traceability.md").exists()

    # Advance to Stage 07 and freeze
    dag.finish_stage(tmp_path, "05", change_id=cid, summary="ok")
    dag.approve(tmp_path, "05", change_id=cid, approver="alice", transition=True)
    written_07 = ir_store.render_markdown_views(tmp_path, change_id=cid)
    assert f"changes/{cid}/design.md" in written_07
    assert f"changes/{cid}/traceability.md" in written_07
    dag.finish_stage(tmp_path, "07", change_id=cid, summary="ok")
    dag.approve(tmp_path, "07", change_id=cid, approver="alice", transition=True)

    des_before = (tmp_path / f"changes/{cid}/design.md").read_text(encoding="utf-8")
    tr_before = (tmp_path / f"changes/{cid}/traceability.md").read_text(encoding="utf-8")
    ch["title"] = "MUTATED AFTER FREEZE"
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)

    # Explicit render MUST NOT overwrite frozen design.md or traceability.md
    w_exp = ir_store.render_markdown_views(tmp_path, change_id=cid)
    assert f"changes/{cid}/design.md" not in w_exp
    assert f"changes/{cid}/traceability.md" not in w_exp
    assert (tmp_path / f"changes/{cid}/design.md").read_text(encoding="utf-8") == des_before
    assert (tmp_path / f"changes/{cid}/traceability.md").read_text(encoding="utf-8") == tr_before

    # Bulk render (and append-roadmap) MUST NOT overwrite frozen design.md or traceability.md
    w_bulk = ir_store.render_markdown_views(tmp_path)
    assert f"changes/{cid}/design.md" not in w_bulk
    assert f"changes/{cid}/traceability.md" not in w_bulk
    dag.append_roadmap_change(tmp_path, {"id": "extra-chg", "dependencies": []}, approver="alice")
    assert (tmp_path / f"changes/{cid}/design.md").read_text(encoding="utf-8") == des_before
    assert (tmp_path / f"changes/{cid}/traceability.md").read_text(encoding="utf-8") == tr_before


def test_p0_5_cross_track_start_rejected_and_project_reopen_cascades(tmp_path: Path) -> None:
    # micro project cannot start standard or full Change
    micro_dir = tmp_path / "micro_proj"
    init_project(micro_dir, project_name="MicroP", track="micro")
    write_text(micro_dir / "docs/project/toolchain-report.md", "# Toolchain\nPython 3.11\n")
    dag.finish_stage(micro_dir, "01", summary="ok")
    dag.approve(micro_dir, "01", approver="alice", transition=True)
    with pytest.raises(TransitionError, match="missing required baseline stage"):
        dag.start_change(micro_dir, "chg-std", track="standard")
    with pytest.raises(TransitionError, match="missing required baseline stage"):
        dag.start_change(micro_dir, "chg-full", track="full")

    # standard project cannot start full Change
    std_dir = tmp_path / "std_proj"
    init_project(std_dir, project_name="StdP", track="standard")
    write_text(std_dir / "docs/project/toolchain-report.md", "# Toolchain\nPython 3.11\n")
    dag.finish_stage(std_dir, "01", summary="ok")
    dag.approve(std_dir, "01", approver="alice", transition=True)
    write_text(std_dir / "docs/architecture/architecture.md", "# Arch\nOK\n")
    write_json(std_dir / "docs/architecture/baseline-manifest.json", sample_baseline_manifest())
    dag.finish_stage(std_dir, "03", summary="ok")
    dag.approve(std_dir, "03", approver="alice", transition=True)
    with pytest.raises(TransitionError, match="missing required baseline stage"):
        dag.start_change(std_dir, "chg-full", track="full")

    # Project Stage 03 reopen cascades invalidation to active Change lane
    full_dir = tmp_path / "full_proj"
    cid = "order-crud"
    _advance_to_stage_08(full_dir, cid)
    c_before = state_store.load_change_state(full_dir, cid)
    assert c_before["lane"]["current_step"] == "08-implementation"
    assert "07-detailed-design" in c_before["lane"]["completed_steps"]

    res = dag.reopen(full_dir, "03", reason="revisit arch")
    assert cid in res.get("invalidated_changes", [])
    c_after = state_store.load_change_state(full_dir, cid)
    assert c_after["lane"]["completed_steps"] == []
    assert c_after["lane"]["current_step"] == "05-feature-spec"


def test_p0_6_acceptance_audit_checks_live_diff_and_baseline_writeback(tmp_path: Path) -> None:
    cid = "order-crud"
    _advance_to_stage_08(tmp_path, cid)
    ch = json.loads(ir_store.change_ir_path(tmp_path, cid).read_text(encoding="utf-8"))
    ch["baseline_impact"] = {"classification": "COMPATIBLE_EXTEND", "notes": "adds field"}
    # Update IR directly (simulating approved contract) for Stage 10 gate test
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)

    write_text(tmp_path / "src/app.py", "def run(): return 1\n")
    snap_09 = compute_diff_snapshot(tmp_path, change_id=cid)
    write_json(
        tmp_path / f"changes/{cid}/evidence/independent-verification.json",
        {"verdict": "PASS", "diff_sha256": snap_09["diff_sha256"]},
    )
    write_text(
        tmp_path / f"changes/{cid}/evidence/acceptance.md",
        "# Acceptance\nStage 09 PASS.\n\n## Baseline Write-Back\nUpdated architecture.md.\n",
    )

    ctx10 = RunContext(root=tmp_path, change_id=cid, stage_id="10-acceptance", track="full")
    # Without baseline amendment completed -> ACCEPTANCE_BASELINE_NOT_UPDATED
    r_no_wb = run_single_gate("acceptance-audit", ctx10)
    assert "ACCEPTANCE_BASELINE_NOT_UPDATED" in {d.code for d in r_no_wb.diagnostics}

    # Stuck in UNDER_AMENDMENT -> ACCEPTANCE_BASELINE_NOT_FROZEN
    dag.amend_baseline_start(tmp_path, reason="writeback", change_id=cid)
    r_under = run_single_gate("acceptance-audit", ctx10)
    assert "ACCEPTANCE_BASELINE_NOT_FROZEN" in {d.code for d in r_under.diagnostics}

    # Complete amendment (updating baseline manifest SHA)
    write_text(tmp_path / "docs/architecture/architecture.md", "# Arch\nUpdated for order-crud.\n")
    mpath = tmp_path / "docs/architecture/baseline-manifest.json"
    mdoc = json.loads(mpath.read_text(encoding="utf-8"))
    mdoc["amended_for"] = cid
    write_json(mpath, mdoc)
    dag.amend_baseline_finish(tmp_path, approver="alice", summary="Applied writeback", change_id=cid)

    # Matching diff & completed baseline amendment -> PASS
    assert run_single_gate("acceptance-audit", ctx10).status == GateStatus.PASS

    # Edit code AFTER Stage 09 -> ACCEPTANCE_DIFF_DRIFT
    write_text(tmp_path / "src/app.py", "def run(): return 2  # modified after 09!\n")
    r_drift = run_single_gate("acceptance-audit", ctx10)
    assert r_drift.status == GateStatus.FAIL
    assert "ACCEPTANCE_DIFF_DRIFT" in {d.code for d in r_drift.diagnostics}
