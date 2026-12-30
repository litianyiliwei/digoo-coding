"""Regression tests covering all stage logic, mutability, pinning, and governance fixes."""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from conftest import sample_baseline_manifest, sample_change_ir, sample_domain_ir, sample_roadmap_ir, write_json, write_text
from digoo.analyzers.footprint import check_change_footprint, compute_diff_snapshot
from digoo.analyzers.openapi import load_openapi_doc, validate_openapi_contract
from digoo.analyzers.wiring import BackendWiringAnalyzer
from digoo.cli import main as cli_main
from digoo.cli.init_cmd import init_project
from digoo.domain import GateStatus, RunContext, TransitionError
from digoo.engine import dag, guard
from digoo.gates import run_single_gate, run_stage_gates
from digoo.mcp.server import DigooMCPServer
from digoo.spec import load_workflow_spec
from digoo.storage import ir_store, state_store


def _setup_full_ready_for_change(root: Path) -> None:
    init_project(root, project_name="HardenedApp", track="full")
    write_text(root / "docs/project/toolchain-report.md", "# Toolchain\nPython 3.11\n")
    dag.finish_stage(root, "01", summary="ok")
    dag.approve(root, "01", approver="alice", transition=True)

    write_json(ir_store.domain_ir_path(root), sample_domain_ir())
    ir_store.render_markdown_views(root)
    dag.finish_stage(root, "02", summary="ok")
    dag.approve(root, "02", approver="alice", transition=True)

    write_text(root / "docs/architecture/architecture.md", "# Architecture\nModular monolith.\n")
    write_json(root / "docs/architecture/baseline-manifest.json", sample_baseline_manifest())
    dag.finish_stage(root, "03", summary="ok")
    # Stage 03 approval auto-freezes the baseline!
    dag.approve(root, "03", approver="alice", transition=True)
    assert state_store.load_project_state(root)["baseline"]["status"] == "FROZEN"

    write_json(ir_store.roadmap_ir_path(root), sample_roadmap_ir())
    ir_store.render_markdown_views(root)
    dag.finish_stage(root, "04", summary="ok")
    dag.approve(root, "04", approver="alice", transition=True)


def test_stage07_freezes_change_ir_and_proposal_stays_mutable_in_stage05(tmp_path: Path) -> None:
    spec = load_workflow_spec()
    s05 = spec.stages_by_id["05-feature-spec"]
    s07 = spec.stages_by_id["07-detailed-design"]
    s09 = spec.stages_by_id["09-independent-verify"]

    prop_art = next(a for a in s05.artifacts if a.path.endswith("proposal.md"))
    assert prop_art.mutable_by_design is True

    ir07_art = next(a for a in s07.artifacts if a.path.endswith("<change-id>.json"))
    des07_art = next(a for a in s07.artifacts if a.path.endswith("design.md"))
    oa07_art = next(a for a in s07.artifacts if "openapi" in a.path)
    assert ir07_art.mutable_by_design is False
    assert des07_art.mutable_by_design is False
    assert oa07_art.required is True and oa07_art.when == "has_api"

    # Stage 09 MUST bind field-consistency-code
    assert any(g.gate_id == "field-consistency-code" and g.when == "has_api" for g in s09.gates)

    # Walk to Stage 08 and verify Builder cannot mutate Change IR or design.md
    init_project(tmp_path, project_name="FreezeTest", track="micro")
    write_text(tmp_path / "docs/project/toolchain-report.md", "# Toolchain\nPython 3.11\n")
    dag.finish_stage(tmp_path, "01", summary="ok")
    dag.approve(tmp_path, "01", approver="bob", transition=True)
    dag.start_change(tmp_path, "fix-a")
    write_json(ir_store.change_ir_path(tmp_path, "fix-a"), sample_change_ir("fix-a", has_frontend_ui=False))
    ir_store.render_markdown_views(tmp_path, change_id="fix-a")
    dag.finish_stage(tmp_path, "07", change_id="fix-a", summary="ok")
    dag.approve(tmp_path, "07", change_id="fix-a", approver="bob", transition=True)

    d_ir = guard.evaluate_write(tmp_path, ".digoo/ir/changes/fix-a.json")
    d_des = guard.evaluate_write(tmp_path, "changes/fix-a/design.md")
    assert not d_ir.allowed and d_ir.rule == "completed-stage-frozen"
    assert not d_des.allowed and d_des.rule == "completed-stage-frozen"


