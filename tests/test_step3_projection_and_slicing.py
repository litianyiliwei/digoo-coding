"""Regression tests for Step 2 focus & diagnostic upgrades:
- Shared text/JSON projection (`dom_marker`, `options_enum`, `kind`, `non_ui_params`, query type/required, `SCOPED_UX_DEVIATIONS`)
- High-attention ordering (`GOVERNANCE`/`CROSS_CUTTING` before `INPUTS`), compact `GATES`, deduplicated `PREFLIGHT`
- Pure `--op-id` slicing shrinks context below unscoped default (no 4-page control explosion)
- `--journey-id` narrows `api_query_params`, `scoped_test_cases`, and `journey_progress`
- OpenAPI slicing preserves `description`/`example`/`readOnly`/array `items_constraints` and warns dangling ops
- Stage 07/08/09/10 digest enrichments & Stage 08 preflight checklist
- Per-gate `fix_hint` deduplication, round-robin `priority_fixes`, and `finish-stage` failure diagnostics (CLI & MCP)
- Claude Code subagent templates closing evidence & finish-stage chain
"""
from __future__ import annotations

import json
from pathlib import Path

from conftest import sample_baseline_manifest, sample_change_ir, write_json, write_text
from digoo.analyzers.openapi import slice_openapi_operation
from digoo.cli.init_cmd import init_project
from digoo.cli.main import main as cli_main
from digoo.domain import Diagnostic, GateReport, GateStatus, Severity
from digoo.engine import context as ctx_engine
from digoo.gates.registry import summarize_gate_reports
from digoo.mcp.server import DigooMCPServer
from digoo.plugins import build_target
from digoo.storage import ir_store, state_store


def _write_rich_openapi(tmp_path: Path, cid: str) -> Path:
    oa_path = tmp_path / f"changes/{cid}/api/openapi.json"
    write_json(
        oa_path,
        {
            "openapi": "3.0.3",
            "info": {"title": "Orders API", "version": "1.0.0"},
            "paths": {
                "/api/orders": {
                    "get": {
                        "operationId": "listOrders",
                        "summary": "List orders",
                        "parameters": [
                            {
                                "name": "status",
                                "in": "query",
                                "required": True,
                                "description": "Filter orders by lifecycle status",
                                "style": "form",
                                "explode": True,
                                "schema": {
                                    "type": "array",
                                    "items": {
                                        "type": "string",
                                        "enum": ["DRAFT", "PAID"],
                                        "minLength": 4,
                                        "pattern": "^[A-Z]+$",
                                    },
                                },
                            },
                            {
                                "name": "keyword",
                                "in": "query",
                                "description": "Free-text search keyword",
                                "example": "wheat",
                                "schema": {"type": "string", "maxLength": 64},
                            },
                        ],
                        "responses": {
                            "200": {
                                "description": "OK",
                                "content": {
                                    "application/json": {
                                        "schema": {
                                            "type": "object",
                                            "properties": {
                                                "id": {
                                                    "type": "string",
                                                    "readOnly": True,
                                                    "description": "Immutable order UUID",
                                                    "example": "ord-001",
                                                },
                                                "crop_name": {
                                                    "type": "string",
                                                    "description": "Primary crop name for order line",
                                                },
                                            },
                                        }
                                    }
                                },
                            }
                        },
                    },
                    "post": {
                        "operationId": "exportOrders",
                        "summary": "Export orders",
                        "parameters": [
                            {"name": "format", "in": "query", "schema": {"type": "string", "enum": ["csv", "xlsx"]}}
                        ],
                        "responses": {
                            "200": {
                                "description": "OK",
                                "content": {
                                    "application/json": {
                                        "schema": {"type": "object", "properties": {"job_id": {"type": "string"}}}
                                    }
                                },
                            }
                        },
                    },
                }
            },
        },
    )
    return oa_path


