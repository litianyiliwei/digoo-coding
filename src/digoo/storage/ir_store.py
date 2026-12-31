"""Structured Canonical IR storage, referential validation, precision ID slicing, and Markdown rendering.

Core principle:
  Machines validate & query `.digoo/ir/*.json` (zero Markdown regex fragility).
  Humans read deterministically rendered Markdown views (`docs/product/*`, `changes/<id>/*`).
"""
from __future__ import annotations

import fnmatch
import hashlib
import json
import re
from pathlib import Path
from typing import Any

from digoo.domain import Diagnostic, IRValidationError, ProjectRootError, Severity
from digoo.storage.paths import safe_resolve_under, validate_change_id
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
PROTO_CONSISTENCY_STATUSES = frozenset({"CONSISTENT"})
PROTO_DISCREPANCY_RESOLUTIONS = frozenset({"UPDATE_PROTOTYPE", "UPDATE_REQUIREMENTS", "UPDATE_BOTH"})
PROTO_DISCREPANCY_STATUSES = frozenset({"RESOLVED"})
DEVELOPMENT_MODES = frozenset({"greenfield", "existing"})
DISCOVERY_STATUSES = frozenset({"CONFIRMED"})
RESEARCH_STATUSES = frozenset({"COMPLETED", "NOT_APPLICABLE"})
EXT_IFACE_REVIEW_STAGE03_STATUSES = frozenset({"CONFIRMED", "NONE", "DEFERRED_TO_STAGE_07"})
EXT_IFACE_REVIEW_STAGE07_STATUSES = frozenset({"CONFIRMED", "NONE"})
GLOBAL_SCOPES = frozenset({"*", "all", "global", "repo", "project"})
API_SCOPES = frozenset({"api", "backend", "openapi", "http", "service"})
UI_SCOPES = frozenset({"ui", "frontend", "web", "mobile", "ux"})
CROSS_CUTTING_KINDS = frozenset(
    {
        "authn",
        "authz",
        "transaction",
        "error_handling",
        "validation",
        "logging",
        "idempotency",
        "caching",
        "rate_limiting",
        "tenant",
        "observability",
        "security",
        "ux_error",
        "other",
    }
)
CROSS_CUTTING_ENFORCEMENTS = frozenset({"contract_schema", "constraint_id", "review_only"})
TEST_LEVELS = frozenset({"unit", "integration", "component", "e2e"})
TEST_POLARITIES = frozenset({"positive", "negative"})
CONTROL_TRIGGERS = frozenset(
    {"click", "change", "input", "submit", "blur", "clear", "select", "keydown", "update:modelValue"}
)
INITIAL_STATE_HINTS = frozenset({"initial", "default", "idle", "loading", "init", "empty"})
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|PENDING|REPLACE_WITH_[A-Z0-9_]+)\b")


def extract_control_exceptions(ctrl: dict[str, Any]) -> dict[str, Any]:
    """Return only explicitly declared non-default interaction exception fields on a control."""
    out: dict[str, Any] = {}
    trig = ctrl.get("trigger")
    if isinstance(trig, str) and trig.strip():
        out["trigger"] = trig.strip()
    deb = ctrl.get("debounce_ms")
    if isinstance(deb, int) and not isinstance(deb, bool) and deb >= 0:
        out["debounce_ms"] = deb
    for list_key in ("resets", "depends_on"):
        raw = ctrl.get(list_key)
        if isinstance(raw, list):
            items = [str(x).strip() for x in raw if isinstance(x, str) and x.strip()]
            if items:
                out[list_key] = items
    return out


def _format_control_exceptions(ctrl: dict[str, Any]) -> str:
    """Format control exception fields compactly for rendered Markdown tables."""
    exc = extract_control_exceptions(ctrl)
    if not exc:
        return "-"
    parts: list[str] = []
    if "trigger" in exc:
        parts.append(f"trigger={exc['trigger']}")
    if "debounce_ms" in exc:
        parts.append(f"debounce={exc['debounce_ms']}ms")
    if "resets" in exc:
        parts.append(f"resets={','.join(exc['resets'])}")
    if "depends_on" in exc:
        parts.append(f"depends_on={','.join(exc['depends_on'])}")
    return "; ".join(parts)


def action_operations(action: dict[str, Any]) -> list[str]:
    """Return ordered API operationIds declared by a UI action (`operation_sequence` or `operation_id`)."""
    seq = action.get("operation_sequence")
    if isinstance(seq, list):
        ops = [str(x).strip() for x in seq if str(x).strip()]
        if ops:
            return ops
    op_id = str(action.get("operation_id") or "").strip()
    return [op_id] if op_id else []


def is_filter_action(action: dict[str, Any]) -> bool:
    """Return True when a UI action represents a user-driven filter/search surface."""
    return (
        str(action.get("element_type") or "").strip().lower() == "filter"
        or str(action.get("action_type") or "").strip().lower() in ("filter", "search")
    )


def action_has_fixed_params(action: dict[str, Any]) -> bool:
    """Return True when a non-filter action explicitly scopes its call to fixed query params."""
    fp = action.get("fixed_params")
    return isinstance(fp, (list, dict)) and not is_filter_action(action)


def page_required_query_params(
    page_actions: list[dict[str, Any]],
    op_query_params: dict[str, set[str]],
) -> list[str]:
    """Return sorted OpenAPI business query params expected on a page (excluding fixed-param summary widgets)."""
    ops: set[str] = set()
    for act in page_actions:
        if action_has_fixed_params(act):
            continue
        ops.update(action_operations(act))
    return sorted({qp for op_id in ops for qp in op_query_params.get(op_id, set())})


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


