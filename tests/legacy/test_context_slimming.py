#!/usr/bin/env python3
"""End-to-end regression tests for context slimming, lite consolidation, HTML-SSOT UI fidelity,
compact ui-actions with hard page-init coverage, unified Stage 09 Review+Verify, and generators."""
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
CHANGE = "slim-demo"


def run_py(script: str, args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPTS / script), *args],
        cwd=str(cwd) if cwd else None,
        capture_output=True,
        text=True,
    )


class ContextSlimmingTests(unittest.TestCase):
    def test_early_lite_profile_from_workflow_state_and_consolidated_stage02_03(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            # Stage 01 initializes workflow-state.json with governance_profile="lite" BEFORE Stage 03 exists.
            (base / "workflow-state.json").write_text(
                json.dumps({"state_schema_version": "2.0", "governance_profile": "lite"}),
                encoding="utf-8",
            )
            prod = base / "docs" / "product"
            prod.mkdir(parents=True)
            (prod / "BASELINE-BRIEF.md").write_text("# Brief\n- Goal: Demo\n", encoding="utf-8")
            (prod / "open-questions.md").write_text("# Open Questions\n- None\n", encoding="utf-8")
            (prod / "requirements.md").write_text(
                "# Product Requirements\n\n"
                "## Target Platforms\n- In scope: `web`\n\n"
                "## Business Workflows\n\n### FLOW-001 Order Flow\n\n"
                "| Node ID | Node | Role | Input DO | Output DO | Action | Next |\n"
                "|---|---|---|---|---|---|---|\n"
                "| NODE-001-01 | Create | ROLE-001 | DO-001 | DO-001 | Create order | END |\n\n"
                "## Business Rules\n\n| BR ID | Rule | Level | Status |\n|---|---|---|---|\n"
                "| BR-001 | Total > 0 | MUST | ACTIVE |\n",
                encoding="utf-8",
            )
            (prod / "domain-model.csv").write_text(
                "data_object_id,data_object_name,definition,key_attributes,owner_role,source_nodes,consumer_nodes,access_roles,status\n"
                "DO-001,Order,Customer order,id;total,ROLE-001,NODE-001-01,NODE-001-01,ROLE-001:CRUD,ACTIVE\n",
                encoding="utf-8",
            )
            r_req = run_py("check-requirements.py", ["--root", str(base), "--strict"])
            self.assertEqual(r_req.returncode, 0, r_req.stdout + r_req.stderr)

            # Consolidated Stage 03 architecture (5 files, NO constraint-registry.json, NO split legacy docs)
            arch = base / "docs" / "architecture"
            arch.mkdir(parents=True)
            (arch / "architecture.md").write_text("# Arch\n## System Context\nDemo web app.\n", encoding="utf-8")
            (arch / "technology-decisions.md").write_text(
                "# Tech\n\n## Existing System Secondary-Development Constraints\nN/A: greenfield.\n\n"
                "## Third-Party Interface Dependency List\nNONE: no third-party APIs.\n",
                encoding="utf-8",
            )
            (arch / "conventions.md").write_text(
                "# Conventions\n\n## API Conventions\nJSON envelope.\n\n## Frontend Conventions\nVue 3.\n",
                encoding="utf-8",
            )
            (arch / "code-layout.json").write_text(
                json.dumps({"version": 1, "strategy": "footprint", "roots": {"frontend": "web/"}}),
                encoding="utf-8",
            )
            (arch / "baseline-manifest.json").write_text(
                json.dumps({
                    "schema_version": "1.0",
                    "governance_profile": "lite",
                    "project_id": "demo",
                    "overall_version": "1.0.0",
                    "status": "DRAFT",
                    "approval": {"approver": "", "approved_at": "", "evidence": ""},
                    "constraint_registry": {"path": "", "sha256": ""},
                    "domains": {
                        "product": {"version": "1.0.0", "status": "DRAFT", "owner": "pm", "approver": "", "approved_at": "", "effective_revision": "rev1", "files": [{"path": "docs/product/requirements.md", "sha256": ""}, {"path": "docs/product/domain-model.csv", "sha256": ""}], "approval_evidence": ""},
                        "architecture": {"version": "1.0.0", "status": "DRAFT", "owner": "tl", "approver": "", "approved_at": "", "effective_revision": "rev1", "files": [{"path": "docs/architecture/architecture.md", "sha256": ""}, {"path": "docs/architecture/technology-decisions.md", "sha256": ""}], "approval_evidence": ""},
                        "data_domain": {"version": "1.0.0", "status": "DRAFT", "owner": "tl", "approver": "", "approved_at": "", "effective_revision": "rev1", "files": [{"path": "docs/architecture/architecture.md", "sha256": ""}], "approval_evidence": ""},
                        "api": {"version": "1.0.0", "status": "DRAFT", "owner": "tl", "approver": "", "approved_at": "", "effective_revision": "rev1", "files": [{"path": "docs/architecture/conventions.md", "sha256": ""}], "approval_evidence": ""},
                        "frontend": {"version": "1.0.0", "status": "DRAFT", "owner": "tl", "approver": "", "approved_at": "", "effective_revision": "rev1", "files": [{"path": "docs/architecture/conventions.md", "sha256": ""}], "approval_evidence": ""},
                        "test_quality": {"version": "1.0.0", "status": "DRAFT", "owner": "tl", "approver": "", "approved_at": "", "effective_revision": "rev1", "files": [{"path": "docs/architecture/conventions.md", "sha256": ""}], "approval_evidence": ""},
                    },
                    "amendment_history": [],
                }),
                encoding="utf-8",
            )
            (base / "process").mkdir(parents=True)
            (base / "process" / "TEMPLATE-POLICY.md").write_text("# Policy\n", encoding="utf-8")
            (base / "process" / "OUTPUT-TEMPLATE-MATRIX.csv").write_text("phase\n", encoding="utf-8")

            r_files = run_py("check-required-files.py", ["--root", str(base), "--strict"])
            self.assertEqual(r_files.returncode, 0, r_files.stdout + r_files.stderr)
            r_arch = run_py("check-architecture-baseline.py", ["--root", str(base), "--strict"])
            self.assertEqual(r_arch.returncode, 0, r_arch.stdout + r_arch.stderr)

    def test_lite_html_ssot_ui_audit_tokens_and_auto_dom_selector(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "workflow-state.json").write_text(
                json.dumps({"state_schema_version": "2.0", "governance_profile": "lite"}),
                encoding="utf-8",
            )
            change_dir = base / "openspec" / "changes" / CHANGE
            design = change_dir / "design"
            html_web = design / "ui-html" / "web"
            html_web.mkdir(parents=True)
            (design / "ui-html" / "README.md").write_text("# UI HTML\n", encoding="utf-8")
            (design / "ui-html" / "index.html").write_text("<!doctype html><html><body>index</body></html>\n", encoding="utf-8")
            (design / "ui-html" / "tokens.css").write_text(
                ":root { --color-brand: #2f6b3f; --radius-card: 10px; }\n", encoding="utf-8"
            )
            (html_web / "PAGE-001.html").write_text(
                '<!doctype html><html><head><link rel="stylesheet" href="../tokens.css"></head>'
                '<body><button data-node-id="btn-submit">Save</button></body></html>\n',
                encoding="utf-8",
            )
            (design / "user-stories.md").write_text(
                "# Stories\n- Target platforms: web\n| US-001 | user | save | FLOW-001 | AC-001 | APPROVED | pm |\n"
                "### AC-001\n- Given: form\n- When: click\n- Then: saved\n",
                encoding="utf-8",
            )
            # Compact lite figma-audit.md: NO copied Token/Text/PAGE Spec tables, inline 6-dim consistency check!
            (design / "figma-audit.md").write_text(
                "# UI Design Contract (Lite)\n\n"
                "## Design Source and Selection\n"
                "- Design source status: APPROVED\n"
                "- Design source: Design-to-HTML\n"
                "- HTML provenance: AI-authored from requirements\n"
                "- Design tool: N/A\n\n"
                "## PAGEs and Nodes\n"
                "| PAGE ID | Platform | Design source ref | Viewport/frame size | State |\n"
                "|---|---|---|---|---|\n"
                "| PAGE-001 | web | `ui-html/web/PAGE-001.html` | 1440×900 | default |\n\n"
                "## HTML Read Records\n"
                "| Step/command | Target | Actual result | Time | Status |\n"
                "|---|---|---|---|---|\n"
                "| Headless render + DOM measure | ui-html/web/PAGE-001.html | measured | 10:00 | Success |\n\n"
                "## State Coverage\n"
                "| PAGE ID | State | Design has frame | Notes/decision |\n"
                "|---|---|---|---|\n"
                "| PAGE-001 | default | Yes | — |\n"
                "| PAGE-001 | loading | No | UI-DERIVED (routine) |\n\n"
                "## Requirements Coverage\n"
                "| Requirement | Type | Platform | PAGE / Block | States | Coverage | Evidence / notes |\n"
                "|---|---|---|---|---|---|---|\n"
                "| AC-001 | AC | web | PAGE-001/PAGE-001-E01 | default | FULL | ok |\n"
                "| US-001 | US | web | PAGE-001 | default | FULL | ok |\n\n"
                "## Requirements-UI Consistency Check\n"
                "- Overall consistency: CONSISTENT\n\n"
                "| Dimension | Requirement Ref | UI Ref | Status | Findings / Discrepancy |\n"
                "|---|---|---|---|---|\n"
                "| Scope & Entry | AC-001 | PAGE-001 | CONSISTENT | ok |\n"
                "| Data & Fields | AC-001 | PAGE-001 | CONSISTENT | ok |\n"
                "| Actions & Flow | AC-001 | PAGE-001 | CONSISTENT | ok |\n"
                "| Business Rules & Boundaries | AC-001 | PAGE-001 | CONSISTENT | ok |\n"
                "| States & Exceptions | AC-001 | PAGE-001 | CONSISTENT | ok |\n"
                "| Platform & Role | AC-001 | PAGE-001 | CONSISTENT | ok |\n\n"
                "## Differences and Pending Confirmation\n- Discrepancies: None\n\n"
                "## UI Review\n"
                "- UI review status: APPROVED\n"
                "- Reviewer: designer\n"
                "- Coverage review status: APPROVED\n"
                "- Coverage reviewed by: designer / 2026-12-17\n"
                "- Review evidence: `design/figma-audit.md`\n",
                encoding="utf-8",
            )
            # AUTO dom_selector resolved from HTML data-node-id="btn-submit"
            (design / "figma-layout.csv").write_text(
                "page_id,platform,viewport,route,element_id,figma_node_id,x,y,width,height,dom_selector,assert_geometry,assert_text,tolerance_px,text_content,font_size,font_weight,notes\n"
                "PAGE-001,web,1440x900,/orders,PAGE-001-E01,btn-submit,10,20,80,36,AUTO,Y,Y,2,Save,14px,500,button\n",
                encoding="utf-8",
            )
            r_audit = run_py("check-figma-audit.py", ["--change", CHANGE, "--root", str(base), "--strict", "--require-framework"])
            self.assertEqual(r_audit.returncode, 0, r_audit.stdout + r_audit.stderr)

            # SSOT token check reads design/ui-html/tokens.css directly even when figma-audit.md omits copied table!
            impl_css = base / "web" / "tokens.css"
            impl_css.parent.mkdir(parents=True)
            impl_css.write_text(":root { --color-brand: #2f6b3f; --radius-card: 10px; }\n", encoding="utf-8")
            r_tok = run_py("check-design-tokens.py", ["--change", CHANGE, "--root", str(base), "--tokens", "web/tokens.css"])
            self.assertEqual(r_tok.returncode, 0, r_tok.stdout + r_tok.stderr)

    def test_compact_ui_actions_enforces_page_init_lifecycle_and_html_controls(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            change_dir = base / "openspec" / "changes" / CHANGE
            design = change_dir / "design"
            html_web = design / "ui-html" / "web"
            html_web.mkdir(parents=True)
            (change_dir / "api").mkdir(parents=True)
            (change_dir / "api" / "openapi.yaml").write_text(
                "openapi: 3.0.0\ninfo:\n  title: Demo\n  version: 1.0.0\npaths:\n  /orders:\n    get:\n      operationId: listOrders\n"
                "      responses:\n        '200':\n          description: ok\n          content:\n            application/json:\n              schema:\n"
                "                type: object\n                properties:\n                  total:\n                    type: integer\n",
                encoding="utf-8",
            )
            (design / "figma-audit.md").write_text("- Design source status: APPROVED\n", encoding="utf-8")
            (html_web / "PAGE-001.html").write_text(
                '<!doctype html><html><body><button data-node-id="btn-1">Go</button></body></html>\n',
                encoding="utf-8",
            )
            # Missing lifecycle row MUST fail in compact schema!
            (design / "ui-actions.csv").write_text(
                "page_id,platform,element_id,element_type,label,event,action_type,target,options_source,response_fields,feedback,notes\n"
                "PAGE-001,web,PAGE-001-E01,button,Go,click,navigate,/home,,,success:go home,nav\n",
                encoding="utf-8",
            )
            r_missing_lc = run_py("check-ui-actions.py", ["--change", CHANGE, "--root", str(base), "--strict"])
            self.assertNotEqual(r_missing_lc.returncode, 0, "compact ui-actions must require page lifecycle init row")
            self.assertIn("no page lifecycle event row", r_missing_lc.stdout)

            # With lifecycle init row + interactive control, compact 12-col CSV passes BOTH check-ui-actions AND check-ui-wiring!
            (design / "ui-actions.csv").write_text(
                "page_id,platform,element_id,element_type,label,event,action_type,target,options_source,response_fields,feedback,notes\n"
                "PAGE-001,web,PAGE-001-L01,lifecycle,Page init,onMounted,api,listOrders,,total,loading:spin; success:render,init fetch\n"
                "PAGE-001,web,PAGE-001-E01,button,Go,click,navigate,/home,,,success:go home,nav\n",
                encoding="utf-8",
            )
            r_ok = run_py("check-ui-actions.py", ["--change", CHANGE, "--root", str(base), "--strict"])
            self.assertEqual(r_ok.returncode, 0, r_ok.stdout + r_ok.stderr)

            web_src = base / "web" / "src"
            (web_src / "api").mkdir(parents=True)
            (web_src / "api" / "order.ts").write_text("export async function listOrders() { return request.get('/orders'); }\n", encoding="utf-8")
            (web_src / "Orders.vue").write_text(
                "<template><button @click='go'>Go</button><div>{{ total }}</div></template>\n"
                "<script setup>\nimport { ref, onMounted } from 'vue';\nimport { listOrders } from './api/order';\n"
                "const total = ref(0);\nonMounted(async () => { const res = await listOrders(); total.value = res.total; });\n"
                "function go() { router.push('/home'); }\n</script>\n",
                encoding="utf-8",
            )
            r_wire = run_py("check-ui-wiring.py", ["--change", CHANGE, "--root", str(base)])
            self.assertEqual(r_wire.returncode, 0, r_wire.stdout + r_wire.stderr)

    def test_unified_stage09_code_review_and_generators(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "workflow-state.json").write_text(
                json.dumps({"state_schema_version": "2.0", "governance_profile": "lite"}),
                encoding="utf-8",
            )
            change_dir = base / "openspec" / "changes" / CHANGE
            design = change_dir / "design"
            ev = design / "evidence"
            ev.mkdir(parents=True)
            (design / "user-stories.md").write_text("### AC-001\n- Given: a\n- When: b\n- Then: c\n", encoding="utf-8")
            (design / "test-cases.csv").write_text(
                "test_id,level,ac_ids,page_ids,api_ids,expected,fakes_env,automation,status\n"
                "TEST-001,unit,AC-001,N/A,N/A,ok,none,auto,planned\n",
                encoding="utf-8",
            )
            (ev / "implementation-diff.json").write_text(
                json.dumps({"change_id": CHANGE, "diff_sha256": "a" * 64, "changed_paths": []}),
                encoding="utf-8",
            )
            (ev / "independent-test-execution-check.json").write_text(
                json.dumps({
                    "change_id": CHANGE,
                    "independent": True,
                    "verdict": "PASS",
                    "verifier_identity": "verifier-1",
                    "builder_identity": "builder-1",
                    "passed_test_ids": ["TEST-001"],
                    "ac_to_passed_tests": {"AC-001": ["TEST-001"]},
                }),
                encoding="utf-8",
            )
            # Check stage 08 dry-run omits code-review; stage 09 dry-run includes code-review!
            s08 = run_py("check-stage.py", ["--step", "08", "--change-id", CHANGE, "--root", str(base), "--dry-run", "--json"])
            s09 = run_py("check-stage.py", ["--step", "09", "--change-id", CHANGE, "--root", str(base), "--dry-run", "--json"])
            s08_ids = [c["id"] for c in json.loads(s08.stdout)["checks"]]
            s09_ids = [c["id"] for c in json.loads(s09.stdout)["checks"]]
            self.assertNotIn("code-review", s08_ids)
            self.assertIn("code-review", s09_ids)

            # Generate Stage 09 verification bundle & verify it passes check-independent-verification.py
            r_gen09 = run_py("gen-verification-bundle.py", [CHANGE, "--verifier", "verifier-1", "--builder", "builder-1", "--root", str(base)])
            self.assertEqual(r_gen09.returncode, 0, r_gen09.stdout + r_gen09.stderr)
            r_chk09 = run_py("check-independent-verification.py", [
                "--root", str(base),
                "--report", str(ev / "independent-verification-report.md"),
                "--evidence", str(ev / "independent-verification.json"),
            ])
            self.assertEqual(r_chk09.returncode, 0, r_chk09.stdout + r_chk09.stderr)

            # Generate Stage 10 acceptance.md & verify it passes check-acceptance.py
            r_gen10 = run_py("gen-acceptance.py", [CHANGE, "--owner", "alice", "--root", str(base)])
            self.assertEqual(r_gen10.returncode, 0, r_gen10.stdout + r_gen10.stderr)
            r_chk10 = run_py("check-acceptance.py", [CHANGE, "--root", str(base)])
            self.assertEqual(r_chk10.returncode, 0, r_chk10.stdout + r_chk10.stderr)

    def test_agent_context_auto_extracts_ids_and_active_lessons(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "process").mkdir(parents=True)
            (base / "docs" / "product").mkdir(parents=True)
            (base / "docs" / "architecture").mkdir(parents=True)
            (base / "docs" / "product" / "BASELINE-BRIEF.md").write_text("# Brief\n", encoding="utf-8")
            (base / "docs" / "architecture" / "conventions.md").write_text("# Conventions\n", encoding="utf-8")
            (base / "openspec" / "changes" / CHANGE).mkdir(parents=True)
            (base / "docs" / "product" / "domain-model.csv").write_text(
                "data_object_id,data_object_name,definition\nDO-001,Order,Order object\nDO-002,Plot,Plot object\n",
                encoding="utf-8",
            )
            (base / "docs" / "product" / "lessons.md").write_text(
                "# Lessons\n| ID | Lesson | Action |\n|---|---|---|\n"
                "| LESSON-001 | Never mock auth in E2E | Use real token |\n",
                encoding="utf-8",
            )
            (base / "openspec" / "changes" / CHANGE / "proposal.md").write_text(
                "# Proposal\nTouches DO-001 only.\n", encoding="utf-8"
            )
            (base / "process" / "STEP-ARTIFACT-CONTRACTS.json").write_text(
                json.dumps({
                    "steps": [{
                        "step": "07", "skill": "detailed-design", "prompt": "prompts/07.md",
                        "title": "Design", "scope": "change", "inputs": ["x"], "outputs": ["y"],
                        "next_inputs": [], "approval": "tl", "gate": "long-old-check-cmd",
                    }],
                    "input_policy": {"stage_profiles": {"07": {"lean": [], "on_demand": ["a.md"], "max_files": 8}}},
                }),
                encoding="utf-8",
            )
            r = run_py("agent-context.py", ["--root", str(base), "--stage", "07", "--change", CHANGE])
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("Auto-Extracted Baseline Slices (DO-001)", r.stdout)
            self.assertIn("DO-001,Order,Order object", r.stdout)
            self.assertNotIn("DO-002", r.stdout)
            self.assertIn("Active Lessons", r.stdout)
            self.assertIn("LESSON-001", r.stdout)
            self.assertNotIn("Underlying checks:", r.stdout)

    def test_workflow_set_governance_profile_and_frozen_guard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            # Copy minimal workflow.py + dependencies into temp workspace to exercise CLI safely
            (base / "scripts").mkdir(parents=True, exist_ok=True)
            for src in SCRIPTS.glob("*.py"):
                if not src.name.startswith("test-"):
                    (base / "scripts" / src.name).write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
            (base / "process").mkdir(parents=True, exist_ok=True)
            for pfile in ("WORKFLOW-STAGES.json", "STEP-ARTIFACT-CONTRACTS.json"):
                (base / "process" / pfile).write_text(
                    (ROOT / "process" / pfile).read_text(encoding="utf-8"), encoding="utf-8"
                )
            (base / "workflow-state.json").write_text(
                (ROOT / "templates" / "workflow" / "workflow-state.default.json").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            # Compatibility alias normalizes legacy standard/lite to unified
            r1 = subprocess.run(
                [sys.executable, str(base / "scripts" / "workflow.py"),
                 "set-governance-profile", "--profile", "standard", "--reason", "Compliance audit", "--by", "Owner"],
                capture_output=True, text=True, cwd=str(base),
            )
            self.assertEqual(r1.returncode, 0, r1.stdout + r1.stderr)
            self.assertIn("GOVERNANCE_PROFILE=unified", r1.stdout)
            state = json.loads((base / "workflow-state.json").read_text(encoding="utf-8"))
            self.assertEqual(state["governance_profile"], "unified")
            self.assertEqual(len(state.get("governance_profile_history", [])), 1)

            # Once baseline-manifest.json is FROZEN, set-governance-profile must refuse
            (base / "docs" / "architecture").mkdir(parents=True, exist_ok=True)
            (base / "docs" / "architecture" / "baseline-manifest.json").write_text(
                json.dumps({"overall_status": "FROZEN", "governance_profile": "standard"}), encoding="utf-8"
            )
            r2 = subprocess.run(
                [sys.executable, str(base / "scripts" / "workflow.py"),
                 "set-governance-profile", "--profile", "lite", "--reason", "Try late switch"],
                capture_output=True, text=True, cwd=str(base),
            )
            self.assertNotEqual(r2.returncode, 0)
            self.assertIn("FROZEN", r2.stderr)

    def test_next_step_compact_default_vs_verbose(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "scripts").mkdir(parents=True, exist_ok=True)
            for src in SCRIPTS.glob("*.py"):
                if not src.name.startswith("test-"):
                    (base / "scripts" / src.name).write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
            (base / "process").mkdir(parents=True, exist_ok=True)
            for pfile in ("WORKFLOW-STAGES.json", "STEP-ARTIFACT-CONTRACTS.json"):
                (base / "process" / pfile).write_text(
                    (ROOT / "process" / pfile).read_text(encoding="utf-8"), encoding="utf-8"
                )
            (base / "prompts").mkdir(parents=True, exist_ok=True)
            (base / "prompts" / "01-project-bootstrap.md").write_text("# Prompt 01\n", encoding="utf-8")
            (base / ".claude" / "skills" / "project-bootstrap").mkdir(parents=True, exist_ok=True)
            (base / ".claude" / "skills" / "project-bootstrap" / "SKILL.md").write_text("# Skill 01\n", encoding="utf-8")
            (base / "workflow-state.json").write_text(
                (ROOT / "templates" / "workflow" / "workflow-state.default.json").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            r_compact = subprocess.run(
                [sys.executable, str(base / "scripts" / "next-step.py")],
                capture_output=True, text=True, cwd=str(base),
            )
            self.assertEqual(r_compact.returncode, 0, r_compact.stdout + r_compact.stderr)
            self.assertLess(len(r_compact.stdout), 1000, r_compact.stdout)
            self.assertIn("FINISH_CMD=", r_compact.stdout)
            self.assertNotIn("EXPECTED_OUTPUTS=", r_compact.stdout)
            self.assertNotIn("REQUIRED_INPUTS=", r_compact.stdout)

            r_verbose = subprocess.run(
                [sys.executable, str(base / "scripts" / "next-step.py"), "--verbose"],
                capture_output=True, text=True, cwd=str(base),
            )
            self.assertEqual(r_verbose.returncode, 0, r_verbose.stdout + r_verbose.stderr)
            self.assertIn("EXPECTED_OUTPUTS=", r_verbose.stdout)
            self.assertIn("REQUIRED_INPUTS=", r_verbose.stdout)

    def test_agent_context_uninitialized_change_not_no_ui_and_hides_optional_outputs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "process").mkdir(parents=True)
            (base / "process" / "STEP-ARTIFACT-CONTRACTS.json").write_text(
                (ROOT / "process" / "STEP-ARTIFACT-CONTRACTS.json").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            r = run_py("agent-context.py", ["--root", str(base), "--stage", "07", "--change", "fresh-chg"])
            self.assertIn("UI mode: `design-first`", r.stdout)
            self.assertNotIn("[N/A in ui_mode=no-ui]", r.stdout)
            self.assertIn("opt-in / legacy split output(s) omitted", r.stdout)
            contract_section = r.stdout.split("## 3. Contract outputs", 1)[1].split("## 3b.", 1)[0]
            self.assertNotIn("api-io-mapping.csv", contract_section)

            r_full = run_py("agent-context.py", ["--root", str(base), "--stage", "07", "--change", "fresh-chg", "--full"])
            self.assertIn("Optional / legacy split outputs", r_full.stdout)
            self.assertIn("api-io-mapping.csv", r_full.stdout)

    def test_workflow_finish_stage_end_to_end_and_fail_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "scripts").mkdir(parents=True, exist_ok=True)
            for src in SCRIPTS.glob("*.py"):
                if not src.name.startswith("test-"):
                    (base / "scripts" / src.name).write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
            (base / "process").mkdir(parents=True, exist_ok=True)
            for pfile in ("WORKFLOW-STAGES.json", "STEP-ARTIFACT-CONTRACTS.json"):
                (base / "process" / pfile).write_text(
                    (ROOT / "process" / pfile).read_text(encoding="utf-8"), encoding="utf-8"
                )
            (base / "workflow-state.json").write_text(
                (ROOT / "templates" / "workflow" / "workflow-state.default.json").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            (base / "AGENTS.md").write_text("# Agents\n", encoding="utf-8")
            (base / "docs" / "project").mkdir(parents=True, exist_ok=True)
            (base / "docs" / "project" / "toolchain-report.md").write_text("# Toolchain\n", encoding="utf-8")

            # Fail-closed check: stub check-stage.py returning 1 must block without creating pending review
            (base / "scripts" / "check-stage.py").write_text("import sys; print('GATE_ERR'); sys.exit(1)\n", encoding="utf-8")
            r_fail = subprocess.run(
                [sys.executable, str(base / "scripts" / "workflow.py"),
                 "finish-stage", "--step", "01-project-bootstrap", "--summary", "Init"],
                capture_output=True, text=True, cwd=str(base),
            )
            self.assertEqual(r_fail.returncode, 1, r_fail.stdout + r_fail.stderr)
            self.assertIn("FINISH_STAGE_BLOCKED", r_fail.stderr)
            state_fail = json.loads((base / "workflow-state.json").read_text(encoding="utf-8"))
            self.assertEqual(state_fail["project"]["pending_approvals"], [])

            # Happy path: check-stage.py exits 0 -> finish-stage generates evidence, requests review, renders handoff
            (base / "scripts" / "check-stage.py").write_text("import sys; print('ALL_OK'); sys.exit(0)\n", encoding="utf-8")
            r_ok = subprocess.run(
                [sys.executable, str(base / "scripts" / "workflow.py"),
                 "finish-stage", "--step", "01-project-bootstrap", "--summary", "Bootstrap done"],
                capture_output=True, text=True, cwd=str(base),
            )
            self.assertEqual(r_ok.returncode, 0, r_ok.stdout + r_ok.stderr)
            self.assertIn("REVIEW_REQUESTED=01-project-bootstrap", r_ok.stdout)
            self.assertIn("ON_APPROVAL=python scripts/workflow.py approve --step 01-project-bootstrap --approver \"<user>\" --transition", r_ok.stdout)
            self.assertTrue((base / "workflow/evidence/project/01-project-bootstrap.json").is_file())
            self.assertTrue((base / "workflow/evidence/project/01-project-bootstrap-review.json").is_file())
            state_ok = json.loads((base / "workflow-state.json").read_text(encoding="utf-8"))
            self.assertEqual(len(state_ok["project"]["pending_approvals"]), 1)


if __name__ == "__main__":
    unittest.main()
