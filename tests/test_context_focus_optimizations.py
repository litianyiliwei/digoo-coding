"""Tests for context-focus optimizations: 8 focused skills, conditional guidance,
full-stack slicing (--op-id/--ac-id/--journey-id/--page-id), text rendering fidelity,
upstream_digest & codebase_understanding flow-through, Stage 07 development_mode
inheritance, prepare-verifier-evidence, MCP scaffold, and diagnostic grouping.
"""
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
from digoo.analyzers.openapi import extract_all_operation_summaries, slice_openapi_operation
from digoo.cli.init_cmd import init_project
from digoo.cli.main import main as cli_main
from digoo.domain import TransitionError
from digoo.engine import context as ctx_engine
from digoo.engine import dag
from digoo.gates.verify import receipt_path
from digoo.mcp.server import DigooMCPServer
from digoo.plugins import TARGETS, build_target
from digoo.spec import load_workflow_spec
from digoo.storage import ir_store, state_store


def _write_multi_op_openapi(tmp_path: Path, cid: str) -> Path:
    oa_path = tmp_path / f"changes/{cid}/api/openapi.json"
    oa = {
        "openapi": "3.0.3",
        "info": {"title": "Orders API", "version": "1.0.0"},
        "components": {
            "schemas": {
                "OrderItem": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "string"},
                        "crop_name": {"type": "string"},
                        "status": {"type": "string", "enum": ["DRAFT", "PAID"]},
                    },
                }
            }
        },
        "paths": {
            "/api/orders": {
                "get": {
                    "operationId": "listOrders",
                    "summary": "List orders",
                    "parameters": [
                        {
                            "name": "status",
                            "in": "query",
                            "style": "form",
                            "explode": True,
                            "schema": {
                                "type": "array",
                                "items": {"type": "string", "enum": ["DRAFT", "PAID"]},
                            },
                        }
                    ],
                    "responses": {
                        "200": {
                            "description": "OK",
                            "content": {
                                "application/json": {
                                    "schema": {
                                        "type": "array",
                                        "items": {"$ref": "#/components/schemas/OrderItem"},
                                    }
                                }
                            },
                        }
                    },
                },
                "post": {
                    "operationId": "createOrder",
                    "summary": "Create order",
                    "requestBody": {
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "properties": {
                                        "crop_name": {"type": "string"},
                                        "quantity": {"type": "integer"},
                                    },
                                }
                            }
                        }
                    },
                    "responses": {
                        "201": {
                            "description": "Created",
                            "content": {
                                "application/json": {
                                    "schema": {"$ref": "#/components/schemas/OrderItem"}
                                }
                            },
                        }
                    },
                },
            }
        },
    }
    write_json(oa_path, oa)
    return oa_path


def test_eight_focused_skills_match_spec_and_build_across_all_targets(tmp_path: Path) -> None:
    spec = load_workflow_spec()
    expected_skills = {
        "orchestrator",
        "analyst",
        "architect",
        "ui-reviewer",
        "designer",
        "builder",
        "independent-verifier",
        "acceptor",
    }
    spec_skills = {st.role_skill for st in spec.stages}
    assert spec_skills == expected_skills
    assert "architect-analyst" not in spec_skills

    # Verify every stage maps cleanly to its cohesive role skill and session boundary
    assert spec.stages_by_code["02"].role_skill == "analyst"
    assert spec.stages_by_code["03"].role_skill == "architect"
    assert spec.stages_by_code["04"].role_skill == "architect"
    assert spec.stages_by_code["05"].role_skill == "analyst"
    assert spec.stages_by_code["06"].role_skill == "ui-reviewer"
    assert spec.stages_by_code["07"].role_skill == "designer"
    assert spec.stages_by_code["09"].session_boundary == "fresh_required"
    assert spec.stages_by_code["08"].session_boundary == "fresh_recommended"

    built_names = build_target("claude-code", tmp_path / "cc", lang="zh")
    assert set(built_names) == expected_skills
    assert not (tmp_path / "cc" / "skills" / "architect-analyst").exists()

    # Slimmed global rules stay concise and free of per-stage schema dumps
    rules_zh = (tmp_path / "cc" / "rules" / "workflow-rules.md").read_text(encoding="utf-8")
    assert "session_boundary" in rules_zh
    assert "prototype_consistency_review" not in rules_zh
    assert "paramsSerializer" not in rules_zh


