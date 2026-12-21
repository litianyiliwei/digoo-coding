from __future__ import annotations

import json
from pathlib import Path

import pytest

from digoo_workflow import cli


def _init_project(proj: Path) -> None:
    assert cli.main(["init", "--project", str(proj), "--lang", "en"]) == 0


def _write_v1_state(
    proj: Path,
    *,
    current: str,
    completed: list[str],
    change_id: str = "demo-change",
    pending: list | None = None,
) -> None:
    state = {
        "project_name": "test",
        "active_change_id": change_id,
        "completed_steps": completed,
        "current_step": current,
        "pending_approvals": pending or [],
        "blocked_items": [],
        "last_completed_outputs": [],
    }
    (proj / "workflow-state.json").write_text(json.dumps(state), encoding="utf-8")


def _write_v2_state(
    proj: Path,
    *,
    project_current: str,
    project_completed: list[str],
    changes: dict,
    project_pending: list | None = None,
) -> None:
    state = {
        "state_schema_version": "2.0",
        "project_name": "test",
        "project": {
            "current_step": project_current,
            "completed_steps": project_completed,
            "skipped_steps": [],
            "pending_approvals": project_pending or [],
            "blocked_items": [],
        },
        "changes": changes,
        "completed_changes": [],
        "abandoned_changes": [],
        "implementation_lease": None,
    }
    (proj / "workflow-state.json").write_text(json.dumps(state), encoding="utf-8")


def _lane(current: str, completed: list[str], pending: list | None = None) -> dict:
    return {
        "status": "ACTIVE",
        "current_step": current,
        "completed_steps": completed,
        "skipped_steps": [],
        "pending_approvals": pending or [],
        "blocked_items": [],
        "dependencies": {"required": [], "verified_at": "", "waivers": []},
    }


def _run_guard_payload(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    payload_text: str,
    argv: list[str] | None = None,
) -> tuple[int, str]:
    import io

    monkeypatch.setattr("sys.stdin", io.StringIO(payload_text))
    rc = cli.main(["guard", *(argv or [])])
    captured = capsys.readouterr()
    return rc, captured.out


