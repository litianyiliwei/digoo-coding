"""Focused regression tests for Step 1 audit fixes:
OpenAPI faithful schema slicing, strict context scoping, compact MCP/CLI outputs,
Reviewer Focus injection, semantic baseline hashing, REJECTED footprint blocking,
IV builder cross-check, canonical exceptions status, and scoped governance filtering.
"""
from __future__ import annotations

import json
import subprocess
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
from digoo.analyzers.footprint import check_change_footprint, compute_diff_snapshot, git_changed_files
from digoo.analyzers.openapi import slice_openapi_operation
from digoo.cli.init_cmd import init_project
from digoo.cli.main import main as cli_main
from digoo.domain import GateStatus, RunContext
from digoo.engine import context as ctx_engine
from digoo.engine import dag, guard
from digoo.gates import run_single_gate
from digoo.mcp.server import DigooMCPServer
from digoo.plugins.builder import build_target
from digoo.storage import exceptions_store, ir_store, state_store


def test_openapi_slice_preserves_types_required_nested_enums_errors_and_security(tmp_path: Path) -> None:
    oa_path = tmp_path / "openapi.json"
    write_json(
        oa_path,
        {
            "openapi": "3.0.3",
            "info": {"title": "Orders", "version": "1.0.0"},
            "security": [{"bearerAuth": []}],
            "components": {
                "schemas": {
                    "Address": {
                        "type": "object",
                        "required": ["city"],
                        "properties": {"city": {"type": "string"}},
                    },
                    "CreateOrderReq": {
                        "type": "object",
                        "required": ["crop_name", "status"],
                        "properties": {
                            "crop_name": {"type": "string", "minLength": 1},
                            "status": {"type": "string", "enum": ["DRAFT", "PAID"]},
                            "address": {"$ref": "#/components/schemas/Address"},
                        },
                    },
                }
            },
            "paths": {
                "/api/orders": {
                    "post": {
                        "operationId": "createOrder",
                        "requestBody": {
                            "required": True,
                            "content": {
                                "application/json": {
                                    "schema": {"$ref": "#/components/schemas/CreateOrderReq"}
                                }
                            },
                        },
                        "responses": {
                            "201": {
                                "description": "Created",
                                "content": {
                                    "application/json": {
                                        "schema": {
                                            "type": "object",
                                            "required": ["id"],
                                            "properties": {"id": {"type": "string", "format": "uuid"}},
                                        }
                                    }
                                },
                            },
                            "400": {
                                "description": "Invalid request",
                                "content": {
                                    "application/json": {
                                        "schema": {
                                            "type": "object",
                                            "properties": {"code": {"type": "string"}},
                                        }
                                    }
                                },
                            },
                        },
                    }
                }
            },
        },
    )
    sliced = slice_openapi_operation(oa_path, "createOrder")
    assert sliced is not None
    assert sliced["security"] == [{"bearerAuth": []}]
    assert sliced["request_body_required"] is True
    req_schema = sliced["request_body_schema"]
    assert req_schema["required"] == ["crop_name", "status"]
    assert req_schema["properties"]["status"]["enum"] == ["DRAFT", "PAID"]
    assert req_schema["properties"]["address"]["properties"]["city"]["type"] == "string"
    assert sliced["response_2xx_schemas"]["201"]["properties"]["id"]["format"] == "uuid"
    assert sliced["error_responses"]["400"]["description"] == "Invalid request"


