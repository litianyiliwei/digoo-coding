# 阶段输入输出总览

> 语言：简体中文 ｜ [English](STAGE-IO-OVERVIEW.md)

> 状态：DERIVED（依据权威契约 `STAGE-IO-OVERVIEW.md` 同步整理，请勿脱离契约手工改动语义）
> Change ID：N/A（项目级流程总览）
> 来源基线：`process/STEP-ARTIFACT-CONTRACTS.json`（输入/输出/审批/门禁）、`process/WORKFLOW-STAGES.json`（依赖 DAG）
> 关联需求/AC：N/A（流程文档）
> 生成版本：`src-sha256:0884d7d9aa7c`

> 本文件只汇总阶段交接面。字段级产物模板见 `process/OUTPUT-TEMPLATE-MATRIX.csv`；流程入口见 `digoo next-step` 与 `workflow-orchestrator` Skill。
> 本文件是英文主文件 [STAGE-IO-OVERVIEW.md](STAGE-IO-OVERVIEW.md) 的中文译本；修改契约后请先运行 `digoo stage-io-report --out src/digoo_workflow/assets/process/STAGE-IO-OVERVIEW.md` 重新生成英文主文件，再同步更新本译本。

共 11 个契约阶段：10 个 DAG 阶段 + 00 下一步编排（非 DAG 阶段）。

## 阶段分组

| 分组 | 阶段链路 | 说明 |
|---|---|---|
| 项目基线链 | 00 → 01 → 02 → 03 → 04 | 初始化 → 需求业务梳理 → 总体架构/基线冻结 → 路线图 |
| 提案交付链 | 04 → 05 → 06 → 07 → 08 → 09 → 10 | 提案需求 → UI 设计/评审（条件） → 详细设计（含接口/测试） → 实现 → 统一独立审查与验证 → 验收 |

## 总览

> 总览按**统一治理（`unified`）**默认精简集展示：核心产物列在“输出”，合并前的拆分/可选产物（opt-in）见“逐阶段明细”。
> “精简输入”列为每阶段默认读取组；完整审计集与按需输入见逐阶段明细。

