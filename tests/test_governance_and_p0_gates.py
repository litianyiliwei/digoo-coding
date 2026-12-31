"""Tests for absorbed P0-P2 governance designs: Governance IR, Change enrichments, diff pinning, and Stage 10 checks."""
from __future__ import annotations

from pathlib import Path

from conftest import sample_change_ir, sample_domain_ir, write_json, write_text
from digoo.analyzers.footprint import check_change_footprint, compute_diff_snapshot
from digoo.cli.init_cmd import init_project
from digoo.domain import GateStatus, RunContext
from digoo.engine import context as ctx_engine
from digoo.gates import run_single_gate
from digoo.storage import ir_store


def _sample_governance_ir() -> dict:
    return {
        "code_layout": {
            "strategy": "footprint",
            "roots": {"frontend": ["web/src"], "backend": ["backend/src"]},
        },
        "constraints": [
            {"id": "CON-001", "level": "HARD", "frozen": True, "scope": "api", "rule": "Use typed DTOs only."}
        ],
        "decisions": [
            {"id": "DEC-001", "status": "ACCEPTED", "title": "Modular monolith", "rationale": "Low operational overhead."}
        ],
        "open_questions": [
            {"id": "OQ-001", "status": "OPEN", "blocking": False, "owner": "pm", "question": "Confirm export CSV limit."}
        ],
        "assumptions": [
            {"id": "ASM-001", "statement": "PostgreSQL 15+ available.", "verified": True}
        ],
        "lessons": [
            {"id": "LESSON-001", "stage": "08", "summary": "Always verify reload round-trip persistence."}
        ],
    }


def test_governance_ir_validation_context_injection_and_rendering(tmp_path: Path) -> None:
    write_json(ir_store.governance_ir_path(tmp_path), _sample_governance_ir())
    assert ir_store.validate_governance_ir(tmp_path) == []

    # Rendering produces governance.md
    written = ir_store.render_markdown_views(tmp_path)
    assert "docs/architecture/governance.md" in written
    assert "CON-001" in (tmp_path / "docs/architecture/governance.md").read_text(encoding="utf-8")

    # Precision ID slicing resolves Governance IR IDs
    sliced = ir_store.query_ir_by_ids(tmp_path, ["CON-001", "DEC-001", "LESSON-001"])
    assert set(sliced["matched"]) == {"CON-001", "DEC-001", "LESSON-001"}

    # Context injection delivers lessons + hard constraints to Stage 08
    bundle08 = ctx_engine.build_stage_context(tmp_path, "08")
    assert len(bundle08["governance"]["lessons"]) == 1
    assert len(bundle08["governance"]["hard_constraints"]) == 1

    # Blocking OPEN question fails closed
    bad = _sample_governance_ir()
    bad["open_questions"][0]["blocking"] = True
    write_json(ir_store.governance_ir_path(tmp_path), bad)
    codes = {d.code for d in ir_store.validate_governance_ir(tmp_path)}
    assert "IR_GOV_OQ_BLOCKING" in codes


