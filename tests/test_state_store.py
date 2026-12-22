from __future__ import annotations

import io
import json
import subprocess
from pathlib import Path

import pytest

from digoo_workflow import cli, guard, paths, state_store


def _write_v2_legacy(proj: Path, *, changes: dict | None = None) -> None:
    state = {
        "state_schema_version": "2.0",
        "project_name": "demo-multi-lane",
        "toolkit_version": paths.default_version_spec(),
        "approval_policy": "standard",
        "approval_policy_history": [],
        "baseline": {"overall_version": "v1.0.0", "domains": {"product": {"version": "v1.0.0"}}},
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
        "changes": changes or {},
        "transition_history": [
            {"step_id": "01-project-bootstrap", "change_id": None, "completed_at": "2026-12-01T00:00:00+00:00"},
            {"step_id": "05-feature-requirements", "change_id": "change-a", "completed_at": "2026-12-02T00:00:00+00:00"},
            {"step_id": "05-feature-requirements", "change_id": "change-b", "completed_at": "2026-12-03T00:00:00+00:00"},
        ],
        "approvals_history": [
            {"step_id": "04-proposal-planning", "change_id": None, "approver": "alice", "approved_at": "2026-12-01"},
            {"step_id": "05-feature-requirements", "change_id": "change-a", "approver": "alice", "approved_at": "2026-12-02"},
        ],
        "reopen_history": [],
        "skip_history": [],
        "change_history": [],
        "completed_changes": [],
        "abandoned_changes": [],
        "implementation_lease": {"mode": "exclusive", "change_id": "change-a"},
        "active_change_id": "change-a",
        "last_updated": "2026-12-03T00:00:00+00:00",
    }
    (proj / "workflow-state.json").write_text(json.dumps(state, indent=2), encoding="utf-8")


def _active_lane(step: str, completed: list[str] | None = None) -> dict:
    return {
        "status": "ACTIVE",
        "current_step": step,
        "completed_steps": completed or [],
        "skipped_steps": [],
        "pending_approvals": [],
        "blocked_items": [],
        "dependencies": {"required": [], "verified_at": "", "waivers": []},
    }