| 阶段 | 名称 | 范围 | Skill | 依赖（DAG） | 精简输入（默认读取） | 核心输出（默认） | 按需输入 |
|---|---|---|---|---|---|---|---|
| 00 | 下一步编排 | 项目级与功能级通用 | `workflow-orchestrator` | N/A（编排入口，不属于 DAG） | `workflow-state.json`（或 `workflow/state/`）<br>`process/PROCESS-MAP.md`<br>`process/STEP-ARTIFACT-CONTRACTS.json`<br>`process/WORKFLOW-STAGES.json`<br>`process/BASELINE-FEATURE-INTERACTION.md`<br>`process/OUTPUT-TEMPLATE-MATRIX.csv`<br>真实产物与审批记录<br>OpenSpec CLI 当前状态（如已初始化） | 下一阶段判定报告（对话展示；不强制落盘）<br>workflow-state（仅在真实状态变化时更新） | N/A |
| 01 | 项目初始化与工具链检查 | 项目级 | `project-bootstrap` | 无（流程起点） | 用户提供的项目目标与仓库位置<br>仓库现有目录/配置/`AGENTS.md`（若存在） | `AGENTS.md`（仅项目自有段落）<br>`workflow-state.json`（或分泳道状态）<br>`docs/project/toolchain-report.md`（真实版本/退出码或 N/A + 理由） | N/A |
| 02 | 需求业务梳理 | 项目级 | `requirements-analysis` | `01-project-bootstrap` | 用户提供的访谈/业务/旧系统资料与目标/角色/约束/成功标准<br>阶段 02 Discovery 与输出规则（通过 `digoo agent-context --stage 02` 获取）<br>`docs/product/BASELINE-BRIEF.md`（存在时）<br>`docs/product/open-questions.md`（开放问题及相关已确认项）<br>既有需求/流程/数据/规则/角色/术语/验收材料（仅按命中 ID/章节）<br>用户指定的参考产品或官方来源（opt-in）<br>`change-sizing.md` 与 `id-conventions.md` 相关规则（存在时） | `docs/product/BASELINE-BRIEF.md`（≤60 行常驻摘要，供 03–05 使用）<br>`docs/product/requirements.md`（合并版：Target Platforms、FLOW/NODE、BR、NFR 与关键决策）<br>`docs/product/domain-model.csv`（业务数据对象目录与访问角色）<br>`docs/product/open-questions.md`（仅追加） | 6 项（见明细） |
| 03 | 项目总体架构设计 | 项目级 | `project-architecture-baseline` | `02-requirements-analysis` | `docs/product/BASELINE-BRIEF.md`（先读，约 1 页）<br>`docs/product/requirements.md`（合并版）或命中的 FLOW/NODE/DO/BR 行<br>`docs/product/open-questions.md`（仅相关项）<br>`docs/project/toolchain-report.md`（工具链/测试命令）<br>现有系统代码库地址/第三方接口清单（用户提供） | `docs/architecture/architecture.md`（合并版：系统上下文、领域边界、容器部署、数据流转、逻辑 ERD）<br>`docs/architecture/technology-decisions.md`（已确认技术栈、`LEGACY-*`/`EXT-*` 或 N/A/NONE + 理由）<br>`docs/architecture/conventions.md`（合并版：API 约定、前端约定 [`no-ui` 可省略]、测试策略）<br>`docs/architecture/code-layout.json`（`footprint` \| `module-packages` \| `none`、roots、集成/冻结路径）<br>`docs/architecture/baseline-manifest.json`（冻结域哈希、`governance_profile=unified`、`ui_mode` 及可选 `ui_platform_modes`）<br>`docs/architecture/quality-gates.json`（条件：采用静态分析/测试栈时） | 15 项（见明细） |
| 04 | 提案拆分、依赖排序与路线图 | 项目级到功能级 | `proposal-planning` | `03-project-architecture-baseline` | `docs/product/BASELINE-BRIEF.md`<br>`docs/architecture/architecture.md`（合并版）或命中的 FLOW/NODE/DO/BR 行<br>`docs/product/open-questions.md`（仅相关项） | `docs/product/proposal-roadmap.md`（Milestone 级 Change、无环依赖 DAG、Target Platforms、可选 UI Mode 覆写） | 10 项（见明细） |
| 05 | 提案级需求分析 | 单个功能 Change | `feature-requirements` | `04-proposal-planning` | `docs/product/BASELINE-BRIEF.md`<br>`docs/product/proposal-roadmap.md`（当前行）<br>自动提取的 FLOW/NODE/DO/BR/ROLE 行（来自 `digoo agent-context`）<br>`openspec/specs/**`（仅相关 capability）<br>`docs/product/open-questions.md`（仅相关项） | `openspec/changes/<change-id>/proposal.md`（范围、`## Target Platforms`、可选 `- UI mode:` 覆写）<br>`openspec/changes/<change-id>/specs/<capability>/spec.md`（规范行为与 Scenarios 单一真源）<br>`openspec/changes/<change-id>/tasks.md`（初步分批任务；08 更新勾选状态）<br>`openspec/changes/<change-id>/design/user-stories.md`（引用 spec Scenarios 的 US/AC 索引 + `## Acceptance Walkthrough`）<br>`openspec/changes/<change-id>/design/baseline-impact.md`（精简 `CHANGE_ONLY + COMPATIBLE` 卡片）<br>`openspec/changes/<change-id>/design/baseline-binding.json`（冻结基线快照；零 active 约束时自动通过） | 14 项（见明细） |
| 06 | UI/原型设计与需求-UI 一致性评审（条件） | 单个功能 Change | `figma-design-review` | `05-feature-requirements` | 当前 Change 的 `proposal`/`specs`/`user-stories`（含目标平台）<br>`docs/architecture/conventions.md`（Visual Conventions）或 `frontend-conventions.md` + `technology-decisions.md`<br>`docs/product/BASELINE-BRIEF.md`<br>自动提取的 FLOW/NODE/DO/BR/ROLE/PAGE 行<br>`docs/product/open-questions.md`（仅页面相关）<br>设计工具/Skill 产出的 UI/原型产物（HTML、Figma、Pencil、MasterGo、Axure、原型链接/文件） | `openspec/changes/<change-id>/design/figma-audit.md`（单文件 UI/原型契约：设计来源、冻结 `PAGE-00N` 平台索引、需求覆盖矩阵、内联 **6 维需求-UI 一致性核对** 与 `UI-DIFF-###`、用户 UI 评审签收）<br>设计工具或设计 Skill 产出的 UI/原型产物 | 12 项（见明细） |
| 07 | 详细设计、接口与测试设计 | 单个功能 Change | `detailed-design` | `06-figma-design-review` | `openspec/changes/<change-id>/proposal.md`、`specs/<capability>/spec.md`、`design/user-stories.md`<br>现有功能代码地址/第三方接口清单（用户提供）<br>视觉设计启用时：`design/figma-audit.md` 及设计产物（`figma-layout.csv` 可选；`requirements-direct` 与 `no-ui` 豁免）<br>`docs/architecture/conventions.md` + `technology-decisions.md`（或拆分版约定）<br>`docs/product/BASELINE-BRIEF.md` 及自动提取的 FLOW/NODE/DO/BR/ROLE/PAGE 行 | `openspec/changes/<change-id>/design.md`（统一 5 节设计 + `### Implementation Slice` + DDL/seed + Field Inventory）<br>`openspec/changes/<change-id>/api/openapi.yaml`（条件：2xx JSON 字段级 schema，或 `x-api-scope: none`）<br>`openspec/changes/<change-id>/design/ui-actions.csv`（条件：所有前端 UI 模式强制；精简 12 列控件 + 生命周期）<br>`openspec/changes/<change-id>/design/test-cases.csv`（覆盖 AC/PAGE/operationId 的 `TEST-xxx` 矩阵 + Edit→Reload Round-Trip）<br>`openspec/changes/<change-id>/design/baseline-impact.md`（07 设计复核结论）<br>`openspec/changes/<change-id>/design/baseline-binding.json`（存在 active 约束时的 07 设计证据） | 17 项（见明细） |
| 08 | 实现、TDD 与 Builder 验证 | 单个功能 Change | `implementation-orchestrator` | `07-detailed-design` | `tasks.md` 与 `design.md` 当前激活段落（按栈/切片加载）<br>`design/context-manifest.json` 的 `read_set`（`digoo code-context --stack <root>`）<br>当前栈契约：`api/openapi.yaml`、`design/test-cases.csv`（存在时附可选 CSV）<br>涉及前端 UI 时：`design/ui-actions.csv`（必读）及 `design-first`/`design-prototype-reuse` 页面的 `figma-audit.md` / 可选原型参考 | 实际源码、迁移、幂等数据库初始化脚本与配置<br>自动化测试代码与运行结果<br>`tasks.md`（08 更新勾选状态；可变）<br>`design/evidence/implementation-base.json`（入口快照）<br>`design/evidence/implementation-diff.json`（diff 指纹与变更路径）<br>`design/evidence/test-execution-check.json`（受影响栈 `TEST-xxx` 闭合）<br>`design/evidence/ui-wiring-check.json`（条件：所有前端 UI 模式）<br>`design/evidence/backend-wiring-check.json`（条件：存在 HTTP API）<br>`design/evidence/field-consistency-check.json`（条件：存在 HTTP API 或 DB schema）<br>`design/evidence/smoke-check.json`（条件：配置了 smoke 命令）<br>`design/evidence/static-analysis.json` 与 `static-analysis-logs/`（条件：启用 `quality-gates.json`）<br>`design/context-manifest.json`（`strategy != none` 时生成的检索闭包） | 16 项（见明细） |
| 09 | 统一独立代码审查与验证 | 功能级 | `independent-verifier` | `08-implementation-orchestrator` | 实现代码 diff 与 `design/evidence/implementation-diff.json`<br>当前 Change 的 `specs`、`design/user-stories.md`（AC）、`design/test-cases.csv`、`design.md`<br>适用时：`api/openapi.yaml`（及可选关联表）<br>涉及前端 UI 时：`design/ui-actions.csv`（HARD）+ 可选 `figma-layout.csv` / `figma-audit.md`（非阻断视觉参考）<br>统一评审清单：`independent-verifier/references/code-review-checklist.md` | `design/evidence/code-review.md`（统一独立 Reviewer/Verifier ≠ Builder）<br>`design/evidence/independent-verification-report.md`（由 `digoo gen verification-bundle` 自动渲染）<br>`design/evidence/independent-verification.json`（由 `digoo gen verification-bundle` 自动聚合）<br>`design/evidence/independent-test-execution-check.json`（独立重跑）<br>`design/evidence/independent-ui-wiring-check.json`（条件：前端 UI，或按 `diff_sha256` 复用）<br>`design/evidence/static-analysis-independent.json`（条件：质量门禁，或按 `diff_sha256` 复用） | 13 项（见明细） |
| 10 | 人工验收、归档与基线回写 | 单个功能 Change | `acceptance-audit` | `09-independent-verification` | `independent-verification-report.md` 与 `independent-verification.json`<br>当前 Change 的 `design/user-stories.md`（`## Acceptance Walkthrough` 与 AC）和 `specs`<br>运行中的验收环境入口（URL/路由） | `design/evidence/acceptance.md`（由 `digoo gen acceptance` 自动渲染）<br>OpenSpec archive 结果及更新后的主规格（仅明确批准后） | 19 项（见明细） |