def test_has_api_contract_prevents_silent_gate_skip(tmp_path: Path) -> None:
    # 1. backend target platform without explicit has_api or OpenAPI -> ERROR
    ir_undef = sample_change_ir("api-a", has_frontend_ui=False)
    del ir_undef["has_api"]
    write_json(ir_store.change_ir_path(tmp_path, "api-a"), ir_undef)
    codes = {d.code for d in ir_store.validate_change_ir(tmp_path, "api-a", phase="requirements")}
    assert "IR_CHANGE_API_UNDECLARED" in codes

    # 2. has_api=True without OpenAPI in Stage 07 -> ERROR
    ir_true = sample_change_ir("api-b", has_frontend_ui=False, has_api=True)
    write_json(ir_store.change_ir_path(tmp_path, "api-b"), ir_true)
    codes_b = {d.code for d in ir_store.validate_change_ir(tmp_path, "api-b", phase="design")}
    assert "IR_OPENAPI_MISSING" in codes_b
    assert ir_store.change_has_api(tmp_path, "api-b") is True

    # 3. has_api=False contradicting existing OpenAPI -> ERROR
    ir_false = sample_change_ir("api-c", has_frontend_ui=False, has_api=False)
    write_json(ir_store.change_ir_path(tmp_path, "api-c"), ir_false)
    write_json(tmp_path / "changes/api-c/api/openapi.json", {"openapi": "3.0.3", "paths": {}})
    codes_c = {d.code for d in ir_store.validate_change_ir(tmp_path, "api-c", phase="design")}
    assert "IR_CHANGE_API_MISMATCH" in codes_c


def test_baseline_amendment_lifecycle_and_roadmap_append(tmp_path: Path) -> None:
    _setup_full_ready_for_change(tmp_path)

    # Frozen Stage 02/03 artifacts are blocked before amendment
    assert not guard.evaluate_write(tmp_path, ".digoo/ir/domain.json").allowed
    assert not guard.evaluate_write(tmp_path, "docs/architecture/architecture.md").allowed

    # Start controlled amendment -> unlocks Stage 02/03 artifacts
    dag.amend_baseline_start(tmp_path, reason="Stage 10 write-back", change_id="order-crud")
    assert guard.evaluate_write(tmp_path, ".digoo/ir/domain.json").allowed
    assert guard.evaluate_write(tmp_path, "docs/architecture/architecture.md").allowed

    # Invalid domain edit blocks re-freezing
    bad = sample_domain_ir()
    bad["roles"] = []
    write_json(ir_store.domain_ir_path(tmp_path), bad)
    with pytest.raises(TransitionError, match="Baseline amendment validation failed"):
        dag.amend_baseline_finish(tmp_path, approver="alice", summary="try bad", change_id="order-crud")

    # Valid domain restores and re-freezes cleanly
    write_json(ir_store.domain_ir_path(tmp_path), sample_domain_ir())
    bl = dag.amend_baseline_finish(tmp_path, approver="alice", summary="Added field", change_id="order-crud")
    assert bl["status"] == "FROZEN"
    assert len(bl["amendments_history"]) == 1
    assert not guard.evaluate_write(tmp_path, ".digoo/ir/domain.json").allowed

    # Controlled roadmap append rejects duplicate and cycles, accepts valid new Change
    with pytest.raises(TransitionError, match="already exists"):
        dag.append_roadmap_change(tmp_path, {"id": "order-crud", "dependencies": []}, approver="alice")
    with pytest.raises(TransitionError, match="Invalid roadmap append"):
        dag.append_roadmap_change(tmp_path, {"id": "bad-dep", "dependencies": ["missing-chg"]}, approver="alice")
    added = dag.append_roadmap_change(
        tmp_path,
        {"id": "order-export", "milestone": "M3", "title": "Export CSV", "dependencies": ["order-crud"]},
        approver="alice",
    )
    assert added["id"] == "order-export"
    assert "order-export" in (tmp_path / "docs/product/roadmap.md").read_text(encoding="utf-8")


