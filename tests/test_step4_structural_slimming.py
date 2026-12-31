"""Regression tests for Step 3 structural contract slimming:
- `digoo guard` hook simulates in-memory Write/Edit/MultiEdit patches on `.digoo/ir/governance.json`
  so frozen HARD constraint edits are blocked pre-write while notes/lessons remain editable
- `constraint_bindings` accepts `PLANNED` at Stage 07 and renders `[CLAIM]` at Stage 09
- `independent-verification.md` auto-renders from `independent-verification.json` during Stage 09
  `finish-stage` if omitted, and preserves custom human-authored reports untouched
- `workflow.spec.json` structural hygiene: standard Stage 03 `AGENTS.md` input, Stage 04 per-track
  AC budgets, Stage 05 requirements-only Change IR description, Stage 07 `ui-audit.md` as `view`
"""
from __future__ import annotations

import json
from pathlib import Path

from conftest import sample_baseline_manifest, sample_change_ir, write_json, write_text
from digoo.cli.init_cmd import init_project
from digoo.cli.main import _cmd_guard
from digoo.engine import context as ctx_engine
from digoo.engine import dag, guard, handoff
from digoo.spec import load_workflow_spec
from digoo.storage import ir_store, state_store


class _GuardArgs:
    def __init__(self, root: Path, adapter: str = "claude-code") -> None:
        self.root = str(root)
        self.adapter = adapter


def test_guard_hook_simulates_edit_and_multiedit_on_governance_json(tmp_path: Path, capsys) -> None:
    init_project(tmp_path, project_name="HookGov", track="standard")
    write_text(tmp_path / "docs/project/toolchain-report.md", "# Toolchain\nPython 3.12.0\n")
    dag.finish_stage(tmp_path, "01", summary="ok", reviewer_focus="Check toolchain")
    dag.approve(tmp_path, "01", approver="alice", transition=True)

    gov = {
        "constraints": [
            {"id": "CON-001", "level": "HARD", "frozen": True, "rule": "Never return raw ORM models."}
        ],
        "open_questions": [],
        "lessons": [],
    }
    write_json(ir_store.governance_ir_path(tmp_path), gov)
    write_text(tmp_path / "docs/architecture/architecture.md", "# Arch\nClean.\n")
    write_json(tmp_path / "docs/architecture/baseline-manifest.json", sample_baseline_manifest())
    dag.finish_stage(tmp_path, "03", summary="ok", reviewer_focus="Check baseline")
    dag.approve(tmp_path, "03", approver="alice", transition=True)

    gov_path = str(ir_store.governance_ir_path(tmp_path))

    # 1. Legal Edit adding a lesson via Claude Code Edit payload -> ALLOWED (no deny output)
    ok_edit = json.dumps(
        {
            "tool_name": "Edit",
            "cwd": str(tmp_path),
            "tool_input": {
                "file_path": gov_path,
                "old_string": '"lessons": []',
                "new_string": '"lessons": [{"id": "L1", "stage": "08", "summary": "Keep 400"}]',
            },
        }
    )
    capsys.readouterr()
    assert _cmd_guard(_GuardArgs(tmp_path), stdin_text=ok_edit) == 0
    assert capsys.readouterr().out.strip() == ""

    # 2. Tampering frozen HARD constraint via Edit -> DENIED pre-write!
    bad_edit = json.dumps(
        {
            "tool_name": "Edit",
            "cwd": str(tmp_path),
            "tool_input": {
                "file_path": gov_path,
                "old_string": "Never return raw ORM models.",
                "new_string": "Relaxed rule.",
            },
        }
    )
    capsys.readouterr()
    assert _cmd_guard(_GuardArgs(tmp_path), stdin_text=bad_edit) == 0
    deny_out = json.loads(capsys.readouterr().out)
    assert deny_out["hookSpecificOutput"]["permissionDecision"] == "deny"

    # 3. Tampering via MultiEdit -> DENIED pre-write!
    bad_multi = json.dumps(
        {
            "tool_name": "MultiEdit",
            "cwd": str(tmp_path),
            "tool_input": {
                "file_path": gov_path,
                "edits": [{"old_string": '"frozen": true', "new_string": '"frozen": false'}],
            },
        }
    )
    capsys.readouterr()
    assert _cmd_guard(_GuardArgs(tmp_path), stdin_text=bad_multi) == 0
    deny_multi = json.loads(capsys.readouterr().out)
    assert deny_multi["hookSpecificOutput"]["permissionDecision"] == "deny"

    # 4. Non-governance files return None (zero unnecessary disk read)
    assert guard.extract_hook_content({"tool_name": "Write", "tool_input": {"file_path": "src/a.py", "content": "x"}}, "src/a.py", tmp_path) is None


