#!/usr/bin/env python3
"""Shared parsers for module-package and Change-slice gates.

Every function resolves the project root from the module-level ``ROOT`` unless an
explicit ``root`` argument is given, so tests may replace ``ROOT`` with a temp dir.

``parse_slice`` returns:
  primary (str), owner_module (str), related_modules (list[str]), shape (str),
  packages (list[str]), owned (list[str]),
  integration (list[{"path","reason","task"}]), module_card (str),
  frozen (list[{"id","path"}]), out_of_context (str),
  present (list of canonical field names found in the block).

``parse_roadmap`` returns {"rows": [dict], "amendments": [dict]} with table rows
keyed by the header names as written in the roadmap.
"""
from __future__ import annotations

import csv
import hashlib
import json
import re
import subprocess
from pathlib import Path

from digoo_workflow import paths as _digoo_paths  # noqa: E402

ROOT: Path | None = None


def _default_root() -> Path:
    """Resolve the active project root dynamically unless a test monkeypatches ROOT."""
    return Path(ROOT).resolve() if ROOT is not None else _digoo_paths.project_root()
MAIN_ROADMAP_HEADINGS = {
    "## candidate changes",
    "## 1. 路线图总表",
    "## roadmap overview",
    "## 1. roadmap",
}
AMENDMENT_ROADMAP_HEADINGS = {"## roadmap amendments", "## 路线图修订"}

EXCLUDED_PATTERNS = (
    "openspec/changes/{change_id}/**",
    "openspec/changes/archive/**",
    "workflow/**",
)
EXCLUDED_EXACT = {
    "workflow-state.json",
    "toolkit-lock.json",
    "docs/architecture/baseline-status.md",
    "docs/architecture/baseline-manifest.json",
    "docs/architecture/constraint-registry.json",
    "docs/project/toolchain-report.md",
}

SLICE_HEADING_RE = re.compile(r"^\s*###\s+(implementation slice|实现切片)\s*$", re.I)
NEXT_HEADING_RE = re.compile(r"^#{1,3}\s")
TOP_BULLET_RE = re.compile(r"^-\s+(.*)$")
NESTED_BULLET_RE = re.compile(r"^\s+-\s+(.*)$")

CHANGE_ID_KEYS = {"change id", "change-id", "change_id", "变更 id", "变更id", "变更编号"}
STRATEGIES = {"none", "footprint", "module-packages"}

# Canonical platform vocabulary used by Stage 02/04/05 declarations and
# Stage 06/07 UI routing. UI_PLATFORMS carry user-facing UI; NON_UI_PLATFORMS
# support backend/API/CLI/worker/SDK projects cleanly without forcing a fake UI.
UI_PLATFORMS = {
    "web", "h5", "mini-program", "app", "android", "ios", "harmonyos",
    "desktop", "pda",
}
NON_UI_PLATFORMS = {
    "api", "backend", "cli", "service", "worker", "sdk",
}
PLATFORMS = UI_PLATFORMS | NON_UI_PLATFORMS
PLATFORM_ALIASES = {
    "web端": "web", "pc": "web", "pc端": "web", "浏览器": "web",
    "h5端": "h5", "小程序": "mini-program", "weapp": "mini-program",
    "微信小程序": "mini-program",
    "app端": "app", "移动端": "app", "mobile": "app", "客户端": "app",
    "android端": "android", "安卓": "android", "app-android": "android",
    "app-ios": "ios", "ios端": "ios", "苹果": "ios",
    "harmony": "harmonyos", "鸿蒙": "harmonyos", "app-harmony": "harmonyos",
    "桌面端": "desktop", "pda端": "pda",
    "后端": "backend", "后端服务": "backend", "server": "backend",
    "接口": "api", "纯接口": "api", "rest": "api", "graphql": "api",
    "命令行": "cli", "工具": "cli",
    "服务端": "service", "微服务": "service",
    "后台任务": "worker", "批处理": "worker", "定时任务": "worker", "job": "worker", "batch": "worker",
    "库": "sdk", "组件库": "sdk", "lib": "sdk",
}
PLATFORM_SPLIT_RE = re.compile(r"[;,；，、]")

# Native 5-strategy UI model (Stage 03 project default + per-Change override).
# Stage 01/02 are UI-strategy-agnostic; Stage 03 selects ui_mode; downstream
# scripts read resolve_ui_context() capability flags instead of branching on 5 modes.
UI_MODES = ("design-first", "design-prototype-reuse", "requirements-direct", "mixed", "no-ui")
UI_MODE_SET = set(UI_MODES)
UI_MODE_ALIASES = {
    "design-first": "design-first",
    "design_first": "design-first",
    "ui-first": "design-first",
    "先设计ui": "design-first",
    "design-prototype-reuse": "design-prototype-reuse",
    "design_prototype_reuse": "design-prototype-reuse",
    "prototype-reuse": "design-prototype-reuse",
    "prototype_reuse": "design-prototype-reuse",
    "design-code-reuse": "design-prototype-reuse",
    "原型代码复用": "design-prototype-reuse",
    "复用原型代码": "design-prototype-reuse",
    "requirements-direct": "requirements-direct",
    "requirements_direct": "requirements-direct",
    "direct": "requirements-direct",
    "direct-from-requirements": "requirements-direct",
    "需求直出": "requirements-direct",
    "无ui稿直出": "requirements-direct",
    "mixed": "mixed",
    "hybrid": "mixed",
    "混合": "mixed",
    "前台设计后台直出": "mixed",
    "no-ui": "no-ui",
    "no_ui": "no-ui",
    "none": "no-ui",
    "纯后端": "no-ui",
    "无ui": "no-ui",
}
DEFAULT_MIXED_DESIGN_FIRST_PLATFORMS = {
    "app", "android", "ios", "harmonyos", "mini-program", "h5",
}
DEFAULT_MIXED_DIRECT_PLATFORMS = {"web", "desktop", "pda"}
_PAGE_ID_RE = re.compile(r"\bPAGE-\d{3}\b")
_UI_MODE_LINE_RE = re.compile(
    r"^-\s*(?:UI\s*mode|UI\s*策略|UI\s*开发模式)[:：]\s*`?([^`\n]+?)`?\s*$",
    re.M | re.I,
)
_DIRECT_PLATFORMS_LINE_RE = re.compile(
    r"^-\s*(?:Direct\s*platforms(?:\s*\([^)]*\))?|直出平台(?:\s*（[^）]*）)?)[:：]\s*(.+)$",
    re.M | re.I,
)
_AUDIT_NA_RE = re.compile(
    r"^-\s*(?:设计来源状态|Design source status)[:：]\s*N/A\s*$", re.M | re.I
)
_AUDIT_DIRECT_RE = re.compile(
    r"^-\s*(?:设计来源状态|Design source status)[:：]\s*DIRECT_FROM_REQUIREMENTS\s*$",
    re.M | re.I,
)
_AUDIT_PENDING_RE = re.compile(
    r"^-\s*(?:设计来源状态|Design source status)[:：]\s*PENDING\b", re.M | re.I
)


