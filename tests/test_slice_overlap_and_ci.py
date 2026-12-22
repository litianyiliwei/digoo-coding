from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from digoo_workflow import paths, state_store


def _run_digoo(proj: Path, argv: list[str]) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env["DIGOO_PROJECT_ROOT"] = str(proj)
    src_dir = str(Path(__file__).resolve().parent.parent / "src")
    env["PYTHONPATH"] = src_dir + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    return subprocess.run(
        [sys.executable, "-m", "digoo_workflow", *argv],
        cwd=str(proj),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


def _write_slice(proj: Path, cid: str, owned: list[str], integration: list[str] | None = None) -> None:
    design = proj / "openspec" / "changes" / cid / "design.md"
    design.parent.mkdir(parents=True, exist_ok=True)
    owned_text = "; ".join(f"`{p}`" for p in owned)
    lines = [
        f"# Design: {cid}",
        "",
        "### Implementation Slice",
        "- Primary capability: `CAP-001`",
        f"- Owned paths: {owned_text}",
        "- Integration paths:",
    ]
    for p in integration or ["N/A"]:
        lines.append(f"  - `{p}`")
    design.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _init_split_project(proj: Path, changes: dict, *, approvals: list | None = None, transitions: list | None = None) -> None:
    state = {
        "state_schema_version": "3.0",
        "project_name": "ci-demo",
        "toolkit_version": paths.default_version_spec(),
        "approval_policy": "standard",
        "approval_policy_history": [],
        "baseline": {},
        "project": {
            "current_step": "PROJECT_COMPLETE",
            "completed_steps": [
                "01-project-bootstrap",
                "02-requirements-analysis",
                "03-project-architecture-baseline",
                "04-proposal-planning",
            ],
            "skipped_steps": [],
            "pending_approvals": [],
            "blocked_items": [],
        },
        "changes": changes,
        "transition_history": transitions or [],
        "approvals_history": approvals or [],
        "reopen_history": [],
        "skip_history": [],
        "change_history": [],
        "reset_history": [],
        "topology_migrations": [],
        "upgrade_history": [],
        "notes": "",
    }
    state_store.init_split_state(proj, state)


def _lane(step: str, *, status: str = "ACTIVE", completed: list[str] | None = None) -> dict:
    return {
        "status": status,
        "current_step": step,
        "completed_steps": completed or [],
        "skipped_steps": [],
        "pending_approvals": [],
        "blocked_items": [],
        "dependencies": {"required": [], "verified_at": "", "waivers": []},
    }


def _write_roadmap(proj: Path, rows: list[tuple[str, str]]) -> None:
    rm = proj / "docs" / "product" / "proposal-roadmap.md"
    rm.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Proposal Roadmap",
        "",
        "## Roadmap Overview",
        "",
        "| Order | Change ID | Title | Primary Capability | Dependencies |",
        "| --- | --- | --- | --- | --- |",
    ]
    for idx, (cid, deps) in enumerate(rows, 1):
        lines.append(f"| {idx} | {cid} | {cid} title | CAP-001 | {deps} |")
    rm.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _write_iv_evidence(proj: Path, cid: str, verdict: str = "PASS") -> None:
    ev = proj / "openspec" / "changes" / cid / "design" / "evidence" / "independent-verification.json"
    ev.parent.mkdir(parents=True, exist_ok=True)
    ev.write_text(json.dumps({"verdict": verdict}), encoding="utf-8")


def test_slice_overlap_disjoint_and_all_collision_types(tmp_path: Path) -> None:
    _init_split_project(
        tmp_path,
        changes={
            "chg-a": _lane("08-implementation-orchestrator"),
            "chg-b": _lane("08-implementation-orchestrator"),
            "chg-done": _lane("CHANGE_COMPLETE", status="ACCEPTED"),
        },
    )
    _write_slice(tmp_path, "chg-a", ["backend/orders/**"], ["shared/routes.ts"])
    _write_slice(tmp_path, "chg-b", ["backend/users/**"], ["shared/menu.ts"])
    # Accepted lane overlapping chg-a must be ignored
    _write_slice(tmp_path, "chg-done", ["backend/orders/**"])

    ok = _run_digoo(tmp_path, ["check", "slice-overlap", "--root", str(tmp_path), "--strict"])
    assert ok.returncode == 0, ok.stdout + ok.stderr
    assert "SLICE_OVERLAP_OK" in ok.stdout

    # owned <-> integration cross-overlap detected
    _write_slice(tmp_path, "chg-b", ["backend/users/profile.ts", "shared/routes.ts"], ["shared/menu.ts"])
    warn = _run_digoo(tmp_path, ["check", "slice-overlap", "--root", str(tmp_path), "--json"])
    assert warn.returncode == 0
    payload = json.loads(warn.stdout)
    assert payload["status"] == "WARNING"
    assert payload["overlap_count"] == 1
    assert payload["overlaps"][0]["relation"] == "integration<->owned"

    strict = _run_digoo(tmp_path, ["check", "slice-overlap", "--root", str(tmp_path), "--strict"])
    assert strict.returncode == 1
    assert "SLICE_OVERLAP_FAILED" in strict.stdout

    # --change-id filter ignores unrelated pairs
    _write_slice(tmp_path, "chg-c", ["backend/billing/**"], ["shared/billing.ts"])
    s = state_store.load_state(tmp_path)
    s["changes"]["chg-c"] = _lane("08-implementation-orchestrator")
    state_store.save_state(tmp_path, s)
    filt = _run_digoo(tmp_path, ["check", "slice-overlap", "--root", str(tmp_path), "--change-id", "chg-c", "--strict"])
    assert filt.returncode == 0
    assert "SLICE_OVERLAP_OK" in filt.stdout


