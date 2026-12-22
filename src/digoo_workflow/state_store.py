"""Unified workflow state storage supporting v1/v2 single-file and v3 split-state layouts.

Layouts:
  - ``legacy`` (Schema ``1.0`` or ``2.0``):
      ``workflow-state.json`` + ``workflow/state-events.jsonl``
  - ``split`` (Schema ``3.0``):
      ``workflow/state/project.json``
      ``workflow/state/changes/<change-id>.json``
      ``workflow/events/project.jsonl``
      ``workflow/events/<change-id>.jsonl``

In ``split`` mode, ``load_state`` returns an in-memory multi-lane dict compatible
with v2 consumers while ``save_state`` splits records back by owner and writes
only files whose canonical JSON content actually changed. This keeps concurrent
Change branches and git worktrees free of state merge conflicts.
"""
from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SPLIT_VERSION = "3.0"
V2_VERSION = "2.0"

LEGACY_STATE_REL = "workflow-state.json"
LEGACY_EVENTS_REL = "workflow/state-events.jsonl"
SPLIT_STATE_DIR_REL = "workflow/state"
SPLIT_PROJECT_REL = "workflow/state/project.json"
SPLIT_CHANGES_DIR_REL = "workflow/state/changes"
SPLIT_EVENTS_DIR_REL = "workflow/events"
SPLIT_LOCKS_DIR_REL = "workflow/state/.locks"

_CHANGE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")

# History arrays that belong strictly to a Change lane when the entry carries
# a matching ``change_id``. Entries without a Change ID stay in project.json.
LANE_HISTORY_KEYS = (
    "transition_history",
    "approvals_history",
    "reopen_history",
    "skip_history",
)

# Project-only top-level keys persisted in workflow/state/project.json.
# Cross-lane volatile keys (active_change_id, last_updated, last_transition,
# last_completed_outputs, implementation_lease, completed_changes,
# abandoned_changes) are intentionally excluded in Schema 3.0 to eliminate
# cross-branch merge conflicts.
PROJECT_PERSIST_KEYS = (
    "state_schema_version",
    "project_name",
    "toolkit_version",
    "approval_policy",
    "approval_policy_history",
    "ui_mode",
    "ui_platform_modes",
    "ui_mode_history",
    "governance_profile",
    "governance_profile_history",
    "baseline",
    "project",
    "reset_history",
    "topology_migrations",
    "upgrade_history",
    "notes",
)

LANE_META_KEYS = (
    "status",
    "current_step",
    "completed_steps",
    "skipped_steps",
    "pending_approvals",
    "blocked_items",
    "started_at",
    "completed_at",
    "acceptance_evidence",
    "abandoned_at",
    "abandon_reason",
    "dependencies",
    "retried_at",
    "retry_reason",
)

_LANE_DEFAULTS: dict[str, Any] = {
    "status": "ACTIVE",
    "current_step": "",
    "completed_steps": [],
    "skipped_steps": [],
    "pending_approvals": [],
    "blocked_items": [],
}

_PROJECT_LANE_DEFAULTS: dict[str, Any] = {
    "current_step": "01-project-bootstrap",
    "completed_steps": [],
    "skipped_steps": [],
    "pending_approvals": [],
    "blocked_items": [],
}


class StateConflictError(ValueError):
    """Raised when both legacy and split workflow state files exist."""


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def validate_change_id(change_id: str) -> str:
    """Validate that a Change ID is safe to use as a single filename stem."""
    cid = str(change_id or "").strip()
    if not cid or "/" in cid or "\\" in cid or ".." in cid or not _CHANGE_ID_RE.match(cid):
        raise ValueError(f"Invalid change_id for state path: {change_id!r}")
    return cid


def legacy_state_path(root: Path) -> Path:
    return Path(root) / LEGACY_STATE_REL


def split_project_path(root: Path) -> Path:
    return Path(root) / SPLIT_PROJECT_REL


def split_changes_dir(root: Path) -> Path:
    return Path(root) / SPLIT_CHANGES_DIR_REL


def split_change_path(root: Path, change_id: str) -> Path:
    cid = validate_change_id(change_id)
    return split_changes_dir(root) / f"{cid}.json"


