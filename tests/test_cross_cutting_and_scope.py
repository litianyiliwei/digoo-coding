"""Tests for shared scope matching, scope-matched constraint bindings, and cross_cutting conventions."""
from __future__ import annotations

from pathlib import Path

from conftest import sample_baseline_manifest, sample_change_ir, sample_domain_ir, write_json, write_text
from digoo.cli.init_cmd import init_project
from digoo.domain import GateStatus, RunContext, Severity
from digoo.engine import context as ctx_engine
from digoo.engine import handoff
from digoo.gates import run_single_gate
from digoo.storage import ir_store, state_store


def _sample_cross_cutting() -> list[dict]:
    return [
        {
            "id": "XC-001",
            "kind": "error_handling",
            "policy": "Return typed 4xx JSON error envelope with closed error code enum.",
            "applies_to": ["api"],
            "enforcement": "contract_schema",
            "anchor": "OpenAPI 4xx response schema",
        },
        {
            "id": "XC-002",
            "kind": "authn",
            "policy": "All mutations require Bearer JWT authentication.",
            "applies_to": ["api"],
            "enforcement": "contract_schema",
            "anchor": "OpenAPI security / 401 response",
        },
        {
            "id": "XC-003",
            "kind": "ux_error",
            "policy": "Display inline toast and preserve form input on API failures.",
            "applies_to": ["ui"],
            "enforcement": "review_only",
        },
        {
            "id": "XC-004",
            "kind": "transaction",
            "policy": "Order writes run in a single DB transaction.",
            "applies_to": ["src/orders"],
            "enforcement": "constraint_id",
            "anchor": "CON-TX",
        },
    ]


def test_scope_matches_change_no_silent_fallback() -> None:
    assert ir_store.scope_matches_change(None, has_api=False, has_frontend_ui=False) is True
    assert ir_store.scope_matches_change("all", has_api=False, has_frontend_ui=False) is True
    assert ir_store.scope_matches_change("api", has_api=True, has_frontend_ui=False) is True
    assert ir_store.scope_matches_change("api", has_api=False, has_frontend_ui=True, target_platforms=["web", "backend"]) is False
    assert ir_store.scope_matches_change("ui", has_api=True, has_frontend_ui=False) is False
    assert ir_store.scope_matches_change("ui", has_api=False, has_frontend_ui=True) is True
    assert ir_store.scope_matches_change("mini-program", has_api=False, has_frontend_ui=True, target_platforms=["mini-program"]) is True
    assert ir_store.scope_matches_change("mini-program", has_api=False, has_frontend_ui=True, target_platforms=["web"]) is False
    # Unrecognized custom scope MUST NOT silently fall back to True
    assert ir_store.scope_matches_change("payments-worker", has_api=True, has_frontend_ui=True, target_platforms=["web", "backend"]) is False
    # Path prefix matching against slice_paths
    assert ir_store.scope_matches_change(["src/orders"], has_api=False, has_frontend_ui=False, slice_paths=["src/orders/service.py"]) is True
    assert ir_store.scope_matches_change(["src/orders"], has_api=False, has_frontend_ui=False, slice_paths=["src/billing/service.py"]) is False


