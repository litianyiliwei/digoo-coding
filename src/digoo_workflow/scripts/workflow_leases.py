"""Pure implementation-lease and slice-overlap helpers for workflow.py."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Callable


def norm_lease_path(value: object) -> str:
    """Normalize a slice path prefix for overlap comparison."""
    text = str(value or "").replace("\\", "/").strip()
    while text.startswith("./"):
        text = text[2:]
    text = text.rstrip("/")
    if text.endswith("/**"):
        text = text[:-3].rstrip("/")
    return text


def slice_paths_for_change(root: Path, cid: str) -> dict[str, list[str]] | None:
    """Return ``{'owned': [...], 'integration': [...]}`` or ``None`` when unavailable."""
    design = root / f"openspec/changes/{cid}/design.md"
    if not design.is_file():
        return None
    try:
        import gate_common

        parsed = gate_common.parse_slice(design.read_text(encoding="utf-8"))
    except Exception:
        return None
    owned = [norm_lease_path(item) for item in parsed.get("owned") or [] if norm_lease_path(item)]
    integration: list[str] = []
    for entry in parsed.get("integration") or []:
        path = entry.get("path") if isinstance(entry, dict) else entry
        normed = norm_lease_path(path)
        if normed:
            integration.append(normed)
    return {"owned": owned, "integration": integration}


def declaration_valid(root: Path, scripts_dir: Path, cid: str) -> bool:
    """Return True when ``check-change-footprint.py --declaration-only`` exits 0."""
    script = scripts_dir / "check-change-footprint.py"
    if not script.is_file():
        return False
    result = subprocess.run(
        [sys.executable, str(script), cid, "--declaration-only"],
        cwd=str(root),
        capture_output=True,
        text=True,
    )
    return result.returncode == 0


def paths_overlap(left: list[str], right: list[str]) -> bool:
    """Return True when any path prefix in ``left`` overlaps any in ``right``."""
    if not left or not right:
        return False
    for first in left:
        for second in right:
            if first == second or first.startswith(second + "/") or second.startswith(first + "/"):
                return True
    return False


def lane_at_or_after_implementation(state: dict, cid: str) -> bool:
    """Return True when a Change lane is ACTIVE in Stage 08, 09, or 10."""
    lane = (state.get("changes") or {}).get(cid) or {}
    if str(lane.get("status", "")).upper() != "ACTIVE":
        return False
    return lane.get("current_step") in (
        "08-implementation-orchestrator",
        "09-independent-verification",
        "10-acceptance-audit",
    )


def _holders(lease: dict | None) -> set[str]:
    if not isinstance(lease, dict):
        return set()
    return set(lease.get("change_ids") or ([lease.get("change_id")] if lease.get("change_id") else []))


def acquire_implementation_lease(
    state: dict,
    cid: str,
    *,
    is_split: bool,
    strategy: str,
    active_ids: list[str],
    slice_paths_fn: Callable[[str], dict[str, list[str]] | None],
    declaration_valid_fn: Callable[[str], bool],
    now_fn: Callable[[], str],
) -> None:
    """Acquire an exclusive lease, or a shared one when footprints are disjoint.

    In Schema 3.0 split-state mode, isolation is enforced by git branches /
    worktrees and PR/CI gates rather than a shared local JSON lease.
    """
    if is_split:
        return
    lease = state.get("implementation_lease")
    if strategy == "none" or not lease:
        if lease:
            existing = _holders(lease)
            if existing and existing != {cid}:
                raise ValueError("IMPLEMENTATION_LEASE_HELD: " + ", ".join(sorted(existing)))
        state["implementation_lease"] = {"mode": "exclusive", "change_id": cid, "acquired_at": now_fn()}
        return
    others = [other for other in active_ids if other != cid and lane_at_or_after_implementation(state, other)]
    fallback = False
    if not others:
        state["implementation_lease"] = {"mode": "shared", "change_ids": [cid], "acquired_at": now_fn()}
        return
    own = slice_paths_fn(cid)
    if own:
        own = {
            "owned": [norm_lease_path(item) for item in own.get("owned") or []],
            "integration": [norm_lease_path(item) for item in own.get("integration") or []],
        }
    if not own or not declaration_valid_fn(cid) or not (own["owned"] or own["integration"]):
        fallback = True
    if not fallback:
        for other in others:
            other_slice = slice_paths_fn(other)
            if other_slice:
                other_slice = {
                    "owned": [norm_lease_path(item) for item in other_slice.get("owned") or []],
                    "integration": [norm_lease_path(item) for item in other_slice.get("integration") or []],
                }
            if not other_slice or not declaration_valid_fn(other):
                fallback = True
                break
            if not (other_slice["owned"] or other_slice["integration"]):
                fallback = True
                break
            if paths_overlap(own["owned"], other_slice["owned"]) or paths_overlap(
                own["integration"], other_slice["integration"]
            ):
                fallback = True
                break
    if fallback:
        existing = _holders(lease)
        if existing and existing != {cid}:
            raise ValueError("IMPLEMENTATION_LEASE_HELD: " + ", ".join(sorted(existing)))
        state["implementation_lease"] = {"mode": "exclusive", "change_id": cid, "acquired_at": now_fn()}
        return
    existing = _holders(lease)
    existing |= {cid}
    state["implementation_lease"] = {"mode": "shared", "change_ids": sorted(existing), "acquired_at": now_fn()}


def release_implementation_lease(state: dict, cid: str, *, is_split: bool) -> None:
    """Release ``cid`` from the implementation lease (no-op in split-state mode)."""
    if is_split:
        return
    lease = state.get("implementation_lease")
    if not lease:
        return
    holders = _holders(lease)
    if cid in holders:
        holders.discard(cid)
        if not holders:
            state["implementation_lease"] = None
        elif lease.get("mode") == "shared":
            lease["change_ids"] = sorted(holders)
            state["implementation_lease"] = lease
        else:
            state["implementation_lease"] = None
