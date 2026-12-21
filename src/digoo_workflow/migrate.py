"""Migrate a legacy v2.x vendored business project repository to clean v3."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any

from . import paths, shell_cmds

_LOCK_FILE = "toolkit-lock.json"
_UPGRADE_LOCK_FILE = ".toolkit-upgrade.lock"
_VENDORED_ROOTS: tuple[str, ...] = ("scripts", ".claude", "prompts", "templates", "process")
_TEXT_SUFFIXES: frozenset[str] = frozenset(
    {".md", ".json", ".yaml", ".yml", ".txt", ".sh", ".py", ".csv"}
)
_MANAGED_FILES: tuple[tuple[str, tuple[str, str]], ...] = (
    ("AGENTS.md", ("<!-- toolkit:begin -->", "<!-- toolkit:end -->")),
    ("AGENTS-zh.md", ("<!-- toolkit:begin -->", "<!-- toolkit:end -->")),
    ("openspec/config.yaml", ("# toolkit:begin", "# toolkit:end")),
    (".gitignore", ("# toolkit:begin", "# toolkit:end")),
)


def _validate_relpath(relpath: object, proj_root_resolved: Path) -> Path:
    """Validate that a lockfile path stays strictly inside `proj_root_resolved`."""
    if not isinstance(relpath, str) or not relpath.strip():
        raise ValueError(f"Invalid locked path: {relpath!r}")
    if relpath.startswith(("/", "\\")):
        raise ValueError(f"Locked path must be relative, got: {relpath!r}")

    posix_p = PurePosixPath(relpath)
    win_p = PureWindowsPath(relpath)
    local_p = Path(relpath)
    if (
        posix_p.is_absolute()
        or win_p.is_absolute()
        or win_p.drive
        or local_p.is_absolute()
        or local_p.anchor
    ):
        raise ValueError(f"Locked path must be relative, got: {relpath!r}")

    parts = re.split(r"[/\\]", relpath)
    if any(part == ".." for part in parts):
        raise ValueError(f"Locked path traversal ('..') is forbidden: {relpath!r}")

    candidate = (proj_root_resolved / relpath).resolve()
    try:
        rel_resolved = candidate.relative_to(proj_root_resolved)
    except ValueError as exc:
        raise ValueError(f"Locked path escapes project root: {relpath!r}") from exc

    if str(rel_resolved) == ".":
        raise ValueError(f"Locked path must not resolve to project root: {relpath!r}")
    return candidate


def _extract_expected_sha(entry: object, relpath: str) -> str | None:
    """Support both `relpath -> '<sha256>'` and `relpath -> {'sha256': '...'}`."""
    if entry is None:
        return None
    if isinstance(entry, str):
        val = entry.strip()
        return val or None
    if isinstance(entry, dict):
        raw = entry.get("sha256")
        if raw is None:
            return None
        if isinstance(raw, str):
            val = raw.strip()
            return val or None
        raise ValueError(f"Invalid sha256 value for {relpath!r}: {raw!r}")
    raise ValueError(f"Invalid lockfile entry for {relpath!r}: {entry!r}")


def _matches_sha256(path: Path, expected: str) -> bool:
    """Compare SHA-256 digest (accepting LF-normalized match for text files)."""
    data = path.read_bytes()
    expected_norm = expected.strip().lower()
    if hashlib.sha256(data).hexdigest() == expected_norm:
        return True
    if path.suffix.lower() in _TEXT_SUFFIXES:
        lf_data = data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
        if hashlib.sha256(lf_data).hexdigest() == expected_norm:
            return True
    return False


def _has_paired_block(text: str, markers: tuple[str, str]) -> bool:
    begin, end = markers
    start = text.find(begin)
    if start < 0:
        return False
    return text.find(end, start + len(begin)) >= 0


def _strip_paired_blocks(text: str, markers: tuple[str, str]) -> tuple[str, bool]:
    """Strip paired `begin..end` blocks while preserving surrounding project text."""
    begin, end = markers
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    changed = False
    while True:
        start = normalized.find(begin)
        if start < 0:
            break
        stop = normalized.find(end, start + len(begin))
        if stop < 0:
            break
        line_start = normalized.rfind("\n", 0, start) + 1
        if not normalized[line_start:start].strip(" \t"):
            start = line_start
        after = stop + len(end)
        while after < len(normalized) and normalized[after] in (" ", "\t"):
            after += 1
        if after < len(normalized) and normalized[after] == "\n":
            after += 1
        normalized = normalized[:start] + normalized[after:]
        changed = True

    if not changed:
        return text, False

    collapsed = re.sub(r"\n(?:[ \t]*\n){2,}", "\n\n", normalized).strip("\n")
    return (f"{collapsed}\n" if collapsed else ""), True


def _prune_empty_vendored_dirs(proj_root: Path) -> list[str]:
    """Remove empty directories inside vendored roots without touching proj_root or non-empty dirs."""
    pruned: list[str] = []
    for root_name in _VENDORED_ROOTS:
        root_dir = proj_root / root_name
        if not root_dir.is_dir() or root_dir.is_symlink():
            continue
        subdirs = sorted(
            (p for p in root_dir.rglob("*") if p.is_dir() and not p.is_symlink()),
            key=lambda p: len(p.parts),
            reverse=True,
        )
        for sub in subdirs:
            if not any(sub.iterdir()):
                sub.rmdir()
                pruned.append(sub.relative_to(proj_root).as_posix())
        if root_dir.is_dir() and not any(root_dir.iterdir()):
            root_dir.rmdir()
            pruned.append(root_name)
    return pruned


def _check_clean_git_tree(proj_root: Path) -> int:
    if not (proj_root / ".git").exists():
        return 0
    try:
        proc = subprocess.run(
            ["git", "-C", str(proj_root), "status", "--porcelain"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except OSError as exc:
        print(f"ERROR: Failed to check git status: {exc}", file=sys.stderr)
        return 1
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip()
        print(f"ERROR: git status failed: {detail}", file=sys.stderr)
        return 1
    if proc.stdout.strip():
        print("ERROR: working tree is dirty; commit or stash changes first", file=sys.stderr)
        return 1
    return 0


def run_migrate(argv: list[str]) -> int:
    """Handle `digoo migrate-from-vendor [--dry-run] [--force-drop-forks] [--root <dir>]`."""
    parser = argparse.ArgumentParser(
        prog="digoo migrate-from-vendor",
        description="Migrate a legacy v2.x vendored repository to clean v3.",
    )
    parser.add_argument(
        "--root",
        default=None,
        help="Project root directory (default: detected project root).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print planned deletions, managed-block strips, and state updates without mutating disk.",
    )
    parser.add_argument(
        "--force-drop-forks",
        action="store_true",
        help="Discard locally modified vendored files (forks) during migration.",
    )
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else 0

    proj_root = paths.project_root(explicit=args.root).resolve()
    lock_path = proj_root / _LOCK_FILE
    if not lock_path.is_file():
        print(f"ERROR: Missing {_LOCK_FILE} in {proj_root}", file=sys.stderr)
        return 1

    try:
        lock: Any = json.loads(lock_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        print(f"ERROR: Failed to read {_LOCK_FILE}: {exc}", file=sys.stderr)
        return 1

    if not isinstance(lock, dict) or not isinstance(lock.get("files"), dict):
        print(f"ERROR: Invalid {_LOCK_FILE}: missing 'files' object", file=sys.stderr)
        return 1

    if not args.dry_run:
        rc_git = _check_clean_git_tree(proj_root)
        if rc_git != 0:
            return rc_git

    locked_targets: list[tuple[str, Path]] = []
    seen_relpaths: set[str] = set()
    forks: set[str] = set()

    try:
        for relpath, entry in lock["files"].items():
            target = _validate_relpath(relpath, proj_root)
            expected_sha = _extract_expected_sha(entry, str(relpath))
            locked_targets.append((str(relpath), target))
            seen_relpaths.add(str(relpath))
            if target.is_file() and expected_sha is not None:
                if not _matches_sha256(target, expected_sha):
                    forks.add(str(relpath))

        raw_forks = lock.get("forks")
        if raw_forks is not None:
            if not isinstance(raw_forks, list):
                raise ValueError("Invalid 'forks' field in toolkit-lock.json (expected list)")
            for fork_rel in raw_forks:
                target = _validate_relpath(fork_rel, proj_root)
                forks.add(str(fork_rel))
                if str(fork_rel) not in seen_relpaths:
                    locked_targets.append((str(fork_rel), target))
                    seen_relpaths.add(str(fork_rel))
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    if forks and not args.force_drop_forks:
        print("ERROR: Locally modified vendored files (forks) detected:", file=sys.stderr)
        for fork_path in sorted(forks):
            print(f"  - {fork_path}", file=sys.stderr)
        print("Re-run with --force-drop-forks to discard local forks and migrate.", file=sys.stderr)
        return 1

    managed_updates: list[tuple[str, Path, str]] = []
    for relpath, markers in _MANAGED_FILES:
        path = proj_root / relpath
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            print(f"ERROR: Failed to read managed file {relpath}: {exc}", file=sys.stderr)
            return 1
        if _has_paired_block(text, markers):
            stripped, changed = _strip_paired_blocks(text, markers)
            if changed:
                managed_updates.append((relpath, path, stripped))

    state_path = proj_root / "workflow-state.json"
    state_raw: bytes | None = None
    state_data: dict[str, Any] | None = None
    target_version_spec = paths.default_version_spec()
    if state_path.is_file():
        try:
            state_raw = state_path.read_bytes()
            parsed = json.loads(state_raw.decode("utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            print(f"ERROR: Failed to read workflow-state.json: {exc}", file=sys.stderr)
            return 1
        if not isinstance(parsed, dict):
            print("ERROR: workflow-state.json must contain a JSON object", file=sys.stderr)
            return 1
        state_data = parsed

    planned_deletes = [rel for rel, target in locked_targets if target.exists() or target.is_symlink()]
    planned_deletes.append(_LOCK_FILE)
    upgrade_lock_path = proj_root / _UPGRADE_LOCK_FILE
    if upgrade_lock_path.exists() or upgrade_lock_path.is_symlink():
        planned_deletes.append(_UPGRADE_LOCK_FILE)

    if args.dry_run:
        print(f"Migration plan (dry-run) for {proj_root}:")
        print("Planned deletions:")
        for rel in planned_deletes:
            print(f"  - delete {rel}")
        print("Planned managed-block strips:")
        if managed_updates:
            for rel, _p, _text in managed_updates:
                print(f"  - strip toolkit block from {rel}")
        else:
            print("  - (none)")
        if state_data is not None:
            print("Planned workflow-state.json update:")
            print("  - backup to workflow/state-backups/pre-v3-migrate-<UTC-timestamp>.json")
            print(f"  - set toolkit_version = {target_version_spec!r}")
        print("[dry-run] No files modified.")
        return 0

    for _rel, target in locked_targets:
        if target.is_file() or target.is_symlink():
            target.unlink()

    _prune_empty_vendored_dirs(proj_root)

    if lock_path.exists() or lock_path.is_symlink():
        lock_path.unlink()
    if upgrade_lock_path.exists() or upgrade_lock_path.is_symlink():
        upgrade_lock_path.unlink()

    for _rel, path, new_text in managed_updates:
        path.write_text(new_text, encoding="utf-8")

    if state_data is not None and state_raw is not None:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        backup_dir = proj_root / "workflow" / "state-backups"
        backup_dir.mkdir(parents=True, exist_ok=True)
        backup_path = backup_dir / f"pre-v3-migrate-{stamp}.json"
        backup_path.write_bytes(state_raw)

        state_data["toolkit_version"] = target_version_spec
        state_path.write_text(
            json.dumps(state_data, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

    return shell_cmds.run_ci_check(["--root", str(proj_root)])