def test_text_projection_preserves_wiring_fields_ux_deviations_and_high_attention_order(tmp_path: Path) -> None:
    init_project(tmp_path, project_name="ProjText", track="full")
    cid = "proj-1"
    state_store.create_change_state(tmp_path, cid, track="full")
    _write_rich_openapi(tmp_path, cid)

    bm = sample_baseline_manifest()
    bm["cross_cutting"] = [
        {"id": "XC-1", "kind": "error_handling", "policy": "Return 400 on bad enum", "applies_to": ["api"], "enforcement": "review_only"}
    ]
    write_json(tmp_path / "docs/architecture/baseline-manifest.json", bm)
    write_json(
        ir_store.governance_ir_path(tmp_path),
        {"constraints": [{"id": "CON-1", "level": "HARD", "frozen": True, "scope": "all", "rule": "No raw ORM"}]},
    )

    ch = sample_change_ir(cid, has_frontend_ui=True, has_api=True)
    ch["pages"] = [
        {
            "id": "PAGE-001",
            "platform": "web",
            "route": "/orders",
            "component_path": "src/Orders.vue",
            "non_ui_params": ["tenantId"],
            "controls": [
                {
                    "id": "FLT-001",
                    "kind": "select",
                    "label": "Status",
                    "binds_query_param": "status",
                    "options_enum": ["DRAFT", "PAID"],
                    "dom_marker": "filter-status",
                    "action_id": "ACT-001",
                }
            ],
        }
    ]
    ch["ui_actions"] = [
        {
            "id": "ACT-001",
            "page_id": "PAGE-001",
            "element_id": "filter-status",
            "element_type": "select",
            "action_type": "query",
            "handler": "loadOrders",
            "operation_id": "listOrders",
        }
    ]
    ch["ux_deviations"] = [
        {
            "id": "UXD-001",
            "page_id": "PAGE-001",
            "prototype_ref": "changes/proj-1/design/prototype/PAGE-001.html",
            "original_ux": "Single modal",
            "proposed_ux": "Drawer with confirm step",
            "reason": "Fits mobile viewport",
            "approved_by": "pm-alice",
        }
    ]
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)

    b08 = ctx_engine.build_stage_context(tmp_path, "08", change_id=cid, page_id="PAGE-001")
    assert "slice" not in (b08.get("upstream_digest") or {})
    assert "ux_deviations" not in (b08.get("upstream_digest") or {})
    txt = ctx_engine.format_stage_context_text(b08)

    # All critical wiring fields survive in text format
    assert "FLT-001:Status[select]" in txt
    assert "param=status" in txt
    assert "enum=[DRAFT,PAID]" in txt
    assert "marker=filter-status" in txt
    assert "NON_UI_PARAMS[PAGE-001]:" in txt
    assert "status*:array[DRAFT,PAID](style=form,explode=true)" in txt
    assert "SCOPED_UX_DEVIATIONS:" in txt
    assert "Single modal -> proposed=Drawer with confirm step" in txt
    assert "RISK=low" in txt

    # Redundant flat request_body_fields/response_2xx_fields stripped from SCOPED_OPENAPI_OPS text
    assert '"response_2xx_fields"' not in txt

    # High-attention ordering: GOVERNANCE and CROSS_CUTTING precede INPUTS
    assert txt.index("GOVERNANCE:") < txt.index("INPUTS:")
    assert txt.index("CROSS_CUTTING (1):") < txt.index("INPUTS:")
    # Compact single-line GATES
    assert "GATES: hard=[" in txt

    # PREFLIGHT text does not repeat full action prose when PREFLIGHT_WARNING is present
    b02 = ctx_engine.build_stage_context(tmp_path, "02")
    txt02 = ctx_engine.format_stage_context_text(b02)
    assert "PREFLIGHT: 0/2 DONE (pending: requirements_discovery, competitor_research)" in txt02
    assert "PREFLIGHT_WARNING=" in txt02
    assert "- [PENDING] requirements_discovery:" not in txt02


