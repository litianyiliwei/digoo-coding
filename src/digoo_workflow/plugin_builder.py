"""7-Agent Plugin Builder, Marketplace Manifest Generator, and User-Scope Installer."""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Literal

from . import __version__, paths

TARGETS: tuple[str, ...] = (
    "antigravity",
    "claude-code",
    "cursor",
    "qoder",
    "codex",
    "workbuddy",
    "trae",
)

PLUGIN_NAME: str = "digoo-workflow"
REPO_URL: str = "https://github.com/litianyiliwei/digoo-coding"
AUTHOR_NAME: str = "litianyiliwei"
MARKETPLACE_NAME: str = "digoo-coding"
PLUGIN_DESCRIPTION: str = (
    "Staged AI R&D workflow governance plugin powered by the digoo CLI. "
    "Provides 15 stage skills and workflow rules for deterministic software delivery."
)
MARKETPLACE_DESCRIPTION: str = (
    "Official Digoo Workflow plugin marketplace for staged AI R&D governance."
)
QODER_MAX_ZIP_BYTES: int = 20 * 1024 * 1024
MANAGED_FILENAME: str = ".digoo-managed.json"

_TEXT_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".md",
        ".mdc",
        ".svg",
        ".json",
        ".txt",
        ".csv",
        ".yaml",
        ".yml",
        ".toml",
        ".py",
        ".sh",
    }
)

_FOLDER_TARGET_RELPATHS: dict[str, tuple[str, ...]] = {
    "antigravity": (".gemini", "config", "plugins", PLUGIN_NAME),
    "claude-code": (".claude", "plugins", "local", PLUGIN_NAME),
    "cursor": (".cursor", "plugins", "local", PLUGIN_NAME),
}

_FOLDER_TARGET_MANIFESTS: dict[str, tuple[str, ...]] = {
    "antigravity": ("plugin.json",),
    "claude-code": (".claude-plugin", "plugin.json"),
    "cursor": (".cursor-plugin", "plugin.json"),
}

_DIR_TARGET_CONFIG: dict[str, tuple[str, bool]] = {
    # target -> (home subdir, installs rules/digoo-workflow.md)
    "qoder": (".qoder", True),
    "codex": (".codex", False),
    "workbuddy": (".workbuddy", True),
    "trae": (".trae", True),
}


def _normalize_text(text: str) -> str:
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    if normalized and not normalized.endswith("\n"):
        normalized += "\n"
    return normalized


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_normalize_text(text).encode("utf-8"))


def _write_json(path: Path, data: object) -> None:
    rendered = json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(rendered.encode("utf-8"))


