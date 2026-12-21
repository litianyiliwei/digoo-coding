#!/usr/bin/env python3
"""Regression tests for scripts/check-test-execution.py (Stage 08/09 test execution gate)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
import digoo_workflow

SCRIPT = (Path(digoo_workflow.__file__).resolve().parent / "scripts" / "check-test-execution.py")

CSV_HEADER = (
    "test_id,level,ac_ids,page_ids,block_ids,api_ids,io_ids,"
    "preconditions,data,steps,expected,failure_injection,fakes_env,"
    "manual_reason,automation,status,notes\n"
)


def make_csv_row(
    test_id: str,
    *,
    level: str = "unit",
    ac_ids: str = "AC-001",
    fakes_env: str = "local",
    automation: str = "vitest",
    manual_reason: str = "N/A",
    status: str = "planned",
    notes: str = "N/A",
) -> str:
    return (
        f"{test_id},{level},{ac_ids},N/A,N/A,N/A,N/A,"
        f"ready,sample,run,pass,none,{fakes_env},"
        f"{manual_reason},{automation},{status},{notes}\n"
    )


def make_gates_doc(stacks: list[dict]) -> dict:
    return {
        "schema_version": "1.1",
        "project": "demo",
        "status": "APPROVED",
        "policy": {
            "blocking_severities": ["error"],
            "require_clean_exit": True,
            "waiver_file": "openspec/changes/{change_id}/design/static-waivers.json",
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
    language: str = "typescript",
    report_format: str | None = None,
    report_glob: str | None = None,
) -> dict:
    stack = {
        "id": stack_id,
        "language": language,
        "root": root,
        "tools": [
            {
                "id": "lint",
                "mode": "blocking",
                "command": "echo ok",
                "configs": ["package.json"],
            }
        ],
    }
    if report_format is not None and report_glob is not None:
        stack["test"] = {
            "command": "echo test",
            "report_format": report_format,
            "report_glob": report_glob,
        }
    return stack


class CheckTestExecutionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.change_id = "demo-change"

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def write(self, rel: str, text: str) -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
        return path

    def write_test_cases(self, rows: list[str]) -> Path:
        return self.write(
            f"openspec/changes/{self.change_id}/design/test-cases.csv",
            CSV_HEADER + "".join(rows),
        )

    def run_checker(self, *extra_args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                "--change",
                self.change_id,
                "--root",
                str(self.root),
                *extra_args,
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )

    def test_parses_junit_vitest_playwright_and_closes_all_test_ids(self) -> None:
        self.write_test_cases([
            make_csv_row("TEST-001", level="integration", ac_ids="AC-001", automation="junit"),
            make_csv_row("TEST-002", level="unit", ac_ids="AC-001;AC-002", automation="vitest"),
            make_csv_row("TEST-003", level="e2e", ac_ids="AC-002", automation="playwright"),
            make_csv_row(
                "TEST-004",
                level="manual",
                ac_ids="AC-003",
                automation="manual",
                manual_reason="Requires physical scanner verification",
                status="planned",
            ),
            make_csv_row(
                "TEST-005",
                level="unit",
                ac_ids="AC-003",
                automation="vitest",
                status="n/a",
                notes="Replaced by TEST-002 in v2",
            ),
        ])

        self.write(
            "server/target/surefire-reports/TEST-Order.xml",
            """<?xml version="1.0" encoding="UTF-8"?>
<testsuites>
  <testsuite name="OrderSuite" tests="2" failures="0" errors="0">
    <testcase classname="com.example.OrderTest" name="test_TEST_001_creates_order" time="0.12"/>
    <testcase classname="com.example.OrderTest" name="helper_without_id" time="0.01"/>
  </testsuite>
