"""Built-in declarative gates registered into the in-process GateRegistry."""
from __future__ import annotations

import json
import re
from pathlib import Path

from digoo.analyzers.footprint import check_change_footprint, check_slice_overlap, compute_diff_snapshot
from digoo.analyzers.openapi import find_openapi_file, validate_openapi_contract
from digoo.analyzers.wiring import BackendWiringAnalyzer, FieldConsistencyAnalyzer, UIWiringAnalyzer
from digoo.domain import Diagnostic, RunContext, Severity
from digoo.gates.registry import register_gate
from digoo.gates.verify import run_quality_gates_config, validate_quality_gates_file
from digoo.spec import load_workflow_spec
from digoo.storage import ir_store, state_store

PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|PENDING|REPLACE_WITH_[A-Z0-9_]+)\b")


def _check_no_placeholders(path: Path, rel: str) -> list[Diagnostic]:
    if not path.is_file():
        return [Diagnostic("FILE_MISSING", Severity.ERROR, f"Missing required file: {rel}", path=rel)]
    text = path.read_text(encoding="utf-8", errors="replace")
    m = PLACEHOLDER_RE.search(text)
    if m:
        ln = text.count("\n", 0, m.start()) + 1
        return [
            Diagnostic(
                "PLACEHOLDER_REMAINING",
                Severity.ERROR,
                f"Unresolved placeholder {m.group(0)!r} in {rel}",
                path=rel,
                line=ln,
                fix_hint="Replace placeholder with real verified content or N/A + reason.",
            )
        ]
    return []


@register_gate("project-layout", description="Verify clean v4 split-state project layout")
def gate_project_layout(ctx: RunContext) -> list[Diagnostic]:
    diags: list[Diagnostic] = []
    if not state_store.has_state(ctx.root):
        diags.append(
            Diagnostic(
                "LAYOUT_NO_STATE",
                Severity.ERROR,
                "Missing .digoo/state/project.json (run `digoo init`).",
                path=".digoo/state/project.json",
            )
        )
    if not (ctx.root / "AGENTS.md").is_file():
        diags.append(Diagnostic("LAYOUT_NO_AGENTS", Severity.ERROR, "Missing project-owned AGENTS.md", path="AGENTS.md"))
    if (ctx.root / "workflow-state.json").is_file():
        diags.append(
            Diagnostic(
                "LAYOUT_LEGACY_STATE",
                Severity.ERROR,
                "Legacy v2/v3 workflow-state.json found alongside v4 split-state.",
                path="workflow-state.json",
            )
        )
    return diags


@register_gate("toolchain", description="Verify docs/project/toolchain-report.md has real versions")
def gate_toolchain(ctx: RunContext) -> list[Diagnostic]:
    return _check_no_placeholders(ctx.root / "docs/project/toolchain-report.md", "docs/project/toolchain-report.md")


@register_gate("ir-domain", description="Validate Canonical Domain IR (.digoo/ir/domain.json)")
def gate_ir_domain(ctx: RunContext) -> list[Diagnostic]:
    return ir_store.validate_domain_ir(ctx.root)


@register_gate("architecture-baseline", description="Verify architecture docs and baseline-manifest.json")
def gate_architecture_baseline(ctx: RunContext) -> list[Diagnostic]:
    diags = _check_no_placeholders(ctx.root / "docs/architecture/architecture.md", "docs/architecture/architecture.md")
    mpath = ctx.root / "docs/architecture/baseline-manifest.json"
    if not mpath.is_file():
        diags.append(
            Diagnostic(
                "BASELINE_MANIFEST_MISSING",
                Severity.ERROR,
                "Missing docs/architecture/baseline-manifest.json",
                path="docs/architecture/baseline-manifest.json",
            )
        )
        return diags
    diags.extend(_check_no_placeholders(mpath, "docs/architecture/baseline-manifest.json"))
    try:
        mdoc = json.loads(mpath.read_text(encoding="utf-8"))
    except Exception as exc:
        diags.append(Diagnostic("BASELINE_MANIFEST_PARSE", Severity.ERROR, str(exc)))
        return diags
    if not isinstance(mdoc, dict):
        diags.append(
            Diagnostic(
                "BASELINE_MANIFEST_FORMAT",
                Severity.ERROR,
                "baseline-manifest.json must be a JSON object.",
                path="docs/architecture/baseline-manifest.json",
            )
        )
    return diags


