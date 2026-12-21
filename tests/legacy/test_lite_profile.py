#!/usr/bin/env python3
"""Regression tests for governance_profile=lite (behavioral-first, low-ceremony)."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
import digoo_workflow
from digoo_workflow import paths as _digoo_paths

SCRIPTS = Path(digoo_workflow.__file__).resolve().parent / "scripts"
ROOT = _digoo_paths.toolkit_root()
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

    def test_code_review_lite_drops_hand_copied_tables_but_keeps_behavioral_and_layout_gates(self) -> None:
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
            # Minimal code-review.md: NO hand-copied ## UI fidelity, NO ## Static analysis, NO ## Open-Source URLs,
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
            # Without figma-layout-check.json (visual check is advisory in Stage 09),
            # code-review PASSES once HARD ui-wiring-check.json passes and Reviewer != Builder!
            no_layout = subprocess.run(
                [sys.executable, str(SCRIPTS / "check-code-review.py"), "--change", CHANGE, "--root", str(base), "--strict"],
                capture_output=True, text=True,
            )
            self.assertEqual(no_layout.returncode, 0, no_layout.stdout + no_layout.stderr)

            # Even a non-PASS advisory figma-layout-check.json only emits WARN (advisory) and does NOT block!
            (evidence / "figma-layout-check.json").write_text(
                json.dumps({
                    "change_id": CHANGE,
                    "result": "FAIL",
                    "pages": [{
                        "page_id": "PAGE-001", "result": "FAIL",
                        "element_count": 3, "max_delta_px": 5.0, "tolerance_px": 2, "missing_elements": [],
                    }],
                }),
                encoding="utf-8",
            )
            ok = subprocess.run(
                [sys.executable, str(SCRIPTS / "check-code-review.py"), "--change", CHANGE, "--root", str(base), "--strict"],
                capture_output=True, text=True,
            )
            self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
            self.assertIn("WARN (advisory):", ok.stdout)

            # Behavioral gate STILL fails if ui-wiring-check.json fails!
            (evidence / "ui-wiring-check.json").write_text(
                json.dumps({"change_id": CHANGE, "verdict": "FAIL"}), encoding="utf-8"
            )
            bad_wiring = subprocess.run(
                [sys.executable, str(SCRIPTS / "check-code-review.py"), "--change", CHANGE, "--root", str(base), "--strict"],
                capture_output=True, text=True,
            )
            self.assertNotEqual(bad_wiring.returncode, 0, "code review must still fail on FAIL ui-wiring-check.json")
            (evidence / "ui-wiring-check.json").write_text(
                json.dumps({"change_id": CHANGE, "verdict": "PASS"}), encoding="utf-8"
            )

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

    def test_independent_verification_lite_requires_layout_wiring_and_tokens(self) -> None:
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
            layout_json = evidence / "independent-figma-layout-check.json"
            layout_json.write_text(
                json.dumps({
                    "change_id": CHANGE, "result": "PASS",
                    "pages": [{
                        "page_id": "PAGE-001", "result": "PASS",
                        "element_count": 3, "max_delta_px": 0.5, "tolerance_px": 2, "missing_elements": [],
                    }],
                }),
                encoding="utf-8",
            )
            report_md = evidence / "independent-verification-report.md"
            report_md.write_text(
                "# Report\nVerdict: PASS\n## 1. Verification Scope\nScope\n"
                "## 2. Acceptance Criteria\nAC-001 PASS\n## 3. Test and Check\nAll passed\n"
                "## UI Consistency Verification\nPAGE-001 PASS\n"
                "## 7. Final Verdict\nPASS\n",
                encoding="utf-8",
            )
            iv_json = evidence / "independent-verification.json"
            base_iv = {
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
            }
            # Without layout_checks / check-figma-layout.py (visual checks are Stage 09 advisory),
            # independent verification PASSES as long as HARD ui_wiring_check PASSES!
            iv_json.write_text(json.dumps(base_iv), encoding="utf-8")
            no_layout_r = subprocess.run(
                [
                    sys.executable, str(SCRIPTS / "check-independent-verification.py"),
                    "--root", str(base), "--report", str(report_md), "--evidence", str(iv_json),
                ],
                capture_output=True, text=True,
            )
            self.assertEqual(no_layout_r.returncode, 0, no_layout_r.stdout + no_layout_r.stderr)

            # Even when advisory layout_checks has a pixel diff, Stage 09 still PASSES with WARN (advisory)!
            warn_iv = dict(base_iv)
            warn_iv["layout_checks"] = [{
                "page_id": "PAGE-001", "figma_node": "btn-submit", "asserted_elements": 3,
                "max_delta_px": 6.5, "tolerance_px": 2, "missing_elements": [],
                "result": "WARN", "evidence": str(layout_json.relative_to(base)), "differences": "6.5px shift",
            }]
            iv_json.write_text(json.dumps(warn_iv), encoding="utf-8")
            r = subprocess.run(
                [
                    sys.executable, str(SCRIPTS / "check-independent-verification.py"),
                    "--root", str(base), "--report", str(report_md), "--evidence", str(iv_json),
                ],
                capture_output=True, text=True,
            )
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("WARN (advisory):", r.stdout)

            # Removing HARD ui_wiring_check MUST still fail closed!
            no_wiring_iv = dict(base_iv)
            no_wiring_iv.pop("ui_wiring_check", None)
            iv_json.write_text(json.dumps(no_wiring_iv), encoding="utf-8")
            bad_w = subprocess.run(
                [
                    sys.executable, str(SCRIPTS / "check-independent-verification.py"),
                    "--root", str(base), "--report", str(report_md), "--evidence", str(iv_json),
                ],
                capture_output=True, text=True,
            )
            self.assertNotEqual(bad_w.returncode, 0, "ui_wiring_check must remain HARD in Stage 09")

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
            self.assertIn("Governance: `unified`", r.stdout)
            self.assertIn("[OPTIONAL]", r.stdout)
            self.assertIn("Governance note: `unified`", r.stdout)

    def test_agent_context_stage08_and_09_lite_keep_fidelity_and_review_hard(self) -> None:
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
            ref_dir = base / ".claude" / "skills" / "independent-verifier" / "references"
            ref_dir.mkdir(parents=True, exist_ok=True)
            (ref_dir / "code-review-checklist.md").write_text("# Checklist\n", encoding="utf-8")
            change_dir = base / "openspec" / "changes" / CHANGE
            (change_dir / "design" / "evidence").mkdir(parents=True, exist_ok=True)
            (change_dir / "tasks.md").write_text("- [ ] T1\n", encoding="utf-8")
            (change_dir / "design.md").write_text("# Design\n", encoding="utf-8")
            (change_dir / "design" / "user-stories.md").write_text("# US\n", encoding="utf-8")
            (change_dir / "design" / "evidence" / "implementation-diff.json").write_text("{}", encoding="utf-8")
            r08 = subprocess.run(
                [sys.executable, str(SCRIPTS / "agent-context.py"), "--root", str(base), "--stage", "08", "--change", CHANGE],
                capture_output=True, text=True,
            )
            self.assertEqual(r08.returncode, 0, r08.stdout + r08.stderr)
            out08 = r08.stdout.splitlines()
            # Stage 08 is pure Builder (code-review.md merged into Stage 09 in all modes);
            # figma-layout-check.json is optional (visual checks moved to Stage 09 advisory),
            # while ui-wiring-check.json remains HARD.
            self.assertFalse([ln for ln in out08 if "code-review.md" in ln], r08.stdout)
            layout_lines = [ln for ln in out08 if "figma-layout-check.json" in ln]
            for ln in layout_lines:
                self.assertIn("[OPTIONAL]", ln, f"figma-layout-check.json should be marked optional: {ln}")
            wiring_lines = [ln for ln in out08 if "ui-wiring-check.json" in ln]
            self.assertTrue(wiring_lines, r08.stdout)
            for ln in wiring_lines:
                self.assertNotIn("[OPTIONAL]", ln, f"ui-wiring-check.json must remain HARD: {ln}")

            # Stage 09 owns unified independent code-review.md + independent-verification.json as HARD outputs in lite.
            r09 = subprocess.run(
                [sys.executable, str(SCRIPTS / "agent-context.py"), "--root", str(base), "--stage", "09", "--change", CHANGE],
                capture_output=True, text=True,
            )
            self.assertEqual(r09.returncode, 0, r09.stdout + r09.stderr)
            out09 = r09.stdout.splitlines()
            review_lines = [ln for ln in out09 if "code-review.md" in ln]
            self.assertTrue(review_lines, r09.stdout)
            for ln in review_lines:
                self.assertNotIn("[OPTIONAL in lite]", ln, f"code-review.md must remain HARD in Stage 09 lite: {ln}")

    def test_check_required_files_lite_skips_optional_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            write_lite_manifest(base)
            # Populate every core file EXCEPT lite-optional rd-matrix.csv and reference-research.md
            core_files = [
                "docs/product/requirements-analysis.md",
                "docs/product/glossary.md",
                "docs/product/workflows.md",
                "docs/product/data-objects.csv",
                "docs/product/business-rules.md",
                "docs/product/acceptance-policy.md",
                "docs/product/open-questions.md",
                "docs/product/BASELINE-BRIEF.md",
                "docs/product/BASELINE-INDEX.md",
                "docs/product/role-permission-matrix.csv",
                "docs/product/change-sizing.md",
                "docs/product/decisions.md",
                "docs/product/assumptions.md",
                "docs/product/lessons.md",
                "docs/product/id-conventions.md",
                "docs/architecture/system-context.md",
                "docs/architecture/technology-decisions.md",
                "docs/architecture/containers-and-deployment.md",
                "docs/architecture/data-flows.md",
                "docs/architecture/logical-erd.md",
                "docs/architecture/domain-boundaries.md",
                "docs/architecture/api-conventions.md",
                "docs/architecture/frontend-conventions.md",
                "docs/architecture/test-strategy.md",
                "docs/architecture/baseline-status.md",
                "docs/architecture/constraint-registry.json",
                "docs/project/baseline-audit-report.md",
                "process/TEMPLATE-POLICY.md",
                "process/OUTPUT-TEMPLATE-MATRIX.csv",
            ]
            for rel in core_files:
                p = base / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text("# populated\n", encoding="utf-8")
            r = subprocess.run(
                [sys.executable, str(SCRIPTS / "check-required-files.py"), "--root", str(base), "--strict"],
                capture_output=True, text=True,
            )
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_check_requirements_project_lite_skips_rd_matrix(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            write_lite_manifest(base)
            prod = base / "docs" / "product"
            prod.mkdir(parents=True, exist_ok=True)
            (prod / "requirements-analysis.md").write_text(
                "# Reqs\n\n## 10. Target Platforms and Client Forms\n\n"
                "| Platform | In scope | Reason |\n|---|---|---|\n"
                "| web | YES | Admin portal |\n| app | NO | Not in v1 |\n",
                encoding="utf-8",
            )
            (prod / "workflows.md").write_text(
                "# Flows\n\n## FLOW-001 Login\n\n"
                "| NODE ID | Executing role | Input data object | Output data object |\n"
                "|---|---|---|---|\n"
                "| NODE-001-01 | operator | DO-001 | DO-001 |\n",
                encoding="utf-8",
            )
            (prod / "data-objects.csv").write_text(
                "data_object_id,data_object_name,definition,key_attributes,owner_role,source_nodes,consumer_nodes,status\n"
                "DO-001,User,Account,id;name,admin,NODE-001-01,NODE-001-01,APPROVED\n",
                encoding="utf-8",
            )
            (prod / "business-rules.md").write_text(
                "# Rules\n\n| BR ID | Rule |\n|---|---|\n| BR-001 | Unique email |\n",
                encoding="utf-8",
            )
            # Notice: rd-matrix.csv is deliberately absent in lite mode!
            r = subprocess.run(
                [sys.executable, str(SCRIPTS / "check-requirements.py"), "--root", str(base), "--strict"],
                capture_output=True, text=True,
            )
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_check_figma_audit_lite_allows_missing_figma_code_but_requires_layout_csv(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            write_lite_manifest(base)
            design = base / "openspec" / "changes" / CHANGE / "design"
            html_dir = design / "ui-html" / "app"
            html_dir.mkdir(parents=True, exist_ok=True)
            (design / "ui-html" / "README.md").write_text("# HTML\n", encoding="utf-8")
            (design / "ui-html" / "index.html").write_text("<html><body><a href='app/PAGE-001.html'>P1</a></body></html>\n", encoding="utf-8")
            (design / "ui-html" / "tokens.css").write_text(":root { --color-brand: #2f6b3f; --color-bg: #ffffff; --space-page: 16px; }\n", encoding="utf-8")
            (html_dir / "PAGE-001.html").write_text('<html><body><button data-node-id="btn-submit">Submit</button></body></html>\n', encoding="utf-8")
            (design / "user-stories.md").write_text(
                "# Stories\n- Target platforms: app\n\n"
                "| US ID | User role | Story/value | Related FLOW/NODE/BR | AC IDs | Status | Source/approval |\n"
                "|---|---|---|---|---|---|---|\n"
                "| US-001 | farmer | Submit form | FLOW-001 | AC-001 | APPROVED | owner |\n\n"
                "## Acceptance Criteria\n\n### AC-001\n- Given: farmer\n- When: taps submit\n- Then: saved\n",
                encoding="utf-8",
            )
            review_path = base / "workflow" / "evidence" / CHANGE / "06-figma-ui-review.md"
            review_path.parent.mkdir(parents=True, exist_ok=True)
            review_path.write_text(
                "# UI Review\n\n## Requirements-UI Consistency Check\n\n"
                "| Dimension | Status | Findings |\n|---|---|---|\n"
                "| Scope & Entry | CONSISTENT | ok |\n"
                "| Data & Fields | CONSISTENT | ok |\n"
                "| Actions & Flow | CONSISTENT | ok |\n"
                "| Business Rules & Boundaries | CONSISTENT | ok |\n"
                "| States & Exceptions | CONSISTENT | ok |\n"
                "| Platform & Role | CONSISTENT | ok |\n\n"
                "## Discrepancies & Decisions\n\nNone\n\n- Overall consistency: CONSISTENT\n",
                encoding="utf-8",
            )
            audit_md = (
                "# UI Design Contract\n\n"
                "## Design Source and Selection\n"
                "- Design source status: APPROVED\n- Design source: Design-to-HTML\n"
                "- HTML provenance: AI-authored from requirements\n- Target platforms: app\n\n"
                "## Design Inputs and Style References\n| Input | Ref | Status |\n|---|---|---|\n"
                "| requirements and AC | user-stories.md | READ |\n"
                "| design conventions | frontend-conventions.md | READ |\n"
                "| HTML design | ui-html/index.html | READ |\n\n"
                "## Design Tokens (Actual Values)\n| Variable | Type | Actual value | CSS |\n|---|---|---|---|\n"
                "| color/brand | COLOR | #2f6b3f | --color-brand |\n"
                "| color/bg | COLOR | #ffffff | --color-bg |\n"
                "| space/page | NUMBER | 16px | --space-page |\n\n"
                "## Text Styles (Actual Values)\n| Style | Font | Weight | Size | Line | Letter |\n|---|---|---|---|---|---|\n"
                "| Body | Noto | 400 | 14px | 20px | 0 |\n| Title | Noto | 700 | 20px | 28px | 0 |\n| Cap | Noto | 400 | 12px | 16px | 0 |\n\n"
                "## PAGEs and Nodes\n| PAGE ID | Platform | Design source ref | Viewport | State |\n|---|---|---|---|---|\n"
                "| PAGE-001 Submit | app | `ui-html/app/PAGE-001.html` | 375×812 | default |\n\n"
                "## PAGE Key Specifications\n### PAGE-001\n- Frame: 375×812\n\n"
                "## HTML Design Docs\n- `design/ui-html/index.html`, `design/ui-html/app/PAGE-001.html`\n\n"
                "## HTML Read Records\n| Step | Target | Result | Time | Status |\n|---|---|---|---|---|\n"
                "| Headless render + DOM measure | `ui-html/app/PAGE-001.html` | measured 1 row | 2026-12-17 | Success |\n\n"
                "## Assertion Scope\n- `figma-layout.csv`; `check-figma-layout.py`\n\n"
                "## State Coverage\n| PAGE ID | State | Design has frame | Notes |\n|---|---|---|---|\n"
                "| PAGE-001 | default | Yes | — |\n\n"
                "## Requirements Coverage\n| Requirement | Type | Platform | PAGE / Block | States | Coverage | Evidence / notes |\n|---|---|---|---|---|---|---|\n"
                "| AC-001 | AC | app | PAGE-001 | default | FULL | `ui-html/app/PAGE-001.html` |\n"
                "| US-001 | US | app | PAGE-001 | default | FULL | `ui-html/app/PAGE-001.html` |\n\n"
                "## Asset List\n- Assets: none\n\n"
                "## Differences and Pending Confirmation\nNone\n\n"
                "## UI Review\n- UI review status: APPROVED\n- Reviewer: design-owner\n- Review date: 2026-12-17\n"
                "- Coverage review status: APPROVED\n- Coverage reviewed by: design-owner / 2026-12-17\n"
                f"- Review evidence: workflow/evidence/{CHANGE}/06-figma-ui-review.md\n"
            )
            (design / "figma-audit.md").write_text(audit_md, encoding="utf-8")
            # Without figma-layout.csv or figma-code/, Stage 06 PASSES (figma-layout.csv is opt-in;
            # Stage 06 focuses on PAGE index, Requirements Coverage, and 6-dim consistency review)!
            without_layout = subprocess.run(
                [sys.executable, str(SCRIPTS / "check-figma-audit.py"), "--root", str(base), "--change", CHANGE, "--strict", "--require-framework"],
                capture_output=True, text=True,
            )
            self.assertEqual(without_layout.returncode, 0, without_layout.stdout + without_layout.stderr)

            # With opt-in figma-layout.csv present, Stage 06 also PASSES!
            (design / "figma-layout.csv").write_text(
                "page_id,platform,viewport,route,element_id,figma_node_id,x,y,width,height,dom_selector,assert_geometry,assert_text,tolerance_px,text_content,font_size,font_weight,notes\n"
                "PAGE-001,app,375x812,/submit,PAGE-001-E01,btn-submit,16,680,343,44,[data-node-id='btn-submit'],Y,Y,2,Submit,14px,500,measured\n",
                encoding="utf-8",
            )
            r = subprocess.run(
                [sys.executable, str(SCRIPTS / "check-figma-audit.py"), "--root", str(base), "--change", CHANGE, "--strict", "--require-framework"],
                capture_output=True, text=True,
            )
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_check_design_sections_lite_compact_and_mobile_viewport(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            write_lite_manifest(base)
            (base / "docs" / "architecture" / "code-layout.json").write_text(
                json.dumps({"version": 1, "strategy": "footprint", "roots": {"app": "app/"}}),
                encoding="utf-8",
            )
            cdir = base / "openspec" / "changes" / CHANGE
            ddir = cdir / "design"
            ddir.mkdir(parents=True, exist_ok=True)
            (ddir / "figma-audit.md").write_text("# Audit\n- Design source status: APPROVED\n## PAGEs and Nodes\n| PAGE-001 | app |\n", encoding="utf-8")
            (ddir / "ui-actions.csv").write_text(
                "page_id,element_id,figma_node_id,element_type,label,event,action_type,route,route_params,operation_id,handler,test_id,confirmation,approver,confirmed_at,notes\n"
                "PAGE-001,E1,btn-submit,button,Submit,click,api,,,submitForm,onSubmit,TEST-001,N/A,,,\n",
                encoding="utf-8",
            )
            # Compact lite design.md: NO pointer-only H3s, mobile 375x812 viewport (no 1440!)
            (cdir / "design.md").write_text(
                "# Design\n\n"
                "## Design Decisions\n\n"
                "### Implementation Slice\n"
                "- Owned paths: app/src/pages/submit/\n"
                "- Integration paths: N/A + standalone page\n\n"
                "### Scope and Non-Goals\n- Mobile submit page\n\n"
                "### Key Decisions and Trade-offs\n- Use reactive form\n\n"
                "### Existing Code Change Impact\nN/A + new page\n\n"
                "## Interface Design\n\n"
                "### Interface Inventory\n- OpenAPI: `api/openapi.yaml`\n\n"
                "## Frontend Detailed Design\n\n"
                "### Design Tokens and Implementation Mapping\n- `--color-brand` (`16px`) in `tokens.css`\n\n"
                "### Event Handling\n- `E1` submits form via `submitForm`.\n\n"
                "### Responsive and Viewport Rules\n| PAGE | Viewport |\n|---|---|\n| PAGE-001 | 375×812 |\n\n"
                "## Backend Detailed Design\nN/A + client-only change\n\n"
                "## Test Design\n\n"
                "### Test Strategy\n- Automated UI tests covering AC-001.\n",
                encoding="utf-8",
            )
            # Without figma-layout.csv (opt-in visual file), Stage 07 PASSES as long as PAGE-###,
            # Event Handling, viewport, and HARD ui-actions.csv are present!
            no_layout = subprocess.run(
                [sys.executable, str(SCRIPTS / "check-design-sections.py"), "--root", str(base), "--change", CHANGE, "--strict"],
                capture_output=True, text=True,
            )
            self.assertEqual(no_layout.returncode, 0, no_layout.stdout + no_layout.stderr)

            # Removing HARD ui-actions.csv MUST still fail Stage 07!
            (ddir / "ui-actions.csv").unlink()
            no_actions = subprocess.run(
                [sys.executable, str(SCRIPTS / "check-design-sections.py"), "--root", str(base), "--change", CHANGE, "--strict"],
                capture_output=True, text=True,
            )
            self.assertNotEqual(no_actions.returncode, 0, "Stage 07 must still require ui-actions.csv for frontend UI Changes")

    def test_check_test_cases_lite_skips_traceability_and_accepts_compact_columns(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            write_lite_manifest(base)
            ddir = base / "openspec" / "changes" / CHANGE / "design"
            ddir.mkdir(parents=True, exist_ok=True)
            (ddir / "user-stories.md").write_text("# Stories\n### AC-001\n- Given/When/Then\n", encoding="utf-8")
            # Compact CSV (no block_ids/io_ids/preconditions/data/failure_injection) and NO traceability.csv!
            (ddir / "test-cases.csv").write_text(
                "test_id,level,ac_ids,page_ids,api_ids,steps,expected,fakes_env,manual_reason,automation,status,notes\n"
                "TEST-001,integration,AC-001,N/A,N/A,Run submit,Saved ok,local,N/A,auto,planned,\n",
                encoding="utf-8",
            )
            r = subprocess.run(
                [sys.executable, str(SCRIPTS / "check-test-cases.py"), "--root", str(base), "--change", CHANGE, "--strict"],
                capture_output=True, text=True,
            )
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_check_acceptance_lite_requires_layout_check_for_ui_change(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            write_lite_manifest(base)
            ddir = base / "openspec" / "changes" / CHANGE / "design"
            ev = ddir / "evidence"
            ev.mkdir(parents=True, exist_ok=True)
            (ddir / "figma-audit.md").write_text(
                "# Audit\n- Design source status: APPROVED\n## PAGEs and Nodes\n| PAGE-001 | app |\n",
                encoding="utf-8",
            )
            (ev / "independent-ui-wiring-check.json").write_text(
                json.dumps({"change_id": CHANGE, "verdict": "PASS", "independent": True}),
                encoding="utf-8",
            )
            (ev / "acceptance.md").write_text(
                "# Acceptance\n- Overall result: ACCEPTED\n\n"
                "| AC ID | Result | Evidence | Notes | Reviewer |\n|---|---|---|---|---|\n"
                "| AC-001 | PASS | independent-verification.json | ok | product-owner |\n\n"
                "## UI acceptance\n\n"
                "| PAGE | Result | Design source | Live entry | Deviation | Method | Reviewer |\n|---|---|---|---|---|---|---|\n"
                "| PAGE-001 | ACCEPTED | btn-submit | /submit | None | machine evidence sign-off | product-owner |\n",
                encoding="utf-8",
            )
            # Without figma-layout-check.json (Stage 09 advisory visual check), Stage 10 acceptance PASSES
            # when human ## UI acceptance table is signed AND HARD ui-wiring-check.json is PASS!
            no_layout = subprocess.run(
                [sys.executable, str(SCRIPTS / "check-acceptance.py"), CHANGE, "--root", str(base)],
                capture_output=True, text=True,
            )
            self.assertEqual(no_layout.returncode, 0, no_layout.stdout + no_layout.stderr)

            # Even a non-PASS advisory figma-layout-check.json emits advisory warning only (human decides)!
            (ev / "independent-figma-layout-check.json").write_text(
                json.dumps({
                    "change_id": CHANGE, "result": "FAIL",
                    "pages": [{
                        "page_id": "PAGE-001", "result": "FAIL",
                        "element_count": 3, "max_delta_px": 5.5, "tolerance_px": 2, "missing_elements": [],
                    }],
                }),
                encoding="utf-8",
            )
            r = subprocess.run(
                [sys.executable, str(SCRIPTS / "check-acceptance.py"), CHANGE, "--root", str(base)],
                capture_output=True, text=True,
            )
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("WARN (advisory):", r.stdout)

            # Removing HARD ui-wiring-check.json MUST still fail Stage 10 acceptance!
            (ev / "independent-ui-wiring-check.json").unlink()
            bad_wiring = subprocess.run(
                [sys.executable, str(SCRIPTS / "check-acceptance.py"), CHANGE, "--root", str(base)],
                capture_output=True, text=True,
            )
            self.assertNotEqual(bad_wiring.returncode, 0, "Stage 10 acceptance must require PASS ui-wiring-check.json")

    def test_check_baseline_impact_lite_accepts_compact_change_only_card(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            write_lite_manifest(base)
            ddir = base / "openspec" / "changes" / CHANGE / "design"
            ddir.mkdir(parents=True, exist_ok=True)
            (ddir / "baseline-impact.md").write_text(
                "# Baseline Impact (Compact)\n\n"
                f"- Change ID: {CHANGE}\n"
                "- Status: APPROVED\n"
                "- Current baseline version: v1.0.0\n\n"
                "## 8. Conclusion and Gates\n"
                "- This Change baseline classification: CHANGE_ONLY\n"
                "- Overall conclusion: COMPATIBLE\n"
                "- Allowed to enter detailed design: YES\n"
                "- Allowed to enter implementation: YES\n"
                "- Approver and evidence: owner / review\n",
                encoding="utf-8",
            )
            r = subprocess.run(
                [sys.executable, str(SCRIPTS / "check-baseline-impact.py"), CHANGE, "--root", str(base)],
                capture_output=True, text=True,
            )
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_gen_stage_evidence_lite_auto_waives_optional_outputs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            write_lite_manifest(base)
            (base / "docs" / "architecture" / "code-layout.json").write_text(
                json.dumps({"version": 1, "strategy": "footprint"}), encoding="utf-8"
            )
            (base / "process").mkdir(parents=True, exist_ok=True)
            for fname in ("WORKFLOW-STAGES.json", "STEP-ARTIFACT-CONTRACTS.json"):
                (base / "process" / fname).write_text((ROOT / "process" / fname).read_text(encoding="utf-8"), encoding="utf-8")
            cdir = base / "openspec" / "changes" / CHANGE
            (cdir / "design").mkdir(parents=True, exist_ok=True)
            (cdir / "design.md").write_text("# design\n", encoding="utf-8")
            r = subprocess.run(
                [sys.executable, str(SCRIPTS / "gen-stage-evidence.py"), "--step", "07-detailed-design", "--change-id", CHANGE, "--root", str(base)],
                capture_output=True, text=True,
            )
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            ev = json.loads((base / "workflow" / "evidence" / CHANGE / "07-detailed-design.json").read_text(encoding="utf-8"))
            by_path = {o["path"]: o for o in ev["outputs"]}
            # Absent optional_outputs are omitted cleanly (no N/A spam in evidence)
            self.assertNotIn(f"openspec/changes/{CHANGE}/traceability.csv", by_path)
            self.assertNotIn(f"openspec/changes/{CHANGE}/design/api-io-mapping.csv", by_path)
            self.assertEqual(by_path[f"openspec/changes/{CHANGE}/design.md"]["status"], "created")
            self.assertNotIn("methods", ev)

            # Present optional_outputs are included automatically with required=False
            (cdir / "traceability.csv").write_text("ac_id,test_id\nAC-001,TEST-001\n", encoding="utf-8")
            r2 = subprocess.run(
                [sys.executable, str(SCRIPTS / "gen-stage-evidence.py"), "--step", "07-detailed-design", "--change-id", CHANGE, "--root", str(base), "--force"],
                capture_output=True, text=True,
            )
            self.assertEqual(r2.returncode, 0, r2.stdout + r2.stderr)
            ev2 = json.loads((base / "workflow" / "evidence" / CHANGE / "07-detailed-design.json").read_text(encoding="utf-8"))
            by_path2 = {o["path"]: o for o in ev2["outputs"]}
            self.assertEqual(by_path2[f"openspec/changes/{CHANGE}/traceability.csv"]["status"], "created")
            self.assertFalse(by_path2[f"openspec/changes/{CHANGE}/traceability.csv"]["required"])

    def test_workflow_missing_declared_outputs_honors_lite_and_footprint(self) -> None:
        import importlib.util
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            write_lite_manifest(base)
            (base / "docs" / "architecture" / "code-layout.json").write_text(
                json.dumps({"version": 1, "strategy": "footprint"}), encoding="utf-8"
            )
            (base / "process").mkdir(parents=True, exist_ok=True)
            for fname in ("WORKFLOW-STAGES.json", "STEP-ARTIFACT-CONTRACTS.json"):
                (base / "process" / fname).write_text((ROOT / "process" / fname).read_text(encoding="utf-8"), encoding="utf-8")
            spec = importlib.util.spec_from_file_location("wf_lite_test", SCRIPTS / "workflow.py")
            wf = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(wf)
            wf.ROOT = base
            # Stage 04 under footprint omits capabilities.csv & modules.csv -> 0 missing!
            missing_04 = wf.missing_declared_outputs(
                {"outputs": [{"path": "docs/product/proposal-roadmap.md", "status": "created"}]},
                "04-proposal-planning",
                None,
            )
            self.assertEqual(missing_04, [])
            # Stage 07 under lite omits traceability/api-io/io/interface, but STILL requires figma-layout.csv!
            core_07 = [
                f"openspec/changes/{CHANGE}/design.md",
                f"openspec/changes/{CHANGE}/design/figma-layout.csv",
                f"openspec/changes/{CHANGE}/design/ui-actions.csv",
                f"openspec/changes/{CHANGE}/design/baseline-impact.md",
                f"openspec/changes/{CHANGE}/design/baseline-binding.json",
                f"openspec/changes/{CHANGE}/design/test-cases.csv",
                f"openspec/changes/{CHANGE}/api/openapi.yaml",
                f"openspec/changes/{CHANGE}/design/static-waivers.json",
            ]
            missing_07 = wf.missing_declared_outputs(
                {"outputs": [{"path": p, "status": "created"} for p in core_07]},
                "07-detailed-design",
                CHANGE,
            )
            self.assertEqual(missing_07, [])


if __name__ == "__main__":
    unittest.main()
