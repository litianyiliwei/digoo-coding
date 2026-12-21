#!/usr/bin/env python3
"""Regression tests for scripts/verify-before-completion.py (affected-stack completion gate)."""
from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
import digoo_workflow

SCRIPT = (Path(digoo_workflow.__file__).resolve().parent / "scripts" / "verify-before-completion.py")

TEST_CASES_HEADER = (
    "test_id,level,ac_ids,page_ids,block_ids,api_ids,io_ids,"
    "preconditions,data,steps,expected,failure_injection,fakes_env,"
    "manual_reason,automation,status,notes\n"
)

UI_ACTIONS_HEADER = (
    "page_id,element_id,element_type,action_type,route,operation_id,handler,ac_ids\n"
)


def make_test_case_row(test_id: str, ac_id: str = "AC-001") -> str:
    return (
        f"{test_id},unit,{ac_id},N/A,N/A,N/A,N/A,"
        f"ready,sample,run,pass,none,local,N/A,auto,planned,N/A\n"
    )


def py_cmd(code: str) -> str:
    """Build a cross-platform shell command that runs Python code with sys.executable."""
    exe = sys.executable.replace("\\", "/")
    if " " in exe:
        exe = f'"{exe}"'
    return f'{exe} -c "{code}"'


def make_gates_doc(stacks: list[dict]) -> dict:
    return {
        "schema_version": "1.1",
        "project": "demo",
        "status": "APPROVED",
        "policy": {
            "blocking_severities": ["error"],
            "require_clean_exit": True,
            "waiver_file": "openspec/changes/<change-id>/design/static-waivers.json",
            "waiver": {"allowed": False, "requires_approver": True, "max_days": 30},
            "allow_network_install": False,
            "command_timeout_seconds": 300,
        },
        "stacks": stacks,
    }


def make_stack(
    stack_id: str,
    root: str,
    *,
    language: str = "python",
    platform: str | None = None,
    config_file: str = "config.json",
    test: dict | None = None,
    smoke: dict | None = None,
    ui_wiring: dict | None = None,
) -> dict:
    stack: dict = {
        "id": stack_id,
        "language": language,
        "root": root,
        "tools": [
            {
                "id": "lint",
                "mode": "blocking",
                "command": py_cmd("print('lint ok')"),
                "configs": [config_file],
            }
        ],
    }
    if platform is not None:
        stack["platform"] = platform
    if test is not None:
        stack["test"] = test
    if smoke is not None:
        stack["smoke"] = smoke
    if ui_wiring is not None:
        stack["ui_wiring"] = ui_wiring
    return stack


class VerifyBeforeCompletionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "repo"
        self.root.mkdir(parents=True)
        self.shim_dir = Path(self.tmp.name) / "bin"
        self.shim_dir.mkdir(parents=True)
        self._install_openspec_shim()
        self._init_git_repo()

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _install_openspec_shim(self) -> None:
        if os.name == "nt":
            shim = self.shim_dir / "openspec.cmd"
            shim.write_text("@echo off\r\nexit /b 0\r\n", encoding="utf-8")
        else:
            shim = self.shim_dir / "openspec"
            shim.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            shim.chmod(shim.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    def _git(self, *args: str) -> None:
        proc = subprocess.run(
            ["git", *args],
            cwd=str(self.root),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        if proc.returncode != 0:
            raise AssertionError(f"git {' '.join(args)} failed: {proc.stderr or proc.stdout}")

    def _init_git_repo(self) -> None:
        self._git("init")
        self._git("config", "user.email", "test@example.com")
        self._git("config", "user.name", "Test User")
        self._write("README.md", "# Demo\n")
        self._git("add", "README.md")
        self._git("commit", "-m", "initial")

    def _write(self, rel: str, content: str) -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def _write_json(self, rel: str, data: dict) -> Path:
        return self._write(rel, json.dumps(data, indent=2, ensure_ascii=False) + "\n")

    def _run_verify(self, change_id: str, *extra_args: str) -> subprocess.CompletedProcess:
        env = os.environ.copy()
        env["PATH"] = str(self.shim_dir) + os.pathsep + env.get("PATH", "")
        cmd = [
            sys.executable,
            str(SCRIPT),
            change_id,
            "--root",
            str(self.root),
            *extra_args,
        ]
        return subprocess.run(
            cmd,
            cwd=str(self.root),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )

    def test_runs_all_affected_stacks_and_produces_test_execution_and_smoke_evidence(self) -> None:
        change_id = "add-orders"
        self._write(f"openspec/changes/{change_id}/proposal.md", "# Proposal\n")
        self._write(
            f"openspec/changes/{change_id}/design/test-cases.csv",
            TEST_CASES_HEADER
            + make_test_case_row("TEST-001", "AC-001")
            + make_test_case_row("TEST-002", "AC-002"),
        )

        # Materialize stack dirs and static tool config files
        self._write("backend/config.json", "{}\n")
        self._write("frontend/config.json", "{}\n")
        self._write("mobile/config.json", "{}\n")

        # Scripts that emit valid JUnit XML / Vitest JSON reports when executed in each stack root
        self._write(
            "backend/run_tests.py",
            (
                "from pathlib import Path\n"
                "Path('reports').mkdir(exist_ok=True)\n"
                "Path('reports/junit.xml').write_text(\n"
                "    '<testsuite name=\"backend\"><testcase classname=\"orders\" name=\"TEST-001 create order\"/></testsuite>',\n"
                "    encoding='utf-8',\n"
                ")\n"
                "print('backend tests passed')\n"
            ),
        )
        self._write(
            "frontend/run_tests.py",
            (
                "import json\n"
                "from pathlib import Path\n"
                "Path('reports').mkdir(exist_ok=True)\n"
                "payload = {\n"
                "    'testResults': [\n"
                "        {\n"
                "            'assertionResults': [\n"
                "                {'ancestorTitles': ['OrderList'], 'title': 'TEST-002 renders list', 'fullName': 'OrderList TEST-002 renders list', 'status': 'passed'}\n"
                "            ]\n"
                "        }\n"
                "    ]\n"
                "}\n"
                "Path('reports/vitest.json').write_text(json.dumps(payload), encoding='utf-8')\n"
                "print('frontend tests passed')\n"
            ),
        )
        self._write(
            "mobile/run_tests.py",
            "from pathlib import Path\nPath('should_not_run.txt').write_text('ran', encoding='utf-8')\n",
        )

        exe = sys.executable.replace("\\", "/")
        if " " in exe:
            exe = f'"{exe}"'

        gates = make_gates_doc(
            [
                make_stack(
                    "backend",
                    "backend",
                    language="python",
                    test={
                        "command": f"{exe} run_tests.py",
                        "report_format": "junit",
                        "report_glob": "reports/*.xml",
                        "timeout_seconds": 60,
                    },
                    smoke={
                        "command": py_cmd("print('backend smoke ok')"),
                        "timeout_seconds": 30,
                    },
                ),
                make_stack(
                    "frontend",
                    "frontend",
                    language="typescript",
                    platform="web",
                    test={
                        "command": f"{exe} run_tests.py",
                        "report_format": "vitest-json",
                        "report_glob": "reports/*.json",
                        "timeout_seconds": 60,
                    },
                    smoke={
                        "command": py_cmd("print('frontend smoke ok')"),
                        "timeout_seconds": 30,
                    },
                ),
                make_stack(
                    "mobile",
                    "mobile",
                    language="typescript",
                    platform="app",
                    test={
                        "command": f"{exe} run_tests.py",
                        "report_format": "vitest-json",
                        "report_glob": "reports/*.json",
                    },
                    smoke={
                        "command": py_cmd("from pathlib import Path; Path('smoke_ran.txt').write_text('1')"),
                    },
                ),
            ]
        )
        self._write_json("docs/architecture/quality-gates.json", gates)
        self._write_json(
            "docs/architecture/code-layout.json",
            {"strategy": "footprint", "roots": {"backend": "backend", "frontend": "frontend", "mobile": "mobile"}},
        )

        self._git("add", ".")
        self._git("commit", "-m", "setup stacks")

        # Touch only backend and frontend files
        self._write("backend/service.py", "def create_order():\n    return True\n")
        self._write("frontend/order.ts", "export const ok = true;\n")

        proc = self._run_verify(change_id)
        self.assertEqual(
            proc.returncode,
            0,
            f"expected 0, got {proc.returncode}\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
        )

        # Verify test-execution-check.json
        test_ev_path = (
            self.root / "openspec" / "changes" / change_id / "design" / "evidence" / "test-execution-check.json"
        )
        self.assertTrue(test_ev_path.is_file(), "test-execution-check.json was not generated")
        test_ev = json.loads(test_ev_path.read_text(encoding="utf-8"))
        self.assertEqual(test_ev["verdict"], "PASS")
        self.assertEqual(test_ev["passed_test_ids"], ["TEST-001", "TEST-002"])

        # Verify smoke-check.json
        smoke_ev_path = (
            self.root / "openspec" / "changes" / change_id / "design" / "evidence" / "smoke-check.json"
        )
        self.assertTrue(smoke_ev_path.is_file(), "smoke-check.json was not generated")
        smoke_ev = json.loads(smoke_ev_path.read_text(encoding="utf-8"))
        self.assertEqual(smoke_ev["verdict"], "PASS")
        self.assertEqual(smoke_ev["change_id"], change_id)
        self.assertIn("schema_version", smoke_ev)
        self.assertIn("generated_at", smoke_ev)
        stack_ids = [r["stack_id"] for r in smoke_ev["results"]]
        self.assertEqual(stack_ids, ["backend", "frontend"])
        for res in smoke_ev["results"]:
            self.assertEqual(res["exit_code"], 0)
            self.assertNotIn("\\", res["log"])
            log_file = self.root / res["log"]
            self.assertTrue(log_file.is_file(), f"missing smoke log: {res['log']}")
            self.assertIn(f"{res['stack_id']} smoke ok", log_file.read_text(encoding="utf-8"))

        # Verify unaffected stack did not execute
        self.assertFalse((self.root / "mobile" / "should_not_run.txt").exists())
        self.assertFalse((self.root / "mobile" / "smoke_ran.txt").exists())

    def test_fails_when_affected_stack_missing_test_config_even_if_test_dir_passed(self) -> None:
        change_id = "missing-test-cfg"
        self._write(f"openspec/changes/{change_id}/proposal.md", "# Proposal\n")
        self._write("backend/config.json", "{}\n")
        self._write("frontend/config.json", "{}\n")

        gates = make_gates_doc(
            [
                make_stack(
                    "backend",
                    "backend",
                    language="python",
                    test={
                        "command": py_cmd("print('backend ok')"),
                        "report_format": "junit",
                        "report_glob": "reports/*.xml",
                    },
                ),
                # frontend intentionally has NO test block and NO package.json/pytest.ini
                make_stack("frontend", "frontend", language="typescript", platform="web"),
            ]
        )
        self._write_json("docs/architecture/quality-gates.json", gates)
        self._git("add", ".")
        self._git("commit", "-m", "setup")

        # Change a file in frontend (the stack without test config)
        self._write("frontend/index.ts", "export const x = 1;\n")

        proc = self._run_verify(change_id, "--test-dir", "backend", "--skip-static")
        self.assertNotEqual(
            proc.returncode,
            0,
            f"expected non-zero when affected stack lacks test config\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
        )
        combined = proc.stdout + "\n" + proc.stderr
        self.assertIn("frontend", combined)

    def test_fails_when_changed_file_under_uncovered_code_layout_root(self) -> None:
        change_id = "uncovered-root"
        self._write(f"openspec/changes/{change_id}/proposal.md", "# Proposal\n")
        self._write("backend/config.json", "{}\n")
        self._write("mobile/README.md", "# Mobile\n")

        gates = make_gates_doc(
            [
                make_stack(
                    "backend",
                    "backend",
                    language="python",
                    test={
                        "command": py_cmd("print('backend ok')"),
                        "report_format": "junit",
                        "report_glob": "reports/*.xml",
                    },
                ),
            ]
        )
        self._write_json("docs/architecture/quality-gates.json", gates)
        self._write_json(
            "docs/architecture/code-layout.json",
            {"strategy": "footprint", "roots": {"backend": "backend", "mobile": "mobile"}},
        )
        self._git("add", ".")
        self._git("commit", "-m", "setup")

        # Modify file under mobile/, which is in code-layout.json but NOT in quality-gates.json
        self._write("mobile/app.ts", "export const mobile = true;\n")

        proc = self._run_verify(change_id, "--skip-static")
        self.assertNotEqual(
            proc.returncode,
            0,
            f"expected non-zero for uncovered code-layout root\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
        )
        combined = proc.stdout + "\n" + proc.stderr
        self.assertIn("mobile", combined)

    def test_runs_ui_wiring_for_ui_change(self) -> None:
        change_id = "ui-wiring-demo"
        self._write(f"openspec/changes/{change_id}/proposal.md", "# Proposal\n")
        self._write(
            f"openspec/changes/{change_id}/design/figma-audit.md",
            "- Design source status: HTML\n",
        )
        self._write(
            f"openspec/changes/{change_id}/design/ui-actions.csv",
            UI_ACTIONS_HEADER
            + "PAGE-001,EL-001,button,api,N/A,createOrder,handleSubmit,AC-001\n",
        )
        self._write("frontend/config.json", "{}\n")
        self._write(
            "frontend/src/api/order.ts",
            "export async function createOrder(payload: any) { return fetch('/api/orders', { method: 'POST', body: JSON.stringify(payload) }); }\n",
        )
        # Initially broken: empty handler
        self._write(
            "frontend/src/views/OrderPage.vue",
            (
                "<template><button @click=\"handleSubmit\">Submit</button></template>\n"
                "<script setup lang=\"ts\">\n"
                "function handleSubmit() {}\n"
                "</script>\n"
            ),
        )

        gates = make_gates_doc(
            [
                make_stack(
                    "frontend",
                    "frontend",
                    language="typescript",
                    platform="web",
                    test={
                        "command": py_cmd("print('ok')"),
                        "report_format": "vitest-json",
                        "report_glob": "reports/*.json",
                    },
                    ui_wiring={
                        "source_roots": ["frontend/src"],
                        "api_module_globs": ["frontend/src/api/**"],
                    },
                )
            ]
        )
        self._write_json("docs/architecture/quality-gates.json", gates)
        self._git("add", ".")
        self._git("commit", "-m", "setup ui")

        # Modify frontend file so frontend stack is affected
        self._write(
            "frontend/src/views/OrderPage.vue",
            (
                "<template><button @click=\"handleSubmit\">Submit</button></template>\n"
                "<script setup lang=\"ts\">\n"
                "function handleSubmit() { console.log('stub'); }\n"
                "</script>\n"
            ),
        )

        proc_fail = self._run_verify(change_id, "--skip-static", "--skip-smoke")
        self.assertNotEqual(
            proc_fail.returncode,
            0,
            f"expected UI wiring failure\nSTDOUT:\n{proc_fail.stdout}\nSTDERR:\n{proc_fail.stderr}",
        )
        ui_ev_path = (
            self.root / "openspec" / "changes" / change_id / "design" / "evidence" / "ui-wiring-check.json"
        )
        self.assertTrue(ui_ev_path.is_file(), "ui-wiring-check.json was not written on failure")
        ui_ev = json.loads(ui_ev_path.read_text(encoding="utf-8"))
        self.assertEqual(ui_ev["verdict"], "FAIL")

        # Fix the handler so it wires createOrder properly
        self._write(
            "frontend/src/views/OrderPage.vue",
            (
                "<template><button @click=\"handleSubmit\">Submit</button></template>\n"
                "<script setup lang=\"ts\">\n"
                "import { createOrder } from '../api/order';\n"
                "async function handleSubmit() {\n"
                "  const res = await createOrder({ id: 1 });\n"
                "  return res;\n"
                "}\n"
                "</script>\n"
            ),
        )

        proc_pass = self._run_verify(change_id, "--skip-static", "--skip-smoke")
        self.assertEqual(
            proc_pass.returncode,
            0,
            f"expected UI wiring pass\nSTDOUT:\n{proc_pass.stdout}\nSTDERR:\n{proc_pass.stderr}",
        )
        ui_ev_pass = json.loads(ui_ev_path.read_text(encoding="utf-8"))
        self.assertEqual(ui_ev_pass["verdict"], "PASS")

    def test_skip_smoke_and_smoke_failure(self) -> None:
        change_id = "smoke-modes"
        self._write(f"openspec/changes/{change_id}/proposal.md", "# Proposal\n")
        self._write("backend/config.json", "{}\n")

        gates = make_gates_doc(
            [
                make_stack(
                    "backend",
                    "backend",
                    language="python",
                    test={
                        "command": py_cmd("print('backend test ok')"),
                        "report_format": "junit",
                        "report_glob": "reports/*.xml",
                    },
                    smoke={
                        "command": py_cmd("import sys; print('boom'); sys.exit(1)"),
                        "timeout_seconds": 30,
                    },
                )
            ]
        )
        self._write_json("docs/architecture/quality-gates.json", gates)
        self._git("add", ".")
        self._git("commit", "-m", "setup smoke")
        self._write("backend/app.py", "print('changed')\n")

        # With --skip-smoke: passes and does not write smoke-check.json
        proc_skip = self._run_verify(change_id, "--skip-static", "--skip-smoke")
        self.assertEqual(
            proc_skip.returncode,
            0,
            f"expected 0 with --skip-smoke\nSTDOUT:\n{proc_skip.stdout}\nSTDERR:\n{proc_skip.stderr}",
        )
        smoke_ev_path = (
            self.root / "openspec" / "changes" / change_id / "design" / "evidence" / "smoke-check.json"
        )
        self.assertFalse(smoke_ev_path.exists())

        # Without --skip-smoke: fails and writes FAIL smoke-check.json
        proc_fail = self._run_verify(change_id, "--skip-static")
        self.assertNotEqual(proc_fail.returncode, 0)
        self.assertTrue(smoke_ev_path.is_file())
        smoke_ev = json.loads(smoke_ev_path.read_text(encoding="utf-8"))
        self.assertEqual(smoke_ev["verdict"], "FAIL")
        self.assertEqual(smoke_ev["results"][0]["exit_code"], 1)

    def test_empty_changed_files_falls_back_to_slice_paths_for_tests_and_smoke(self) -> None:
        change_id = "reopened-slice"
        self._write(f"openspec/changes/{change_id}/proposal.md", "# Proposal\n")
        self._write(
            f"openspec/changes/{change_id}/design.md",
            "# Design\n\n"
            "## Design Decisions\n\n"
            "### Implementation Slice\n"
            "- Primary capability: orders\n"
            "- Owner module: order\n"
            "- Owned paths: backend/**\n"
            "- Integration paths:\n"
            "  - frontend/index.ts — entry; task 1.1\n",
        )
        # Reopened Stage 08 case: refreshed base with an empty changed-path list.
        self._write_json(
            f"openspec/changes/{change_id}/design/evidence/implementation-diff.json",
            {"changed_paths": []},
        )

        def test_cmd(marker: str) -> str:
            return py_cmd(
                f"from pathlib import Path; Path({marker!r}).parent.mkdir(parents=True, exist_ok=True); "
                f"Path({marker!r}).write_text('test', encoding='utf-8'); print('tests ran')"
            )

        def smoke_cmd(marker: str, text: str) -> str:
            return py_cmd(
                f"from pathlib import Path; Path({marker!r}).parent.mkdir(parents=True, exist_ok=True); "
                f"Path({marker!r}).write_text('smoke', encoding='utf-8'); print({text!r})"
            )

        gates = make_gates_doc(
            [
                make_stack(
                    "backend",
                    "backend",
                    test={"command": test_cmd("test_ran.txt"), "timeout_seconds": 60},
                    smoke={"command": smoke_cmd("smoke_ran.txt", "backend smoke ok")},
                ),
                make_stack(
                    "frontend",
                    "frontend",
                    language="typescript",
                    platform="web",
                    test={"command": test_cmd("test_ran.txt"), "timeout_seconds": 60},
                    smoke={"command": smoke_cmd("smoke_ran.txt", "frontend smoke ok")},
                ),
                make_stack(
                    "mobile",
                    "mobile",
                    language="typescript",
                    platform="app",
                    test={"command": test_cmd("must_not_run.txt"), "timeout_seconds": 60},
                    smoke={"command": smoke_cmd("must_not_smoke.txt", "mobile smoke")},
                ),
            ]
        )
        self._write_json("docs/architecture/quality-gates.json", gates)
        self._write_json(
            "docs/architecture/code-layout.json",
            {"strategy": "footprint", "roots": {"backend": "backend", "frontend": "frontend", "mobile": "mobile"}},
        )
        self._write("backend/keep.py", "# backend\n")
        self._write("frontend/keep.ts", "export const keep = true;\n")
        self._write("mobile/keep.ts", "export const keep = true;\n")
        self._git("add", ".")
        self._git("commit", "-m", "setup fallback")

        # Empty implementation-diff.json hides workspace changes; slice paths must drive resolution.
        self._write("backend/service.py", "def changed():\n    return True\n")

        proc = self._run_verify(change_id, "--skip-static")
        self.assertEqual(
            proc.returncode,
            0,
            f"expected 0, got {proc.returncode}\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
        )
        self.assertIn("resolved stacks from Implementation Slice paths", proc.stdout)
        self.assertTrue((self.root / "backend" / "test_ran.txt").is_file())
        self.assertTrue((self.root / "backend" / "smoke_ran.txt").is_file())
        self.assertTrue((self.root / "frontend" / "test_ran.txt").is_file())
        self.assertTrue((self.root / "frontend" / "smoke_ran.txt").is_file())
        self.assertFalse((self.root / "mobile" / "must_not_run.txt").exists())
        self.assertFalse((self.root / "mobile" / "must_not_smoke.txt").exists())

        smoke_ev_path = (
            self.root / "openspec" / "changes" / change_id / "design" / "evidence" / "smoke-check.json"
        )
        self.assertTrue(smoke_ev_path.is_file(), "smoke-check.json was not generated via fallback")
        smoke_ev = json.loads(smoke_ev_path.read_text(encoding="utf-8"))
        self.assertEqual(smoke_ev["schema_version"], "1.0")
        self.assertEqual(smoke_ev["change_id"], change_id)
        self.assertEqual(smoke_ev["verdict"], "PASS")
        self.assertEqual([r["stack_id"] for r in smoke_ev["results"]], ["backend", "frontend"])
        for res in smoke_ev["results"]:
            log_file = self.root / res["log"]
            self.assertTrue(log_file.is_file(), f"missing smoke log: {res['log']}")
            self.assertIn(f"{res['stack_id']} smoke ok", log_file.read_text(encoding="utf-8"))

    def test_unresolvable_affected_stacks_fails_closed_unless_skipped_or_selected(self) -> None:
        change_id = "no-stacks"
        self._write(f"openspec/changes/{change_id}/proposal.md", "# Proposal\n")
        self._write_json(
            f"openspec/changes/{change_id}/design/evidence/implementation-diff.json",
            {"changed_paths": []},
        )
        gates = make_gates_doc(
            [
                make_stack(
                    "backend",
                    "backend",
                    test={
                        "command": py_cmd(
                            "from pathlib import Path; Path('explicit_ran.txt').write_text('1', encoding='utf-8')"
                        )
                    },
                    smoke={
                        "command": py_cmd(
                            "from pathlib import Path; Path('explicit_smoke.txt').write_text('1', encoding='utf-8'); print('smoke ok')"
                        )
                    },
                )
            ]
        )
        self._write_json("docs/architecture/quality-gates.json", gates)
        self._write("backend/keep.py", "# backend\n")
        self._git("add", ".")
        self._git("commit", "-m", "setup no stacks")

        proc = self._run_verify(change_id, "--skip-static")
        self.assertNotEqual(proc.returncode, 0, "unresolvable stacks must fail closed")
        combined = proc.stdout + "\n" + proc.stderr
        self.assertIn("could not determine affected stacks", combined)
        self.assertIn("--all-stacks", combined)

        proc_skip = self._run_verify(
            change_id, "--skip-static", "--skip-tests", "--skip-smoke"
        )
        self.assertEqual(
            proc_skip.returncode,
            0,
            f"explicit skips should pass\nSTDOUT:\n{proc_skip.stdout}\nSTDERR:\n{proc_skip.stderr}",
        )

        proc_all = self._run_verify(change_id, "--skip-static", "--all-stacks")
        self.assertEqual(
            proc_all.returncode,
            0,
            f"--all-stacks should run selected stack\nSTDOUT:\n{proc_all.stdout}\nSTDERR:\n{proc_all.stderr}",
        )
        self.assertTrue((self.root / "backend" / "explicit_ran.txt").is_file())
        self.assertTrue((self.root / "backend" / "explicit_smoke.txt").is_file())

        proc_unknown = self._run_verify(change_id, "--skip-static", "--stack", "missing")
        self.assertEqual(proc_unknown.returncode, 2)
        self.assertIn("unknown stack id", proc_unknown.stderr)

        proc_conflict = self._run_verify(
            change_id, "--skip-static", "--all-stacks", "--stack", "backend"
        )
        self.assertEqual(proc_conflict.returncode, 2)
        self.assertIn("--all-stacks cannot be combined with --stack", proc_conflict.stderr)

        # Empty stacks array with --all-stacks reports a clear configuration error.
        self._write_json("docs/architecture/quality-gates.json", make_gates_doc([]))
        proc_empty = self._run_verify(change_id, "--skip-static", "--all-stacks")
        self.assertEqual(proc_empty.returncode, 2)
        self.assertIn("defines no stacks", proc_empty.stderr)

    def test_smoke_only_regenerates_evidence_without_tests_or_static(self) -> None:
        change_id = "smoke-only"
        self._write(f"openspec/changes/{change_id}/proposal.md", "# Proposal\n")
        gates = make_gates_doc(
            [
                make_stack(
                    "backend",
                    "backend",
                    test={
                        "command": py_cmd(
                            "from pathlib import Path; Path('test_should_not_run.txt').write_text('1', encoding='utf-8')"
                        )
                    },
                    smoke={
                        "command": py_cmd(
                            "from pathlib import Path; Path('smoke_ran.txt').write_text('1', encoding='utf-8'); print('smoke-only ok')"
                        )
                    },
                )
            ]
        )
        # Make static tools fail if smoke-only accidentally invokes them.
        for tool in gates["stacks"][0]["tools"]:
            tool["command"] = py_cmd("import sys; print('static should not run'); sys.exit(1)")
        self._write_json("docs/architecture/quality-gates.json", gates)
        self._write("backend/config.json", "{}\n")
        self._git("add", ".")
        self._git("commit", "-m", "setup smoke-only")
        self._write("backend/app.py", "print('changed')\n")

        proc = self._run_verify(change_id, "--smoke-only")
        self.assertEqual(
            proc.returncode,
            0,
            f"expected 0, got {proc.returncode}\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
        )
        self.assertTrue((self.root / "backend" / "smoke_ran.txt").is_file())
        self.assertFalse((self.root / "backend" / "test_should_not_run.txt").exists())
        evidence_dir = self.root / "openspec" / "changes" / change_id / "design" / "evidence"
        self.assertFalse((evidence_dir / "static-analysis.json").exists())
        self.assertFalse((evidence_dir / "test-execution-check.json").exists())

        smoke_ev_path = evidence_dir / "smoke-check.json"
        self.assertTrue(smoke_ev_path.is_file(), "smoke-only did not write smoke-check.json")
        smoke_ev = json.loads(smoke_ev_path.read_text(encoding="utf-8"))
        self.assertEqual(smoke_ev["schema_version"], "1.0")
        self.assertEqual(smoke_ev["change_id"], change_id)
        self.assertEqual(smoke_ev["verdict"], "PASS")
        self.assertEqual([r["stack_id"] for r in smoke_ev["results"]], ["backend"])
        log_path = self.root / smoke_ev["results"][0]["log"]
        self.assertEqual(
            smoke_ev["results"][0]["log"],
            f"openspec/changes/{change_id}/design/evidence/smoke-logs/backend.log",
        )
        self.assertTrue(log_path.is_file())
        self.assertIn("smoke-only ok", log_path.read_text(encoding="utf-8"))

        # Explicit flag conflict is rejected.
        proc_conflict = self._run_verify(change_id, "--smoke-only", "--skip-smoke")
        self.assertEqual(proc_conflict.returncode, 2)
        self.assertIn("--smoke-only", proc_conflict.stderr)

    def test_runs_backend_wiring_gate_when_openapi_exists(self) -> None:
        change_id = "group-api"
        self._write(f"openspec/changes/{change_id}/proposal.md", "# Proposal\n")
        self._write(
            f"openspec/changes/{change_id}/api/openapi.yaml",
            (
                "openapi: 3.1.0\n"
                "info:\n  title: Demo\n  version: 1.0.0\n"
                "paths:\n"
                "  /api/groups:\n"
                "    get:\n"
                "      operationId: listGroups\n"
                "      responses:\n"
                "        '200':\n"
                "          description: ok\n"
                "          content:\n"
                "            application/json:\n"
                "              schema:\n"
                "                type: object\n"
                "                properties:\n"
                "                  data:\n"
                "                    type: array\n"
                "                    items:\n"
                "                      type: object\n"
                "                      properties:\n"
                "                        type:\n"
                "                          type: string\n"
                "                        memo:\n"
                "                          type: string\n"
            ),
        )
        gates = make_gates_doc(
            [
                make_stack(
                    "backend",
                    "backend",
                    language="python",
                    platform="backend",
                    test={"command": py_cmd("print('backend tests ok')")},
                )
            ]
        )
        self._write_json("docs/architecture/quality-gates.json", gates)
        self._write("backend/config.json", "{}\n")
        self._write("backend/service.py", "def view_group(g):\n    view = {}\n    view['type'] = 'PROJECT'\n    return view\n")
        self._git("add", ".")
        self._git("commit", "-m", "setup backend wiring")
        self._write("backend/service.py", "def view_group(g):\n    view = {}\n    view['type'] = 'PROJECT'\n    view['memo'] = ''\n    return view\n")

        proc_fail = self._run_verify(change_id, "--skip-smoke", "--skip-static")
        self.assertEqual(proc_fail.returncode, 1, proc_fail.stdout + proc_fail.stderr)
        self.assertIn("REMEDIATION:", proc_fail.stdout)
        ev_path = self.root / "openspec" / "changes" / change_id / "design" / "evidence" / "backend-wiring-check.json"
        self.assertTrue(ev_path.is_file())
        self.assertEqual(json.loads(ev_path.read_text(encoding="utf-8"))["verdict"], "FAIL")

        # Fixing to read from persisted domain object passes verify-before-completion.py
        self._write("backend/service.py", "def view_group(g):\n    view = {}\n    view['type'] = g.type\n    view['memo'] = g.memo\n    return view\n")
        proc_pass = self._run_verify(change_id, "--skip-smoke", "--skip-static")
        self.assertEqual(proc_pass.returncode, 0, proc_pass.stdout + proc_pass.stderr)
        self.assertEqual(json.loads(ev_path.read_text(encoding="utf-8"))["verdict"], "PASS")

        # Cross-layer field consistency gate (7c) also ran and blocks DB/DTO mismatch
        fc_ev_path = self.root / "openspec" / "changes" / change_id / "design" / "evidence" / "field-consistency-check.json"
        self.assertTrue(fc_ev_path.is_file(), "field-consistency-check.json was not written")
        self._write(
            "sql/V1__groups.sql",
            "CREATE TABLE sys_group (id BIGINT PRIMARY KEY, type VARCHAR(32));\n",
        )
        self._write(
            "backend/models.py",
            'class GroupModel(Base):\n'
            '    __tablename__ = "sys_group"\n'
            '    id = Column(Integer, primary_key=True)\n'
            '    type = Column(String)\n'
            '    memo = Column(String)\n',
        )
        proc_fc_fail = self._run_verify(change_id, "--skip-smoke", "--skip-static")
        self.assertEqual(proc_fc_fail.returncode, 1, proc_fc_fail.stdout + proc_fc_fail.stderr)
        self.assertEqual(json.loads(fc_ev_path.read_text(encoding="utf-8"))["verdict"], "FAIL")
        self.assertIn("sys_group.memo", proc_fc_fail.stdout)


if __name__ == "__main__":
    unittest.main()