@register_gate("quality-gates-config", description="Validate docs/architecture/quality-gates.json")
def gate_quality_gates_config(ctx: RunContext) -> list[Diagnostic]:
    return validate_quality_gates_file(ctx.root)


@register_gate("ir-governance", description="Validate unified Governance IR (.digoo/ir/governance.json)")
def gate_ir_governance(ctx: RunContext) -> list[Diagnostic]:
    return ir_store.validate_governance_ir(ctx.root)


@register_gate("ir-roadmap", description="Validate acyclic Change Roadmap IR (.digoo/ir/roadmap.json)")
def gate_ir_roadmap(ctx: RunContext) -> list[Diagnostic]:
    return ir_store.validate_roadmap_ir(ctx.root)


@register_gate("change-requirements", description="Validate Change IR requirements & baseline impact (Stage 05)")
def gate_change_requirements(ctx: RunContext) -> list[Diagnostic]:
    assert ctx.change_id
    spec = load_workflow_spec()
    budget = spec.track(ctx.track).ac_budget
    diags = ir_store.validate_change_ir(ctx.root, ctx.change_id, phase="requirements", ac_budget=budget)
    diags.extend(
        _check_no_placeholders(
            ctx.root / "changes" / ctx.change_id / "proposal.md",
            f"changes/{ctx.change_id}/proposal.md",
        )
    )
    return diags


@register_gate("ui-design-audit", description="Verify Stage 06 single-file UI consistency audit")
def gate_ui_design_audit(ctx: RunContext) -> list[Diagnostic]:
    assert ctx.change_id
    rel = f"changes/{ctx.change_id}/design/ui-audit.md"
    path = ctx.root / rel
    diags = _check_no_placeholders(path, rel)
    if diags:
        return diags
    text = path.read_text(encoding="utf-8", errors="replace")
    if not re.search(r"\bPAGE-\d{3}\b", text):
        diags.append(Diagnostic("UI_AUDIT_NO_PAGE", Severity.ERROR, "ui-audit.md must index at least one PAGE-00N", path=rel))
    if not re.search(r"Requirements-UI Consistency|需求-UI\s*一致性", text, re.I):
        diags.append(
            Diagnostic(
                "UI_AUDIT_NO_CONSISTENCY",
                Severity.ERROR,
                "ui-audit.md must include Requirements-UI Consistency Check section",
                path=rel,
            )
        )
    has_ui = (
        ctx.has_frontend_ui
        if ctx.has_frontend_ui is not None
        else ir_store.change_has_frontend_ui(ctx.root, ctx.change_id)
    )
    diags.extend(
        ir_store.validate_change_design_source(
            ctx.root,
            ctx.change_id,
            required=has_ui,
        )
    )
    return diags


@register_gate("change-contract", description="Validate Stage 07 Change IR contract, slice, and test coverage")
def gate_change_contract(ctx: RunContext) -> list[Diagnostic]:
    assert ctx.change_id
    spec = load_workflow_spec()
    budget = spec.track(ctx.track).ac_budget
    has_ui = (
        ctx.has_frontend_ui
        if ctx.has_frontend_ui is not None
        else ir_store.change_has_frontend_ui(ctx.root, ctx.change_id)
    )
    diags = ir_store.validate_change_ir(
        ctx.root,
        ctx.change_id,
        phase="design",
        ac_budget=budget,
        has_frontend_ui=has_ui,
        check_ui=False,
    )
    diags.extend(
        _check_no_placeholders(
            ctx.root / "changes" / ctx.change_id / "design.md",
            f"changes/{ctx.change_id}/design.md",
        )
    )
    return diags


