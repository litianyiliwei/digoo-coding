"""Git worktree helper for parallel single-developer Change execution."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from . import paths, state_store


def _run_git(cwd: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


def _git_toplevel(proj_root: Path) -> Path:
    proc = _run_git(proj_root, ["rev-parse", "--show-toplevel"])
    if proc.returncode != 0 or not proc.stdout.strip():
        detail = proc.stderr.strip() or proc.stdout.strip() or "not a git repository"
        raise ValueError(f"git worktree requires a git repository: {detail}")
    return Path(proc.stdout.strip()).resolve()


def _parse_worktree_list(output: str) -> list[dict[str, str]]:
    entries: list[dict[str, str]] = []
    current: dict[str, str] = {}
    for raw_line in output.splitlines():
        line = raw_line.strip()
        if not line:
            if current:
                entries.append(current)
                current = {}
            continue
        if " " in line:
            key, val = line.split(" ", 1)
            current[key] = val.strip()
        else:
            current[line] = "true"
    if current:
        entries.append(current)
    return entries


def _default_worktree_path(repo_root: Path, change_id: str) -> Path:
    return repo_root.parent / f"{repo_root.name}-wt-{change_id}"


def _cmd_add(args: argparse.Namespace) -> int:
    cid = state_store.validate_change_id(args.change_id)
    proj_root = paths.project_root(explicit=args.root)
    repo_root = _git_toplevel(proj_root)
    branch = (args.branch or f"change/{cid}").strip()
    target = (
        Path(args.path).expanduser().resolve()
        if args.path
        else _default_worktree_path(repo_root, cid).resolve()
    )
    if target.exists():
        print(f"ERROR: Target worktree path already exists: {target}", file=sys.stderr)
        return 1

    branch_exists = _run_git(repo_root, ["show-ref", "--verify", "--quiet", f"refs/heads/{branch}"])
    if branch_exists.returncode == 0:
        proc = _run_git(repo_root, ["worktree", "add", str(target), branch])
    else:
        git_args = ["worktree", "add", "-b", branch, str(target)]
        if args.base:
            git_args.append(args.base)
        proc = _run_git(repo_root, git_args)

    if proc.returncode != 0:
        detail = proc.stderr.strip() or proc.stdout.strip() or "git worktree add failed"
        print(f"ERROR: {detail}", file=sys.stderr)
        return 1

    layout = "missing"
    try:
        layout = state_store.detect_layout(repo_root)
    except state_store.StateConflictError as exc:
        print(f"WARNING: {exc}", file=sys.stderr)

    print(f"WORKTREE_ADDED={target}")
    print(f"BRANCH={branch}")
    print(f"CHANGE_ID={cid}")
    if layout == "legacy":
        print(
            "NOTE=Project uses single-file workflow-state.json (v2.0). "
            "Run `digoo workflow split-state --reason \"enable parallel worktrees\"` "
            "on main before advancing workflow state concurrently."
        )
    return 0


def _cmd_list(args: argparse.Namespace) -> int:
    proj_root = paths.project_root(explicit=args.root)
    repo_root = _git_toplevel(proj_root)
    proc = _run_git(repo_root, ["worktree", "list", "--porcelain"])
    if proc.returncode != 0:
        detail = proc.stderr.strip() or proc.stdout.strip() or "git worktree list failed"
        print(f"ERROR: {detail}", file=sys.stderr)
        return 1
    entries = _parse_worktree_list(proc.stdout)
    if args.json:
        print(json.dumps(entries, indent=2, ensure_ascii=False))
        return 0
    for item in entries:
        wt_path = item.get("worktree", "")
        branch = item.get("branch", "(detached)")
        if branch.startswith("refs/heads/"):
            branch = branch[len("refs/heads/") :]
        head = item.get("HEAD", "")[:8]
        print(f"{wt_path}\t{branch}\t{head}")
    return 0


def _cmd_remove(args: argparse.Namespace) -> int:
    cid = state_store.validate_change_id(args.change_id)
    proj_root = paths.project_root(explicit=args.root)
    repo_root = _git_toplevel(proj_root)
    target = (
        Path(args.path).expanduser().resolve()
        if args.path
        else _default_worktree_path(repo_root, cid).resolve()
    )
    git_args = ["worktree", "remove"]
    if args.force:
        git_args.append("--force")
    git_args.append(str(target))
    proc = _run_git(repo_root, git_args)
    if proc.returncode != 0:
        detail = proc.stderr.strip() or proc.stdout.strip() or "git worktree remove failed"
        print(f"ERROR: {detail}", file=sys.stderr)
        return 1
    print(f"WORKTREE_REMOVED={target}")
    print(f"CHANGE_ID={cid}")
    return 0


def run_worktree(argv: list[str]) -> int:
    """Handle `digoo worktree <add|list|remove> ...`."""
    parser = argparse.ArgumentParser(
        prog="digoo worktree",
        description="Manage isolated git worktrees for parallel Change execution.",
    )
    sub = parser.add_subparsers(dest="subcmd", required=True)

    p_add = sub.add_parser("add", help="Create a git worktree and branch for a Change.")
    p_add.add_argument("change_id", help="Change ID (e.g. order-management).")
    p_add.add_argument("--branch", default=None, help="Branch name (default: change/<change-id>).")
    p_add.add_argument("--base", default=None, help="Base commit/ref for new branch (default: HEAD).")
    p_add.add_argument("--path", default=None, help="Target directory (default: ../<repo>-wt-<change-id>).")
    p_add.add_argument("--root", default=None, help="Project/repository root.")

    p_list = sub.add_parser("list", help="List git worktrees.")
    p_list.add_argument("--json", action="store_true", help="Emit JSON output.")
    p_list.add_argument("--root", default=None, help="Project/repository root.")

    p_rm = sub.add_parser("remove", help="Remove a Change git worktree.")
    p_rm.add_argument("change_id", help="Change ID.")
    p_rm.add_argument("--path", default=None, help="Worktree directory (default: ../<repo>-wt-<change-id>).")
    p_rm.add_argument("--force", action="store_true", help="Force removal even if dirty.")
    p_rm.add_argument("--root", default=None, help="Project/repository root.")

    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else 0

    try:
        if args.subcmd == "add":
            return _cmd_add(args)
        if args.subcmd == "list":
            return _cmd_list(args)
        if args.subcmd == "remove":
            return _cmd_remove(args)
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 2