def test_approve_no_transition_then_transition_stage(tmp_path: Path) -> None:
    init_project(tmp_path, project_name="DeferredTx", track="micro")
    write_text(tmp_path / "docs/project/toolchain-report.md", "# Toolchain\nPython 3.11\n")
    dag.finish_stage(tmp_path, "01", summary="ok")
    res = dag.approve(tmp_path, "01", approver="alice", transition=False)
    assert res["transitioned"] is False
    assert res["current_step"] == "01-bootstrap"
    assert dag.next_step(tmp_path)["status"] == "AWAITING_TRANSITION"

    tx = dag.transition_stage(tmp_path, "01")
    assert tx["current_step"] == "PROJECT_COMPLETE"


def test_git_base_ref_tracks_committed_changes_and_stage09_live_drift(tmp_path: Path) -> None:
    subprocess.run(["git", "init", "-b", "main"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "Tester"], cwd=tmp_path, check=True)
    init_project(tmp_path, project_name="GitPin", track="standard")
    write_text(tmp_path / "docs/project/toolchain-report.md", "# Toolchain\nPython 3.11\n")
    write_text(tmp_path / "src/orders/svc.py", "def v(): return 1\n")
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=tmp_path, check=True, capture_output=True)

    dag.finish_stage(tmp_path, "01", summary="ok")
    dag.approve(tmp_path, "01", approver="alice", transition=True)
    write_text(tmp_path / "docs/architecture/architecture.md", "# Arch\nClean.\n")
    write_json(tmp_path / "docs/architecture/baseline-manifest.json", sample_baseline_manifest())
    dag.finish_stage(tmp_path, "03", summary="ok")
    dag.approve(tmp_path, "03", approver="alice", transition=True)

    cdoc = dag.start_change(tmp_path, "chg-git")
    assert cdoc["base_commit"]

    ir = sample_change_ir("chg-git", has_frontend_ui=False)
    write_json(ir_store.change_ir_path(tmp_path, "chg-git"), ir)
    ir_store.render_markdown_views(tmp_path, change_id="chg-git")

    # Commit an out-of-slice edit after start_change -> base_ref MUST still catch it!
    write_text(tmp_path / "src/payments/hack.py", "x = 1\n")
    subprocess.run(["git", "add", "src/payments/hack.py"], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-m", "oop"], cwd=tmp_path, check=True, capture_output=True)
    fp = check_change_footprint(tmp_path, "chg-git")
    assert any(d.code == "FOOTPRINT_OUT_OF_SLICE" for d in fp)

    # Check Stage 08 missing diff_sha256 & Stage 09 missing test_runs & live drift
    write_json(
        tmp_path / "changes/chg-git/evidence/builder-verification.json",
        {"builder_identity": "b1", "verdict": "PASS"},
    )
    r08 = run_single_gate("builder-verification", RunContext(root=tmp_path, change_id="chg-git", stage_id="08-implementation", track="standard"))
    assert any(d.code == "BV_DIFF_HASH_MISSING" for d in r08.diagnostics)

    snap = compute_diff_snapshot(tmp_path, change_id="chg-git")
    mcp = DigooMCPServer(tmp_path)
    mcp_res = mcp.handle_request({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "digoo_diff_snapshot", "arguments": {"change_id": "chg-git"}}})
    assert snap["diff_sha256"] in mcp_res["result"]["content"][0]["text"]

    write_json(
        tmp_path / "changes/chg-git/evidence/builder-verification.json",
        {"builder_identity": "b1", "verdict": "PASS", "diff_sha256": snap["diff_sha256"]},
    )
    write_text(tmp_path / "changes/chg-git/evidence/independent-verification.md", "# Verify\nPASS\n")
    write_json(
        tmp_path / "changes/chg-git/evidence/independent-verification.json",
        {"builder_identity": "b1", "reviewer_identity": "r2", "verdict": "PASS", "diff_sha256": snap["diff_sha256"]},
    )
    r09 = run_single_gate("independent-verification", RunContext(root=tmp_path, change_id="chg-git", stage_id="09-independent-verify", track="standard"))
    assert any(d.code == "IV_TEST_RUNS_MISSING" for d in r09.diagnostics)

    # Mutate committed file after Stage 08+09 pin -> IV_DIFF_HASH_DRIFT triggers!
    write_text(tmp_path / "src/payments/hack.py", "x = 2\n")
    r09_drift = run_single_gate("independent-verification", RunContext(root=tmp_path, change_id="chg-git", stage_id="09-independent-verify", track="standard"))
    assert any(d.code == "IV_DIFF_HASH_DRIFT" for d in r09_drift.diagnostics)


