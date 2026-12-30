"""Regression tests for P0/P1 stage logic optimizations."""
from __future__ import annotations

import json
import sys
from pathlib import Path

from conftest import sample_baseline_manifest, sample_change_ir, sample_development_mode, sample_domain_ir, sample_roadmap_ir, write_json, write_text

from digoo.cli.init_cmd import init_project
from digoo.cli.main import main as cli_main
from digoo.domain import GateStatus, RunContext
from digoo.engine import context as ctx_engine
from digoo.engine import dag, guard
from digoo.gates import run_single_gate, run_stage_gates
from digoo.gates.verify import receipt_path
from digoo.storage import ir_store


def _advance_to_micro_07(tmp_path: Path, cid: str = "hotfix-one") -> None:
    init_project(tmp_path, project_name="MicroDemo", track="micro")
    write_text(tmp_path / "docs/project/toolchain-report.md", "# Toolchain\nPython 3.11\n")
    dag.finish_stage(tmp_path, "01", summary="ok")
    dag.approve(tmp_path, "01", approver="alice", transition=True)
    dag.start_change(tmp_path, cid)


def test_quality_tests_runs_before_test_evidence_integrity(tmp_path: Path) -> None:
    """P0: serial `quality-tests` must emit receipt BEFORE `test-evidence-integrity` reads it."""
    cid = "receipt-order"
    _advance_to_micro_07(tmp_path, cid)
    write_json(
        tmp_path / "docs/architecture/quality-gates.json",
        {
            "stacks": [
                {
                    "id": "backend",
                    "kind": "backend",
                    "path": ".",
                    "test_cmd": f'"{sys.executable}" -c "print(1)"',
                }
            ]
        },
    )
    ch = sample_change_ir(cid, has_frontend_ui=False)
    ch["track"] = "micro"
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)
    ir_store.render_markdown_views(tmp_path, change_id=cid)
    dag.finish_stage(tmp_path, "07", change_id=cid, summary="design ok")
    dag.approve(tmp_path, "07", change_id=cid, approver="alice", transition=True)

    write_json(
        tmp_path / f"changes/{cid}/evidence/builder-verification.json",
        {"builder_identity": "b1", "verdict": "PASS"},
    )
    assert not receipt_path(tmp_path, cid, "08-implementation").is_file()

    reports = run_stage_gates(
        RunContext(root=tmp_path, change_id=cid, stage_id="08-implementation", track="micro", has_frontend_ui=False)
    )
    by_id = {r.gate_id: r for r in reports}
    assert by_id["quality-tests"].status == GateStatus.PASS
    assert by_id["test-evidence-integrity"].status == GateStatus.PASS
    assert receipt_path(tmp_path, cid, "08-implementation").is_file()


def test_micro_scaffold_and_context_stay_lightweight(tmp_path: Path) -> None:
    """P0/P1: micro track omits Stage 05 discovery/research stubs and avoids spurious Stage 07 ext warning."""
    cid = "micro-clean"
    _advance_to_micro_07(tmp_path, cid)

    raw_ir = json.loads(ir_store.change_ir_path(tmp_path, cid).read_text(encoding="utf-8"))
    assert "requirements_discovery" not in raw_ir
    assert "competitor_research" not in raw_ir

    # Populate minimal Stage 07 fields without Stage 05 discovery/research blocks
    raw_ir.update(
        {
            "title": "Fix off-by-one",
            "has_frontend_ui": False,
            "has_api": False,
            "target_platforms": ["backend"],
            "acceptance_criteria": [{"id": "AC-001", "description": "Bug fixed."}],
            "development_mode": sample_development_mode("existing", reviewed_paths=["src/fix.py"]),
            "slice": {"owned": ["src/fix.py"], "integration": []},
            "test_cases": [{"id": "TC-001", "ac_ids": ["AC-001"], "level": "unit", "summary": "Regression test"}],
        }
    )
    write_json(ir_store.change_ir_path(tmp_path, cid), raw_ir)
    diags = ir_store.validate_change_ir(tmp_path, cid, phase="design", has_frontend_ui=False)
    assert diags == []

    ctx07 = ctx_engine.build_stage_context(tmp_path, "07", change_id=cid)
    assert "preflight_warning" not in ctx07


