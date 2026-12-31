"""Regression tests for Step 2:
- Frozen HARD constraints pinning in governance.json (tamper blocked in guard, check_entry, ci-check,
  while open_questions/lessons remain editable)
- approval_policy declared in workflow.spec.json and exposed via init/set-policy
- Stage 10 session_boundary streamlined to continue
- Plugin _DIR_TARGETS install rules + .mcp.json, spec_sha256 drift detection, Claude Code subagents
- Deterministic review packet content_sha256 independent of timestamps/duration_ms
"""
from __future__ import annotations

import json
from pathlib import Path

from conftest import sample_baseline_manifest, sample_change_ir, write_json, write_text
from digoo.cli.doctor import run_doctor
from digoo.cli.init_cmd import init_project
from digoo.cli.main import main as cli_main
from digoo.domain import GateReport, GateStatus
from digoo.engine import dag, guard, handoff
from digoo.plugins import install_plugins, status_plugins, uninstall_plugins
from digoo.spec import load_workflow_spec
from digoo.storage import ir_store, state_store


def test_frozen_hard_constraints_pinned_while_notes_stay_editable(tmp_path: Path, capsys) -> None:
    init_project(tmp_path, project_name="GovPin", track="standard")
    write_text(tmp_path / "docs/project/toolchain-report.md", "# Toolchain\nPython 3.11\n")
    dag.finish_stage(tmp_path, "01", summary="ok")
    dag.approve(tmp_path, "01", approver="alice", transition=True)

    gov = {
        "constraints": [
            {"id": "CON-001", "level": "HARD", "frozen": True, "rule": "Never expose ORM models."}
        ],
        "open_questions": [],
        "lessons": [],
    }
    write_json(ir_store.governance_ir_path(tmp_path), gov)
    write_text(tmp_path / "docs/architecture/architecture.md", "# Arch\nClean.\n")
    write_json(tmp_path / "docs/architecture/baseline-manifest.json", sample_baseline_manifest())
    dag.finish_stage(tmp_path, "03", summary="ok")
    dag.approve(tmp_path, "03", approver="alice", transition=True)

    proj = state_store.load_project_state(tmp_path)
    assert proj["baseline"]["frozen_constraints_sha256"]

    # Editing open_questions/lessons while keeping HARD constraint intact IS allowed
    gov_notes = dict(gov)
    gov_notes["lessons"] = [{"id": "LES-1", "stage": "08", "summary": "Check 400"}]
    assert guard.evaluate_write(
        tmp_path, ir_store.IR_GOVERNANCE_REL, content=json.dumps(gov_notes)
    ).allowed

    # Deleting/modifying a frozen HARD constraint via guard IS blocked
    gov_tampered = {"constraints": [], "open_questions": [], "lessons": []}
    dec = guard.evaluate_write(
        tmp_path, ir_store.IR_GOVERNANCE_REL, content=json.dumps(gov_tampered)
    )
    assert not dec.allowed and dec.rule == "frozen-constraint-tamper"

    # Even if modified out-of-band on disk, Stage 05 entry and ci-check fail closed
    dag.start_change(tmp_path, "chg-1")
    write_json(ir_store.governance_ir_path(tmp_path), gov_tampered)
    errs05 = dag.check_entry(tmp_path, "05-feature-spec", change_id="chg-1")
    assert any("Frozen HARD constraints" in e for e in errs05)

    capsys.readouterr()
    assert cli_main(["ci-check", "--root", str(tmp_path)]) == 1
    assert "Frozen HARD constraints" in capsys.readouterr().out


def test_approval_policy_spec_cli_and_streamlined_stage10_boundary(tmp_path: Path) -> None:
    spec = load_workflow_spec()
    assert all(t.approval_policy == "standard" for t in spec.tracks.values())
    assert spec.stages_by_code["10"].session_boundary == "continue"
    assert not hasattr(spec.stages_by_code["07"].gates[0], "params")

    proj_dir = tmp_path / "app"
    assert cli_main(["init", "--project", str(proj_dir), "--track", "micro", "--approval-policy", "auto-low-risk"]) == 0
    assert state_store.load_project_state(proj_dir)["approval_policy"] == "auto-low-risk"

    assert cli_main(["workflow", "--root", str(proj_dir), "set-policy", "--policy", "standard"]) == 0
    assert state_store.load_project_state(proj_dir)["approval_policy"] == "standard"


def test_plugin_dir_targets_install_rules_mcp_subagents_and_spec_drift(tmp_path: Path) -> None:
    fake_home = tmp_path / "home"
    install_plugins(["claude-code", "codex", "qoder"], lang="zh", home_dir=fake_home)

    # _DIR_TARGETS receive both rules AND .mcp.json now (including codex)
    for d in (".codex", ".qoder"):
        assert (fake_home / d / "rules" / "digoo-workflow.md").is_file()
        assert (fake_home / d / ".mcp.json").is_file()

    # Claude Code includes optional builder & independent-verifier subagent templates
    cc_agents = fake_home / ".claude" / "plugins" / "local" / "digoo-workflow" / "agents"
    assert (cc_agents / "digoo-builder.md").is_file()
    assert (cc_agents / "digoo-independent-verifier.md").is_file()

    st = status_plugins(home_dir=fake_home)
    assert st["codex"]["up_to_date"] is True
    assert st["claude-code"]["spec_sha256"] == load_workflow_spec().raw_sha256

    # Mutate spec_sha256 in managed manifest -> doctor warns with exact re-install target
    managed_path = fake_home / ".codex" / ".digoo-managed.json"
    mdoc = json.loads(managed_path.read_text(encoding="utf-8"))
    mdoc["spec_sha256"] = "0" * 64
    managed_path.write_text(json.dumps(mdoc), encoding="utf-8")

    doc = run_doctor(tmp_path, home_dir=fake_home)
    plugin_chk = next(c for c in doc["checks"] if c["id"] == "plugins")
    assert plugin_chk["status"] == "WARN"
    assert "codex" in plugin_chk["detail"]

    uninstall_plugins(["claude-code", "codex", "qoder"], home_dir=fake_home)
    assert not (fake_home / ".codex" / ".mcp.json").exists()


def test_review_packet_content_sha256_ignores_duration_and_timestamps(tmp_path: Path) -> None:
    arts = [{"path": "AGENTS.md", "sha256": "abc", "volatile": True, "mutable_by_design": False}]
    r1 = [GateReport(gate_id="project-layout", status=GateStatus.PASS, duration_ms=12.3)]
    r2 = [GateReport(gate_id="project-layout", status=GateStatus.PASS, duration_ms=987.6)]

    p1 = handoff.write_review_packet(tmp_path, "01-bootstrap", "done", arts, r1, reviewer_focus="Check env")
    sha1 = json.loads(p1.read_text(encoding="utf-8"))["content_sha256"]
    p2 = handoff.write_review_packet(tmp_path, "01-bootstrap", "done", arts, r2, reviewer_focus="Check env")
    sha2 = json.loads(p2.read_text(encoding="utf-8"))["content_sha256"]
    assert sha1 == sha2