def compute_frozen_constraints_sha256(gov_doc: dict[str, Any] | None) -> str:
    """Return canonical SHA-256 of frozen HARD constraints in Governance IR (empty string when none)."""
    if not isinstance(gov_doc, dict):
        return ""
    hard = sorted(
        (
            c
            for c in (gov_doc.get("constraints") or [])
            if isinstance(c, dict)
            and bool(c.get("frozen", True))
            and str(c.get("level") or "HARD").upper() == "HARD"
        ),
        key=lambda c: str(c.get("id") or ""),
    )
    if not hard:
        return ""
    payload = json.dumps(hard, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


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


def validate_requirements_discovery(
    discovery: Any,
    *,
    rel: str,
    required: bool = False,
) -> list[Diagnostic]:
    """Validate structured user requirements communication & confirmation record.

    Prevents Stage 02 / Stage 05 from finalizing requirements without actually
    interviewing the user and recording Q&A confirmation.
    """
    fix_hint = (
        "First check for existing organized requirements or business materials (record reviewed paths/docs in "
        "existing_materials[]), then interview the user to confirm facts and resolve gaps, edge cases, scope/non-goals, "
        "and acceptance criteria. Record requirements_discovery={status: 'CONFIRMED', existing_materials: [...], "
        "summary: '...', questions_asked: [{question: '...', answer: '...', source: 'user'}]}."
    )
    if discovery is None:
        if required:
            return [
                Diagnostic(
                    "IR_DISCOVERY_MISSING",
                    Severity.ERROR,
                    f"Missing requirements_discovery in {rel}; communicate and confirm requirements with the user before proceeding.",
                    path=rel,
                    fix_hint=fix_hint,
                )
            ]
        return []
    if not isinstance(discovery, dict):
        return [
            Diagnostic(
                "IR_DISCOVERY_FORMAT",
                Severity.ERROR,
                f"requirements_discovery must be a JSON object in {rel}.",
                path=rel,
                fix_hint=fix_hint,
            )
        ]

    diags: list[Diagnostic] = []
    hit = _has_placeholder(discovery)
    if hit:
        diags.append(
            Diagnostic("IR_PLACEHOLDER", Severity.ERROR, f"Unresolved placeholder {hit!r} in requirements_discovery", path=rel)
        )

    status = str(discovery.get("status") or "").strip().upper()
    if status not in DISCOVERY_STATUSES:
        diags.append(
            Diagnostic(
                "IR_DISCOVERY_UNCONFIRMED",
                Severity.ERROR,
                f"requirements_discovery.status must be 'CONFIRMED' after communicating with the user (got {discovery.get('status')!r}).",
                path=rel,
                fix_hint=fix_hint,
            )
        )

    if not str(discovery.get("summary") or "").strip():
        diags.append(
            Diagnostic(
                "IR_DISCOVERY_SUMMARY_MISSING",
                Severity.ERROR,
                "requirements_discovery.summary must be a non-empty summary of what was aligned with the user.",
                path=rel,
                fix_hint=fix_hint,
            )
        )

    has_existing_mats = isinstance(discovery.get("existing_materials"), list) and any(
        isinstance(x, str) and x.strip() for x in discovery["existing_materials"]
    )
    has_summary = bool(str(discovery.get("summary") or "").strip())
    questions = discovery.get("questions_asked")
    if not isinstance(questions, list) or not questions:
        # Allow zero questions when existing organized materials + summary confirm requirements (no forced fake Q&A)
        if not (has_existing_mats and has_summary):
            diags.append(
                Diagnostic(
                    "IR_DISCOVERY_QUESTIONS_EMPTY",
                    Severity.ERROR,
                    "requirements_discovery.questions_asked must record at least one concrete question and user answer (unless existing_materials[] and summary confirm already-complete requirements).",
                    path=rel,
                    fix_hint=fix_hint,
                )
            )
    else:
        for idx, q in enumerate(questions, start=1):
            if not isinstance(q, dict):
                diags.append(
                    Diagnostic(
                        "IR_DISCOVERY_QUESTION_INVALID",
                        Severity.ERROR,
                        f"requirements_discovery.questions_asked[{idx}] must be an object with question and answer.",
                        path=rel,
                    )
                )
                continue
            if not str(q.get("question") or "").strip() or not str(q.get("answer") or "").strip():
                diags.append(
                    Diagnostic(
                        "IR_DISCOVERY_QUESTION_INVALID",
                        Severity.ERROR,
                        f"requirements_discovery.questions_asked[{idx}] requires non-empty question and answer.",
                        path=rel,
                    )
                )

    for list_key in ("existing_materials", "participants", "clarified_topics", "out_of_scope"):
        if list_key in discovery and discovery[list_key] is not None:
            val = discovery[list_key]
            if not isinstance(val, list) or not all(isinstance(x, str) and x.strip() for x in val):
                diags.append(
                    Diagnostic(
                        "IR_DISCOVERY_FIELD_INVALID",
                        Severity.ERROR,
                        f"requirements_discovery.{list_key} must be a list of non-empty strings when provided.",
                        path=rel,
                    )
                )

    has_existing_mats = isinstance(discovery.get("existing_materials"), list) and any(
        isinstance(x, str) and x.strip() for x in discovery["existing_materials"]
    )
    has_no_mat_reason = bool(str(discovery.get("no_existing_materials_reason") or "").strip())
    if status in DISCOVERY_STATUSES and not has_existing_mats and not has_no_mat_reason:
        diags.append(
            Diagnostic(
                "IR_DISCOVERY_MATERIALS_UNRECORDED",
                Severity.INFO,
                "Record reviewed existing materials in requirements_discovery.existing_materials[] (or set no_existing_materials_reason).",
                path=rel,
            )
        )

    return diags


def validate_competitor_research(
    research: Any,
    *,
    rel: str,
    required: bool = False,
) -> list[Diagnostic]:
    """Validate structured similar-product / competitor research record.

    Allows status='COMPLETED' (with verified products, references, and takeaways)
    or status='NOT_APPLICABLE' (with explicit reason for internal/technical-only work).
    """
    fix_hint = (
        "Research similar/competitor products and record competitor_research={status: 'COMPLETED', summary: '...', "
        "products: [{name: '...', reference: '<url-or-doc>', takeaways: ['...']}]}; "
        "or if genuinely internal/technical-only, record {status: 'NOT_APPLICABLE', reason: '...'}."
    )
    if research is None:
        if required:
            return [
                Diagnostic(
                    "IR_COMPETITOR_RESEARCH_MISSING",
                    Severity.ERROR,
                    f"Missing competitor_research in {rel}; research similar products before finalizing requirements.",
                    path=rel,
                    fix_hint=fix_hint,
                )
            ]
        return []
    if not isinstance(research, dict):
        return [
            Diagnostic(
                "IR_COMPETITOR_RESEARCH_FORMAT",
                Severity.ERROR,
                f"competitor_research must be a JSON object in {rel}.",
                path=rel,
                fix_hint=fix_hint,
            )
        ]

    diags: list[Diagnostic] = []
    hit = _has_placeholder(research)
    if hit:
        diags.append(
            Diagnostic("IR_PLACEHOLDER", Severity.ERROR, f"Unresolved placeholder {hit!r} in competitor_research", path=rel)
        )

    status = str(research.get("status") or "").strip().upper()
    if status not in RESEARCH_STATUSES:
        diags.append(
            Diagnostic(
                "IR_COMPETITOR_RESEARCH_STATUS",
                Severity.ERROR,
                f"competitor_research.status must be 'COMPLETED' or 'NOT_APPLICABLE' (got {research.get('status')!r}).",
                path=rel,
                fix_hint=fix_hint,
            )
        )
        return diags

    if status == "NOT_APPLICABLE":
        if not str(research.get("reason") or "").strip():
            diags.append(
                Diagnostic(
                    "IR_COMPETITOR_RESEARCH_REASON_MISSING",
                    Severity.ERROR,
                    "competitor_research.reason is required when status='NOT_APPLICABLE'.",
                    path=rel,
                    fix_hint="Explain clearly why no comparable product or external workflow applies.",
                )
            )
        return diags

    if not str(research.get("summary") or "").strip():
        diags.append(
            Diagnostic(
                "IR_COMPETITOR_RESEARCH_SUMMARY_MISSING",
                Severity.ERROR,
                "competitor_research.summary must summarize key findings when status='COMPLETED'.",
                path=rel,
                fix_hint=fix_hint,
            )
        )

    products = research.get("products")
    if not isinstance(products, list) or not products:
        diags.append(
            Diagnostic(
                "IR_COMPETITOR_PRODUCTS_EMPTY",
                Severity.ERROR,
                "competitor_research.products must list at least one researched similar product when status='COMPLETED'.",
                path=rel,
                fix_hint=fix_hint,
            )
        )
    else:
        for idx, prod in enumerate(products, start=1):
            if not isinstance(prod, dict):
                diags.append(
                    Diagnostic(
                        "IR_COMPETITOR_PRODUCT_INVALID",
                        Severity.ERROR,
                        f"competitor_research.products[{idx}] must be an object.",
                        path=rel,
                    )
                )
                continue
            pname = str(prod.get("name") or "").strip()
            pref = str(prod.get("reference") or "").strip()
            takeaways = prod.get("takeaways")
            if not pname or not pref:
                diags.append(
                    Diagnostic(
                        "IR_COMPETITOR_PRODUCT_INCOMPLETE",
                        Severity.ERROR,
                        f"competitor_research.products[{idx}] requires non-empty name and reference (URL or doc source).",
                        path=rel,
                    )
                )
            if not isinstance(takeaways, list) or not takeaways or not all(isinstance(t, str) and t.strip() for t in takeaways):
                diags.append(
                    Diagnostic(
                        "IR_COMPETITOR_PRODUCT_TAKEAWAYS_MISSING",
                        Severity.ERROR,
                        f"competitor_research.products[{idx}] ({pname or '?'}) requires non-empty takeaways[].",
                        path=rel,
                    )
                )
            for list_key in ("strengths", "gaps"):
                if list_key in prod and prod[list_key] is not None:
                    val = prod[list_key]
                    if not isinstance(val, list) or not all(isinstance(x, str) and x.strip() for x in val):
                        diags.append(
                            Diagnostic(
                                "IR_COMPETITOR_PRODUCT_INVALID",
                                Severity.ERROR,
                                f"competitor_research.products[{idx}].{list_key} must be a list of non-empty strings when provided.",
                                path=rel,
                            )
                        )

    if research.get("feature_matrix") is not None:
        fm = research["feature_matrix"]
        if not isinstance(fm, list):
            diags.append(
                Diagnostic(
                    "IR_COMPETITOR_MATRIX_INVALID",
                    Severity.ERROR,
                    "competitor_research.feature_matrix must be a list of objects.",
                    path=rel,
                )
            )
        else:
            for idx, row in enumerate(fm, start=1):
                if (
                    not isinstance(row, dict)
                    or not str(row.get("capability") or "").strip()
                    or not str(row.get("our_decision") or "").strip()
                ):
                    diags.append(
                        Diagnostic(
                            "IR_COMPETITOR_MATRIX_INVALID",
                            Severity.ERROR,
                            f"competitor_research.feature_matrix[{idx}] requires non-empty capability and our_decision.",
                            path=rel,
                        )
                    )

    return diags


def validate_development_mode(
    dev_mode: Any,
    *,
    rel: str,
    required: bool = False,
    baseline_dev_mode: dict[str, Any] | None = None,
) -> list[Diagnostic]:
    """Validate Stage 03 / Stage 07 greenfield vs existing-code confirmation and understanding record.

    When `baseline_dev_mode` is a valid Stage 03 `CONFIRMED` record, Stage 07 may inherit
    `development_mode` (`inherited_from_baseline: true` or matching/existing mode with a non-empty
    `summary`) without repeating redundant Q&A, EXCEPT downgrading from `existing` to `greenfield`
    always requires explicit user confirmation. Whenever `mode == 'existing'`, Change-scoped
    `codebase_understanding` remains strictly required.
    """
    fix_hint = (
        "Ask the user whether this is greenfield development ('greenfield') or based on existing code ('existing'), "
        "and record development_mode={mode: 'greenfield'|'existing', status: 'CONFIRMED', summary: '...', "
        "questions_asked: [{question: '...', answer: '...', source: 'user'}]} "
        "(Stage 07 may set inherited_from_baseline: true when reusing a confirmed Stage 03 mode). "
        "When mode='existing', first inspect and understand the existing code and include "
        "codebase_understanding={status: 'COMPLETED', reviewed_paths: [...], summary: '...', "
        "key_findings: [...], constraints: [...]}."
    )
    if dev_mode is None:
        if required:
            return [
                Diagnostic(
                    "DEV_MODE_MISSING",
                    Severity.ERROR,
                    f"Missing development_mode in {rel}; ask whether this is greenfield or based on existing code before designing.",
                    path=rel,
                    fix_hint=fix_hint,
                )
            ]
        return []
    if not isinstance(dev_mode, dict):
        return [
            Diagnostic(
                "DEV_MODE_FORMAT",
                Severity.ERROR,
                f"development_mode must be a JSON object in {rel}.",
                path=rel,
                fix_hint=fix_hint,
            )
        ]

    diags: list[Diagnostic] = []
    hit = _has_placeholder(dev_mode)
    if hit:
        diags.append(
            Diagnostic("IR_PLACEHOLDER", Severity.ERROR, f"Unresolved placeholder {hit!r} in development_mode", path=rel)
        )

    mode = str(dev_mode.get("mode") or "").strip().lower()
    if mode not in DEVELOPMENT_MODES:
        diags.append(
            Diagnostic(
                "DEV_MODE_VALUE_INVALID",
                Severity.ERROR,
                f"development_mode.mode must be 'greenfield' or 'existing' (got {dev_mode.get('mode')!r}).",
                path=rel,
                fix_hint=fix_hint,
            )
        )

    status = str(dev_mode.get("status") or "").strip().upper()
    if status not in DISCOVERY_STATUSES:
        diags.append(
            Diagnostic(
                "DEV_MODE_UNCONFIRMED",
                Severity.ERROR,
                f"development_mode.status must be 'CONFIRMED' after asking the user (got {dev_mode.get('status')!r}).",
                path=rel,
                fix_hint=fix_hint,
            )
        )

    has_summary = bool(str(dev_mode.get("summary") or "").strip())
    if not has_summary:
        diags.append(
            Diagnostic(
                "DEV_MODE_SUMMARY_MISSING",
                Severity.ERROR,
                "development_mode.summary must summarize the confirmed development mode decision.",
                path=rel,
                fix_hint=fix_hint,
            )
        )

    # Determine whether Stage 07 may inherit confirmed Stage 03 baseline development_mode without redundant Q&A
    b_mode = ""
    b_confirmed = False
    if isinstance(baseline_dev_mode, dict):
        b_mode = str(baseline_dev_mode.get("mode") or "").strip().lower()
        b_status = str(baseline_dev_mode.get("status") or "").strip().upper()
        b_confirmed = b_mode in DEVELOPMENT_MODES and b_status in DISCOVERY_STATUSES
    downgrading_to_greenfield = b_confirmed and b_mode == "existing" and mode == "greenfield"
    can_inherit_without_qa = (
        b_confirmed
        and has_summary
        and mode in DEVELOPMENT_MODES
        and not downgrading_to_greenfield
        and (bool(dev_mode.get("inherited_from_baseline")) or mode == b_mode or mode == "existing")
    )

    questions = dev_mode.get("questions_asked")
    if not isinstance(questions, list) or not questions:
        if not can_inherit_without_qa:
            diags.append(
                Diagnostic(
                    "DEV_MODE_QUESTIONS_EMPTY",
                    Severity.ERROR,
                    "development_mode.questions_asked must record at least one question and user answer confirming greenfield vs existing code.",
                    path=rel,
                    fix_hint=fix_hint,
                )
            )
    else:
        for idx, q in enumerate(questions, start=1):
            if (
                not isinstance(q, dict)
                or not str(q.get("question") or "").strip()
                or not str(q.get("answer") or "").strip()
            ):
                diags.append(
                    Diagnostic(
                        "DEV_MODE_QUESTION_INVALID",
                        Severity.ERROR,
                        f"development_mode.questions_asked[{idx}] requires non-empty question and answer.",
                        path=rel,
                    )
                )

    if mode == "existing":
        cu = dev_mode.get("codebase_understanding")
        if cu is None:
            diags.append(
                Diagnostic(
                    "CODEBASE_UNDERSTANDING_MISSING",
                    Severity.ERROR,
                    f"development_mode.codebase_understanding is required in {rel} when mode='existing'; inspect and understand the existing code before designing.",
                    path=rel,
                    fix_hint=fix_hint,
                )
            )
        elif not isinstance(cu, dict):
            diags.append(
                Diagnostic(
                    "CODEBASE_UNDERSTANDING_FORMAT",
                    Severity.ERROR,
                    "development_mode.codebase_understanding must be a JSON object.",
                    path=rel,
                    fix_hint=fix_hint,
                )
            )
        else:
            cu_status = str(cu.get("status") or "").strip().upper()
            if cu_status != "COMPLETED":
                diags.append(
                    Diagnostic(
                        "CODEBASE_UNDERSTANDING_INCOMPLETE",
                        Severity.ERROR,
                        f"development_mode.codebase_understanding.status must be 'COMPLETED' (got {cu.get('status')!r}).",
                        path=rel,
                        fix_hint=fix_hint,
                    )
                )
            rpaths = cu.get("reviewed_paths")
            if not isinstance(rpaths, list) or not rpaths or not all(isinstance(x, str) and x.strip() for x in rpaths):
                diags.append(
                    Diagnostic(
                        "CODEBASE_UNDERSTANDING_PATHS_EMPTY",
                        Severity.ERROR,
                        "development_mode.codebase_understanding.reviewed_paths must list at least one inspected path/module.",
                        path=rel,
                        fix_hint=fix_hint,
                    )
                )
            if not str(cu.get("summary") or "").strip():
                diags.append(
                    Diagnostic(
                        "CODEBASE_UNDERSTANDING_SUMMARY_MISSING",
                        Severity.ERROR,
                        "development_mode.codebase_understanding.summary must summarize what was understood from the existing code.",
                        path=rel,
                        fix_hint=fix_hint,
                    )
                )
            for list_key in ("key_findings", "constraints", "entry_points", "affected_modules", "risks"):
                if list_key in cu and cu[list_key] is not None:
                    val = cu[list_key]
                    if not isinstance(val, list) or not all(isinstance(x, str) and x.strip() for x in val):
                        diags.append(
                            Diagnostic(
                                "CODEBASE_UNDERSTANDING_FIELD_INVALID",
                                Severity.ERROR,
                                f"development_mode.codebase_understanding.{list_key} must be a list of non-empty strings when provided.",
                                path=rel,
                            )
                        )

    return diags


def validate_tech_stack_selection(
    selection: Any,
    *,
    rel: str = "docs/architecture/baseline-manifest.json",
    required: bool = True,
) -> list[Diagnostic]:
    """Validate Stage 03 user-confirmed technology stack selection in baseline-manifest.json."""
    fix_hint = (
        "First inspect existing repo manifests and docs/project/toolchain-report.md (existing_stack[]), "
        "then align with the user on undecided stack choices and trade-offs and record "
        "tech_stack_selection={status: 'CONFIRMED', existing_stack: [...], summary: '...', "
        "choices: [{layer: '...', selection: '...', rationale: '...'}], "
        "questions_asked: [{question: '...', answer: '...', source: 'user'}]}."
    )
    if selection is None:
        if required:
            return [
                Diagnostic(
                    "ARCH_TECH_STACK_MISSING",
                    Severity.ERROR,
                    f"Missing tech_stack_selection in {rel}; communicate and confirm technology stack choices with the user before finalizing Stage 03.",
                    path=rel,
                    fix_hint=fix_hint,
                )
            ]
        return []
    if not isinstance(selection, dict):
        return [
            Diagnostic(
                "ARCH_TECH_STACK_FORMAT",
                Severity.ERROR,
                f"tech_stack_selection must be a JSON object in {rel}.",
                path=rel,
                fix_hint=fix_hint,
            )
        ]

    diags: list[Diagnostic] = []
    hit = _has_placeholder(selection)
    if hit:
        diags.append(
            Diagnostic("IR_PLACEHOLDER", Severity.ERROR, f"Unresolved placeholder {hit!r} in tech_stack_selection", path=rel)
        )

    status = str(selection.get("status") or "").strip().upper()
    if status not in DISCOVERY_STATUSES:
        diags.append(
            Diagnostic(
                "ARCH_TECH_STACK_UNCONFIRMED",
                Severity.ERROR,
                f"tech_stack_selection.status must be 'CONFIRMED' after aligning with the user (got {selection.get('status')!r}).",
                path=rel,
                fix_hint=fix_hint,
            )
        )

    if not str(selection.get("summary") or "").strip():
        diags.append(
            Diagnostic(
                "ARCH_TECH_STACK_SUMMARY_MISSING",
                Severity.ERROR,
                "tech_stack_selection.summary must summarize the agreed technology stack and trade-offs.",
                path=rel,
                fix_hint=fix_hint,
            )
        )

    choices = selection.get("choices")
    if not isinstance(choices, list) or not choices:
        diags.append(
            Diagnostic(
                "ARCH_TECH_STACK_CHOICES_EMPTY",
                Severity.ERROR,
                "tech_stack_selection.choices must record at least one confirmed stack choice (layer, selection, rationale).",
                path=rel,
                fix_hint=fix_hint,
            )
        )
    else:
        for idx, ch in enumerate(choices, start=1):
            if (
                not isinstance(ch, dict)
                or not str(ch.get("layer") or "").strip()
                or not str(ch.get("selection") or "").strip()
                or not str(ch.get("rationale") or "").strip()
            ):
                diags.append(
                    Diagnostic(
                        "ARCH_TECH_STACK_CHOICE_INVALID",
                        Severity.ERROR,
                        f"tech_stack_selection.choices[{idx}] requires non-empty layer, selection, and rationale.",
                        path=rel,
                    )
                )

    has_existing_stack = isinstance(selection.get("existing_stack"), list) and any(
        isinstance(x, str) and x.strip() for x in selection["existing_stack"]
    )
    has_sel_summary = bool(str(selection.get("summary") or "").strip())
    questions = selection.get("questions_asked")
    if not isinstance(questions, list) or not questions:
        if not (has_existing_stack and has_sel_summary):
            diags.append(
                Diagnostic(
                    "ARCH_TECH_STACK_QUESTIONS_EMPTY",
                    Severity.ERROR,
                    "tech_stack_selection.questions_asked must record at least one tech stack question and user answer (unless existing_stack[] and summary confirm the stack).",
                    path=rel,
                    fix_hint=fix_hint,
                )
            )
    else:
        for idx, q in enumerate(questions, start=1):
            if (
                not isinstance(q, dict)
                or not str(q.get("question") or "").strip()
                or not str(q.get("answer") or "").strip()
            ):
                diags.append(
                    Diagnostic(
                        "ARCH_TECH_STACK_QUESTION_INVALID",
                        Severity.ERROR,
                        f"tech_stack_selection.questions_asked[{idx}] requires non-empty question and answer.",
                        path=rel,
                    )
                )

    for list_key in ("existing_stack", "alternatives_considered"):
        if list_key in selection and selection[list_key] is not None:
            val = selection[list_key]
            if not isinstance(val, list) or not all(isinstance(x, str) and x.strip() for x in val):
                diags.append(
                    Diagnostic(
                        "ARCH_TECH_STACK_FIELD_INVALID",
                        Severity.ERROR,
                        f"tech_stack_selection.{list_key} must be a list of non-empty strings when provided.",
                        path=rel,
                    )
                )

    return diags


def load_baseline_manifest(root: Path) -> dict[str, Any] | None:
    mpath = Path(root) / "docs" / "architecture" / "baseline-manifest.json"
    if not mpath.is_file():
        return None
    try:
        data = json.loads(mpath.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def scope_matches_change(
    scope_value: Any,
    *,
    has_api: bool,
    has_frontend_ui: bool,
    target_platforms: list[str] | set[str] | None = None,
    slice_paths: list[str] | set[str] | None = None,
) -> bool:
    """Return True when a governance constraint `scope` or cross-cutting `applies_to` matches a Change.

    Empty/global scopes always match. API/UI scope tokens follow explicit surface flags (`has_api`,
    `has_frontend_ui`); platform tokens match `target_platforms`; path-like tokens (containing `/`)
    match `slice_paths` prefixes. Unrecognized non-empty tokens return False (no silent fallback).
    """
    if scope_value is None:
        return True
    if isinstance(scope_value, str):
        raw_tokens = [scope_value]
    elif isinstance(scope_value, (list, tuple, set)):
        raw_tokens = [str(x) for x in scope_value if x is not None]
    else:
        return False

    tokens = [t.strip().lower() for t in raw_tokens if t.strip()]
    if not tokens:
        return True

    norm_platforms = {str(p).strip().lower() for p in (target_platforms or []) if str(p).strip()}
    norm_paths = [
        str(p).replace("\\", "/").strip().strip("/").lower()
        for p in (slice_paths or [])
        if str(p).strip()
    ]

    for tok in tokens:
        if tok in GLOBAL_SCOPES:
            return True
        if tok in API_SCOPES:
            if has_api:
                return True
            continue
        if tok in UI_SCOPES:
            if has_frontend_ui:
                return True
            continue
        if tok in norm_platforms:
            return True
        norm_tok = tok.replace("\\", "/").strip("/")
        if "/" in norm_tok and norm_paths:
            tok_base = norm_tok[:-3].rstrip("/") if norm_tok.endswith("/**") else norm_tok
            for p in norm_paths:
                p_base = p[:-3].rstrip("/") if p.endswith("/**") else p
                if (
                    p == norm_tok
                    or (tok_base and (p == tok_base or p.startswith(tok_base + "/")))
                    or (("*" in p or "?" in p) and p_base and (norm_tok == p_base or norm_tok.startswith(p_base + "/")))
                    or (("*" in norm_tok or "?" in norm_tok) and fnmatch.fnmatchcase(p, norm_tok))
                    or (("*" in p or "?" in p) and fnmatch.fnmatchcase(norm_tok, p))
                ):
                    return True
    return False


def validate_cross_cutting(
    items: Any,
    *,
    rel: str = "docs/architecture/baseline-manifest.json",
    governance_doc: dict[str, Any] | None = None,
) -> list[Diagnostic]:
    """Validate optional `cross_cutting[]` conventions in `baseline-manifest.json`."""
    if items is None:
        return []
    if not isinstance(items, list):
        return [
            Diagnostic(
                "ARCH_XC_FORMAT",
                Severity.ERROR,
                f"cross_cutting must be a JSON array in {rel}.",
                path=rel,
            )
        ]

    diags: list[Diagnostic] = []
    hit = _has_placeholder(items)
    if hit:
        diags.append(
            Diagnostic("IR_PLACEHOLDER", Severity.ERROR, f"Unresolved placeholder {hit!r} in cross_cutting", path=rel)
        )

    known_con_ids = {
        str(c.get("id") or "").strip()
        for c in ((governance_doc or {}).get("constraints") or [])
        if isinstance(c, dict) and str(c.get("id") or "").strip()
    }
    seen_ids: set[str] = set()

    for idx, entry in enumerate(items, start=1):
        if not isinstance(entry, dict):
            diags.append(
                Diagnostic("ARCH_XC_ITEM", Severity.ERROR, f"cross_cutting[{idx}] must be an object.", path=rel)
            )
            continue
        xc_id = str(entry.get("id") or "").strip()
        if not xc_id or xc_id in seen_ids:
            diags.append(
                Diagnostic(
                    "ARCH_XC_ID",
                    Severity.ERROR,
                    f"cross_cutting[{idx}] requires a unique non-empty id (got {entry.get('id')!r}).",
                    path=rel,
                )
            )
        else:
            seen_ids.add(xc_id)
        label = xc_id or f"#{idx}"

        kind = str(entry.get("kind") or "").strip().lower()
        if kind not in CROSS_CUTTING_KINDS:
            diags.append(
                Diagnostic(
                    "ARCH_XC_KIND",
                    Severity.ERROR,
                    f"cross_cutting[{label}] has invalid kind {entry.get('kind')!r}; expected one of: {', '.join(sorted(CROSS_CUTTING_KINDS))}.",
                    path=rel,
                )
            )

        if not str(entry.get("policy") or "").strip():
            diags.append(
                Diagnostic(
                    "ARCH_XC_POLICY",
                    Severity.ERROR,
                    f"cross_cutting[{label}] requires a non-empty policy summary.",
                    path=rel,
                )
            )

        applies = entry.get("applies_to")
        if not isinstance(applies, list) or not applies or not all(isinstance(x, str) and x.strip() for x in applies):
            diags.append(
                Diagnostic(
                    "ARCH_XC_APPLIES_TO",
                    Severity.ERROR,
                    f"cross_cutting[{label}] requires applies_to as a non-empty list of scope strings (e.g. ['api'], ['ui'], ['all'], or module path prefixes).",
                    path=rel,
                )
            )

        enforcement = str(entry.get("enforcement") or "").strip().lower()
        if enforcement not in CROSS_CUTTING_ENFORCEMENTS:
            diags.append(
                Diagnostic(
                    "ARCH_XC_ENFORCEMENT",
                    Severity.ERROR,
                    f"cross_cutting[{label}] has invalid enforcement {entry.get('enforcement')!r}; expected one of: {', '.join(sorted(CROSS_CUTTING_ENFORCEMENTS))}.",
                    path=rel,
                )
            )
        anchor = str(entry.get("anchor") or "").strip()
        if enforcement in ("contract_schema", "constraint_id") and not anchor:
            diags.append(
                Diagnostic(
                    "ARCH_XC_ANCHOR_MISSING",
                    Severity.ERROR,
                    f"cross_cutting[{label}] with enforcement={enforcement!r} requires a non-empty anchor.",
                    path=rel,
                )
            )
        elif enforcement == "constraint_id" and anchor and governance_doc is not None and anchor not in known_con_ids:
            diags.append(
                Diagnostic(
                    "ARCH_XC_CONSTRAINT_REF",
                    Severity.ERROR,
                    f"cross_cutting[{label}] references unknown governance constraint id {anchor!r}.",
                    path=rel,
                )
            )

    return diags


def load_cross_cutting_policies(
    root: Path,
    *,
    has_api: bool | None = None,
    has_frontend_ui: bool | None = None,
    target_platforms: list[str] | set[str] | None = None,
    slice_paths: list[str] | set[str] | None = None,
) -> list[dict[str, Any]]:
    """Return compact cross-cutting policies from `baseline-manifest.json`, optionally scoped to a Change."""
    bm = load_baseline_manifest(root)
    raw = (bm or {}).get("cross_cutting") if isinstance(bm, dict) else None
    if not isinstance(raw, list):
        return []
    out: list[dict[str, Any]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        xc_id = str(item.get("id") or "").strip()
        if not xc_id:
            continue
        if has_api is not None and has_frontend_ui is not None:
            if not scope_matches_change(
                item.get("applies_to"),
                has_api=has_api,
                has_frontend_ui=has_frontend_ui,
                target_platforms=target_platforms,
                slice_paths=slice_paths,
            ):
                continue
        entry: dict[str, Any] = {
            "id": xc_id,
            "kind": str(item.get("kind") or "").strip().lower(),
            "policy": str(item.get("policy") or "").strip(),
            "applies_to": list(item.get("applies_to") or []) if isinstance(item.get("applies_to"), list) else [],
            "enforcement": str(item.get("enforcement") or "review_only").strip().lower(),
        }
        anchor = str(item.get("anchor") or "").strip()
        if anchor:
            entry["anchor"] = anchor
        out.append(entry)
    return out


def _check_cross_cutting_contract_anchors(
    root: Path,
    cid: str,
    rel: str,
    *,
    has_api: bool,
    has_frontend_ui: bool,
    target_platforms: list[str],
    slice_paths: list[str],
) -> list[Diagnostic]:
    """Emit advisory diagnostics when matching `contract_schema` cross-cutting items lack obvious OpenAPI anchors."""
    policies = load_cross_cutting_policies(
        root,
        has_api=has_api,
        has_frontend_ui=has_frontend_ui,
        target_platforms=target_platforms,
        slice_paths=slice_paths,
    )
    if not policies or not has_api:
        return []
    oa_path = _has_openapi_file(root, cid)
    if oa_path is None or _openapi_declares_none(oa_path):
        return []
    try:
        from digoo.analyzers.openapi import load_openapi_doc

        oadoc = load_openapi_doc(oa_path)
    except Exception:
        return []
    if not isinstance(oadoc, dict):
        return []

    has_global_sec = bool(oadoc.get("security"))
    has_auth_resp_or_sec = has_global_sec
    has_4xx_resp = False
    paths_obj = oadoc.get("paths") or {}
    if isinstance(paths_obj, dict):
        for pitem in paths_obj.values():
            if not isinstance(pitem, dict):
                continue
            for method, op in pitem.items():
                if str(method).lower() not in ("get", "post", "put", "patch", "delete", "head", "options"):
                    continue
                if not isinstance(op, dict):
                    continue
                if op.get("security"):
                    has_auth_resp_or_sec = True
                resps = op.get("responses") or {}
                if isinstance(resps, dict):
                    for code in resps:
                        sc = str(code).strip()
                        if sc in ("401", "403"):
                            has_auth_resp_or_sec = True
                        if sc.startswith("4") and len(sc) == 3 and sc.isdigit():
                            has_4xx_resp = True

    diags: list[Diagnostic] = []
    for p in policies:
        if p.get("enforcement") != "contract_schema":
            continue
        kind = p.get("kind")
        if kind in ("authn", "authz") and not has_auth_resp_or_sec:
            diags.append(
                Diagnostic(
                    "IR_XC_CONTRACT_ANCHOR_HINT",
                    Severity.WARN,
                    f"Cross-cutting policy {p['id']} ({kind}) declares enforcement='contract_schema', "
                    f"but OpenAPI defines no security scheme requirement or 401/403 response.",
                    path=rel,
                    fix_hint=f"Anchor {p['id']} via OpenAPI `security` or 401/403 responses (anchor: {p.get('anchor', '-')}).",
                )
            )
        elif kind == "error_handling" and not has_4xx_resp:
            diags.append(
                Diagnostic(
                    "IR_XC_CONTRACT_ANCHOR_HINT",
                    Severity.WARN,
                    f"Cross-cutting policy {p['id']} (error_handling) declares enforcement='contract_schema', "
                    f"but OpenAPI defines no 4xx response schema.",
                    path=rel,
                    fix_hint=f"Declare 4xx error responses in OpenAPI for {p['id']} (anchor: {p.get('anchor', '-')}).",
                )
            )
    return diags


def validate_external_interfaces_review(
    review: Any,
    *,
    rel: str,
    required: bool = False,
    allow_defer: bool = False,
) -> list[Diagnostic]:
    """Validate user confirmation of external/third-party interface materials (Stage 03 or Stage 07)."""
    allowed = EXT_IFACE_REVIEW_STAGE03_STATUSES if allow_defer else EXT_IFACE_REVIEW_STAGE07_STATUSES
    allowed_desc = "CONFIRMED, NONE, or DEFERRED_TO_STAGE_07" if allow_defer else "CONFIRMED or NONE"
    fix_hint = (
        "First check existing external interface docs/SDKs/configs (record in existing_materials[]), "
        "then confirm with the user and record external_interfaces_review="
        "{status: 'CONFIRMED', summary: '...', materials: [{name: '...', reference: '<url-or-path>'}], "
        "questions_asked: [{question: '...', answer: '...', source: 'user'}]}"
        + (" (or {status: 'NONE'|'DEFERRED_TO_STAGE_07', reason: '...'})." if allow_defer else " (or {status: 'NONE', reason: '...'}).")
    )
    if review is None:
        if required:
            return [
                Diagnostic(
                    "EXT_IFACE_REVIEW_MISSING",
                    Severity.ERROR,
                    f"Missing external_interfaces_review in {rel}; confirm external interface materials with the user before proceeding.",
                    path=rel,
                    fix_hint=fix_hint,
                )
            ]
        return []
    if not isinstance(review, dict):
        return [
            Diagnostic(
                "EXT_IFACE_REVIEW_FORMAT",
                Severity.ERROR,
                f"external_interfaces_review must be a JSON object in {rel}.",
                path=rel,
                fix_hint=fix_hint,
            )
        ]

    diags: list[Diagnostic] = []
    hit = _has_placeholder(review)
    if hit:
        diags.append(
            Diagnostic("IR_PLACEHOLDER", Severity.ERROR, f"Unresolved placeholder {hit!r} in external_interfaces_review", path=rel)
        )

    status = str(review.get("status") or "").strip().upper()
    if status not in allowed:
        diags.append(
            Diagnostic(
                "EXT_IFACE_REVIEW_STATUS",
                Severity.ERROR,
                f"external_interfaces_review.status must be {allowed_desc} (got {review.get('status')!r}).",
                path=rel,
                fix_hint=fix_hint,
            )
        )
        return diags

    if "existing_materials" in review and review["existing_materials"] is not None:
        val = review["existing_materials"]
        if not isinstance(val, list) or not all(isinstance(x, str) and x.strip() for x in val):
            diags.append(
                Diagnostic(
                    "EXT_IFACE_REVIEW_FIELD_INVALID",
                    Severity.ERROR,
                    "external_interfaces_review.existing_materials must be a list of non-empty strings when provided.",
                    path=rel,
                )
            )

    if status in ("NONE", "DEFERRED_TO_STAGE_07"):
        if not str(review.get("reason") or "").strip():
            diags.append(
                Diagnostic(
                    "EXT_IFACE_REVIEW_REASON_MISSING",
                    Severity.ERROR,
                    f"external_interfaces_review.reason is required when status={status!r}.",
                    path=rel,
                    fix_hint="Provide a clear reason explaining why no external interfaces exist or why confirmation is deferred to Stage 07.",
                )
            )
        return diags

    if not str(review.get("summary") or "").strip():
        diags.append(
            Diagnostic(
                "EXT_IFACE_REVIEW_SUMMARY_MISSING",
                Severity.ERROR,
                "external_interfaces_review.summary must summarize the confirmed external interface materials and constraints.",
                path=rel,
                fix_hint=fix_hint,
            )
        )

    materials = review.get("materials")
    if not isinstance(materials, list) or not materials:
        diags.append(
            Diagnostic(
                "EXT_IFACE_MATERIALS_EMPTY",
                Severity.ERROR,
                "external_interfaces_review.materials must list at least one confirmed interface document/spec when status='CONFIRMED'.",
                path=rel,
                fix_hint=fix_hint,
            )
        )
    else:
        for idx, mat in enumerate(materials, start=1):
            if (
                not isinstance(mat, dict)
                or not str(mat.get("name") or "").strip()
                or not str(mat.get("reference") or "").strip()
            ):
                diags.append(
                    Diagnostic(
                        "EXT_IFACE_MATERIAL_INVALID",
                        Severity.ERROR,
                        f"external_interfaces_review.materials[{idx}] requires non-empty name and reference (doc path, URL, or spec).",
                        path=rel,
                    )
                )

    questions = review.get("questions_asked")
    if not isinstance(questions, list) or not questions:
        diags.append(
            Diagnostic(
                "EXT_IFACE_QUESTIONS_EMPTY",
                Severity.ERROR,
                "external_interfaces_review.questions_asked must record at least one external-interface question and user answer.",
                path=rel,
                fix_hint=fix_hint,
            )
        )
    else:
        for idx, q in enumerate(questions, start=1):
            if (
                not isinstance(q, dict)
                or not str(q.get("question") or "").strip()
                or not str(q.get("answer") or "").strip()
            ):
                diags.append(
                    Diagnostic(
                        "EXT_IFACE_QUESTION_INVALID",
                        Severity.ERROR,
                        f"external_interfaces_review.questions_asked[{idx}] requires non-empty question and answer.",
                        path=rel,
                    )
                )

    return diags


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

    diags.extend(validate_requirements_discovery(doc.get("requirements_discovery"), rel=rel, required=True))
    diags.extend(validate_competitor_research(doc.get("competitor_research"), rel=rel, required=True))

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

    for fl in flows:
        if not isinstance(fl, dict):
            continue
        for node in fl.get("nodes") or []:
            if not isinstance(node, dict):
                continue
            nid = str(node.get("id") or "?")
            raw_next = node.get("next")
            if raw_next is None or raw_next == "":
                continue
            next_list = raw_next if isinstance(raw_next, list) else [raw_next]
            for nxt in next_list:
                nxt_s = str(nxt or "").strip()
                if nxt_s and nxt_s not in node_ids:
                    diags.append(
                        Diagnostic(
                            "IR_NODE_NEXT_REF",
                            Severity.ERROR,
                            f"Node {nid} next points to unknown node {nxt_s!r}",
                            path=rel,
                        )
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
        if not str(do.get("owner") or "").strip():
            diags.append(
                Diagnostic(
                    "IR_DO_OWNER_MISSING",
                    Severity.ERROR,
                    f"Data object {did} must declare a non-empty owner service/module.",
                    path=rel,
                )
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
        if not str(br.get("statement") or "").strip():
            diags.append(
                Diagnostic(
                    "IR_BR_STATEMENT_MISSING",
                    Severity.ERROR,
                    f"Business rule {bid} requires a non-empty statement.",
                    path=rel,
                )
            )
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
        track_raw = ch.get("track")
        if track_raw is not None and str(track_raw).strip().lower() not in ("full", "standard", "micro"):
            diags.append(
                Diagnostic(
                    "IR_ROADMAP_TRACK_INVALID",
                    Severity.ERROR,
                    f"Change {cid!r} has invalid track {track_raw!r} (expected full, standard, or micro).",
                    path=rel,
                )
            )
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


_EXTERNAL_REF_PREFIXES = ("mcp:", "sketch:", "mastergo:", "pixso:", "lanhu:", "stitch:", "url:")


def is_external_design_ref(reference: str) -> bool:
    """Return True when `reference` is a URI/external design handle rather than a local workspace path."""
    ref = str(reference or "").strip()
    if not ref:
        return False
    if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", ref):
        return True
    return ref.lower().startswith(_EXTERNAL_REF_PREFIXES)


def validate_design_source(
    design_source: Any,
    *,
    rel: str,
    root: Path | None = None,
    required: bool = False,
) -> list[Diagnostic]:
    """Validate Stage 06 prototype provenance decision when a Change involves frontend page development.

    Required decision:
      1. `mode`: `user-provided` or `generated`
      2. When `mode == "generated"`: `generator` must be `mcp` (with non-empty `mcp_server`) or `html`
      3. When `required=True`: non-empty `reference` (local file path must exist when `root` is supplied)
    """
    fix_all = (
        "Ask the user whether the prototype is user-provided or generated; "
        "if generated, ask whether to use an MCP tool (and which MCP server) or HTML generation, "
        "then run `digoo workflow set-design-source --change-id <cid> --mode <mode> "
        "[--generator <mcp|html> [--mcp-server <name>]] --reference <path-or-uri>`."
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
    ref = str(design_source.get("reference") or "").strip()
    if required and not ref:
        diags.append(
            Diagnostic(
                "IR_DESIGN_SOURCE_REF_MISSING",
                Severity.ERROR,
                "design_source.reference is required when the Change involves frontend page development (prototype path, URL, or design frame ID).",
                path=rel,
                fix_hint="Pass --reference <path-or-uri> to `digoo workflow set-design-source`.",
            )
        )
    elif ref and root is not None and not is_external_design_ref(ref):
        target_part = ref.split("#", 1)[0].split("?", 1)[0]
        if target_part and not (Path(root) / target_part).exists():
            diags.append(
                Diagnostic(
                    "IR_DESIGN_SOURCE_REF_NOT_FOUND",
                    Severity.ERROR,
                    f"design_source.reference local path does not exist: {ref!r}.",
                    path=rel,
                    fix_hint="Verify the prototype file exists in the repository or use an external URI (e.g. https://, mcp://).",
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
    return validate_design_source(doc.get("design_source"), rel=rel, root=root, required=required)


def _strip_ref_fragment(ref: str) -> str:
    return str(ref or "").strip().replace("\\", "/").split("#", 1)[0].split("?", 1)[0]


def _is_requirement_ir_artifact(ref: str, change_id: str | None) -> bool:
    clean = _strip_ref_fragment(ref).rstrip("/")
    if not clean:
        return False
    if clean == IR_DOMAIN_REL:
        return True
    if change_id:
        return clean == f"{IR_CHANGES_DIR_REL}/{change_id}.json"
    return clean.startswith(f"{IR_CHANGES_DIR_REL}/") and clean.endswith(".json")


def _is_prototype_artifact(
    ref: str,
    change_id: str | None,
    design_source: dict[str, Any] | None,
    pages: list[Any] | None,
) -> bool:
    raw = str(ref or "").strip()
    if not raw:
        return False
    if is_external_design_ref(raw):
        return True
    clean = _strip_ref_fragment(raw).rstrip("/")
    if not clean:
        return False
    # Editing ui-audit.md alone does not count as modifying the prototype itself
    if clean.endswith("/design/ui-audit.md") or (change_id and clean == f"changes/{change_id}/design/ui-audit.md"):
        return False
    if isinstance(design_source, dict):
        ds_ref = str(design_source.get("reference") or "").strip()
        if ds_ref and not is_external_design_ref(ds_ref):
            ds_clean = _strip_ref_fragment(ds_ref).rstrip("/")
            if clean == ds_clean or (ds_clean and clean.startswith(ds_clean + "/")):
                return True
    for p in pages or []:
        if isinstance(p, dict):
            pref = str(p.get("prototype_ref") or "").strip()
            if pref and not is_external_design_ref(pref):
                p_clean = _strip_ref_fragment(pref).rstrip("/")
                if clean == p_clean or (p_clean and clean.startswith(p_clean + "/")):
                    return True
    if change_id and clean.startswith(f"changes/{change_id}/design/"):
        return True
    return clean.lower().endswith((".html", ".htm", ".css", ".svg", ".fig", ".sketch", ".pen"))


def prototype_consistency_has_requirement_updates(doc: dict[str, Any] | None) -> bool:
    """Return True when Stage 06 reconciliation resolved any discrepancy by updating requirements."""
    if not isinstance(doc, dict):
        return False
    pcr = doc.get("prototype_consistency_review")
    if not isinstance(pcr, dict):
        return False
    for item in pcr.get("discrepancies") or []:
        if isinstance(item, dict) and str(item.get("resolution") or "").strip().upper() in (
            "UPDATE_REQUIREMENTS",
            "UPDATE_BOTH",
        ):
            return True
    return False


def validate_prototype_consistency_review(
    review: Any,
    *,
    rel: str,
    root: Path | None = None,
    change_id: str | None = None,
    design_source: dict[str, Any] | None = None,
    pages: list[Any] | None = None,
    required: bool = False,
) -> list[Diagnostic]:
    """Validate Stage 06 prototype-vs-requirements reconciliation and user confirmation.

    Stage 06 cannot finish until the prototype matches requirements (`status == 'CONSISTENT'`)
    with discrepancies presented as a grouped numbered checklist for user confirmation,
    recorded individually with user answers, modified on the corresponding prototype/requirements
    artifacts, and marked `status == 'RESOLVED'`.
    """
    fix_all = (
        "After finishing the prototype, reconcile it against Stage 05 Change IR/proposal.md and Stage 02 domain "
        "requirements. Present all discrepancies to the user as a grouped numbered checklist for confirmation, "
        "record each item's decision individually, modify the prototype and/or requirements "
        "(UPDATE_PROTOTYPE | UPDATE_REQUIREMENTS + `digoo ir render` | UPDATE_BOTH), re-verify consistency, "
        "and record prototype_consistency_review={status: 'CONSISTENT', checked_against: [...], summary: '...', "
        "discrepancies: []} (or every discrepancy item with id, requirement_desc, prototype_desc, question, "
        "user_answer, resolution, modified_artifacts[], status: 'RESOLVED')."
    )
    if review is None:
        if required:
            return [
                Diagnostic(
                    "PROTO_CONSISTENCY_MISSING",
                    Severity.ERROR,
                    f"Missing prototype_consistency_review in {rel}; reconcile prototype against requirements before finishing Stage 06.",
                    path=rel,
                    fix_hint=fix_all,
                )
            ]
        return []
    if not isinstance(review, dict):
        return [
            Diagnostic(
                "PROTO_CONSISTENCY_FORMAT",
                Severity.ERROR,
                f"prototype_consistency_review must be a JSON object in {rel}.",
                path=rel,
                fix_hint=fix_all,
            )
        ]

    diags: list[Diagnostic] = []
    hit = _has_placeholder(review)
    if hit:
        diags.append(
            Diagnostic(
                "IR_PLACEHOLDER",
                Severity.ERROR,
                f"Unresolved placeholder {hit!r} in prototype_consistency_review",
                path=rel,
            )
        )

    status = str(review.get("status") or "").strip().upper()
    if status not in PROTO_CONSISTENCY_STATUSES:
        diags.append(
            Diagnostic(
                "PROTO_CONSISTENCY_NOT_CONSISTENT",
                Severity.ERROR,
                f"prototype_consistency_review.status must be 'CONSISTENT' before closing Stage 06 (got {review.get('status')!r}).",
                path=rel,
                fix_hint=(
                    "Confirm every prototype-vs-requirements discrepancy one by one with the user, modify the "
                    "prototype and/or requirements until aligned, re-verify, and set status='CONSISTENT'."
                ),
            )
        )

    if not str(review.get("summary") or "").strip():
        diags.append(
            Diagnostic(
                "PROTO_CONSISTENCY_SUMMARY_MISSING",
                Severity.ERROR,
                "prototype_consistency_review.summary must summarize the prototype-vs-requirements reconciliation result.",
                path=rel,
                fix_hint=fix_all,
            )
        )

    checked_against = review.get("checked_against")
    if not isinstance(checked_against, list) or not checked_against or not all(
        isinstance(x, str) and x.strip() for x in checked_against
    ):
        diags.append(
            Diagnostic(
                "PROTO_CONSISTENCY_SOURCES_MISSING",
                Severity.ERROR,
                "prototype_consistency_review.checked_against must list at least one requirement source compared against the prototype.",
                path=rel,
                fix_hint="List checked requirement sources (e.g. ['.digoo/ir/changes/<cid>.json', 'changes/<cid>/proposal.md', '.digoo/ir/domain.json']).",
            )
        )

    if "checked_dimensions" in review and review["checked_dimensions"] is not None:
        dims = review["checked_dimensions"]
        if not isinstance(dims, list) or not all(isinstance(x, str) and x.strip() for x in dims):
            diags.append(
                Diagnostic(
                    "PROTO_CONSISTENCY_FIELD_INVALID",
                    Severity.ERROR,
                    "prototype_consistency_review.checked_dimensions must be a list of non-empty strings when provided.",
                    path=rel,
                )
            )

    discrepancies = review.get("discrepancies")
    if not isinstance(discrepancies, list):
        diags.append(
            Diagnostic(
                "PROTO_CONSISTENCY_DISCREPANCIES_INVALID",
                Severity.ERROR,
                "prototype_consistency_review.discrepancies must be a list ([] when no inconsistencies were found).",
                path=rel,
                fix_hint=fix_all,
            )
        )
        return diags

    seen_ids: set[str] = set()
    for idx, item in enumerate(discrepancies, start=1):
        if not isinstance(item, dict):
            diags.append(
                Diagnostic(
                    "PROTO_DISCREPANCY_FORMAT",
                    Severity.ERROR,
                    f"prototype_consistency_review.discrepancies[{idx}] must be a JSON object.",
                    path=rel,
                )
            )
            continue

        did = str(item.get("id") or "").strip()
        label = did or f"#{idx}"
        if not did or did in seen_ids:
            diags.append(
                Diagnostic(
                    "PROTO_DISCREPANCY_ID",
                    Severity.ERROR,
                    f"Invalid or duplicate discrepancy id {did!r} in prototype_consistency_review.discrepancies[{idx}].",
                    path=rel,
                )
            )
        if did:
            seen_ids.add(did)

        for opt_key in ("dimension", "requirement_ref", "prototype_ref"):
            if opt_key in item and item[opt_key] is not None:
                if not isinstance(item[opt_key], str) or not item[opt_key].strip():
                    diags.append(
                        Diagnostic(
                            "PROTO_DISCREPANCY_FIELD_INVALID",
                            Severity.ERROR,
                            f"discrepancy {label} field '{opt_key}' must be a non-empty string when provided.",
                            path=rel,
                        )
                    )

        req_desc = str(item.get("requirement_desc") or "").strip()
        proto_desc = str(item.get("prototype_desc") or "").strip()
        if not req_desc or not proto_desc:
            diags.append(
                Diagnostic(
                    "PROTO_DISCREPANCY_DESC_MISSING",
                    Severity.ERROR,
                    f"discrepancy {label} requires non-empty requirement_desc and prototype_desc stating both sides of the mismatch.",
                    path=rel,
                )
            )

        question = str(item.get("question") or "").strip()
        user_answer = str(item.get("user_answer") or item.get("answer") or "").strip()
        if not question or not user_answer:
            diags.append(
                Diagnostic(
                    "PROTO_DISCREPANCY_UNCONFIRMED",
                    Severity.ERROR,
                    f"discrepancy {label} must record both question and user_answer confirming this item individually with the user.",
                    path=rel,
                    fix_hint="Present unresolved discrepancies as a grouped numbered checklist for user confirmation and record each item's exact question and user_answer.",
                )
            )

        resolution = str(item.get("resolution") or "").strip().upper()
        if resolution not in PROTO_DISCREPANCY_RESOLUTIONS:
            diags.append(
                Diagnostic(
                    "PROTO_DISCREPANCY_RESOLUTION_INVALID",
                    Severity.ERROR,
                    f"discrepancy {label} has invalid resolution {item.get('resolution')!r}; expected UPDATE_PROTOTYPE, UPDATE_REQUIREMENTS, or UPDATE_BOTH.",
                    path=rel,
                    fix_hint="Discrepancies cannot be waived or deferred; resolve each item by updating prototype, requirements, or both until consistent.",
                )
            )

        d_status = str(item.get("status") or "").strip().upper()
        if d_status not in PROTO_DISCREPANCY_STATUSES:
            diags.append(
                Diagnostic(
                    "PROTO_DISCREPANCY_UNRESOLVED",
                    Severity.ERROR,
                    f"discrepancy {label} is not resolved (status={item.get('status')!r}); all discrepancies must be RESOLVED before closing Stage 06.",
                    path=rel,
                    fix_hint="Confirm with the user, apply the modification to prototype/requirements, re-verify consistency, and set status='RESOLVED'.",
                )
            )

        mod_arts = item.get("modified_artifacts")
        if not isinstance(mod_arts, list) or not mod_arts or not all(
            isinstance(x, str) and x.strip() for x in mod_arts
        ):
            diags.append(
                Diagnostic(
                    "PROTO_DISCREPANCY_ARTIFACTS_MISSING",
                    Severity.ERROR,
                    f"discrepancy {label} requires non-empty modified_artifacts[] listing the files or design URIs updated to resolve the mismatch.",
                    path=rel,
                )
            )
            continue

        cleaned_arts = [str(x).strip() for x in mod_arts]
        if root is not None:
            for art in cleaned_arts:
                if is_external_design_ref(art):
                    continue
                target_part = _strip_ref_fragment(art)
                if not target_part:
                    continue
                try:
                    full_p, _ = safe_resolve_under(root, target_part)
                except ProjectRootError as exc:
                    diags.append(
                        Diagnostic(
                            "PROTO_DISCREPANCY_ARTIFACT_UNSAFE",
                            Severity.ERROR,
                            f"discrepancy {label} modified_artifacts path {art!r} escapes project root: {exc}",
                            path=rel,
                        )
                    )
                    continue
                if not full_p.exists():
                    diags.append(
                        Diagnostic(
                            "PROTO_DISCREPANCY_ARTIFACT_NOT_FOUND",
                            Severity.ERROR,
                            f"discrepancy {label} modified_artifacts path does not exist: {art!r}.",
                            path=rel,
                            fix_hint="Apply the agreed modification to disk and list the real modified path or external design URI.",
                        )
                    )

        if resolution in ("UPDATE_PROTOTYPE", "UPDATE_BOTH"):
            if not any(_is_prototype_artifact(a, change_id, design_source, pages) for a in cleaned_arts):
                diags.append(
                    Diagnostic(
                        "PROTO_DISCREPANCY_PROTO_ARTIFACT_MISSING",
                        Severity.ERROR,
                        f"discrepancy {label} has resolution={resolution!r} but modified_artifacts[] does not include any prototype file or design URI (ui-audit.md alone is insufficient).",
                        path=rel,
                        fix_hint="Update the actual prototype file/design URI and list it in modified_artifacts[].",
                    )
                )

        if resolution in ("UPDATE_REQUIREMENTS", "UPDATE_BOTH"):
            if not any(_is_requirement_ir_artifact(a, change_id) for a in cleaned_arts):
                ir_hint = f"{IR_CHANGES_DIR_REL}/{change_id}.json" if change_id else ".digoo/ir/changes/<cid>.json"
                diags.append(
                    Diagnostic(
                        "PROTO_DISCREPANCY_REQ_ARTIFACT_MISSING",
                        Severity.ERROR,
                        f"discrepancy {label} has resolution={resolution!r} but modified_artifacts[] does not include Canonical requirements IR ({ir_hint} or {IR_DOMAIN_REL}).",
                        path=rel,
                        fix_hint=f"Update {ir_hint} (and run `digoo ir render` to sync proposal.md), then include {ir_hint} in modified_artifacts[].",
                    )
                )

    return diags


def validate_change_prototype_consistency(root: Path, change_id: str, *, required: bool = False) -> list[Diagnostic]:
    """Load Change IR and validate its Stage 06 `prototype_consistency_review` block."""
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
    return validate_prototype_consistency_review(
        doc.get("prototype_consistency_review"),
        rel=rel,
        root=root,
        change_id=cid,
        design_source=doc.get("design_source") if isinstance(doc.get("design_source"), dict) else None,
        pages=doc.get("pages") if isinstance(doc.get("pages"), list) else None,
        required=required,
    )


def validate_ui_actions(root: Path, change_id: str, *, track: str | None = None) -> list[Diagnostic]:
    """Validate Stage 07 frontend UI pages, ui_actions, lifecycle init, query param coverage, and cross-references."""
    cid = validate_change_id(change_id)
    path = change_ir_path(root, cid)
    rel = f"{IR_CHANGES_DIR_REL}/{cid}.json"
    if not path.is_file():
        return [Diagnostic("IR_CHANGE_MISSING", Severity.ERROR, f"Missing Change IR: {rel}", path=rel)]
    try:
        doc = _load_json_dict(path)
    except IRValidationError as exc:
        return [Diagnostic("IR_CHANGE_PARSE", Severity.ERROR, str(exc), path=rel)]
    eff_track = (track or str(doc.get("track") or "full")).strip().lower()

    diags: list[Diagnostic] = []
    pages = [p for p in (doc.get("pages") or []) if isinstance(p, dict) and p.get("id")]
    page_ids: set[str] = set()
    for p in pages:
        pid = str(p["id"]).strip()
        if pid in page_ids:
            diags.append(Diagnostic("IR_PAGE_DUP", Severity.ERROR, f"Duplicate page id: {pid!r}", path=rel))
        page_ids.add(pid)
        for str_key in ("prototype_ref", "tokens_ref", "component_path"):
            if str_key in p and p[str_key] is not None:
                val = p[str_key]
                if not isinstance(val, str) or not val.strip():
                    diags.append(
                        Diagnostic(
                            "IR_PAGE_FIELD_INVALID",
                            Severity.ERROR,
                            f"page {pid} field '{str_key}' must be a non-empty string when provided.",
                            path=rel,
                        )
                    )
        for list_key in ("layout_regions", "states", "non_ui_params"):
            if list_key in p and p[list_key] is not None:
                val = p[list_key]
                if not isinstance(val, list) or not all(isinstance(x, str) and x.strip() for x in val):
                    diags.append(
                        Diagnostic(
                            "IR_PAGE_FIELD_INVALID",
                            Severity.ERROR,
                            f"page {pid} field '{list_key}' must be a list of non-empty strings when provided.",
                            path=rel,
                        )
                    )
        if "controls" in p and p["controls"] is not None:
            raw_controls = p["controls"]
            if not isinstance(raw_controls, list):
                diags.append(
                    Diagnostic(
                        "IR_CONTROL_INVALID",
                        Severity.ERROR,
                        f"page {pid} field 'controls' must be a list of control objects.",
                        path=rel,
                    )
                )
    actions = [a for a in (doc.get("ui_actions") or []) if isinstance(a, dict)]
    if not pages:
        diags.append(Diagnostic("IR_PAGES_EMPTY", Severity.ERROR, "Frontend UI Change must declare pages[]", path=rel))
    if not actions:
        diags.append(Diagnostic("IR_UI_ACTIONS_EMPTY", Severity.ERROR, "Frontend UI Change must declare ui_actions[]", path=rel))
        return diags

    # Load OpenAPI operationIds & business query params when available for cross-reference verification
    known_ops: set[str] | None = None
    op_query_params: dict[str, set[str]] = {}
    oa_path = _has_openapi_file(root, cid)
    if oa_path is not None and not _openapi_declares_none(oa_path):
        try:
            from digoo.analyzers.openapi import ENVELOPE_FIELDS, QUERY_ENVELOPE_PARAMS, validate_openapi_contract

            _, ops = validate_openapi_contract(oa_path)
            known_ops = set(ops)
            for op_id, meta in ops.items():
                qset = (meta.get("query") or set()) - QUERY_ENVELOPE_PARAMS - ENVELOPE_FIELDS
                if qset:
                    op_query_params[op_id] = qset
        except Exception:
            known_ops = None
            op_query_params = {}

    seen_actions: set[str] = set()
    lifecycle_pages: set[str] = set()
    actions_by_page: dict[str, list[dict[str, Any]]] = {}
    for a in actions:
        aid = str(a.get("id") or "").strip()
        if aid:
            if aid in seen_actions:
                diags.append(Diagnostic("IR_UI_ACTION_DUP", Severity.ERROR, f"Duplicate ui_action id: {aid!r}", path=rel))
            seen_actions.add(aid)
        pid = str(a.get("page_id") or "").strip()
        if pid:
            actions_by_page.setdefault(pid, []).append(a)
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
        for str_key in ("label", "pre_state", "post_state", "navigates_to"):
            if str_key in a and a[str_key] is not None:
                val = a[str_key]
                if not isinstance(val, str) or not val.strip():
                    diags.append(
                        Diagnostic(
                            "IR_UI_ACTION_FIELD_INVALID",
                            Severity.ERROR,
                            f"ui_action {aid or '?'} field '{str_key}' must be a non-empty string when provided.",
                            path=rel,
                        )
                    )
        if "operation_sequence" in a and a["operation_sequence"] is not None:
            raw_seq = a["operation_sequence"]
            if not isinstance(raw_seq, list) or not all(isinstance(x, str) and x.strip() for x in raw_seq):
                diags.append(
                    Diagnostic(
                        "IR_UI_ACTION_FIELD_INVALID",
                        Severity.ERROR,
                        f"ui_action {aid or '?'} field 'operation_sequence' must be a list of non-empty strings.",
                        path=rel,
                    )
                )
        if "fixed_params" in a and a["fixed_params"] is not None:
            raw_fp = a["fixed_params"]
            if is_filter_action(a):
                diags.append(
                    Diagnostic(
                        "IR_UI_ACTION_FIELD_INVALID",
                        Severity.ERROR,
                        f"ui_action {aid or '?'} is a filter/search action and cannot declare 'fixed_params'; use pages[].controls[] and pages[].non_ui_params[].",
                        path=rel,
                    )
                )
            elif isinstance(raw_fp, list):
                if not all(isinstance(x, str) and x.strip() for x in raw_fp):
                    diags.append(
                        Diagnostic(
                            "IR_UI_ACTION_FIELD_INVALID",
                            Severity.ERROR,
                            f"ui_action {aid or '?'} field 'fixed_params' list must contain non-empty strings.",
                            path=rel,
                        )
                    )
            elif isinstance(raw_fp, dict):
                if not all(isinstance(k, str) and k.strip() for k in raw_fp):
                    diags.append(
                        Diagnostic(
                            "IR_UI_ACTION_FIELD_INVALID",
                            Severity.ERROR,
                            f"ui_action {aid or '?'} field 'fixed_params' object keys must be non-empty strings.",
                            path=rel,
                        )
                    )
            else:
                diags.append(
                    Diagnostic(
                        "IR_UI_ACTION_FIELD_INVALID",
                        Severity.ERROR,
                        f"ui_action {aid or '?'} field 'fixed_params' must be a list of param names or an object.",
                        path=rel,
                    )
                )
        for op_id in action_operations(a):
            if known_ops is not None and op_id not in known_ops:
                diags.append(
                    Diagnostic(
                        "IR_UI_ACTION_OP_REF",
                        Severity.ERROR,
                        f"ui_action {aid or '?'} references unknown OpenAPI operationId {op_id!r}",
                        path=rel,
                        fix_hint=f"Declare operationId `{op_id}` in OpenAPI or fix ui_actions[].operation_id/operation_sequence.",
                    )
                )

    # Validate structured page controls[] (independent of max_ui_actions budget)
    seen_control_ids: set[str] = set()
    actions_with_controls: set[str] = set()
    for p in pages:
        pid = str(p["id"]).strip()
        raw_controls = p.get("controls")
        if not isinstance(raw_controls, list):
            continue
        page_control_ids: set[str] = set()
        page_valid_controls: list[tuple[str, dict[str, Any]]] = []
        for idx, ctrl in enumerate(raw_controls, start=1):
            if not isinstance(ctrl, dict):
                diags.append(
                    Diagnostic(
                        "IR_CONTROL_INVALID",
                        Severity.ERROR,
                        f"page {pid} controls[{idx}] must be a JSON object.",
                        path=rel,
                    )
                )
                continue
            ctrl_id = str(ctrl.get("id") or "").strip()
            ctrl_label = str(ctrl.get("label") or "").strip()
            if not ctrl_id or not ctrl_label:
                diags.append(
                    Diagnostic(
                        "IR_CONTROL_INVALID",
                        Severity.ERROR,
                        f"page {pid} controls[{idx}] requires non-empty 'id' and 'label'.",
                        path=rel,
                    )
                )
                continue
            if ctrl_id in seen_control_ids:
                diags.append(
                    Diagnostic(
                        "IR_CONTROL_DUP",
                        Severity.ERROR,
                        f"Duplicate control id across pages: {ctrl_id!r}",
                        path=rel,
                    )
                )
            seen_control_ids.add(ctrl_id)
            page_control_ids.add(ctrl_id)
            page_valid_controls.append((ctrl_id, ctrl))
            for str_key in ("region", "kind", "binds_query_param", "dom_marker", "prototype_ref", "action_id"):
                if str_key in ctrl and ctrl[str_key] is not None:
                    val = ctrl[str_key]
                    if not isinstance(val, str) or not val.strip():
                        diags.append(
                            Diagnostic(
                                "IR_CONTROL_INVALID",
                                Severity.ERROR,
                                f"page {pid} control {ctrl_id!r} field '{str_key}' must be a non-empty string when provided.",
                                path=rel,
                            )
                        )
            if "trigger" in ctrl and ctrl["trigger"] is not None:
                trig = ctrl["trigger"]
                if not isinstance(trig, str) or trig.strip() not in CONTROL_TRIGGERS:
                    allowed = ", ".join(sorted(CONTROL_TRIGGERS))
                    diags.append(
                        Diagnostic(
                            "IR_CONTROL_INVALID",
                            Severity.ERROR,
                            f"page {pid} control {ctrl_id!r} field 'trigger' must be one of: {allowed}.",
                            path=rel,
                        )
                    )
            if "debounce_ms" in ctrl and ctrl["debounce_ms"] is not None:
                deb = ctrl["debounce_ms"]
                if not isinstance(deb, int) or isinstance(deb, bool) or deb < 0:
                    diags.append(
                        Diagnostic(
                            "IR_CONTROL_INVALID",
                            Severity.ERROR,
                            f"page {pid} control {ctrl_id!r} field 'debounce_ms' must be a non-negative integer.",
                            path=rel,
                        )
                    )
            if "options_enum" in ctrl and ctrl["options_enum"] is not None:
                enums = ctrl["options_enum"]
                if not isinstance(enums, list) or not enums or not all(
                    isinstance(x, (str, int, float)) and str(x).strip() for x in enums
                ):
                    diags.append(
                        Diagnostic(
                            "IR_CONTROL_INVALID",
                            Severity.ERROR,
                            f"page {pid} control {ctrl_id!r} field 'options_enum' must be a non-empty list of scalar values.",
                            path=rel,
                        )
                    )
            act_ref = str(ctrl.get("action_id") or "").strip()
            if act_ref:
                if act_ref not in seen_actions:
                    diags.append(
                        Diagnostic(
                            "IR_CONTROL_ACTION_REF",
                            Severity.ERROR,
                            f"page {pid} control {ctrl_id!r} references unknown ui_action id {act_ref!r}.",
                            path=rel,
                        )
                    )
                else:
                    actions_with_controls.add(act_ref)
        for ctrl_id, ctrl in page_valid_controls:
            for list_key in ("resets", "depends_on"):
                if list_key not in ctrl or ctrl[list_key] is None:
                    continue
                raw_refs = ctrl[list_key]
                if not isinstance(raw_refs, list) or not all(isinstance(x, str) and x.strip() for x in raw_refs):
                    diags.append(
                        Diagnostic(
                            "IR_CONTROL_INVALID",
                            Severity.ERROR,
                            f"page {pid} control {ctrl_id!r} field '{list_key}' must be a list of non-empty control id strings.",
                            path=rel,
                        )
                    )
                    continue
                for ref_id_raw in raw_refs:
                    ref_id = ref_id_raw.strip()
                    if ref_id == ctrl_id:
                        diags.append(
                            Diagnostic(
                                "IR_CONTROL_REF",
                                Severity.ERROR,
                                f"page {pid} control {ctrl_id!r} field '{list_key}' cannot reference itself.",
                                path=rel,
                            )
                        )
                    elif ref_id not in page_control_ids:
                        diags.append(
                            Diagnostic(
                                "IR_CONTROL_REF",
                                Severity.ERROR,
                                f"page {pid} control {ctrl_id!r} field '{list_key}' references unknown same-page control id {ref_id!r}.",
                                path=rel,
                            )
                        )

    # Reject (full) / warn (standard|micro) on coarse multi-control actions that bundle 3+ items without pages[].controls[]
    coarse_sev = Severity.ERROR if eff_track == "full" else Severity.WARN
    for a in actions:
        if str(a.get("element_type") or "").lower() == "lifecycle":
            continue
        aid = str(a.get("id") or "").strip()
        label = str(a.get("label") or "").strip()
        parts = [seg.strip() for seg in label.split("/") if seg.strip()]
        has_sub = isinstance(a.get("sub_controls"), list) and len(a["sub_controls"]) > 0
        if len(parts) >= 3 and aid not in actions_with_controls and not has_sub:
            diags.append(
                Diagnostic(
                    "IR_UI_ACTION_COARSE",
                    coarse_sev,
                    f"ui_action {aid or '?'} bundles {len(parts)} controls in label {label!r} without structured pages[].controls[] entries.",
                    path=rel,
                    fix_hint=(
                        f"Unpack each control into pages[].controls[] referencing action_id='{aid}' "
                        "(controls[] is exempt from max_ui_actions budget)."
                    ),
                )
            )

    # Require Stage 07 pages calling OpenAPI ops with business query params to claim every param explicitly
    if op_query_params:
        waived_params: set[str] = set()
        for uxd in doc.get("ux_deviations") or []:
            if isinstance(uxd, dict) and str(uxd.get("approved_by") or "").strip():
                for wp in uxd.get("waived_params") or []:
                    if str(wp).strip():
                        waived_params.add(str(wp).strip())
        qp_sev = Severity.ERROR if eff_track == "full" else Severity.WARN
        for p in pages:
            pid = str(p["id"]).strip()
            req_params = page_required_query_params(actions_by_page.get(pid, []), op_query_params)
            if not req_params:
                continue
            declared_params: set[str] = {
                str(x).strip() for x in (p.get("non_ui_params") or []) if str(x).strip()
            } | waived_params
            for ctrl in p.get("controls") or []:
                if isinstance(ctrl, dict) and str(ctrl.get("binds_query_param") or "").strip():
                    declared_params.add(str(ctrl["binds_query_param"]).strip())
            missing_params = [qp for qp in req_params if qp not in declared_params]
            if missing_params:
                diags.append(
                    Diagnostic(
                        "IR_PAGE_QUERY_PARAM_UNDECLARED",
                        qp_sev,
                        f"Page {pid} calls OpenAPI op(s) with undeclared business query param(s): {', '.join(missing_params)}.",
                        path=rel,
                        fix_hint=(
                            "Claim each param in pages[].controls[].binds_query_param or pages[].non_ui_params[] "
                            "(or set ui_actions[].fixed_params on non-filter summary widgets)."
                        ),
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


def _resolve_nav_page(nav_target: str, page_ids: set[str], route_to_page: dict[str, str]) -> str:
    tok = str(nav_target or "").strip()
    if not tok:
        return ""
    if tok in page_ids:
        return tok
    if tok in route_to_page:
        return route_to_page[tok]
    return ""


def _is_ordered_subsequence(expected: list[str], actual: list[str]) -> bool:
    it = iter(actual)
    return all(item in it for item in expected)


def validate_journey_reachability(root: Path, change_id: str) -> list[Diagnostic]:
    """Validate Stage 07 user_journeys[], orchestration alignment, state reachability, and positive UI test coverage."""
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
    page_by_id = {str(p["id"]).strip(): p for p in pages}
    page_ids = set(page_by_id)
    route_to_page = {
        str(p["route"]).strip(): str(p["id"]).strip()
        for p in pages
        if str(p.get("route") or "").strip()
    }

    actions = [a for a in (doc.get("ui_actions") or []) if isinstance(a, dict)]
    action_by_id = {str(a["id"]).strip(): a for a in actions if str(a.get("id") or "").strip()}
    ac_ids = {str(ac["id"]).strip() for ac in (doc.get("acceptance_criteria") or []) if isinstance(ac, dict) and ac.get("id")}
    tcs = [t for t in (doc.get("test_cases") or []) if isinstance(t, dict)]
    tc_by_id = {str(t["id"]).strip(): t for t in tcs if str(t.get("id") or "").strip()}

    known_flows: set[str] | None = None
    if domain_ir_path(root).is_file():
        try:
            dom = _load_json_dict(domain_ir_path(root))
            known_flows = {str(fl.get("id")).strip() for fl in (dom.get("flows") or []) if isinstance(fl, dict) and fl.get("id")}
        except IRValidationError:
            known_flows = None

    # 1. Page-local action precondition state reachability check
    for pid, pdoc in sorted(page_by_id.items()):
        page_actions = [a for a in actions if str(a.get("page_id") or "").strip() == pid]
        initial_states = set(INITIAL_STATE_HINTS)
        raw_states = [str(s).strip() for s in (pdoc.get("states") or []) if str(s).strip()]
        if raw_states:
            initial_states.add(raw_states[0])
        for a in page_actions:
            if str(a.get("element_type") or "").lower() == "lifecycle":
                ps = str(a.get("post_state") or "").strip()
                if ps:
                    initial_states.add(ps)

        for a in page_actions:
            aid = str(a.get("id") or a.get("element_id") or "?").strip()
            pre = str(a.get("pre_state") or "").strip()
            if not pre or pre in initial_states:
                continue
            producers = [
                cand for cand in page_actions
                if str(cand.get("post_state") or "").strip() == pre
                and str(cand.get("id") or "").strip() != str(a.get("id") or "").strip()
            ]
            if not producers:
                diags.append(
                    Diagnostic(
                        "IR_ACTION_UNREACHABLE_STATE",
                        Severity.ERROR,
                        f"ui_action {aid!r} on {pid} requires pre_state {pre!r}, but no action on {pid} produces post_state {pre!r}.",
                        path=rel,
                        fix_hint=f"Declare an action producing post_state={pre!r} on {pid}, combine via operation_sequence[], or align pre_state.",
                    )
                )
            else:
                navs_away = []
                for prod in producers:
                    nav_raw = str(prod.get("navigates_to") or "").strip()
                    if not nav_raw:
                        navs_away = []
                        break
                    resolved_nav = _resolve_nav_page(nav_raw, page_ids, route_to_page)
                    if resolved_nav == pid or nav_raw == str(pdoc.get("route") or "").strip():
                        navs_away = []
                        break
                    navs_away.append(str(prod.get("id") or prod.get("handler") or "?"))
                if navs_away:
                    diags.append(
                        Diagnostic(
                            "IR_ACTION_UNREACHABLE_STATE",
                            Severity.ERROR,
                            f"ui_action {aid!r} on {pid} requires pre_state {pre!r}, but every producer ({', '.join(navs_away)}) immediately navigates away from {pid}.",
                            path=rel,
                            fix_hint="Orchestrate follow-up API inside the producer's operation_sequence[], delay navigation, or move the action to the destination page.",
                        )
                    )

    # 2. User journeys validation
    journeys = [j for j in (doc.get("user_journeys") or []) if isinstance(j, dict)]
    if not journeys:
        diags.append(
            Diagnostic(
                "IR_JOURNEYS_EMPTY",
                Severity.ERROR,
                "Frontend UI Change must declare at least one user journey in user_journeys[] (JRN-001...).",
                path=rel,
                fix_hint="Add user_journeys[] describing end-to-end user clicks, expected_api_calls, expected_terminal_state, and verified_by_tc_ids.",
            )
        )
        return diags

    seen_journeys: set[str] = set()
    for j in journeys:
        jid = str(j.get("id") or "").strip()
        if not jid or jid in seen_journeys:
            diags.append(Diagnostic("IR_JOURNEY_ID", Severity.ERROR, f"Invalid/duplicate user_journey id: {jid!r}", path=rel))
            continue
        seen_journeys.add(jid)

        if not str(j.get("title") or "").strip():
            diags.append(Diagnostic("IR_JOURNEY_TITLE", Severity.ERROR, f"user_journey {jid!r} requires non-empty title", path=rel))
        if not str(j.get("expected_terminal_state") or "").strip():
            diags.append(
                Diagnostic(
                    "IR_JOURNEY_TERMINAL_MISSING",
                    Severity.ERROR,
                    f"user_journey {jid!r} requires non-empty expected_terminal_state",
                    path=rel,
                )
            )
        flow_ref = str(j.get("flow_ref") or "").strip()
        if flow_ref and known_flows is not None and flow_ref not in known_flows:
            diags.append(
                Diagnostic(
                    "IR_JOURNEY_FLOW_REF",
                    Severity.ERROR,
                    f"user_journey {jid!r} references unknown domain flow {flow_ref!r}",
                    path=rel,
                )
            )
        for acid in j.get("ac_ids") or []:
            if ac_ids and str(acid).strip() not in ac_ids:
                diags.append(
                    Diagnostic(
                        "IR_JOURNEY_AC_REF",
                        Severity.ERROR,
                        f"user_journey {jid!r} references unknown AC {acid!r}",
                        path=rel,
                    )
                )

        entry_page = str(j.get("entry_page") or "").strip()
        if not entry_page or (page_ids and entry_page not in page_ids):
            diags.append(
                Diagnostic(
                    "IR_JOURNEY_ENTRY_PAGE",
                    Severity.ERROR,
                    f"user_journey {jid!r} has invalid entry_page {entry_page!r}",
                    path=rel,
                )
            )

        steps = j.get("steps") or []
        if not isinstance(steps, list) or not steps:
            diags.append(
                Diagnostic("IR_JOURNEY_STEPS_EMPTY", Severity.ERROR, f"user_journey {jid!r} must declare non-empty steps[]", path=rel)
            )
        else:
            max_clicks = j.get("max_user_clicks")
            if isinstance(max_clicks, int) and max_clicks > 0 and len(steps) > max_clicks:
                diags.append(
                    Diagnostic(
                        "IR_JOURNEY_CLICK_BUDGET",
                        Severity.ERROR,
                        f"user_journey {jid!r} has {len(steps)} step(s) exceeding max_user_clicks ({max_clicks}).",
                        path=rel,
                        fix_hint="Combine sequential backend calls in one action's operation_sequence[] or document an approved ux_deviations[] entry.",
                    )
                )

            cur_page = entry_page
            for idx, st in enumerate(steps, start=1):
                if not isinstance(st, dict):
                    diags.append(Diagnostic("IR_JOURNEY_STEP_FORMAT", Severity.ERROR, f"{jid} step {idx} must be an object", path=rel))
                    continue
                spage = str(st.get("page_id") or "").strip()
                if spage and page_ids and spage not in page_ids:
                    diags.append(
                        Diagnostic("IR_JOURNEY_STEP_PAGE_REF", Severity.ERROR, f"{jid} step {idx} references unknown page_id {spage!r}", path=rel)
                    )
                elif spage and cur_page and spage != cur_page:
                    diags.append(
                        Diagnostic(
                            "IR_JOURNEY_PAGE_DISCONNECT",
                            Severity.ERROR,
                            f"{jid} step {idx} expects page {spage!r}, but previous step ended on {cur_page!r}.",
                            path=rel,
                            fix_hint="Align step.page_id with previous step's navigates_to / next_page or combine actions.",
                        )
                    )

                act_id = str(st.get("trigger_action_id") or "").strip()
                act = action_by_id.get(act_id)
                if not act_id or act is None:
                    diags.append(
                        Diagnostic(
                            "IR_JOURNEY_ACTION_REF",
                            Severity.ERROR,
                            f"{jid} step {idx} references unknown trigger_action_id {act_id!r}",
                            path=rel,
                        )
                    )
                    continue

                act_page = str(act.get("page_id") or "").strip()
                effective_step_page = spage or cur_page
                if effective_step_page and act_page and act_page != effective_step_page:
                    diags.append(
                        Diagnostic(
                            "IR_JOURNEY_PAGE_DISCONNECT",
                            Severity.ERROR,
                            f"{jid} step {idx} triggers {act_id!r} (belongs to {act_page}) while user is on {effective_step_page}.",
                            path=rel,
                        )
                    )

                expected_calls = [str(x).strip() for x in (st.get("expected_api_calls") or []) if str(x).strip()]
                if expected_calls:
                    actual_ops = action_operations(act)
                    if not _is_ordered_subsequence(expected_calls, actual_ops):
                        diags.append(
                            Diagnostic(
                                "IR_JOURNEY_ORCHESTRATION_GAP",
                                Severity.ERROR,
                                f"{jid} step {idx} ({act_id}) expects API sequence {expected_calls}, but action declares {actual_ops}.",
                                path=rel,
                                fix_hint=f"Set ui_actions[{act_id}].operation_sequence = {expected_calls!r} so one click drives the full orchestration.",
                            )
                        )

                act_nav_raw = str(act.get("navigates_to") or "").strip()
                act_nav_page = _resolve_nav_page(act_nav_raw, page_ids, route_to_page)
                step_next_page = str(st.get("next_page") or "").strip()
                if step_next_page and page_ids and step_next_page not in page_ids:
                    diags.append(
                        Diagnostic("IR_JOURNEY_STEP_PAGE_REF", Severity.ERROR, f"{jid} step {idx} has unknown next_page {step_next_page!r}", path=rel)
                    )
                elif step_next_page and act_nav_page and step_next_page != act_nav_page:
                    diags.append(
                        Diagnostic(
                            "IR_JOURNEY_NAV_CONFLICT",
                            Severity.ERROR,
                            f"{jid} step {idx} expects next_page={step_next_page!r}, but action {act_id!r} navigates_to {act_nav_page!r}.",
                            path=rel,
                        )
                    )
                if step_next_page:
                    cur_page = step_next_page
                elif act_nav_page:
                    cur_page = act_nav_page
                elif spage:
                    cur_page = spage

        # 3. Positive component/e2e behavioral test requirement per journey
        v_tcs = [str(x).strip() for x in (j.get("verified_by_tc_ids") or []) if str(x).strip()]
        has_positive_ui_tc = False
        for tcid in v_tcs:
            tc = tc_by_id.get(tcid)
            if tc is None:
                diags.append(
                    Diagnostic(
                        "IR_JOURNEY_TC_REF",
                        Severity.ERROR,
                        f"user_journey {jid!r} references unknown test_case {tcid!r}",
                        path=rel,
                    )
                )
                continue
            lvl = str(tc.get("level") or "unit").strip().lower()
            pol = str(tc.get("polarity") or "positive").strip().lower()
            if lvl in ("component", "e2e") and pol != "negative":
                has_positive_ui_tc = True
        if not has_positive_ui_tc:
            diags.append(
                Diagnostic(
                    "IR_JOURNEY_NO_POSITIVE_UI_TEST",
                    Severity.ERROR,
                    f"user_journey {jid!r} must be verified by at least one positive 'component' or 'e2e' test_case in verified_by_tc_ids[].",
                    path=rel,
                    fix_hint="Add a positive component/e2e test asserting user trigger, ordered API calls, and expected_terminal_state.",
                )
            )

    return diags


def validate_change_ir(
    root: Path,
    change_id: str,
    *,
    phase: str = "requirements",
    ac_budget: int = 30,
    max_pages: int = 0,
    max_ui_actions: int = 0,
    has_frontend_ui: bool = False,
    check_ui: bool = True,
    require_prototype_consistency: bool = False,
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

    req_discovery_required = phase == "requirements"
    diags.extend(
        validate_requirements_discovery(
            doc.get("requirements_discovery"), rel=rel, required=req_discovery_required
        )
    )
    diags.extend(
        validate_competitor_research(
            doc.get("competitor_research"), rel=rel, required=req_discovery_required
        )
    )
    baseline_for_dm = load_baseline_manifest(root) if phase == "design" else None
    b_dm_raw = (baseline_for_dm or {}).get("development_mode") if isinstance(baseline_for_dm, dict) else None
    diags.extend(
        validate_development_mode(
            doc.get("development_mode"),
            rel=rel,
            required=(phase == "design"),
            baseline_dev_mode=b_dm_raw if isinstance(b_dm_raw, dict) else None,
        )
    )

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
        if isinstance(ac, dict) and aid and not str(ac.get("description") or "").strip():
            diags.append(
                Diagnostic(
                    "IR_AC_DESC_MISSING",
                    Severity.ERROR,
                    f"Acceptance criterion {aid!r} must include a non-empty description.",
                    path=rel,
                )
            )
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
        except IRValidationError as exc:
            diags.append(
                Diagnostic(
                    "IR_DOMAIN_UNREADABLE",
                    Severity.ERROR,
                    f"Cannot cross-check DO/BR references because {IR_DOMAIN_REL} is invalid: {exc}",
                    path=rel,
                )
            )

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
        diags.extend(validate_design_source(doc.get("design_source"), rel=rel, root=root, required=False))

    if phase == "design":
        if require_prototype_consistency or doc.get("prototype_consistency_review") is not None:
            diags.extend(
                validate_prototype_consistency_review(
                    doc.get("prototype_consistency_review"),
                    rel=rel,
                    root=root,
                    change_id=cid,
                    design_source=doc.get("design_source") if isinstance(doc.get("design_source"), dict) else None,
                    pages=doc.get("pages") if isinstance(doc.get("pages"), list) else None,
                    required=require_prototype_consistency,
                )
            )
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

        # External/third-party interface contract & materials confirmation check
        ext_list = list(doc.get("external_interfaces") or [])
        for ext in ext_list:
            if not isinstance(ext, dict):
                continue
            eid = str(ext.get("id") or "").strip()
            vstrat = str(ext.get("verification_strategy") or ext.get("test_double") or "").strip()
            if not eid or not str(ext.get("provider") or "").strip() or not vstrat:
                diags.append(
                    Diagnostic(
                        "IR_EXT_IFACE_INCOMPLETE",
                        Severity.ERROR,
                        f"external_interfaces[{eid or '?'}] requires non-empty id, provider, and verification_strategy (or legacy test_double)",
                        path=rel,
                    )
                )

        baseline = load_baseline_manifest(root)
        b_ext_status = (
            str(((baseline or {}).get("external_interfaces_review") or {}).get("status") or "").strip().upper()
            if isinstance(baseline, dict)
            else ""
        )
        ext_review_required = bool(ext_list) or (b_ext_status == "DEFERRED_TO_STAGE_07")
        diags.extend(
            validate_external_interfaces_review(
                doc.get("external_interfaces_review"),
                rel=rel,
                required=ext_review_required,
                allow_defer=False,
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
            elif str(w.get("rule") or "").strip() == "*":
                diags.append(
                    Diagnostic(
                        "IR_STATIC_WAIVER_WILDCARD",
                        Severity.ERROR,
                        "static_waivers cannot use wildcard rule '*'; specify exact rule IDs.",
                        path=rel,
                    )
                )

        # Reverse check: test_cases[].ac_ids must reference declared acceptance_criteria IDs
        declared_ac_ids = {
            str(a.get("id") or "").strip()
            for a in (doc.get("acceptance_criteria") or [])
            if isinstance(a, dict) and str(a.get("id") or "").strip()
        }
        if declared_ac_ids:
            for tc in doc.get("test_cases") or []:
                if not isinstance(tc, dict):
                    continue
                tcid = str(tc.get("id") or "?")
                for ref_ac in tc.get("ac_ids") or []:
                    ref_s = str(ref_ac or "").strip()
                    if ref_s and ref_s not in declared_ac_ids:
                        diags.append(
                            Diagnostic(
                                "IR_TC_AC_REF",
                                Severity.ERROR,
                                f"Test case {tcid} references unknown acceptance criterion {ref_s!r}",
                                path=rel,
                            )
                        )

        # Scope-aware governance frozen HARD constraint binding check & cross-cutting contract hints
        sl = doc.get("slice") or {}
        owned = sl.get("owned") or []
        integration = sl.get("integration") or []
        raw_slice_paths = (list(owned) if isinstance(owned, list) else []) + (
            list(integration) if isinstance(integration, list) else []
        )
        slice_paths = [str(p) for p in raw_slice_paths if isinstance(p, str) and p.strip()]
        ch_has_api = change_has_api(root, cid)
        ch_platforms = [str(p) for p in (doc.get("target_platforms") or []) if isinstance(p, str) and p.strip()]

        gov = load_governance_ir(root)
        if gov:
            hard_ids = {
                str(c["id"])
                for c in (gov.get("constraints") or [])
                if isinstance(c, dict)
                and c.get("id")
                and bool(c.get("frozen", True))
                and str(c.get("level") or "HARD").upper() == "HARD"
                and scope_matches_change(
                    c.get("scope"),
                    has_api=ch_has_api,
                    has_frontend_ui=has_frontend_ui,
                    target_platforms=ch_platforms,
                    slice_paths=slice_paths,
                )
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
                                fix_hint=f"Bind {cid_req!r} with status ('PLANNED'|'SATISFIED'|'N/A') and evidence/design anchor.",
                            )
                        )
                    elif str(b.get("status") or "").upper() not in ("PLANNED", "SATISFIED", "N/A") or not str(b.get("evidence") or "").strip():
                        diags.append(
                            Diagnostic(
                                "IR_CONSTRAINT_INVALID",
                                Severity.ERROR,
                                f"constraint_bindings[{cid_req!r}] requires status ('PLANNED'|'SATISFIED'|'N/A') and non-empty evidence/anchor",
                                path=rel,
                            )
                        )

        diags.extend(
            _check_cross_cutting_contract_anchors(
                root,
                cid,
                rel,
                has_api=ch_has_api,
                has_frontend_ui=has_frontend_ui,
                target_platforms=ch_platforms,
                slice_paths=slice_paths,
            )
        )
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
        # UX deviations ledger check (forbid silent UX splitting from prototype)
        for idx, uxd in enumerate(doc.get("ux_deviations") or [], start=1):
            if not isinstance(uxd, dict):
                diags.append(
                    Diagnostic("IR_UX_DEVIATION_FORMAT", Severity.ERROR, f"ux_deviations[{idx}] must be an object", path=rel)
                )
                continue
            uid = str(uxd.get("id") or f"UXD-{idx:03d}").strip()
            for req_key in ("prototype_ref", "original_ux", "proposed_ux", "reason"):
                if not str(uxd.get(req_key) or "").strip():
                    diags.append(
                        Diagnostic(
                            "IR_UX_DEVIATION_INCOMPLETE",
                            Severity.ERROR,
                            f"ux_deviations[{uid}] requires non-empty {req_key}",
                            path=rel,
                        )
                    )
            if not str(uxd.get("approved_by") or "").strip():
                diags.append(
                    Diagnostic(
                        "IR_UX_DEVIATION_UNAPPROVED",
                        Severity.ERROR,
                        f"ux_deviations[{uid}] is missing approved_by (cannot silently split or alter prototype UX).",
                        path=rel,
                        fix_hint="Confirm UX change with product/design owner and record approved_by, or keep prototype flow via operation_sequence[].",
                    )
                )

        # Cognitive bandwidth budgets for pages and ui_actions
        pages_list = [p for p in (doc.get("pages") or []) if isinstance(p, dict)]
        actions_list = [a for a in (doc.get("ui_actions") or []) if isinstance(a, dict)]
        if max_pages > 0 and len(pages_list) > max_pages and not str(doc.get("budget_exception") or "").strip():
            diags.append(
                Diagnostic(
                    "IR_PAGE_BUDGET",
                    Severity.ERROR,
                    f"{len(pages_list)} pages exceed track budget ({max_pages}); split Change by user journey or record budget_exception.",
                    path=rel,
                )
            )
        if max_ui_actions > 0 and len(actions_list) > max_ui_actions and not str(doc.get("budget_exception") or "").strip():
            diags.append(
                Diagnostic(
                    "IR_UI_ACTION_BUDGET",
                    Severity.ERROR,
                    f"{len(actions_list)} ui_actions exceed track budget ({max_ui_actions}); split Change by user journey or record budget_exception.",
                    path=rel,
                )
            )

        tcs = doc.get("test_cases") or []
        if not tcs:
            diags.append(Diagnostic("IR_TESTS_EMPTY", Severity.ERROR, "Stage 07 requires test_cases covering ACs", path=rel))
        else:
            for tc in tcs:
                if not isinstance(tc, dict):
                    continue
                tid = str(tc.get("id") or "?")
                if "level" in tc and tc["level"] is not None:
                    lvl = str(tc["level"]).strip().lower()
                    if lvl not in TEST_LEVELS:
                        diags.append(
                            Diagnostic(
                                "IR_TEST_LEVEL_INVALID",
                                Severity.ERROR,
                                f"test_case {tid!r} has invalid level {tc['level']!r} (expected one of: {', '.join(sorted(TEST_LEVELS))}).",
                                path=rel,
                                fix_hint="Never label static gates/manual checks as test_case levels; use unit, integration, component, or e2e.",
                            )
                        )
                if "polarity" in tc and tc["polarity"] is not None:
                    pol = str(tc["polarity"]).strip().lower()
                    if pol not in TEST_POLARITIES:
                        diags.append(
                            Diagnostic(
                                "IR_TEST_POLARITY_INVALID",
                                Severity.ERROR,
                                f"test_case {tid!r} has invalid polarity {tc['polarity']!r} (expected 'positive' or 'negative').",
                                path=rel,
                            )
                        )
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
            diags.extend(validate_ui_actions(root, cid, track=str(doc.get("track") or "full")))
            diags.extend(validate_journey_reachability(root, cid))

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
        for bucket in (
            "acceptance_criteria",
            "pages",
            "ui_actions",
            "user_journeys",
            "ux_deviations",
            "test_cases",
            "external_interfaces",
        ):
            for item in ch.get(bucket) or []:
                if isinstance(item, dict) and item.get("id"):
                    index[str(item["id"])] = {"source": src, "kind": bucket, "item": item}
        for page in ch.get("pages") or []:
            if not isinstance(page, dict):
                continue
            pid = str(page.get("id") or "").strip()
            for ctrl in page.get("controls") or []:
                if isinstance(ctrl, dict) and ctrl.get("id"):
                    ctrl_item = dict(ctrl)
                    if pid:
                        ctrl_item.setdefault("page_id", pid)
                    index[str(ctrl["id"])] = {"source": src, "kind": "controls", "item": ctrl_item}
        for op in ch.get("do_operations") or []:
            if isinstance(op, dict) and op.get("do_id"):
                dkey = str(op["do_id"]).strip()
                index[f"DO-OP:{dkey}"] = {"source": src, "kind": "do_operations", "item": op}
                if dkey in index:
                    index[dkey] = dict(index[dkey])
                    index[dkey]["do_operation"] = op
        for sci in ch.get("shared_contract_impacts") or []:
            if isinstance(sci, dict) and sci.get("target"):
                tkey = str(sci["target"]).strip()
                if tkey not in index:
                    index[tkey] = {"source": src, "kind": "shared_contract_impacts", "item": sci}
        pcr = ch.get("prototype_consistency_review")
        if isinstance(pcr, dict):
            for item in pcr.get("discrepancies") or []:
                if isinstance(item, dict) and item.get("id"):
                    index[str(item["id"])] = {"source": src, "kind": "prototype_discrepancies", "item": item}

    for key in sorted(wanted):
        if key in index:
            result["matched"][key] = index[key]
        else:
            result["missing"].append(key)
    return result


def _render_discovery_and_research_lines(doc: dict[str, Any]) -> list[str]:
    """Render shared Requirements Discovery and Competitor Research Markdown sections."""
    lines: list[str] = []
    disc = doc.get("requirements_discovery")
    if isinstance(disc, dict):
        lines.extend(["", "## Requirements Discovery", ""])
        lines.append(f"- **Status**: `{disc.get('status', 'UNKNOWN')}`")
        if disc.get("existing_materials"):
            lines.append(
                f"- **Existing Materials Reviewed**: {', '.join(str(x) for x in disc['existing_materials'])}"
            )
        if disc.get("participants"):
            lines.append(f"- **Participants**: {', '.join(str(x) for x in disc['participants'])}")
        if disc.get("channel"):
            lines.append(f"- **Channel**: `{disc['channel']}`")
        if disc.get("summary"):
            lines.append(f"- **Summary**: {disc['summary']}")
        if disc.get("clarified_topics"):
            lines.append(f"- **Clarified Topics**: {', '.join(str(x) for x in disc['clarified_topics'])}")
        if disc.get("out_of_scope"):
            lines.append(f"- **Out of Scope**: {', '.join(str(x) for x in disc['out_of_scope'])}")
        qlist = [q for q in (disc.get("questions_asked") or []) if isinstance(q, dict)]
        if qlist:
            lines.extend(["", "| # | Question | Answer | Source |", "|---:|---|---|---|"])
            for idx, q in enumerate(qlist, start=1):
                lines.append(
                    f"| {idx} | {q.get('question', '')} | {q.get('answer', '')} | `{q.get('source', 'user')}` |"
                )

    res = doc.get("competitor_research")
    if isinstance(res, dict):
        lines.extend(["", "## Competitor Research", ""])
        rstatus = str(res.get("status") or "UNKNOWN").upper()
        lines.append(f"- **Status**: `{rstatus}`")
        if rstatus == "NOT_APPLICABLE":
            lines.append(f"- **Reason**: {res.get('reason', '-')}")
        else:
            if res.get("summary"):
                lines.append(f"- **Summary**: {res['summary']}")
            prods = [p for p in (res.get("products") or []) if isinstance(p, dict)]
            if prods:
                lines.extend(["", "| Product | Reference | Strengths | Gaps | Takeaways |", "|---|---|---|---|---|"])
                for p in prods:
                    strengths = "; ".join(str(x) for x in (p.get("strengths") or [])) or "-"
                    gaps = "; ".join(str(x) for x in (p.get("gaps") or [])) or "-"
                    takeaways = "; ".join(str(x) for x in (p.get("takeaways") or [])) or "-"
                    lines.append(
                        f"| {p.get('name', '')} | {p.get('reference', '')} | {strengths} | {gaps} | {takeaways} |"
                    )
            fm = [row for row in (res.get("feature_matrix") or []) if isinstance(row, dict)]
            if fm:
                lines.extend(["", "| Capability | Competitors | Our Decision |", "|---|---|---|"])
                for row in fm:
                    lines.append(
                        f"| {row.get('capability', '')} | {row.get('competitors', '-')} | {row.get('our_decision', '')} |"
                    )
    return lines


def _can_write_rendered_view(root: Path, rel: str, *, respect_guard: bool) -> bool:
    if not respect_guard:
        return True
    from digoo.engine import guard

    return guard.evaluate_write(Path(root), rel).allowed


def render_markdown_views(root: Path, *, change_id: str | None = None, respect_guard: bool = True) -> list[str]:
    """Deterministically render human-readable Markdown views from Canonical IR.

    When `respect_guard=True` (default), every rendered view passes `guard.evaluate_write`
    so neither explicit nor bulk renders can write future-stage views or overwrite frozen views.
    """
    written: list[str] = []

    if domain_ir_path(root).is_file():
        dom = _load_json_dict(domain_ir_path(root))
        lines = [
            f"# Product Requirements — {dom.get('project_name', 'Project')}",
            "",
            f"> Rendered deterministically from `{IR_DOMAIN_REL}`. Edit IR as SSOT.",
            "",
            f"- **Target Platforms**: {', '.join(dom.get('target_platforms') or [])}",
        ]
        lines.extend(_render_discovery_and_research_lines(dom))
        lines.extend([
            "",
            "## Roles",
            "",
            "| ID | Name | Permissions |",
            "|---|---|---|",
        ])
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
        if _can_write_rendered_view(root, "docs/product/requirements.md", respect_guard=respect_guard):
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
        if _can_write_rendered_view(root, "docs/product/roadmap.md", respect_guard=respect_guard):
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
        if _can_write_rendered_view(root, "docs/architecture/governance.md", respect_guard=respect_guard):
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
        prop_lines.extend(_render_discovery_and_research_lines(ch))
        prop_rel = f"changes/{cid}/proposal.md"
        if _can_write_rendered_view(root, prop_rel, respect_guard=respect_guard):
            prop_path = Path(root) / prop_rel
            prop_path.parent.mkdir(parents=True, exist_ok=True)
            prop_path.write_text("\n".join(prop_lines) + "\n", encoding="utf-8")
            written.append(prop_rel)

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
        if isinstance(ch.get("development_mode"), dict):
            dm = ch["development_mode"]
            inh_tag = ", inherited from Stage 03 baseline" if dm.get("inherited_from_baseline") else ""
            des_lines.extend([
                "",
                "## Development Mode",
                "",
                f"- **Mode**: `{str(dm.get('mode') or '').lower() or '-'}` (`{dm.get('status', 'UNKNOWN')}`{inh_tag})",
            ])
            if dm.get("summary"):
                des_lines.append(f"- **Summary**: {dm['summary']}")
            dqs = [q for q in (dm.get("questions_asked") or []) if isinstance(q, dict)]
            if dqs:
                des_lines.extend(["", "| Question | Answer | Source |", "|---|---|---|"])
                for q in dqs:
                    des_lines.append(
                        f"| {q.get('question', '')} | {q.get('answer', '')} | `{q.get('source', 'user')}` |"
                    )
            cu = dm.get("codebase_understanding")
            if isinstance(cu, dict):
                des_lines.extend([
                    "",
                    "### Existing Codebase Understanding",
                    "",
                    f"- **Status**: `{cu.get('status', 'UNKNOWN')}`",
                ])
                if cu.get("reviewed_paths"):
                    des_lines.append(
                        f"- **Reviewed Paths**: {', '.join(str(x) for x in cu['reviewed_paths'])}"
                    )
                if cu.get("summary"):
                    des_lines.append(f"- **Summary**: {cu['summary']}")
                for label, key in (
                    ("Entry Points", "entry_points"),
                    ("Affected Modules", "affected_modules"),
                    ("Key Findings", "key_findings"),
                    ("Constraints", "constraints"),
                    ("Risks", "risks"),
                ):
                    vals = [str(x) for x in (cu.get(key) or []) if str(x).strip()]
                    if vals:
                        des_lines.append(f"- **{label}**: {'; '.join(vals)}")
        if isinstance(ch.get("design_source"), dict):
            ds = ch["design_source"]
            ds_desc = str(ds.get("mode") or "")
            if ds_desc == "generated":
                gen = str(ds.get("generator") or "")
                ds_desc = f"{ds_desc} ({gen}: {ds.get('mcp_server', '')})" if gen == "mcp" else f"{ds_desc} ({gen})"
            if ds.get("reference"):
                ds_desc = f"{ds_desc} — {ds['reference']}"
            des_lines.append(f"- **Design Source**: `{ds_desc}`")
        if isinstance(ch.get("prototype_consistency_review"), dict):
            pcr = ch["prototype_consistency_review"]
            pcr_discs = [d for d in (pcr.get("discrepancies") or []) if isinstance(d, dict)]
            des_lines.append(
                f"- **Prototype-Requirements Consistency**: `{pcr.get('status', 'UNKNOWN')}` "
                f"({len(pcr_discs)} discrepancy item(s) resolved) — {pcr.get('summary', '-')}"
            )
            if pcr_discs:
                des_lines.extend([
                    "",
                    "### Prototype-Requirements Reconciliation Log",
                    "",
                    "| ID | Dimension | Requirement vs Prototype | User Confirmation | Resolution | Modified Artifacts | Status |",
                    "|---|---|---|---|---|---|---|",
                ])
                for d in pcr_discs:
                    ans = d.get("user_answer") or d.get("answer") or "-"
                    mods = ", ".join(f"`{m}`" for m in (d.get("modified_artifacts") or [])) or "-"
                    des_lines.append(
                        f"| `{d.get('id', '-')}` | `{d.get('dimension') or '-'}` | "
                        f"Req: {d.get('requirement_desc', '-')} / Proto: {d.get('prototype_desc', '-')} | "
                        f"Q: {d.get('question', '-')} -> A: {ans} | "
                        f"`{d.get('resolution', '-')}` | {mods} | `{d.get('status', '-')}` |"
                    )
        pages_list = [p for p in (ch.get("pages") or []) if isinstance(p, dict) and p.get("id")]
        if pages_list:
            des_lines.extend([
                "",
                "## UI Structure & Prototype Mapping",
                "",
                "| Page | Route | Component | Title | Prototype Ref | Layout Regions | States | Tokens Ref |",
                "|---|---|---|---|---|---|---|---|",
            ])
            for p in pages_list:
                regions = ", ".join(str(x) for x in (p.get("layout_regions") or [])) or "-"
                states = ", ".join(str(x) for x in (p.get("states") or [])) or "-"
                des_lines.append(
                    f"| `{p.get('id', '')}` | `{p.get('route') or '-'}` | `{p.get('component_path') or '-'}` | {p.get('title') or '-'} | "
                    f"`{p.get('prototype_ref') or '-'}` | {regions} | {states} | `{p.get('tokens_ref') or '-'}` |"
                )
            control_rows: list[str] = []
            for p in pages_list:
                pid = str(p.get("id") or "")
                for ctrl in p.get("controls") or []:
                    if not isinstance(ctrl, dict):
                        continue
                    enums = ", ".join(str(x) for x in (ctrl.get("options_enum") or [])) or "-"
                    exc_str = _format_control_exceptions(ctrl)
                    control_rows.append(
                        f"| `{ctrl.get('id', '')}` | `{pid}` | `{ctrl.get('region') or '-'}` | "
                        f"`{ctrl.get('kind') or '-'}` | {ctrl.get('label') or '-'} | "
                        f"`{ctrl.get('binds_query_param') or '-'}` | {enums} | "
                        f"`{ctrl.get('action_id') or '-'}` | `{ctrl.get('dom_marker') or '-'}` | {exc_str} |"
                    )
            if control_rows:
                des_lines.extend([
                    "",
                    "### Page Controls Inventory",
                    "",
                    "| ID | Page | Region | Kind | Label | Query Param | Enum Options | Action | DOM Marker | Exceptions |",
                    "|---|---|---|---|---|---|---|---|---|---|",
                    *control_rows,
                ])
        des_lines.extend([
            "",
            "## UI Actions",
            "",
            "| ID | Page | Element | Label | Type | Action | Handler | API Ops | State (pre -> post) | Navigates To |",
            "|---|---|---|---|---|---|---|---|---|---|",
        ])
        for act in ch.get("ui_actions") or []:
            ops_str = " -> ".join(action_operations(act)) or "-"
            pre = str(act.get("pre_state") or "").strip()
            post = str(act.get("post_state") or "").strip()
            state_str = f"{pre or '*'} -> {post or '-'}" if (pre or post) else "-"
            des_lines.append(
                f"| `{act.get('id', '')}` | `{act.get('page_id', '')}` | `{act.get('element_id', '')}` | "
                f"{act.get('label') or '-'} | `{act.get('element_type', '')}` | `{act.get('action_type', '')}` | "
                f"`{act.get('handler', '')}` | `{ops_str}` | `{state_str}` | `{act.get('navigates_to') or '-'}` |"
            )
        if ch.get("user_journeys"):
            action_map = {str(a.get("id") or ""): a for a in (ch.get("ui_actions") or []) if isinstance(a, dict)}
            des_lines.extend([
                "",
                "## User Journeys",
                "",
                "| ID | Critical | Flow | Entry Page | Clicks | Trigger Actions | Expected API Sequence | Terminal State | Behavior Tests |",
                "|---|---|---|---|---:|---|---|---|---|",
            ])
            for j in ch["user_journeys"]:
                if not isinstance(j, dict):
                    continue
                steps = [s for s in (j.get("steps") or []) if isinstance(s, dict)]
                trig_ids = [str(s.get("trigger_action_id") or "") for s in steps if s.get("trigger_action_id")]
                api_seq: list[str] = []
                for s in steps:
                    if s.get("expected_api_calls"):
                        api_seq.extend(str(x) for x in s["expected_api_calls"])
                    elif s.get("trigger_action_id") in action_map:
                        api_seq.extend(action_operations(action_map[s["trigger_action_id"]]))
                des_lines.append(
                    f"| `{j.get('id', '')}` | `{str(bool(j.get('critical'))).lower()}` | `{j.get('flow_ref') or '-'}` | "
                    f"`{j.get('entry_page', '-')}` | {len(steps)} | {', '.join(trig_ids) or '-'} | "
                    f"{' -> '.join(api_seq) or '-'} | `{j.get('expected_terminal_state', '-')}` | "
                    f"{', '.join(str(x) for x in (j.get('verified_by_tc_ids') or [])) or '-'} |"
                )
        if ch.get("ux_deviations"):
            des_lines.extend([
                "",
                "## UX Deviations",
                "",
                "| ID | Prototype Ref | Original UX | Proposed UX | Reason | Approved By |",
                "|---|---|---|---|---|---|",
            ])
            for idx, uxd in enumerate(ch["ux_deviations"], start=1):
                if not isinstance(uxd, dict):
                    continue
                des_lines.append(
                    f"| `{uxd.get('id') or f'UXD-{idx:03d}'}` | `{uxd.get('prototype_ref', '-')}` | "
                    f"{uxd.get('original_ux', '-')} | {uxd.get('proposed_ux', '-')} | "
                    f"{uxd.get('reason', '-')} | `{uxd.get('approved_by') or 'UNAPPROVED'}` |"
                )
        des_lines.extend(["", "## Field Mappings", "", "| API Field | DB Column / Source | DTO Field | UI Field |", "|---|---|---|---|"])
        for fm in ch.get("field_mappings") or []:
            des_lines.append(
                f"| `{fm.get('api_field', '')}` | `{fm.get('db_column', '')}` | "
                f"`{fm.get('dto_field', '')}` | `{fm.get('ui_field', '-')}` |"
            )
        des_lines.extend(["", "## Test Cases", "", "| ID | ACs | Level | Polarity | Summary |", "|---|---|---|---|---|"])
        for tc in ch.get("test_cases") or []:
            des_lines.append(
                f"| `{tc.get('id', '')}` | {', '.join(tc.get('ac_ids') or [])} | `{tc.get('level', 'unit')}` | `{tc.get('polarity', 'positive')}` | {tc.get('summary', '')} |"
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
        if ch.get("external_interfaces") or isinstance(ch.get("external_interfaces_review"), dict):
            des_lines.extend(["", "## External Interfaces"])
            eir = ch.get("external_interfaces_review")
            if isinstance(eir, dict):
                estatus = str(eir.get("status") or "UNKNOWN").upper()
                des_lines.extend(["", f"- **Materials Review Status**: `{estatus}`"])
                if eir.get("existing_materials"):
                    des_lines.append(
                        f"- **Existing Materials Reviewed**: {', '.join(str(x) for x in eir['existing_materials'])}"
                    )
                if estatus == "NONE":
                    des_lines.append(f"- **Reason**: {eir.get('reason', '-')}")
                else:
                    if eir.get("summary"):
                        des_lines.append(f"- **Summary**: {eir['summary']}")
                    mats = [m for m in (eir.get("materials") or []) if isinstance(m, dict)]
                    if mats:
                        des_lines.extend(["", "| Material | Reference | Auth / Env / Notes |", "|---|---|---|"])
                        for m in mats:
                            des_lines.append(
                                f"| {m.get('name', '')} | {m.get('reference', '')} | {m.get('auth_or_env', '-') or '-'} |"
                            )
            if ch.get("external_interfaces"):
                des_lines.extend(["", "| ID | Provider | Contract | Sandbox | Verification Strategy |", "|---|---|---|---|---|"])
                for ext in ch["external_interfaces"]:
                    vstrat = str(ext.get("verification_strategy") or ext.get("test_double") or "")
                    des_lines.append(
                        f"| `{ext.get('id', '')}` | {ext.get('provider', '')} | {ext.get('contract_url', '-')} | "
                        f"{ext.get('sandbox', '-')} | {vstrat} |"
                    )
        if ch.get("constraint_bindings"):
            des_lines.extend(["", "## Constraint Bindings", "", "| Constraint ID | Status | Evidence |", "|---|---|---|"])
            for cb in ch["constraint_bindings"]:
                des_lines.append(
                    f"| `{cb.get('constraint_id', '')}` | `{cb.get('status', '')}` | {cb.get('evidence', '')} |"
                )
        des_rel = f"changes/{cid}/design.md"
        des_path = Path(root) / des_rel
        # All render entries (bulk and explicit) respect guard so frozen design.md
        # and future-stage design.md cannot be overwritten outside Stage 07.
        if _can_write_rendered_view(root, des_rel, respect_guard=respect_guard):
            des_path.parent.mkdir(parents=True, exist_ok=True)
            des_path.write_text("\n".join(des_lines) + "\n", encoding="utf-8")
            written.append(des_rel)

        # Auto-derive traceability.md matrix (AC -> DO -> UI Actions -> API Ops -> Test Cases)
        acs = [a for a in (ch.get("acceptance_criteria") or []) if isinstance(a, dict) and a.get("id")]
        if acs or ch.get("test_cases") or ch.get("ui_actions"):
            all_actions = [a for a in (ch.get("ui_actions") or []) if isinstance(a, dict)]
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
                # Report only genuine per-AC links; unlinked columns show `-` instead of misleading fallbacks.
                ac_dos = ", ".join(ac.get("data_object_refs") or []) or "-"
                linked_actions = [a for a in all_actions if aid in (a.get("ac_ids") or [])]
                explicit_ui_ids = [str(x) for x in (ac.get("ui_action_ids") or []) if x]
                explicit_ops = [str(x) for x in (ac.get("operation_ids") or []) if x]
                ui_ids = sorted(set(explicit_ui_ids) | {str(a.get("id")) for a in linked_actions if a.get("id")})
                ui_ops = sorted(set(explicit_ops) | {op for a in linked_actions for op in action_operations(a)})
                matched_tcs = [str(t.get("id")) for t in tcs if aid in (t.get("ac_ids") or []) and t.get("id")]
                tr_lines.append(
                    f"| `{aid}` | {ac_dos} | {', '.join(ui_ids) or '-'} | "
                    f"{', '.join(ui_ops) or '-'} | {', '.join(matched_tcs) or '-'} |"
                )
            if ch.get("user_journeys"):
                action_map = {str(a.get("id") or ""): a for a in all_actions}
                tr_lines.extend([
                    "",
                    "## User Journeys Traceability",
                    "",
                    "| Journey | Critical | Entry Page | Clicks | Trigger Actions | API Sequence | Terminal State | Behavior Tests |",
                    "|---|---|---|---:|---|---|---|---|",
                ])
                for j in ch["user_journeys"]:
                    if not isinstance(j, dict):
                        continue
                    steps = [s for s in (j.get("steps") or []) if isinstance(s, dict)]
                    trig_ids = [str(s.get("trigger_action_id") or "") for s in steps if s.get("trigger_action_id")]
                    api_seq: list[str] = []
                    for s in steps:
                        if s.get("expected_api_calls"):
                            api_seq.extend(str(x) for x in s["expected_api_calls"])
                        elif s.get("trigger_action_id") in action_map:
                            api_seq.extend(action_operations(action_map[s["trigger_action_id"]]))
                    tr_lines.append(
                        f"| `{j.get('id', '')}` | `{str(bool(j.get('critical'))).lower()}` | `{j.get('entry_page', '-')}` | "
                        f"{len(steps)} | {', '.join(trig_ids) or '-'} | {' -> '.join(api_seq) or '-'} | "
                        f"`{j.get('expected_terminal_state', '-')}` | {', '.join(str(x) for x in (j.get('verified_by_tc_ids') or [])) or '-'} |"
                    )
            tr_rel = f"changes/{cid}/traceability.md"
            if _can_write_rendered_view(root, tr_rel, respect_guard=respect_guard):
                tr_path = Path(root) / tr_rel
                tr_path.parent.mkdir(parents=True, exist_ok=True)
                tr_path.write_text("\n".join(tr_lines) + "\n", encoding="utf-8")
                written.append(tr_rel)

    return written


def scaffold_sample_change_ir(root: Path, change_id: str, *, track: str = "full") -> Path:
    """Create a starter Change IR JSON file if absent."""
    cid = validate_change_id(change_id)
    path = change_ir_path(root, cid)
    if not path.is_file():
        doc: dict[str, Any] = {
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
            "user_journeys": [],
            "ux_deviations": [],
            "field_mappings": [],
            "slice": {"owned": [], "integration": []},
            "test_cases": [],
            "development_mode": {
                "mode": "",
                "status": "DRAFT",
                "summary": "",
                "questions_asked": [],
            },
        }
        # Micro track skips Stage 05 and goes straight to Stage 07; omit Stage 05 discovery/research stubs
        # so the low-ceremony track does not fail design-phase validation.
        if str(track or "full").strip().lower() != "micro":
            doc["requirements_discovery"] = {
                "status": "DRAFT",
                "existing_materials": [],
                "participants": [],
                "channel": "",
                "summary": "",
                "clarified_topics": [],
                "questions_asked": [],
                "out_of_scope": [],
            }
            doc["competitor_research"] = {
                "status": "",
                "summary": "",
                "products": [],
                "feature_matrix": [],
            }
        atomic_write_json(path, doc)
    return path


def scaffold_project_artifacts(root: Path, *, stage: str = "all") -> dict[str, list[str]]:
    """Create non-destructive starter JSON templates for project baseline Stages 02–04."""
    base = Path(root).resolve()
    target = str(stage or "all").strip().lower()
    if target in ("02", "02-requirements"):
        selected = {"02"}
    elif target in ("03", "03-architecture"):
        selected = {"03"}
    elif target in ("04", "04-roadmap"):
        selected = {"04"}
    elif target == "all":
        selected = {"02", "03", "04"}
    else:
        raise ValueError(f"Unsupported scaffold stage {stage!r}; expected 02, 03, 04, or all.")

    created: list[str] = []
    skipped: list[str] = []

    def _emit_if_absent(rel: str, payload: dict[str, Any]) -> None:
        dest = base / rel
        if dest.exists():
            skipped.append(rel)
            return
        atomic_write_json(dest, payload)
        created.append(rel)

    if "02" in selected:
        _emit_if_absent(
            IR_DOMAIN_REL,
            {
                "project_name": "PENDING",
                "target_platforms": [],
                "requirements_discovery": {
                    "status": "DRAFT",
                    "existing_materials": [],
                    "participants": [],
                    "channel": "",
                    "summary": "",
                    "clarified_topics": [],
                    "questions_asked": [],
                    "out_of_scope": [],
                },
                "competitor_research": {
                    "status": "",
                    "summary": "",
                    "products": [],
                    "feature_matrix": [],
                },
                "roles": [],
                "flows": [],
                "data_objects": [],
                "business_rules": [],
            },
        )

    if "03" in selected:
        _emit_if_absent(
            "docs/architecture/baseline-manifest.json",
            {
                "status": "DRAFT",
                "development_mode": {
                    "mode": "",
                    "status": "DRAFT",
                    "summary": "",
                    "questions_asked": [],
                },
                "tech_stack_selection": {
                    "status": "DRAFT",
                    "existing_stack": [],
                    "summary": "",
                    "choices": [],
                    "questions_asked": [],
                },
                "external_interfaces_review": {
                    "status": "",
                    "existing_materials": [],
                    "summary": "",
                    "materials": [],
                    "questions_asked": [],
                },
                "cross_cutting": [],
            },
        )

    if "04" in selected:
        _emit_if_absent(IR_ROADMAP_REL, {"changes": []})

    return {"created": created, "skipped": skipped}
