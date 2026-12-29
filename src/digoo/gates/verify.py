"""Native project toolchain test & layered quality-gate executor with tamper-proof receipts.

Pure Python stdlib: executes stack typecheck/lint/unit/component/e2e/smoke commands declared
in `docs/architecture/quality-gates.json`, optionally parses Vitest JSON / Playwright JSON /
JUnit XML reports, and writes an engine-signed execution receipt pinned to `diff_sha256`.
"""
from __future__ import annotations

import json
import re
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