## 逐阶段明细

### 00 下一步编排

- 范围：项目级与功能级通用
- Skill：`workflow-orchestrator`
- 依赖（DAG）：N/A（编排入口，不属于 DAG 阶段）
- **核心输出**：下一阶段判定报告（对话展示）；`workflow-state.json`（或分泳道状态，仅真实状态变化时更新）
- **输出消费者**：`workflow-state.json` → `SYSTEM`
- **审批与门禁**：不得越过 `pending_approvals`、`blocked_items`、缺失输入或失败门禁；核验真实文件/审批/CLI，只选择一个阶段。

---

### 01 项目初始化与工具链检查

- 范围：项目级
- Skill：`project-bootstrap`
- 依赖（DAG）：无（流程起点）
- **精简/全量输入**：用户提供的项目目标与仓库位置；仓库现有目录/配置/`AGENTS.md`（若存在）
- **核心输出**：
  - `AGENTS.md`（仅项目自有段落）
  - `workflow-state.json`（或 `workflow/state/` 分泳道状态）
  - `docs/project/toolchain-report.md`（真实版本/退出码或 N/A + 理由）
- **可选输出（opt-in）**：`docs/architecture/baseline-status.md`（DRAFT 登记）
- **输出消费者**：`AGENTS.md` → ALL；`workflow-state.json` → SYSTEM；`toolchain-report.md` → 03
- **审批与门禁**：覆盖/修改既有 `AGENTS.md` 或配置前需批准；`digoo check stage --step 01`（含 `digoo check package`、`digoo check toolchain --strict`）。