def normalize_ui_mode(value: str) -> str:
    """Return canonical ui_mode ('design-first'|'design-prototype-reuse'|'requirements-direct'|'mixed'|'no-ui') or ''."""
    text = str(value or "").strip().strip("`").strip().casefold()
    if not text:
        return ""
    if text in UI_MODE_SET:
        return text
    return UI_MODE_ALIASES.get(text, "")


def normalize_platform(value: str) -> str:
    """Return the canonical platform name, or an empty string when unknown."""
    text = str(value or "").strip().strip("`").strip().casefold()
    if not text:
        return ""
    if text in PLATFORMS:
        return text
    return PLATFORM_ALIASES.get(text, "")


def parse_platform_list(value: str) -> tuple[list[str], list[str]]:
    """Split a free-form platform list into (canonical, unknown) tokens."""
    known: list[str] = []
    unknown: list[str] = []
    for token in PLATFORM_SPLIT_RE.split(str(value or "")):
        token = token.strip()
        if not token or token.upper().startswith("N/A"):
            continue
        name = normalize_platform(token)
        if name:
            if name not in known:
                known.append(name)
        elif token not in unknown:
            unknown.append(token)
    return known, unknown

MODULE_LIST_FIELDS = ("frontend_paths", "backend_paths", "shared_paths", "capabilities")
SLICE_FIELD_ALIASES = {
    "primary capability": "primary",
    "owner module": "owner_module",
    "related modules": "related_modules",
    "slice type/coverage": "shape",
    "slice type": "shape",
    "slice shape": "shape",
    "code packages": "packages",
    "owned paths": "owned",
    "integration paths": "integration",
    "module card": "module_card",
    "frozen approvals": "frozen",
    "out of context": "out_of_context",
}


def _resolve(root: Path | None) -> Path:
    return Path(root) if root is not None else _default_root()


def _posix(relpath: str) -> str:
    relpath = relpath.replace("\\", "/")
    return relpath[2:] if relpath.startswith("./") else relpath


def strategy(root: Path | None = None) -> str:
    """Return the project's module strategy; ``none`` only when no layout exists."""
    layout = load_code_layout(root)
    if layout is None:
        return "none"
    value = layout.get("strategy")
    path = _resolve(root) / "docs/architecture/code-layout.json"
    if not isinstance(value, str) or value.strip() not in STRATEGIES:
        raise RuntimeError(
            f"invalid strategy {value!r} in {path}; "
            "expected one of none, footprint, module-packages"
        )
    return value.strip()


def load_code_layout(root: Path | None = None) -> dict | None:
    """Load docs/architecture/code-layout.json; None when the file is absent."""
    path = _resolve(root) / "docs/architecture/code-layout.json"
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"invalid code-layout.json at {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise RuntimeError(f"invalid code-layout.json at {path}: top level must be an object")
    return data


def _load_registry(
    root: Path | None, relpath: str, list_fields: tuple[str, ...]
) -> list[dict]:
    """Load a semicolon-separated CSV registry, splitting ``list_fields``."""
    path = _resolve(root) / relpath
    if not path.is_file():
        return []
    try:
        with path.open(newline="", encoding="utf-8-sig") as handle:
            rows = []
            for raw in csv.DictReader(handle):
                row = {
                    (key or "").strip(): (value or "").strip()
                    for key, value in raw.items()
                }
                for field in list_fields:
                    row[field] = _split_list(row.get(field, ""))
                rows.append(row)
            return rows
    except OSError as exc:
        raise RuntimeError(f"cannot read {path.name} at {path}: {exc}") from exc


def load_capabilities(root: Path | None = None) -> list[dict]:
    """Load the capability registry; ``code_packages``/``related_modules`` are lists."""
    return _load_registry(
        root,
        "docs/product/capabilities.csv",
        ("code_packages", "related_modules"),
    )


def load_modules(root: Path | None = None) -> list[dict]:
    """Load the module registry; path and capability columns are split into lists."""
    return _load_registry(root, "docs/product/modules.csv", MODULE_LIST_FIELDS)


def _row_change_id(row: dict) -> str:
    for key, value in row.items():
        normalized = " ".join(key.strip().casefold().split())
        if normalized in CHANGE_ID_KEYS:
            return value.strip()
    return ""


def _is_separator(cells: list[str]) -> bool:
    return bool(cells) and all(re.fullmatch(r":?-{3,}:?", cell) for cell in cells)


def _table_after(lines: list[str], heading_index: int) -> list[dict]:
    index = heading_index + 1
    while index < len(lines):
        stripped = lines[index].strip()
        if stripped.startswith("|"):
            break
        if stripped.startswith("## "):
            return []
        index += 1
    table_lines = []
    while index < len(lines) and lines[index].strip().startswith("|"):
        table_lines.append(lines[index].strip())
        index += 1
    if not table_lines:
        return []
    rows = [[cell.strip() for cell in line.strip("|").split("|")] for line in table_lines]
    if len(rows) < 2:
        return []
    header = rows[0]
    data = [row for row in rows[1:] if not _is_separator(row)]
    return [
        {header[i]: (row[i] if i < len(row) else "") for i in range(len(header))}
        for row in data
        if row
    ]


def parse_roadmap(root: Path | None = None) -> dict:
    """Parse the main roadmap table and the amendment table."""
    result = {"rows": [], "amendments": []}
    path = _resolve(root) / "docs/product/proposal-roadmap.md"
    if not path.is_file():
        return result
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise RuntimeError(f"cannot read proposal-roadmap.md at {path}: {exc}") from exc
    for index, line in enumerate(lines):
        heading = line.strip().casefold()
        if heading in MAIN_ROADMAP_HEADINGS and not result["rows"]:
            result["rows"] = _table_after(lines, index)
        elif heading in AMENDMENT_ROADMAP_HEADINGS and not result["amendments"]:
            result["amendments"] = _table_after(lines, index)
    return result


def find_change(roadmap: dict, change_id: str) -> dict | None:
    """Return the main or amendment row for ``change_id``."""
    for section in ("rows", "amendments"):
        for row in roadmap.get(section, []):
            if _row_change_id(row) == change_id:
                return row
    return None


def registered_change(roadmap: dict, change_id: str) -> bool:
    """True when the Change appears in the main roadmap or an approved amendment row."""
    return find_change(roadmap, change_id) is not None


