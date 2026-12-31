"""Precision stage context bundler — zero full-spec bloat, full-stack task slicing, and stage projection."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from digoo.analyzers.openapi import (
    extract_all_operation_summaries,
    extract_operation_query_specs,
    find_openapi_file,
    load_openapi_doc,
    slice_openapi_operation,
)
from digoo.engine import conditions
from digoo.gates.verify import (
    REAL_ENV_MODES,
    _has_quality_gates_waiver,
    collect_passed_report_tests,
    load_quality_gates_meta,
    matches_tc_id,
    receipt_path,
    validate_verification_env,
)
from digoo.spec import load_workflow_spec
from digoo.storage import exceptions_store, ir_store, state_store

PROTOTYPE_MONOLITH_MAX_BYTES = 30_000
PROTOTYPE_MONOLITH_MAX_LINES = 500
LARGE_INPUT_WARN_BYTES = 30_000


def _load_json_safe(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
        return loaded if isinstance(loaded, dict) else None
    except Exception:
        return None


def _requirements_preflight(
    doc: dict[str, Any] | None,
    *,
    stage_label: str,
    target_rel: str,
    allow_na_hint: str,
) -> tuple[list[dict[str, str]], str | None]:
    """Return `(preflight_checklist, concise_delta_warning)` for Stage 02 / Stage 05."""
    disc_errs = ir_store.validate_requirements_discovery(
        doc.get("requirements_discovery") if isinstance(doc, dict) else None,
        rel=target_rel,
        required=True,
    )
    res_errs = ir_store.validate_competitor_research(
        doc.get("competitor_research") if isinstance(doc, dict) else None,
        rel=target_rel,
        required=True,
    )
    checklist = [
        {
            "id": "requirements_discovery",
            "status": "PENDING" if disc_errs else "DONE",
            "action": "Inspect existing docs into `requirements_discovery.existing_materials[]`, clarify gaps with user, set `status='CONFIRMED'` + Q&A.",
        },
        {
            "id": "competitor_research",
            "status": "PENDING" if res_errs else "DONE",
            "action": f"Record `competitor_research` (`COMPLETED` + products/takeaways, {allow_na_hint}).",
        },
    ]
    missing: list[str] = []
    if disc_errs:
        missing.append(
            "(1) inspect existing docs into `requirements_discovery.existing_materials[]`, clarify gaps with user, and record `requirements_discovery` (`status='CONFIRMED'`, `summary`, `questions_asked[]`)"
        )
    if res_errs:
        missing.append(
            f"(2) record `competitor_research` (`status='COMPLETED'` + `products[]`, {allow_na_hint})"
        )
    warning = (
        f"{stage_label} pending before finalizing {target_rel}: " + "; ".join(missing) + "."
        if missing
        else None
    )
    return checklist, warning


def _extract_codebase_understanding(
    base: Path,
    cidoc: dict[str, Any] | None,
) -> dict[str, Any] | None:
    """Return compact codebase understanding from Change IR (Stage 07) or baseline (Stage 03), stripping Q&A noise."""
    for src_label, doc in (
        ("stage07", cidoc),
        ("stage03-baseline", ir_store.load_baseline_manifest(base)),
    ):
        if not isinstance(doc, dict):
            continue
        dm = doc.get("development_mode")
        if not isinstance(dm, dict):
            continue
        cu = dm.get("codebase_understanding")
        if not isinstance(cu, dict):
            continue
        compact: dict[str, Any] = {
            "source": src_label,
            "mode": str(dm.get("mode") or "existing").lower(),
        }
        if cu.get("reviewed_paths"):
            compact["reviewed_paths"] = list(cu["reviewed_paths"])
        if str(cu.get("summary") or "").strip():
            compact["summary"] = str(cu["summary"]).strip()
        for k in ("entry_points", "affected_modules", "key_findings", "constraints", "risks"):
            if cu.get(k):
                compact[k] = list(cu[k])
        if len(compact) > 2:
            return compact
    return None


def _compute_journey_progress(
    base: Path,
    change_id: str,
    cidoc: dict[str, Any],
) -> dict[str, Any] | None:
    """Compute read-only vertical journey progress for Stage 08 using protected receipts and builder evidence."""
    journeys = [j for j in (cidoc.get("user_journeys") or []) if isinstance(j, dict) and j.get("id")]
    if not journeys:
        return None
    passed_tcs: set[str] = set()
    passed_titles: list[str] = []

    rp = receipt_path(base, change_id, "08-implementation")
    rec = _load_json_safe(rp)
    if rec:
        for titles in collect_passed_report_tests(rec).values():
            passed_titles.extend(titles)

    bv = _load_json_safe(base / "changes" / change_id / "evidence" / "builder-verification.json")
    if bv:
        for item in bv.get("tc_results") or []:
            if isinstance(item, dict) and str(item.get("status") or "").upper() == "PASS" and item.get("tc_id"):
                passed_tcs.add(str(item["tc_id"]).strip())

    items: list[dict[str, Any]] = []
    next_pending: str = ""
    for j in journeys:
        jid = str(j["id"]).strip()
        v_tcs = [str(x).strip() for x in (j.get("verified_by_tc_ids") or []) if str(x).strip()]
        done = False
        if v_tcs:
            done = all(
                (tc in passed_tcs) or any(matches_tc_id(tc, title) for title in passed_titles)
                for tc in v_tcs
            )
        if not done and not next_pending:
            next_pending = jid
        items.append(
            {
                "id": jid,
                "title": str(j.get("title") or "").strip(),
                "critical": bool(j.get("critical")),
                "entry_page": str(j.get("entry_page") or "").strip(),
                "verified_by_tc_ids": v_tcs,
                "status": "PASS" if done else "PENDING",
            }
        )
    out: dict[str, Any] = {
        "done": sum(1 for x in items if x["status"] == "PASS"),
        "total": len(items),
        "items": items,
    }
    if next_pending:
        out["next_recommended_command"] = f"digoo context --stage 08 --change-id {change_id} --journey-id {next_pending}"
    return out


def _extract_external_interfaces_digest(
    cidoc: dict[str, Any],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return enriched `(external_interfaces, external_materials)` keeping doc/sandbox/env refs and zero secret values."""
    ifaces: list[dict[str, Any]] = []
    for e in cidoc.get("external_interfaces") or []:
        if not isinstance(e, dict) or not e.get("id"):
            continue
        item: dict[str, Any] = {"id": str(e["id"]).strip(), "provider": str(e.get("provider") or "").strip()}
        for k in ("contract_url", "sandbox", "verification_strategy"):
            val = str(e.get(k) or "").strip()
            if val:
                item[k] = val
        ifaces.append(item)

    materials: list[dict[str, Any]] = []
    ext_rev = cidoc.get("external_interfaces_review")
    if isinstance(ext_rev, dict):
        for m in ext_rev.get("materials") or []:
            if not isinstance(m, dict):
                continue
            mat: dict[str, Any] = {}
            for k in ("name", "reference", "auth_or_env"):
                val = str(m.get(k) or "").strip()
                if val:
                    mat[k] = val
            if mat:
                materials.append(mat)
    return ifaces, materials


def _extract_quality_commands_digest(base: Path) -> dict[str, dict[str, str]] | None:
    """Extract compact executable command map from `docs/architecture/quality-gates.json` for Stage 08 self-checks."""
    meta = load_quality_gates_meta(base)
    if not meta.get("exists"):
        return None
    cmd_keys = ("typecheck_cmd", "lint_cmd", "test_cmd", "component_test_cmd", "e2e_cmd", "smoke_cmd")
    out: dict[str, dict[str, str]] = {}
    for idx, st in enumerate(meta.get("stacks") or [], start=1):
        if not isinstance(st, dict):
            continue
        sid = str(st.get("id") or f"stack-{idx}").strip()
        cmds = {k: str(st[k]).strip() for k in cmd_keys if str(st.get(k) or "").strip()}
        if cmds:
            out[sid] = cmds
    return out or None


def _project_control_for_text(ctrl: dict[str, Any]) -> str:
    """Format a page control preserving all implementation-critical fields (`kind`, `dom_marker`, `options_enum`, param)."""
    cid = str(ctrl.get("id") or "").strip()
    label = str(ctrl.get("label") or "").strip()
    kind = str(ctrl.get("kind") or "").strip()
    head = f"{cid}:{label}" if label else cid
    if kind:
        head += f"[{kind}]"
    details: list[str] = []
    if ctrl.get("binds_query_param"):
        details.append(f"param={ctrl['binds_query_param']}")
    opts = ctrl.get("options_enum")
    if isinstance(opts, list) and opts:
        shown = [str(x) for x in opts[:12]]
        suffix = f",+{len(opts) - 12}" if len(opts) > 12 else ""
        details.append(f"enum=[{','.join(shown)}{suffix}]")
    if ctrl.get("dom_marker"):
        details.append(f"marker={ctrl['dom_marker']}")
    if ctrl.get("action_id"):
        details.append(f"action={ctrl['action_id']}")
    return f"{head}({','.join(details)})" if details else head


def _project_query_param_for_text(name: str, spec_map: dict[str, Any]) -> str:
    """Format an API query param preserving `required`, `type`, `enum`/`items_enum`, `style`, and `explode`."""
    req_mark = "*" if spec_map.get("required") else ""
    ptype = str(spec_map.get("type") or "").strip()
    type_s = f":{ptype}" if ptype else ""
    enum_vals = spec_map.get("enum") or spec_map.get("items_enum") or []
    enum_s = f"[{','.join(str(x) for x in enum_vals)}]" if enum_vals else ""
    ser_parts: list[str] = []
    if spec_map.get("style"):
        ser_parts.append(f"style={spec_map['style']}")
    if isinstance(spec_map.get("explode"), bool):
        ser_parts.append(f"explode={str(spec_map['explode']).lower()}")
    ser_s = f"({','.join(ser_parts)})" if ser_parts else ""
    return f"{name}{req_mark}{type_s}{enum_s}{ser_s}"


def _project_openapi_op_for_text(op: dict[str, Any]) -> dict[str, Any]:
    """Strip redundant flat field-name lists when full schema subsets are already present."""
    out = dict(op)
    if out.get("request_body_schema"):
        out.pop("request_body_fields", None)
    if out.get("response_2xx_schemas"):
        out.pop("response_2xx_fields", None)
    return out