---

### 02 需求业务梳理

- 范围：项目级
- Skill：`requirements-analysis`
- 依赖（DAG）：`01-project-bootstrap`
- **精简输入（建议预算 7/8）**：访谈/业务/旧系统资料与项目目标/角色/约束；阶段 02 规则（`digoo agent-context --stage 02`）；`BASELINE-BRIEF.md` 与 `open-questions.md`（存在时）；命中 ID 的既有产物；用户指定的参考产品/官方来源（opt-in）；`change-sizing.md` 与 `id-conventions.md`（存在时）
- **按需输入（6 项）**：完整既有 `docs/product/*`（冲突或全面重审时）；`reference-research.md`；`openspec list --specs` 相关规格；`toolchain-report.md`；受约束的 `docs/architecture/*` / `docs/adr/*`；用户指定的法规/旧系统材料
- **核心输出**：
  - `docs/product/BASELINE-BRIEF.md`（≤60 行常驻摘要）
  - `docs/product/requirements.md`（合并版：Target Platforms、FLOW/NODE、BR、NFR 与关键决策）
  - `docs/product/domain-model.csv`（业务数据对象目录与访问角色）
  - `docs/product/open-questions.md`（仅追加）
- **可选/旧版拆分输出（opt-in，15 项）**：`requirements-analysis.md`、`workflows.md`、`data-objects.csv`、`business-rules.md`、`rd-matrix.csv`、`glossary.md`、`acceptance-policy.md`、`role-permission-matrix.csv`、`change-sizing.md`、`decisions.md`、`assumptions.md`、`lessons.md`、`id-conventions.md`、`BASELINE-INDEX.md`（`digoo gen baseline-index`）、`reference-research.md`
- **输出消费者**：`BASELINE-BRIEF.md` → 03–08、10；`requirements.md` / `domain-model.csv` → 03–07；`open-questions.md` → 03–10
- **审批与门禁**：业务/产品负责人确认流程、节点数据对象/角色与 Target Platforms；`digoo check stage --step 02`（`check requirements --strict`；若存在对应可选文件则校验 `BASELINE-INDEX.md` 与 `reference-research.md --strict`）。

