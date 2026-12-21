from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

import pytest

from digoo_workflow import cli, paths


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


def _init_git_repo(repo: Path) -> None:
    _git(repo, "init")
    _git(repo, "config", "user.email", "test@example.com")
    _git(repo, "config", "user.name", "Test User")


def _seed_v2_repo(
    repo: Path,
    *,
    use_dict_lock_format: bool = False,
    with_upgrade_lock: bool = False,
    old_toolkit_version: str | None = ">=2.0.0,<3.0.0",
) -> None:
    (repo / "scripts").mkdir(parents=True, exist_ok=True)
    (repo / ".claude" / "skills" / "workflow-orchestrator").mkdir(parents=True, exist_ok=True)
    (repo / "process").mkdir(parents=True, exist_ok=True)
    (repo / "openspec").mkdir(parents=True, exist_ok=True)

    workflow_py = b"print('v2 workflow')\n"
    skill_md = b"# v2 skill\n"
    stages_json = b'{"stages": []}\n'

    (repo / "scripts" / "workflow.py").write_bytes(workflow_py)
    (repo / ".claude" / "skills" / "workflow-orchestrator" / "SKILL.md").write_bytes(skill_md)
    (repo / "process" / "WORKFLOW-STAGES.json").write_bytes(stages_json)

    def _entry(raw: bytes) -> str | dict[str, str]:
        digest = _sha256_bytes(raw)
        return {"sha256": digest} if use_dict_lock_format else digest

    lock_data = {
        "version": "2.9.0",
        "files": {
            "scripts/workflow.py": _entry(workflow_py),
            ".claude/skills/workflow-orchestrator/SKILL.md": _entry(skill_md),
            "process/WORKFLOW-STAGES.json": _entry(stages_json),
        },
        "forks": [],
    }
    (repo / "toolkit-lock.json").write_text(
        json.dumps(lock_data, indent=2) + "\n", encoding="utf-8"
    )
    if with_upgrade_lock:
        (repo / ".toolkit-upgrade.lock").write_text("locked\n", encoding="utf-8")

    (repo / "AGENTS.md").write_text(
        "<!-- toolkit:begin -->\n"
        "# Managed V2 Rules\n"
        "Old vendored instructions.\n"
        "<!-- toolkit:end -->\n\n\n"
        "## Project Goal\n\n"
        "Build something great.\n",
        encoding="utf-8",
    )
    (repo / "AGENTS-zh.md").write_text(
        "# 项目前置说明\n\n"
        "<!-- toolkit:begin -->\n"
        "# 托管规则\n"
        "<!-- toolkit:end -->\n\n\n"
        "## 项目约定\n\n"
        "保留中文约定。\n",
        encoding="utf-8",
    )
    (repo / "openspec" / "config.yaml").write_text(
        "# toolkit:begin\n"
        "schema: spec-driven\n"
        "# toolkit:end\n"
        "context: |\n"
        "  My business domain context.\n",
        encoding="utf-8",
    )
    (repo / ".gitignore").write_text(
        "# toolkit:begin\n"
        "__pycache__/\n"
        ".toolkit-upgrade.lock\n"
        "# toolkit:end\n\n\n"
        "node_modules/\n",
        encoding="utf-8",
    )

    state: dict[str, object] = {
        "state_schema_version": "2.0",
        "approval_policy": "standard",
        "project": {
            "current_step": "03-architecture",
            "completed_steps": ["01-project-bootstrap", "02-requirements"],
            "skipped_steps": [],
            "pending_approvals": [],
            "blocked_items": [],
        },
        "changes": {},
    }
    if old_toolkit_version is not None:
        state["toolkit_version"] = old_toolkit_version
    (repo / "workflow-state.json").write_text(
        json.dumps(state, indent=2) + "\n", encoding="utf-8"
    )


