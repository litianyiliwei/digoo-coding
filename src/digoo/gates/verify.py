"""Native project toolchain test & layered quality-gate executor with tamper-proof receipts.

Pure Python stdlib: executes stack typecheck/lint/unit/component/e2e/smoke commands declared
in `docs/architecture/quality-gates.json`, optionally parses Vitest JSON / Playwright JSON /
JUnit XML reports, and writes an engine-signed execution receipt pinned to `diff_sha256`.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from digoo.analyzers.footprint import compute_diff_snapshot
from digoo.domain import Diagnostic, Severity
from digoo.storage import paths as storage_paths
from digoo.storage.state_store import atomic_write_json

STACK_KINDS = frozenset({"frontend", "backend", "shared", "fullstack", "service", "cli"})
SMOKE_MODES = frozenset({"health-only", "journey"})
FAIL_FAST_LAYERS = frozenset({"typecheck", "lint"})
FAILURE_TAIL_LINES = 25
FRONTEND_HINT_TOKENS = frozenset({"web", "frontend", "fe", "h5", "ui", "client", "mini-program"})
REAL_ENV_MODES = frozenset({"real", "local-live", "staging", "sandbox", "production-canary"})
FORBIDDEN_ENV_MODES = frozenset(
    {"stub", "mock", "fake", "in-memory", "simulated", "dry-run", "not_applicable", "n/a", "none"}
)
_ENV_PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|PENDING|REPLACE_WITH_[A-Z0-9_]+)\b")

COMMAND_LAYERS: tuple[tuple[str, str, str], ...] = (
    ("typecheck_cmd", "typecheck", ""),
    ("lint_cmd", "lint", ""),
    ("test_cmd", "unit", "test_report_path"),
    ("component_test_cmd", "component", "component_report_path"),
    ("e2e_cmd", "e2e", "e2e_report_path"),
    ("smoke_cmd", "smoke", "smoke_report_path"),
)


def receipt_path(root: Path, change_id: str, stage_id: str | None = None) -> Path:
    """Return engine-generated test execution receipt path under protected `.digoo/state/receipts/`."""
    fname = "independent-test-receipt.json" if stage_id == "09-independent-verify" else "test-execution-receipt.json"
    return Path(root) / ".digoo" / "state" / "receipts" / change_id / fname


def load_quality_gates_meta(root: Path) -> dict[str, Any]:
    """Return lightweight metadata about declared stacks, smoke_cmd, and smoke_mode."""
    qg_path = Path(root) / "docs" / "architecture" / "quality-gates.json"
    meta: dict[str, Any] = {
        "exists": False,
        "has_smoke_cmd": False,
        "smoke_mode": "health-only",
        "has_component_cmd": False,
        "has_e2e_cmd": False,
        "browser_replay_required": False,
        "stacks": [],
    }
    if not qg_path.is_file():
        return meta
    try:
        cfg = json.loads(qg_path.read_text(encoding="utf-8"))
    except Exception:
        return meta
    if not isinstance(cfg, dict):
        return meta
    meta["exists"] = True
    if bool(cfg.get("browser_replay_required", False)):
        meta["browser_replay_required"] = True
    stacks = [s for s in (cfg.get("stacks") or []) if isinstance(s, dict)]
    meta["stacks"] = stacks
    for st in stacks:
        if str(st.get("smoke_cmd") or "").strip():
            meta["has_smoke_cmd"] = True
        if str(st.get("smoke_mode") or "").strip().lower() == "journey":
            meta["smoke_mode"] = "journey"
        if str(st.get("component_test_cmd") or "").strip():
            meta["has_component_cmd"] = True
        if str(st.get("e2e_cmd") or "").strip():
            meta["has_e2e_cmd"] = True
        if bool(st.get("browser_replay_required", False)):
            meta["browser_replay_required"] = True
    if str(cfg.get("smoke_mode") or "").strip().lower() == "journey":
        meta["smoke_mode"] = "journey"
    return meta


def _is_frontend_stack(stack: dict[str, Any]) -> bool:
    kind = str(stack.get("kind") or "").strip().lower()
    if kind in ("frontend", "fullstack"):
        return True
    if kind in ("backend", "shared", "service", "cli"):
        return False
    if str(stack.get("component_test_cmd") or "").strip() or str(stack.get("e2e_cmd") or "").strip():
        return True
    sid_tokens = set(str(stack.get("id") or "").lower().replace("_", "-").split("-"))
    path_parts = set(str(stack.get("path") or "").lower().replace("\\", "/").split("/"))
    return bool((sid_tokens | path_parts) & FRONTEND_HINT_TOKENS)


def _parse_test_report(report_file: Path) -> dict[str, Any] | None:
    """Pure-stdlib parser for Vitest JSON, Playwright JSON, or JUnit XML.

    Strictly counts only genuinely passing tests (excluding skipped/pending/todo/failed).
    Does not truncate passing test titles so large suites remain fully cross-checkable.
    """
    if not report_file.is_file():
        return None
    suffix = report_file.suffix.lower()
    try:
        if suffix == ".xml":
            tree = ET.parse(report_file)
            root = tree.getroot()
            suites = [root] if root.tag == "testsuite" else list(root.iter("testsuite"))
            total = 0
            passed = 0
            failed = 0
            skipped = 0
            titles: list[str] = []
            for suite in suites:
                testcases = suite.findall("testcase")
                if testcases:
                    for tc in testcases:
                        total += 1
                        has_fail = (tc.find("failure") is not None) or (tc.find("error") is not None)
                        has_skip = tc.find("skipped") is not None
                        if has_fail:
                            failed += 1
                        elif has_skip:
                            skipped += 1
                        else:
                            passed += 1
                            name = tc.attrib.get("name") or ""
                            if name:
                                titles.append(name)
                else:
                    s_total = int(suite.attrib.get("tests") or 0)
                    s_failed = int(suite.attrib.get("failures") or 0) + int(suite.attrib.get("errors") or 0)
                    s_skipped = int(suite.attrib.get("skipped") or 0)
                    total += s_total
                    failed += s_failed
                    skipped += s_skipped
                    passed += max(0, s_total - s_failed - s_skipped)
            return {
                "format": "junit",
                "total": total,
                "passed": passed,
                "failed": failed,
                "skipped": skipped,
                "tests": titles,
            }

        if suffix == ".json":
            doc = json.loads(report_file.read_text(encoding="utf-8", errors="replace"))
            if not isinstance(doc, dict):
                return None
            # Vitest / Jest JSON format
            if "numTotalTests" in doc or "testResults" in doc:
                total = int(doc.get("numTotalTests") or 0)
                passed = int(doc.get("numPassedTests") or 0)
                failed = int(doc.get("numFailedTests") or 0)
                skipped = int(doc.get("numPendingTests") or 0) + int(doc.get("numTodoTests") or 0)
                tests: list[str] = []
                for tr in doc.get("testResults") or []:
                    if not isinstance(tr, dict):
                        continue
                    for ar in tr.get("assertionResults") or []:
                        if not isinstance(ar, dict):
                            continue
                        status = str(ar.get("status") or "").strip().lower()
                        if status != "passed":
                            continue
                        if ar.get("fullName"):
                            tests.append(str(ar["fullName"]))
                        elif ar.get("title"):
                            tests.append(str(ar["title"]))
                return {
                    "format": "vitest",
                    "total": total,
                    "passed": passed,
                    "failed": failed,
                    "skipped": skipped,
                    "tests": tests,
                }
            # Playwright JSON format
            if "stats" in doc and "suites" in doc:
                stats = doc.get("stats") or {}
                passed = int(stats.get("expected") or 0)
                failed = int(stats.get("unexpected") or 0)
                skipped = int(stats.get("skipped") or 0)
                total = passed + failed + skipped
                tests = []
                attachments: list[dict[str, str]] = []

                def _walk_suites(items: list[Any]) -> None:
                    for s in items:
                        if not isinstance(s, dict):
                            continue
                        for sp in s.get("specs") or []:
                            if not isinstance(sp, dict):
                                continue
                            spec_passed = False
                            for t_entry in sp.get("tests") or []:
                                if not isinstance(t_entry, dict):
                                    continue
                                t_status = str(t_entry.get("status") or "").strip().lower()
                                results = [r for r in (t_entry.get("results") or []) if isinstance(r, dict)]
                                has_passed_result = any(
                                    str(r.get("status") or "").strip().lower() == "passed" for r in results
                                )
                                has_skip_or_fail = (
                                    t_status in ("skipped", "unexpected", "failed", "timedout")
                                    or (
                                        results
                                        and not has_passed_result
                                    )
                                )
                                if (t_status == "expected" or (not t_status and has_passed_result)) and not has_skip_or_fail:
                                    spec_passed = True
                                for res in results:
                                    for att in res.get("attachments") or []:
                                        if isinstance(att, dict) and att.get("path"):
                                            attachments.append(
                                                {
                                                    "name": str(att.get("name") or ""),
                                                    "content_type": str(att.get("contentType") or ""),
                                                    "path": str(att["path"]),
                                                }
                                            )
                            if spec_passed and sp.get("title"):
                                tests.append(str(sp["title"]))
                        _walk_suites(s.get("suites") or [])

                _walk_suites(doc.get("suites") or [])
                out_pw: dict[str, Any] = {
                    "format": "playwright",
                    "total": total,
                    "passed": passed,
                    "failed": failed,
                    "skipped": skipped,
                    "tests": tests,
                }
                if attachments:
                    out_pw["attachments"] = attachments[:50]
                return out_pw
    except Exception:
        return None
    return None


def _resolve_report_path(root: Path, cwd: Path, raw_path: str) -> Path:
    p = Path(raw_path)
    if p.is_absolute():
        return p
    if (cwd / p).exists():
        return cwd / p
    return root / p


def _declared_command_keys(stacks: list[dict[str, Any]]) -> list[tuple[str, str]]:
    keys: list[tuple[str, str]] = []
    for st in stacks:
        sid = str(st.get("id") or "stack")
        for key, _, _ in COMMAND_LAYERS:
            if str(st.get(key) or "").strip():
                keys.append((sid, key))
    return keys


def _can_reuse_receipt(
    rp: Path,
    *,
    stage_id: str | None,
    live_diff_sha: str,
    live_changed: bool,
    live_qg_sha: str,
    has_smoke_cmd: bool,
    expected_cmds: list[tuple[str, str]],
) -> dict[str, Any] | None:
    if not rp.is_file() or not expected_cmds:
        return None
    try:
        rec = json.loads(rp.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(rec, dict):
        return None
    if rec.get("engine_signed") is not True:
        return None
    if str(rec.get("overall_status") or "").upper() != "PASS":
        return None
    rec_stage = str(rec.get("stage_id") or "").strip()
    if stage_id and rec_stage != stage_id:
        return None
    rec_diff = str(rec.get("diff_sha256") or "").strip()
    if live_changed:
        if rec_diff != live_diff_sha:
            return None
    elif rec_diff != live_diff_sha:
        return None
    rec_qg = str(rec.get("quality_gates_sha256") or "").strip()
    if not rec_qg or rec_qg != live_qg_sha:
        return None
    raw_cmds = rec.get("commands")
    if not isinstance(raw_cmds, list) or not raw_cmds:
        return None
    passed_map: dict[tuple[str, str], dict[str, Any]] = {}
    for entry in raw_cmds:
        if not isinstance(entry, dict):
            return None
        if str(entry.get("status") or "").upper() != "PASS":
            return None
        rep = entry.get("report")
        if isinstance(rep, dict):
            if int(rep.get("failed") or 0) > 0 or int(rep.get("total") or 0) <= 0:
                return None
        passed_map[(str(entry.get("stack") or ""), str(entry.get("key") or ""))] = entry
    if not all(k in passed_map for k in expected_cmds):
        return None
    if has_smoke_cmd and str(rec.get("smoke_status") or "").upper() != "PASS":
        return None
    return rec


def _has_quality_gates_waiver(root: Path) -> bool:
    """Require an approved waiver recorded in protected state or event log (never a raw self-waiver in baseline-manifest.json)."""
    base = Path(root)
    state_path = base / ".digoo" / "state" / "project.json"
    if state_path.is_file():
        try:
            proj = json.loads(state_path.read_text(encoding="utf-8"))
        except Exception:
            proj = None
        if isinstance(proj, dict):
            waiver = (proj.get("baseline") or {}).get("quality_gates_waiver")
            if isinstance(waiver, dict):
                if (
                    str(waiver.get("approver") or "").strip()
                    and str(waiver.get("reason") or "").strip()
                    and str(waiver.get("status") or "APPROVED").strip().upper() == "APPROVED"
                ):
                    return True
    ev_path = base / ".digoo" / "events" / "project.jsonl"
    if ev_path.is_file():
        try:
            for line in ev_path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line:
                    continue
                ev = json.loads(line)
                if (
                    isinstance(ev, dict)
                    and ev.get("event") == "quality_gates_waiver_approved"
                    and str(ev.get("approver") or "").strip()
                    and str(ev.get("reason") or "").strip()
                ):
                    return True
        except Exception:
            return False
    return False


def _write_failure_log(
    root: Path,
    *,
    change_id: str | None,
    stage_id: str | None,
    stack_id: str,
    layer: str,
    cmd: str,
    output: str,
) -> str:
    if not change_id:
        return ""
    safe_stage = re.sub(r"[^A-Za-z0-9_.-]+", "_", stage_id or "stage")
    safe_stack = re.sub(r"[^A-Za-z0-9_.-]+", "_", stack_id or "stack")
    safe_layer = re.sub(r"[^A-Za-z0-9_.-]+", "_", layer or "layer")
    rel = f"changes/{change_id}/evidence/logs/{safe_stage}-{safe_stack}-{safe_layer}.log"
    log_path = root / rel
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text(f"$ {cmd}\n\n{output}", encoding="utf-8")
    return rel


def collect_passed_report_tests(receipt: dict[str, Any]) -> dict[str, list[str]]:
    """Map executed layer -> list of passing test titles/fullNames parsed from receipt reports."""
    by_layer: dict[str, list[str]] = {}
    for cmd_rec in receipt.get("commands") or []:
        if not isinstance(cmd_rec, dict):
            continue
        if str(cmd_rec.get("status") or "").upper() != "PASS":
            continue
        layer = str(cmd_rec.get("layer") or "").strip().lower()
        rep = cmd_rec.get("report")
        if not isinstance(rep, dict):
            continue
        raw_tests = rep.get("tests") or []
        if isinstance(raw_tests, list) and raw_tests:
            by_layer.setdefault(layer, []).extend(str(t) for t in raw_tests if str(t).strip())
    return by_layer


def matches_tc_id(tc_id: str, text: str) -> bool:
    """Match a test-case ID token without substring false positives (e.g. `TC-1` must not match `TC-10`)."""
    token = str(tc_id or "").strip()
    if not token or not text:
        return False
    return re.search(rf"(?<![A-Za-z0-9]){re.escape(token)}(?![A-Za-z0-9])", text) is not None


def derive_tc_results_from_receipt(
    root: Path,
    change_id: str,
    receipt: dict[str, Any],
    *,
    existing_results: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Build or enrich `tc_results[]` from Change IR `test_cases[]` and engine receipt reports."""
    ir_path = Path(root) / ".digoo" / "ir" / "changes" / f"{change_id}.json"
    if not ir_path.is_file():
        return list(existing_results or [])
    try:
        ch = json.loads(ir_path.read_text(encoding="utf-8"))
    except Exception:
        return list(existing_results or [])
    if not isinstance(ch, dict):
        return list(existing_results or [])

    existing_by_tc = {
        str(r.get("tc_id") or "").strip(): dict(r)
        for r in (existing_results or [])
        if isinstance(r, dict) and r.get("tc_id")
    }
    passed_by_layer = collect_passed_report_tests(receipt)
    all_test_files: list[Path] = []
    skip_dirs = {".git", "node_modules", ".digoo", "dist", "build", "__pycache__", ".venv", "venv"}
    test_file_re = re.compile(r"(?:\.(?:spec|test)\.[A-Za-z0-9]+$|_test\.[A-Za-z0-9]+$|Test\.(?:java|kt|py)$|^test_.*\.py$)")
    for p in Path(root).rglob("*"):
        if not p.is_file():
            continue
        if any(part in skip_dirs for part in p.parts):
            continue
        if test_file_re.search(p.name):
            all_test_files.append(p)

    derived: list[dict[str, Any]] = []
    seen: set[str] = set()
    for tc in ch.get("test_cases") or []:
        if not isinstance(tc, dict) or not tc.get("id"):
            continue
        tc_id = str(tc["id"]).strip()
        seen.add(tc_id)
        decl_lvl = str(tc.get("level") or "unit").strip().lower()
        if tc_id in existing_by_tc:
            entry = existing_by_tc[tc_id]
            entry.setdefault("declared_level", decl_lvl)
            entry.setdefault("executed_level", decl_lvl)
            derived.append(entry)
            continue
        if decl_lvl not in ("component", "e2e"):
            continue

        matched_title = ""
        matched_layer = ""
        for cand_layer in ([decl_lvl, "e2e"] if decl_lvl == "component" else ["e2e"]):
            hit = next((t for t in passed_by_layer.get(cand_layer, []) if matches_tc_id(tc_id, t)), None)
            if hit:
                matched_title = hit
                matched_layer = cand_layer
                break

        matched_file = ""
        for tf in all_test_files:
            try:
                content = tf.read_text(encoding="utf-8", errors="replace")
            except Exception:
                continue
            if matches_tc_id(tc_id, content):
                matched_file = tf.relative_to(Path(root)).as_posix()
                break

        if matched_title or matched_file:
            derived.append(
                {
                    "tc_id": tc_id,
                    "declared_level": decl_lvl,
                    "executed_level": matched_layer or decl_lvl,
                    "test_file": matched_file,
                    "test_title": matched_title,
                    "status": "PASS" if matched_title else "PENDING",
                }
            )
    for tc_id, entry in existing_by_tc.items():
        if tc_id not in seen:
            derived.append(entry)
    return derived