---

### 03 项目总体架构设计

- 范围：项目级
- Skill：`project-architecture-baseline`
- 依赖（DAG）：`02-requirements-analysis`
- **精简输入（建议预算 5/8）**：`BASELINE-BRIEF.md`、`requirements.md`（或命中 ID 行）、`open-questions.md`（相关项）、`toolchain-report.md`、现有代码库地址/第三方接口清单
- **按需输入（15 项）**：`reference-research.md`、`domain-model.csv`、旧版拆分 `docs/product/*`、`docs/adr/*`
- **核心输出**：
  - `docs/architecture/architecture.md`（合并版：系统上下文、领域边界、容器、数据流转、逻辑 ERD）
  - `docs/architecture/technology-decisions.md`（已确认技术栈、`LEGACY-*`/`EXT-*` 或 N/A/NONE + 理由）
  - `docs/architecture/conventions.md`（合并版：API 约定、前端约定 [`no-ui` 可省略]、测试策略）
  - `docs/architecture/code-layout.json`（`footprint` \| `module-packages` \| `none`）
  - `docs/architecture/baseline-manifest.json`（冻结域哈希、`governance_profile=unified`、`ui_mode` 与可选 `ui_platform_modes`）
  - `docs/architecture/quality-gates.json`（条件：采用静态分析/测试栈时）
- **可选/旧版拆分输出（opt-in，12 项）**：`system-context.md`、`domain-boundaries.md`、`containers-and-deployment.md`、`data-flows.md`、`logical-erd.md`、`api-conventions.md`、`frontend-conventions.md`、`test-strategy.md`、`constraint-registry.json`（有 `LEGACY-*`/`EXT-*` 或自定义约束时必选）、`baseline-status.md`（`digoo baseline render-status`）、`docs/adr/README.md`、`docs/project/baseline-audit-report.md`
- **输出消费者**：`architecture.md`/`conventions.md` → 04–08；`technology-decisions.md` → 06–08；`code-layout.json` → 04、05、07–09；`baseline-manifest.json` → 04、05；`quality-gates.json` → 05、07–10
- **审批与门禁**：显式向用户确认技术栈与 `ui_mode`（`digoo workflow set-ui-mode`）；`digoo check stage --step 03`（`check required-files --strict`、`check architecture-baseline --strict`、条件 `check quality-gates --strict`、`digoo baseline audit [--require-frozen]`）；批准后先执行 `digoo baseline freeze --promote-drafts` 再推进。

---

### 04 提案拆分、依赖排序与路线图

