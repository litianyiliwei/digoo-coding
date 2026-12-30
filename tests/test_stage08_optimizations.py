"""Regression tests for Stage 08 workflow, gate, receipt-reuse, and waiver optimizations."""
from __future__ import annotations

import json
import sys
from pathlib import Path

from conftest import sample_baseline_manifest, sample_change_ir, write_json, write_text

from digoo.analyzers.footprint import check_change_footprint, compute_diff_snapshot
from digoo.analyzers.wiring import BackendWiringAnalyzer, FieldConsistencyAnalyzer
from digoo.cli.init_cmd import init_project
from digoo.cli.main import main as cli_main
from digoo.domain import GateStatus, RunContext
from digoo.engine import context as ctx_engine
from digoo.engine import dag, guard
from digoo.gates import run_single_gate
from digoo.gates.verify import receipt_path, run_quality_gates_config
from digoo.spec import load_workflow_spec
from digoo.storage import ir_store


def _setup_micro_at_08(tmp_path: Path, cid: str = "s08-opt") -> None:
    init_project(tmp_path, project_name="S08Opt", track="micro")
    write_text(tmp_path / "docs/project/toolchain-report.md", "# Toolchain\nPython 3.11\n")
    dag.finish_stage(tmp_path, "01", summary="ok")
    dag.approve(tmp_path, "01", approver="alice", transition=True)
    dag.start_change(tmp_path, cid)
    ch = sample_change_ir(cid, has_frontend_ui=False, has_api=True)
    ch["track"] = "micro"
    ch["slice"] = {"owned": ["backend/**"], "integration": []}
    ch["field_mappings"] = [
        {"api_field": "itemName", "dto_field": "itemName", "db_column": "DERIVED"}
    ]
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)
    write_json(
        tmp_path / f"changes/{cid}/api/openapi.json",
        {
            "openapi": "3.0.3",
            "info": {"title": "Items", "version": "1.0"},
            "paths": {
                "/items": {
                    "get": {
                        "operationId": "listItems",
                        "responses": {
                            "200": {
                                "description": "ok",
                                "content": {
                                    "application/json": {
                                        "schema": {
                                            "type": "object",
                                            "properties": {"itemName": {"type": "string"}},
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
    ir_store.render_markdown_views(tmp_path, change_id=cid)
    dag.finish_stage(tmp_path, "07", change_id=cid, summary="design ok")
    dag.approve(tmp_path, "07", change_id=cid, approver="alice", transition=True)


def test_spec_declares_receipt_required_when_qg_and_static_waivers(tmp_path: Path) -> None:
    spec = load_workflow_spec()
    s08_arts = {a.path: a for a in spec.stages_by_id["08-implementation"].artifacts}
    rec_art = s08_arts[".digoo/state/receipts/<change-id>/test-execution-receipt.json"]
    assert rec_art.required is True
    assert rec_art.when == "has_quality_gates"

    ex_art = s08_arts["changes/<change-id>/evidence/exceptions.json"]
    assert ex_art.mutable_by_design is True
    assert ex_art.required is False
    assert "changes/<change-id>/evidence/exceptions.json" in {
        i.path for i in spec.stages_by_id["09-independent-verify"].inputs
    }
    assert spec.validate_io_closure() == []


def test_static_waivers_json_unblocks_stage08_and_enforces_stage09_reviewer(tmp_path: Path) -> None:
    cid = "sw-chg"
    _setup_micro_at_08(tmp_path, cid)

    # Frozen Stage 07 IR cannot be edited in Stage 08, while static-waivers.json CAN
    assert not guard.evaluate_write(tmp_path, f".digoo/ir/changes/{cid}.json").allowed
    sw_rel = f"changes/{cid}/evidence/static-waivers.json"
    assert guard.evaluate_write(tmp_path, sw_rel).allowed

    write_text(
        tmp_path / "backend/ItemController.java",
        'public class ItemController { void f() { view.put("itemName", "seed"); } }\n',
    )
    assert BackendWiringAnalyzer().analyze(RunContext(root=tmp_path, change_id=cid))

    # Unapproved waiver request without reviewer MUST NOT suppress static-analysis findings
    write_json(
        tmp_path / sw_rel,
        {
            "waivers": [
                {
                    "rule": "BACKEND_HARDCODED_RESPONSE",
                    "path": "backend/ItemController.java",
                    "reason": "Seed display label for fixture",
                }
            ]
        },
    )
    assert BackendWiringAnalyzer().analyze(RunContext(root=tmp_path, change_id=cid)) != []

    # With explicit reviewer approval, finding is suppressed and Stage 08 can proceed
    write_json(
        tmp_path / sw_rel,
        {
            "waivers": [
                {
                    "rule": "BACKEND_HARDCODED_RESPONSE",
                    "path": "backend/ItemController.java",
                    "reason": "Seed display label for fixture",
                    "reviewer": "r2",
                    "status": "APPROVED",
                }
            ]
        },
    )
    assert BackendWiringAnalyzer().analyze(RunContext(root=tmp_path, change_id=cid)) == []

    # Advance to Stage 09, then drop reviewer -> must fail closed with STATIC_WAIVER_UNAPPROVED
    snap08 = compute_diff_snapshot(tmp_path, change_id=cid)
    write_json(
        tmp_path / f"changes/{cid}/evidence/builder-verification.json",
        {"builder_identity": "b1", "verdict": "PASS", "diff_sha256": snap08["diff_sha256"]},
    )
    dag.finish_stage(tmp_path, "08", change_id=cid, summary="ok")
    dag.approve(tmp_path, "08", change_id=cid, approver="alice", transition=True)
    write_json(
        tmp_path / sw_rel,
        {
            "waivers": [
                {
                    "rule": "BACKEND_HARDCODED_RESPONSE",
                    "path": "backend/ItemController.java",
                    "reason": "Seed display label for fixture",
                }
            ]
        },
    )

    write_json(
        tmp_path / f"changes/{cid}/evidence/independent-verification.json",
        {
            "builder_identity": "b1",
            "reviewer_identity": "r2",
            "verdict": "PASS",
            "diff_sha256": snap08["diff_sha256"],
            "test_runs": [{"name": "backend-unit", "status": "PASS"}],
        },
    )
    write_text(tmp_path / f"changes/{cid}/evidence/independent-verification.md", "# Verify\nPASS\n")
    r09_bad = run_single_gate(
        "independent-verification",
        RunContext(root=tmp_path, change_id=cid, stage_id="09-independent-verify", track="micro"),
    )
    assert "STATIC_WAIVER_UNAPPROVED" in {d.code for d in r09_bad.diagnostics}

    # Reviewer signs off -> passes Stage 09 and becomes frozen after approval
    write_json(
        tmp_path / sw_rel,
        {
            "waivers": [
                {
                    "rule": "BACKEND_HARDCODED_RESPONSE",
                    "path": "backend/ItemController.java",
                    "reason": "Seed display label for fixture",
                    "reviewer": "r2",
                }
            ]
        },
    )
    r09_ok = run_single_gate(
        "independent-verification",
        RunContext(root=tmp_path, change_id=cid, stage_id="09-independent-verify", track="micro"),
    )
    assert r09_ok.status == GateStatus.PASS
    dag.finish_stage(tmp_path, "09", change_id=cid, summary="ok")
    dag.approve(tmp_path, "09", change_id=cid, approver="alice", transition=True)
    # Canonical exceptions.json is frozen after Stage 09 approval
    assert not guard.evaluate_write(tmp_path, f"changes/{cid}/evidence/exceptions.json").allowed


def test_footprint_delta_accepts_requested_paths_alias(tmp_path: Path) -> None:
    cid = "fp-alias"
    ch = sample_change_ir(cid, has_frontend_ui=False)
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)
    write_json(
        tmp_path / f"changes/{cid}/evidence/footprint-delta.json",
        {"requested_paths": [{"path": "src/shared/http.ts", "reason": "shared paramsSerializer"}]},
    )
    assert check_change_footprint(tmp_path, cid, changed_files=["src/shared/http.ts"]) == []
    diags09 = check_change_footprint(
        tmp_path, cid, changed_files=["src/shared/http.ts"], require_delta_approval=True
    )
    assert any(d.code == "FOOTPRINT_DELTA_UNAPPROVED" for d in diags09)


def test_quality_gates_required_on_full_standard_and_waivable(tmp_path: Path) -> None:
    cid = "qg-req"
    d_full = run_quality_gates_config(
        tmp_path, change_id=cid, stage_id="08-implementation", has_frontend_ui=False, track="full"
    )
    assert any(d.code == "QG_CONFIG_MISSING" for d in d_full)

    d_std = run_quality_gates_config(
        tmp_path, change_id=cid, stage_id="08-implementation", has_frontend_ui=False, track="standard"
    )
    assert any(d.code == "QG_CONFIG_MISSING" for d in d_std)

    # micro track stays optional
    assert (
        run_quality_gates_config(
            tmp_path, change_id=cid, stage_id="08-implementation", has_frontend_ui=False, track="micro"
        )
        == []
    )

    # Unapproved self-waiver in baseline-manifest.json MUST be rejected
    manifest = sample_baseline_manifest()
    manifest["quality_gates_waiver"] = {"reason": "External hardware rig runs tests separately"}
    write_json(tmp_path / "docs/architecture/baseline-manifest.json", manifest)
    assert any(
        d.code == "QG_CONFIG_MISSING"
        for d in run_quality_gates_config(
            tmp_path, change_id=cid, stage_id="08-implementation", has_frontend_ui=False, track="full"
        )
    )

    # Approved waiver in protected state/event log allows bypassing when explicitly authorized
    from digoo.cli.init_cmd import init_project
    from digoo.engine import dag

    init_project(tmp_path, project_name="WaiverDemo", track="full")
    dag.approve_quality_gates_waiver(
        tmp_path, approver="lead-reviewer", reason="External hardware rig runs tests separately"
    )
    assert (
        run_quality_gates_config(
            tmp_path, change_id=cid, stage_id="08-implementation", has_frontend_ui=False, track="full"
        )
        == []
    )


def test_receipt_reuse_fail_fast_and_failure_log(tmp_path: Path) -> None:
    cid = "reuse-ff"
    counter_file = tmp_path / "docs" / "runs.txt"
    counter_file.parent.mkdir(parents=True, exist_ok=True)
    inc_cmd = (
        f'"{sys.executable}" -c "from pathlib import Path; '
        f"p=Path('docs/runs.txt'); p.write_text((p.read_text() if p.exists() else '') + 'x')\""
    )
    write_json(
        tmp_path / "docs/architecture/quality-gates.json",
        {"stacks": [{"id": "be", "kind": "backend", "path": ".", "test_cmd": inc_cmd}]},
    )

    d1 = run_quality_gates_config(tmp_path, change_id=cid, stage_id="08-implementation", track="micro")
    assert d1 == []
    assert counter_file.read_text(encoding="utf-8") == "x"

    # Second call with unchanged code & config reuses the PASS receipt
    d2 = run_quality_gates_config(tmp_path, change_id=cid, stage_id="08-implementation", track="micro")
    assert [d.code for d in d2] == ["QUALITY_TESTS_REUSED"]
    assert counter_file.read_text(encoding="utf-8") == "x"

    # rerun=True forces re-execution
    d3 = run_quality_gates_config(tmp_path, change_id=cid, stage_id="08-implementation", track="micro", rerun=True)
    assert d3 == []
    assert counter_file.read_text(encoding="utf-8") == "xx"

    # Fail-fast on typecheck skips unit tests and writes full failure log (>3 lines)
    fail_tc = (
        f'"{sys.executable}" -c "import sys; print(\'\\n\'.join(f\'line {{i}}\' for i in range(1, 15))); sys.exit(2)"'
    )
    write_json(
        tmp_path / "docs/architecture/quality-gates.json",
        {
            "stacks": [
                {
                    "id": "be",
                    "kind": "backend",
                    "path": ".",
                    "typecheck_cmd": fail_tc,
                    "test_cmd": inc_cmd,
                }
            ]
        },
    )
    d_ff = run_quality_gates_config(tmp_path, change_id=cid, stage_id="08-implementation", track="micro")
    assert any(d.code == "TOOLCHAIN_CMD_FAILED" and "line 1" in d.message and "line 14" in d.message for d in d_ff)
    assert counter_file.read_text(encoding="utf-8") == "xx"  # unit test skipped!
    rec = json.loads(receipt_path(tmp_path, cid, "08-implementation").read_text(encoding="utf-8"))
    assert rec["commands"][1]["status"] == "SKIPPED_FAIL_FAST"
    log_path = tmp_path / rec["commands"][0]["log_path"]
    assert log_path.is_file()
    assert "line 1" in log_path.read_text(encoding="utf-8")


def test_comment_fake_blocked_pom_e2e_allowed_and_report_crosscheck(tmp_path: Path) -> None:
    cid = "pom-ev"
    ch = sample_change_ir(cid, has_frontend_ui=True)
    ch["test_cases"] = [
        {"id": "TC-001", "ac_ids": ["AC-001"], "level": "e2e", "summary": "Submit order flow"},
    ]
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)
    write_json(
        tmp_path / "docs/architecture/quality-gates.json",
        {"stacks": [{"id": "web", "kind": "frontend", "path": ".", "e2e_cmd": "echo ok"}]},
    )

    # 1. Commented-out `// TC-001` must NOT satisfy assertion check
    fake_spec = "web/e2e/fake.spec.ts"
    write_text(tmp_path / fake_spec, "// TC-001\n// page.goto('/login')\nit('unrelated', () => {});\n")
    snap_fake = compute_diff_snapshot(tmp_path, changed_files=[fake_spec])
    write_json(
        receipt_path(tmp_path, cid, "08-implementation"),
        {"overall_status": "PASS", "diff_sha256": snap_fake["diff_sha256"], "layer_counts": {"e2e": 1}},
    )
    write_json(
        tmp_path / f"changes/{cid}/evidence/builder-verification.json",
        {
            "builder_identity": "b1",
            "verdict": "PASS",
            "diff_sha256": snap_fake["diff_sha256"],
            "tc_results": [
                {"tc_id": "TC-001", "declared_level": "e2e", "executed_level": "e2e", "test_file": fake_spec, "status": "PASS"}
            ],
        },
    )
    r_fake = run_single_gate(
        "test-evidence-integrity",
        RunContext(root=tmp_path, change_id=cid, stage_id="08-implementation", track="full", has_frontend_ui=True, options={"changed_files": [fake_spec]}),
    )
    fake_codes = {d.code for d in r_fake.diagnostics}
    assert "TC_TEST_ASSERTION_MISSING" in fake_codes
    assert "TC_E2E_TEST_HOLLOW" in fake_codes

    # 2. Playwright spec delegating driver calls to a 1-hop Page Object Model passes substance check,
    #    and fails if missing from executed receipt report["tests"].
    pom_file = "web/e2e/pages/OrderPage.ts"
    spec_file = "web/e2e/order.spec.ts"
    write_text(tmp_path / pom_file, "export class OrderPage { async open(page: any) { await page.goto('/orders'); } }\n")
    write_text(
        tmp_path / spec_file,
        "import { OrderPage } from './pages/OrderPage';\n"
        "test('TC-001 submit order', async ({ page }) => { await new OrderPage().open(page); });\n",
    )
    snap_pom = compute_diff_snapshot(tmp_path, changed_files=[pom_file, spec_file])
    write_json(
        receipt_path(tmp_path, cid, "08-implementation"),
        {
            "overall_status": "PASS",
            "diff_sha256": snap_pom["diff_sha256"],
            "layer_counts": {"e2e": 1},
            "commands": [
                {
                    "layer": "e2e",
                    "status": "PASS",
                    "report": {"format": "playwright", "total": 1, "passed": 1, "failed": 0, "tests": ["other test"]},
                }
            ],
        },
    )
    write_json(
        tmp_path / f"changes/{cid}/evidence/builder-verification.json",
        {
            "builder_identity": "b1",
            "verdict": "PASS",
            "diff_sha256": snap_pom["diff_sha256"],
            "tc_results": [
                {"tc_id": "TC-001", "declared_level": "e2e", "executed_level": "e2e", "test_file": spec_file, "status": "PASS"}
            ],
        },
    )
    r_not_in_rep = run_single_gate(
        "test-evidence-integrity",
        RunContext(root=tmp_path, change_id=cid, stage_id="08-implementation", track="full", has_frontend_ui=True, options={"changed_files": [pom_file, spec_file]}),
    )
    assert {d.code for d in r_not_in_rep.diagnostics} == {"TC_NOT_IN_EXECUTED_REPORT"}

    # Once report includes TC-001, POM test passes cleanly
    write_json(
        receipt_path(tmp_path, cid, "08-implementation"),
        {
            "overall_status": "PASS",
            "diff_sha256": snap_pom["diff_sha256"],
            "layer_counts": {"e2e": 1},
            "commands": [
                {
                    "layer": "e2e",
                    "status": "PASS",
                    "report": {"format": "playwright", "total": 1, "passed": 1, "failed": 0, "tests": ["TC-001 submit order"]},
                }
            ],
        },
    )
    r_ok = run_single_gate(
        "test-evidence-integrity",
        RunContext(root=tmp_path, change_id=cid, stage_id="08-implementation", track="full", has_frontend_ui=True, options={"changed_files": [pom_file, spec_file]}),
    )
    assert r_ok.status == GateStatus.PASS


def test_prepare_builder_evidence_cli_auto_populates_from_receipt(tmp_path: Path, capsys) -> None:
    cid = "auto-bv"
    init_project(tmp_path, project_name="AutoBV", track="micro")
    ch = sample_change_ir(cid, has_frontend_ui=True)
    ch["test_cases"] = [{"id": "TC-010", "ac_ids": ["AC-001"], "level": "component", "summary": "Upload"}]
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)
    write_text(
        tmp_path / "web/src/Upload.spec.ts",
        "it('TC-010 uploads file', async () => { const w = mount(Upload); await w.trigger('click'); });\n",
    )
    write_json(
        receipt_path(tmp_path, cid, "08-implementation"),
        {
            "overall_status": "PASS",
            "smoke_status": "PASS",
            "diff_sha256": "",
            "layer_counts": {"component": 1, "smoke": 1},
            "commands": [
                {
                    "layer": "component",
                    "status": "PASS",
                    "report": {"format": "vitest", "total": 1, "passed": 1, "failed": 0, "tests": ["TC-010 uploads file"]},
                }
            ],
        },
    )
    rc = cli_main(
        [
            "workflow",
            "--root",
            str(tmp_path),
            "prepare-builder-evidence",
            "--change-id",
            cid,
            "--builder",
            "builder-1",
            "--smoke-evidence",
            json.dumps({"exercised_journeys": ["JRN-001"], "observed_terminal_states": ["UPLOADED"]}),
        ]
    )
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["verdict"] == "PASS"
    assert out["builder_identity"] == "builder-1"
    assert out["smoke_status"] == "PASS"
    assert out["smoke_evidence"]["exercised_journeys"] == ["JRN-001"]
    assert out["tc_results"] == [
        {
            "tc_id": "TC-010",
            "declared_level": "component",
            "executed_level": "component",
            "test_file": "web/src/Upload.spec.ts",
            "test_title": "TC-010 uploads file",
            "status": "PASS",
        }
    ]


def test_field_dto_scoping_and_context_surfaces_corrupt_ir_warning(tmp_path: Path) -> None:
    cid = "dto-scope"
    ch = sample_change_ir(cid, has_frontend_ui=False, has_api=True)
    ch["slice"] = {"owned": ["backend/orders/**"], "integration": []}
    ch["field_mappings"] = [{"api_field": "orderStatus", "dto_field": "orderStatus", "db_column": "DERIVED"}]
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)
    write_json(
        tmp_path / f"changes/{cid}/api/openapi.json",
        {
            "openapi": "3.0.3",
            "info": {"title": "Orders", "version": "1.0"},
            "paths": {
                "/orders": {
                    "get": {
                        "operationId": "getOrders",
                        "responses": {
                            "200": {
                                "description": "ok",
                                "content": {
                                    "application/json": {
                                        "schema": {"type": "object", "properties": {"orderStatus": {"type": "string"}}}
                                    }
                                },
                            }
                        },
                    }
                }
            },
        },
    )
    # Unrelated DTO outside slice has orderStatus, slice DTO lacks it -> MUST flag FIELD_DTO_MISSING
    write_text(tmp_path / "backend/other/OtherDTO.java", "public record OtherDTO(String orderStatus) {}\n")
    write_text(tmp_path / "backend/orders/OrderDTO.java", "public record OrderDTO(String id) {}\n")
    write_text(tmp_path / "backend/orders/OrderService.java", "// mentions orderStatus in service, not DTO\n")
    diags = FieldConsistencyAnalyzer(mode="code").analyze(RunContext(root=tmp_path, change_id=cid))
    assert any(d.code == "FIELD_DTO_MISSING" and "orderStatus" in d.message for d in diags)

    # Corrupt Change IR surfaces explicit context_warnings instead of silently vanishing
    init_project(tmp_path, project_name="CtxWarn", track="full")
    ch_bad = sample_change_ir("bad-ir", has_frontend_ui=True)
    write_json(ir_store.change_ir_path(tmp_path, "bad-ir"), ch_bad)
    ctx_ok = ctx_engine.build_stage_context(tmp_path, "08", change_id="bad-ir")
    assert ctx_ok["has_frontend_ui"] is True
    # Corrupt JSON while roadmap hints UI so has_frontend_ui stays True and context builder catches parse error
    write_json(
        ir_store.roadmap_ir_path(tmp_path),
        {"changes": [{"id": "bad-ir", "title": "Bad", "has_frontend_ui": True}]},
    )
    write_text(ir_store.change_ir_path(tmp_path, "bad-ir"), "{broken json")
    ctx_warn = ctx_engine.build_stage_context(tmp_path, "08", change_id="bad-ir")
    assert any("Failed to parse Change IR" in w for w in ctx_warn.get("context_warnings") or [])
