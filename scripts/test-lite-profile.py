#!/usr/bin/env python3
"""Regression tests for governance_profile=lite (behavioral-first, low-ceremony)."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
ROOT = SCRIPTS.parent
CHANGE = "demo-lite"


def write_lite_manifest(base: Path) -> None:
    manifest = base / "docs" / "architecture" / "baseline-manifest.json"
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text(
        json.dumps({"schema_version": "1.0", "governance_profile": "lite"}),
        encoding="utf-8",
    )


class LiteProfileTests(unittest.TestCase):
    def test_ceremony_scripts_skip_cleanly_in_lite_mode(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            write_lite_manifest(base)
            r1 = subprocess.run(
                [sys.executable, str(SCRIPTS / "check-reference-research.py"), "--root", str(base), "--strict"],
                capture_output=True, text=True,
            )
            self.assertEqual(r1.returncode, 0, r1.stdout + r1.stderr)
            self.assertIn("REFERENCE_RESEARCH_SKIPPED", r1.stdout)

            r2 = subprocess.run(
                [
                    sys.executable, str(SCRIPTS / "check-method-evidence.py"),
                    "--root", str(base), "--step", "08-implementation-orchestrator",
                    "--evidence", "workflow/evidence/missing.json",
                ],
                capture_output=True, text=True,
            )
            self.assertEqual(r2.returncode, 0, r2.stdout + r2.stderr)
            self.assertIn("METHOD_EVIDENCE_SKIPPED", r2.stdout)

    def test_architecture_baseline_skips_oss_but_keeps_engineering_constraints(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            write_lite_manifest(base)
            arch = base / "docs" / "architecture"
            (arch / "technology-decisions.md").write_text(
                "# Tech\n\n## Existing System Secondary-Development Constraints\nN/A: greenfield project.\n\n"
                "## Third-Party Interface Dependency List\nNONE: no external third-party APIs.\n",
                encoding="utf-8",
            )
            (arch / "constraint-registry.json").write_text(
                json.dumps({"constraints": []}), encoding="utf-8"
            )
            r = subprocess.run(
                [sys.executable, str(SCRIPTS / "check-architecture-baseline.py"), "--root", str(base), "--strict"],
                capture_output=True, text=True,
            )
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_code_review_lite_drops_hand_copied_tables_but_keeps_behavioral_gates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            write_lite_manifest(base)
            design = base / "openspec" / "changes" / CHANGE / "design"
            evidence = design / "evidence"
            evidence.mkdir(parents=True, exist_ok=True)
            (design / "figma-audit.md").write_text(
                "# Audit\n- Design source status: HTML\n## PAGEs and Nodes\n- PAGE-001\n",
                encoding="utf-8",
            )
            (design / "ui-actions.csv").write_text(
                "page_id,element_id,figma_node_id,element_type,label,event,action_type,route,route_params,operation_id,handler,test_id,confirmation,approver,confirmed_at,notes\n"
                "PAGE-001,E1,n1,button,Load,click,api,,,listRoles,loadRoles,TEST-001,N/A,,,\n",
                encoding="utf-8",
            )
            (evidence / "ui-wiring-check.json").write_text(
                json.dumps({"change_id": CHANGE, "verdict": "PASS"}), encoding="utf-8"
            )
            # Minimal code-review.md: NO ## UI fidelity, NO ## Static analysis, NO ## Open-Source URLs,
            # but HAS distinct Reviewer != Builder and references ui-wiring-check.json.
            review_md = evidence / "code-review.md"
            review_md.write_text(
                f"# Code Review Evidence\n\n- Change ID: {CHANGE}\n"
                "- Reviewer/tool: independent-reviewer\n- Builder identity: builder-1\n"
                "- Review date/commit: abc123\n- Review conclusion: PASS\n- Findings: none\n\n"
                "## Findings by severity\n\n| Severity | File/line | Finding | Resolution/evidence | Status |\n|---|---|---|---|---|\n\n"
                "## Spec compliance, security, data consistency, failure paths\n\n"
                "Verified against spec and `evidence/ui-wiring-check.json`.\n",
                encoding="utf-8",
            )
            ok = subprocess.run(
                [sys.executable, str(SCRIPTS / "check-code-review.py"), "--change", CHANGE, "--root", str(base), "--strict"],
                capture_output=True, text=True,
            )
            self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)

            # Behavioral gate STILL fails in lite mode if Builder self-reviews!
            review_md.write_text(
                review_md.read_text(encoding="utf-8").replace("independent-reviewer", "builder-1"),
                encoding="utf-8",
            )
            bad = subprocess.run(
                [sys.executable, str(SCRIPTS / "check-code-review.py"), "--change", CHANGE, "--root", str(base), "--strict"],
                capture_output=True, text=True,
            )
            self.assertNotEqual(bad.returncode, 0, "lite mode must still block Builder self-review")

    def test_independent_verification_lite_drops_pixel_layout_but_keeps_wiring_and_tokens(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            write_lite_manifest(base)
            design = base / "openspec" / "changes" / CHANGE / "design"
            evidence = design / "evidence"
            evidence.mkdir(parents=True, exist_ok=True)
            (design / "figma-audit.md").write_text(
                "# Audit\n- Design source status: HTML\n## PAGEs and Nodes\n- PAGE-001\n",
                encoding="utf-8",
            )
            (design / "ui-actions.csv").write_text(
                "page_id,element_id,figma_node_id,element_type,label,event,action_type,route,route_params,operation_id,handler,test_id,confirmation,approver,confirmed_at,notes\n"
                "PAGE-001,E1,n1,button,Load,click,api,,,listRoles,loadRoles,TEST-001,N/A,,,\n",
                encoding="utf-8",
            )
            log_file = evidence / "run.log"
            log_file.write_text("ok\n", encoding="utf-8")
            wiring_json = evidence / "independent-ui-wiring-check.json"
            wiring_json.write_text(
                json.dumps({
                    "change_id": CHANGE, "independent": True, "verdict": "PASS",
                    "verifier_identity": "verifier-1", "builder_identity": "builder-1",
                }),
                encoding="utf-8",
            )
            report_md = evidence / "independent-verification-report.md"
            report_md.write_text(
                "# Report\nVerdict: PASS\n## 1. Verification Scope\nScope\n"
                "## 2. Acceptance Criteria\nAC-001 PASS\n## 3. Test and Check\nAll passed\n"
                "## 7. Final Verdict\nPASS\n",
                encoding="utf-8",
            )
            iv_json = evidence / "independent-verification.json"
            iv_json.write_text(
                json.dumps({
                    "change_id": CHANGE, "verdict": "PASS", "source_revision": "abc123",
                    "revision_stable": True, "read_only": True,
                    "verifier_identity": "verifier-1", "builder_identity": "builder-1",
                    "acceptance_checks": [{"id": "AC-001", "result": "PASS", "evidence": "verified"}],
                    "test_runs": [
                        {"command": "python scripts/check-ui-wiring.py --independent", "exit_code": 0, "log": str(log_file.relative_to(base))},
                        {"command": "python scripts/check-design-tokens.py", "exit_code": 0, "log": str(log_file.relative_to(base))},
                    ],
                    "ui_wiring_check": {
                        "evidence": str(wiring_json.relative_to(base)),
                        "result": "PASS",
                        "verifier_identity": "verifier-1",
                        "builder_identity": "builder-1",
                    },
                    "findings": [],
                }),
                encoding="utf-8",
            )
            r = subprocess.run(
                [
                    sys.executable, str(SCRIPTS / "check-independent-verification.py"),
                    "--root", str(base), "--report", str(report_md), "--evidence", str(iv_json),
                ],
                capture_output=True, text=True,
            )
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_agent_context_annotates_lite_optional_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            write_lite_manifest(base)
            (base / "process").mkdir(parents=True, exist_ok=True)
            (base / "process" / "STEP-ARTIFACT-CONTRACTS.json").write_text(
                (ROOT / "process" / "STEP-ARTIFACT-CONTRACTS.json").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            for rel in (
                f"openspec/changes/{CHANGE}/proposal.md",
                f"openspec/changes/{CHANGE}/design/baseline-impact.md",
                f"openspec/changes/{CHANGE}/design/figma-audit.md",
                "docs/architecture/technology-decisions.md",
                "docs/architecture/baseline-status.md",
                "docs/product/BASELINE-BRIEF.md",
            ):
                p = base / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text("# stub\n", encoding="utf-8")
            r = subprocess.run(
                [sys.executable, str(SCRIPTS / "agent-context.py"), "--root", str(base), "--stage", "07", "--change", CHANGE],
                capture_output=True, text=True,
            )
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("Governance profile: `lite`", r.stdout)
            self.assertIn("[OPTIONAL in lite]", r.stdout)
            self.assertIn("Profile note: `governance_profile=lite`", r.stdout)

    def test_agent_context_stage08_lite_does_not_mark_code_review_optional(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            write_lite_manifest(base)
            (base / "process").mkdir(parents=True, exist_ok=True)
            (base / "process" / "STEP-ARTIFACT-CONTRACTS.json").write_text(
                (ROOT / "process" / "STEP-ARTIFACT-CONTRACTS.json").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            (base / "scripts").mkdir(parents=True, exist_ok=True)
            (base / "scripts" / "code-context.py").write_text("# stub\n", encoding="utf-8")
            change_dir = base / "openspec" / "changes" / CHANGE
            change_dir.mkdir(parents=True, exist_ok=True)
            (change_dir / "tasks.md").write_text("- [ ] T1\n", encoding="utf-8")
            (change_dir / "design.md").write_text("# Design\n", encoding="utf-8")
            r = subprocess.run(
                [sys.executable, str(SCRIPTS / "agent-context.py"), "--root", str(base), "--stage", "08", "--change", CHANGE],
                capture_output=True, text=True,
            )
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            out_lines = r.stdout.splitlines()
            review_lines = [ln for ln in out_lines if "code-review.md" in ln]
            self.assertTrue(review_lines, r.stdout)
            for ln in review_lines:
                self.assertNotIn("[OPTIONAL in lite]", ln, f"code-review.md must remain HARD in lite: {ln}")
            layout_lines = [ln for ln in out_lines if "figma-layout-check.json" in ln]
            self.assertTrue(any("[OPTIONAL in lite]" in ln for ln in layout_lines), r.stdout)


if __name__ == "__main__":
    unittest.main()