- 范围：项目级到功能级
- Skill：`proposal-planning`
- 依赖（DAG）：`03-project-architecture-baseline`
- **精简输入（建议预算 3/8）**：`BASELINE-BRIEF.md`、`architecture.md`（或命中 ID 行）、`open-questions.md`（相关项）
- **按需输入（10 项）**：`change-sizing.md`、`reference-research.md`、产品基线文档、`docs/adr/*`
- **核心输出**：`docs/product/proposal-roadmap.md`（Milestone 级 Change、无环依赖 DAG、Target Platforms、可选 UI Mode 覆写）
- **可选输出（opt-in，仅 `strategy=module-packages`）**：`docs/product/capabilities.csv`、`docs/product/modules.csv`
- **输出消费者**：`proposal-roadmap.md` → 05
- **审批与门禁**：产品与技术负责人批准路线图及首个 Change；`digoo check stage --step 04`（`check roadmap --strict`；`module-packages` 模式下加跑 `capabilities`/`modules`）。

---

### 05 提案级需求分析

- 范围：单个功能 Change
- Skill：`feature-requirements`
- 依赖（DAG）：`04-proposal-planning`
- **精简输入（建议预算 5/8）**：`BASELINE-BRIEF.md`、`proposal-roadmap.md`（当前行）、`digoo agent-context` 自动提取的 FLOW/NODE/DO/BR/ROLE 行、`openspec/specs/**`（相关 capability）、`open-questions.md`（相关项）
- **按需输入（14 项）**：`change-sizing.md`、`id-conventions.md`、`reference-research.md`、产品基线文档、`docs/adr/*`
- **核心输出**：
  - `openspec/changes/<change-id>/proposal.md`
  - `openspec/changes/<change-id>/specs/<capability>/spec.md`
  - `openspec/changes/<change-id>/tasks.md`
  - `openspec/changes/<change-id>/design/user-stories.md`
  - `openspec/changes/<change-id>/design/baseline-impact.md`
  - `openspec/changes/<change-id>/design/baseline-binding.json`
- **可选输出（opt-in）**：`docs/product/capabilities.csv`、`docs/product/modules.csv`（仅 `module-packages`）；`docs/product/proposal-roadmap.md`（迟到提案追加 Roadmap Amendments 行）
- **输出消费者**：`proposal.md` → 06、07、09；`specs` / `user-stories.md` / `baseline-impact.md` / `baseline-binding.json` → 06–10；`tasks.md` → 07–09
- **审批与门禁**：产品负责人批准 US/AC，技术负责人确认范围与基线影响；`digoo check stage --step 05 --change-id <id>`（`check requirements --change --strict`、`openspec validate --strict`、`check baseline-impact`、`digoo baseline check-change --phase requirement`）。

---

### 06 UI/原型设计与需求-UI 一致性评审（条件）

- 范围：单个功能 Change
- Skill：`figma-design-review`
- 依赖（DAG）：`05-feature-requirements`
- **条件跳过**：当 `ui_mode` 为 `no-ui`、`requirements-direct` 或纯直出 `mixed` 时，05→07 `transition` 自动跳过阶段 06 并生成审计证据（亦支持手动 `digoo workflow skip-stage`）。
- **精简输入（建议预算 6/8）**：当前 Change 的 `proposal`/`specs`/`user-stories`、`conventions.md`（Visual Conventions）、`BASELINE-BRIEF.md`、命中 ID 行、`open-questions.md`（页面相关）、设计工具/Skill 产出的 UI/原型产物
- **按需输入（12 项）**：`id-conventions.md`、`reference-research.md`、旧版拆分产品/架构文档、`docs/adr/*`
- **核心输出**：
  - `openspec/changes/<change-id>/design/figma-audit.md`（单文件 UI/原型契约：来源、冻结 `PAGE-00N`、双向需求覆盖矩阵、内联 **6 维需求-UI 一致性核对** & `UI-DIFF-###`、用户 UI 评审签收）
  - 设计工具/Skill 产出的 UI/原型产物（HTML、Figma、Pencil、MasterGo、Axure、原型链接/文件）