@register_gate("openapi-schema", description="Enforce field-level OpenAPI 2xx response schemas")
def gate_openapi_schema(ctx: RunContext) -> list[Diagnostic]:
    assert ctx.change_id
    oa = find_openapi_file(ctx.root, ctx.change_id)
    if oa is None:
        if ir_store.change_has_api(ctx.root, ctx.change_id):
            return [
                Diagnostic(
                    "OPENAPI_MISSING",
                    Severity.ERROR,
                    f"has_api=true requires changes/{ctx.change_id}/api/openapi.json (or .yaml/.yml).",
                    path=f"changes/{ctx.change_id}/api/openapi.json",
                )
            ]
        return []
    diags, _ = validate_openapi_contract(oa)
    return diags


@register_gate("ui-actions", description="Verify UI actions cover every page + mandatory lifecycle init + refs")
def gate_ui_actions(ctx: RunContext) -> list[Diagnostic]:
    assert ctx.change_id
    return ir_store.validate_ui_actions(ctx.root, ctx.change_id)


@register_gate("field-consistency-design", description="Verify OpenAPI fields are mapped in Stage 07 IR")
def gate_field_consistency_design(ctx: RunContext) -> list[Diagnostic]:
    return FieldConsistencyAnalyzer(mode="design").analyze(ctx)


@register_gate("field-consistency-code", description="Verify DB <-> Backend DTO <-> OpenAPI field parity")
def gate_field_consistency_code(ctx: RunContext) -> list[Diagnostic]:
    return FieldConsistencyAnalyzer(mode="code").analyze(ctx)


@register_gate("ui-wiring", description="Detect empty handlers, fake toasts, and dropped form fields")
def gate_ui_wiring(ctx: RunContext) -> list[Diagnostic]:
    return UIWiringAnalyzer().analyze(ctx)


@register_gate("backend-wiring", description="Detect hardcoded response literals, untyped Maps, and raw DB entities")
def gate_backend_wiring(ctx: RunContext) -> list[Diagnostic]:
    return BackendWiringAnalyzer().analyze(ctx)


@register_gate("change-footprint", description="Enforce git diff within declared Implementation Slice")
def gate_change_footprint(ctx: RunContext) -> list[Diagnostic]:
    assert ctx.change_id
    return check_change_footprint(
        ctx.root,
        ctx.change_id,
        changed_files=ctx.options.get("changed_files"),
        base_ref=ctx.options.get("base_ref"),
        require_delta_approval=(ctx.stage_id == "09-independent-verify"),
    )


@register_gate("slice-overlap", description="Detect cross-Change Implementation Slice overlaps")
def gate_slice_overlap(ctx: RunContext) -> list[Diagnostic]:
    return check_slice_overlap(ctx.root, focus_change_id=ctx.change_id)


@register_gate("quality-tests", parallel_safe=False, description="Run native project stack tests/typecheck/lint")
def gate_quality_tests(ctx: RunContext) -> list[Diagnostic]:
    if ctx.options.get("skip_tests"):
        return [
            Diagnostic(
                "QUALITY_TESTS_SKIPPED",
                Severity.WARN,
                "Quality tests skipped via --skip-tests (check-only mode; never accepted as PASS).",
            )
        ]
    return run_quality_gates_config(ctx.root)


def _has_smoke_cmd(root: Path) -> bool:
    qg = root / "docs" / "architecture" / "quality-gates.json"
    if not qg.is_file():
        return False
    try:
        doc = json.loads(qg.read_text(encoding="utf-8"))
        return any(str(s.get("smoke_cmd") or "").strip() for s in (doc.get("stacks") or []) if isinstance(s, dict))
    except Exception:
        return False