def test_pure_op_id_slicing_is_smaller_than_unscoped_default_on_multipage_change(tmp_path: Path) -> None:
    init_project(tmp_path, project_name="OpShrink", track="full")
    cid = "multi-page"
    state_store.create_change_state(tmp_path, cid, track="full")
    _write_rich_openapi(tmp_path, cid)

    ch = sample_change_ir(cid, has_frontend_ui=True, has_api=True)
    ch["pages"] = [
        {
            "id": f"PAGE-{i:03d}",
            "platform": "web",
            "route": f"/orders-{i}",
            "controls": [
                {
                    "id": f"FLT-{i:03d}-{j}",
                    "kind": "select",
                    "label": f"Filter {j}",
                    "binds_query_param": "status",
                    "options_enum": ["DRAFT", "PAID"],
                    "dom_marker": f"m-{i}-{j}",
                }
                for j in range(1, 11)
            ],
        }
        for i in range(1, 5)
    ]
    ch["ui_actions"] = [
        {
            "id": f"ACT-{i:03d}",
            "page_id": f"PAGE-{i:03d}",
            "element_id": f"btn-{i}",
            "element_type": "button",
            "action_type": "query",
            "handler": f"load{i}",
            "operation_id": "listOrders",
        }
        for i in range(1, 5)
    ]
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)

    b_default = ctx_engine.build_stage_context(tmp_path, "08", change_id=cid)
    txt_default = ctx_engine.format_stage_context_text(b_default)

    b_op = ctx_engine.build_stage_context(tmp_path, "08", change_id=cid, op_id="listOrders")
    txt_op = ctx_engine.format_stage_context_text(b_op)

    assert "pages" not in b_op
    assert "scoped_ui_actions" not in b_op
    assert b_op["referenced_by_pages"] == ["PAGE-001", "PAGE-002", "PAGE-003", "PAGE-004"]
    assert "REFERENCED_BY_PAGES=PAGE-001, PAGE-002, PAGE-003, PAGE-004" in txt_op
    assert len(txt_op) < len(txt_default)


def test_journey_slicing_narrows_query_params_tcs_and_journey_progress(tmp_path: Path) -> None:
    init_project(tmp_path, project_name="JrnNarrow", track="full")
    cid = "jrn-1"
    state_store.create_change_state(tmp_path, cid, track="full")
    _write_rich_openapi(tmp_path, cid)

    ch = sample_change_ir(cid, has_frontend_ui=True, has_api=True)
    ch["acceptance_criteria"] = [{"id": "AC-001", "description": "Orders management"}]
    ch["ui_actions"] = [
        {
            "id": "ACT-LIST",
            "page_id": "PAGE-001",
            "element_id": "btn-list",
            "element_type": "button",
            "action_type": "query",
            "handler": "loadList",
            "operation_id": "listOrders",
            "ac_ids": ["AC-001"],
        },
        {
            "id": "ACT-EXP",
            "page_id": "PAGE-001",
            "element_id": "btn-export",
            "element_type": "button",
            "action_type": "mutation",
            "handler": "doExport",
            "operation_id": "exportOrders",
            "ac_ids": ["AC-001"],
        },
    ]
    ch["test_cases"] = [
        {"id": "TC-001", "ac_ids": ["AC-001"], "level": "component", "polarity": "positive", "summary": "List journey"},
        {"id": "TC-002", "ac_ids": ["AC-001"], "level": "component", "polarity": "positive", "summary": "Export journey"},
    ]
    ch["user_journeys"] = [
        {
            "id": "JRN-001",
            "title": "List",
            "entry_page": "PAGE-001",
            "steps": [{"page_id": "PAGE-001", "trigger_action_id": "ACT-LIST", "expected_api_calls": ["listOrders"]}],
            "expected_terminal_state": "list_shown",
            "ac_ids": ["AC-001"],
            "verified_by_tc_ids": ["TC-001"],
        },
        {
            "id": "JRN-002",
            "title": "Export",
            "entry_page": "PAGE-001",
            "steps": [{"page_id": "PAGE-001", "trigger_action_id": "ACT-EXP", "expected_api_calls": ["exportOrders"]}],
            "expected_terminal_state": "exported",
            "ac_ids": ["AC-001"],
            "verified_by_tc_ids": ["TC-002"],
        },
    ]
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)

    b_jrn = ctx_engine.build_stage_context(tmp_path, "08", change_id=cid, journey_id="JRN-001")
    # Only listOrders query params included (exportOrders' `format` excluded)
    qps = b_jrn["pages"][0]["api_query_params"]
    assert set(qps) == {"status", "keyword"}
    # Only TC-001 included (TC-002 shares AC-001 but belongs to JRN-002)
    assert [tc["id"] for tc in b_jrn["scoped_test_cases"]] == ["TC-001"]
    # journey_progress compacted to current journey
    jp_items = b_jrn["upstream_digest"]["journey_progress"]["items"]
    assert [x["id"] for x in jp_items] == ["JRN-001"]


