"""On-demand 7-Agent thin plugin generator and user-scope installer.

No 170 duplicated generated files in Git: plugins are synthesized dynamically from
single-source rules (`{{version}}` injected from VERSION) and 8 focused role skills,
complete with MCP server config (`digoo mcp`) and live hook adapters (`digoo guard`).
"""
from __future__ import annotations

import importlib.resources
import json
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

from digoo import DEFAULT_INSTALL_SOURCE, __version__

PLUGIN_NAME = "digoo-workflow"
MANAGED_FILENAME = ".digoo-managed.json"
TARGETS: tuple[str, ...] = (
    "antigravity",
    "claude-code",
    "cursor",
    "qoder",
    "codex",
    "workbuddy",
    "trae",
)

_FOLDER_TARGETS: dict[str, tuple[str, ...]] = {
    "antigravity": (".gemini", "config", "plugins", PLUGIN_NAME),
    "claude-code": (".claude", "plugins", "local", PLUGIN_NAME),
    "cursor": (".cursor", "plugins", "local", PLUGIN_NAME),
}

_DIR_TARGETS: dict[str, tuple[str, bool]] = {
    "qoder": (".qoder", True),
    "codex": (".codex", False),
    "workbuddy": (".workbuddy", True),
    "trae": (".trae", True),
}


def _assets_root() -> Path:
    ref = importlib.resources.files("digoo.plugins").joinpath("assets")
    return Path(str(ref)).resolve()


def _render_rules(lang: str) -> str:
    if lang not in ("en", "zh"):
        raise ValueError(f"Unsupported lang {lang!r}; expected 'en' or 'zh'.")
    raw = (_assets_root() / f"rules_{lang}.md").read_text(encoding="utf-8")
    return raw.replace("{{version}}", __version__).replace("\r\n", "\n")


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    normalized = text.replace("\r\n", "\n")
    if normalized and not normalized.endswith("\n"):
        normalized += "\n"
    path.write_text(normalized, encoding="utf-8")


def _mcp_config_payload() -> dict[str, Any]:
    return {
        "mcpServers": {
            "digoo": {
                "command": sys.executable,
                "args": ["-m", "digoo", "mcp"],
            }
        }
    }


def build_target(target: str, dest: Path, *, lang: str = "en", include_mcp: bool = True) -> list[str]:
    """Synthesize a thin plugin directory for one target agent on demand."""
    if target not in TARGETS:
        raise ValueError(f"Unknown plugin target {target!r}; expected one of {', '.join(TARGETS)}")
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True, exist_ok=True)

    skills_src = _assets_root() / "skills"
    skill_names: list[str] = []
    for sdir in sorted(skills_src.iterdir(), key=lambda p: p.name):
        if sdir.is_dir() and (sdir / "SKILL.md").is_file():
            skill_names.append(sdir.name)
            shutil.copytree(sdir, dest / "skills" / sdir.name)

    rules = _render_rules(lang)
    guard_mode = (
        "native PreToolUse/beforeWrite hook (`hooks/hooks.json`) + MCP `digoo_write_artifact`"
        if target in ("claude-code", "cursor")
        else "MCP `digoo_write_artifact` (no host-native write hook installed for this target)"
    )
    readme = (
        f"# Digoo v4 Plugin ({target})\n\n"
        f"- Version: `{__version__}`\n"
        f'- Install CLI: `uv tool install "{DEFAULT_INSTALL_SOURCE}@v{__version__}"`\n'
        "- MCP Server: `digoo mcp`\n"
        f"- Stage Guard: `digoo guard --adapter {target if target in ('claude-code', 'cursor', 'antigravity') else 'generic'}`\n"
        f"- Write Protection: {guard_mode}\n"
    )
    _write_text(dest / "README.md", readme)

    if include_mcp:
        _write_json(dest / ".mcp.json", _mcp_config_payload())

    if target == "antigravity":
        _write_json(
            dest / "plugin.json",
            {
                "name": PLUGIN_NAME,
                "displayName": "Digoo Workflow v4",
                "version": __version__,
                "description": "Spec-driven, MCP-native AI R&D workflow governance plugin.",
                "mcpServers": _mcp_config_payload()["mcpServers"] if include_mcp else {},
            },
        )
        _write_text(dest / "rules" / "AGENTS.md", rules)
    elif target == "claude-code":
        _write_json(
            dest / ".claude-plugin" / "plugin.json",
            {"name": PLUGIN_NAME, "version": __version__, "description": "Digoo v4 workflow governance plugin."},
        )
        _write_json(
            dest / "hooks" / "hooks.json",
            {
                "hooks": {
                    "PreToolUse": [
                        {
                            "matcher": "Write|Edit|MultiEdit|NotebookEdit",
                            "hooks": [{"type": "command", "command": "digoo guard --adapter claude-code", "timeout": 10}],
                        }
                    ]
                }
            },
        )
        _write_text(dest / "rules" / "workflow-rules.md", rules)
    elif target == "cursor":
        _write_json(
            dest / ".cursor-plugin" / "plugin.json",
            {"name": PLUGIN_NAME, "version": __version__, "rules": "./rules/", "skills": "./skills/"},
        )
        _write_text(
            dest / "rules" / "digoo-workflow.mdc",
            "---\ndescription: Digoo v4 workflow governance rules\nalwaysApply: true\n---\n\n" + rules,
        )
        _write_json(
            dest / "hooks" / "hooks.json",
            {"beforeWrite": [{"command": "digoo guard --adapter cursor"}]},
        )
    elif target == "qoder":
        _write_json(dest / ".qoder-plugin" / "plugin.json", {"name": PLUGIN_NAME, "version": __version__})
        _write_text(dest / "rules" / "digoo-workflow.md", rules)
    elif target == "codex":
        _write_json(
            dest / "plugin.json",
            {"name": PLUGIN_NAME, "version": __version__, "skills": [f"./skills/{n}" for n in skill_names]},
        )
        _write_text(dest / "rules" / "digoo-workflow.md", rules)
    elif target == "workbuddy":
        _write_json(
            dest / ".codebuddy-plugin" / "plugin.json",
            {"name": PLUGIN_NAME, "version": __version__, "skills": [f"./skills/{n}" for n in skill_names]},
        )
        _write_text(dest / "rules" / "digoo-workflow.md", rules)
    elif target == "trae":
        _write_text(dest / "rules" / "digoo-workflow.md", rules)

    return skill_names


