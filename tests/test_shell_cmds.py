from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from digoo_workflow import cli


def test_ci_check_passes_on_clean_v3_project(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert cli.main(["init", "--project", str(tmp_path), "--lang", "en"]) == 0
    capsys.readouterr()

    monkeypatch.chdir(tmp_path)
    rc = cli.main(["ci-check"])
    captured = capsys.readouterr()
    assert rc == 0, f"stdout={captured.out}\nstderr={captured.err}"
    assert "CI_CHECKS_PASSED" in captured.out
    assert "SKIP_PROJECT_BASELINE_CHECKS=not-initialized" in captured.out
    assert "SKIP_STATIC_GATES=not-adopted" in captured.out


def test_check_layout_rejects_legacy_vendored_files_in_v3_project(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert cli.main(["init", "--project", str(tmp_path), "--lang", "en"]) == 0
    capsys.readouterr()

    (tmp_path / "toolkit-lock.json").write_text('{"files": {}}\n', encoding="utf-8")

    monkeypatch.chdir(tmp_path)
    rc = cli.main(["check", "layout", "--mode", "project"])
    captured = capsys.readouterr()
    assert rc != 0
    combined = captured.out + "\n" + captured.err
    assert "migrate-from-vendor" in combined


def test_new_change_assets_scaffolds_from_package_templates(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert cli.main(["init", "--project", str(tmp_path), "--lang", "en"]) == 0
    capsys.readouterr()

    monkeypatch.chdir(tmp_path)
    rc = cli.main(["new-change-assets", "add-demo"])
    captured = capsys.readouterr()
    assert rc == 0, f"stdout={captured.out}\nstderr={captured.err}"

    figma_audit = tmp_path / "openspec" / "changes" / "add-demo" / "design" / "figma-audit.md"
    baseline_impact = tmp_path / "openspec" / "changes" / "add-demo" / "design" / "baseline-impact.md"
    assert figma_audit.is_file()
    assert baseline_impact.is_file()

    # Edit figma-audit.md and re-run: must NOT overwrite edited content
    custom_content = "# Custom Figma Audit\nDo not overwrite!\n"
    figma_audit.write_text(custom_content, encoding="utf-8")

    rc2 = cli.main(["new-change-assets", "add-demo"])
    captured2 = capsys.readouterr()
    assert rc2 == 0, f"stdout={captured2.out}\nstderr={captured2.err}"
    assert figma_audit.read_text(encoding="utf-8") == custom_content


def test_check_required_files_and_design_assets_and_openapi_dispatched(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert cli.main(["init", "--project", str(tmp_path), "--lang", "en"]) == 0
    capsys.readouterr()
    monkeypatch.chdir(tmp_path)

    # Guard against any bash subprocess invocation
    real_run = subprocess.run

    def _forbid_bash(cmd, *args, **kwargs):  # type: ignore[no-untyped-def]
        first = cmd[0] if isinstance(cmd, (list, tuple)) and cmd else str(cmd)
        if "bash" in str(first).lower():
            raise AssertionError(f"Unexpected bash subprocess invoked: {cmd!r}")
        return real_run(cmd, *args, **kwargs)

    monkeypatch.setattr(subprocess, "run", _forbid_bash)

    for subcmd in (
        ["check", "required-files", "--help"],
        ["check", "change", "--help"],
        ["check", "design-assets", "--help"],
        ["check", "openapi", "--help"],
        ["verify-before-completion", "--help"],
    ):
        rc = cli.main(subcmd)
        captured = capsys.readouterr()
        assert rc == 0, f"subcmd={subcmd} failed: out={captured.out} err={captured.err}"
        assert "usage" in (captured.out + captured.err).lower()

    # Also test a real structural check via `digoo check change <id> --no-openspec`
    change_dir = tmp_path / "openspec" / "changes" / "add-demo"
    (change_dir / "specs" / "demo").mkdir(parents=True, exist_ok=True)
    (change_dir / "proposal.md").write_text("# Proposal\nDemo\n", encoding="utf-8")
    (change_dir / "tasks.md").write_text("- [ ] Implement demo\n", encoding="utf-8")
    (change_dir / "specs" / "demo" / "spec.md").write_text("# Spec\nDemo\n", encoding="utf-8")

    rc_change = cli.main(["check", "change", "add-demo", "--no-openspec"])
    captured_change = capsys.readouterr()
    assert rc_change == 0, f"out={captured_change.out}\nerr={captured_change.err}"
    assert "Change structural checks passed: add-demo" in captured_change.out


def test_check_layout_detects_all_legacy_markers_and_auto_mode(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    proj = tmp_path / "proj"
    assert cli.main(["init", "--project", str(proj), "--lang", "en"]) == 0
    capsys.readouterr()

    # Auto mode should detect project mode cleanly on v3 project
    rc_ok = cli.main(["check", "layout", "--mode", "auto", "--root", str(proj)])
    out_ok = capsys.readouterr().out
    assert rc_ok == 0
    assert "LAYOUT_OK (project)" in out_ok

    # Verify scripts/workflow.py legacy marker also triggers migrate-from-vendor hint
    (proj / "scripts").mkdir(parents=True, exist_ok=True)
    (proj / "scripts" / "workflow.py").write_text("# legacy\n", encoding="utf-8")
    rc_bad = cli.main(["check", "layout", "--mode", "project", "--root", str(proj)])
    out_bad = capsys.readouterr().out
    assert rc_bad != 0
    assert "Run: digoo migrate-from-vendor" in out_bad

    # Auto mode on a toolkit-like directory detects toolkit mode
    tk = tmp_path / "tk"
    (tk / "src" / "digoo_workflow").mkdir(parents=True, exist_ok=True)
    (tk / "pyproject.toml").write_text('[project]\nname = "digoo-workflow"\n', encoding="utf-8")
    rc_tk = cli.main(["check", "layout", "--mode", "auto", "--root", str(tk)])
    out_tk = capsys.readouterr().out
    assert rc_tk == 0
    assert "LAYOUT_OK (toolkit)" in out_tk

    # Forbidden prompts/ in toolkit mode fails
    (tk / "prompts").mkdir()
    rc_tk_bad = cli.main(["check", "layout", "--mode", "toolkit", "--root", str(tk)])
    out_tk_bad = capsys.readouterr().out
    assert rc_tk_bad != 0
    assert "prompts" in out_tk_bad


def test_new_change_assets_ui_modes_and_ci_check_root_flag(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    proj = tmp_path / "biz"
    assert cli.main(["init", "--project", str(proj), "--lang", "en"]) == 0
    capsys.readouterr()

    # Test --root without chdir
    rc_ci = cli.main(["ci-check", "--root", str(proj)])
    out_ci = capsys.readouterr().out
    assert rc_ci == 0
    assert "CI_CHECKS_PASSED" in out_ci

    # Test no-ui mode generates N/A figma-audit.md
    rc_noui = cli.main(["new-change-assets", "backend-only", "--ui-mode", "no-ui", "--root", str(proj)])
    capsys.readouterr()
    assert rc_noui == 0
    audit_noui = (proj / "openspec" / "changes" / "backend-only" / "design" / "figma-audit.md").read_text(
        encoding="utf-8"
    )
    assert "Design source status: N/A" in audit_noui

    # Test requirements-direct mode generates DIRECT_FROM_REQUIREMENTS figma-audit.md
    rc_req = cli.main(
        ["new-change-assets", "direct-ui", "--ui-mode", "requirements-direct", "--root", str(proj)]
    )
    capsys.readouterr()
    assert rc_req == 0
    audit_req = (proj / "openspec" / "changes" / "direct-ui" / "design" / "figma-audit.md").read_text(
        encoding="utf-8"
    )
    assert "Design source status: DIRECT_FROM_REQUIREMENTS" in audit_req

