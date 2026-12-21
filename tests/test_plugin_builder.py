"""Tests for Task 7: 7-Agent Plugin Builder, Marketplace Manifests, and User Installer."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from digoo_workflow import __version__, cli, plugin_builder


REPO_ROOT = Path(__file__).resolve().parents[1]

ANTIGRAVITY_ALLOWED_KEYS = {
    "name",
    "displayName",
    "description",
    "version",
    "logo",
    "suggestedPrompts",
    "author",
    "homepage",
    "repository",
}


def test_build_all_7_targets_and_qoder_zip_schema(tmp_path: Path) -> None:
    out_dir = tmp_path / "plugins"
    built = plugin_builder.build_all(
        out_dir,
        lang="en",
        zip_qoder=True,
        write_marketplaces=True,
        repo_root=tmp_path,
    )

    assert set(built.keys()) == set(plugin_builder.TARGETS)
    assert len(plugin_builder.TARGETS) == 7

    for target in plugin_builder.TARGETS:
        target_dir = out_dir / target / plugin_builder.PLUGIN_NAME
        assert target_dir.is_dir(), f"Missing built dir for {target}"
        skills = sorted((target_dir / "skills").glob("*/SKILL.md"))
        assert len(skills) == 15, f"Expected 15 skills for {target}, got {len(skills)}"
        assert (target_dir / "README.md").is_file(), f"Missing README.md for {target}"

    # 1. Antigravity
    ag_dir = out_dir / "antigravity" / plugin_builder.PLUGIN_NAME
    ag_manifest = json.loads((ag_dir / "plugin.json").read_text(encoding="utf-8"))
    assert set(ag_manifest.keys()) == ANTIGRAVITY_ALLOWED_KEYS
    assert ag_manifest["name"] == "digoo-workflow"
    assert ag_manifest["displayName"] == "Digoo Workflow"
    assert ag_manifest["version"] == __version__
    assert ag_manifest["logo"] == "assets/logo.svg"
    assert isinstance(ag_manifest["suggestedPrompts"], list)
    assert len(ag_manifest["suggestedPrompts"]) == 3
    assert all(isinstance(p, str) and p.strip() for p in ag_manifest["suggestedPrompts"])
    assert ag_manifest["author"] == "litianyiliwei"
    assert ag_manifest["homepage"] == plugin_builder.REPO_URL
    assert ag_manifest["repository"] == plugin_builder.REPO_URL
    assert (ag_dir / "assets" / "logo.svg").is_file()
    ag_rules = (ag_dir / "rules" / "AGENTS.md").read_text(encoding="utf-8")
    assert not ag_rules.startswith("---"), "Antigravity AGENTS.md must not have YAML frontmatter"
    assert "digoo next-step" in ag_rules
    assert not (ag_dir / "hooks.json").exists()
    assert not (ag_dir / "hooks" / "hooks.json").exists()

    # 2. Claude Code
    cc_dir = out_dir / "claude-code" / plugin_builder.PLUGIN_NAME
    cc_manifest = json.loads((cc_dir / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    assert cc_manifest["name"] == "digoo-workflow"
    assert cc_manifest["version"] == __version__
    assert cc_manifest["author"] == {"name": "litianyiliwei"}
    assert cc_manifest["repository"] == plugin_builder.REPO_URL
    assert cc_manifest["license"] == "MIT"
    hooks_data = json.loads((cc_dir / "hooks" / "hooks.json").read_text(encoding="utf-8"))
    pre_tool = hooks_data["hooks"]["PreToolUse"]
    assert len(pre_tool) == 1
    assert pre_tool[0]["matcher"] == "Write|Edit|MultiEdit|NotebookEdit"
    assert pre_tool[0]["hooks"][0]["type"] == "command"
    assert pre_tool[0]["hooks"][0]["command"] == "digoo guard --adapter claude-code"
    assert pre_tool[0]["hooks"][0]["timeout"] == 10
    assert (cc_dir / "rules" / "workflow-rules.md").is_file()

    cc_market = json.loads((tmp_path / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
    assert cc_market["name"] == "digoo-coding"
    assert cc_market["version"] == __version__
    assert cc_market["owner"] == {"name": "litianyiliwei"}
    assert cc_market["plugins"][0]["source"] == "./plugins/claude-code/digoo-workflow"

    # 3. Cursor
    cur_dir = out_dir / "cursor" / plugin_builder.PLUGIN_NAME
    cur_manifest = json.loads((cur_dir / ".cursor-plugin" / "plugin.json").read_text(encoding="utf-8"))
    assert cur_manifest["name"] == "digoo-workflow"
    assert cur_manifest["version"] == __version__
    assert cur_manifest["author"] == {"name": "litianyiliwei"}
    assert cur_manifest["skills"] == "./skills/"
    assert cur_manifest["rules"] == "./rules/"
    mdc_text = (cur_dir / "rules" / "digoo-workflow.mdc").read_text(encoding="utf-8")
    assert mdc_text.startswith("---\n")
    assert "description: Digoo Workflow governance rules" in mdc_text
    assert "alwaysApply: true" in mdc_text

    # 4. Qoder + zip
    qd_dir = out_dir / "qoder" / plugin_builder.PLUGIN_NAME
    qd_manifest = json.loads((qd_dir / ".qoder-plugin" / "plugin.json").read_text(encoding="utf-8"))
    assert qd_manifest["name"] == "digoo-workflow"
    assert qd_manifest["version"] == __version__
    assert qd_manifest["author"] == {"name": "litianyiliwei"}
    assert (qd_dir / "rules" / "digoo-workflow.md").is_file()
    assert (qd_dir / "assets" / "logo.svg").is_file()

    qd_zip = out_dir / "qoder" / "digoo-workflow.qoder-plugin.zip"
    assert qd_zip.is_file()
    assert qd_zip.stat().st_size <= 20 * 1024 * 1024
    with zipfile.ZipFile(qd_zip, "r") as zf:
        names = set(zf.namelist())
        assert ".qoder-plugin/plugin.json" in names
        assert not any(n.startswith("digoo-workflow/") for n in names)

    # 5. Codex
    cx_dir = out_dir / "codex" / plugin_builder.PLUGIN_NAME
    cx_manifest = json.loads((cx_dir / "plugin.json").read_text(encoding="utf-8"))
    assert cx_manifest["name"] == "digoo-workflow"
    assert cx_manifest["version"] == __version__
    assert isinstance(cx_manifest["skills"], list) and len(cx_manifest["skills"]) == 15
    assert all(s.startswith("./skills/") for s in cx_manifest["skills"])
    assert (cx_dir / "rules" / "digoo-workflow.md").is_file()

    cx_market = json.loads((tmp_path / ".codex-plugin" / "marketplace.json").read_text(encoding="utf-8"))
    assert cx_market["name"] == "digoo-coding"
    assert cx_market["owner"] == {"name": "litianyiliwei"}
    assert cx_market["plugins"][0]["source"] == "./plugins/codex/digoo-workflow"

    # 6. WorkBuddy
    wb_dir = out_dir / "workbuddy" / plugin_builder.PLUGIN_NAME
    wb_manifest = json.loads((wb_dir / ".codebuddy-plugin" / "plugin.json").read_text(encoding="utf-8"))
    assert wb_manifest["name"] == "digoo-workflow"
    assert wb_manifest["version"] == __version__
    assert isinstance(wb_manifest["skills"], list) and len(wb_manifest["skills"]) == 15
    assert (wb_dir / "rules" / "digoo-workflow.md").is_file()

    # 7. Trae
    tr_dir = out_dir / "trae" / plugin_builder.PLUGIN_NAME
    assert (tr_dir / "rules" / "digoo-workflow.md").is_file()


def test_install_status_uninstall_preserves_unrelated_user_files(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # Pre-seed unrelated user files that MUST NOT be touched or deleted
    codex_user_skill = tmp_path / ".codex" / "skills" / "my-own-skill" / "SKILL.md"
    codex_user_skill.parent.mkdir(parents=True, exist_ok=True)
    codex_user_skill.write_text("# My Own Skill\n", encoding="utf-8")

    trae_user_rule = tmp_path / ".trae" / "rules" / "personal.md"
    trae_user_rule.parent.mkdir(parents=True, exist_ok=True)
    trae_user_rule.write_text("# Personal Rule\n", encoding="utf-8")

    gemini_cfg = tmp_path / ".gemini" / "config" / "config.json"
    gemini_cfg.parent.mkdir(parents=True, exist_ok=True)
    gemini_cfg_content = '{"theme": "dark", "user": "keep-me"}\n'
    gemini_cfg.write_text(gemini_cfg_content, encoding="utf-8")

    # Install all 7 targets with Chinese rules
    rc = plugin_builder.run_plugin(["install", "--all", "--lang", "zh"], home_dir=tmp_path)
    assert rc == 0
    install_out = capsys.readouterr().out
    assert "antigravity" in install_out
    assert "claude-code" in install_out

    # Verify folder-based installs
    ag_installed = tmp_path / ".gemini" / "config" / "plugins" / "digoo-workflow"
    assert (ag_installed / "plugin.json").is_file()
    assert "规则" in (ag_installed / "rules" / "AGENTS.md").read_text(encoding="utf-8")
    assert (tmp_path / ".claude" / "plugins" / "local" / "digoo-workflow" / ".claude-plugin" / "plugin.json").is_file()
    assert (tmp_path / ".cursor" / "plugins" / "local" / "digoo-workflow" / ".cursor-plugin" / "plugin.json").is_file()

    # Verify directory-based installs + .digoo-managed.json
    for agent_dir, has_rule in (
        (".qoder", True),
        (".codex", False),
        (".workbuddy", True),
        (".trae", True),
    ):
        base = tmp_path / agent_dir
        assert (base / ".digoo-managed.json").is_file()
        assert len(list((base / "skills").glob("*/SKILL.md"))) >= 15
        if has_rule:
            assert (base / "rules" / "digoo-workflow.md").is_file()

    # Status reports all 7 installed
    rc = plugin_builder.run_plugin(["status"], home_dir=tmp_path)
    assert rc == 0
    status_out = capsys.readouterr().out
    for target in plugin_builder.TARGETS:
        assert target in status_out
    assert __version__ in status_out

    # Uninstall all
    rc = plugin_builder.run_plugin(["uninstall", "--all"], home_dir=tmp_path)
    assert rc == 0
    capsys.readouterr()

    # Verify digoo-workflow cleanly removed
    assert not ag_installed.exists()
    assert not (tmp_path / ".claude" / "plugins" / "local" / "digoo-workflow").exists()
    assert not (tmp_path / ".cursor" / "plugins" / "local" / "digoo-workflow").exists()
    for agent_dir in (".qoder", ".codex", ".workbuddy", ".trae"):
        base = tmp_path / agent_dir
        assert not (base / ".digoo-managed.json").exists()
        assert not (base / "skills" / "workflow-orchestrator").exists()
        assert not (base / "rules" / "digoo-workflow.md").exists()

    # Verify all unrelated user files remain completely intact
    assert codex_user_skill.read_text(encoding="utf-8") == "# My Own Skill\n"
    assert trae_user_rule.read_text(encoding="utf-8") == "# Personal Rule\n"
    assert gemini_cfg.read_text(encoding="utf-8") == gemini_cfg_content


def test_build_check_passes_on_repo_plugins_and_detects_drift(tmp_path: Path) -> None:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(REPO_ROOT / "src")
    proc = subprocess.run(
        [sys.executable, "-m", "digoo_workflow", "plugin", "build", "--check"],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"stderr: {proc.stderr}\nstdout: {proc.stdout}"
    assert "PLUGIN_BUILD_CHECK_PASSED" in proc.stdout

    # Build into a temp dir, check passes, then mutate a file and verify drift detected
    temp_out = tmp_path / "plugins"
    assert plugin_builder.run_plugin(["build", "--out", str(temp_out)]) == 0
    assert plugin_builder.run_plugin(["build", "--out", str(temp_out), "--check"]) == 0

    readme = temp_out / "antigravity" / "digoo-workflow" / "README.md"
    readme.write_text(readme.read_text(encoding="utf-8") + "\ndrift\n", encoding="utf-8")
    assert plugin_builder.run_plugin(["build", "--out", str(temp_out), "--check"]) == 1


def test_unsupported_bundle_mode_rejected(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        plugin_builder.build_all(tmp_path, bundle_mode="unknown")  # type: ignore[arg-type]


def test_cli_plugin_dispatch_and_no_project_scope(tmp_path: Path) -> None:
    assert cli.main(["plugin", "--help"]) == 0
    # --scope project must not be accepted
    assert plugin_builder.run_plugin(["install", "--all", "--scope", "project"], home_dir=tmp_path) != 0
