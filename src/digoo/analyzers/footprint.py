"""Git footprint enforcement and cross-Change Implementation Slice overlap detector."""
from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import subprocess
from pathlib import Path
from typing import Any

from digoo.domain import Diagnostic, Severity
from digoo.storage import ir_store, state_store

GOVERNED_PREFIXES = (".digoo/", "changes/", "docs/")


def _matches_any(rel: str, patterns: list[str]) -> bool:
    norm = rel.replace("\\", "/")
    for pat in patterns:
        p = str(pat or "").replace("\\", "/").strip()
        if not p:
            continue
        if p.endswith("/**"):
            prefix = p[:-3].rstrip("/")
            if norm == prefix or norm.startswith(prefix + "/"):
                return True
        elif p.endswith("/"):
            if norm.startswith(p):
                return True
        elif fnmatch.fnmatch(norm, p) or norm == p:
            return True
    return False


def _patterns_overlap(a: str, b: str) -> bool:
    pa = a.replace("\\", "/").rstrip("/")
    pb = b.replace("\\", "/").rstrip("/")
    base_a = pa[:-3] if pa.endswith("/**") else pa
    base_b = pb[:-3] if pb.endswith("/**") else pb
    if base_a == base_b:
        return True
    if base_a.startswith(base_b + "/") or base_b.startswith(base_a + "/"):
        return True
    return fnmatch.fnmatch(base_a, pb) or fnmatch.fnmatch(base_b, pa)