def test_ci_check_change_pr_gates(tmp_path: Path) -> None:
    _write_roadmap(tmp_path, [("chg-base", "none"), ("chg-feat", "chg-base")])
    _init_split_project(
        tmp_path,
        changes={
            "chg-base": _lane("08-implementation-orchestrator", status="ACTIVE", completed=["05-feature-requirements"]),
            "chg-feat": _lane(
                "CHANGE_COMPLETE",
                status="ACCEPTED",
                completed=[
                    "05-feature-requirements",
                    "06-figma-design-review",
                    "07-detailed-design",
                    "08-implementation-orchestrator",
                    "09-independent-verification",
                    "10-acceptance-audit",
                ],
            ),
        },
    )
    _write_slice(tmp_path, "chg-base", ["backend/base/**"])
    _write_slice(tmp_path, "chg-feat", ["backend/feat/**"])

    # Missing dep ACCEPTED, missing Stage 09 evidence, missing Stage 10 approval -> fail
    res_fail = _run_digoo(tmp_path, ["ci-check", "--root", str(tmp_path), "--change-id", "chg-feat"])
    assert res_fail.returncode == 1
    assert "unmet roadmap dependency chg-base" in res_fail.stderr
    assert "missing Stage 09 evidence" in res_fail.stderr
    assert "missing recorded Stage 10" in res_fail.stderr

    # Satisfy dep, Stage 09 FAIL still blocks
    s = state_store.load_state(tmp_path)
    s["changes"]["chg-base"]["status"] = "ACCEPTED"
    s["changes"]["chg-base"]["current_step"] = "CHANGE_COMPLETE"
    s["changes"]["chg-base"]["completed_steps"].append("10-acceptance-audit")
    s["transition_history"].append({"step_id": "10-acceptance-audit", "change_id": "chg-base", "completed_at": "2026-12-01T00:00:00+00:00"})
    s["approvals_history"].append(
        {"step_id": "10-acceptance-audit", "change_id": "chg-feat", "approver": "alice", "approved_at": "2026-12-02"}
    )
    state_store.save_state(tmp_path, s)
    _write_iv_evidence(tmp_path, "chg-feat", verdict="FAIL")
    res_iv_fail = _run_digoo(tmp_path, ["ci-check", "--root", str(tmp_path), "--change-id", "chg-feat"])
    assert res_iv_fail.returncode == 1
    assert "verdict is 'FAIL'" in res_iv_fail.stderr

    # Set Stage 09 PASS -> ci-check passes cleanly
    _write_iv_evidence(tmp_path, "chg-feat", verdict="PASS")
    res_ok = _run_digoo(tmp_path, ["ci-check", "--root", str(tmp_path), "--change-id", "chg-feat"])
    assert res_ok.returncode == 0, res_ok.stdout + res_ok.stderr
    assert "CI_CHANGE_PASSED=chg-feat" in res_ok.stdout
    assert "CI_CHECKS_PASSED" in res_ok.stdout


def test_ci_check_strict_overlap_blocks_merge(tmp_path: Path) -> None:
    _init_split_project(
        tmp_path,
        changes={
            "chg-a": _lane("08-implementation-orchestrator"),
            "chg-b": _lane("08-implementation-orchestrator"),
        },
    )
    _write_slice(tmp_path, "chg-a", ["backend/shared/**"])
    _write_slice(tmp_path, "chg-b", ["backend/shared/util.py"])

    adv = _run_digoo(tmp_path, ["ci-check", "--root", str(tmp_path), "--check-slice-overlap"])
    assert adv.returncode == 0
    assert "SLICE_OVERLAP_WARNING" in adv.stdout

    blk = _run_digoo(tmp_path, ["ci-check", "--root", str(tmp_path), "--change-id", "chg-a", "--strict-overlap"])
    assert blk.returncode == 1
    assert "SLICE_OVERLAP_FAILED" in blk.stdout
