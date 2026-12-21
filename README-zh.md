# Digoo Workflow · AI 研发流程工具包（v3）

> 语言：简体中文 ｜ 主文档：[README.md](README.md)

本仓库是 **Digoo Workflow（`digoo-workflow`）** 的源码仓库：一套纯 Python 标准库 CLI 与多 Agent 薄插件架构的 AI 研发流程工具包，面向 **OpenSpec + Superpowers + HTML/Figma UI 设计**。它把项目研发拆成 10 个带审批与确定性门禁的阶段，内置打包模板与契约，并为 **7 大 AI 编程 Agent** 提供薄插件支持：**Antigravity**、**Claude Code**、**Cursor**、**Qoder**、**Codex**、**WorkBuddy**、**Trae**。

业务项目**不再**向仓库内 vendoring 脚本或模板。开发者只需安装一次 `digoo` CLI 与对应 Agent 插件，在业务项目中运行 `digoo init`，即可通过 `digoo` 运行全部流程与门禁。

## 安装与快速开始（业务项目）

### 1. 安装 `digoo` CLI（Phase 1 — GitHub 安装）

```bash
uv tool install "git+https://github.com/litianyiliwei/digoo-coding.git@v3.0.0"
digoo version
```

### 2. 为 AI 编程 Agent 安装薄插件

```bash
# 为全部 7 个受支持 Agent 安装插件（英文或中文）：
digoo plugin install --all --lang zh
# 或英文版：
digoo plugin install --all --lang en
# 或仅为单个 Agent 安装：
digoo plugin install --targets claude-code --lang zh
```

受支持的 Agent：`antigravity`、`claude-code`、`cursor`、`qoder`、`codex`、`workbuddy`、`trae`。

### 3. 初始化项目仓库（或从 v2 迁移）

```bash
# 新项目初始化：
digoo init --project . --lang zh

# 既有 v2 vendored 项目迁移：
digoo migrate-from-vendor --root .
```

### 4. 在 CI 中运行（零 Vendoring）

```bash
uvx --from "git+https://github.com/litianyiliwei/digoo-coding.git@v3.0.0" digoo ci-check
```

## 阶段总览

下表产物均在业务项目仓库中生成；路径相对于项目根目录。对 Agent 说“下一步 / 继续”会触发 `workflow-orchestrator`，通过 `digoo next-step` 与 `digoo workflow` 推进各可运行泳道。

| 阶段 | Skill | 主要产物 |
|---|---|---|
| 01 项目初始化与工具链检查 | `project-bootstrap` | `AGENTS.md`、`workflow-state.json`、`docs/architecture/baseline-status.md`、`docs/project/toolchain-report.md` |
| 02 需求业务梳理 | `requirements-analysis` | `docs/product/` 需求、流程节点表、数据对象、RD 矩阵、业务规则、术语、验收政策、参考调研 |
| 03 项目总体架构设计 | `project-architecture-baseline` | `docs/architecture/` 基线、ADR、基线 Manifest（`ui_mode`：`design-first` / `requirements-direct` / `mixed` / `no-ui` 与统一治理模型）、约束注册表（冻结）、`code-layout.json` |
| 04 提案拆分与路线图 | `proposal-planning` | `docs/product/proposal-roadmap.md`（里程碑对齐提案 + 可选单提案 `UI Mode` 覆盖）、`docs/product/capabilities.csv`、`docs/product/modules.csv` |
| 05 提案级需求分析 | `feature-requirements` | `openspec/changes/<change-id>/` 的 proposal、specs、design、tasks、user-stories（单提案上限 30 AC）、基线影响/绑定 |
| 06 UI/原型设计与需求一致性评审（条件阶段） | `figma-design-review` | 仅在需要视觉/原型设计的范围执行（`design-first` 或 `mixed` 视觉平台）；其余模式用 `--mode requirements-direct` 或 `--mode no-ui` 跳过；产出 `design/figma-audit.md`、`design/evidence/ui-review.md`（6 维需求-UI 一致性核对）、设计产物及可选 `figma-layout.csv` |
| 07 详细设计 | `detailed-design` | `openspec/changes/<change-id>/design.md` 五节、`.../design/test-cases.csv`、`.../design/ui-actions.csv`、OpenAPI、`.../traceability.csv` |
| 08 实现与代码审查 | `implementation-orchestrator` | 源代码、测试、`.../design/evidence/code-review.md`、实现差异与静态/测试证据 |
| 09 独立验证 | `independent-verifier` | `.../design/evidence/independent-verification-report.md` 与 `.json`、Advisory UI 检查 |
| 10 人工验收与归档 | `acceptance-audit` | `.../design/evidence/acceptance.md`、验收记录、OpenSpec archive、基线回写 |

