"""Built-in declarative gates registered into the in-process GateRegistry."""
from __future__ import annotations

from html.parser import HTMLParser
import json
import re
from pathlib import Path
from typing import Any

from digoo.analyzers.base import strip_c_like_comments
from digoo.analyzers.footprint import check_change_footprint, check_slice_overlap, compute_diff_snapshot
from digoo.analyzers.openapi import find_openapi_file, validate_openapi_contract
from digoo.analyzers.wiring import BackendWiringAnalyzer, FieldConsistencyAnalyzer, UIWiringAnalyzer
from digoo.domain import Diagnostic, ProjectRootError, RunContext, Severity
from digoo.gates.registry import register_gate
from digoo.gates.verify import (
    collect_passed_report_tests,
    load_quality_gates_meta,
    receipt_path,
    run_quality_gates_config,
    validate_quality_gates_file,
    validate_verification_env,
)
from digoo.spec import load_workflow_spec
from digoo.storage import exceptions_store, ir_store, paths, state_store

PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|PENDING|REPLACE_WITH_[A-Z0-9_]+)\b")
STATIC_SUBSTITUTE_TOKENS = frozenset(
    {"static", "ui-wiring", "backend-wiring", "field-consistency-code", "field-consistency-design", "lint", "typecheck", "manual", "unit"}
)
JS_TS_TEST_EXTS = frozenset({".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".mts", ".cts"})
COMPONENT_MOUNT_RE = re.compile(r"\b(?:mount|shallowMount|render|createApp|renderWithProviders)\s*\(")
COMPONENT_INTERACT_RE = re.compile(r"(?:\btrigger\s*\(|\bfireEvent\b|\buserEvent\b|\.click\s*\(|\.setValue\s*\(|\bdispatchEvent\s*\()")
E2E_DRIVER_RE = re.compile(r"(?:\bpage\s*\.\s*(?:goto|locator|getByRole|getByText|getByLabel|click|fill)\b|\bcy\s*\.\s*(?:visit|get|contains|findBy)\b)")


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
    rel = "docs/project/toolchain-report.md"
    path = ctx.root / rel
    diags = _check_no_placeholders(path, rel)
    if diags:
        return diags
    text = path.read_text(encoding="utf-8", errors="replace")
    if not re.search(r"\bv?\d+\.\d+(?:\.\d+)?\b", text):
        diags.append(
            Diagnostic(
                "TOOLCHAIN_NO_VERSION",
                Severity.ERROR,
                "toolchain-report.md does not appear to contain any parsed tool version number (e.g. '3.11' or 'v20.11').",
                path=rel,
                fix_hint="Record verified local CLI/runtime versions from real commands.",
            )
        )
    return diags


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
    diags.extend(
        ir_store.validate_development_mode(
            mdoc.get("development_mode"),
            rel="docs/architecture/baseline-manifest.json",
            required=True,
        )
    )
    diags.extend(
        ir_store.validate_tech_stack_selection(
            mdoc.get("tech_stack_selection"),
            rel="docs/architecture/baseline-manifest.json",
            required=True,
        )
    )
    diags.extend(
        ir_store.validate_external_interfaces_review(
            mdoc.get("external_interfaces_review"),
            rel="docs/architecture/baseline-manifest.json",
            required=True,
            allow_defer=True,
        )
    )
    diags.extend(
        ir_store.validate_cross_cutting(
            mdoc.get("cross_cutting"),
            rel="docs/architecture/baseline-manifest.json",
            governance_doc=ir_store.load_governance_ir(ctx.root),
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
    track_spec = spec.track(ctx.track)
    diags = ir_store.validate_change_ir(
        ctx.root,
        ctx.change_id,
        phase="requirements",
        ac_budget=track_spec.ac_budget,
        max_pages=track_spec.max_pages,
        max_ui_actions=track_spec.max_ui_actions,
    )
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
    ds_diags = ir_store.validate_change_design_source(
        ctx.root,
        ctx.change_id,
        required=has_ui,
    )
    diags.extend(ds_diags)
    if not any(d.code in ("IR_CHANGE_MISSING", "IR_CHANGE_PARSE") for d in ds_diags):
        diags.extend(
            ir_store.validate_change_prototype_consistency(
                ctx.root,
                ctx.change_id,
                required=has_ui,
            )
        )
    ir_path = ir_store.change_ir_path(ctx.root, ctx.change_id)
    if has_ui and ir_path.is_file():
        try:
            ch_doc = json.loads(ir_path.read_text(encoding="utf-8"))
        except Exception:
            ch_doc = None
        if isinstance(ch_doc, dict):
            # When discrepancies were resolved by updating requirements, re-validate Stage 05 Change IR
            # requirements integrity and ensure proposal.md (if present) stays in sync.
            if ir_store.prototype_consistency_has_requirement_updates(ch_doc):
                track_spec = load_workflow_spec().track(ctx.track)
                seen_diag_keys = {(d.code, d.message) for d in diags}
                for rd in ir_store.validate_change_ir(
                    ctx.root,
                    ctx.change_id,
                    phase="requirements",
                    ac_budget=track_spec.ac_budget,
                    max_pages=track_spec.max_pages,
                    max_ui_actions=track_spec.max_ui_actions,
                ):
                    if (rd.code, rd.message) not in seen_diag_keys:
                        diags.append(rd)
                        seen_diag_keys.add((rd.code, rd.message))
                prop_rel = f"changes/{ctx.change_id}/proposal.md"
                prop_path = ctx.root / prop_rel
                if prop_path.is_file():
                    diags.extend(_check_no_placeholders(prop_path, prop_rel))
                    prop_text = prop_path.read_text(encoding="utf-8", errors="replace")
                    stale_acs: list[str] = []
                    for ac in ch_doc.get("acceptance_criteria") or []:
                        if not isinstance(ac, dict):
                            continue
                        aid = str(ac.get("id") or "").strip()
                        adesc = str(ac.get("description") or "").strip()
                        if aid and (aid not in prop_text or (adesc and adesc not in prop_text)):
                            stale_acs.append(aid)
                    if stale_acs:
                        diags.append(
                            Diagnostic(
                                "PROTO_CONSISTENCY_PROPOSAL_STALE",
                                Severity.ERROR,
                                f"{prop_rel} is out of sync with updated Change IR requirements (stale/missing AC(s): {', '.join(stale_acs)}).",
                                path=prop_rel,
                                fix_hint=f"Run `digoo ir render --change-id {ctx.change_id}` to sync proposal.md after updating Change IR.",
                            )
                        )
            # Warn when a single-file local prototype HTML exceeds context-friendly size thresholds
            ds = ch_doc.get("design_source")
            ref = str((ds or {}).get("reference") or "").strip() if isinstance(ds, dict) else ""
            if ref and not ir_store.is_external_design_ref(ref):
                local_ref = ref.split("#", 1)[0].split("?", 1)[0]
                proto_file = ctx.root / local_ref
                if proto_file.is_file() and proto_file.suffix.lower() == ".html":
                    size_bytes = proto_file.stat().st_size
                    line_count = sum(1 for _ in proto_file.open("r", encoding="utf-8", errors="replace"))
                    pages_list = [p for p in (ch_doc.get("pages") or []) if isinstance(p, dict)]
                    per_page_files = {
                        str(p.get("prototype_ref") or "").split("#", 1)[0].split("?", 1)[0]
                        for p in pages_list
                        if p.get("prototype_ref")
                    }
                    if (size_bytes > 30_000 or line_count > 500) and len(per_page_files) <= 1:
                        diags.append(
                            Diagnostic(
                                "PROTO_MONOLITH_TOO_LARGE",
                                Severity.INFO,
                                f"Single-file prototype {local_ref} is {size_bytes} bytes / {line_count} lines (> 30KB or > 500 lines).",
                                path=local_ref,
                                fix_hint=(
                                    f"Split into per-page HTML files under changes/{ctx.change_id}/design/prototype/PAGE-00N-*.html "
                                    "and populate pages[].controls[] so Stage 08 can scope context per page/journey."
                                ),
                            )
                        )
    return diags


@register_gate("change-contract", description="Validate Stage 07 Change IR contract, slice, budgets, and test coverage")
def gate_change_contract(ctx: RunContext) -> list[Diagnostic]:
    assert ctx.change_id
    spec = load_workflow_spec()
    track_spec = spec.track(ctx.track)
    has_ui = (
        ctx.has_frontend_ui
        if ctx.has_frontend_ui is not None
        else ir_store.change_has_frontend_ui(ctx.root, ctx.change_id)
    )
    diags = ir_store.validate_change_ir(
        ctx.root,
        ctx.change_id,
        phase="design",
        ac_budget=track_spec.ac_budget,
        max_pages=track_spec.max_pages,
        max_ui_actions=track_spec.max_ui_actions,
        has_frontend_ui=has_ui,
        check_ui=False,
        require_prototype_consistency=(has_ui and ctx.track == "full"),
    )
    if has_ui and ctx.track == "full":
        diags.extend(ir_store.validate_change_design_source(ctx.root, ctx.change_id, required=True))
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
    return ir_store.validate_ui_actions(ctx.root, ctx.change_id, track=ctx.track)


@register_gate("journey-reachability", description="Validate Stage 07 user_journeys[], orchestration sequence, and state reachability")
def gate_journey_reachability(ctx: RunContext) -> list[Diagnostic]:
    assert ctx.change_id
    return ir_store.validate_journey_reachability(ctx.root, ctx.change_id)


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


@register_gate("change-footprint", description="Enforce git diff within declared Implementation Slice and scope guidelines")
def gate_change_footprint(ctx: RunContext) -> list[Diagnostic]:
    assert ctx.change_id
    max_files = load_workflow_spec().track(ctx.track).max_changed_files
    return check_change_footprint(
        ctx.root,
        ctx.change_id,
        changed_files=ctx.options.get("changed_files"),
        base_ref=ctx.options.get("base_ref"),
        require_delta_approval=(ctx.stage_id == "09-independent-verify"),
        max_changed_files=max_files,
    )


@register_gate("slice-overlap", description="Detect cross-Change Implementation Slice overlaps")
def gate_slice_overlap(ctx: RunContext) -> list[Diagnostic]:
    if ctx.stage_id == "08-implementation" and ctx.change_id and state_store.has_state(ctx.root):
        active_count = sum(
            1
            for cdoc in state_store.load_all_changes(ctx.root).values()
            if str(cdoc.get("status") or "").upper() == "ACTIVE"
        )
        if active_count < 2:
            return []
    return check_slice_overlap(ctx.root, focus_change_id=ctx.change_id)


@register_gate("quality-tests", parallel_safe=False, description="Run native project stack layered tests and write engine receipt")
def gate_quality_tests(ctx: RunContext) -> list[Diagnostic]:
    if ctx.options.get("skip_tests"):
        return [
            Diagnostic(
                "QUALITY_TESTS_SKIPPED",
                Severity.WARN,
                "Quality tests skipped via --skip-tests (check-only mode; never accepted as PASS).",
            )
        ]
    has_ui = (
        ctx.has_frontend_ui
        if ctx.has_frontend_ui is not None
        else ir_store.change_has_frontend_ui(ctx.root, ctx.change_id)
    )
    return run_quality_gates_config(
        ctx.root,
        change_id=ctx.change_id,
        stage_id=ctx.stage_id,
        has_frontend_ui=has_ui,
        track=ctx.track,
        changed_files=ctx.options.get("changed_files"),
        base_ref=ctx.options.get("base_ref"),
        rerun=bool(ctx.options.get("rerun", False)),
    )


def _has_smoke_cmd(root: Path) -> bool:
    return bool(load_quality_gates_meta(root)["has_smoke_cmd"])


_TEST_LOCAL_IMPORT_RE = re.compile(r"""(?:import|from)\s+(?:[^'"]+\s+from\s+)?['"](\.[^'"]+)['"]""")


def _resolve_test_helpers(root: Path, test_file: Path, cleaned_text: str) -> str:
    """Resolve 1-hop relative JS/TS imports (e.g. Playwright Page Objects / render helpers)."""
    parts: list[str] = []
    seen: set[Path] = set()
    root_res = root.resolve()
    for m in _TEST_LOCAL_IMPORT_RE.finditer(cleaned_text):
        spec = m.group(1).strip()
        if not spec.startswith("."):
            continue
        base_target = test_file.parent / spec
        candidates = [base_target]
        if not base_target.suffix:
            candidates.extend(base_target.with_suffix(ext) for ext in (".ts", ".tsx", ".js", ".jsx", ".mts", ".cts"))
            candidates.extend(base_target / f"index{ext}" for ext in (".ts", ".tsx", ".js", ".jsx"))
        for cand in candidates:
            try:
                rc = cand.resolve()
                rc.relative_to(root_res)
            except Exception:
                continue
            if rc.is_file() and rc not in seen:
                seen.add(rc)
                raw = rc.read_text(encoding="utf-8", errors="replace")
                parts.append(strip_c_like_comments(raw))
                break
    return "\n".join(parts)


def _verify_tc_file_substance(root: Path, tc_id: str, declared_level: str, rel_file: str, test_title: str, expected_components: set[str], ev_rel: str) -> list[Diagnostic]:
    diags: list[Diagnostic] = []
    try:
        target, norm_rel = paths.safe_resolve_under(root, rel_file)
    except ProjectRootError as exc:
        return [
            Diagnostic(
                "TC_TEST_FILE_UNSAFE",
                Severity.ERROR,
                f"tc_results entry for {tc_id} has unsafe test_file path {rel_file!r}: {exc}",
                path=ev_rel,
            )
        ]
    if not target.is_file():
        return [
            Diagnostic(
                "TC_TEST_FILE_MISSING",
                Severity.ERROR,
                f"tc_results entry for {tc_id} points to missing test_file {rel_file!r}.",
                path=ev_rel,
            )
        ]
    text = target.read_text(encoding="utf-8", errors="replace")
    is_js_ts = target.suffix.lower() in JS_TS_TEST_EXTS
    check_text = strip_c_like_comments(text) if is_js_ts else text
    needle_hit = (tc_id in check_text) or (bool(test_title) and test_title in check_text)
    if not needle_hit:
        diags.append(
            Diagnostic(
                "TC_TEST_ASSERTION_MISSING",
                Severity.ERROR,
                f"Test file {norm_rel!r} does not reference {tc_id!r}" + (f" or title {test_title!r}" if test_title else "") + " (comments excluded).",
                path=norm_rel,
                fix_hint=f"Include `{tc_id}` or matching `test_title` in the real behavioral test.",
            )
        )
    # Apply JS/TS component & E2E driver heuristics only to JS/TS test files so native
    # mobile/desktop/Python UI frameworks (Android/iOS/HarmonyOS/Flutter) are not falsely rejected.
    if is_js_ts and declared_level in ("component", "e2e"):
        helper_text = _resolve_test_helpers(root, target, check_text)
        substance_corpus = check_text + ("\n" + helper_text if helper_text else "")
        if declared_level == "component":
            if not (COMPONENT_MOUNT_RE.search(substance_corpus) and COMPONENT_INTERACT_RE.search(substance_corpus)):
                diags.append(
                    Diagnostic(
                        "TC_COMPONENT_TEST_HOLLOW",
                        Severity.ERROR,
                        f"Component test {norm_rel!r} for {tc_id} lacks component mount/render and user interaction primitives (cannot use pure util/store tests as component tests).",
                        path=norm_rel,
                        fix_hint="Mount the real page component (`mount`/`render`) and trigger real user interaction (`trigger`/`fireEvent`/`userEvent`/`.click`).",
                    )
                )
            if expected_components and not any(tok in substance_corpus for tok in expected_components):
                diags.append(
                    Diagnostic(
                        "TC_COMPONENT_REF_MISSING",
                        Severity.INFO,
                        f"Component test {norm_rel!r} for {tc_id} does not visibly reference target component ({', '.join(sorted(expected_components))}).",
                        path=norm_rel,
                    )
                )
        elif declared_level == "e2e":
            if not E2E_DRIVER_RE.search(substance_corpus):
                diags.append(
                    Diagnostic(
                        "TC_E2E_TEST_HOLLOW",
                        Severity.ERROR,
                        f"E2E test {norm_rel!r} for {tc_id} lacks browser/E2E driver primitives (page.goto/locator/cy.visit) in spec or its 1-hop Page Object imports.",
                        path=norm_rel,
                        fix_hint="Implement a real Playwright/Cypress E2E test driving the UI flow end-to-end.",
                    )
                )
    return diags


@register_gate("test-evidence-integrity", description="Block static substitution for component/e2e tests and verify engine execution receipts")
def gate_test_evidence_integrity(ctx: RunContext) -> list[Diagnostic]:
    assert ctx.change_id
    is_s09 = ctx.stage_id == "09-independent-verify"
    ev_rel = (
        f"changes/{ctx.change_id}/evidence/independent-verification.json"
        if is_s09
        else f"changes/{ctx.change_id}/evidence/builder-verification.json"
    )
    ev_path = ctx.root / ev_rel
    diags: list[Diagnostic] = []
    ev_doc: dict[str, Any] = {}
    if ev_path.is_file():
        try:
            loaded = json.loads(ev_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                ev_doc = loaded
        except Exception as exc:
            diags.append(
                Diagnostic("TE_EV_PARSE", Severity.ERROR, f"Corrupt verification evidence JSON: {exc}", path=ev_rel)
            )
            ev_doc = {}

    # 1. Engine execution receipt cross-check (when quality-gates.json is configured)
    qg_meta = load_quality_gates_meta(ctx.root)
    passed_report_tests: dict[str, list[str]] = {}
    if qg_meta["exists"] and not ctx.options.get("skip_tests"):
        rp = receipt_path(ctx.root, ctx.change_id, ctx.stage_id)
        rp_rel = rp.relative_to(ctx.root).as_posix()
        if not rp.is_file():
            diags.append(
                Diagnostic(
                    "VERIFICATION_RECEIPT_MISSING",
                    Severity.ERROR,
                    f"quality-gates.json is configured, but engine receipt {rp_rel} is missing.",
                    path=rp_rel,
                    fix_hint=f"Run `digoo check stage --step {ctx.stage_id or '08-implementation'} --change-id {ctx.change_id}` so the engine executes quality-gates.json and writes the receipt.",
                )
            )
        else:
            try:
                rec = json.loads(rp.read_text(encoding="utf-8"))
            except Exception as exc:
                diags.append(Diagnostic("VERIFICATION_RECEIPT_PARSE", Severity.ERROR, str(exc), path=rp_rel))
                rec = {}
            if rec:
                passed_report_tests = collect_passed_report_tests(rec)
                if str(rec.get("overall_status") or "").upper() != "PASS":
                    diags.append(
                        Diagnostic(
                            "VERIFICATION_RECEIPT_FAILED",
                            Severity.ERROR,
                            f"Engine test receipt {rp_rel} overall_status is {rec.get('overall_status')!r} (expected 'PASS').",
                            path=rp_rel,
                        )
                    )
                live = compute_diff_snapshot(
                    ctx.root,
                    changed_files=ctx.options.get("changed_files"),
                    base_ref=ctx.options.get("base_ref"),
                    change_id=ctx.change_id,
                )
                rec_hash = str(rec.get("diff_sha256") or "").strip()
                if live["changed_files"] and rec_hash and rec_hash != live["diff_sha256"]:
                    diags.append(
                        Diagnostic(
                            "VERIFICATION_RECEIPT_DRIFT",
                            Severity.ERROR,
                            f"Test receipt {rp_rel} diff_sha256 ({rec_hash[:12]}) does not match live code ({live['diff_sha256'][:12]}).",
                            path=rp_rel,
                            fix_hint="Re-run quality-tests after code modifications.",
                        )
                    )
                if qg_meta["has_smoke_cmd"]:
                    rec_smoke = str(rec.get("smoke_status") or "").upper()
                    ev_smoke = str(ev_doc.get("smoke_status") or "").upper()
                    if rec_smoke != "PASS" or (ev_smoke and ev_smoke != rec_smoke):
                        diags.append(
                            Diagnostic(
                                "VERIFICATION_RECEIPT_MISMATCH",
                                Severity.ERROR,
                                f"smoke_status mismatch: evidence={ev_smoke!r} vs engine receipt={rec_smoke!r}.",
                                path=ev_rel,
                            )
                        )

    # 2. Change IR test case anti-substitution check
    ir_path = ir_store.change_ir_path(ctx.root, ctx.change_id)
    if not ir_path.is_file():
        return diags
    try:
        ch = json.loads(ir_path.read_text(encoding="utf-8"))
    except Exception as exc:
        diags.append(
            Diagnostic(
                "TE_IR_PARSE",
                Severity.ERROR,
                f"Corrupt Change IR JSON: {exc}",
                path=f".digoo/ir/changes/{ctx.change_id}.json",
            )
        )
        return diags
    if not isinstance(ch, dict):
        return diags

    tcs = [t for t in (ch.get("test_cases") or []) if isinstance(t, dict) and t.get("id")]
    pages = [p for p in (ch.get("pages") or []) if isinstance(p, dict) and p.get("id")]
    journeys = [j for j in (ch.get("user_journeys") or []) if isinstance(j, dict)]
    has_ui = (
        ctx.has_frontend_ui
        if ctx.has_frontend_ui is not None
        else ir_store.change_has_frontend_ui(ctx.root, ctx.change_id)
    )

    page_comp_names: dict[str, set[str]] = {}
    for p in pages:
        cp = str(p.get("component_path") or "").strip()
        if cp:
            stem = Path(cp).stem
            page_comp_names[str(p["id"]).strip()] = {stem, Path(cp).name}

    tc_expected_components: dict[str, set[str]] = {}
    for j in journeys:
        comp_tokens: set[str] = set()
        ep = str(j.get("entry_page") or "").strip()
        comp_tokens |= page_comp_names.get(ep, set())
        for s in j.get("steps") or []:
            if isinstance(s, dict):
                comp_tokens |= page_comp_names.get(str(s.get("page_id") or "").strip(), set())
        for tcid in j.get("verified_by_tc_ids") or []:
            tc_expected_components.setdefault(str(tcid).strip(), set()).update(comp_tokens)

    ui_tcs = [t for t in tcs if str(t.get("level") or "").strip().lower() in ("component", "e2e")]
    raw_results = ev_doc.get("tc_results")
    # Both Stage 08 and Stage 09 enforce tc_results[] whenever frontend UI declares component/e2e tests
    must_verify_tc_results = (has_ui and bool(ui_tcs)) or (raw_results is not None)
    if not must_verify_tc_results:
        return diags

    if not isinstance(raw_results, list):
        diags.append(
            Diagnostic(
                "TC_RESULTS_MISSING",
                Severity.ERROR,
                f"Frontend UI Change declares component/e2e test_cases ({', '.join(str(t['id']) for t in ui_tcs)}); {ev_rel} must record tc_results[].",
                path=ev_rel,
                fix_hint="Add tc_results: [{tc_id, declared_level, executed_level, test_file, test_title, status}] mapping each component/e2e TC to a real executed test file.",
            )
        )
        return diags

    by_tc = {str(r.get("tc_id") or "").strip(): r for r in raw_results if isinstance(r, dict) and r.get("tc_id")}
    # Reject static substitution on ANY reported tc_results entry
    for r in raw_results:
        if not isinstance(r, dict):
            continue
        tcid = str(r.get("tc_id") or "?").strip()
        exec_lvl = str(r.get("executed_level") or "").strip().lower()
        decl_lvl = str(r.get("declared_level") or "").strip().lower()
        if decl_lvl in ("component", "e2e") and (exec_lvl in STATIC_SUBSTITUTE_TOKENS or exec_lvl not in ("component", "e2e")):
            diags.append(
                Diagnostic(
                    "TC_STATIC_SUBSTITUTION_FORBIDDEN",
                    Severity.ERROR,
                    f"TC {tcid} declares level={decl_lvl!r} but executed_level={exec_lvl!r}; static gates/unit tests cannot substitute for component/e2e behavior tests.",
                    path=ev_rel,
                )
            )
        elif decl_lvl == "e2e" and exec_lvl == "component":
            diags.append(
                Diagnostic(
                    "TC_STATIC_SUBSTITUTION_FORBIDDEN",
                    Severity.ERROR,
                    f"TC {tcid} declares level='e2e' but executed_level='component'; downgrade declared contract explicitly or run real E2E.",
                    path=ev_rel,
                )
            )

    for tc in ui_tcs:
        tcid = str(tc["id"]).strip()
        decl_lvl = str(tc.get("level") or "").strip().lower()
        res = by_tc.get(tcid)
        if res is None:
            diags.append(
                Diagnostic(
                    "TC_RESULT_MISSING",
                    Severity.ERROR,
                    f"Missing tc_results[] entry for {decl_lvl} test_case {tcid!r} in {ev_rel}.",
                    path=ev_rel,
                )
            )
            continue
        exec_lvl = str(res.get("executed_level") or "").strip().lower()
        if exec_lvl in STATIC_SUBSTITUTE_TOKENS or (decl_lvl == "e2e" and exec_lvl != "e2e") or (decl_lvl == "component" and exec_lvl not in ("component", "e2e")):
            if not any(d.code == "TC_STATIC_SUBSTITUTION_FORBIDDEN" and tcid in d.message for d in diags):
                diags.append(
                    Diagnostic(
                        "TC_STATIC_SUBSTITUTION_FORBIDDEN",
                        Severity.ERROR,
                        f"TC {tcid} declares level={decl_lvl!r} but executed_level={exec_lvl!r}.",
                        path=ev_rel,
                    )
                )
            continue
        if str(res.get("status") or "").strip().upper() != "PASS":
            diags.append(
                Diagnostic(
                    "TC_RESULT_FAILED",
                    Severity.ERROR,
                    f"TC {tcid} status in tc_results[] is {res.get('status')!r} (expected 'PASS').",
                    path=ev_rel,
                )
            )
            continue
        rel_file = str(res.get("test_file") or "").strip()
        if not rel_file:
            diags.append(
                Diagnostic(
                    "TC_TEST_FILE_MISSING",
                    Severity.ERROR,
                    f"TC {tcid} tc_results[] entry must record real test_file path.",
                    path=ev_rel,
                )
            )
            continue
        test_title = str(res.get("test_title") or "").strip()
        layer_tests = passed_report_tests.get(exec_lvl) or []
        if layer_tests:
            in_report = any(
                (tcid in t) or (bool(test_title) and (test_title == t or test_title in t))
                for t in layer_tests
            )
            if not in_report:
                diags.append(
                    Diagnostic(
                        "TC_NOT_IN_EXECUTED_REPORT",
                        Severity.ERROR,
                        f"TC {tcid} (title={test_title!r}) was not found among executed passing {exec_lvl} tests in the engine receipt report.",
                        path=ev_rel,
                        fix_hint=f"Ensure `{tcid}` or matching `test_title` appears in the real {exec_lvl} test report executed by quality-gates.json.",
                    )
                )
        diags.extend(
            _verify_tc_file_substance(
                ctx.root,
                tcid,
                exec_lvl,
                rel_file,
                test_title,
                tc_expected_components.get(tcid, set()),
                ev_rel,
            )
        )
    return diags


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
    qg_meta = load_quality_gates_meta(ctx.root)
    if qg_meta["has_smoke_cmd"] and str(doc.get("smoke_status") or "").upper() != "PASS":
        diags.append(
            Diagnostic("BV_SMOKE_NOT_PASS", Severity.ERROR, "quality-gates.json declares smoke_cmd; builder-verification.json requires smoke_status='PASS'.", path=rel)
        )
    if qg_meta["has_smoke_cmd"] and qg_meta["smoke_mode"] == "journey":
        ir_path = ir_store.change_ir_path(ctx.root, ctx.change_id)
        critical_jrns: list[str] = []
        if ir_path.is_file():
            try:
                ch = json.loads(ir_path.read_text(encoding="utf-8"))
                critical_jrns = [
                    str(j["id"]).strip()
                    for j in (ch.get("user_journeys") or [])
                    if isinstance(j, dict) and j.get("id") and bool(j.get("critical"))
                ]
            except Exception as exc:
                diags.append(
                    Diagnostic(
                        "BV_IR_PARSE",
                        Severity.ERROR,
                        f"Corrupt Change IR JSON while checking critical journeys: {exc}",
                        path=f".digoo/ir/changes/{ctx.change_id}.json",
                    )
                )
                critical_jrns = []
        if critical_jrns:
            sev = doc.get("smoke_evidence") if isinstance(doc.get("smoke_evidence"), dict) else {}
            exercised = {str(x).strip() for x in (sev.get("exercised_journeys") or []) if str(x).strip()}
            states = sev.get("observed_terminal_states")
            if not (exercised & set(critical_jrns)) or not states:
                diags.append(
                    Diagnostic(
                        "BV_SMOKE_JOURNEY_MISSING",
                        Severity.ERROR,
                        f"smoke_mode='journey' requires smoke_evidence.exercised_journeys covering at least one critical journey ({', '.join(critical_jrns)}) and non-empty observed_terminal_states.",
                        path=rel,
                        fix_hint="Exercise the primary write-path user journey in smoke_cmd instead of health/auth GET-only checks.",
                    )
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
        raw_ev_text = ev_path.read_text(encoding="utf-8")
        doc = json.loads(raw_ev_text)
    except Exception as exc:
        diags.append(Diagnostic("IV_JSON_PARSE", Severity.ERROR, str(exc), path=ev_rel))
        return diags
    if re.search(r"\b(?:sk-[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|Bearer\s+[A-Za-z0-9._\-]{20,})\b", raw_ev_text):
        diags.append(
            Diagnostic(
                "IV_SECRET_LEAK",
                Severity.ERROR,
                "Possible raw secret/token detected in independent-verification.json; record env var names or redacted references only.",
                path=ev_rel,
            )
        )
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
    bv_builder = ""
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
            elif bv_builder and builder and builder.lower() != bv_builder.lower():
                diags.append(
                    Diagnostic(
                        "IV_BUILDER_IDENTITY_MISMATCH",
                        Severity.ERROR,
                        f"Stage 09 builder_identity ({builder!r}) does not match Stage 08 pinned builder_identity ({bv_builder!r}).",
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
        except Exception as exc:
            diags.append(
                Diagnostic("IV_BV_PARSE", Severity.ERROR, f"Corrupt Stage 08 builder-verification.json: {exc}", path=bv_rel)
            )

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

    # Independent test execution record (required on full/standard tracks, and on micro when non-doc code files changed)
    non_doc_changed = [
        f for f in live["changed_files"] if not f.lower().endswith((".md", ".txt", ".rst"))
    ]
    test_runs = doc.get("test_runs")
    if test_runs is None:
        if ctx.track in ("full", "standard") or (ctx.track == "micro" and non_doc_changed):
            diags.append(
                Diagnostic(
                    "IV_TEST_RUNS_MISSING",
                    Severity.ERROR,
                    (
                        f"test_runs is required on track={ctx.track!r} for Stage 09 independent verification"
                        + (" (non-documentation code files modified)." if ctx.track == "micro" else ".")
                    ),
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
        # Cross-check independent test_runs against protected Stage 09 receipt when present
        iv_rp = receipt_path(ctx.root, ctx.change_id, "09-independent-verify")
        if iv_rp.is_file():
            try:
                iv_rec = json.loads(iv_rp.read_text(encoding="utf-8"))
            except Exception:
                iv_rec = {}
            if isinstance(iv_rec, dict) and str(iv_rec.get("overall_status") or "").upper() == "FAIL":
                diags.append(
                    Diagnostic(
                        "IV_RECEIPT_CONTRADICTION",
                        Severity.ERROR,
                        "independent-verification.json reports PASS test_runs, but protected independent-test-receipt.json overall_status is FAIL.",
                        path=ev_rel,
                    )
                )

    # Load Change IR once for real-environment external_interfaces[] and frontend journey checks
    ir_path = ir_store.change_ir_path(ctx.root, ctx.change_id)
    ch_doc: dict[str, Any] = {}
    if ir_path.is_file():
        try:
            loaded_ch = json.loads(ir_path.read_text(encoding="utf-8"))
            if isinstance(loaded_ch, dict):
                ch_doc = loaded_ch
        except Exception as exc:
            diags.append(
                Diagnostic(
                    "IV_IR_PARSE",
                    Severity.ERROR,
                    f"Corrupt Change IR JSON while verifying Stage 09: {exc}",
                    path=f".digoo/ir/changes/{ctx.change_id}.json",
                )
            )
            ch_doc = {}

    # Real-environment verification (no stub/mock/fake/in-memory; strict on full/standard, no NOT_APPLICABLE)
    ext_ifaces = [e for e in (ch_doc.get("external_interfaces") or []) if isinstance(e, dict)]
    diags.extend(
        validate_verification_env(
            doc,
            track=ctx.track,
            rel=ev_rel,
            external_interfaces=ext_ifaces,
        )
    )

    # Verify unified exceptions.json (plus legacy static-waivers.json / footprint-delta.json) in Stage 09
    # Always anchor self-signed check against Stage 08's pinned builder_identity when available.
    diags.extend(
        exceptions_store.validate_stage09_exceptions(
            ctx.root,
            ctx.change_id,
            builder_identity=bv_builder or builder,
        )
    )

    # Independent journey reachability walkthrough (required for frontend UI Changes declaring user_journeys[])
    has_ui = (
        ctx.has_frontend_ui
        if ctx.has_frontend_ui is not None
        else ir_store.change_has_frontend_ui(ctx.root, ctx.change_id)
    )
    if has_ui and ch_doc:
        expected_jrns = [
            str(j["id"]).strip()
            for j in (ch_doc.get("user_journeys") or [])
            if isinstance(j, dict) and j.get("id")
        ]
        if expected_jrns:
            raw_jc = doc.get("journey_checks")
            if not isinstance(raw_jc, list):
                diags.append(
                    Diagnostic(
                        "IV_JOURNEY_UNVERIFIED",
                        Severity.ERROR,
                        f"Frontend UI Change declares user_journeys ({', '.join(expected_jrns)}); Stage 09 requires journey_checks[] with reachability_trace and verified_by_test_file.",
                        path=ev_rel,
                    )
                )
            else:
                jc_by_id = {
                    str(item.get("journey_id") or "").strip(): item
                    for item in raw_jc
                    if isinstance(item, dict) and item.get("journey_id")
                }
                for jid in expected_jrns:
                    jc = jc_by_id.get(jid)
                    if jc is None:
                        diags.append(
                            Diagnostic(
                                "IV_JOURNEY_UNVERIFIED",
                                Severity.ERROR,
                                f"Stage 09 journey_checks[] is missing entry for {jid!r}.",
                                path=ev_rel,
                            )
                        )
                        continue
                    if not str(jc.get("reachability_trace") or "").strip():
                        diags.append(
                            Diagnostic(
                                "IV_JOURNEY_TRACE_MISSING",
                                Severity.ERROR,
                                f"journey_checks[{jid}] requires non-empty reachability_trace (render guard -> handler -> API sequence -> navigation -> terminal state).",
                                path=ev_rel,
                            )
                        )
                    vfile = str(jc.get("verified_by_test_file") or "").strip()
                    if not vfile or vfile.lower() in STATIC_SUBSTITUTE_TOKENS:
                        diags.append(
                            Diagnostic(
                                "IV_JOURNEY_STATIC_SUBSTITUTION",
                                Severity.ERROR,
                                f"journey_checks[{jid}].verified_by_test_file ({vfile!r}) must point to an existing behavioral test file (cannot cite static gates).",
                                path=ev_rel,
                            )
                        )
                    else:
                        try:
                            vtarget, vnorm = paths.safe_resolve_under(ctx.root, vfile)
                        except ProjectRootError as exc:
                            diags.append(
                                Diagnostic(
                                    "IV_JOURNEY_STATIC_SUBSTITUTION",
                                    Severity.ERROR,
                                    f"journey_checks[{jid}].verified_by_test_file ({vfile!r}) escapes project root: {exc}",
                                    path=ev_rel,
                                )
                            )
                        else:
                            if not vtarget.is_file():
                                diags.append(
                                    Diagnostic(
                                        "IV_JOURNEY_STATIC_SUBSTITUTION",
                                        Severity.ERROR,
                                        f"journey_checks[{jid}].verified_by_test_file ({vnorm!r}) does not exist.",
                                        path=ev_rel,
                                    )
                                )
                            elif vtarget.suffix.lower() in JS_TS_TEST_EXTS:
                                vtext = vtarget.read_text(encoding="utf-8", errors="replace")
                                has_comp = bool(COMPONENT_MOUNT_RE.search(vtext) and COMPONENT_INTERACT_RE.search(vtext))
                                has_e2e = bool(E2E_DRIVER_RE.search(vtext))
                                if not (has_comp or has_e2e):
                                    diags.append(
                                        Diagnostic(
                                            "IV_JOURNEY_STATIC_SUBSTITUTION",
                                            Severity.ERROR,
                                            f"journey_checks[{jid}].verified_by_test_file ({vnorm!r}) lacks component mount/interaction or E2E driver primitives.",
                                            path=ev_rel,
                                        )
                                    )
                    if str(jc.get("verdict") or "").strip().upper() != "PASS":
                        diags.append(
                            Diagnostic(
                                "IV_JOURNEY_FAILED",
                                Severity.ERROR,
                                f"journey_checks[{jid}] verdict is {jc.get('verdict')!r} (expected 'PASS').",
                                path=ev_rel,
                            )
                        )
    return diags


def _is_unresolved_visual_mismatch(item: Any) -> bool:
    if isinstance(item, dict):
        status = str(item.get("status") or "").strip().upper()
        if status == "RESOLVED":
            return False
        if status == "WAIVED" and str(item.get("reason") or "").strip():
            return False
    return True


def _snapshot_control_key(ctrl: dict[str, Any]) -> str:
    """Return a stable canonical matching key for a DOM snapshot control entry."""
    for k in ("id", "control_id", "data_testid", "test_id", "binds_query_param", "name", "label"):
        val = str(ctrl.get(k) or "").strip()
        if val:
            return val
    return ""


def _load_dom_snapshot_controls(root: Path, rel_path: str, ev_rel: str, sev: Severity) -> tuple[dict[str, dict[str, Any]] | None, list[Diagnostic]]:
    """Safely load a DOM snapshot JSON and index visible controls by canonical key."""
    diags: list[Diagnostic] = []
    try:
        target, norm_rel = paths.safe_resolve_under(root, rel_path)
    except ProjectRootError as exc:
        return None, [Diagnostic("VISUAL_DOM_SNAPSHOT_UNSAFE", sev, f"Unsafe DOM snapshot path {rel_path!r}: {exc}", path=ev_rel)]
    if not target.is_file():
        return None, [Diagnostic("VISUAL_DOM_SNAPSHOT_MISSING", sev, f"Missing DOM snapshot file {norm_rel!r}.", path=ev_rel)]
    try:
        doc = json.loads(target.read_text(encoding="utf-8"))
    except Exception as exc:
        return None, [Diagnostic("VISUAL_DOM_SNAPSHOT_PARSE", sev, f"Corrupt DOM snapshot {norm_rel!r}: {exc}", path=norm_rel)]
    raw_ctrls = doc.get("controls") if isinstance(doc, dict) else (doc if isinstance(doc, list) else None)
    if not isinstance(raw_ctrls, list):
        return None, [Diagnostic("VISUAL_DOM_SNAPSHOT_FORMAT", sev, f"DOM snapshot {norm_rel!r} must contain a controls[] list.", path=norm_rel)]
    indexed: dict[str, dict[str, Any]] = {}
    for entry in raw_ctrls:
        if not isinstance(entry, dict):
            continue
        if entry.get("visible") is False:
            continue
        key = _snapshot_control_key(entry)
        if key:
            indexed[key] = entry
    return indexed, diags


def _find_matching_snapshot_ctrl(ctrl: dict[str, Any], snap_map: dict[str, dict[str, Any]]) -> dict[str, Any] | None:
    """Match an IR control or prototype control against an app DOM snapshot map using fallback keys."""
    for field in ("id", "control_id", "dom_marker", "data_testid", "test_id", "binds_query_param", "name", "label"):
        raw = str(ctrl.get(field) or "").strip()
        if not raw:
            continue
        attr_m = re.match(r"""^[\w:-]+\s*=\s*["']([^"']+)["']$""", raw)
        key = attr_m.group(1).strip() if attr_m else raw
        if key in snap_map:
            return snap_map[key]
    for candidate in snap_map.values():
        c_keys = {
            str(candidate.get(f) or "").strip()
            for f in ("id", "control_id", "data_testid", "test_id", "binds_query_param", "name", "label")
            if str(candidate.get(f) or "").strip()
        }
        r_keys = {
            str(ctrl.get(f) or "").strip()
            for f in ("id", "control_id", "data_testid", "test_id", "binds_query_param", "name", "label")
            if str(ctrl.get(f) or "").strip()
        }
        dm = str(ctrl.get("dom_marker") or "").strip()
        if dm:
            attr_m = re.match(r"""^[\w:-]+\s*=\s*["']([^"']+)["']$""", dm)
            r_keys.add(attr_m.group(1).strip() if attr_m else dm)
        if c_keys & r_keys:
            return candidate
    return None


_HTML_VOID_TAGS = frozenset({"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"})
_ARIA_CONTROL_ROLES = frozenset({"combobox", "listbox", "checkbox", "radio", "switch", "tab"})
_SCRIPT_HTML_CONTROL_RE = re.compile(
    r"""<(select|input|textarea|button)\b([^>]*)>""",
    re.I,
)
_HTML_ATTR_RE = re.compile(r"""([\w:-]+)\s*=\s*(?:"([^"]*)"|'([^']*)')""")


class _PrototypeControlExtractor(HTMLParser):
    """Pure-stdlib HTML interactive control extractor for Stage 06 prototype slices."""

    def __init__(self, anchor: str = "") -> None:
        super().__init__(convert_charrefs=True)
        self.anchor = anchor.strip()
        self.in_anchor = not bool(self.anchor)
        self.anchor_depth = 0
        self.in_ignored_tag = ""
        self.script_chunks: list[str] = []
        self.controls: list[dict[str, Any]] = []
        self._grouped_inputs: set[tuple[str, str]] = set()
        self._current_select: dict[str, Any] | None = None
        self._in_option = False
        self._option_buf: list[str] = []

    def _record_control(self, tag: str, attrs: dict[str, str]) -> None:
        if tag == "input":
            itype = attrs.get("type", "text").strip().lower()
            if itype == "hidden":
                return
            name = attrs.get("name", "").strip()
            if itype in ("radio", "checkbox") and name:
                gkey = (itype, name)
                if gkey in self._grouped_inputs:
                    return
                self._grouped_inputs.add(gkey)
            key = attrs.get("data-testid") or attrs.get("id") or name or attrs.get("aria-label") or attrs.get("placeholder") or itype
            self.controls.append({"tag": tag, "type": itype, "key": key})
            return
        if tag == "select":
            key = attrs.get("data-testid") or attrs.get("id") or attrs.get("name") or attrs.get("aria-label") or "select"
            ctrl: dict[str, Any] = {"tag": tag, "key": key, "options": []}
            self.controls.append(ctrl)
            self._current_select = ctrl
            return
        if tag in ("textarea", "button"):
            key = attrs.get("data-testid") or attrs.get("id") or attrs.get("name") or attrs.get("aria-label") or attrs.get("placeholder") or tag
            self.controls.append({"tag": tag, "key": key})
            return
        role = attrs.get("role", "").strip().lower()
        testid = attrs.get("data-testid", "").strip()
        if testid or role in _ARIA_CONTROL_ROLES:
            self.controls.append({"tag": tag, "key": testid or attrs.get("id") or attrs.get("aria-label") or role})

    def handle_starttag(self, tag: str, attrs_list: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        attrs = {k.lower(): (v or "") for k, v in attrs_list}
        if not self.in_anchor:
            if attrs.get("id", "").strip() == self.anchor:
                self.in_anchor = True
                self.anchor_depth = 1
            else:
                if t == "script":
                    self.in_ignored_tag = "script"
                elif t == "style":
                    self.in_ignored_tag = "style"
                return
        elif self.anchor:
            if t not in _HTML_VOID_TAGS:
                self.anchor_depth += 1

        if t in ("script", "style"):
            self.in_ignored_tag = t
            return
        if self.in_ignored_tag:
            return
        if t == "option" and self._current_select is not None:
            self._in_option = True
            self._option_buf = []
            return
        self._record_control(t, attrs)

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if self.in_ignored_tag == t:
            self.in_ignored_tag = ""
            return
        if self.in_anchor:
            if t == "option" and self._in_option:
                self._in_option = False
                label = "".join(self._option_buf).strip()
                if label and self._current_select is not None:
                    self._current_select["options"].append(label)
            elif t == "select":
                self._current_select = None
            if self.anchor and t not in _HTML_VOID_TAGS:
                self.anchor_depth -= 1
                if self.anchor_depth <= 0:
                    self.in_anchor = False
                    self.anchor_depth = 0

    def handle_data(self, data: str) -> None:
        if self.in_ignored_tag == "script":
            self.script_chunks.append(data)
            return
        if self._in_option:
            self._option_buf.append(data)


def _extract_prototype_html_controls(
    root: Path,
    page: dict[str, Any],
    design_ref: str,
) -> tuple[str, list[dict[str, Any]]]:
    """Extract interactive/filter controls from a local Stage 06 HTML prototype (pure stdlib)."""
    ref = str(page.get("prototype_ref") or design_ref or "").strip()
    if not ref or ir_store.is_external_design_ref(ref):
        return "", []
    path_part, _, anchor = ref.partition("#")
    path_part = path_part.split("?", 1)[0].strip()
    if not path_part:
        return "", []
    try:
        target, norm_rel = paths.safe_resolve_under(root, path_part)
    except ProjectRootError:
        return "", []
    if not target.is_file() or target.suffix.lower() not in (".html", ".htm"):
        return "", []
    html_text = target.read_text(encoding="utf-8", errors="replace")
    parser = _PrototypeControlExtractor(anchor=anchor)
    try:
        parser.feed(html_text)
        parser.close()
    except Exception:
        return norm_rel, []
    if parser.controls:
        return norm_rel, parser.controls
    # Fallback for JS-rendered per-page HTML prototypes (e.g. template literals inside <script>)
    if not anchor and parser.script_chunks:
        script_src = "\n".join(parser.script_chunks)
        script_ctrls: list[dict[str, Any]] = []
        grouped: set[tuple[str, str]] = set()
        for m in _SCRIPT_HTML_CONTROL_RE.finditer(script_src):
            tag = m.group(1).lower()
            attrs = {am.group(1).lower(): (am.group(2) if am.group(2) is not None else am.group(3)) for am in _HTML_ATTR_RE.finditer(m.group(2))}
            if tag == "input":
                itype = attrs.get("type", "text").strip().lower()
                if itype == "hidden":
                    continue
                name = attrs.get("name", "").strip()
                if itype in ("radio", "checkbox") and name:
                    if (itype, name) in grouped:
                        continue
                    grouped.add((itype, name))
            key = attrs.get("data-testid") or attrs.get("id") or attrs.get("name") or attrs.get("aria-label") or tag
            script_ctrls.append({"tag": tag, "key": key})
        return norm_rel, script_ctrls
    return norm_rel, []


@register_gate("visual-advisory", description="Stage 09 prototype fidelity check (strict on full track, advisory otherwise)")
def gate_visual_advisory(ctx: RunContext) -> list[Diagnostic]:
    assert ctx.change_id
    strict = ctx.track == "full"
    fail_sev = Severity.ERROR if strict else Severity.WARN
    rel = f"changes/{ctx.change_id}/evidence/visual-check.json"
    vis_file = ctx.root / rel
    if not vis_file.is_file():
        if strict:
            return [
                Diagnostic(
                    "VISUAL_CHECK_MISSING",
                    Severity.ERROR,
                    "Full track frontend UI Change requires changes/<change-id>/evidence/visual-check.json covering every PAGE-00N.",
                    path=rel,
                    fix_hint=(
                        "Compare every declared PAGE-00N against design_source.reference and write visual-check.json "
                        "with overall_verdict='PASS' and checked_pages[]."
                    ),
                )
            ]
        return [
            Diagnostic(
                "VISUAL_ADVISORY_MISSING",
                Severity.INFO,
                "Optional visual token/layout diff not supplied; visual sign-off will happen in Stage 10.",
            )
        ]
    try:
        doc = json.loads(vis_file.read_text(encoding="utf-8"))
    except Exception as exc:
        return [Diagnostic("VISUAL_ADVISORY_PARSE", fail_sev, str(exc), path=rel)]
    if not isinstance(doc, dict):
        return [
            Diagnostic(
                "VISUAL_CHECK_FORMAT",
                fail_sev,
                "visual-check.json must be a JSON object.",
                path=rel,
            )
        ]

    diags: list[Diagnostic] = []
    if strict:
        diags.extend(ir_store.validate_change_design_source(ctx.root, ctx.change_id, required=True))
    expected_pages: list[str] = []
    ch_doc: dict[str, Any] = {}
    ir_path = ir_store.change_ir_path(ctx.root, ctx.change_id)
    if ir_path.is_file():
        try:
            loaded_ch = json.loads(ir_path.read_text(encoding="utf-8"))
            if isinstance(loaded_ch, dict):
                ch_doc = loaded_ch
                expected_pages = sorted(
                    {str(p["id"]).strip() for p in (ch_doc.get("pages") or []) if isinstance(p, dict) and p.get("id")}
                )
        except Exception as exc:
            diags.append(
                Diagnostic(
                    "VISUAL_IR_PARSE",
                    fail_sev,
                    f"Corrupt Change IR JSON while checking visual fidelity: {exc}",
                    path=f".digoo/ir/changes/{ctx.change_id}.json",
                )
            )
            ch_doc = {}
            expected_pages = []

    pages_by_id = {
        str(p["id"]).strip(): p
        for p in (ch_doc.get("pages") or [])
        if isinstance(p, dict) and p.get("id")
    }
    ds_doc = ch_doc.get("design_source") if isinstance(ch_doc.get("design_source"), dict) else {}
    design_ref = str(ds_doc.get("reference") or "").strip()
    approved_ux_refs: set[str] = set()
    for uxd in ch_doc.get("ux_deviations") or []:
        if isinstance(uxd, dict) and str(uxd.get("approved_by") or "").strip():
            for ref_k in ("control_id", "prototype_ref"):
                val = str(uxd.get(ref_k) or "").strip()
                if val:
                    approved_ux_refs.add(val)

    raw_checked = doc.get("checked_pages")
    covered_pages: set[str] = set()
    page_unresolved = 0
    if raw_checked is not None:
        if not isinstance(raw_checked, list):
            diags.append(
                Diagnostic("VISUAL_CHECK_FORMAT", fail_sev, "checked_pages must be a list.", path=rel)
            )
        else:
            for item in raw_checked:
                if not isinstance(item, dict):
                    continue
                pid = str(item.get("page_id") or "").strip()
                if pid:
                    covered_pages.add(pid)
                p_verdict = str(item.get("verdict") or "").strip().upper()
                if p_verdict and p_verdict != "PASS":
                    diags.append(
                        Diagnostic(
                            "VISUAL_CHECK_PAGE_FAILED",
                            fail_sev,
                            f"Page {pid or '?'} visual check verdict is {p_verdict!r} (expected 'PASS').",
                            path=rel,
                        )
                    )
                for mm in item.get("mismatches") or []:
                    if _is_unresolved_visual_mismatch(mm):
                        page_unresolved += 1

                # Machine-verifiable control inventory & DOM snapshot diff (eliminates prose-only PASS)
                ir_page = pages_by_id.get(pid, {})
                ir_controls = [c for c in (ir_page.get("controls") or []) if isinstance(c, dict) and c.get("id")]
                app_snap_rel = str(item.get("dom_snapshot_path") or "").strip()
                proto_snap_rel = str(item.get("prototype_dom_snapshot_path") or "").strip()
                app_snap: dict[str, dict[str, Any]] | None = None
                proto_snap: dict[str, dict[str, Any]] | None = None
                if app_snap_rel:
                    app_snap, s_diags = _load_dom_snapshot_controls(ctx.root, app_snap_rel, rel, fail_sev)
                    diags.extend(s_diags)
                if proto_snap_rel:
                    proto_snap, p_diags = _load_dom_snapshot_controls(ctx.root, proto_snap_rel, rel, fail_sev)
                    diags.extend(p_diags)

                if proto_snap is not None and app_snap is not None:
                    for pkey, pctrl in sorted(proto_snap.items()):
                        if pkey in approved_ux_refs:
                            continue
                        matched = _find_matching_snapshot_ctrl(pctrl, app_snap)
                        if matched is None:
                            diags.append(
                                Diagnostic(
                                    "VISUAL_DOM_CONTROL_MISSING",
                                    fail_sev,
                                    f"Page {pid}: prototype DOM snapshot control {pkey!r} is missing (or hidden) in app DOM snapshot {app_snap_rel!r}.",
                                    path=rel,
                                    fix_hint="Implement the missing control or record an approved ux_deviations[] entry.",
                                )
                            )
                        elif isinstance(pctrl.get("options"), list) and isinstance(matched.get("options"), list):
                            p_opts = [str(x).strip() for x in pctrl["options"] if str(x).strip()]
                            a_opts = {str(x).strip() for x in matched["options"] if str(x).strip()}
                            miss_opts = [o for o in p_opts if o not in a_opts]
                            if miss_opts:
                                diags.append(
                                    Diagnostic(
                                        "VISUAL_DOM_OPTIONS_MISSING",
                                        fail_sev,
                                        f"Page {pid}: control {pkey!r} is missing option(s) in app DOM snapshot: {', '.join(miss_opts)}.",
                                        path=rel,
                                    )
                                )

                raw_ctrl_checks = item.get("controls")
                waived_ctrl_ids: set[str] = set()
                if raw_ctrl_checks is not None and isinstance(raw_ctrl_checks, list):
                    checked_ctrl_by_id = {
                        str(cc.get("control_id") or cc.get("id") or "").strip(): cc
                        for cc in raw_ctrl_checks
                        if isinstance(cc, dict) and str(cc.get("control_id") or cc.get("id") or "").strip()
                    }
                    for cc in raw_ctrl_checks:
                        if not isinstance(cc, dict):
                            continue
                        cc_id = str(cc.get("control_id") or cc.get("id") or "?").strip()
                        cc_st = str(cc.get("status") or "").strip().upper()
                        if cc_st == "MISSING":
                            diags.append(
                                Diagnostic(
                                    "VISUAL_CONTROL_MISSING",
                                    fail_sev,
                                    f"Page {pid} control {cc_id!r} reported status='MISSING' in visual-check.json.",
                                    path=rel,
                                )
                            )
                        elif cc_st == "WAIVED":
                            if not str(cc.get("reason") or "").strip():
                                diags.append(
                                    Diagnostic(
                                        "VISUAL_CONTROL_MISSING",
                                        fail_sev,
                                        f"Page {pid} control {cc_id!r} is WAIVED without a reason.",
                                        path=rel,
                                    )
                                )
                            else:
                                waived_ctrl_ids.add(cc_id)
                    if ir_controls:
                        for irc in ir_controls:
                            irc_id = str(irc["id"]).strip()
                            if irc_id in approved_ux_refs or str(irc.get("prototype_ref") or "").strip() in approved_ux_refs:
                                continue
                            if irc_id not in checked_ctrl_by_id:
                                diags.append(
                                    Diagnostic(
                                        "VISUAL_CONTROL_MISSING",
                                        fail_sev,
                                        f"Page {pid} visual-check.json controls[] omits declared IR control {irc_id!r} ({irc.get('label')}).",
                                        path=rel,
                                    )
                                )
                if app_snap is not None and ir_controls:
                    for irc in ir_controls:
                        irc_id = str(irc["id"]).strip()
                        if (
                            irc_id in approved_ux_refs
                            or irc_id in waived_ctrl_ids
                            or str(irc.get("prototype_ref") or "").strip() in approved_ux_refs
                        ):
                            continue
                        if _find_matching_snapshot_ctrl(irc, app_snap) is None:
                            diags.append(
                                Diagnostic(
                                    "VISUAL_DOM_CONTROL_MISSING",
                                    fail_sev,
                                    f"Page {pid}: declared IR control {irc_id!r} ({irc.get('label')}) is missing in app DOM snapshot {app_snap_rel!r}.",
                                    path=rel,
                                )
                            )
                elif strict and ir_controls and (raw_ctrl_checks is None or (isinstance(raw_ctrl_checks, list) and not raw_ctrl_checks)):
                    diags.append(
                        Diagnostic(
                            "VISUAL_CONTROL_INVENTORY_MISSING",
                            Severity.ERROR,
                            f"Page {pid} declares {len(ir_controls)} control(s) in Change IR; full-track visual-check.json must supply checked_pages[].controls[] or dom_snapshot_path.",
                            path=rel,
                            fix_hint="Record per-control verification in checked_pages[].controls[] or attach Playwright dom_snapshot_path (+ optional prototype_dom_snapshot_path).",
                        )
                    )
                elif strict and not ir_controls and not app_snap_rel and (
                    raw_ctrl_checks is None or (isinstance(raw_ctrl_checks, list) and not raw_ctrl_checks)
                ):
                    proto_rel, proto_html_ctrls = _extract_prototype_html_controls(ctx.root, ir_page, design_ref)
                    if proto_html_ctrls:
                        diags.append(
                            Diagnostic(
                                "VISUAL_CONTROL_INVENTORY_MISSING",
                                Severity.ERROR,
                                f"Page {pid} prototype HTML ({proto_rel}) contains {len(proto_html_ctrls)} interactive control(s), but visual-check.json provides neither checked_pages[].controls[] nor dom_snapshot_path.",
                                path=rel,
                                fix_hint="Verify controls against the prototype via checked_pages[].controls[] or Playwright dom_snapshot_path (+ prototype_dom_snapshot_path); prose-only PASS is forbidden.",
                            )
                        )

    if expected_pages and (strict or raw_checked is not None):
        missing_pages = [pid for pid in expected_pages if pid not in covered_pages]
        if missing_pages:
            diags.append(
                Diagnostic(
                    "VISUAL_CHECK_PAGE_MISSING",
                    fail_sev,
                    f"visual-check.json is missing checked_pages entries for: {', '.join(missing_pages)}.",
                    path=rel,
                    fix_hint="Verify every PAGE-00N against the prototype and add it to checked_pages[].",
                )
            )

    overall_raw = doc.get("overall_verdict")
    if strict:
        overall = str(overall_raw or "").strip().upper()
        if overall != "PASS":
            diags.append(
                Diagnostic(
                    "VISUAL_CHECK_FAILED",
                    Severity.ERROR,
                    f"visual-check.json overall_verdict must be 'PASS' on full track (got {overall_raw!r}).",
                    path=rel,
                )
            )
    elif overall_raw is not None and str(overall_raw).strip().upper() != "PASS":
        diags.append(
            Diagnostic(
                "VISUAL_CHECK_FAILED",
                Severity.WARN,
                f"visual-check.json overall_verdict is {overall_raw!r}.",
                path=rel,
            )
        )

    top_unresolved = sum(1 for mm in (doc.get("mismatches") or []) if _is_unresolved_visual_mismatch(mm))
    total_unresolved = top_unresolved + page_unresolved
    if total_unresolved:
        diags.append(
            Diagnostic(
                "VISUAL_CHECK_DRIFT" if strict else "VISUAL_ADVISORY_DRIFT",
                fail_sev,
                f"{total_unresolved} unresolved prototype/layout difference(s) found in visual-check.json.",
                path=rel,
            )
        )

    # P2: Browser replay evidence validation (`interactive_checks[]`)
    replay_required = bool(ch_doc.get("browser_replay_required", False)) or bool(
        load_quality_gates_meta(ctx.root)["browser_replay_required"]
    )
    replay_sev = Severity.ERROR if (strict or replay_required) else Severity.WARN
    raw_interactive = doc.get("interactive_checks")
    if replay_required and (not isinstance(raw_interactive, list) or not raw_interactive):
        diags.append(
            Diagnostic(
                "VISUAL_REPLAY_MISSING",
                Severity.ERROR,
                "browser_replay_required=true requires interactive_checks[] in visual-check.json with DOM/network replay evidence.",
                path=rel,
                fix_hint="Run Playwright/browser replay and record interactive_checks: [{journey_id, observed_dom_state, network_calls, trace_path/screenshot_path, verdict}].",
            )
        )
    elif isinstance(raw_interactive, list):
        journeys_map = {
            str(j["id"]).strip(): j
            for j in (ch_doc.get("user_journeys") or [])
            if isinstance(j, dict) and j.get("id")
        }
        action_map = {
            str(a["id"]).strip(): a
            for a in (ch_doc.get("ui_actions") or [])
            if isinstance(a, dict) and a.get("id")
        }
        covered_jrns: set[str] = set()

        def _is_ordered_subseq(expected: list[str], actual: list[str]) -> bool:
            it = iter(actual)
            return all(item in it for item in expected)

        for idx, ic in enumerate(raw_interactive, start=1):
            if not isinstance(ic, dict):
                continue
            jid = str(ic.get("journey_id") or "").strip()
            label = jid or str(ic.get("page_id") or f"interactive[{idx}]")
            if jid:
                covered_jrns.add(jid)
            if str(ic.get("verdict") or "").strip().upper() != "PASS":
                diags.append(
                    Diagnostic(
                        "VISUAL_REPLAY_FAILED",
                        replay_sev,
                        f"Browser replay check {label!r} verdict is {ic.get('verdict')!r} (expected 'PASS').",
                        path=rel,
                    )
                )
            for art_key in ("trace_path", "screenshot_path"):
                ap = str(ic.get(art_key) or "").strip()
                if ap and not (ctx.root / ap).is_file():
                    diags.append(
                        Diagnostic(
                            "VISUAL_REPLAY_ARTIFACT_MISSING",
                            replay_sev,
                            f"Browser replay check {label!r} references missing {art_key} {ap!r}.",
                            path=rel,
                        )
                    )
            if jid and jid in journeys_map:
                jdoc = journeys_map[jid]
                exp_state = str(jdoc.get("expected_terminal_state") or "").strip()
                obs_state = str(ic.get("observed_dom_state") or "").strip()
                if exp_state and exp_state.lower() not in obs_state.lower():
                    diags.append(
                        Diagnostic(
                            "VISUAL_REPLAY_STATE_MISMATCH",
                            replay_sev,
                            f"Browser replay {jid!r} observed_dom_state={obs_state!r} does not satisfy expected_terminal_state={exp_state!r}.",
                            path=rel,
                        )
                    )
                exp_calls: list[str] = []
                for step in jdoc.get("steps") or []:
                    if not isinstance(step, dict):
                        continue
                    if step.get("expected_api_calls"):
                        exp_calls.extend(str(x).strip() for x in step["expected_api_calls"] if str(x).strip())
                    else:
                        aid = str(step.get("trigger_action_id") or "").strip()
                        if aid in action_map:
                            exp_calls.extend(ir_store.action_operations(action_map[aid]))
                net_calls = [str(x).strip() for x in (ic.get("network_calls") or []) if str(x).strip()]
                if exp_calls and not _is_ordered_subseq(exp_calls, net_calls):
                    diags.append(
                        Diagnostic(
                            "VISUAL_REPLAY_API_MISMATCH",
                            replay_sev,
                            f"Browser replay {jid!r} network_calls={net_calls} do not contain expected ordered API sequence {exp_calls}.",
                            path=rel,
                        )
                    )
        if replay_required:
            crit_missing = [
                jid
                for jid, jdoc in journeys_map.items()
                if bool(jdoc.get("critical")) and jid not in covered_jrns
            ]
            if crit_missing:
                diags.append(
                    Diagnostic(
                        "VISUAL_REPLAY_JOURNEY_MISSING",
                        Severity.ERROR,
                        f"visual-check.json interactive_checks[] is missing critical journey(s): {', '.join(sorted(crit_missing))}.",
                        path=rel,
                    )
                )
    return diags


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

    # Cross-verify Stage 09 independent-verification.json verdict == PASS and live diff hash (fail closed if missing/drifted)
    iv_path = ctx.root / f"changes/{ctx.change_id}/evidence/independent-verification.json"
    iv_doc: dict[str, Any] = {}
    if not iv_path.is_file():
        diags.append(
            Diagnostic(
                "ACCEPTANCE_IV_MISSING",
                Severity.ERROR,
                f"Missing Stage 09 evidence: changes/{ctx.change_id}/evidence/independent-verification.json",
                path=str(iv_path.relative_to(ctx.root).as_posix()),
            )
        )
    else:
        try:
            loaded_iv = json.loads(iv_path.read_text(encoding="utf-8"))
            if isinstance(loaded_iv, dict):
                iv_doc = loaded_iv
            if str(iv_doc.get("verdict") or "").upper() != "PASS":
                diags.append(
                    Diagnostic("ACCEPTANCE_IV_NOT_PASS", Severity.ERROR, "Stage 09 independent-verification.json verdict is not PASS", path=str(iv_path.relative_to(ctx.root).as_posix()))
                )
        except Exception as exc:
            diags.append(Diagnostic("ACCEPTANCE_IV_PARSE", Severity.ERROR, str(exc)))

    if iv_doc:
        live = compute_diff_snapshot(
            ctx.root,
            changed_files=ctx.options.get("changed_files"),
            base_ref=ctx.options.get("base_ref"),
            change_id=ctx.change_id,
        )
        iv_hash = str(iv_doc.get("diff_sha256") or "").strip()
        if live["changed_files"]:
            if not iv_hash:
                diags.append(
                    Diagnostic(
                        "ACCEPTANCE_DIFF_HASH_MISSING",
                        Severity.ERROR,
                        "Stage 09 independent-verification.json is missing diff_sha256 while code files have changed; cannot prove Stage 10 accepts the verified code.",
                        path=str(iv_path.relative_to(ctx.root).as_posix()),
                        fix_hint=f"Re-run Stage 09 verification on current code and pin diff_sha256 for {ctx.change_id}.",
                    )
                )
            elif iv_hash != live["diff_sha256"]:
                diags.append(
                    Diagnostic(
                        "ACCEPTANCE_DIFF_DRIFT",
                        Severity.ERROR,
                        f"Live code diff_sha256 ({live['diff_sha256'][:12]}) does not match Stage 09 independent-verification.json ({iv_hash[:12]}).",
                        path=str(iv_path.relative_to(ctx.root).as_posix()),
                        fix_hint="Re-run Stage 09 independent verification after code edits before accepting in Stage 10.",
                    )
                )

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

    # Mandatory ## Baseline Write-Back section + real baseline state/hash verification when Change impacts baseline
    ir_path = ir_store.change_ir_path(ctx.root, ctx.change_id)
    if ir_path.is_file():
        try:
            ch = json.loads(ir_path.read_text(encoding="utf-8"))
            cls = str((ch.get("baseline_impact") or {}).get("classification") or "NO_IMPACT").upper()
            if cls != "NO_IMPACT":
                if not re.search(r"^##\s+(?:Baseline\s+Write-Back|基线回写)\b", text, re.M | re.I):
                    diags.append(
                        Diagnostic(
                            "ACCEPTANCE_NO_WRITEBACK",
                            Severity.ERROR,
                            f"baseline_impact is {cls}; acceptance.md requires a `## Baseline Write-Back` (or `## 基线回写`) section.",
                            path=rel,
                        )
                    )
                if state_store.has_state(ctx.root):
                    proj = state_store.load_project_state(ctx.root)
                    bl = proj.get("baseline") or {}
                    bl_status = str(bl.get("status") or "").upper()
                    if bl_status in ("UNDER_AMENDMENT", "REOPENED"):
                        diags.append(
                            Diagnostic(
                                "ACCEPTANCE_BASELINE_NOT_FROZEN",
                                Severity.ERROR,
                                f"Project baseline is still {bl_status!r}; complete `digoo workflow amend-baseline finish` before Stage 10 acceptance.",
                                path=".digoo/state/project.json",
                            )
                        )
                    elif bl_status == "FROZEN":
                        history = [
                            h
                            for h in (bl.get("amendments_history") or [])
                            if isinstance(h, dict) and str(h.get("change_id") or "") == ctx.change_id
                        ]
                        updated = any(
                            (
                                bool(str(h.get("semantic_sha256") or "").strip())
                                and bool(str(h.get("prev_semantic_sha256") or "").strip())
                                and str(h.get("semantic_sha256") or "").strip()
                                != str(h.get("prev_semantic_sha256") or "").strip()
                            )
                            or (
                                not str(h.get("semantic_sha256") or "").strip()
                                and bool(str(h.get("manifest_sha256") or "").strip())
                                and str(h.get("manifest_sha256") or "").strip()
                                != str(h.get("prev_manifest_sha256") or "").strip()
                            )
                            for h in history
                        )
                        if not updated:
                            diags.append(
                                Diagnostic(
                                    "ACCEPTANCE_BASELINE_NOT_UPDATED",
                                    Severity.ERROR,
                                    f"baseline_impact is {cls}, but no completed baseline amendment for {ctx.change_id!r} updated manifest_sha256.",
                                    path=".digoo/state/project.json",
                                    fix_hint="Run `digoo workflow amend-baseline start` -> apply baseline updates -> `amend-baseline finish`.",
                                )
                            )
        except Exception as exc:
            diags.append(
                Diagnostic(
                    "ACCEPTANCE_IR_PARSE",
                    Severity.ERROR,
                    f"Corrupt Change IR while checking baseline_impact: {exc}",
                    path=f".digoo/ir/changes/{ctx.change_id}.json",
                )
            )

    return diags
