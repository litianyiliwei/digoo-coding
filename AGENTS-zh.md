# AGENTS.md — 工具包仓库约定

> 语言：简体中文 ｜ [English](AGENTS.md)

> 状态：APPROVED（v3.0 CLI + 多 Agent 薄插件架构；本仓库是 `digoo-workflow` Python 包与插件源码仓库；业务项目通过全局或项目级安装 `digoo` CLI 与 Agent 插件接入，不再向项目仓库 vendoring 脚本或模板）

## 仓库角色

- 本仓库是 AI 研发流程**工具包源码**（`digoo-workflow` 纯 Python 标准库 CLI + 7 大 AI 编程 Agent 薄插件：Antigravity、Claude Code、Cursor、Qoder、Codex、WorkBuddy、Trae）。
- 只放工具包内容：`pyproject.toml`、`src/digoo_workflow/`（CLI、运行时脚本、`assets/process/`、`assets/templates/`）、`tests/`、`plugins/`、`.claude-plugin/`、`.codex-plugin/`、`process/`（变更日志、升级指南、示例与进行中提案）、`.github/`、`README*.md`、`AGENTS*.md`、`LICENSE`、`.gitattributes`、`.gitignore`、`VERSION`。
- 绝不把项目产物或已退役的 v2 根目录加入本仓库：`docs/product|architecture|adr|project`、`openspec/`、`design/`、`workflow/`、`workflow-state.json`、`toolkit-lock.json`、`prompts/`、根 `scripts/`、根 `templates/` 或业务代码。`_trash/` 是 gitignore 的本地历史（已完成的计划、移除的脚本、任务草稿），不纳入跟踪。
- Agent 流程规则（阶段门禁、模板政策、UI 规则、OpenSpec 约定）位于 `src/digoo_workflow/assets/rules/workflow-rules.md`（中文：`workflow-rules-zh.md`），通过 `digoo plugin install` 安装；而 `digoo init` 仅在项目仓库中创建精简的项目自有 `AGENTS.md` 与 `workflow-state.json`。

## 布局与所有权

- `src/digoo_workflow/` 存放纯 Python 标准库 CLI（`digoo`）、运行时脚本（`src/digoo_workflow/scripts/`）以及打包资产（`src/digoo_workflow/assets/process/` 与 `src/digoo_workflow/assets/templates/`）。
- `plugins/`、`.claude-plugin/` 与 `.codex-plugin/` 存放面向 7 个受支持 AI 编程 Agent 生成的薄插件分发物（`digoo plugin build`）。
- `process/` 存放仓库级发布文档（`TOOLKIT-CHANGELOG.md`、`TOOLKIT-UPGRADE*.md`、`examples/`）与进行中的 `proposals/`。计划对应的工作落地后，把设计文档、实施计划和演练证据移到 `_trash/<YYYY-MM-DD>/process/proposals/`；`.superpowers/sdd/` 下的任务草稿按同样方式归档（`_trash/<YYYY-MM-DD>/superpowers-sdd/`）。
- OpenSpec CLI 生成的第三方文件（`openspec-*` Skills、`opsx` 命令）属于项目仓库，不属于本工具包。

## 检查

任何评审前运行以下全部 4 条验证命令；结果 fail-closed，不得伪造：

```bash
PYTHONPATH=src python -m pytest -q
PYTHONPATH=src python -m digoo_workflow check package
PYTHONPATH=src python -m digoo_workflow plugin build --check
PYTHONPATH=src python -m digoo_workflow check layout --mode toolkit
```

## 生成文件

- `src/digoo_workflow/assets/process/STAGE-IO-OVERVIEW.md`、`plugins/`、`.claude-plugin/` 与 `.codex-plugin/` 为生成物。通过 `python -m digoo_workflow plugin build`（以及契约变更时的 `stage-io-report.py --out ...`）重新生成，禁止手改生成插件产物。
- `VERSION` 只在发布时递增，并同时打 `vX.Y.Z` 标签、写 `process/TOOLKIT-CHANGELOG.md` 条目。

## 发布流程

1. 上述 4 项检查全绿；2. 重新生成生成物并通过一致性校验；3. 更新 `VERSION` 与 `process/TOOLKIT-CHANGELOG.md`；4. 由用户提交并打标签。Agent 从不提交、打标签或发布。
开发者通过 `uv tool install "git+https://github.com/litianyiliwei/digoo-coding.git@v3.0.0"` 全局安装或升级 CLI，并通过 `digoo plugin install --all [--lang en|zh]` 刷新 Agent 插件。

## 项目仓库规则

- 业务项目运行 `digoo init` 创建 `workflow-state.json` 与项目自有 `AGENTS.md`，不再向项目仓库 vendoring `scripts/`、`templates/` 或 `process/`。接入、CI（`uvx --from "git+https://github.com/litianyiliwei/digoo-coding.git@v3.0.0" digoo ci-check`）与 v2 迁移（`digoo migrate-from-vendor`）步骤见 `process/TOOLKIT-UPGRADE-zh.md`。

## Agent 行为边界

- 不自动安装依赖、不提交代码、不在已批准的工具包变更之外改动 CI、不归档、不发布。
- 不替业务/设计/架构负责人批准未决规则。
- 不编辑生成物；绝不把项目产物复制进本仓库。
- 外部工具（HTML 设计稿编写/渲染、可选 Figma MCP、OpenSpec CLI、Superpowers）以实际可访问能力为准；不可读取的链接/字段不视为已审查。