阶段 DAG 定义位于 `src/digoo_workflow/assets/process/WORKFLOW-STAGES.json`；阶段契约位于 `src/digoo_workflow/assets/process/STEP-ARTIFACT-CONTRACTS.json`，在任意项目内均可通过 `digoo doc show <NAME>` 与 `digoo template show <PATH>` 查看。

## 工具包仓库结构与校验

| 路径 | 作用 |
|---|---|
| `pyproject.toml` | 零第三方依赖的 Python 3.10+ 包定义，暴露 `digoo` CLI |
| `src/digoo_workflow/` | CLI 入口、阶段边界守卫（`guard.py`）、插件构建/安装器、v2 迁移器（`migrate.py`）、61 个运行时脚本（`scripts/`）与打包资产（`assets/process/`、`assets/templates/`） |
| `tests/` | v3 单元/集成测试套件 + `tests/legacy/` 下 48 个迁移回归测试 |
| `plugins/`、`.claude-plugin/`、`.codex-plugin/` | 面向 7 大 AI 编程 Agent 自动生成的薄插件分发物 |
| `process/` | 发布日志（`TOOLKIT-CHANGELOG.md`）、接入与升级指南（`TOOLKIT-UPGRADE*.md`）、示例与进行中 `proposals/` |
| `VERSION`、`AGENTS-zh.md` | 发布版本与工具包开发约定 |

使用以下全部 4 条命令校验工具包仓库：

```bash
PYTHONPATH=src python -m pytest -q
PYTHONPATH=src python -m digoo_workflow check package
PYTHONPATH=src python -m digoo_workflow plugin build --check
PYTHONPATH=src python -m digoo_workflow check layout --mode toolkit
```

## 核心规则（业务项目）

1. **产物落盘**：每阶段产物写入契约指定路径，不得只在聊天中输出；结束时按交接报告模板（`digoo template show workflow/step-handoff-report.md`）展示交接报告。
2. **状态纪律**：`workflow-state.json` 只记录门禁通过且审批完成的阶段；草案不得记为完成。
3. **模板治理**：正式产物遵循 `digoo doc show TEMPLATE-POLICY` 与 `OUTPUT-TEMPLATE-MATRIX.csv`；未知项写 `PENDING` 并说明责任人与阻塞条件，不适用项写 `N/A` 及理由，不得删除模板字段。
4. **基线优先**：功能 Change 开始前必须读取冻结基线并生成 `design/baseline-impact.md` 与 `design/baseline-binding.json`；实施期间不得直接修改冻结基线。
5. **UI 策略与分层检查**：阶段 03 冻结项目 `ui_mode`（`design-first` / `requirements-direct` / `mixed` / `no-ui`，支持单提案覆盖）。统一治理模型下，只要存在前端页面，行为门禁（`ui-actions.csv`、`check-ui-actions`、`check-ui-wiring`、`test-cases.csv` 页面覆盖、阶段 10 `## UI acceptance`）全部保持硬门禁；视觉像素/Token 检查收口到阶段 09 作为非硬门禁（`advisory_ui_checks`）输出参考报告。全流程不使用截图作为证据。
6. **OpenSpec**：标准 artifact 为 `proposal.md`、`specs/<capability>/spec.md`、`design.md`、`tasks.md`（`- [ ]` / `- [x]`）；归档前必须人工批准。
7. **Agent 边界**：不自动安装依赖、不提交代码、不改 CI、不归档、不发布，不替业务/设计/架构负责人批准未决规则。

## 进一步阅读

- [AGENTS-zh.md](AGENTS-zh.md) — 工具包仓库约定与检查命令
- [process/TOOLKIT-UPGRADE-zh.md](process/TOOLKIT-UPGRADE-zh.md) — v3 接入、插件安装、CI 集成与 v2 迁移指南
- [process/TOOLKIT-CHANGELOG.md](process/TOOLKIT-CHANGELOG.md) — 发布说明
- 打包流程规范（通过 `digoo doc list` / `digoo doc show <NAME>` 查看）：`PROCESS-MAP`、`STAGE-IO-OVERVIEW`、`P0-RUNTIME-GOVERNANCE`、`BASELINE-FEATURE-INTERACTION`、`TEMPLATE-POLICY`、`STEP-ARTIFACT-CONTRACTS`、`QUESTION-COVERAGE-CHECKLIST`

> 说明：本文件是 [README.md](README.md) 的简体中文版本，两者同步维护；如有差异以 `README.md` 为准。

## 许可证

Copyright (c) 2026 litianyiliwei。本项目基于 [MIT 许可证](LICENSE) 授权。
