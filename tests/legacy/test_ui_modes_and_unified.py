#!/usr/bin/env python3
"""End-to-end regression tests for native 4 UI modes and unified governance.

Covers:
  1. Stage 02 non-UI platforms (`api`, `cli`, `worker`, ...) + opt-in audit files
  2. Stage 03 `ui_mode` validation, `no-ui` `frontend: N/A`, `workflow.py set-ui-mode`
  3. `requirements-direct` full lifecycle (Stages 06 skip -> 07 -> 08 -> 09 -> 10)
  4. `no-ui` full lifecycle (Stages 06 skip -> 07 -> 08 -> 09 -> 10)
  5. `mixed` mode (direct-only `web` Change vs cross-platform `app; web` Change)
  6. `design-first` fail-closed visual fidelity gates remain HARD
  7. Per-Change `- UI mode:` override & conflict checking
"""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import digoo_workflow
from digoo_workflow import paths as _digoo_paths

ROOT = _digoo_paths.toolkit_root()
SCRIPTS = Path(digoo_workflow.__file__).resolve().parent / "scripts"


def run_py(script: str, args: list[str], *, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPTS / script), *args],
        capture_output=True,
        text=True,
        cwd=str(cwd) if cwd else None,
        check=False,
    )


def copy_workflow_runtime(base: Path) -> None:
    (base / "scripts").mkdir(parents=True, exist_ok=True)
    for src in SCRIPTS.glob("*.py"):
        if not src.name.startswith("test-"):
            shutil.copy2(src, base / "scripts" / src.name)
    (base / "process").mkdir(parents=True, exist_ok=True)
    for rel in ("WORKFLOW-STAGES.json", "STEP-ARTIFACT-CONTRACTS.json"):
        shutil.copy2(ROOT / "process" / rel, base / "process" / rel)
    (base / "templates" / "change-assets" / "design").mkdir(parents=True, exist_ok=True)
    for rel in (
        "templates/change-assets/design/figma-audit.md",
        "templates/change-assets/design/figma-layout.csv",
        "templates/change-assets/design/ui-actions.csv",
    ):
        dest = base / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / rel, dest)
    # Prompt & skill stubs for next-step.py stage readiness checks
    (base / "prompts").mkdir(parents=True, exist_ok=True)
    (base / "prompts" / "06-figma-design-review.md").write_text("# Prompt 06\n", encoding="utf-8")
    (base / ".claude" / "skills" / "figma-design-review").mkdir(parents=True, exist_ok=True)
    (base / ".claude" / "skills" / "figma-design-review" / "SKILL.md").write_text("# Skill 06\n", encoding="utf-8")


def write_manifest(
    base: Path,
    *,
    ui_mode: str = "design-first",
    ui_platform_modes: dict[str, str] | None = None,
    status: str = "DRAFT",
) -> None:
    arch = base / "docs" / "architecture"
    arch.mkdir(parents=True, exist_ok=True)
    doc: dict = {
        "schema_version": "1.0",
        "governance_profile": "unified",
        "ui_mode": ui_mode,
        "status": status,
    }
    if ui_platform_modes is not None:
        doc["ui_platform_modes"] = ui_platform_modes
    (arch / "baseline-manifest.json").write_text(json.dumps(doc, indent=2), encoding="utf-8")


def write_minimal_openapi(cdir: Path) -> None:
    (cdir / "api").mkdir(parents=True, exist_ok=True)
    (cdir / "api" / "openapi.yaml").write_text(
        "openapi: 3.0.3\n"
        "info:\n  title: Demo\n  version: 1.0.0\n"
        "paths:\n"
        "  /items:\n"
        "    get:\n"
        "      operationId: listItems\n"
        "      responses:\n"
        "        '200':\n"
        "          description: ok\n"
        "          content:\n"
        "            application/json:\n"
        "              schema:\n"
        "                type: object\n"
        "                properties:\n"
        "                  items:\n"
        "                    type: array\n"
        "                    items:\n"
        "                      type: object\n"
        "                      properties:\n"
        "                        id:\n"
        "                          type: string\n",
        encoding="utf-8",
    )


def write_stage06_workflow_state(
    base: Path,
    change_id: str,
    *,
    ui_mode: str | None = None,
    ui_platform_modes: dict[str, str] | None = None,
) -> None:
    state = json.loads((ROOT / "templates" / "workflow" / "workflow-state.default.json").read_text(encoding="utf-8"))
    state["project_name"] = "demo-proj"
    if ui_mode:
        state["ui_mode"] = ui_mode
    if ui_platform_modes:
        state["ui_platform_modes"] = ui_platform_modes
    state["project"]["current_step"] = "PROJECT_COMPLETE"
    state["project"]["completed_steps"] = [
        "01-project-bootstrap",
        "02-requirements-analysis",
        "03-project-architecture-baseline",
        "04-proposal-planning",
    ]
    state["changes"][change_id] = {
        "change_id": change_id,
        "status": "ACTIVE",
        "current_step": "06-figma-design-review",
        "completed_steps": ["05-feature-requirements"],
        "skipped_steps": [],
        "pending_approvals": [],
        "blocked_items": [],
        "dependencies": [],
    }
    state["active_change_id"] = change_id
    (base / "workflow-state.json").write_text(json.dumps(state, indent=2), encoding="utf-8")


def write_frozen_baseline_and_binding(base: Path, change_id: str, *, ui_mode: str) -> None:
    """Create a real FROZEN baseline-manifest.json and Stage 05 baseline-binding.json."""
    for rel, content in (
        ("docs/product/requirements.md", "# Requirements\n"),
        ("docs/architecture/architecture.md", "# Architecture\n"),
        ("docs/architecture/conventions.md", "# Conventions\n"),
    ):
        p = base / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    ev_file = base / "workflow" / "evidence" / "03-approval.md"
    ev_file.parent.mkdir(parents=True, exist_ok=True)
    ev_file.write_text("# Approved\n", encoding="utf-8")
    ev_rel = "workflow/evidence/03-approval.md"
    frontend_domain = (
        {"version": "1.0.0", "status": "N/A", "owner": "N/A", "approver": "Lead", "approved_at": "2026-12-17", "effective_revision": "rev-1", "approval_evidence": ev_rel, "files": []}
        if ui_mode == "no-ui"
        else {"version": "1.0.0", "status": "DRAFT", "owner": "FE", "approver": "Lead", "approved_at": "2026-12-17", "effective_revision": "rev-1", "approval_evidence": ev_rel, "files": [{"path": "docs/architecture/conventions.md", "sha256": ""}]}
    )
    manifest = {
        "schema_version": "1.0",
        "governance_profile": "unified",
        "ui_mode": ui_mode,
        "project_id": "demo-proj",
        "overall_version": "1.0.0",
        "status": "DRAFT",
        "approval": {"approver": "Lead", "approved_at": "2026-12-17", "evidence": ev_rel},
        "constraint_registry": {"path": "", "sha256": ""},
        "domains": {
            "product": {"version": "1.0.0", "status": "DRAFT", "owner": "PM", "approver": "Lead", "approved_at": "2026-12-17", "effective_revision": "rev-1", "approval_evidence": ev_rel, "files": [{"path": "docs/product/requirements.md", "sha256": ""}]},
            "architecture": {"version": "1.0.0", "status": "DRAFT", "owner": "Arch", "approver": "Lead", "approved_at": "2026-12-17", "effective_revision": "rev-1", "approval_evidence": ev_rel, "files": [{"path": "docs/architecture/architecture.md", "sha256": ""}]},
            "data_domain": {"version": "1.0.0", "status": "DRAFT", "owner": "Arch", "approver": "Lead", "approved_at": "2026-12-17", "effective_revision": "rev-1", "approval_evidence": ev_rel, "files": [{"path": "docs/architecture/architecture.md", "sha256": ""}]},
            "api": {"version": "1.0.0", "status": "DRAFT", "owner": "Arch", "approver": "Lead", "approved_at": "2026-12-17", "effective_revision": "rev-1", "approval_evidence": ev_rel, "files": [{"path": "docs/architecture/conventions.md", "sha256": ""}]},
            "frontend": frontend_domain,
            "test_quality": {"version": "1.0.0", "status": "DRAFT", "owner": "QA", "approver": "Lead", "approved_at": "2026-12-17", "effective_revision": "rev-1", "approval_evidence": ev_rel, "files": [{"path": "docs/architecture/conventions.md", "sha256": ""}]},
        },
        "amendment_history": [],
    }
    (base / "docs" / "architecture" / "baseline-manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    r_frz = subprocess.run(
        [sys.executable, str(base / "scripts" / "baseline-governance.py"),
         "freeze", "--promote-drafts", "--approved-by", "Lead", "--approved-at", "2026-12-17", "--evidence", ev_rel],
        capture_output=True, text=True, cwd=str(base),
    )
    assert r_frz.returncode == 0, r_frz.stdout + r_frz.stderr
    r_init = subprocess.run(
        [sys.executable, str(base / "scripts" / "baseline-governance.py"),
         "init-binding", "--change-id", change_id],
        capture_output=True, text=True, cwd=str(base),
    )
    assert r_init.returncode == 0, r_init.stdout + r_init.stderr
    bpath = base / "openspec" / "changes" / change_id / "design" / "baseline-binding.json"
    bdoc = json.loads(bpath.read_text(encoding="utf-8"))
    bdoc["approval"] = {"status": "APPROVED", "reviewer": "Lead", "reviewed_at": "2026-12-17", "evidence": ev_rel}
    bpath.write_text(json.dumps(bdoc, indent=2), encoding="utf-8")


