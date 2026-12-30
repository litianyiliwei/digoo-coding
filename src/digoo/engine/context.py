"""Precision stage context bundler — zero full-spec bloat, on-demand IR ID slicing."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from digoo.analyzers.openapi import extract_operation_query_specs, find_openapi_file
from digoo.engine import conditions
from digoo.gates.verify import REAL_ENV_MODES, validate_verification_env
from digoo.spec import load_workflow_spec
from digoo.storage import ir_store, state_store

PROTOTYPE_MONOLITH_MAX_BYTES = 30_000
PROTOTYPE_MONOLITH_MAX_LINES = 500


def _requirements_preflight_warning(
    doc: dict[str, Any] | None,
    *,
    stage_label: str,
    target_rel: str,
    allow_na_hint: str,
) -> str | None:
    """Return a preflight warning when user requirements communication or competitor research is incomplete."""
    missing_parts: list[str] = []
    disc_errs = ir_store.validate_requirements_discovery(
        doc.get("requirements_discovery") if isinstance(doc, dict) else None,
        rel=target_rel,
        required=True,
    )
    if disc_errs:
        missing_parts.append(
            "(1) first check for any existing organized requirements or business materials (PRDs, docs, notes, tickets, "
            "or user-provided files) and record reviewed sources in `requirements_discovery.existing_materials[]`; "
            "then communicate with the user to confirm documented facts and clarify only gaps, ambiguities, conflicts, "
            "scope/non-goals, edge cases, target platforms, and acceptance criteria, recording `requirements_discovery` "
            "with `status='CONFIRMED'`, `summary`, and `questions_asked[]` (question + user answer)"
        )
    res_errs = ir_store.validate_competitor_research(
        doc.get("competitor_research") if isinstance(doc, dict) else None,
        rel=target_rel,
        required=True,
    )
    if res_errs:
        missing_parts.append(
            "(2) research similar/competitor products (verified reference URLs/docs, strengths, gaps, takeaways) "
            f"and record `competitor_research` with `status='COMPLETED'` and `products[]` ({allow_na_hint})"
        )
    if not missing_parts:
        return None
    return (
        f"{stage_label} requires completing discovery before finalizing {target_rel}: "
        + "; ".join(missing_parts)
        + "."
    )


def build_stage_context(
    root: Path,
    stage_token: str,
    *,
    change_id: str | None = None,
    extract_ids: list[str] | None = None,
    page_id: str | None = None,
    journey_id: str | None = None,
) -> dict[str, Any]:
    """Return a minimal, structured context bundle for an AI agent entering `stage_token`."""
    base = Path(root).resolve()
    spec = load_workflow_spec()
    stage = spec.resolve_stage(stage_token)
    has_frontend_ui = ir_store.change_has_frontend_ui(base, change_id) if change_id else False

    proj = state_store.load_project_state(base) if state_store.has_state(base) else {}
    track_id = str(proj.get("track") or "full")
    if change_id and state_store.change_state_path(base, change_id).is_file():
        cdoc = state_store.load_change_state(base, change_id)
        track_id = str(cdoc.get("track") or track_id)

    cond_flags = conditions.resolve_flags(base, change_id, has_frontend_ui=has_frontend_ui)
    inputs = []
    for inp in stage.inputs:
        if inp.tracks and track_id not in inp.tracks:
            continue
        if inp.when and not conditions.is_active(inp.when, cond_flags):
            continue
        if inp.source == "external":
            inputs.append(
                {
                    "path": inp.path,
                    "required": inp.required,
                    "source": inp.source,
                    "when": inp.when,
                    "exists": None,
                    "description": inp.description,
                }
            )
            continue
        cand_paths = [spec.expand_path(inp.path, change_id)] + [
            spec.expand_path(a, change_id) for a in inp.alt_paths
        ]
        def _path_exists(rel_path: str) -> bool:
            target = base / rel_path
            return target.is_dir() if rel_path.endswith("/") else target.is_file()

        resolved_path = next((p for p in cand_paths if _path_exists(p)), cand_paths[0])
        inputs.append(
            {
                "path": resolved_path,
                "required": inp.required,
                "source": inp.source,
                "when": inp.when,
                "exists": _path_exists(resolved_path),
            }
        )
    outputs = [
        {
            "path": spec.expand_path(a.path, change_id),
            "required": a.required,
            "volatile": a.volatile,
            "ir_backed": a.ir_backed,
            "when": a.when,
            "description": a.description,
        }
        for a in stage.artifacts
        if conditions.is_active(a.when, cond_flags)
    ]
    gates = [
        {"id": g.gate_id, "when": g.when, "advisory": g.advisory}
        for g in stage.gates
        if conditions.is_active(g.when, cond_flags)
    ]

    bundle: dict[str, Any] = {
        "stage_id": stage.id,
        "code": stage.code,
        "title": stage.title,
        "scope": stage.scope,
        "role_skill": stage.role_skill,
        "track": track_id,
        "change_id": change_id,
        "independent_session_required": stage.independent_session_required,
        "human_approval_required": stage.human_approval_required,
        "risk_level": stage.risk_level,
        "inputs": inputs,
        "outputs": outputs,
        "gates": gates,
        "guidance": list(stage.guidance),
    }
    if stage.scope == "change" and change_id:
        bundle["has_frontend_ui"] = has_frontend_ui
        bundle["has_api"] = ir_store.change_has_api(base, change_id)

    ds: dict[str, Any] | None = None
    pages_summary: list[dict[str, Any]] = []
    cidoc: dict[str, Any] | None = None
    scope_page_ids: set[str] | None = None
    scope_action_ids: set[str] | None = None
    if change_id and has_frontend_ui and ir_store.change_ir_path(base, change_id).is_file():
        try:
            loaded_ci = json.loads(ir_store.change_ir_path(base, change_id).read_text(encoding="utf-8"))
            cidoc = loaded_ci if isinstance(loaded_ci, dict) else None
            raw_ds = (cidoc or {}).get("design_source")
            if isinstance(raw_ds, dict):
                ds = raw_ds

            if page_id and page_id.strip():
                scope_page_ids = {page_id.strip()}
            if journey_id and journey_id.strip() and cidoc:
                jid = journey_id.strip()
                jdoc = next(
                    (
                        j
                        for j in (cidoc.get("user_journeys") or [])
                        if isinstance(j, dict) and str(j.get("id") or "").strip() == jid
                    ),
                    None,
                )
                if jdoc is not None:
                    j_pages: set[str] = set()
                    j_actions: set[str] = set()
                    if str(jdoc.get("entry_page") or "").strip():
                        j_pages.add(str(jdoc["entry_page"]).strip())
                    for st in jdoc.get("steps") or []:
                        if isinstance(st, dict):
                            if str(st.get("page_id") or "").strip():
                                j_pages.add(str(st["page_id"]).strip())
                            if str(st.get("trigger_action_id") or "").strip():
                                j_actions.add(str(st["trigger_action_id"]).strip())
                    scope_page_ids = (scope_page_ids | j_pages) if scope_page_ids is not None else j_pages
                    scope_action_ids = j_actions
                else:
                    # Unknown journey_id still keeps scope empty so caller sees no accidental full dump
                    scope_page_ids = scope_page_ids if scope_page_ids is not None else set()

            oa_query_specs: dict[str, dict[str, dict[str, Any]]] = {}
            oa_path = find_openapi_file(base, change_id)
            if oa_path is not None:
                oa_query_specs = extract_operation_query_specs(oa_path)

            all_actions = [a for a in ((cidoc or {}).get("ui_actions") or []) if isinstance(a, dict)]
            actions_by_page: dict[str, list[dict[str, Any]]] = {}
            for a in all_actions:
                ap = str(a.get("page_id") or "").strip()
                if ap:
                    actions_by_page.setdefault(ap, []).append(a)

            for p in (cidoc or {}).get("pages") or []:
                if not isinstance(p, dict) or not p.get("id"):
                    continue
                pid = str(p["id"]).strip()
                if scope_page_ids is not None and pid not in scope_page_ids:
                    continue
                entry: dict[str, Any] = {"id": pid}
                for k in (
                    "route",
                    "component_path",
                    "title",
                    "prototype_ref",
                    "layout_regions",
                    "states",
                    "tokens_ref",
                    "non_ui_params",
                ):
                    if p.get(k):
                        entry[k] = p[k]
                if isinstance(p.get("controls"), list) and p["controls"]:
                    entry["controls"] = [c for c in p["controls"] if isinstance(c, dict)]
                # Surface compact business query params (+ enum/style/explode) for this page's API ops
                page_qparams: dict[str, dict[str, Any]] = {}
                for a in actions_by_page.get(pid, []):
                    if ir_store.action_has_fixed_params(a):
                        continue
                    for op_id in ir_store.action_operations(a):
                        for pname, pspec in (oa_query_specs.get(op_id) or {}).items():
                            if pspec.get("envelope"):
                                continue
                            merged = dict(pspec)
                            merged.setdefault("operation_id", op_id)
                            page_qparams.setdefault(pname, merged)
                if page_qparams:
                    entry["api_query_params"] = page_qparams
                pages_summary.append(entry)
        except Exception as exc:
            ds = None
            pages_summary = []
            bundle.setdefault("context_warnings", []).append(
                f"Failed to parse Change IR .digoo/ir/changes/{change_id}.json while building context: {exc}"
            )

    if stage.code in ("07", "08", "09") and has_frontend_ui:
        if ds:
            bundle["design_source"] = ds
        if pages_summary or scope_page_ids is not None:
            bundle["pages"] = pages_summary
        if scope_page_ids is not None and cidoc is not None:
            scoped_acts: list[dict[str, Any]] = []
            for a in cidoc.get("ui_actions") or []:
                if not isinstance(a, dict):
                    continue
                ap = str(a.get("page_id") or "").strip()
                aid = str(a.get("id") or "").strip()
                is_lifecycle = str(a.get("element_type") or "").strip().lower() == "lifecycle"
                if ap in scope_page_ids and (scope_action_ids is None or is_lifecycle or aid in scope_action_ids):
                    scoped_acts.append(a)
            bundle["scoped_ui_actions"] = scoped_acts
            if page_id and page_id.strip():
                bundle["scope_page_id"] = page_id.strip()
            if journey_id and journey_id.strip():
                bundle["scope_journey_id"] = journey_id.strip()

    if stage.code in ("08", "09") and has_frontend_ui:
        default_proto = spec.expand_path("changes/<change-id>/design/prototype.html", change_id)
        default_proto_dir = spec.expand_path("changes/<change-id>/design/prototype/", change_id)
        if ds:
            ref = str(ds.get("reference") or "").strip()
            if ref:
                if ir_store.is_external_design_ref(ref):
                    inputs[:] = [
                        item
                        for item in inputs
                        if not (item.get("path") in (default_proto, default_proto_dir) and not item.get("exists"))
                    ]
                    inputs.append(
                        {
                            "path": ref,
                            "required": True,
                            "source": "external",
                            "when": "has_frontend_ui",
                            "exists": None,
                            "description": "Stage 06 authoritative UI prototype reference",
                        }
                    )
                else:
                    local_path = ref.split("#", 1)[0].split("?", 1)[0]
                    target = base / local_path
                    exists_local = target.is_dir() if local_path.endswith("/") else target.is_file()
                    matched = next((item for item in inputs if item.get("path") == local_path), None)
                    desc = (
                        f"Stage 06 authoritative UI prototype ({ref})"
                        if ref != local_path
                        else "Stage 06 authoritative UI prototype"
                    )
                    if matched is not None:
                        matched["required"] = True
                        matched["exists"] = exists_local
                        matched["description"] = desc
                    else:
                        inputs.append(
                            {
                                "path": local_path,
                                "required": True,
                                "source": "design_source",
                                "when": "has_frontend_ui",
                                "exists": exists_local,
                                "description": desc,
                            }
                        )
                    # Hide unused optional single/multi-file placeholder entries that do not exist on disk
                    inputs[:] = [
                        item
                        for item in inputs
                        if not (
                            item.get("path") in (default_proto, default_proto_dir)
                            and item.get("path") != local_path
                            and not item.get("exists")
                        )
                    ]

        # Surface unique per-page local prototype HTML files (e.g. design/prototype/PAGE-003-upload.html)
        seen_paths = {str(item.get("path") or "") for item in inputs}
        scoped_proto_files: list[str] = []
        for p in pages_summary:
            pref = str(p.get("prototype_ref") or "").strip()
            if not pref or ir_store.is_external_design_ref(pref):
                continue
            p_local = pref.split("#", 1)[0].split("?", 1)[0]
            if not p_local:
                continue
            if p_local not in scoped_proto_files:
                scoped_proto_files.append(p_local)
            if p_local in seen_paths:
                continue
            seen_paths.add(p_local)
            inputs.append(
                {
                    "path": p_local,
                    "required": True,
                    "source": "page_prototype",
                    "when": "has_frontend_ui",
                    "exists": (base / p_local).is_file(),
                    "description": f"Stage 06 prototype HTML for {p['id']}",
                }
            )

        # Avoid keeping a giant monolithic prototype file as a top-level required input when every
        # scoped page already points to its own per-page HTML slice.
        if scope_page_ids is not None and pages_summary and scoped_proto_files:
            ds_local = ""
            if ds and str(ds.get("reference") or "").strip() and not ir_store.is_external_design_ref(str(ds["reference"])):
                ds_local = str(ds["reference"]).split("#", 1)[0].split("?", 1)[0]
            if ds_local and ds_local not in scoped_proto_files:
                inputs[:] = [
                    item
                    for item in inputs
                    if not (item.get("path") == ds_local and item.get("source") in ("design_source", "workflow"))
                    and not (item.get("path") in (default_proto, default_proto_dir) and item.get("path") not in scoped_proto_files)
                ]

        # Warn on oversized single-file local prototype HTML so agents don't ingest 260KB templates raw
        ctx_warnings: list[str] = list(bundle.get("context_warnings") or [])
        checked_proto: set[str] = set()
        for item in inputs:
            if item.get("source") == "external":
                continue
            ipath = str(item.get("path") or "")
            if not ipath.lower().endswith(".html") or not item.get("exists") or ipath in checked_proto:
                continue
            checked_proto.add(ipath)
            full_p = base / ipath
            try:
                size_bytes = full_p.stat().st_size
                if size_bytes > PROTOTYPE_MONOLITH_MAX_BYTES:
                    ctx_warnings.append(
                        f"Prototype {ipath} is large ({size_bytes} bytes > {PROTOTYPE_MONOLITH_MAX_BYTES} bytes). "
                        "Do NOT load the full file into Stage 08/09 context: use pages[].controls[], api_query_params, "
                        "and split per-page slices under design/prototype/PAGE-00N.html (or query with --page-id / --journey-id)."
                    )
                else:
                    line_count = sum(1 for _ in full_p.open("r", encoding="utf-8", errors="replace"))
                    if line_count > PROTOTYPE_MONOLITH_MAX_LINES:
                        ctx_warnings.append(
                            f"Prototype {ipath} has {line_count} lines (> {PROTOTYPE_MONOLITH_MAX_LINES}). "
                            "Prefer per-page HTML slices and --page-id / --journey-id context scoping."
                        )
            except OSError:
                continue
        if ctx_warnings:
            bundle["context_warnings"] = ctx_warnings

    if stage.code == "02":
        dom_path = ir_store.domain_ir_path(base)
        dom_doc: dict[str, Any] | None = None
        if dom_path.is_file():
            try:
                loaded = json.loads(dom_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    dom_doc = loaded
            except Exception:
                dom_doc = None
        warn = _requirements_preflight_warning(
            dom_doc,
            stage_label="Stage 02",
            target_rel=ir_store.IR_DOMAIN_REL,
            allow_na_hint="or `status='NOT_APPLICABLE'` with an explicit `reason` when truly no comparable product exists",
        )
        if warn:
            bundle["preflight_warning"] = warn

    if stage.code == "03":
        mpath = base / "docs" / "architecture" / "baseline-manifest.json"
        mdoc: dict[str, Any] | None = None
        if mpath.is_file():
            try:
                loaded = json.loads(mpath.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    mdoc = loaded
            except Exception:
                mdoc = None
        dm_errs = ir_store.validate_development_mode(
            mdoc.get("development_mode") if isinstance(mdoc, dict) else None,
            rel="docs/architecture/baseline-manifest.json",
            required=True,
        )
        ts_errs = ir_store.validate_tech_stack_selection(
            mdoc.get("tech_stack_selection") if isinstance(mdoc, dict) else None,
            rel="docs/architecture/baseline-manifest.json",
            required=True,
        )
        ext_errs = ir_store.validate_external_interfaces_review(
            mdoc.get("external_interfaces_review") if isinstance(mdoc, dict) else None,
            rel="docs/architecture/baseline-manifest.json",
            required=True,
            allow_defer=True,
        )
        s03_warnings: list[str] = []
        if dm_errs:
            s03_warnings.append(
                "ask the user whether this project is greenfield (`greenfield`) or built on existing code (`existing`) "
                "and record `development_mode` in baseline-manifest.json (`mode`, `status='CONFIRMED'`, `summary`, "
                "`questions_asked[]`); if `mode='existing'`, inspect and understand the existing codebase FIRST and record "
                "`codebase_understanding` (`status='COMPLETED'`, `reviewed_paths[]`, `summary`)"
            )
        if ts_errs:
            s03_warnings.append(
                "align on technology stack selection with the user before freezing baseline-manifest.json: "
                "first inspect existing repo manifests and docs/project/toolchain-report.md "
                "(record in `tech_stack_selection.existing_stack[]`), then discuss undecided stack choices and "
                "trade-offs and record `tech_stack_selection` (`status='CONFIRMED'`, `summary`, `choices[]`, `questions_asked[]`)"
            )
        if ext_errs:
            s03_warnings.append(
                "confirm external/third-party interface materials with the user (check existing docs/SDKs/configs first) "
                "and record `external_interfaces_review` in baseline-manifest.json (`status='CONFIRMED'` with "
                "`materials[]` & `questions_asked[]`, `status='NONE'` with `reason`, or `status='DEFERRED_TO_STAGE_07'` with `reason`)"
            )
        if s03_warnings:
            bundle["preflight_warning"] = "Stage 03 requires: " + "; AND ".join(s03_warnings) + "."

    if stage.code == "05" and change_id:
        ch_path = ir_store.change_ir_path(base, change_id)
        ch_doc: dict[str, Any] | None = None
        if ch_path.is_file():
            try:
                loaded = json.loads(ch_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    ch_doc = loaded
            except Exception:
                ch_doc = None
        warn = _requirements_preflight_warning(
            ch_doc,
            stage_label="Stage 05",
            target_rel=f"{ir_store.IR_CHANGES_DIR_REL}/{change_id}.json",
            allow_na_hint="or `status='NOT_APPLICABLE'` with an explicit `reason` for internal/technical-only Changes",
        )
        if warn:
            bundle["preflight_warning"] = warn

    if stage.code == "06" and has_frontend_ui:
        cid_hint = change_id or "<change-id>"
        mode = str((ds or {}).get("mode") or "").strip().lower().replace("_", "-")
        ref = str((ds or {}).get("reference") or "").strip()
        if mode not in ir_store.PROTOTYPE_SOURCES:
            bundle["preflight_warning"] = (
                "Stage 06 requires confirming prototype source and reference with the user before auditing: "
                "(1) ask whether the prototype is user-provided (`user-provided`) or generated (`generated`); "
                "(2) if generated, continue asking whether to use an MCP tool (`mcp`, and which MCP server) "
                "or HTML generation (`html`); "
                "(3) confirm the concrete prototype `reference` (local path, URL, or design frame ID). "
                f"Record the answer via `digoo workflow set-design-source --change-id {cid_hint} "
                "--mode <user-provided|generated> [--generator <mcp|html> [--mcp-server <name>]] "
                "--reference <path-or-uri>`."
            )
        elif mode == "generated" and str((ds or {}).get("generator") or "").strip().lower().replace("_", "-") not in ir_store.PROTOTYPE_GENERATORS:
            bundle["preflight_warning"] = (
                "Prototype mode is `generated` but generator is UNCONFIRMED. "
                "Ask the user whether to generate the prototype using an MCP tool (`mcp`, and which MCP server) "
                "or HTML generation (`html`), then run "
                f"`digoo workflow set-design-source --change-id {cid_hint} --mode generated "
                "--generator <mcp|html> [--mcp-server <name>] --reference <path-or-uri>`."
            )
        elif (
            mode == "generated"
            and str((ds or {}).get("generator") or "").strip().lower().replace("_", "-") == "mcp"
            and not str((ds or {}).get("mcp_server") or "").strip()
        ):
            bundle["preflight_warning"] = (
                "Prototype generator is `mcp` but `mcp_server` is UNCONFIRMED. "
                "Ask the user which MCP server/tool to use, then run "
                f"`digoo workflow set-design-source --change-id {cid_hint} --mode generated "
                "--generator mcp --mcp-server <name> --reference <path-or-uri>`."
            )
        elif not ref:
            bundle["preflight_warning"] = (
                "Prototype `design_source.reference` is UNCONFIRMED. "
                "Provide the existing local prototype file path, URL, or design frame ID via "
                f"`digoo workflow set-design-source --change-id {cid_hint} --mode {mode} "
                "--reference <path-or-uri>` (plus --generator/--mcp-server when mode=generated)."
            )
        else:
            pcr_raw = cidoc.get("prototype_consistency_review") if isinstance(cidoc, dict) else None
            pcr_errs = ir_store.validate_prototype_consistency_review(
                pcr_raw,
                rel=f"{ir_store.IR_CHANGES_DIR_REL}/{cid_hint}.json",
                root=base,
                change_id=change_id,
                design_source=ds,
                pages=cidoc.get("pages") if isinstance(cidoc, dict) and isinstance(cidoc.get("pages"), list) else None,
                required=True,
            )
            if pcr_errs:
                open_ids: list[str] = []
                if isinstance(pcr_raw, dict) and isinstance(pcr_raw.get("discrepancies"), list):
                    for idx, item in enumerate(pcr_raw["discrepancies"], start=1):
                        if not isinstance(item, dict):
                            continue
                        st_val = str(item.get("status") or "").strip().upper()
                        ans_val = str(item.get("user_answer") or item.get("answer") or "").strip()
                        if st_val != "RESOLVED" or not ans_val:
                            open_ids.append(str(item.get("id") or f"#{idx}"))
                open_hint = f" Unresolved discrepancy item(s): {', '.join(open_ids)}." if open_ids else ""
                bundle["preflight_warning"] = (
                    "Stage 06 prototype-vs-requirements reconciliation is INCOMPLETE before closing Stage 06:"
                    f"{open_hint} Compare the finished prototype against Stage 05 Change IR/proposal.md and Stage 02 "
                    "domain requirements; for EVERY discrepancy found, confirm it ONE BY ONE with the user (never "
                    "guess, waive, or defer to Stage 07/08), modify the prototype and/or requirements "
                    "(`UPDATE_PROTOTYPE`, `UPDATE_REQUIREMENTS` + `digoo ir render`, or `UPDATE_BOTH`), re-verify "
                    "until completely consistent, and record `prototype_consistency_review` (`status='CONSISTENT'`, "
                    "`checked_against[]`, `summary`, `discrepancies[]` with every item `status='RESOLVED'`) in "
                    f"`{ir_store.IR_CHANGES_DIR_REL}/{cid_hint}.json`."
                )

    if stage.code == "07" and change_id:
        ch_path = ir_store.change_ir_path(base, change_id)
        ch_doc: dict[str, Any] | None = None
        if ch_path.is_file():
            try:
                loaded = json.loads(ch_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    ch_doc = loaded
            except Exception:
                ch_doc = None
        baseline = ir_store.load_baseline_manifest(base)
        b_ext_status = (
            str(((baseline or {}).get("external_interfaces_review") or {}).get("status") or "").strip().upper()
            if isinstance(baseline, dict)
            else ""
        )
        has_ch_ext = bool(isinstance(ch_doc, dict) and ch_doc.get("external_interfaces"))
        need_s07_ext_check = has_ch_ext or b_ext_status == "DEFERRED_TO_STAGE_07"
        s07_warnings: list[str] = []
        dm_errs = ir_store.validate_development_mode(
            ch_doc.get("development_mode") if isinstance(ch_doc, dict) else None,
            rel=f"{ir_store.IR_CHANGES_DIR_REL}/{change_id}.json",
            required=True,
        )
        if dm_errs:
            s07_warnings.append(
                "ask the user whether this Change is greenfield (`greenfield`) or built on existing code (`existing`) "
                "and record `development_mode` in Change IR (`mode`, `status='CONFIRMED'`, `summary`, "
                "`questions_asked[]`); if `mode='existing'`, inspect and understand the relevant existing code FIRST "
                "and record `codebase_understanding` (`status='COMPLETED'`, `reviewed_paths[]`, `summary`)"
            )
        if need_s07_ext_check:
            ch_ext_errs = ir_store.validate_external_interfaces_review(
                ch_doc.get("external_interfaces_review") if isinstance(ch_doc, dict) else None,
                rel=f"{ir_store.IR_CHANGES_DIR_REL}/{change_id}.json",
                required=True,
                allow_defer=False,
            )
            if ch_ext_errs:
                s07_warnings.append(
                    "confirm external/third-party interface materials with the user "
                    "(first check existing interface docs/SDKs/configs and record `existing_materials[]`), "
                    "then record `external_interfaces_review` in Change IR "
                    "(`status='CONFIRMED'` with `summary`, `materials[]`, and `questions_asked[]`; "
                    "or `status='NONE'` with explicit `reason` if this Change has no external integrations)"
                )
        if s07_warnings:
            bundle["preflight_warning"] = "Stage 07 requires: " + "; AND ".join(s07_warnings) + "."

    if stage.code == "09" and change_id and track_id in ("full", "standard"):
        iv_path = base / "changes" / change_id / "evidence" / "independent-verification.json"
        iv_doc: dict[str, Any] = {}
        if iv_path.is_file():
            try:
                loaded_iv = json.loads(iv_path.read_text(encoding="utf-8"))
                if isinstance(loaded_iv, dict):
                    iv_doc = loaded_iv
            except Exception:
                iv_doc = {}
        ch_path = ir_store.change_ir_path(base, change_id)
        ext_ifaces: list[dict[str, Any]] = []
        if ch_path.is_file():
            try:
                loaded_ch = json.loads(ch_path.read_text(encoding="utf-8"))
                if isinstance(loaded_ch, dict):
                    ext_ifaces = [e for e in (loaded_ch.get("external_interfaces") or []) if isinstance(e, dict)]
            except Exception:
                ext_ifaces = []
        if validate_verification_env(
            iv_doc,
            track=track_id,
            rel=f"changes/{change_id}/evidence/independent-verification.json",
            external_interfaces=ext_ifaces,
        ):
            modes_str = "|".join(sorted(REAL_ENV_MODES))
            ext_ids = [
                f"{e.get('id')} ({e.get('provider')})" if e.get("provider") else str(e.get("id"))
                for e in ext_ifaces
                if e.get("id")
            ]
            ext_hint = (
                f" plus `external_interface_checks[]` covering declared `external_interfaces[]` ({', '.join(ext_ids)})"
                if ext_ids
                else ""
            )
            bundle["preflight_warning"] = (
                "Stage 09 requires real-environment verification (NO stub/mock/fake/in-memory verification, "
                "NO `NOT_APPLICABLE` bypass on `full`/`standard`): run against a real environment (and re-run "
                "`smoke_cmd`/`e2e_cmd` when configured in `quality-gates.json`) and record `verification_env` "
                f"(`mode`: `{modes_str}`, `used_stubs: false`, concrete `target`, optional `verified_services[]`{ext_hint}) "
                f"in `changes/{change_id}/evidence/independent-verification.json`. "
                "If any external configuration is missing (URLs, sandbox credentials/env vars, test accounts, callbacks), "
                "STOP immediately, communicate the missing items to the user, and ask the user to provide them — "
                "never guess values, never fall back to stubs/mocks, and never record raw secrets in evidence JSON. "
                "Also check existing fixtures/seed scripts first; if real-environment test data is missing (sample IDs, "
                "account/role refs, upload files, sandbox parameters, or cleanup/isolation rules), ask the user to provide "
                "desensitized test data (optional `test_data_status` / `test_data_sources[]`)."
            )

    if extract_ids:
        bundle["ir_slice"] = ir_store.query_ir_by_ids(base, extract_ids, change_id=change_id)

    # Inject active Governance IR context (lessons, blocking/open questions, HARD constraints)
    gov = ir_store.load_governance_ir(base)
    if gov:
        active_lessons = [
            les
            for les in (gov.get("lessons") or [])
            if isinstance(les, dict) and str(les.get("stage") or "*") in ("*", stage.code, stage.id)
        ]
        open_qs = [
            oq
            for oq in (gov.get("open_questions") or [])
            if isinstance(oq, dict) and str(oq.get("status") or "OPEN").upper() == "OPEN"
        ]
        hard_cons = [
            c
            for c in (gov.get("constraints") or [])
            if isinstance(c, dict) and bool(c.get("frozen", True)) and str(c.get("level") or "HARD").upper() == "HARD"
        ]
        gov_ctx: dict[str, Any] = {}
        if stage.code in ("04", "05", "07", "08") and active_lessons:
            gov_ctx["lessons"] = active_lessons
        if stage.code in ("02", "03", "05", "07") and open_qs:
            gov_ctx["open_questions"] = open_qs
        if stage.code in ("05", "07", "08", "09", "10") and hard_cons:
            gov_ctx["hard_constraints"] = hard_cons
        if gov_ctx:
            bundle["governance"] = gov_ctx

    return bundle


def format_stage_context_text(bundle: dict[str, Any]) -> str:
    lines = [
        f"STAGE={bundle['stage_id']} ({bundle['title']})",
        f"SCOPE={bundle['scope']} TRACK={bundle['track']} SKILL={bundle['role_skill']}"
        + (f" CHANGE={bundle['change_id']}" if bundle.get("change_id") else ""),
    ]
    if "has_frontend_ui" in bundle:
        api_part = f" API={str(bundle['has_api']).lower()}" if "has_api" in bundle else ""
        lines.append(f"FRONTEND_UI={str(bundle['has_frontend_ui']).lower()}{api_part}")
    if bundle.get("design_source"):
        ds = bundle["design_source"]
        ds_parts = [str(ds.get("mode") or "")]
        if ds.get("generator"):
            ds_parts.append(str(ds["generator"]))
        if ds.get("mcp_server"):
            ds_parts.append(f"mcp={ds['mcp_server']}")
        if ds.get("reference"):
            ds_parts.append(f"ref={ds['reference']}")
        lines.append(f"DESIGN_SOURCE={' '.join(p for p in ds_parts if p)}")
    if bundle.get("pages"):
        page_ids = [str(p.get("id") or "") for p in bundle["pages"] if p.get("id")]
        if page_ids:
            lines.append(f"PAGES={', '.join(page_ids)}")
        ctrl_total = sum(len(p.get("controls") or []) for p in bundle["pages"] if isinstance(p, dict))
        qp_total = sum(len(p.get("api_query_params") or {}) for p in bundle["pages"] if isinstance(p, dict))
        if ctrl_total or qp_total:
            lines.append(f"UI_INVENTORY controls={ctrl_total} api_query_params={qp_total}")
            for p in bundle["pages"]:
                if not isinstance(p, dict):
                    continue
                pid = str(p.get("id") or "")
                ctrls = p.get("controls") or []
                qps = p.get("api_query_params") or {}
                if ctrls:
                    labels = ", ".join(
                        f"{c.get('id')}:{c.get('label')}" + (f"({c.get('binds_query_param')})" if c.get("binds_query_param") else "")
                        for c in ctrls
                        if isinstance(c, dict)
                    )
                    lines.append(f"  CONTROLS[{pid}]: {labels}")
                if qps:
                    qp_desc = ", ".join(
                        f"{k}" + (f"[{','.join(str(x) for x in (v.get('enum') or v.get('items_enum') or []))}]" if (v.get("enum") or v.get("items_enum")) else "")
                        for k, v in sorted(qps.items())
                        if isinstance(v, dict)
                    )
                    lines.append(f"  QUERY_PARAMS[{pid}]: {qp_desc}")
    if bundle.get("context_warnings"):
        for w in bundle["context_warnings"]:
            lines.append(f"CONTEXT_WARNING={w}")
    if bundle.get("preflight_warning"):
        lines.append(f"PREFLIGHT_WARNING={bundle['preflight_warning']}")
    lines.append("INPUTS:")
    for item in bundle["inputs"]:
        if item.get("source") == "external":
            mark = "external"
        else:
            mark = "present" if item["exists"] else "missing"
        lines.append(f"  - [{mark}] {item['path']}")
    lines.append("OUTPUTS:")
    for item in bundle["outputs"]:
        req = "required" if item["required"] else "optional"
        cond = f" when={item['when']}" if item["when"] else ""
        lines.append(f"  - [{req}{cond}] {item['path']}: {item['description']}")
    lines.append("GATES:")
    for g in bundle["gates"]:
        tag = "advisory" if g["advisory"] else "hard"
        cond = f" when={g['when']}" if g["when"] else ""
        lines.append(f"  - [{tag}{cond}] {g['id']}")
    lines.append("GUIDANCE:")
    for tip in bundle["guidance"]:
        lines.append(f"  - {tip}")
    if bundle.get("governance"):
        g = bundle["governance"]
        lines.append(
            f"GOVERNANCE: lessons={len(g.get('lessons') or [])}, "
            f"open_questions={len(g.get('open_questions') or [])}, "
            f"hard_constraints={len(g.get('hard_constraints') or [])}"
        )
    if bundle.get("ir_slice"):
        sl = bundle["ir_slice"]
        lines.append(f"IR_SLICE matched={len(sl['matched'])} missing={sl['missing']}")
    return "\n".join(lines) + "\n"