def test_conditional_guidance_filters_by_ui_api_and_track(tmp_path: Path) -> None:
    cid = "api-only"
    init_project(tmp_path, project_name="CondGuid", track="full")
    state_store.create_change_state(tmp_path, cid, track="full")
    ch = sample_change_ir(cid, has_frontend_ui=False, has_api=True)
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)

    # Backend-only Change in Stages 07/08/09 gets API guidance and ZERO frontend-only guidance
    b07 = ctx_engine.build_stage_context(tmp_path, "07", change_id=cid)
    assert any("OpenAPI" in g for g in b07["guidance"])
    assert not any("user_journeys" in g for g in b07["guidance"])

    b08 = ctx_engine.build_stage_context(tmp_path, "08", change_id=cid)
    assert any("--op-id" in g for g in b08["guidance"])
    assert not any("prototype HTML" in g for g in b08["guidance"])

    b09 = ctx_engine.build_stage_context(tmp_path, "09", change_id=cid)
    assert any("verification_env" in g for g in b09["guidance"])
    assert not any("visual-check.json" in g for g in b09["guidance"])
    assert not any("journey_checks" in g for g in b09["guidance"])

    # Micro track Stage 09 gets lightweight micro guidance instead of full/standard verification_env prose
    micro_root = tmp_path / "micro"
    init_project(micro_root, project_name="MicroGuid", track="micro")
    state_store.create_change_state(micro_root, "fix-1", track="micro")
    ch_m = sample_change_ir("fix-1", has_frontend_ui=False, has_api=False)
    write_json(ir_store.change_ir_path(micro_root, "fix-1"), ch_m)
    b09_m = ctx_engine.build_stage_context(micro_root, "09", change_id="fix-1")
    assert any("stub/mock/fake" in g for g in b09_m["guidance"])
    assert not any("NOT_APPLICABLE" in g for g in b09_m["guidance"])
    assert not any("OpenAPI" in g for g in b09_m["guidance"])