def test_openapi_metadata_preservation_and_dangling_operation_warning(tmp_path: Path) -> None:
    init_project(tmp_path, project_name="OaMeta", track="full")
    cid = "oa-meta"
    state_store.create_change_state(tmp_path, cid, track="full")
    oa_path = _write_rich_openapi(tmp_path, cid)

    sliced = slice_openapi_operation(oa_path, "listOrders")
    assert sliced is not None
    status_p = next(p for p in sliced["parameters"] if p["name"] == "status")
    assert status_p["description"] == "Filter orders by lifecycle status"
    assert status_p["items_constraints"] == {"minLength": 4, "pattern": "^[A-Z]+$"}
    kw_p = next(p for p in sliced["parameters"] if p["name"] == "keyword")
    assert kw_p["example"] == "wheat"
    assert kw_p["maxLength"] == 64
    id_prop = sliced["response_2xx_schemas"]["200"]["properties"]["id"]
    assert id_prop["readOnly"] is True
    assert id_prop["description"] == "Immutable order UUID"
    assert id_prop["example"] == "ord-001"

    # Dangling operationId referenced by journey triggers context_warnings
    ch = sample_change_ir(cid, has_frontend_ui=True, has_api=True)
    ch["user_journeys"] = [
        {
            "id": "JRN-001",
            "title": "Ghost call",
            "entry_page": "PAGE-001",
            "steps": [{"page_id": "PAGE-001", "expected_api_calls": ["ghostMissingOp"]}],
            "expected_terminal_state": "done",
        }
    ]
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)
    b08 = ctx_engine.build_stage_context(tmp_path, "08", change_id=cid, journey_id="JRN-001")
    assert any("ghostMissingOp" in w for w in (b08.get("context_warnings") or []))


