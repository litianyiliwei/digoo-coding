"""Unified approval ledger for footprint deltas and static-analyzer waivers.

Canonical file (Stage 08 mutable, Stage 09 frozen after Reviewer sign-off):
  changes/<change-id>/evidence/exceptions.json

Also transparently reads legacy sources (read-only backward compatibility):
  - changes/<change-id>/evidence/footprint-delta.json (`requested_paths` / `approved_paths`)
  - changes/<change-id>/evidence/static-waivers.json (`waivers` / `requested_waivers`)
  - .digoo/ir/changes/<change-id>.json (`static_waivers[]`)
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from digoo.domain import Diagnostic, Severity

VALID_KINDS = frozenset({"footprint_delta", "static_waiver"})
VALID_STATUSES = frozenset({"REQUESTED", "APPROVED", "REJECTED"})


def exceptions_path(root: Path, change_id: str) -> Path:
    return Path(root) / "changes" / change_id / "evidence" / "exceptions.json"


def _norm_status(raw_status: Any, approver: str, *, allow_implicit_approve: bool = True) -> str:
    st = str(raw_status or "").strip().upper()
    if st in VALID_STATUSES:
        return st
    if allow_implicit_approve and approver:
        return "APPROVED"
    return "REQUESTED"


def load_all_exceptions(
    root: Path,
    change_id: str,
    *,
    ch_doc: dict[str, Any] | None = None,
) -> tuple[list[dict[str, Any]], list[Diagnostic]]:
    """Aggregate normalized exception entries across unified ledger and legacy files."""
    base = Path(root)
    entries: list[dict[str, Any]] = []
    diags: list[Diagnostic] = []

    # 1. Unified canonical ledger: exceptions.json
    ex_rel = f"changes/{change_id}/evidence/exceptions.json"
    ex_path = base / ex_rel
    if ex_path.is_file():
        try:
            doc = json.loads(ex_path.read_text(encoding="utf-8"))
        except Exception as exc:
            diags.append(Diagnostic("EXCEPTION_PARSE", Severity.ERROR, f"Invalid exceptions.json: {exc}", path=ex_rel))
            doc = None
        if isinstance(doc, dict):
            raw_list = doc.get("exceptions")
            if raw_list is not None and not isinstance(raw_list, list):
                diags.append(
                    Diagnostic("EXCEPTION_PARSE", Severity.ERROR, "exceptions.json `exceptions` must be a list.", path=ex_rel)
                )
            else:
                for idx, item in enumerate(raw_list or [], start=1):
                    if not isinstance(item, dict):
                        diags.append(
                            Diagnostic(
                                "EXCEPTION_PARSE",
                                Severity.ERROR,
                                f"exceptions.json entry #{idx} must be an object.",
                                path=ex_rel,
                            )
                        )
                        continue
                    approver = str(item.get("approved_by") or item.get("reviewer") or item.get("approver") or "").strip()
                    entries.append(
                        {
                            "id": str(item.get("id") or f"EXC-{idx:03d}").strip(),
                            "kind": str(item.get("kind") or "").strip().lower(),
                            "status": _norm_status(item.get("status"), approver, allow_implicit_approve=False),
                            "path": str(item.get("path") or "").strip().replace("\\", "/"),
                            "rule": str(item.get("rule") or "").strip(),
                            "reason": str(item.get("reason") or "").strip(),
                            "requested_by": str(item.get("requested_by") or "").strip(),
                            "approved_by": approver,
                            "source": "exceptions.json",
                            "rel": ex_rel,
                        }
                    )
        elif doc is not None:
            diags.append(Diagnostic("EXCEPTION_PARSE", Severity.ERROR, "exceptions.json must be a JSON object.", path=ex_rel))

    # 2. Legacy footprint-delta.json
    fd_rel = f"changes/{change_id}/evidence/footprint-delta.json"
    fd_path = base / fd_rel
    if fd_path.is_file():
        try:
            fd_doc = json.loads(fd_path.read_text(encoding="utf-8"))
        except Exception as exc:
            diags.append(Diagnostic("FOOTPRINT_DELTA_PARSE", Severity.ERROR, f"Invalid footprint-delta.json: {exc}", path=fd_rel))
            fd_doc = None
        if isinstance(fd_doc, dict):
            raw_fd = list(fd_doc.get("requested_paths") or []) + list(fd_doc.get("approved_paths") or [])
            for idx, item in enumerate(raw_fd, start=1):
                if isinstance(item, dict) and item.get("path"):
                    approver = str(item.get("reviewer") or item.get("approved_by") or "").strip()
                    entries.append(
                        {
                            "id": f"FD-{idx:03d}",
                            "kind": "footprint_delta",
                            "status": _norm_status(item.get("status"), approver, allow_implicit_approve=False),
                            "path": str(item["path"]).strip().replace("\\", "/"),
                            "rule": "",
                            "reason": str(item.get("reason") or "").strip(),
                            "requested_by": str(item.get("requested_by") or "").strip(),
                            "approved_by": approver,
                            "source": "footprint-delta.json",
                            "rel": fd_rel,
                        }
                    )
                elif isinstance(item, str) and item.strip():
                    entries.append(
                        {
                            "id": f"FD-{idx:03d}",
                            "kind": "footprint_delta",
                            "status": "REQUESTED",
                            "path": item.strip().replace("\\", "/"),
                            "rule": "",
                            "reason": "",
                            "requested_by": "",
                            "approved_by": "",
                            "source": "footprint-delta.json",
                            "rel": fd_rel,
                        }
                    )

    # 3. Legacy static-waivers.json
    sw_rel = f"changes/{change_id}/evidence/static-waivers.json"
    sw_path = base / sw_rel
    if sw_path.is_file():
        try:
            sw_doc = json.loads(sw_path.read_text(encoding="utf-8"))
        except Exception as exc:
            diags.append(Diagnostic("STATIC_WAIVER_PARSE", Severity.ERROR, f"Invalid static-waivers.json: {exc}", path=sw_rel))
            sw_doc = None
        if isinstance(sw_doc, dict):
            raw_sw = list(sw_doc.get("waivers") or []) + list(sw_doc.get("requested_waivers") or [])
            for idx, item in enumerate(raw_sw, start=1):
                if not isinstance(item, dict):
                    diags.append(
                        Diagnostic(
                            "STATIC_WAIVER_UNAPPROVED",
                            Severity.ERROR,
                            f"static-waivers.json entry #{idx} must be an object with rule, path, reason, and reviewer.",
                            path=sw_rel,
                        )
                    )
                    continue
                approver = str(item.get("reviewer") or item.get("approver") or item.get("approved_by") or "").strip()
                entries.append(
                    {
                        "id": f"SW-{idx:03d}",
                        "kind": "static_waiver",
                        "status": _norm_status(item.get("status"), approver),
                        "path": str(item.get("path") or "").strip().replace("\\", "/"),
                        "rule": str(item.get("rule") or "").strip(),
                        "reason": str(item.get("reason") or "").strip(),
                        "requested_by": str(item.get("requested_by") or "").strip(),
                        "approved_by": approver,
                        "source": "static-waivers.json",
                        "rel": sw_rel,
                    }
                )

    # 4. Legacy Change IR static_waivers[]
    if isinstance(ch_doc, dict):
        ir_rel = f".digoo/ir/changes/{change_id}.json"
        for idx, w in enumerate(ch_doc.get("static_waivers") or [], start=1):
            if not isinstance(w, dict):
                continue
            rule = str(w.get("rule") or "").strip()
            path = str(w.get("path") or "").strip().replace("\\", "/")
            reason = str(w.get("reason") or "").strip()
            approver = str(w.get("approver") or w.get("reviewer") or w.get("approved_by") or "").strip()
            if rule and path and reason:
                raw_st = str(w.get("status") or "").strip().upper()
                # Legacy Change IR static_waivers[] must NOT auto-promote to APPROVED without explicit status + approver
                status = "APPROVED" if (raw_st == "APPROVED" and approver) else ("REJECTED" if raw_st == "REJECTED" else "REQUESTED")
                entries.append(
                    {
                        "id": f"IR-SW-{idx:03d}",
                        "kind": "static_waiver",
                        "status": status,
                        "path": path,
                        "rule": rule,
                        "reason": reason,
                        "requested_by": "",
                        "approved_by": approver,
                        "source": "change-ir",
                        "rel": ir_rel,
                    }
                )

    return entries, diags


def validate_stage09_exceptions(
    root: Path,
    change_id: str,
    *,
    builder_identity: str = "",
) -> list[Diagnostic]:
    """Fail-closed Stage 09 check across unified `exceptions.json` and legacy waiver/delta files."""
    ch_doc: dict[str, Any] | None = None
    ir_path = Path(root) / ".digoo" / "ir" / "changes" / f"{change_id}.json"
    if ir_path.is_file():
        try:
            loaded = json.loads(ir_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                ch_doc = loaded
        except Exception:
            ch_doc = None
    entries, diags = load_all_exceptions(root, change_id, ch_doc=ch_doc)
    for e in entries:
        src = e["source"]
        rel = e["rel"]
        kind = e["kind"]
        if kind not in VALID_KINDS:
            diags.append(
                Diagnostic(
                    "EXCEPTION_KIND_INVALID",
                    Severity.ERROR,
                    f"{src} entry {e['id']} has invalid kind {kind!r} (expected footprint_delta or static_waiver).",
                    path=rel,
                )
            )
            continue
        if kind == "static_waiver" and e["rule"] == "*":
            code = "STATIC_WAIVER_WILDCARD_FORBIDDEN" if src == "static-waivers.json" else "EXCEPTION_WILDCARD_FORBIDDEN"
            diags.append(
                Diagnostic(
                    code,
                    Severity.ERROR,
                    f"{src} entry {e['id']} cannot use wildcard rule '*'; name the exact rule ID.",
                    path=rel,
                )
            )
            continue
        if e["status"] != "APPROVED" or not e["approved_by"] or not e["reason"]:
            if src == "static-waivers.json":
                code = "STATIC_WAIVER_UNAPPROVED"
            elif src == "footprint-delta.json":
                code = "FOOTPRINT_DELTA_UNAPPROVED"
            else:
                code = "EXCEPTION_UNAPPROVED"
            diags.append(
                Diagnostic(
                    code,
                    Severity.ERROR,
                    f"{src} entry {e['id']} ({kind}: {e['path'] or e['rule']}) must have status='APPROVED', non-empty reason, and reviewer/approved_by in Stage 09.",
                    path=rel,
                )
            )
            continue
        if builder_identity and e["approved_by"].lower() == builder_identity.lower():
            code = "STATIC_WAIVER_SELF_SIGNED" if src == "static-waivers.json" else "EXCEPTION_SELF_SIGNED"
            diags.append(
                Diagnostic(
                    code,
                    Severity.ERROR,
                    f"{src} entry {e['id']} cannot be self-signed by builder ({e['approved_by']!r}).",
                    path=rel,
                )
            )
    return diags