def test_migrate_aborts_on_missing_lock_and_dirty_tree(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # 1. Missing toolkit-lock.json -> non-zero
    missing_repo = tmp_path / "no-lock"
    missing_repo.mkdir()
    rc_missing = cli.main(["migrate-from-vendor", "--root", str(missing_repo)])
    err_missing = capsys.readouterr().err
    assert rc_missing != 0
    assert "toolkit-lock.json" in err_missing

    # 2. Invalid JSON lock -> non-zero
    bad_lock_repo = tmp_path / "bad-lock"
    bad_lock_repo.mkdir()
    (bad_lock_repo / "toolkit-lock.json").write_text("{not-json", encoding="utf-8")
    rc_bad = cli.main(["migrate-from-vendor", "--root", str(bad_lock_repo)])
    capsys.readouterr()
    assert rc_bad != 0

    # 3. Dirty git working tree -> non-zero without --dry-run, succeeds with --dry-run
    repo = tmp_path / "dirty-repo"
    repo.mkdir()
    _seed_v2_repo(repo)
    _init_git_repo(repo)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "initial v2 repo")

    # Introduce untracked/dirty change
    (repo / "uncommitted.txt").write_text("dirty\n", encoding="utf-8")

    rc_dirty = cli.main(["migrate-from-vendor", "--root", str(repo)])
    captured_dirty = capsys.readouterr()
    assert rc_dirty != 0
    assert "dirty" in captured_dirty.err.lower()
    assert (repo / "toolkit-lock.json").is_file()
    assert (repo / "scripts" / "workflow.py").is_file()

    # --dry-run succeeds without modifying disk
    before_agents = (repo / "AGENTS.md").read_text(encoding="utf-8")
    before_state = (repo / "workflow-state.json").read_text(encoding="utf-8")
    rc_dry = cli.main(["migrate-from-vendor", "--root", str(repo), "--dry-run"])
    captured_dry = capsys.readouterr()
    assert rc_dry == 0, f"stdout={captured_dry.out}\nstderr={captured_dry.err}"
    assert "scripts/workflow.py" in captured_dry.out
    assert "AGENTS.md" in captured_dry.out
    assert "workflow-state.json" in captured_dry.out
    assert (repo / "toolkit-lock.json").is_file()
    assert (repo / "scripts" / "workflow.py").is_file()
    assert (repo / "AGENTS.md").read_text(encoding="utf-8") == before_agents
    assert (repo / "workflow-state.json").read_text(encoding="utf-8") == before_state
    assert not (repo / "workflow" / "state-backups").exists()


def test_migrate_aborts_on_fork_and_succeeds_with_force_drop_forks(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    repo = tmp_path / "forked-repo"
    repo.mkdir()
    _seed_v2_repo(repo, with_upgrade_lock=True, old_toolkit_version=">=2.0.0,<3.0.0")
    # Modify vendored file to simulate local fork
    (repo / "scripts" / "workflow.py").write_text("print('local fork')\n", encoding="utf-8")

    # Add a non-empty directory outside vendored roots and verify it's preserved
    (repo / "src").mkdir()
    (repo / "src" / "app.py").write_text("x = 1\n", encoding="utf-8")

    _init_git_repo(repo)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "v2 repo with local fork")

    # Without --force-drop-forks -> aborts and prints forked path + hint
    rc_abort = cli.main(["migrate-from-vendor", "--root", str(repo)])
    captured_abort = capsys.readouterr()
    assert rc_abort != 0
    assert "scripts/workflow.py" in captured_abort.err
    assert "--force-drop-forks" in captured_abort.err
    assert (repo / "toolkit-lock.json").is_file()
    assert (repo / "scripts" / "workflow.py").is_file()

    original_state_bytes = (repo / "workflow-state.json").read_bytes()

    # With --force-drop-forks -> succeeds
    rc_ok = cli.main(["migrate-from-vendor", "--root", str(repo), "--force-drop-forks"])
    captured_ok = capsys.readouterr()
    assert rc_ok == 0, f"stdout={captured_ok.out}\nstderr={captured_ok.err}"
    assert "CI_CHECKS_PASSED" in captured_ok.out

    assert not (repo / "toolkit-lock.json").exists()
    assert not (repo / ".toolkit-upgrade.lock").exists()
    assert not (repo / "scripts" / "workflow.py").exists()
    assert not (repo / "scripts").exists()
    assert not (repo / ".claude").exists()
    assert not (repo / "process").exists()
    assert (repo / "src" / "app.py").is_file()

    agents_text = (repo / "AGENTS.md").read_text(encoding="utf-8")
    assert "toolkit:begin" not in agents_text
    assert "toolkit:end" not in agents_text
    assert "Old vendored instructions" not in agents_text
    assert "## Project Goal" in agents_text
    assert "Build something great." in agents_text
    assert "\n\n\n" not in agents_text

    agents_zh_text = (repo / "AGENTS-zh.md").read_text(encoding="utf-8")
    assert "toolkit:begin" not in agents_zh_text
    assert "# 项目前置说明" in agents_zh_text
    assert "保留中文约定。" in agents_zh_text
    assert "\n\n\n" not in agents_zh_text

    openspec_cfg = (repo / "openspec" / "config.yaml").read_text(encoding="utf-8")
    assert "toolkit:begin" not in openspec_cfg
    assert "schema: spec-driven" not in openspec_cfg
    assert "My business domain context." in openspec_cfg

    gitignore_text = (repo / ".gitignore").read_text(encoding="utf-8")
    assert "toolkit:begin" not in gitignore_text
    assert ".toolkit-upgrade.lock" not in gitignore_text
    assert "node_modules/" in gitignore_text

    backups = list((repo / "workflow" / "state-backups").glob("pre-v3-migrate-*.json"))
    assert len(backups) == 1
    assert backups[0].read_bytes() == original_state_bytes

    new_state = json.loads((repo / "workflow-state.json").read_text(encoding="utf-8"))
    assert new_state["toolkit_version"] == paths.default_version_spec()
    assert new_state["project"]["current_step"] == "03-architecture"

    rc_ci = cli.main(["ci-check", "--root", str(repo)])
    capsys.readouterr()
    assert rc_ci == 0


