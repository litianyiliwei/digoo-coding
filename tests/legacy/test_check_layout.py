#!/usr/bin/env python3
"""Regression tests for v3 check-layout.py (toolkit and project ownership modes)."""
import contextlib
import importlib.util
import io
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
import digoo_workflow

SCRIPT = Path(digoo_workflow.__file__).resolve().parent / "scripts" / "check-layout.py"


def load():
    spec = importlib.util.spec_from_file_location("check_layout", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def make_toolkit_root(root: Path) -> None:
    for rel in [
        "src/digoo_workflow",
        "tests",
        "plugins",
        ".claude-plugin",
        ".codex-plugin",
        "process",
        ".github/workflows",
    ]:
        (root / rel).mkdir(parents=True, exist_ok=True)
    (root / "pyproject.toml").write_text('[project]\nname = "digoo-workflow"\n', encoding="utf-8")
    (root / "process/TOOLKIT-CHANGELOG.md").write_text("# Changelog\n", encoding="utf-8")
    (root / ".github/workflows/ci.yml").write_text("name: ci\n", encoding="utf-8")
    for name in [
        "README.md",
        "README-zh.md",
        "LICENSE",
        ".gitattributes",
        ".gitignore",
        "AGENTS.md",
        "AGENTS-zh.md",
        "VERSION",
    ]:
        (root / name).write_text("x\n", encoding="utf-8")


def git_init(root: Path) -> bool:
    """Make the fixture a Git work tree and stage its content."""
    if not shutil.which("git"):
        return False
    subprocess.run(["git", "-C", str(root), "init", "-q"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(root), "add", "-A"], check=True, capture_output=True)
    return True


def make_project_root(root: Path) -> None:
    (root / "workflow-state.json").write_text(
        json.dumps({"state_schema_version": "2.0", "project_name": "demo"}),
        encoding="utf-8",
    )
    for name in ["README.md", "AGENTS.md", ".gitignore"]:
        (root / name).write_text("# project\n", encoding="utf-8")


class CheckLayoutTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_toolkit_mode_rejects_docs_directory(self):
        make_toolkit_root(self.root)
        (self.root / "docs/product").mkdir(parents=True)
        (self.root / "docs/product/x.md").write_text("x\n", encoding="utf-8")
        module = load()
        self.assertEqual(1, module.main(["--mode", "toolkit", "--root", str(self.root)]))

    def test_toolkit_mode_rejects_retired_prompts(self):
        make_toolkit_root(self.root)
        (self.root / "prompts").mkdir()
        module = load()
        self.assertEqual(1, module.main(["--mode", "toolkit", "--root", str(self.root)]))

    def test_toolkit_mode_allows_v3_layout(self):
        make_toolkit_root(self.root)
        (self.root / "_trash").mkdir()
        module = load()
        self.assertEqual(0, module.main(["--mode", "toolkit", "--root", str(self.root)]))

    def test_project_mode_requires_workflow_state(self):
        (self.root / "README.md").write_text("# demo\n", encoding="utf-8")
        module = load()
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = module.main(["--mode", "project", "--root", str(self.root)])
        self.assertEqual(1, code)
        self.assertIn("workflow-state.json", output.getvalue())

    def test_project_mode_rejects_legacy_vendored_markers(self):
        make_project_root(self.root)
        (self.root / "toolkit-lock.json").write_text("{}", encoding="utf-8")
        (self.root / "scripts").mkdir()
        (self.root / "scripts/workflow.py").write_text("# legacy\n", encoding="utf-8")
        module = load()
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = module.main(["--mode", "project", "--root", str(self.root)])
        self.assertEqual(1, code)
        self.assertIn("migrate-from-vendor", output.getvalue())

    def test_project_mode_rejects_unknown_docs_child(self):
        make_project_root(self.root)
        (self.root / "docs/random").mkdir(parents=True)
        (self.root / "docs/random/x.md").write_text("x\n", encoding="utf-8")
        module = load()
        self.assertEqual(1, module.main(["--mode", "project", "--root", str(self.root)]))

    def test_project_mode_accepts_extension_registry(self):
        make_project_root(self.root)
        (self.root / "docs/product").mkdir(parents=True)
        (self.root / "notes").mkdir()
        (self.root / "notes/x.md").write_text("x\n", encoding="utf-8")
        (self.root / "project-extensions.json").write_text(
            json.dumps({"root": ["notes"], "paths": []}), encoding="utf-8"
        )
        module = load()
        self.assertEqual(0, module.main(["--mode", "project", "--root", str(self.root)]))

    def test_project_mode_ignores_gitignored_root_entry(self):
        make_project_root(self.root)
        (self.root / ".gitignore").write_text("# project\nnode_modules/\n", encoding="utf-8")
        (self.root / "node_modules").mkdir()
        if not git_init(self.root):
            self.skipTest("git is required")
        module = load()
        self.assertEqual(0, module.main(["--mode", "project", "--root", str(self.root)]))

    def test_project_mode_flags_untracked_undeclared_root_entry(self):
        make_project_root(self.root)
        if not git_init(self.root):
            self.skipTest("git is required")
        (self.root / "backend").mkdir()
        module = load()
        self.assertEqual(1, module.main(["--mode", "project", "--root", str(self.root)]))

    def test_project_mode_ignores_gitignored_docs_child(self):
        make_project_root(self.root)
        (self.root / "docs/product").mkdir(parents=True)
        (self.root / "docs/node_modules").mkdir(parents=True)
        (self.root / ".gitignore").write_text("# project\ndocs/node_modules/\n", encoding="utf-8")
        if not git_init(self.root):
            self.skipTest("git is required")
        module = load()
        self.assertEqual(0, module.main(["--mode", "project", "--root", str(self.root)]))

    def test_project_mode_without_git_still_flags_working_tree_entries(self):
        make_project_root(self.root)
        (self.root / "node_modules").mkdir()
        module = load()
        self.assertEqual(1, module.main(["--mode", "project", "--root", str(self.root)]))

    def test_project_mode_accepts_docs_path_with_first_child_only(self):
        make_project_root(self.root)
        (self.root / "docs/api").mkdir(parents=True)
        (self.root / "project-extensions.json").write_text(
            json.dumps({"root": [], "paths": ["docs/api"]}), encoding="utf-8"
        )
        module = load()
        self.assertEqual(0, module.main(["--mode", "project", "--root", str(self.root)]))

    def test_project_mode_error_shows_extension_registry_hint(self):
        make_project_root(self.root)
        (self.root / "backend").mkdir()
        module = load()
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = module.main(["--mode", "project", "--root", str(self.root)])
        self.assertEqual(1, code)
        self.assertIn("project-extensions.json", output.getvalue())

    def test_root_flag_allows_isolated_project_check(self):
        """TK-006: check-layout.py --mode project --root <tmp> works without copying scripts."""
        make_project_root(self.root)
        module = load()
        self.assertEqual(0, module.main(["--mode", "project", "--root", str(self.root)]))
        (self.root / "undeclared-dir").mkdir()
        self.assertEqual(1, module.main(["--mode", "project", "--root", str(self.root)]))


if __name__ == "__main__":
    unittest.main()