def _safe_clean_managed(base: Path, rels: list[str]) -> None:
    resolved_base = base.resolve()
    for rel in rels:
        cand = (resolved_base / rel).resolve()
        try:
            cand.relative_to(resolved_base)
        except ValueError:
            continue
        if cand == resolved_base or not cand.exists():
            continue
        if cand.is_dir():
            shutil.rmtree(cand)
        else:
            cand.unlink()


def install_plugins(
    targets: list[str],
    *,
    lang: str = "en",
    home_dir: Path | None = None,
    include_mcp: bool = True,
) -> dict[str, str]:
    """Install selected agent plugins into user-scope directories cleanly and non-destructively."""
    home = (home_dir or Path.home()).expanduser().resolve()
    installed: dict[str, str] = {}
    with tempfile.TemporaryDirectory(prefix="digoo-v4-plugin-") as tmp:
        tmp_root = Path(tmp)
        for target in targets:
            built = tmp_root / target
            build_target(target, built, lang=lang, include_mcp=include_mcp)
            if target in _FOLDER_TARGETS:
                dest = home.joinpath(*_FOLDER_TARGETS[target])
                dest.parent.mkdir(parents=True, exist_ok=True)
                if dest.exists():
                    shutil.rmtree(dest)
                shutil.copytree(built, dest)
                installed[target] = str(dest)
            else:
                subdir, has_rule = _DIR_TARGETS[target]
                base = home / subdir
                base.mkdir(parents=True, exist_ok=True)
                managed_file = base / MANAGED_FILENAME
                if managed_file.is_file():
                    try:
                        old = json.loads(managed_file.read_text(encoding="utf-8"))
                        _safe_clean_managed(base, list(old.get("paths") or []))
                    except Exception:
                        pass
                managed_paths: list[str] = []
                for sdir in sorted((built / "skills").iterdir()):
                    dst_s = base / "skills" / sdir.name
                    if dst_s.exists():
                        shutil.rmtree(dst_s)
                    shutil.copytree(sdir, dst_s)
                    managed_paths.append(f"skills/{sdir.name}")
                if has_rule:
                    dst_r = base / "rules" / "digoo-workflow.md"
                    dst_r.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(built / "rules" / "digoo-workflow.md", dst_r)
                    managed_paths.append("rules/digoo-workflow.md")
                _write_json(
                    managed_file,
                    {
                        "plugin": PLUGIN_NAME,
                        "target": target,
                        "version": __version__,
                        "lang": lang,
                        "paths": sorted(managed_paths),
                    },
                )
                installed[target] = str(base)
    return installed


def uninstall_plugins(targets: list[str], *, home_dir: Path | None = None) -> dict[str, str]:
    home = (home_dir or Path.home()).expanduser().resolve()
    result: dict[str, str] = {}
    for target in targets:
        if target in _FOLDER_TARGETS:
            dest = home.joinpath(*_FOLDER_TARGETS[target])
            if dest.exists():
                shutil.rmtree(dest)
                result[target] = "removed"
            else:
                result[target] = "not_installed"
        else:
            subdir, _ = _DIR_TARGETS[target]
            base = home / subdir
            managed = base / MANAGED_FILENAME
            if not managed.is_file():
                result[target] = "not_installed"
                continue
            try:
                old = json.loads(managed.read_text(encoding="utf-8"))
                _safe_clean_managed(base, list(old.get("paths") or []))
            except Exception:
                pass
            managed.unlink(missing_ok=True)
            result[target] = "removed"
    return result


def status_plugins(*, home_dir: Path | None = None) -> dict[str, dict[str, Any]]:
    home = (home_dir or Path.home()).expanduser().resolve()
    out: dict[str, dict[str, Any]] = {}
    for target in TARGETS:
        if target in _FOLDER_TARGETS:
            dest = home.joinpath(*_FOLDER_TARGETS[target])
            manifests = {
                "antigravity": dest / "plugin.json",
                "claude-code": dest / ".claude-plugin" / "plugin.json",
                "cursor": dest / ".cursor-plugin" / "plugin.json",
            }
            mpath = manifests[target]
            if mpath.is_file():
                ver = json.loads(mpath.read_text(encoding="utf-8")).get("version", "unknown")
                out[target] = {"installed": True, "version": ver, "path": str(dest)}
            else:
                out[target] = {"installed": False, "version": None, "path": str(dest)}
        else:
            subdir, _ = _DIR_TARGETS[target]
            base = home / subdir
            managed = base / MANAGED_FILENAME
            if managed.is_file():
                doc = json.loads(managed.read_text(encoding="utf-8"))
                out[target] = {
                    "installed": True,
                    "version": doc.get("version", "unknown"),
                    "lang": doc.get("lang", "en"),
                    "path": str(base),
                }
            else:
                out[target] = {"installed": False, "version": None, "path": str(base)}
    return out