def test_migrate_clean_v2_repo_without_force_flag(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    repo = tmp_path / "clean-v2"
    repo.mkdir()
    _seed_v2_repo(repo, use_dict_lock_format=True, old_toolkit_version=None)
    _init_git_repo(repo)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "clean v2 repo")

    rc = cli.main(["migrate-from-vendor", "--root", str(repo)])
    captured = capsys.readouterr()
    assert rc == 0, f"stdout={captured.out}\nstderr={captured.err}"
    assert "CI_CHECKS_PASSED" in captured.out
    assert not (repo / "toolkit-lock.json").exists()
    assert not (repo / "scripts").exists()
    assert not (repo / ".claude").exists()
    assert not (repo / "process").exists()

    state = json.loads((repo / "workflow-state.json").read_text(encoding="utf-8"))
    assert state["toolkit_version"] == paths.default_version_spec()


def test_migrate_rejects_path_traversal_and_lock_forks_field(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    outside = tmp_path / "outside.txt"
    outside.write_text("keep me\n", encoding="utf-8")

    repo = tmp_path / "traversal-repo"
    repo.mkdir()
    (repo / "toolkit-lock.json").write_text(
        json.dumps({"files": {"../outside.txt": _sha256_bytes(b"keep me\n")}}) + "\n",
        encoding="utf-8",
    )
    rc_trav = cli.main(["migrate-from-vendor", "--root", str(repo), "--force-drop-forks"])
    err_trav = capsys.readouterr().err
    assert rc_trav != 0
    assert ".." in err_trav or "escape" in err_trav.lower()
    assert outside.read_text(encoding="utf-8") == "keep me\n"

    # Also test lock["forks"] field aborting even when file sha matches lock["files"]
    fork_field_repo = tmp_path / "fork-field-repo"
    fork_field_repo.mkdir()
    _seed_v2_repo(fork_field_repo)
    lock_path = fork_field_repo / "toolkit-lock.json"
    lock_obj = json.loads(lock_path.read_text(encoding="utf-8"))
    lock_obj["forks"] = ["scripts/workflow.py"]
    lock_path.write_text(json.dumps(lock_obj) + "\n", encoding="utf-8")

    rc_fork_field = cli.main(["migrate-from-vendor", "--root", str(fork_field_repo)])
    err_fork_field = capsys.readouterr().err
    assert rc_fork_field != 0
    assert "scripts/workflow.py" in err_fork_field
    assert "--force-drop-forks" in err_fork_field
