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
from digoo.spec import load_workflow_spec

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
    "codex": (".codex", True),
    "workbuddy": (".workbuddy", True),
    "trae": (".trae", True),
}

_CLAUDE_SUBAGENTS: dict[str, str] = {
    "digoo-builder.md": """---
name: digoo-builder
description: Focused Digoo v4 Stage 08 builder subagent for vertical journey/operation implementation in a clean context.
tools: Read, Write, Edit, Bash, Glob, Grep
---

You are executing Digoo v4 Stage 08 (`08-implementation`).
1. Run `digoo context --stage 08 --change-id <cid> [--journey-id <JRN-xxx> | --op-id <operationId>]`.
2. Implement API + UI + positive behavioral test (include `TC-xxx` in the test title) strictly within `slice.owned`/`slice.integration`.
3. Never edit `.digoo/state/**`, `.digoo/events/**`, `.digoo/evidence/**`, or frozen HARD constraints in `.digoo/ir/governance.json`.
4. When completing the Change (not a partial slice), run `digoo check stage --step 08-implementation --change-id <cid>`, `digoo workflow prepare-builder-evidence --change-id <cid> --builder <id>`, and `digoo workflow finish-stage --step 08-implementation --change-id <cid> --summary "<summary>" --reviewer-focus "<focus>"`, then stop (never run `approve` or proceed into Stage 09).
5. Return a concise summary of changed files, gate/test results, any requested `exceptions.json` items, and review packet path.
""",
    "digoo-independent-verifier.md": """---
name: digoo-independent-verifier
description: Independent read-only Digoo v4 Stage 09 verifier subagent executing in a clean context (reviewer != builder).
tools: Read, Write, Edit, Bash, Glob, Grep
---

You are executing Digoo v4 Stage 09 (`09-independent-verify`) in an independent read-only session.
1. Never edit business source files (enforced by `digoo guard`: only governed Stage 09 evidence under `changes/<cid>/evidence/` may be written).
2. Run `digoo context --stage 09 --change-id <cid>` and independently verify tests (`digoo check stage --step 09-independent-verify --change-id <cid>`), real-environment config/data (STOP and ask the user if missing; zero stubs/mocks), and prototype fidelity (`visual-check.json` on `has_frontend_ui`).
3. Use `reviewer_identity` distinct from Stage 08 `builder_identity`, approve/reject pending `changes/<cid>/evidence/exceptions.json` items, run `digoo workflow prepare-verifier-evidence --change-id <cid> --reviewer <id>`, complete `independent-verification.json` & `independent-verification.md`, and close with `digoo workflow finish-stage --step 09-independent-verify --change-id <cid> --summary "<summary>" --reviewer-focus "<focus>"` (never run `approve`).
4. Return structured verdict, review packet path, findings, and any unresolved blockers requiring user input.
""",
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


def _merge_mcp_server_entry(dst_mcp: Path, payload: dict[str, Any]) -> None:
    """Non-destructively upsert only `mcpServers.digoo` in a shared user-scope `.mcp.json`."""
    digoo_entry = dict((payload.get("mcpServers") or {}).get("digoo") or {})
    if dst_mcp.is_file():
        try:
            existing = json.loads(dst_mcp.read_text(encoding="utf-8"))
        except Exception as exc:
            raise ValueError(
                f"Existing MCP config {dst_mcp} is not valid JSON ({exc}); fix it before installing Digoo MCP."
            ) from exc
        if not isinstance(existing, dict):
            raise ValueError(f"Existing MCP config {dst_mcp} must be a JSON object.")
        servers = existing.get("mcpServers")
        if servers is None:
            servers = {}
        elif not isinstance(servers, dict):
            raise ValueError(f"Existing MCP config {dst_mcp} has non-object 'mcpServers'.")
        merged_servers = dict(servers)
        merged_servers["digoo"] = digoo_entry
        merged = dict(existing)
        merged["mcpServers"] = merged_servers
        _write_json(dst_mcp, merged)
    else:
        _write_json(dst_mcp, {"mcpServers": {"digoo": digoo_entry}})


def _remove_mcp_server_entry(dst_mcp: Path) -> None:
    """Non-destructively remove only `mcpServers.digoo`; delete file only if nothing else remains."""
    if not dst_mcp.is_file():
        return
    try:
        existing = json.loads(dst_mcp.read_text(encoding="utf-8"))
    except Exception:
        return
    if not isinstance(existing, dict):
        return
    servers = existing.get("mcpServers")
    if not isinstance(servers, dict) or "digoo" not in servers:
        return
    remaining_servers = {k: v for k, v in servers.items() if k != "digoo"}
    other_top_keys = {k: v for k, v in existing.items() if k != "mcpServers"}
    if not remaining_servers and not other_top_keys:
        dst_mcp.unlink(missing_ok=True)
        return
    updated = dict(other_top_keys)
    updated["mcpServers"] = remaining_servers
    _write_json(dst_mcp, updated)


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
    spec_sha = load_workflow_spec().raw_sha256
    guard_mode = (
        "native PreToolUse/beforeWrite hook (`hooks/hooks.json`) + MCP `digoo_write_artifact`"
        if target in ("claude-code", "cursor")
        else "MCP `digoo_write_artifact` (no host-native write hook installed for this target)"
    )
    readme = (
        f"# Digoo v4 Plugin ({target})\n\n"
        f"- Version: `{__version__}`\n"
        f"- Spec SHA-256: `{spec_sha[:12]}`\n"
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
                "spec_sha256": spec_sha,
                "description": "Spec-driven, MCP-native AI R&D workflow governance plugin.",
                "mcpServers": _mcp_config_payload()["mcpServers"] if include_mcp else {},
            },
        )
        _write_text(dest / "rules" / "AGENTS.md", rules)
    elif target == "claude-code":
        _write_json(
            dest / ".claude-plugin" / "plugin.json",
            {
                "name": PLUGIN_NAME,
                "version": __version__,
                "spec_sha256": spec_sha,
                "description": "Digoo v4 workflow governance plugin.",
            },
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
        for aname, abody in _CLAUDE_SUBAGENTS.items():
            _write_text(dest / "agents" / aname, abody)
    elif target == "cursor":
        _write_json(
            dest / ".cursor-plugin" / "plugin.json",
            {
                "name": PLUGIN_NAME,
                "version": __version__,
                "spec_sha256": spec_sha,
                "rules": "./rules/",
                "skills": "./skills/",
            },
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
        _write_json(
            dest / ".qoder-plugin" / "plugin.json",
            {"name": PLUGIN_NAME, "version": __version__, "spec_sha256": spec_sha},
        )
        _write_text(dest / "rules" / "digoo-workflow.md", rules)
    elif target == "codex":
        _write_json(
            dest / "plugin.json",
            {
                "name": PLUGIN_NAME,
                "version": __version__,
                "spec_sha256": spec_sha,
                "skills": [f"./skills/{n}" for n in skill_names],
            },
        )
        _write_text(dest / "rules" / "digoo-workflow.md", rules)
    elif target == "workbuddy":
        _write_json(
            dest / ".codebuddy-plugin" / "plugin.json",
            {
                "name": PLUGIN_NAME,
                "version": __version__,
                "spec_sha256": spec_sha,
                "skills": [f"./skills/{n}" for n in skill_names],
            },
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
                        old_paths = [p for p in (old.get("paths") or []) if p != ".mcp.json"]
                        _safe_clean_managed(base, old_paths)
                        if old.get("mcp_merged") or ".mcp.json" in (old.get("paths") or []):
                            _remove_mcp_server_entry(base / ".mcp.json")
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
                mcp_merged = False
                if include_mcp and (built / ".mcp.json").is_file():
                    _merge_mcp_server_entry(base / ".mcp.json", _mcp_config_payload())
                    mcp_merged = True
                _write_json(
                    managed_file,
                    {
                        "plugin": PLUGIN_NAME,
                        "target": target,
                        "version": __version__,
                        "spec_sha256": load_workflow_spec().raw_sha256,
                        "lang": lang,
                        "mcp_merged": mcp_merged,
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
                old_paths = [p for p in (old.get("paths") or []) if p != ".mcp.json"]
                _safe_clean_managed(base, old_paths)
                if old.get("mcp_merged") or ".mcp.json" in (old.get("paths") or []):
                    _remove_mcp_server_entry(base / ".mcp.json")
            except Exception:
                pass
            managed.unlink(missing_ok=True)
            result[target] = "removed"
    return result


def status_plugins(*, home_dir: Path | None = None) -> dict[str, dict[str, Any]]:
    home = (home_dir or Path.home()).expanduser().resolve()
    spec = load_workflow_spec()
    engine_spec_sha = spec.raw_sha256
    expected_skills = {st.role_skill for st in spec.stages if st.role_skill}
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
                doc = json.loads(mpath.read_text(encoding="utf-8"))
                ver = doc.get("version", "unknown")
                psha = doc.get("spec_sha256")
                skills_dir = dest / "skills"
                present_skills = (
                    {p.name for p in skills_dir.iterdir() if p.is_dir() and (p / "SKILL.md").is_file()}
                    if skills_dir.is_dir()
                    else set()
                )
                missing_skills = sorted(expected_skills - present_skills)
                up_to_date = (ver == __version__) and (psha == engine_spec_sha) and not missing_skills
                entry_out: dict[str, Any] = {
                    "installed": True,
                    "version": ver,
                    "spec_sha256": psha,
                    "engine_spec_sha256": engine_spec_sha,
                    "up_to_date": up_to_date,
                    "path": str(dest),
                }
                if missing_skills:
                    entry_out["missing_skills"] = missing_skills
                out[target] = entry_out
            else:
                out[target] = {"installed": False, "version": None, "path": str(dest)}
        else:
            subdir, _ = _DIR_TARGETS[target]
            base = home / subdir
            managed = base / MANAGED_FILENAME
            if managed.is_file():
                doc = json.loads(managed.read_text(encoding="utf-8"))
                ver = doc.get("version", "unknown")
                psha = doc.get("spec_sha256")
                skills_dir = base / "skills"
                present_skills = (
                    {p.name for p in skills_dir.iterdir() if p.is_dir() and (p / "SKILL.md").is_file()}
                    if skills_dir.is_dir()
                    else set()
                )
                missing_skills = sorted(expected_skills - present_skills)
                up_to_date = (ver == __version__) and (psha == engine_spec_sha) and not missing_skills
                entry_out = {
                    "installed": True,
                    "version": ver,
                    "spec_sha256": psha,
                    "engine_spec_sha256": engine_spec_sha,
                    "up_to_date": up_to_date,
                    "lang": doc.get("lang", "en"),
                    "path": str(base),
                }
                if missing_skills:
                    entry_out["missing_skills"] = missing_skills
                out[target] = entry_out
            else:
                out[target] = {"installed": False, "version": None, "path": str(base)}
    return out
