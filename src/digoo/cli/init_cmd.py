"""Clean v4 project initializer (native split-state + Canonical IR skeleton + project AGENTS.md)."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from digoo.storage import state_store

_AGENTS_EN = """# AGENTS.md

> Project-owned conventions. Workflow rules, 8 focused role skills, MCP tools (`digoo mcp`), and stage-boundary guards (`digoo guard`) are provided by `digoo-workflow-v4`.

## Project Goal

Describe your project scope, primary users, and target platforms here during Stage 01 (`01-bootstrap`).

## Workflow Entry

- Run `digoo next-step` (or MCP `digoo_next_step`) to determine the single safe next stage.
- Run `digoo context --stage <NN> [--change-id <id>]` to load lean stage contracts and IR slices.
- Never edit `.digoo/state/**`, `.digoo/events/**`, or `.digoo/evidence/**` manually.
"""

_AGENTS_ZH = """# AGENTS.md

> 本文件归属业务项目自身。工作流规则、8 个聚焦角色 Skill、MCP 工具（`digoo mcp`）与阶段写守卫（`digoo guard`）由 `digoo-workflow-v4` 提供。

## 项目目标

请在阶段 01（`01-bootstrap`）填写项目范围、核心用户与目标平台。

## 流程入口

- 运行 `digoo next-step`（或 MCP `digoo_next_step`）确定唯一安全阶段。
- 运行 `digoo context --stage <NN> [--change-id <id>]` 加载极简上下文与 IR 切片。
- 禁止手动编辑 `.digoo/state/**`、`.digoo/events/**` 与 `.digoo/evidence/**`。
"""

_GITIGNORE = """.digoo/state/.locks/
*.tmp
"""


def init_project(
    project_dir: Path,
    *,
    project_name: str = "PENDING",
    track: str = "full",
    lang: str = "en",
    approval_policy: str | None = None,
) -> dict[str, Any]:
    root = Path(project_dir).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    created: list[str] = []
    skipped: list[str] = []

    if state_store.has_state(root):
        skipped.append(".digoo/state/project.json")
    else:
        state_store.init_project_state(
            root, project_name=project_name, track=track, approval_policy=approval_policy
        )
        created.append(".digoo/state/project.json")

    agents_path = root / "AGENTS.md"
    if agents_path.exists():
        skipped.append("AGENTS.md")
    else:
        agents_path.write_text(_AGENTS_ZH if lang == "zh" else _AGENTS_EN, encoding="utf-8")
        created.append("AGENTS.md")

    gi_path = root / ".gitignore"
    if gi_path.exists():
        skipped.append(".gitignore")
    else:
        gi_path.write_text(_GITIGNORE, encoding="utf-8")
        created.append(".gitignore")

    return {"root": str(root), "track": track, "created": created, "skipped": skipped}
