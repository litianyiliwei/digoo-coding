"""Regression tests for merged `<stage>-review.json` and unified `exceptions.json` ledger."""
from __future__ import annotations

import json
from pathlib import Path

from conftest import sample_change_ir, write_json, write_text

from digoo.analyzers.footprint import check_change_footprint, compute_diff_snapshot
from digoo.analyzers.wiring import BackendWiringAnalyzer
from digoo.cli.init_cmd import init_project
from digoo.domain import GateStatus, RunContext
from digoo.engine import dag, guard, handoff
from digoo.gates import run_single_gate
from digoo.storage import ir_store


def test_single_unified_review_packet_no_duplicate_stage_json(tmp_path: Path) -> None:
    init_project(tmp_path, project_name="SlimPkt", track="micro")
    write_text(tmp_path / "docs/project/toolchain-report.md", "# Toolchain\nPython 3.11\n")
    res = dag.finish_stage(tmp_path, "01", summary="Bootstrap done")

    pkt_path = handoff.review_packet_path(tmp_path, "01-bootstrap")
    legacy_ev_path = handoff.stage_evidence_path(tmp_path, "01-bootstrap")
    assert pkt_path.is_file()
    assert not legacy_ev_path.exists()
    assert res["evidence"] == res["review_packet"]

    pkt = json.loads(pkt_path.read_text(encoding="utf-8"))
    assert pkt["schema_version"] == "2.0"
    assert pkt["status"] == "PASS"
    assert pkt["summary"] == "Bootstrap done"

    dag.approve(tmp_path, "01", approver="alice", transition=True)
    # Handoff manifest pins review_packet + sha256 instead of duplicating artifacts[]
    hm = json.loads(handoff.handoff_manifest_path(tmp_path, "01-bootstrap", "PROJECT_COMPLETE").read_text(encoding="utf-8")) if handoff.handoff_manifest_path(tmp_path, "01-bootstrap", "PROJECT_COMPLETE").is_file() else None
    assert hm is None  # no next project stage on micro