def test_stage07_08_09_10_digests_and_stage08_preflight(tmp_path: Path) -> None:
    init_project(tmp_path, project_name="Digests", track="full")
    cid = "dig-1"
    state_store.create_change_state(tmp_path, cid, track="full")
    bm = sample_baseline_manifest()
    bm["external_interfaces_review"] = {"status": "DEFERRED_TO_STAGE_07", "reason": "Waiting vendor"}
    write_json(tmp_path / "docs/architecture/baseline-manifest.json", bm)

    proto_file = tmp_path / f"changes/{cid}/design/prototype/PAGE-001.html"
    write_text(proto_file, "<html><body>Orders</body></html>\n")

    ch = sample_change_ir(cid, has_frontend_ui=True, has_api=True)
    ch["design_source"] = {"mode": "generated", "generator": "html", "reference": f"changes/{cid}/design/prototype/PAGE-001.html"}
    ch["pages"][0]["prototype_ref"] = f"changes/{cid}/design/prototype/PAGE-001.html"
    ch["external_interfaces"] = [
        {
            "id": "EXT-PAY",
            "provider": "Stripe",
            "contract_url": "https://docs.stripe.com/api",
            "sandbox": "https://sandbox.stripe.com",
            "verification_strategy": "sandbox-live",
        }
    ]
    ch["external_interfaces_review"] = {
        "status": "CONFIRMED",
        "materials": [{"name": "Stripe API", "reference": "docs/stripe.md", "auth_or_env": "STRIPE_TEST_KEY"}],
        "questions_asked": [{"question": "Sandbox?", "answer": "Yes", "source": "user"}],
    }
    ch["user_journeys"] = [
        {"id": "JRN-001", "title": "Create Order", "entry_page": "PAGE-001", "expected_terminal_state": "created"}
    ]
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)

    # Stage 07 gets baseline_stacks, baseline_external_review, and prototype file pointer
    b07 = ctx_engine.build_stage_context(tmp_path, "07", change_id=cid)
    assert b07["upstream_digest"]["baseline_stacks"] == ["backend: Python 3.11 + FastAPI"]
    assert b07["upstream_digest"]["baseline_external_review"]["status"] == "DEFERRED_TO_STAGE_07"
    assert any(i["path"] == f"changes/{cid}/design/prototype/PAGE-001.html" for i in b07["inputs"])

    # Stage 08 preflight flags missing quality-gates.json & missing openapi
    b08_before = ctx_engine.build_stage_context(tmp_path, "08", change_id=cid)
    chk_map = {c["id"]: c["status"] for c in b08_before["preflight_checklist"]}
    assert chk_map["slice_declared"] == "DONE"
    assert chk_map["quality_gates_or_waiver"] == "PENDING"
    assert chk_map["openapi_present"] == "PENDING"
    assert chk_map["prototype_refs_present"] == "DONE"

    # Adding quality-gates.json & openapi turns preflight DONE and populates quality_commands + external_materials
    write_json(
        tmp_path / "docs/architecture/quality-gates.json",
        {"stacks": [{"id": "web", "test_cmd": "pytest -q", "component_test_cmd": "vitest run"}]},
    )
    _write_rich_openapi(tmp_path, cid)
    b08_after = ctx_engine.build_stage_context(tmp_path, "08", change_id=cid)
    assert all(c["status"] == "DONE" for c in b08_after["preflight_checklist"])
    assert b08_after["upstream_digest"]["quality_commands"] == {"web": {"test_cmd": "pytest -q", "component_test_cmd": "vitest run"}}
    assert b08_after["upstream_digest"]["external_interfaces"][0]["sandbox"] == "https://sandbox.stripe.com"
    assert b08_after["upstream_digest"]["external_materials"] == [
        {"name": "Stripe API", "reference": "docs/stripe.md", "auth_or_env": "STRIPE_TEST_KEY"}
    ]

    # Stage 09 keeps FULL 64-char diff_sha256 and external interface details
    full_sha = "a" * 64
    write_json(
        tmp_path / f"changes/{cid}/evidence/builder-verification.json",
        {"builder_identity": "b1", "verdict": "PASS", "diff_sha256": full_sha, "smoke_status": "PASS"},
    )
    b09 = ctx_engine.build_stage_context(tmp_path, "09", change_id=cid)
    assert b09["upstream_digest"]["stage08_builder"]["diff_sha256"] == full_sha
    assert b09["upstream_digest"]["external_interfaces"][0]["contract_url"] == "https://docs.stripe.com/api"
    assert "INDEPENDENT_SESSION=true" in ctx_engine.format_stage_context_text(b09)

    # Stage 10 exposes self-contained walkthrough (rich journeys, visual issues, exceptions_summary)
    write_json(
        tmp_path / f"changes/{cid}/evidence/independent-verification.json",
        {"verdict": "PASS", "reviewer_identity": "r1", "verification_env": {"mode": "staging", "target": "https://stg"}},
    )
    write_json(
        tmp_path / f"changes/{cid}/evidence/visual-check.json",
        {
            "overall_verdict": "PASS",
            "checked_pages": [{"page_id": "PAGE-001", "verdict": "PASS", "discrepancies": [{"desc": "minor spacing"}]}],
        },
    )
    write_json(
        tmp_path / f"changes/{cid}/evidence/exceptions.json",
        {"exceptions": [{"id": "E1", "kind": "footprint_delta", "status": "APPROVED", "path": "x.py", "reason": "ok"}]},
    )
    b10 = ctx_engine.build_stage_context(tmp_path, "10", change_id=cid)
    ud10 = b10["upstream_digest"]
    assert ud10["user_journeys"] == [
        {"id": "JRN-001", "title": "Create Order", "entry_page": "PAGE-001", "expected_terminal_state": "created"}
    ]
    assert ud10["visual_check"]["issues"] == [{"page_id": "PAGE-001", "verdict": "PASS", "discrepancies": 1}]
    assert ud10["exceptions_summary"] == {"total": 1, "approved": 1, "rejected": 0}