def git_head_commit(root: Path) -> str:
    """Return current Git HEAD commit SHA, or empty string outside Git/unborn repo."""
    base = Path(root).resolve()
    if not (base / ".git").exists():
        return ""
    proc = subprocess.run(
        ["git", "-C", str(base), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    return proc.stdout.strip() if proc.returncode == 0 else ""


def _effective_base_ref(root: Path, change_id: str | None, base_ref: str | None) -> str | None:
    if base_ref and str(base_ref).strip():
        return str(base_ref).strip()
    env_ref = os.environ.get("DIGOO_DIFF_BASE", "").strip()
    if env_ref:
        return env_ref
    if change_id and state_store.change_state_path(root, change_id).is_file():
        try:
            cdoc = state_store.load_change_state(root, change_id)
            bc = str(cdoc.get("base_commit") or "").strip()
            if bc:
                return bc
        except Exception:
            pass
    return None


def git_changed_files(root: Path, *, base_ref: str | None = None) -> list[str] | None:
    """Return modified/untracked files relative to `root` (and committed diffs since `base_ref`).

    Returns None outside Git.
    """
    base = Path(root).resolve()
    if not (base / ".git").exists():
        return None
    proc = subprocess.run(
        ["git", "-C", str(base), "status", "--porcelain", "-uall"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if proc.returncode != 0:
        return None
    files: set[str] = set()
    for line in proc.stdout.splitlines():
        if len(line) < 4:
            continue
        entry = line[3:].strip()
        if " -> " in entry:
            entry = entry.split(" -> ", 1)[1].strip()
        if entry:
            files.add(entry.replace("\\", "/"))

    if base_ref:
        diff_proc = subprocess.run(
            ["git", "-C", str(base), "diff", "--name-only", f"{base_ref}...HEAD"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        if diff_proc.returncode == 0:
            for line in diff_proc.stdout.splitlines():
                entry = line.strip()
                if entry:
                    files.add(entry.replace("\\", "/"))

    return sorted(files)


def compute_diff_snapshot(
    root: Path,
    *,
    changed_files: list[str] | None = None,
    base_ref: str | None = None,
    change_id: str | None = None,
) -> dict[str, Any]:
    """Compute a deterministic snapshot of changed code files for Stage 08 -> 09 pinning."""
    base = Path(root).resolve()
    eff_base = _effective_base_ref(base, change_id, base_ref)
    head_commit = git_head_commit(base)

    files = changed_files if changed_files is not None else (git_changed_files(base, base_ref=eff_base) or [])
    code_files = [
        rel
        for rel in sorted(set(files))
        if not rel.startswith(GOVERNED_PREFIXES) and rel not in ("AGENTS.md", ".gitignore")
    ]
    h = hashlib.sha256()
    for rel in code_files:
        h.update(rel.encode("utf-8"))
        h.update(b"\0")
        p = base / rel
        if p.is_file():
            h.update(p.read_bytes())
        else:
            h.update(b"<DELETED>")
        h.update(b"\n")
    return {
        "base_commit": eff_base or head_commit,
        "head_commit": head_commit,
        "changed_files": code_files,
        "diff_sha256": h.hexdigest(),
    }


def check_scope_bloat(changed_code_files: list[str], max_changed_files: int) -> list[Diagnostic]:
    """Emit an advisory warning when a Change modifies too many code files in one batch."""
    if max_changed_files <= 0:
        return []
    count = len(changed_code_files)
    if count <= max_changed_files:
        return []
    return [
        Diagnostic(
            "FOOTPRINT_SCOPE_BLOAT",
            Severity.WARN,
            f"Change modifies {count} code file(s), exceeding track scope guideline ({max_changed_files}).",
            fix_hint="Split large Changes vertically by user_journey (JRN-xxx) so AI/human review stays focused on flow closure.",
        )
    ]


def check_change_footprint(
    root: Path,
    change_id: str,
    *,
    changed_files: list[str] | None = None,
    base_ref: str | None = None,
    require_delta_approval: bool = False,
    max_changed_files: int = 0,
) -> list[Diagnostic]:
    """Ensure code modifications stay within declared Change IR `slice.owned` / `slice.integration`."""
    ir_path = ir_store.change_ir_path(root, change_id)
    if not ir_path.is_file():
        return [Diagnostic("FOOTPRINT_NO_IR", Severity.ERROR, f"Missing Change IR for {change_id}")]
    ch = json.loads(ir_path.read_text(encoding="utf-8"))
    sl = ch.get("slice") or {}
    allowed = list(sl.get("owned") or []) + list(sl.get("integration") or [])

    diags: list[Diagnostic] = []
    # Include footprint-delta.json paths; Stage 09 requires reviewer approval on every delta
    delta_path = Path(root) / "changes" / change_id / "evidence" / "footprint-delta.json"
    if delta_path.is_file():
        try:
            delta = json.loads(delta_path.read_text(encoding="utf-8"))
            for item in delta.get("approved_paths") or []:
                if isinstance(item, dict) and item.get("path"):
                    if require_delta_approval and not str(item.get("reviewer") or "").strip():
                        diags.append(
                            Diagnostic(
                                "FOOTPRINT_DELTA_UNAPPROVED",
                                Severity.ERROR,
                                f"footprint-delta path {item['path']!r} is missing reviewer approval.",
                                path=f"changes/{change_id}/evidence/footprint-delta.json",
                            )
                        )
                    allowed.append(str(item["path"]))
                elif isinstance(item, str):
                    if require_delta_approval:
                        diags.append(
                            Diagnostic(
                                "FOOTPRINT_DELTA_UNAPPROVED",
                                Severity.ERROR,
                                f"footprint-delta entry {item!r} must be an object with reviewer & reason in Stage 09.",
                                path=f"changes/{change_id}/evidence/footprint-delta.json",
                            )
                        )
                    allowed.append(item)
        except Exception as exc:
            diags.append(
                Diagnostic(
                    "FOOTPRINT_DELTA_PARSE",
                    Severity.ERROR,
                    f"Invalid footprint-delta.json: {exc}",
                    path=f"changes/{change_id}/evidence/footprint-delta.json",
                )
            )

    if not allowed:
        diags.append(Diagnostic("FOOTPRINT_SLICE_EMPTY", Severity.ERROR, "Change IR declares no slice.owned paths"))
        return diags

    eff_base = _effective_base_ref(root, change_id, base_ref)
    files = changed_files if changed_files is not None else git_changed_files(root, base_ref=eff_base)
    if files is None:
        return diags

    code_files: list[str] = []
    for rel in files:
        if rel.startswith(GOVERNED_PREFIXES) or rel in ("AGENTS.md", ".gitignore"):
            continue
        code_files.append(rel)
        if not _matches_any(rel, allowed):
            diags.append(
                Diagnostic(
                    "FOOTPRINT_OUT_OF_SLICE",
                    Severity.ERROR,
                    f"Modified file '{rel}' is outside declared Implementation Slice for {change_id}.",
                    path=rel,
                    fix_hint="Revert out-of-slice edit, update slice in Stage 07, or declare in footprint-delta.json.",
                )
            )
    diags.extend(check_scope_bloat(code_files, max_changed_files))
    return diags


def check_slice_overlap(root: Path, *, focus_change_id: str | None = None) -> list[Diagnostic]:
    """Detect owned/integration slice collisions across all ACTIVE Change lanes."""
    active_slices: dict[str, dict[str, list[str]]] = {}
    for cid, cdoc in state_store.load_all_changes(root).items():
        if str(cdoc.get("status") or "").upper() != "ACTIVE":
            continue
        ir_path = ir_store.change_ir_path(root, cid)
        if not ir_path.is_file():
            continue
        try:
            ch = json.loads(ir_path.read_text(encoding="utf-8"))
        except Exception:
            continue
        sl = ch.get("slice") or {}
        active_slices[cid] = {
            "owned": [str(x) for x in (sl.get("owned") or [])],
            "integration": [str(x) for x in (sl.get("integration") or [])],
        }

    diags: list[Diagnostic] = []
    cids = sorted(active_slices)
    for i, a in enumerate(cids):
        for b in cids[i + 1 :]:
            if focus_change_id and focus_change_id not in (a, b):
                continue
            sa, sb = active_slices[a], active_slices[b]
            for ka in ("owned", "integration"):
                for kb in ("owned", "integration"):
                    for pa in sa[ka]:
                        for pb in sb[kb]:
                            if _patterns_overlap(pa, pb):
                                diags.append(
                                    Diagnostic(
                                        "SLICE_OVERLAP",
                                        Severity.WARN,
                                        f"Slice overlap ({ka}<->{kb}): {a}({pa}) <-> {b}({pb})",
                                        fix_hint="Serialize Changes via roadmap dependencies or split disjoint directories.",
                                    )
                                )
    return diags