def test_validate_cross_cutting_and_architecture_baseline_gate(tmp_path: Path) -> None:
    init_project(tmp_path, project_name="XcGate", track="full")
    write_text(tmp_path / "docs/architecture/architecture.md", "# Architecture\n\nClean boundaries.\n")
    gov = {"constraints": [{"id": "CON-TX", "level": "HARD", "frozen": True, "scope": "src/orders", "rule": "Atomic writes."}]}
    write_json(ir_store.governance_ir_path(tmp_path), gov)

    # Valid cross_cutting passes architecture-baseline
    bm = sample_baseline_manifest()
    bm["cross_cutting"] = _sample_cross_cutting()
    write_json(tmp_path / "docs/architecture/baseline-manifest.json", bm)
    res = run_single_gate("architecture-baseline", RunContext(root=tmp_path, stage_id="03-architecture", track="full"))
    assert res.status == GateStatus.PASS

    # Invalid entries report structured diagnostics
    bad_bm = sample_baseline_manifest()
    bad_bm["cross_cutting"] = [
        {
            "id": "XC-1",
            "kind": "magic",
            "policy": "",
            "applies_to": [],
            "enforcement": "static_rule",
        },
        {
            "id": "XC-1",  # duplicate ID
            "kind": "transaction",
            "policy": "Check ref",
            "applies_to": ["api"],
            "enforcement": "constraint_id",
            "anchor": "CON-MISSING",
        },
        {
            "id": "XC-2",
            "kind": "error_handling",
            "policy": "Missing anchor for contract_schema",
            "applies_to": ["api"],
            "enforcement": "contract_schema",
        },
    ]
    write_json(tmp_path / "docs/architecture/baseline-manifest.json", bad_bm)
    bad_res = run_single_gate("architecture-baseline", RunContext(root=tmp_path, stage_id="03-architecture", track="full"))
    assert bad_res.status == GateStatus.FAIL
    codes = {d.code for d in bad_res.diagnostics}
    assert {
        "ARCH_XC_ID",
        "ARCH_XC_KIND",
        "ARCH_XC_POLICY",
        "ARCH_XC_APPLIES_TO",
        "ARCH_XC_ENFORCEMENT",
        "ARCH_XC_CONSTRAINT_REF",
        "ARCH_XC_ANCHOR_MISSING",
    } <= codes

    # Transparency renderer includes cross-cutting table
    sec = "\n".join(handoff._render_tech_stack_transparency_section(bm))
    assert "## Cross-Cutting Conventions" in sec
    assert "`XC-001`" in sec
    assert "`XC-004`" in sec


def test_stage07_constraint_binding_respects_scope_and_emits_xc_contract_hints(tmp_path: Path) -> None:
    write_json(ir_store.domain_ir_path(tmp_path), sample_domain_ir())
    bm = sample_baseline_manifest()
    bm["cross_cutting"] = _sample_cross_cutting()
    write_json(tmp_path / "docs/architecture/baseline-manifest.json", bm)
    write_json(
        ir_store.governance_ir_path(tmp_path),
        {
            "constraints": [
                {"id": "CON-API", "level": "HARD", "frozen": True, "scope": "api", "rule": "Typed API errors."},
                {"id": "CON-UI", "level": "HARD", "frozen": True, "scope": "ui", "rule": "Use design tokens."},
                {"id": "CON-CUSTOM", "level": "HARD", "frozen": True, "scope": "payments-worker", "rule": "Worker only."},
                {"id": "CON-TX", "level": "HARD", "frozen": True, "scope": "src/orders", "rule": "Atomic writes."},
            ]
        },
    )

    cid = "orders-api"
    ch = sample_change_ir(cid, has_frontend_ui=False, has_api=True)
    ch["slice"] = {"owned": ["src/orders/svc.py"], "integration": []}
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)

    # OpenAPI without security or 4xx triggers advisory IR_XC_CONTRACT_ANCHOR_HINT (WARNING, not ERROR)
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
                                "content": {"application/json": {"schema": {"type": "object", "properties": {"id": {"type": "string"}}}}},
                            }
                        },
                    }
                }
            },
        },
    )

    diags = ir_store.validate_change_ir(tmp_path, cid, phase="design", has_frontend_ui=False)
    unbound = {d.message for d in diags if d.code == "IR_CONSTRAINT_UNBOUND"}
    # CON-API and CON-TX MUST be bound; CON-UI and CON-CUSTOM MUST NOT be required
    assert any("CON-API" in m for m in unbound)
    assert any("CON-TX" in m for m in unbound)
    assert not any("CON-UI" in m for m in unbound)
    assert not any("CON-CUSTOM" in m for m in unbound)

    xc_hints = [d for d in diags if d.code == "IR_XC_CONTRACT_ANCHOR_HINT"]
    assert len(xc_hints) == 2
    assert all(d.severity == Severity.WARN for d in xc_hints)

    # Adding security + 400 response clears XC contract hints
    write_json(
        tmp_path / f"changes/{cid}/api/openapi.json",
        {
            "openapi": "3.0.3",
            "info": {"title": "Orders", "version": "1.0.0"},
            "security": [{"bearerAuth": []}],
            "paths": {
                "/orders": {
                    "get": {
                        "operationId": "listOrders",
                        "responses": {
                            "200": {
                                "description": "ok",
                                "content": {"application/json": {"schema": {"type": "object", "properties": {"id": {"type": "string"}}}}},
                            },
                            "400": {"description": "bad request"},
                        },
                    }
                }
            },
        },
    )
    diags_fixed = ir_store.validate_change_ir(tmp_path, cid, phase="design", has_frontend_ui=False)
    assert not any(d.code == "IR_XC_CONTRACT_ANCHOR_HINT" for d in diags_fixed)


