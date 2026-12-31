"""Project root discovery, safe path confinement, and fail-closed version checks."""
from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path, PurePosixPath, PureWindowsPath

from digoo import DEFAULT_INSTALL_SOURCE, __version__
from digoo.domain import ProjectRootError, VersionMismatchError

STATE_PROJECT_REL = ".digoo/state/project.json"
_CHANGE_ID_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_VERSION_RE = re.compile(r"^\s*v?(\d+(?:\.\d+)*)")
_OPERATORS = (">=", "<=", "==", "!=", ">", "<")


def validate_change_id(change_id: str) -> str:
    cid = str(change_id or "").strip()
    if not _CHANGE_ID_RE.match(cid):
        raise ValueError(f"Invalid change_id {change_id!r}: expected lowercase kebab-case (e.g. 'user-auth').")
    return cid


def project_root(explicit: Path | str | None = None, cwd: Path | None = None) -> Path:
    """Resolve business project root deterministically without global state."""
    if explicit is not None and str(explicit).strip():
        return Path(explicit).expanduser().resolve()

    env_root = os.environ.get("DIGOO_PROJECT_ROOT", "").strip()
    if env_root:
        return Path(env_root).expanduser().resolve()

    start = (Path(cwd) if cwd is not None else Path.cwd()).expanduser().resolve()
    candidates = [start, *start.parents]

    for directory in candidates:
        if (directory / STATE_PROJECT_REL).is_file():
            return directory.resolve()

    for directory in candidates:
        if (directory / ".git").exists():
            return directory.resolve()

    return start


def safe_resolve_under(root: Path, rel_or_abs: Path | str) -> tuple[Path, str]:
    """Resolve `rel_or_abs` inside `root` and return `(abs_path, posix_relpath)`.

    Raises ProjectRootError if the path traverses outside `root`.
    """
    raw = str(rel_or_abs or "").strip()
    if not raw or "\x00" in raw:
        raise ProjectRootError(f"Invalid empty or NUL path: {rel_or_abs!r}")

    base = Path(root).resolve()
    p = Path(raw)
    resolved = p.resolve() if p.is_absolute() else (base / p).resolve()
    try:
        rel = resolved.relative_to(base).as_posix()
    except ValueError as exc:
        raise ProjectRootError(f"Path escapes project root ({base}): {rel_or_abs!r}") from exc
    return resolved, rel


def validate_relpath(relpath: str) -> str:
    """Validate a clean relative POSIX path without drive letters or '..'."""
    if not isinstance(relpath, str) or not relpath.strip() or "\x00" in relpath:
        raise ProjectRootError(f"Invalid relative path: {relpath!r}")
    if relpath.startswith(("/", "\\")):
        raise ProjectRootError(f"Path must be relative: {relpath!r}")
    if PurePosixPath(relpath).is_absolute() or PureWindowsPath(relpath).is_absolute() or PureWindowsPath(relpath).drive:
        raise ProjectRootError(f"Path must be relative: {relpath!r}")
    parts = re.split(r"[/\\]", relpath)
    if any(part == ".." for part in parts):
        raise ProjectRootError(f"Path traversal ('..') forbidden: {relpath!r}")
    return "/".join(p for p in parts if p and p != ".")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_path(path: Path) -> str:
    """Return deterministic SHA-256 for a file or recursively hashed directory tree."""
    target = Path(path)
    if target.is_file():
        return sha256_file(target)
    h = hashlib.sha256()
    if not target.is_dir():
        h.update(b"<MISSING>")
        return h.hexdigest()
    entries = sorted(p for p in target.rglob("*") if p.is_file())
    if not entries:
        h.update(b"<EMPTY_DIR>")
        return h.hexdigest()
    for p in entries:
        rel = p.relative_to(target).as_posix()
        h.update(rel.encode("utf-8"))
        h.update(b"\0")
        with p.open("rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                h.update(chunk)
        h.update(b"\n")
    return h.hexdigest()


def parse_version(version: str) -> tuple[int, ...]:
    match = _VERSION_RE.match(str(version or ""))
    if not match:
        raise ValueError(f"Invalid version string: {version!r}")
    return tuple(int(part) for part in match.group(1).split("."))


def _cmp_ver(a: tuple[int, ...], b: tuple[int, ...]) -> int:
    width = max(len(a), len(b))
    lhs = a + (0,) * (width - len(a))
    rhs = b + (0,) * (width - len(b))
    return (lhs > rhs) - (lhs < rhs)


def satisfies_spec(version: str, spec: str) -> bool:
    if not isinstance(spec, str) or not spec.strip():
        raise ValueError(f"Empty version spec: {spec!r}")
    v = parse_version(version)
    for clause in [c.strip() for c in spec.split(",")]:
        if not clause:
            raise ValueError(f"Malformed version spec: {spec!r}")
        op_used = None
        rhs = ""
        for op in _OPERATORS:
            if clause.startswith(op):
                op_used = op
                rhs = clause[len(op) :].strip()
                break
        if not op_used or not rhs:
            raise ValueError(f"Invalid version clause {clause!r} in {spec!r}")
        c = _cmp_ver(v, parse_version(rhs))
        ok = (
            (op_used == ">=" and c >= 0)
            or (op_used == "<=" and c <= 0)
            or (op_used == ">" and c > 0)
            or (op_used == "<" and c < 0)
            or (op_used == "==" and c == 0)
            or (op_used == "!=" and c != 0)
        )
        if not ok:
            return False
    return True


def default_version_spec(version: str | None = None) -> str:
    major, minor, _ = parse_version(version or __version__)
    return f">={major}.{minor}.0,<{major + 1}.0.0"


def check_toolkit_version(root: Path, *, current_version: str | None = None) -> None:
    """Fail closed if project `.digoo/state/project.json` pins an incompatible CLI version."""
    state_path = Path(root) / STATE_PROJECT_REL
    if not state_path.is_file():
        return
    try:
        doc = json.loads(state_path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise VersionMismatchError(f"Cannot read {state_path}: {exc}") from exc
    spec = doc.get("toolkit_version") if isinstance(doc, dict) else None
    if not spec:
        return
    in_ci = bool(os.environ.get("CI") or os.environ.get("GITHUB_ACTIONS"))
    if not in_ci and os.environ.get("DIGOO_SKIP_VERSION_CHECK") == "1":
        return
    ver = current_version or __version__
    try:
        ok = satisfies_spec(ver, str(spec))
    except ValueError as exc:
        raise VersionMismatchError(f"Invalid toolkit_version {spec!r}: {exc}") from exc
    if not ok:
        src = os.environ.get("DIGOO_INSTALL_SOURCE") or DEFAULT_INSTALL_SOURCE
        raise VersionMismatchError(
            f"digoo {ver} does not satisfy project requirement {spec!r}. "
            f'Upgrade via: uv tool install --force "{src}@v{ver}"'
        )
