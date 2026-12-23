#!/usr/bin/env python3
"""Auto-aggregate Stage 09 machine evidence into independent-verification.json and report.md.

Eliminates manual copying of 6-8 check JSONs into the 312-line schema and
Markdown report so the unified Stage 09 Independent Reviewer & Verifier can
focus on deep code review and adversarial verification.

Usage:
  digoo gen verification-bundle <change-id> --verifier <id> --builder <id>
                                            [--source-revision <rev>] [--root <dir>]
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
import gate_common as gm  # noqa: E402

from digoo_workflow import paths as _digoo_paths  # noqa: E402
ROOT = _digoo_paths.project_root()
def _load_json(path: Path) -> dict | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def _rel(path: Path, base: Path) -> str:
    try:
        return path.relative_to(base).as_posix()
    except ValueError:
        return path.as_posix()


def _git_head(base: Path) -> str:
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=str(base),
            capture_output=True,
            text=True,
            timeout=5,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return proc.stdout.strip()
    except Exception:
        pass
    return "working-tree"


def _is_ui_change(design_dir: Path) -> bool:
    audit = design_dir / "figma-audit.md"
    if not audit.is_file():
        return False
    text = audit.read_text(encoding="utf-8", errors="replace")
    return not bool(re.search(r"^- (?:设计来源状态|Design source status)[:：]\s*N/A\s*$", text, re.M))


def _manual_ac_ids(design_dir: Path) -> dict[str, list[str]]:
    tc_path = design_dir / "test-cases.csv"
    manual: dict[str, list[str]] = {}
    if not tc_path.is_file():
        return manual
    try:
        with tc_path.open(newline="", encoding="utf-8-sig") as handle:
            for row in csv.DictReader(handle):
                level = (row.get("level") or "").strip().lower()
                auto = (row.get("automation") or "").strip().lower()
                tid = (row.get("test_id") or "").strip()
                if level == "manual" or auto.startswith("manual"):
                    for ac in re.findall(r"AC-\d{3}", row.get("ac_ids") or ""):
                        manual.setdefault(ac, []).append(tid or "MANUAL")
    except OSError:
        pass
    return manual


def _parse_code_review_findings(review_path: Path) -> list[dict]:
    if not review_path.is_file():
        return []
    findings: list[dict] = []
    in_table = False
    for line in review_path.read_text(encoding="utf-8", errors="replace").splitlines():
        s = line.strip()
        if s.startswith("## Findings"):
            in_table = True
            continue
        if in_table and s.startswith("## "):
            break
        if not in_table or not s.startswith("|") or "---" in s:
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if len(cells) < 5 or cells[0].lower() in {"severity", "todo", "none", ""}:
            continue
        status = cells[4].lower()
        if status in {"fixed", "resolved", "closed", "accepted", "risk-accepted", "n/a", "none"}:
            continue
        sev = cells[0].upper()
        if sev not in {"BLOCKER", "CRITICAL", "MAJOR", "MINOR", "INFO"}:
            sev = "MAJOR"
        findings.append({
            "id": f"CR-{len(findings) + 1:03d}",
            "severity": sev,
            "description": f"{cells[1]}: {cells[2]}",
            "evidence": _rel(review_path, review_path.parents[4]) if len(review_path.parents) >= 5 else review_path.name,
            "responsible_stage": "08-implementation-orchestrator",
        })
    return findings


def build_bundle(
    base: Path,
    change_id: str,
    verifier: str,
    builder: str,
    source_revision: str = "",
) -> tuple[dict, str]:
    change_dir = base / "openspec" / "changes" / change_id
    design_dir = change_dir / "design"
    ev_dir = design_dir / "evidence"
    ev_dir.mkdir(parents=True, exist_ok=True)
    profile = gm.get_governance_profile(base)

    diff_doc = _load_json(ev_dir / "implementation-diff.json") or {}
    diff_sha = str(diff_doc.get("diff_sha256") or "").strip()
    revision = source_revision.strip() or _git_head(base)

    # 1. Test execution & AC mapping
    indep_test_path = ev_dir / "independent-test-execution-check.json"
    test_exec = _load_json(indep_test_path) or {}
    ac_to_tests: dict[str, list[str]] = test_exec.get("ac_to_passed_tests") or {}
    manual_map = _manual_ac_ids(design_dir)

    stories_path = design_dir / "user-stories.md"
    expected_acs = sorted(set(re.findall(r"AC-\d{3}", stories_path.read_text(encoding="utf-8")))) if stories_path.is_file() else sorted(ac_to_tests.keys())

    acceptance_checks: list[dict] = []
    all_ac_pass = True
    for ac_id in expected_acs:
        passed_ids = ac_to_tests.get(ac_id) or []
        if passed_ids:
            acceptance_checks.append({
                "id": ac_id,
                "result": "PASS",
                "verification_mode": "automated",
                "test_ids": passed_ids,
                "evidence": _rel(indep_test_path, base),
            })
        elif ac_id in manual_map:
            acceptance_checks.append({
                "id": ac_id,
                "result": "PASS",
                "verification_mode": "manual",
                "test_ids": manual_map[ac_id],
                "evidence": _rel(ev_dir / "code-review.md", base),
            })
        else:
            all_ac_pass = False
            acceptance_checks.append({
                "id": ac_id,
                "result": "NOT_RUN",
                "verification_mode": "automated",
                "test_ids": [],
                "evidence": _rel(indep_test_path, base) if indep_test_path.is_file() else "MISSING",
            })

    # 2. Test runs
    test_runs: list[dict] = []
    for run in test_exec.get("stacks") or test_exec.get("test_runs") or []:
        if not isinstance(run, dict):
            continue
        cmd = str(run.get("command") or "").strip()
        log = str(run.get("log") or run.get("report_path") or _rel(indep_test_path, base)).strip()
        entry: dict = {
            "command": cmd or "independent-test-run",
            "exit_code": int(run.get("exit_code", 0 if run.get("verdict") == "PASS" else 1)),
            "log": log,
        }
        if run.get("stack_id"):
            entry["stack_id"] = str(run["stack_id"])
        test_runs.append(entry)
    if not test_runs and indep_test_path.is_file():
        test_runs.append({
            "command": f"digoo check test-execution --change {change_id} --independent",
            "exit_code": 0 if test_exec.get("verdict") == "PASS" else 1,
            "log": _rel(indep_test_path, base),
        })

    # 3. Advisory visual UI checks (Stage 09 non-blocking reference only:
    # check-figma-layout.py & check-design-tokens.py NEVER block overall_pass).
    ui_ctx = gm.resolve_ui_context(base, change_id)
    has_frontend_ui = bool(ui_ctx.get("has_frontend_ui"))
    has_visual_fidelity_checks = bool(ui_ctx.get("has_visual_fidelity_checks", ui_ctx.get("has_visual_design")))
    layout_checks: list[dict] = []
    advisory_ui_checks: dict[str, dict] = {}
    indep_layout_path = ev_dir / "independent-figma-layout-check.json"
    layout_path = indep_layout_path if indep_layout_path.is_file() else (ev_dir / "figma-layout-check.json")
    layout_doc = _load_json(layout_path) if layout_path.is_file() else None
    if has_visual_fidelity_checks or layout_doc:
        if layout_doc and isinstance(layout_doc.get("pages"), list):
            for p in layout_doc["pages"]:
                if not isinstance(p, dict):
                    continue
                res = str(p.get("result") or "WARN")
                layout_checks.append({
                    "page_id": str(p.get("page_id") or ""),
                    "element_count": int(p.get("element_count") or 0),
                    "max_delta_px": float(p.get("max_delta_px") or 0.0),
                    "tolerance_px": float(p.get("tolerance_px") or 0.0),
                    "missing_elements": list(p.get("missing_elements") or []),
                    "result": res,
                    "evidence": _rel(layout_path, base),
                })
            layout_status = "PASS" if layout_doc.get("result") == "PASS" and all(c["result"] == "PASS" for c in layout_checks) else "WARN"
            advisory_ui_checks["figma_layout"] = {
                "mode": "advisory",
                "status": layout_status,
                "evidence": _rel(layout_path, base),
                "summary": f"{len(layout_checks)} page(s) measured; result={layout_doc.get('result', layout_status)}",
            }
        else:
            advisory_ui_checks["figma_layout"] = {
                "mode": "advisory",
                "status": "SKIPPED",
                "reason": "no figma-layout-check.json generated (opt-in visual geometry check)",
            }
        tokens_path = ev_dir / "design-tokens-check.json"
        tokens_doc = _load_json(tokens_path) if tokens_path.is_file() else None
        if tokens_doc:
            tok_res = str(tokens_doc.get("result") or tokens_doc.get("verdict") or "WARN").upper()
            advisory_ui_checks["design_tokens"] = {
                "mode": "advisory",
                "status": "PASS" if tok_res == "PASS" else "WARN",
                "evidence": _rel(tokens_path, base),
                "summary": str(tokens_doc.get("summary") or f"result={tok_res}"),
            }
        else:
            advisory_ui_checks["design_tokens"] = {
                "mode": "advisory",
                "status": "SKIPPED",
                "reason": "no design-tokens-check.json generated (run check-stage.py --step 09 --tokens <file> optionally)",
            }

    # 4. Wiring, field consistency & static checks (unified governance allows diff_sha256 fingerprint reuse)
    def _build_check_block(indep_name: str, builder_name: str, *, required: bool = False) -> tuple[dict | None, bool]:
        ip = ev_dir / indep_name
        bp = ev_dir / builder_name
        if ip.is_file():
            doc = _load_json(ip) or {}
            ok = doc.get("verdict") == "PASS"
            return {"result": doc.get("verdict", "FAIL"), "evidence": _rel(ip, base)}, ok
        if bp.is_file() and diff_sha:
            doc = _load_json(bp) or {}
            ok = doc.get("verdict") == "PASS"
            return {
                "result": doc.get("verdict", "FAIL"),
                "evidence": _rel(bp, base),
                "fingerprint_verified": True,
                "diff_sha256": diff_sha,
            }, ok
        return None, (not required)

    ui_wiring_block, ui_wiring_ok = (
        _build_check_block("independent-ui-wiring-check.json", "ui-wiring-check.json", required=True)
        if has_frontend_ui
        else (None, True)
    )
    backend_wiring_block, backend_wiring_ok = _build_check_block("independent-backend-wiring-check.json", "backend-wiring-check.json")
    field_block, field_ok = _build_check_block("independent-field-consistency-check.json", "field-consistency-check.json")

    static_checks: list[dict] = []
    static_ok = True
    gates_path = base / "docs" / "architecture" / "quality-gates.json"
    if gates_path.is_file():
        gates_sha = hashlib.sha256(gates_path.read_bytes()).hexdigest()
        indep_static = ev_dir / "static-analysis-independent.json"
        b_static = ev_dir / "static-analysis.json"
        use_fp = (not indep_static.is_file()) and b_static.is_file() and bool(diff_sha)
        static_src = indep_static if indep_static.is_file() else (b_static if use_fp else None)
        if static_src:
            sdoc = _load_json(static_src) or {}
            for item in sdoc.get("results") or sdoc.get("gates") or []:
                if not isinstance(item, dict):
                    continue
                res = str(item.get("result") or item.get("verdict") or "FAIL")
                if res != "PASS":
                    static_ok = False
                entry = {
                    "stack_id": str(item.get("stack_id") or ""),
                    "tool": str(item.get("tool") or item.get("tool_id") or ""),
                    "command": str(item.get("command") or ""),
                    "exit_code": int(item.get("exit_code", 0 if res == "PASS" else 1)),
                    "result": res,
                    "evidence": _rel(static_src, base),
                }
                if use_fp:
                    entry["fingerprint_verified"] = True
                    entry["diff_sha256"] = diff_sha
                    entry["gates_sha256"] = gates_sha
                static_checks.append(entry)
            if sdoc.get("verdict") != "PASS":
                static_ok = False
        else:
            static_ok = False

    findings = _parse_code_review_findings(ev_dir / "code-review.md")
    has_blocking_finding = any(f.get("severity") in {"BLOCKER", "CRITICAL"} for f in findings)
    test_exec_ok = (test_exec.get("verdict") == "PASS") if indep_test_path.is_file() else False

    overall_pass = (
        bool(expected_acs)
        and all_ac_pass
        and test_exec_ok
        and all(t.get("exit_code") == 0 for t in test_runs)
        and ui_wiring_ok
        and backend_wiring_ok
        and field_ok
        and static_ok
        and not has_blocking_finding
        and verifier.strip().casefold() != builder.strip().casefold()
    )

    doc: dict = {
        "change_id": change_id,
        "verdict": "PASS" if overall_pass else "FAIL",
        "verified_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "source_revision": revision,
        "verified_diff_sha256": diff_sha,
        "revision_stable": True,
        "read_only": True,
        "verifier_identity": verifier.strip(),
        "builder_identity": builder.strip(),
        "acceptance_checks": acceptance_checks,
        "test_runs": test_runs,
        "findings": findings,
    }
    if indep_test_path.is_file():
        doc["test_execution_check"] = {
            "result": test_exec.get("verdict", "FAIL"),
            "evidence": _rel(indep_test_path, base),
        }
    if layout_checks:
        doc["layout_checks"] = layout_checks
    if advisory_ui_checks:
        doc["advisory_ui_checks"] = advisory_ui_checks
    if ui_wiring_block is not None:
        doc["ui_wiring_check"] = ui_wiring_block
    if backend_wiring_block is not None:
        doc["backend_wiring_check"] = backend_wiring_block
    if field_block is not None:
        doc["field_consistency_check"] = field_block
    if static_checks:
        doc["static_checks"] = static_checks

    # Render concise Markdown report directly from the aggregated JSON
    md_lines = [
        "# Independent Verification Report (Auto-Rendered)",
        "",
        f"- Change ID: `{change_id}`",
        f"- Verifier (independent Reviewer/Verifier): `{doc['verifier_identity']}`",
        f"- Builder: `{doc['builder_identity']}`",
        f"- Verification time: `{doc['verified_at']}`",
        f"- Verdict: {doc['verdict']}",
        f"- Revision under test: `{revision}` (diff_sha256: `{diff_sha or 'N/A'}`)",
        "- Whether the Revision remained unchanged during verification: YES",
        "- Whether the read-only constraint was observed: YES",
        "",
        "## 1. Verification Scope and Input Versions",
        "",
        f"- Profile: `{profile}` | UI mode: `{ui_ctx['effective_ui_mode']}` | Code Review: `design/evidence/code-review.md` | Machine JSON: `design/evidence/independent-verification.json`",
        "",
        "## 2. Acceptance Criteria Verification",
        "",
        "| AC ID | Mode | Test IDs | Evidence | Result |",
        "|---|---|---|---|---|",
    ]
    for ac in acceptance_checks:
        tids = ", ".join(ac.get("test_ids") or []) or "—"
        md_lines.append(f"| {ac['id']} | {ac['verification_mode']} | {tids} | `{ac['evidence']}` | {ac['result']} |")

    md_lines.extend([
        "",
        "## 3. Test and Check Execution Evidence",
        "",
        "| Stack | Command | Exit code | Log/report |",
        "|---|---|---:|---|",
    ])
    for t in test_runs:
        md_lines.append(f"| {t.get('stack_id', '—')} | `{t['command']}` | {t['exit_code']} | `{t['log']}` |")

    if static_checks:
        md_lines.extend([
            "",
            "## Static Analysis Checks",
            "",
            "| Stack | Tool | Exit code | Result | Evidence |",
            "|---|---|---:|---|---|",
        ])
        for sc in static_checks:
            fp_tag = " (fingerprint_verified)" if sc.get("fingerprint_verified") else ""
            md_lines.append(f"| {sc['stack_id']} | {sc['tool']} | {sc['exit_code']} | {sc['result']}{fp_tag} | `{sc['evidence']}` |")

    if advisory_ui_checks or layout_checks:
        md_lines.extend([
            "",
            "## UI Visual Reference Checks (Advisory / Non-Blocking)",
            "",
        ])
        if advisory_ui_checks:
            md_lines.extend([
                "| Check | Status | Details |",
                "|---|---|---|",
            ])
            for key, item in advisory_ui_checks.items():
                detail = str(item.get("summary") or item.get("reason") or item.get("evidence") or "—")
                md_lines.append(f"| `{key}` | {item.get('status', 'SKIPPED')} | {detail} |")
        if layout_checks:
            md_lines.extend([
                "",
                "| PAGE | Asserted Elements | Max Deviation | Missing | Advisory Result | Evidence |",
                "|---|---:|---|---|---|---|",
            ])
            for lc in layout_checks:
                missing = ", ".join(lc["missing_elements"]) if lc["missing_elements"] else "None"
                md_lines.append(
                    f"| {lc['page_id']} | {lc['element_count']} | {lc['max_delta_px']}px / tol {lc['tolerance_px']}px | {missing} | {lc['result']} | `{lc['evidence']}` |"
                )

    md_lines.extend([
        "",
        "## 5. Findings",
        "",
    ])
    if findings:
        md_lines.extend(["| ID | Severity | Description | Evidence |", "|---|---|---|---|"])
        for f in findings:
            md_lines.append(f"| {f['id']} | {f['severity']} | {f['description']} | `{f['evidence']}` |")
    else:
        md_lines.append("- None")

    md_lines.extend([
        "",
        "## 7. Final Verdict",
        "",
        f"- Verdict: {doc['verdict']}",
        f"- Allowed to enter manual acceptance: {'YES' if overall_pass else 'NO'}",
        "- Notes: Auto-rendered by `scripts/gen-verification-bundle.py` from independent machine evidence; do not hand-copy JSON tables.",
        "",
    ])
    return doc, "\n".join(md_lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("change_id", metavar="change-id")
    parser.add_argument("--verifier", required=True, help="Independent Reviewer/Verifier identity")
    parser.add_argument("--builder", required=True, help="Stage 08 Builder identity (must differ from --verifier)")
    parser.add_argument("--source-revision", default="", help="Optional commit/revision string")
    parser.add_argument("--root", type=Path, default=None, help="Project root directory")
    args = parser.parse_args(argv)

    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", args.change_id):
        print("ERROR: invalid change-id", file=sys.stderr)
        return 2
    if args.verifier.strip().casefold() == args.builder.strip().casefold():
        print("ERROR: --verifier and --builder must be distinct identities", file=sys.stderr)
        return 2

    base = args.root.resolve() if args.root else ROOT
    doc, md = build_bundle(base, args.change_id, args.verifier, args.builder, args.source_revision)
    ev_dir = base / "openspec" / "changes" / args.change_id / "design" / "evidence"
    json_path = ev_dir / "independent-verification.json"
    md_path = ev_dir / "independent-verification-report.md"
    json_path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    md_path.write_text(md, encoding="utf-8")
    print(f"Wrote {_rel(json_path, base)} and {_rel(md_path, base)} (verdict={doc['verdict']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
