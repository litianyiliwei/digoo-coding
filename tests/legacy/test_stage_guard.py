#!/usr/bin/env python3
"""Regression tests for the PreToolUse stage-boundary hook."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from digoo_workflow import paths as _digoo_paths

HOOK_CMD = [sys.executable, "-m", "digoo_workflow", "guard", "--adapter", "claude-code"]
STAGES = ["01-project-bootstrap", "02-requirements-analysis", "03-project-architecture-baseline",
          "04-proposal-planning", "05-feature-requirements", "06-figma-design-review",
          "07-detailed-design", "08-implementation-orchestrator", "09-independent-verification",
          "10-acceptance-audit"]


def run_case(root: Path, current: str, completed: list[str], path: str, pending: list | None = None) -> str:
    state = {
        "project_name": "test",
        "active_change_id": "demo-change",
        "completed_steps": completed,
        "current_step": current,
        "pending_approvals": pending or [],
        "blocked_items": [],
        "last_completed_outputs": [],
    }
    (root / "workflow-state.json").write_text(json.dumps(state), encoding="utf-8")
    payload = {"tool_name": "Write", "tool_input": {"file_path": path}, "cwd": str(root)}
    result = subprocess.run(HOOK_CMD, input=json.dumps(payload), capture_output=True, text=True)
    return "deny" if "permissionDecision" in result.stdout else "allow"


def run_case_v2(root: Path, project_current: str, project_completed: list[str],
                changes: dict, path: str, project_pending: list | None = None) -> str:
    state = {
        "state_schema_version": "2.0",
        "project_name": "test",
        "project": {
            "current_step": project_current,
            "completed_steps": project_completed,
            "skipped_steps": [],
            "pending_approvals": project_pending or [],
            "blocked_items": [],
        },
        "changes": changes,
        "completed_changes": [],
        "abandoned_changes": [],
        "implementation_lease": None,
    }
    (root / "workflow-state.json").write_text(json.dumps(state), encoding="utf-8")
    payload = {"tool_name": "Write", "tool_input": {"file_path": path}, "cwd": str(root)}
    result = subprocess.run(HOOK_CMD, input=json.dumps(payload), capture_output=True, text=True)
    return "deny" if "permissionDecision" in result.stdout else "allow"


def lane(current: str, completed: list[str], pending: list | None = None) -> dict:
    return {
        "status": "ACTIVE", "current_step": current, "completed_steps": completed,
        "skipped_steps": [], "pending_approvals": pending or [], "blocked_items": [],
        "dependencies": {"required": [], "verified_at": "", "waivers": []},
    }


def run_hook_reason(root: Path, state: dict, path: str) -> str:
    (root / "workflow-state.json").write_text(json.dumps(state), encoding="utf-8")
    payload = {"tool_name": "Write", "tool_input": {"file_path": path}, "cwd": str(root)}
    result = subprocess.run(HOOK_CMD, input=json.dumps(payload), capture_output=True, text=True)
    try:
        return json.loads(result.stdout)["hookSpecificOutput"]["permissionDecisionReason"]
    except Exception:
        return result.stdout


def v2_state(project_current: str, project_completed: list[str], changes: dict,
             project_pending: list | None = None) -> dict:
    return {
        "state_schema_version": "2.0",
        "project_name": "test",
        "project": {
            "current_step": project_current,
            "completed_steps": project_completed,
            "skipped_steps": [],
            "pending_approvals": project_pending or [],
            "blocked_items": [],
        },
        "changes": changes,
        "completed_changes": [],
        "abandoned_changes": [],
        "implementation_lease": None,
    }


def make_root() -> Path:
    root = Path(tempfile.mkdtemp())
    process = root / "process"
    process.mkdir()
    shutil.copy(_digoo_paths.toolkit_asset("process/WORKFLOW-STAGES.json"), process / "WORKFLOW-STAGES.json")
    shutil.copy(_digoo_paths.toolkit_asset("process/STEP-ARTIFACT-CONTRACTS.json"), process / "STEP-ARTIFACT-CONTRACTS.json")
    return root


def main() -> int:
    base = ["01-project-bootstrap", "02-requirements-analysis", "03-project-architecture-baseline", "04-proposal-planning"]
    cases = [
        ("05-feature-requirements", base, "openspec/changes/demo-change/design.md", None, "deny"),
        ("05-feature-requirements", base, "openspec/changes/demo-change/tasks.md", None, "allow"),
        ("05-feature-requirements", base, "openspec/changes/demo-change/design/figma-audit.md", None, "deny"),
        ("05-feature-requirements", base, "docs/product/workflows.md", None, "deny"),
        ("06-figma-design-review", base + ["05-feature-requirements"], "openspec/changes/demo-change/design.md", None, "deny"),
        ("06-figma-design-review", base + ["05-feature-requirements"], "openspec/changes/demo-change/design/figma-layout.csv", None, "allow"),
        ("07-detailed-design", base + ["05-feature-requirements", "06-figma-design-review"], "openspec/changes/demo-change/design.md", None, "allow"),
        ("07-detailed-design", base + ["05-feature-requirements", "06-figma-design-review"], "openspec/changes/demo-change/design/baseline-impact.md", None, "allow"),
        ("08-implementation-orchestrator", base + ["05-feature-requirements", "06-figma-design-review", "07-detailed-design"], "openspec/changes/demo-change/tasks.md", None, "allow"),
        ("05-feature-requirements", base, "openspec/changes/demo-change/design.md", [{"step_id": "05-feature-requirements"}], "deny"),
        ("05-feature-requirements", base, "docs/product/BASELINE-INDEX.md", None, "allow"),
        ("01-project-bootstrap", [], "workflow-state.json", None, "deny"),
    ]
    failures = []
    for current, completed, path, pending, expected in cases:
        root = make_root()
        try:
            actual = run_case(root, current, completed, path, pending)
        finally:
            shutil.rmtree(root, ignore_errors=True)
        if actual != expected:
            failures.append(f"{current} {path}: expected {expected}, got {actual}")
    if failures:
        print("STAGE_GUARD_FAILED")
        for failure in failures:
            print(" - " + failure)
        return 1

    v2_cases = [
        (base, {"chg-a": lane("07-detailed-design", ["05-feature-requirements", "06-figma-design-review"]),
                "chg-b": lane("05-feature-requirements", [])},
         "openspec/changes/chg-a/design.md", None, "allow"),
        (base, {"chg-a": lane("07-detailed-design", ["05-feature-requirements", "06-figma-design-review"]),
                "chg-b": lane("05-feature-requirements", [])},
         "openspec/changes/chg-b/design.md", None, "deny"),
        (base, {"chg-a": lane("07-detailed-design", ["05-feature-requirements", "06-figma-design-review"],
                              pending=[{"step_id": "07-detailed-design", "change_id": "chg-a"}])},
         "openspec/changes/chg-a/design.md", None, "deny"),
        (base, {"chg-a": lane("05-feature-requirements", [])},
         "openspec/changes/chg-a/tasks.md", [{"step_id": "04-proposal-planning"}], "deny"),
    ]
    for project_completed, changes, path, project_pending, expected in v2_cases:
        root = make_root()
        try:
            actual = run_case_v2(root, "PROJECT_COMPLETE", project_completed,
                                 changes, path, project_pending)
        finally:
            shutil.rmtree(root, ignore_errors=True)
        if actual != expected:
            failures.append(f"v2 {path}: expected {expected}, got {actual}")
    # A corrupt state file cannot be stage-checked; the hook must fail closed.
    root = make_root()
    try:
        (root / "workflow-state.json").write_text("{corrupt", encoding="utf-8")
        payload = {"tool_name": "Write", "tool_input": {"file_path": "docs/product/workflows.md"}, "cwd": str(root)}
        result = subprocess.run(HOOK_CMD, input=json.dumps(payload), capture_output=True, text=True)
        if "permissionDecision" not in result.stdout:
            failures.append("corrupt state: expected deny (fail-closed), got allow")
    finally:
        shutil.rmtree(root, ignore_errors=True)
    if failures:
        print("STAGE_GUARD_FAILED")
        for failure in failures:
            print(" - " + failure)
        return 1
    # Pending-review denials must point to the reopen flow (editing the reviewed
    # artifact is blocked, so re-running request-review is not enough).
    pending_reason_cases = [
        (
            "v2 change lane reopen command",
            v2_state("PROJECT_COMPLETE", base,
                     {"chg-a": lane("07-detailed-design",
                                    ["05-feature-requirements", "06-figma-design-review"],
                                    pending=[{"step_id": "07-detailed-design", "change_id": "chg-a"}])}),
            "openspec/changes/chg-a/design.md",
            ["digoo workflow reopen", "--step 07-detailed-design", "--change-id chg-a", "--reason"],
        ),
        (
            "v2 project lane reopen command",
            v2_state("02-requirements-analysis", ["01-project-bootstrap"],
                     {}, project_pending=[{"step_id": "02-requirements-analysis"}]),
            "docs/product/workflows.md",
            ["digoo workflow reopen", "--step 02-requirements-analysis", "--reason"],
        ),
        (
            "v2 change lane frozen by project-lane pending review",
            v2_state("04-proposal-planning", ["01-project-bootstrap", "02-requirements-analysis", "03-project-architecture-baseline"],
                     {"chg-a": lane("05-feature-requirements", [])},
                     project_pending=[{"step_id": "04-proposal-planning"}]),
            "openspec/changes/chg-a/proposal.md",
            ["digoo workflow reopen", "--step 04-proposal-planning", "--reason"],
        ),
        (
            "v1 change stage reopen command",
            {
                "project_name": "test",
                "active_change_id": "demo-change",
                "completed_steps": base,
                "current_step": "05-feature-requirements",
                "pending_approvals": [{"step_id": "05-feature-requirements"}],
                "blocked_items": [],
                "last_completed_outputs": [],
            },
            "openspec/changes/demo-change/proposal.md",
            ["digoo workflow reopen", "--step 05-feature-requirements", "--change-id demo-change", "--reason"],
        ),
    ]
    for label, state, path, expected_tokens in pending_reason_cases:
        root = make_root()
        try:
            reason = run_hook_reason(root, state, path)
        finally:
            shutil.rmtree(root, ignore_errors=True)
        missing = [token for token in expected_tokens if token not in reason]
        if missing:
            failures.append(f"{label}: reason lacks {missing}: {reason}")
        if "先修改并重新运行" in reason:
            failures.append(f"{label}: reason still suggests editing while denied: {reason}")
        if "--change-id" not in " ".join(expected_tokens) and "--change-id" in reason:
            failures.append(f"{label}: project-lane reopen must not include --change-id: {reason}")
    if failures:
        print("STAGE_GUARD_FAILED")
        for failure in failures:
            print(" - " + failure)
        return 1
    print(f"STAGE_GUARD_PASSED ({len(cases) + len(v2_cases) + len(pending_reason_cases)} cases)")
    return 0


def test_main() -> None:
    assert main() == 0


if __name__ == "__main__":
    raise SystemExit(main())
