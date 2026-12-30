"""Regression tests for Batch 2 (P1 hardening & environment consistency)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

from conftest import sample_baseline_manifest, sample_change_ir, write_json, write_text

from digoo import __version__
from digoo.analyzers.footprint import check_change_footprint
from digoo.analyzers.wiring import _load_static_waivers
from digoo.cli.init_cmd import init_project
from digoo.domain import Diagnostic, GateReport, GateStatus, RunContext, Severity
from digoo.engine import dag, guard
from digoo.mcp.server import DigooMCPServer
from digoo.plugins.builder import _mcp_config_payload
from digoo.spec import load_workflow_spec
from digoo.storage import exceptions_store, ir_store


def test_only_approved_waivers_suppress_and_change_ir_waivers_validated_in_09(tmp_path: Path) -> None:
    cid = "waiver-p1"
    ch = sample_change_ir(cid, has_frontend_ui=False)
    ch["static_waivers"] = [
        {"rule": "UI_EMPTY_HANDLER", "path": "web/src/a.vue", "reason": "legacy", "approver": "alice"}
    ]
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)

    # Without explicit status='APPROVED', legacy change-ir waiver stays REQUESTED and does NOT suppress
    assert _load_static_waivers(ch, root=tmp_path, change_id=cid) == []
    diags09 = exceptions_store.validate_stage09_exceptions(tmp_path, cid, builder_identity="builder-1")
    assert any(d.code == "EXCEPTION_UNAPPROVED" for d in diags09)

    # Unapproved REQUESTED entry in exceptions.json also MUST NOT suppress wiring findings
    write_json(
        exceptions_store.exceptions_path(tmp_path, cid),
        {
            "exceptions": [
                {
                    "id": "EXC-001",
                    "kind": "static_waiver",
                    "status": "REQUESTED",
                    "rule": "UI_EMPTY_HANDLER",
                    "path": "web/src/b.vue",
                    "reason": "needs review",
                    "approved_by": "",
                },
                {
                    "id": "EXC-002",
                    "kind": "static_waiver",
                    "status": "APPROVED",
                    "rule": "UI_FAKE_TOAST",
                    "path": "web/src/c.vue",
                    "reason": "intentional demo",
                    "approved_by": "reviewer-2",
                },
            ]
        },
    )
    active = _load_static_waivers(ch, root=tmp_path, change_id=cid)
    assert len(active) == 1 and active[0]["rule"] == "UI_FAKE_TOAST"


def test_non_advisory_warn_fails_and_advisory_warn_passes() -> None:
    d = (Diagnostic("WARN_TEST", Severity.WARN, "warn"),)
    r_strict = GateReport(gate_id="toolchain", status=GateStatus.WARN, advisory=False, diagnostics=d)
    r_adv = GateReport(gate_id="slice-overlap", status=GateStatus.WARN, advisory=True, diagnostics=d)
    assert r_strict.passed is False
    assert r_adv.passed is True


def test_mcp_config_uses_current_python_and_initialize_reports_spec_sha(tmp_path: Path) -> None:
    cfg = _mcp_config_payload()["mcpServers"]["digoo"]
    assert cfg["command"] == sys.executable
    assert cfg["args"] == ["-m", "digoo", "mcp"]

    srv = DigooMCPServer(tmp_path)
    resp = srv.handle_request({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert resp is not None
    info = resp["result"]["serverInfo"]
    assert info["version"] == __version__
    assert info["spec_sha256"] == load_workflow_spec().raw_sha256


def test_non_git_footprint_enforces_slice(tmp_path: Path) -> None:
    cid = "nongit-fp"
    ch = sample_change_ir(cid, has_frontend_ui=False)
    ch["slice"] = {"owned": ["src/allowed/**"], "integration": []}
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)
    write_text(tmp_path / "src/allowed/ok.py", "x = 1\n")
    write_text(tmp_path / "src/forbidden/bad.py", "y = 2\n")

    diags = check_change_footprint(tmp_path, cid)
    assert any(d.code == "FOOTPRINT_OUT_OF_SLICE" and "src/forbidden/bad.py" in d.path for d in diags)


def test_stage09_guard_blocks_business_source_writes_but_allows_tests(tmp_path: Path) -> None:
    init_project(tmp_path, project_name="S09Guard", track="micro")
    write_text(tmp_path / "docs/project/toolchain-report.md", "# Toolchain\nPython 3.11\n")
    dag.finish_stage(tmp_path, "01", summary="ok")
    dag.approve(tmp_path, "01", approver="alice", transition=True)
    cid = "fix-ro"
    dag.start_change(tmp_path, cid)
    ch = sample_change_ir(cid, has_frontend_ui=False)
    ch["track"] = "micro"
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)
    ir_store.render_markdown_views(tmp_path, change_id=cid)
    dag.finish_stage(tmp_path, "07", change_id=cid, summary="ok")
    dag.approve(tmp_path, "07", change_id=cid, approver="alice", transition=True)
    write_json(
        tmp_path / f"changes/{cid}/evidence/builder-verification.json",
        {"builder_identity": "b1", "verdict": "PASS"},
    )
    dag.finish_stage(tmp_path, "08", change_id=cid, summary="ok")
    dag.approve(tmp_path, "08", change_id=cid, approver="alice", transition=True)

    # Business source blocked during Stage 09
    dec_src = guard.evaluate_write(tmp_path, "src/app/service.py")
    assert not dec_src.allowed
    assert dec_src.rule == "stage09-source-readonly"

    # Test files remain writable during Stage 09
    assert guard.evaluate_write(tmp_path, "tests/test_service.py").allowed
    assert guard.evaluate_write(tmp_path, "web/src/__tests__/OrderPage.spec.ts").allowed


def test_mcp_check_stage_runs_entry_check_unless_preview(tmp_path: Path) -> None:
    init_project(tmp_path, project_name="McpEntry", track="standard")
    srv = DigooMCPServer(tmp_path)
    # Current step is 01-bootstrap; checking 03 without preview must BLOCK
    resp_blocked = srv.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {"name": "digoo_check_stage", "arguments": {"stage": "03"}},
        }
    )
    assert resp_blocked is not None
    payload = json.loads(resp_blocked["result"]["content"][0]["text"])
    assert payload["status"] == "BLOCKED"
    assert payload["entry_errors"]

    # With preview=True, entry check is bypassed for inspection
    resp_prev = srv.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "digoo_check_stage", "arguments": {"stage": "03", "preview": True}},
        }
    )
    assert resp_prev is not None
    payload_prev = json.loads(resp_prev["result"]["content"][0]["text"])
    assert payload_prev["status"] in ("PASS", "FAIL")