@register_gate("builder-verification", description="Validate Stage 08 builder evidence snapshot & diff_sha256")
def gate_builder_verification(ctx: RunContext) -> list[Diagnostic]:
    assert ctx.change_id
    rel = f"changes/{ctx.change_id}/evidence/builder-verification.json"
    path = ctx.root / rel
    if not path.is_file():
        return [Diagnostic("BV_JSON_MISSING", Severity.ERROR, f"Missing {rel}", path=rel)]
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        return [Diagnostic("BV_JSON_PARSE", Severity.ERROR, str(exc), path=rel)]
    diags: list[Diagnostic] = []
    if str(doc.get("verdict") or "").upper() != "PASS":
        diags.append(
            Diagnostic("BV_VERDICT_NOT_PASS", Severity.ERROR, f"builder-verification verdict is {doc.get('verdict')!r}, expected PASS", path=rel)
        )
    if not str(doc.get("builder_identity") or "").strip():
        diags.append(Diagnostic("BV_NO_BUILDER", Severity.ERROR, "builder-verification.json must record builder_identity", path=rel))
    live = compute_diff_snapshot(
        ctx.root,
        changed_files=ctx.options.get("changed_files"),
        base_ref=ctx.options.get("base_ref"),
        change_id=ctx.change_id,
    )
    bv_hash = str(doc.get("diff_sha256") or "").strip()
    if live["changed_files"] and not bv_hash:
        diags.append(
            Diagnostic(
                "BV_DIFF_HASH_MISSING",
                Severity.ERROR,
                "builder-verification.json must record diff_sha256 when code files have changed.",
                path=rel,
                fix_hint=f"Run `digoo workflow diff-snapshot --change-id {ctx.change_id}` and record its diff_sha256.",
            )
        )
    elif bv_hash and live["changed_files"] and bv_hash != live["diff_sha256"]:
        diags.append(
            Diagnostic(
                "BV_DIFF_HASH_DRIFT",
                Severity.ERROR,
                f"Working tree diff_sha256 ({live['diff_sha256'][:12]}) does not match builder-verification.json ({bv_hash[:12]}).",
                path=rel,
                fix_hint="Re-run Stage 08 verification after code edits and update diff_sha256.",
            )
        )
    if _has_smoke_cmd(ctx.root) and str(doc.get("smoke_status") or "").upper() != "PASS":
        diags.append(
            Diagnostic("BV_SMOKE_NOT_PASS", Severity.ERROR, "quality-gates.json declares smoke_cmd; builder-verification.json requires smoke_status='PASS'.", path=rel)
        )
    return diags


