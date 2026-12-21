#!/usr/bin/env python3
"""Validate project bootstrap toolchain prerequisites (Superpowers is optional unless --require-superpowers is set)."""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
from pathlib import Path

from digoo_workflow import paths as _digoo_paths  # noqa: E402
ROOT = _digoo_paths.project_root()
CORE_SUPERPOWERS_SKILLS = (
    "using-superpowers",
    "brainstorming",
    "writing-plans",
    "test-driven-development",
    "verification-before-completion",
    "systematic-debugging",
)

PLACEHOLDER_RE = re.compile(r"\b(PENDING|TODO|TBD)\b", re.IGNORECASE)


def _skills_in_dir(skills_dir: Path) -> list[str]:
    if not skills_dir.is_dir():
        return []
    return sorted(
        p.parent.name
        for p in skills_dir.glob("*/SKILL.md")
        if p.is_file()
    )


def _missing_core_skills(skills: list[str]) -> list[str]:
    present = set(skills)
    return [s for s in CORE_SUPERPOWERS_SKILLS if s not in present]


def _read_plugin_version(plugin_root: Path) -> str:
    for rel in ("plugin.json", ".antigravity-plugin/plugin.json", ".claude-plugin/plugin.json", "package.json"):
        p = plugin_root / rel
        if p.is_file():
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                ver = str(data.get("version") or "").strip()
                if ver:
                    return ver
            except Exception:
                continue
    return "unknown"


def discover_superpowers(
    project_root: Path,
    home_dir: Path,
) -> list[dict]:
    """Discover Superpowers installations across Antigravity, Claude Code, and workspace paths."""
    found: list[dict] = []
    seen_paths: set[str] = set()

    def add_candidate(host: str, plugin_root: Path, skills_dir: Path, version: str | None = None) -> None:
        key = str(skills_dir.resolve()).lower()
        if key in seen_paths:
            return
        skills = _skills_in_dir(skills_dir)
        if not skills or "using-superpowers" not in skills:
            return
        seen_paths.add(key)
        missing = _missing_core_skills(skills)
        found.append({
            "host": host,
            "path": str(plugin_root),
            "skills_dir": str(skills_dir),
            "version": version or _read_plugin_version(plugin_root),
            "skills_count": len(skills),
            "missing_core_skills": missing,
            "valid": len(missing) == 0,
        })

    # 1. Antigravity user plugins (~/.gemini/config/plugins/*)
    ag_plugins = home_dir / ".gemini" / "config" / "plugins"
    if ag_plugins.is_dir():
        for pdir in sorted(ag_plugins.iterdir()):
            if not pdir.is_dir():
                continue
            pj = pdir / "plugin.json"
            is_sp = pdir.name.lower() == "superpowers"
            ver = None
            if pj.is_file():
                try:
                    meta = json.loads(pj.read_text(encoding="utf-8"))
                    if str(meta.get("name", "")).strip().lower() == "superpowers":
                        is_sp = True
                    ver = str(meta.get("version") or "").strip() or None
                except Exception:
                    pass
            if is_sp and (pdir / "skills").is_dir():
                add_candidate("antigravity", pdir, pdir / "skills", ver)

    # 2. Antigravity user skills (~/.gemini/antigravity/skills)
    ag_skills = home_dir / ".gemini" / "antigravity" / "skills"
    if ag_skills.is_dir():
        add_candidate("antigravity", ag_skills, ag_skills)

    # 3. Workspace skills (.claude/skills, .agents/skills) — visible to both hosts
    for rel in (".claude/skills", ".agents/skills"):
        ws_skills = project_root / rel
        if ws_skills.is_dir():
            add_candidate("workspace", ws_skills, ws_skills)

    # 4. Claude Code installed_plugins.json
    cc_installed = home_dir / ".claude" / "plugins" / "installed_plugins.json"
    if cc_installed.is_file():
        try:
            data = json.loads(cc_installed.read_text(encoding="utf-8"))
            plugins = data.get("plugins") or {}
            for key, entries in plugins.items():
                if not str(key).lower().startswith("superpowers@"):
                    continue
                for entry in (entries if isinstance(entries, list) else []):
                    install_path = entry.get("installPath")
                    if not install_path:
                        continue
                    pdir = Path(install_path)
                    if (pdir / "skills").is_dir():
                        add_candidate("claude", pdir, pdir / "skills", str(entry.get("version") or "").strip() or None)
        except Exception:
            pass

    # 5. Claude Code cache fallback & user skills
    cc_cache = home_dir / ".claude" / "plugins" / "cache"
    if cc_cache.is_dir():
        for sp_skill in sorted(cc_cache.glob("**/superpowers/**/skills/using-superpowers/SKILL.md")):
            skills_dir = sp_skill.parent.parent
            add_candidate("claude", skills_dir.parent, skills_dir)

    cc_user_skills = home_dir / ".claude" / "skills"
    if cc_user_skills.is_dir():
        add_candidate("claude", cc_user_skills, cc_user_skills)

    return found