def _extract_domain_flows_index(base: Path) -> list[dict[str, str]]:
    """Return compact `[{id, name}]` index of Stage 02 domain flows for guiding context (best-effort)."""
    dom = _load_json_safe(ir_store.domain_ir_path(base))
    if not dom:
        return []
    out: list[dict[str, str]] = []
    for fl in dom.get("flows") or []:
        if not isinstance(fl, dict) or not str(fl.get("id") or "").strip():
            continue
        item: dict[str, str] = {"id": str(fl["id"]).strip()}
        name = str(fl.get("name") or fl.get("title") or "").strip()
        if name:
            item["name"] = name
        out.append(item)
    return out


def _extract_domain_flow(base: Path, flow_ref: str) -> dict[str, Any] | None:
    """Return a compact Stage 02 `FLOW-xxx` summary matching `flow_ref` as guiding context."""
    target = str(flow_ref or "").strip()
    if not target:
        return None
    dom = _load_json_safe(ir_store.domain_ir_path(base))
    if not dom:
        return None
    matched = next(
        (fl for fl in (dom.get("flows") or []) if isinstance(fl, dict) and str(fl.get("id") or "").strip() == target),
        None,
    )
    if matched is None:
        return None
    flow_out: dict[str, Any] = {"id": target}
    name = str(matched.get("name") or matched.get("title") or "").strip()
    if name:
        flow_out["name"] = name
    nodes_out: list[dict[str, Any]] = []
    for node in matched.get("nodes") or []:
        if not isinstance(node, dict) or not str(node.get("id") or "").strip():
            continue
        n_item: dict[str, Any] = {"id": str(node["id"]).strip()}
        for k in ("role", "action", "next"):
            val = node.get(k)
            if val not in (None, "", []):
                n_item[k] = val
        nodes_out.append(n_item)
    if nodes_out:
        flow_out["nodes"] = nodes_out
    return flow_out


def _build_upstream_digest(
    base: Path,
    stage_code: str,
    change_id: str | None,
    cidoc: dict[str, Any] | None,
    oa_path: Path | None,
    *,
    oa_doc: dict[str, Any] | None = None,
    warnings_out: list[str] | None = None,
) -> dict[str, Any]:
    """Build a compact cross-stage handoff digest so fresh sessions cold-start without reading monolithic docs."""
    digest: dict[str, Any] = {}

    if stage_code == "03":
        dom = _load_json_safe(ir_store.domain_ir_path(base))
        if dom:
            dom_digest: dict[str, Any] = {
                "project_name": dom.get("project_name", ""),
                "target_platforms": dom.get("target_platforms") or [],
                "roles": len(dom.get("roles") or []),
                "flows": len(dom.get("flows") or []),
                "data_objects": [str(d.get("id")) for d in (dom.get("data_objects") or []) if isinstance(d, dict) and d.get("id")],
                "business_rules": len(dom.get("business_rules") or []),
            }
            flow_idx = _extract_domain_flows_index(base)
            if flow_idx:
                dom_digest["domain_flows"] = flow_idx
            digest["domain"] = dom_digest
        return digest

    if stage_code == "04":
        bm = ir_store.load_baseline_manifest(base)
        if bm:
            ts = bm.get("tech_stack_selection") if isinstance(bm.get("tech_stack_selection"), dict) else {}
            digest["baseline"] = {
                "status": bm.get("status", "DRAFT"),
                "stacks": [
                    f"{c.get('layer')}: {c.get('selection')}"
                    for c in (ts.get("choices") or [])
                    if isinstance(c, dict) and c.get("layer") and c.get("selection")
                ],
            }
        return digest

    if stage_code == "05" and change_id:
        rm = _load_json_safe(ir_store.roadmap_ir_path(base))
        if rm:
            matched = next(
                (c for c in (rm.get("changes") or []) if isinstance(c, dict) and c.get("id") == change_id),
                None,
            )
            if matched:
                digest["roadmap_entry"] = {
                    k: matched[k]
                    for k in ("id", "title", "milestone", "track", "dependencies", "has_frontend_ui", "target_platforms")
                    if k in matched
                }
        bm = ir_store.load_baseline_manifest(base)
        if bm:
            digest["baseline_status"] = bm.get("status", "DRAFT")
            xc_index = [
                {
                    "id": str(item.get("id") or "").strip(),
                    "kind": str(item.get("kind") or "").strip().lower(),
                    "policy": str(item.get("policy") or "").strip(),
                }
                for item in (bm.get("cross_cutting") or [])
                if isinstance(item, dict) and str(item.get("id") or "").strip()
            ]
            if xc_index:
                digest["cross_cutting_index"] = xc_index
        return digest

    if stage_code == "06" and cidoc:
        digest["change_summary"] = {
            "title": cidoc.get("title", ""),
            "target_platforms": cidoc.get("target_platforms") or [],
            "data_object_refs": cidoc.get("data_object_refs") or [],
            "business_rule_refs": cidoc.get("business_rule_refs") or [],
            "acceptance_criteria": [
                {"id": a.get("id"), "description": a.get("description", "")}
                for a in (cidoc.get("acceptance_criteria") or [])
                if isinstance(a, dict) and a.get("id")
            ],
        }
        return digest

    if stage_code == "07" and cidoc:
        digest["change_summary"] = {
            "title": cidoc.get("title", ""),
            "has_frontend_ui": cidoc.get("has_frontend_ui"),
            "has_api": cidoc.get("has_api"),
            "target_platforms": cidoc.get("target_platforms") or [],
            "baseline_impact": (cidoc.get("baseline_impact") or {}).get("classification", ""),
            "acceptance_criteria": [
                {"id": a.get("id"), "description": a.get("description", "")}
                for a in (cidoc.get("acceptance_criteria") or [])
                if isinstance(a, dict) and a.get("id")
            ],
        }
        pcr = cidoc.get("prototype_consistency_review")
        if isinstance(pcr, dict):
            digest["prototype_consistency"] = {
                "status": pcr.get("status", ""),
                "discrepancies_resolved": len(pcr.get("discrepancies") or []),
            }
        bm = ir_store.load_baseline_manifest(base)
        if isinstance(bm, dict):
            if isinstance(bm.get("development_mode"), dict):
                bdm = bm["development_mode"]
                digest["baseline_development_mode"] = {
                    "mode": bdm.get("mode", ""),
                    "status": bdm.get("status", ""),
                }
            ts = bm.get("tech_stack_selection") if isinstance(bm.get("tech_stack_selection"), dict) else {}
            b_stacks = [
                f"{c.get('layer')}: {c.get('selection')}"
                for c in (ts.get("choices") or [])
                if isinstance(c, dict) and c.get("layer") and c.get("selection")
            ]
            if b_stacks:
                digest["baseline_stacks"] = b_stacks
            bext = bm.get("external_interfaces_review")
            if isinstance(bext, dict) and bext.get("status"):
                bext_entry: dict[str, str] = {"status": str(bext.get("status"))}
                if str(bext.get("reason") or "").strip():
                    bext_entry["reason"] = str(bext["reason"]).strip()
                digest["baseline_external_review"] = bext_entry
        flow_idx = _extract_domain_flows_index(base)
        if flow_idx:
            digest["domain_flows"] = flow_idx
        return digest

    if stage_code == "08" and change_id and cidoc:
        # Stage 08 projection: strictly execution contract — strips Stage 05/06 historical Q&A noise!
        if cidoc.get("slice"):
            digest["slice"] = cidoc["slice"]
        cu = _extract_codebase_understanding(base, cidoc)
        if cu:
            digest["codebase_understanding"] = cu
        uxds = [
            {
                "id": u.get("id", ""),
                "prototype_ref": u.get("prototype_ref", ""),
                "original_ux": u.get("original_ux", ""),
                "proposed_ux": u.get("proposed_ux", ""),
                "reason": u.get("reason", ""),
                "approved_by": u.get("approved_by", ""),
            }
            for u in (cidoc.get("ux_deviations") or [])
            if isinstance(u, dict)
        ]
        if uxds:
            digest["ux_deviations"] = uxds
        if cidoc.get("shared_contract_impacts"):
            digest["shared_contract_impacts"] = [
                {k: s.get(k) for k in ("target", "boundary", "policy") if s.get(k)}
                for s in cidoc["shared_contract_impacts"]
                if isinstance(s, dict)
            ]
        ext_ifaces, ext_mats = _extract_external_interfaces_digest(cidoc)
        if ext_ifaces:
            digest["external_interfaces"] = ext_ifaces
        if ext_mats:
            digest["external_materials"] = ext_mats
        qcmds = _extract_quality_commands_digest(base)
        if qcmds:
            digest["quality_commands"] = qcmds
        if oa_path is not None:
            op_index = extract_all_operation_summaries(oa_path, doc=oa_doc)
            if op_index:
                digest["openapi_operations"] = op_index
        jp = _compute_journey_progress(base, change_id, cidoc)
        if jp:
            digest["journey_progress"] = jp
        return digest

    if stage_code == "09" and change_id and cidoc:
        bv = _load_json_safe(base / "changes" / change_id / "evidence" / "builder-verification.json")
        if bv:
            digest["stage08_builder"] = {
                "builder_identity": bv.get("builder_identity", ""),
                "verdict": bv.get("verdict", ""),
                "diff_sha256": str(bv.get("diff_sha256") or ""),
                "smoke_status": bv.get("smoke_status", ""),
            }
        if cidoc.get("slice"):
            digest["slice"] = cidoc["slice"]
        cu = _extract_codebase_understanding(base, cidoc)
        if cu:
            digest["codebase_understanding"] = cu
        excs, exc_sources = exceptions_store.load_all_exceptions(base, change_id, ch_doc=cidoc)
        if excs:
            pending_items: list[dict[str, Any]] = []
            rejected_count = 0
            for e in excs:
                st_u = str(e.get("status") or "").strip().upper()
                if st_u == "REJECTED":
                    rejected_count += 1
                elif st_u != "APPROVED":
                    pitem: dict[str, Any] = {
                        "id": str(e.get("id") or ""),
                        "kind": str(e.get("kind") or ""),
                    }
                    for k in ("path", "paths", "rule", "reason"):
                        if e.get(k):
                            pitem[k] = e[k]
                    pending_items.append(pitem)
            exc_summary: dict[str, Any] = {
                "total": len(excs),
                "pending_review": len(pending_items),
            }
            if rejected_count:
                exc_summary["rejected"] = rejected_count
            if pending_items:
                exc_summary["pending_items"] = pending_items[:10]
            digest["exceptions"] = exc_summary
            legacy_srcs = [s for s in exc_sources if not s.endswith("exceptions.json")]
            if legacy_srcs and warnings_out is not None:
                warnings_out.append(
                    f"Exceptions include legacy source(s): {', '.join(legacy_srcs)}; consolidate into changes/{change_id}/evidence/exceptions.json."
                )
        ext_ifaces, ext_mats = _extract_external_interfaces_digest(cidoc)
        if ext_ifaces:
            digest["external_interfaces"] = ext_ifaces
        if ext_mats:
            digest["external_materials"] = ext_mats
        jrn_objs = [j for j in (cidoc.get("user_journeys") or []) if isinstance(j, dict) and j.get("id")]
        jrns = [str(j["id"]) for j in jrn_objs]
        if jrns:
            digest["user_journeys"] = jrns
        jrn_flows = {
            str(j["id"]): str(j["flow_ref"]).strip()
            for j in jrn_objs
            if str(j.get("flow_ref") or "").strip()
        }
        if jrn_flows:
            digest["user_journey_flows"] = jrn_flows
        if oa_path is not None:
            op_index = extract_all_operation_summaries(oa_path, doc=oa_doc)
            if op_index:
                digest["openapi_operations"] = op_index
        return digest

    if stage_code == "10" and change_id and cidoc:
        iv = _load_json_safe(base / "changes" / change_id / "evidence" / "independent-verification.json")
        if iv:
            venv = iv.get("verification_env") if isinstance(iv.get("verification_env"), dict) else {}
            digest["stage09_verification"] = {
                "verdict": iv.get("verdict", ""),
                "reviewer_identity": iv.get("reviewer_identity", ""),
                "env_mode": venv.get("mode", ""),
                "env_target": venv.get("target", ""),
            }
        vis = _load_json_safe(base / "changes" / change_id / "evidence" / "visual-check.json")
        if vis:
            checked = [p for p in (vis.get("checked_pages") or []) if isinstance(p, dict)]
            vis_issues: list[dict[str, Any]] = []
            for cp in checked:
                pv = str(cp.get("verdict") or "").strip().upper()
                waived = [d for d in (cp.get("discrepancies") or []) if isinstance(d, dict)]
                if pv and pv != "PASS" or waived:
                    vis_issues.append(
                        {
                            "page_id": str(cp.get("page_id") or ""),
                            "verdict": pv or "UNKNOWN",
                            "discrepancies": len(waived),
                        }
                    )
            vis_summary: dict[str, Any] = {
                "overall_verdict": vis.get("overall_verdict", ""),
                "checked_pages": len(checked),
            }
            if vis_issues:
                vis_summary["issues"] = vis_issues
            digest["visual_check"] = vis_summary
        excs, _ = exceptions_store.load_all_exceptions(base, change_id, ch_doc=cidoc)
        if excs:
            digest["exceptions_summary"] = {
                "total": len(excs),
                "approved": sum(1 for e in excs if str(e.get("status") or "").strip().upper() == "APPROVED"),
                "rejected": sum(1 for e in excs if str(e.get("status") or "").strip().upper() == "REJECTED"),
            }
        digest["baseline_impact"] = (cidoc.get("baseline_impact") or {}).get("classification", "NO_IMPACT")
        digest["acceptance_criteria"] = [
            {"id": a.get("id"), "description": a.get("description", "")}
            for a in (cidoc.get("acceptance_criteria") or [])
            if isinstance(a, dict) and a.get("id")
        ]
        jrns_10 = [
            {
                "id": str(j["id"]),
                "title": str(j.get("title") or "").strip(),
                "entry_page": str(j.get("entry_page") or "").strip(),
                "expected_terminal_state": str(j.get("expected_terminal_state") or "").strip(),
            }
            for j in (cidoc.get("user_journeys") or [])
            if isinstance(j, dict) and j.get("id")
        ]
        if jrns_10:
            digest["user_journeys"] = jrns_10
        return digest

    return digest


