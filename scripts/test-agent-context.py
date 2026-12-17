#!/usr/bin/env python3
"""Regression tests for scripts/agent-context.py lean bundle and budget."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "agent-context.py"


def contract(max_files: int) -> dict:
    return {
        "steps": [
            {
                "step": "07",
                "skill": "detailed-design",
                "prompt": "prompts/07-detailed-design.md",
                "title": "详细设计",
                "scope": "单个功能 Change",
                "inputs": ["完整契约输入"],
                "outputs": ["openspec/changes/<change-id>/design.md"],
                "next_inputs": ["设计契约"],
                "approval": "技术负责人",
                "gate": "check-design-sections.py",
            }
        ],
        "input_policy": {
            "stage_profiles": {
                "07": {
                    "lean": [
                        "docs/product/BASELINE-BRIEF.md",
                        "openspec/changes/<change-id>/design.md",
                    ],
                    "on_demand": ["docs/architecture/system-context.md"],
                    "max_files": max_files,
                }
            }
        },
    }


def run(root: Path, stage: str = "07") -> subprocess.CompletedProcess[str]:
    command = [sys.executable, str(SCRIPT), "--root", str(root), "--stage", stage]
    if stage != "02":
        command.extend(["--change", "demo"])
    return subprocess.run(
        command,
        capture_output=True, text=True,
    )


def main() -> int:
    failures: list[str] = []
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "process").mkdir(parents=True, exist_ok=True)
        (root / "docs").mkdir(parents=True)
        (root / "process" / "STEP-ARTIFACT-CONTRACTS.json").write_text(
            json.dumps(contract(2), ensure_ascii=False), encoding="utf-8"
        )
        (root / "docs" / "product").mkdir(parents=True)
        (root / "docs" / "product" / "BASELINE-BRIEF.md").write_text("# brief\n", encoding="utf-8")
        (root / "openspec" / "changes" / "demo").mkdir(parents=True)
        (root / "openspec" / "changes" / "demo" / "design.md").write_text("# design\n", encoding="utf-8")

        ok = run(root)
        if ok.returncode != 0 or "Lean inputs" not in ok.stdout or "Budget (advisory): 2/2 lean read groups" not in ok.stdout:
            failures.append("lean bundle should pass within budget: " + ok.stdout + ok.stderr)

        (root / "process" / "STEP-ARTIFACT-CONTRACTS.json").write_text(
            json.dumps(contract(1), ensure_ascii=False), encoding="utf-8"
        )
        over = run(root)
        if over.returncode != 0 or "CONTEXT_BUDGET_WARNING" not in over.stdout:
            failures.append("lean bundle should warn over the advisory budget but continue: " + over.stdout)

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "process").mkdir(parents=True, exist_ok=True)
        (root / "docs" / "product").mkdir(parents=True)
        stage02 = {
            "steps": [{
                "step": "02", "skill": "requirements-analysis", "prompt": "prompts/02-requirements-analysis.md",
                "title": "Requirements analysis", "scope": "project-level", "inputs": ["project goals"],
                "outputs": ["docs/product/requirements-analysis.md"], "next_inputs": [], "approval": "owner", "gate": "checks"
            }],
            "input_policy": {"stage_profiles": {"02": {
                "lean": ["docs/product/BASELINE-BRIEF.md (when present)", "docs/product/open-questions.md (if present)", "User-provided project goal"],
                "on_demand": ["docs/product/reference-research.md when prior research needs reconciliation"],
                "max_files": 8
            }}}
        }
        (root / "process" / "STEP-ARTIFACT-CONTRACTS.json").write_text(
            json.dumps(stage02, ensure_ascii=False), encoding="utf-8"
        )
        optional = run(root, "02")
        if (optional.returncode != 0 or "Budget (advisory): 3/8 lean read groups" not in optional.stdout
                or "[OPTIONAL; absent]" not in optional.stdout):
            failures.append("Stage 02 should allow not-yet-created optional baseline files: " + optional.stdout + optional.stderr)

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "process").mkdir(parents=True, exist_ok=True)
        (root / "docs" / "architecture").mkdir(parents=True, exist_ok=True)
        (root / "docs" / "architecture" / "code-layout.json").write_text(
            json.dumps({"version": 1, "strategy": "footprint"}), encoding="utf-8"
        )
        stage04 = {
            "steps": [{
                "step": "04", "skill": "proposal-planning", "prompt": "prompts/04-proposal-planning.md",
                "title": "Proposal planning", "scope": "project-level", "inputs": ["baseline"],
                "outputs": ["docs/product/proposal-roadmap.md", "docs/product/capabilities.csv", "docs/product/modules.csv"],
                "next_inputs": [], "approval": "owner",
                "gate": "scripts/check-roadmap.py --strict; python scripts/check-capabilities.py; python scripts/check-modules.py"
            }],
            "input_policy": {"stage_profiles": {"04": {"lean": [], "on_demand": [], "max_files": 8}}}
        }
        (root / "process" / "STEP-ARTIFACT-CONTRACTS.json").write_text(
            json.dumps(stage04, ensure_ascii=False), encoding="utf-8"
        )
        fp = run(root, "04")
        if (fp.returncode != 0 or "[strategy=footprint: registry gate skipped]" not in fp.stdout
                or "Strategy note: `code-layout.json` strategy is `footprint`" not in fp.stdout):
            failures.append("Stage 04 under footprint strategy should annotate skipped registry gates: " + fp.stdout + fp.stderr)

    # Test start_guidance + live preflight hints for Stages 03, 08, and 09.
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "process").mkdir(parents=True, exist_ok=True)
        (root / "docs" / "architecture").mkdir(parents=True, exist_ok=True)
        design_dir = root / "openspec" / "changes" / "demo" / "design"
        (design_dir / "evidence").mkdir(parents=True, exist_ok=True)
        (root / "docs" / "architecture" / "code-layout.json").write_text(
            json.dumps({"version": 1, "strategy": "module-packages", "roots": {"frontend": "web/", "app": "app/"}}),
            encoding="utf-8",
        )
        (root / "docs" / "architecture" / "quality-gates.json").write_text(
            json.dumps({
                "schema_version": "1.1", "project": "demo", "status": "APPROVED",
                "policy": {"blocking_severities": ["error"], "require_clean_exit": True, "waiver_file": "w", "waiver": {"allowed": False, "requires_approver": True, "max_days": 30}, "allow_network_install": False},
                "stacks": [{
                    "id": "frontend-web", "platform": "web", "language": "typescript", "root": "web",
                    "tools": [{"id": "eslint", "mode": "blocking", "command": "eslint .", "configs": []}],
                    "test": {"command": "npm test", "report_format": "vitest-json", "report_glob": "web/report.json"},
                }],
            }),
            encoding="utf-8",
        )
        (design_dir / "ui-actions.csv").write_text(
            "page_id,element_id,figma_node_id,element_type,label,event,action_type,route,route_params,operation_id,handler,test_id,confirmation,approver,confirmed_at,notes\n"
            "PAGE-001,E1,n1,button,Load,click,api,,,listRoles,loadRoles,TEST-001,N/A,,,\n",
            encoding="utf-8",
        )
        (design_dir / "test-cases.csv").write_text(
            "test_id,level,ac_ids,page_ids,block_ids,api_ids,io_ids,preconditions,data,steps,expected,failure_injection,fakes_env,manual_reason,automation,status,notes\n"
            "TEST-001,integration,AC-001,PAGE-001,N/A,listRoles,N/A,p,d,s,e,f,env,N/A,auto,planned,\n",
            encoding="utf-8",
        )
        (design_dir / "evidence" / "implementation-diff.json").write_text(
            json.dumps({"changed_paths": ["web/src/views/Role.vue"]}),
            encoding="utf-8",
        )
        contracts = {
            "steps": [
                {
                    "step": "03", "skill": "project-architecture-baseline", "prompt": "prompts/03.md",
                    "title": "Arch", "scope": "project", "inputs": ["x"], "outputs": ["y"], "next_inputs": [],
                    "approval": "owner", "gate": "g",
                    "start_guidance": {"must_do": ["Configure all stacks"], "avoid": ["Skip App stack"]},
                },
                {
                    "step": "08", "skill": "implementation-orchestrator", "prompt": "prompts/08.md",
                    "title": "Impl", "scope": "change", "inputs": ["x"], "outputs": ["y"], "next_inputs": [],
                    "approval": "owner", "gate": "g",
                    "start_guidance": {"must_do": ["Wire real APIs"], "avoid": ["Hardcode HTML"]},
                },
                {
                    "step": "09", "skill": "independent-verifier", "prompt": "prompts/09.md",
                    "title": "Verify", "scope": "change", "inputs": ["x"], "outputs": ["y"], "next_inputs": [],
                    "approval": "owner", "gate": "g",
                    "start_guidance": {"must_do": ["Re-run affected stacks"], "avoid": ["Copy 08 JSON"]},
                },
            ],
            "input_policy": {"stage_profiles": {
                "03": {"lean": ["a"], "on_demand": ["b"], "max_files": 8},
                "08": {"lean": ["a"], "on_demand": ["b"], "max_files": 8},
                "09": {"lean": ["a"], "on_demand": ["b"], "max_files": 8},
            }},
        }
        (root / "process" / "STEP-ARTIFACT-CONTRACTS.json").write_text(
            json.dumps(contracts, ensure_ascii=False), encoding="utf-8"
        )
        s03 = run(root, "03")
        if (s03.returncode != 0 or "## Start-of-Stage Guidance" not in s03.stdout
                or "[DO] Configure all stacks" not in s03.stdout
                or "missing from quality-gates.json: app" not in s03.stdout
                or "lacks optional behavioral block(s): ui_wiring" not in s03.stdout):
            failures.append("Stage 03 guidance/preflight mismatch: " + s03.stdout + s03.stderr)
        s08 = run(root, "08")
        if (s08.returncode != 0 or "[AVOID] Hardcode HTML" not in s08.stdout
                or "UI wiring target: 1 control(s)" not in s08.stdout
                or "Test closure target: 1 automated TEST-xxx" not in s08.stdout):
            failures.append("Stage 08 guidance/preflight mismatch: " + s08.stdout + s08.stderr)
        s09 = run(root, "09")
        if (s09.returncode != 0 or "Affected stacks to independently re-test (1): frontend-web" not in s09.stdout
                or "UI Change detected" not in s09.stdout):
            failures.append("Stage 09 guidance/preflight mismatch: " + s09.stdout + s09.stderr)

    # Verify per-stage checklist extraction only includes the requested stage's items.
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "process").mkdir(parents=True, exist_ok=True)
        (root / "process" / "QUESTION-COVERAGE-CHECKLIST.md").write_text(
            "| ID | Must clarify | Suggested question | Landing point | Downstream | Status |\n"
            "|---|---|---|---|---|---|\n"
            "| 02-T01-01 | Project goals | Q? | `requirements-analysis.md` | 03 | [ ] |\n"
            "| 05-T05-02 | DO CRUD & events | Q? | `user-stories.md` | 07 | [ ] |\n"
            "| 07-T05-02 | OpenAPI schema | Q? | `openapi.yaml` | 08 | [ ] |\n",
            encoding="utf-8",
        )
        s05_contract = {
            "steps": [{
                "step": "05", "skill": "feature-requirements", "prompt": "prompts/05-feature-requirements.md",
                "title": "Feature reqs", "scope": "change", "inputs": ["x"], "outputs": ["y"],
                "next_inputs": [], "approval": "owner", "gate": "g",
            }],
            "input_policy": {"stage_profiles": {"05": {"lean": [], "on_demand": [], "max_files": 8}}},
        }
        (root / "process" / "STEP-ARTIFACT-CONTRACTS.json").write_text(
            json.dumps(s05_contract, ensure_ascii=False), encoding="utf-8"
        )
        s05 = run(root, "05")
        if (s05.returncode != 0
                or "Single-command gate: `python scripts/check-stage.py --step 05 --change-id demo`" not in s05.stdout
                or "--checklist" not in s05.stdout
                or "`05-T05-02`" in s05.stdout):
            failures.append("Stage 05 default should omit checklist items and print check-stage command: " + s05.stdout + s05.stderr)
        s05_full = subprocess.run(
            [sys.executable, str(SCRIPT), "--root", str(root), "--stage", "05", "--change", "demo", "--checklist"],
            capture_output=True, text=True,
        )
        if (s05_full.returncode != 0
                or "## Stage Question Checklist (05-*" not in s05_full.stdout
                or "`05-T05-02` DO CRUD & events" not in s05_full.stdout
                or "02-T01-01" in s05_full.stdout
                or "07-T05-02" in s05_full.stdout):
            failures.append("Stage 05 --checklist extraction mismatch: " + s05_full.stdout + s05_full.stderr)

    # Verify large checklist (>6 items) compacts by default and expands with --checklist,
    # and --extract-ids extracts only matched baseline rows/sections.
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "process").mkdir(parents=True, exist_ok=True)
        (root / "docs" / "product").mkdir(parents=True, exist_ok=True)
        rows = ["| ID | Must clarify | Suggested question | Landing point | Downstream | Status |", "|---|---|---|---|---|---|"]
        for i in range(1, 11):
            rows.append(f"| 07-T{i:02d}-01 | Topic {i} | Q{i}? | `design.md` | 08 | [ ] |")
        (root / "process" / "QUESTION-COVERAGE-CHECKLIST.md").write_text("\n".join(rows) + "\n", encoding="utf-8")
        (root / "docs" / "product" / "data-objects.csv").write_text(
            "data_object_id,data_object_name,definition\n"
            "DO-001,Order,Customer order\n"
            "DO-002,Plot,Farm plot\n",
            encoding="utf-8",
        )
        (root / "docs" / "product" / "business-rules.md").write_text(
            "# Rules\n\n| BR ID | Rule |\n|---|---|\n"
            "| BR-001 | Order total > 0 |\n"
            "| BR-002 | Plot area > 0 |\n",
            encoding="utf-8",
        )
        (root / "process" / "STEP-ARTIFACT-CONTRACTS.json").write_text(
            json.dumps({
                "steps": [{
                    "step": "07", "skill": "detailed-design", "prompt": "prompts/07-detailed-design.md",
                    "title": "Design", "scope": "change", "inputs": ["x"], "outputs": ["y"],
                    "next_inputs": [], "approval": "owner", "gate": "g",
                }],
                "input_policy": {"stage_profiles": {"07": {"lean": [], "on_demand": [], "max_files": 8}}},
            }, ensure_ascii=False),
            encoding="utf-8",
        )
        compact = subprocess.run(
            [sys.executable, str(SCRIPT), "--root", str(root), "--stage", "07", "--change", "demo"],
            capture_output=True, text=True,
        )
        if compact.returncode != 0 or "--checklist" not in compact.stdout or "`07-T10-01`" in compact.stdout:
            failures.append("Large checklist should compact by default: " + compact.stdout + compact.stderr)
        expanded = subprocess.run(
            [sys.executable, str(SCRIPT), "--root", str(root), "--stage", "07", "--change", "demo", "--checklist"],
            capture_output=True, text=True,
        )
        if expanded.returncode != 0 or "`07-T10-01`" not in expanded.stdout:
            failures.append("--checklist should expand all items: " + expanded.stdout + expanded.stderr)
        extracted = subprocess.run(
            [sys.executable, str(SCRIPT), "--root", str(root), "--stage", "07", "--change", "demo", "--extract-ids", "DO-002,BR-001"],
            capture_output=True, text=True,
        )
        if (extracted.returncode != 0
                or "## Extracted ID Slices" not in extracted.stdout
                or "DO-002,Plot,Farm plot" not in extracted.stdout
                or "DO-001,Order" in extracted.stdout
                or "| BR-001 | Order total > 0 |" not in extracted.stdout
                or "| BR-002 |" in extracted.stdout):
            failures.append("--extract-ids mismatch: " + extracted.stdout + extracted.stderr)

    if failures:
        for failure in failures:
            print("FAIL:", failure)
        return 1
    print("Agent context regression tests passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