def detect_host_agent(report_path: Path, explicit_agent: str) -> str:
    if explicit_agent and explicit_agent != "auto":
        return explicit_agent.lower()
    if report_path.is_file():
        text = report_path.read_text(encoding="utf-8", errors="replace")
        m = re.search(r"(?im)^-\s*Agent/IDE\s*:\s*(.+)$", text)
        if m:
            val = m.group(1).lower()
            if "antigravity" in val:
                return "antigravity"
            if "claude" in val:
                return "claude"
    if any(k.startswith("ANTIGRAVITY_") for k in os.environ):
        return "antigravity"
    if any(k.startswith("CLAUDE") for k in os.environ):
        return "claude"
    return "any"


def check_report_superpowers_row(
    report_path: Path,
    strict: bool,
    require_superpowers: bool = False,
) -> list[str]:
    errors: list[str] = []
    if not report_path.is_file():
        errors.append(f"Missing toolchain report: {report_path}")
        return errors
    text = report_path.read_text(encoding="utf-8", errors="replace")
    row_match = re.search(r"(?im)^\|\s*Superpowers\s*\|(.+)$", text)
    if not row_match:
        if require_superpowers:
            errors.append(f"Toolchain report missing Superpowers row: {report_path}")
        return errors
    cells = [c.strip() for c in row_match.group(1).strip().rstrip("|").split("|")]
    # Expected columns after Tool: Installed | Version | Check command | Result/Exit code | Notes
    if len(cells) < 4:
        errors.append("Toolchain report Superpowers row has fewer than 5 columns")
        return errors
    installed, version, check_cmd, result = cells[0], cells[1], cells[2], cells[3]
    if strict:
        if PLACEHOLDER_RE.search(installed) or PLACEHOLDER_RE.search(version) or PLACEHOLDER_RE.search(check_cmd) or PLACEHOLDER_RE.search(result):
            errors.append(
                f"Toolchain report Superpowers row still contains placeholder values ({installed!r}, {version!r}, {check_cmd!r}, {result!r})"
            )
            return errors
        if require_superpowers and installed.upper() != "YES":
            errors.append(
                f"Toolchain report Superpowers Installed must be YES under --require-superpowers (got: {installed!r})"
            )
        if installed.upper() == "YES":
            if not version or version.upper().startswith("N/A"):
                errors.append(f"Toolchain report Superpowers Version is missing or N/A (got: {version!r})")
            if not check_cmd:
                errors.append(f"Toolchain report Superpowers Check command is missing (got: {check_cmd!r})")
            if not result or result.upper().startswith(("FAIL", "N/A")):
                errors.append(f"Toolchain report Superpowers Result must indicate PASS (got: {result!r})")
        elif installed.upper() != "NO":
            errors.append(
                f"Toolchain report Superpowers Installed must be YES or NO under --strict (got: {installed!r})"
            )
    return errors