- **可选输出（opt-in，6 项）**：`design/evidence/ui-review.md`、`workflow/evidence/<change-id>/06-figma-ui-review.md`、`design/ui-html/`、`design/figma-code/`、`design/figma-layout.csv`、`design/figma-assets/README.md`
- **输出消费者**：`figma-audit.md` → 07–10
- **审批与门禁**：用户确认 `UI review status: APPROVED`（或 `APPROVED_WITH_DIFFS`）；`digoo check stage --step 06 --change-id <id>`（`check figma-audit --strict --require-framework`）。

---

### 07 详细设计、接口与测试设计

- 范围：单个功能 Change
- Skill：`detailed-design`
- 依赖（DAG）：`06-figma-design-review`
- **精简输入（建议预算 5/8）**：`proposal.md`/`specs`/`user-stories.md`、现有代码位置/第三方接口清单、视觉设计启用时的 `figma-audit.md` 与设计产物、`conventions.md` + `technology-decisions.md`、`BASELINE-BRIEF.md` 与自动提取 ID 行
- **按需输入（17 项）**：`id-conventions.md`、`figma-code/`、拆分版产品/架构文档、`docs/adr/*`、`reference-research.md`
- **核心输出**：
  - `openspec/changes/<change-id>/design.md`（统一 5 节 + `### Implementation Slice` + DDL/seed + Field Inventory）
  - `openspec/changes/<change-id>/api/openapi.yaml`（条件：2xx JSON 字段级 schema 或 `x-api-scope: none`）
  - `openspec/changes/<change-id>/design/ui-actions.csv`（条件：所有前端 UI 模式强制）
  - `openspec/changes/<change-id>/design/test-cases.csv`
  - `openspec/changes/<change-id>/design/baseline-impact.md`（07 设计复核结论）
  - `openspec/changes/<change-id>/design/baseline-binding.json`（07 设计证据）
- **可选输出（opt-in，6 项）**：`design/figma-layout.csv`、`design/api-io-mapping.csv`、`design/io-catalog.csv`、`design/interface-catalog.csv`、`design/static-waivers.json`、`traceability.csv`（`digoo gen traceability`）
- **输出消费者**：`design.md` / `test-cases.csv` / `baseline-impact.md` / `baseline-binding.json` → 08–10；`api/openapi.yaml` / `ui-actions.csv` → 08、09
- **审批与门禁**：技术负责人确认设计、接口与测试方案；`digoo check stage --step 07 --change-id <id>`（`design-sections`、`test-cases`、`ui-actions`、`openapi-schema`、`field-consistency-design`、`baseline-impact --strict`、`baseline-binding --phase design`、`change-footprint --declaration-only` 及按需可选检查）。

---

### 08 实现、TDD 与 Builder 验证

- 范围：单个功能 Change
- Skill：`implementation-orchestrator`
- 依赖（DAG）：`07-detailed-design`
- **精简输入（建议预算 4/8）**：`tasks.md` 与 `design.md` 激活段、`design/context-manifest.json`（`digoo code-context --stack <root>`）、当前栈契约（`openapi.yaml` / `test-cases.csv`）、涉及前端 UI 时的 `ui-actions.csv` 及 `design-first`/`design-prototype-reuse` 原型参考
- **按需输入（16 项）**：`specs/`、`user-stories.md`、`figma-audit.md`、`ui-html/`、`BASELINE-BRIEF.md`、`open-questions.md`、`acceptance-policy.md`、架构文档、`docs/adr/*`
- **核心输出**：实际源码/迁移/幂等初始化 SQL/配置、自动化测试与运行结果、`tasks.md`（可变），以及 `design/evidence/` 下的 `implementation-base.json`、`implementation-diff.json`、`test-execution-check.json`、`ui-wiring-check.json`（UI 条件）、`backend-wiring-check.json`（API 条件）、`field-consistency-check.json`（API/DB 条件）、`smoke-check.json`（smoke 条件）、`static-analysis.json` + `static-analysis-logs/`（质量门禁条件）、`context-manifest.json`（`strategy != none`）
- **可选输出（opt-in，5 项）**：`figma-layout-check.json`、`layout-mock-routes.json`、`footprint-delta.json`、`<module_path>/MODULE.md`、基线变更请求/ADR 草案
- **审批与门禁**：先执行 `digoo stage08-init <id>`（已去重，不再二次调用 `baseline-governance`）；收尾运行 `digoo workflow finish-stage --step 08-implementation-orchestrator --change-id <id>`（执行 `verify-before-completion`、`baseline check-change --phase implementation`、`check change-footprint`）；08→09 transition 强制校验 `--verify`；视觉布局/token 检查统一移至阶段 09 作为非阻断 advisory。

