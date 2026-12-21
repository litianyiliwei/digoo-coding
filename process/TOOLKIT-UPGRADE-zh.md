# 工具包接入、升级与 v2→v3 迁移指南

> 语言：[English](TOOLKIT-UPGRADE.md) ｜ 简体中文（本文）

> 适用于使用 **Digoo Workflow v3** 的**业务项目仓库**。工具包源码仓库自身遵循 [AGENTS-zh.md](../AGENTS-zh.md)。

## 1. 架构总览（v3 CLI + 7 大 Agent 薄插件）

- **工具包 CLI（`digoo-workflow`）**：在开发者本机安装一次（或在 CI 中通过 `uvx` 临时运行），内置 `digoo` CLI、全部 61 个运行时门禁/工作流脚本、阶段边界守卫以及打包模板与流程规范。
- **7 大 Agent 薄插件**：面向 **Antigravity**、**Claude Code**、**Cursor**、**Qoder**、**Codex**、**WorkBuddy**、**Trae** 分发的轻量 Skills、Rules 与 Hook 包装器。
- **业务项目仓库**：**只保留**业务代码、`workflow-state.json`、`AGENTS.md`、`docs/`、`openspec/`、`workflow/` 与可选的 `project-extensions.json`，零 vendored `scripts/`、`templates/`、`process/` 或 `toolkit-lock.json`。

## 2. 安装 `digoo` CLI 与 Agent 插件

### Phase 1 — 从 GitHub 安装（`uv tool`）

```bash
uv tool install "git+https://github.com/litianyiliwei/digoo-coding.git@v3.0.0"
digoo version
```

### 安装薄插件

```bash
# 为全部 7 个受支持 Agent 安装中文插件：
digoo plugin install --all --lang zh
# 或英文插件：
digoo plugin install --all --lang en
# 或仅为单个 Agent 安装（antigravity|claude-code|cursor|qoder|codex|workbuddy|trae）：
digoo plugin install --targets claude-code --lang zh
```

## 3. 初始化新业务项目

```bash
digoo init --project . --lang zh
```

`digoo init` 会生成 `workflow-state.json`、`AGENTS.md`、`openspec/config.yaml` 与 `.gitignore`，不再向项目仓库复制任何工具包运行时文件。

### 项目自有路径（`project-extensions.json`）

在仓库根的 `project-extensions.json` 中声明项目特有的顶层目录或额外 `docs/` 子目录：

```json
{
  "root": ["backend", "frontend", "infra", ".vscode"],
  "paths": ["docs/api"]
}
```

- `digoo check layout --mode project` 接受内置项目根目录、`workflow-state.json` 以及 `project-extensions.json` 中声明的路径。
- 在 Git 工作树中，被 `.gitignore` 忽略的本地产物（`node_modules/`、`.venv/`、`dist/`）会自动跳过。

## 4. CI 集成（零 Vendoring）

无需在业务仓库中提交任何工具包文件，直接在 CI 中运行：

```bash
uvx --from "git+https://github.com/litianyiliwei/digoo-coding.git@v3.0.0" digoo ci-check
```

## 5. 升级 v3 项目

由于工具包文件不再 vendoring 到业务项目，升级只需更新 CLI 与刷新插件：

```bash
# 1. 全局升级 CLI 到新标签：
uv tool install --force "git+https://github.com/litianyiliwei/digoo-coding.git@v3.1.0"

# 2. 刷新已安装的 Agent 插件：
digoo plugin install --all --lang zh
```

在 CI 中同步更新 `uvx --from ... digoo ci-check` 的 `@v3.x.y` 标签。`workflow-state.json` 记录 `toolkit_version`，当本机 CLI 版本不兼容时会 fail-closed 拦截。

## 6. 从旧版 v2 Vendored 项目迁移到 v3

既有 v2 项目（仓库内含 vendored `scripts/`、`templates/`、`process/`、`.claude/`、`prompts/` 与 `toolkit-lock.json`）可执行一键迁移：

```bash
# 先预览变更（不写入磁盘）：
digoo migrate-from-vendor --root . --dry-run

# 执行迁移（要求 Git 工作区干净；workflow-state.json 自动备份至 workflow/state-backups/pre-v3-migrate-<timestamp>.json）：
digoo migrate-from-vendor --root .
```

`digoo migrate-from-vendor` 会自动完成：
1. 校验 Git 工作区干净，将 `workflow-state.json` 备份到 `workflow/state-backups/pre-v3-migrate-<timestamp>.json`，并直接删除未修改的 vendored 文件（`toolkit-lock.json`、`scripts/`、`templates/`、`process/`、`prompts/` 及旧版 `.claude/` 工作流文件；如需回滚可直接通过 Git 恢复）。
2. 清理 `AGENTS.md` / `AGENTS-zh.md` / `.gitignore` 中的旧版 `<!-- toolkit:begin --> ... <!-- toolkit:end -->` 托管块，保留项目自有内容。
3. 为 `workflow-state.json` 写入 v3 `toolkit_version` 字段（保留全部泳道、审批与历史记录）。
4. 校验 `digoo check layout --mode project` 干净通过且无残留 v2 vendored 标记。

## 7. 回滚

- **v3 升级回滚**：使用 `uv tool install --force "git+https://github.com/litianyiliwei/digoo-coding.git@<旧标签>"` 重装旧版并重跑 `digoo plugin install --all`。
- **v2→v3 迁移回滚**：通过 Git 回滚（提交前执行 `git checkout -- .`，提交后执行 `git revert <迁移提交>`）；`workflow-state.json` 亦可从 `workflow/state-backups/pre-v3-migrate-<timestamp>.json` 恢复。
- **工作流状态回滚**：`digoo workflow recover-state --backup workflow/state-backups/<timestamp>.json`。

## 8. 多人协作与治理说明

- 不要提交 `_trash/` 或本地 Agent 缓存；提交 `project-extensions.json` 以保证团队成员的 `digoo check layout --mode project` 一致通过。
- 静态分析（`docs/architecture/quality-gates.json`）与模块包（`docs/architecture/code-layout.json`）保持按需启用，未启用的项目可无痛持续升级。
