"""Initialize a clean v3 business project directory without vendoring toolkit files."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import paths, state_store

_AGENTS_EN = """# AGENTS.md

> Project-owned agent instructions. Workflow rules, stage contracts, and Stage Skills are provided by the installed `digoo-workflow` plugin (`digoo next-step`, `digoo workflow`, `digoo doc`).

## Project Goal

PENDING — describe the project scope, primary users, and key deliverables during Stage 01 (`01-project-bootstrap`).

## Project Conventions

- Keep `workflow-state.json` managed via `digoo workflow` (never edit state by hand).
- Run `digoo next-step` to pick the single safe next stage, and use `digoo doc show TEMPLATE-POLICY` or `digoo template list` to consult workflow rules and templates.
- Document project-specific build, test, and repository conventions below.
"""

_AGENTS_ZH = """# AGENTS.md

> 本文件为项目自有的 Agent 规范。工作流规则、阶段契约与 Stage Skills 由已安装的 `digoo-workflow` 插件提供（`digoo next-step`、`digoo workflow`、`digoo doc`）。

## 项目目标（Project Goal）

PENDING — 请在阶段 01（`01-project-bootstrap`）补充项目目标、核心用户与关键交付物。

## 项目约定

- 请始终通过 `digoo workflow` 管理 `workflow-state.json`（禁止手改状态文件）。
- 运行 `digoo next-step` 查看当前安全阶段，使用 `digoo doc show TEMPLATE-POLICY` 与 `digoo template list` 获取流程规范与模板。
- 在下方补充项目特有的构建、测试与代码仓库约定。
"""


def _strip_toolkit_markers(text: str, *, exclude_lines: tuple[str, ...] = ()) -> str:
    kept: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped in ("# toolkit:begin", "# toolkit:end"):
            continue
        if stripped in exclude_lines:
            continue
        kept.append(line)
    result = "\n".join(kept).strip("\n")
    return f"{result}\n" if result else ""


def _build_initial_state(*, layout: str = "legacy") -> dict:
    template_path = paths.toolkit_asset("templates/workflow/workflow-state.default.json")
    state = json.loads(template_path.read_text(encoding="utf-8"))
    state["state_schema_version"] = state_store.SPLIT_VERSION if layout == "split" else "2.0"
    state["toolkit_version"] = paths.default_version_spec()
    state["approval_policy"] = "standard"
    state.setdefault("changes", {})
    project_lane = state.setdefault("project", {})
    project_lane.setdefault("current_step", "01-project-bootstrap")
    project_lane.setdefault("completed_steps", [])
    project_lane.setdefault("skipped_steps", [])
    project_lane.setdefault("pending_approvals", [])
    project_lane.setdefault("blocked_items", [])
    if layout == "split":
        state["notes"] = "Initialized by digoo init; managed by digoo workflow (v3 split-state)."
    else:
        state["notes"] = "Initialized by digoo init; managed by digoo workflow (v2 multi-lane state)."
    return state


def _write_if_absent(path: Path, content: str, created: list[str], skipped: list[str], label: str) -> None:
    if path.exists():
        skipped.append(label)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    created.append(label)


def run_init(argv: list[str]) -> int:
    """Handle `digoo init [--project <dir>] [--lang en|zh]`."""
    parser = argparse.ArgumentParser(
        prog="digoo init",
        description="Initialize a clean v3 project workspace without vendoring toolkit files.",
    )
    parser.add_argument(
        "--project",
        default=".",
        help="Target project directory (default: current working directory).",
    )
    parser.add_argument(
        "--lang",
        choices=("en", "zh"),
        default="en",
        help="Language for starter AGENTS.md (en or zh; default: en).",
    )
    parser.add_argument(
        "--state-layout",
        choices=("legacy", "split"),
        default="legacy",
        help="Workflow state layout: legacy (v2.0 workflow-state.json) or split (v3.0 workflow/state/*).",
    )

    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else 0

    try:
        proj_dir = Path(args.project).expanduser().resolve()
        if proj_dir.exists() and not proj_dir.is_dir():
            print(f"ERROR: Target path exists and is not a directory: {proj_dir}", file=sys.stderr)
            return 1
        proj_dir.mkdir(parents=True, exist_ok=True)

        agents_text = _AGENTS_ZH if args.lang == "zh" else _AGENTS_EN

        openspec_raw = paths.toolkit_asset("templates/project-setup/openspec-config.yaml").read_text(
            encoding="utf-8"
        )
        openspec_text = _strip_toolkit_markers(openspec_raw)

        gitignore_raw = paths.toolkit_asset("templates/project-setup/gitignore-block.txt").read_text(
            encoding="utf-8"
        )
        gitignore_text = _strip_toolkit_markers(
            gitignore_raw, exclude_lines=(".toolkit-upgrade.lock",)
        )

        created: list[str] = []
        skipped: list[str] = []
        if args.state_layout == "split":
            split_marker = proj_dir / state_store.SPLIT_PROJECT_REL
            if split_marker.exists():
                skipped.append(state_store.SPLIT_PROJECT_REL)
            else:
                state_store.init_split_state(proj_dir, _build_initial_state(layout="split"))
                created.append(state_store.SPLIT_PROJECT_REL)
        else:
            state_json = json.dumps(_build_initial_state(layout="legacy"), indent=2, ensure_ascii=False) + "\n"
            _write_if_absent(proj_dir / "workflow-state.json", state_json, created, skipped, "workflow-state.json")
        _write_if_absent(proj_dir / "AGENTS.md", agents_text, created, skipped, "AGENTS.md")
        _write_if_absent(
            proj_dir / "openspec" / "config.yaml",
            openspec_text,
            created,
            skipped,
            "openspec/config.yaml",
        )
        _write_if_absent(proj_dir / ".gitignore", gitignore_text, created, skipped, ".gitignore")
    except (OSError, ValueError, FileNotFoundError) as exc:
        print(f"ERROR: Failed to initialize project: {exc}", file=sys.stderr)
        return 1

    print(f"Initialized project: {proj_dir}")
    if created:
        print("Created: " + ", ".join(created))
    if skipped:
        print("Skipped (already exists): " + ", ".join(skipped))
    return 0
