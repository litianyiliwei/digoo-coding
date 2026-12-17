#!/usr/bin/env python3
"""Validate independent verification report and machine-readable evidence.

UI Changes are verified by independent runtime geometry measurements
(`layout_checks` + `figma-layout-check.json`), not by screenshots.
"""
import argparse, csv, hashlib, json, re, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gate_common

p = argparse.ArgumentParser()
p.add_argument("--report", required=True)
p.add_argument("--evidence", required=True)
p.add_argument("--root", default=str(Path(__file__).resolve().parents[1]),
               help="Project root (defaults to this repository)")
a = p.parse_args()
root = Path(a.root).resolve()
profile = gate_common.get_governance_profile(root)
GATES_REL = "docs/architecture/quality-gates.json"


def resolve(raw):
    x = Path(raw)
    x = (root / x).resolve() if not x.is_absolute() else x.resolve()
    x.relative_to(root.resolve())
    return x


def blocking_gate_pairs(gates_doc):
    """Return the blocking ``(stack_id, tool_id)`` set, or None if malformed."""
    if not isinstance(gates_doc, dict):
        return None
    stacks = gates_doc.get("stacks")
    if not isinstance(stacks, list):
        return None
    blocking = set()
    for stack in stacks:
        if not isinstance(stack, dict) or not isinstance(stack.get("id"), str):
            continue
        tools = stack.get("tools")
        for tool in tools if isinstance(tools, list) else []:
            if (isinstance(tool, dict)
                    and isinstance(tool.get("id"), str)
                    and tool.get("mode") == "blocking"):
                blocking.add((stack["id"], tool["id"]))
    return blocking


def _as_str(val):
    """Return stripped string when ``val`` is a ``str``, else empty string."""
    return val.strip() if isinstance(val, str) else ""