def test_full_stack_op_ac_journey_slicing_and_complete_text_rendering(tmp_path: Path) -> None:
    cid = "order-slice"
    init_project(tmp_path, project_name="SliceDemo", track="full")
    state_store.create_change_state(tmp_path, cid, track="full")
    oa_path = _write_multi_op_openapi(tmp_path, cid)

    # Unit check OpenAPI slicer
    summaries = extract_all_operation_summaries(oa_path)
    assert {s["operation_id"] for s in summaries} == {"listOrders", "createOrder"}
    sliced_create = slice_openapi_operation(oa_path, "createOrder")
    assert sliced_create is not None
    assert sliced_create["method"] == "POST"
    assert set(sliced_create["request_body_fields"]) == {"crop_name", "quantity"}
    assert set(sliced_create["response_2xx_fields"]) == {"id", "crop_name", "status"}

    ch = sample_change_ir(cid, has_frontend_ui=True, has_api=True)
    ch["development_mode"] = sample_development_mode("existing", reviewed_paths=["src/orders/router.py"])
    ch["external_interfaces"] = [{"id": "EXT-PAY", "provider": "Stripe", "verification_strategy": "sandbox"}]
    ch["do_operations"] = [{"do_id": "DO-001", "create": "createOrder", "read": "listOrders"}]
    ch["shared_contract_impacts"] = [
        {"target": "orders.created.v1", "boundary": "TOLERANT_READER", "policy": "COMPATIBLE_EXTEND"}
    ]
    ch["acceptance_criteria"] = [
        {"id": "AC-001", "description": "Create an order", "operation_ids": ["createOrder"]},
        {"id": "AC-002", "description": "List orders by status", "operation_ids": ["listOrders"]},
    ]
    ch["pages"][0]["controls"] = [
        {
            "id": "FLT-001-status",
            "region": "filter-bar",
            "kind": "select",
            "label": "Status",
            "binds_query_param": "status",
            "options_enum": ["DRAFT", "PAID"],
            "action_id": "ACT-001",
            "debounce_ms": 200,
        }
    ]
    ch["ui_actions"] = [
        {
            "id": "ACT-001",
            "page_id": "PAGE-001",
            "element_id": "init",
            "element_type": "lifecycle",
            "action_type": "init",
            "handler": "loadOrders",
            "operation_id": "listOrders",
            "ac_ids": ["AC-002"],
        },
        {
            "id": "ACT-002",
            "page_id": "PAGE-001",
            "element_id": "submit",
            "element_type": "button",
            "action_type": "submit",
            "handler": "handleSubmit",
            "operation_id": "createOrder",
            "ac_ids": ["AC-001"],
        },
    ]
    ch["field_mappings"] = [
        {"api_field": "crop_name", "db_column": "orders.crop_name", "dto_field": "cropName", "ui_field": "cropName"},
        {"api_field": "status", "db_column": "orders.status", "dto_field": "status", "ui_field": "status"},
    ]
    ch["test_cases"] = [
        {"id": "TC-001", "ac_ids": ["AC-001"], "level": "component", "polarity": "positive", "summary": "Create flow"},
        {"id": "TC-002", "ac_ids": ["AC-002"], "level": "component", "polarity": "positive", "summary": "List flow"},
    ]
    ch["user_journeys"] = [
        {
            "id": "JRN-001",
            "title": "Create order",
            "critical": True,
            "entry_page": "PAGE-001",
            "steps": [{"page_id": "PAGE-001", "trigger_action_id": "ACT-002", "expected_api_calls": ["createOrder"]}],
            "expected_terminal_state": "order_created",
            "ac_ids": ["AC-001"],
            "verified_by_tc_ids": ["TC-001"],
        }
    ]
    write_json(ir_store.domain_ir_path(tmp_path), sample_domain_ir())
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)
    write_json(
        ir_store.governance_ir_path(tmp_path),
        {
            "constraints": [{"id": "CON-001", "level": "HARD", "frozen": True, "rule": "Never return raw ORM models"}],
            "open_questions": [{"id": "OQ-001", "status": "OPEN", "blocking": False, "question": "Retention window?"}],
            "lessons": [{"id": "LES-001", "stage": "08", "summary": "Always assert 400 on unknown query keys"}],
        },
    )

    # 1. Stage 08 overview includes upstream_digest (slice, codebase_understanding, journey_progress, openapi_ops)
    #    and strips Stage 05/06 historical Q&A noise!
    b_over = ctx_engine.build_stage_context(tmp_path, "08", change_id=cid)
    ud = b_over["upstream_digest"]
    assert ud["slice"]["owned"] == ["src/orders/**"]
    assert ud["codebase_understanding"]["reviewed_paths"] == ["src/orders/router.py"]
    assert ud["journey_progress"]["done"] == 0 and ud["journey_progress"]["total"] == 1
    assert "--journey-id JRN-001" in ud["journey_progress"]["next_recommended_command"]
    assert "requirements_discovery" not in json.dumps(ud)
    assert "competitor_research" not in json.dumps(ud)

    # Once TC-001 passes in protected receipt, journey_progress updates to 1/1 PASS
    write_json(
        receipt_path(tmp_path, cid, "08-implementation"),
        {
            "overall_status": "PASS",
            "commands": [{"layer": "component", "status": "PASS", "report": {"tests": ["TC-001 create order"]}}],
        },
    )
    b_over_pass = ctx_engine.build_stage_context(tmp_path, "08", change_id=cid)
    assert b_over_pass["upstream_digest"]["journey_progress"]["done"] == 1

    # 2. --journey-id returns full-stack packet (scoped_journey, field_mappings, openapi_ops, test_cases, ACs, inlined inputs)
    b_jrn = ctx_engine.build_stage_context(tmp_path, "08", change_id=cid, journey_id="JRN-001", extract_ids=["DO-001"])
    assert b_jrn["scoped_journey"]["id"] == "JRN-001"
    assert {fm["api_field"] for fm in b_jrn["scoped_field_mappings"]} >= {"crop_name"}
    assert {op["operation_id"] for op in b_jrn["scoped_openapi_operations"]} == {"createOrder", "listOrders"}
    assert [tc["id"] for tc in b_jrn["scoped_test_cases"]] == ["TC-001"]
    ir_in = next(i for i in b_jrn["inputs"] if i["path"] == f".digoo/ir/changes/{cid}.json")
    assert ir_in["inlined"] is True and ir_in["priority"] == "on_demand"

    # 3. Text renderer MUST emit actual IR_SLICE items, actual GOVERNANCE text, INTERACTION_CHECKLIST,
    #    SCOPED_JOURNEY, SCOPED_OPENAPI_OPS, SCOPED_FIELD_MAPPINGS, and query style/explode!
    txt = ctx_engine.format_stage_context_text(b_jrn)
    assert "SESSION_BOUNDARY=fresh_recommended" in txt
    assert "Never return raw ORM models" in txt
    assert "Always assert 400 on unknown query keys" in txt
    assert "[data_objects][DO-001]" in txt
    assert "SCOPED_JOURNEY:" in txt
    assert "SCOPED_OPENAPI_OPS:" in txt
    assert "SCOPED_FIELD_MAPPINGS:" in txt
    assert "INTERACTION_CHECKLIST[PAGE-001]:" in txt
    assert "style=form,explode=true" in txt
    assert "inlined-slice" in txt

    # 4. --op-id and --ac-id work cleanly for backend-only Changes too!
    b_op = ctx_engine.build_stage_context(tmp_path, "08", change_id=cid, op_id="createOrder")
    assert [op["operation_id"] for op in b_op["scoped_openapi_operations"]] == ["createOrder"]
    assert [fm["api_field"] for fm in b_op["scoped_field_mappings"]] == ["crop_name", "status"]

    b_ac = ctx_engine.build_stage_context(tmp_path, "08", change_id=cid, ac_id="AC-001")
    assert [a["id"] for a in b_ac["scoped_acceptance_criteria"]] == ["AC-001"]
    assert [tc["id"] for tc in b_ac["scoped_test_cases"]] == ["TC-001"]

    # 5. Extended query_ir_by_ids indexes EXT-*, page controls, DO-OP:*, and shared_contract_impacts
    q = ir_store.query_ir_by_ids(
        tmp_path,
        ["EXT-PAY", "FLT-001-status", "DO-OP:DO-001", "DO-001", "orders.created.v1"],
        change_id=cid,
    )
    assert q["missing"] == []
    assert q["matched"]["EXT-PAY"]["kind"] == "external_interfaces"
    assert q["matched"]["FLT-001-status"]["item"]["page_id"] == "PAGE-001"
    assert q["matched"]["DO-001"]["do_operation"]["create"] == "createOrder"
    assert q["matched"]["orders.created.v1"]["kind"] == "shared_contract_impacts"

    # 6. Oversized OpenAPI triggers context_warnings when unscoped, disappears when sliced via --op-id
    big_oa = json.loads(oa_path.read_text(encoding="utf-8"))
    big_oa["info"]["description"] = "X" * 35_000
    write_json(oa_path, big_oa)
    b_unscoped = ctx_engine.build_stage_context(tmp_path, "08", change_id=cid)
    assert any("--op-id" in w for w in (b_unscoped.get("context_warnings") or []))
    b_scoped_op = ctx_engine.build_stage_context(tmp_path, "08", change_id=cid, op_id="createOrder")
    assert not any("openapi.json" in w for w in (b_scoped_op.get("context_warnings") or []))