def test_cross_lane_baseline_drift_blocked_on_check_entry(tmp_path: Path) -> None:
    """P1: tampering baseline-manifest.json outside amend-baseline blocks Stage 05 entry."""
    init_project(tmp_path, project_name="DriftDemo", track="full")
    write_text(tmp_path / "docs/project/toolchain-report.md", "# Toolchain\nPython 3.11\n")
    dag.finish_stage(tmp_path, "01", summary="ok")
    dag.approve(tmp_path, "01", approver="alice", transition=True)

    write_json(ir_store.domain_ir_path(tmp_path), sample_domain_ir())
    ir_store.render_markdown_views(tmp_path)
    dag.finish_stage(tmp_path, "02", summary="ok")
    dag.approve(tmp_path, "02", approver="alice", transition=True)

    write_text(tmp_path / "docs/architecture/architecture.md", "# Arch\nModular.\n")
    write_json(tmp_path / "docs/architecture/baseline-manifest.json", sample_baseline_manifest())
    dag.finish_stage(tmp_path, "03", summary="ok")
    dag.approve(tmp_path, "03", approver="alice", transition=True)

    write_json(ir_store.roadmap_ir_path(tmp_path), sample_roadmap_ir())
    ir_store.render_markdown_views(tmp_path)
    dag.finish_stage(tmp_path, "04", summary="ok")
    dag.approve(tmp_path, "04", approver="alice", transition=True)
    dag.start_change(tmp_path, "order-crud")

    assert dag.check_entry(tmp_path, "05-feature-spec", change_id="order-crud") == []

    mpath = tmp_path / "docs/architecture/baseline-manifest.json"
    tampered = json.loads(mpath.read_text(encoding="utf-8"))
    tampered["extra"] = "tampered"
    write_json(mpath, tampered)

    errs = dag.check_entry(tmp_path, "05-feature-spec", change_id="order-crud")
    assert any("drifted outside amend-baseline" in e for e in errs)


def test_footprint_delta_frozen_after_stage_09(tmp_path: Path) -> None:
    """P1: exceptions.json is editable in Stage 08/09, frozen after Stage 09 completes."""
    cid = "delta-freeze"
    _advance_to_micro_07(tmp_path, cid)
    ch = sample_change_ir(cid, has_frontend_ui=False)
    ch["track"] = "micro"
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)
    ir_store.render_markdown_views(tmp_path, change_id=cid)
    dag.finish_stage(tmp_path, "07", change_id=cid, summary="ok")
    dag.approve(tmp_path, "07", change_id=cid, approver="alice", transition=True)

    delta_rel = f"changes/{cid}/evidence/exceptions.json"
    assert guard.evaluate_write(tmp_path, delta_rel).allowed

    write_json(tmp_path / f"changes/{cid}/evidence/builder-verification.json", {"builder_identity": "b1", "verdict": "PASS"})
    write_json(tmp_path / delta_rel, {"exceptions": [{"id": "EXC-1", "kind": "footprint_delta", "path": "src/util.py", "reason": "helper"}]})
    dag.finish_stage(tmp_path, "08", change_id=cid, summary="ok")
    dag.approve(tmp_path, "08", change_id=cid, approver="alice", transition=True)

    # Reviewer can still add approval during Stage 09
    assert guard.evaluate_write(tmp_path, delta_rel).allowed

    write_json(
        tmp_path / delta_rel,
        {"exceptions": [{"id": "EXC-1", "kind": "footprint_delta", "status": "APPROVED", "path": "src/util.py", "reason": "helper", "approved_by": "r2"}]},
    )
    write_json(
        tmp_path / f"changes/{cid}/evidence/independent-verification.json",
        {"builder_identity": "b1", "reviewer_identity": "r2", "verdict": "PASS"},
    )
    write_text(tmp_path / f"changes/{cid}/evidence/independent-verification.md", "# Verify\nPASS\n")
    dag.finish_stage(tmp_path, "09", change_id=cid, summary="ok")
    dag.approve(tmp_path, "09", change_id=cid, approver="alice", transition=True)

    dec = guard.evaluate_write(tmp_path, delta_rel)
    assert not dec.allowed
    assert dec.rule == "completed-stage-frozen"