def run_quality_gates_config(
    root: Path,
    *,
    change_id: str | None = None,
    stage_id: str | None = None,
    has_frontend_ui: bool = False,
    track: str = "full",
    changed_files: list[str] | None = None,
    base_ref: str | None = None,
    rerun: bool = False,
) -> list[Diagnostic]:
    """Run stack quality commands declared in `docs/architecture/quality-gates.json` and emit an engine receipt.

    - On `full`/`standard` tracks (Stage 08/09), missing `quality-gates.json` fails closed unless
      `docs/architecture/baseline-manifest.json` records a non-empty `quality_gates_waiver`.
    - When `change_id` is provided and `rerun=False`, reuses an existing PASS receipt for the same
      `stage_id`, `diff_sha256`, and `quality_gates_sha256` to avoid double-running heavy test suites.
    """
    base = Path(root).resolve()
    qg_path = base / "docs" / "architecture" / "quality-gates.json"
    if not qg_path.is_file():
        if (
            track in ("full", "standard")
            and stage_id in ("08-implementation", "09-independent-verify")
            and not _has_quality_gates_waiver(base)
        ):
            return [
                Diagnostic(
                    "QG_CONFIG_MISSING",
                    Severity.ERROR,
                    f"Missing docs/architecture/quality-gates.json on track={track!r}; Stage 08/09 cannot skip automated test execution silently.",
                    path="docs/architecture/quality-gates.json",
                    fix_hint="Configure docs/architecture/quality-gates.json (stacks[].test_cmd / component_test_cmd / e2e_cmd) or record an approved quality_gates_waiver via dag.approve_quality_gates_waiver().",
                )
            ]
        return []
    try:
        cfg = json.loads(qg_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return [Diagnostic("QUALITY_GATES_PARSE", Severity.ERROR, str(exc), path="docs/architecture/quality-gates.json")]

    stacks = cfg.get("stacks") or []
    if not isinstance(stacks, list):
        return [Diagnostic("QUALITY_GATES_FORMAT", Severity.ERROR, "stacks must be a list")]

    diags: list[Diagnostic] = []
    # Enforce frontend behavior test command on full/standard UI Changes
    valid_stacks = [s for s in stacks if isinstance(s, dict)]
    expected_cmds = _declared_command_keys(valid_stacks)
    if not valid_stacks or not expected_cmds:
        return [
            Diagnostic(
                "QG_EMPTY_COMMANDS",
                Severity.ERROR,
                "quality-gates.json declares no executable stack commands (cannot produce zero-execution PASS).",
                path="docs/architecture/quality-gates.json",
                fix_hint="Add at least one stack entry with test_cmd, component_test_cmd, or e2e_cmd.",
            )
        ]
    has_any_fe_behavior = any(
        str(s.get("component_test_cmd") or "").strip() or str(s.get("e2e_cmd") or "").strip()
        for s in valid_stacks
    )
    if has_frontend_ui and track in ("full", "standard") and valid_stacks and not has_any_fe_behavior:
        diags.append(
            Diagnostic(
                "QG_FRONTEND_BEHAVIOR_CMD_MISSING",
                Severity.ERROR,
                "Frontend UI Change on full/standard track requires quality-gates.json to configure `component_test_cmd` or `e2e_cmd` (unit/utils tests alone cannot prove page behavior).",
                path="docs/architecture/quality-gates.json",
                fix_hint="Add `component_test_cmd` (e.g. Vitest + Testing Library / @vue/test-utils) and/or `e2e_cmd` (Playwright/Cypress) to the frontend stack.",
            )
        )
        return diags

    live_qg_sha = storage_paths.sha256_file(qg_path)
    meta = load_quality_gates_meta(base)
    snap: dict[str, Any] | None = None
    if change_id:
        snap = compute_diff_snapshot(base, changed_files=changed_files, base_ref=base_ref, change_id=change_id)
        if not rerun:
            rp = receipt_path(base, change_id, stage_id)
            reused = _can_reuse_receipt(
                rp,
                stage_id=stage_id,
                live_diff_sha=snap["diff_sha256"],
                live_changed=bool(snap["changed_files"]),
                live_qg_sha=live_qg_sha,
                has_smoke_cmd=bool(meta["has_smoke_cmd"]),
                expected_cmds=expected_cmds,
            )
            if reused is not None:
                return [
                    Diagnostic(
                        "QUALITY_TESTS_REUSED",
                        Severity.INFO,
                        f"Reused matching PASS receipt {rp.relative_to(base).as_posix()} (diff_sha256={snap['diff_sha256'][:12] or 'clean'}).",
                        path=rp.relative_to(base).as_posix(),
                    )
                ]

    command_records: list[dict[str, Any]] = []
    layer_counts: dict[str, int] = {
        "typecheck": 0,
        "lint": 0,
        "unit": 0,
        "component": 0,
        "e2e": 0,
        "smoke": 0,
    }
    smoke_executed = False
    smoke_failed = False

    for stack in valid_stacks:
        sid = str(stack.get("id") or "stack")
        cwd = base / str(stack.get("path") or ".")
        timeout = int(stack.get("timeout_seconds") or 300)
        is_fe = _is_frontend_stack(stack)
        stack_halted_reason = ""

        for key, layer, report_key in COMMAND_LAYERS:
            cmd = str(stack.get(key) or "").strip()
            if not cmd:
                continue
            if stack_halted_reason:
                command_records.append(
                    {
                        "stack": sid,
                        "is_frontend": is_fe,
                        "key": key,
                        "layer": layer,
                        "cmd": cmd,
                        "exit_code": None,
                        "status": "SKIPPED_FAIL_FAST",
                        "duration_ms": 0.0,
                        "tail": f"Skipped because {stack_halted_reason} failed",
                    }
                )
                continue
            if layer == "smoke":
                smoke_executed = True
            t0 = time.perf_counter()
            try:
                proc = subprocess.run(
                    cmd,
                    shell=True,
                    cwd=str(cwd),
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=timeout,
                    check=False,
                )
            except subprocess.TimeoutExpired:
                elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                if layer == "smoke":
                    smoke_failed = True
                if layer in FAIL_FAST_LAYERS:
                    stack_halted_reason = key
                diags.append(
                    Diagnostic(
                        "TOOLCHAIN_TIMEOUT",
                        Severity.ERROR,
                        f"Stack {sid} {key} timed out after {timeout}s: {cmd}",
                    )
                )
                command_records.append(
                    {
                        "stack": sid,
                        "is_frontend": is_fe,
                        "key": key,
                        "layer": layer,
                        "cmd": cmd,
                        "exit_code": -1,
                        "status": "TIMEOUT",
                        "duration_ms": elapsed_ms,
                        "tail": "",
                    }
                )
                continue

            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            combined_out = ((proc.stdout or "") + ("\n" if proc.stdout and proc.stderr else "") + (proc.stderr or "")).strip()
            tail = combined_out.splitlines()[-FAILURE_TAIL_LINES:]
            status = "PASS" if proc.returncode == 0 else "FAIL"
            log_rel = ""
            if proc.returncode != 0:
                if layer == "smoke":
                    smoke_failed = True
                if layer in FAIL_FAST_LAYERS:
                    stack_halted_reason = key
                log_rel = _write_failure_log(
                    base,
                    change_id=change_id,
                    stage_id=stage_id,
                    stack_id=sid,
                    layer=layer,
                    cmd=cmd,
                    output=combined_out,
                )
                log_hint = f" (full log: {log_rel})" if log_rel else ""
                diags.append(
                    Diagnostic(
                        "TOOLCHAIN_CMD_FAILED",
                        Severity.ERROR,
                        f"Stack {sid} {key} exited {proc.returncode}{log_hint}: {' | '.join(tail)}",
                        path=log_rel or None,
                        fix_hint=f"Re-run `{cmd}` in `{cwd}` and fix failures.",
                    )
                )

            rec: dict[str, Any] = {
                "stack": sid,
                "is_frontend": is_fe,
                "key": key,
                "layer": layer,
                "cmd": cmd,
                "exit_code": proc.returncode,
                "status": status,
                "duration_ms": elapsed_ms,
                "tail": " | ".join(tail),
            }
            if log_rel:
                rec["log_path"] = log_rel
            if report_key:
                raw_rp = str(stack.get(report_key) or "").strip()
                if raw_rp:
                    rp = _resolve_report_path(base, cwd, raw_rp)
                    parsed = _parse_test_report(rp)
                    if parsed is not None:
                        rec["report"] = parsed
                        layer_counts[layer] += int(parsed.get("passed") or 0)
                        rep_failed = int(parsed.get("failed") or 0)
                        rep_total = int(parsed.get("total") or 0)
                        if rep_failed > 0:
                            rec["status"] = "FAIL"
                            if layer == "smoke":
                                smoke_failed = True
                            diags.append(
                                Diagnostic(
                                    "TOOLCHAIN_REPORT_FAILED",
                                    Severity.ERROR,
                                    f"Stack {sid} {key} report ({raw_rp}) recorded {rep_failed} failed test(s).",
                                    path=raw_rp,
                                )
                            )
                        elif rep_total <= 0:
                            rec["status"] = "FAIL"
                            if layer == "smoke":
                                smoke_failed = True
                            diags.append(
                                Diagnostic(
                                    "TOOLCHAIN_REPORT_EMPTY",
                                    Severity.ERROR,
                                    f"Stack {sid} {key} report ({raw_rp}) executed 0 tests (zero-execution PASS forbidden).",
                                    path=raw_rp,
                                )
                            )
            if "report" not in rec and rec["status"] == "PASS":
                layer_counts[layer] += 1
            command_records.append(rec)

    if change_id:
        if snap is None:
            snap = compute_diff_snapshot(base, changed_files=changed_files, base_ref=base_ref, change_id=change_id)
        smoke_status = "NOT_CONFIGURED"
        if smoke_executed:
            smoke_status = "FAIL" if smoke_failed else "PASS"
        has_err = any(d.severity == Severity.ERROR for d in diags)
        from digoo import __version__
        from digoo.spec import load_workflow_spec

        spec = load_workflow_spec()
        receipt = {
            "schema_version": "1.2",
            "engine_signed": True,
            "engine_version": __version__,
            "spec_sha256": spec.raw_sha256,
            "engine_pid": os.getpid(),
            "generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
            "stage_id": stage_id or "",
            "change_id": change_id,
            "diff_sha256": snap["diff_sha256"],
            "quality_gates_sha256": live_qg_sha,
            "overall_status": "FAIL" if has_err else "PASS",
            "smoke_status": smoke_status,
            "smoke_mode": meta["smoke_mode"],
            "layer_counts": layer_counts,
            "commands": command_records,
        }
        atomic_write_json(receipt_path(base, change_id, stage_id), receipt)

    return diags


def validate_quality_gates_file(root: Path) -> list[Diagnostic]:
    qg_path = Path(root) / "docs" / "architecture" / "quality-gates.json"
    if not qg_path.is_file():
        return []
    try:
        doc: Any = json.loads(qg_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return [Diagnostic("QG_PARSE", Severity.ERROR, str(exc), path="docs/architecture/quality-gates.json")]
    stacks = doc.get("stacks") if isinstance(doc, dict) else None
    if not isinstance(stacks, list) or not stacks:
        return [
            Diagnostic(
                "QG_EMPTY",
                Severity.ERROR,
                "quality-gates.json must declare at least one stack entry",
                path="docs/architecture/quality-gates.json",
            )
        ]
    diags: list[Diagnostic] = []
    top_smoke = doc.get("smoke_mode")
    if top_smoke is not None and str(top_smoke).strip().lower() not in SMOKE_MODES:
        diags.append(
            Diagnostic(
                "QG_SMOKE_MODE_INVALID",
                Severity.ERROR,
                f"quality-gates.json smoke_mode must be 'health-only' or 'journey' (got {top_smoke!r}).",
                path="docs/architecture/quality-gates.json",
            )
        )
    for st in stacks:
        if not isinstance(st, dict) or not st.get("id"):
            diags.append(
                Diagnostic(
                    "QG_STACK_INVALID",
                    Severity.ERROR,
                    "Each stack in quality-gates.json requires 'id'",
                    path="docs/architecture/quality-gates.json",
                )
            )
            continue
        has_any_test = any(str(st.get(k) or "").strip() for k in ("test_cmd", "component_test_cmd", "e2e_cmd"))
        if not has_any_test:
            diags.append(
                Diagnostic(
                    "QG_STACK_INVALID",
                    Severity.ERROR,
                    f"Stack {st.get('id')!r} requires at least one of 'test_cmd', 'component_test_cmd', or 'e2e_cmd'",
                    path="docs/architecture/quality-gates.json",
                )
            )
        kind = st.get("kind")
        if kind is not None and str(kind).strip().lower() not in STACK_KINDS:
            diags.append(
                Diagnostic(
                    "QG_STACK_KIND_INVALID",
                    Severity.ERROR,
                    f"Stack {st.get('id')!r} has invalid kind {kind!r} (expected one of: {', '.join(sorted(STACK_KINDS))})",
                    path="docs/architecture/quality-gates.json",
                )
            )
        sm = st.get("smoke_mode")
        if sm is not None and str(sm).strip().lower() not in SMOKE_MODES:
            diags.append(
                Diagnostic(
                    "QG_SMOKE_MODE_INVALID",
                    Severity.ERROR,
                    f"Stack {st.get('id')!r} has invalid smoke_mode {sm!r} (expected 'health-only' or 'journey')",
                    path="docs/architecture/quality-gates.json",
                )
            )
    return diags


def _validate_env_mode_and_stub_flag(
    mode_raw: Any,
    used_stubs_raw: Any,
    *,
    label: str,
    rel: str,
    invalid_code: str,
    stub_flag_code: str,
) -> list[Diagnostic]:
    diags: list[Diagnostic] = []
    mode = str(mode_raw or "").strip().lower()
    allowed_str = ", ".join(sorted(REAL_ENV_MODES))
    if mode in FORBIDDEN_ENV_MODES:
        diags.append(
            Diagnostic(
                "IV_STUB_VERIFICATION_FORBIDDEN",
                Severity.ERROR,
                f"{label} mode={mode_raw!r} is forbidden in Stage 09; stub/mock/fake/in-memory or N/A verification cannot pass.",
                path=rel,
                fix_hint=f"Run Stage 09 against a real environment and set mode to one of: {allowed_str}.",
            )
        )
    elif mode not in REAL_ENV_MODES:
        diags.append(
            Diagnostic(
                invalid_code,
                Severity.ERROR,
                f"{label} mode={mode_raw!r} must be one of: {allowed_str}.",
                path=rel,
                fix_hint=f"Set mode to one of: {allowed_str}.",
            )
        )

    if used_stubs_raw is True:
        diags.append(
            Diagnostic(
                "IV_STUB_VERIFICATION_FORBIDDEN",
                Severity.ERROR,
                f"{label} used_stubs=true is forbidden in Stage 09; real-environment verification must not rely on stubs or mocks.",
                path=rel,
                fix_hint="Re-run verification against real services/sandbox with used_stubs=false.",
            )
        )
    elif not isinstance(used_stubs_raw, bool):
        diags.append(
            Diagnostic(
                stub_flag_code,
                Severity.ERROR,
                f"{label} requires explicit boolean used_stubs=false.",
                path=rel,
                fix_hint="Set `used_stubs: false` after confirming verification ran without stubs/mocks.",
            )
        )
    return diags


def validate_verification_env(
    doc: dict[str, Any],
    *,
    track: str = "full",
    rel: str = "independent-verification.json",
    external_interfaces: list[dict[str, Any]] | None = None,
) -> list[Diagnostic]:
    """Validate Stage 09 real-environment verification evidence and block stub/mock/N/A runs.

    - On `full` and `standard` tracks, `verification_env` is strictly required (fail-closed, no NOT_APPLICABLE).
    - On `micro` track, `verification_env` may be omitted, but any stub/mock/fake/in-memory marker
      in `doc`, `test_runs[]`, `verification_env`, or `external_interface_checks[]` is blocked.
    """
    diags: list[Diagnostic] = []
    strict = track in ("full", "standard")
    ext_list = [e for e in (external_interfaces or []) if isinstance(e, dict) and str(e.get("id") or "").strip()]
    allowed_str = ", ".join(sorted(REAL_ENV_MODES))

    # Reject top-level stub flags on every track
    if doc.get("used_stubs") is True:
        diags.append(
            Diagnostic(
                "IV_STUB_VERIFICATION_FORBIDDEN",
                Severity.ERROR,
                "Stage 09 evidence reports used_stubs=true; stub verification is forbidden.",
                path=rel,
            )
        )

    # Reject stub/mock/fake/N/A markers inside test_runs[] on every track
    raw_runs = doc.get("test_runs")
    if isinstance(raw_runs, list):
        for idx, tr in enumerate(raw_runs, start=1):
            if not isinstance(tr, dict):
                continue
            rname = str(tr.get("name") or f"test_runs[{idx}]").strip()
            if tr.get("used_stubs") is True:
                diags.append(
                    Diagnostic(
                        "IV_STUB_VERIFICATION_FORBIDDEN",
                        Severity.ERROR,
                        f"test_runs[{rname}] reports used_stubs=true; stub verification is forbidden in Stage 09.",
                        path=rel,
                    )
                )
            for key in ("mode", "env", "environment", "double", "test_double"):
                val = str(tr.get(key) or "").strip().lower()
                if val in FORBIDDEN_ENV_MODES:
                    diags.append(
                        Diagnostic(
                            "IV_STUB_VERIFICATION_FORBIDDEN",
                            Severity.ERROR,
                            f"test_runs[{rname}].{key}={tr.get(key)!r} is forbidden in Stage 09; run against a real environment.",
                            path=rel,
                        )
                    )

    env = doc.get("verification_env")
    if env is None:
        if strict:
            diags.append(
                Diagnostic(
                    "IV_VERIFICATION_ENV_MISSING",
                    Severity.ERROR,
                    f"verification_env is required on track={track!r} for Stage 09 real-environment verification (no NOT_APPLICABLE bypass).",
                    path=rel,
                    fix_hint=(
                        "Add verification_env: {mode: '<" + allowed_str + ">', "
                        "used_stubs: false, target: '<real-env-url-or-target>', verified_services: [...]}"
                        + (" plus external_interface_checks[] covering declared external_interfaces[]." if ext_list else ".")
                        + " If external config is missing, stop and ask the user to provide it (never fall back to stubs/mocks or record raw secrets)."
                    ),
                )
            )
        return diags

    if not isinstance(env, dict):
        return diags + [
            Diagnostic(
                "IV_VERIFICATION_ENV_INVALID",
                Severity.ERROR,
                "verification_env must be a JSON object.",
                path=rel,
            )
        ]

    # Optional explicit external config readiness marker — block if waiting on user-provided config
    ext_cfg_status = str(env.get("external_config_status") or "").strip().upper()
    if ext_cfg_status and ext_cfg_status in ("MISSING", "PENDING", "WAITING_USER", "PENDING_USER", "UNAVAILABLE"):
        diags.append(
            Diagnostic(
                "IV_EXTERNAL_CONFIG_PENDING",
                Severity.ERROR,
                f"verification_env.external_config_status={env.get('external_config_status')!r}; Stage 09 is blocked waiting for user-provided external configuration.",
                path=rel,
                fix_hint=(
                    "Communicate the missing external configuration items (service/interface, env var or key name, target environment, purpose) "
                    "to the user and ask them to provide it; stop and wait instead of falling back to stubs/mocks, and never record raw secrets in evidence JSON."
                ),
            )
        )

    # Optional explicit test data readiness marker — block if waiting on user-provided real-env test data
    td_status = str(env.get("test_data_status") or "").strip().upper()
    if td_status and td_status in ("MISSING", "PENDING", "WAITING_USER", "PENDING_USER", "UNAVAILABLE"):
        diags.append(
            Diagnostic(
                "IV_TEST_DATA_PENDING",
                Severity.ERROR,
                f"verification_env.test_data_status={env.get('test_data_status')!r}; Stage 09 is blocked waiting for user-provided real-environment test data.",
                path=rel,
                fix_hint=(
                    "First check existing fixtures/seed scripts; if real-environment test data is missing (test accounts, sample IDs, "
                    "upload files, sandbox parameters, or isolation/cleanup policy), stop and ask the user to provide desensitized test data. "
                    "Never fabricate data, fall back to stubs/mocks, or write sensitive secrets into evidence JSON."
                ),
            )
        )

    # Validate optional test_data_sources[]
    if "test_data_sources" in env and env["test_data_sources"] is not None:
        tds = env["test_data_sources"]
        if not isinstance(tds, list):
            diags.append(
                Diagnostic(
                    "IV_VERIFICATION_ENV_INVALID",
                    Severity.ERROR,
                    "verification_env.test_data_sources must be a list when provided.",
                    path=rel,
                )
            )
        else:
            for idx, item in enumerate(tds, start=1):
                if isinstance(item, str):
                    if not item.strip() or _ENV_PLACEHOLDER_RE.search(item):
                        diags.append(
                            Diagnostic(
                                "IV_VERIFICATION_ENV_INVALID",
                                Severity.ERROR,
                                f"verification_env.test_data_sources[{idx}] must be a non-empty source reference without placeholders.",
                                path=rel,
                            )
                        )
                elif isinstance(item, dict):
                    label = str(item.get("name") or item.get("source") or item.get("ref") or "").strip()
                    if not label or _ENV_PLACEHOLDER_RE.search(label):
                        diags.append(
                            Diagnostic(
                                "IV_VERIFICATION_ENV_INVALID",
                                Severity.ERROR,
                                f"verification_env.test_data_sources[{idx}] requires non-empty name/source/ref without placeholders.",
                                path=rel,
                            )
                        )
                    if item.get("used_stubs") is True or str(item.get("mode") or "").strip().lower() in FORBIDDEN_ENV_MODES:
                        diags.append(
                            Diagnostic(
                                "IV_STUB_VERIFICATION_FORBIDDEN",
                                Severity.ERROR,
                                f"verification_env.test_data_sources[{label or idx}] reports stub/mock data; forbidden in Stage 09.",
                                path=rel,
                            )
                        )
                else:
                    diags.append(
                        Diagnostic(
                            "IV_VERIFICATION_ENV_INVALID",
                            Severity.ERROR,
                            f"verification_env.test_data_sources[{idx}] must be a string or object.",
                            path=rel,
                        )
                    )

    diags.extend(
        _validate_env_mode_and_stub_flag(
            env.get("mode"),
            env.get("used_stubs"),
            label="verification_env",
            rel=rel,
            invalid_code="IV_VERIFICATION_ENV_MODE_INVALID",
            stub_flag_code="IV_VERIFICATION_ENV_STUB_FLAG_INVALID",
        )
    )

    target = str(env.get("target") or "").strip()
    if not target or _ENV_PLACEHOLDER_RE.search(target):
        diags.append(
            Diagnostic(
                "IV_VERIFICATION_ENV_TARGET_MISSING",
                Severity.ERROR,
                "verification_env.target must record a concrete real environment target (URL, host, cluster, or live local address) without placeholders.",
                path=rel,
                fix_hint=(
                    "Set verification_env.target to the real environment endpoint/address used during verification; "
                    "if missing, stop and ask the user to provide the external environment configuration."
                ),
            )
        )

    # Validate optional verified_services[]
    if "verified_services" in env and env["verified_services"] is not None:
        vsvcs = env["verified_services"]
        if not isinstance(vsvcs, list):
            diags.append(
                Diagnostic(
                    "IV_VERIFICATION_ENV_INVALID",
                    Severity.ERROR,
                    "verification_env.verified_services must be a list when provided.",
                    path=rel,
                )
            )
        else:
            for idx, svc in enumerate(vsvcs, start=1):
                if isinstance(svc, str):
                    if not svc.strip() or _ENV_PLACEHOLDER_RE.search(svc):
                        diags.append(
                            Diagnostic(
                                "IV_VERIFICATION_ENV_INVALID",
                                Severity.ERROR,
                                f"verification_env.verified_services[{idx}] must be a non-empty service identifier without placeholders.",
                                path=rel,
                            )
                        )
                elif isinstance(svc, dict):
                    sname = str(svc.get("name") or svc.get("service") or "").strip()
                    if not sname or _ENV_PLACEHOLDER_RE.search(sname):
                        diags.append(
                            Diagnostic(
                                "IV_VERIFICATION_ENV_INVALID",
                                Severity.ERROR,
                                f"verification_env.verified_services[{idx}] requires non-empty name without placeholders.",
                                path=rel,
                            )
                        )
                    if svc.get("used_stubs") is True or str(svc.get("mode") or "").strip().lower() in FORBIDDEN_ENV_MODES:
                        diags.append(
                            Diagnostic(
                                "IV_STUB_VERIFICATION_FORBIDDEN",
                                Severity.ERROR,
                                f"verification_env.verified_services[{sname or idx}] reports stub/mock verification; forbidden in Stage 09.",
                                path=rel,
                            )
                        )
                else:
                    diags.append(
                        Diagnostic(
                            "IV_VERIFICATION_ENV_INVALID",
                            Severity.ERROR,
                            f"verification_env.verified_services[{idx}] must be a string or object.",
                            path=rel,
                        )
                    )

    # Validate external_interface_checks[]
    raw_ext_checks = env.get("external_interface_checks")
    must_check_ext = (strict and bool(ext_list)) or (raw_ext_checks is not None)
    if must_check_ext:
        if not isinstance(raw_ext_checks, list):
            if ext_list:
                missing_ids = ", ".join(str(e["id"]).strip() for e in ext_list)
                diags.append(
                    Diagnostic(
                        "IV_EXT_IFACE_CHECK_MISSING",
                        Severity.ERROR,
                        f"Change declares external_interfaces ({missing_ids}); verification_env.external_interface_checks[] must verify each against a real/sandbox environment.",
                        path=rel,
                        fix_hint="Add external_interface_checks: [{id, mode, target, used_stubs: false, verdict: 'PASS'}].",
                    )
                )
            else:
                diags.append(
                    Diagnostic(
                        "IV_EXT_IFACE_REAL_ENV_INVALID",
                        Severity.ERROR,
                        "verification_env.external_interface_checks must be a list when provided.",
                        path=rel,
                    )
                )
        else:
            checks_by_id: dict[str, dict[str, Any]] = {}
            for idx, chk in enumerate(raw_ext_checks, start=1):
                if not isinstance(chk, dict):
                    diags.append(
                        Diagnostic(
                            "IV_EXT_IFACE_REAL_ENV_INVALID",
                            Severity.ERROR,
                            f"external_interface_checks[{idx}] must be a JSON object.",
                            path=rel,
                        )
                    )
                    continue
                eid = str(chk.get("id") or "").strip()
                label = f"external_interface_checks[{eid or idx}]"
                if not eid:
                    diags.append(
                        Diagnostic(
                            "IV_EXT_IFACE_REAL_ENV_INVALID",
                            Severity.ERROR,
                            f"external_interface_checks[{idx}] requires non-empty id.",
                            path=rel,
                        )
                    )
                else:
                    checks_by_id[eid] = chk
                diags.extend(
                    _validate_env_mode_and_stub_flag(
                        chk.get("mode"),
                        chk.get("used_stubs"),
                        label=label,
                        rel=rel,
                        invalid_code="IV_EXT_IFACE_REAL_ENV_INVALID",
                        stub_flag_code="IV_EXT_IFACE_REAL_ENV_INVALID",
                    )
                )
                ctarget = str(chk.get("target") or "").strip()
                if not ctarget or _ENV_PLACEHOLDER_RE.search(ctarget):
                    diags.append(
                        Diagnostic(
                            "IV_EXT_IFACE_REAL_ENV_INVALID",
                            Severity.ERROR,
                            f"{label}.target must record a concrete real/sandbox endpoint without placeholders.",
                            path=rel,
                        )
                    )
                if str(chk.get("verdict") or "").strip().upper() != "PASS":
                    diags.append(
                        Diagnostic(
                            "IV_EXT_IFACE_CHECK_FAILED",
                            Severity.ERROR,
                            f"{label}.verdict is {chk.get('verdict')!r} (expected 'PASS').",
                            path=rel,
                        )
                    )
            if strict:
                for ext in ext_list:
                    eid = str(ext["id"]).strip()
                    if eid not in checks_by_id:
                        diags.append(
                            Diagnostic(
                                "IV_EXT_IFACE_CHECK_MISSING",
                                Severity.ERROR,
                                f"verification_env.external_interface_checks[] is missing entry for declared external interface {eid!r}.",
                                path=rel,
                                fix_hint=f"Verify {eid!r} against a real/sandbox endpoint and record its check entry.",
                            )
                        )
    return diags
