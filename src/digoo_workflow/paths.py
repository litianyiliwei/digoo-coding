"""Path resolution and fail-closed version constraint checks for digoo_workflow."""
from __future__ import annotations

import importlib.resources
import json
import os
import re
from pathlib import Path, PurePosixPath, PureWindowsPath

from . import DEFAULT_INSTALL_SOURCE, __version__

_VERSION_RE = re.compile(r"^\s*v?(\d+(?:\.\d+)*)\s*$")
_OPERATORS = (">=", "<=", "==", "!=", ">", "<")


class VersionMismatchError(RuntimeError):
    """Raised when the installed digoo-workflow version violates workflow-state.json."""


def toolkit_root() -> Path:
    """Return the resolved root directory of bundled digoo_workflow assets."""
    ref = importlib.resources.files("digoo_workflow.assets")
    if isinstance(ref, os.PathLike):
        return Path(os.fspath(ref)).resolve()
    return Path(str(ref)).resolve()


def toolkit_asset(relpath: str) -> Path:
    """Resolve a bundled asset relative to toolkit_root(), blocking traversal."""
    if not isinstance(relpath, str) or not relpath.strip():
        raise ValueError("Asset path must be a non-empty relative path.")
    if relpath.startswith(("/", "\\")):
        raise ValueError(f"Asset path must be relative, got absolute-like path: {relpath!r}")

    posix_p = PurePosixPath(relpath)
    win_p = PureWindowsPath(relpath)
    local_p = Path(relpath)
    if posix_p.is_absolute() or win_p.is_absolute() or win_p.drive or local_p.is_absolute() or local_p.anchor:
        raise ValueError(f"Asset path must be relative, got: {relpath!r}")

    parts = re.split(r"[/\\]", relpath)
    if any(part == ".." for part in parts):
        raise ValueError(f"Asset path traversal ('..') is forbidden: {relpath!r}")

    root = toolkit_root()
    candidate = (root / relpath).resolve()
    try:
        rel_resolved = candidate.relative_to(root)
    except ValueError as exc:
        raise ValueError(f"Asset path escapes toolkit root: {relpath!r}") from exc

    if str(rel_resolved) == ".":
        raise ValueError(f"Asset path must point to a file or subdirectory: {relpath!r}")

    if not candidate.exists():
        raise FileNotFoundError(f"Toolkit asset not found: {relpath}")
    return candidate


def project_root(explicit: Path | str | None = None, cwd: Path | None = None) -> Path:
    """Resolve the business project root using deterministic priority rules.

    Priority:
    1. explicit path argument
    2. DIGOO_PROJECT_ROOT environment variable
    3. Walk up from cwd (or Path.cwd()) for workflow-state.json
    4. Walk up from cwd (or Path.cwd()) for .git
    5. Fallback to cwd (or Path.cwd())
    """
    if explicit is not None and str(explicit).strip():
        return Path(explicit).expanduser().resolve()

    env_root = os.environ.get("DIGOO_PROJECT_ROOT", "").strip()
    if env_root:
        return Path(env_root).expanduser().resolve()

    start = (Path(cwd) if cwd is not None else Path.cwd()).expanduser().resolve()
    candidates = [start, *start.parents]

    for directory in candidates:
        if (directory / "workflow-state.json").is_file() or (
            directory / "workflow" / "state" / "project.json"
        ).is_file():
            return directory.resolve()

    for directory in candidates:
        if (directory / ".git").exists():
            return directory.resolve()

    return start


def parse_version(version: str) -> tuple[int, ...]:
    """Parse a dotted numeric version string into a tuple of integers."""
    if not isinstance(version, str):
        raise ValueError(f"Version must be a string, got {type(version).__name__}")
    match = _VERSION_RE.match(version)
    if not match:
        raise ValueError(f"Invalid version string: {version!r}")
    return tuple(int(part) for part in match.group(1).split("."))