def test_context_rejects_unknown_scope_ids_and_omits_missing_optional_inputs(tmp_path: Path) -> None:
    cid = "scope-strict"
    init_project(tmp_path, project_name="ScopeStrict", track="full")
    state_store.create_change_state(tmp_path, cid, track="full")
    ch = sample_change_ir(cid, has_frontend_ui=True, has_api=True)
    ch["field_mappings"] = [{"api_field": "unrelated_field", "db_column": "x.y", "dto_field": "x", "ui_field": "x"}]
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)
    write_json(
        tmp_path / f"changes/{cid}/api/openapi.json",
        {
            "openapi": "3.0.3",
            "info": {"title": "Orders", "version": "1.0.0"},
            "paths": {
                "/orders": {
                    "get": {
                        "operationId": "listOrders",
                        "responses": {
                            "200": {
                                "description": "ok",
                                "content": {
                                    "application/json": {
                                        "schema": {"type": "object", "properties": {"id": {"type": "string"}}}
                                    }
                                },
                            }
                        },
                    }
                }
            },
        },
    )

    for kwargs in (
        {"page_id": "PAGE-999"},
        {"journey_id": "JRN-999"},
        {"op_id": "noSuchOp"},
        {"ac_id": "AC-999"},
    ):
        with pytest.raises(ValueError, match="Unknown"):
            ctx_engine.build_stage_context(tmp_path, "08", change_id=cid, **kwargs)

    # Scoped op_id must NOT fall back to dumping unrelated field_mappings, and must drop duplicate openapi_operations index
    b_op = ctx_engine.build_stage_context(tmp_path, "08", change_id=cid, op_id="listOrders")
    assert "scoped_field_mappings" not in b_op
    assert "openapi_operations" not in (b_op.get("upstream_digest") or {})

    # Optional non-existent inputs (e.g. exceptions.json) are omitted from rendered text INPUTS
    b09 = ctx_engine.build_stage_context(tmp_path, "09", change_id=cid)
    txt09 = ctx_engine.format_stage_context_text(b09)
    inputs_section = txt09.split("INPUTS:\n", 1)[1].split("OUTPUTS:\n", 1)[0]
    assert f"changes/{cid}/evidence/exceptions.json" not in inputs_section

    # CLI rejects missing --change-id for change-scoped stages
    rc = cli_main(["context", "--root", str(tmp_path), "--stage", "08"])
    assert rc == 1


def test_mcp_compact_outputs_reviewer_focus_and_pending_verifier_verdict(tmp_path: Path) -> None:
    init_project(tmp_path, project_name="McpCompact", track="full")
    srv = DigooMCPServer(tmp_path)

    # 1. Missing change_id rejected for change-scoped stage
    err_resp = srv.handle_request(
        {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "digoo_context", "arguments": {"stage": "08"}}}
    )
    assert err_resp["result"]["isError"] is True

    # 2. digoo_context defaults to lean text, format=json returns compact single-line JSON
    txt_resp = srv.handle_request(
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "digoo_context", "arguments": {"stage": "01"}}}
    )
    txt_out = txt_resp["result"]["content"][0]["text"]
    assert txt_out.startswith("STAGE=01-bootstrap")
    json_resp = srv.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "digoo_context", "arguments": {"stage": "01", "format": "json"}},
        }
    )
    raw_json = json_resp["result"]["content"][0]["text"]
    assert "\n  " not in raw_json
    assert json.loads(raw_json)["stage_id"] == "01-bootstrap"

    # 3. digoo_finish_stage writes --reviewer-focus directly into review packet & handoff markdown and returns compact summary
    write_text(tmp_path / "docs/project/toolchain-report.md", "# Toolchain\nPython 3.11\n")
    fin_resp = srv.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {
                "name": "digoo_finish_stage",
                "arguments": {
                    "stage": "01",
                    "summary": "Bootstrapped repo",
                    "reviewer_focus": "Confirm Python 3.11 runtime and full track.",
                },
            },
        }
    )
    fin_payload = json.loads(fin_resp["result"]["content"][0]["text"])
    assert "gates" not in fin_payload
    assert fin_payload["gates_passed"] == fin_payload["gates_total"]
    handoff_md = (tmp_path / fin_payload["handoff_report"]).read_text(encoding="utf-8")
    assert "## Reviewer Focus\n\nConfirm Python 3.11 runtime and full track." in handoff_md
    pkt = json.loads((tmp_path / fin_payload["review_packet"]).read_text(encoding="utf-8"))
    assert pkt["reviewer_focus"] == "Confirm Python 3.11 runtime and full track."

    # 4. digoo_prepare_verifier_evidence marks verdict PENDING when receipt missing and returns compact summary
    cid = "pend-ver"
    state_store.create_change_state(tmp_path, cid, track="full")
    write_json(ir_store.change_ir_path(tmp_path, cid), sample_change_ir(cid, has_frontend_ui=False))
    pv_resp = srv.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 5,
            "method": "tools/call",
            "params": {
                "name": "digoo_prepare_verifier_evidence",
                "arguments": {"change_id": cid, "reviewer": "reviewer-2"},
            },
        }
    )
    pv_summary = json.loads(pv_resp["result"]["content"][0]["text"])
    assert pv_summary["verdict"] == "PENDING"
    assert "receipt_missing" in pv_summary["pending_fields"]

    # 5. Rules no longer instruct manual edits to .digoo/evidence/**
    build_target("claude-code", tmp_path / "pl-zh", lang="zh")
    rules_zh = (tmp_path / "pl-zh/rules/workflow-rules.md").read_text(encoding="utf-8")
    assert "--reviewer-focus" in rules_zh
    assert "仅补齐 `## Reviewer Focus`" not in rules_zh