</testsuites>
""",
        )

        self.write(
            "web/test-results/vitest-report.json",
            json.dumps({
                "success": True,
                "testResults": [
                    {
                        "name": "web/src/order.test.ts",
                        "assertionResults": [
                            {
                                "fullName": "OrderForm [test-002] submits order",
                                "title": "[test-002] submits order",
                                "status": "passed",
                            },
                            {
                                "fullName": "OrderForm skipped case",
                                "title": "skipped case",
                                "status": "skipped",
                            },
                        ],
                    }
                ],
            }),
        )

        self.write(
            "web/test-results/playwright-report.json",
            json.dumps({
                "suites": [
                    {
                        "title": "Checkout Flow",
                        "suites": [
                            {
                                "title": "TEST-003",
                                "specs": [
                                    {
                                        "title": "completes payment after retry",
                                        "tests": [
                                            {
                                                "status": "flaky",
                                                "results": [
                                                    {"status": "failed"},
                                                    {"status": "passed"},
                                                ],
                                            }
                                        ],
                                    }
                                ],
                            }
                        ],
                    }
                ]
            }),
        )

        proc = self.run_checker(
            "--report", "junit:server/target/surefire-reports/*.xml",
            "--report", "vitest-json:web/test-results/vitest-report.json",
            "--report", "playwright-json:web/test-results/playwright-report.json",
        )
        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)

        out_path = self.root / f"openspec/changes/{self.change_id}/design/evidence/test-execution-check.json"
        self.assertTrue(out_path.is_file())
        data = json.loads(out_path.read_text(encoding="utf-8"))

        self.assertEqual("1.0", data["schema_version"])
        self.assertEqual(self.change_id, data["change_id"])
        self.assertEqual("scripts/check-test-execution.py", data["tool"])
        self.assertFalse(data["independent"])
        self.assertEqual("PASS", data["verdict"])
        self.assertEqual([], data["errors"])
        self.assertEqual(["TEST-001", "TEST-002", "TEST-003"], data["passed_test_ids"])
        self.assertEqual([], data["missing_test_ids"])
        self.assertEqual([], data["failed_test_ids"])
        self.assertEqual(["TEST-004"], data["manual_cases"])
        self.assertEqual(["TEST-005"], data["na_cases"])
        self.assertEqual(
            {
                "AC-001": ["TEST-001", "TEST-002"],
                "AC-002": ["TEST-002", "TEST-003"],
            },
            data["ac_to_passed_tests"],
        )
        self.assertEqual(3, len(data["reports"]))
        for rep in data["reports"]:
            self.assertNotIn("\\", rep["path"])
            self.assertGreater(rep["executed"], 0)
            self.assertEqual(0, rep["failed"])

    def test_fails_when_planned_test_id_missing_or_failed_in_reports(self) -> None:
        self.write_test_cases([
            make_csv_row("TEST-001", ac_ids="AC-001", automation="vitest"),
            make_csv_row("TEST-002", ac_ids="AC-002", automation="vitest"),
            make_csv_row("TEST-003", ac_ids="AC-003", automation="vitest"),
        ])

        self.write(
            "web/test-results/vitest-report.json",
            json.dumps({
                "testResults": [
                    {
                        "assertionResults": [
                            {"fullName": "TEST-001 ok", "title": "TEST-001 ok", "status": "passed"},
                            {"fullName": "TEST-002 boom", "title": "TEST-002 boom", "status": "failed"},
                        ]
                    }
                ]
            }),
        )

        proc = self.run_checker("--report", "vitest-json:web/test-results/vitest-report.json")
        self.assertEqual(1, proc.returncode, proc.stdout + proc.stderr)

        out_path = self.root / f"openspec/changes/{self.change_id}/design/evidence/test-execution-check.json"
        data = json.loads(out_path.read_text(encoding="utf-8"))
        self.assertEqual("FAIL", data["verdict"])
        self.assertEqual(["TEST-001"], data["passed_test_ids"])
        self.assertEqual(["TEST-002"], data["failed_test_ids"])
        self.assertEqual(["TEST-003"], data["missing_test_ids"])
        self.assertEqual({"AC-001": ["TEST-001"]}, data["ac_to_passed_tests"])

    def test_auto_discovers_only_affected_stack_reports_and_handles_windows_paths(self) -> None:
        self.write_test_cases([
            make_csv_row("TEST-001", ac_ids="AC-001", automation="vitest"),
        ])

        # Mark only web/ as changed via implementation-diff.json (with Windows backslashes)
        self.write(
            f"openspec/changes/{self.change_id}/design/evidence/implementation-diff.json",
            json.dumps({"changed_paths": ["web\\src\\App.tsx"]}),
        )

        # Configure two stacks: frontend-web (affected) and backend-api (unaffected, no report present!)
        gates = make_gates_doc([
            make_stack(
                "frontend-web",
                "web",
                language="typescript",
                report_format="vitest-json",
                report_glob="web\\test-results\\*.json",
            ),
            make_stack(
                "backend-api",
                "server",
                language="java",
                report_format="junit",
                report_glob="server/target/surefire-reports/*.xml",
            ),
        ])
        self.write("docs/architecture/quality-gates.json", json.dumps(gates))

        self.write(
            "web/test-results/vitest-report.json",
            json.dumps({
                "testResults": [
                    {
                        "assertionResults": [
                            {"fullName": "App TEST-001 renders", "title": "TEST-001", "status": "passed"}
                        ]
                    }
                ]
            }),
        )

        proc = self.run_checker()
        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)

        out_path = self.root / f"openspec/changes/{self.change_id}/design/evidence/test-execution-check.json"
        data = json.loads(out_path.read_text(encoding="utf-8"))
        self.assertEqual("PASS", data["verdict"])
        self.assertEqual(["frontend-web"], data["affected_stacks"])
        self.assertEqual(1, len(data["reports"]))
        self.assertEqual("web/test-results/vitest-report.json", data["reports"][0]["path"])
        self.assertEqual(["TEST-001"], data["passed_test_ids"])

    def test_independent_mode_rejects_stale_stage08_report_files(self) -> None:
        self.write_test_cases([
            make_csv_row("TEST-001", ac_ids="AC-001", automation="vitest"),
        ])
        self.write(
            f"openspec/changes/{self.change_id}/design/evidence/implementation-diff.json",
            json.dumps({"changed_paths": ["web/src/App.tsx"]}),
        )
        gates = make_gates_doc([
            make_stack(
                "frontend-web",
                "web",
                report_format="vitest-json",
                report_glob="web/test-results/vitest-report.json",
            ),
        ])
        self.write("docs/architecture/quality-gates.json", json.dumps(gates))

        report_path = self.write(
            "web/test-results/vitest-report.json",
            json.dumps({
                "testResults": [
                    {
                        "assertionResults": [
                            {"fullName": "TEST-001 ok", "title": "TEST-001", "status": "passed"}
                        ]
                    }
                ]
            }),
        )

        # Stage 08 evidence timestamp is AFTER (or equal to) report_path mtime -> stale!
        now_ts = time.time()
        os.utime(report_path, (now_ts - 60, now_ts - 60))
        stage08_time = datetime.fromtimestamp(now_ts - 10, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.write(
            f"openspec/changes/{self.change_id}/design/evidence/test-execution-check.json",
            json.dumps({"generated_at": stage08_time, "verdict": "PASS"}),
        )

        proc_stale = self.run_checker(
            "--independent",
            "--identity", "verifier-agent",
            "--builder-identity", "builder-agent",
        )
        self.assertEqual(1, proc_stale.returncode, proc_stale.stdout + proc_stale.stderr)

        ind_path = self.root / f"openspec/changes/{self.change_id}/design/evidence/independent-test-execution-check.json"
        self.assertTrue(ind_path.is_file())
        data_stale = json.loads(ind_path.read_text(encoding="utf-8"))
        self.assertTrue(data_stale["independent"])
        self.assertEqual("FAIL", data_stale["verdict"])
        self.assertTrue(
            any("stale" in err.lower() for err in data_stale["errors"]),
            f"Expected stale-report error, got: {data_stale['errors']}",
        )

        # Now update report_path mtime to be strictly newer than Stage 08 generated_at -> PASS!
        os.utime(report_path, (now_ts + 10, now_ts + 10))
        proc_fresh = self.run_checker(
            "--independent",
            "--identity", "verifier-agent",
            "--builder-identity", "builder-agent",
        )
        self.assertEqual(0, proc_fresh.returncode, proc_fresh.stdout + proc_fresh.stderr)
        data_fresh = json.loads(ind_path.read_text(encoding="utf-8"))
        self.assertEqual("PASS", data_fresh["verdict"])
        self.assertEqual("verifier-agent", data_fresh["verifier_identity"])
        self.assertEqual("builder-agent", data_fresh["builder_identity"])

    def test_independent_mode_requires_distinct_non_empty_identities(self) -> None:
        self.write_test_cases([
            make_csv_row("TEST-001", ac_ids="AC-001", automation="vitest"),
        ])
        self.write(
            "web/test-results/vitest-report.json",
            json.dumps({
                "testResults": [
                    {"assertionResults": [{"fullName": "TEST-001", "title": "TEST-001", "status": "passed"}]}
                ]
            }),
        )

        proc_same = self.run_checker(
            "--report", "vitest-json:web/test-results/vitest-report.json",
            "--independent",
            "--identity", "Agent-A",
            "--builder-identity", "  agent-a  ",
        )
        self.assertEqual(1, proc_same.returncode)

        proc_missing = self.run_checker(
            "--report", "vitest-json:web/test-results/vitest-report.json",
            "--independent",
            "--identity", "verifier-a",
        )
        self.assertEqual(1, proc_missing.returncode)

    def test_invalid_report_format_exits_2(self) -> None:
        proc = self.run_checker("--report", "tap:results/out.tap")
        self.assertEqual(2, proc.returncode)
        self.assertIn("unsupported report format", proc.stderr.lower())

    def test_empty_or_unparseable_report_fails_and_custom_out_works(self) -> None:
        self.write_test_cases([
            make_csv_row("TEST-001", ac_ids="AC-001", automation="junit"),
        ])
        self.write("reports/broken.xml", "<testsuite><testcase")
        custom_out = "custom/out/exec.json"
        proc = self.run_checker(
            "--report", "junit:reports/broken.xml",
            "--out", custom_out,
        )
        self.assertEqual(1, proc.returncode)
        out_path = self.root / custom_out
        self.assertTrue(out_path.is_file())
        data = json.loads(out_path.read_text(encoding="utf-8"))
        self.assertEqual("FAIL", data["verdict"])
        self.assertTrue(any("failed to parse junit" in e.lower() for e in data["errors"]))

    def test_stack_relative_report_glob_and_empty_diff_fallback(self) -> None:
        self.write_test_cases([
            make_csv_row("TEST-001", ac_ids="AC-001", automation="vitest"),
        ])
        # No git repo and no implementation-diff.json -> changed_files is empty -> fallback to all stacks
        gates = make_gates_doc([
            make_stack(
                "frontend-web",
                "web",
                report_format="vitest-json",
                report_glob="test-results/vitest-report.json",
            ),
        ])
        self.write("docs/architecture/quality-gates.json", json.dumps(gates))
        self.write(
            "web/test-results/vitest-report.json",
            json.dumps({
                "testResults": [
                    {"assertionResults": [{"fullName": "TEST-001", "title": "TEST-001", "status": "passed"}]}
                ]
            }),
        )

        proc = self.run_checker()
        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
        out_path = self.root / f"openspec/changes/{self.change_id}/design/evidence/test-execution-check.json"
        data = json.loads(out_path.read_text(encoding="utf-8"))
        self.assertEqual("PASS", data["verdict"])
        self.assertEqual(["frontend-web"], data["affected_stacks"])
        self.assertEqual("web/test-results/vitest-report.json", data["reports"][0]["path"])

    def test_manual_without_reason_or_na_without_notes_fails(self) -> None:
        self.write_test_cases([
            make_csv_row("TEST-001", level="manual", ac_ids="AC-001", automation="manual", manual_reason="N/A"),
            make_csv_row("TEST-002", level="unit", ac_ids="AC-002", automation="vitest", status="n/a", notes=""),
        ])
        self.write(
            "web/test-results/vitest-report.json",
            json.dumps({
                "testResults": [
                    {"assertionResults": [{"fullName": "smoke", "title": "smoke", "status": "passed"}]}
                ]
            }),
        )
        proc = self.run_checker("--report", "vitest-json:web/test-results/vitest-report.json")
        self.assertEqual(1, proc.returncode)
        out_path = self.root / f"openspec/changes/{self.change_id}/design/evidence/test-execution-check.json"
        data = json.loads(out_path.read_text(encoding="utf-8"))
        self.assertEqual("FAIL", data["verdict"])
        self.assertTrue(
            any("manual_reason" in err for err in data["errors"]),
            f"Expected manual_reason error, got: {data['errors']}",
        )
        self.assertTrue(
            any("n/a" in err.lower() and "notes" in err.lower() for err in data["errors"]),
            f"Expected n/a notes error, got: {data['errors']}",
        )

    def test_untagged_failing_test_in_report_fails_and_generated_at_has_microseconds(self) -> None:
        self.write_test_cases([
            make_csv_row("TEST-001", ac_ids="AC-001", automation="vitest"),
        ])
        self.write(
            "web/test-results/vitest-report.json",
            json.dumps({
                "testResults": [
                    {
                        "assertionResults": [
                            {"fullName": "TEST-001 passes", "title": "TEST-001 passes", "status": "passed"},
                            {"fullName": "untagged helper fails", "title": "untagged helper fails", "status": "failed"},
                        ]
                    }
                ]
            }),
        )
        proc = self.run_checker("--report", "vitest-json:web/test-results/vitest-report.json")
        self.assertEqual(1, proc.returncode)
        out_path = self.root / f"openspec/changes/{self.change_id}/design/evidence/test-execution-check.json"
        data = json.loads(out_path.read_text(encoding="utf-8"))
        self.assertEqual("FAIL", data["verdict"])
        self.assertIn(".", data["generated_at"])
        self.assertTrue(data["generated_at"].endswith("Z"))
        self.assertTrue(
            any("failing test case" in err.lower() for err in data["errors"]),
            f"Expected failing test case error, got: {data['errors']}",
        )

    def test_rejects_vitest_satisfying_e2e_or_journey_level(self) -> None:
        self.write_test_cases([
            make_csv_row("TEST-001", level="journey", ac_ids="AC-001", automation="playwright"),
            make_csv_row("TEST-002", level="e2e", ac_ids="AC-002", automation="playwright"),
        ])
        self.write(
            "web/test-results/vitest-report.json",
            json.dumps({
                "testResults": [
                    {
                        "assertionResults": [
                            {"fullName": "TEST-001 login journey", "title": "TEST-001", "status": "passed"},
                            {"fullName": "TEST-002 protected page", "title": "TEST-002", "status": "passed"},
                        ]
                    }
                ]
            }),
        )
        proc = self.run_checker("--report", "vitest-json:web/test-results/vitest-report.json")
        self.assertEqual(1, proc.returncode)
        out_path = self.root / f"openspec/changes/{self.change_id}/design/evidence/test-execution-check.json"
        data = json.loads(out_path.read_text(encoding="utf-8"))
        self.assertEqual("FAIL", data["verdict"])
        self.assertEqual(["TEST-001", "TEST-002"], data["level_mismatch_test_ids"])
        self.assertEqual({}, data["ac_to_passed_tests"])

    def test_accepts_playwright_and_junit_for_journey_and_session_levels(self) -> None:
        self.write_test_cases([
            make_csv_row("TEST-001", level="journey", ac_ids="AC-001", fakes_env="real", automation="playwright"),
            make_csv_row("TEST-002", level="session", ac_ids="AC-002", fakes_env="real", automation="junit"),
        ])
        self.write(
            "web/test-results/playwright-report.json",
            json.dumps({
                "suites": [
                    {
                        "title": "TEST-001 login -> activate -> home",
                        "specs": [{"title": "passes", "tests": [{"status": "passed"}]}],
                    }
                ]
            }),
        )
        self.write(
            "server/target/surefire-reports/TEST-Session.xml",
            """<?xml version="1.0" encoding="UTF-8"?>