def _compare_versions(lhs: tuple[int, ...], rhs: tuple[int, ...]) -> int:
    width = max(len(lhs), len(rhs))
    a = lhs + (0,) * (width - len(lhs))
    b = rhs + (0,) * (width - len(rhs))
    return (a > b) - (a < b)


def satisfies_spec(version: str, spec: str) -> bool:
    """Evaluate comma-separated version constraints (>=, <=, >, <, ==, !=) using stdlib."""
    if not isinstance(spec, str) or not spec.strip():
        raise ValueError(f"Invalid empty version specifier: {spec!r}")

    v_tuple = parse_version(version)
    clauses = [clause.strip() for clause in spec.split(",")]
    if any(not clause for clause in clauses):
        raise ValueError(f"Invalid version specifier with empty clause: {spec!r}")

    for clause in clauses:
        op_used: str | None = None
        rhs_str: str = ""
        for op in _OPERATORS:
            if clause.startswith(op):
                op_used = op
                rhs_str = clause[len(op) :].strip()
                break
        if op_used is None or not rhs_str:
            raise ValueError(f"Unsupported or malformed version clause {clause!r} in {spec!r}")

        t_tuple = parse_version(rhs_str)
        cmp = _compare_versions(v_tuple, t_tuple)
        ok = (
            (op_used == ">=" and cmp >= 0)
            or (op_used == "<=" and cmp <= 0)
            or (op_used == ">" and cmp > 0)
            or (op_used == "<" and cmp < 0)
            or (op_used == "==" and cmp == 0)
            or (op_used == "!=" and cmp != 0)
        )
        if not ok:
            return False

    return True


def default_version_spec(version: str | None = None) -> str:
    """Return the default major-compatible specifier for the given or current version."""
    ver = version if version is not None else __version__
    major = parse_version(ver)[0]
    return f">={major}.0.0,<{major + 1}.0.0"


def install_source() -> str:
    """Return the configured install source URL (honoring DIGOO_INSTALL_SOURCE)."""
    override = os.environ.get("DIGOO_INSTALL_SOURCE", "").strip()
    return override or DEFAULT_INSTALL_SOURCE


def _is_truthy_env(name: str) -> bool:
    val = os.environ.get(name, "").strip().lower()
    return val not in ("", "0", "false", "no", "off")


def check_toolkit_version(proj_root: Path, *, current_version: str | None = None) -> None:
    """Fail closed if workflow state specifies an incompatible toolkit_version."""
    from . import state_store

    base = Path(proj_root)
    try:
        layout = state_store.detect_layout(base)
    except state_store.StateConflictError as exc:
        raise VersionMismatchError(str(exc)) from exc
    if layout == "missing":
        return None
    state_path = (
        state_store.split_project_path(base)
        if layout == "split"
        else state_store.legacy_state_path(base)
    )

    try:
        data = json.loads(state_path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise VersionMismatchError(
            f"Unable to read {state_path} for toolkit_version check: {exc}"
        ) from exc

    if not isinstance(data, dict):
        raise VersionMismatchError(f"Invalid JSON object in {state_path}")

    spec = data.get("toolkit_version")
    if spec is None or (isinstance(spec, str) and not spec.strip()):
        return None

    in_ci = _is_truthy_env("CI") or _is_truthy_env("GITHUB_ACTIONS")
    if not in_ci and os.environ.get("DIGOO_SKIP_VERSION_CHECK", "").strip() == "1":
        return None

    ver = current_version if current_version is not None else __version__
    src = install_source()
    try:
        matched = satisfies_spec(ver, str(spec))
    except ValueError as exc:
        raise VersionMismatchError(
            f"Invalid toolkit_version specifier {spec!r} in {state_path}: {exc}. "
            f"Reinstall from {src} and run `digoo plugin install --all`."
        ) from exc

    if not matched:
        raise VersionMismatchError(
            f"Toolkit version {ver} does not satisfy project requirement {spec!r} "
            f"(from {state_path}). Upgrade with:\n"
            f'  uv tool install --force "{src}@v..." && digoo plugin install --all'
        )
    return None
