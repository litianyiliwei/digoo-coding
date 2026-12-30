"""Stage-boundary write guard driven directly by typed WorkflowSpec (zero prose regex).

Supports universal enforcement via:
  1. In-process `evaluate_write(root, target_path)` — called by `digoo mcp` (`digoo_write_artifact`)
  2. Multi-agent hook adapters (`claude-code`, `cursor`, `antigravity`, `generic`) via `digoo guard`
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from digoo.domain import GuardDecision, ProjectRootError
from digoo.spec import WorkflowSpec, load_workflow_spec
from digoo.storage import ir_store, paths, state_store

PROTECTED_STATE_PREFIXES = (".digoo/state", ".digoo/events", ".digoo/evidence")
_TEST_FILE_PATH_RE = re.compile(
    r"(?:^|/)(?:__tests__|tests?|e2e|specs?)/|(?:\.(?:spec|test)\.[A-Za-z0-9]+$|_test\.[A-Za-z0-9]+$|Test\.(?:java|kt|py)$|^test_.*\.py$)"
)
_GOVERNED_NON_SOURCE_PREFIXES = (".digoo/", "changes/", "docs/")
WRITE_TOOLS = frozenset(
    {
        "Write",
        "Edit",
        "MultiEdit",
        "NotebookEdit",
        "write_file",
        "edit_file",
        "write_to_file",
        "replace_file_content",
        "multi_replace_file_content",
        "create_file",
    }
)
ADAPTERS = ("claude-code", "cursor", "antigravity", "generic")


def _matches_pattern(rel: str, pattern: str) -> bool:
    if pattern.endswith("/"):
        return rel.startswith(pattern)
    return rel == pattern


def _dynamic_stage06_paths(root: Path | None, change_id: str | None) -> set[str]:
    if root is None or not change_id:
        return set()
    ir_path = ir_store.change_ir_path(root, change_id)
    if not ir_path.is_file():
        return set()
    try:
        ch = json.loads(ir_path.read_text(encoding="utf-8"))
    except Exception:
        return set()
    if not isinstance(ch, dict):
        return set()
    out: set[str] = set()
    ds = ch.get("design_source")
    if isinstance(ds, dict):
        raw = str(ds.get("reference") or "").strip()
        if raw and not ir_store.is_external_design_ref(raw):
            clean = raw.split("#", 1)[0].split("?", 1)[0].rstrip("/")
            if clean:
                full = Path(root) / clean
                out.add(clean + ("/" if full.is_dir() else ""))
    for p in ch.get("pages") or []:
        if isinstance(p, dict):
            raw = str(p.get("prototype_ref") or "").strip()
            if raw and not ir_store.is_external_design_ref(raw):
                clean = raw.split("#", 1)[0].split("?", 1)[0].rstrip("/")
                if clean:
                    full = Path(root) / clean
                    out.add(clean + ("/" if full.is_dir() else ""))
    return out


def _stage_artifact_paths(
    spec: WorkflowSpec,
    stage_id: str,
    change_id: str | None,
    *,
    root: Path | None = None,
) -> tuple[set[str], set[str]]:
    """Return `(all_paths, mutable_or_volatile_paths)` from typed ArtifactSpec entries."""
    st = spec.stages_by_id.get(stage_id)
    if st is None:
        return set(), set()
    all_paths: set[str] = set()
    mutable: set[str] = set()
    for art in st.artifacts:
        for raw_p in (art.path, *art.alt_paths):
            expanded = spec.expand_path(raw_p, change_id)
            all_paths.add(expanded)
            if art.volatile or art.mutable_by_design:
                mutable.add(expanded)
    if stage_id == "06-ui-review":
        all_paths.update(_dynamic_stage06_paths(root, change_id))
    return all_paths, mutable


def _evaluate_lane(
    rel: str,
    lane: dict[str, Any],
    ordered_stages: tuple[str, ...],
    change_id: str | None,
    spec: WorkflowSpec,
    global_volatile: set[str],
    extra_pending: set[str] | None = None,
    under_amendment: bool = False,
    amendment_allowed_files: set[str] | None = None,
    root: Path | None = None,
) -> GuardDecision | None:
    """Evaluate a write against a single lane (project or change).

    Returns None when `rel` is not governed by this lane.
    """
    lane_all: set[str] = set()
    stage_map: dict[str, set[str]] = {}
    mutable_map: dict[str, set[str]] = {}
    for sid in ordered_stages:
        sp, mp = _stage_artifact_paths(spec, sid, change_id, root=root)
        stage_map[sid] = sp
        mutable_map[sid] = mp
        lane_all.update(sp)

    if not any(_matches_pattern(rel, p) for p in lane_all):
        return None

    current = str(lane.get("current_step") or "")
    completed = set(lane.get("completed_steps") or [])
    pending = {
        str(p.get("step_id") if isinstance(p, dict) else p)
        for p in (lane.get("pending_approvals") or [])
        if p
    }
    if extra_pending:
        pending |= extra_pending

    cur_idx = ordered_stages.index(current) if current in ordered_stages else len(ordered_stages)
    allowed_up_to_cur: set[str] = set()
    for sid in ordered_stages[: cur_idx + 1]:
        allowed_up_to_cur.update(stage_map[sid])

    future_paths: set[str] = set()
    for sid in ordered_stages[cur_idx + 1 :]:
        future_paths.update(stage_map[sid])
    future_only = future_paths - allowed_up_to_cur

    # 1. Block premature writes to future stages
    if any(_matches_pattern(rel, p) for p in future_only):
        return GuardDecision(
            allowed=False,
            rule="future-stage-write",
            reason=(
                f"Stage {current} has not advanced yet; writing future-stage artifact '{rel}' is blocked. "
                "Complete the current stage via `digoo workflow finish-stage` and await explicit user approval."
            ),
        )

    # 2. Block writes to current stage while review is pending
    current_paths = stage_map.get(current, set())
    current_volatile = global_volatile | {
        spec.expand_path(a.path, change_id)
        for a in (spec.stages_by_id[current].artifacts if current in spec.stages_by_id else ())
        if a.volatile
    }
    if current in pending or (extra_pending and extra_pending):
        if any(_matches_pattern(rel, p) for p in current_paths if p not in current_volatile):
            scope_flag = f" --change-id {change_id}" if change_id else ""
            return GuardDecision(
                allowed=False,
                rule="pending-review-frozen",
                reason=(
                    f"Stage {current} is awaiting user review; '{rel}' is frozen in the review packet. "
                    f'Run `digoo workflow reopen --step {current}{scope_flag} --reason "<reason>"` before editing.'
                ),
            )

    # 3. Block mutations to completed-stage frozen artifacts (unless volatile/mutable_by_design or amendment)
    shared_with_current_or_future = current_paths | future_paths
    for sid in completed:
        if sid not in stage_map:
            continue
        if under_amendment and sid in ("02-requirements", "03-architecture"):
            if not amendment_allowed_files or any(_matches_pattern(rel, pat) for pat in amendment_allowed_files):
                continue
        for p in stage_map[sid]:
            if p in global_volatile or p in mutable_map[sid] or p in shared_with_current_or_future:
                continue
            if _matches_pattern(rel, p):
                scope_flag = f" --change-id {change_id}" if change_id else ""
                return GuardDecision(
                    allowed=False,
                    rule="completed-stage-frozen",
                    reason=(
                        f"'{rel}' belongs to approved stage {sid} and cannot be mutated directly. "
                        f'Run `digoo workflow reopen --step {sid}{scope_flag} --reason "<reason>"` first.'
                    ),
                )

    return GuardDecision(allowed=True, rule="lane-allowed")


def evaluate_write(root: Path, target_path: str | Path) -> GuardDecision:
    """Evaluate whether writing `target_path` inside `root` complies with stage boundaries."""
    base = Path(root).resolve()
    try:
        _, rel = paths.safe_resolve_under(base, target_path)
    except ProjectRootError as exc:
        return GuardDecision(allowed=False, rule="path-escape", reason=str(exc))

    if not state_store.has_state(base):
        return GuardDecision(allowed=True, rule="uninitialized-repo")

    # Never allow direct writes to state or append-only event logs
    for prefix in PROTECTED_STATE_PREFIXES:
        if rel == prefix or rel.startswith(prefix + "/"):
            return GuardDecision(
                allowed=False,
                rule="protected-state-dir",
                reason=(
                    f"'{rel}' is managed exclusively by the Digoo workflow engine; "
                    "use `digoo workflow` commands instead of editing state/event files directly."
                ),
            )

    try:
        proj = state_store.load_project_state(base)
    except Exception as exc:
        return GuardDecision(
            allowed=False,
            rule="corrupt-state",
            reason=f"Workflow state is unreadable ({exc}); fix state before writing governed artifacts.",
        )

    spec = load_workflow_spec()
    proj_track = spec.track(str(proj.get("track") or "full"))
    bl = proj.get("baseline") or {}
    under_amendment = str(bl.get("status") or "").upper() == "UNDER_AMENDMENT"
    raw_amend_files = ((bl.get("amendment") or {}).get("allowed_files")) if under_amendment else None
    amendment_allowed_files = {
        str(x).strip().replace("\\", "/") for x in (raw_amend_files or []) if str(x).strip()
    } or None
    global_volatile = {spec.expand_path(v, None) for v in spec.volatile_artifacts}

    proj_lane = proj.get("lane") or {}
    proj_pending = {
        str(p.get("step_id") if isinstance(p, dict) else p)
        for p in (proj_lane.get("pending_approvals") or [])
        if p
    }

    decisions: list[GuardDecision] = []
    proj_dec = _evaluate_lane(
        rel,
        proj_lane,
        proj_track.project_stages,
        None,
        spec,
        global_volatile,
        under_amendment=under_amendment,
        amendment_allowed_files=amendment_allowed_files,
    )
    if proj_dec is not None:
        if proj_dec.allowed:
            return proj_dec
        decisions.append(proj_dec)

    for cid, cdoc in state_store.load_all_changes(base).items():
        if str(cdoc.get("status") or "").upper() == "ABANDONED":
            continue
        ctrack = spec.track(str(cdoc.get("track") or proj_track.id))
        chg_volatile = {spec.expand_path(v, cid) for v in spec.volatile_artifacts}
        c_dec = _evaluate_lane(
            rel,
            cdoc.get("lane") or {},
            ctrack.change_stages,
            cid,
            spec,
            chg_volatile,
            extra_pending=proj_pending,
            root=base,
        )
        if c_dec is not None:
            if c_dec.allowed:
                return c_dec
            decisions.append(c_dec)

    if decisions:
        return decisions[0]

    # Stage 09 read-only protection: when an active Change is in Stage 09 (and none are in Stage 08),
    # block direct writes to business source files (test files and governed artifacts remain allowed).
    active_steps = {
        str((cdoc.get("lane") or {}).get("current_step") or "")
        for cdoc in state_store.load_all_changes(base).values()
        if str(cdoc.get("status") or "").upper() != "ABANDONED"
    }
    if "09-independent-verify" in active_steps and "08-implementation" not in active_steps:
        is_governed_meta = rel.startswith(_GOVERNED_NON_SOURCE_PREFIXES) or rel in ("AGENTS.md", ".gitignore")
        is_test_file = bool(_TEST_FILE_PATH_RE.search(rel))
        if not is_governed_meta and not is_test_file:
            return GuardDecision(
                allowed=False,
                rule="stage09-source-readonly",
                reason=(
                    f"'{rel}' is a business source file and cannot be modified during Stage 09 independent verification. "
                    "Reopen 08-implementation to fix code, then re-run verification."
                ),
            )

    return GuardDecision(allowed=True, rule="ungoverned-path")


def extract_hook_target(payload: dict[str, Any], adapter: str) -> tuple[str | None, str | None]:
    """Normalize `(file_path, cwd)` across Claude Code, Cursor, Antigravity, and generic hooks."""
    tool_name = str(payload.get("tool_name") or payload.get("tool") or payload.get("name") or "")
    if tool_name and tool_name not in WRITE_TOOLS:
        return None, None

    tool_input = payload.get("tool_input") or payload.get("arguments") or payload.get("input") or {}
    if not isinstance(tool_input, dict):
        tool_input = {}

    raw_target = (
        tool_input.get("file_path")
        or tool_input.get("TargetFile")
        or tool_input.get("Path")
        or tool_input.get("path")
        or tool_input.get("notebook_path")
        or payload.get("file_path")
        or ""
    )
    raw_cwd = payload.get("cwd") or payload.get("workspace") or payload.get("workspace_root") or ""
    target = str(raw_target).strip() if raw_target else None
    cwd = str(raw_cwd).strip() if raw_cwd else None
    return target, cwd


def format_hook_response(decision: GuardDecision, adapter: str) -> str:
    """Format a deny decision for the target agent's hook protocol."""
    if decision.allowed:
        return ""
    if adapter == "claude-code":
        return json.dumps(
            {
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "permissionDecision": "deny",
                    "permissionDecisionReason": decision.reason,
                }
            },
            ensure_ascii=False,
        )
    if adapter == "cursor":
        return json.dumps(
            {"continue": False, "permission": "deny", "userMessage": decision.reason, "agentMessage": decision.reason},
            ensure_ascii=False,
        )
    # antigravity & generic structured JSON protocol
    return json.dumps(
        {"decision": "deny", "rule": decision.rule, "reason": decision.reason},
        ensure_ascii=False,
    )
