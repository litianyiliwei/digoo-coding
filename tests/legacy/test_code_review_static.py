#!/usr/bin/env python3
"""Regression tests for static-analysis integration in check-code-review.py."""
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
CHECKER = SCRIPTS / "check-code-review.py"
CHANGE = "demo-static"
EVIDENCE_REL = f"openspec/changes/{CHANGE}/design/evidence/static-analysis.json"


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


def make_static_evidence(exit_code: int = 0) -> dict:
    return {
        "schema_version": "1.0",
        "change_id": CHANGE,
        "source_revision": "abc123",
        "run_at": "2026-11-19T00:00:00Z",
        "gates_file": {
            "path": "docs/architecture/quality-gates.json",
            "sha256": "deadbeef",
        },
        "independent": False,
        "verifier_identity": "",
        "builder_identity": "builder",
        "results": [
            {
                "stack_id": "app",
                "tool": "lint",
                "command": "ruff check .",
                "cwd": "app",
                "exit_code": exit_code,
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
        "verdict": "PASS" if exit_code == 0 else "FAIL",
    }


def review_text(
    static_section: bool = True,
    static_line: str = "| app | lint | `ruff check .` | exit 0 |",
    *,
    reviewer: str = "reviewer",
    builder: str | None = "builder",
    spec_body: str = "Reviewed against the Change spec.",
    extra_sections: str = "",
) -> str:
    lines = [
        "# Code Review Evidence",
        "",
        f"- Change ID: {CHANGE}",
        f"- Reviewer/tool: {reviewer}",
    ]
    if builder is not None:
        lines.append(f"- Builder identity: {builder}")
    lines.extend(
        [
            "- Review date/commit: abc123",
            "- Review conclusion: PASS",
            "- Findings: none",
            "",
            "## Findings by severity",
            "",
            "| Severity | File/line | Finding | Resolution/evidence | Status |",
            "|---|---|---|---|---|",
            "",
            "## Spec compliance, security, data consistency, failure paths",
            "",
            spec_body,
            "",
            "## Open-Source Implementation References",
            "",
            "| Repo / Example URL | Access Date | License | Implementation / Test Pattern Referenced | License & Contract Check |",
            "|---|---|---|---|---|",
            "| https://github.com/example/demo-impl | 2026-12-04 | MIT | Retry helper & table-driven unit tests | License compatible; within slice |",
            "",
        ]
    )
    if static_section:
        lines.extend(
            [
                "## Static analysis",
                "",
                "| Stack | Tool | Command | Exit |",
                "|---|---|---|---|",
                static_line,
                "",
            ]
        )
    if extra_sections:
        lines.append(extra_sections)
    return "\n".join(lines)


class CodeReviewStaticTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(dir=SCRIPTS)
        self.root = Path(self._tmp.name)
        self.evidence_dir = self.root / "openspec/changes" / CHANGE / "design" / "evidence"
        self.evidence_dir.mkdir(parents=True)

    def tearDown(self):
        self._tmp.cleanup()

    def write_gates(self) -> Path:
        path = self.root / "docs/architecture/quality-gates.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(make_gates(), ensure_ascii=False, indent=2), encoding="utf-8")
        (self.root / "app").mkdir(exist_ok=True)
        (self.root / "app/pyproject.toml").write_text("[tool.ruff]\n", encoding="utf-8")
        return path

    def write_review(
        self,
        static_section: bool = True,
        static_line: str = "| app | lint | `ruff check .` | exit 0 |",
        **kwargs,
    ) -> Path:
        path = self.evidence_dir / "code-review.md"
        path.write_text(review_text(static_section, static_line, **kwargs), encoding="utf-8")
        return path

    def write_static_evidence(self, exit_code: int = 0) -> Path:
        path = self.root / EVIDENCE_REL
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(make_static_evidence(exit_code), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return path

    def run_checker(self, root: Path | None = None, strict: bool = False) -> subprocess.CompletedProcess:
        args = [
            sys.executable,
            str(CHECKER),
            "--change",
            CHANGE,
            "--root",
            str(root or self.root),
        ]
        if strict:
            args.append("--strict")
        return subprocess.run(
            args, capture_output=True, text=True, encoding="utf-8", cwd=str(REPO_ROOT)
        )

    def assert_fails(self, result: subprocess.CompletedProcess, *needles: str) -> None:
        output = result.stdout + result.stderr
        self.assertEqual(1, result.returncode, output)
        for needle in needles:
            self.assertIn(needle.lower(), output.lower())

    def test_passing_fixture_returns_zero(self):
        self.write_gates()
        self.write_review()
        self.write_static_evidence()

        result = self.run_checker()

        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertIn("Code review check passed", result.stdout)

    def test_missing_static_section_allowed_when_machine_evidence_passes(self):
        # Unified governance: prose ## Static analysis is opt-in, while static-analysis.json remains HARD.
        self.write_gates()
        self.write_review(static_section=False)
        self.write_static_evidence()

        result = self.run_checker()

        self.assertEqual(0, result.returncode, result.stdout + result.stderr)

    def test_nonzero_evidence_exit_code_fails(self):
        self.write_gates()
        self.write_review()
        self.write_static_evidence(exit_code=3)

        result = self.run_checker()

        self.assert_fails(result, "exit")

    def test_section_line_reports_wrong_exit_fails(self):
        self.write_gates()
        self.write_review(static_line="| app | lint | `ruff check .` | exit 3 |")
        self.write_static_evidence()

        result = self.run_checker()

        self.assert_fails(result, "exit 0")

    def test_section_line_missing_tool_fails(self):
        self.write_gates()
        self.write_review(static_line="| app | typecheck | `mypy .` | exit 0 |")
        self.write_static_evidence()

        result = self.run_checker()

        self.assert_fails(result, "lint")

    def test_nested_ids_do_not_satisfy_shorter_gate(self):
        # `app-web`/`lint-strict` must not satisfy the blocking `app`/`lint` gate.
        self.write_gates()
        self.write_review(static_line="| app-web | lint-strict | `ruff check .` | exit 0 |")
        self.write_static_evidence()

        result = self.run_checker()

        self.assert_fails(result, "app", "lint", "exit 0")

    def test_missing_static_evidence_fails(self):
        self.write_gates()
        self.write_review()

        result = self.run_checker()

        self.assert_fails(result, "static-analysis.json")

    def test_gates_absent_keeps_legacy_behavior(self):
        # No docs/architecture/quality-gates.json: the Static analysis section is optional.
        self.write_review(static_section=False)

        result = self.run_checker()

        self.assertEqual(0, result.returncode, result.stdout + result.stderr)

    def test_chinese_project_root(self):
        chinese_root = self._tmp.name  # keep temp under scripts; use a non-ASCII subtree
        project = Path(chinese_root) / "项目"
        project.mkdir()
        self.root = project
        self.evidence_dir = project / "openspec/changes" / CHANGE / "design" / "evidence"
        self.evidence_dir.mkdir(parents=True)
        self.write_gates()
        self.write_review()
        self.write_static_evidence()

        result = self.run_checker(root=project)

        self.assertEqual(0, result.returncode, result.stdout + result.stderr)

    def test_opensource_references_gate(self):
        # Unified governance: omitting ## Open-Source Implementation References is opt-in (passes),
        # while writing it without URL or NONE+reason still fails strictly.
        base = review_text(static_section=False)
        no_oss = base.split("## Open-Source Implementation References")[0].strip() + "\n"
        (self.evidence_dir / "code-review.md").write_text(no_oss, encoding="utf-8")
        res_omitted = self.run_checker()
        self.assertEqual(0, res_omitted.returncode, res_omitted.stdout + res_omitted.stderr)

        # Missing URL without NONE fails
        (self.evidence_dir / "code-review.md").write_text(
            no_oss + "\n## Open-Source Implementation References\n\nChecked a repo name without URL.\n",
            encoding="utf-8",
        )
        self.assert_fails(self.run_checker(), "https?://")

        # Bare NONE without reason fails
        (self.evidence_dir / "code-review.md").write_text(
            no_oss + "\n## Open-Source Implementation References\n\nNONE\n",
            encoding="utf-8",
        )
        self.assert_fails(self.run_checker(), "without a reason")

        # Explicit NONE + reason passes
        (self.evidence_dir / "code-review.md").write_text(
            no_oss + "\n## Open-Source Implementation References\n\nNONE — trivial config wiring; searched GitHub with no matching reference needed.\n",
            encoding="utf-8",
        )
        result = self.run_checker()
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)

    def test_rejects_builder_self_review(self):
        # Case-insensitive match between Reviewer/tool and Builder identity fails
        self.write_review(static_section=False, reviewer="Alice", builder="alice")
        self.assert_fails(self.run_checker(), "builder")

        # Omitting Builder identity under --strict fails
        self.write_review(static_section=False, reviewer="reviewer", builder=None)
        self.assert_fails(self.run_checker(strict=True), "builder identity")

        # Omitting Builder identity without --strict and without static-analysis.json warns but passes
        result = self.run_checker(strict=False)
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertIn("WARN:", result.stdout)

        # Placeholder-only Spec compliance section fails
        self.write_review(static_section=False, reviewer="reviewer", builder="builder", spec_body="N/A")
        self.assert_fails(self.run_checker(), "spec compliance")

    def test_rejects_reviewer_matching_static_analysis_builder_identity(self):
        self.write_gates()
        self.write_static_evidence()  # builder_identity = "builder"

        # Reviewer matches static-analysis.json builder_identity (case-insensitive)
        self.write_review(reviewer="Builder", builder="other-builder")
        self.assert_fails(self.run_checker(), "static-analysis.json", "builder_identity")

        # Omitting Builder identity when static-analysis.json exists fails even without --strict
        self.write_review(reviewer="reviewer", builder=None)
        self.assert_fails(self.run_checker(), "builder identity")

    def test_ui_change_requires_passing_ui_wiring_check_and_reference(self):
        design_dir = self.root / "openspec/changes" / CHANGE / "design"
        (design_dir / "figma-audit.md").write_text(
            "# Figma Audit\n\n- Design source status: HTML-FIRST\n\n## PAGEs and Nodes\n\n- PAGE-001: Home\n",
            encoding="utf-8",
        )
        (design_dir / "ui-actions.csv").write_text(
            "page_id,element_id,element_type,action_type,route,operation_id,handler\n"
            "PAGE-001,btn-save,button,api,/api/save,saveItem,handleSave\n",
            encoding="utf-8",
        )
        (self.evidence_dir / "figma-layout-check.json").write_text(
            json.dumps(
                {
                    "change_id": CHANGE,
                    "result": "PASS",
                    "pages": [
                        {
                            "page_id": "PAGE-001",
                            "result": "PASS",
                            "missing_elements": [],
                            "max_delta_px": 0.0,
                            "tolerance_px": 2.0,
                            "element_count": 4,
                        }
                    ],
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        ui_section = (
            "## UI fidelity\n\n"
            "| PAGE | Design source reference | Assertion elements/max deviation | Layout evidence | Difference | Conclusion | Approver | Review method |\n"
            "|---|---|---|---|---|---|---|---|\n"
            "| PAGE-001 | `3:2` | `4 elements / 0.0px (tol 2px)` | `evidence/figma-layout-check.json` | None | PASS | — | machine evidence sign-off |\n"
        )

        # Missing ui-wiring-check.json fails
        self.write_review(static_section=False, extra_sections=ui_section)
        self.assert_fails(self.run_checker(), "ui-wiring-check.json")

        # FAIL verdict in ui-wiring-check.json fails
        wiring_path = self.evidence_dir / "ui-wiring-check.json"
        wiring_path.write_text(
            json.dumps({"change_id": CHANGE, "verdict": "FAIL"}, indent=2),
            encoding="utf-8",
        )
        self.assert_fails(self.run_checker(), "ui-wiring-check.json", "pass")

        # PASS verdict without reference in code-review.md fails
        wiring_path.write_text(
            json.dumps({"change_id": CHANGE, "verdict": "PASS"}, indent=2),
            encoding="utf-8",
        )
        self.assert_fails(self.run_checker(), "ui-wiring-check.json")

        # Mentioning ui-wiring-check.json ONLY inside a '>' template guidance blockquote must still fail
        self.write_review(
            static_section=False,
            spec_body="> Guidance: reference evidence/ui-wiring-check.json here.\n\nReviewed against the Change spec.",
            extra_sections=ui_section,
        )
        self.assert_fails(self.run_checker(), "ui-wiring-check.json")

        # PASS verdict with reference in code-review.md passes
        self.write_review(
            static_section=False,
            spec_body="Reviewed against the Change spec. Verified evidence/ui-wiring-check.json.",
            extra_sections=ui_section,
        )
        result = self.run_checker()
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)

    def test_affected_stack_test_and_smoke_evidence_required_while_unaffected_ignored(self):
        gates = make_gates()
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
                        "configs": ["eslint.config.js"],
                    }
                ],
                "test": {
                    "command": "npx vitest run",
                    "report_format": "vitest-json",
                    "report_glob": "web/reports/vitest.json",
                },
                "smoke": {
                    "command": "npm run smoke",
                },
            }
        )
        gates_path = self.root / "docs/architecture/quality-gates.json"
        gates_path.parent.mkdir(parents=True, exist_ok=True)
        gates_path.write_text(json.dumps(gates, indent=2), encoding="utf-8")

        static_ev = make_static_evidence()
        static_ev["results"].append(
            {
                "stack_id": "web",
                "tool": "eslint",
                "command": "npx eslint .",
                "cwd": "web",
                "exit_code": 0,
                "timed_out": False,
                "log": f"openspec/changes/{CHANGE}/design/evidence/static-analysis-logs/web-eslint.log",
                "configs": [{"path": "eslint.config.js", "sha256": "deadbeef"}],
                "mode": "blocking",
            }
        )
        (self.root / EVIDENCE_REL).write_text(json.dumps(static_ev, indent=2), encoding="utf-8")

        static_lines = (
            "| app | lint | `ruff check .` | exit 0 |\n"
            "| web | eslint | `npx eslint .` | exit 0 |"
        )

        # Only `app` (no test.report_format, no smoke) is affected; `web` is unaffected -> passes without test/smoke evidence
        diff_path = self.evidence_dir / "implementation-diff.json"
        diff_path.write_text(
            json.dumps({"changed_paths": ["app/main.py"]}, indent=2),
            encoding="utf-8",
        )
        self.write_review(static_line=static_lines)
        result = self.run_checker()
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)

        # Now `web` is affected -> missing test-execution-check.json and smoke-check.json must fail
        diff_path.write_text(
            json.dumps({"changed_paths": ["web/src/App.vue"]}, indent=2),
            encoding="utf-8",
        )
        self.assert_fails(self.run_checker(), "test-execution-check.json", "smoke-check.json")

        # Non-PASS test-execution-check.json fails even when smoke-check.json passes and both are referenced
        (self.evidence_dir / "test-execution-check.json").write_text(
            json.dumps({"change_id": CHANGE, "verdict": "FAIL"}, indent=2),
            encoding="utf-8",
        )
        (self.evidence_dir / "smoke-check.json").write_text(
            json.dumps({"change_id": CHANGE, "verdict": "PASS"}, indent=2),
            encoding="utf-8",
        )
        self.write_review(
            static_line=static_lines,
            spec_body="Verified evidence/test-execution-check.json and evidence/smoke-check.json.",
        )
        self.assert_fails(self.run_checker(), "test-execution-check.json", "pass")

        # Both PASS and referenced -> passes
        (self.evidence_dir / "test-execution-check.json").write_text(
            json.dumps({"change_id": CHANGE, "verdict": "PASS"}, indent=2),
            encoding="utf-8",
        )
        result = self.run_checker()
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)

    def test_protected_openapi_requires_session_lifecycle_walkthrough(self) -> None:
        openapi_path = self.root / "openspec/changes" / CHANGE / "api/openapi.yaml"
        openapi_path.parent.mkdir(parents=True, exist_ok=True)
        openapi_path.write_text(
            "openapi: 3.0.3\npaths:\n  /api/members:\n    get:\n      operationId: member.list\n      x-permission: member:read\n",
            encoding="utf-8",
        )
        self.write_review(spec_body="Reviewed fields and error handling.")
        self.assert_fails(self.run_checker(), "session state & token lifecycle")

        self.write_review(
            spec_body=(
                "Reviewed fields, zero empty catch, and Session State & Token Lifecycle: "
                "login stores account token, activate replaces it with identity token, "
                "and unactivated calls receive IDENTITY_REQUIRED."
            )
        )
        result = self.run_checker()
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)

    def test_journey_test_cases_requires_session_lifecycle_walkthrough(self) -> None:
        tc_path = self.root / "openspec/changes" / CHANGE / "design/test-cases.csv"
        tc_path.write_text(
            "test_id,level,ac_ids,status\nTEST-001,journey,AC-001,planned\n",
            encoding="utf-8",
        )
        self.write_review(spec_body="Reviewed fields and error handling.")
        self.assert_fails(self.run_checker(), "session state & token lifecycle")

        self.write_review(
            spec_body="会话状态与令牌生命周期走查：登录→激活身份替换 token→访问受保护页成功，未激活拦截正常。"
        )
        result = self.run_checker()
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)

    def test_camelcase_pending_identifier_allowed_while_standalone_pending_fails(self) -> None:
        self.write_review(
            spec_body="Verified AccountService.findPendingInvitationsByMobile auto-binds invitations."
        )
        result = self.run_checker()
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)

        self.write_review(
            spec_body="Remaining item: PENDING confirmation from owner."
        )
        self.assert_fails(self.run_checker(), "unresolved marker remains: PENDING")


if __name__ == "__main__":
    unittest.main(verbosity=2)