def test_footprint_rejects_rejected_delta_and_handles_git_z_non_ascii(tmp_path: Path) -> None:
    cid = "fp-rej"
    write_json(ir_store.change_ir_path(tmp_path, cid), sample_change_ir(cid, has_frontend_ui=False))
    write_json(
        exceptions_store.exceptions_path(tmp_path, cid),
        {
            "exceptions": [
                {
                    "id": "EXC-1",
                    "kind": "footprint_delta",
                    "status": "REJECTED",
                    "path": "src/forbidden.py",
                    "reason": "Out of scope",
                },
                {
                    # Canonical exceptions.json must NOT auto-promote missing status to APPROVED even with approved_by
                    "id": "EXC-2",
                    "kind": "footprint_delta",
                    "path": "src/implicit.py",
                    "reason": "Missing status",
                    "approved_by": "reviewer-2",
                },
            ]
        },
    )
    diags08 = check_change_footprint(tmp_path, cid, changed_files=["src/forbidden.py"])
    assert any(d.code == "FOOTPRINT_OUT_OF_SLICE" for d in diags08)
    diags09 = check_change_footprint(tmp_path, cid, changed_files=["src/implicit.py"], require_delta_approval=True)
    assert any(d.code == "EXCEPTION_UNAPPROVED" for d in diags09)

    # Git `-z` handles spaces and non-ASCII filenames accurately
    git_dir = tmp_path / "git-repo"
    git_dir.mkdir()
    subprocess.run(["git", "init", str(git_dir)], check=True, capture_output=True)
    target = git_dir / "src" / "农田 配置.py"
    target.parent.mkdir(parents=True)
    target.write_text("x = 1\n", encoding="utf-8")
    changed = git_changed_files(git_dir)
    assert changed == ["src/农田 配置.py"]


def test_iv_uses_bv_builder_for_self_sign_and_mismatch(tmp_path: Path) -> None:
    cid = "iv-pin"
    init_project(tmp_path, project_name="IvPin", track="micro")
    write_json(ir_store.change_ir_path(tmp_path, cid), sample_change_ir(cid, has_frontend_ui=False))
    write_text(tmp_path / "src/orders/svc.py", "def ok(): return 1\n")
    snap = compute_diff_snapshot(tmp_path, changed_files=["src/orders/svc.py"])
    write_json(
        tmp_path / f"changes/{cid}/evidence/builder-verification.json",
        {"builder_identity": "builder-1", "verdict": "PASS", "diff_sha256": snap["diff_sha256"]},
    )
    write_json(
        exceptions_store.exceptions_path(tmp_path, cid),
        {
            "exceptions": [
                {
                    "id": "EXC-1",
                    "kind": "static_waiver",
                    "status": "APPROVED",
                    "rule": "BACKEND_HARDCODED_RESPONSE",
                    "path": "src/orders/svc.py",
                    "reason": "test",
                    "approved_by": "builder-1",
                }
            ]
        },
    )
    write_text(tmp_path / f"changes/{cid}/evidence/independent-verification.md", "# Verify\nPASS\n")
    write_json(
        tmp_path / f"changes/{cid}/evidence/independent-verification.json",
        {
            "builder_identity": "spoofed-other",  # mismatch with BV + hides self-sign
            "reviewer_identity": "reviewer-2",
            "verdict": "PASS",
            "diff_sha256": snap["diff_sha256"],
            "test_runs": [{"name": "pytest", "status": "PASS"}],
        },
    )
    r09 = run_single_gate(
        "independent-verification",
        RunContext(root=tmp_path, change_id=cid, stage_id="09-independent-verify", track="micro"),
    )
    codes = {d.code for d in r09.diagnostics}
    assert "IV_BUILDER_IDENTITY_MISMATCH" in codes
    assert "EXCEPTION_SELF_SIGNED" in codes