def capability_rows(registry: list[dict], slug: str) -> list[dict]:
    """Return capability registry rows whose ``capability_slug`` equals ``slug``."""
    return [
        row for row in registry if (row.get("capability_slug") or "").strip() == slug
    ]


def module_rows(registry: list[dict], slug: str) -> list[dict]:
    """Return module registry rows whose ``module_slug`` equals ``slug``."""
    return [
        row for row in registry if (row.get("module_slug") or "").strip() == slug
    ]


def _path_list(value) -> list[str]:
    values = value if isinstance(value, list) else _split_list(value or "")
    return [
        item.strip()
        for item in values
        if item.strip() and item.strip().upper() != "N/A"
    ]


def module_paths(registry: list[dict], slugs: list[str]) -> list[str]:
    """Return frontend/backend module paths for ``slugs``, deduplicated in input order."""
    paths = []
    seen = set()
    for slug in slugs:
        for row in module_rows(registry, slug):
            for field in ("frontend_paths", "backend_paths"):
                for path in _path_list(row.get(field)):
                    if path not in seen:
                        seen.add(path)
                        paths.append(path)
    return paths


# Transitional alias kept for callers that still import the old name.
package_paths = module_paths


def _glob_to_regex(pattern: str) -> str:
    pattern = pattern.replace("\\", "/")
    parts = []
    index = 0
    while index < len(pattern):
        char = pattern[index]
        if char == "*":
            if index + 1 < len(pattern) and pattern[index + 1] == "*":
                index += 2
                if index < len(pattern) and pattern[index] == "/":
                    parts.append("(?:[^/]+/)*")
                    index += 1
                else:
                    parts.append(".*")
            else:
                parts.append("[^/]*")
                index += 1
        elif char == "?":
            parts.append("[^/]")
            index += 1
        else:
            parts.append(re.escape(char))
            index += 1
    return "".join(parts)


def path_matches(relpath: str, pattern: str) -> bool:
    """Match a repository-relative path: ``*`` stays in one segment, ``**`` crosses."""
    return re.fullmatch(_glob_to_regex(pattern), _posix(relpath)) is not None


def excluded(relpath: str, change_id: str) -> bool:
    """True for Change design/evidence, workflow state and generated baseline files."""
    relpath = _posix(relpath)
    if relpath in EXCLUDED_EXACT:
        return True
    return any(
        path_matches(relpath, pattern.format(change_id=change_id))
        for pattern in EXCLUDED_PATTERNS
    )


SUBREPO_SKIP_DIRS = {
    ".git", "node_modules", "dist", "build", "target", ".venv", "venv",
    "__pycache__", "workflow", "openspec", "_trash", ".superpowers",
}


def _extract_candidate_paths(obj, out: list[str]) -> None:
    if isinstance(obj, str):
        val = _posix(obj).strip().strip("/")
        if val and not val.startswith("/") and ".." not in val.split("/"):
            out.append(val)
    elif isinstance(obj, list):
        for item in obj:
            _extract_candidate_paths(item, out)
    elif isinstance(obj, dict):
        for key in ("path", "root", "dir", "repo", "roots", "repos", "subrepos", "extensions"):
            if key in obj:
                _extract_candidate_paths(obj[key], out)
        # Handle dicts mapping role/name -> path string (e.g. code-layout.json roots)
        for val in obj.values():
            if isinstance(val, str):
                _extract_candidate_paths(val, out)


def _walk_for_subrepos(base: Path, start: Path, found: set[str], max_depth: int = 3) -> None:
    base_res = base.resolve()
    try:
        start_res = start.resolve()
        start_res.relative_to(base_res)
    except (OSError, ValueError):
        return
    if not start_res.is_dir():
        return
    # Walk UP from start to base (exclusive) in case start is inside a nested git repo
    cur = start_res
    while cur != base_res:
        if (cur / ".git").exists():
            found.add(cur.relative_to(base_res).as_posix())
            return
        cur = cur.parent
    # Walk DOWN up to max_depth looking for nested .git directories/files
    def _descend(dir_path: Path, depth: int) -> None:
        if depth > max_depth:
            return
        try:
            entries = sorted(dir_path.iterdir())
        except OSError:
            return
        for entry in entries:
            if not entry.is_dir() or entry.is_symlink():
                continue
            if entry.name in SUBREPO_SKIP_DIRS:
                continue
            if (entry / ".git").exists():
                try:
                    found.add(entry.resolve().relative_to(base_res).as_posix())
                except ValueError:
                    pass
                continue
            _descend(entry, depth + 1)

    _descend(start_res, 1)


