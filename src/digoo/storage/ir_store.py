"""Structured Canonical IR storage, referential validation, precision ID slicing, and Markdown rendering.

Core principle:
  Machines validate & query `.digoo/ir/*.json` (zero Markdown regex fragility).
  Humans read deterministically rendered Markdown views (`docs/product/*`, `changes/<id>/*`).
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from digoo.domain import Diagnostic, IRValidationError, Severity
from digoo.storage.paths import validate_change_id
from digoo.storage.state_store import atomic_write_json

IR_DOMAIN_REL = ".digoo/ir/domain.json"
IR_ROADMAP_REL = ".digoo/ir/roadmap.json"
IR_GOVERNANCE_REL = ".digoo/ir/governance.json"
IR_CHANGES_DIR_REL = ".digoo/ir/changes"

UI_PLATFORMS = frozenset({"web", "h5", "mini-program", "app", "android", "ios", "harmonyos", "desktop", "pda"})
NON_UI_PLATFORMS = frozenset({"api", "backend", "cli", "service", "worker", "sdk"})
API_PLATFORMS = frozenset({"api", "backend", "service"})
ALL_PLATFORMS = UI_PLATFORMS | NON_UI_PLATFORMS
EVOLUTION_POLICIES = frozenset({"LOCAL_ONLY", "COMPATIBLE_EXTEND", "BREAKING_CHANGE"})
BOUNDARY_MODES = frozenset({"TOLERANT_READER", "FAIL_FAST"})
LAYOUT_STRATEGIES = frozenset({"footprint", "module-packages", "none"})
PROTOTYPE_SOURCES = frozenset({"user-provided", "generated"})
PROTOTYPE_GENERATORS = frozenset({"mcp", "html"})
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|PENDING|REPLACE_WITH_[A-Z0-9_]+)\b")


def domain_ir_path(root: Path) -> Path:
    return Path(root) / IR_DOMAIN_REL


def roadmap_ir_path(root: Path) -> Path:
    return Path(root) / IR_ROADMAP_REL


def governance_ir_path(root: Path) -> Path:
    return Path(root) / IR_GOVERNANCE_REL


def change_ir_path(root: Path, change_id: str) -> Path:
    return Path(root) / IR_CHANGES_DIR_REL / f"{validate_change_id(change_id)}.json"


def _platforms_have_ui(raw_platforms: Any) -> bool:
    if not isinstance(raw_platforms, list):
        return False
    return any(str(p or "").strip().lower() in UI_PLATFORMS for p in raw_platforms)


def change_has_frontend_ui(root: Path, change_id: str | None) -> bool:
    """Return whether a Change involves frontend page development based on requirements IR.

    Resolution order:
      1. Change IR (`.digoo/ir/changes/<change-id>.json`):
         - explicit boolean `has_frontend_ui`
         - else non-empty `target_platforms` (any UI platform -> True, else False)
         - else presence of `pages` or `ui_actions`
      2. Roadmap IR (`.digoo/ir/roadmap.json`) matching `change_id` (`has_frontend_ui` / `target_platforms`)
      3. Default: False
    """
    if not change_id:
        return False
    base = Path(root)
    ir_path = change_ir_path(base, change_id)
    if ir_path.is_file():
        try:
            cidoc = json.loads(ir_path.read_text(encoding="utf-8"))
            if isinstance(cidoc, dict):
                explicit = cidoc.get("has_frontend_ui")
                if isinstance(explicit, bool):
                    return explicit
                raw_plats = cidoc.get("target_platforms")
                if isinstance(raw_plats, list) and any(str(p or "").strip() for p in raw_plats):
                    return _platforms_have_ui(raw_plats)
                if cidoc.get("pages") or cidoc.get("ui_actions"):
                    return True
        except Exception:
            pass

    rm_path = roadmap_ir_path(base)
    if rm_path.is_file():
        try:
            rmdoc = json.loads(rm_path.read_text(encoding="utf-8"))
            matched = next(
                (c for c in (rmdoc.get("changes") or []) if isinstance(c, dict) and c.get("id") == change_id),
                None,
            )
            if matched:
                explicit = matched.get("has_frontend_ui")
                if isinstance(explicit, bool):
                    return explicit
                raw_plats = matched.get("target_platforms")
                if isinstance(raw_plats, list) and any(str(p or "").strip() for p in raw_plats):
                    return _platforms_have_ui(raw_plats)
        except Exception:
            pass

    return False


def _has_openapi_file(root: Path, change_id: str | None) -> Path | None:
    if not change_id:
        return None
    api_dir = Path(root) / "changes" / change_id / "api"
    for name in ("openapi.json", "openapi.yaml", "openapi.yml"):
        p = api_dir / name
        if p.is_file():
            return p
    return None


def _openapi_declares_none(path: Path | None) -> bool:
    if path is None or not path.is_file():
        return False
    try:
        raw = path.read_text(encoding="utf-8", errors="replace")
        if path.suffix.lower() == ".json":
            doc = json.loads(raw)
            return isinstance(doc, dict) and str(doc.get("x-api-scope") or "").lower() == "none"
        return bool(re.search(r"^\s*x-api-scope\s*:\s*['\"]?none['\"]?\s*$", raw, re.M | re.I))
    except Exception:
        return False


def change_has_api(root: Path, change_id: str | None) -> bool:
    """Return whether a Change exposes an API/OpenAPI surface.

    Resolution order:
      1. Explicit boolean `has_api` in Change IR (`.digoo/ir/changes/<change-id>.json`)
      2. Presence of `changes/<change-id>/api/openapi.{json,yaml,yml}` (unless `x-api-scope: none`)
      3. Default: False
    """
    if not change_id:
        return False
    base = Path(root)
    ir_path = change_ir_path(base, change_id)
    if ir_path.is_file():
        try:
            cidoc = json.loads(ir_path.read_text(encoding="utf-8"))
            if isinstance(cidoc, dict):
                explicit = cidoc.get("has_api")
                if isinstance(explicit, bool):
                    return explicit
        except Exception:
            pass
    oa = _has_openapi_file(base, change_id)
    if oa is not None and not _openapi_declares_none(oa):
        return True
    return False


def load_governance_ir(root: Path) -> dict[str, Any] | None:
    path = governance_ir_path(root)
    if not path.is_file():
        return None
    try:
        return _load_json_dict(path)
    except IRValidationError:
        return None


def load_code_layout_roots(root: Path) -> dict[str, list[str]]:
    """Return optional `{frontend, backend, shared}` source root lists from Governance IR."""
    gov = load_governance_ir(root)
    if not gov:
        return {}
    roots = ((gov.get("code_layout") or {}).get("roots")) or {}
    if not isinstance(roots, dict):
        return {}
    out: dict[str, list[str]] = {}
    for key in ("frontend", "backend", "shared"):
        val = roots.get(key)
        if isinstance(val, list):
            cleaned = [str(x).strip() for x in val if str(x).strip()]
            if cleaned:
                out[key] = cleaned
    return out


def _load_json_dict(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise IRValidationError(f"Missing IR file: {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise IRValidationError(f"Invalid JSON in {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise IRValidationError(f"IR root must be a JSON object: {path}")
    return data


def _has_placeholder(obj: Any) -> str | None:
    if isinstance(obj, str):
        m = PLACEHOLDER_RE.search(obj)
        return m.group(0) if m else None
    if isinstance(obj, list):
        for item in obj:
            hit = _has_placeholder(item)
            if hit:
                return hit
    elif isinstance(obj, dict):
        for v in obj.values():
            hit = _has_placeholder(v)
            if hit:
                return hit
    return None


def validate_domain_ir(root: Path) -> list[Diagnostic]:
    """Validate `.digoo/ir/domain.json` schema, uniqueness, and cross-references."""
    path = domain_ir_path(root)
    rel = IR_DOMAIN_REL
    if not path.is_file():
        return [Diagnostic("IR_DOMAIN_MISSING", Severity.ERROR, f"Missing {rel}", path=rel)]

    try:
        doc = _load_json_dict(path)
    except IRValidationError as exc:
        return [Diagnostic("IR_DOMAIN_PARSE", Severity.ERROR, str(exc), path=rel)]

    diags: list[Diagnostic] = []
    hit = _has_placeholder(doc)
    if hit:
        diags.append(
            Diagnostic("IR_PLACEHOLDER", Severity.ERROR, f"Unresolved placeholder {hit!r} in {rel}", path=rel)
        )

    platforms = doc.get("target_platforms") or []
    if not isinstance(platforms, list) or not platforms:
        diags.append(Diagnostic("IR_PLATFORMS_EMPTY", Severity.ERROR, "target_platforms must be a non-empty list", path=rel))
    else:
        for p in platforms:
            if str(p).lower() not in ALL_PLATFORMS:
                diags.append(
                    Diagnostic("IR_PLATFORM_UNKNOWN", Severity.ERROR, f"Unknown platform {p!r}", path=rel)
                )

    roles = {str(r.get("id")) for r in (doc.get("roles") or []) if isinstance(r, dict) and r.get("id")}
    if not roles:
        diags.append(Diagnostic("IR_ROLES_EMPTY", Severity.ERROR, "roles must declare at least one ROLE-xxx", path=rel))

    flows = doc.get("flows") or []
    flow_ids: set[str] = set()
    node_ids: set[str] = set()
    if not flows:
        diags.append(Diagnostic("IR_FLOWS_EMPTY", Severity.ERROR, "flows must declare at least one FLOW-xxx", path=rel))
    for fl in flows:
        if not isinstance(fl, dict):
            continue
        fid = str(fl.get("id") or "")
        if not fid or fid in flow_ids:
            diags.append(Diagnostic("IR_FLOW_ID", Severity.ERROR, f"Invalid/duplicate flow id: {fid!r}", path=rel))
        flow_ids.add(fid)
        for node in fl.get("nodes") or []:
            nid = str(node.get("id") or "") if isinstance(node, dict) else ""
            if not nid or nid in node_ids:
                diags.append(Diagnostic("IR_NODE_ID", Severity.ERROR, f"Invalid/duplicate node id: {nid!r}", path=rel))
            node_ids.add(nid)
            role = str(node.get("role") or "") if isinstance(node, dict) else ""
            if role and role not in roles:
                diags.append(
                    Diagnostic("IR_NODE_ROLE_REF", Severity.ERROR, f"Node {nid} references unknown role {role!r}", path=rel)
                )

    do_ids: set[str] = set()
    for do in doc.get("data_objects") or []:
        if not isinstance(do, dict):
            continue
        did = str(do.get("id") or "")
        if not did or did in do_ids:
            diags.append(Diagnostic("IR_DO_ID", Severity.ERROR, f"Invalid/duplicate DO id: {did!r}", path=rel))
        do_ids.add(did)
        policy = str(do.get("evolution_policy") or "COMPATIBLE_EXTEND")
        if policy not in EVOLUTION_POLICIES:
            diags.append(
                Diagnostic("IR_DO_POLICY", Severity.ERROR, f"{did} has invalid evolution_policy {policy!r}", path=rel)
            )
        if not do.get("fields"):
            diags.append(Diagnostic("IR_DO_FIELDS", Severity.ERROR, f"{did} must declare non-empty fields", path=rel))

    br_ids: set[str] = set()
    for br in doc.get("business_rules") or []:
        if not isinstance(br, dict):
            continue
        bid = str(br.get("id") or "")
        if not bid or bid in br_ids:
            diags.append(Diagnostic("IR_BR_ID", Severity.ERROR, f"Invalid/duplicate BR id: {bid!r}", path=rel))
        br_ids.add(bid)
        for ref_do in br.get("data_objects") or []:
            if ref_do not in do_ids:
                diags.append(
                    Diagnostic("IR_BR_DO_REF", Severity.ERROR, f"Rule {bid} references unknown DO {ref_do!r}", path=rel)
                )

    # Optional glossary validation
    seen_terms: set[str] = set()
    for entry in doc.get("glossary") or []:
        if not isinstance(entry, dict):
            diags.append(Diagnostic("IR_GLOSSARY_FORMAT", Severity.ERROR, "glossary entries must be objects", path=rel))
            continue
        term = str(entry.get("term") or "").strip()
        defn = str(entry.get("definition") or "").strip()
        if not term or not defn:
            diags.append(
                Diagnostic("IR_GLOSSARY_INCOMPLETE", Severity.ERROR, "glossary entry requires non-empty term and definition", path=rel)
            )
        elif term.lower() in seen_terms:
            diags.append(
                Diagnostic("IR_GLOSSARY_DUP", Severity.ERROR, f"Duplicate glossary term: {term!r}", path=rel)
            )
        seen_terms.add(term.lower())

    # Optional acceptance_policy validation
    ap = doc.get("acceptance_policy")
    if ap is not None:
        if not isinstance(ap, dict) or not str(ap.get("criteria") or "").strip():
            diags.append(
                Diagnostic(
                    "IR_ACCEPTANCE_POLICY",
                    Severity.ERROR,
                    "acceptance_policy must be an object with non-empty criteria",
                    path=rel,
                )
            )

    return diags


def validate_roadmap_ir(root: Path) -> list[Diagnostic]:
    """Validate `.digoo/ir/roadmap.json` and check that Change dependencies are acyclic."""
    path = roadmap_ir_path(root)
    rel = IR_ROADMAP_REL
    if not path.is_file():
        return [Diagnostic("IR_ROADMAP_MISSING", Severity.ERROR, f"Missing {rel}", path=rel)]

    try:
        doc = _load_json_dict(path)
    except IRValidationError as exc:
        return [Diagnostic("IR_ROADMAP_PARSE", Severity.ERROR, str(exc), path=rel)]

    diags: list[Diagnostic] = []
    hit = _has_placeholder(doc)
    if hit:
        diags.append(Diagnostic("IR_PLACEHOLDER", Severity.ERROR, f"Unresolved placeholder {hit!r} in {rel}", path=rel))

    changes = doc.get("changes") or []
    if not isinstance(changes, list) or not changes:
        diags.append(Diagnostic("IR_ROADMAP_EMPTY", Severity.ERROR, "roadmap changes must be non-empty", path=rel))
        return diags

    deps_map: dict[str, list[str]] = {}
    for ch in changes:
        if not isinstance(ch, dict):
            continue
        cid = str(ch.get("id") or "")
        try:
            validate_change_id(cid)
        except ValueError as exc:
            diags.append(Diagnostic("IR_CHANGE_ID", Severity.ERROR, str(exc), path=rel))
            continue
        if cid in deps_map:
            diags.append(Diagnostic("IR_CHANGE_DUP", Severity.ERROR, f"Duplicate Change ID in roadmap: {cid}", path=rel))
        deps_map[cid] = [str(d) for d in (ch.get("dependencies") or [])]

    for cid, deps in deps_map.items():
        for dep in deps:
            if dep not in deps_map:
                diags.append(
                    Diagnostic(
                        "IR_ROADMAP_DEP_UNKNOWN",
                        Severity.ERROR,
                        f"Change {cid!r} depends on unknown Change {dep!r}",
                        path=rel,
                    )
                )

    # Cycle detection (3-color DFS)
    color: dict[str, int] = {cid: 0 for cid in deps_map}

    def dfs(node: str, stack: list[str]) -> None:
        color[node] = 1
        for dep in deps_map.get(node, []):
            if dep not in color:
                continue
            if color[dep] == 1:
                cycle = " -> ".join(stack[stack.index(dep) :] + [dep]) if dep in stack else f"{node} -> {dep}"
                diags.append(Diagnostic("IR_ROADMAP_CYCLE", Severity.ERROR, f"Dependency cycle detected: {cycle}", path=rel))
            elif color[dep] == 0:
                dfs(dep, stack + [dep])
        color[node] = 2

    for cid in deps_map:
        if color[cid] == 0:
            dfs(cid, [cid])

    return diags


def validate_governance_ir(root: Path) -> list[Diagnostic]:
    """Validate optional `.digoo/ir/governance.json` (constraints, code_layout, OQ, DEC, ASM, LESSON)."""
    path = governance_ir_path(root)
    rel = IR_GOVERNANCE_REL
    if not path.is_file():
        return []
    try:
        doc = _load_json_dict(path)
    except IRValidationError as exc:
        return [Diagnostic("IR_GOV_PARSE", Severity.ERROR, str(exc), path=rel)]

    diags: list[Diagnostic] = []
    hit = _has_placeholder(doc)
    if hit:
        diags.append(Diagnostic("IR_PLACEHOLDER", Severity.ERROR, f"Unresolved placeholder {hit!r} in {rel}", path=rel))

    cl = doc.get("code_layout")
    if cl is not None:
        if not isinstance(cl, dict):
            diags.append(Diagnostic("IR_GOV_LAYOUT", Severity.ERROR, "code_layout must be an object", path=rel))
        else:
            strat = str(cl.get("strategy") or "footprint")
            if strat not in LAYOUT_STRATEGIES:
                diags.append(
                    Diagnostic(
                        "IR_GOV_STRATEGY",
                        Severity.ERROR,
                        f"Invalid code_layout.strategy {strat!r}; expected footprint, module-packages, or none",
                        path=rel,
                    )
                )

    for bucket, prefix in (
        ("open_questions", "IR_GOV_OQ"),
        ("decisions", "IR_GOV_DEC"),
        ("assumptions", "IR_GOV_ASM"),
        ("lessons", "IR_GOV_LESSON"),
        ("constraints", "IR_GOV_CON"),
    ):
        seen: set[str] = set()
        for item in doc.get(bucket) or []:
            if not isinstance(item, dict):
                diags.append(Diagnostic(prefix, Severity.ERROR, f"{bucket} entries must be objects", path=rel))
                continue
            iid = str(item.get("id") or "").strip()
            if not iid or iid in seen:
                diags.append(Diagnostic(prefix, Severity.ERROR, f"Invalid/duplicate id {iid!r} in {bucket}", path=rel))
            seen.add(iid)

    for con in doc.get("constraints") or []:
        if not isinstance(con, dict):
            continue
        lvl = str(con.get("level") or "HARD").upper()
        if lvl not in ("HARD", "ADVISORY"):
            diags.append(
                Diagnostic("IR_GOV_CON_LEVEL", Severity.ERROR, f"Constraint {con.get('id')} has invalid level {lvl!r}", path=rel)
            )
        if not str(con.get("rule") or "").strip():
            diags.append(
                Diagnostic("IR_GOV_CON_RULE", Severity.ERROR, f"Constraint {con.get('id')} requires non-empty rule", path=rel)
            )

    for oq in doc.get("open_questions") or []:
        if not isinstance(oq, dict):
            continue
        status = str(oq.get("status") or "OPEN").upper()
        if status not in ("OPEN", "CLOSED"):
            diags.append(
                Diagnostic("IR_GOV_OQ_STATUS", Severity.ERROR, f"Open question {oq.get('id')} has invalid status {status!r}", path=rel)
            )
        elif status == "OPEN" and bool(oq.get("blocking", False)):
            diags.append(
                Diagnostic(
                    "IR_GOV_OQ_BLOCKING",
                    Severity.ERROR,
                    f"Blocking open question {oq.get('id')} is still OPEN: {oq.get('question', '')}",
                    path=rel,
                    fix_hint="Resolve with the owner and set status='CLOSED' + resolution.",
                )
            )

    return diags


def validate_design_source(
    design_source: Any,
    *,
    rel: str,
    required: bool = False,
) -> list[Diagnostic]:
    """Validate Stage 06 prototype provenance decision when a Change involves frontend page development.

    Required two-step decision:
      1. `mode`: `user-provided` or `generated`
      2. When `mode == "generated"`: `generator` must be `mcp` (with non-empty `mcp_server`) or `html`
    """
    fix_all = (
        "Ask the user whether the prototype is user-provided or generated; "
        "if generated, ask whether to use an MCP tool (and which MCP server) or HTML generation, "
        "then run `digoo workflow set-design-source --change-id <cid> --mode <mode> "
        "[--generator <mcp|html> [--mcp-server <name>]]`."
    )
    if design_source is None:
        if required:
            return [
                Diagnostic(
                    "DESIGN_SOURCE_MISSING",
                    Severity.ERROR,
                    "Stage 06 requires confirmed design_source in Change IR when the Change involves frontend page development.",
                    path=rel,
                    fix_hint=fix_all,
                )
            ]
        return []
    if not isinstance(design_source, dict):
        return [
            Diagnostic(
                "IR_DESIGN_SOURCE_FORMAT",
                Severity.ERROR,
                "design_source must be a JSON object.",
                path=rel,
                fix_hint=fix_all,
            )
        ]
    diags: list[Diagnostic] = []
    hit = _has_placeholder(design_source)
    if hit:
        diags.append(
            Diagnostic("IR_PLACEHOLDER", Severity.ERROR, f"Unresolved placeholder {hit!r} in design_source", path=rel)
        )
    mode = str(design_source.get("mode") or "").strip().lower().replace("_", "-")
    if mode not in PROTOTYPE_SOURCES:
        diags.append(
            Diagnostic(
                "IR_DESIGN_SOURCE_MODE",
                Severity.ERROR,
                f"design_source.mode must be 'user-provided' or 'generated' (got {design_source.get('mode')!r}).",
                path=rel,
                fix_hint="Ask the user whether the prototype is user-provided or generated.",
            )
        )
        return diags
    if mode == "generated":
        generator = str(design_source.get("generator") or "").strip().lower().replace("_", "-")
        if generator not in PROTOTYPE_GENERATORS:
            diags.append(
                Diagnostic(
                    "IR_DESIGN_SOURCE_GENERATOR",
                    Severity.ERROR,
                    f"design_source.generator must be 'mcp' or 'html' when mode='generated' (got {design_source.get('generator')!r}).",
                    path=rel,
                    fix_hint="Ask the user whether to generate the prototype with an MCP tool or HTML.",
                )
            )
        elif generator == "mcp" and not str(design_source.get("mcp_server") or "").strip():
            diags.append(
                Diagnostic(
                    "IR_DESIGN_SOURCE_MCP",
                    Severity.ERROR,
                    "design_source.mcp_server is required when mode='generated' and generator='mcp'.",
                    path=rel,
                    fix_hint="Ask the user which MCP server/tool should generate the prototype.",
                )
            )
    return diags


def validate_change_design_source(root: Path, change_id: str, *, required: bool = False) -> list[Diagnostic]:
    """Load Change IR and validate its `design_source` block."""
    cid = validate_change_id(change_id)
    path = change_ir_path(root, cid)
    rel = f"{IR_CHANGES_DIR_REL}/{cid}.json"
    if not path.is_file():
        if required:
            return [Diagnostic("IR_CHANGE_MISSING", Severity.ERROR, f"Missing Change IR: {rel}", path=rel)]
        return []
    try:
        doc = _load_json_dict(path)
    except IRValidationError as exc:
        return [Diagnostic("IR_CHANGE_PARSE", Severity.ERROR, str(exc), path=rel)]
    return validate_design_source(doc.get("design_source"), rel=rel, required=required)


def validate_ui_actions(root: Path, change_id: str) -> list[Diagnostic]:
    """Validate Stage 07 frontend UI pages, ui_actions, lifecycle init, and cross-references."""
    cid = validate_change_id(change_id)
    path = change_ir_path(root, cid)
    rel = f"{IR_CHANGES_DIR_REL}/{cid}.json"
    if not path.is_file():
        return [Diagnostic("IR_CHANGE_MISSING", Severity.ERROR, f"Missing Change IR: {rel}", path=rel)]
    try:
        doc = _load_json_dict(path)
    except IRValidationError as exc:
        return [Diagnostic("IR_CHANGE_PARSE", Severity.ERROR, str(exc), path=rel)]

    diags: list[Diagnostic] = []
    pages = [p for p in (doc.get("pages") or []) if isinstance(p, dict) and p.get("id")]
    page_ids: set[str] = set()
    for p in pages:
        pid = str(p["id"]).strip()
        if pid in page_ids:
            diags.append(Diagnostic("IR_PAGE_DUP", Severity.ERROR, f"Duplicate page id: {pid!r}", path=rel))
        page_ids.add(pid)
    actions = [a for a in (doc.get("ui_actions") or []) if isinstance(a, dict)]
    if not pages:
        diags.append(Diagnostic("IR_PAGES_EMPTY", Severity.ERROR, "Frontend UI Change must declare pages[]", path=rel))
    if not actions:
        diags.append(Diagnostic("IR_UI_ACTIONS_EMPTY", Severity.ERROR, "Frontend UI Change must declare ui_actions[]", path=rel))
        return diags

    # Load OpenAPI operationIds when available for cross-reference verification
    known_ops: set[str] | None = None
    oa_path = _has_openapi_file(root, cid)
    if oa_path is not None and not _openapi_declares_none(oa_path):
        try:
            from digoo.analyzers.openapi import validate_openapi_contract

            _, ops = validate_openapi_contract(oa_path)
            known_ops = set(ops)
        except Exception:
            known_ops = None

    seen_actions: set[str] = set()
    lifecycle_pages: set[str] = set()
    for a in actions:
        aid = str(a.get("id") or "").strip()
        if aid:
            if aid in seen_actions:
                diags.append(Diagnostic("IR_UI_ACTION_DUP", Severity.ERROR, f"Duplicate ui_action id: {aid!r}", path=rel))
            seen_actions.add(aid)
        pid = str(a.get("page_id") or "").strip()
        if page_ids and pid and pid not in page_ids:
            diags.append(
                Diagnostic(
                    "IR_UI_ACTION_PAGE_REF",
                    Severity.ERROR,
                    f"ui_action {aid or '?'} references unknown page_id {pid!r}",
                    path=rel,
                )
            )
        if str(a.get("element_type") or "").lower() == "lifecycle" and pid:
            lifecycle_pages.add(pid)
        op_id = str(a.get("operation_id") or "").strip()
        if op_id and known_ops is not None and op_id not in known_ops:
            diags.append(
                Diagnostic(
                    "IR_UI_ACTION_OP_REF",
                    Severity.ERROR,
                    f"ui_action {aid or '?'} references unknown OpenAPI operationId {op_id!r}",
                    path=rel,
                    fix_hint=f"Declare operationId `{op_id}` in OpenAPI or fix ui_actions[].operation_id.",
                )
            )

    for pid in sorted(page_ids - lifecycle_pages):
        diags.append(
            Diagnostic(
                "IR_PAGE_INIT_MISSING",
                Severity.ERROR,
                f"Page {pid} is missing a mandatory element_type='lifecycle' data-init action in ui_actions[]",
                path=rel,
                fix_hint=f"Add an init action (element_type='lifecycle', page_id='{pid}') to ui_actions[]",
            )
        )
    return diags


def validate_change_ir(
    root: Path,
    change_id: str,
    *,
    phase: str = "requirements",
    ac_budget: int = 30,
    has_frontend_ui: bool = False,
    check_ui: bool = True,
) -> list[Diagnostic]:
    """Validate `.digoo/ir/changes/<change-id>.json` for Stage 05 (`requirements`) or Stage 07 (`design`)."""
    cid = validate_change_id(change_id)
    path = change_ir_path(root, cid)
    rel = f"{IR_CHANGES_DIR_REL}/{cid}.json"
    if not path.is_file():
        return [Diagnostic("IR_CHANGE_MISSING", Severity.ERROR, f"Missing Change IR: {rel}", path=rel)]

    try:
        doc = _load_json_dict(path)
    except IRValidationError as exc:
        return [Diagnostic("IR_CHANGE_PARSE", Severity.ERROR, str(exc), path=rel)]

    diags: list[Diagnostic] = []
    hit = _has_placeholder(doc)
    if hit:
        diags.append(Diagnostic("IR_PLACEHOLDER", Severity.ERROR, f"Unresolved placeholder {hit!r} in {rel}", path=rel))

    # Requirements MUST explicitly declare whether this Change involves frontend page development
    # via `has_frontend_ui` (bool) and/or `target_platforms` (non-empty list of valid platforms).
    raw_has_ui = doc.get("has_frontend_ui")
    raw_platforms = doc.get("target_platforms")
    norm_platforms: list[str] = []
    if raw_platforms is not None:
        if not isinstance(raw_platforms, list):
            diags.append(
                Diagnostic("IR_CHANGE_PLATFORMS_FORMAT", Severity.ERROR, "target_platforms must be a list", path=rel)
            )
        else:
            for p in raw_platforms:
                tok = str(p or "").strip().lower()
                if not tok:
                    continue
                if tok not in ALL_PLATFORMS:
                    diags.append(
                        Diagnostic(
                            "IR_CHANGE_PLATFORM_UNKNOWN",
                            Severity.ERROR,
                            f"Unknown target platform {p!r} in {rel}",
                            path=rel,
                        )
                    )
                else:
                    norm_platforms.append(tok)

    if raw_has_ui is not None and not isinstance(raw_has_ui, bool):
        diags.append(
            Diagnostic("IR_CHANGE_UI_TYPE", Severity.ERROR, "has_frontend_ui must be a boolean (true/false)", path=rel)
        )
    elif raw_has_ui is None and not norm_platforms:
        diags.append(
            Diagnostic(
                "IR_CHANGE_UI_UNDECLARED",
                Severity.ERROR,
                "Requirements must explicitly declare `has_frontend_ui` (true/false) or non-empty `target_platforms` "
                "to clarify whether this Change involves frontend page development.",
                path=rel,
                fix_hint="Set `has_frontend_ui: true|false` and `target_platforms` (e.g. ['web', 'backend'] or ['backend']).",
            )
        )
    elif isinstance(raw_has_ui, bool) and norm_platforms:
        plats_have_ui = any(p in UI_PLATFORMS for p in norm_platforms)
        if raw_has_ui != plats_have_ui:
            diags.append(
                Diagnostic(
                    "IR_CHANGE_UI_MISMATCH",
                    Severity.ERROR,
                    f"has_frontend_ui={raw_has_ui} contradicts target_platforms={norm_platforms}.",
                    path=rel,
                    fix_hint="Align has_frontend_ui with target_platforms (UI platforms -> true; backend/API-only -> false).",
                )
            )

    if doc.get("ui_mode") is not None and str(doc.get("ui_mode") or "").strip():
        diags.append(
            Diagnostic(
                "IR_CHANGE_UI_MODE_UNSUPPORTED",
                Severity.ERROR,
                f"Field `ui_mode` ({doc.get('ui_mode')!r}) is not supported; Digoo v4 does not use UI modes.",
                path=rel,
                fix_hint="Remove `ui_mode` and explicitly declare `has_frontend_ui` (true/false) and/or `target_platforms`.",
            )
        )

    # Explicit API surface declaration check (prevents silent SKIP of backend/OpenAPI gates)
    raw_has_api = doc.get("has_api")
    oa_file = _has_openapi_file(root, cid)
    oa_active = oa_file is not None and not _openapi_declares_none(oa_file)
    if raw_has_api is not None and not isinstance(raw_has_api, bool):
        diags.append(
            Diagnostic("IR_CHANGE_API_TYPE", Severity.ERROR, "has_api must be a boolean (true/false)", path=rel)
        )
    elif raw_has_api is False and oa_active:
        diags.append(
            Diagnostic(
                "IR_CHANGE_API_MISMATCH",
                Severity.ERROR,
                f"has_api=false contradicts existing OpenAPI contract {oa_file.name if oa_file else ''}.",
                path=rel,
                fix_hint="Set has_api=true or mark OpenAPI with `x-api-scope: none`.",
            )
        )
    elif raw_has_api is None and any(p in API_PLATFORMS for p in norm_platforms) and not oa_active:
        diags.append(
            Diagnostic(
                "IR_CHANGE_API_UNDECLARED",
                Severity.ERROR,
                "Backend/API target_platforms declared without explicit `has_api` (true/false) or OpenAPI contract.",
                path=rel,
                fix_hint="Explicitly set `has_api: true` (and author OpenAPI in Stage 07) or `has_api: false` (no HTTP API).",
            )
        )
    if phase == "design" and raw_has_api is True and not oa_active:
        diags.append(
            Diagnostic(
                "IR_OPENAPI_MISSING",
                Severity.ERROR,
                f"has_api=true requires changes/{cid}/api/openapi.json (or .yaml/.yml) in Stage 07.",
                path=rel,
                fix_hint=f"Author typed OpenAPI contract at changes/{cid}/api/openapi.json (or set has_api=false if non-API).",
            )
        )

    acs = doc.get("acceptance_criteria") or []
    if not isinstance(acs, list) or not acs:
        diags.append(Diagnostic("IR_AC_EMPTY", Severity.ERROR, "acceptance_criteria must declare at least one AC-xxx", path=rel))
    elif len(acs) > ac_budget and not str(doc.get("budget_exception") or "").strip():
        diags.append(
            Diagnostic(
                "IR_AC_BUDGET",
                Severity.ERROR,
                f"{len(acs)} ACs exceed track budget ({ac_budget}); split Change or record budget_exception",
                path=rel,
            )
        )

    ac_ids: set[str] = set()
    for ac in acs:
        aid = str(ac.get("id") or "") if isinstance(ac, dict) else ""
        if not aid or aid in ac_ids:
            diags.append(Diagnostic("IR_AC_ID", Severity.ERROR, f"Invalid/duplicate AC id: {aid!r}", path=rel))
        ac_ids.add(aid)

    # Cross-check referenced DO/BR IDs against domain IR when present.
    known_dos: set[str] = set()
    if domain_ir_path(root).is_file():
        try:
            dom = _load_json_dict(domain_ir_path(root))
            known_dos = {str(d.get("id")) for d in (dom.get("data_objects") or []) if isinstance(d, dict)}
            known_brs = {str(b.get("id")) for b in (dom.get("business_rules") or []) if isinstance(b, dict)}
            for ref in doc.get("data_object_refs") or []:
                if ref not in known_dos:
                    diags.append(
                        Diagnostic("IR_CHANGE_DO_REF", Severity.ERROR, f"Unknown DO reference: {ref!r}", path=rel)
                    )
            for ref in doc.get("business_rule_refs") or []:
                if ref not in known_brs:
                    diags.append(
                        Diagnostic("IR_CHANGE_BR_REF", Severity.ERROR, f"Unknown BR reference: {ref!r}", path=rel)
                    )
        except IRValidationError:
            pass

    # Optional DO CRUD/event operations matrix (Stage 05+)
    for op in doc.get("do_operations") or []:
        if not isinstance(op, dict):
            diags.append(Diagnostic("IR_DO_OP_FORMAT", Severity.ERROR, "do_operations entries must be objects", path=rel))
            continue
        did = str(op.get("do_id") or "").strip()
        if not did:
            diags.append(Diagnostic("IR_DO_OP_ID", Severity.ERROR, "do_operations entry missing do_id", path=rel))
        elif known_dos and did not in known_dos:
            diags.append(Diagnostic("IR_DO_OP_REF", Severity.ERROR, f"do_operations references unknown DO {did!r}", path=rel))

    impact = doc.get("baseline_impact")
    if not isinstance(impact, dict) or impact.get("classification") not in (
        "NO_IMPACT",
        "COMPATIBLE_EXTEND",
        "BASELINE_CHANGE_REQUIRED",
    ):
        diags.append(
            Diagnostic(
                "IR_BASELINE_IMPACT",
                Severity.ERROR,
                "baseline_impact.classification must be NO_IMPACT, COMPATIBLE_EXTEND, or BASELINE_CHANGE_REQUIRED",
                path=rel,
            )
        )

    impact_cls = impact.get("classification") if isinstance(impact, dict) else ""

    if doc.get("design_source") is not None:
        diags.extend(validate_design_source(doc.get("design_source"), rel=rel, required=False))

    if phase == "design":
        # Shared-contract evolution check (writers/readers + Tolerant Reader vs Fail-Fast boundary)
        for sci in doc.get("shared_contract_impacts") or []:
            if not isinstance(sci, dict):
                continue
            target = str(sci.get("target") or "").strip()
            boundary = str(sci.get("boundary") or "").upper()
            policy = str(sci.get("policy") or "").upper()
            if not target:
                diags.append(Diagnostic("IR_SCI_TARGET", Severity.ERROR, "shared_contract_impacts entry missing target", path=rel))
            if boundary not in BOUNDARY_MODES:
                diags.append(
                    Diagnostic(
                        "IR_SCI_BOUNDARY",
                        Severity.ERROR,
                        f"shared_contract_impacts[{target}] boundary must be TOLERANT_READER or FAIL_FAST",
                        path=rel,
                    )
                )
            if policy not in EVOLUTION_POLICIES:
                diags.append(
                    Diagnostic(
                        "IR_SCI_POLICY",
                        Severity.ERROR,
                        f"shared_contract_impacts[{target}] policy must be LOCAL_ONLY, COMPATIBLE_EXTEND, or BREAKING_CHANGE",
                        path=rel,
                    )
                )
            elif policy == "BREAKING_CHANGE" and impact_cls != "BASELINE_CHANGE_REQUIRED":
                diags.append(
                    Diagnostic(
                        "IR_SCI_BREAKING_ESCALATION",
                        Severity.ERROR,
                        f"BREAKING_CHANGE on shared contract {target!r} requires baseline_impact.classification='BASELINE_CHANGE_REQUIRED'",
                        path=rel,
                    )
                )

        # External/third-party interface contract check
        for ext in doc.get("external_interfaces") or []:
            if not isinstance(ext, dict):
                continue
            eid = str(ext.get("id") or "").strip()
            if not eid or not str(ext.get("provider") or "").strip() or not str(ext.get("test_double") or "").strip():
                diags.append(
                    Diagnostic(
                        "IR_EXT_IFACE_INCOMPLETE",
                        Severity.ERROR,
                        f"external_interfaces[{eid or '?'}] requires non-empty id, provider, and test_double",
                        path=rel,
                    )
                )

        # Static waiver ledger check
        for w in doc.get("static_waivers") or []:
            if not isinstance(w, dict) or not all(str(w.get(k) or "").strip() for k in ("rule", "path", "reason", "approver")):
                diags.append(
                    Diagnostic(
                        "IR_STATIC_WAIVER_INCOMPLETE",
                        Severity.ERROR,
                        "Each static_waivers entry requires rule, path, reason, and approver",
                        path=rel,
                    )
                )

        # Governance frozen HARD constraint binding check
        gov = load_governance_ir(root)
        if gov:
            hard_ids = {
                str(c["id"])
                for c in (gov.get("constraints") or [])
                if isinstance(c, dict)
                and c.get("id")
                and bool(c.get("frozen", True))
                and str(c.get("level") or "HARD").upper() == "HARD"
            }
            if hard_ids:
                bindings = {
                    str(b.get("constraint_id")): b
                    for b in (doc.get("constraint_bindings") or [])
                    if isinstance(b, dict) and b.get("constraint_id")
                }
                for cid_req in sorted(hard_ids):
                    b = bindings.get(cid_req)
                    if b is None:
                        diags.append(
                            Diagnostic(
                                "IR_CONSTRAINT_UNBOUND",
                                Severity.ERROR,
                                f"Frozen HARD constraint {cid_req!r} is missing from constraint_bindings[]",
                                path=rel,
                                fix_hint=f"Bind {cid_req!r} with status ('SATISFIED'|'N/A') and evidence/reason.",
                            )
                        )
                    elif str(b.get("status") or "").upper() not in ("SATISFIED", "N/A") or not str(b.get("evidence") or "").strip():
                        diags.append(
                            Diagnostic(
                                "IR_CONSTRAINT_INVALID",
                                Severity.ERROR,
                                f"constraint_bindings[{cid_req!r}] requires status ('SATISFIED'|'N/A') and non-empty evidence",
                                path=rel,
                            )
                        )
        sl = doc.get("slice") or {}
        owned = sl.get("owned") or []
        if not isinstance(sl, dict) or not owned:
            diags.append(
                Diagnostic(
                    "IR_SLICE_EMPTY",
                    Severity.ERROR,
                    "Stage 07 requires slice.owned paths in Change IR for Implementation Slice isolation",
                    path=rel,
                    fix_hint="Add owned path globs (e.g. 'src/orders/**') to slice.owned",
                )
            )
        tcs = doc.get("test_cases") or []
        if not tcs:
            diags.append(Diagnostic("IR_TESTS_EMPTY", Severity.ERROR, "Stage 07 requires test_cases covering ACs", path=rel))
        else:
            covered_acs = {
                str(ref)
                for tc in tcs
                if isinstance(tc, dict)
                for ref in (tc.get("ac_ids") or [])
            }
            uncovered = sorted(ac_ids - covered_acs)
            if uncovered:
                diags.append(
                    Diagnostic(
                        "IR_TEST_AC_GAP",
                        Severity.ERROR,
                        f"Acceptance criteria not covered by any test_case: {', '.join(uncovered)}",
                        path=rel,
                    )
                )

        if has_frontend_ui and check_ui:
            diags.extend(validate_ui_actions(root, cid))

    return diags


def query_ir_by_ids(root: Path, ids: list[str], *, change_id: str | None = None) -> dict[str, Any]:
    """Precision-slice Canonical IR objects by ID (FLOW/NODE/DO/BR/ROLE/AC/PAGE/TC)."""
    wanted = {str(x).strip() for x in ids if str(x).strip()}
    result: dict[str, Any] = {"matched": {}, "missing": []}
    index: dict[str, Any] = {}

    if domain_ir_path(root).is_file():
        dom = _load_json_dict(domain_ir_path(root))
        for bucket in ("roles", "data_objects", "business_rules"):
            for item in dom.get(bucket) or []:
                if isinstance(item, dict) and item.get("id"):
                    index[str(item["id"])] = {"source": IR_DOMAIN_REL, "kind": bucket, "item": item}
        for fl in dom.get("flows") or []:
            if isinstance(fl, dict) and fl.get("id"):
                index[str(fl["id"])] = {"source": IR_DOMAIN_REL, "kind": "flow", "item": fl}
                for node in fl.get("nodes") or []:
                    if isinstance(node, dict) and node.get("id"):
                        index[str(node["id"])] = {"source": IR_DOMAIN_REL, "kind": "node", "item": node}

    if governance_ir_path(root).is_file():
        gov = _load_json_dict(governance_ir_path(root))
        for bucket in ("open_questions", "decisions", "assumptions", "lessons", "constraints"):
            for item in gov.get(bucket) or []:
                if isinstance(item, dict) and item.get("id"):
                    index[str(item["id"])] = {"source": IR_GOVERNANCE_REL, "kind": bucket, "item": item}

    if change_id and change_ir_path(root, change_id).is_file():
        ch = _load_json_dict(change_ir_path(root, change_id))
        src = f"{IR_CHANGES_DIR_REL}/{change_id}.json"
        for bucket in ("acceptance_criteria", "pages", "ui_actions", "test_cases"):
            for item in ch.get(bucket) or []:
                if isinstance(item, dict) and item.get("id"):
                    index[str(item["id"])] = {"source": src, "kind": bucket, "item": item}

    for key in sorted(wanted):
        if key in index:
            result["matched"][key] = index[key]
        else:
            result["missing"].append(key)
    return result


def render_markdown_views(root: Path, *, change_id: str | None = None) -> list[str]:
    """Deterministically render human-readable Markdown views from Canonical IR."""
    written: list[str] = []

    if domain_ir_path(root).is_file():
        dom = _load_json_dict(domain_ir_path(root))
        lines = [
            f"# Product Requirements — {dom.get('project_name', 'Project')}",
            "",
            f"> Rendered deterministically from `{IR_DOMAIN_REL}`. Edit IR as SSOT.",
            "",
            f"- **Target Platforms**: {', '.join(dom.get('target_platforms') or [])}",
            "",
            "## Roles",
            "",
            "| ID | Name | Permissions |",
            "|---|---|---|",
        ]
        for r in dom.get("roles") or []:
            lines.append(f"| `{r.get('id')}` | {r.get('name', '')} | {', '.join(r.get('permissions') or [])} |")
        if dom.get("flows"):
            lines.extend(["", "## Flows", ""])
            for fl in dom["flows"]:
                lines.append(f"### `{fl.get('id', '')}` — {fl.get('name', '')}")
                lines.append("")
                lines.extend(["| Node ID | Role | Action | Next |", "|---|---|---|---|"])
                for node in fl.get("nodes") or []:
                    nxt = node.get("next") or "-"
                    if isinstance(nxt, list):
                        nxt = ", ".join(str(x) for x in nxt) or "-"
                    lines.append(
                        f"| `{node.get('id', '')}` | `{node.get('role', '-')}` | {node.get('action', '')} | {nxt} |"
                    )
                lines.append("")
        lines.extend(["", "## Data Objects", "", "| ID | Name | Owner | Evolution Policy | Key Fields |", "|---|---|---|---|---|"])
        for do in dom.get("data_objects") or []:
            lines.append(
                f"| `{do.get('id')}` | {do.get('name', '')} | {do.get('owner', '')} | "
                f"`{do.get('evolution_policy', 'COMPATIBLE_EXTEND')}` | {', '.join(do.get('fields') or [])} |"
            )
        lines.extend(["", "## Business Rules", ""])
        for br in dom.get("business_rules") or []:
            lines.append(f"- **`{br.get('id')}`**: {br.get('statement', '')}")
        if dom.get("glossary"):
            lines.extend(["", "## Glossary", "", "| Term | Definition |", "|---|---|"])
            for g in dom["glossary"]:
                lines.append(f"| `{g.get('term', '')}` | {g.get('definition', '')} |")
        if isinstance(dom.get("acceptance_policy"), dict):
            ap = dom["acceptance_policy"]
            lines.extend(
                [
                    "",
                    "## Acceptance Policy",
                    "",
                    f"- **Criteria**: {ap.get('criteria', '')}",
                    f"- **Sign-off Roles**: {', '.join(ap.get('signoff_roles') or []) or '-'}",
                ]
            )
        out_req = Path(root) / "docs" / "product" / "requirements.md"
        out_req.parent.mkdir(parents=True, exist_ok=True)
        out_req.write_text("\n".join(lines) + "\n", encoding="utf-8")
        written.append("docs/product/requirements.md")

    if roadmap_ir_path(root).is_file():
        rm = _load_json_dict(roadmap_ir_path(root))
        lines = [
            "# Proposal Roadmap",
            "",
            f"> Rendered deterministically from `{IR_ROADMAP_REL}`.",
            "",
            "| Change ID | Milestone | Track | Frontend UI | Dependencies | Title |",
            "|---|---|---|---|---|---|",
        ]
        for ch in rm.get("changes") or []:
            deps = ", ".join(ch.get("dependencies") or []) or "-"
            if isinstance(ch.get("has_frontend_ui"), bool):
                rm_ui = "yes" if ch["has_frontend_ui"] else "no"
            elif ch.get("target_platforms"):
                rm_ui = "yes" if _platforms_have_ui(ch["target_platforms"]) else "no"
            else:
                rm_ui = "-"
            lines.append(
                f"| `{ch.get('id')}` | {ch.get('milestone', '-')} | `{ch.get('track', 'full')}` | "
                f"`{rm_ui}` | {deps} | {ch.get('title', '')} |"
            )
        out_rm = Path(root) / "docs" / "product" / "roadmap.md"
        out_rm.parent.mkdir(parents=True, exist_ok=True)
        out_rm.write_text("\n".join(lines) + "\n", encoding="utf-8")
        written.append("docs/product/roadmap.md")

    if governance_ir_path(root).is_file():
        gov = _load_json_dict(governance_ir_path(root))
        cl = gov.get("code_layout") or {}
        glines = [
            "# Architecture Governance",
            "",
            f"> Rendered deterministically from `{IR_GOVERNANCE_REL}`.",
            "",
            f"- **Code Layout Strategy**: `{cl.get('strategy', 'footprint')}`",
            "",
            "## Constraints",
            "",
            "| ID | Level | Frozen | Scope | Rule |",
            "|---|---|---|---|---|",
        ]
        for con in gov.get("constraints") or []:
            glines.append(
                f"| `{con.get('id', '')}` | `{con.get('level', 'HARD')}` | `{con.get('frozen', True)}` | "
                f"{con.get('scope', '-')} | {con.get('rule', '')} |"
            )
        glines.extend(["", "## Decisions (ADR)", "", "| ID | Status | Title | Rationale |", "|---|---|---|---|"])
        for dec in gov.get("decisions") or []:
            glines.append(
                f"| `{dec.get('id', '')}` | `{dec.get('status', 'ACCEPTED')}` | {dec.get('title', '')} | {dec.get('rationale', '')} |"
            )
        glines.extend(["", "## Open Questions", "", "| ID | Status | Blocking | Owner | Question |", "|---|---|---|---|---|"])
        for oq in gov.get("open_questions") or []:
            glines.append(
                f"| `{oq.get('id', '')}` | `{oq.get('status', 'OPEN')}` | `{oq.get('blocking', False)}` | "
                f"{oq.get('owner', '-')} | {oq.get('question', '')} |"
            )
        glines.extend(["", "## Lessons Learned", ""])
        for les in gov.get("lessons") or []:
            glines.append(f"- **`{les.get('id', '')}`** (`{les.get('stage', '*')}`): {les.get('summary', '')}")
        out_gov = Path(root) / "docs" / "architecture" / "governance.md"
        out_gov.parent.mkdir(parents=True, exist_ok=True)
        out_gov.write_text("\n".join(glines) + "\n", encoding="utf-8")
        written.append("docs/architecture/governance.md")

    cids = [change_id] if change_id else [p.stem for p in sorted((Path(root) / IR_CHANGES_DIR_REL).glob("*.json"))] if (Path(root) / IR_CHANGES_DIR_REL).is_dir() else []
    for cid in cids:
        if not cid or not change_ir_path(root, cid).is_file():
            continue
        ch = _load_json_dict(change_ir_path(root, cid))
        # Render proposal.md
        if isinstance(ch.get("has_frontend_ui"), bool):
            prop_ui = "yes" if ch["has_frontend_ui"] else "no"
        elif ch.get("target_platforms"):
            prop_ui = "yes" if _platforms_have_ui(ch["target_platforms"]) else "no"
        else:
            prop_ui = "undeclared"
        prop_lines = [
            f"# Change Proposal: `{cid}`",
            "",
            f"> Rendered from `.digoo/ir/changes/{cid}.json`.",
            "",
            f"- **Title**: {ch.get('title', cid)}",
            f"- **Track**: `{ch.get('track', 'full')}`",
            f"- **Frontend UI**: `{prop_ui}`",
            f"- **Target Platforms**: {', '.join(ch.get('target_platforms') or [])}",
            f"- **Baseline Impact**: `{(ch.get('baseline_impact') or {}).get('classification', 'UNKNOWN')}`",
            "",
            "## Acceptance Criteria",
            "",
        ]
        for ac in ch.get("acceptance_criteria") or []:
            prop_lines.append(f"- **`{ac.get('id')}`**: {ac.get('description', '')}")
        prop_path = Path(root) / "changes" / cid / "proposal.md"
        prop_path.parent.mkdir(parents=True, exist_ok=True)
        prop_path.write_text("\n".join(prop_lines) + "\n", encoding="utf-8")
        written.append(f"changes/{cid}/proposal.md")

        # Render design.md
        sl = ch.get("slice") or {}
        des_lines = [
            f"# Detailed Design: `{cid}`",
            "",
            f"> Rendered from `.digoo/ir/changes/{cid}.json`.",
            "",
            "## Implementation Slice",
            "",
            f"- **Owned Paths**: {', '.join(sl.get('owned') or []) or '-'}",
            f"- **Integration Paths**: {', '.join(sl.get('integration') or []) or '-'}",
        ]
        if isinstance(ch.get("design_source"), dict):
            ds = ch["design_source"]
            ds_desc = str(ds.get("mode") or "")
            if ds_desc == "generated":
                gen = str(ds.get("generator") or "")
                ds_desc = f"{ds_desc} ({gen}: {ds.get('mcp_server', '')})" if gen == "mcp" else f"{ds_desc} ({gen})"
            if ds.get("reference"):
                ds_desc = f"{ds_desc} — {ds['reference']}"
            des_lines.append(f"- **Design Source**: `{ds_desc}`")
        des_lines.extend([
            "",
            "## UI Actions",
            "",
            "| ID | Page | Element | Type | Action | Handler | API Operation |",
            "|---|---|---|---|---|---|---|",
        ])
        for act in ch.get("ui_actions") or []:
            des_lines.append(
                f"| `{act.get('id', '')}` | `{act.get('page_id', '')}` | `{act.get('element_id', '')}` | "
                f"`{act.get('element_type', '')}` | `{act.get('action_type', '')}` | "
                f"`{act.get('handler', '')}` | `{act.get('operation_id', '-')}` |"
            )
        des_lines.extend(["", "## Field Mappings", "", "| API Field | DB Column / Source | DTO Field | UI Field |", "|---|---|---|---|"])
        for fm in ch.get("field_mappings") or []:
            des_lines.append(
                f"| `{fm.get('api_field', '')}` | `{fm.get('db_column', '')}` | "
                f"`{fm.get('dto_field', '')}` | `{fm.get('ui_field', '-')}` |"
            )
        des_lines.extend(["", "## Test Cases", "", "| ID | ACs | Level | Summary |", "|---|---|---|---|"])
        for tc in ch.get("test_cases") or []:
            des_lines.append(
                f"| `{tc.get('id', '')}` | {', '.join(tc.get('ac_ids') or [])} | `{tc.get('level', 'unit')}` | {tc.get('summary', '')} |"
            )
        if ch.get("do_operations"):
            des_lines.extend(["", "## Data Object Operations", "", "| DO | C | R | U | D | Source | Destination | Events |", "|---|---|---|---|---|---|---|---|"])
            for op in ch["do_operations"]:
                des_lines.append(
                    f"| `{op.get('do_id', '')}` | {op.get('create', '-')} | {op.get('read', '-')} | "
                    f"{op.get('update', '-')} | {op.get('delete', '-')} | {op.get('source', '-')} | "
                    f"{op.get('destination', '-')} | {', '.join(op.get('events') or []) or '-'} |"
                )
        if ch.get("shared_contract_impacts"):
            des_lines.extend(["", "## Shared Contract Impacts", "", "| Target | Boundary | Policy | Writers | Readers |", "|---|---|---|---|---|"])
            for sci in ch["shared_contract_impacts"]:
                des_lines.append(
                    f"| `{sci.get('target', '')}` | `{sci.get('boundary', '')}` | `{sci.get('policy', '')}` | "
                    f"{', '.join(sci.get('writers') or []) or '-'} | {', '.join(sci.get('readers') or []) or '-'} |"
                )
        if ch.get("external_interfaces"):
            des_lines.extend(["", "## External Interfaces", "", "| ID | Provider | Contract | Sandbox | Test Double |", "|---|---|---|---|---|"])
            for ext in ch["external_interfaces"]:
                des_lines.append(
                    f"| `{ext.get('id', '')}` | {ext.get('provider', '')} | {ext.get('contract_url', '-')} | "
                    f"{ext.get('sandbox', '-')} | {ext.get('test_double', '')} |"
                )
        if ch.get("constraint_bindings"):
            des_lines.extend(["", "## Constraint Bindings", "", "| Constraint ID | Status | Evidence |", "|---|---|---|"])
            for cb in ch["constraint_bindings"]:
                des_lines.append(
                    f"| `{cb.get('constraint_id', '')}` | `{cb.get('status', '')}` | {cb.get('evidence', '')} |"
                )
        des_path = Path(root) / "changes" / cid / "design.md"
        des_path.parent.mkdir(parents=True, exist_ok=True)
        des_path.write_text("\n".join(des_lines) + "\n", encoding="utf-8")
        written.append(f"changes/{cid}/design.md")

        # Auto-derive traceability.md matrix (AC -> DO -> UI Actions -> API Ops -> Test Cases)
        acs = [a for a in (ch.get("acceptance_criteria") or []) if isinstance(a, dict) and a.get("id")]
        if acs or ch.get("test_cases") or ch.get("ui_actions"):
            fallback_dos = ", ".join(ch.get("data_object_refs") or []) or "-"
            all_actions = [a for a in (ch.get("ui_actions") or []) if isinstance(a, dict)]
            fallback_ui_ops = sorted({str(a.get("operation_id")) for a in all_actions if a.get("operation_id")})
            fallback_ui_ids = sorted({str(a.get("id")) for a in all_actions if a.get("id")})
            tr_lines = [
                f"# Traceability Matrix: `{cid}`",
                "",
                f"> Auto-derived from `.digoo/ir/changes/{cid}.json`. Never hand-edit.",
                "",
                "| AC ID | Data Objects | UI Actions | API Operations | Test Cases |",
                "|---|---|---|---|---|",
            ]
            tcs = [t for t in (ch.get("test_cases") or []) if isinstance(t, dict)]
            for ac in acs:
                aid = str(ac["id"])
                # Prefer explicit per-AC links; fall back to action-level ac_ids, then change-level refs
                ac_dos = ", ".join(ac.get("data_object_refs") or []) or fallback_dos
                linked_actions = [a for a in all_actions if aid in (a.get("ac_ids") or [])]
                explicit_ui_ids = [str(x) for x in (ac.get("ui_action_ids") or []) if x]
                explicit_ops = [str(x) for x in (ac.get("operation_ids") or []) if x]
                if explicit_ui_ids or linked_actions:
                    ui_ids = sorted(set(explicit_ui_ids) | {str(a.get("id")) for a in linked_actions if a.get("id")})
                else:
                    ui_ids = fallback_ui_ids
                if explicit_ops or linked_actions:
                    ui_ops = sorted(set(explicit_ops) | {str(a.get("operation_id")) for a in linked_actions if a.get("operation_id")})
                else:
                    ui_ops = fallback_ui_ops
                matched_tcs = [str(t.get("id")) for t in tcs if aid in (t.get("ac_ids") or []) and t.get("id")]
                tr_lines.append(
                    f"| `{aid}` | {ac_dos} | {', '.join(ui_ids) or '-'} | "
                    f"{', '.join(ui_ops) or '-'} | {', '.join(matched_tcs) or '-'} |"
                )
            tr_path = Path(root) / "changes" / cid / "traceability.md"
            tr_path.parent.mkdir(parents=True, exist_ok=True)
            tr_path.write_text("\n".join(tr_lines) + "\n", encoding="utf-8")
            written.append(f"changes/{cid}/traceability.md")

    return written


def scaffold_sample_change_ir(root: Path, change_id: str, *, track: str = "full") -> Path:
    """Create a starter Change IR JSON file if absent."""
    cid = validate_change_id(change_id)
    path = change_ir_path(root, cid)
    if not path.is_file():
        atomic_write_json(
            path,
            {
                "change_id": cid,
                "title": f"PENDING title for {cid}",
                "track": track,
                "has_frontend_ui": None,
                "has_api": None,
                "target_platforms": [],
                "baseline_impact": {
                    "classification": "NO_IMPACT",
                    "notes": "",
                },
                "data_object_refs": [],
                "business_rule_refs": [],
                "acceptance_criteria": [],
                "pages": [],
                "ui_actions": [],
                "field_mappings": [],
                "slice": {"owned": [], "integration": []},
                "test_cases": [],
            },
        )
    return path
