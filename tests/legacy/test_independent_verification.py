#!/usr/bin/env python3
"""Regression tests for independent-verifier evidence gate.

Covers the legacy report/evidence rules plus static-analysis integration
(`static_checks`) that activates when `docs/architecture/quality-gates.json`
exists. All integration path resolution and fail-closed behavior is exercised
through the real checker subprocess.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
import digoo_workflow

SCRIPTS = Path(digoo_workflow.__file__).resolve().parent / "scripts"
REPO_ROOT = SCRIPTS.parent
CHECKER = SCRIPTS / "check-independent-verification.py"
CHANGE = "test-change"
EVIDENCE_REL = f"openspec/changes/{CHANGE}/design/evidence/static-analysis-independent.json"

REPORT_TEXT = (
    "判定：PASS\n"
    "## 1. 验证范围\n"
    "## 2. 验收标准\n"
    "## 3. 测试与检查\n"
    "## 7. 最终判定\n"
)


def make_gates() -> dict:
    return {
        "schema_version": "1.0",
        "project": "demo-project",
        "status": "DRAFT",
        "policy": {
            "blocking_severities": ["error"],
            "require_clean_exit": True,
            "waiver_file": "openspec/changes/<change-id>/design/static-waivers.json",
            "waiver": {"allowed": True, "requires_approver": True, "max_days": 90},
            "allow_network_install": False,
            "command_timeout_seconds": 600,
        },
        "stacks": [
            {
                "id": "app",
                "language": "python",
                "root": "app",
                "tools": [
                    {
                        "id": "lint",
                        "mode": "blocking",
                        "command": "ruff check .",
                        "configs": ["pyproject.toml"],
                    }
                ],
            }
        ],
    }


def make_static_evidence(*, independent: bool = True, verdict: str = "PASS",
                         verifier: str = "verifier-session",
                         builder: str = "builder-session") -> dict:
    return {
        "schema_version": "1.0",
        "change_id": CHANGE,
        "source_revision": "abc123",
        "run_at": "2026-11-19T00:00:00Z",
        "gates_file": {
            "path": "docs/architecture/quality-gates.json",
            "sha256": "deadbeef",
        },
        "independent": independent,
        "verifier_identity": verifier,
        "builder_identity": builder,
        "results": [
            {
                "stack_id": "app",
                "tool": "lint",
                "command": "ruff check .",
                "cwd": "app",
                "exit_code": 0,
                "timed_out": False,
                "log": (
                    f"openspec/changes/{CHANGE}/design/evidence/static-analysis-logs/"
                    "app-lint.log"
                ),
                "configs": [{"path": "pyproject.toml", "sha256": "deadbeef"}],
                "mode": "blocking",
            }
        ],
        "waivers_applied": [],
        "verdict": verdict,
    }


def make_static_check(**overrides) -> dict:
    check = {
        "stack_id": "app",
        "tool": "lint",
        "command": "ruff check .",
        "exit_code": 0,
        "result": "PASS",
        "evidence": EVIDENCE_REL,
    }
    check.update(overrides)
    return check


class IndependentVerificationTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(dir=SCRIPTS)
        self.root = Path(self._tmp.name)
        self.report = self.root / "report.md"
        self.report.write_text(REPORT_TEXT, encoding="utf-8")
        self.log = self.root / "test.log"
        self.log.write_text("1 passed\n", encoding="utf-8")
        self.payload = {
            "change_id": CHANGE,
            "verdict": "PASS",
            "source_revision": "abc123",
            "revision_stable": True,
            "read_only": True,
            "verifier_identity": "verifier-session",
            "builder_identity": "builder-session",
            "acceptance_checks": [
                {"id": "AC-1", "result": "PASS", "evidence": "tests/test_ac.py::test_ok"}
            ],
            "test_runs": [{"command": "pytest -q", "exit_code": 0, "log": str(self.log)}],
            "findings": [],
        }
        self.evidence = self.root / "evidence.json"

    def tearDown(self):
        self._tmp.cleanup()

    def write_evidence(self, payload: dict | None = None) -> None:
        self.evidence.write_text(json.dumps(payload or self.payload), encoding="utf-8")

    def run_checker(self, root: Path | None = None) -> subprocess.CompletedProcess:
        args = [
            sys.executable,
            str(CHECKER),
            "--report",
            str(self.report),
            "--evidence",
            str(self.evidence),
            "--root",
            str(root or self.root),
        ]
        return subprocess.run(
            args, capture_output=True, text=True, encoding="utf-8", cwd=str(REPO_ROOT)
        )

    def write_gates(self, root: Path | None = None) -> None:
        root = root or self.root
        path = root / "docs/architecture/quality-gates.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(make_gates(), ensure_ascii=False, indent=2), encoding="utf-8")
        (root / "app").mkdir(exist_ok=True)
        (root / "app/pyproject.toml").write_text("[tool.ruff]\n", encoding="utf-8")

    def write_static_evidence(self, data: dict | None = None, root: Path | None = None) -> None:
        root = root or self.root
        path = root / EVIDENCE_REL
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(data or make_static_evidence(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def assert_fails(self, result: subprocess.CompletedProcess, *needles: str) -> None:
        output = result.stdout + result.stderr
        self.assertNotEqual(0, result.returncode, output)
        for needle in needles:
            self.assertIn(needle.lower(), output.lower())

    # --- legacy behavior -------------------------------------------------
    def test_legacy_fixture_without_gates_passes(self):
        self.write_evidence()

        result = self.run_checker()

        self.assertEqual(0, result.returncode, result.stdout + result.stderr)

    def test_failing_test_run_fails(self):
        self.payload["test_runs"][0]["exit_code"] = 1
        self.write_evidence()

        result = self.run_checker()

        self.assert_fails(result)

    def test_non_read_only_fails(self):
        self.payload["read_only"] = False
        self.write_evidence()

        result = self.run_checker()

        self.assert_fails(result)

    def test_gates_absent_ignores_present_static_checks(self):
        self.payload["static_checks"] = [make_static_check(result="NOT_RUN", exit_code=1)]
        self.write_evidence()

        result = self.run_checker()

        # Without gates the static block is optional and not enforced.
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)

    # --- static-analysis integration -------------------------------------
    def test_valid_static_checks_pass(self):
        self.payload["static_checks"] = [make_static_check()]
        self.write_evidence()
        self.write_gates()
        self.write_static_evidence()

        result = self.run_checker()

        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertIn("INDEPENDENT_VERIFICATION_PASS", result.stdout)

    def test_missing_static_checks_fails(self):
        self.write_evidence()
        self.write_gates()
        self.write_static_evidence()

        result = self.run_checker()

        self.assert_fails(result, "static_checks")

    def test_wrong_static_set_fails(self):
        self.payload["static_checks"] = [make_static_check(tool="mypy", command="mypy .")]
        self.write_evidence()
        self.write_gates()
        self.write_static_evidence()

        result = self.run_checker()

        self.assert_fails(result, "mypy", "lint")

    def test_not_run_result_fails(self):
        self.payload["static_checks"] = [make_static_check(result="NOT_RUN")]
        self.write_evidence()
        self.write_gates()
        self.write_static_evidence()

        result = self.run_checker()

        self.assert_fails(result, "NOT_RUN")

    def test_nonzero_exit_code_fails(self):
        self.payload["static_checks"] = [make_static_check(exit_code=2)]
        self.write_evidence()
        self.write_gates()
        self.write_static_evidence()

        result = self.run_checker()

        self.assert_fails(result, "exit_code")

    def test_evidence_without_independent_fails(self):
        self.payload["static_checks"] = [make_static_check()]
        self.write_evidence()
        self.write_gates()
        self.write_static_evidence(make_static_evidence(independent=False))

        result = self.run_checker()

        self.assert_fails(result, "independent")

    def test_static_evidence_verdict_fail_fails(self):
        self.payload["static_checks"] = [make_static_check()]
        self.write_evidence()
        self.write_gates()
        self.write_static_evidence(make_static_evidence(verdict="FAIL"))

        result = self.run_checker()

        self.assert_fails(result, "verdict")

    def test_static_evidence_identical_identities_fail(self):
        self.payload["static_checks"] = [make_static_check()]
        self.write_evidence()
        self.write_gates()
        self.write_static_evidence(make_static_evidence(verifier="same", builder="same"))

        result = self.run_checker()

        self.assert_fails(result, "distinct")

    def test_static_evidence_missing_file_fails(self):
        self.payload["static_checks"] = [make_static_check()]
        self.write_evidence()
        self.write_gates()

        result = self.run_checker()

        self.assert_fails(result, "does not exist")

    def test_static_evidence_path_escape_fails(self):
        self.payload["static_checks"] = [make_static_check(evidence="../../outside.json")]
        self.write_evidence()
        self.write_gates()
        self.write_static_evidence()

        result = self.run_checker()

        self.assert_fails(result, "escape")

    # --- behavioral verification gates (Stage 09) ------------------------
    def test_ui_change_requires_independent_ui_wiring_check_and_run(self):
        self.report.write_text(
            REPORT_TEXT + "## UI Consistency Verification\n",
            encoding="utf-8",
        )
        design_dir = self.root / "openspec" / "changes" / CHANGE / "design"
        evidence_dir = design_dir / "evidence"
        evidence_dir.mkdir(parents=True, exist_ok=True)
        (design_dir / "figma-audit.md").write_text(
            "- Design source status: HTML-first\n## PAGEs and Nodes\n- PAGE-001\n",
            encoding="utf-8",
        )
        (evidence_dir / "figma-layout-check.json").write_text(
            json.dumps({"verdict": "PASS"}),
            encoding="utf-8",
        )
        (design_dir / "ui-actions.csv").write_text(
            "page_id,element_id,element_type,action_type,route,operation_id,handler\n"
            "PAGE-001,btn-save,button,api,/api/save,saveItem,onSave\n",
            encoding="utf-8",
        )

        self.payload["layout_checks"] = [
            {
                "page_id": "PAGE-001",
                "figma_node": "1:2",
                "asserted_elements": 3,
                "max_delta_px": 0,
                "tolerance_px": 2,
                "missing_elements": [],
                "result": "PASS",
                "evidence": f"openspec/changes/{CHANGE}/design/evidence/figma-layout-check.json",
            }
        ]
        self.payload["test_runs"] = [
            {"command": "python scripts/check-figma-layout.py", "exit_code": 0, "log": str(self.log)},
            {"command": "python scripts/check-design-tokens.py", "exit_code": 0, "log": str(self.log)},
        ]

        # Missing ui_wiring_check and check-ui-wiring.py run must fail.
        self.write_evidence()
        res_missing = self.run_checker()
        self.assert_fails(res_missing, "ui_wiring_check", "check-ui-wiring.py")

        # Non-independent wiring evidence must fail.
        wiring_rel = f"openspec/changes/{CHANGE}/design/evidence/independent-ui-wiring-check.json"
        wiring_path = self.root / wiring_rel
        wiring_path.write_text(
            json.dumps(
                {
                    "schema_version": "1.0",
                    "change_id": CHANGE,
                    "independent": False,
                    "verifier_identity": "verifier-session",
                    "builder_identity": "builder-session",
                    "verdict": "PASS",
                }
            ),
            encoding="utf-8",
        )
        self.payload["ui_wiring_check"] = {
            "evidence": wiring_rel,
            "result": "PASS",
            "verifier_identity": "verifier-session",
            "builder_identity": "builder-session",
        }
        self.payload["test_runs"].append(
            {"command": f"python scripts/check-ui-wiring.py --change {CHANGE} --independent", "exit_code": 0, "log": str(self.log)}
        )
        self.write_evidence()
        res_not_indep = self.run_checker()
        self.assert_fails(res_not_indep, "independent")

        # Valid independent wiring evidence + test run must pass.
        wiring_path.write_text(
            json.dumps(
                {
                    "schema_version": "1.0",
                    "change_id": CHANGE,
                    "independent": True,
                    "verifier_identity": "verifier-session",
                    "builder_identity": "builder-session",
                    "verdict": "PASS",
                }
            ),
            encoding="utf-8",
        )
        self.write_evidence()
        res_ok = self.run_checker()
        self.assertEqual(0, res_ok.returncode, res_ok.stdout + res_ok.stderr)

    def test_affected_stack_requires_both_test_run_and_independent_test_execution_check(self):
        gates = make_gates()
        gates["stacks"][0]["test"] = {
            "command": "pytest -q",
            "report_format": "junit",
            "report_glob": "reports/junit.xml",
        }
        gates["stacks"].append(
            {
                "id": "web",
                "language": "typescript",
                "root": "web",
                "tools": [
                    {
                        "id": "eslint",
                        "mode": "blocking",
                        "command": "npx eslint .",
                        "configs": ["package.json"],
                    }
                ],
                "test": {
                    "command": "npm test",
                    "report_format": "vitest-json",
                    "report_glob": "reports/vitest.json",
                },
            }
        )
        gates_path = self.root / "docs/architecture/quality-gates.json"
        gates_path.parent.mkdir(parents=True, exist_ok=True)
        gates_path.write_text(json.dumps(gates, indent=2), encoding="utf-8")
        (self.root / "app").mkdir(exist_ok=True)
        (self.root / "web").mkdir(exist_ok=True)
        self.write_static_evidence()

        design_dir = self.root / "openspec" / "changes" / CHANGE / "design"
        evidence_dir = design_dir / "evidence"
        evidence_dir.mkdir(parents=True, exist_ok=True)
        # Only `app` is affected; `web` is unaffected.
        (evidence_dir / "implementation-diff.json").write_text(
            json.dumps({"changed_paths": ["app/service.py"]}),
            encoding="utf-8",
        )
        (design_dir / "test-cases.csv").write_text(
            "test_id,level,ac_ids,manual_reason,automation,status,notes\n"
            "TEST-001,unit,AC-001,,pytest,pass,\n",
            encoding="utf-8",
        )

        self.payload["static_checks"] = [
            make_static_check(stack_id="app", tool="lint", command="ruff check ."),
            make_static_check(stack_id="web", tool="eslint", command="npx eslint ."),
        ]
        self.payload["acceptance_checks"] = [
            {
                "id": "AC-001",
                "result": "PASS",
                "evidence": "reports/junit.xml",
                "test_ids": ["TEST-001"],
            }
        ]
        # Does not run app's test command and lacks test_execution_check / check-test-execution.py
        self.payload["test_runs"] = [
            {"command": "echo unrelated", "exit_code": 0, "log": str(self.log)}
        ]
        self.write_evidence()
        res_fail = self.run_checker()
        self.assert_fails(res_fail, "app", "test_execution_check", "check-test-execution.py")

        # Provide app's test run + independent test_execution_check (web is unaffected so omitted).
        exec_rel = f"openspec/changes/{CHANGE}/design/evidence/independent-test-execution-check.json"
        (self.root / exec_rel).write_text(
            json.dumps(
                {
                    "schema_version": "1.0",
                    "change_id": CHANGE,
                    "independent": True,
                    "verifier_identity": "verifier-session",
                    "builder_identity": "builder-session",
                    "passed_test_ids": ["TEST-001"],
                    "ac_to_passed_tests": {"AC-001": ["TEST-001"]},
                    "verdict": "PASS",
                }
            ),
            encoding="utf-8",
        )
        self.payload["test_execution_check"] = {
            "evidence": exec_rel,
            "result": "PASS",
            "verifier_identity": "verifier-session",
            "builder_identity": "builder-session",
        }
        self.payload["test_runs"] = [
            {"command": "pytest -q", "stack_id": "app", "exit_code": 0, "log": str(self.log)},
            {
                "command": f"python scripts/check-test-execution.py --change {CHANGE} --independent",
                "exit_code": 0,
                "log": str(self.log),
            },
        ]
        self.write_evidence()
        res_ok = self.run_checker()
        self.assertEqual(0, res_ok.returncode, res_ok.stdout + res_ok.stderr)

    def test_ac_must_bind_to_passed_test_id_or_manual_row(self):
        design_dir = self.root / "openspec" / "changes" / CHANGE / "design"
        evidence_dir = design_dir / "evidence"
        evidence_dir.mkdir(parents=True, exist_ok=True)
        (design_dir / "test-cases.csv").write_text(
            "test_id,level,ac_ids,manual_reason,automation,status,notes\n"
            "TEST-001,unit,AC-001,,pytest,pass,\n"
            "TEST-002,manual,AC-002,Hardware LED inspection,manual,pass,\n"
            "TEST-003,manual,AC-003,,manual,pass,\n",
            encoding="utf-8",
        )
        exec_rel = f"openspec/changes/{CHANGE}/design/evidence/independent-test-execution-check.json"
        (self.root / exec_rel).write_text(
            json.dumps(
                {
                    "schema_version": "1.0",
                    "change_id": CHANGE,
                    "independent": True,
                    "verifier_identity": "verifier-session",
                    "builder_identity": "builder-session",
                    "passed_test_ids": ["TEST-001"],
                    "ac_to_passed_tests": {"AC-001": ["TEST-001"]},
                    "verdict": "PASS",
                }
            ),
            encoding="utf-8",
        )
        self.payload["test_execution_check"] = {
            "evidence": exec_rel,
            "result": "PASS",
            "verifier_identity": "verifier-session",
            "builder_identity": "builder-session",
        }
        self.payload["test_runs"] = [
            {"command": "pytest -q", "exit_code": 0, "log": str(self.log)},
            {
                "command": f"python scripts/check-test-execution.py --change {CHANGE} --independent",
                "exit_code": 0,
                "log": str(self.log),
            },
        ]

        # Automated AC without test_ids must fail.
        self.payload["acceptance_checks"] = [
            {"id": "AC-001", "result": "PASS", "evidence": "pytest log"}
        ]
        self.write_evidence()
        res_no_tids = self.run_checker()
        self.assert_fails(res_no_tids, "test_ids")

        # Automated AC referencing unpassed TEST-999 must fail.
        self.payload["acceptance_checks"] = [
            {"id": "AC-001", "result": "PASS", "evidence": "pytest log", "test_ids": ["TEST-999"]}
        ]
        self.write_evidence()
        res_unpassed = self.run_checker()
        self.assert_fails(res_unpassed, "TEST-999")

        # Manual AC without a valid manual_reason row in CSV must fail.
        self.payload["acceptance_checks"] = [
            {
                "id": "AC-003",
                "result": "PASS",
                "evidence": "manual observation",
                "verification_mode": "manual",
            }
        ]
        self.write_evidence()
        res_bad_manual = self.run_checker()
        self.assert_fails(res_bad_manual, "manual")

        # Automated AC bound to passed TEST-001 + manual AC with valid manual_reason row must pass.
        self.payload["acceptance_checks"] = [
            {
                "id": "AC-001",
                "result": "PASS",
                "evidence": "pytest log",
                "verification_mode": "automated",
                "test_ids": ["TEST-001"],
            },
            {
                "id": "AC-002",
                "result": "PASS",
                "evidence": "LED verified green",
                "verification_mode": "manual",
            },
        ]
        self.write_evidence()
        res_ok = self.run_checker()
        self.assertEqual(0, res_ok.returncode, res_ok.stdout + res_ok.stderr)

    def test_lite_fingerprint_verified_reuses_deterministic_static_and_wiring(self):
        import hashlib
        manifest = self.root / "docs" / "architecture" / "baseline-manifest.json"
        manifest.parent.mkdir(parents=True, exist_ok=True)
        manifest.write_text(json.dumps({"schema_version": "1.0", "governance_profile": "lite"}), encoding="utf-8")

        gates_path = self.root / "docs" / "architecture" / "quality-gates.json"
        gates_doc = {
            "schema_version": "1.1",
            "project": "demo",
            "status": "APPROVED",
            "policy": {"blocking_severities": ["error"], "require_clean_exit": True, "waiver_file": "w", "waiver": {"allowed": False, "requires_approver": True, "max_days": 30}, "allow_network_install": False},
            "stacks": [{
                "id": "frontend-web", "platform": "web", "language": "typescript", "root": "web",
                "tools": [{"id": "eslint", "mode": "blocking", "command": "eslint .", "configs": []}],
            }],
        }
        gates_text = json.dumps(gates_doc)
        gates_path.write_text(gates_text, encoding="utf-8")
        gates_sha = hashlib.sha256(gates_text.encode("utf-8")).hexdigest()

        design_dir = self.root / "openspec" / "changes" / CHANGE / "design"
        ev_dir = design_dir / "evidence"
        ev_dir.mkdir(parents=True, exist_ok=True)
        (design_dir / "figma-audit.md").write_text("# Audit\n- Design source status: APPROVED\n## PAGEs and Nodes\n| PAGE-001 | web |\n", encoding="utf-8")
        (design_dir / "ui-actions.csv").write_text(
            "page_id,element_id,figma_node_id,element_type,label,event,action_type,route,route_params,operation_id,handler,test_id,confirmation,approver,confirmed_at,notes\n"
            "PAGE-001,E1,n1,button,Load,click,api,,,listItems,load,TEST-001,N/A,,,\n",
            encoding="utf-8",
        )
        diff_sha = "a" * 64
        (ev_dir / "implementation-diff.json").write_text(
            json.dumps({"change_id": CHANGE, "diff_sha256": diff_sha, "changed_paths": []}),
            encoding="utf-8",
        )
        # Stage 08 deterministic evidence (NOT independent: true!)
        s08_static = ev_dir / "static-analysis.json"
        s08_static.write_text(
            json.dumps({
                "change_id": CHANGE, "verdict": "PASS", "independent": False,
                "builder_identity": "builder-session", "source_revision": self.payload["source_revision"],
                "gates_sha256": gates_sha,
            }),
            encoding="utf-8",
        )
        s08_wiring = ev_dir / "ui-wiring-check.json"
        s08_wiring.write_text(
            json.dumps({"change_id": CHANGE, "verdict": "PASS", "independent": False}),
            encoding="utf-8",
        )
        layout_ev = ev_dir / "independent-figma-layout-check.json"
        layout_ev.write_text(
            json.dumps({
                "change_id": CHANGE, "result": "PASS",
                "pages": [{
                    "page_id": "PAGE-001", "result": "PASS",
                    "element_count": 3, "max_delta_px": 0.5, "tolerance_px": 2, "missing_elements": [],
                }],
            }),
            encoding="utf-8",
        )
        self.report.write_text(REPORT_TEXT + "\n## UI Consistency Verification\n\nPAGE-001 PASS\n", encoding="utf-8")
        self.payload["verified_diff_sha256"] = diff_sha
        self.payload["static_checks"] = [{
            "stack_id": "frontend-web", "tool": "eslint", "command": "eslint .",
            "result": "PASS", "exit_code": 0,
            "evidence": str(s08_static.relative_to(self.root).as_posix()),
            "fingerprint_verified": True, "diff_sha256": diff_sha,
        }]
        self.payload["ui_wiring_check"] = {
            "evidence": str(s08_wiring.relative_to(self.root).as_posix()),
            "result": "PASS",
            "fingerprint_verified": True, "diff_sha256": diff_sha,
        }
        self.payload["layout_checks"] = [{
            "page_id": "PAGE-001", "figma_node": "n1", "asserted_elements": 3,
            "max_delta_px": 0.5, "tolerance_px": 2, "missing_elements": [],
            "result": "PASS", "evidence": str(layout_ev.relative_to(self.root).as_posix()), "differences": "None",
        }]
        self.payload["test_runs"] = [
            {"command": "python scripts/check-figma-layout.py --change demo", "exit_code": 0, "log": str(self.log)},
            {"command": "python scripts/check-design-tokens.py", "exit_code": 0, "log": str(self.log)},
            {"command": "npm test", "exit_code": 0, "log": str(self.log)},
        ]
        self.write_evidence()
        res_ok = self.run_checker()
        self.assertEqual(0, res_ok.returncode, res_ok.stdout + res_ok.stderr)

        # Mismatched diff_sha256 MUST fail closed even in lite mode!
        self.payload["verified_diff_sha256"] = "b" * 64
        self.write_evidence()
        res_drift = self.run_checker()
        self.assert_fails(res_drift, "diff_sha256")

        # Legacy "standard" alias normalizes to unified (fingerprint_verified reuse with matching diff_sha256 passes),
        # while omitting fingerprint_verified without independent: true still MUST fail closed!
        self.payload["verified_diff_sha256"] = diff_sha
        manifest.write_text(json.dumps({"schema_version": "1.0", "governance_profile": "standard"}), encoding="utf-8")
        self.write_evidence()
        res_std = self.run_checker()
        self.assertEqual(0, res_std.returncode, res_std.stdout + res_std.stderr)

        self.payload["static_checks"][0].pop("fingerprint_verified", None)
        self.write_evidence()
        res_no_fp = self.run_checker()
        self.assert_fails(res_no_fp, "independent: true")


if __name__ == "__main__":
    unittest.main(verbosity=2)