def test_journey_test_file_hardening_and_non_js_platform_support(tmp_path: Path) -> None:
    """P1: reject path traversal and hollow JS test in Stage 09, allow non-JS native UI test referencing TC."""
    cid = "ui-hardening"
    init_project(tmp_path, project_name="UiHard", track="standard")
    ch = sample_change_ir(cid, has_frontend_ui=True)
    ch["track"] = "standard"
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)

    # Non-JS Kotlin Compose test referencing TC-001 -> must NOT be falsely rejected as hollow
    kt_rel = "android/src/test/OrderScreenTest.kt"
    write_text(tmp_path / kt_rel, "fun test_TC_001() { /* TC-001 Compose test */ }\n")
    write_json(
        tmp_path / f"changes/{cid}/evidence/builder-verification.json",
        {
            "builder_identity": "b1",
            "verdict": "PASS",
            "tc_results": [
                {
                    "tc_id": "TC-001",
                    "declared_level": "component",
                    "executed_level": "component",
                    "test_file": kt_rel,
                    "status": "PASS",
                }
            ],
        },
    )
    r_kt = run_single_gate(
        "test-evidence-integrity",
        RunContext(root=tmp_path, change_id=cid, stage_id="08-implementation", track="standard", has_frontend_ui=True),
    )
    assert r_kt.status == GateStatus.PASS

    # Stage 09 journey_checks: hollow JS util file & path traversal must both be rejected
    util_rel = "web/src/utils/helper.spec.ts"
    write_text(tmp_path / util_rel, "it('adds numbers', () => expect(1 + 1).toBe(2));\n")
    write_text(tmp_path / f"changes/{cid}/evidence/independent-verification.md", "# Verify\nPASS\n")
    for bad_file in ("../outside.spec.ts", util_rel):
        write_json(
            tmp_path / f"changes/{cid}/evidence/independent-verification.json",
            {
                "builder_identity": "b1",
                "reviewer_identity": "r2",
                "verdict": "PASS",
                "test_runs": [{"name": "ui", "status": "PASS"}],
                "verification_env": {"mode": "local-live", "used_stubs": False, "target": "http://127.0.0.1:5173"},
                "journey_checks": [
                    {
                        "journey_id": "JRN-001",
                        "reachability_trace": "render -> click -> createOrder -> ORDER_SAVED",
                        "verified_by_test_file": bad_file,
                        "verdict": "PASS",
                    }
                ],
            },
        )
        r_iv = run_single_gate(
            "independent-verification",
            RunContext(root=tmp_path, change_id=cid, stage_id="09-independent-verify", track="standard", has_frontend_ui=True),
        )
        assert "IV_JOURNEY_STATIC_SUBSTITUTION" in {d.code for d in r_iv.diagnostics}


def test_acceptance_audit_and_ci_check_parity(tmp_path: Path, capsys) -> None:
    """P1: acceptance-audit fails closed when IV JSON missing; ci-check checks receipts & test_runs."""
    cid = "ci-parity"
    _advance_to_micro_07(tmp_path, cid)
    ch = sample_change_ir(cid, has_frontend_ui=False)
    ch["track"] = "micro"
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)
    ir_store.render_markdown_views(tmp_path, change_id=cid)
    dag.finish_stage(tmp_path, "07", change_id=cid, summary="ok")
    dag.approve(tmp_path, "07", change_id=cid, approver="alice", transition=True)

    # acceptance-audit fails closed if independent-verification.json is absent
    write_text(tmp_path / f"changes/{cid}/evidence/acceptance.md", "# Acceptance\nStage 09 PASS\n")
    r_acc = run_single_gate(
        "acceptance-audit",
        RunContext(root=tmp_path, change_id=cid, stage_id="10-acceptance", track="standard"),
    )
    assert "ACCEPTANCE_IV_MISSING" in {d.code for d in r_acc.diagnostics}

    # ci-check detects missing independent-test-receipt.json when quality-gates.json is configured
    write_json(
        tmp_path / f"changes/{cid}/evidence/builder-verification.json",
        {"builder_identity": "b1", "verdict": "PASS"},
    )
    dag.finish_stage(tmp_path, "08", change_id=cid, summary="ok")
    dag.approve(tmp_path, "08", change_id=cid, approver="alice", transition=True)
    write_json(
        tmp_path / f"changes/{cid}/evidence/independent-verification.json",
        {"builder_identity": "b1", "reviewer_identity": "r2", "verdict": "PASS"},
    )
    write_text(tmp_path / f"changes/{cid}/evidence/independent-verification.md", "# Verify\nPASS\n")
    dag.finish_stage(tmp_path, "09", change_id=cid, summary="ok")
    dag.approve(tmp_path, "09", change_id=cid, approver="alice", transition=True)

    write_json(
        tmp_path / "docs/architecture/quality-gates.json",
        {"stacks": [{"id": "be", "kind": "backend", "path": ".", "test_cmd": f'"{sys.executable}" -c "print(1)"'}]},
    )
    rc = cli_main(["ci-check", "--root", str(tmp_path), "--change-id", cid])
    assert rc == 1
    assert "independent-test-receipt.json" in capsys.readouterr().out


