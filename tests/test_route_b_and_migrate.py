"""Tests for Route B optimizations: glossary, acceptance_policy, traceability view, external inputs, and v3->v4 migrator."""
from __future__ import annotations

from pathlib import Path

from conftest import sample_change_ir, sample_domain_ir, write_json
from digoo.cli import main as cli_main
from digoo.cli.init_cmd import init_project
from digoo.cli.migrate import migrate_from_v3
from digoo.engine import context as ctx_engine
from digoo.storage import ir_store, state_store


def test_domain_glossary_acceptance_policy_and_derived_traceability(tmp_path: Path) -> None:
    dom = sample_domain_ir()
    dom["glossary"] = [{"term": "Yield", "definition": "Harvested crop weight per unit area."}]
    dom["acceptance_policy"] = {"criteria": "All ACs pass and owner signs off.", "signoff_roles": ["ROLE-001"]}
    write_json(ir_store.domain_ir_path(tmp_path), dom)
    assert ir_store.validate_domain_ir(tmp_path) == []

    # Duplicate glossary term fails closed
    bad = sample_domain_ir()
    bad["glossary"] = [
        {"term": "Yield", "definition": "Def 1"},
        {"term": "yield", "definition": "Def 2"},
    ]
    bad["acceptance_policy"] = {"criteria": ""}
    write_json(ir_store.domain_ir_path(tmp_path), bad)
    codes = {d.code for d in ir_store.validate_domain_ir(tmp_path)}
    assert {"IR_GLOSSARY_DUP", "IR_ACCEPTANCE_POLICY"} <= codes

    # Restore valid domain + render traceability matrix (explicit per-AC links)
    write_json(ir_store.domain_ir_path(tmp_path), dom)
    ch = sample_change_ir("order-crud")
    ch["acceptance_criteria"][0]["data_object_refs"] = ["DO-001"]
    ch["acceptance_criteria"][0]["ui_action_ids"] = ["ACT-002"]
    write_json(ir_store.change_ir_path(tmp_path, "order-crud"), ch)
    written = ir_store.render_markdown_views(tmp_path)
    assert "changes/order-crud/traceability.md" in written

    req_md = (tmp_path / "docs/product/requirements.md").read_text(encoding="utf-8")
    assert "## Glossary" in req_md and "## Acceptance Policy" in req_md

    tr_md = (tmp_path / "changes/order-crud/traceability.md").read_text(encoding="utf-8")
    assert "AC-001" in tr_md and "DO-001" in tr_md and "TC-001" in tr_md and "createOrder" in tr_md


def test_external_inputs_surface_cleanly_in_stage_context(tmp_path: Path) -> None:
    init_project(tmp_path, project_name="ExtCtx", track="full")
    b02 = ctx_engine.build_stage_context(tmp_path, "02")
    ext_items = [i for i in b02["inputs"] if i["source"] == "external"]
    assert {i["path"] for i in ext_items} == {"external:business-materials", "external:reference-sources"}
    assert all(i["exists"] is None for i in ext_items)
    rendered = ctx_engine.format_stage_context_text(b02)
    assert "[external|req] external:business-materials" in rendered


def test_migrate_from_v3_single_and_split_is_non_destructive(tmp_path: Path) -> None:
    # Case 1: legacy single-file v2/v3 workflow-state.json + code-layout.json
    repo1 = tmp_path / "legacy-single"
    write_json(
        repo1 / "workflow-state.json",
        {
            "state_schema_version": "2.0",
            "project_name": "AgriV3",
            "ui_mode": "mixed",
            "ui_platform_modes": {"app": "design-first", "web": "requirements-direct"},
            "baseline": {"status": "FROZEN", "frozen_at": "2026-12-01T00:00:00+00:00"},
            "project": {
                "current_step": "PROJECT_COMPLETE",
                "completed_steps": [
                    "01-project-bootstrap",
                    "02-requirements-analysis",
                    "03-project-architecture-baseline",
                    "04-proposal-planning",
                ],
                "skipped_steps": [],
                "pending_approvals": [],
                "blocked_items": [],
            },
            "changes": {
                "order-flow": {
                    "status": "ACTIVE",
                    "current_step": "08-implementation-orchestrator",
                    "completed_steps": [
                        "05-feature-requirements",
                        "07-detailed-design",
                    ],
                    "skipped_steps": ["06-figma-design-review"],
                    "pending_approvals": [],
                    "blocked_items": [],
                }
            },
        },
    )
    write_json(
        repo1 / "docs/architecture/code-layout.json",
        {"strategy": "footprint", "roots": {"frontend": ["web/src"], "backend": ["server/src"]}},
    )

    dry = migrate_from_v3(repo1, dry_run=True)
    assert dry["status"] == "DRY_RUN" and dry["seeded_governance_ir"] is True
    assert not state_store.has_state(repo1)

    res = migrate_from_v3(repo1, dry_run=False)
    assert res["status"] == "MIGRATED"
    assert res["changes"] == ["order-flow"]
    assert (repo1 / res["backup"]).is_file()
    # Legacy v3 file preserved untouched!
    assert (repo1 / "workflow-state.json").is_file()

    proj = state_store.load_project_state(repo1)
    assert "ui_mode" not in res
    assert "ui_mode" not in proj
    assert proj["baseline"]["status"] == "FROZEN"
    assert proj["lane"]["completed_steps"][1] == "02-requirements"
    chg = state_store.load_change_state(repo1, "order-flow")
    assert chg["lane"]["current_step"] == "08-implementation"
    assert chg["lane"]["skipped_steps"] == ["06-ui-review"]
    assert ir_store.load_code_layout_roots(repo1) == {"frontend": ["web/src"], "backend": ["server/src"]}

    # Case 2: v3 Schema 3.0 split-state via CLI
    repo2 = tmp_path / "legacy-split"
    write_json(
        repo2 / "workflow/state/project.json",
        {
            "state_schema_version": "3.0",
            "project_name": "AgriSplit",
            "ui_mode": "no-ui",
            "project": {"current_step": "03-project-architecture-baseline", "completed_steps": ["01-project-bootstrap", "02-requirements-analysis"]},
        },
    )
    assert cli_main(["migrate-from-v3", "--root", str(repo2)]) == 0
    p2 = state_store.load_project_state(repo2)
    assert "ui_mode" not in p2
    assert p2["lane"]["current_step"] == "03-architecture"