def test_governance_lessons_and_open_questions_cover_stages_03_06_09(tmp_path: Path) -> None:
    cid = "gov-cov"
    init_project(tmp_path, project_name="GovCov", track="full")
    state_store.create_change_state(tmp_path, cid, track="full")
    write_json(ir_store.change_ir_path(tmp_path, cid), sample_change_ir(cid, has_frontend_ui=True))
    write_json(
        ir_store.governance_ir_path(tmp_path),
        {
            "open_questions": [{"id": "OQ-1", "status": "OPEN", "blocking": False, "question": "Button copy?"}],
            "lessons": [{"id": "LES-1", "stage": "*", "summary": "Verify all transient states"}],
        },
    )
    b03 = ctx_engine.build_stage_context(tmp_path, "03")
    b06 = ctx_engine.build_stage_context(tmp_path, "06", change_id=cid)
    b09 = ctx_engine.build_stage_context(tmp_path, "09", change_id=cid)
    assert len(b03["governance"]["lessons"]) == 1
    assert len(b06["governance"]["lessons"]) == 1
    assert len(b06["governance"]["open_questions"]) == 1
    assert len(b09["governance"]["lessons"]) == 1


def test_stage07_development_mode_baseline_inheritance_rules(tmp_path: Path) -> None:
    cid = "inh-demo"
    init_project(tmp_path, project_name="InhDemo", track="standard")
    write_text(tmp_path / "docs/project/toolchain-report.md", "# Toolchain\nPython 3.11\n")
    dag.finish_stage(tmp_path, "01", summary="ok")
    dag.approve(tmp_path, "01", approver="alice", transition=True)

    # Stage 03 confirms mode='existing'
    bm = sample_baseline_manifest()
    bm["development_mode"] = sample_development_mode("existing", reviewed_paths=["src/app.py"])
    write_text(tmp_path / "docs/architecture/architecture.md", "# Arch\nClean.\n")
    write_json(tmp_path / "docs/architecture/baseline-manifest.json", bm)
    dag.finish_stage(tmp_path, "03", summary="ok")
    app03 = dag.approve(tmp_path, "03", approver="alice", transition=True)
    assert app03["current_step"] == "PROJECT_COMPLETE"

    dag.start_change(tmp_path, cid)
    ch = sample_change_ir(cid, has_frontend_ui=False)
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)
    ir_store.render_markdown_views(tmp_path, change_id=cid)
    dag.finish_stage(tmp_path, "05", change_id=cid, summary="ok")
    app05 = dag.approve(tmp_path, "05", change_id=cid, approver="alice", transition=True)
    assert app05["next_session_boundary"] == "fresh_recommended"

    # 1. Inheriting 'existing' WITHOUT codebase_understanding still FAILS!
    ch["development_mode"] = {
        "mode": "existing",
        "status": "CONFIRMED",
        "inherited_from_baseline": True,
        "summary": "Continuing existing backend repository.",
        "questions_asked": [],
    }
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)
    codes_no_cu = {d.code for d in ir_store.validate_change_ir(tmp_path, cid, phase="design", has_frontend_ui=False)}
    assert "CODEBASE_UNDERSTANDING_MISSING" in codes_no_cu
    assert "DEV_MODE_QUESTIONS_EMPTY" not in codes_no_cu

    # 2. Inheriting 'existing' WITH Change-scoped codebase_understanding PASSES without redundant Q&A!
    ch["development_mode"]["codebase_understanding"] = {
        "status": "COMPLETED",
        "reviewed_paths": ["src/orders/repo.py"],
        "summary": "Reviewed existing repository layer.",
    }
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)
    assert ir_store.validate_change_ir(tmp_path, cid, phase="design", has_frontend_ui=False) == []
    assert "preflight_warning" not in ctx_engine.build_stage_context(tmp_path, "07", change_id=cid)

    ir_store.render_markdown_views(tmp_path, change_id=cid)
    assert "inherited from Stage 03 baseline" in (tmp_path / f"changes/{cid}/design.md").read_text(encoding="utf-8")

    # 3. Downgrading Stage 03 'existing' -> Stage 07 'greenfield' WITHOUT Q&A MUST STILL FAIL!
    ch["development_mode"] = {
        "mode": "greenfield",
        "status": "CONFIRMED",
        "inherited_from_baseline": True,
        "summary": "Trying to bypass existing code check.",
        "questions_asked": [],
    }
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)
    codes_downgrade = {d.code for d in ir_store.validate_change_ir(tmp_path, cid, phase="design", has_frontend_ui=False)}
    assert "DEV_MODE_QUESTIONS_EMPTY" in codes_downgrade