def test_change_ir_shared_contract_external_iface_and_constraint_binding(tmp_path: Path) -> None:
    write_json(ir_store.domain_ir_path(tmp_path), sample_domain_ir())
    write_json(ir_store.governance_ir_path(tmp_path), _sample_governance_ir())

    ch = sample_change_ir("order-crud", has_frontend_ui=False, has_api=True)
    ch["do_operations"] = [{"do_id": "DO-999", "create": "Y"}]
    ch["shared_contract_impacts"] = [
        {
            "target": "orders.payload",
            "writers": ["order-svc"],
            "readers": ["report-svc"],
            "boundary": "TOLERANT_READER",
            "policy": "BREAKING_CHANGE",
        }
    ]
    ch["external_interfaces"] = [{"id": "EXT-001", "provider": "SMS Gateway"}]  # missing test_double
    ch["static_waivers"] = [{"rule": "no-any", "path": "src/a.ts"}]  # missing reason & approver
    # missing constraint_bindings for CON-001
    write_json(ir_store.change_ir_path(tmp_path, "order-crud"), ch)

    codes = {
        d.code
        for d in ir_store.validate_change_ir(tmp_path, "order-crud", phase="design", has_frontend_ui=False)
    }
    assert {
        "IR_DO_OP_REF",
        "IR_SCI_BREAKING_ESCALATION",
        "IR_EXT_IFACE_INCOMPLETE",
        "IR_STATIC_WAIVER_INCOMPLETE",
        "IR_CONSTRAINT_UNBOUND",
    } <= codes

    # Fix all issues -> passes cleanly and renders enriched design.md tables
    ch["baseline_impact"] = {"classification": "BASELINE_CHANGE_REQUIRED", "notes": "Breaking payload v2"}
    ch["do_operations"] = [{"do_id": "DO-001", "create": "Y", "events": ["order.created"]}]
    ch["external_interfaces"] = [{"id": "EXT-001", "provider": "SMS Gateway", "sandbox": "yes", "test_double": "MockSmsClient"}]
    ch["external_interfaces_review"] = {
        "status": "CONFIRMED",
        "existing_materials": ["docs/integrations/sms-gateway.md"],
        "summary": "Confirmed SMS Gateway v2 API doc, HMAC auth, and sandbox credentials.",
        "materials": [{"name": "SMS Gateway v2", "reference": "docs/integrations/sms-gateway.md", "auth_or_env": "SMS_API_KEY"}],
        "questions_asked": [{"question": "Is sandbox key available?", "answer": "Yes, in vault.", "source": "user"}],
    }
    ch["static_waivers"] = [{"rule": "no-any", "path": "src/a.ts", "reason": "legacy lib", "approver": "alice"}]
    ch["constraint_bindings"] = [{"constraint_id": "CON-001", "status": "SATISFIED", "evidence": "Typed OrderResp DTO"}]
    write_json(ir_store.change_ir_path(tmp_path, "order-crud"), ch)
    write_json(
        tmp_path / "changes/order-crud/api/openapi.json",
        {
            "openapi": "3.0.3",
            "info": {"title": "Order CRUD", "version": "1.0.0"},
            "paths": {
                "/orders": {
                    "post": {
                        "operationId": "createOrder",
                        "responses": {
                            "200": {
                                "description": "ok",
                                "content": {"application/json": {"schema": {"type": "object", "properties": {"id": {"type": "string"}}}}},
                            }
                        },
                    }
                }
            },
        },
    )
    assert ir_store.validate_change_ir(tmp_path, "order-crud", phase="design", has_frontend_ui=False) == []

    ir_store.render_markdown_views(tmp_path, change_id="order-crud")
    design_md = (tmp_path / "changes/order-crud/design.md").read_text(encoding="utf-8")
    assert "## Data Object Operations" in design_md
    assert "## Shared Contract Impacts" in design_md
    assert "## External Interfaces" in design_md
    assert "## Constraint Bindings" in design_md


def test_stage08_09_diff_pinning_cross_check_and_delta_approval(tmp_path: Path) -> None:
    init_project(tmp_path, project_name="PinDemo", track="micro")
    cid = "fix-pin"
    ir = sample_change_ir(cid, has_frontend_ui=False)
    write_json(ir_store.change_ir_path(tmp_path, cid), ir)
    write_text(tmp_path / "src/orders/svc.py", "def ok(): return 1\n")

    snap = compute_diff_snapshot(tmp_path, changed_files=["src/orders/svc.py"])
    write_json(
        tmp_path / f"changes/{cid}/evidence/builder-verification.json",
        {
            "builder_identity": "builder-1",
            "verdict": "PASS",
            "diff_sha256": snap["diff_sha256"],
        },
    )
    ctx08 = RunContext(root=tmp_path, change_id=cid, stage_id="08-implementation", options={"changed_files": ["src/orders/svc.py"]})
    assert run_single_gate("builder-verification", ctx08).status == GateStatus.PASS

    # Modify source file after pinning -> Stage 08 detects drift
    write_text(tmp_path / "src/orders/svc.py", "def ok(): return 2\n")
    r_drift = run_single_gate("builder-verification", ctx08)
    assert r_drift.status == GateStatus.FAIL
    assert any(d.code == "BV_DIFF_HASH_DRIFT" for d in r_drift.diagnostics)

    # Restore file and test Stage 09 cross-check against Stage 08
    write_text(tmp_path / "src/orders/svc.py", "def ok(): return 1\n")
    write_text(tmp_path / f"changes/{cid}/evidence/independent-verification.md", "# Verify\nPASS\n")
    write_json(
        tmp_path / f"changes/{cid}/evidence/independent-verification.json",
        {
            "reviewer_identity": "builder-1",  # spoofing self-review by omitting builder_identity
            "verdict": "PASS",
            "diff_sha256": "deadbeef",
            "test_runs": [{"name": "pytest", "status": "FAIL"}],
        },
    )
    ctx09 = RunContext(root=tmp_path, change_id=cid, stage_id="09-independent-verify", track="micro")
    r09 = run_single_gate("independent-verification", ctx09)
    assert r09.status == GateStatus.FAIL
    codes09 = {d.code for d in r09.diagnostics}
    assert {"IV_SELF_REVIEW_CROSSCHECK", "IV_DIFF_HASH_MISMATCH", "IV_TEST_RUN_FAILED"} <= codes09

    # Valid independent review passes
    write_json(
        tmp_path / f"changes/{cid}/evidence/independent-verification.json",
        {
            "builder_identity": "builder-1",
            "reviewer_identity": "verifier-2",
            "verdict": "PASS",
            "diff_sha256": snap["diff_sha256"],
            "test_runs": [{"name": "pytest", "status": "PASS"}],
        },
    )
    assert run_single_gate("independent-verification", ctx09).status == GateStatus.PASS

    # footprint-delta requires reviewer approval in Stage 09
    write_json(
        tmp_path / f"changes/{cid}/evidence/footprint-delta.json",
        {"approved_paths": [{"path": "src/util.py", "reason": "shared helper"}]},
    )
    assert check_change_footprint(tmp_path, cid, changed_files=["src/util.py"], require_delta_approval=False) == []
    fp09 = check_change_footprint(tmp_path, cid, changed_files=["src/util.py"], require_delta_approval=True)
    assert any(d.code == "FOOTPRINT_DELTA_UNAPPROVED" for d in fp09)