def _copy_asset_file(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.suffix.lower() in _TEXT_EXTENSIONS:
        content = src.read_text(encoding="utf-8")
        _write_text(dst, content)
    else:
        shutil.copyfile(src, dst)


def _copy_skills(skills_src: Path, skills_dst: Path) -> list[str]:
    skill_names: list[str] = []
    for skill_dir in sorted(skills_src.iterdir(), key=lambda p: p.name):
        if not skill_dir.is_dir() or not (skill_dir / "SKILL.md").is_file():
            continue
        skill_names.append(skill_dir.name)
        for item in sorted(skill_dir.rglob("*"), key=lambda p: p.as_posix()):
            if item.is_dir():
                continue
            if "__pycache__" in item.parts or item.suffix == ".pyc":
                continue
            rel = item.relative_to(skill_dir)
            _copy_asset_file(item, skills_dst / skill_dir.name / rel)
    return skill_names


def _read_rules(lang: str) -> str:
    if lang == "en":
        rule_path = paths.toolkit_asset("rules/workflow-rules.md")
    elif lang == "zh":
        rule_path = paths.toolkit_asset("rules/workflow-rules-zh.md")
    else:
        raise ValueError(f"Unsupported language: {lang!r}. Expected 'en' or 'zh'.")
    return _normalize_text(rule_path.read_text(encoding="utf-8"))


def _render_readme(target: str) -> str:
    return (
        f"# Digoo Workflow Plugin ({target})\n\n"
        f"{PLUGIN_DESCRIPTION}\n\n"
        "## Prerequisites\n\n"
        "Install the `digoo` CLI (Python 3.10+, zero third-party runtime dependencies):\n\n"
        "```bash\n"
        'uv tool install "git+https://github.com/litianyiliwei/digoo-coding.git@v3.0.0"\n'
        "```\n\n"
        "Or with `pip`:\n\n"
        "```bash\n"
        'pip install "git+https://github.com/litianyiliwei/digoo-coding.git@v3.0.0"\n'
        "```\n\n"
        "## Quick Start\n\n"
        "1. Verify the CLI: `digoo version`\n"
        "2. Initialize a project workspace: `digoo init`\n"
        "3. Check the next workflow stage: `digoo next-step`\n"
        "4. Inspect installed plugins: `digoo plugin status`\n\n"
        f"Source repository: {REPO_URL}\n"
    )


def _claude_marketplace_payload() -> dict[str, object]:
    return {
        "description": MARKETPLACE_DESCRIPTION,
        "name": MARKETPLACE_NAME,
        "owner": {"name": AUTHOR_NAME},
        "plugins": [
            {
                "description": PLUGIN_DESCRIPTION,
                "name": PLUGIN_NAME,
                "source": f"./plugins/claude-code/{PLUGIN_NAME}",
                "version": __version__,
            }
        ],
        "version": __version__,
    }


def _codex_marketplace_payload() -> dict[str, object]:
    return {
        "name": MARKETPLACE_NAME,
        "owner": {"name": AUTHOR_NAME},
        "plugins": [
            {
                "description": PLUGIN_DESCRIPTION,
                "name": PLUGIN_NAME,
                "source": f"./plugins/codex/{PLUGIN_NAME}",
                "version": __version__,
            }
        ],
    }


def _build_qoder_zip(plugin_dir: Path, zip_path: Path) -> Path:
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    files = sorted(
        (p for p in plugin_dir.rglob("*") if p.is_file()),
        key=lambda p: p.relative_to(plugin_dir).as_posix(),
    )
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for file_path in files:
            rel_posix = file_path.relative_to(plugin_dir).as_posix()
            info = zipfile.ZipInfo(filename=rel_posix, date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            zf.writestr(info, file_path.read_bytes())

    size = zip_path.stat().st_size
    if size > QODER_MAX_ZIP_BYTES:
        raise ValueError(
            f"Qoder plugin archive {zip_path} exceeds 20 MB limit ({size} bytes)."
        )
    return zip_path


def _build_single_target(
    target: str,
    target_dir: Path,
    *,
    skills_src: Path,
    logo_src: Path,
    rules_body: str,
) -> list[str]:
    if target_dir.exists():
        shutil.rmtree(target_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    skill_names = _copy_skills(skills_src, target_dir / "skills")
    skill_rel_list = [f"./skills/{name}" for name in skill_names]
    _write_text(target_dir / "README.md", _render_readme(target))

    if target == "antigravity":
        _write_json(
            target_dir / "plugin.json",
            {
                "author": AUTHOR_NAME,
                "description": PLUGIN_DESCRIPTION,
                "displayName": "Digoo Workflow",
                "homepage": REPO_URL,
                "logo": "assets/logo.svg",
                "name": PLUGIN_NAME,
                "repository": REPO_URL,
                "suggestedPrompts": [
                    "Initialize a new Digoo Workflow project workspace and explain the next stage.",
                    "Run digoo next-step and guide me through the current workflow stage.",
                    "Prepare the current stage for review and generate the handoff report.",
                ],
                "version": __version__,
            },
        )
        _copy_asset_file(logo_src, target_dir / "assets" / "logo.svg")
        _write_text(target_dir / "rules" / "AGENTS.md", rules_body)

    elif target == "claude-code":
        _write_json(
            target_dir / ".claude-plugin" / "plugin.json",
            {
                "author": {"name": AUTHOR_NAME},
                "description": PLUGIN_DESCRIPTION,
                "license": "MIT",
                "name": PLUGIN_NAME,
                "repository": REPO_URL,
                "version": __version__,
            },
        )
        _write_json(
            target_dir / "hooks" / "hooks.json",
            {
                "hooks": {
                    "PreToolUse": [
                        {
                            "hooks": [
                                {
                                    "command": "digoo guard --adapter claude-code",
                                    "timeout": 10,
                                    "type": "command",
                                }
                            ],
                            "matcher": "Write|Edit|MultiEdit|NotebookEdit",
                        }
                    ]
                }
            },
        )
        _write_text(target_dir / "rules" / "workflow-rules.md", rules_body)

    elif target == "cursor":
        _write_json(
            target_dir / ".cursor-plugin" / "plugin.json",
            {
                "author": {"name": AUTHOR_NAME},
                "description": PLUGIN_DESCRIPTION,
                "name": PLUGIN_NAME,
                "rules": "./rules/",
                "skills": "./skills/",
                "version": __version__,
            },
        )
        mdc_content = (
            "---\n"
            "description: Digoo Workflow governance rules\n"
            "alwaysApply: true\n"
            "---\n\n"
            f"{rules_body}"
        )
        _write_text(target_dir / "rules" / "digoo-workflow.mdc", mdc_content)

    elif target == "qoder":
        _write_json(
            target_dir / ".qoder-plugin" / "plugin.json",
            {
                "author": {"name": AUTHOR_NAME},
                "description": PLUGIN_DESCRIPTION,
                "name": PLUGIN_NAME,
                "version": __version__,
            },
        )
        _write_text(target_dir / "rules" / "digoo-workflow.md", rules_body)
        _copy_asset_file(logo_src, target_dir / "assets" / "logo.svg")

    elif target == "codex":
        _write_json(
            target_dir / "plugin.json",
            {
                "description": PLUGIN_DESCRIPTION,
                "name": PLUGIN_NAME,
                "skills": skill_rel_list,
                "version": __version__,
            },
        )
        _write_text(target_dir / "rules" / "digoo-workflow.md", rules_body)

    elif target == "workbuddy":
        _write_json(
            target_dir / ".codebuddy-plugin" / "plugin.json",
            {
                "description": PLUGIN_DESCRIPTION,
                "name": PLUGIN_NAME,
                "skills": skill_rel_list,
                "version": __version__,
            },
        )
        _write_text(target_dir / "rules" / "digoo-workflow.md", rules_body)

    elif target == "trae":
        _write_text(target_dir / "rules" / "digoo-workflow.md", rules_body)

    else:
        raise ValueError(f"Unsupported plugin target: {target!r}")

    return skill_names


def build_all(
    out_dir: Path | str,
    *,
    lang: str = "en",
    zip_qoder: bool = False,
    write_marketplaces: bool = False,
    repo_root: Path | str | None = None,
    bundle_mode: Literal["cli"] = "cli",
) -> dict[str, Path]:
    """Build all 7 agent plugin shells deterministically into `out_dir`."""
    if bundle_mode != "cli":
        raise ValueError(
            f"Unsupported bundle_mode {bundle_mode!r}. Only 'cli' is supported in v3.0."
        )
    if lang not in ("en", "zh"):
        raise ValueError(f"Unsupported language {lang!r}. Expected 'en' or 'zh'.")

    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    skills_src = paths.toolkit_asset("skills")
    logo_src = paths.toolkit_asset("logo.svg")
    rules_body = _read_rules(lang)

    built: dict[str, Path] = {}
    for target in TARGETS:
        target_dir = out_path / target / PLUGIN_NAME
        _build_single_target(
            target,
            target_dir,
            skills_src=skills_src,
            logo_src=logo_src,
            rules_body=rules_body,
        )
        built[target] = target_dir

    if zip_qoder:
        _build_qoder_zip(
            built["qoder"],
            out_path / "qoder" / f"{PLUGIN_NAME}.qoder-plugin.zip",
        )

    if write_marketplaces:
        mkt_root = (
            Path(repo_root).resolve()
            if repo_root is not None
            else out_path.resolve().parent
        )
        _write_json(
            mkt_root / ".claude-plugin" / "marketplace.json",
            _claude_marketplace_payload(),
        )
        _write_json(
            mkt_root / ".codex-plugin" / "marketplace.json",
            _codex_marketplace_payload(),
        )

    return built


def _normalized_file_bytes(path: Path) -> bytes:
    raw = path.read_bytes()
    if path.suffix.lower() in _TEXT_EXTENSIONS:
        try:
            text = raw.decode("utf-8")
            return text.replace("\r\n", "\n").replace("\r", "\n").encode("utf-8")
        except UnicodeDecodeError:
            return raw
    return raw


def _snapshot_tree(root: Path) -> dict[str, bytes]:
    if not root.exists():
        return {}
    result: dict[str, bytes] = {}
    for item in sorted(root.rglob("*"), key=lambda p: p.as_posix()):
        if item.is_file():
            rel = item.relative_to(root).as_posix()
            result[rel] = _normalized_file_bytes(item)
    return result


def _is_toolkit_repo(candidate: Path) -> bool:
    return (candidate / "src" / "digoo_workflow").is_dir() and (
        candidate / "VERSION"
    ).is_file()


def check_build(
    out_dir: Path | str,
    *,
    lang: str = "en",
    zip_qoder: bool = False,
    check_marketplaces: bool | None = None,
    repo_root: Path | str | None = None,
) -> int:
    """Verify existing `out_dir` (and root marketplaces when in toolkit repo) has no drift."""
    out_path = Path(out_dir)
    resolved_parent = (
        Path(repo_root).resolve()
        if repo_root is not None
        else out_path.resolve().parent
    )
    should_check_mkts = (
        check_marketplaces
        if check_marketplaces is not None
        else _is_toolkit_repo(resolved_parent)
    )

    with tempfile.TemporaryDirectory(prefix="digoo-plugin-check-") as tmp:
        tmp_root = Path(tmp)
        tmp_out = tmp_root / "plugins"
        build_all(
            tmp_out,
            lang=lang,
            zip_qoder=zip_qoder,
            write_marketplaces=should_check_mkts,
            repo_root=tmp_root,
        )

        expected = _snapshot_tree(tmp_out)
        actual = _snapshot_tree(out_path)

        diffs: list[str] = []
        for rel in sorted(set(expected) | set(actual)):
            if rel not in actual:
                diffs.append(f"MISSING: {out_path / rel}")
            elif rel not in expected:
                diffs.append(f"EXTRA: {out_path / rel}")
            elif expected[rel] != actual[rel]:
                diffs.append(f"MODIFIED: {out_path / rel}")

        if should_check_mkts:
            for mkt_rel in (
                Path(".claude-plugin") / "marketplace.json",
                Path(".codex-plugin") / "marketplace.json",
            ):
                exp_file = tmp_root / mkt_rel
                act_file = resolved_parent / mkt_rel
                if not act_file.is_file():
                    diffs.append(f"MISSING: {act_file}")
                elif _normalized_file_bytes(exp_file) != _normalized_file_bytes(
                    act_file
                ):
                    diffs.append(f"MODIFIED: {act_file}")

    if diffs:
        print(f"PLUGIN_BUILD_CHECK_FAILED ({len(diffs)} difference(s)):", file=sys.stderr)
        for line in diffs[:50]:
            print(f"  {line}", file=sys.stderr)
        if len(diffs) > 50:
            print(f"  ... and {len(diffs) - 50} more", file=sys.stderr)
        return 1

    print("PLUGIN_BUILD_CHECK_PASSED")
    return 0


def _resolve_targets(targets_csv: str | None, all_flag: bool) -> list[str]:
    if all_flag:
        return list(TARGETS)
    if not targets_csv:
        raise ValueError("Specify --all or --targets <csv>.")
    selected: list[str] = []
    for raw in targets_csv.split(","):
        name = raw.strip()
        if not name:
            continue
        if name not in TARGETS:
            valid = ", ".join(TARGETS)
            raise ValueError(f"Unknown target {name!r}. Valid targets: {valid}")
        if name not in selected:
            selected.append(name)
    if not selected:
        raise ValueError("Specify --all or at least one target in --targets.")
    return selected


def _safe_remove_managed_paths(base_dir: Path, rel_paths: list[str]) -> None:
    resolved_base = base_dir.resolve()
    for rel in rel_paths:
        if not isinstance(rel, str) or not rel.strip():
            continue
        candidate = (resolved_base / rel).resolve()
        try:
            candidate.relative_to(resolved_base)
        except ValueError:
            continue
        if candidate == resolved_base or not candidate.exists():
            continue
        if candidate.is_dir():
            shutil.rmtree(candidate)
        else:
            candidate.unlink()


def _install_directory_target(
    target: str,
    built_dir: Path,
    home: Path,
    *,
    lang: str,
) -> Path:
    subdir, has_rule = _DIR_TARGET_CONFIG[target]
    base_dir = home / subdir
    base_dir.mkdir(parents=True, exist_ok=True)
    managed_file = base_dir / MANAGED_FILENAME

    # Clean previously managed paths first (preserving all unrelated user files)
    if managed_file.is_file():
        try:
            old_data = json.loads(managed_file.read_text(encoding="utf-8"))
            if isinstance(old_data, dict) and isinstance(old_data.get("paths"), list):
                _safe_remove_managed_paths(base_dir, old_data["paths"])
        except Exception:
            pass

    managed_paths: list[str] = []
    skills_src = built_dir / "skills"
    skills_dst = base_dir / "skills"
    skills_dst.mkdir(parents=True, exist_ok=True)
    for skill_dir in sorted(skills_src.iterdir(), key=lambda p: p.name):
        if not skill_dir.is_dir():
            continue
        dst_skill = skills_dst / skill_dir.name
        if dst_skill.exists():
            shutil.rmtree(dst_skill)
        shutil.copytree(skill_dir, dst_skill)
        managed_paths.append(f"skills/{skill_dir.name}")

    if has_rule:
        src_rule = built_dir / "rules" / "digoo-workflow.md"
        dst_rule = base_dir / "rules" / "digoo-workflow.md"
        dst_rule.parent.mkdir(parents=True, exist_ok=True)
        _copy_asset_file(src_rule, dst_rule)
        managed_paths.append("rules/digoo-workflow.md")

    _write_json(
        managed_file,
        {
            "lang": lang,
            "paths": sorted(managed_paths),
            "plugin": PLUGIN_NAME,
            "target": target,
            "version": __version__,
        },
    )
    return base_dir


def install_plugins(
    targets: list[str],
    *,
    lang: str = "en",
    home_dir: Path | None = None,
) -> int:
    """Install selected targets into user-scope home directories."""
    if lang not in ("en", "zh"):
        print(f"ERROR: Unsupported language {lang!r}. Expected 'en' or 'zh'.", file=sys.stderr)
        return 2

    home = (home_dir if home_dir is not None else Path.home()).expanduser().resolve()
    with tempfile.TemporaryDirectory(prefix="digoo-plugin-install-") as tmp:
        built = build_all(Path(tmp) / "plugins", lang=lang, zip_qoder=False)
        for target in targets:
            built_dir = built[target]
            if target in _FOLDER_TARGET_RELPATHS:
                dest = home.joinpath(*_FOLDER_TARGET_RELPATHS[target])
                dest.parent.mkdir(parents=True, exist_ok=True)
                if dest.exists():
                    shutil.rmtree(dest)
                shutil.copytree(built_dir, dest)
                print(f"Installed {target}: {dest}")
                if target == "claude-code":
                    print(
                        "Hint (claude-code): You can also install via marketplace: "
                        "/plugin marketplace add litianyiliwei/digoo-coding"
                    )
            else:
                dest = _install_directory_target(target, built_dir, home, lang=lang)
                print(f"Installed {target}: {dest} (managed via {MANAGED_FILENAME})")
    return 0


def uninstall_plugins(
    targets: list[str],
    *,
    home_dir: Path | None = None,
) -> int:
    """Remove ONLY digoo-workflow plugin files from user-scope directories."""
    home = (home_dir if home_dir is not None else Path.home()).expanduser().resolve()
    for target in targets:
        if target in _FOLDER_TARGET_RELPATHS:
            dest = home.joinpath(*_FOLDER_TARGET_RELPATHS[target])
            if dest.exists():
                shutil.rmtree(dest)
                print(f"Uninstalled {target}: removed {dest}")
            else:
                print(f"Skipped {target}: not installed")
        else:
            subdir, _ = _DIR_TARGET_CONFIG[target]
            base_dir = home / subdir
            managed_file = base_dir / MANAGED_FILENAME
            if not managed_file.is_file():
                print(f"Skipped {target}: not installed")
                continue
            try:
                data = json.loads(managed_file.read_text(encoding="utf-8"))
                recorded = data.get("paths", []) if isinstance(data, dict) else []
            except Exception:
                recorded = []
            _safe_remove_managed_paths(base_dir, recorded)
            managed_file.unlink()
            print(f"Uninstalled {target}: cleaned managed entries in {base_dir}")
    return 0


def status_plugins(*, home_dir: Path | None = None) -> int:
    """Report installation status and version for all 7 targets."""
    home = (home_dir if home_dir is not None else Path.home()).expanduser().resolve()
    for target in TARGETS:
        if target in _FOLDER_TARGET_RELPATHS:
            dest = home.joinpath(*_FOLDER_TARGET_RELPATHS[target])
            manifest = dest.joinpath(*_FOLDER_TARGET_MANIFESTS[target])
            if manifest.is_file():
                try:
                    ver = json.loads(manifest.read_text(encoding="utf-8")).get(
                        "version", "unknown"
                    )
                except Exception:
                    ver = "unknown"
                print(f"{target}: installed (version={ver}, path={dest})")
            else:
                print(f"{target}: not installed (path={dest})")
        else:
            subdir, _ = _DIR_TARGET_CONFIG[target]
            base_dir = home / subdir
            managed_file = base_dir / MANAGED_FILENAME
            if managed_file.is_file():
                try:
                    data = json.loads(managed_file.read_text(encoding="utf-8"))
                    ver = data.get("version", "unknown") if isinstance(data, dict) else "unknown"
                    lang = data.get("lang", "en") if isinstance(data, dict) else "en"
                except Exception:
                    ver, lang = "unknown", "unknown"
                print(f"{target}: installed (version={ver}, lang={lang}, path={base_dir})")
            else:
                print(f"{target}: not installed (path={base_dir})")
    return 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="digoo plugin",
        description="Build, check, install, inspect, or uninstall Digoo Workflow agent plugins.",
    )
    sub = parser.add_subparsers(dest="subcmd")

    p_build = sub.add_parser("build", help="Build all 7 agent plugin shells")
    p_build.add_argument("--out", default="plugins", help="Output directory (default: plugins)")
    p_build.add_argument("--lang", choices=("en", "zh"), default="en", help="Rules language (default: en)")
    p_build.add_argument("--zip-qoder", action="store_true", help="Also build Qoder .qoder-plugin.zip archive")
    p_build.add_argument("--check", action="store_true", help="Verify existing built plugins have zero drift")
    p_build.add_argument(
        "--write-marketplaces",
        action="store_true",
        help="Write root .claude-plugin/marketplace.json and .codex-plugin/marketplace.json",
    )

    p_install = sub.add_parser("install", help="Install plugins into user-scope agent directories")
    p_install.add_argument("--targets", help="Comma-separated target names")
    p_install.add_argument("--all", action="store_true", help="Install all 7 targets")
    p_install.add_argument("--lang", choices=("en", "zh"), default="en", help="Rules language (default: en)")

    sub.add_parser("status", help="Show user-scope installation status for all 7 targets")

    p_uninstall = sub.add_parser("uninstall", help="Uninstall digoo-workflow plugins from user scope")
    p_uninstall.add_argument("--targets", help="Comma-separated target names")
    p_uninstall.add_argument("--all", action="store_true", help="Uninstall all 7 targets")

    return parser


def run_plugin(argv: list[str], *, home_dir: Path | None = None) -> int:
    """CLI entry point for `digoo plugin <build|install|status|uninstall>`."""
    parser = _build_parser()
    if not argv:
        parser.print_help()
        return 2
    try:
        ns = parser.parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 2

    if not ns.subcmd:
        parser.print_help()
        return 2

    if ns.subcmd == "build":
        if ns.check:
            return check_build(
                ns.out,
                lang=ns.lang,
                zip_qoder=ns.zip_qoder,
                check_marketplaces=True if ns.write_marketplaces else None,
            )
        build_all(
            ns.out,
            lang=ns.lang,
            zip_qoder=ns.zip_qoder,
            write_marketplaces=ns.write_marketplaces,
        )
        print(f"Built {len(TARGETS)} plugin targets in {Path(ns.out)}")
        return 0

    if ns.subcmd == "install":
        try:
            selected = _resolve_targets(ns.targets, ns.all)
        except ValueError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2
        return install_plugins(selected, lang=ns.lang, home_dir=home_dir)

    if ns.subcmd == "status":
        return status_plugins(home_dir=home_dir)

    if ns.subcmd == "uninstall":
        try:
            selected = _resolve_targets(ns.targets, ns.all)
        except ValueError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2
        return uninstall_plugins(selected, home_dir=home_dir)

    parser.print_help()
    return 2