---

### 09 统一独立代码审查与验证

- 范围：功能级（**必须在与 Builder 独立的只读会话中执行**）
- Skill：`independent-verifier`
- 依赖（DAG）：`08-implementation-orchestrator`
- **精简输入（建议预算 5/8）**：实现 diff 与 `implementation-diff.json`、当前 Change 的 `specs`/`user-stories.md`/`test-cases.csv`/`design.md`、适用时的 `api/openapi.yaml`、涉及前端 UI 时的 `ui-actions.csv`（HARD）及可选 `figma-layout.csv`/`figma-audit.md`、统一审查清单 `code-review-checklist.md`
- **按需输入（13 项）**：`proposal.md`、`tasks.md`、`static-analysis-logs/`、`ui-html/`、`figma-code/`、`BASELINE-BRIEF.md`、注册表/架构/`docs/adr/*`/`open-questions.md`/`acceptance-policy.md`
- **核心输出**：
  - `design/evidence/code-review.md`（统一独立 Reviewer/Verifier ≠ Builder）
  - `design/evidence/independent-verification-report.md`（`digoo gen verification-bundle` 自动渲染）
  - `design/evidence/independent-verification.json`（`digoo gen verification-bundle` 自动聚合）
  - `design/evidence/independent-test-execution-check.json`（独立重跑）
  - `design/evidence/independent-ui-wiring-check.json`（条件：前端 UI，或按 `diff_sha256` 复用）
  - `design/evidence/static-analysis-independent.json`（条件：质量门禁，或按 `diff_sha256` 复用）
- **可选输出（opt-in，2 项）**：`independent-figma-layout-check.json`、`design-tokens-check.json`（均为非阻断视觉参考检查）
- **输出消费者**：`code-review.md` / `independent-verification-report.md` / `independent-verification.json` / `static-analysis-independent.json` → 10
- **审批与门禁**：`digoo workflow finish-stage --step 09-independent-verification --change-id <id>`（内部跑 `digoo check stage --step 09`：footprint `--verify`、`check code-review --strict`、`check independent-verification`、`check output-context` 与可选视觉 advisory）；`workflow.py` 同时认可直接 `check-independent-verification.py` 与日志中已通过 `independent-verification` 子项的 Stage 09 `check-stage` 记录。

---

### 10 人工验收、归档与基线回写

- 范围：单个功能 Change
- Skill：`acceptance-audit`
- 依赖（DAG）：`09-independent-verification`
- **精简输入（建议预算 3/8）**：`independent-verification-report.md` 与 `independent-verification.json`、`design/user-stories.md`（`## Acceptance Walkthrough` 与 AC）和 `specs`、运行中的验收环境入口（URL/路由）
- **按需输入（19 项）**：`design.md`、`traceability.csv`、`code-review.md`、`figma-audit.md`、`figma-layout.csv`、`figma-code/`、`test-cases.csv`、`interface-catalog.csv`、`docs/adr/*`、`docs/product/*`
- **核心输出**：`design/evidence/acceptance.md`（`digoo gen acceptance` 自动渲染）；OpenSpec archive 结果与更新后的主规格（仅明确批准后）
- **可选输出（opt-in，3 项）**：`capabilities.csv` / `modules.csv` 回写（`strategy=module-packages`）；`lessons.md` / `decisions.md` / `assumptions.md` 跨功能共享回写
- **输出消费者**：`acceptance.md` → `evidence-only`
- **审批与门禁**：产品负责人明确批准后方可 archive（禁止 `-y`）；`digoo check stage --step 10 --change-id <id>`（`check acceptance`、`digoo baseline check-change --phase acceptance`、`openspec validate`、`check output-context`）。

---