def discover_subrepos(root: Path | None = None) -> list[str]:
    """Discover nested Git repositories from code-layout.json and project-extensions.json."""
    base = _resolve(root)
    candidates: list[str] = []
    try:
        layout = load_code_layout(base)
    except RuntimeError:
        layout = None
    if isinstance(layout, dict):
        for key in ("roots", "subrepos"):
            if key in layout:
                _extract_candidate_paths(layout[key], candidates)
    for ext_rel in ("project-extensions.json", "docs/architecture/project-extensions.json"):
        ext_path = base / ext_rel
        if ext_path.is_file():
            try:
                ext_data = json.loads(ext_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                ext_data = None
            if ext_data is not None:
                _extract_candidate_paths(ext_data, candidates)

    found: set[str] = set()
    for rel in candidates:
        # Strip trailing glob markers like /** if present
        clean = rel[:-3].rstrip("/") if rel.endswith("/**") else rel
        if not clean or "*" in clean or "?" in clean:
            continue
        _walk_for_subrepos(base, base / clean, found)
    return sorted(found)


def _git_ls_files(repo_dir: Path) -> list[str]:
    try:
        proc = subprocess.run(
            ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
            cwd=str(repo_dir),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except OSError as exc:
        raise RuntimeError(f"git ls-files failed in {repo_dir}: {exc}") from exc
    if proc.returncode != 0:
        detail = proc.stderr.strip() or proc.stdout.strip() or "unknown git error"
        raise RuntimeError(f"git ls-files failed in {repo_dir}: {detail}")
    return [entry for entry in proc.stdout.split("\0") if entry]


def enumerate_files(root: Path | None = None, change_id: str = "") -> dict[str, str]:
    """Hash tracked and untracked files via git (root + nested subrepos), applying ``excluded``."""
    base = _resolve(root)
    files: dict[str, str] = {}

    def _collect(repo_dir: Path, prefix: str = "") -> None:
        for entry in _git_ls_files(repo_dir):
            relpath = _posix(f"{prefix}/{entry}" if prefix else entry)
            if excluded(relpath, change_id):
                continue
            path = base / relpath
            if not path.is_file():
                continue
            try:
                files[relpath] = hashlib.sha256(path.read_bytes()).hexdigest()
            except OSError as exc:
                raise RuntimeError(f"cannot read {path}: {exc}") from exc

    _collect(base)
    for subrepo in discover_subrepos(base):
        _collect(base / subrepo, prefix=subrepo)
    return {relpath: files[relpath] for relpath in sorted(files)}


def fingerprint(files: dict[str, str]) -> str:
    """SHA-256 of the canonical (sorted, compact) JSON form of the file map."""
    canonical = json.dumps(files, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


SNAPSHOT_WALK_SKIP_DIRS = {
    ".git", "node_modules", "__pycache__", ".venv", "venv",
    "dist", "build", "target", "workflow", "_trash", ".superpowers",
}


def _normalize_changed_path(raw: str) -> str:
    """Normalize a workspace-relative path to POSIX without stripping leading dotfiles."""
    val = str(raw).replace("\\", "/").strip()
    while val.startswith("./"):
        val = val[2:]
    return val.lstrip("/")


def _extract_path_entries(items) -> list[str]:
    paths: list[str] = []
    if not isinstance(items, list):
        return paths
    for item in items:
        if isinstance(item, str):
            norm = _normalize_changed_path(item)
            if norm:
                paths.append(norm)
        elif isinstance(item, dict) and isinstance(item.get("path"), str):
            norm = _normalize_changed_path(item["path"])
            if norm:
                paths.append(norm)
    return paths


def _scan_workspace_hashes(base: Path, change_id: str) -> dict[str, str]:
    """Return {posix_relpath: sha256} for workspace files, using git when available."""
    if (base / ".git").exists():
        try:
            return enumerate_files(base, change_id)
        except RuntimeError:
            pass

    files: dict[str, str] = {}

    def _walk(dir_path: Path) -> None:
        try:
            entries = sorted(dir_path.iterdir())
        except OSError:
            return
        for entry in entries:
            if entry.is_symlink():
                continue
            if entry.is_dir():
                if entry.name in SNAPSHOT_WALK_SKIP_DIRS:
                    continue
                _walk(entry)
                continue
            if not entry.is_file():
                continue
            rel = _normalize_changed_path(entry.relative_to(base).as_posix())
            if not rel or excluded(rel, change_id):
                continue
            try:
                files[rel] = hashlib.sha256(entry.read_bytes()).hexdigest()
            except OSError:
                continue

    _walk(base)
    return files


def collect_changed_files(root: Path, change_id: str) -> list[str]:
    """Return deduplicated sorted POSIX-relative paths changed for ``change_id``.

    Priority:
      1. ``openspec/changes/<change_id>/design/evidence/implementation-diff.json``
      2. Diff workspace against ``implementation-base.json``
      3. Fallback to ``git diff`` + ``git diff --cached`` + ``git ls-files --others``
    """
    base = _resolve(root)
    evidence_dir = base / "openspec" / "changes" / change_id / "design" / "evidence"

    # Priority 1: implementation-diff.json
    diff_path = evidence_dir / "implementation-diff.json"
    if diff_path.is_file():
        try:
            diff_data = json.loads(diff_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            diff_data = None
        if isinstance(diff_data, dict):
            diff_keys = ("changed_paths", "files", "added", "modified", "deleted")
            if any(key in diff_data for key in diff_keys):
                collected: set[str] = set()
                for key in diff_keys:
                    collected.update(_extract_path_entries(diff_data.get(key)))
                return sorted(collected)

    # Priority 2: diff against implementation-base.json
    base_path = evidence_dir / "implementation-base.json"
    if base_path.is_file():
        try:
            base_data = json.loads(base_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            base_data = None
        if isinstance(base_data, dict) and isinstance(base_data.get("files"), dict):
            norm_base = {
                _normalize_changed_path(k): str(v)
                for k, v in base_data["files"].items()
                if isinstance(k, str) and _normalize_changed_path(k)
            }
            current_files = _scan_workspace_hashes(base, change_id)
            changed: set[str] = set()
            for rel, digest in current_files.items():
                if norm_base.get(rel) != digest:
                    changed.add(rel)
            for rel in norm_base:
                if rel not in current_files and not excluded(rel, change_id):
                    changed.add(rel)
            return sorted(changed)

    # Priority 3: fallback to git diff / cached / untracked (root + nested subrepos)
    found: set[str] = set()
    repos = [(base, "")] + [(base / sub, sub) for sub in discover_subrepos(base)]
    for repo_dir, prefix in repos:
        for cmd in (
            ["git", "-c", "core.quotepath=false", "diff", "--name-only"],
            ["git", "-c", "core.quotepath=false", "diff", "--cached", "--name-only"],
            ["git", "-c", "core.quotepath=false", "ls-files", "--others", "--exclude-standard"],
        ):
            try:
                proc = subprocess.run(
                    cmd,
                    cwd=str(repo_dir),
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    check=False,
                )
            except OSError:
                continue
            if proc.returncode == 0:
                for line in proc.stdout.splitlines():
                    rel = _normalize_changed_path(line)
                    if not rel:
                        continue
                    full = _normalize_changed_path(f"{prefix}/{rel}" if prefix else rel)
                    if full and not excluded(full, change_id):
                        found.add(full)
    return sorted(found)


def _path_under_root(relpath: str, target_root: str) -> bool:
    norm_root = _normalize_changed_path(target_root).strip("/")
    if norm_root in ("", "."):
        return True
    norm_path = _normalize_changed_path(relpath)
    return norm_path == norm_root or norm_path.startswith(norm_root + "/")


def slice_paths(root: Path, change_id: str) -> list[str]:
    """Return the Change's declared Owned paths and Integration paths (POSIX)."""
    design_path = _resolve(root) / "openspec" / "changes" / change_id / "design.md"
    if not design_path.is_file():
        return []
    try:
        parsed = parse_slice(design_path.read_text(encoding="utf-8"))
    except OSError:
        return []
    raw: list[str] = list(parsed.get("owned") or [])
    for entry in parsed.get("integration") or []:
        if isinstance(entry, dict):
            path = str(entry.get("path") or "")
            if path:
                raw.append(path)
    paths: list[str] = []
    for item in raw:
        norm = _normalize_changed_path(str(item).strip().strip("`")).strip("/")
        if norm and norm not in paths:
            paths.append(norm)
    return paths


def _slice_path_touches_stack(slice_path: str, stack_root: str) -> bool:
    """True when a slice path/pattern refers to files inside or covering ``stack_root``."""
    pattern = _normalize_changed_path(slice_path).strip("`").strip("/")
    root = _normalize_changed_path(stack_root).strip("/")
    if not pattern:
        return False
    if not root or root == ".":
        return True
    if _path_under_root(pattern, root) or _path_under_root(root, pattern):
        return True
    if re.search(r"[*?\[]", pattern):
        prefix = re.split(r"[*?\[]", pattern, 1)[0].rstrip("/")
        if prefix and _path_under_root(prefix, root):
            return True
        if path_matches(root + "/", pattern) or path_matches(root, pattern):
            return True
    return False


def resolve_slice_affected_stacks(
    root: Path, change_id: str, gates_doc: dict
) -> list[dict]:
    """Resolve stacks covered by the Change Implementation Slice paths.

    Fallback for reopened Changes whose changed-file diff is empty (for example
    when ``implementation-base.json`` was refreshed), so the slice's Owned and
    Integration paths still identify the stacks that must be tested/smoked.
    """
    paths = slice_paths(root, change_id)
    if not paths:
        return []
    stacks = gates_doc.get("stacks", []) if isinstance(gates_doc, dict) else []
    if not isinstance(stacks, list):
        return []
    affected: list[dict] = []
    for stack in stacks:
        if not isinstance(stack, dict):
            continue
        stack_root = str(stack.get("root", ""))
        if any(_slice_path_touches_stack(path, stack_root) for path in paths):
            affected.append(stack)
    return affected


def resolve_affected_stacks(
    root: Path, change_id: str, gates_doc: dict
) -> tuple[list[dict], list[str], list[str]]:
    """Determine which stacks in ``gates_doc`` are affected by ``change_id``.

    Returns ``(affected_stacks, uncovered_layout_roots, changed_files)``.
    """
    base = _resolve(root)
    changed_files = collect_changed_files(base, change_id)
    stacks = gates_doc.get("stacks", []) if isinstance(gates_doc, dict) else []
    if not isinstance(stacks, list):
        stacks = []

    affected_stacks: list[dict] = []
    stack_roots: list[str] = []
    for stack in stacks:
        if not isinstance(stack, dict):
            continue
        stack_root = _normalize_changed_path(str(stack.get("root", ""))).strip("/")
        stack_roots.append(stack_root)
        if any(_path_under_root(path, stack_root) for path in changed_files):
            affected_stacks.append(stack)

    uncovered_layout_roots: set[str] = set()
    try:
        layout = load_code_layout(base)
    except RuntimeError:
        layout = None
    if isinstance(layout, dict) and isinstance(layout.get("roots"), dict):
        for raw_root in layout["roots"].values():
            if not isinstance(raw_root, str):
                continue
            norm_layout_root = _normalize_changed_path(raw_root).strip("/")
            if not norm_layout_root:
                continue
            for path in changed_files:
                if _path_under_root(path, norm_layout_root) and not any(
                    _path_under_root(path, sr) for sr in stack_roots
                ):
                    uncovered_layout_roots.add(norm_layout_root)
                    break

    return affected_stacks, sorted(uncovered_layout_roots), changed_files


def _split_list(value: str) -> list[str]:
    return [item.strip() for item in value.split(";") if item.strip()]


def _split_related(value: str) -> list[str]:
    if value.strip().upper().startswith("N/A"):
        return []
    return _split_list(value)


def _slice_entry(text: str) -> dict:
    match = re.match(r"(.+?)\s+[—–-]\s+(.*)$", text)
    if not match:
        return {"path": text.strip(), "reason": "", "task": ""}
    path = match.group(1).strip()
    rest = match.group(2).strip()
    task_match = re.search(r"[;；]\s*task\s+([A-Za-z0-9_.:-]+)\s*$", rest, re.I)
    if task_match:
        return {
            "path": path,
            "reason": rest[: task_match.start()].strip(),
            "task": task_match.group(1).strip(),
        }
    return {"path": path, "reason": rest, "task": ""}


def _frozen_entry(text: str) -> dict:
    match = re.match(r"(.+?)\s+[—–-]\s+(.*)$", text)
    if not match:
        return {"id": text.strip(), "path": ""}
    return {"id": match.group(1).strip(), "path": match.group(2).strip()}


def _field_name(label: str) -> str:
    label = re.sub(r"\s*\(.*\)\s*$", "", label.strip().lower())
    label = " ".join(label.split())
    label = re.sub(r"\s*/\s*", "/", label)
    return SLICE_FIELD_ALIASES.get(label, "")


def parse_slice(design_text: str) -> dict:
    """Parse the ``### Implementation Slice`` / ``### 实现切片`` block of design.md."""
    result = {
        "primary": "",
        "owner_module": "",
        "related_modules": [],
        "shape": "",
        "packages": [],
        "owned": [],
        "integration": [],
        "module_card": "",
        "frozen": [],
        "out_of_context": "",
        "present": [],
    }
    lines = design_text.splitlines()
    start = None
    for index, line in enumerate(lines):
        if SLICE_HEADING_RE.match(line):
            start = index
            break
    if start is None:
        return result
    body = []
    for line in lines[start + 1:]:
        if NEXT_HEADING_RE.match(line):
            break
        body.append(line)

    current = ""
    for line in body:
        nested = NESTED_BULLET_RE.match(line)
        if nested:
            text = nested.group(1).strip()
            if current == "integration":
                result["integration"].append(_slice_entry(text))
            elif current == "frozen":
                result["frozen"].append(_frozen_entry(text))
            continue
        top = TOP_BULLET_RE.match(line)
        if not top:
            continue
        content = top.group(1)
        # A full-width colon is as acceptable as an ASCII one; split only on the
        # first separator so reason text keeps its own punctuation.
        separator = re.search(r"[:：]", content)
        if separator is None:
            current = ""
            continue
        label = content[: separator.start()]
        value = content[separator.end():]
        field = _field_name(label)
        current = field
        value = value.strip()
        if not field:
            continue
        if field not in result["present"]:
            result["present"].append(field)
        if field in ("integration", "frozen"):
            if value and not value.upper().startswith("N/A"):
                parser = _slice_entry if field == "integration" else _frozen_entry
                result[field].append(parser(value))
        elif field == "related_modules":
            result["related_modules"] = _split_related(value)
        elif field in ("packages", "owned"):
            result[field] = _split_list(value)
        else:
            result[field] = value
    return result


WARN_LINE_RE = re.compile(r"^\s*WARN(?:\s*\([^)]*\))?:\s*(.+)$")


def warn(message: str, *, advisory: bool = False) -> None:
    """Print a standardized non-blocking warning line."""
    prefix = "WARN (advisory):" if advisory else "WARN:"
    print(f"{prefix} {message}")


def extract_warnings(text: str) -> list[str]:
    """Extract standardized WARN: / WARN (advisory): messages from command output."""
    found: list[str] = []
    for line in text.splitlines():
        match = WARN_LINE_RE.match(line)
        if match:
            item = match.group(1).strip()
            if item:
                found.append(item)
    return found


# Unified governance model: lite and standard have been merged into a single
# behavioral-first, low-ceremony governance standard. Extra audit/ceremony
# artifacts are opt-in (validated whenever present, skipped cleanly when absent).
OPTIONAL_ARTIFACTS = (
    "rd-matrix.csv",
    "reference-research.md",
    "BASELINE-INDEX.md",
    "id-conventions.md",
    "change-sizing.md",
    "acceptance-policy.md",
    "glossary.md",
    "decisions.md",
    "assumptions.md",
    "lessons.md",
    "role-permission-matrix.csv",
    "baseline-status.md",
    "baseline-audit-report.md",
    "adr/README.md",
    "constraint-registry.json",
    "06-figma-ui-review.md",
    "api-io-mapping.csv",
    "io-catalog.csv",
    "interface-catalog.csv",
    "traceability.csv",
    "figma-code/",
    "ui-html/",
    "figma-layout.csv",
    "figma-layout-check.json",
    "independent-figma-layout-check.json",
    "design-tokens-check.json",
)
# Backward-compatible alias
LITE_OPTIONAL_ARTIFACTS = OPTIONAL_ARTIFACTS

# Consolidated baseline files may replace legacy split files (both layouts supported).
CONSOLIDATED_MAP: dict[str, str] = {
    "docs/product/requirements-analysis.md": "docs/product/requirements.md",
    "docs/product/workflows.md": "docs/product/requirements.md",
    "docs/product/business-rules.md": "docs/product/requirements.md",
    "docs/product/data-objects.csv": "docs/product/domain-model.csv",
    "docs/architecture/system-context.md": "docs/architecture/architecture.md",
    "docs/architecture/domain-boundaries.md": "docs/architecture/architecture.md",
    "docs/architecture/containers-and-deployment.md": "docs/architecture/architecture.md",
    "docs/architecture/data-flows.md": "docs/architecture/architecture.md",
    "docs/architecture/logical-erd.md": "docs/architecture/architecture.md",
    "docs/architecture/api-conventions.md": "docs/architecture/conventions.md",
    "docs/architecture/frontend-conventions.md": "docs/architecture/conventions.md",
    "docs/architecture/test-strategy.md": "docs/architecture/conventions.md",
}
LITE_CONSOLIDATED_MAP = CONSOLIDATED_MAP


def consolidated_replacement(path: str, root: Path | None = None) -> str | None:
    """Return the existing consolidated baseline file path that supersedes ``path``, if any."""
    norm = str(path or "").replace("\\", "/").strip().lstrip("./")
    replacement = CONSOLIDATED_MAP.get(norm)
    if not replacement:
        return None
    base = Path(root).resolve() if root is not None else _default_root()
    return replacement if (base / replacement).is_file() else None


def split_equivalents_for(path: str) -> list[str]:
    """Return legacy split file paths that correspond to a consolidated baseline path."""
    norm = str(path or "").replace("\\", "/").strip().lstrip("./")
    return [split for split, cons in CONSOLIDATED_MAP.items() if cons == norm]


def split_replacement_satisfied(path: str, root: Path | None = None) -> list[str]:
    """Return existing legacy split files that satisfy consolidated ``path`` on disk."""
    base = Path(root).resolve() if root is not None else _default_root()
    return [rel for rel in split_equivalents_for(path) if (base / rel).is_file()]


# Backward-compatible alias
lite_consolidated_replacement = consolidated_replacement


def optional_artifact_matches(text: str) -> list[str]:
    """Return OPTIONAL_ARTIFACTS entries matched on path/word boundaries.

    Avoids substring false positives such as matching ``decisions.md`` inside
    ``docs/architecture/technology-decisions.md``.
    """
    norm = str(text or "").replace("\\", "/").strip()
    hits: list[str] = []
    for opt in OPTIONAL_ARTIFACTS:
        if re.search(r"(?<![A-Za-z0-9_-])" + re.escape(opt) + r"(?![A-Za-z0-9_.-])", norm):
            hits.append(opt)
    return hits


def is_optional_artifact_path(path: str) -> bool:
    """Return True when ``path`` matches an opt-in audit/ceremony artifact."""
    return bool(optional_artifact_matches(path))


# Backward-compatible alias
is_lite_optional_path = is_optional_artifact_path


def detect_stack_references(root: Path | None = None) -> list[str]:
    """Return Stage 08 stack-specific reference paths matching quality-gates.json stacks."""
    base = Path(root).resolve() if root is not None else _default_root()
    gates_path = base / "docs" / "architecture" / "quality-gates.json"
    if not gates_path.is_file():
        return []
    try:
        doc = json.loads(gates_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    stacks = doc.get("stacks") if isinstance(doc, dict) else None
    if not isinstance(stacks, list):
        return []
    refs: list[str] = []
    prefix = ".claude/skills/implementation-orchestrator/references/"

    def add(name: str) -> None:
        full = prefix + name
        if full not in refs:
            refs.append(full)

    for stack in stacks:
        if not isinstance(stack, dict):
            continue
        lang = str(stack.get("language") or "").strip().lower()
        platform = str(stack.get("platform") or "").strip().lower()
        stack_root = _norm_path(str(stack.get("root") or "")) if "_norm_path" in globals() else str(stack.get("root") or "").replace("\\", "/").strip("/")
        tools_blob = " ".join(
            str(t.get("command") or "") + " " + str(t.get("id") or "")
            for t in (stack.get("tools") or [])
            if isinstance(t, dict)
        ).lower()
        has_uni_manifest = bool(stack_root) and (base / stack_root / "src" / "manifest.json").is_file()
        if lang == "java":
            add("stack-java.md")
        if has_uni_manifest or "uni build" in tools_blob or "uni-app" in tools_blob:
            add("stack-uniapp.md")
        if platform in ("web", "h5", "desktop") or (lang in ("typescript", "javascript") and not has_uni_manifest):
            add("stack-vue.md")
    return refs

OPTIONAL_GATES = (
    "check-reference-research.py",
    "check-api-io-mapping.py",
    "check-interface-catalog.py",
    "check-method-evidence.py",
    "check-figma-layout.py",
    "check-design-tokens.py",
)
LITE_OPTIONAL_GATES = OPTIONAL_GATES


def get_governance_profile(root: Path | None = None) -> str:
    """Return ``'unified'`` (lite and standard are merged into one unified governance model).

    Kept as a backward-compatible helper; legacy manifests declaring ``'lite'``
    or ``'standard'`` are accepted and governed under the unified model.
    """
    return "unified"


def get_project_ui_mode(root: Path | None = None) -> tuple[str, dict[str, str]]:
    """Return ``(ui_mode, ui_platform_modes)`` from baseline-manifest.json or workflow-state.json.

    Resolution order:
      1. ``docs/architecture/baseline-manifest.json`` (authoritative once Stage 03 defines it)
      2. ``workflow-state.json`` (optional override via ``workflow.py set-ui-mode``)
      3. ``'design-first'`` fallback when omitted so legacy projects/fixtures stay compatible.
    """
    base = Path(root).resolve() if root is not None else _default_root()
    for rel in (
        "docs/architecture/baseline-manifest.json",
        "workflow/state/project.json",
        "workflow-state.json",
    ):
        candidate = base / rel
        if not candidate.is_file():
            continue
        try:
            data = json.loads(candidate.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(data, dict):
            continue
        raw_mode = data.get("ui_mode")
        if raw_mode is not None:
            mode = normalize_ui_mode(str(raw_mode))
            if mode:
                raw_pm = data.get("ui_platform_modes")
                pm: dict[str, str] = {}
                if isinstance(raw_pm, dict):
                    for k, v in raw_pm.items():
                        pk = normalize_platform(str(k))
                        pv = normalize_ui_mode(str(v))
                        if pk in UI_PLATFORMS and pv in ("design-first", "requirements-direct"):
                            pm[pk] = pv
                return mode, pm
    return "design-first", {}


def parse_audit_ui_status(audit_path: Path) -> str:
    """Inspect figma-audit.md and return '' | 'pending' | 'no-ui' | 'requirements-direct' | 'design-first'."""
    if not audit_path.is_file() or audit_path.stat().st_size == 0:
        return ""
    try:
        text = audit_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    if _AUDIT_NA_RE.search(text):
        return "no-ui"
    if _AUDIT_DIRECT_RE.search(text):
        return "requirements-direct"
    if _AUDIT_PENDING_RE.search(text):
        return "pending"
    return "design-first"


def _extract_audit_direct_platforms(audit_path: Path) -> list[str]:
    if not audit_path.is_file():
        return []
    try:
        text = audit_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    m = _DIRECT_PLATFORMS_LINE_RE.search(text)
    if not m:
        return []
    known, _ = parse_platform_list(m.group(1))
    return [p for p in known if p in UI_PLATFORMS]


def extract_audit_pages(audit_path: Path) -> list[str]:
    """Extract sorted unique PAGE-### IDs from figma-audit.md PAGE table."""
    if not audit_path.is_file():
        return []
    try:
        text = audit_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    start = -1
    for heading in ("## PAGE 与节点", "## PAGEs and Nodes", "## 页面覆盖"):
        pos = text.find(heading)
        if pos >= 0:
            start = pos
            break
    if start < 0:
        if parse_audit_ui_status(audit_path) == "design-first":
            return sorted(set(_PAGE_ID_RE.findall(text)))
        return []
    end = text.find("\n## ", start + 1)
    scope = text[start:end if end >= 0 else len(text)]
    return sorted(set(_PAGE_ID_RE.findall(scope)))


def extract_design_pages(design_md_path: Path) -> list[str]:
    """Extract sorted unique PAGE-### IDs from design.md ## Frontend Detailed Design."""
    if not design_md_path.is_file():
        return []
    try:
        text = design_md_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    start = -1
    for heading in ("## 前端详细设计", "## Frontend Detailed Design"):
        pos = text.find(heading)
        if pos >= 0:
            start = pos
            break
    if start < 0:
        return []
    end = text.find("\n## ", start + 1)
    scope = text[start:end if end >= 0 else len(text)]
    body_lines = [ln.strip() for ln in scope.splitlines()[1:] if ln.strip() and not ln.lstrip().startswith(">")]
    if body_lines and body_lines[0].upper().startswith("N/A"):
        return []
    return sorted(set(_PAGE_ID_RE.findall(scope)))


def extract_action_pages(actions_csv_path: Path) -> list[str]:
    """Extract sorted unique PAGE-### IDs from design/ui-actions.csv."""
    if not actions_csv_path.is_file():
        return []
    pages: set[str] = set()
    try:
        with actions_csv_path.open(newline="", encoding="utf-8-sig") as handle:
            for row in csv.DictReader(handle):
                pid = (row.get("page_id") or "").strip()
                if re.fullmatch(r"PAGE-\d{3}", pid):
                    pages.add(pid)
    except OSError:
        return []
    return sorted(pages)


def declared_change_platforms(root: Path | None, change_id: str) -> list[str]:
    """Return canonical platform list declared in user-stories.md (fallback proposal.md)."""
    base = _resolve(root)
    change_dir = base / "openspec" / "changes" / change_id
    us = change_dir / "design" / "user-stories.md"
    if us.is_file():
        try:
            text = us.read_text(encoding="utf-8", errors="replace")
        except OSError:
            text = ""
        m = re.search(r"^-\s*(?:Target platforms|目标平台)[:：]\s*(.+)$", text, re.M | re.I)
        if m:
            known, _ = parse_platform_list(m.group(1))
            if known:
                return known
    prop = change_dir / "proposal.md"
    if prop.is_file():
        try:
            lines = prop.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            lines = []
        in_sec = False
        known: list[str] = []
        for line in lines:
            s = line.strip()
            if re.match(r"^##\s+(?:Target Platforms|目标平台)\s*$", s, re.I):
                in_sec = True
                continue
            if in_sec and s.startswith("## "):
                break
            if not in_sec or not s or s.startswith("<!--"):
                continue
            parts = [c.strip() for c in s.strip("|").split("|")] if s.startswith("|") else [s.lstrip("-0123456789. ").strip()]
            for part in parts:
                cand = re.split(r"[:：]", part, maxsplit=1)[0].strip().strip("`").strip()
                name = normalize_platform(cand)
                if name and name not in known:
                    known.append(name)
        if known:
            return known
    return []


def parse_change_ui_mode_override(root: Path | None, change_id: str) -> str:
    """Read optional per-Change UI mode override from proposal.md, user-stories.md, or proposal-roadmap.md."""
    base = _resolve(root)
    change_dir = base / "openspec" / "changes" / change_id
    for rel in ("proposal.md", "design/user-stories.md"):
        p = change_dir / rel
        if p.is_file():
            try:
                text = p.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            m = _UI_MODE_LINE_RE.search(text)
            if m:
                mode = normalize_ui_mode(m.group(1))
                if mode:
                    return mode
    try:
        roadmap = parse_roadmap(root=base)
    except RuntimeError:
        roadmap = None
    if roadmap:
        row = find_change(roadmap, change_id)
        if isinstance(row, dict):
            for key, val in row.items():
                if " ".join(key.strip().casefold().split()) in {"ui mode", "ui_mode", "ui 策略", "ui策略"}:
                    mode = normalize_ui_mode(str(val or ""))
                    if mode:
                        return mode
    return ""


def _has_legacy_ui_files(design_dir: Path) -> bool:
    if (design_dir / "ui-actions.csv").is_file() or (design_dir / "figma-layout.csv").is_file():
        return True
    code_dir = design_dir / "figma-code"
    if code_dir.is_dir() and any(
        p.is_file() and p.suffix.lower() in {".vue", ".tsx", ".jsx", ".js", ".ts", ".html"}
        for p in code_dir.iterdir()
    ):
        return True
    html_dir = design_dir / "ui-html"
    if html_dir.is_dir() and any(
        p.is_file() and p.name.lower() != "index.html" and p.suffix.lower() == ".html"
        for p in html_dir.rglob("*.html")
    ):
        return True
    return False


def resolve_ui_context(root: Path | None = None, change_id: str | None = None) -> dict:
    """Resolve unified UI capability flags for a project or Change.

    Collapses the 5 user-facing UI strategies (``design-first``,
    ``design-prototype-reuse``, ``requirements-direct``, ``mixed``, ``no-ui``)
    into orthogonal flags consumed by all downstream gate scripts:
      * ``has_frontend_ui``            -> enables behavioral UI gates (ui-actions, ui-wiring)
      * ``has_visual_design``          -> enables Stage 06 on
                                          ``design_first_platforms`` / ``design_first_pages``
      * ``has_visual_fidelity_checks`` -> enables Stage 09 advisory visual checks
                                          (figma-layout, design-tokens); False for
                                          ``design-prototype-reuse`` because frontend
                                          reuses the design prototype code directly.
    """
    base = _resolve(root)
    project_mode, platform_modes = get_project_ui_mode(base)
    if not change_id:
        return {
            "project_ui_mode": project_mode,
            "effective_ui_mode": project_mode,
            "platform_modes": platform_modes,
            "declared_platforms": [],
            "ui_platforms": [],
            "non_ui_platforms": [],
            "design_first_platforms": [],
            "direct_platforms": [],
            "has_frontend_ui": project_mode != "no-ui",
            "has_visual_design": project_mode in ("design-first", "design-prototype-reuse", "mixed"),
            "has_visual_fidelity_checks": project_mode in ("design-first", "mixed"),
            "design_first_pages": [],
            "direct_pages": [],
            "all_pages": [],
            "audit_status": "",
        }

    change_dir = base / "openspec" / "changes" / change_id
    design_dir = change_dir / "design"
    audit_path = design_dir / "figma-audit.md"
    audit_status = parse_audit_ui_status(audit_path)
    override_mode = parse_change_ui_mode_override(base, change_id)
    declared = declared_change_platforms(base, change_id)
    ui_platforms = [p for p in declared if p in UI_PLATFORMS]
    non_ui_platforms = [p for p in declared if p in NON_UI_PLATFORMS]

    if audit_status == "no-ui":
        effective_mode = "no-ui"
    elif audit_status == "requirements-direct":
        effective_mode = "requirements-direct"
    elif override_mode:
        effective_mode = override_mode
    elif declared and not ui_platforms:
        effective_mode = "no-ui"
    else:
        effective_mode = project_mode

    audit_direct_platforms = set(_extract_audit_direct_platforms(audit_path))
    design_first_platforms: list[str] = []
    direct_platforms: list[str] = []
    if effective_mode in ("design-first", "design-prototype-reuse"):
        design_first_platforms = [p for p in ui_platforms if p not in audit_direct_platforms]
        direct_platforms = [p for p in ui_platforms if p in audit_direct_platforms]
    elif effective_mode == "requirements-direct":
        direct_platforms = list(ui_platforms)
    elif effective_mode == "mixed":
        for p in ui_platforms:
            if p in audit_direct_platforms:
                direct_platforms.append(p)
                continue
            pm = platform_modes.get(p, "")
            if not pm:
                pm = "requirements-direct" if p in DEFAULT_MIXED_DIRECT_PLATFORMS else "design-first"
            if pm == "design-first":
                design_first_platforms.append(p)
            else:
                direct_platforms.append(p)

    legacy_ui = _has_legacy_ui_files(design_dir)
    if effective_mode == "no-ui":
        has_frontend_ui = False
        has_visual_design = False
    elif effective_mode == "requirements-direct":
        has_frontend_ui = True
        has_visual_design = False
    elif effective_mode in ("design-first", "design-prototype-reuse"):
        if audit_status == "design-first":
            has_frontend_ui = True
            has_visual_design = True
        elif ui_platforms:
            has_frontend_ui = True
            has_visual_design = bool(design_first_platforms)
        elif legacy_ui:
            has_frontend_ui = True
            has_visual_design = (
                True
                if effective_mode == "design-prototype-reuse"
                else (design_dir / "figma-layout.csv").is_file()
            )
        else:
            has_frontend_ui = False
            has_visual_design = False
    else:  # mixed
        if ui_platforms:
            has_frontend_ui = True
            has_visual_design = bool(design_first_platforms)
        elif audit_status == "design-first":
            has_frontend_ui = True
            has_visual_design = True
        elif legacy_ui:
            has_frontend_ui = True
            has_visual_design = (design_dir / "figma-layout.csv").is_file()
        else:
            has_frontend_ui = False
            has_visual_design = False

    design_first_pages = extract_audit_pages(audit_path) if has_visual_design else []
    design_md_pages = extract_design_pages(change_dir / "design.md") if has_frontend_ui else []
    action_pages = extract_action_pages(design_dir / "ui-actions.csv") if has_frontend_ui else []
    direct_pages = (
        sorted((set(design_md_pages) | set(action_pages)) - set(design_first_pages))
        if has_frontend_ui
        else []
    )
    all_pages = sorted(set(design_first_pages) | set(direct_pages))

    has_visual_fidelity_checks = has_visual_design and effective_mode != "design-prototype-reuse"

    return {
        "project_ui_mode": project_mode,
        "effective_ui_mode": effective_mode,
        "platform_modes": platform_modes,
        "declared_platforms": declared,
        "ui_platforms": ui_platforms,
        "non_ui_platforms": non_ui_platforms,
        "design_first_platforms": design_first_platforms,
        "direct_platforms": direct_platforms,
        "has_frontend_ui": has_frontend_ui,
        "has_visual_design": has_visual_design,
        "has_visual_fidelity_checks": has_visual_fidelity_checks,
        "design_first_pages": design_first_pages,
        "direct_pages": direct_pages,
        "all_pages": all_pages,
        "audit_status": audit_status,
    }