def test_skip_tests_warns_not_pass_and_ui_actions_refs(tmp_path: Path) -> None:
    # --skip-tests must emit WARN, never PASS
    r = run_single_gate("quality-tests", RunContext(root=tmp_path, stage_id="08-implementation", options={"skip_tests": True}))
    assert r.status == GateStatus.WARN
    assert any(d.code == "QUALITY_TESTS_SKIPPED" for d in r.diagnostics)

    # ui_actions cross-checks page_id and OpenAPI operationId
    cid = "ui-refs"
    ir = sample_change_ir(cid, has_frontend_ui=True, has_api=True)
    ir["ui_actions"][1]["page_id"] = "PAGE-999"
    write_json(ir_store.change_ir_path(tmp_path, cid), ir)
    write_json(
        tmp_path / f"changes/{cid}/api/openapi.json",
        {
            "openapi": "3.0.3",
            "paths": {
                "/orders": {
                    "get": {
                        "operationId": "listOrders",
                        "responses": {"200": {"content": {"application/json": {"schema": {"type": "object", "properties": {"cropName": {"type": "string"}}}}}}},
                    }
                }
            },
        },
    )
    codes = {d.code for d in ir_store.validate_ui_actions(tmp_path, cid)}
    assert {"IR_UI_ACTION_PAGE_REF", "IR_UI_ACTION_OP_REF"} <= codes


def test_static_waivers_yaml_block_lists_flows_and_per_ac_traceability(tmp_path: Path) -> None:
    # Multi-line YAML block list parsing
    oa_yaml = tmp_path / "changes/yml-chg/api/openapi.yaml"
    write_text(
        oa_yaml,
        "openapi: 3.0.3\n"
        "paths:\n"
        "  /items:\n"
        "    get:\n"
        "      operationId: listItems\n"
        "      tags:\n"
        "        - items\n"
        "        - public\n"
        "      parameters:\n"
        "        - name: page\n"
        "          in: query\n"
        "      responses:\n"
        "        '200':\n"
        "          content:\n"
        "            application/json:\n"
        "              schema:\n"
        "                type: object\n"
        "                properties:\n"
        "                  itemName:\n"
        "                    type: string\n",
    )
    doc = load_openapi_doc(oa_yaml)
    assert doc["paths"]["/items"]["get"]["tags"] == ["items", "public"]
    assert doc["paths"]["/items"]["get"]["parameters"][0]["name"] == "page"
    diags, ops = validate_openapi_contract(oa_yaml)
    assert diags == [] and ops["listItems"]["response"] == {"itemName"}

    # Approved static_waivers suppresses matched finding in BackendWiringAnalyzer
    ir = sample_change_ir("yml-chg", has_frontend_ui=False, has_api=True)
    ir["static_waivers"] = [
        {
            "rule": "BACKEND_HARDCODED_RESPONSE",
            "path": "backend/ItemController.java",
            "reason": "constant label",
            "approver": "alice",
            "status": "APPROVED",
        }
    ]
    write_json(ir_store.change_ir_path(tmp_path, "yml-chg"), ir)
    write_text(
        tmp_path / "backend/ItemController.java",
        'public class ItemController { void f() { view.put("itemName", "seed"); } }\n',
    )
    assert BackendWiringAnalyzer().analyze(RunContext(root=tmp_path, change_id="yml-chg")) == []

    # Flows rendered in requirements.md + per-AC traceability links
    write_json(ir_store.domain_ir_path(tmp_path), sample_domain_ir())
    tr_ir = sample_change_ir("tr-chg", has_frontend_ui=True)
    tr_ir["acceptance_criteria"] = [
        {"id": "AC-001", "description": "Init list", "data_object_refs": ["DO-001"]},
        {"id": "AC-002", "description": "Submit", "data_object_refs": ["DO-002"]},
    ]
    tr_ir["ui_actions"][0]["ac_ids"] = ["AC-001"]
    tr_ir["ui_actions"][1]["ac_ids"] = ["AC-002"]
    write_json(ir_store.change_ir_path(tmp_path, "tr-chg"), tr_ir)
    ir_store.render_markdown_views(tmp_path)

    req_md = (tmp_path / "docs/product/requirements.md").read_text(encoding="utf-8")
    assert "## Flows" in req_md and "FLOW-001" in req_md and "NODE-001" in req_md
    tr_md = (tmp_path / "changes/tr-chg/traceability.md").read_text(encoding="utf-8")
    ac1_line = next(line for line in tr_md.splitlines() if line.startswith("| `AC-001`"))
    ac2_line = next(line for line in tr_md.splitlines() if line.startswith("| `AC-002`"))
    assert "ACT-001" in ac1_line and "ACT-002" not in ac1_line
    assert "ACT-002" in ac2_line and "ACT-001" not in ac2_line