@register_gate("independent-verification", description="Verify Stage 09 independent reviewer != builder, diff pin & test_runs")
def gate_independent_verification(ctx: RunContext) -> list[Diagnostic]:
    assert ctx.change_id
    ev_rel = f"changes/{ctx.change_id}/evidence/independent-verification.json"
    rep_rel = f"changes/{ctx.change_id}/evidence/independent-verification.md"
    bv_rel = f"changes/{ctx.change_id}/evidence/builder-verification.json"
    ev_path = ctx.root / ev_rel
    rep_path = ctx.root / rep_rel
    bv_path = ctx.root / bv_rel
    diags: list[Diagnostic] = []
    if not ev_path.is_file():
        diags.append(Diagnostic("IV_JSON_MISSING", Severity.ERROR, f"Missing {ev_rel}", path=ev_rel))
        return diags
    diags.extend(_check_no_placeholders(rep_path, rep_rel))
    try:
        doc = json.loads(ev_path.read_text(encoding="utf-8"))
    except Exception as exc:
        diags.append(Diagnostic("IV_JSON_PARSE", Severity.ERROR, str(exc), path=ev_rel))
        return diags
    if str(doc.get("verdict") or "").upper() != "PASS":
        diags.append(
            Diagnostic("IV_VERDICT_NOT_PASS", Severity.ERROR, f"Independent verification verdict is {doc.get('verdict')!r}, expected PASS", path=ev_rel)
        )
    builder = str(doc.get("builder_identity") or "").strip()
    reviewer = str(doc.get("reviewer_identity") or "").strip()
    if not reviewer:
        diags.append(Diagnostic("IV_NO_REVIEWER", Severity.ERROR, "reviewer_identity must be recorded", path=ev_rel))
    elif builder and reviewer.lower() == builder.lower():
        diags.append(
            Diagnostic(
                "IV_SELF_REVIEW",
                Severity.ERROR,
                f"Independent verification requires reviewer_identity ({reviewer!r}) != builder_identity ({builder!r}).",
                path=ev_rel,
            )
        )

    # Cross-verify against Stage 08 builder-verification.json and live disk diff_sha256
    live = compute_diff_snapshot(
        ctx.root,
        changed_files=ctx.options.get("changed_files"),
        base_ref=ctx.options.get("base_ref"),
        change_id=ctx.change_id,
    )
    iv_hash = str(doc.get("diff_sha256") or "").strip()
    if bv_path.is_file():
        try:
            bv = json.loads(bv_path.read_text(encoding="utf-8"))
            bv_builder = str(bv.get("builder_identity") or "").strip()
            if bv_builder and reviewer and reviewer.lower() == bv_builder.lower():
                diags.append(
                    Diagnostic(
                        "IV_SELF_REVIEW_CROSSCHECK",
                        Severity.ERROR,
                        f"reviewer_identity ({reviewer!r}) matches Stage 08 builder_identity ({bv_builder!r}).",
                        path=ev_rel,
                    )
                )
            bv_hash = str(bv.get("diff_sha256") or "").strip()
            if bv_hash:
                if not iv_hash:
                    diags.append(
                        Diagnostic("IV_DIFF_HASH_MISSING", Severity.ERROR, "Stage 08 pinned diff_sha256; Stage 09 must record matching diff_sha256.", path=ev_rel)
                    )
                elif iv_hash != bv_hash:
                    diags.append(
                        Diagnostic(
                            "IV_DIFF_HASH_MISMATCH",
                            Severity.ERROR,
                            f"Stage 09 diff_sha256 ({iv_hash[:12]}) != Stage 08 diff_sha256 ({bv_hash[:12]}).",
                            path=ev_rel,
                        )
                    )
        except Exception:
            pass

    if live["changed_files"]:
        if not iv_hash:
            diags.append(
                Diagnostic(
                    "IV_DIFF_HASH_MISSING",
                    Severity.ERROR,
                    "independent-verification.json must record diff_sha256 when code files have changed.",
                    path=ev_rel,
                    fix_hint=f"Run `digoo workflow diff-snapshot --change-id {ctx.change_id}` and record its diff_sha256.",
                )
            )
        elif iv_hash != live["diff_sha256"]:
            diags.append(
                Diagnostic(
                    "IV_DIFF_HASH_DRIFT",
                    Severity.ERROR,
                    f"Live code diff_sha256 ({live['diff_sha256'][:12]}) does not match independent-verification.json ({iv_hash[:12]}).",
                    path=ev_rel,
                    fix_hint="Re-verify the modified code in Stage 09 and update diff_sha256.",
                )
            )

    # Independent test execution record (required when key is present or on full/standard tracks)
    test_runs = doc.get("test_runs")
    if test_runs is None:
        if ctx.track in ("full", "standard"):
            diags.append(
                Diagnostic(
                    "IV_TEST_RUNS_MISSING",
                    Severity.ERROR,
                    f"test_runs is required on track={ctx.track!r} for Stage 09 independent verification.",
                    path=ev_rel,
                    fix_hint="Add non-empty test_runs: [{'name': '<suite>', 'status': 'PASS'}].",
                )
            )
    elif not isinstance(test_runs, list) or not test_runs:
        diags.append(Diagnostic("IV_TEST_RUNS_EMPTY", Severity.ERROR, "test_runs must be a non-empty list of independent test runs", path=ev_rel))
    else:
        for tr in test_runs:
            st = str(tr.get("status") or "").upper() if isinstance(tr, dict) else ""
            if st != "PASS":
                diags.append(
                    Diagnostic("IV_TEST_RUN_FAILED", Severity.ERROR, f"Independent test_run {tr!r} did not PASS", path=ev_rel)
                )
    return diags


