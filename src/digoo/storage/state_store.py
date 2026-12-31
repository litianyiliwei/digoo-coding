"""Native per-lane split-state + append-only event log storage (Schema 4.0).

Every Change lane lives in its own isolated JSON file and JSONL event stream:
  .digoo/state/project.json
  .digoo/state/changes/<change-id>.json
  .digoo/events/project.jsonl
  .digoo/events/<change-id>.jsonl

No legacy single-file state, no volatile cross-branch fields, and atomic
dirty-write-only saves keep git merges across parallel Changes conflict-free.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from digoo import __version__
from digoo.domain import StateError
from digoo.spec import load_workflow_spec
from digoo.storage.paths import STATE_PROJECT_REL, default_version_spec, validate_change_id

SCHEMA_VERSION = "4.0"
CHANGES_DIR_REL = ".digoo/state/changes"
EVENTS_DIR_REL = ".digoo/events"
EVIDENCE_DIR_REL = ".digoo/evidence"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def project_state_path(root: Path) -> Path:
    return Path(root) / STATE_PROJECT_REL


def change_state_path(root: Path, change_id: str) -> Path:
    cid = validate_change_id(change_id)
    return Path(root) / CHANGES_DIR_REL / f"{cid}.json"


def event_log_path(root: Path, change_id: str | None = None) -> Path:
    if change_id:
        return Path(root) / EVENTS_DIR_REL / f"{validate_change_id(change_id)}.jsonl"
    return Path(root) / EVENTS_DIR_REL / "project.jsonl"


def evidence_dir(root: Path, change_id: str | None = None) -> Path:
    if change_id:
        return Path(root) / EVIDENCE_DIR_REL / validate_change_id(change_id)
    return Path(root) / EVIDENCE_DIR_REL / "project"


def has_state(root: Path) -> bool:
    return project_state_path(root).is_file()


def _canonical_json(data: Any) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False, sort_keys=True) + "\n"


def atomic_write_json(path: Path, data: Any) -> bool:
    """Atomically write canonical JSON only when content actually changed."""
    rendered = _canonical_json(data)
    if path.is_file():
        try:
            if path.read_text(encoding="utf-8") == rendered:
                return False
        except OSError:
            pass
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(rendered, encoding="utf-8")
    os.replace(tmp, path)
    return True


def _read_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise StateError(f"Missing state file: {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise StateError(f"Corrupt state JSON at {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise StateError(f"State file must contain a JSON object: {path}")
    return data


def init_project_state(
    root: Path,
    *,
    project_name: str = "PENDING",
    track: str = "full",
    approval_policy: str | None = None,
) -> dict[str, Any]:
    """Initialize a fresh Schema 4.0 split-state project file."""
    spec = load_workflow_spec()
    track_spec = spec.track(track)
    first_stage = track_spec.project_stages[0] if track_spec.project_stages else "PROJECT_COMPLETE"
    eff_policy = (approval_policy or track_spec.approval_policy or "standard").strip().lower()
    if eff_policy not in ("standard", "auto-low-risk"):
        raise StateError(f"Invalid approval_policy {eff_policy!r}; expected 'standard' or 'auto-low-risk'.")

    doc: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "toolkit_version": default_version_spec(__version__),
        "project_name": project_name,
        "track": track_spec.id,
        "approval_policy": eff_policy,
        "baseline": {
            "status": "DRAFT",
            "frozen_at": "",
            "manifest_sha256": "",
        },
        "lane": {
            "current_step": first_stage,
            "completed_steps": [],
            "skipped_steps": [],
            "pending_approvals": [],
            "blocked_items": [],
        },
        "approvals_history": [],
        "transition_history": [],
        "reopen_history": [],
    }
    atomic_write_json(project_state_path(root), doc)
    append_event(root, "project_initialized", track=track_spec.id)
    return doc


def load_project_state(root: Path) -> dict[str, Any]:
    doc = _read_json(project_state_path(root))
    if str(doc.get("schema_version")) != SCHEMA_VERSION:
        raise StateError(
            f"Unsupported state schema_version {doc.get('schema_version')!r}; expected {SCHEMA_VERSION!r}"
        )
    if not isinstance(doc.get("lane"), dict):
        raise StateError("project.json missing 'lane' object")
    return doc


def save_project_state(root: Path, doc: dict[str, Any]) -> bool:
    return atomic_write_json(project_state_path(root), doc)


def list_change_ids(root: Path) -> list[str]:
    cdir = Path(root) / CHANGES_DIR_REL
    if not cdir.is_dir():
        return []
    return sorted(p.stem for p in cdir.glob("*.json") if p.is_file())


def load_change_state(root: Path, change_id: str) -> dict[str, Any]:
    return _read_json(change_state_path(root, change_id))


def save_change_state(root: Path, change_id: str, doc: dict[str, Any]) -> bool:
    return atomic_write_json(change_state_path(root, change_id), doc)


def load_all_changes(root: Path) -> dict[str, dict[str, Any]]:
    return {cid: load_change_state(root, cid) for cid in list_change_ids(root)}


def create_change_state(
    root: Path,
    change_id: str,
    *,
    track: str,
    dependencies: list[str] | None = None,
    base_commit: str = "",
) -> dict[str, Any]:
    cid = validate_change_id(change_id)
    path = change_state_path(root, cid)
    if path.is_file():
        raise StateError(f"Change lane already exists: {cid}")

    spec = load_workflow_spec()
    track_spec = spec.track(track)
    first_step = track_spec.change_stages[0]

    doc: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "change_id": cid,
        "status": "ACTIVE",
        "track": track_spec.id,
        "base_commit": base_commit,
        "started_at": now_iso(),
        "completed_at": "",
        "dependencies": {
            "required": list(dependencies or []),
            "waivers": [],
        },
        "lane": {
            "current_step": first_step,
            "completed_steps": [],
            "skipped_steps": [],
            "pending_approvals": [],
            "blocked_items": [],
        },
        "approvals_history": [],
        "transition_history": [],
        "skip_history": [],
        "reopen_history": [],
    }
    atomic_write_json(path, doc)
    append_event(root, "change_started", change_id=cid, track=track_spec.id, first_step=first_step)
    return doc


def append_event(root: Path, event: str, *, change_id: str | None = None, **payload: Any) -> Path:
    path = event_log_path(root, change_id=change_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    record: dict[str, Any] = {"at": now_iso(), "event": event}
    if change_id:
        record["change_id"] = change_id
    record.update(payload)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
    return path