def test_ci_check_detects_self_review_and_governance_errors(tmp_path: Path, capsys) -> None:
    init_project(tmp_path, project_name="CiDemo", track="micro")
    write_text(tmp_path / "docs/project/toolchain-report.md", "# Toolchain\nPython 3.11\n")
    dag.finish_stage(tmp_path, "01", summary="ok")
    dag.approve(tmp_path, "01", approver="alice", transition=True)
    dag.start_change(tmp_path, "ci-chg")
    write_json(ir_store.change_ir_path(tmp_path, "ci-chg"), sample_change_ir("ci-chg", has_frontend_ui=False))
    ir_store.render_markdown_views(tmp_path, change_id="ci-chg")
    dag.finish_stage(tmp_path, "07", change_id="ci-chg", summary="ok")
    dag.approve(tmp_path, "07", change_id="ci-chg", approver="alice", transition=True)
    write_json(tmp_path / "changes/ci-chg/evidence/builder-verification.json", {"builder_identity": "b1", "verdict": "PASS"})
    dag.finish_stage(tmp_path, "08", change_id="ci-chg", summary="ok")
    dag.approve(tmp_path, "08", change_id="ci-chg", approver="alice", transition=True)
    write_json(
        tmp_path / "changes/ci-chg/evidence/independent-verification.json",
        {"builder_identity": "b1", "reviewer_identity": "r2", "verdict": "PASS"},
    )
    write_text(tmp_path / "changes/ci-chg/evidence/independent-verification.md", "# Verify\nPASS\n")
    dag.finish_stage(tmp_path, "09", change_id="ci-chg", summary="ok")
    dag.approve(tmp_path, "09", change_id="ci-chg", approver="alice", transition=True)

    # Tamper reviewer_identity to match Stage 08 builder_identity -> ci-check must FAIL!
    write_json(
        tmp_path / "changes/ci-chg/evidence/independent-verification.json",
        {"reviewer_identity": "b1", "verdict": "PASS"},
    )
    rc = cli_main(["ci-check", "--root", str(tmp_path), "--change-id", "ci-chg"])
    assert rc == 1
    assert "matches Stage 08 builder" in capsys.readouterr().out


def test_auto_low_risk_approval_policy_is_opt_in_only(tmp_path: Path) -> None:
    init_project(tmp_path, project_name="AutoPolicy", track="micro")
    pdoc = state_store.load_project_state(tmp_path)
    pdoc["approval_policy"] = "auto-low-risk"
    state_store.save_project_state(tmp_path, pdoc)

    # Stage 01 has risk_level="low" -> auto-approves cleanly under opt-in policy
    write_text(tmp_path / "docs/project/toolchain-report.md", "# Toolchain\nPython 3.11\n")
    res = dag.finish_stage(tmp_path, "01", summary="ok")
    assert res["status"] == "AUTO_APPROVED"
    assert res["current_step"] == "PROJECT_COMPLETE"

    # Stage 07 has risk_level="high" -> MUST still stop and await human approval!
    dag.start_change(tmp_path, "hi-risk")
    write_json(ir_store.change_ir_path(tmp_path, "hi-risk"), sample_change_ir("hi-risk", has_frontend_ui=False))
    ir_store.render_markdown_views(tmp_path, change_id="hi-risk")
    res07 = dag.finish_stage(tmp_path, "07", change_id="hi-risk", summary="ok")
    assert res07["status"] == "AWAITING_APPROVAL"
