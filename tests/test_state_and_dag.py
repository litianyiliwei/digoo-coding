"""Tests for Schema 4.0 split-state, DAG transitions, SHA-256 tamper checks, and adaptive tracks."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

from conftest import sample_baseline_manifest, sample_change_ir, sample_domain_ir, sample_roadmap_ir, write_json, write_text
from digoo.analyzers.footprint import compute_diff_snapshot
from digoo.cli.init_cmd import init_project
from digoo.domain import TransitionError
from digoo.engine import dag
from digoo.storage import ir_store, state_store


def _complete_full_project_stages(root: Path) -> None:
    init_project(root, project_name="AgriDemo", track="full")
    # Stage 01
    write_text(root / "docs/project/toolchain-report.md", "# Toolchain\n- Python: 3.11\n")
    dag.finish_stage(root, "01", summary="Bootstrap complete")
    dag.approve(root, "01", approver="alice", transition=True)

    # Stage 02
    write_json(ir_store.domain_ir_path(root), sample_domain_ir())
    ir_store.render_markdown_views(root)
    dag.finish_stage(root, "02", summary="Requirements IR complete")
    dag.approve(root, "02", approver="alice", transition=True)

    # Stage 03 — architecture baseline freeze (no UI mode concept)
    write_text(root / "docs/architecture/architecture.md", "# Architecture\nClean modular monolith.\n")
    write_json(root / "docs/architecture/baseline-manifest.json", sample_baseline_manifest())
    write_json(
        root / "docs/architecture/quality-gates.json",
        {
            "stacks": [
                {
                    "id": "web",
                    "kind": "frontend",
                    "path": ".",
                    "component_test_cmd": f'"{sys.executable}" -c "print(\'component ok\')"',
                }
            ]
        },
    )
    dag.finish_stage(root, "03", summary="Architecture baseline complete")
    dag.approve(root, "03", approver="alice", transition=True)
    dag.freeze_baseline(root)

    # Stage 04
    write_json(ir_store.roadmap_ir_path(root), sample_roadmap_ir())
    ir_store.render_markdown_views(root)
    dag.finish_stage(root, "04", summary="Roadmap IR complete")
    dag.approve(root, "04", approver="alice", transition=True)


def test_full_track_end_to_end_with_auto_ui_routing_and_split_state(tmp_path: Path) -> None:
    _complete_full_project_stages(tmp_path)
    proj_snapshot_before = state_store.project_state_path(tmp_path).read_text(encoding="utf-8")

    # Dependent change cannot start before dependency is ACCEPTED
    with pytest.raises(TransitionError, match="Unmet roadmap dependencies"):
        dag.start_change(tmp_path, "order-analytics")

    dag.start_change(tmp_path, "order-crud")
    # Native split-state: starting a Change never touches project.json!
    assert state_store.project_state_path(tmp_path).read_text(encoding="utf-8") == proj_snapshot_before

    # Stage 05: Change involves frontend pages (has_frontend_ui=True) -> executes Stage 06
    write_json(ir_store.change_ir_path(tmp_path, "order-crud"), sample_change_ir("order-crud", has_frontend_ui=True))
    ir_store.render_markdown_views(tmp_path, change_id="order-crud")
    dag.finish_stage(tmp_path, "05", change_id="order-crud", summary="Feature spec ready")
    res05 = dag.approve(tmp_path, "05", change_id="order-crud", approver="alice", transition=True)
    assert res05["auto_skipped"] == []
    assert res05["current_step"] == "06-ui-review"

    # Stage 06: frontend UI Change requires prototype source + ui-audit.md
    dag.set_design_source(tmp_path, "order-crud", mode="user-provided", reference="mcp://orders")
    write_text(
        tmp_path / "changes/order-crud/design/ui-audit.md",
        "# UI Audit\n- PAGE-001\n\n## Requirements-UI Consistency Check\nAll 6 dimensions verified.\n",
    )
    dag.finish_stage(tmp_path, "06", change_id="order-crud", summary="UI consistency approved")
    res06 = dag.approve(tmp_path, "06", change_id="order-crud", approver="alice", transition=True)
    assert res06["current_step"] == "07-detailed-design"

    # Stage 07
    ir_store.render_markdown_views(tmp_path, change_id="order-crud")
    dag.finish_stage(tmp_path, "07", change_id="order-crud", summary="Detailed design ready")
    dag.approve(tmp_path, "07", change_id="order-crud", approver="alice", transition=True)

    # Stage 08 (write real wired frontend + component test + builder evidence)
    write_text(
        tmp_path / "src/orders/OrderPage.vue",
        "<template><button @click='submitOrder'>Save</button></template>\n"
        "<script setup>\nconst loadOrders = () => ({ cropName, memo });\n"
        "const submitOrder = () => api.create({ cropName, memo });\n</script>\n",
    )
    write_text(
        tmp_path / "src/orders/__tests__/OrderPage.spec.ts",
        "it('TC-001 submits order', async () => {\n"
        "  const w = mount(OrderPage);\n"
        "  await w.find('button').trigger('click');\n"
        "});\n",
    )
    snap08 = compute_diff_snapshot(tmp_path, change_id="order-crud")
    write_json(
        tmp_path / "changes/order-crud/evidence/builder-verification.json",
        {
            "builder_identity": "builder-bot",
            "verdict": "PASS",
            "diff_sha256": snap08["diff_sha256"],
            "tc_results": [
                {
                    "tc_id": "TC-001",
                    "declared_level": "component",
                    "executed_level": "component",
                    "test_file": "src/orders/__tests__/OrderPage.spec.ts",
                    "test_title": "TC-001 submits order",
                    "status": "PASS",
                }
            ],
        },
    )
    dag.finish_stage(tmp_path, "08", change_id="order-crud", summary="Implementation done")
    dag.approve(tmp_path, "08", change_id="order-crud", approver="alice", transition=True)

    # Stage 09 — self-review (reviewer == builder) must FAIL closed
    write_json(
        tmp_path / "changes/order-crud/evidence/independent-verification.json",
        {"builder_identity": "builder-bot", "reviewer_identity": "builder-bot", "verdict": "PASS"},
    )
    write_text(tmp_path / "changes/order-crud/evidence/independent-verification.md", "# Verification\nPASS\n")
    with pytest.raises(TransitionError, match="independent-verification"):
        dag.finish_stage(tmp_path, "09", change_id="order-crud", summary="Self review attempt")

    # Independent reviewer != builder passes (with required test_runs + journey_checks + visual-check.json on full track)
    write_json(
        tmp_path / "changes/order-crud/evidence/independent-verification.json",
        {
            "builder_identity": "builder-bot",
            "reviewer_identity": "verifier-agent",
            "verdict": "PASS",
            "diff_sha256": snap08["diff_sha256"],
            "test_runs": [{"name": "vitest-component", "status": "PASS"}],
            "verification_env": {
                "mode": "local-live",
                "used_stubs": False,
                "target": "http://127.0.0.1:8000",
                "verified_services": ["orders-api", "orders-web"],
            },
            "journey_checks": [
                {
                    "journey_id": "JRN-001",
                    "reachability_trace": "PAGE-001 button always visible -> submitOrder -> createOrder -> ORDER_SAVED",
                    "verified_by_test_file": "src/orders/__tests__/OrderPage.spec.ts",
                    "verdict": "PASS",
                }
            ],
            "tc_results": [
                {
                    "tc_id": "TC-001",
                    "declared_level": "component",
                    "executed_level": "component",
                    "test_file": "src/orders/__tests__/OrderPage.spec.ts",
                    "test_title": "TC-001 submits order",
                    "status": "PASS",
                }
            ],
        },
    )
    write_json(
        tmp_path / "changes/order-crud/evidence/visual-check.json",
        {
            "prototype_ref": "mcp://orders",
            "overall_verdict": "PASS",
            "checked_pages": [{"page_id": "PAGE-001", "verdict": "PASS", "mismatches": []}],
        },
    )
    dag.finish_stage(tmp_path, "09", change_id="order-crud", summary="Independent verify PASS")
    dag.approve(tmp_path, "09", change_id="order-crud", approver="alice", transition=True)

    # Stage 10 (frontend UI change requires ## UI Acceptance section)
    write_text(
        tmp_path / "changes/order-crud/evidence/acceptance.md",
        "# Acceptance\nVerified Stage 09 PASS.\n\n## UI Acceptance\nAll interactive flows verified.\n",
    )
    dag.finish_stage(tmp_path, "10", change_id="order-crud", summary="Accepted by owner")
    res10 = dag.approve(tmp_path, "10", change_id="order-crud", approver="alice", transition=True)
    assert res10["current_step"] == "CHANGE_COMPLETE"
    assert state_store.load_change_state(tmp_path, "order-crud")["status"] == "ACCEPTED"

    # Now dependent backend-only Change can start and directly complete/skip Stage 06!
    dag.start_change(tmp_path, "order-analytics")
    assert state_store.project_state_path(tmp_path).read_text(encoding="utf-8") == proj_snapshot_before
    write_json(ir_store.change_ir_path(tmp_path, "order-analytics"), sample_change_ir("order-analytics", has_frontend_ui=False))
    ir_store.render_markdown_views(tmp_path, change_id="order-analytics")
    dag.finish_stage(tmp_path, "05", change_id="order-analytics", summary="Backend analytics spec ready")
    res_be = dag.approve(tmp_path, "05", change_id="order-analytics", approver="alice", transition=True)
    assert res_be["auto_skipped"] == ["06-ui-review"]
    assert res_be["current_step"] == "07-detailed-design"


def test_sha256_tamper_detection_and_reopen(tmp_path: Path) -> None:
    init_project(tmp_path, project_name="TamperTest", track="full")
    write_text(tmp_path / "docs/project/toolchain-report.md", "# Toolchain\n- Python: 3.11\n")
    dag.finish_stage(tmp_path, "01", summary="ok")
    dag.approve(tmp_path, "01", approver="alice", transition=True)

    write_json(ir_store.domain_ir_path(tmp_path), sample_domain_ir())
    ir_store.render_markdown_views(tmp_path)
    dag.finish_stage(tmp_path, "02", summary="Requirements frozen")

    # Tamper with pinned non-volatile IR after finish-stage -> approve MUST fail closed!
    tampered = sample_domain_ir()
    tampered["project_name"] = "EvilTamper"
    write_json(ir_store.domain_ir_path(tmp_path), tampered)
    with pytest.raises(TransitionError, match="Artifact modified after review freeze"):
        dag.approve(tmp_path, "02", approver="alice", transition=True)

    # Reopen -> re-finish -> approve succeeds
    dag.reopen(tmp_path, "02", reason="Updated project name")
    dag.finish_stage(tmp_path, "02", summary="Requirements re-frozen")
    res = dag.approve(tmp_path, "02", approver="alice", transition=True)
    assert res["current_step"] == "03-architecture"


def test_adaptive_micro_track_runs_three_change_stages(tmp_path: Path) -> None:
    init_project(tmp_path, project_name="HotfixRepo", track="micro")
    write_text(tmp_path / "docs/project/toolchain-report.md", "# Toolchain\n- Python: 3.11\n")
    dag.finish_stage(tmp_path, "01", summary="Bootstrap")
    res01 = dag.approve(tmp_path, "01", approver="bob", transition=True)
    assert res01["current_step"] == "PROJECT_COMPLETE"

    cdoc = dag.start_change(tmp_path, "fix-null-check")
    assert cdoc["lane"]["current_step"] == "07-detailed-design"

    write_json(ir_store.change_ir_path(tmp_path, "fix-null-check"), sample_change_ir("fix-null-check", has_frontend_ui=False))
    ir_store.render_markdown_views(tmp_path, change_id="fix-null-check")
    dag.finish_stage(tmp_path, "07", change_id="fix-null-check", summary="Micro slice declared")
    dag.approve(tmp_path, "07", change_id="fix-null-check", approver="bob", transition=True)

    write_json(
        tmp_path / "changes/fix-null-check/evidence/builder-verification.json",
        {"builder_identity": "dev-a", "verdict": "PASS"},
    )
    dag.finish_stage(tmp_path, "08", change_id="fix-null-check", summary="Fix implemented")
    dag.approve(tmp_path, "08", change_id="fix-null-check", approver="bob", transition=True)

    write_json(
        tmp_path / "changes/fix-null-check/evidence/independent-verification.json",
        {"builder_identity": "dev-a", "reviewer_identity": "dev-b", "verdict": "PASS"},
    )
    write_text(tmp_path / "changes/fix-null-check/evidence/independent-verification.md", "# Verify\nPASS\n")
    dag.finish_stage(tmp_path, "09", change_id="fix-null-check", summary="Verified")
    res09 = dag.approve(tmp_path, "09", change_id="fix-null-check", approver="bob", transition=True)
    assert res09["current_step"] == "CHANGE_COMPLETE"
    assert state_store.load_change_state(tmp_path, "fix-null-check")["status"] == "ACCEPTED"