def test_guard_allows_non_digoo_repo_and_malformed_stdin(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    non_digoo = tmp_path / "plain-repo"
    non_digoo.mkdir()
    monkeypatch.delenv("DIGOO_PROJECT_ROOT", raising=False)
    monkeypatch.chdir(non_digoo)

    for bad_stdin in ("not-json", "", "   ", '["not", "a", "dict"]'):
        rc, out = _run_guard_payload(monkeypatch, capsys, bad_stdin)
        assert rc == 0
        assert out == ""

    valid_write = json.dumps(
        {
            "tool_name": "Write",
            "tool_input": {"file_path": str(non_digoo / "docs" / "product" / "requirements-analysis.md")},
            "cwd": str(non_digoo),
        }
    )
    rc, out = _run_guard_payload(monkeypatch, capsys, valid_write)
    assert rc == 0
    assert out == ""


def test_guard_denies_direct_workflow_state_write_for_claude_code(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _init_project(tmp_path)
    capsys.readouterr()
    monkeypatch.delenv("DIGOO_PROJECT_ROOT", raising=False)

    payload = json.dumps(
        {
            "tool_name": "Write",
            "tool_input": {"file_path": str(tmp_path / "workflow-state.json")},
            "cwd": str(tmp_path),
        }
    )
    rc, out = _run_guard_payload(monkeypatch, capsys, payload, ["--adapter", "claude-code"])
    assert rc == 0
    data = json.loads(out)
    hook_out = data["hookSpecificOutput"]
    assert hook_out["hookEventName"] == "PreToolUse"
    assert hook_out["permissionDecision"] == "deny"
    assert "digoo workflow" in hook_out["permissionDecisionReason"]


def test_guard_denies_future_stage_artifact_and_allows_current_stage(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _init_project(tmp_path)
    capsys.readouterr()
    monkeypatch.delenv("DIGOO_PROJECT_ROOT", raising=False)

    # At stage 01-project-bootstrap, writing stage 02 output is denied with digoo guidance
    future_payload = json.dumps(
        {
            "tool_name": "Write",
            "tool_input": {"file_path": "docs/product/requirements-analysis.md"},
            "cwd": str(tmp_path),
        }
    )
    rc, out = _run_guard_payload(monkeypatch, capsys, future_payload)
    assert rc == 0
    data = json.loads(out)
    assert data["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert "digoo" in data["hookSpecificOutput"]["permissionDecisionReason"]

    # Writing stage 01 output is allowed
    current_payload = json.dumps(
        {
            "tool_name": "Write",
            "tool_input": {"file_path": "docs/project/toolchain-report.md"},
            "cwd": str(tmp_path),
        }
    )
    rc2, out2 = _run_guard_payload(monkeypatch, capsys, current_payload)
    assert rc2 == 0
    assert out2 == ""


def test_guard_reserved_adapters_pass_through_cleanly(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _init_project(tmp_path)
    capsys.readouterr()
    monkeypatch.delenv("DIGOO_PROJECT_ROOT", raising=False)

    payload = json.dumps(
        {
            "tool_name": "Write",
            "tool_input": {"file_path": "workflow-state.json"},
            "cwd": str(tmp_path),
        }
    )
    for adapter in ("antigravity", "cursor"):
        rc, out = _run_guard_payload(monkeypatch, capsys, payload, ["--adapter", adapter])
        assert rc == 0
        assert out == ""


def test_cli_guard_dispatch(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["guard", "--help"]) == 0
    out = capsys.readouterr().out
    assert "guard" in out.lower()


def test_guard_evaluate_write_rules_v1_and_v2(tmp_path: Path) -> None:
    from digoo_workflow.guard import GuardDecision, evaluate_write

    base = [
        "01-project-bootstrap",
        "02-requirements-analysis",
        "03-project-architecture-baseline",
        "04-proposal-planning",
    ]

    # v1: completed non-volatile artifact denied with digoo workflow reopen guidance
    _write_v1_state(tmp_path, current="05-feature-requirements", completed=base)
    dec_completed = evaluate_write("docs/product/workflows.md", tmp_path)
    assert isinstance(dec_completed, GuardDecision)
    assert not dec_completed.allowed
    assert "digoo workflow reopen" in dec_completed.reason

    # v1: volatile artifact allowed even after completion
    assert evaluate_write("docs/product/BASELINE-INDEX.md", tmp_path).allowed

    # v1: unrelated business code & outside-root writes allowed
    assert evaluate_write("src/app/main.py", tmp_path).allowed
    assert evaluate_write(tmp_path.parent / "outside.txt", tmp_path).allowed

    # v1: pending review freezes current stage outputs with change-id reopen command
    _write_v1_state(
        tmp_path,
        current="05-feature-requirements",
        completed=base,
        pending=[{"step_id": "05-feature-requirements"}],
    )
    dec_pending = evaluate_write("openspec/changes/demo-change/proposal.md", tmp_path)
    assert not dec_pending.allowed
    assert "digoo workflow reopen --step 05-feature-requirements --change-id demo-change --reason" in dec_pending.reason

    # v1: shared artifact in later stage (07 allows design.md and baseline-impact.md)
    _write_v1_state(
        tmp_path,
        current="07-detailed-design",
        completed=base + ["05-feature-requirements", "06-figma-design-review"],
    )
    assert evaluate_write("openspec/changes/demo-change/design.md", tmp_path).allowed
    assert evaluate_write("openspec/changes/demo-change/design/baseline-impact.md", tmp_path).allowed

    # v2 multi-lane: chg-a at 07 allows design.md, chg-b at 05 denies design.md
    _write_v2_state(
        tmp_path,
        project_current="PROJECT_COMPLETE",
        project_completed=base,
        changes={
            "chg-a": _lane("07-detailed-design", ["05-feature-requirements", "06-figma-design-review"]),
            "chg-b": _lane("05-feature-requirements", []),
        },
    )
    assert evaluate_write("openspec/changes/chg-a/design.md", tmp_path).allowed
    assert not evaluate_write("openspec/changes/chg-b/design.md", tmp_path).allowed

    # v2 project pending review freezes change lane and points reopen at project step (no --change-id)
    _write_v2_state(
        tmp_path,
        project_current="04-proposal-planning",
        project_completed=base[:3],
        changes={"chg-a": _lane("05-feature-requirements", [])},
        project_pending=[{"step_id": "04-proposal-planning"}],
    )
    dec_proj_freeze = evaluate_write("openspec/changes/chg-a/proposal.md", tmp_path)
    assert not dec_proj_freeze.allowed
    assert "digoo workflow reopen --step 04-proposal-planning --reason" in dec_proj_freeze.reason
    assert "--change-id" not in dec_proj_freeze.reason


def test_guard_under_amendment_and_non_write_tools(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from digoo_workflow.guard import evaluate_write

    base = [
        "01-project-bootstrap",
        "02-requirements-analysis",
        "03-project-architecture-baseline",
        "04-proposal-planning",
    ]
    _write_v1_state(tmp_path, current="05-feature-requirements", completed=base)

    # Stage 03 output is normally frozen after stage 03 completes
    assert not evaluate_write("docs/architecture/architecture.md", tmp_path).allowed

    # When domain is UNDER_AMENDMENT in baseline-manifest.json, editing it is allowed
    manifest_path = tmp_path / "docs" / "architecture" / "baseline-manifest.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(
        json.dumps(
            {
                "status": "UNDER_AMENDMENT",
                "domains": {
                    "architecture": {
                        "status": "UNDER_AMENDMENT",
                        "files": [{"path": "docs/architecture/architecture.md"}],
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    assert evaluate_write("docs/architecture/architecture.md", tmp_path).allowed
    assert evaluate_write("docs/architecture/code-layout.json", tmp_path).allowed

    # Non-write tools pass through cleanly even for workflow-state.json
    monkeypatch.delenv("DIGOO_PROJECT_ROOT", raising=False)
    read_payload = json.dumps(
        {
            "tool_name": "Read",
            "tool_input": {"file_path": "workflow-state.json"},
            "cwd": str(tmp_path),
        }
    )
    rc, out = _run_guard_payload(monkeypatch, capsys, read_payload)
    assert rc == 0
    assert out == ""

    # NotebookEdit with notebook_path is enforced
    nb_payload = json.dumps(
        {
            "tool_name": "NotebookEdit",
            "tool_input": {"notebook_path": "workflow-state.json"},
            "cwd": str(tmp_path),
        }
    )
    rc_nb, out_nb = _run_guard_payload(monkeypatch, capsys, nb_payload)
    assert rc_nb == 0
    assert json.loads(out_nb)["hookSpecificOutput"]["permissionDecision"] == "deny"
