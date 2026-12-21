"""Tests for Task 6: 15 migrated skills, bilingual rules, and check-package."""
from __future__ import annotations

from pathlib import Path

from digoo_workflow import cli, paths


REPO_ROOT = Path(__file__).resolve().parents[1]


def test_all_15_skills_use_digoo_cli_and_no_legacy_script_refs() -> None:
    skills_dir = paths.toolkit_asset("skills")
    assert skills_dir.is_dir()

    skill_files = sorted(skills_dir.glob("*/SKILL.md"))
    assert len(skill_files) == 15, f"Expected 15 skills, found {len(skill_files)}"

    for skill_md in skill_files:
        text = skill_md.read_text(encoding="utf-8")
        assert "python scripts/" not in text, f"Legacy 'python scripts/' found in {skill_md}"
        assert "bash scripts/" not in text, f"Legacy 'bash scripts/' found in {skill_md}"

    for ref_md in sorted(skills_dir.glob("*/references/*.md")):
        ref_text = ref_md.read_text(encoding="utf-8")
        assert "python scripts/" not in ref_text, f"Legacy 'python scripts/' found in {ref_md}"
        assert "bash scripts/" not in ref_text, f"Legacy 'bash scripts/' found in {ref_md}"

    orch_text = (skills_dir / "workflow-orchestrator" / "SKILL.md").read_text(encoding="utf-8")
    assert "digoo next-step" in orch_text
    assert "digoo-coding.git" in orch_text


def test_bilingual_rules_exist_and_use_digoo_cli() -> None:
    en_path = paths.toolkit_asset("rules/workflow-rules.md")
    zh_path = paths.toolkit_asset("rules/workflow-rules-zh.md")
    assert en_path.is_file()
    assert zh_path.is_file()

    for rule_path in (en_path, zh_path):
        text = rule_path.read_text(encoding="utf-8")
        assert "digoo next-step" in text, f"Missing 'digoo next-step' in {rule_path.name}"
        assert "digoo workflow" in text, f"Missing 'digoo workflow' in {rule_path.name}"
        assert "toolkit-sync.py" not in text, f"Legacy 'toolkit-sync.py' in {rule_path.name}"
        assert "python scripts/" not in text, f"Legacy 'python scripts/' in {rule_path.name}"
        assert "bash scripts/" not in text, f"Legacy 'bash scripts/' in {rule_path.name}"


def test_check_package_passes_without_prompts_dir() -> None:
    assert not (REPO_ROOT / "prompts").exists(), "Legacy prompts/ directory must be removed"
    assert not (REPO_ROOT / ".claude").exists(), "Legacy .claude/ directory must be removed"

    rc = cli.main(["check", "package"])
    assert rc == 0