def test_context_injection_stage05_index_and_scoped_stage07_08_09(tmp_path: Path) -> None:
    init_project(tmp_path, project_name="XcCtx", track="full")
    cid = "fullstack-orders"
    state_store.create_change_state(tmp_path, cid, track="full")

    bm = sample_baseline_manifest()
    bm["cross_cutting"] = _sample_cross_cutting()
    write_json(tmp_path / "docs/architecture/baseline-manifest.json", bm)
    write_json(
        ir_store.governance_ir_path(tmp_path),
        {
            "constraints": [
                {"id": "CON-API", "level": "HARD", "frozen": True, "scope": "api", "rule": "API rule"},
                {"id": "CON-TX", "level": "HARD", "frozen": True, "scope": "src/orders", "rule": "TX rule"},
            ]
        },
    )

    ch = sample_change_ir(cid, has_frontend_ui=True, has_api=True)
    ch["slice"] = {"owned": ["src/orders/svc.py"], "integration": []}
    ch["pages"] = [
        {"id": "PAGE-001", "platform": "web", "route": "/orders"},
        {"id": "PAGE-002", "platform": "web", "route": "/about"},
    ]
    ch["ui_actions"] = [
        {
            "id": "ACT-001",
            "page_id": "PAGE-001",
            "element_id": "btn-create",
            "element_type": "button",
            "action_type": "mutation",
            "handler": "createOrder",
            "operation_id": "createOrder",
        }
    ]
    ch["constraint_bindings"] = [
        {"constraint_id": "CON-API", "status": "SATISFIED", "evidence": "Mapped"},
        {"constraint_id": "CON-TX", "status": "N/A", "evidence": "Read-only helper"},
    ]
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)
    write_json(
        tmp_path / f"changes/{cid}/api/openapi.json",
        {
            "openapi": "3.0.3",
            "info": {"title": "Orders", "version": "1.0.0"},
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

    # Stage 05 gets compact 1-line index only
    b05 = ctx_engine.build_stage_context(tmp_path, "05", change_id=cid)
    assert "cross_cutting" not in b05
    idx_ids = [x["id"] for x in b05["upstream_digest"]["cross_cutting_index"]]
    assert idx_ids == ["XC-001", "XC-002", "XC-003", "XC-004"]
    assert set(b05["upstream_digest"]["cross_cutting_index"][0]) == {"id", "kind", "policy"}

    # Stage 07 gets all matching policies (api + ui + src/orders)
    b07 = ctx_engine.build_stage_context(tmp_path, "07", change_id=cid)
    assert {x["id"] for x in b07["cross_cutting"]} == {"XC-001", "XC-002", "XC-003", "XC-004"}
    txt07 = ctx_engine.format_stage_context_text(b07)
    assert "CROSS_CUTTING (4):" in txt07
    assert "[XC-001|error_handling|contract_schema]" in txt07

    # Stage 08 drops N/A constraint bindings
    b08 = ctx_engine.build_stage_context(tmp_path, "08", change_id=cid)
    assert [b["constraint_id"] for b in b08["governance"]["constraint_bindings"]] == ["CON-API"]

    # Stage 08 scoped to --op-id narrows out UI-only XC-003
    b08_api = ctx_engine.build_stage_context(tmp_path, "08", change_id=cid, op_id="createOrder")
    assert {x["id"] for x in b08_api["cross_cutting"]} == {"XC-001", "XC-002", "XC-004"}

    # Stage 09 scoped to a UI-only page (no ops) narrows out API-only XC-001/XC-002
    b09_ui = ctx_engine.build_stage_context(tmp_path, "09", change_id=cid, page_id="PAGE-002")
    assert {x["id"] for x in b09_ui["cross_cutting"]} == {"XC-003", "XC-004"}


def test_scaffold_stage03_includes_cross_cutting(tmp_path: Path) -> None:
    res = ir_store.scaffold_project_artifacts(tmp_path, stage="03")
    assert "docs/architecture/baseline-manifest.json" in res["created"]
    bm = ir_store.load_baseline_manifest(tmp_path)
    assert bm is not None
    assert bm["cross_cutting"] == []