def test_prepare_verifier_evidence_mcp_scaffold_and_priority_fixes(tmp_path: Path, capsys) -> None:
    cid = "verify-prep"
    init_project(tmp_path, project_name="VerifyPrep", track="full")
    state_store.create_change_state(tmp_path, cid, track="full")
    ch = sample_change_ir(cid, has_frontend_ui=True, has_api=False)
    ch["external_interfaces"] = [{"id": "EXT-PAY", "provider": "Stripe", "verification_strategy": "sandbox"}]
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)
    write_json(
        tmp_path / f"changes/{cid}/evidence/builder-verification.json",
        {"verdict": "PASS", "builder_identity": "builder-bot", "diff_sha256": "abc123", "smoke_status": "PASS"},
    )
    write_json(
        receipt_path(tmp_path, cid, "09-independent-verify"),
        {
            "overall_status": "PASS",
            "smoke_status": "PASS",
            "diff_sha256": "abc123",
            "commands": [
                {"stack_id": "web", "layer": "component", "status": "PASS", "report": {"tests": ["TC-001 submit"]}}
            ],
        },
    )

    # Self-review blocked upfront
    with pytest.raises(TransitionError, match="must differ from Stage 08 builder_identity"):
        dag.prepare_verifier_evidence(tmp_path, cid, reviewer_identity="builder-bot")

    # Prepare via CLI populates builder_identity, test_runs, external_interface_checks & journey_checks skeletons
    rc = cli_main(
        [
            "workflow",
            "--root",
            str(tmp_path),
            "prepare-verifier-evidence",
            "--change-id",
            cid,
            "--reviewer",
            "reviewer-alice",
            "--mode",
            "staging",
            "--target",
            "https://staging.example.com",
        ]
    )
    assert rc == 0
    ev_doc = json.loads((tmp_path / f"changes/{cid}/evidence/independent-verification.json").read_text(encoding="utf-8"))
    assert ev_doc["builder_identity"] == "builder-bot"
    assert ev_doc["reviewer_identity"] == "reviewer-alice"
    assert ev_doc["test_runs"] == [{"name": "web:component", "status": "PASS"}]
    assert ev_doc["verification_env"]["mode"] == "staging"
    assert ev_doc["verification_env"]["used_stubs"] is False
    assert ev_doc["verification_env"]["external_interface_checks"][0]["id"] == "EXT-PAY"
    assert ev_doc["journey_checks"][0]["journey_id"] == "JRN-001"

    # MCP server exposes digoo_ir_scaffold, digoo_prepare_verifier_evidence, and digoo_context(op_id/ac_id)
    srv = DigooMCPServer(tmp_path)
    tools = {t["name"] for t in srv.handle_request({"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}})["result"]["tools"]}
    assert {"digoo_ir_scaffold", "digoo_prepare_verifier_evidence"} <= tools

    sc_resp = srv.handle_request(
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "digoo_ir_scaffold", "arguments": {"stage": "02"}}}
    )
    assert sc_resp["result"]["isError"] is False
    assert (tmp_path / ".digoo/ir/domain.json").is_file()

    # CLI check stage prints PRIORITY_FIXES summary on failure
    capsys.readouterr()
    rc_fail = cli_main(["check", "--root", str(tmp_path), "stage", "--step", "02-requirements", "--preview"])
    assert rc_fail == 1
    out = capsys.readouterr().out
    assert "PRIORITY_FIXES:" in out


def test_domain_flows_propagate_as_guiding_context_without_hard_constraint(tmp_path: Path) -> None:
    cid = "flow-guide"
    init_project(tmp_path, project_name="FlowGuide", track="full")
    state_store.create_change_state(tmp_path, cid, track="full")

    dom = sample_domain_ir()
    dom["flows"][0]["nodes"] = [
        {"id": "NODE-001", "role": "ROLE-001", "action": "Create order", "next": ["NODE-002"]},
        {"id": "NODE-002", "role": "ROLE-001", "action": "Confirm payment"},
    ]
    write_json(ir_store.domain_ir_path(tmp_path), dom)

    ch = sample_change_ir(cid, has_frontend_ui=True, has_api=True)
    ch["user_journeys"] = [
        {
            "id": "JRN-001",
            "title": "Submit order flow",
            "entry_page": "PAGE-001",
            "flow_ref": "FLOW-001",
            "steps": [{"page_id": "PAGE-001", "trigger_action_id": "ACT-001", "expected_api_calls": ["createOrder"]}],
            "expected_terminal_state": "Order confirmed",
            "ac_ids": ["AC-001"],
            "verified_by_tc_ids": ["TC-001"],
        }
    ]
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)

    # Stage 03 and 07 expose compact domain_flows index in upstream_digest as guiding context
    b03 = ctx_engine.build_stage_context(tmp_path, "03")
    assert b03["upstream_digest"]["domain"]["flows"] == 1
    assert b03["upstream_digest"]["domain"]["domain_flows"] == [{"id": "FLOW-001", "name": "Order Checkout"}]

    b07 = ctx_engine.build_stage_context(tmp_path, "07", change_id=cid)
    assert b07["upstream_digest"]["domain_flows"] == [{"id": "FLOW-001", "name": "Order Checkout"}]
    assert any("optional" in g.lower() and "flow_ref" in g for g in b07["guidance"])

    # Stage 08 --journey-id attaches scoped_domain_flow when flow_ref matches
    b08_linked = ctx_engine.build_stage_context(tmp_path, "08", change_id=cid, journey_id="JRN-001")
    assert b08_linked["scoped_domain_flow"]["id"] == "FLOW-001"
    assert len(b08_linked["scoped_domain_flow"]["nodes"]) == 2
    txt_linked = ctx_engine.format_stage_context_text(b08_linked)
    assert "SCOPED_DOMAIN_FLOW (guide): FLOW-001 (Order Checkout)" in txt_linked
    assert "NODE-001[ROLE-001]: Create order -> NODE-002" in txt_linked

    # Stage 09 overview shows optional user_journey_flows mapping; --journey-id attaches scoped_domain_flow
    b09_linked = ctx_engine.build_stage_context(tmp_path, "09", change_id=cid)
    assert b09_linked["upstream_digest"]["user_journeys"] == ["JRN-001"]
    assert b09_linked["upstream_digest"]["user_journey_flows"] == {"JRN-001": "FLOW-001"}
    assert any("scoped_domain_flow" in g for g in b09_linked["guidance"])
    b09_scoped = ctx_engine.build_stage_context(tmp_path, "09", change_id=cid, journey_id="JRN-001")
    assert b09_scoped["scoped_domain_flow"]["id"] == "FLOW-001"
    assert "SCOPED_DOMAIN_FLOW (guide): FLOW-001 (Order Checkout)" in ctx_engine.format_stage_context_text(b09_scoped)

    # Omitting flow_ref stays valid with zero warnings or errors (guiding convention, not hard constraint)
    ch["user_journeys"][0].pop("flow_ref")
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)
    b08_unlinked = ctx_engine.build_stage_context(tmp_path, "08", change_id=cid, journey_id="JRN-001")
    assert "scoped_domain_flow" not in b08_unlinked
    assert not b08_unlinked.get("context_warnings")
    txt_unlinked = ctx_engine.format_stage_context_text(b08_unlinked)
    assert "SCOPED_DOMAIN_FLOW" not in txt_unlinked

    b09_unlinked = ctx_engine.build_stage_context(tmp_path, "09", change_id=cid)
    assert b09_unlinked["upstream_digest"]["user_journeys"] == ["JRN-001"]
    assert "user_journey_flows" not in b09_unlinked["upstream_digest"]
    assert not b09_unlinked.get("context_warnings")