def validate_toolchain(
    project_root: Path,
    home_dir: Path,
    report_path: Path | None = None,
    agent: str = "auto",
    strict: bool = False,
    require_superpowers: bool = False,
) -> tuple[bool, list[str], dict]:
    errors: list[str] = []
    warnings: list[str] = []
    rpath = report_path or (project_root / "docs" / "project" / "toolchain-report.md")
    host = detect_host_agent(rpath, agent)
    installs = discover_superpowers(project_root, home_dir)

    valid_installs = [i for i in installs if i["valid"]]
    if host == "antigravity":
        host_valid = [i for i in valid_installs if i["host"] in ("antigravity", "workspace")]
    elif host == "claude":
        host_valid = [i for i in valid_installs if i["host"] in ("claude", "workspace")]
    else:
        host_valid = valid_installs

    if not host_valid:
        if valid_installs:
            other_hosts = ", ".join(f"{i['host']} ({i['path']})" for i in valid_installs)
            msg = (
                f"Superpowers is not available for active host '{host}' "
                f"(found only in: {other_hosts}). Install or migrate Superpowers "
                f"into ~/.gemini/config/plugins/superpowers (Antigravity) or workspace skills."
            )
        elif installs:
            details = "; ".join(
                f"{i['path']} missing {', '.join(i['missing_core_skills'])}"
                for i in installs
            )
            msg = f"Superpowers installation is incomplete: {details}"
        else:
            msg = (
                f"Superpowers is not installed for host '{host}' (optional; toolkit built-in "
                "stage skills and deterministic scripts are self-contained)."
            )
        if require_superpowers:
            errors.append(msg)
        else:
            warnings.append(msg)

    if strict or rpath.is_file():
        errors.extend(
            check_report_superpowers_row(
                rpath,
                strict=strict,
                require_superpowers=require_superpowers,
            )
        )

    if strict and (project_root / "openspec" / "config.yaml").is_file():
        if shutil.which("openspec") is None:
            errors.append("OpenSpec CLI ('openspec') not found on PATH while openspec/config.yaml exists")

    summary = {
        "host": host,
        "superpowers_installations": installs,
        "host_valid_count": len(host_valid),
        "warnings": warnings,
        "report": str(rpath),
        "strict": strict,
        "require_superpowers": require_superpowers,
    }
    return len(errors) == 0, errors, summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate Stage 01 toolchain prerequisites.")
    parser.add_argument("--project-root", default=str(ROOT), help="Project root directory.")
    parser.add_argument("--home-dir", default=str(Path.home()), help="User home directory for plugin discovery.")
    parser.add_argument("--report", default="", help="Path to toolchain-report.md (default: docs/project/toolchain-report.md).")
    parser.add_argument("--agent", default="auto", choices=("auto", "antigravity", "claude", "any"), help="Target host Agent/IDE.")
    parser.add_argument("--strict", action="store_true", help="Validate toolchain-report.md has no placeholders and OpenSpec CLI is available when configured.")
    parser.add_argument("--require-superpowers", action="store_true", help="Treat missing/incomplete external Superpowers plugin as a blocking error.")
    parser.add_argument("--json", action="store_true", help="Output machine-readable JSON.")
    args = parser.parse_args(argv)

    project_root = Path(args.project_root).resolve()
    home_dir = Path(args.home_dir).resolve()
    report_path = Path(args.report).resolve() if args.report else (project_root / "docs" / "project" / "toolchain-report.md")

    ok, errors, summary = validate_toolchain(
        project_root=project_root,
        home_dir=home_dir,
        report_path=report_path,
        agent=args.agent,
        strict=args.strict,
        require_superpowers=args.require_superpowers,
    )

    if args.json:
        print(json.dumps({"ok": ok, "errors": errors, **summary}, ensure_ascii=False, indent=2))
    else:
        if ok:
            print("TOOLCHAIN_OK")
            print(f"HOST={summary['host']}")
            for item in summary["superpowers_installations"]:
                if item["valid"]:
                    print(
                        f"SUPERPOWERS={item['host']}|v{item['version']}|skills={item['skills_count']}|{item['path']}"
                    )
            for warn in summary["warnings"]:
                print(f"WARN: {warn}")
        else:
            print("TOOLCHAIN_FAILED")
            for err in errors:
                print(f" - {err}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
