#!/usr/bin/env python3
"""Regression tests for v3 agent-context.py lean bundle, guidance, checklist, and ID extraction."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

import digoo_workflow

SCRIPT = Path(digoo_workflow.__file__).resolve().parent / "scripts" / "agent-context.py"


def run(root: Path, stage: str = "07", *extra: str) -> subprocess.CompletedProcess[str]:
    command = [sys.executable, str(SCRIPT), "--root", str(root), "--stage", stage]
    if stage not in {"01", "02", "03", "04"}:
        command.extend(["--change", "demo"])
    command.extend(extra)
    return subprocess.run(command, capture_output=True, text=True)


def seed_stage07_inputs(root: Path) -> None:
    (root / "docs" / "product").mkdir(parents=True, exist_ok=True)
    (root / "docs" / "architecture").mkdir(parents=True, exist_ok=True)
    (root / "openspec" / "changes" / "demo").mkdir(parents=True, exist_ok=True)
    (root / "docs" / "product" / "BASELINE-BRIEF.md").write_text("# brief\n", encoding="utf-8")
    (root / "docs" / "architecture" / "conventions.md").write_text("# conventions\n", encoding="utf-8")
    (root / "openspec" / "changes" / "demo" / "proposal.md").write_text("# proposal\n", encoding="utf-8")


def main() -> int:
    failures: list[str] = []

    # 1. Stage 07 lean bundle passes when required lean inputs exist and emits v3 digoo commands.
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        seed_stage07_inputs(root)
        ok = run(root, "07")
        if (
            ok.returncode != 0
            or "Lean inputs" not in ok.stdout
            or "Budget (advisory):" not in ok.stdout
            or "digoo check stage --step 07 --change-id demo" not in ok.stdout
            or "digoo template show" not in ok.stdout
            or "python scripts/" in ok.stdout
            or "prompts/" in ok.stdout
        ):
            failures.append("Stage 07 lean bundle mismatch: " + ok.stdout + ok.stderr)

    # 2. Stage 02 allows not-yet-created optional baseline files.
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "docs" / "product").mkdir(parents=True, exist_ok=True)
        optional = run(root, "02")
        if (
            optional.returncode != 0
            or "Budget (advisory):" not in optional.stdout
            or "[OPTIONAL; absent]" not in optional.stdout
        ):
            failures.append("Stage 02 should allow absent optional baseline files: " + optional.stdout + optional.stderr)

    # 3. Stage 04 under footprint strategy annotates skipped registry gates.
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "docs" / "product").mkdir(parents=True, exist_ok=True)
        (root / "docs" / "architecture").mkdir(parents=True, exist_ok=True)
        (root / "docs" / "product" / "BASELINE-BRIEF.md").write_text("# brief\n", encoding="utf-8")
        (root / "docs" / "architecture" / "baseline-status.md").write_text("# status\n", encoding="utf-8")
        (root / "docs" / "architecture" / "code-layout.json").write_text(
            json.dumps({"version": 1, "strategy": "footprint"}), encoding="utf-8"
        )
        fp = run(root, "04")
        if "Strategy note: `code-layout.json` strategy is `footprint`" not in fp.stdout:
            failures.append("Stage 04 under footprint strategy should annotate strategy note: " + fp.stdout + fp.stderr)

    # 4. Start-of-Stage Guidance + live preflight hints for Stages 03, 08, and 09.
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "docs" / "product").mkdir(parents=True, exist_ok=True)
        (root / "docs" / "architecture").mkdir(parents=True, exist_ok=True)
        design_dir = root / "openspec" / "changes" / "demo" / "design"
        (design_dir / "evidence").mkdir(parents=True, exist_ok=True)
        (root / "docs" / "product" / "BASELINE-BRIEF.md").write_text("# brief\n", encoding="utf-8")
        (root / "docs" / "architecture" / "conventions.md").write_text("# conventions\n", encoding="utf-8")
        (root / "docs" / "architecture" / "code-layout.json").write_text(
            json.dumps({"version": 1, "strategy": "module-packages", "roots": {"frontend": "web/", "app": "app/"}}),
            encoding="utf-8",
        )
        (root / "docs" / "architecture" / "quality-gates.json").write_text(
            json.dumps({
                "schema_version": "1.1", "project": "demo", "status": "APPROVED",
                "policy": {
                    "blocking_severities": ["error"], "require_clean_exit": True,
                    "waiver_file": "w", "waiver": {"allowed": False, "requires_approver": True, "max_days": 30},
                    "allow_network_install": False,
                },
                "stacks": [{
                    "id": "frontend-web", "platform": "web", "language": "typescript", "root": "web",
                    "tools": [{"id": "eslint", "mode": "blocking", "command": "eslint .", "configs": []}],
                    "test": {"command": "npm test", "report_format": "vitest-json", "report_glob": "web/report.json"},
                }],
            }),
            encoding="utf-8",
        )
        (root / "openspec" / "changes" / "demo" / "tasks.md").write_text("- [ ] T1\n", encoding="utf-8")
        (root / "openspec" / "changes" / "demo" / "design.md").write_text("# design\n", encoding="utf-8")
        (design_dir / "user-stories.md").write_text("# stories\n", encoding="utf-8")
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

        s03 = run(root, "03")
        if (
            "## Start-of-Stage Guidance" not in s03.stdout
            or "[DO]" not in s03.stdout
            or "missing from quality-gates.json: app" not in s03.stdout
            or "lacks optional behavioral block(s): ui_wiring" not in s03.stdout
        ):
            failures.append("Stage 03 guidance/preflight mismatch: " + s03.stdout + s03.stderr)

        s08 = run(root, "08")
        if (
            "[AVOID]" not in s08.stdout
            or "UI wiring target: 1 control(s)" not in s08.stdout
            or "Test closure target: 1 automated TEST-xxx" not in s08.stdout
        ):
            failures.append("Stage 08 guidance/preflight mismatch: " + s08.stdout + s08.stderr)

        s09 = run(root, "09")
        if (
            "Affected stacks to independently re-test (1): frontend-web" not in s09.stdout
            or "UI Change detected" not in s09.stdout
        ):
            failures.append("Stage 09 guidance/preflight mismatch: " + s09.stdout + s09.stderr)

    # 5. Per-stage checklist compaction & expansion + v3 check-stage command.
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "docs" / "product").mkdir(parents=True, exist_ok=True)
        (root / "docs" / "product" / "BASELINE-BRIEF.md").write_text("# brief\n", encoding="utf-8")
        (root / "docs" / "product" / "proposal-roadmap.md").write_text("# roadmap\n", encoding="utf-8")
        s05 = run(root, "05")
        if (
            "Single-command gate: `digoo check stage --step 05 --change-id demo`" not in s05.stdout
            or "--checklist" not in s05.stdout
            or "`05-T" in s05.stdout
        ):
            failures.append("Stage 05 default should omit checklist items and print digoo check stage: " + s05.stdout + s05.stderr)

        s05_full = run(root, "05", "--checklist")
        if (
            "## Stage Question Checklist (05-*" not in s05_full.stdout
            or "`05-T" not in s05_full.stdout
            or "`02-T" in s05_full.stdout
            or "`07-T" in s05_full.stdout
        ):
            failures.append("Stage 05 --checklist extraction mismatch: " + s05_full.stdout + s05_full.stderr)

    # 6. --extract-ids extracts only matched baseline rows/sections.
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        seed_stage07_inputs(root)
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
        extracted = run(root, "07", "--extract-ids", "DO-002,BR-001")
        if (
            extracted.returncode != 0
            or "## Extracted ID Slices" not in extracted.stdout
            or "DO-002,Plot,Farm plot" not in extracted.stdout
            or "DO-001,Order" in extracted.stdout
            or "| BR-001 | Order total > 0 |" not in extracted.stdout
            or "| BR-002 |" in extracted.stdout
        ):
            failures.append("--extract-ids mismatch: " + extracted.stdout + extracted.stderr)

    if failures:
        for failure in failures:
            print("FAIL:", failure)
        return 1
    print("Agent context regression tests passed.")
    return 0


def test_main() -> None:
    assert main() == 0


if __name__ == "__main__":
    raise SystemExit(main())