def test_stage09_visual_advisory_and_stage10_ui_and_writeback_checks(tmp_path: Path) -> None:
    cid = "ui-wb"
    ch = sample_change_ir(cid, has_frontend_ui=True)
    ch["baseline_impact"] = {"classification": "COMPATIBLE_EXTEND", "notes": "Adds memo column"}
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)
    write_json(tmp_path / f"changes/{cid}/evidence/independent-verification.json", {"verdict": "PASS"})

    # Stage 09 advisory visual drift emits WARN (never FAIL)
    write_json(tmp_path / f"changes/{cid}/evidence/visual-check.json", {"mismatches": ["header padding 12 vs 16"]})
    r_vis = run_single_gate("visual-advisory", RunContext(root=tmp_path, change_id=cid, stage_id="09-independent-verify"), advisory=True)
    assert r_vis.status == GateStatus.WARN and r_vis.passed

    # Stage 10 requires BOTH ## UI Acceptance and ## Baseline Write-Back
    write_text(tmp_path / f"changes/{cid}/evidence/acceptance.md", "# Acceptance\nStage 09 PASS.\n")
    ctx10 = RunContext(root=tmp_path, change_id=cid, stage_id="10-acceptance")
    r10_bad = run_single_gate("acceptance-audit", ctx10)
    assert {"ACCEPTANCE_NO_UI_SECTION", "ACCEPTANCE_NO_WRITEBACK"} <= {d.code for d in r10_bad.diagnostics}

    write_text(
        tmp_path / f"changes/{cid}/evidence/acceptance.md",
        "# Acceptance\nStage 09 PASS.\n\n## UI Acceptance\nOK.\n\n## Baseline Write-Back\nUpdated domain.json DO-001.\n",
    )
    assert run_single_gate("acceptance-audit", ctx10).status == GateStatus.PASS