def test_amend_baseline_semantic_hash_rejects_noop_and_allowed_file_cli(tmp_path: Path) -> None:
    init_project(tmp_path, project_name="SemHash", track="full")
    write_text(tmp_path / "docs/project/toolchain-report.md", "# Toolchain\nPython 3.11\n")
    dag.finish_stage(tmp_path, "01", summary="ok")
    dag.approve(tmp_path, "01", approver="alice", transition=True)
    write_json(ir_store.domain_ir_path(tmp_path), sample_domain_ir())
    dag.finish_stage(tmp_path, "02", summary="ok")
    dag.approve(tmp_path, "02", approver="alice", transition=True)
    write_text(tmp_path / "docs/architecture/architecture.md", "# Arch\nModular.\n")
    write_json(tmp_path / "docs/architecture/baseline-manifest.json", sample_baseline_manifest())
    dag.finish_stage(tmp_path, "03", summary="ok")
    dag.approve(tmp_path, "03", approver="alice", transition=True)
    write_json(ir_store.roadmap_ir_path(tmp_path), sample_roadmap_ir())
    dag.finish_stage(tmp_path, "04", summary="ok")
    dag.approve(tmp_path, "04", approver="alice", transition=True)

    cid = "order-crud"
    dag.start_change(tmp_path, cid)
    ch = sample_change_ir(cid, has_frontend_ui=False)
    ch["baseline_impact"] = {"classification": "COMPATIBLE_EXTEND", "notes": "Add field"}
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)
    write_json(tmp_path / f"changes/{cid}/evidence/independent-verification.json", {"verdict": "PASS"})
    write_text(
        tmp_path / f"changes/{cid}/evidence/acceptance.md",
        "# Acceptance\nStage 09 PASS.\n\n## Baseline Write-Back\nUpdated.\n",
    )

    # Start amendment via CLI with explicit --allowed-file whitelist
    rc = cli_main(
        [
            "workflow",
            "--root",
            str(tmp_path),
            "amend-baseline",
            "--action",
            "start",
            "--reason",
            "writeback",
            "--change-id",
            cid,
            "--allowed-file",
            "docs/architecture/baseline-manifest.json",
        ]
    )
    assert rc == 0
    assert guard.evaluate_write(tmp_path, "docs/architecture/baseline-manifest.json").allowed
    assert not guard.evaluate_write(tmp_path, ".digoo/ir/domain.json").allowed

    # No-op finish (only frozen_at changes) MUST still fail ACCEPTANCE_BASELINE_NOT_UPDATED
    dag.amend_baseline_finish(tmp_path, approver="alice", summary="noop", change_id=cid)
    r_noop = run_single_gate(
        "acceptance-audit",
        RunContext(root=tmp_path, change_id=cid, stage_id="10-acceptance", track="full"),
    )
    assert "ACCEPTANCE_BASELINE_NOT_UPDATED" in {d.code for d in r_noop.diagnostics}


def test_governance_scope_change_filter_bindings_and_micro_skip(tmp_path: Path) -> None:
    init_project(tmp_path, project_name="GovScope", track="full")
    cid = "ui-only"
    state_store.create_change_state(tmp_path, cid, track="full")
    ch = sample_change_ir(cid, has_frontend_ui=True, has_api=False)
    ch["constraint_bindings"] = [{"constraint_id": "CON-UI", "status": "SATISFIED", "evidence": "Used tokens"}]
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)
    write_json(
        ir_store.governance_ir_path(tmp_path),
        {
            "constraints": [
                {"id": "CON-API", "level": "HARD", "frozen": True, "scope": "api", "rule": "API only"},
                {"id": "CON-UI", "level": "HARD", "frozen": True, "scope": "ui", "rule": "UI tokens required"},
            ],
            "open_questions": [
                {"id": "OQ-OTHER", "status": "OPEN", "blocking": False, "change_id": "other-chg", "question": "Noise?"},
                {"id": "OQ-MINE", "status": "OPEN", "blocking": False, "change_id": cid, "question": "Keep?"},
            ],
            "lessons": [{"id": f"LES-{i}", "stage": "*", "summary": f"tip {i}"} for i in range(12)],
        },
    )

    b07 = ctx_engine.build_stage_context(tmp_path, "07", change_id=cid)
    assert {c["id"] for c in b07["governance"]["hard_constraints"]} == {"CON-UI"}
    assert {q["id"] for q in b07["governance"]["open_questions"]} == {"OQ-MINE"}
    assert len(b07["governance"]["lessons"]) == 8
    assert b07["governance"]["lessons_omitted"] == 4

    b08 = ctx_engine.build_stage_context(tmp_path, "08", change_id=cid)
    assert "hard_constraints" not in b08["governance"]
    assert b08["governance"]["constraint_bindings"][0]["constraint_id"] == "CON-UI"
    assert b08["governance"]["constraint_bindings"][0]["rule"] == "UI tokens required"

    # Micro track skips governance injection to match spec inputs
    micro_root = tmp_path / "micro"
    init_project(micro_root, project_name="GovMicro", track="micro")
    state_store.create_change_state(micro_root, "m-1", track="micro")
    write_json(ir_store.governance_ir_path(micro_root), {"lessons": [{"id": "L1", "stage": "*", "summary": "x"}]})
    bm = ctx_engine.build_stage_context(micro_root, "08", change_id="m-1")
    assert "governance" not in bm