def build_stage_context(
    root: Path,
    stage_token: str,
    *,
    change_id: str | None = None,
    extract_ids: list[str] | None = None,
    page_id: str | None = None,
    journey_id: str | None = None,
    op_id: str | None = None,
    ac_id: str | None = None,
) -> dict[str, Any]:
    """Return a minimal, focused context bundle for an AI agent entering `stage_token`."""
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
    inputs: list[dict[str, Any]] = []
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
                    "priority": inp.priority,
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
        entry_in: dict[str, Any] = {
            "path": resolved_path,
            "required": inp.required,
            "source": inp.source,
            "priority": inp.priority,
            "when": inp.when,
            "exists": _path_exists(resolved_path),
        }
        if inp.description:
            entry_in["description"] = inp.description
        inputs.append(entry_in)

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
        {
            "id": g.gate_id,
            "when": g.when,
            "advisory": True if (g.gate_id == "visual-advisory" and track_id != "full") else g.advisory,
        }
        for g in stage.gates
        if conditions.is_active(g.when, cond_flags)
    ]
    # Conditional & track-scoped guidance filtering (O3)
    active_guidance: list[str] = []
    for g_item in stage.guidance_items or ():
        if g_item.tracks and track_id not in g_item.tracks:
            continue
        if g_item.when and not conditions.is_active(g_item.when, cond_flags):
            continue
        active_guidance.append(g_item.text)
    if not stage.guidance_items:
        active_guidance = list(stage.guidance)

    bundle: dict[str, Any] = {
        "stage_id": stage.id,
        "code": stage.code,
        "title": stage.title,
        "scope": stage.scope,
        "role_skill": stage.role_skill,
        "track": track_id,
        "change_id": change_id,
        "independent_session_required": stage.independent_session_required,
        "session_boundary": stage.session_boundary,
        "human_approval_required": stage.human_approval_required,
        "risk_level": stage.risk_level,
        "inputs": inputs,
        "outputs": outputs,
        "gates": gates,
        "guidance": active_guidance,
    }
    if stage.scope == "change" and change_id:
        bundle["has_frontend_ui"] = has_frontend_ui
        bundle["has_api"] = ir_store.change_has_api(base, change_id)

    # Load Change IR once for ALL change-scoped stages (frontend & backend alike)
    cidoc: dict[str, Any] | None = None
    ds: dict[str, Any] | None = None
    if change_id and ir_store.change_ir_path(base, change_id).is_file():
        try:
            loaded_ci = json.loads(ir_store.change_ir_path(base, change_id).read_text(encoding="utf-8"))
            if isinstance(loaded_ci, dict):
                cidoc = loaded_ci
                raw_ds = cidoc.get("design_source")
                if isinstance(raw_ds, dict):
                    ds = raw_ds
        except Exception as exc:
            bundle.setdefault("context_warnings", []).append(
                f"Failed to parse Change IR .digoo/ir/changes/{change_id}.json while building context: {exc}"
            )

    oa_path = find_openapi_file(base, change_id) if change_id else None
    oa_doc: dict[str, Any] | None = None
    if oa_path is not None:
        try:
            oa_doc = load_openapi_doc(oa_path)
        except Exception as exc:
            bundle.setdefault("context_warnings", []).append(
                f"Failed to parse OpenAPI contract {oa_path.name}: {exc}"
            )

    # Upstream digest (S2/S3/S4/T5)
    digest_warnings: list[str] = []
    digest = _build_upstream_digest(
        base,
        stage.code,
        change_id,
        cidoc,
        oa_path,
        oa_doc=oa_doc,
        warnings_out=digest_warnings,
    )
    if digest_warnings:
        bundle.setdefault("context_warnings", []).extend(digest_warnings)
    if digest:
        bundle["upstream_digest"] = digest

    # Full-stack scoped task packet (--page-id / --journey-id / --op-id / --ac-id) for Stages 07–09 (O2 + S1)
    pages_summary: list[dict[str, Any]] = []
    scope_page_ids: set[str] | None = None
    scope_action_ids: set[str] | None = None
    scope_op_ids: set[str] = set()
    scope_ac_ids: set[str] = set()
    scope_tc_ids: set[str] = set()
    scoped_journey_doc: dict[str, Any] | None = None
    any_scope_requested = any(
        bool(x and x.strip()) for x in (page_id, journey_id, op_id, ac_id)
    )

    # Compute scope flags for governance & OpenAPI digest deduplication
    if cidoc is not None and stage.code in ("07", "08", "09"):
        all_actions = [a for a in (cidoc.get("ui_actions") or []) if isinstance(a, dict)]
        all_journeys = [j for j in (cidoc.get("user_journeys") or []) if isinstance(j, dict)]
        all_acs = [a for a in (cidoc.get("acceptance_criteria") or []) if isinstance(a, dict)]
        all_tcs = [t for t in (cidoc.get("test_cases") or []) if isinstance(t, dict)]
        action_by_id = {str(a.get("id") or "").strip(): a for a in all_actions if a.get("id")}
        known_page_ids = {str(p.get("id") or "").strip() for p in (cidoc.get("pages") or []) if isinstance(p, dict) and p.get("id")}
        known_journey_ids = {str(j.get("id") or "").strip() for j in all_journeys if j.get("id")}
        known_ac_ids = {str(a.get("id") or "").strip() for a in all_acs if a.get("id")}

        if page_id and page_id.strip():
            pid_req = page_id.strip()
            if known_page_ids and pid_req not in known_page_ids:
                raise ValueError(
                    f"Unknown page_id {pid_req!r} in Change {change_id}; available: {', '.join(sorted(known_page_ids))}"
                )
            bundle["scope_page_id"] = pid_req
            scope_page_ids = {pid_req}
            for a in all_actions:
                if str(a.get("page_id") or "").strip() == pid_req:
                    scope_op_ids.update(ir_store.action_operations(a))
                    scope_ac_ids.update(str(x).strip() for x in (a.get("ac_ids") or []) if str(x).strip())

        if journey_id and journey_id.strip():
            jid = journey_id.strip()
            bundle["scope_journey_id"] = jid
            jdoc = next((j for j in all_journeys if str(j.get("id") or "").strip() == jid), None)
            if jdoc is None and known_journey_ids:
                raise ValueError(
                    f"Unknown journey_id {jid!r} in Change {change_id}; available: {', '.join(sorted(known_journey_ids))}"
                )
            if jdoc is not None:
                scoped_journey_doc = jdoc
                j_pages: set[str] = set()
                j_actions: set[str] = set()
                if str(jdoc.get("entry_page") or "").strip():
                    j_pages.add(str(jdoc["entry_page"]).strip())
                for st in jdoc.get("steps") or []:
                    if isinstance(st, dict):
                        if str(st.get("page_id") or "").strip():
                            j_pages.add(str(st["page_id"]).strip())
                        trig = str(st.get("trigger_action_id") or "").strip()
                        if trig:
                            j_actions.add(trig)
                            if trig in action_by_id:
                                scope_op_ids.update(ir_store.action_operations(action_by_id[trig]))
                        for call in st.get("expected_api_calls") or []:
                            if str(call).strip():
                                scope_op_ids.add(str(call).strip())
                scope_ac_ids.update(str(x).strip() for x in (jdoc.get("ac_ids") or []) if str(x).strip())
                scope_tc_ids.update(str(x).strip() for x in (jdoc.get("verified_by_tc_ids") or []) if str(x).strip())
                scope_page_ids = (scope_page_ids | j_pages) if scope_page_ids is not None else j_pages
                scope_action_ids = (scope_action_ids | j_actions) if scope_action_ids is not None else j_actions
            else:
                scope_page_ids = scope_page_ids if scope_page_ids is not None else set()

        if op_id and op_id.strip():
            oid = op_id.strip()
            if oa_path is not None and slice_openapi_operation(oa_path, oid, doc=oa_doc) is None:
                avail_ops = [s["operation_id"] for s in extract_all_operation_summaries(oa_path, doc=oa_doc)]
                raise ValueError(
                    f"Unknown op_id {oid!r} in OpenAPI contract for Change {change_id}; "
                    f"available: {', '.join(avail_ops) if avail_ops else 'none'}"
                )
            elif oa_path is None:
                bundle.setdefault("context_warnings", []).append(
                    f"Scoped op_id {oid!r} requested, but no OpenAPI contract file exists for Change {change_id}."
                )
            bundle["scope_op_id"] = oid
            scope_op_ids.add(oid)
            op_actions = [a for a in all_actions if oid in ir_store.action_operations(a)]
            op_pages = {str(a.get("page_id") or "").strip() for a in op_actions if str(a.get("page_id") or "").strip()}
            op_aids = {str(a.get("id") or "").strip() for a in op_actions if str(a.get("id") or "").strip()}
            for a in op_actions:
                scope_ac_ids.update(str(x).strip() for x in (a.get("ac_ids") or []) if str(x).strip())
            for ac in all_acs:
                if oid in (ac.get("operation_ids") or []) and ac.get("id"):
                    scope_ac_ids.add(str(ac["id"]).strip())
            ui_scope_explicit = bool((page_id and page_id.strip()) or (journey_id and journey_id.strip()))
            if ui_scope_explicit:
                if op_pages:
                    scope_page_ids = (scope_page_ids | op_pages) if scope_page_ids is not None else op_pages
                if op_aids:
                    scope_action_ids = (scope_action_ids | op_aids) if scope_action_ids is not None else op_aids
            else:
                # Pure backend --op-id scope: avoid dragging all referencing frontend pages' DOM/controls
                if scope_page_ids is None:
                    scope_page_ids = set()
                if scope_action_ids is None:
                    scope_action_ids = set()
                if op_pages:
                    bundle["referenced_by_pages"] = sorted(op_pages)

        if ac_id and ac_id.strip():
            aid_req = ac_id.strip()
            if known_ac_ids and aid_req not in known_ac_ids:
                raise ValueError(
                    f"Unknown ac_id {aid_req!r} in Change {change_id}; available: {', '.join(sorted(known_ac_ids))}"
                )
            bundle["scope_ac_id"] = aid_req
            scope_ac_ids.add(aid_req)
            matched_ac = next((a for a in all_acs if str(a.get("id") or "").strip() == aid_req), None)
            if matched_ac:
                scope_op_ids.update(str(x).strip() for x in (matched_ac.get("operation_ids") or []) if str(x).strip())
                explicit_ua = {str(x).strip() for x in (matched_ac.get("ui_action_ids") or []) if str(x).strip()}
                if explicit_ua:
                    scope_action_ids = (scope_action_ids | explicit_ua) if scope_action_ids is not None else explicit_ua
            ac_actions = [a for a in all_actions if aid_req in (a.get("ac_ids") or [])]
            for a in ac_actions:
                scope_op_ids.update(ir_store.action_operations(a))
                if a.get("id"):
                    scope_action_ids = (scope_action_ids | {str(a["id"]).strip()}) if scope_action_ids is not None else {str(a["id"]).strip()}
                if a.get("page_id"):
                    scope_page_ids = (scope_page_ids | {str(a["page_id"]).strip()}) if scope_page_ids is not None else {str(a["page_id"]).strip()}

        # Build pages summary (controls, interaction_checklist, api_query_params) when frontend UI applies
        # Avoid dragging full controls dump when only `--extract-ids` was requested without page/journey/op/ac scope.
        if has_frontend_ui and not (extract_ids and not any_scope_requested):
            oa_query_specs = extract_operation_query_specs(oa_path, doc=oa_doc) if oa_path is not None else {}
            actions_by_page: dict[str, list[dict[str, Any]]] = {}
            for a in all_actions:
                ap = str(a.get("page_id") or "").strip()
                if ap:
                    actions_by_page.setdefault(ap, []).append(a)
            include_lifecycle_qp = bool((page_id and page_id.strip()) or (journey_id and journey_id.strip()))

            for p in cidoc.get("pages") or []:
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
                    controls_clean = [c for c in p["controls"] if isinstance(c, dict)]
                    entry["controls"] = controls_clean
                    checklist: list[dict[str, Any]] = []
                    for c in controls_clean:
                        exc = ir_store.extract_control_exceptions(c)
                        if exc:
                            item: dict[str, Any] = {
                                "id": str(c.get("id") or "").strip(),
                                "label": str(c.get("label") or "").strip(),
                            }
                            item.update(exc)
                            checklist.append(item)
                    if checklist:
                        entry["interaction_checklist"] = checklist
                page_qparams: dict[str, dict[str, Any]] = {}
                for a in actions_by_page.get(pid, []):
                    if ir_store.action_has_fixed_params(a):
                        continue
                    aid = str(a.get("id") or "").strip()
                    is_lc = include_lifecycle_qp and str(a.get("element_type") or "").strip().lower() == "lifecycle"
                    if scope_action_ids is not None and not is_lc and aid not in scope_action_ids:
                        continue
                    for oid in ir_store.action_operations(a):
                        for pname, pspec in (oa_query_specs.get(oid) or {}).items():
                            if pspec.get("envelope"):
                                continue
                            merged = dict(pspec)
                            merged.setdefault("operation_id", oid)
                            page_qparams.setdefault(pname, merged)
                if page_qparams:
                    entry["api_query_params"] = page_qparams
                pages_summary.append(entry)

            if ds:
                bundle["design_source"] = ds
            if pages_summary or (scope_page_ids is not None and len(scope_page_ids) > 0):
                bundle["pages"] = pages_summary

        # Populate full-stack scoped task packet fields when any scope filter is active
        if any_scope_requested:
            if scoped_journey_doc is not None:
                bundle["scoped_journey"] = scoped_journey_doc
                j_flow_ref = str(scoped_journey_doc.get("flow_ref") or "").strip()
                if j_flow_ref:
                    scoped_flow = _extract_domain_flow(base, j_flow_ref)
                    if scoped_flow is not None:
                        bundle["scoped_domain_flow"] = scoped_flow
            if cidoc.get("slice"):
                bundle["slice"] = cidoc["slice"]
                if isinstance(bundle.get("upstream_digest"), dict):
                    bundle["upstream_digest"].pop("slice", None)
            if (scope_page_ids is not None and len(scope_page_ids) > 0) or (
                scope_action_ids is not None and len(scope_action_ids) > 0
            ):
                include_lifecycle = bool((page_id and page_id.strip()) or (journey_id and journey_id.strip()))
                scoped_acts: list[dict[str, Any]] = []
                for a in all_actions:
                    ap = str(a.get("page_id") or "").strip()
                    aid = str(a.get("id") or "").strip()
                    is_lifecycle = include_lifecycle and str(a.get("element_type") or "").strip().lower() == "lifecycle"
                    if scope_page_ids is not None and ap not in scope_page_ids:
                        continue
                    if scope_action_ids is None or is_lifecycle or aid in scope_action_ids:
                        scoped_acts.append(a)
                if scoped_acts:
                    bundle["scoped_ui_actions"] = scoped_acts
                    if not (op_id and op_id.strip()) or include_lifecycle:
                        for sa in scoped_acts:
                            scope_op_ids.update(ir_store.action_operations(sa))

            # Slice OpenAPI operations for all scoped operationIds
            scoped_oa_ops: list[dict[str, Any]] = []
            scoped_field_names: set[str] = set()
            missing_scoped_ops: list[str] = []
            if oa_path is not None and scope_op_ids:
                for oid in sorted(scope_op_ids):
                    sliced_op = slice_openapi_operation(oa_path, oid, doc=oa_doc)
                    if sliced_op is not None:
                        scoped_oa_ops.append(sliced_op)
                        for p in sliced_op.get("parameters") or []:
                            if isinstance(p, dict) and p.get("name"):
                                scoped_field_names.add(str(p["name"]))
                        scoped_field_names.update(sliced_op.get("request_body_fields") or [])
                        scoped_field_names.update(sliced_op.get("response_2xx_fields") or [])
                    else:
                        missing_scoped_ops.append(oid)
            if missing_scoped_ops:
                bundle.setdefault("context_warnings", []).append(
                    f"Scoped operationId(s) not found in OpenAPI contract: {', '.join(missing_scoped_ops)}."
                )
            if scoped_oa_ops:
                bundle["scoped_openapi_operations"] = scoped_oa_ops
                # Avoid repeating the full OpenAPI operation index alongside the sliced operations
                if isinstance(bundle.get("upstream_digest"), dict):
                    bundle["upstream_digest"].pop("openapi_operations", None)

            # Collect control-bound query param names too
            for p in pages_summary:
                for c in p.get("controls") or []:
                    if isinstance(c, dict) and c.get("binds_query_param"):
                        scoped_field_names.add(str(c["binds_query_param"]).strip())

            # Filter field_mappings strictly to scoped API/UI fields (never fall back to dumping all mappings)
            all_fms = [fm for fm in (cidoc.get("field_mappings") or []) if isinstance(fm, dict)]
            if all_fms and scoped_field_names:
                matched_fms = [
                    fm
                    for fm in all_fms
                    if str(fm.get("api_field") or "").strip() in scoped_field_names
                    or str(fm.get("ui_field") or "").strip() in scoped_field_names
                ]
                if matched_fms:
                    bundle["scoped_field_mappings"] = matched_fms

            # Scoped ACs and Test Cases
            if scope_ac_ids:
                bundle["scoped_acceptance_criteria"] = [
                    ac for ac in all_acs if str(ac.get("id") or "").strip() in scope_ac_ids
                ]
            if journey_id and journey_id.strip() and scope_tc_ids and not (ac_id and ac_id.strip()):
                scoped_tcs = [
                    tc for tc in all_tcs if str(tc.get("id") or "").strip() in scope_tc_ids
                ]
            else:
                scoped_tcs = [
                    tc
                    for tc in all_tcs
                    if str(tc.get("id") or "").strip() in scope_tc_ids
                    or bool({str(x).strip() for x in (tc.get("ac_ids") or [])} & scope_ac_ids)
                ]
            if scoped_tcs:
                bundle["scoped_test_cases"] = scoped_tcs

            # Compact journey_progress under --journey-id so it doesn't re-list every unrelated journey
            if (
                journey_id
                and journey_id.strip()
                and isinstance(bundle.get("upstream_digest"), dict)
                and isinstance(bundle["upstream_digest"].get("journey_progress"), dict)
            ):
                jp_full = bundle["upstream_digest"]["journey_progress"]
                jid_cur = journey_id.strip()
                cur_item = next(
                    (it for it in (jp_full.get("items") or []) if isinstance(it, dict) and it.get("id") == jid_cur),
                    None,
                )
                jp_compact: dict[str, Any] = {
                    "done": jp_full.get("done", 0),
                    "total": jp_full.get("total", 0),
                    "items": [cur_item] if cur_item else [],
                }
                if jp_full.get("next_recommended_command"):
                    jp_compact["next_recommended_command"] = jp_full["next_recommended_command"]
                bundle["upstream_digest"]["journey_progress"] = jp_compact

            # Relevant UX deviations (filter by scoped page/prototype_ref when page scope is active)
            uxds = [u for u in (cidoc.get("ux_deviations") or []) if isinstance(u, dict)]
            if uxds:
                if scope_page_ids is not None:
                    scoped_proto_refs = {
                        str(p.get("prototype_ref") or "").split("#", 1)[0].strip()
                        for p in pages_summary
                        if p.get("prototype_ref")
                    }
                    filtered_uxds = [
                        u
                        for u in uxds
                        if (str(u.get("page_id") or "").strip() in scope_page_ids)
                        or any(
                            pid in str(u.get("prototype_ref") or "")
                            for pid in scope_page_ids
                        )
                        or (
                            bool(scoped_proto_refs)
                            and str(u.get("prototype_ref") or "").split("#", 1)[0].strip() in scoped_proto_refs
                        )
                        or (not u.get("page_id") and not u.get("prototype_ref"))
                    ]
                    if filtered_uxds:
                        bundle["scoped_ux_deviations"] = filtered_uxds
                else:
                    bundle["scoped_ux_deviations"] = uxds
                if isinstance(bundle.get("upstream_digest"), dict):
                    bundle["upstream_digest"].pop("ux_deviations", None)

            # Demote already-inlined monolithic files in inputs[] so the agent stays on the slice
            inlined_rels = {
                f"{ir_store.IR_CHANGES_DIR_REL}/{change_id}.json",
                f"changes/{change_id}/design.md",
            }
            if scoped_oa_ops and oa_path is not None:
                try:
                    inlined_rels.add(oa_path.relative_to(base).as_posix())
                except ValueError:
                    pass
            not_inlined_notes = [
                k for k in ("do_operations", "external_interfaces_review") if cidoc.get(k)
            ]
            for item in inputs:
                if str(item.get("path") or "") in inlined_rels:
                    item["inlined"] = True
                    item["priority"] = "on_demand"
                    if (
                        str(item.get("path") or "") == f"{ir_store.IR_CHANGES_DIR_REL}/{change_id}.json"
                        and not_inlined_notes
                    ):
                        item["not_inlined_fields"] = not_inlined_notes

    # Stage 06/07 prototype provenance & file pointers (so ui-reviewer & designer see design_source & HTML paths directly)
    if stage.code in ("06", "07") and has_frontend_ui:
        if ds:
            bundle["design_source"] = ds
            ref = str(ds.get("reference") or "").strip()
            if ref:
                seen_s06 = {str(item.get("path") or "") for item in inputs}
                if ir_store.is_external_design_ref(ref):
                    if ref not in seen_s06:
                        seen_s06.add(ref)
                        inputs.append(
                            {
                                "path": ref,
                                "required": True,
                                "source": "external",
                                "priority": "primary",
                                "when": "has_frontend_ui",
                                "exists": None,
                                "description": "Stage 06 prototype design_source reference",
                            }
                        )
                else:
                    local_path = ref.split("#", 1)[0].split("?", 1)[0]
                    target = base / local_path
                    if target.is_dir():
                        html_files = sorted(target.glob("*.html"))[:20]
                        if html_files:
                            for hf in html_files:
                                rel_hf = hf.relative_to(base).as_posix()
                                if rel_hf not in seen_s06:
                                    seen_s06.add(rel_hf)
                                    inputs.append(
                                        {
                                            "path": rel_hf,
                                            "required": True,
                                            "source": "design_source",
                                            "priority": "primary",
                                            "when": "has_frontend_ui",
                                            "exists": True,
                                            "description": "Stage 06 prototype HTML file",
                                        }
                                    )
                        elif local_path not in seen_s06:
                            seen_s06.add(local_path)
                            inputs.append(
                                {
                                    "path": local_path,
                                    "required": True,
                                    "source": "design_source",
                                    "priority": "primary",
                                    "when": "has_frontend_ui",
                                    "exists": True,
                                    "description": "Stage 06 prototype directory",
                                }
                            )
                    elif local_path and local_path not in seen_s06:
                        seen_s06.add(local_path)
                        inputs.append(
                            {
                                "path": local_path,
                                "required": True,
                                "source": "design_source",
                                "priority": "primary",
                                "when": "has_frontend_ui",
                                "exists": target.is_file(),
                                "description": (
                                    f"Stage 06 prototype HTML ({ref})"
                                    if ref != local_path
                                    else "Stage 06 prototype HTML"
                                ),
                            }
                        )
        if cidoc is not None:
            seen_s06 = {str(item.get("path") or "") for item in inputs}
            for p in cidoc.get("pages") or []:
                if not isinstance(p, dict):
                    continue
                pref = str(p.get("prototype_ref") or "").strip()
                if not pref or ir_store.is_external_design_ref(pref):
                    continue
                p_local = pref.split("#", 1)[0].split("?", 1)[0]
                if p_local and p_local not in seen_s06:
                    seen_s06.add(p_local)
                    inputs.append(
                        {
                            "path": p_local,
                            "required": True,
                            "source": "page_prototype",
                            "priority": "primary",
                            "when": "has_frontend_ui",
                            "exists": (base / p_local).is_file(),
                            "description": f"Stage 06 prototype HTML for {p.get('id', 'page')}",
                        }
                    )

    # Stage 08/09 prototype path resolution & per-page slicing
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
                            "priority": "primary",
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
                                "priority": "primary",
                                "when": "has_frontend_ui",
                                "exists": exists_local,
                                "description": desc,
                            }
                        )
                    inputs[:] = [
                        item
                        for item in inputs
                        if not (
                            item.get("path") in (default_proto, default_proto_dir)
                            and item.get("path") != local_path
                            and not item.get("exists")
                        )
                    ]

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
                    "priority": "primary",
                    "when": "has_frontend_ui",
                    "exists": (base / p_local).is_file(),
                    "description": f"Stage 06 prototype HTML for {p['id']}",
                }
            )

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

    # Advisory oversized-file context warnings (HTML prototypes + large OpenAPI / Change IR / design.md)
    if stage.code in ("07", "08", "09"):
        ctx_warnings: list[str] = list(bundle.get("context_warnings") or [])
        checked_paths: set[str] = set()
        for item in inputs:
            if item.get("source") == "external" or item.get("inlined") or not item.get("exists"):
                continue
            ipath = str(item.get("path") or "")
            if not ipath or ipath in checked_paths:
                continue
            checked_paths.add(ipath)
            full_p = base / ipath
            if not full_p.is_file():
                continue
            lower_p = ipath.lower()
            try:
                size_bytes = full_p.stat().st_size
                if lower_p.endswith(".html") and stage.code in ("08", "09"):
                    if size_bytes > PROTOTYPE_MONOLITH_MAX_BYTES:
                        ctx_warnings.append(
                            f"Prototype {ipath} is large ({size_bytes} bytes > {PROTOTYPE_MONOLITH_MAX_BYTES} bytes). "
                            "Do NOT load full file: use pages[].controls[], api_query_params, per-page slices, and --page-id / --journey-id."
                        )
                    else:
                        line_count = sum(1 for _ in full_p.open("r", encoding="utf-8", errors="replace"))
                        if line_count > PROTOTYPE_MONOLITH_MAX_LINES:
                            ctx_warnings.append(
                                f"Prototype {ipath} has {line_count} lines (> {PROTOTYPE_MONOLITH_MAX_LINES}). "
                                "Prefer per-page HTML slices and --page-id / --journey-id context scoping."
                            )
                elif size_bytes > LARGE_INPUT_WARN_BYTES and lower_p.endswith((".json", ".yaml", ".yml", ".md")):
                    hint = (
                        "use `--op-id <operationId>`"
                        if "openapi" in lower_p
                        else "use `--journey-id`, `--page-id`, `--op-id`, `--ac-id`, or `--extract-ids`"
                    )
                    ctx_warnings.append(
                        f"Input {ipath} is large ({size_bytes} bytes > {LARGE_INPUT_WARN_BYTES} bytes); {hint} instead of loading the entire file."
                    )
            except OSError:
                continue
        if ctx_warnings:
            bundle["context_warnings"] = ctx_warnings

    # Stage-specific preflight checklist (all checkpoints upfront) + concise delta preflight_warning (T3 + O5)
    if stage.code == "02":
        dom_doc = _load_json_safe(ir_store.domain_ir_path(base))
        chk, warn = _requirements_preflight(
            dom_doc,
            stage_label="Stage 02",
            target_rel=ir_store.IR_DOMAIN_REL,
            allow_na_hint="or `status='NOT_APPLICABLE'` + `reason`",
        )
        bundle["preflight_checklist"] = chk
        if warn:
            bundle["preflight_warning"] = warn

    if stage.code == "03":
        mdoc = _load_json_safe(base / "docs" / "architecture" / "baseline-manifest.json")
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
        bundle["preflight_checklist"] = [
            {
                "id": "development_mode",
                "status": "PENDING" if dm_errs else "DONE",
                "action": "Confirm `greenfield` vs `existing` (`codebase_understanding` required when `existing`).",
            },
            {
                "id": "tech_stack_selection",
                "status": "PENDING" if ts_errs else "DONE",
                "action": "Inspect manifests into `existing_stack[]` and align undecided stack choices with user.",
            },
            {
                "id": "external_interfaces_review",
                "status": "PENDING" if ext_errs else "DONE",
                "action": "Confirm third-party interface docs (`CONFIRMED`, `NONE`, or `DEFERRED_TO_STAGE_07`).",
            },
        ]
        s03_warnings: list[str] = []
        if dm_errs:
            s03_warnings.append("`development_mode` (`greenfield`|`existing` + `codebase_understanding` when `existing`)")
        if ts_errs:
            s03_warnings.append("`tech_stack_selection` (inspect `existing_stack[]` + align undecided choices)")
        if ext_errs:
            s03_warnings.append("`external_interfaces_review` (`CONFIRMED`|`NONE`|`DEFERRED_TO_STAGE_07`)")
        if s03_warnings:
            bundle["preflight_warning"] = (
                "Stage 03 pending in baseline-manifest.json (pack into one user conversation): "
                + "; ".join(s03_warnings)
                + "."
            )

    if stage.code == "05" and change_id:
        chk, warn = _requirements_preflight(
            cidoc,
            stage_label="Stage 05",
            target_rel=f"{ir_store.IR_CHANGES_DIR_REL}/{change_id}.json",
            allow_na_hint="or `status='NOT_APPLICABLE'` + `reason` for internal Changes",
        )
        bundle["preflight_checklist"] = chk
        if warn:
            bundle["preflight_warning"] = warn

    if stage.code == "06" and has_frontend_ui:
        cid_hint = change_id or "<change-id>"
        mode = str((ds or {}).get("mode") or "").strip().lower().replace("_", "-")
        gen = str((ds or {}).get("generator") or "").strip().lower().replace("_", "-")
        mcp_srv = str((ds or {}).get("mcp_server") or "").strip()
        ref = str((ds or {}).get("reference") or "").strip()
        ds_done = (
            mode in ir_store.PROTOTYPE_SOURCES
            and bool(ref)
            and (mode != "generated" or (gen in ir_store.PROTOTYPE_GENERATORS and (gen != "mcp" or bool(mcp_srv))))
        )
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
        bundle["preflight_checklist"] = [
            {
                "id": "design_source",
                "status": "DONE" if ds_done else "PENDING",
                "action": "Confirm `user-provided` vs `generated` (`mcp`+`mcp_server` or `html`) + `reference` via `set-design-source`.",
            },
            {
                "id": "prototype_consistency_review",
                "status": "DONE" if not pcr_errs else "PENDING",
                "action": "Reconcile prototype against Stage 05/02 requirements; present discrepancies as a grouped numbered checklist for user confirmation, record each decision individually, and set `status='CONSISTENT'`.",
            },
        ]
        if mode not in ir_store.PROTOTYPE_SOURCES:
            bundle["preflight_warning"] = (
                f"Stage 06 pending: ask user `user-provided` vs `generated` (`mcp`+`mcp_server` or `html`) and `reference`, "
                f"then run `digoo workflow set-design-source --change-id {cid_hint} --mode <user-provided|generated> "
                "[--generator <mcp|html> [--mcp-server <name>]] --reference <path-or-uri>`."
            )
        elif mode == "generated" and gen not in ir_store.PROTOTYPE_GENERATORS:
            bundle["preflight_warning"] = (
                "Prototype mode is `generated` but generator is UNCONFIRMED: ask user `mcp` (+ `mcp_server`) or `html`, "
                f"then run `digoo workflow set-design-source --change-id {cid_hint} --mode generated --generator <mcp|html> --reference <path-or-uri>`."
            )
        elif mode == "generated" and gen == "mcp" and not mcp_srv:
            bundle["preflight_warning"] = (
                "Prototype generator is `mcp` but `mcp_server` is UNCONFIRMED: ask which MCP server to use and run `set-design-source`."
            )
        elif not ref:
            bundle["preflight_warning"] = (
                f"Prototype `design_source.reference` is UNCONFIRMED: pass `--reference <path-or-uri>` via `digoo workflow set-design-source --change-id {cid_hint} --mode {mode}`."
            )
        elif pcr_errs:
            open_ids: list[str] = []
            if isinstance(pcr_raw, dict) and isinstance(pcr_raw.get("discrepancies"), list):
                for idx, item in enumerate(pcr_raw["discrepancies"], start=1):
                    if not isinstance(item, dict):
                        continue
                    st_val = str(item.get("status") or "").strip().upper()
                    ans_val = str(item.get("user_answer") or item.get("answer") or "").strip()
                    if st_val != "RESOLVED" or not ans_val:
                        open_ids.append(str(item.get("id") or f"#{idx}"))
            open_hint = f" Unresolved item(s): {', '.join(open_ids)}." if open_ids else ""
            bundle["preflight_warning"] = (
                f"Stage 06 `prototype_consistency_review` INCOMPLETE:{open_hint} Present unresolved discrepancies as a grouped numbered checklist for user confirmation (record each decision individually), "
                "update prototype/requirements (`UPDATE_PROTOTYPE`|`UPDATE_REQUIREMENTS`+`ir render`|`UPDATE_BOTH`), and set `status='CONSISTENT'`."
            )

    if stage.code == "07" and change_id:
        baseline = ir_store.load_baseline_manifest(base)
        b_dm = (baseline or {}).get("development_mode") if isinstance(baseline, dict) else None
        b_ext_status = (
            str(((baseline or {}).get("external_interfaces_review") or {}).get("status") or "").strip().upper()
            if isinstance(baseline, dict)
            else ""
        )
        has_ch_ext = bool(isinstance(cidoc, dict) and cidoc.get("external_interfaces"))
        need_s07_ext_check = has_ch_ext or b_ext_status == "DEFERRED_TO_STAGE_07"
        dm_errs = ir_store.validate_development_mode(
            cidoc.get("development_mode") if isinstance(cidoc, dict) else None,
            rel=f"{ir_store.IR_CHANGES_DIR_REL}/{change_id}.json",
            required=True,
            baseline_dev_mode=b_dm if isinstance(b_dm, dict) else None,
        )
        ext_errs = (
            ir_store.validate_external_interfaces_review(
                cidoc.get("external_interfaces_review") if isinstance(cidoc, dict) else None,
                rel=f"{ir_store.IR_CHANGES_DIR_REL}/{change_id}.json",
                required=True,
                allow_defer=False,
            )
            if need_s07_ext_check
            else []
        )
        chk07 = [
            {
                "id": "development_mode",
                "status": "PENDING" if dm_errs else "DONE",
                "action": "Confirm (or inherit from Stage 03 baseline) `development_mode`; inspect relevant code into `codebase_understanding` when `existing`.",
            }
        ]
        if need_s07_ext_check:
            chk07.append(
                {
                    "id": "external_interfaces_review",
                    "status": "PENDING" if ext_errs else "DONE",
                    "action": "Confirm external interface materials (`CONFIRMED` with `materials[]` & Q&A, or `NONE` + `reason`).",
                }
            )
        bundle["preflight_checklist"] = chk07
        s07_warnings: list[str] = []
        if dm_errs:
            s07_warnings.append("`development_mode` (may inherit Stage 03 baseline; `codebase_understanding` required when `existing`)")
        if ext_errs:
            s07_warnings.append("`external_interfaces_review` (`CONFIRMED` with `materials[]` & Q&A, or `NONE` + `reason`)")
        if s07_warnings:
            bundle["preflight_warning"] = "Stage 07 pending in Change IR: " + "; ".join(s07_warnings) + "."

    if stage.code == "08" and change_id:
        chk08: list[dict[str, str]] = []
        owned_s08 = ((cidoc or {}).get("slice") or {}).get("owned") if isinstance((cidoc or {}).get("slice"), dict) else []
        chk08.append(
            {
                "id": "slice_declared",
                "status": "DONE" if (isinstance(owned_s08, list) and any(str(x).strip() for x in owned_s08)) else "PENDING",
                "action": "Declare non-empty `slice.owned` in Change IR before implementing.",
            }
        )
        if track_id in ("full", "standard"):
            qcmds_s08 = _extract_quality_commands_digest(base)
            has_qg_or_waiver = bool(qcmds_s08) or _has_quality_gates_waiver(base)
            chk08.append(
                {
                    "id": "quality_gates_or_waiver",
                    "status": "DONE" if has_qg_or_waiver else "PENDING",
                    "action": "Configure executable commands in `docs/architecture/quality-gates.json` (or record approved `quality_gates_waiver`) — `quality-tests` fails closed on full/standard.",
                }
            )
        if bool(cond_flags.get("has_api")):
            chk08.append(
                {
                    "id": "openapi_present",
                    "status": "DONE" if oa_path is not None else "PENDING",
                    "action": f"Ensure `changes/{change_id}/api/openapi.{{json,yaml,yml}}` exists before implementing API.",
                }
            )
        if has_frontend_ui:
            local_proto_checks: list[bool] = []
            for p in pages_summary:
                pref = str(p.get("prototype_ref") or "").strip()
                if pref and not ir_store.is_external_design_ref(pref):
                    ploc = pref.split("#", 1)[0].split("?", 1)[0]
                    if ploc:
                        local_proto_checks.append((base / ploc).is_file())
            if not local_proto_checks and ds and str(ds.get("reference") or "").strip():
                dref = str(ds["reference"]).strip()
                if not ir_store.is_external_design_ref(dref):
                    dloc = dref.split("#", 1)[0].split("?", 1)[0]
                    if dloc:
                        dtgt = base / dloc
                        local_proto_checks.append(dtgt.is_dir() if dloc.endswith("/") else dtgt.is_file())
            proto_ok = all(local_proto_checks) if local_proto_checks else bool(ds and ds.get("reference"))
            chk08.append(
                {
                    "id": "prototype_refs_present",
                    "status": "DONE" if proto_ok else "PENDING",
                    "action": "Ensure Stage 06 `design_source` / `pages[].prototype_ref` HTML files exist on disk.",
                }
            )
        bundle["preflight_checklist"] = chk08

    if stage.code == "09" and change_id and track_id in ("full", "standard"):
        iv_doc = _load_json_safe(base / "changes" / change_id / "evidence" / "independent-verification.json") or {}
        ext_ifaces = [e for e in ((cidoc or {}).get("external_interfaces") or []) if isinstance(e, dict)]
        venv_errs = validate_verification_env(
            iv_doc,
            track=track_id,
            rel=f"changes/{change_id}/evidence/independent-verification.json",
            external_interfaces=ext_ifaces,
        )
        bundle["preflight_checklist"] = [
            {
                "id": "verification_env",
                "status": "PENDING" if venv_errs else "DONE",
                "action": "Verify against real environment (`used_stubs: false`); STOP and ask user if external config or desensitized test data is missing.",
            }
        ]
        if venv_errs:
            modes_str = "|".join(sorted(REAL_ENV_MODES))
            ext_ids = [
                f"{e.get('id')} ({e.get('provider')})" if e.get("provider") else str(e.get("id"))
                for e in ext_ifaces
                if e.get("id")
            ]
            ext_hint = f" + `external_interface_checks[]` for {', '.join(ext_ids)}" if ext_ids else ""
            bundle["preflight_warning"] = (
                f"Stage 09 requires real-environment verification (NO stubs/NOT_APPLICABLE): record `verification_env` "
                f"(`mode`: `{modes_str}`, `used_stubs: false`, `target`{ext_hint}; optional `test_data_status`). "
                "If external config or desensitized test data is missing (check fixtures first), STOP and ask the user to provide it — never commit raw secrets."
            )

    if extract_ids:
        bundle["ir_slice"] = ir_store.query_ir_by_ids(base, extract_ids, change_id=change_id)

    # Inject active Governance IR context across applicable stages (scope-, change-, and track-aware)
    gov = ir_store.load_governance_ir(base)
    if gov and track_id != "micro":
        raw_lessons = [
            les
            for les in (gov.get("lessons") or [])
            if isinstance(les, dict) and str(les.get("stage") or "*") in ("*", stage.code, stage.id)
        ]
        # Prefer stage-specific lessons over wildcard lessons and cap at 8 entries
        raw_lessons.sort(key=lambda les: 0 if str(les.get("stage") or "*") != "*" else 1)
        active_lessons = raw_lessons[:8]

        open_qs = [
            oq
            for oq in (gov.get("open_questions") or [])
            if isinstance(oq, dict)
            and str(oq.get("status") or "OPEN").upper() == "OPEN"
            and (
                not str(oq.get("change_id") or "").strip()
                or (bool(change_id) and str(oq.get("change_id")).strip() == change_id)
            )
        ]

        has_api_flag = bool(cond_flags.get("has_api"))
        change_platforms = {
            str(p).strip().lower()
            for p in ((cidoc or {}).get("target_platforms") or [])
            if str(p).strip()
        }
        ch_slice_obj = (cidoc or {}).get("slice") if isinstance((cidoc or {}).get("slice"), dict) else {}
        change_slice_paths = [
            str(p)
            for p in list(ch_slice_obj.get("owned") or []) + list(ch_slice_obj.get("integration") or [])
            if isinstance(p, str) and p.strip()
        ]

        hard_cons = [
            c
            for c in (gov.get("constraints") or [])
            if isinstance(c, dict)
            and bool(c.get("frozen", True))
            and str(c.get("level") or "HARD").upper() == "HARD"
            and (
                not change_id
                or cidoc is None
                or ir_store.scope_matches_change(
                    c.get("scope"),
                    has_api=has_api_flag,
                    has_frontend_ui=has_frontend_ui,
                    target_platforms=change_platforms,
                    slice_paths=change_slice_paths,
                )
            )
        ]
        gov_ctx: dict[str, Any] = {}
        if stage.code in ("02", "03", "04", "05", "06", "07", "08", "09") and active_lessons:
            gov_ctx["lessons"] = active_lessons
            if len(raw_lessons) > len(active_lessons):
                gov_ctx["lessons_omitted"] = len(raw_lessons) - len(active_lessons)
        if stage.code in ("02", "03", "05", "06", "07") and open_qs:
            blocking_qs = [q for q in open_qs if q.get("blocking")]
            non_blocking_qs = [q for q in open_qs if not q.get("blocking")]
            # Keep all blocking OQs + up to 5 non-blocking OQs
            gov_ctx["open_questions"] = blocking_qs + non_blocking_qs[:5]
            if len(non_blocking_qs) > 5:
                gov_ctx["non_blocking_oq_omitted"] = len(non_blocking_qs) - 5
        if stage.code in ("05", "07", "08", "09", "10"):
            bindings = [
                b
                for b in ((cidoc or {}).get("constraint_bindings") or [])
                if isinstance(b, dict) and b.get("constraint_id")
            ]
            if stage.code in ("08", "09") and bindings:
                rule_by_id = {
                    str(c.get("id")): str(c.get("rule") or "")
                    for c in (gov.get("constraints") or [])
                    if isinstance(c, dict) and c.get("id")
                }
                bound_ids = {str(b["constraint_id"]) for b in bindings}
                active_bindings = [
                    b for b in bindings if str(b.get("status") or "").upper() != "N/A"
                ]
                if active_bindings:
                    gov_ctx["constraint_bindings"] = [
                        {
                            "constraint_id": str(b["constraint_id"]),
                            "status": str(b.get("status") or ""),
                            "evidence": str(b.get("evidence") or ""),
                            **(
                                {"rule": rule_by_id[str(b["constraint_id"])]}
                                if str(b["constraint_id"]) in rule_by_id
                                else {}
                            ),
                        }
                        for b in active_bindings
                    ]
                unbound_hard = [c for c in hard_cons if str(c.get("id") or "") not in bound_ids]
                if unbound_hard:
                    gov_ctx["hard_constraints"] = unbound_hard
            elif hard_cons:
                gov_ctx["hard_constraints"] = hard_cons
        if gov_ctx:
            bundle["governance"] = gov_ctx

    # Inject scope-matched cross-cutting policies from frozen baseline-manifest.json (Stages 07-09)
    if stage.code in ("07", "08", "09") and change_id and cidoc is not None:
        xc_has_api = bool(cond_flags.get("has_api"))
        xc_has_ui = has_frontend_ui
        if stage.code in ("08", "09") and any_scope_requested:
            ui_filter_explicit = bool((page_id and page_id.strip()) or (journey_id and journey_id.strip()))
            op_filter_explicit = bool(op_id and op_id.strip())
            if op_filter_explicit and not ui_filter_explicit:
                xc_has_api = True
                xc_has_ui = False
            elif ui_filter_explicit or scope_op_ids or scope_page_ids or scoped_journey_doc is not None:
                xc_has_api = bool(scope_op_ids)
                xc_has_ui = bool(scope_page_ids or scoped_journey_doc)
        xc_platforms = [str(p) for p in (cidoc.get("target_platforms") or []) if isinstance(p, str) and p.strip()]
        xc_slice_obj = cidoc.get("slice") if isinstance(cidoc.get("slice"), dict) else {}
        xc_slice_paths = [
            str(p)
            for p in list(xc_slice_obj.get("owned") or []) + list(xc_slice_obj.get("integration") or [])
            if isinstance(p, str) and p.strip()
        ]
        xc_policies = ir_store.load_cross_cutting_policies(
            base,
            has_api=xc_has_api,
            has_frontend_ui=xc_has_ui,
            target_platforms=xc_platforms,
            slice_paths=xc_slice_paths,
        )
        if xc_policies:
            bundle["cross_cutting"] = xc_policies

    return bundle