def test_stage06_frontend_ui_prototype_source_inquiry_and_gate(tmp_path: Path) -> None:
    import pytest

    from digoo.cli import main as cli_main
    from digoo.domain import TransitionError
    from digoo.engine import dag
    from digoo.storage import state_store

    init_project(tmp_path, project_name="ProtoDemo", track="full")
    cid = "proto-ui"
    state_store.create_change_state(tmp_path, cid, track="full")
    write_json(ir_store.change_ir_path(tmp_path, cid), sample_change_ir(cid, has_frontend_ui=True))
    audit_path = tmp_path / f"changes/{cid}/design/ui-audit.md"
    write_text(audit_path, "# UI Audit\n\n## PAGE Index\n- PAGE-001\n\n## Requirements-UI Consistency Check\nAll OK.\n")

    assert ir_store.change_has_frontend_ui(tmp_path, cid) is True
    ctx06 = RunContext(
        root=tmp_path,
        change_id=cid,
        stage_id="06-ui-review",
        has_frontend_ui=True,
    )

    # 1. Missing design_source -> preflight warning + hard gate FAIL
    b06 = ctx_engine.build_stage_context(tmp_path, "06", change_id=cid)
    assert "ui_capabilities" not in b06
    assert b06["has_frontend_ui"] is True
    assert "user-provided" in b06["preflight_warning"]
    assert "mcp" in b06["preflight_warning"] and "html" in b06["preflight_warning"]
    r_missing = run_single_gate("ui-design-audit", ctx06)
    assert r_missing.status == GateStatus.FAIL
    assert {d.code for d in r_missing.diagnostics} == {"DESIGN_SOURCE_MISSING"}

    # 2. mode=generated without generator -> TransitionError / preflight warning / gate FAIL
    with pytest.raises(TransitionError, match="generator"):
        dag.set_design_source(tmp_path, cid, mode="generated")
    ch = sample_change_ir(cid, has_frontend_ui=True)
    ch["design_source"] = {"mode": "generated"}
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)
    assert "generator is UNCONFIRMED" in ctx_engine.build_stage_context(tmp_path, "06", change_id=cid)["preflight_warning"]
    assert {d.code for d in run_single_gate("ui-design-audit", ctx06).diagnostics} == {
        "IR_DESIGN_SOURCE_GENERATOR",
        "IR_DESIGN_SOURCE_REF_MISSING",
    }

    # 3. mode=generated + generator=mcp without mcp_server -> TransitionError / preflight warning / gate FAIL
    with pytest.raises(TransitionError, match="mcp-server"):
        dag.set_design_source(tmp_path, cid, mode="generated", generator="mcp")
    ch["design_source"] = {"mode": "generated", "generator": "mcp"}
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)
    assert "mcp_server" in ctx_engine.build_stage_context(tmp_path, "06", change_id=cid)["preflight_warning"]
    assert {d.code for d in run_single_gate("ui-design-audit", ctx06).diagnostics} == {
        "IR_DESIGN_SOURCE_MCP",
        "IR_DESIGN_SOURCE_REF_MISSING",
    }

    # 4. All three valid decisions pass cleanly (with required reference and existing local path)
    assert cli_main([
        "workflow", "--root", str(tmp_path), "set-design-source",
        "--change-id", cid, "--mode", "generated", "--generator", "mcp", "--mcp-server", "proto-mcp",
        "--reference", "mcp://file/proto-ui",
    ]) == 0
    assert "preflight_warning" not in ctx_engine.build_stage_context(tmp_path, "06", change_id=cid)
    assert run_single_gate("ui-design-audit", ctx06).status == GateStatus.PASS

    write_text(tmp_path / "changes/proto-ui/design/mock.html", "<html><body>mock</body></html>\n")
    dag.set_design_source(tmp_path, cid, mode="generated", generator="html", reference="changes/proto-ui/design/mock.html")
    assert run_single_gate("ui-design-audit", ctx06).status == GateStatus.PASS
    ir_store.render_markdown_views(tmp_path, change_id=cid, respect_guard=False)
    assert "generated (html)" in (tmp_path / f"changes/{cid}/design.md").read_text(encoding="utf-8")

    dag.set_design_source(tmp_path, cid, mode="user-provided", reference="mcp://file/abc")
    assert run_single_gate("ui-design-audit", ctx06).status == GateStatus.PASS

    # 5. Stage 05 requirements MUST explicitly declare frontend UI involvement (fail closed if omitted or contradictory)
    undeclared_cid = "undeclared-ui"
    undeclared_ir = sample_change_ir(undeclared_cid, has_frontend_ui=False)
    del undeclared_ir["has_frontend_ui"]
    undeclared_ir["target_platforms"] = []
    write_json(ir_store.change_ir_path(tmp_path, undeclared_cid), undeclared_ir)
    assert "IR_CHANGE_UI_UNDECLARED" in {
        d.code for d in ir_store.validate_change_ir(tmp_path, undeclared_cid, phase="requirements")
    }

    mismatch_cid = "mismatch-ui"
    mismatch_ir = sample_change_ir(mismatch_cid, has_frontend_ui=False)
    mismatch_ir["has_frontend_ui"] = True
    mismatch_ir["target_platforms"] = ["backend"]
    write_json(ir_store.change_ir_path(tmp_path, mismatch_cid), mismatch_ir)
    assert "IR_CHANGE_UI_MISMATCH" in {
        d.code for d in ir_store.validate_change_ir(tmp_path, mismatch_cid, phase="requirements")
    }

    # 6. Any ui_mode field (including former design-first / no-ui / requirements-direct) is rejected
    for forbidden_mode in ("design-first", "no-ui", "requirements-direct"):
        legacy_cid = "legacy-mode"
        legacy_ir = sample_change_ir(legacy_cid, has_frontend_ui=True)
        legacy_ir["ui_mode"] = forbidden_mode
        write_json(ir_store.change_ir_path(tmp_path, legacy_cid), legacy_ir)
        assert "IR_CHANGE_UI_MODE_UNSUPPORTED" in {
            d.code for d in ir_store.validate_change_ir(tmp_path, legacy_cid, phase="requirements")
        }

    # 7. Backend-only Change does not involve frontend UI and skips Stage 06 checks cleanly
    be_cid = "backend-only"
    write_json(ir_store.change_ir_path(tmp_path, be_cid), sample_change_ir(be_cid, has_frontend_ui=False))
    assert ir_store.change_has_frontend_ui(tmp_path, be_cid) is False
    b06_be = ctx_engine.build_stage_context(tmp_path, "06", change_id=be_cid)
    assert b06_be["has_frontend_ui"] is False
    assert "preflight_warning" not in b06_be