@register_gate("visual-advisory", description="Non-blocking Stage 09 visual token/layout advisory check")
def gate_visual_advisory(ctx: RunContext) -> list[Diagnostic]:
    assert ctx.change_id
    vis_file = ctx.root / f"changes/{ctx.change_id}/evidence/visual-check.json"
    if not vis_file.is_file():
        return [
            Diagnostic(
                "VISUAL_ADVISORY_MISSING",
                Severity.INFO,
                "Optional visual token/layout diff not supplied; visual sign-off will happen in Stage 10.",
            )
        ]
    try:
        doc = json.loads(vis_file.read_text(encoding="utf-8"))
        mismatches = doc.get("mismatches") or []
        if mismatches:
            return [
                Diagnostic(
                    "VISUAL_ADVISORY_DRIFT",
                    Severity.WARN,
                    f"{len(mismatches)} advisory visual token/layout difference(s) noted for Stage 10 review.",
                    path=f"changes/{ctx.change_id}/evidence/visual-check.json",
                )
            ]
    except Exception as exc:
        return [Diagnostic("VISUAL_ADVISORY_PARSE", Severity.WARN, str(exc))]
    return []


@register_gate("acceptance-audit", description="Verify Stage 10 sign-off, Stage 09 PASS cross-check, UI acceptance & baseline write-back")
def gate_acceptance_audit(ctx: RunContext) -> list[Diagnostic]:
    assert ctx.change_id
    rel = f"changes/{ctx.change_id}/evidence/acceptance.md"
    path = ctx.root / rel
    diags = _check_no_placeholders(path, rel)
    if diags:
        return diags
    text = path.read_text(encoding="utf-8", errors="replace")
    if "PASS" not in text:
        diags.append(Diagnostic("ACCEPTANCE_NO_PASS_REF", Severity.ERROR, "acceptance.md must cite Stage 09 PASS verdict", path=rel))

    # Cross-verify Stage 09 independent-verification.json verdict == PASS
    iv_path = ctx.root / f"changes/{ctx.change_id}/evidence/independent-verification.json"
    if iv_path.is_file():
        try:
            iv = json.loads(iv_path.read_text(encoding="utf-8"))
            if str(iv.get("verdict") or "").upper() != "PASS":
                diags.append(
                    Diagnostic("ACCEPTANCE_IV_NOT_PASS", Severity.ERROR, "Stage 09 independent-verification.json verdict is not PASS", path=str(iv_path.relative_to(ctx.root).as_posix()))
                )
        except Exception as exc:
            diags.append(Diagnostic("ACCEPTANCE_IV_PARSE", Severity.ERROR, str(exc)))

    # Mandatory ## UI Acceptance section for frontend UI Changes
    has_ui = (
        ctx.has_frontend_ui
        if ctx.has_frontend_ui is not None
        else ir_store.change_has_frontend_ui(ctx.root, ctx.change_id)
    )
    if has_ui and not re.search(r"^##\s+(?:UI\s+Acceptance|UI\s*验收)\b", text, re.M | re.I):
        diags.append(
            Diagnostic(
                "ACCEPTANCE_NO_UI_SECTION",
                Severity.ERROR,
                "Frontend UI Change requires a `## UI Acceptance` (or `## UI 验收`) section in acceptance.md.",
                path=rel,
            )
        )

    # Mandatory ## Baseline Write-Back section when Change impacts baseline
    ir_path = ir_store.change_ir_path(ctx.root, ctx.change_id)
    if ir_path.is_file():
        try:
            ch = json.loads(ir_path.read_text(encoding="utf-8"))
            cls = str((ch.get("baseline_impact") or {}).get("classification") or "NO_IMPACT").upper()
            if cls != "NO_IMPACT" and not re.search(r"^##\s+(?:Baseline\s+Write-Back|基线回写)\b", text, re.M | re.I):
                diags.append(
                    Diagnostic(
                        "ACCEPTANCE_NO_WRITEBACK",
                        Severity.ERROR,
                        f"baseline_impact is {cls}; acceptance.md requires a `## Baseline Write-Back` (or `## 基线回写`) section.",
                        path=rel,
                    )
                )
        except Exception:
            pass

    return diags
