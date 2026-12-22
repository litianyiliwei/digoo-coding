#!/usr/bin/env python3
"""Detect overlapping ``### Implementation Slice`` paths across active Changes.

Supports both Schema 2.0 (single-file) and Schema 3.0 (split-state) projects,
as well as direct directory scanning via ``--all-dirs``. Detects all three
collision classes:
  - ``owned`` <-> ``owned``
  - ``integration`` <-> ``integration``
  - ``owned`` <-> ``integration`` (cross-overlap)

By default, overlaps are reported as advisory warnings (exit 0) so teams can
coordinate split or merge order early. Pass ``--strict`` to fail closed
(exit 1) in CI or pre-merge checks.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
import gate_common as gm  # noqa: E402

from digoo_workflow import paths as _digoo_paths  # noqa: E402
from digoo_workflow import state_store as _state_store  # noqa: E402

_NA_VALUES = {"", "n/a", "na", "none", "无", "-"}


def _norm_slice_path(value: str) -> str:
    raw = str(value or "").replace("\\", "/").strip().strip("`'\"").strip()
    if raw.casefold() in _NA_VALUES:
        return ""
    while raw.startswith("./"):
        raw = raw[2:]
    raw = raw.rstrip("/")
    if raw.endswith("/**"):
        raw = raw[:-3].rstrip("/")
    if raw.casefold() in _NA_VALUES:
        return ""
    return raw


def _paths_overlap(left: str, right: str) -> bool:
    if not left or not right:
        return False
    return left == right or left.startswith(right + "/") or right.startswith(left + "/")


def _extract_slice_paths(design_path: Path) -> dict[str, list[str]]:
    text = design_path.read_text(encoding="utf-8", errors="replace")
    parsed = gm.parse_slice(text)
    owned: list[str] = []
    for item in parsed.get("owned") or []:
        norm = _norm_slice_path(item)
        if norm and norm not in owned:
            owned.append(norm)
    integration: list[str] = []
    for entry in parsed.get("integration") or []:
        raw_path = entry.get("path") if isinstance(entry, dict) else entry
        norm = _norm_slice_path(raw_path)
        if norm and norm not in integration:
            integration.append(norm)
    return {"owned": owned, "integration": integration}


def _active_change_ids(root: Path, *, all_dirs: bool) -> list[str]:
    changes_root = root / "openspec" / "changes"
    if not all_dirs and _state_store.has_state(root):
        state = _state_store.load_state(root)
        lanes = state.get("changes") or {}
        if isinstance(lanes, dict):
            return sorted(
                cid
                for cid, lane in lanes.items()
                if isinstance(lane, dict) and str(lane.get("status", "ACTIVE")).upper() == "ACTIVE"
            )
    if not changes_root.is_dir():
        return []
    return sorted(
        entry.name
        for entry in changes_root.iterdir()
        if entry.is_dir() and entry.name != "archive"
    )


def find_overlaps(
    root: Path,
    *,
    change_id: str | None = None,
    all_dirs: bool = False,
) -> tuple[list[str], list[dict]]:
    """Return ``(checked_change_ids, overlap_records)``."""
    base = Path(root).resolve()
    candidates = _active_change_ids(base, all_dirs=all_dirs)
    if change_id and change_id not in candidates:
        candidates = sorted(set(candidates) | {change_id})

    slices: dict[str, dict[str, list[str]]] = {}
    checked: list[str] = []
    for cid in candidates:
        design_path = base / "openspec" / "changes" / cid / "design.md"
        if not design_path.is_file():
            continue
        parsed = _extract_slice_paths(design_path)
        if parsed["owned"] or parsed["integration"]:
            slices[cid] = parsed
            checked.append(cid)

    overlaps: list[dict] = []
    seen_keys: set[tuple[str, str, str, str, str, str]] = set()
    ordered = sorted(slices.keys())
    for i, cid_a in enumerate(ordered):
        for cid_b in ordered[i + 1 :]:
            if change_id and change_id not in (cid_a, cid_b):
                continue
            for kind_a in ("owned", "integration"):
                for kind_b in ("owned", "integration"):
                    for path_a in slices[cid_a][kind_a]:
                        for path_b in slices[cid_b][kind_b]:
                            if _paths_overlap(path_a, path_b):
                                key = (cid_a, kind_a, path_a, cid_b, kind_b, path_b)
                                if key in seen_keys:
                                    continue
                                seen_keys.add(key)
                                overlaps.append(
                                    {
                                        "change_a": cid_a,
                                        "kind_a": kind_a,
                                        "path_a": path_a,
                                        "change_b": cid_b,
                                        "kind_b": kind_b,
                                        "path_b": path_b,
                                        "relation": f"{kind_a}<->{kind_b}",
                                    }
                                )
    return checked, overlaps


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="check-slice-overlap.py",
        description="Check overlapping Implementation Slice paths across active Changes.",
    )
    parser.add_argument(
        "--root",
        default=None,
        help="Project root directory (default: detected project root).",
    )
    parser.add_argument(
        "--change-id",
        default=None,
        help="Only report overlaps involving this Change ID.",
    )
    parser.add_argument(
        "--all-dirs",
        action="store_true",
        help="Scan all openspec/changes/* directories instead of filtering by workflow state.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit 1 when any slice overlap is detected (default: advisory exit 0).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit machine-readable JSON output.",
    )
    args = parser.parse_args(argv)

    root = _digoo_paths.project_root(explicit=args.root)
    try:
        checked, overlaps = find_overlaps(
            root,
            change_id=args.change_id,
            all_dirs=args.all_dirs,
        )
    except Exception as exc:
        print(f"SLICE_OVERLAP_ERROR: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(
            json.dumps(
                {
                    "checked_changes": checked,
                    "overlap_count": len(overlaps),
                    "overlaps": overlaps,
                    "status": (
                        "FAILED"
                        if (overlaps and args.strict)
                        else ("WARNING" if overlaps else "OK")
                    ),
                },
                indent=2,
                ensure_ascii=False,
            )
        )
        return 1 if (overlaps and args.strict) else 0

    if not overlaps:
        print(f"SLICE_OVERLAP_OK (checked {len(checked)} change(s))")
        return 0

    for item in overlaps:
        label = "SLICE_OVERLAP_CONFLICT" if args.strict else "SLICE_OVERLAP_WARNING"
        print(
            f"{label}: {item['change_a']} ({item['kind_a']}:{item['path_a']}) "
            f"<-> {item['change_b']} ({item['kind_b']}:{item['path_b']})"
        )
    if args.strict:
        print(f"SLICE_OVERLAP_FAILED ({len(overlaps)} overlap(s))")
        return 1
    print(f"SLICE_OVERLAP_WARNINGS={len(overlaps)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