class UiModesAndUnifiedTests(unittest.TestCase):
    def test_stage02_non_ui_platforms_and_opt_in_roadmap_ui_mode(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "docs" / "product").mkdir(parents=True, exist_ok=True)
            (base / "docs" / "architecture").mkdir(parents=True, exist_ok=True)
            (base / "docs" / "architecture" / "code-layout.json").write_text(
                json.dumps({"version": 1, "strategy": "footprint", "roots": {"backend": "server/"}}),
                encoding="utf-8",
            )
            (base / "docs" / "product" / "requirements.md").write_text(
                "# Product Requirements\n\n"
                "## Target Platforms\n\n"
                "- In scope: api; cli\n\n"
                "## Business Workflows\n\n"
                "### FLOW-001 Sync Pipeline\n\n"
                "| Node ID | Node | Executing role | Input data objects | Output data objects |\n"
                "|---|---|---|---|---|\n"
                "| NODE-001-01 | Run sync | ROLE-001 | DO-001 | DO-001 |\n\n"
                "## Business Rules\n\n"
                "| BR ID | Rule | Status |\n|---|---|---|\n| BR-001 | Idempotent sync | ACTIVE |\n",
                encoding="utf-8",
            )
            (base / "docs" / "product" / "domain-model.csv").write_text(
                "data_object_id,data_object_name,definition,key_attributes,owner_role,source_nodes,consumer_nodes,status\n"
                "DO-001,SyncJob,Batch job,id;status,ROLE-001,NODE-001-01,NODE-001-01,ACTIVE\n",
                encoding="utf-8",
            )
            r_req = run_py("check-requirements.py", ["--root", str(base), "--strict"])
            self.assertEqual(r_req.returncode, 0, r_req.stdout + r_req.stderr)

            # reference-research.md absent -> opt-in skip
            r_ref = run_py("check-reference-research.py", ["--root", str(base), "--strict"])
            self.assertEqual(r_ref.returncode, 0, r_ref.stdout + r_ref.stderr)
            self.assertIn("REFERENCE_RESEARCH_SKIPPED", r_ref.stdout)

            # Stage 04 roadmap with non-UI platforms + valid optional UI Mode column
            roadmap = base / "docs" / "product" / "proposal-roadmap.md"
            roadmap.write_text(
                "# Proposal Roadmap\n\n"
                "## Candidate Changes\n\n"
                "| Change ID | Scope & Value | Target Platforms | UI Mode | Dependencies | Code Target | Demo Path |\n"
                "|---|---|---|---|---|---|---|\n"
                "| sync-core | Sync engine | api; cli | no-ui | none | server/sync/ | CLI demo |\n\n"
                "## Ordering Rationale\n\n- None\n",
                encoding="utf-8",
            )
            copy_workflow_runtime(base)
            r_rm = subprocess.run(
                [sys.executable, str(base / "scripts" / "check-roadmap.py"), "--strict"],
                capture_output=True, text=True, cwd=str(base),
            )
            self.assertEqual(r_rm.returncode, 0, r_rm.stdout + r_rm.stderr)

            # Invalid UI Mode in roadmap must fail closed
            roadmap.write_text(roadmap.read_text(encoding="utf-8").replace("| no-ui |", "| bogus-mode |"), encoding="utf-8")
            r_rm_bad = subprocess.run(
                [sys.executable, str(base / "scripts" / "check-roadmap.py"), "--strict"],
                capture_output=True, text=True, cwd=str(base),
            )
            self.assertNotEqual(r_rm_bad.returncode, 0)
            self.assertIn("UI Mode", r_rm_bad.stdout)

    def test_stage03_no_ui_frontend_na_and_set_ui_mode_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            copy_workflow_runtime(base)
            (base / "workflow-state.json").write_text(
                (ROOT / "templates" / "workflow" / "workflow-state.default.json").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            write_manifest(base, ui_mode="design-first", status="DRAFT")

            # Set mixed mode via CLI
            r_set = subprocess.run(
                [
                    sys.executable, str(base / "scripts" / "workflow.py"),
                    "set-ui-mode", "--mode", "mixed",
                    "--platform-mode", "app=design-first",
                    "--platform-mode", "web=requirements-direct",
                    "--reason", "Foreground mobile designed, back-office direct",
                    "--by", "Owner",
                ],
                capture_output=True, text=True, cwd=str(base),
            )
            self.assertEqual(r_set.returncode, 0, r_set.stdout + r_set.stderr)
            self.assertIn("UI_MODE=mixed", r_set.stdout)
            manifest = json.loads((base / "docs" / "architecture" / "baseline-manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["ui_mode"], "mixed")
            self.assertEqual(manifest["ui_platform_modes"], {"app": "design-first", "web": "requirements-direct"})

            # Check no-ui manifest with frontend domain status N/A & empty files passes freeze + check-required-files
            for rel, content in (
                ("docs/product/BASELINE-BRIEF.md", "# Brief\n"),
                ("docs/product/requirements.md", "# Req\n"),
                ("docs/product/domain-model.csv", "data_object_id\nDO-001\n"),
                ("docs/product/open-questions.md", "# Q\n"),
                ("docs/architecture/architecture.md", "# Arch\n"),
                ("docs/architecture/technology-decisions.md", "# Tech\n"),
                ("docs/architecture/conventions.md", "# Conv\n"),
                ("docs/architecture/code-layout.json", '{"version":1,"strategy":"footprint"}\n'),
                ("process/TEMPLATE-POLICY.md", "# Policy\n"),
                ("process/OUTPUT-TEMPLATE-MATRIX.csv", "a\n1\n"),
            ):
                p = base / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(content, encoding="utf-8")
            ev_file = base / "workflow" / "evidence" / "03-approval.md"
            ev_file.parent.mkdir(parents=True, exist_ok=True)
            ev_file.write_text("# Approved\n", encoding="utf-8")
            ev_rel = "workflow/evidence/03-approval.md"
            no_ui_manifest = {
                "schema_version": "1.0",
                "governance_profile": "unified",
                "ui_mode": "no-ui",
                "project_id": "backend-only",
                "overall_version": "1.0.0",
                "status": "DRAFT",
                "approval": {"approver": "Lead", "approved_at": "2026-12-17", "evidence": ev_rel},
                "constraint_registry": {"path": "", "sha256": ""},
                "domains": {
                    "product": {"version": "1.0.0", "status": "DRAFT", "owner": "PM", "approver": "PM", "approved_at": "2026-12-17", "effective_revision": "rev-1", "approval_evidence": ev_rel, "files": [{"path": "docs/product/requirements.md", "sha256": ""}]},
                    "architecture": {"version": "1.0.0", "status": "DRAFT", "owner": "Arch", "approver": "Arch", "approved_at": "2026-12-17", "effective_revision": "rev-1", "approval_evidence": ev_rel, "files": [{"path": "docs/architecture/architecture.md", "sha256": ""}]},
                    "data_domain": {"version": "1.0.0", "status": "DRAFT", "owner": "Arch", "approver": "Arch", "approved_at": "2026-12-17", "effective_revision": "rev-1", "approval_evidence": ev_rel, "files": [{"path": "docs/architecture/architecture.md", "sha256": ""}]},
                    "api": {"version": "1.0.0", "status": "DRAFT", "owner": "Arch", "approver": "Arch", "approved_at": "2026-12-17", "effective_revision": "rev-1", "approval_evidence": ev_rel, "files": [{"path": "docs/architecture/conventions.md", "sha256": ""}]},
                    "frontend": {"version": "1.0.0", "status": "N/A", "owner": "N/A", "approver": "Arch", "approved_at": "2026-12-17", "effective_revision": "rev-1", "approval_evidence": ev_rel, "files": []},
                    "test_quality": {"version": "1.0.0", "status": "DRAFT", "owner": "QA", "approver": "QA", "approved_at": "2026-12-17", "effective_revision": "rev-1", "approval_evidence": ev_rel, "files": [{"path": "docs/architecture/conventions.md", "sha256": ""}]},
                },
                "amendment_history": [],
            }
            (base / "docs" / "architecture" / "baseline-manifest.json").write_text(
                json.dumps(no_ui_manifest, indent=2), encoding="utf-8"
            )
            r_reqf = run_py("check-required-files.py", ["--root", str(base), "--strict"])
            self.assertEqual(r_reqf.returncode, 0, r_reqf.stdout + r_reqf.stderr)

            r_frz = subprocess.run(
                [sys.executable, str(base / "scripts" / "baseline-governance.py"),
                 "freeze", "--promote-drafts", "--approved-by", "Lead", "--approved-at", "2026-12-17", "--evidence", ev_rel],
                capture_output=True, text=True, cwd=str(base),
            )
            self.assertEqual(r_frz.returncode, 0, r_frz.stdout + r_frz.stderr)

            # Once FROZEN, set-ui-mode must refuse
            r_refuse = subprocess.run(
                [sys.executable, str(base / "scripts" / "workflow.py"),
                 "set-ui-mode", "--mode", "design-first", "--reason", "late change"],
                capture_output=True, text=True, cwd=str(base),
            )
            self.assertNotEqual(r_refuse.returncode, 0)
            self.assertIn("FROZEN", r_refuse.stderr)

    def test_requirements_direct_full_lifecycle_06_to_10(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            cid = "admin-crud"
            copy_workflow_runtime(base)
            write_frozen_baseline_and_binding(base, cid, ui_mode="requirements-direct")
            write_stage06_workflow_state(base, cid, ui_mode="requirements-direct")
            cdir = base / "openspec" / "changes" / cid
            ddir = cdir / "design"
            evdir = ddir / "evidence"
            evdir.mkdir(parents=True, exist_ok=True)
            write_minimal_openapi(cdir)
            (ddir / "user-stories.md").write_text(
                "# User Stories\n\n- Target platforms: web\n\n"
                "| US ID | User role | Story | Flow | AC IDs | Status | Approval |\n"
                "|---|---|---|---|---|---|---|\n"
                "| US-001 | admin | View items | FLOW-001 | AC-001 | APPROVED | PM |\n\n"
                "## Acceptance Criteria\n\n### AC-001\n- Given: admin\n- When: open list\n- Then: items shown\n",
                encoding="utf-8",
            )
            # Simulate template collision: untouched PENDING figma-audit.md + template figma-layout.csv
            shutil.copy2(ROOT / "templates/change-assets/design/figma-audit.md", ddir / "figma-audit.md")
            shutil.copy2(ROOT / "templates/change-assets/design/figma-layout.csv", ddir / "figma-layout.csv")

            # Stage 06 skip-stage auto-infers --mode requirements-direct, overwrites PENDING template & removes untouched layout CSV
            r_skip = subprocess.run(
                [
                    sys.executable, str(base / "scripts" / "workflow.py"),
                    "skip-stage", "--step", "06-figma-design-review", "--change-id", cid,
                    "--reason", "Back-office CRUD built directly from requirements",
                ],
                capture_output=True, text=True, cwd=str(base),
            )
            self.assertEqual(r_skip.returncode, 0, r_skip.stdout + r_skip.stderr)
            self.assertIn("SKIP_MODE=requirements-direct", r_skip.stdout)
            self.assertFalse((ddir / "figma-layout.csv").exists())
            self.assertIn("DIRECT_FROM_REQUIREMENTS", (ddir / "figma-audit.md").read_text(encoding="utf-8"))

            # Stage 07: design.md WITHOUT ### Design Tokens or figma-layout.csv, WITH PAGE-001 route & ui-actions.csv
            (cdir / "design.md").write_text(
                "# Design\n\n"
                "## Design Decisions\n\n"
                "### Scope and Non-Goals\n- Admin item list.\n\n"
                "### Key Decisions and Trade-offs\n- Direct UI with Element Plus.\n\n"
                "### Existing Code Change Impact\nN/A — new module.\n\n"
                "## Interface Design\n\n### Interface Inventory\n- `api/openapi.yaml` (`listItems`)\n\n"
                "## Frontend Detailed Design\n\n"
                "### Event Handling\n- `PAGE-001-INIT` loads items on mount; `PAGE-001-BTN-REFRESH` refreshes.\n\n"
                "### Responsive and Viewport Rules\n"
                "| PAGE | Platform | Viewport | Route |\n|---|---|---|---|\n"
                "| PAGE-001 | web | 1440×900 | /admin/items |\n\n"
                "## Backend Detailed Design\n\n"
                "### Data Model and Migration\n- items table.\n\n"
                "### Domain Types and Methods\n- ItemDto.\n\n"
                "## Test Design\n\n### Test Strategy\n- See `design/test-cases.csv`.\n",
                encoding="utf-8",
            )
            (ddir / "ui-actions.csv").write_text(
                "page_id,element_id,element_type,label,event,action_type,target,options_source,request_fields,response_fields,feedback,notes\n"
                "PAGE-001,PAGE-001-INIT,lifecycle,Load items,onMounted,api,listItems,N/A,NONE,items.id,loading spinner and error toast,initial load\n"
                "PAGE-001,PAGE-001-BTN-REFRESH,button,Refresh,click,api,listItems,N/A,NONE,items.id,table refresh and toast,refresh list\n",
                encoding="utf-8",
            )
            (ddir / "test-cases.csv").write_text(
                "test_id,level,ac_ids,page_ids,api_ids,steps,expected,fakes_env,manual_reason,automation,status\n"
                "TEST-001,integration,AC-001,PAGE-001,listItems,Open /admin/items,Items rendered,real-db,N/A,auto,planned\n",
                encoding="utf-8",
            )
            self.assertEqual(run_py("check-design-sections.py", ["--change", cid, "--root", str(base), "--strict"]).returncode, 0)
            r_ua = run_py("check-ui-actions.py", ["--change", cid, "--root", str(base), "--strict"])
            self.assertEqual(r_ua.returncode, 0, r_ua.stdout + r_ua.stderr)
            r_tc = run_py("check-test-cases.py", ["--change", cid, "--root", str(base), "--strict"])
            self.assertEqual(r_tc.returncode, 0, r_tc.stdout + r_tc.stderr)

            # Negative check: deleting ui-actions.csv MUST fail Stage 07 design-sections & ui-actions!
            saved_actions = (ddir / "ui-actions.csv").read_text(encoding="utf-8")
            (ddir / "ui-actions.csv").unlink()
            self.assertNotEqual(run_py("check-design-sections.py", ["--change", cid, "--root", str(base)]).returncode, 0)
            self.assertNotEqual(run_py("check-ui-actions.py", ["--change", cid, "--root", str(base)]).returncode, 0)
            (ddir / "ui-actions.csv").write_text(saved_actions, encoding="utf-8")

            # Stage 08/09: wiring evidence PASS + test execution PASS -> code-review & independent-verification PASS WITHOUT figma-layout-check.json
            diff_sha = hashlib.sha256(b"demo-diff").hexdigest()
            (evdir / "implementation-diff.json").write_text(json.dumps({"diff_sha256": diff_sha}), encoding="utf-8")
            (evdir / "ui-wiring-check.json").write_text(
                json.dumps({"change_id": cid, "verdict": "PASS"}), encoding="utf-8"
            )
            (evdir / "independent-test-execution-check.json").write_text(
                json.dumps({
                    "change_id": cid, "verdict": "PASS", "independent": True,
                    "verifier_identity": "verifier-1", "builder_identity": "builder-1",
                    "passed_test_ids": ["TEST-001"], "ac_to_passed_tests": {"AC-001": ["TEST-001"]},
                    "test_runs": [{"command": "python scripts/check-test-execution.py --change admin-crud --independent", "exit_code": 0, "log": f"openspec/changes/{cid}/design/evidence/independent-test-execution-check.json"}],
                }),
                encoding="utf-8",
            )
            (evdir / "code-review.md").write_text(
                f"# Code Review\n\n"
                f"- Change ID: {cid}\n"
                f"- Reviewer/tool: verifier-1\n"
                f"- Builder identity: builder-1\n"
                f"- Review date/commit: 2026-12-17 / abc1234\n"
                f"- Review conclusion: PASS\n"
                f"- Findings: none\n\n"
                f"## Findings by severity\n\n- None\n\n"
                f"## Spec compliance, security, data consistency, failure paths\n\n"
                f"- Verified `ui-wiring-check.json` and real API list loading.\n",
                encoding="utf-8",
            )
            r_cr = run_py("check-code-review.py", ["--change", cid, "--root", str(base), "--strict"])
            self.assertEqual(r_cr.returncode, 0, r_cr.stdout + r_cr.stderr)

            r_bundle = run_py("gen-verification-bundle.py", [cid, "--verifier", "verifier-1", "--builder", "builder-1", "--source-revision", "abc1234", "--root", str(base)])
            self.assertEqual(r_bundle.returncode, 0, r_bundle.stdout + r_bundle.stderr)
            r_iv = run_py(
                "check-independent-verification.py",
                [
                    "--report", f"openspec/changes/{cid}/design/evidence/independent-verification-report.md",
                    "--evidence", f"openspec/changes/{cid}/design/evidence/independent-verification.json",
                    "--root", str(base),
                ],
            )
            self.assertEqual(r_iv.returncode, 0, r_iv.stdout + r_iv.stderr)

            # Negative check: removing ui_wiring_check from independent-verification.json MUST FAIL!
            iv_path = evdir / "independent-verification.json"
            iv_doc = json.loads(iv_path.read_text(encoding="utf-8"))
            saved_wiring = iv_doc.pop("ui_wiring_check")
            iv_path.write_text(json.dumps(iv_doc, indent=2), encoding="utf-8")
            r_iv_no_wire = run_py(
                "check-independent-verification.py",
                ["--report", f"openspec/changes/{cid}/design/evidence/independent-verification-report.md", "--evidence", str(iv_path), "--root", str(base)],
            )
            self.assertNotEqual(r_iv_no_wire.returncode, 0)
            self.assertIn("ui_wiring_check", r_iv_no_wire.stdout)
            iv_doc["ui_wiring_check"] = saved_wiring
            iv_path.write_text(json.dumps(iv_doc, indent=2), encoding="utf-8")

            # Stage 10: gen-acceptance renders functional verification for PAGE-001, check-acceptance PASSES
            r_ga = run_py("gen-acceptance.py", [cid, "--owner", "Owner", "--base-url", "http://127.0.0.1:5173", "--root", str(base)])
            self.assertEqual(r_ga.returncode, 0, r_ga.stdout + r_ga.stderr)
            acc_text = (evdir / "acceptance.md").read_text(encoding="utf-8")
            self.assertIn("PAGE-001", acc_text)
            self.assertIn("requirements-direct", acc_text)
            self.assertIn("functional verification", acc_text)
            r_acc = run_py("check-acceptance.py", [cid, "--root", str(base)])
            self.assertEqual(r_acc.returncode, 0, r_acc.stdout + r_acc.stderr)

    def test_no_ui_full_lifecycle_06_to_10(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            cid = "worker-sync"
            copy_workflow_runtime(base)
            write_frozen_baseline_and_binding(base, cid, ui_mode="no-ui")
            write_stage06_workflow_state(base, cid, ui_mode="no-ui")
            cdir = base / "openspec" / "changes" / cid
            ddir = cdir / "design"
            evdir = ddir / "evidence"
            evdir.mkdir(parents=True, exist_ok=True)
            (ddir / "user-stories.md").write_text(
                "# User Stories\n\n- Target platforms: api; worker\n\n"
                "| US ID | Role | Story | Flow | AC IDs | Status | Approval |\n"
                "|---|---|---|---|---|---|---|\n"
                "| US-001 | sys | Sync | FLOW-001 | AC-001 | APPROVED | PM |\n\n"
                "## Acceptance Criteria\n\n### AC-001\n- Given: job\n- When: run\n- Then: ok\n",
                encoding="utf-8",
            )
            shutil.copy2(ROOT / "templates/change-assets/design/figma-audit.md", ddir / "figma-audit.md")
            shutil.copy2(ROOT / "templates/change-assets/design/figma-layout.csv", ddir / "figma-layout.csv")
            shutil.copy2(ROOT / "templates/change-assets/design/ui-actions.csv", ddir / "ui-actions.csv")

            r_skip = subprocess.run(
                [
                    sys.executable, str(base / "scripts" / "workflow.py"),
                    "skip-stage", "--step", "06-figma-design-review", "--change-id", cid,
                    "--reason", "Backend worker only",
                ],
                capture_output=True, text=True, cwd=str(base),
            )
            self.assertEqual(r_skip.returncode, 0, r_skip.stdout + r_skip.stderr)
            self.assertIn("SKIP_MODE=no-ui", r_skip.stdout)
            self.assertFalse((ddir / "figma-layout.csv").exists())
            self.assertFalse((ddir / "ui-actions.csv").exists())

            (cdir / "design.md").write_text(
                "# Design\n\n"
                "## Design Decisions\n\n### Scope and Non-Goals\n- Worker.\n\n### Key Decisions and Trade-offs\n- Queue.\n\n### Existing Code Change Impact\nN/A — new.\n\n"
                "## Interface Design\n\nN/A — background worker.\n\n"
                "## Frontend Detailed Design\n\nN/A — no-ui backend worker.\n\n"
                "## Backend Detailed Design\n\n### Data Model and Migration\n- jobs table.\n\n### Domain Types and Methods\n- Worker.\n\n"
                "## Test Design\n\n### Test Strategy\n- Worker unit tests.\n",
                encoding="utf-8",
            )
            self.assertEqual(run_py("check-design-sections.py", ["--change", cid, "--root", str(base), "--strict"]).returncode, 0)
            r_ua = run_py("check-ui-actions.py", ["--change", cid, "--root", str(base), "--strict"])
            self.assertEqual(r_ua.returncode, 0, r_ua.stdout)
            self.assertIn("N/A", r_ua.stdout)
            r_uw = run_py("check-ui-wiring.py", ["--change", cid, "--root", str(base), "--strict"])
            self.assertEqual(r_uw.returncode, 0, r_uw.stdout)
            self.assertIn("N/A", r_uw.stdout)

    def test_mixed_mode_direct_only_and_cross_platform(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            copy_workflow_runtime(base)
            write_manifest(base, ui_mode="mixed", ui_platform_modes={"app": "design-first", "web": "requirements-direct"})

            # Case A: admin-only web Change -> has_visual_design=False, next-step suggests skip --mode requirements-direct
            cid_web = "admin-only"
            write_stage06_workflow_state(base, cid_web)
            ddir_w = base / "openspec" / "changes" / cid_web / "design"
            ddir_w.mkdir(parents=True, exist_ok=True)
            (ddir_w / "user-stories.md").write_text("- Target platforms: web\n", encoding="utf-8")
            r_ns = subprocess.run([sys.executable, str(base / "scripts" / "next-step.py")], capture_output=True, text=True, cwd=str(base))
            self.assertEqual(r_ns.returncode, 0, r_ns.stdout + r_ns.stderr)
            self.assertIn("SUGGESTED_SKIP_CMD=", r_ns.stdout)
            self.assertIn("--mode requirements-direct", r_ns.stdout)

            # Case B: cross-platform app; web Change -> Stage 06 requires HTML PAGE only for app, NOT web!
            cid_mix = "dual-client"
            cdir = base / "openspec" / "changes" / cid_mix
            ddir = cdir / "design"
            (ddir / "ui-html" / "app").mkdir(parents=True, exist_ok=True)
            write_minimal_openapi(cdir)
            (ddir / "user-stories.md").write_text(
                "# User Stories\n\n- Target platforms: app; web\n\n"
                "| US ID | Role | Story | Flow | AC IDs | Status | Approval |\n"
                "|---|---|---|---|---|---|---|\n"
                "| US-001 | user | View items | FLOW-001 | AC-001 | APPROVED | PM |\n\n"
                "## Acceptance Criteria\n\n### AC-001\n- Given: user\n- When: open\n- Then: list\n",
                encoding="utf-8",
            )
            (ddir / "ui-html" / "README.md").write_text("# UI\n", encoding="utf-8")
            (ddir / "ui-html" / "index.html").write_text("<!doctype html><html><body>index</body></html>", encoding="utf-8")
            (ddir / "ui-html" / "tokens.css").write_text(":root { --brand: #116633; --space: 16px; }\n", encoding="utf-8")
            (ddir / "ui-html" / "app" / "PAGE-001.html").write_text(
                '<!doctype html><html><head><link rel="stylesheet" href="../tokens.css"></head>'
                '<body><div data-node-id="app-header">Items</div></body></html>',
                encoding="utf-8",
            )
            (ddir / "figma-layout.csv").write_text(
                "page_id,platform,viewport,route,element_id,figma_node_id,x,y,width,height,dom_selector,assert_geometry,assert_text,tolerance_px,text_content,font_size,font_weight,notes\n"
                "PAGE-001,app,375x812,/pages/items,PAGE-001-E01,app-header,0,0,375,64,AUTO,Y,Y,2,Items,18px,600,header\n",
                encoding="utf-8",
            )
            (ddir / "figma-audit.md").write_text(
                "# UI Contract\n\n"
                "## Design Source and Selection\n\n"
                "- Design source status: APPROVED\n"
                "- Design source: Design-to-HTML\n"
                "- HTML provenance: AI-authored from requirements\n"
                "- Direct platforms: web\n\n"
                "## PAGEs and Nodes\n\n"
                "| PAGE ID | Platform | Design source ref | Viewport | State |\n"
                "|---|---|---|---|---|\n"
                "| PAGE-001 | app | `ui-html/app/PAGE-001.html` | 375×812 | default |\n\n"
                "## HTML Read Records\n\n"
                "| Step | Target | Result | Time | Status |\n|---|---|---|---|---|\n"
                "| Headless render + DOM measure | `ui-html/app/PAGE-001.html` | measured | 2026-12-17 | Success |\n\n"
                "## State Coverage\n\n"
                "| PAGE ID | State | Has frame | Notes |\n|---|---|---|---|\n"
                "| PAGE-001 | default | Yes | ok |\n\n"
                "## Requirements Coverage\n\n"
                "| Requirement | Type | Platform | PAGE / Block | Coverage | Evidence / notes |\n"
                "|---|---|---|---|---|---|\n"
                "| AC-001 | AC | app | PAGE-001/PAGE-001-E01 | FULL | app screen |\n"
                "| US-001 | US | app | PAGE-001 | FULL | app screen |\n\n"
                "## Requirements-UI Consistency Check\n\n"
                "- Overall consistency: CONSISTENT\n\n"
                "| Dimension | Requirement Ref | UI Ref | Status | Findings / Discrepancy |\n"
                "|---|---|---|---|---|\n"
                "| Scope & Entry | US-001 | PAGE-001 | CONSISTENT | ok |\n"
                "| Data & Fields | AC-001 | PAGE-001 | CONSISTENT | ok |\n"
                "| Actions & Flow | AC-001 | PAGE-001 | CONSISTENT | ok |\n"
                "| Business Rules & Boundaries | AC-001 | PAGE-001 | CONSISTENT | ok |\n"
                "| States & Exceptions | AC-001 | PAGE-001 | CONSISTENT | ok |\n"
                "| Platform & Role | app | PAGE-001 | CONSISTENT | web direct |\n\n"
                "## Differences and Pending Confirmation\n\n- None\n\n"
                "## UI Review\n\n"
                "- UI review status: APPROVED\n"
                "- Reviewer: Design Lead\n"
                "- Coverage review status: APPROVED\n"
                "- Coverage reviewed by: Design Lead\n"
                "- Review evidence: inline\n",
                encoding="utf-8",
            )
            # Stage 06 audit MUST PASS even though web has no HTML PAGE!
            r_s06 = run_py("check-figma-audit.py", ["--change", cid_mix, "--root", str(base), "--strict", "--require-framework"])
            self.assertEqual(r_s06.returncode, 0, r_s06.stdout + r_s06.stderr)

            # Stage 07: design.md declares PAGE-001 (app visual) + PAGE-002 (web direct), ui-actions covers both!
            (cdir / "design.md").write_text(
                "# Design\n\n"
                "## Design Decisions\n\n### Scope and Non-Goals\n- Dual.\n\n### Key Decisions and Trade-offs\n- Mixed.\n\n### Existing Code Change Impact\nN/A — new.\n\n"
                "## Interface Design\n\n### Interface Inventory\n- `api/openapi.yaml`\n\n"
                "## Frontend Detailed Design\n\n"
                "### Design Tokens and Implementation Mapping\n- `tokens.css`: `--brand`, `16px`.\n\n"
                "### Event Handling\n- `PAGE-001-INIT`, `PAGE-002-INIT`.\n\n"
                "### Responsive and Viewport Rules\n"
                "| PAGE | Platform | Viewport | Route |\n|---|---|---|---|\n"
                "| PAGE-001 | app | 375×812 | /pages/items |\n"
                "| PAGE-002 | web | 1440×900 | /admin/items |\n\n"
                "## Backend Detailed Design\n\n### Data Model and Migration\n- items.\n\n### Domain Types and Methods\n- ItemDto.\n\n"
                "## Test Design\n\n### Test Strategy\n- See test-cases.csv.\n",
                encoding="utf-8",
            )
            (ddir / "ui-actions.csv").write_text(
                "page_id,element_id,element_type,label,event,action_type,target,options_source,request_fields,response_fields,feedback,notes\n"
                "PAGE-001,PAGE-001-INIT,lifecycle,App init,onLoad,api,listItems,N/A,NONE,items.id,loading spinner,app load\n"
                "PAGE-002,PAGE-002-INIT,lifecycle,Web init,onMounted,api,listItems,N/A,NONE,items.id,table skeleton,web load\n",
                encoding="utf-8",
            )
            r_ua = run_py("check-ui-actions.py", ["--change", cid_mix, "--root", str(base), "--strict"])
            self.assertEqual(r_ua.returncode, 0, r_ua.stdout + r_ua.stderr)

            # Stage 10: acceptance covers PAGE-001 (machine evidence sign-off) + PAGE-002 (functional verification)
            evdir = ddir / "evidence"
            evdir.mkdir(parents=True, exist_ok=True)
            (evdir / "figma-layout-check.json").write_text(
                json.dumps({
                    "change_id": cid_mix, "result": "PASS",
                    "pages": [{"page_id": "PAGE-001", "result": "PASS", "element_count": 1, "max_delta_px": 0.5, "tolerance_px": 2, "missing_elements": []}],
                }),
                encoding="utf-8",
            )
            (evdir / "ui-wiring-check.json").write_text(json.dumps({"change_id": cid_mix, "verdict": "PASS"}), encoding="utf-8")
            (evdir / "independent-verification.json").write_text(
                json.dumps({
                    "change_id": cid_mix, "verdict": "PASS", "source_revision": "abc",
                    "acceptance_checks": [{"id": "AC-001", "result": "PASS", "evidence": "ok"}],
                    "layout_checks": [{"page_id": "PAGE-001", "result": "PASS"}],
                }),
                encoding="utf-8",
            )
            r_ga = run_py("gen-acceptance.py", [cid_mix, "--owner", "Owner", "--root", str(base)])
            self.assertEqual(r_ga.returncode, 0, r_ga.stdout + r_ga.stderr)
            acc_text = (evdir / "acceptance.md").read_text(encoding="utf-8")
            self.assertIn("PAGE-001", acc_text)
            self.assertIn("machine evidence sign-off", acc_text)
            self.assertIn("PAGE-002", acc_text)
            self.assertIn("functional verification", acc_text)
            r_acc = run_py("check-acceptance.py", [cid_mix, "--root", str(base)])
            self.assertEqual(r_acc.returncode, 0, r_acc.stdout + r_acc.stderr)

    def test_stage06_lightweight_prototype_and_handoff_consistency_review(self) -> None:
        """Stage 06 skips internal design-file structure audit, enforces 6-dim consistency review,
        and renders the consistency summary + UI-DIFF table directly in render-handoff.py for user review."""
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            cid = "proto-portal"
            write_manifest(base, ui_mode="design-first")
            (base / "process").mkdir(parents=True, exist_ok=True)
            (base / "process" / "WORKFLOW-STAGES.json").write_text(
                (ROOT / "process" / "WORKFLOW-STAGES.json").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            cdir = base / "openspec" / "changes" / cid
            ddir = cdir / "design"
            evdir = ddir / "evidence"
            evdir.mkdir(parents=True, exist_ok=True)
            (ddir / "user-stories.md").write_text(
                "# User Stories\n\n- Target platforms: web\n\n"
                "| US ID | Role | Story | Refs | AC IDs | Status | Approval |\n"
                "|---|---|---|---|---|---|---|\n"
                "| US-001 | operator | Manage plots | FLOW-001 | AC-001 | APPROVED | PM |\n\n"
                "## Acceptance Criteria\n\n### AC-001\n- Given: operator\n- When: opens plots\n- Then: list shown\n",
                encoding="utf-8",
            )
            # Non-HTML prototype URL: ZERO ui-html/, ZERO tokens.css, ZERO figma-code/, ZERO figma-layout.csv!
            (ddir / "figma-audit.md").write_text(
                "# UI / Prototype Handoff\n\n"
                "## Design Source and Selection\n\n"
                "- Design source status: APPROVED\n"
                "- Design source: Figma Prototype\n"
                "- Design source input: https://www.figma.com/proto/demo123/Plots\n\n"
                "## PAGEs and Nodes\n\n"
                "| PAGE ID | Platform | Design source ref | Notes |\n"
                "|---|---|---|---|\n"
                "| PAGE-001 Plots | web | https://www.figma.com/proto/demo123/Plots?node-id=10:1 | default, empty |\n\n"
                "## Requirements Coverage\n\n"
                "| Requirement | Type | Platform | PAGE / Block | Coverage | Evidence / notes |\n"
                "|---|---|---|---|---|---|\n"
                "| AC-001 | AC | web | PAGE-001 | FULL | Plots table |\n"
                "| US-001 | US | web | PAGE-001 | FULL | Derived from AC-001 |\n\n"
                "## UI Review\n\n"
                "- UI review status: APPROVED_WITH_DIFFS\n"
                "- Reviewer: Product Owner\n"
                "- Review date: 2026-12-18\n"
                "- Coverage review status: APPROVED\n"
                "- Coverage reviewed by: Product Owner / 2026-12-18\n"
                "- Review evidence: `design/evidence/ui-review.md`\n",
                encoding="utf-8",
            )
            # 1. Missing ui-review.md consistency check MUST FAIL Stage 06!
            r_missing = run_py("check-figma-audit.py", ["--change", cid, "--root", str(base), "--strict", "--require-framework"])
            self.assertNotEqual(r_missing.returncode, 0, r_missing.stdout + r_missing.stderr)

            # 2. Complete 6-dimension consistency check with documented UI-DIFF-001 -> PASS + advisory!
            (evdir / "ui-review.md").write_text(
                "# UI Review Report & Requirements-UI Consistency Check\n\n"
                f"- Change ID: {cid}\n"
                "- Reviewer: Product Owner\n"
                "- Review date: 2026-12-18\n"
                "- UI review status: APPROVED_WITH_DIFFS\n"
                "- Overall consistency: CONSISTENT_WITH_DIFFS\n\n"
                "## Requirements-UI Consistency Check\n\n"
                "| Dimension | Requirement Ref | UI Ref | Status | Findings / Discrepancy |\n"
                "|---|---|---|---|---|\n"
                "| Scope & Entry | US-001, AC-001 | PAGE-001 | CONSISTENT | Entry matches |\n"
                "| Data & Fields | AC-001 | PAGE-001 | PARTIAL | UI-DIFF-001: soil pH column moved to detail drawer |\n"
                "| Actions & Flow | AC-001 | PAGE-001 | CONSISTENT | Actions match |\n"
                "| Business Rules & Boundaries | AC-001 | PAGE-001 | CONSISTENT | Validation matches |\n"
                "| States & Exceptions | AC-001 | PAGE-001 | CONSISTENT | Empty/error covered |\n"
                "| Platform & Role | web | PAGE-001 | CONSISTENT | Role matches |\n\n"
                "## Discrepancies & Decisions\n\n"
                "| Diff ID | Dimension | Requirement vs UI | Impact | Decision / Disposition |\n"
                "|---|---|---|---|---|\n"
                "| UI-DIFF-001 | Data & Fields | Soil pH moved from list column to drawer | Low | Accepted by Product Owner |\n",
                encoding="utf-8",
            )
            r_ok = run_py("check-figma-audit.py", ["--change", cid, "--root", str(base), "--strict", "--require-framework"])
            self.assertEqual(r_ok.returncode, 0, r_ok.stdout + r_ok.stderr)
            self.assertIn("consistency=CONSISTENT_WITH_DIFFS", r_ok.stdout)
            self.assertIn("WARN (advisory):", r_ok.stdout)

            # 3. render-handoff.py for Stage 06 surfaces consistency verdict & UI-DIFF-001 directly for user review!
            wf_ev = base / "workflow" / "evidence" / cid
            wf_ev.mkdir(parents=True, exist_ok=True)
            (wf_ev / "06-figma-design-review.json").write_text(
                json.dumps({
                    "step_id": "06-figma-design-review",
                    "change_id": cid,
                    "outputs": [{"path": f"openspec/changes/{cid}/design/figma-audit.md", "status": "ready"}],
                    "checks": [{"name": "check-figma-audit", "status": "passed", "exit_code": 0, "log": "ok.log"}],
                }),
                encoding="utf-8",
            )
            r_ho = run_py("render-handoff.py", ["--step", "06-figma-design-review", "--change-id", cid, "--root", str(base)])
            self.assertEqual(r_ho.returncode, 0, r_ho.stdout + r_ho.stderr)
            self.assertIn("## Requirements-UI Consistency Review (For User Sign-Off)", r_ho.stdout)
            self.assertIn("CONSISTENT_WITH_DIFFS", r_ho.stdout)
            self.assertIn("UI-DIFF-001", r_ho.stdout)
            self.assertIn("soil ph", r_ho.stdout.lower())

    def test_stage09_advisory_visual_checks_non_blocking_and_stage10_signoff(self) -> None:
        """Stage 08 drops visual gates while keeping ui-wiring HARD; Stage 09 runs visual layout/token
        checks as non-blocking ADVISORY warnings; Stage 10 accepts human sign-off without PASS layout JSON."""
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            cid = "visual-advisory"
            write_manifest(base, ui_mode="design-first")
            (base / "process").mkdir(parents=True, exist_ok=True)
            (base / "process" / "STEP-ARTIFACT-CONTRACTS.json").write_text(
                (ROOT / "process" / "STEP-ARTIFACT-CONTRACTS.json").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            (base / "docs" / "architecture" / "code-layout.json").write_text(
                json.dumps({"version": 1, "strategy": "none"}), encoding="utf-8"
            )
            cdir = base / "openspec" / "changes" / cid
            ddir = cdir / "design"
            evdir = ddir / "evidence"
            evdir.mkdir(parents=True, exist_ok=True)
            (ddir / "user-stories.md").write_text(
                "# Stories\n- Target platforms: web\n\n### AC-001\n- Given/When/Then\n",
                encoding="utf-8",
            )
            (ddir / "figma-audit.md").write_text(
                "## Design Source and Selection\n- Design source status: APPROVED\n- Design source: HTML\n\n"
                "## Design Tokens (Actual Values)\n| Variable | Type | Actual value | CSS mapping |\n|---|---|---|---|\n"
                "| --brand | COLOR | #0B5FFF | var(--brand) |\n\n"
                "## PAGEs and Nodes\n| PAGE-001 | web | `prototype-v1` |\n",
                encoding="utf-8",
            )
            (ddir / "ui-actions.csv").write_text(
                "page_id,element_id,element_type,label,event,action_type,target,feedback,notes\n"
                "PAGE-001,E1,lifecycle,Init,onMounted,local-ui,-,ready,static\n",
                encoding="utf-8",
            )
            (cdir / "design.md").write_text(
                "# Design\n\n"
                "## Design Decisions\n\n### Scope and Non-Goals\n- A.\n\n### Key Decisions and Trade-offs\n- B.\n\n### Existing Code Change Impact\nN/A — new.\n\n"
                "## Interface Design\n\n### Interface Inventory\n- N/A.\n\n"
                "## Frontend Detailed Design\n\n"
                "### Event Handling\n- `E1`.\n\n"
                "### Responsive and Viewport Rules\n| PAGE-001 | web | 1440×900 | /home |\n\n"
                "## Backend Detailed Design\n\nN/A — frontend only.\n\n"
                "## Test Design\n\n### Test Strategy\n- Tests.\n",
                encoding="utf-8",
            )
            # Stage 07 PASSES without figma-layout.csv or token table!
            r_ds = run_py("check-design-sections.py", ["--change", cid, "--root", str(base)])
            self.assertEqual(r_ds.returncode, 0, r_ds.stdout + r_ds.stderr)

            # Stage 08 dry-run plan does NOT include design-tokens or figma-layout!
            r_s08 = run_py("check-stage.py", ["--step", "08", "--change-id", cid, "--root", str(base), "--dry-run", "--json"])
            self.assertEqual(r_s08.returncode, 0, r_s08.stdout + r_s08.stderr)
            s08_ids = {c["id"] for c in json.loads(r_s08.stdout)["checks"]}
            self.assertNotIn("design-tokens", s08_ids)
            self.assertNotIn("figma-layout", s08_ids)

            # Stage 09: build valid HARD evidence + a FAILING advisory figma-layout-check.json + mismatched CSS tokens!
            (evdir / "implementation-diff.json").write_text(
                json.dumps({"change_id": cid, "diff_sha256": "sha-demo"}), encoding="utf-8"
            )
            (evdir / "independent-test-execution-check.json").write_text(
                json.dumps({
                    "change_id": cid, "independent": True, "verdict": "PASS",
                    "verifier_identity": "verifier-1", "builder_identity": "builder-1",
                    "ac_to_passed_tests": {"AC-001": ["TEST-001"]},
                    "passed_test_ids": ["TEST-001"],
                }),
                encoding="utf-8",
            )
            (evdir / "ui-wiring-check.json").write_text(
                json.dumps({"change_id": cid, "verdict": "PASS"}), encoding="utf-8"
            )
            (evdir / "independent-figma-layout-check.json").write_text(
                json.dumps({
                    "change_id": cid, "result": "FAIL",
                    "pages": [{"page_id": "PAGE-001", "result": "FAIL", "element_count": 2, "max_delta_px": 9.0, "tolerance_px": 2, "missing_elements": []}],
                }),
                encoding="utf-8",
            )
            (evdir / "code-review.md").write_text(
                f"# Code Review Evidence\n\n- Change ID: {cid}\n"
                "- Reviewer/tool: verifier-1\n- Builder identity: builder-1\n"
                "- Review date/commit: abc123\n- Review conclusion: PASS\n- Findings: none\n\n"
                "## Findings by severity\n\n| Severity | File/line | Finding | Resolution/evidence | Status |\n|---|---|---|---|---|\n\n"
                "## Spec compliance, security, data consistency, failure paths\n\n"
                "Verified against spec and `evidence/ui-wiring-check.json`.\n",
                encoding="utf-8",
            )
            # gen-verification-bundle.py MUST produce verdict=PASS despite FAIL layout JSON,
            # recording advisory_ui_checks.figma_layout.status == WARN!
            r_gb = run_py("gen-verification-bundle.py", [cid, "--verifier", "verifier-1", "--builder", "builder-1", "--root", str(base)])
            self.assertEqual(r_gb.returncode, 0, r_gb.stdout + r_gb.stderr)
            iv_doc = json.loads((evdir / "independent-verification.json").read_text(encoding="utf-8"))
            self.assertEqual(iv_doc["verdict"], "PASS")
            self.assertEqual(iv_doc["advisory_ui_checks"]["figma_layout"]["status"], "WARN")
            iv_md = (evdir / "independent-verification-report.md").read_text(encoding="utf-8")
            self.assertIn("## UI Visual Reference Checks (Advisory / Non-Blocking)", iv_md)

            # check-stage.py --step 09 with mismatched --tokens MUST exit 0 (advisory-design-tokens -> WARN)!
            mismatch_css = base / "app-tokens.css"
            mismatch_css.write_text(":root { --brand: #FF0000; }\n", encoding="utf-8")
            r_s09 = run_py("check-stage.py", [
                "--step", "09", "--change-id", cid, "--root", str(base),
                "--tokens", str(mismatch_css), "--json",
            ])
            self.assertEqual(r_s09.returncode, 0, r_s09.stdout + r_s09.stderr)
            s09_doc = json.loads(r_s09.stdout)
            self.assertEqual(s09_doc["status"], "PASS")
            checks09 = {c["id"]: c for c in s09_doc["checks"]}
            self.assertEqual(checks09["advisory-design-tokens"]["status"], "WARN")
            self.assertTrue(checks09["advisory-design-tokens"]["advisory"])
            self.assertEqual(checks09["independent-verification"]["status"], "PASS")

            # Stage 10: gen-acceptance.py + check-acceptance.py PASSES even with FAIL advisory layout JSON
            # (or without layout JSON), while surfacing advisory notes for the human reviewer!
            r_ga = run_py("gen-acceptance.py", [cid, "--owner", "Owner", "--root", str(base)])
            self.assertEqual(r_ga.returncode, 0, r_ga.stdout + r_ga.stderr)
            acc_md = (evdir / "acceptance.md").read_text(encoding="utf-8")
            self.assertIn("## UI acceptance", acc_md)
            self.assertIn("## Advisory UI Visual Notes (Stage 09 Non-Blocking)", acc_md)
            r_acc = run_py("check-acceptance.py", [cid, "--root", str(base)])
            self.assertEqual(r_acc.returncode, 0, r_acc.stdout + r_acc.stderr)
            self.assertIn("WARN (advisory):", r_acc.stdout)

    def test_per_change_ui_mode_override_and_conflict(self) -> None:
        sys.path.insert(0, str(SCRIPTS))
        import gate_common as gm  # noqa: E402

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            cid = "quick-tool"
            write_manifest(base, ui_mode="design-first")
            cdir = base / "openspec" / "changes" / cid
            ddir = cdir / "design"
            ddir.mkdir(parents=True, exist_ok=True)
            (cdir / "proposal.md").write_text("# Proposal\n\n- UI mode: requirements-direct\n\n## Target Platforms\n- web\n", encoding="utf-8")
            (ddir / "user-stories.md").write_text("- Target platforms: web\n- UI mode: requirements-direct\n", encoding="utf-8")

            ctx = gm.resolve_ui_context(base, cid)
            self.assertEqual(ctx["project_ui_mode"], "design-first")
            self.assertEqual(ctx["effective_ui_mode"], "requirements-direct")
            self.assertTrue(ctx["has_frontend_ui"])
            self.assertFalse(ctx["has_visual_design"])

            # Conflicting proposal.md vs user-stories.md UI mode fails check-requirements.py
            (base / "docs" / "product").mkdir(parents=True, exist_ok=True)
            (base / "docs" / "product" / "requirements.md").write_text(
                "## Target Platforms\n- In scope: web\n### FLOW-001 F\n| Node ID | Executing role | Input data objects | Output data objects |\n|---|---|---|---|\n| NODE-001-01 | R | DO-001 | DO-001 |\n| BR-001 | R |\n",
                encoding="utf-8",
            )
            (ddir / "user-stories.md").write_text(
                "- Target platforms: web\n- UI mode: design-first\n\n"
                "| US-001 | u | s | FLOW-001 | AC-001 | DRAFT | pm |\n\n### AC-001\n- Given: a\n",
                encoding="utf-8",
            )
            r_bad = run_py("check-requirements.py", ["--change", cid, "--root", str(base)])
            self.assertNotEqual(r_bad.returncode, 0)
            self.assertIn("UI mode", r_bad.stdout)

    def test_stage03_transition_without_constraint_registry_when_optional(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            copy_workflow_runtime(base)
            write_frozen_baseline_and_binding(base, "dummy-chg", ui_mode="no-ui")
            (base / "docs" / "architecture" / "technology-decisions.md").write_text("# Tech\n", encoding="utf-8")
            (base / "docs" / "architecture" / "code-layout.json").write_text('{"version":1,"strategy":"footprint"}\n', encoding="utf-8")
            state = json.loads((ROOT / "templates" / "workflow" / "workflow-state.default.json").read_text(encoding="utf-8"))
            state["project"]["current_step"] = "03-project-architecture-baseline"
            state["project"]["completed_steps"] = ["01-project-bootstrap", "02-requirements-analysis"]
            (base / "workflow-state.json").write_text(json.dumps(state, indent=2), encoding="utf-8")
            # Create valid 02->03 handoff so check_entry passes
            req_path = base / "docs" / "product" / "requirements.md"
            req_sha = hashlib.sha256(req_path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
            (base / "workflow" / "handoffs" / "project").mkdir(parents=True, exist_ok=True)
            (base / "workflow" / "handoffs" / "project" / "02-requirements-analysis--03-project-architecture-baseline.json").write_text(
                json.dumps({
                    "version": "1.0", "from_step": "02-requirements-analysis", "to_step": "03-project-architecture-baseline",
                    "approval": {"required": True, "status": "approved", "approver": "PM", "approved_at": "2026-12-18"},
                    "artifacts": [{"path": "docs/product/requirements.md", "sha256": req_sha}],
                }),
                encoding="utf-8",
            )
            log_file = base / "workflow" / "evidence" / "project" / "03-check.log"
            log_file.parent.mkdir(parents=True, exist_ok=True)
            log_file.write_text("PASS\n", encoding="utf-8")
            ev_path = base / "workflow" / "evidence" / "project" / "03-project-architecture-baseline.json"
            ev_doc = {
                "step_id": "03-project-architecture-baseline",
                "outputs": [
                    {"path": "docs/architecture/architecture.md", "status": "created"},
                    {"path": "docs/architecture/technology-decisions.md", "status": "created"},
                    {"path": "docs/architecture/conventions.md", "status": "created"},
                    {"path": "docs/architecture/code-layout.json", "status": "created"},
                    {"path": "docs/architecture/baseline-manifest.json", "status": "created"},
                    {"path": "docs/architecture/quality-gates.json", "status": "n/a", "waiver_reason": "not adopted"},
                ],
                "checks": [
                    {"name": "03-check", "kind": "automated", "status": "passed", "command": "python scripts/check-stage.py --step 03", "exit_code": 0, "log": "workflow/evidence/project/03-check.log"}
                ],
            }
            ev_path.write_text(json.dumps(ev_doc, indent=2), encoding="utf-8")
            r_rr = subprocess.run(
                [sys.executable, str(base / "scripts" / "workflow.py"),
                 "request-review", "--step", "03-project-architecture-baseline", "--evidence", "workflow/evidence/project/03-project-architecture-baseline.json", "--summary", "Arch ready"],
                capture_output=True, text=True, cwd=str(base),
            )
            self.assertEqual(r_rr.returncode, 0, r_rr.stdout + r_rr.stderr)
            r_ap = subprocess.run(
                [sys.executable, str(base / "scripts" / "workflow.py"),
                 "approve", "--step", "03-project-architecture-baseline", "--approver", "Lead", "--transition"],
                capture_output=True, text=True, cwd=str(base),
            )
            self.assertEqual(r_ap.returncode, 0, r_ap.stdout + r_ap.stderr)
            self.assertIn("COMPLETED=03-project-architecture-baseline", r_ap.stdout)
            self.assertIn("NEXT_STEP=04-proposal-planning", r_ap.stdout)

    def test_stage05_to_07_auto_skips_stage06_when_no_visual_design(self) -> None:
        cases = [
            ("no-ui", "api", None, True, "no-ui"),
            ("requirements-direct", "web", None, True, "requirements-direct"),
            ("mixed", "web", {"app": "design-first", "web": "requirements-direct"}, True, "requirements-direct"),
            ("design-first", "web", None, False, ""),
        ]
        for ui_mode, platforms, platform_modes, expect_skip, expect_skip_mode in cases:
            with self.subTest(ui_mode=ui_mode, platforms=platforms):
                with tempfile.TemporaryDirectory() as tmp:
                    base = Path(tmp)
                    cid = "demo-chg"
                    copy_workflow_runtime(base)
                    write_frozen_baseline_and_binding(base, cid, ui_mode=ui_mode)
                    if platform_modes:
                        mp = base / "docs" / "architecture" / "baseline-manifest.json"
                        mdoc = json.loads(mp.read_text(encoding="utf-8"))
                        mdoc["ui_platform_modes"] = platform_modes
                        mp.write_text(json.dumps(mdoc, indent=2), encoding="utf-8")
                    # Re-init zero-constraint binding so snapshot stays synchronized with manifest
                    subprocess.run(
                        [sys.executable, str(base / "scripts" / "baseline-governance.py"), "init-binding", "--change-id", cid, "--force"],
                        capture_output=True, text=True, cwd=str(base), check=True,
                    )
                    state = json.loads((ROOT / "templates" / "workflow" / "workflow-state.default.json").read_text(encoding="utf-8"))
                    state["project"]["current_step"] = "PROJECT_COMPLETE"
                    state["project"]["completed_steps"] = [
                        "01-project-bootstrap", "02-requirements-analysis",
                        "03-project-architecture-baseline", "04-proposal-planning",
                    ]
                    state["changes"][cid] = {
                        "change_id": cid, "status": "ACTIVE",
                        "current_step": "05-feature-requirements",
                        "completed_steps": [], "skipped_steps": [],
                        "pending_approvals": [], "blocked_items": [], "dependencies": [],
                    }
                    state["active_change_id"] = cid
                    (base / "workflow-state.json").write_text(json.dumps(state, indent=2), encoding="utf-8")
                    rm_path = base / "docs" / "product" / "proposal-roadmap.md"
                    rm_path.write_text("# Roadmap\n", encoding="utf-8", newline="\n")
                    rm_sha = hashlib.sha256(rm_path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
                    (base / "workflow" / "handoffs" / "project").mkdir(parents=True, exist_ok=True)
                    (base / "workflow" / "handoffs" / "project" / "04-proposal-planning--05-feature-requirements.json").write_text(
                        json.dumps({
                            "version": "1.0", "from_step": "04-proposal-planning", "to_step": "05-feature-requirements",
                            "approval": {"required": True, "status": "approved", "approver": "PM", "approved_at": "2026-12-18"},
                            "artifacts": [{"path": "docs/product/proposal-roadmap.md", "sha256": rm_sha}],
                        }),
                        encoding="utf-8",
                    )
                    cdir = base / "openspec" / "changes" / cid
                    (cdir / "specs" / "demo").mkdir(parents=True, exist_ok=True)
                    (cdir / "design").mkdir(parents=True, exist_ok=True)
                    (cdir / "proposal.md").write_text(f"# Proposal\n\n## Target Platforms\n- {platforms}\n", encoding="utf-8")
                    (cdir / "specs" / "demo" / "spec.md").write_text("#### Scenario: Demo\n- GIVEN a\n- WHEN b\n- THEN c\n", encoding="utf-8")
                    (cdir / "tasks.md").write_text("- [ ] T1\n", encoding="utf-8")
                    (cdir / "design" / "user-stories.md").write_text(f"# US\n\n- Target platforms: {platforms}\n", encoding="utf-8")
                    (cdir / "design" / "baseline-impact.md").write_text("# Impact\n\n## Baseline Impact\nCHANGE_ONLY\n", encoding="utf-8")
                    ev_dir = base / "workflow" / "evidence" / cid
                    ev_dir.mkdir(parents=True, exist_ok=True)
                    (ev_dir / "05-check.log").write_text("PASS\n", encoding="utf-8")
                    ev_rel = f"workflow/evidence/{cid}/05-feature-requirements.json"
                    (base / ev_rel).write_text(json.dumps({
                        "step_id": "05-feature-requirements", "change_id": cid,
                        "outputs": [
                            {"path": f"openspec/changes/{cid}/proposal.md", "status": "created"},
                            {"path": f"openspec/changes/{cid}/specs/demo/spec.md", "status": "created"},
                            {"path": f"openspec/changes/{cid}/tasks.md", "status": "created"},
                            {"path": f"openspec/changes/{cid}/design/user-stories.md", "status": "created"},
                            {"path": f"openspec/changes/{cid}/design/baseline-impact.md", "status": "created"},
                            {"path": f"openspec/changes/{cid}/design/baseline-binding.json", "status": "created"},
                        ],
                        "methods": [
                            {
                                "skill": "baseline-impact-classification",
                                "mode": "stage-scoped",
                                "artifact_section": f"openspec/changes/{cid}/design/baseline-impact.md#Baseline Impact",
                                "evidence": f"openspec/changes/{cid}/design/baseline-impact.md",
                            }
                        ],
                        "checks": [
                            {"name": "05-check", "kind": "automated", "status": "passed", "command": "python scripts/check-stage.py --step 05", "exit_code": 0, "log": f"workflow/evidence/{cid}/05-check.log"}
                        ],
                    }, indent=2), encoding="utf-8")
                    r_rr = subprocess.run(
                        [sys.executable, str(base / "scripts" / "workflow.py"),
                         "request-review", "--step", "05-feature-requirements", "--change-id", cid, "--evidence", ev_rel, "--summary", "Req done"],
                        capture_output=True, text=True, cwd=str(base),
                    )
                    self.assertEqual(r_rr.returncode, 0, r_rr.stdout + r_rr.stderr)
                    r_ap = subprocess.run(
                        [sys.executable, str(base / "scripts" / "workflow.py"),
                         "approve", "--step", "05-feature-requirements", "--change-id", cid, "--approver", "PM", "--transition"],
                        capture_output=True, text=True, cwd=str(base),
                    )
                    self.assertEqual(r_ap.returncode, 0, r_ap.stdout + r_ap.stderr)
                    st = json.loads((base / "workflow-state.json").read_text(encoding="utf-8"))
                    lane = st["changes"][cid]
                    if expect_skip:
                        self.assertIn("AUTO_SKIPPED=06-figma-design-review", r_ap.stdout)
                        self.assertIn(f"SKIP_MODE={expect_skip_mode}", r_ap.stdout)
                        self.assertEqual(lane["current_step"], "07-detailed-design")
                        self.assertIn("06-figma-design-review", lane["skipped_steps"])
                        self.assertTrue((base / f"workflow/handoffs/{cid}/06-figma-design-review--07-detailed-design.json").is_file())
                    else:
                        self.assertNotIn("AUTO_SKIPPED=", r_ap.stdout)
                        self.assertEqual(lane["current_step"], "06-figma-design-review")
                        self.assertEqual(lane["skipped_steps"], [])

    def test_stage06_single_file_inline_consistency_audit_and_handoff(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            cid = "inline-ui"
            copy_workflow_runtime(base)
            cdir = base / "openspec" / "changes" / cid
            ddir = cdir / "design"
            ddir.mkdir(parents=True, exist_ok=True)
            (ddir / "user-stories.md").write_text(
                "# US\n\n- Target platforms: web\n\n"
                "| US ID | Role | Story | Flow | AC IDs | Status |\n|---|---|---|---|---|---|\n"
                "| US-001 | user | View | FLOW-001 | AC-001 | APPROVED |\n\n"
                "### AC-001\n- Given: a\n- When: b\n- Then: c\n",
                encoding="utf-8",
            )
            (ddir / "figma-audit.md").write_text(
                "# UI Handoff\n\n- Change ID: inline-ui\n- Target platforms: web\n\n"
                "## Design Source and Selection\n\n"
                "- Design source status: APPROVED\n"
                "- Design source: Prototype\n"
                "- Design source input: https://example.com/proto/inline-ui\n"
                "- Source selected/supplied by, date: Designer / 2026-12-18\n\n"
                "## PAGEs and Nodes\n\n"
                "| PAGE ID | Platform | Design source ref | Notes / States |\n|---|---|---|---|\n"
                "| PAGE-001 | web | https://example.com/proto/p1 | default, empty, error |\n\n"
                "## Requirements Coverage\n\n"
                "| Requirement | Type | Platform | PAGE / Block | States | Coverage | Evidence / notes |\n|---|---|---|---|---|---|---|\n"
                "| AC-001 | AC | web | PAGE-001 | default | FULL | proto p1 |\n"
                "| US-001 | US | web | PAGE-001 | default | FULL | derived |\n\n"
                "## Requirements-UI Consistency Check\n\n"
                "- Overall consistency: `CONSISTENT`\n\n"
                "| Dimension | Status | Findings / Discrepancy |\n|---|---|---|\n"
                "| Scope & Entry | CONSISTENT | Covered |\n"
                "| Data & Fields | CONSISTENT | Covered |\n"
                "| Actions & Flow | CONSISTENT | Covered |\n"
                "| Business Rules & Boundaries | CONSISTENT | Covered |\n"
                "| States & Exceptions | CONSISTENT | Covered |\n"
                "| Platform & Role | CONSISTENT | Covered |\n\n"
                "## Discrepancies & Decisions\n\n- Discrepancies: None\n\n"
                "## UI Review\n\n"
                "- UI review status: APPROVED\n"
                "- Reviewer: PM\n"
                "- Review date: 2026-12-18\n"
                "- Coverage review status: APPROVED\n"
                "- Coverage reviewed by: PM / 2026-12-18\n"
                "- Review evidence: inline\n",
                encoding="utf-8",
            )
            r_fa = run_py("check-figma-audit.py", ["--change", cid, "--root", str(base), "--strict", "--require-framework"])
            self.assertEqual(r_fa.returncode, 0, r_fa.stdout + r_fa.stderr)
            self.assertIn("consistency=CONSISTENT", r_fa.stdout)

            # render-handoff.py surfaces the inline 6-dimension consistency check!
            ev_file = base / "workflow" / "evidence" / cid / "06-figma-design-review.json"
            ev_file.parent.mkdir(parents=True, exist_ok=True)
            ev_file.write_text(json.dumps({
                "step_id": "06-figma-design-review", "change_id": cid,
                "outputs": [{"path": f"openspec/changes/{cid}/design/figma-audit.md", "status": "created"}],
                "checks": [],
            }), encoding="utf-8")
            r_rh = run_py("render-handoff.py", ["--step", "06-figma-design-review", "--change-id", cid, "--root", str(base)])
            self.assertEqual(r_rh.returncode, 0, r_rh.stdout + r_rh.stderr)
            self.assertIn("Requirements-UI Consistency Review (For User Sign-Off)", r_rh.stdout)
            self.assertIn("Scope & Entry", r_rh.stdout)

    def test_stage03_ui_mode_requires_explicit_confirmation(self) -> None:
        for rel in (
            "templates/project-baseline/baseline-manifest.json",
            "templates/project-baseline/lite/baseline-manifest.json",
        ):
            tpl = json.loads((ROOT / rel).read_text(encoding="utf-8"))
            self.assertEqual(tpl["ui_mode"], "REPLACE_WITH_UI_MODE")

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            copy_workflow_runtime(base)
            write_manifest(base, ui_mode="REPLACE_WITH_UI_MODE", status="DRAFT")

            r_audit = run_py("baseline-governance.py", ["audit"], cwd=base)
            self.assertNotEqual(r_audit.returncode, 0)
            self.assertIn("set-ui-mode", r_audit.stdout + r_audit.stderr)

            state = json.loads((ROOT / "templates" / "workflow" / "workflow-state.default.json").read_text(encoding="utf-8"))
            (base / "workflow-state.json").write_text(json.dumps(state, indent=2), encoding="utf-8")

            r_ctx_before = run_py("agent-context.py", ["--stage", "03", "--root", str(base)])
            self.assertIn("UI mode: `UNCONFIRMED`", r_ctx_before.stdout)
            self.assertIn("Project UI mode is not yet confirmed with the user", r_ctx_before.stdout)

            r_set = run_py(
                "workflow.py",
                ["set-ui-mode", "--mode", "requirements-direct", "--reason", "user selected direct"],
                cwd=base,
            )
            self.assertEqual(r_set.returncode, 0, r_set.stdout + r_set.stderr)

            r_ctx_after = run_py("agent-context.py", ["--stage", "03", "--root", str(base)])
            self.assertIn("UI mode: `requirements-direct`", r_ctx_after.stdout)
            self.assertNotIn("Project UI mode is not yet confirmed with the user", r_ctx_after.stdout)

    def test_design_prototype_reuse_mode(self) -> None:
        sys.path.insert(0, str(SCRIPTS))
        try:
            import gate_common as gm
        finally:
            if str(SCRIPTS) in sys.path:
                sys.path.remove(str(SCRIPTS))

        self.assertIn("design-prototype-reuse", gm.UI_MODES)
        for alias in (
            "design-prototype-reuse",
            "design_prototype_reuse",
            "prototype-reuse",
            "design-code-reuse",
            "原型代码复用",
            "复用原型代码",
        ):
            self.assertEqual(gm.normalize_ui_mode(alias), "design-prototype-reuse")

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            copy_workflow_runtime(base)
            cid = "proto-demo"
            cdir = base / "openspec" / "changes" / cid
            ddir = cdir / "design"
            ddir.mkdir(parents=True, exist_ok=True)
            write_manifest(base, ui_mode="design-prototype-reuse", status="DRAFT")

            state = json.loads((ROOT / "templates" / "workflow" / "workflow-state.default.json").read_text(encoding="utf-8"))
            (base / "workflow-state.json").write_text(json.dumps(state, indent=2), encoding="utf-8")

            r_set = run_py(
                "workflow.py",
                ["set-ui-mode", "--mode", "design-prototype-reuse", "--reason", "reuse prototype code"],
                cwd=base,
            )
            self.assertEqual(r_set.returncode, 0, r_set.stdout + r_set.stderr)
            self.assertIn("UI_MODE=design-prototype-reuse", r_set.stdout)

            # Project-level capability flags
            p_ctx = gm.resolve_ui_context(base)
            self.assertEqual(p_ctx["effective_ui_mode"], "design-prototype-reuse")
            self.assertTrue(p_ctx["has_frontend_ui"])
            self.assertTrue(p_ctx["has_visual_design"])
            self.assertFalse(p_ctx["has_visual_fidelity_checks"])

            # Change-level capability flags with declared web platform + figma-audit.md
            (ddir / "user-stories.md").write_text(
                "# User Stories\n\n- Target platforms: `web`\n\n### US-001 Demo\n- AC-001: Works\n",
                encoding="utf-8",
            )
            (ddir / "figma-audit.md").write_text(
                f"# UI Design Audit\n\n- Change ID: {cid}\n- Status: APPROVED\n\n"
                "## Design Source and Selection\n\n"
                "- Prototype code dir: `prototype/web/`\n\n"
                "## PAGEs and Nodes\n\n"
                "| PAGE ID | Platform | Design / Prototype Ref |\n"
                "| --- | --- | --- |\n"
                "| PAGE-001 | web | prototype/web/Dashboard.vue |\n",
                encoding="utf-8",
            )
            (ddir / "ui-actions.csv").write_text(
                "page_id,element_id,element_type,label,event,action_type,target,feedback,notes\n"
                "PAGE-001,EL-001,lifecycle,init,onMounted,local-ui,-,ready,init\n",
                encoding="utf-8",
            )
            c_ctx = gm.resolve_ui_context(base, cid)
            self.assertEqual(c_ctx["effective_ui_mode"], "design-prototype-reuse")
            self.assertTrue(c_ctx["has_frontend_ui"])
            self.assertTrue(c_ctx["has_visual_design"])
            self.assertFalse(c_ctx["has_visual_fidelity_checks"])

            # Stage 09 skips advisory visual fidelity checks even when tokens/layout artifacts exist
            (ddir / "figma-layout.csv").write_text(
                "page_id,route,element_id,figma_node_id,x,y,width,height,dom_selector,assert_geometry,assert_text,tolerance_px,text_content,font_size,font_weight,notes\n",
                encoding="utf-8",
            )
            tok_file = ddir / "tokens.css"
            tok_file.write_text(":root { --primary: #000; }\n", encoding="utf-8")
            r_s09 = run_py(
                "check-stage.py",
                [
                    "--step", "09",
                    "--change-id", cid,
                    "--root", str(base),
                    "--tokens", str(tok_file),
                    "--base-url", "http://localhost:3000",
                    "--dry-run",
                ],
            )
            self.assertEqual(r_s09.returncode, 0, r_s09.stdout + r_s09.stderr)
            self.assertIn("design-prototype-reuse", r_s09.stdout)
            self.assertIn("SKIP", r_s09.stdout)

            # Stage 06 is NOT flagged for skipping
            r_ctx06 = run_py("agent-context.py", ["--stage", "06", "--change", cid, "--root", str(base)])
            self.assertIn("UI mode: `design-prototype-reuse`", r_ctx06.stdout)
            self.assertNotIn("Close Stage 06 with:", r_ctx06.stdout)

            # Stage 08 work card instructs direct prototype code reuse
            r_s08 = run_py("stage08-init.py", [cid, "--root", str(base), "--skip-entry-checks"])
            self.assertEqual(r_s08.returncode, 0, r_s08.stdout + r_s08.stderr)
            self.assertIn("design-prototype-reuse", r_s08.stdout)
            self.assertIn("reuse declared design prototype code directly", r_s08.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
