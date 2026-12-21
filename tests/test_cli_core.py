from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from digoo_workflow import __version__, cli, paths


def test_version_command(capsys: pytest.CaptureFixture[str]) -> None:
    rc = cli.main(["version"])
    assert rc == 0
    captured = capsys.readouterr()
    assert f"digoo-workflow {__version__}" in captured.out
    assert f"assets: {paths.toolkit_root()}" in captured.out


def test_template_list_and_show_and_traversal_rejected(
    capsys: pytest.CaptureFixture[str],
) -> None:
    rc_list = cli.main(["template", "list"])
    assert rc_list == 0
    list_out = capsys.readouterr().out
    lines = [line.strip() for line in list_out.splitlines() if line.strip()]
    assert "workflow/step-handoff-report.md" in lines
    assert all("\\" not in line for line in lines)
    assert lines == sorted(lines)

    rc_show = cli.main(["template", "show", "workflow/step-handoff-report.md"])
    assert rc_show == 0
    show_out = capsys.readouterr().out
    assert len(show_out.strip()) > 0

    for bad_path in (
        "../../pyproject.toml",
        "../process/WORKFLOW-STAGES.json",
        "/etc/passwd",
        "C:\\Windows\\System32\\drivers\\etc\\hosts",
        "workflow",  # directory, not a file
        "does-not-exist.md",
    ):
        rc_bad = cli.main(["template", "show", bad_path])
        assert rc_bad != 0
        err = capsys.readouterr().err
        assert len(err.strip()) > 0


def test_doc_list_and_show_and_traversal_rejected(
    capsys: pytest.CaptureFixture[str],
) -> None:
    rc_list = cli.main(["doc", "list"])
    assert rc_list == 0
    list_out = capsys.readouterr().out
    assert "TEMPLATE-POLICY" in list_out

    # Exact stem -> .md resolution
    rc_show = cli.main(["doc", "show", "TEMPLATE-POLICY"])
    assert rc_show == 0
    show_out = capsys.readouterr().out
    assert len(show_out.strip()) > 0

    # Exact filename and case-insensitive match
    rc_show_ci = cli.main(["doc", "show", "template-policy"])
    assert rc_show_ci == 0
    assert capsys.readouterr().out == show_out

    rc_show_json = cli.main(["doc", "show", "WORKFLOW-STAGES.json"])
    assert rc_show_json == 0
    stages_data = json.loads(capsys.readouterr().out)
    assert "stages" in stages_data

    for bad_name in (
        "../pyproject.toml",
        "subdir/file.md",
        "subdir\\file.md",
        "..",
        "NONEXISTENT-DOC",
    ):
        rc_bad = cli.main(["doc", "show", bad_name])
        assert rc_bad != 0
        err = capsys.readouterr().err
        assert len(err.strip()) > 0


def test_init_creates_clean_v3_project_without_vendoring(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    proj = tmp_path / "my-project"
    rc = cli.main(["init", "--project", str(proj), "--lang", "en"])
    assert rc == 0
    capsys.readouterr()

    state_file = proj / "workflow-state.json"
    agents_file = proj / "AGENTS.md"
    openspec_file = proj / "openspec" / "config.yaml"
    gitignore_file = proj / ".gitignore"

    assert state_file.is_file()
    assert agents_file.is_file()
    assert openspec_file.is_file()
    assert gitignore_file.is_file()

    state = json.loads(state_file.read_text(encoding="utf-8"))
    assert state["state_schema_version"] == "2.0"
    assert state["toolkit_version"] == paths.default_version_spec()
    assert state["approval_policy"] == "standard"
    assert state["changes"] == {}
    assert state["project"]["current_step"] == "01-project-bootstrap"
    assert state["project"]["completed_steps"] == []
    assert state["project"]["pending_approvals"] == []
    assert state["project"]["blocked_items"] == []

    agents_text = agents_file.read_text(encoding="utf-8")
    assert "toolkit:begin" not in agents_text
    assert "toolkit:end" not in agents_text
    assert "digoo-workflow" in agents_text
    assert "Project Goal" in agents_text

    openspec_text = openspec_file.read_text(encoding="utf-8")
    assert "toolkit:begin" not in openspec_text
    assert "toolkit:end" not in openspec_text
    assert "schema: spec-driven" in openspec_text

    gitignore_text = gitignore_file.read_text(encoding="utf-8")
    assert "toolkit:begin" not in gitignore_text
    assert "toolkit:end" not in gitignore_text

    # No v2 vendored directories or lockfiles
    for forbidden in ("scripts", ".claude", "prompts", "templates", "process", "toolkit-lock.json"):
        assert not (proj / forbidden).exists()

    # Re-running init must NOT overwrite existing files
    custom_agents = "# Custom AGENTS.md\nDo not overwrite me.\n"
    agents_file.write_text(custom_agents, encoding="utf-8")
    custom_state = json.dumps({"custom": True, "toolkit_version": ">=3.0.0,<4.0.0"})
    state_file.write_text(custom_state, encoding="utf-8")
    custom_openspec = "schema: custom\n"
    openspec_file.write_text(custom_openspec, encoding="utf-8")
    custom_gitignore = "custom.log\n"
    gitignore_file.write_text(custom_gitignore, encoding="utf-8")

    rc2 = cli.main(["init", "--project", str(proj), "--lang", "zh"])
    assert rc2 == 0
    capsys.readouterr()
    assert agents_file.read_text(encoding="utf-8") == custom_agents
    assert state_file.read_text(encoding="utf-8") == custom_state
    assert openspec_file.read_text(encoding="utf-8") == custom_openspec
    assert gitignore_file.read_text(encoding="utf-8") == custom_gitignore


def test_init_zh_language_and_cli_help_and_unknown_subcommand(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    proj_zh = tmp_path / "zh-project"
    assert cli.main(["init", "--project", str(proj_zh), "--lang", "zh"]) == 0
    capsys.readouterr()
    zh_agents = (proj_zh / "AGENTS.md").read_text(encoding="utf-8")
    assert "toolkit:begin" not in zh_agents
    assert "digoo-workflow" in zh_agents

    assert cli.main(["--help"]) == 0
    assert "usage" in capsys.readouterr().out.lower()

    assert cli.main(["unknown-subcmd"]) == 2
    assert len(capsys.readouterr().err.strip()) > 0


def test_python_module_entrypoint() -> None:
    env = os.environ.copy()
    src_dir = str(Path(__file__).resolve().parents[1] / "src")
    env["PYTHONPATH"] = src_dir + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    proc = subprocess.run(
        [sys.executable, "-m", "digoo_workflow", "version"],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert proc.returncode == 0
    assert f"digoo-workflow {__version__}" in proc.stdout