def detect_layout(root: Path) -> str:
    """Return ``'split'``, ``'legacy'``, or ``'missing'``; fail closed on dual-source."""
    base = Path(root)
    has_legacy = legacy_state_path(base).is_file()
    has_split = split_project_path(base).is_file()
    if has_legacy and has_split:
        raise StateConflictError(
            "Both workflow-state.json and workflow/state/project.json exist; "
            "remove the obsolete file (keep only one authoritative state layout)."
        )
    if has_split:
        return "split"
    if has_legacy:
        return "legacy"
    return "missing"


def has_state(root: Path) -> bool:
    """Return True if either legacy or split state marker exists."""
    base = Path(root)
    return legacy_state_path(base).is_file() or split_project_path(base).is_file()


def state_marker_label(root: Path) -> str:
    """Return a human-readable relative path for the active state marker."""
    layout = detect_layout(root)
    return SPLIT_PROJECT_REL if layout == "split" else LEGACY_STATE_REL


def is_split_state(state: dict[str, Any] | None) -> bool:
    return (
        isinstance(state, dict)
        and str(state.get("state_schema_version")) == SPLIT_VERSION
        and isinstance(state.get("project"), dict)
        and isinstance(state.get("changes"), dict)
    )


def _dump_json(data: Any) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False, sort_keys=True) + "\n"


def atomic_write_json(path: Path, data: Any) -> bool:
    """Atomically write JSON only if content differs from the existing file.

    Returns True when the file was written, False when unchanged.
    """
    rendered = _dump_json(data)
    if path.is_file():
        try:
            existing = path.read_text(encoding="utf-8")
        except OSError:
            existing = None
        if existing == rendered:
            return False
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(rendered, encoding="utf-8")
    os.replace(tmp, path)
    return True