def _run_workflow(proj: Path, argv: list[str]) -> subprocess.CompletedProcess[str]:
    import os
    import sys

    env = dict(os.environ)
    env["DIGOO_PROJECT_ROOT"] = str(proj)
    src_dir = str(Path(__file__).resolve().parent.parent / "src")
    env["PYTHONPATH"] = src_dir + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    return subprocess.run(
        [sys.executable, "-m", "digoo_workflow", *argv],
        cwd=str(proj),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


def test_layout_detection_conflict_and_change_id_validation(tmp_path: Path) -> None:
    assert state_store.detect_layout(tmp_path) == "missing"

    (tmp_path / "workflow-state.json").write_text("{}", encoding="utf-8")
    assert state_store.detect_layout(tmp_path) == "legacy"

    split_proj = tmp_path / "workflow" / "state" / "project.json"
    split_proj.parent.mkdir(parents=True)
    split_proj.write_text("{}", encoding="utf-8")
    with pytest.raises(state_store.StateConflictError):
        state_store.detect_layout(tmp_path)

    (tmp_path / "workflow-state.json").unlink()
    assert state_store.detect_layout(tmp_path) == "split"

    for bad in ("", "../escape", "a/b", "a\\b", "..", ".hidden"):
        with pytest.raises(ValueError):
            state_store.validate_change_id(bad)
    assert state_store.validate_change_id("change-a_01.v2") == "change-a_01.v2"


def test_init_split_layout_and_readers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("DIGOO_PROJECT_ROOT", raising=False)
    rc = cli.main(["init", "--project", str(tmp_path), "--state-layout", "split", "--lang", "en"])
    assert rc == 0
    assert not (tmp_path / "workflow-state.json").exists()
    proj_file = tmp_path / "workflow" / "state" / "project.json"
    assert proj_file.is_file()

    nested = tmp_path / "services" / "api"
    nested.mkdir(parents=True)
    assert paths.project_root(cwd=nested) == tmp_path.resolve()
    import shutil
    shutil.rmtree(tmp_path / "services")

    # Incompatible toolkit_version in split project.json fails closed
    proj_doc = json.loads(proj_file.read_text(encoding="utf-8"))
    assert proj_doc["state_schema_version"] == "3.0"
    proj_doc["toolkit_version"] = ">=99.0.0,<100.0.0"
    proj_file.write_text(json.dumps(proj_doc), encoding="utf-8")
    with pytest.raises(paths.VersionMismatchError):
        paths.check_toolkit_version(tmp_path, current_version="3.0.0")

    # Restore compatible version and verify next-step + check-layout pass
    proj_doc["toolkit_version"] = paths.default_version_spec("3.0.0")
    proj_file.write_text(json.dumps(proj_doc), encoding="utf-8")
    capsys.readouterr()
    res_ns = _run_workflow(tmp_path, ["next-step"])
    assert res_ns.returncode == 0, res_ns.stderr
    assert "NEXT_STEP=01-project-bootstrap" in res_ns.stdout

    res_layout = _run_workflow(tmp_path, ["check", "layout", "--mode", "project"])
    assert res_layout.returncode == 0, res_layout.stdout + res_layout.stderr


def test_split_state_migration_dirty_write_isolation_and_per_lane_locks(tmp_path: Path) -> None:
    _write_v2_legacy(
        tmp_path,
        changes={
            "change-a": _active_lane("08-implementation-orchestrator", ["05-feature-requirements"]),
            "change-b": _active_lane("08-implementation-orchestrator", ["05-feature-requirements"]),
        },
    )

    res = _run_workflow(tmp_path, ["workflow", "split-state", "--reason", "enable parallel dev"])
    assert res.returncode == 0, res.stdout + res.stderr
    assert "SPLIT_STATE=workflow/state/project.json" in res.stdout
    assert "SCHEMA_VERSION=3.0" in res.stdout
    assert not (tmp_path / "workflow-state.json").exists()

    proj_file = tmp_path / "workflow/state/project.json"
    lane_a = tmp_path / "workflow/state/changes/change-a.json"
    lane_b = tmp_path / "workflow/state/changes/change-b.json"
    assert proj_file.is_file() and lane_a.is_file() and lane_b.is_file()

    # Backup exists
    backups = list((tmp_path / "workflow/evidence").glob("state-v3-backup-*.json"))
    assert len(backups) == 1

    # No cross-lane volatile keys persisted in project.json
    proj_doc = json.loads(proj_file.read_text(encoding="utf-8"))
    for forbidden in ("implementation_lease", "active_change_id", "last_updated", "completed_changes", "abandoned_changes"):
        assert forbidden not in proj_doc

    # Per-lane histories split cleanly
    assert len(proj_doc["transition_history"]) == 1
    assert len(proj_doc["approvals_history"]) == 1
    assert len(json.loads(lane_a.read_text(encoding="utf-8"))["transition_history"]) == 1
    assert len(json.loads(lane_b.read_text(encoding="utf-8"))["transition_history"]) == 1

    # Idempotent second run
    res2 = _run_workflow(tmp_path, ["workflow", "split-state", "--reason", "retry"])
    assert res2.returncode == 0
    assert "ALREADY_SPLIT=workflow/state/project.json" in res2.stdout

    # Dirty-write isolation: modifying only change-a leaves project.json and change-b.json untouched
    proj_before = proj_file.read_bytes()
    b_before = lane_b.read_bytes()
    state = state_store.load_state(tmp_path)
    state["changes"]["change-a"]["current_step"] = "09-independent-verification"
    state["changes"]["change-a"]["completed_steps"].append("08-implementation-orchestrator")
    state["transition_history"].append(
        {"step_id": "08-implementation-orchestrator", "change_id": "change-a", "completed_at": "2026-12-04T00:00:00+00:00"}
    )
    written = state_store.save_state(tmp_path, state)
    assert written == [lane_a]
    assert proj_file.read_bytes() == proj_before
    assert lane_b.read_bytes() == b_before

    # Per-lane event log routing
    ev_a = state_store.append_event(tmp_path, "transition", step_id="08-implementation-orchestrator", change_id="change-a")
    ev_b = state_store.append_event(tmp_path, "transition", step_id="08-implementation-orchestrator", change_id="change-b")
    assert ev_a.name == "change-a.jsonl"
    assert ev_b.name == "change-b.jsonl"
    assert ev_a != ev_b

    # Per-lane lock paths
    lock_p = state_store.lock_path(tmp_path, "project")
    lock_a = state_store.lock_path(tmp_path, "change-a")
    lock_b = state_store.lock_path(tmp_path, "change-b")
    assert len({lock_p, lock_a, lock_b}) == 3


def test_split_state_rejects_v1_migration(tmp_path: Path) -> None:
    (tmp_path / "workflow-state.json").write_text(
        json.dumps({"state_schema_version": "1.0", "current_step": "01-project-bootstrap", "completed_steps": []}),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="upgrade-state"):
        state_store.split_legacy_state(tmp_path, reason="attempt v1 split")


def test_guard_protects_split_state_and_dual_source(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    cli.main(["init", "--project", str(tmp_path), "--state-layout", "split", "--lang", "en"])
    capsys.readouterr()
    monkeypatch.delenv("DIGOO_PROJECT_ROOT", raising=False)

    for rel in (
        "workflow/state/project.json",
        "workflow/state/changes/change-a.json",
        "docs/product/requirements-analysis.md",
    ):
        decision = guard.evaluate_write(rel, tmp_path)
        assert not decision.allowed, f"expected deny for {rel}"
        assert "digoo" in decision.reason

    # Dual-source conflict fails closed
    (tmp_path / "workflow-state.json").write_text("{}", encoding="utf-8")
    decision_conflict = guard.evaluate_write("README.md", tmp_path)
    assert not decision_conflict.allowed


def test_git_parallel_branches_merge_without_conflict(tmp_path: Path) -> None:
    def git(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["git", *args],
            cwd=str(tmp_path),
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
        )

    git("init", "-b", "main")
    git("config", "user.email", "dev@example.invalid")
    git("config", "user.name", "Test Dev")

    _write_v2_legacy(tmp_path, changes={})
    assert state_store.split_legacy_state(tmp_path, reason="init split")["status"] == "split"
    git("add", "-A")
    git("commit", "-m", "chore: init split state")

    # Branch A adds and advances change-a
    git("checkout", "-b", "feat/change-a")
    sa = state_store.load_state(tmp_path)
    sa["changes"]["change-a"] = _active_lane("08-implementation-orchestrator", ["05-feature-requirements", "07-detailed-design"])
    sa["transition_history"].append(
        {"step_id": "07-detailed-design", "change_id": "change-a", "completed_at": "2026-12-10T01:00:00+00:00"}
    )
    sa["approvals_history"].append(
        {"step_id": "07-detailed-design", "change_id": "change-a", "approver": "alice", "approved_at": "2026-12-10"}
    )
    state_store.save_state(tmp_path, sa)
    state_store.append_event(tmp_path, "transition", step_id="07-detailed-design", change_id="change-a")
    git("add", "-A")
    git("commit", "-m", "feat(change-a): advance to 08")

    # Branch B adds and advances change-b independently from main
    git("checkout", "main")
    git("checkout", "-b", "feat/change-b")
    sb = state_store.load_state(tmp_path)
    sb["changes"]["change-b"] = _active_lane("09-independent-verification", ["05-feature-requirements", "07-detailed-design", "08-implementation-orchestrator"])
    sb["transition_history"].append(
        {"step_id": "08-implementation-orchestrator", "change_id": "change-b", "completed_at": "2026-12-10T02:00:00+00:00"}
    )
    sb["approvals_history"].append(
        {"step_id": "08-implementation-orchestrator", "change_id": "change-b", "approver": "bob", "approved_at": "2026-12-10"}
    )
    state_store.save_state(tmp_path, sb)
    state_store.append_event(tmp_path, "transition", step_id="08-implementation-orchestrator", change_id="change-b")
    git("add", "-A")
    git("commit", "-m", "feat(change-b): advance to 09")

    # Merge both branches into main with zero conflicts
    git("checkout", "main")
    git("merge", "--no-ff", "feat/change-a", "-m", "merge change-a")
    merge_b = subprocess.run(
        ["git", "merge", "--no-ff", "feat/change-b", "-m", "merge change-b"],
        cwd=str(tmp_path),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert merge_b.returncode == 0, merge_b.stdout + merge_b.stderr

    merged = state_store.load_state(tmp_path)
    assert set(merged["changes"].keys()) == {"change-a", "change-b"}
    assert merged["changes"]["change-a"]["current_step"] == "08-implementation-orchestrator"
    assert merged["changes"]["change-b"]["current_step"] == "09-independent-verification"
    assert any(r.get("change_id") == "change-a" and r.get("approver") == "alice" for r in merged["approvals_history"])
    assert any(r.get("change_id") == "change-b" and r.get("approver") == "bob" for r in merged["approvals_history"])