def test_unified_exceptions_ledger_lifecycle_and_stage09_checks(tmp_path: Path) -> None:
    init_project(tmp_path, project_name="UnifiedExc", track="micro")
    write_text(tmp_path / "docs/project/toolchain-report.md", "# Toolchain\nPython 3.11\n")
    dag.finish_stage(tmp_path, "01", summary="ok")
    dag.approve(tmp_path, "01", approver="alice", transition=True)

    cid = "exc-chg"
    dag.start_change(tmp_path, cid)
    ch = sample_change_ir(cid, has_frontend_ui=False, has_api=True)
    ch["track"] = "micro"
    ch["slice"] = {"owned": ["backend/ItemController.java"], "integration": []}
    ch["field_mappings"] = [{"api_field": "itemName", "dto_field": "itemName", "db_column": "DERIVED"}]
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
                                        "schema": {"type": "object", "properties": {"itemName": {"type": "string"}}}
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
    dag.finish_stage(tmp_path, "07", change_id=cid, summary="ok")
    dag.approve(tmp_path, "07", change_id=cid, approver="alice", transition=True)

    # exceptions.json is editable in Stage 08
    ex_rel = f"changes/{cid}/evidence/exceptions.json"
    assert guard.evaluate_write(tmp_path, ex_rel).allowed is True

    write_text(
        tmp_path / "backend/ItemController.java",
        'public class ItemController { void f() { view.put("itemName", "seed"); } }\n',
    )
    write_text(tmp_path / "src/shared/http.ts", "export const serialize = () => '';\n")
    write_json(
        tmp_path / ex_rel,
        {
            "schema_version": "1.0",
            "exceptions": [
                {
                    "id": "EXC-001",
                    "kind": "footprint_delta",
                    "status": "REQUESTED",
                    "path": "src/shared/http.ts",
                    "reason": "shared paramsSerializer",
                    "requested_by": "b1",
                },
                {
                    "id": "EXC-002",
                    "kind": "static_waiver",
                    "status": "REQUESTED",
                    "rule": "BACKEND_HARDCODED_RESPONSE",
                    "path": "backend/ItemController.java",
                    "reason": "seed constant",
                    "requested_by": "b1",
                },
            ],
        },
    )

    # Unapproved REQUESTED static waiver MUST NOT silently suppress findings; footprint delta can be requested in Stage 08
    assert BackendWiringAnalyzer().analyze(RunContext(root=tmp_path, change_id=cid)) != []
    assert check_change_footprint(tmp_path, cid, changed_files=["backend/ItemController.java", "src/shared/http.ts"]) == []

    # Advance to Stage 09 via approved static waiver, then test Stage 09 blocking REQUESTED / wildcard / self-signed
    snap = compute_diff_snapshot(tmp_path, change_id=cid)
    write_json(
        tmp_path / f"changes/{cid}/evidence/builder-verification.json",
        {"builder_identity": "b1", "verdict": "PASS", "diff_sha256": snap["diff_sha256"]},
    )
    write_json(
        tmp_path / ex_rel,
        {
            "schema_version": "1.0",
            "exceptions": [
                {
                    "id": "EXC-001",
                    "kind": "footprint_delta",
                    "status": "REQUESTED",
                    "path": "src/shared/http.ts",
                    "reason": "shared paramsSerializer",
                    "requested_by": "b1",
                },
                {
                    "id": "EXC-002",
                    "kind": "static_waiver",
                    "status": "APPROVED",
                    "rule": "BACKEND_HARDCODED_RESPONSE",
                    "path": "backend/ItemController.java",
                    "reason": "seed constant",
                    "requested_by": "b1",
                    "approved_by": "r2",
                },
            ],
        },
    )
    assert BackendWiringAnalyzer().analyze(RunContext(root=tmp_path, change_id=cid)) == []
    dag.finish_stage(tmp_path, "08", change_id=cid, summary="ok")
    dag.approve(tmp_path, "08", change_id=cid, approver="alice", transition=True)

    # Stage 09 blocks REQUESTED, wildcard '*', and self-signed entries
    write_json(
        tmp_path / f"changes/{cid}/evidence/independent-verification.json",
        {
            "builder_identity": "b1",
            "reviewer_identity": "r2",
            "verdict": "PASS",
            "diff_sha256": snap["diff_sha256"],
            "test_runs": [{"name": "backend-unit", "status": "PASS"}],
        },
    )
    write_text(tmp_path / f"changes/{cid}/evidence/independent-verification.md", "# Verify\nPASS\n")
    r_req = run_single_gate(
        "independent-verification",
        RunContext(root=tmp_path, change_id=cid, stage_id="09-independent-verify", track="micro"),
    )
    assert "EXCEPTION_UNAPPROVED" in {d.code for d in r_req.diagnostics}

    write_json(
        tmp_path / ex_rel,
        {
            "schema_version": "1.0",
            "exceptions": [
                {
                    "id": "EXC-001",
                    "kind": "footprint_delta",
                    "status": "APPROVED",
                    "path": "src/shared/http.ts",
                    "reason": "shared paramsSerializer",
                    "requested_by": "b1",
                    "approved_by": "b1",  # self-signed!
                },
                {
                    "id": "EXC-002",
                    "kind": "static_waiver",
                    "status": "APPROVED",
                    "rule": "*",  # wildcard!
                    "path": "backend/ItemController.java",
                    "reason": "seed constant",
                    "requested_by": "b1",
                    "approved_by": "r2",
                },
            ],
        },
    )
    r_bad = run_single_gate(
        "independent-verification",
        RunContext(root=tmp_path, change_id=cid, stage_id="09-independent-verify", track="micro"),
    )
    bad_codes = {d.code for d in r_bad.diagnostics}
    assert "EXCEPTION_SELF_SIGNED" in bad_codes
    assert "EXCEPTION_WILDCARD_FORBIDDEN" in bad_codes

    # Proper distinct reviewer approval -> passes Stage 09 and freezes exceptions.json
    write_json(
        tmp_path / ex_rel,
        {
            "schema_version": "1.0",
            "exceptions": [
                {
                    "id": "EXC-001",
                    "kind": "footprint_delta",
                    "status": "APPROVED",
                    "path": "src/shared/http.ts",
                    "reason": "shared paramsSerializer",
                    "requested_by": "b1",
                    "approved_by": "r2",
                },
                {
                    "id": "EXC-002",
                    "kind": "static_waiver",
                    "status": "APPROVED",
                    "rule": "BACKEND_HARDCODED_RESPONSE",
                    "path": "backend/ItemController.java",
                    "reason": "seed constant",
                    "requested_by": "b1",
                    "approved_by": "r2",
                },
            ],
        },
    )
    r_ok = run_single_gate(
        "independent-verification",
        RunContext(root=tmp_path, change_id=cid, stage_id="09-independent-verify", track="micro"),
    )
    assert r_ok.status == GateStatus.PASS
    dag.finish_stage(tmp_path, "09", change_id=cid, summary="ok")
    dag.approve(tmp_path, "09", change_id=cid, approver="alice", transition=True)
    assert guard.evaluate_write(tmp_path, ex_rel).allowed is False