def load_verified_diff_sha(root, change, evidence_doc, errors):
    """Return verified diff_sha256 when implementation-diff.json matches verified_diff_sha256."""
    claimed = _as_str(evidence_doc.get("verified_diff_sha256"))
    if not claimed:
        return None
    diff_path = root / "openspec" / "changes" / str(change) / "design" / "evidence" / "implementation-diff.json"
    if not diff_path.is_file():
        errors.append("verified_diff_sha256 requires design/evidence/implementation-diff.json")
        return None
    try:
        diff_doc = json.loads(diff_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        errors.append(f"cannot read implementation-diff.json: {exc}")
        return None
    stored = _as_str(diff_doc.get("diff_sha256")) if isinstance(diff_doc, dict) else ""
    if not stored or claimed != stored:
        errors.append(
            f"verified_diff_sha256 ({claimed!r}) does not match implementation-diff.json diff_sha256 ({stored!r})"
        )
        return None
    return stored


def validate_fingerprint_reused_evidence(block, label, expected_change, verified_diff_sha, errors):
    """Validate deterministic Stage 08 evidence reused in lite mode via diff_sha256 fingerprint."""
    if not isinstance(block, dict):
        errors.append(f"{label} must be an object")
        return None
    if block.get("result") != "PASS":
        errors.append(f"{label}: result must be PASS, found {block.get('result')!r}")
    if not verified_diff_sha or _as_str(block.get("diff_sha256")) != verified_diff_sha:
        errors.append(
            f"{label}: fingerprint_verified reuse requires matching diff_sha256 and verified_diff_sha256"
        )
        return None
    raw_evidence = block.get("evidence")
    if not isinstance(raw_evidence, str) or not raw_evidence.strip():
        errors.append(f"{label}: evidence must be a non-empty path")
        return None
    try:
        nested_path = resolve(raw_evidence)
    except ValueError:
        errors.append(f"{label}: evidence escapes the project root: {raw_evidence}")
        return None
    if not nested_path.is_file():
        errors.append(f"{label}: evidence file does not exist: {raw_evidence}")
        return None
    try:
        nested = json.loads(nested_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        errors.append(f"{label}: evidence is not readable JSON: {exc}")
        return None
    if not isinstance(nested, dict):
        errors.append(f"{label}: evidence JSON must be an object")
        return None
    if nested.get("verdict") != "PASS":
        errors.append(f"{label}: evidence verdict must be PASS, found {nested.get('verdict')!r}")
    if _as_str(nested.get("change_id")) != _as_str(expected_change):
        errors.append(
            f"{label}: evidence change_id must match {expected_change!r}, found {nested.get('change_id')!r}"
        )
    return nested


def validate_independent_evidence(block, label, expected_change, errors):
    """Validate an independent sub-gate block (ui_wiring_check / test_execution_check).

    Returns the parsed nested evidence dict when valid/readable, or None.
    """
    if not isinstance(block, dict):
        errors.append(f"{label} must be an object")
        return None
    if block.get("result") != "PASS":
        errors.append(f"{label}: result must be PASS, found {block.get('result')!r}")
    raw_evidence = block.get("evidence")
    if not isinstance(raw_evidence, str) or not raw_evidence.strip():
        errors.append(f"{label}: evidence must be a non-empty path")
        return None
    try:
        nested_path = resolve(raw_evidence)
    except ValueError:
        errors.append(f"{label}: evidence escapes the project root: {raw_evidence}")
        return None
    if not nested_path.is_file():
        errors.append(f"{label}: evidence file does not exist: {raw_evidence}")
        return None
    try:
        nested = json.loads(nested_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        errors.append(f"{label}: evidence is not readable JSON: {exc}")
        return None
    if not isinstance(nested, dict):
        errors.append(f"{label}: evidence JSON must be an object")
        return None
    if nested.get("independent") is not True:
        errors.append(f"{label}: evidence must have independent: true")
    if nested.get("verdict") != "PASS":
        errors.append(
            f"{label}: evidence verdict must be PASS, found {nested.get('verdict')!r}"
        )
    if _as_str(nested.get("change_id")) != _as_str(expected_change):
        errors.append(
            f"{label}: evidence change_id must match {expected_change!r}, "
            f"found {nested.get('change_id')!r}"
        )
    verifier = nested.get("verifier_identity")
    builder = nested.get("builder_identity")
    if not (isinstance(verifier, str) and verifier.strip()):
        errors.append(f"{label}: evidence verifier_identity must be non-empty")
    if not (isinstance(builder, str) and builder.strip()):
        errors.append(f"{label}: evidence builder_identity must be non-empty")
    if (isinstance(verifier, str) and verifier.strip()
            and isinstance(builder, str) and builder.strip()
            and verifier.strip().casefold() == builder.strip().casefold()):
        errors.append(
            f"{label}: evidence verifier_identity and builder_identity must be distinct"
        )
    return nested


def load_test_cases_csv(csv_path, errors):
    """Parse design/test-cases.csv into (manual_acs, csv_ac_to_tests)."""
    manual_acs = set()
    csv_ac_to_tests = {}
    try:
        with csv_path.open(newline="", encoding="utf-8-sig") as handle:
            rows = list(csv.DictReader(handle))
    except OSError as exc:
        errors.append(f"cannot read test-cases.csv: {exc}")
        return manual_acs, csv_ac_to_tests

    for row in rows:
        status = (row.get("status") or "").strip().lower()
        if status == "n/a":
            continue
        ac_ids = re.findall(r"\bAC-\d+\b", row.get("ac_ids") or "")
        level = (row.get("level") or "").strip().lower()
        automation = (row.get("automation") or "").strip()
        manual_reason = (row.get("manual_reason") or "").strip()
        if level == "manual" or automation.lower().startswith("manual"):
            if manual_reason and manual_reason.upper() != "N/A":
                for ac_id in ac_ids:
                    manual_acs.add(ac_id)
            continue
        raw_tid = (row.get("test_id") or "").strip()
        m = re.fullmatch(r"TEST[-_](\d{3,})", raw_tid, re.IGNORECASE)
        if m:
            tid = f"TEST-{m.group(1)}"
            for ac_id in ac_ids:
                csv_ac_to_tests.setdefault(ac_id, set()).add(tid)
    return manual_acs, csv_ac_to_tests


try:
    report = resolve(a.report)
    evidence = resolve(a.evidence)
    if not report.is_file() or not evidence.is_file():
        raise ValueError("Report and evidence JSON must both exist")
    md = report.read_text(encoding="utf-8")
    d = json.loads(evidence.read_text(encoding="utf-8"))
    required = [
        "change_id", "verdict", "source_revision", "revision_stable", "read_only",
        "verifier_identity", "builder_identity", "acceptance_checks", "test_runs", "findings",
    ]
    missing = [k for k in required if k not in d]
    if missing:
        raise ValueError("Missing evidence fields: " + ", ".join(missing))
    errors = []
    if d["verdict"] != "PASS":
        errors.append("verdict is not PASS")
    if not d["source_revision"]:
        errors.append("source_revision is empty")
    if d["revision_stable"] is not True:
        errors.append("revision_stable must be true")
    if d["read_only"] is not True:
        errors.append("read_only must be true")
    if (not str(d["verifier_identity"] or "").strip()
            or not str(d["builder_identity"] or "").strip()
            or str(d["verifier_identity"]).strip().casefold() == str(d["builder_identity"]).strip().casefold()):
        errors.append("verifier_identity and builder_identity must be present and distinct")
    if not d["acceptance_checks"]:
        errors.append("acceptance_checks is empty")
    for ac in d["acceptance_checks"]:
        if not ac.get("id") or ac.get("result") != "PASS" or not ac.get("evidence"):
            errors.append(f"AC not independently passed: {ac.get('id', '<missing>')}")
    change = d["change_id"]
    verified_diff_sha = load_verified_diff_sha(root, change, d, errors)
    stories = root / "openspec" / "changes" / str(change) / "design" / "user-stories.md"
    if stories.is_file():
        expected_acs = set(re.findall(r"AC-\d{3}", stories.read_text(encoding="utf-8")))
        reported_acs = {str(ac.get("id", "")).strip() for ac in d["acceptance_checks"]}
        missing_acs = sorted(expected_acs - reported_acs)
        extra_acs = sorted(reported_acs - expected_acs)
        if missing_acs:
            errors.append("independent acceptance_checks missing AC(s): " + ", ".join(missing_acs))
        if extra_acs:
            errors.append("independent acceptance_checks reference unknown AC(s): " + ", ".join(extra_acs))
    if not d["test_runs"]:
        errors.append("test_runs is empty")
    for t in d["test_runs"]:
        if not t.get("command") or t.get("exit_code") != 0:
            errors.append(f"Test command failed or missing exit code: {t.get('command', '<missing>')}")
        if not t.get("log"):
            errors.append(f"Test run log is missing: {t.get('command', '<missing>')}")
        else:
            lp = Path(t["log"])
            lp = (root / lp).resolve() if not lp.is_absolute() else lp.resolve()
            try:
                lp.relative_to(root.resolve())
            except ValueError:
                errors.append("Test log path escapes project root")
            else:
                if not lp.is_file():
                    errors.append(f"Test log file does not exist: {t['log']}")
    blockers = [f for f in d["findings"] if f.get("severity") in ("BLOCKER", "CRITICAL")]
    if blockers:
        errors.append(f"{len(blockers)} blocker/critical finding(s) remain")
    if not any(x in md for x in ("判定：PASS", "Verdict: PASS", "Verdict：PASS")):
        errors.append("Markdown report does not state PASS")
    for zh, en in (
        ("## 1. 验证范围", "## 1. Verification Scope"),
        ("## 2. 验收标准", "## 2. Acceptance Criteria"),
        ("## 3. 测试与检查", "## 3. Test and Check"),
        ("## 7. 最终判定", "## 7. Final Verdict"),
    ):
        if zh not in md and en not in md:
            errors.append(f"Markdown report missing section: {zh} / {en}")

    # Static-analysis integration: once the project adopts quality gates, the
    # independent verification must cover every blocking stack/tool with its
    # own independent evidence file.
    gates_path = root / GATES_REL
    gates_doc = None
    gates_sha = ""
    if gates_path.is_file():
        try:
            gates_raw = gates_path.read_text(encoding="utf-8")
            gates_sha = hashlib.sha256(gates_raw.encode("utf-8")).hexdigest()
            gates_doc = json.loads(gates_raw)
        except (OSError, ValueError) as exc:
            errors.append(f"cannot read {GATES_REL}: {exc}")
            gates_doc = None
        blocking = blocking_gate_pairs(gates_doc) if gates_doc is not None else None
        if gates_doc is not None and blocking is None:
            errors.append(f"{GATES_REL} does not define a valid blocking stack/tool set")
        if blocking is not None:
            checks = d.get("static_checks")
            if not isinstance(checks, list) or not checks:
                errors.append(
                    "quality-gates.json exists but evidence lacks a non-empty "
                    "static_checks block"
                )
                checks = []
            reported = set()
            for index, check in enumerate(checks):
                label = f"static_checks[{index}]"
                if not isinstance(check, dict):
                    errors.append(f"{label} must be an object")
                    continue
                stack_id = check.get("stack_id")
                tool_id = check.get("tool")
                if (isinstance(stack_id, str) and stack_id.strip()
                        and isinstance(tool_id, str) and tool_id.strip()):
                    reported.add((stack_id, tool_id))
                else:
                    errors.append(f"{label}: stack_id and tool must be non-empty strings")
                if check.get("result") != "PASS":
                    errors.append(
                        f"{label}: result must be PASS, found {check.get('result')!r}"
                    )
                if check.get("exit_code") != 0:
                    errors.append(
                        f"{label}: exit_code must be 0, found {check.get('exit_code')!r}"
                    )
                command = check.get("command")
                if not isinstance(command, str) or not command.strip():
                    errors.append(f"{label}: command must be a non-empty string")
                raw_evidence = check.get("evidence")
                if not isinstance(raw_evidence, str) or not raw_evidence.strip():
                    errors.append(f"{label}: evidence must be a non-empty path")
                    continue
                try:
                    nested_path = resolve(raw_evidence)
                except ValueError:
                    errors.append(
                        f"{label}: evidence escapes the project root: {raw_evidence}"
                    )
                    continue
                if not nested_path.is_file():
                    errors.append(f"{label}: evidence file does not exist: {raw_evidence}")
                    continue
                try:
                    nested = json.loads(nested_path.read_text(encoding="utf-8"))
                except (OSError, ValueError) as exc:
                    errors.append(f"{label}: evidence is not readable JSON: {exc}")
                    continue
                if profile == "lite" and check.get("fingerprint_verified") is True:
                    if not verified_diff_sha or _as_str(check.get("diff_sha256")) != verified_diff_sha:
                        errors.append(
                            f"{label}: fingerprint_verified reuse requires matching diff_sha256 and verified_diff_sha256"
                        )
                    if nested.get("verdict") != "PASS":
                        errors.append(
                            f"{label}: evidence verdict must be PASS, found {nested.get('verdict')!r}"
                        )
                    nested_rev = _as_str(nested.get("source_revision"))
                    if nested_rev and nested_rev != _as_str(d.get("source_revision")):
                        errors.append(
                            f"{label}: fingerprint_verified evidence source_revision {nested_rev!r} does not match {d.get('source_revision')!r}"
                        )
                    nested_gates_sha = _as_str(nested.get("gates_sha256"))
                    if nested_gates_sha and gates_sha and nested_gates_sha != gates_sha:
                        errors.append(
                            f"{label}: fingerprint_verified evidence gates_sha256 drifted from current {GATES_REL}"
                        )
                else:
                    if nested.get("independent") is not True:
                        errors.append(f"{label}: evidence must have independent: true")
                    if nested.get("verdict") != "PASS":
                        errors.append(
                            f"{label}: evidence verdict must be PASS, found "
                            f"{nested.get('verdict')!r}"
                        )
                    verifier = nested.get("verifier_identity")
                    builder = nested.get("builder_identity")
                    if not (isinstance(verifier, str) and verifier.strip()):
                        errors.append(f"{label}: evidence verifier_identity must be non-empty")
                    if not (isinstance(builder, str) and builder.strip()):
                        errors.append(f"{label}: evidence builder_identity must be non-empty")
                    if (isinstance(verifier, str) and verifier.strip()
                            and isinstance(builder, str) and builder.strip()
                            and verifier.strip().casefold() == builder.strip().casefold()):
                        errors.append(
                            f"{label}: evidence verifier_identity and builder_identity "
                            "must be distinct"
                        )
            missing = sorted(blocking - reported)
            extra = sorted(reported - blocking)
            if missing:
                errors.append(
                    "static_checks missing blocking gate(s): "
                    + ", ".join(f"{stack}/{tool}" for stack, tool in missing)
                )
            if extra:
                errors.append(
                    "static_checks reference non-blocking gate(s): "
                    + ", ".join(f"{stack}/{tool}" for stack, tool in extra)
                )

    # UI-bearing Changes require per-PAGE independent runtime geometry evidence.
    base = root / "openspec" / "changes" / str(change) / "design"
    audit = base / "figma-audit.md"
    ui_change = False
    expected_pages = []
    if audit.is_file():
        audit_text = audit.read_text(encoding="utf-8")
        ui_change = not re.search(r"^- (?:设计来源状态|Design source status)[:：]\s*N/A\s*$", audit_text, re.M)
        start = audit_text.find("## PAGE 与节点")
        if start < 0:
            start = audit_text.find("## PAGEs and Nodes")
        if start < 0:
            start = audit_text.find("## 页面覆盖")
        if start >= 0:
            endsec = audit_text.find("\n## ", start + 1)
            expected_pages = sorted(set(re.findall(
                r"PAGE-\d{3}", audit_text[start:endsec if endsec >= 0 else len(audit_text)])))

    def resolve_artifact(raw):
        value = str(raw).strip().strip("`").strip().split("#", 1)[0]
        candidates = [base / value, root / value]
        if value.startswith("design/"):
            candidates.append(base / value[len("design/"):])
        return next((x for x in candidates if x.is_file()), None)

    if ui_change:
        checks = d.get("layout_checks") or []
        if "## UI 一致性验证" not in md and "## UI Consistency Verification" not in md:
            errors.append("UI Change report missing section: ## UI Consistency Verification (UI 一致性验证)")
        if not checks:
            errors.append("UI Change requires layout_checks with per-PAGE runtime geometry evidence (mandatory in both lite and standard)")
        covered = set()
        for ui in checks:
            pid = ui.get("page_id")
            covered.add(pid)
            if not re.fullmatch(r"PAGE-\d{3}", str(pid or "")):
                errors.append(f"layout_check has invalid page_id: {pid!r}")
                continue
            if not re.search(r"\d+\s*:\s*\d+|[A-Za-z_][A-Za-z0-9_.:-]+", str(ui.get("figma_node", ""))):
                errors.append(f"{pid}: layout_check missing design source reference (HTML data-node-id or Figma node)")
            if not isinstance(ui.get("asserted_elements"), int) or ui["asserted_elements"] <= 0:
                errors.append(f"{pid}: asserted_elements must be a positive integer")
            if not isinstance(ui.get("max_delta_px"), (int, float)):
                errors.append(f"{pid}: max_delta_px must be numeric")
            if not isinstance(ui.get("tolerance_px"), (int, float)) or ui["tolerance_px"] <= 0:
                errors.append(f"{pid}: tolerance_px must be a positive number")
            if ui.get("max_delta_px", 0) > ui.get("tolerance_px", 0):
                errors.append(f"{pid}: max_delta_px exceeds tolerance_px")
            if ui.get("missing_elements"):
                errors.append(f"{pid}: missing asserted elements: {ui['missing_elements']}")
            if ui.get("result") != "PASS":
                errors.append(f"UI check not PASS: {pid}")
            if not str(ui.get("evidence", "")).strip():
                errors.append(f"UI check missing evidence: {pid}")
            elif not resolve_artifact(ui.get("evidence", "")):
                errors.append(f"{pid}: layout evidence file not found: {ui.get('evidence')}")
            elif "figma-layout-check" not in str(ui.get("evidence", "")):
                errors.append(f"{pid}: layout evidence must reference a figma-layout-check JSON file (08 or independent)")
            differences = str(ui.get("differences", "")).strip()
            if differences and differences.lower() not in {"-", "—", "无", "n/a", "none"}:
                if not ui.get("deviation_approved"):
                    errors.append(f"{pid}: recorded differences require deviation_approved=true")
                if not str(ui.get("approved_by", "")).strip():
                    errors.append(f"{pid}: approved deviation requires approved_by")
        for pid in expected_pages:
            if pid not in covered:
                errors.append(f"UI check missing PAGE: {pid}")
        extra_pages = sorted(covered - set(expected_pages)) if expected_pages else []
        if extra_pages:
            errors.append("layout_checks reference PAGE(s) outside the frozen figma-audit PAGE list: " + ", ".join(extra_pages))
        if not any("check-figma-layout.py" in str(t.get("command", "")) for t in d["test_runs"]):
            errors.append("UI Change requires an independent check-figma-layout.py test run")
        if not any("check-design-tokens.py" in str(t.get("command", "")) for t in d["test_runs"]):
            errors.append("UI Change requires an independent check-design-tokens.py test run")

    passing_runs = [
        t for t in d["test_runs"]
        if isinstance(t, dict) and t.get("exit_code") == 0
    ]

    # 1. Independent UI Wiring Check (in lite mode, allows diff_sha256 fingerprint reuse of Stage 08 PASS)
    if ui_change:
        if not (base / "ui-actions.csv").is_file():
            errors.append(
                f"UI Change requires design/ui-actions.csv: openspec/changes/{change}/design/ui-actions.csv"
            )
        wiring_block = d.get("ui_wiring_check")
        if profile == "lite" and isinstance(wiring_block, dict) and wiring_block.get("fingerprint_verified") is True:
            validate_fingerprint_reused_evidence(
                wiring_block, "ui_wiring_check", change, verified_diff_sha, errors
            )
        else:
            validate_independent_evidence(
                wiring_block, "ui_wiring_check", change, errors
            )
            if not any("check-ui-wiring.py" in _as_str(t.get("command")) for t in passing_runs):
                errors.append(
                    "UI Change requires a passing check-ui-wiring.py test run"
                )

    # 1b. Cross-layer Field Consistency Check (DB <-> Backend <-> OpenAPI <-> Frontend)
    fc_block = d.get("field_consistency_check")
    if fc_block is not None:
        if profile == "lite" and isinstance(fc_block, dict) and fc_block.get("fingerprint_verified") is True:
            validate_fingerprint_reused_evidence(
                fc_block, "field_consistency_check", change, verified_diff_sha, errors
            )
        else:
            validate_independent_evidence(
                fc_block, "field_consistency_check", change, errors
            )
            if not any("check-field-consistency.py" in _as_str(t.get("command")) for t in passing_runs):
                errors.append(
                    "field_consistency_check requires a passing check-field-consistency.py test run"
                )
    else:
        for fc_name in ("independent-field-consistency-check.json", "field-consistency-check.json"):
            fc_file = base / "evidence" / fc_name
            if fc_file.is_file():
                try:
                    fc_doc = json.loads(fc_file.read_text(encoding="utf-8"))
                except (OSError, ValueError) as exc:
                    errors.append(f"{fc_name} is invalid JSON: {exc}")
                else:
                    if fc_doc.get("verdict") not in {"PASS", "N/A"}:
                        errors.append(
                            f"{fc_name} verdict is {fc_doc.get('verdict')!r} (must be PASS/N/A)"
                        )
                break

    # 2. Independent Test Execution Check & Affected-Stack Test Coverage
    affected_stacks = []
    if gates_path.is_file() and gates_doc is not None:
        affected_stacks, _, _ = gate_common.resolve_affected_stacks(
            root, str(change), gates_doc
        )

    for stack in affected_stacks:
        test_cfg = stack.get("test")
        if not isinstance(test_cfg, dict):
            continue
        stack_cmd = _as_str(test_cfg.get("command"))
        if not stack_cmd:
            continue
        stack_id = _as_str(stack.get("id"))
        matched = any(
            (stack_id and _as_str(t.get("stack_id")) == stack_id)
            or (stack_cmd in _as_str(t.get("command")))
            for t in passing_runs
        )
        if not matched:
            errors.append(
                f"affected stack {stack_id!r} requires a passing test_run matching "
                f"stack_id={stack_id!r} or command containing {stack_cmd!r}"
            )

    test_cases_csv = base / "test-cases.csv"
    any_stack_has_report_format = any(
        isinstance(stack.get("test"), dict)
        and bool(_as_str(stack["test"].get("report_format")))
        for stack in affected_stacks
    )
    need_test_exec_check = test_cases_csv.is_file() and (
        d.get("test_execution_check") is not None or any_stack_has_report_format
    )
    exec_doc = None
    if need_test_exec_check:
        exec_doc = validate_independent_evidence(
            d.get("test_execution_check"), "test_execution_check", change, errors
        )
        if not any("check-test-execution.py" in _as_str(t.get("command")) for t in passing_runs):
            errors.append(
                "test_execution_check requires a passing check-test-execution.py test run"
            )

    # 3. AC -> Real TEST-xxx Binding
    if exec_doc is not None and test_cases_csv.is_file():
        raw_ac_to_passed = exec_doc.get("ac_to_passed_tests")
        ac_to_passed = (
            {
                _as_str(k): {_as_str(tid) for tid in v if isinstance(tid, str)}
                for k, v in raw_ac_to_passed.items()
                if isinstance(k, str) and isinstance(v, list)
            }
            if isinstance(raw_ac_to_passed, dict)
            else {}
        )
        raw_passed = exec_doc.get("passed_test_ids")
        passed_set = (
            {_as_str(tid) for tid in raw_passed if isinstance(tid, str)}
            if isinstance(raw_passed, list)
            else set()
        )
        manual_acs, csv_ac_to_tests = load_test_cases_csv(test_cases_csv, errors)
        for ac in d["acceptance_checks"]:
            if not isinstance(ac, dict):
                continue
            ac_id = _as_str(ac.get("id"))
            raw_mode = ac.get("verification_mode")
            if raw_mode is None:
                mode = "automated"
            elif isinstance(raw_mode, str):
                mode = raw_mode.strip().lower()
            else:
                mode = repr(raw_mode)
            if mode == "manual":
                if ac_id not in manual_acs:
                    errors.append(
                        f"AC {ac_id}: verification_mode=manual requires a manual row with "
                        "valid manual_reason in design/test-cases.csv"
                    )
                if not _as_str(ac.get("evidence")):
                    errors.append(f"AC {ac_id}: manual AC requires non-empty evidence")
            elif mode == "automated":
                test_ids = ac.get("test_ids")
                if not isinstance(test_ids, list) or not test_ids:
                    errors.append(
                        f"AC {ac_id}: automated AC requires non-empty test_ids bound to passed TEST-xxx"
                    )
                    continue
                for raw_tid in test_ids:
                    tid = str(raw_tid).strip()
                    if not re.fullmatch(r"TEST-\d{3,}", tid):
                        errors.append(f"AC {ac_id}: invalid test_id {raw_tid!r}")
                        continue
                    if tid not in passed_set:
                        errors.append(f"AC {ac_id}: test_id {tid} is not in passed_test_ids")
                        continue
                    allowed_for_ac = ac_to_passed.get(ac_id, set()) | csv_ac_to_tests.get(ac_id, set())
                    if tid not in allowed_for_ac:
                        errors.append(
                            f"AC {ac_id}: test_id {tid} is not mapped to {ac_id} in "
                            "ac_to_passed_tests or design/test-cases.csv"
                        )
            else:
                errors.append(
                    f"AC {ac_id}: invalid verification_mode {mode!r} (expected 'automated' or 'manual')"
                )

    if errors:
        print("INDEPENDENT_VERIFICATION_FAILED")
        for e in errors:
            print(" - " + e)
        sys.exit(3)
    print(f"INDEPENDENT_VERIFICATION_PASS change_id={d['change_id']} "
          f"AC={len(d['acceptance_checks'])} tests={len(d['test_runs'])}")
except Exception as e:
    print(f"ERROR: {e}", file=sys.stderr)
    sys.exit(2)
