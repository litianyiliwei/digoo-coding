from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from digoo_workflow import cli


def test_workflow_and_next_step_run_in_isolated_project(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    proj = tmp_path / "isolated-project"
    assert cli.main(["init", "--project", str(proj), "--lang", "en"]) == 0
    capsys.readouterr()

    for forbidden in ("scripts", "process", "templates"):
        assert not (proj / forbidden).exists()

    monkeypatch.chdir(proj)
    monkeypatch.delenv("DIGOO_PROJECT_ROOT", raising=False)

    rc_next = cli.main(["next-step"])
    assert rc_next == 0
    out_next = capsys.readouterr().out
    assert "01-project-bootstrap" in out_next

    rc_entry = cli.main(["workflow", "check-entry", "--step", "01-project-bootstrap"])
    assert rc_entry == 0
    capsys.readouterr()


def test_agent_context_emits_digoo_template_commands(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    proj = tmp_path / "context-project"
    assert cli.main(["init", "--project", str(proj), "--lang", "en"]) == 0
    capsys.readouterr()

    monkeypatch.chdir(proj)
    monkeypatch.delenv("DIGOO_PROJECT_ROOT", raising=False)

    rc = cli.main(["agent-context", "--stage", "02"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "digoo template show" in out
    assert "python scripts/" not in out

    rc_full = cli.main(["agent-context", "--stage", "02", "--full"])
    assert rc_full == 0
    out_full = capsys.readouterr().out
    assert "Governance note:" in out_full
    assert "python scripts/" not in out_full
    assert "scripts/" not in out_full


def test_version_mismatch_blocks_project_commands(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    proj = tmp_path / "mismatch-project"
    assert cli.main(["init", "--project", str(proj), "--lang", "en"]) == 0
    capsys.readouterr()

    state_file = proj / "workflow-state.json"
    state = json.loads(state_file.read_text(encoding="utf-8"))
    state["toolkit_version"] = ">=99.0.0"
    state_file.write_text(json.dumps(state, indent=2), encoding="utf-8")

    monkeypatch.chdir(proj)
    monkeypatch.delenv("DIGOO_PROJECT_ROOT", raising=False)
    monkeypatch.delenv("DIGOO_SKIP_VERSION_CHECK", raising=False)

    rc = cli.main(["next-step"])
    assert rc != 0
    err = capsys.readouterr().err
    assert "uv tool install --force" in err
    assert "digoo plugin install --all" in err


def test_no_legacy_parents1_root_in_migrated_scripts() -> None:
    repo_root = Path(__file__).resolve().parents[1]
    scripts_dir = repo_root / "src" / "digoo_workflow" / "scripts"
    assert scripts_dir.is_dir(), f"Expected migrated scripts directory at {scripts_dir}"

    py_files = sorted(
        p for p in scripts_dir.glob("*.py") if p.name != "__init__.py"
    )
    assert len(py_files) == 61, f"Expected 61 migrated runtime scripts, found {len(py_files)}"

    legacy_pattern = re.compile(
        r"Path\s*\(\s*__file__\s*\)\s*\.resolve\(\s*\)\s*\.parents\s*\[\s*1\s*\]"
    )
    offenders: list[str] = []
    for path in py_files:
        text = path.read_text(encoding="utf-8")
        if legacy_pattern.search(text):
            offenders.append(path.name)

    assert offenders == [], f"Legacy Path(__file__).resolve().parents[1] found in: {offenders}"


def test_check_stage_and_gen_stage_evidence_in_isolated_project(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    proj = tmp_path / "stage-project"
    assert cli.main(["init", "--project", str(proj), "--lang", "en"]) == 0
    capsys.readouterr()

    monkeypatch.chdir(proj)
    monkeypatch.delenv("DIGOO_PROJECT_ROOT", raising=False)

    rc_dry = cli.main(["check", "stage", "--step", "01", "--dry-run"])
    assert rc_dry == 0
    capsys.readouterr()

    rc_ev = cli.main(["gen", "stage-evidence", "--step", "01-project-bootstrap"])
    assert rc_ev == 0
    capsys.readouterr()
    ev_file = proj / "workflow" / "evidence" / "project" / "01-project-bootstrap.json"
    assert ev_file.is_file()
    ev_data = json.loads(ev_file.read_text(encoding="utf-8"))
    assert ev_data["step_id"] == "01-project-bootstrap"


def test_gate_common_dynamic_root_and_override(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from digoo_workflow.scripts import gate_common as gm

    proj_a = tmp_path / "proj-a"
    proj_b = tmp_path / "proj-b"
    proj_a.mkdir()
    proj_b.mkdir()
    (proj_a / "workflow-state.json").write_text("{}", encoding="utf-8")
    (proj_b / "workflow-state.json").write_text("{}", encoding="utf-8")

    monkeypatch.delenv("DIGOO_PROJECT_ROOT", raising=False)
    monkeypatch.setattr(gm, "ROOT", None)

    monkeypatch.chdir(proj_a)
    assert gm._default_root() == proj_a.resolve()

    monkeypatch.chdir(proj_b)
    assert gm._default_root() == proj_b.resolve()

    monkeypatch.setattr(gm, "ROOT", proj_a)
    assert gm._default_root() == proj_a.resolve()


def test_workflow_set_toolkit_version(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    proj = tmp_path / "version-spec-project"
    assert cli.main(["init", "--project", str(proj), "--lang", "en"]) == 0
    capsys.readouterr()

    state_file = proj / "workflow-state.json"
    initial_spec = json.loads(state_file.read_text(encoding="utf-8"))["toolkit_version"]

    monkeypatch.chdir(proj)
    monkeypatch.delenv("DIGOO_PROJECT_ROOT", raising=False)
    monkeypatch.delenv("DIGOO_SKIP_VERSION_CHECK", raising=False)

    rc_bad = cli.main(["workflow", "set-toolkit-version", "not-a-valid-spec"])
    assert rc_bad == 1
    err_bad = capsys.readouterr().err
    assert "Invalid toolkit_version specifier" in err_bad
    assert json.loads(state_file.read_text(encoding="utf-8"))["toolkit_version"] == initial_spec

    rc_ok = cli.main(["workflow", "set-toolkit-version", ">=3.1.0,<4.0.0"])
    assert rc_ok == 0
    out_ok = capsys.readouterr().out
    assert "TOOLKIT_VERSION=>=3.1.0,<4.0.0" in out_ok

    state = json.loads(state_file.read_text(encoding="utf-8"))
    assert state["toolkit_version"] == ">=3.1.0,<4.0.0"
