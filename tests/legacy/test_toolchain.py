#!/usr/bin/env python3
"""Unit tests for scripts/check-toolchain.py (Superpowers optional by default, blocking under --require-superpowers)."""
from __future__ import annotations

import importlib.util
import json
import shutil
import tempfile
import unittest
from pathlib import Path

import digoo_workflow

SPEC = importlib.util.spec_from_file_location("check_toolchain", Path(digoo_workflow.__file__).resolve().parent / "scripts" / "check-toolchain.py")
ct = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(ct)


def _create_skills(skills_root: Path, names=ct.CORE_SUPERPOWERS_SKILLS) -> None:
    for name in names:
        p = skills_root / name / "SKILL.md"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(f"---\nname: {name}\ndescription: test {name}\n---\n# {name}\n", encoding="utf-8")


def _write_report(project_root: Path, *, agent: str = "Antigravity (Windows)", installed: str = "YES", version: str = "7.0.1", result: str = "PASS (0)") -> Path:
    rpath = project_root / "docs" / "project" / "toolchain-report.md"
    rpath.parent.mkdir(parents=True, exist_ok=True)
    rpath.write_text(
        f"# Project Toolchain Check Report\n\n"
        f"- Agent/IDE: {agent}\n\n"
        f"## Tools and Versions\n\n"
        f"| Tool | Installed | Version | Check command | Result/Exit code | Notes |\n"
        f"|---|---|---|---|---|---|\n"
        f"| Superpowers | {installed} | `{version}` | `python scripts/check-toolchain.py --strict` | {result} | ok |\n",
        encoding="utf-8",
    )
    return rpath


class ToolchainCheckTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="toolchain-test-"))
        self.project = self.tmp / "proj"
        self.home = self.tmp / "home"
        self.project.mkdir()
        self.home.mkdir()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_missing_superpowers_warns_by_default(self):
        _write_report(self.project, installed="NO", version="N/A", result="N/A (optional)")
        ok, errors, summary = ct.validate_toolchain(self.project, self.home, strict=True)
        self.assertTrue(ok, errors)
        self.assertTrue(any("not installed" in w for w in summary["warnings"]), summary)

    def test_missing_superpowers_fails_when_required(self):
        _write_report(self.project, installed="YES")
        ok, errors, _ = ct.validate_toolchain(self.project, self.home, strict=True, require_superpowers=True)
        self.assertFalse(ok)
        self.assertTrue(any("not installed" in e for e in errors), errors)

    def test_claude_only_fails_when_host_is_antigravity_and_required(self):
        _write_report(self.project, agent="Antigravity (Windows)", installed="YES")
        cc_dir = self.home / ".claude" / "plugins" / "cache" / "superpowers-marketplace" / "superpowers" / "7.0.1"
        _create_skills(cc_dir / "skills")
        (cc_dir / ".claude-plugin").mkdir(parents=True, exist_ok=True)
        (cc_dir / ".claude-plugin" / "plugin.json").write_text(json.dumps({"name": "superpowers", "version": "7.0.1"}), encoding="utf-8")

        ok, errors, _ = ct.validate_toolchain(self.project, self.home, strict=True, require_superpowers=True)
        self.assertFalse(ok)
        self.assertTrue(any("not available for active host 'antigravity'" in e for e in errors), errors)

    def test_antigravity_plugin_passes_strict(self):
        _write_report(self.project, agent="Antigravity (Windows)", installed="YES")
        ag_dir = self.home / ".gemini" / "config" / "plugins" / "superpowers"
        ag_dir.mkdir(parents=True, exist_ok=True)
        (ag_dir / "plugin.json").write_text(json.dumps({"name": "superpowers", "version": "7.0.1"}), encoding="utf-8")
        _create_skills(ag_dir / "skills")

        ok, errors, summary = ct.validate_toolchain(self.project, self.home, strict=True, require_superpowers=True)
        self.assertTrue(ok, errors)
        self.assertEqual("antigravity", summary["host"])
        self.assertEqual(1, summary["host_valid_count"])

    def test_incomplete_superpowers_fails_when_required(self):
        _write_report(self.project, agent="Antigravity (Windows)", installed="YES")
        ag_dir = self.home / ".gemini" / "config" / "plugins" / "superpowers"
        ag_dir.mkdir(parents=True, exist_ok=True)
        (ag_dir / "plugin.json").write_text(json.dumps({"name": "superpowers", "version": "7.0.1"}), encoding="utf-8")
        _create_skills(ag_dir / "skills", names=("using-superpowers",))

        ok, errors, _ = ct.validate_toolchain(self.project, self.home, strict=True, require_superpowers=True)
        self.assertFalse(ok)
        self.assertTrue(any("incomplete" in e for e in errors), errors)

    def test_report_no_fails_when_required_but_passes_optional(self):
        _write_report(self.project, agent="Antigravity (Windows)", installed="NO", version="N/A", result="N/A (optional)")
        ag_dir = self.home / ".gemini" / "config" / "plugins" / "superpowers"
        ag_dir.mkdir(parents=True, exist_ok=True)
        (ag_dir / "plugin.json").write_text(json.dumps({"name": "superpowers", "version": "7.0.1"}), encoding="utf-8")
        _create_skills(ag_dir / "skills")

        ok_opt, errors_opt, _ = ct.validate_toolchain(self.project, self.home, strict=True)
        self.assertTrue(ok_opt, errors_opt)

        ok_req, errors_req, _ = ct.validate_toolchain(self.project, self.home, strict=True, require_superpowers=True)
        self.assertFalse(ok_req)
        self.assertTrue(any("Installed must be YES" in e for e in errors_req), errors_req)

    def test_report_placeholder_fails_strict_even_when_optional(self):
        _write_report(self.project, agent="Antigravity (Windows)", installed="PENDING", version="TBD", result="TODO")
        ok, errors, _ = ct.validate_toolchain(self.project, self.home, strict=True)
        self.assertFalse(ok)
        self.assertTrue(any("placeholder" in e for e in errors), errors)


if __name__ == "__main__":
    unittest.main()
