"""Native project toolchain test & layered quality-gate executor with tamper-proof receipts.

Pure Python stdlib: executes stack typecheck/lint/unit/component/e2e/smoke commands declared
in `docs/architecture/quality-gates.json`, optionally parses Vitest JSON / Playwright JSON /
JUnit XML reports, and writes an engine-signed execution receipt pinned to `diff_sha256`.
"""
from __future__ import annotations

import json
import subprocess
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from digoo.analyzers.footprint import compute_diff_snapshot
from digoo.domain import Diagnostic, Severity
from digoo.storage.state_store import atomic_write_json

STACK_KINDS = frozenset({"frontend", "backend", "shared", "fullstack", "service", "cli"})
SMOKE_MODES = frozenset({"health-only", "journey"})
FRONTEND_HINT_TOKENS = frozenset({"web", "frontend", "fe", "h5", "ui", "client", "mini-program"})

COMMAND_LAYERS: tuple[tuple[str, str, str], ...] = (
    ("typecheck_cmd", "typecheck", ""),
    ("lint_cmd", "lint", ""),
    ("test_cmd", "unit", "test_report_path"),
    ("component_test_cmd", "component", "component_report_path"),
    ("e2e_cmd", "e2e", "e2e_report_path"),
    ("smoke_cmd", "smoke", "smoke_report_path"),
)


def receipt_path(root: Path, change_id: str, stage_id: str | None = None) -> Path:
    """Return engine-generated test execution receipt path for a Change stage."""
    fname = "independent-test-receipt.json" if stage_id == "09-independent-verify" else "test-execution-receipt.json"
    return Path(root) / "changes" / change_id / "evidence" / fname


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
    """Best-effort pure-stdlib parser for Vitest JSON, Playwright JSON, or JUnit XML."""
    if not report_file.is_file():
        return None
    suffix = report_file.suffix.lower()
    try:
        if suffix == ".xml":
            tree = ET.parse(report_file)
            root = tree.getroot()
            suites = [root] if root.tag == "testsuite" else list(root.iter("testsuite"))
            total = 0
            failed = 0
            titles: list[str] = []
            for suite in suites:
                total += int(suite.attrib.get("tests") or 0)
                failed += int(suite.attrib.get("failures") or 0) + int(suite.attrib.get("errors") or 0)
                for tc in suite.findall("testcase"):
                    name = tc.attrib.get("name") or ""
                    if name:
                        titles.append(name)
            return {"format": "junit", "total": total, "passed": max(0, total - failed), "failed": failed, "tests": titles[:200]}

        if suffix == ".json":
            doc = json.loads(report_file.read_text(encoding="utf-8", errors="replace"))
            if not isinstance(doc, dict):
                return None
            # Vitest / Jest JSON format
            if "numTotalTests" in doc or "testResults" in doc:
                total = int(doc.get("numTotalTests") or 0)
                passed = int(doc.get("numPassedTests") or 0)
                failed = int(doc.get("numFailedTests") or 0)
                tests: list[str] = []
                for tr in doc.get("testResults") or []:
                    if not isinstance(tr, dict):
                        continue
                    for ar in tr.get("assertionResults") or []:
                        if isinstance(ar, dict) and ar.get("fullName"):
                            tests.append(str(ar["fullName"]))
                        elif isinstance(ar, dict) and ar.get("title"):
                            tests.append(str(ar["title"]))
                return {"format": "vitest", "total": total, "passed": passed, "failed": failed, "tests": tests[:200]}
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
                            if sp.get("title"):
                                tests.append(str(sp["title"]))
                            for t_entry in sp.get("tests") or []:
                                if not isinstance(t_entry, dict):
                                    continue
                                for res in t_entry.get("results") or []:
                                    if not isinstance(res, dict):
                                        continue
                                    for att in res.get("attachments") or []:
                                        if isinstance(att, dict) and att.get("path"):
                                            attachments.append(
                                                {
                                                    "name": str(att.get("name") or ""),
                                                    "content_type": str(att.get("contentType") or ""),
                                                    "path": str(att["path"]),
                                                }
                                            )
                        _walk_suites(s.get("suites") or [])

                _walk_suites(doc.get("suites") or [])
                out_pw: dict[str, Any] = {"format": "playwright", "total": total, "passed": passed, "failed": failed, "tests": tests[:200]}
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


def run_quality_gates_config(
    root: Path,
    *,
    change_id: str | None = None,
    stage_id: str | None = None,
    has_frontend_ui: bool = False,
    track: str = "full",
    changed_files: list[str] | None = None,
    base_ref: str | None = None,
) -> list[Diagnostic]:
    """Run stack quality commands declared in `docs/architecture/quality-gates.json` and emit an engine receipt.

    When `quality-gates.json` is absent, returns empty diagnostics (explicitly opt-in for early repos).
    """
    base = Path(root).resolve()
    qg_path = base / "docs" / "architecture" / "quality-gates.json"
    if not qg_path.is_file():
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

        for key, layer, report_key in COMMAND_LAYERS:
            cmd = str(stack.get(key) or "").strip()
            if not cmd:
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
            tail = ((proc.stdout or "") + (proc.stderr or "")).strip().splitlines()[-3:]
            status = "PASS" if proc.returncode == 0 else "FAIL"
            if proc.returncode != 0:
                if layer == "smoke":
                    smoke_failed = True
                diags.append(
                    Diagnostic(
                        "TOOLCHAIN_CMD_FAILED",
                        Severity.ERROR,
                        f"Stack {sid} {key} exited {proc.returncode}: {' | '.join(tail)}",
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
            if report_key:
                raw_rp = str(stack.get(report_key) or "").strip()
                if raw_rp:
                    rp = _resolve_report_path(base, cwd, raw_rp)
                    parsed = _parse_test_report(rp)
                    if parsed is not None:
                        rec["report"] = parsed
                        layer_counts[layer] += int(parsed.get("passed") or 0)
            if "report" not in rec and status == "PASS":
                layer_counts[layer] += 1
            command_records.append(rec)

    if change_id:
        snap = compute_diff_snapshot(base, changed_files=changed_files, base_ref=base_ref, change_id=change_id)
        smoke_status = "NOT_CONFIGURED"
        if smoke_executed:
            smoke_status = "FAIL" if smoke_failed else "PASS"
        has_err = any(d.severity == Severity.ERROR for d in diags)
        receipt = {
            "schema_version": "1.0",
            "generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
            "stage_id": stage_id or "",
            "change_id": change_id,
            "diff_sha256": snap["diff_sha256"],
            "overall_status": "FAIL" if has_err else "PASS",
            "smoke_status": smoke_status,
            "smoke_mode": load_quality_gates_meta(base)["smoke_mode"],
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