<testsuites>
  <testsuite name="SessionSuite" tests="1" failures="0" errors="0">
    <testcase classname="com.example.SessionTest" name="test_TEST_002_identity_required" time="0.1"/>
  </testsuite>
</testsuites>
""",
        )
        proc = self.run_checker(
            "--report", "playwright-json:web/test-results/playwright-report.json",
            "--report", "junit:server/target/surefire-reports/*.xml",
        )
        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
        out_path = self.root / f"openspec/changes/{self.change_id}/design/evidence/test-execution-check.json"
        data = json.loads(out_path.read_text(encoding="utf-8"))
        self.assertEqual("PASS", data["verdict"])
        self.assertEqual([], data["level_mismatch_test_ids"])
        self.assertEqual({"AC-001": ["TEST-001"], "AC-002": ["TEST-002"]}, data["ac_to_passed_tests"])

    def test_rejects_forbidden_request_mock_in_journey_fakes_env(self) -> None:
        self.write_test_cases([
            make_csv_row("TEST-001", level="journey", ac_ids="AC-001", fakes_env="mock-request", automation="playwright"),
        ])
        self.write(
            "web/test-results/playwright-report.json",
            json.dumps({
                "suites": [
                    {
                        "title": "TEST-001 mocked journey",
                        "specs": [{"title": "passes", "tests": [{"status": "passed"}]}],
                    }
                ]
            }),
        )
        proc = self.run_checker("--report", "playwright-json:web/test-results/playwright-report.json")
        self.assertEqual(1, proc.returncode)
        out_path = self.root / f"openspec/changes/{self.change_id}/design/evidence/test-execution-check.json"
        data = json.loads(out_path.read_text(encoding="utf-8"))
        self.assertEqual("FAIL", data["verdict"])
        self.assertTrue(
            any("forbids request-layer mocking" in err for err in data["errors"]),
            f"Expected request-layer mocking error, got: {data['errors']}",
        )


if __name__ == "__main__":
    unittest.main()