def format_stage_context_text(bundle: dict[str, Any]) -> str:
    """Render a complete, compact human/agent-readable stage context without dropping sliced data."""
    header_parts = [
        f"SCOPE={bundle['scope']}",
        f"TRACK={bundle['track']}",
        f"SKILL={bundle['role_skill']}",
        f"SESSION_BOUNDARY={bundle.get('session_boundary', 'continue')}",
    ]
    if bundle.get("risk_level"):
        header_parts.append(f"RISK={bundle['risk_level']}")
    if bundle.get("independent_session_required"):
        header_parts.append("INDEPENDENT_SESSION=true")
    if bundle.get("change_id"):
        header_parts.append(f"CHANGE={bundle['change_id']}")
    lines = [
        f"STAGE={bundle['stage_id']} ({bundle['title']})",
        " ".join(header_parts),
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
    if bundle.get("preflight_checklist"):
        chk_list = bundle["preflight_checklist"]
        pending_chks = [c for c in chk_list if c.get("status") != "DONE"]
        if not pending_chks:
            lines.append(f"PREFLIGHT: {len(chk_list)}/{len(chk_list)} DONE")
        elif bundle.get("preflight_warning"):
            # Avoid duplicating long action prose already stated in PREFLIGHT_WARNING
            pending_ids = ", ".join(str(c["id"]) for c in pending_chks)
            lines.append(
                f"PREFLIGHT: {len(chk_list) - len(pending_chks)}/{len(chk_list)} DONE (pending: {pending_ids})"
            )
        else:
            lines.append(f"PREFLIGHT: {len(chk_list) - len(pending_chks)}/{len(chk_list)} DONE")
            for chk in pending_chks:
                lines.append(f"  - [{chk['status']}] {chk['id']}: {chk['action']}")
    if bundle.get("preflight_warning"):
        lines.append(f"PREFLIGHT_WARNING={bundle['preflight_warning']}")
    if bundle.get("context_warnings"):
        for w in bundle["context_warnings"]:
            lines.append(f"CONTEXT_WARNING={w}")

    if bundle.get("slice"):
        sl = bundle["slice"]
        lines.append(
            f"SLICE: owned={sl.get('owned') or []} integration={sl.get('integration') or []}"
        )
    if bundle.get("referenced_by_pages"):
        lines.append(f"REFERENCED_BY_PAGES={', '.join(bundle['referenced_by_pages'])}")

    if bundle.get("upstream_digest"):
        lines.append("UPSTREAM_DIGEST:")
        ud = bundle["upstream_digest"]
        if ud.get("slice"):
            sl = ud["slice"]
            lines.append(
                f"  SLICE owned={sl.get('owned') or []} integration={sl.get('integration') or []}"
            )
        if ud.get("codebase_understanding"):
            cu = ud["codebase_understanding"]
            lines.append(
                f"  CODEBASE({cu.get('source', '')}/{cu.get('mode', '')}): "
                f"paths={cu.get('reviewed_paths') or []} — {cu.get('summary', '')}"
            )
            for k in ("entry_points", "affected_modules", "key_findings", "constraints", "risks"):
                if cu.get(k):
                    lines.append(f"    {k}: {'; '.join(str(x) for x in cu[k])}")
        if ud.get("journey_progress"):
            jp = ud["journey_progress"]
            lines.append(f"  JOURNEY_PROGRESS ({jp['done']}/{jp['total']}):")
            for ji in jp.get("items") or []:
                lines.append(
                    f"    - [{ji['status']}] {ji['id']} ({ji.get('entry_page', '-')}) "
                    f"tcs={','.join(ji.get('verified_by_tc_ids') or []) or '-'}"
                )
            if jp.get("next_recommended_command"):
                lines.append(f"    NEXT: {jp['next_recommended_command']}")
        if ud.get("openapi_operations"):
            ops_str = ", ".join(
                f"{o['operation_id']}({o['method']} {o['path']})" for o in ud["openapi_operations"]
            )
            lines.append(f"  OPENAPI_OPS: {ops_str}")
        for k, v in ud.items():
            if k in ("slice", "codebase_understanding", "journey_progress", "openapi_operations"):
                continue
            lines.append(f"  {k}: {json.dumps(v, ensure_ascii=False)}")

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
            meta_parts = []
            if p.get("route"):
                meta_parts.append(f"route={p['route']}")
            if p.get("component_path"):
                meta_parts.append(f"component={p['component_path']}")
            if p.get("prototype_ref"):
                meta_parts.append(f"proto={p['prototype_ref']}")
            if p.get("states"):
                meta_parts.append(f"states=[{','.join(str(x) for x in p['states'])}]")
            if meta_parts:
                lines.append(f"  PAGE[{pid}]: {' '.join(meta_parts)}")
            ctrls = p.get("controls") or []
            if ctrls:
                labels = ", ".join(
                    _project_control_for_text(c) for c in ctrls if isinstance(c, dict)
                )
                lines.append(f"  CONTROLS[{pid}]: {labels}")
            if p.get("non_ui_params"):
                lines.append(f"  NON_UI_PARAMS[{pid}]: {json.dumps(p['non_ui_params'], ensure_ascii=False)}")
            if p.get("interaction_checklist"):
                ic_str = "; ".join(json.dumps(x, ensure_ascii=False) for x in p["interaction_checklist"])
                lines.append(f"  INTERACTION_CHECKLIST[{pid}]: {ic_str}")
            qps = p.get("api_query_params") or {}
            if qps:
                qp_parts = [
                    _project_query_param_for_text(k, v)
                    for k, v in sorted(qps.items())
                    if isinstance(v, dict)
                ]
                lines.append(f"  QUERY_PARAMS[{pid}]: {', '.join(qp_parts)}")

    if bundle.get("scoped_journey"):
        lines.append(f"SCOPED_JOURNEY: {json.dumps(bundle['scoped_journey'], ensure_ascii=False)}")
    if bundle.get("scoped_domain_flow"):
        sdf = bundle["scoped_domain_flow"]
        head = f"{sdf.get('id', '')} ({sdf['name']})" if sdf.get("name") else str(sdf.get("id") or "")
        node_parts: list[str] = []
        for nd in sdf.get("nodes") or []:
            if not isinstance(nd, dict):
                continue
            role_part = f"[{nd['role']}]" if nd.get("role") else ""
            act_part = f": {nd['action']}" if nd.get("action") else ""
            nxt = nd.get("next")
            if isinstance(nxt, list):
                nxt_s = ",".join(str(x) for x in nxt if x)
            else:
                nxt_s = str(nxt or "").strip()
            nxt_part = f" -> {nxt_s}" if nxt_s else ""
            node_parts.append(f"{nd.get('id', '')}{role_part}{act_part}{nxt_part}")
        nodes_str = " | ".join(node_parts)
        lines.append(f"SCOPED_DOMAIN_FLOW (guide): {head}" + (f" — {nodes_str}" if nodes_str else ""))
    if bundle.get("scoped_ui_actions"):
        lines.append("SCOPED_UI_ACTIONS:")
        for a in bundle["scoped_ui_actions"]:
            lines.append(f"  - {json.dumps(a, ensure_ascii=False)}")
    if bundle.get("scoped_openapi_operations"):
        lines.append("SCOPED_OPENAPI_OPS:")
        for op in bundle["scoped_openapi_operations"]:
            lines.append(f"  - {json.dumps(_project_openapi_op_for_text(op), ensure_ascii=False)}")
    if bundle.get("scoped_field_mappings"):
        lines.append("SCOPED_FIELD_MAPPINGS:")
        for fm in bundle["scoped_field_mappings"]:
            lines.append(
                f"  - api={fm.get('api_field', '-')} db={fm.get('db_column', '-')} "
                f"dto={fm.get('dto_field', '-')} ui={fm.get('ui_field', '-')}"
            )
    if bundle.get("scoped_acceptance_criteria"):
        lines.append("SCOPED_ACS:")
        for ac in bundle["scoped_acceptance_criteria"]:
            lines.append(f"  - {ac.get('id', '')}: {ac.get('description', '')}")
    if bundle.get("scoped_test_cases"):
        lines.append("SCOPED_TEST_CASES:")
        for tc in bundle["scoped_test_cases"]:
            lines.append(
                f"  - {tc.get('id', '')} [{tc.get('level', 'unit')}/{tc.get('polarity', 'positive')}] "
                f"acs={tc.get('ac_ids') or []}: {tc.get('summary', '')}"
            )
    if bundle.get("scoped_ux_deviations"):
        lines.append("SCOPED_UX_DEVIATIONS:")
        for u in bundle["scoped_ux_deviations"]:
            lines.append(
                f"  - [{u.get('id', '')}] {u.get('prototype_ref', '')}: "
                f"original={u.get('original_ux', '')} -> proposed={u.get('proposed_ux', '')} "
                f"(reason={u.get('reason', '')}, approved_by={u.get('approved_by', '')})"
            )

    if bundle.get("governance"):
        g = bundle["governance"]
        parts = [
            f"lessons={len(g.get('lessons') or [])}",
            f"open_questions={len(g.get('open_questions') or [])}",
        ]
        if g.get("constraint_bindings"):
            parts.append(f"constraint_bindings={len(g['constraint_bindings'])}")
        if g.get("hard_constraints") or not g.get("constraint_bindings"):
            parts.append(f"hard_constraints={len(g.get('hard_constraints') or [])}")
        lines.append(f"GOVERNANCE: {', '.join(parts)}")
        bind_tag = "CLAIM" if str(bundle.get("code") or "") == "09" else "BIND"
        for b in g.get("constraint_bindings") or []:
            rule_part = f" ({b['rule']})" if b.get("rule") else ""
            lines.append(f"  - [{bind_tag}][{b.get('constraint_id', '')}] {b.get('status', '')}: {b.get('evidence', '')}{rule_part}")
        for c in g.get("hard_constraints") or []:
            lines.append(f"  - [HARD][{c.get('id', '')}] {c.get('rule', '')}")
        for oq in g.get("open_questions") or []:
            blk = "BLOCKING" if oq.get("blocking") else "OPEN"
            lines.append(f"  - [{blk}][{oq.get('id', '')}] {oq.get('question', '')}")
        if g.get("non_blocking_oq_omitted"):
            lines.append(f"  - ... {g['non_blocking_oq_omitted']} more non-blocking open question(s) omitted")
        for les in g.get("lessons") or []:
            lines.append(f"  - [LESSON][{les.get('id', '')}] {les.get('summary', '')}")
        if g.get("lessons_omitted"):
            lines.append(f"  - ... {g['lessons_omitted']} more lesson(s) omitted")

    if bundle.get("cross_cutting"):
        xcs = bundle["cross_cutting"]
        lines.append(f"CROSS_CUTTING ({len(xcs)}):")
        for xc in xcs:
            anchor_part = f" (anchor: {xc['anchor']})" if xc.get("anchor") else ""
            lines.append(
                f"  - [{xc.get('id', '')}|{xc.get('kind', '')}|{xc.get('enforcement', '')}] "
                f"{xc.get('policy', '')}{anchor_part}"
            )

    if bundle.get("ir_slice"):
        sl = bundle["ir_slice"]
        lines.append(f"IR_SLICE matched={len(sl['matched'])} missing={sl['missing']}")
        for key, entry in sl["matched"].items():
            lines.append(
                f"  - [{entry.get('kind', '')}][{key}] {json.dumps(entry.get('item'), ensure_ascii=False)}"
            )

    lines.append("INPUTS:")
    for item in bundle["inputs"]:
        is_ext = item.get("source") == "external"
        is_req = bool(item.get("required", True))
        if not is_ext and not is_req and not item.get("exists"):
            continue
        mark = "external" if is_ext else ("present" if item["exists"] else "missing")
        tags = [mark, "req" if is_req else "opt"]
        prio = str(item.get("priority") or "primary")
        if prio != "primary":
            tags.append(prio)
        if item.get("inlined"):
            tags.append("inlined-slice")
        desc = f" — {item['description']}" if item.get("description") and (mark == "external" or item.get("inlined")) else ""
        if item.get("not_inlined_fields"):
            desc += f" [not_inlined: {', '.join(item['not_inlined_fields'])}]"
        lines.append(f"  - [{'|'.join(tags)}] {item['path']}{desc}")

    lines.append("OUTPUTS:")
    for item in bundle["outputs"]:
        req = "required" if item["required"] else "optional"
        cond = f" when={item['when']}" if item["when"] else ""
        lines.append(f"  - [{req}{cond}] {item['path']}: {item['description']}")

    hard_gates = [g["id"] for g in bundle["gates"] if not g["advisory"]]
    adv_gates = [g["id"] for g in bundle["gates"] if g["advisory"]]
    gate_parts = []
    if hard_gates:
        gate_parts.append(f"hard=[{', '.join(hard_gates)}]")
    if adv_gates:
        gate_parts.append(f"advisory=[{', '.join(adv_gates)}]")
    lines.append(f"GATES: {' '.join(gate_parts) if gate_parts else 'none'}")

    lines.append("GUIDANCE:")
    for tip in bundle["guidance"]:
        lines.append(f"  - {tip}")

    return "\n".join(lines) + "\n"