def _read_json_dict(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Expected JSON object in {path}")
    return data


def load_project_meta(root: Path) -> dict[str, Any] | None:
    """Read project-level state metadata (for version checks, UI mode, baseline index)."""
    layout = detect_layout(root)
    if layout == "missing":
        return None
    target = split_project_path(root) if layout == "split" else legacy_state_path(root)
    return _read_json_dict(target)


def _sort_history(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    def _key(item: Any) -> tuple[str, str]:
        if not isinstance(item, dict):
            return ("", str(item))
        ts = str(
            item.get("at")
            or item.get("completed_at")
            or item.get("approved_at")
            or item.get("timestamp")
            or ""
        )
        cid = str(item.get("change_id") or "")
        return (ts, cid)

    return sorted(entries, key=_key)


def load_state(root: Path) -> dict[str, Any]:
    """Load workflow state from either legacy single-file or split v3 layout."""
    base = Path(root)
    layout = detect_layout(base)
    if layout == "missing":
        raise ValueError(f"Missing workflow state ({LEGACY_STATE_REL} or {SPLIT_PROJECT_REL})")
    if layout == "legacy":
        return _read_json_dict(legacy_state_path(base))

    project_doc = _read_json_dict(split_project_path(base))
    project_lane = project_doc.get("project")
    if not isinstance(project_lane, dict):
        raise ValueError(f"{SPLIT_PROJECT_REL} requires a 'project' object")
    for k, v in _PROJECT_LANE_DEFAULTS.items():
        project_lane.setdefault(k, list(v) if isinstance(v, list) else v)

    assembled: dict[str, Any] = {
        "state_schema_version": SPLIT_VERSION,
        "project_name": project_doc.get("project_name", ""),
        "approval_policy": project_doc.get("approval_policy", "standard"),
        "approval_policy_history": list(project_doc.get("approval_policy_history") or []),
        "baseline": dict(project_doc.get("baseline") or {}),
        "project": project_lane,
        "changes": {},
        "transition_history": list(project_doc.get("transition_history") or []),
        "approvals_history": list(project_doc.get("approvals_history") or []),
        "reopen_history": list(project_doc.get("reopen_history") or []),
        "skip_history": list(project_doc.get("skip_history") or []),
        "change_history": list(project_doc.get("change_history") or []),
        "reset_history": list(project_doc.get("reset_history") or []),
        "topology_migrations": list(project_doc.get("topology_migrations") or []),
        "upgrade_history": list(project_doc.get("upgrade_history") or []),
        "completed_changes": [],
        "abandoned_changes": [],
        "active_change_id": "",
        "last_transition": None,
        "last_completed_outputs": [],
        "implementation_lease": None,
        "notes": project_doc.get("notes", ""),
    }
    for opt_key in (
        "toolkit_version",
        "ui_mode",
        "ui_platform_modes",
        "ui_mode_history",
        "governance_profile",
        "governance_profile_history",
    ):
        if opt_key in project_doc:
            assembled[opt_key] = project_doc[opt_key]

    changes_dir = split_changes_dir(base)
    if changes_dir.is_dir():
        for lane_file in sorted(changes_dir.glob("*.json")):
            cid = validate_change_id(lane_file.stem)
            raw_lane = _read_json_dict(lane_file)
            lane: dict[str, Any] = {}
            for key in LANE_META_KEYS:
                if key in raw_lane:
                    lane[key] = raw_lane[key]
            for k, v in _LANE_DEFAULTS.items():
                lane.setdefault(k, list(v) if isinstance(v, list) else v)
            lane.setdefault("dependencies", {"required": [], "verified_at": "", "waivers": []})
            # Preserve any extra per-lane fields
            for key, value in raw_lane.items():
                if key in ("state_schema_version", "change_id") or key in LANE_HISTORY_KEYS or key == "change_history":
                    continue
                lane.setdefault(key, value)
            assembled["changes"][cid] = lane

            for hkey in LANE_HISTORY_KEYS:
                for entry in raw_lane.get(hkey) or []:
                    assembled[hkey].append(entry)
            for entry in raw_lane.get("change_history") or []:
                assembled["change_history"].append(entry)

            status = str(lane.get("status", "")).upper()
            if status == "ACCEPTED":
                assembled["completed_changes"].append(
                    {
                        "change_id": cid,
                        "steps": list(lane.get("completed_steps") or []),
                        "completed_at": str(lane.get("completed_at") or ""),
                        "acceptance_evidence": str(lane.get("acceptance_evidence") or ""),
                    }
                )
            elif status == "ABANDONED":
                assembled["abandoned_changes"].append(
                    {
                        "change_id": cid,
                        "abandoned_at": str(lane.get("abandoned_at") or ""),
                        "reason": str(lane.get("abandon_reason") or ""),
                    }
                )

    for hkey in (*LANE_HISTORY_KEYS, "change_history"):
        assembled[hkey] = _sort_history(assembled[hkey])

    return assembled


def _entry_change_id(entry: Any, known_changes: set[str], *, is_change_history: bool = False) -> str | None:
    if not isinstance(entry, dict):
        return None
    cid = entry.get("change_id")
    if isinstance(cid, str) and cid in known_changes:
        return cid
    if is_change_history:
        nxt = entry.get("next_change_id")
        if isinstance(nxt, str) and nxt in known_changes:
            return nxt
    return None


def _entry_fingerprint(entry: Any) -> str:
    return json.dumps(entry, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def _build_split_documents(
    state: dict[str, Any], *, existing_project: dict[str, Any] | None = None
) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    changes = state.get("changes") or {}
    known_changes = set(changes.keys())
    pinned_project: dict[str, set[str]] = {}
    if isinstance(existing_project, dict):
        for hkey in (*LANE_HISTORY_KEYS, "change_history"):
            pinned_project[hkey] = {
                _entry_fingerprint(item) for item in (existing_project.get(hkey) or [])
            }

    proj_doc: dict[str, Any] = {"state_schema_version": SPLIT_VERSION}
    for key in PROJECT_PERSIST_KEYS:
        if key == "state_schema_version":
            continue
        if key in state:
            proj_doc[key] = state[key]
    proj_doc.setdefault("project_name", "")
    proj_doc.setdefault("approval_policy", "standard")
    proj_doc.setdefault("approval_policy_history", [])
    proj_doc.setdefault("baseline", {})
    proj_doc.setdefault("project", dict(_PROJECT_LANE_DEFAULTS))
    proj_doc.setdefault("reset_history", [])
    proj_doc.setdefault("topology_migrations", [])
    proj_doc.setdefault("upgrade_history", [])
    proj_doc.setdefault("notes", "")

    for hkey in (*LANE_HISTORY_KEYS, "change_history"):
        proj_doc[hkey] = []

    lane_docs: dict[str, dict[str, Any]] = {}
    for cid, lane in sorted(changes.items()):
        safe_cid = validate_change_id(cid)
        doc: dict[str, Any] = {
            "state_schema_version": SPLIT_VERSION,
            "change_id": safe_cid,
        }
        for key in LANE_META_KEYS:
            if key in lane:
                doc[key] = lane[key]
        for k, v in _LANE_DEFAULTS.items():
            doc.setdefault(k, list(v) if isinstance(v, list) else v)
        doc.setdefault("dependencies", {"required": [], "verified_at": "", "waivers": []})
        # Preserve any extra lane metadata keys
        for key, value in lane.items():
            if key in ("state_schema_version", "change_id") or key in LANE_HISTORY_KEYS or key == "change_history":
                continue
            doc.setdefault(key, value)
        for hkey in (*LANE_HISTORY_KEYS, "change_history"):
            doc[hkey] = []
        lane_docs[safe_cid] = doc

    for hkey in LANE_HISTORY_KEYS:
        pinned = pinned_project.get(hkey) or set()
        for entry in state.get(hkey) or []:
            if _entry_fingerprint(entry) in pinned:
                proj_doc[hkey].append(entry)
                continue
            owner = _entry_change_id(entry, known_changes)
            if owner is not None:
                lane_docs[owner][hkey].append(entry)
            else:
                proj_doc[hkey].append(entry)

    pinned_ch = pinned_project.get("change_history") or set()
    for entry in state.get("change_history") or []:
        if _entry_fingerprint(entry) in pinned_ch:
            proj_doc["change_history"].append(entry)
            continue
        owner = _entry_change_id(entry, known_changes, is_change_history=True)
        if owner is not None:
            lane_docs[owner]["change_history"].append(entry)
        else:
            proj_doc["change_history"].append(entry)

    # Enrich ACCEPTED / ABANDONED lane metadata from derived summaries if missing
    for item in state.get("completed_changes") or []:
        if not isinstance(item, dict):
            continue
        cid = item.get("change_id")
        if cid in lane_docs:
            if item.get("completed_at") and not lane_docs[cid].get("completed_at"):
                lane_docs[cid]["completed_at"] = item["completed_at"]
            if item.get("acceptance_evidence") and not lane_docs[cid].get("acceptance_evidence"):
                lane_docs[cid]["acceptance_evidence"] = item["acceptance_evidence"]
    for item in state.get("abandoned_changes") or []:
        if not isinstance(item, dict):
            continue
        cid = item.get("change_id")
        if cid in lane_docs:
            if item.get("abandoned_at") and not lane_docs[cid].get("abandoned_at"):
                lane_docs[cid]["abandoned_at"] = item["abandoned_at"]
            if item.get("reason") and not lane_docs[cid].get("abandon_reason"):
                lane_docs[cid]["abandon_reason"] = item["reason"]

    return proj_doc, lane_docs


def save_state(root: Path, state: dict[str, Any], *, force_split: bool = False) -> list[Path]:
    """Persist state to disk and return the list of files actually written.

    In split mode, only files whose content changed are rewritten so untouched
    ``project.json`` and sibling Change lanes stay completely clean in git.
    """
    base = Path(root)
    use_split = force_split or is_split_state(state) or (
        not legacy_state_path(base).is_file() and split_project_path(base).is_file()
    )
    if not use_split:
        target = legacy_state_path(base)
        return [target] if atomic_write_json(target, state) else []

    proj_path = split_project_path(base)
    existing_project: dict[str, Any] | None = None
    if proj_path.is_file():
        try:
            existing_project = _read_json_dict(proj_path)
        except Exception:
            existing_project = None
    proj_doc, lane_docs = _build_split_documents(state, existing_project=existing_project)
    written: list[Path] = []
    if atomic_write_json(proj_path, proj_doc):
        written.append(proj_path)
    for cid, lane_doc in lane_docs.items():
        lane_path = split_change_path(base, cid)
        if atomic_write_json(lane_path, lane_doc):
            written.append(lane_path)
    return written


def reset_split_state(root: Path, fresh_state: dict[str, Any]) -> list[Path]:
    """Replace split-state project file and clear all Change lane files."""
    base = Path(root)
    changes_dir = split_changes_dir(base)
    if changes_dir.is_dir():
        for lane_file in changes_dir.glob("*.json"):
            lane_file.unlink()
    fresh_state["state_schema_version"] = SPLIT_VERSION
    return save_state(base, fresh_state, force_split=True)


def init_split_state(root: Path, state: dict[str, Any]) -> list[Path]:
    """Initialize a fresh Schema 3.0 split-state directory."""
    doc = dict(state)
    doc["state_schema_version"] = SPLIT_VERSION
    return save_state(Path(root), doc, force_split=True)


def event_log_path(root: Path, *, change_id: str | None = None, layout: str | None = None) -> Path:
    """Return the JSONL event log path for the current layout and scope."""
    base = Path(root)
    active_layout = layout or detect_layout(base)
    if active_layout == "split":
        if change_id and str(change_id).strip():
            safe_cid = validate_change_id(change_id)
            return base / SPLIT_EVENTS_DIR_REL / f"{safe_cid}.jsonl"
        return base / SPLIT_EVENTS_DIR_REL / "project.jsonl"
    return base / LEGACY_EVENTS_REL


def append_event(root: Path, event: str, **payload: Any) -> Path:
    """Append an audit event line to the appropriate per-lane or legacy JSONL log."""
    cid = payload.get("change_id")
    if not cid and event in ("change_started", "abandon_change", "archive_change"):
        cid = payload.get("change_id") or payload.get("active_change")
    path = event_log_path(root, change_id=str(cid) if cid else None)
    path.parent.mkdir(parents=True, exist_ok=True)
    record: dict[str, Any] = {"event": event, "at": _now_iso()}
    record.update(payload)
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
    return path


def lock_path(root: Path, scope: str | None = None) -> Path:
    """Return the transaction lock path (per-lane in split mode, single file in legacy)."""
    base = Path(root)
    try:
        layout = detect_layout(base)
    except StateConflictError:
        layout = "legacy"
    if layout == "split":
        safe_scope = "project"
        if scope and str(scope).strip() and str(scope).strip() != "project":
            safe_scope = f"change-{validate_change_id(scope)}"
        return base / SPLIT_LOCKS_DIR_REL / f"{safe_scope}.txn.lock"
    return legacy_state_path(base).parent / (LEGACY_STATE_REL + ".txn.lock")


def split_legacy_state(root: Path, *, reason: str, backup_path: Path | None = None) -> dict[str, Any]:
    """Migrate a v2.0 workflow-state.json into Schema 3.0 split-state and remove legacy file."""
    base = Path(root)
    layout = detect_layout(base)
    if layout == "split":
        return {"status": "already_split", "written": [], "backup": None, "changes": []}
    if layout == "missing":
        raise ValueError(f"Missing {LEGACY_STATE_REL}; cannot split non-existent state.")
    if not str(reason or "").strip():
        raise ValueError("split-state requires --reason")

    legacy_path = legacy_state_path(base)
    legacy_data = _read_json_dict(legacy_path)
    is_v2 = (
        str(legacy_data.get("state_schema_version")) == V2_VERSION
        and isinstance(legacy_data.get("project"), dict)
        and isinstance(legacy_data.get("changes"), dict)
    )
    if not is_v2:
        raise ValueError(
            "split-state requires Schema 2.0 multi-lane state; run `digoo workflow upgrade-state` first."
        )

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup = backup_path or (base / "workflow" / "evidence" / f"state-v3-backup-{stamp}.json")
    atomic_write_json(backup, {"archived_at": _now_iso(), "state": legacy_data})

    migrated = dict(legacy_data)
    migrated["state_schema_version"] = SPLIT_VERSION
    migrated.setdefault("upgrade_history", [])
    migrated["upgrade_history"] = list(migrated["upgrade_history"]) + [
        {
            "at": _now_iso(),
            "from": V2_VERSION,
            "to": SPLIT_VERSION,
            "reason": str(reason).strip(),
            "backup": backup.resolve().relative_to(base.resolve()).as_posix(),
        }
    ]

    written = save_state(base, migrated, force_split=True)
    # Remove legacy file only after split files are safely written and readable.
    _read_json_dict(split_project_path(base))
    legacy_path.unlink()

    append_event(
        base,
        "split_state",
        reason=str(reason).strip(),
        from_version=V2_VERSION,
        to_version=SPLIT_VERSION,
        changes=sorted((legacy_data.get("changes") or {}).keys()),
    )
    return {
        "status": "split",
        "written": written,
        "backup": backup,
        "changes": sorted((legacy_data.get("changes") or {}).keys()),
    }
