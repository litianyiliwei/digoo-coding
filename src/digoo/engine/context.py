"""Precision stage context bundler — zero full-spec bloat, on-demand IR ID slicing."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from digoo.spec import load_workflow_spec
from digoo.storage import ir_store, state_store


def build_stage_context(
    root: Path,
    stage_token: str,
    *,
    change_id: str | None = None,
    extract_ids: list[str] | None = None,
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

    inputs = []
    for inp in stage.inputs:
        if inp.tracks and track_id not in inp.tracks:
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
        resolved_path = next((p for p in cand_paths if (base / p).is_file()), cand_paths[0])
        inputs.append(
            {
                "path": resolved_path,
                "required": inp.required,
                "source": inp.source,
                "when": inp.when,
                "exists": (base / resolved_path).is_file(),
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
    ]
    gates = [
        {"id": g.gate_id, "when": g.when, "advisory": g.advisory}
        for g in stage.gates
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
    if change_id and has_frontend_ui and ir_store.change_ir_path(base, change_id).is_file():
        try:
            cidoc = json.loads(ir_store.change_ir_path(base, change_id).read_text(encoding="utf-8"))
            raw_ds = cidoc.get("design_source")
            if isinstance(raw_ds, dict):
                ds = raw_ds
            for p in cidoc.get("pages") or []:
                if isinstance(p, dict) and p.get("id"):
                    entry: dict[str, Any] = {"id": str(p["id"])}
                    for k in ("route", "title", "prototype_ref", "layout_regions", "states", "tokens_ref"):
                        if p.get(k):
                            entry[k] = p[k]
                    pages_summary.append(entry)
        except Exception:
            ds = None
            pages_summary = []

    if stage.code in ("07", "08", "09") and has_frontend_ui:
        if ds:
            bundle["design_source"] = ds
        if pages_summary:
            bundle["pages"] = pages_summary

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