def test_constraint_bindings_planned_status_and_stage09_claim_framing(tmp_path: Path) -> None:
    init_project(tmp_path, project_name="PlanBind", track="full")
    cid = "plan-1"
    state_store.create_change_state(tmp_path, cid, track="full")
    write_json(
        ir_store.governance_ir_path(tmp_path),
        {"constraints": [{"id": "CON-001", "level": "HARD", "frozen": True, "scope": "all", "rule": "Typed DTO only."}]},
    )
    ch = sample_change_ir(cid, has_frontend_ui=False, has_api=False)
    ch["constraint_bindings"] = [
        {"constraint_id": "CON-001", "status": "PLANNED", "evidence": "Mapped to OrderDTO in design.md"}
    ]
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)

    diags = ir_store.validate_change_ir(tmp_path, cid, phase="design", has_frontend_ui=False)
    assert not any(d.code.startswith("IR_CONSTRAINT_") for d in diags)

    txt08 = ctx_engine.format_stage_context_text(ctx_engine.build_stage_context(tmp_path, "08", change_id=cid))
    assert "[BIND][CON-001] PLANNED:" in txt08
    txt09 = ctx_engine.format_stage_context_text(ctx_engine.build_stage_context(tmp_path, "09", change_id=cid))
    assert "[CLAIM][CON-001] PLANNED:" in txt09


def test_auto_render_independent_verification_markdown_respects_custom_reports(tmp_path: Path) -> None:
    cid = "auto-iv"
    init_project(tmp_path, project_name="AutoIv", track="micro")
    state_store.create_change_state(tmp_path, cid, track="micro")
    ev_path = tmp_path / f"changes/{cid}/evidence/independent-verification.json"
    rep_path = tmp_path / f"changes/{cid}/evidence/independent-verification.md"

    write_json(
        ev_path,
        {
            "verdict": "PASS",
            "builder_identity": "builder-a",
            "reviewer_identity": "reviewer-b",
            "diff_sha256": "deadbeef" * 8,
            "test_runs": [{"name": "pytest", "status": "PASS"}],
            "verification_env": {"mode": "local-live", "target": "http://127.0.0.1:8000", "used_stubs": False},
        },
    )

    # Auto-generates when missing
    out = handoff.render_independent_verification_markdown(tmp_path, cid)
    assert out == rep_path
    md_text = rep_path.read_text(encoding="utf-8")
    assert handoff.AUTO_IV_MD_MARKER in md_text
    assert "`PASS`" in md_text
    assert "http://127.0.0.1:8000" in md_text

    # Updates previously auto-generated file when JSON changes
    ev_doc = json.loads(ev_path.read_text(encoding="utf-8"))
    ev_doc["notes"] = "Verified live 400 rejection."
    write_json(ev_path, ev_doc)
    handoff.render_independent_verification_markdown(tmp_path, cid)
    assert "Verified live 400 rejection." in rep_path.read_text(encoding="utf-8")

    # Never overwrites a custom human/reviewer-authored report
    custom_text = "# Custom Reviewer Report\nHuman notes preserved.\n"
    write_text(rep_path, custom_text)
    assert handoff.render_independent_verification_markdown(tmp_path, cid) is None
    assert rep_path.read_text(encoding="utf-8") == custom_text


def test_workflow_spec_step3_hygiene() -> None:
    spec = load_workflow_spec()

    s03 = spec.stages_by_id["03-architecture"]
    agents_in = next(i for i in s03.inputs if i.path == "AGENTS.md")
    assert agents_in.tracks == ("standard",)

    s04 = spec.stages_by_id["04-roadmap"]
    assert any("full<=30" in g and "standard<=20" in g and "micro<=8" in g for g in s04.guidance)

    s05 = spec.stages_by_id["05-feature-spec"]
    s05_ir = next(a for a in s05.artifacts if a.path == ".digoo/ir/changes/<change-id>.json")
    assert "Stage 07" in s05_ir.description

    s07 = spec.stages_by_id["07-detailed-design"]
    ui_audit_in = next(i for i in s07.inputs if i.path == "changes/<change-id>/design/ui-audit.md")
    assert ui_audit_in.priority == "view"

    s09 = spec.stages_by_id["09-independent-verify"]
    iv_md = next(a for a in s09.artifacts if a.path == "changes/<change-id>/evidence/independent-verification.md")
    assert "auto-rendered" in iv_md.description.lower()