def test_diagnostics_dedup_round_robin_and_finish_stage_failure_output(tmp_path: Path, capsys) -> None:
    repeated_hint = "Fix every discrepancy in prototype_consistency_review with full schema."
    rep1 = GateReport(
        gate_id="gate-alpha",
        status=GateStatus.FAIL,
        summary="4 error(s)",
        diagnostics=(
            Diagnostic("CODE_A", Severity.ERROR, "err A1", fix_hint=repeated_hint),
            Diagnostic("CODE_A", Severity.ERROR, "err A2", fix_hint=repeated_hint),
            Diagnostic("CODE_A", Severity.ERROR, "err A3", fix_hint=repeated_hint),
            Diagnostic("CODE_B", Severity.ERROR, "err B1", fix_hint=repeated_hint),
        ),
    )
    rep2 = GateReport(
        gate_id="gate-beta",
        status=GateStatus.FAIL,
        summary="2 error(s)",
        diagnostics=(
            Diagnostic("CODE_C", Severity.ERROR, "err C1", fix_hint="Beta hint"),
            Diagnostic("CODE_C", Severity.ERROR, "err C2", fix_hint="Beta hint"),
        ),
    )
    summary = summarize_gate_reports([rep1, rep2], stage_id="06-ui-review", track="full")

    # Per-gate fix_hint deduplicated: only first diagnostic in gate-alpha carries repeated_hint
    alpha_diags = summary["checks"][0]["diagnostics"]  # type: ignore[index]
    hints_in_alpha = [d.get("fix_hint") for d in alpha_diags if d.get("fix_hint")]
    assert hints_in_alpha == [repeated_hint]

    # Round-robin priority_fixes covers gate-beta instead of being starved by 3 gate-alpha errors
    pfs = summary["priority_fixes"]  # type: ignore[assignment]
    assert [(p["gate_id"], p["code"], p["count"]) for p in pfs] == [
        ("gate-alpha", "CODE_A", 3),
        ("gate-beta", "CODE_C", 2),
        ("gate-alpha", "CODE_B", 1),
    ]

    # CLI finish-stage failure prints folded diagnostics directly (zero need to re-run check stage)
    init_project(tmp_path, project_name="FinFail", track="micro")
    capsys.readouterr()
    rc_fail = cli_main(["workflow", "--root", str(tmp_path), "finish-stage", "--step", "01", "--summary", "try"])
    assert rc_fail == 1
    out_fail = capsys.readouterr().out
    assert "STAGE_CHECK step=01-bootstrap" in out_fail
    assert "PRIORITY_FIXES:" in out_fail

    # MCP digoo_finish_stage failure returns structured folded diagnostics with isError=True
    srv = DigooMCPServer(tmp_path)
    mcp_fail = srv.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 9,
            "method": "tools/call",
            "params": {"name": "digoo_finish_stage", "arguments": {"stage": "01", "summary": "try"}},
        }
    )
    assert mcp_fail["result"]["isError"] is True
    mcp_body = json.loads(mcp_fail["result"]["content"][0]["text"])
    assert mcp_body["status"] == "FAIL"
    assert mcp_body["priority_fixes"]

    # CLI finish-stage success emits compact summary aligned with MCP
    write_text(tmp_path / "docs/project/toolchain-report.md", "# Toolchain\nPython 3.12.0\n")
    capsys.readouterr()
    rc_ok = cli_main(
        [
            "workflow",
            "--root",
            str(tmp_path),
            "finish-stage",
            "--step",
            "01",
            "--summary",
            "done",
            "--reviewer-focus",
            "Check Python",
        ]
    )
    assert rc_ok == 0
    ok_payload = json.loads(capsys.readouterr().out)
    assert "gates" not in ok_payload
    assert ok_payload["gates_passed"] == ok_payload["gates_total"]


def test_claude_subagents_close_evidence_and_finish_stage_chain(tmp_path: Path) -> None:
    build_target("claude-code", tmp_path / "cc", lang="zh")
    builder_md = (tmp_path / "cc/agents/digoo-builder.md").read_text(encoding="utf-8")
    verifier_md = (tmp_path / "cc/agents/digoo-independent-verifier.md").read_text(encoding="utf-8")

    assert "prepare-builder-evidence" in builder_md
    assert "finish-stage" in builder_md and "--reviewer-focus" in builder_md
    assert "Write, Edit" in verifier_md
    assert "prepare-verifier-evidence" in verifier_md
    assert "finish-stage" in verifier_md and "--reviewer-focus" in verifier_md
