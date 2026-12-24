"""Isolated git worktree management for parallel single-developer Changes."""
from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

from digoo.storage.paths import validate_change_id


def _git(root: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


def worktree_add(root: Path, change_id: str, *, target_dir: Path | None = None, branch: str | None = None) -> dict[str, Any]:
    cid = validate_change_id(change_id)
    base = Path(root).resolve()
    br = branch or f"change/{cid}"
    dest = (target_dir if target_dir is not None else base.parent / f"{base.name}-wt-{cid}").resolve()

    # Create branch if it does not exist yet
    chk = _git(base, ["rev-parse", "--verify", br])
    if chk.returncode == 0:
        proc = _git(base, ["worktree", "add", str(dest), br])
    else:
        proc = _git(base, ["worktree", "add", "-b", br, str(dest)])
    if proc.returncode != 0:
        raise RuntimeError(f"git worktree add failed: {(proc.stderr or proc.stdout).strip()}")
    return {"change_id": cid, "branch": br, "path": str(dest)}


def worktree_list(root: Path) -> list[dict[str, str]]:
    proc = _git(Path(root).resolve(), ["worktree", "list", "--porcelain"])
    if proc.returncode != 0:
        raise RuntimeError(f"git worktree list failed: {(proc.stderr or proc.stdout).strip()}")
    entries: list[dict[str, str]] = []
    cur: dict[str, str] = {}
    for line in proc.stdout.splitlines():
        if not line.strip():
            if cur:
                entries.append(cur)
                cur = {}
            continue
        k, _, v = line.partition(" ")
        cur[k] = v.strip()
    if cur:
        entries.append(cur)
    return entries


def worktree_remove(root: Path, change_id: str, *, force: bool = False) -> dict[str, Any]:
    cid = validate_change_id(change_id)
    base = Path(root).resolve()
    dest = (base.parent / f"{base.name}-wt-{cid}").resolve()
    args = ["worktree", "remove"]
    if force:
        args.append("--force")
    args.append(str(dest))
    proc = _git(base, args)
    if proc.returncode != 0:
        raise RuntimeError(f"git worktree remove failed: {(proc.stderr or proc.stdout).strip()}")
    return {"change_id": cid, "removed": str(dest)}
