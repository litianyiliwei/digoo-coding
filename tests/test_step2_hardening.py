"""Regression tests for Step 1/2 hardening fixes:
- Non-destructive `_DIR_TARGETS` `.mcp.json` merge/removal and missing-skills/stale-registry detection
- Minor-floor `default_version_spec` preventing CLI downgrade skew while permitting forward upgrades
- `auto-low-risk` preserving `next_session_boundary` in CLI & MCP `finish_stage`
- Cross-Change `open_questions` isolation in project stages (02/03)
- Stage 06 `design_source` and prototype file pointers in context
- Stage 09 `visual-advisory` effective advisory parity & `exceptions.pending_review` excluding `REJECTED`
- Exact token matching for `TC-1` vs `TC-10` in `matches_tc_id` / `_compute_journey_progress`
- `constraint_bindings` retaining `rule` + unbound frozen HARD constraints
- Glob & `slice.integration` support in `scope_matches_change`
- `--reviewer-focus` parity across `next_step` and all 8 skills, and Stage 06 grouped-checklist wording
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from conftest import sample_baseline_manifest, sample_change_ir, write_json, write_text
from digoo import __version__
from digoo.cli.doctor import run_doctor
from digoo.cli.init_cmd import init_project
from digoo.engine import context as ctx_engine
from digoo.engine import dag
from digoo.gates.verify import matches_tc_id, receipt_path
from digoo.mcp.server import DigooMCPServer
from digoo.plugins import install_plugins, status_plugins, uninstall_plugins
from digoo.spec import load_workflow_spec
from digoo.storage import ir_store, paths, state_store


def test_dir_target_mcp_merge_preserves_other_servers_and_uninstalls_cleanly(tmp_path: Path) -> None:
    fake_home = tmp_path / "home"
    codex_mcp = fake_home / ".codex" / ".mcp.json"
    write_json(
        codex_mcp,
        {
            "mcpServers": {"user-custom": {"command": "node", "args": ["srv.js"]}},
            "extraTopLevel": True,
        },
    )

    install_plugins(["codex", "qoder"], lang="zh", home_dir=fake_home)

    # Pre-existing codex server + extra keys survive alongside digoo
    merged = json.loads(codex_mcp.read_text(encoding="utf-8"))
    assert "user-custom" in merged["mcpServers"]
    assert "digoo" in merged["mcpServers"]
    assert merged["extraTopLevel"] is True

    # Fresh qoder target received digoo entry
    qoder_mcp = fake_home / ".qoder" / ".mcp.json"
    assert "digoo" in json.loads(qoder_mcp.read_text(encoding="utf-8"))["mcpServers"]

    uninstall_plugins(["codex", "qoder"], home_dir=fake_home)

    # codex .mcp.json still exists with user-custom intact and digoo removed
    after_codex = json.loads(codex_mcp.read_text(encoding="utf-8"))
    assert "user-custom" in after_codex["mcpServers"]
    assert "digoo" not in after_codex["mcpServers"]
    assert after_codex["extraTopLevel"] is True
    # qoder .mcp.json had only digoo -> removed cleanly
    assert not qoder_mcp.exists()


def test_plugin_status_detects_missing_skills_and_doctor_warns_stale_claude_registry(tmp_path: Path) -> None:
    fake_home = tmp_path / "home"
    install_plugins(["claude-code"], lang="zh", home_dir=fake_home)

    # Delete one required role skill -> status_plugins marks drift
    shutil.rmtree(fake_home / ".claude/plugins/local/digoo-workflow/skills/analyst")
    st = status_plugins(home_dir=fake_home)
    assert st["claude-code"]["up_to_date"] is False
    assert st["claude-code"]["missing_skills"] == ["analyst"]

    # Seed stale Claude Code installed_plugins.json -> doctor flags claude-plugin-registry WARN
    write_json(
        fake_home / ".claude/plugins/installed_plugins.json",
        {
            "version": 2,
            "plugins": {
                "digoo-workflow@digoo-coding": [
                    {"version": "4.9.0", "installPath": "/stale/cache/4.9.0"}
                ]
            },
        },
    )
    doc = run_doctor(tmp_path, home_dir=fake_home)
    reg_chk = next(c for c in doc["checks"] if c["id"] == "claude-plugin-registry")
    assert reg_chk["status"] == "WARN"
    assert "4.9.0" in reg_chk["detail"]


def test_default_version_spec_blocks_minor_downgrade_allows_forward_upgrade() -> None:
    spec_str = paths.default_version_spec("4.10.0")
    assert spec_str == ">=4.10.0,<5.0.0"
    assert paths.satisfies_spec("4.9.0", spec_str) is False
    assert paths.satisfies_spec("4.10.0", spec_str) is True
    assert paths.satisfies_spec("4.10.5", spec_str) is True
    assert paths.satisfies_spec("4.11.0", spec_str) is True
    assert paths.satisfies_spec("5.0.0", spec_str) is False


def test_auto_low_risk_finish_stage_preserves_next_session_boundary_cli_and_mcp(tmp_path: Path) -> None:
    init_project(tmp_path, project_name="AutoBoundary", track="micro", approval_policy="auto-low-risk")
    write_text(tmp_path / "docs/project/toolchain-report.md", "# Toolchain\nPython 3.12.0\n")

    # Stage 01 finishes project lane -> PROJECT_COMPLETE (no next stage boundary)
    r01 = dag.finish_stage(tmp_path, "01", summary="ok", reviewer_focus="Check python")
    assert r01["status"] == "AUTO_APPROVED"
    assert r01["current_step"] == "PROJECT_COMPLETE"

    # Micro Change: advance 07 -> 08 -> finish 08 under auto-low-risk -> MUST surface fresh_required for Stage 09
    cid = "hotfix-1"
    dag.start_change(tmp_path, cid, track="micro")
    ch = sample_change_ir(cid, has_frontend_ui=False, has_api=False)
    ch["slice"] = {"owned": ["src/util.py"], "integration": []}
    ch["test_cases"] = [{"id": "TC-001", "ac_ids": ["AC-001"], "level": "unit", "polarity": "positive", "summary": "ok"}]
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)
    write_text(tmp_path / f"changes/{cid}/design.md", "# Design\nClean.\n")
    dag.finish_stage(tmp_path, "07", change_id=cid, summary="design", reviewer_focus="Check slice")
    dag.approve(tmp_path, "07", change_id=cid, approver="alice", transition=True)

    # Prepare minimal Stage 08 evidence for micro track (no quality-gates.json required on micro)
    dag.prepare_builder_evidence(tmp_path, cid, builder_identity="builder-a")
    srv = DigooMCPServer(tmp_path)
    resp = srv.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 10,
            "method": "tools/call",
            "params": {
                "name": "digoo_finish_stage",
                "arguments": {
                    "stage": "08",
                    "change_id": cid,
                    "summary": "implemented",
                    "reviewer_focus": "Verify util logic",
                },
            },
        }
    )
    payload = json.loads(resp["result"]["content"][0]["text"])
    assert payload["status"] == "AUTO_APPROVED"
    assert payload["current_step"] == "09-independent-verify"
    assert payload["next_session_boundary"] == "fresh_required"


def test_open_questions_do_not_leak_across_changes_into_project_stages(tmp_path: Path) -> None:
    init_project(tmp_path, project_name="OqScope", track="full")
    write_json(
        ir_store.governance_ir_path(tmp_path),
        {
            "open_questions": [
                {"id": "OQ-PROJ", "status": "OPEN", "blocking": True, "question": "Project-wide question"},
                {"id": "OQ-OTHER", "status": "OPEN", "blocking": True, "change_id": "chg-other", "question": "Other change Q"},
                {"id": "OQ-THIS", "status": "OPEN", "blocking": False, "change_id": "chg-this", "question": "This change Q"},
            ]
        },
    )

    b02 = ctx_engine.build_stage_context(tmp_path, "02")
    oq_ids_02 = [q["id"] for q in b02["governance"]["open_questions"]]
    assert oq_ids_02 == ["OQ-PROJ"]

    state_store.create_change_state(tmp_path, "chg-this", track="full")
    write_json(ir_store.change_ir_path(tmp_path, "chg-this"), sample_change_ir("chg-this"))
    b05 = ctx_engine.build_stage_context(tmp_path, "05", change_id="chg-this")
    oq_ids_05 = [q["id"] for q in b05["governance"]["open_questions"]]
    assert set(oq_ids_05) == {"OQ-PROJ", "OQ-THIS"}
    assert "OQ-OTHER" not in oq_ids_05


def test_stage06_context_exposes_design_source_and_prototype_paths(tmp_path: Path) -> None:
    init_project(tmp_path, project_name="S06Proto", track="full")
    cid = "ui-chg"
    state_store.create_change_state(tmp_path, cid, track="full")

    proto_dir = tmp_path / f"changes/{cid}/design/prototype"
    write_text(proto_dir / "index.html", "<html>Index</html>\n")
    write_text(proto_dir / "PAGE-001-list.html", "<html>List</html>\n")

    ch = sample_change_ir(cid, has_frontend_ui=True, has_api=False)
    ch["design_source"] = {
        "mode": "generated",
        "generator": "html",
        "reference": f"changes/{cid}/design/prototype/",
    }
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)

    b06 = ctx_engine.build_stage_context(tmp_path, "06", change_id=cid)
    assert b06["design_source"]["reference"] == f"changes/{cid}/design/prototype/"
    in_paths = {i["path"] for i in b06["inputs"]}
    assert f"changes/{cid}/design/prototype/PAGE-001-list.html" in in_paths
    assert f"changes/{cid}/design/prototype/index.html" in in_paths
    txt06 = ctx_engine.format_stage_context_text(b06)
    assert "DESIGN_SOURCE=generated html ref=" in txt06


def test_stage09_visual_advisory_flag_and_exceptions_pending_exclude_rejected(tmp_path: Path) -> None:
    init_project(tmp_path, project_name="S09Parity", track="standard")
    cid = "std-ui"
    state_store.create_change_state(tmp_path, cid, track="standard")
    ch = sample_change_ir(cid, has_frontend_ui=True, has_api=False)
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)
    write_json(
        tmp_path / f"changes/{cid}/evidence/exceptions.json",
        {
            "exceptions": [
                {"id": "EXC-1", "kind": "footprint_delta", "status": "APPROVED", "paths": ["a.py"], "reason": "ok"},
                {"id": "EXC-2", "kind": "footprint_delta", "status": "REJECTED", "paths": ["b.py"], "reason": "no"},
                {"id": "EXC-3", "kind": "static_waiver", "status": "REQUESTED", "rule": "R1", "reason": "wait"},
            ]
        },
    )

    b09_std = ctx_engine.build_stage_context(tmp_path, "09", change_id=cid)
    vis_gate_std = next(g for g in b09_std["gates"] if g["id"] == "visual-advisory")
    assert vis_gate_std["advisory"] is True
    assert b09_std["upstream_digest"]["exceptions"]["total"] == 3
    assert b09_std["upstream_digest"]["exceptions"]["pending_review"] == 1
    assert b09_std["upstream_digest"]["exceptions"]["rejected"] == 1
    assert [x["id"] for x in b09_std["upstream_digest"]["exceptions"]["pending_items"]] == ["EXC-3"]

    # On full track, visual-advisory is blocking (advisory=False)
    cdoc = state_store.load_change_state(tmp_path, cid)
    cdoc["track"] = "full"
    state_store.save_change_state(tmp_path, cid, cdoc)
    b09_full = ctx_engine.build_stage_context(tmp_path, "09", change_id=cid)
    vis_gate_full = next(g for g in b09_full["gates"] if g["id"] == "visual-advisory")
    assert vis_gate_full["advisory"] is False


def test_tc_id_matching_and_journey_progress_prevent_substring_false_positive(tmp_path: Path) -> None:
    assert matches_tc_id("TC-1", "test TC-10 checkout") is False
    assert matches_tc_id("TC-1", "test_TC-1_checkout") is True
    assert matches_tc_id("TC-1", "[TC-1] submits order") is True
    assert matches_tc_id("TC-10", "test TC-10 checkout") is True

    init_project(tmp_path, project_name="TcExact", track="full")
    cid = "tc-chg"
    state_store.create_change_state(tmp_path, cid, track="full")
    ch = sample_change_ir(cid, has_frontend_ui=True, has_api=False)
    ch["user_journeys"] = [
        {"id": "JRN-1", "title": "First", "entry_page": "PAGE-001", "verified_by_tc_ids": ["TC-1"]},
        {"id": "JRN-10", "title": "Tenth", "entry_page": "PAGE-001", "verified_by_tc_ids": ["TC-10"]},
    ]
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)
    write_json(
        receipt_path(tmp_path, cid, "08-implementation"),
        {
            "commands": [
                {
                    "layer": "component",
                    "status": "PASS",
                    "report": {"tests": ["renders form TC-10 happy path"]},
                }
            ]
        },
    )

    b08 = ctx_engine.build_stage_context(tmp_path, "08", change_id=cid)
    by_id = {x["id"]: x["status"] for x in b08["upstream_digest"]["journey_progress"]["items"]}
    assert by_id == {"JRN-1": "PENDING", "JRN-10": "PASS"}


def test_constraint_bindings_rule_preservation_unbound_hard_and_glob_integration_scope(tmp_path: Path) -> None:
    # Glob & prefix scope matching
    assert ir_store.scope_matches_change("src/orders/**", has_api=False, has_frontend_ui=False, slice_paths=["src/orders/sub/svc.py"]) is True
    assert ir_store.scope_matches_change("src/orders", has_api=False, has_frontend_ui=False, slice_paths=["src/orders/**"]) is True
    assert ir_store.scope_matches_change("src/orders", has_api=False, has_frontend_ui=False, slice_paths=["src/orders_v2/**"]) is False

    init_project(tmp_path, project_name="ConHard", track="full")
    cid = "con-chg"
    state_store.create_change_state(tmp_path, cid, track="full")
    write_json(
        ir_store.governance_ir_path(tmp_path),
        {
            "constraints": [
                {"id": "CON-NA", "level": "HARD", "frozen": True, "scope": "all", "rule": "Rule NA"},
                {"id": "CON-INT", "level": "HARD", "frozen": True, "scope": "src/orders/**", "rule": "Integration rule"},
                {"id": "CON-SOFT", "level": "SOFT", "frozen": False, "scope": "all", "rule": "Soft rule body"},
            ]
        },
    )
    ch = sample_change_ir(cid, has_frontend_ui=False, has_api=False)
    ch["slice"] = {"owned": ["src/app/main.py"], "integration": ["src/orders/adapter.py"]}
    ch["constraint_bindings"] = [
        {"constraint_id": "CON-NA", "status": "N/A", "evidence": "Not relevant"},
        {"constraint_id": "CON-SOFT", "status": "SATISFIED", "evidence": "Followed"},
    ]
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)

    b08 = ctx_engine.build_stage_context(tmp_path, "08", change_id=cid)
    gov = b08["governance"]
    assert gov["constraint_bindings"] == [
        {"constraint_id": "CON-SOFT", "status": "SATISFIED", "evidence": "Followed", "rule": "Soft rule body"}
    ]
    assert [c["id"] for c in gov["hard_constraints"]] == ["CON-INT"]
    txt08 = ctx_engine.format_stage_context_text(b08)
    assert "constraint_bindings=1" in txt08
    assert "hard_constraints=1" in txt08


def test_reviewer_focus_parity_and_stage06_grouped_checklist_wording(tmp_path: Path) -> None:
    init_project(tmp_path, project_name="Parity", track="full")
    ns = dag.next_step(tmp_path)
    assert "--reviewer-focus" in ns["commands"]["finish"]

    skills_dir = Path("src/digoo/plugins/assets/skills")
    for skill_md in sorted(skills_dir.glob("*/SKILL.md")):
        content = skill_md.read_text(encoding="utf-8")
        assert "--reviewer-focus" in content, f"{skill_md} missing --reviewer-focus"

    spec = load_workflow_spec()
    s06 = spec.stages_by_id["06-ui-review"]
    ext_in = next(i for i in s06.inputs if i.path == "external:prototype-consistency-confirmation")
    assert "one by one" not in ext_in.description.lower()

    diags = ir_store.validate_prototype_consistency_review(None, rel="x.json", required=True)
    assert "one by one" not in diags[0].fix_hint.lower()
    assert "grouped numbered checklist" in diags[0].fix_hint.lower()