def test_p2_table_scoped_sql_corrupt_json_and_project_scaffold(tmp_path: Path, capsys) -> None:
    """P2: table-scoped SQL check avoids cross-table false pass, corrupt JSON fails closed, ir scaffold works."""
    # 1. `digoo ir scaffold` creates starter templates non-destructively
    rc1 = cli_main(["ir", "--root", str(tmp_path), "scaffold", "--stage", "all"])
    assert rc1 == 0
    out1 = json.loads(capsys.readouterr().out)
    assert set(out1["created"]) == {
        ".digoo/ir/domain.json",
        "docs/architecture/baseline-manifest.json",
        ".digoo/ir/roadmap.json",
    }
    rc2 = cli_main(["ir", "--root", str(tmp_path), "scaffold", "--stage", "02"])
    assert rc2 == 0
    out2 = json.loads(capsys.readouterr().out)
    assert out2["created"] == []
    assert out2["skipped"] == [".digoo/ir/domain.json"]

    # 2. Table-scoped SQL check rejects `orders.status` when `status` only exists on `users`
    cid = "sql-scope"
    ch = sample_change_ir(cid, has_frontend_ui=False, has_api=True)
    ch["field_mappings"] = [
        {"api_field": "status", "db_column": "orders.status", "dto_field": "status"},
    ]
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)
    write_json(
        tmp_path / f"changes/{cid}/api/openapi.json",
        {
            "openapi": "3.0.3",
            "info": {"title": "Orders", "version": "1.0"},
            "paths": {
                "/orders": {
                    "get": {
                        "operationId": "getOrder",
                        "responses": {
                            "200": {
                                "description": "ok",
                                "content": {
                                    "application/json": {
                                        "schema": {
                                            "type": "object",
                                            "properties": {"status": {"type": "string"}},
                                        }
                                    }
                                },
                            }
                        },
                    }
                }
            },
        },
    )
    write_text(
        tmp_path / "migrations/001_init.sql",
        "CREATE TABLE users (id INT, status VARCHAR(32));\nCREATE TABLE orders (id INT, crop_name VARCHAR(64));\n",
    )
    write_text(tmp_path / "src/orders/dto.py", "class OrderDTO:\n    status: str\n")
    r_fc = run_single_gate(
        "field-consistency-code",
        RunContext(root=tmp_path, change_id=cid, stage_id="08-implementation", track="full"),
    )
    assert "FIELD_SQL_COLUMN_MISSING" in {d.code for d in r_fc.diagnostics}

    # 3. Corrupt Change IR JSON emits explicit parse error instead of silently passing
    write_text(ir_store.change_ir_path(tmp_path, cid), "{broken json")
    r_te = run_single_gate(
        "test-evidence-integrity",
        RunContext(root=tmp_path, change_id=cid, stage_id="08-implementation", track="full"),
    )
    assert "TE_IR_PARSE" in {d.code for d in r_te.diagnostics}
    write_json(
        tmp_path / f"changes/{cid}/evidence/independent-verification.json",
        {"builder_identity": "b1", "reviewer_identity": "r2", "verdict": "PASS"},
    )
    write_text(tmp_path / f"changes/{cid}/evidence/independent-verification.md", "# Verify\nPASS\n")
    r_iv = run_single_gate(
        "independent-verification",
        RunContext(root=tmp_path, change_id=cid, stage_id="09-independent-verify", track="full"),
    )
    assert "IV_IR_PARSE" in {d.code for d in r_iv.diagnostics}

