# 每一步的输入、输出与交接契约

> 语言：简体中文 ｜ [English](STEP-ARTIFACT-CONTRACTS.md)

> 本文件是工作流交接的权威索引；机器可读版本为 `process/STEP-ARTIFACT-CONTRACTS.json`。文件路径按模板包约定，实际项目可在初始化时配置，但不得静默改变。

## 强制交接规则

1. 每个阶段开始时，先读取本文件和 JSON 中该 Skill 对应的唯一记录。
2. 输入必须来自真实文件；聊天内容只有在明确保存并评审后才能成为正式产物。
3. 每项输入必须核验存在性、版本/更新时间、批准状态及与当前 Change 的关联。
4. 输出必须写入约定路径；禁止只在聊天窗口输出而不落盘（纯讨论/澄清阶段除外，且需明确标记草案）。
5. 阶段结束时展示：输出文件路径、每份文件摘要、追踪关系、自检命令及退出码、未执行项、待审批项、下一阶段将读取的文件。
6. 阶段完成不等于批准：必须先调用 `workflow.py request-review` 冻结为待评审并结束回合；只有用户明确批准（`approve`）且门禁通过后，才能 `transition` 更新 `workflow-state.json` 并允许“下一步”。在 `risk-based` 审批策略下，低风险阶段 01/04/06 可运行 `request-review` 生成审计包后直接 `transition`，无需 `approve`；高风险阶段仍保持审批要求。
7. 不适用的产物必须写 `N/A` + 理由；只有当 N/A 涉及冻结基线约束、验收标准或需要有人承担的风险时，才要求批准人。不能用空文件或虚构数据满足检查。
8. OpenSpec Change 产物与项目级基线分开维护；功能 Change 引用项目基线，不复制整份基线。


## 交接哈希策略（强制）

- `process/STEP-ARTIFACT-CONTRACTS.json` 的 `handoff_policy` 为权威。`workflow-state.json`、`AGENTS.md`、`docs/architecture/baseline-status.md`、`baseline-manifest.json`、`constraint-registry.json`、`docs/product/BASELINE-INDEX.md`、`docs/project/toolchain-report.md` 为 volatile：handoff 只验证存在，不校验哈希。
- 契约未声明的额外 evidence 输出仅用于审计，不得进入哈希交接。
- `request-review` 在评审包中记录每个被评审产物的哈希；`approve` 拒绝评审后变更的产物；`transition` 再次校验。
- `handoff-create` 必须提供原阶段的 `--evidence`；禁止使用自由 `--file` 恢复。
- 阶段 08 产出 `design/evidence/implementation-diff.json`（commit/diff SHA-256 与变更路径）；阶段 09/10 以其作为被验证修订的指纹。
- `reopen` 与 `reset-state` 将受影响的 handoff 标记为 invalidated，并以 superseded 方式保留审批历史，不删除历史。

## 项目基线与功能 Change 的双向交互（强制）

- 权威规则：`process/BASELINE-FEATURE-INTERACTION.md`；机器权威：`docs/architecture/baseline-manifest.json` 与 `docs/architecture/constraint-registry.json`；功能级人类影响清单：`baseline-impact.md`；功能级机器绑定：`baseline-binding.json`。
- 阶段 04 拆分 Change 时，初步识别适用基线域和潜在基线修订；阶段 05 必须为每个 Change 建立版本化的基线影响清单。
- 阶段 03 的项目总体架构设计结束审计负责冻结：`baseline-governance.py audit --require-frozen`；阶段 04 和 06–10 都再次验证 Manifest、文件哈希与约束注册表。
- 阶段 05 每个 Change 必须生成 `design/baseline-binding.json`，覆盖 manifest `governance_profile` 要求的约束（`standard` 全部 ACTIVE，`lite` 仅 `critical: true`）；阶段 06–07、08、09、10 分别检查设计、实现、独立验证和验收证据。
- 阶段 05 前必须检查基线状态、产品规则、系统/模块边界和相关 OpenSpec specs；再按功能影响深入读取数据、API、前端、部署、测试等基线。
- 阶段 06–07 在设计时复核基线版本和约束；基线版本变化必须记录 `NO_IMPACT` 或 `REBASE_REQUIRED`。
- 阶段 08 实现中不准直接修改冻结基线。发现冲突时记录并暂停受影响任务，走基线变更请求/ADR；批准后刷新功能快照、设计、测试。
- 阶段 10 仅把已批准、已实现、已验证且跨功能复用的决策回写 `lessons.md`/`decisions.md`/`assumptions.md`；需要修改冻结基线时提交基线修订请求，经审批后由 `baseline-governance.py` 执行，不得直接编辑基线文件；功能特有的 API、页面、物理表迁移、IO 与测试保留在 Change。
- 基线修改必须先 `open-amendment`；修订窗口期间功能门禁全部阻断。完成版本升级、哈希刷新与审批后由 `close-amendment` 重新冻结。
- 基线变更与 OpenSpec 主规格归档是两种独立动作：前者治理共享设计约束，后者维护可观察行为规格。

| 时点 | 必须读取 | 允许写入 | 禁止行为 |
|---|---|---|---|
| 功能开发前（04/05） | 基线状态、相关产品/架构/数据/公共契约/测试约束、相关 specs | `design/baseline-impact.md`、Change proposal/spec | 未批准基线变化前冻结依赖它的设计 |
| 详细设计（06/07） | 基线快照与当前版本、各设计域约束 | Change 详细设计、基线修订请求/ADR 草案 | 在功能设计里隐式绕过公共约束 |
| 实施（08） | 已批准基线、Change 基线快照 | 代码、迁移、测试、基线问题记录/BCR 草案 | 直接编辑冻结基线或自行批准 BCR |
| 验收归档（10） | BCR/ADR 审批证据、实际实现/测试结果 | `lessons.md`/`decisions.md`/`assumptions.md`；经审批的基线修订由 `baseline-governance.py` 执行 | 直接编写冻结基线文件；将功能局部实现自动升级为全局规范 |

## 方法证据政策（02–10，强制）

每个阶段的 evidence 必须包含 `methods` 块，记录 skill/mode/questions/alternatives/decisions/open_questions/artifact_section/evidence。机器策略以 `process/STEP-ARTIFACT-CONTRACTS.json` 的 `method_policy` 为准。

校验器只证明"参与和落地"，不证明"写作数量"：它要求声明的必需方法技能、合法的 `mode`、真实的仓内 `evidence` 路径，以及策略设置 `requires_artifact` 时 `<path>#<heading>` 形式的 `artifact_section`（文件和标题必须存在）。它刻意**不设定**问题、备选、决策的最少数量，也**不做**主题关键词匹配；一个阶段需要问多少问题是阶段负责人的判断，是否想得足够深由阶段评审和"下游能否直接消费"来判定。

| 阶段 | 必需方法 | 必须落地的位置 |
|---|---|---|
| 02 需求业务梳理 | `brainstorming` + `internet-research` + `competitor-research` | 结论/问题写入 `requirements-analysis.md`、`open-questions.md` 或 `reference-research.md`；`competitor-research` 负责询问同类产品、记录真实来源与对比、重大偏差取得用户确认；互联网调研仍需通过 `python scripts/check-reference-research.py --strict` |
| 03 项目总体架构 | `brainstorming` + `opensource-reference-research` | `technology-decisions.md` 的访谈记录、`Open-Source Reference Projects`（真实 GitHub/Gitee 链接或 `NONE + 理由`）、现有系统二开约束与第三方接口依赖清单 |
| 04 提案拆分 | `brainstorming` | `proposal-roadmap.md` |
| 05 提案需求 | `brainstorming` + `baseline-impact-classification` | `design/user-stories.md` 或 `proposal.md`；`design/baseline-impact.md` 与 `baseline-binding.json` 分类 |
| 06 UI 设计与评审 | `brainstorming` | `figma-audit.md` 的状态覆盖/差异决策（按平台/交互状态） |
| 07 详细设计 | `brainstorming` + `writing-plans` + `opensource-reference-research` + `existing-code-impact-analysis` | `design.md` 的 `### 关键决策与权衡`、`### 开源参考项目`（真实 GitHub/Gitee 链接或 `NONE + 理由`）、`### 现有代码变更影响`、`### 设计任务分解与接口范围`；使用 `baseline-impact-classification` 时写基线复核 `NO_IMPACT`/`REBASE_REQUIRED` |
| 08 实现 | `opensource-reference-research` + `test-driven-development` + `verification-before-completion` | `design/evidence/code-review.md` 的 `## Open-Source Implementation References`（真实 GitHub/Gitee 链接或 `NONE + 理由`），以及测试/验证记录的真实证据路径 |
| 09 独立验证 | `verification-before-completion` | 独立命令结果的真实证据路径 |
| 10 验收归档 | `verification-before-completion` + `baseline-impact-classification` | 验收验证与基线回写决策的真实证据路径 |

- `mode=equivalent` 只在技能确实不可用时使用，必须写 `reason` 并在 `docs/project/toolchain-report.md` 记录缺失。
- 单独校验：`python scripts/check-method-evidence.py --step <step-id> --evidence <path>`；`workflow.py transition` 自动调用。
- 阶段内 `brainstorming` 默认使用 stage-scoped 模式：结论写入阶段既有产物，不另写 `docs/superpowers/specs/` 设计文档；阶段评审即批准。详见 `process/SUPERPOWERS-MAPPING.md`。

## 问题覆盖指引（02/03/05/07，建议）

`process/QUESTION-COVERAGE-CHECKLIST-zh.md`（英文：`process/QUESTION-COVERAGE-CHECKLIST.md`）是 02/03/05/07 的**建议提问辅助清单**：它列出下游阶段常需要的信息、建议问句、落点工件和下游消费者。它不是硬门禁，也不要求逐项填写。

- 阶段负责人自行判断哪些条目适用；清单用于准备访谈，不是用来生产合规记录。
- 待确认问题必须写入 `docs/product/open-questions.md`，写明 owner 与阻塞条件；不要只留在对话里。
- 硬性退出标准是"下游消费测试"：下一阶段无需再向用户追问缺失事实，就能产出自己声明的工件。由阶段评审判断。
- 阶段证据可选包含 `question_coverage` 数组。若提供，则逐条做形状校验：`answered` 需要真实的 `landing` 工件路径；`open` 需要 `owner`、`blocking` 和存在的 `open_question` 文件；`n/a` 需要 `reason`；`deferred` 需要 `reason`、`approver`、`target_step`。如果该块没有价值可以省略；不设固定条目列表，也允许未知 item_id，以便阶段记录额外问题。
- 单独校验为可选命令：`python scripts/check-question-coverage.py --step <step-id> --evidence <evidence.json>`；`workflow.py request-review` 和 `workflow.py transition` 会自动复核同一个可选块。

问题覆盖记录的是"阶段选择问什么、答案落在哪里"，不证明答案正确；方法证据仍是独立要求。

## 现有系统与第三方接口沟通（03/07，强制）

### 03 项目总体架构

- 先问：新系统、基于现有系统二开，还是混合。
- 若二开：要求代码地址（仓库/本地路径/分支/commit），实际探索代码结构、技术栈、模块边界、API/数据模型、构建/测试/发布命令、既有规范与技术债；写入 `technology-decisions.md` 的“现有系统二开约束”，并转换为 `constraint-registry.json` 的 `LEGACY-*` 约束；代码不可访问时 BLOCKED。
- 第三方接口：列出提供方、用途、协议、鉴权、SLA/配额、沙箱/测试账号、审批、数据共享/隐私、错误/超时、责任人；写入“第三方接口依赖清单”、`data-flows.md` 的 EXTERNAL 数据流、`api-conventions.md` 的“第三方接口与集成约定”；无第三方接口写 NONE + 理由。
- 门禁：`python scripts/check-architecture-baseline.py --strict` 校验上述章节、代码访问记录、第三方数据流与 `LEGACY-*`/`EXT-*` 约束。

### 07 详细设计

- 先问：修改现有功能代码，还是新功能开发。
- 若修改现有功能代码：要求代码地址（仓库/路径/分支/commit），实际探索文件、类、函数、数据结构、测试、迁移；写入 `design.md` 的 `### 现有代码变更影响`（文件/类/函数/接口/表/测试、修改策略、兼容性、迁移/回滚、风险、验证方式）；代码不可访问时 BLOCKED。
- 第三方接口：与 03 清单核对；每个第三方接口在 `design/interface-catalog.csv` 建 `THIRD_PARTY_API` 行（provider/协议/鉴权/输入输出/错误/超时重试幂等/SLA/配额/沙箱/数据共享隐私/test_ids/owner）；测试在 `test-cases.csv` 的 `interface_ids`/`fakes_env` 覆盖沙箱、模拟器或人工验证。

## 输入/输出上下文政策（02–10）

- 完整契约 `inputs` 是**审计/溯源集**；默认读取以 `input_policy.stage_profiles.lean` 为准（建议值：每阶段约 8 个读取组、约 16000 字符）。
- 读序：`BASELINE-BRIEF` → 当前 Change 产物 → 按命中的 FLOW/NODE/DO/RD/BR/ROLE/CAP/PAGE/API/IO/INTERFACE 定向读取 → 完整产品/架构基线/ADR/完整 specs 仅按需读取并记录原因。
- 运行 `python scripts/agent-context.py --stage <id> --change <change-id>` 获取精简包；`--full` 仅用于交接审计。超出建议值时只报警告并继续。
- 输出采用引用式输出：不复制输入全文，基线/规格/上游产物用 ID/路径/章节引用；`output_policy.summary_budgets` 是建议行数，`check-output-context.py` 默认只报警告。完整规则见 `process/INPUT-OUTPUT-POLICY.md`。

## 阶段契约总表

| 阶段 | Skill / Prompt | 输入（必须核验） | 输出（必须落盘） | 下一步消费内容 | 人工批准点 |
|---|---|---|---|---|---|
| 00 下一步编排 | `workflow-orchestrator`<br>`prompts/00-next-step.md` | `workflow-state.json`<br>`process/PROCESS-MAP.md`<br>`process/STEP-ARTIFACT-CONTRACTS.json`<br>`process/WORKFLOW-STAGES.json`<br>`process/BASELINE-FEATURE-INTERACTION.md`<br>`process/OUTPUT-TEMPLATE-MATRIX.csv`<br>`真实产物与审批记录`<br>`OpenSpec CLI 当前状态（如已初始化）` | `下一阶段判定报告（对话展示；不强制落盘）`<br>`workflow-state.json（仅在真实状态变化时更新）` | `所选阶段的 Input Contract 中全部文件` | 不得越过 pending_approvals、blocked_items、缺失输入或失败门禁 |
| 01 项目初始化与工具链检查 | `project-bootstrap`<br>`prompts/01-project-bootstrap.md` | `用户提供的项目目标与仓库位置`<br>`仓库现有目录/配置/AGENTS.md（若存在）` | `AGENTS.md（仅写项目所有段；工具包托管块由 toolkit-sync.py 维护）`<br>`workflow-state.json`<br>`docs/project/toolchain-report.md` *（可选：`docs/architecture/baseline-status.md`）* | `仓库约定与工具链报告`<br>`workflow-state.json` | 每阶段需用户明确评审；覆盖/修改既有 AGENTS.md 或配置前另行批准 |
| 02 需求业务梳理 | `requirements-analysis`<br>`prompts/02-requirements-analysis.md` | `访谈/业务材料/旧系统资料`<br>`项目目标、用户、角色、约束`<br>`既有 docs/product/*（若存在）`<br>`既有 OpenSpec specs（只读）`<br>`用户提供的参考产品（可选）` | `docs/product/BASELINE-BRIEF.md（≤60 行常驻摘要）`<br>`docs/product/requirements.md（合并版：目标平台、FLOW/NODE、BR、NFR 与关键决策）`<br>`docs/product/domain-model.csv（业务数据对象与权限角色）`<br>`docs/product/open-questions.md` *（旧版拆分与可选：`requirements-analysis.md`、`workflows.md`、`data-objects.csv`、`business-rules.md`、`rd-matrix.csv`、`reference-research.md`、`glossary.md`、`acceptance-policy.md`、`role-permission-matrix.csv`、`change-sizing.md`、`decisions.md`、`assumptions.md`、`lessons.md`、`id-conventions.md`、`BASELINE-INDEX.md`）* | `已批准产品基线（目标平台、FLOW/NODE/DO/BR、BASELINE-BRIEF.md、未决问题）` | 业务/产品负责人确认范围、目标平台、流程与数据对象 |
| 03 项目总体架构设计 | `project-architecture-baseline`<br>`prompts/03-project-architecture-baseline.md` | `docs/product/BASELINE-BRIEF.md`、`docs/product/requirements.md`、`docs/product/domain-model.csv`（兼容旧版拆分）<br>`docs/product/open-questions.md`、`docs/project/toolchain-report.md`<br>`现有仓库/第三方接口清单/非功能需求/技术选型偏好` | `docs/architecture/architecture.md（合并版：系统上下文、域边界、容器部署、数据流、逻辑 ERD）`<br>`docs/architecture/technology-decisions.md（技术选型、LEGACY-*/EXT-* 或 N/A/NONE + 理由）`<br>`docs/architecture/conventions.md（合并版：API、前端[no-ui可省]、测试策略）`<br>`docs/architecture/code-layout.json（footprint/module-packages/none）`<br>`docs/architecture/baseline-manifest.json（unified 治理、ui_mode、域 SHA-256）`<br>`docs/architecture/quality-gates.json（条件适用）` *（旧版拆分与可选：`system-context.md`、`domain-boundaries.md`、`containers-and-deployment.md`、`data-flows.md`、`logical-erd.md`、`api-conventions.md`、`frontend-conventions.md`、`test-strategy.md`、`constraint-registry.json`、`baseline-status.md`、`docs/adr/README.md`、`docs/project/baseline-audit-report.md`）* | `冻结的架构基线、工程规范、code-layout.json、baseline-manifest.json（ui_mode）与可选 quality-gates.json` | 产品/架构/技术负责人确认技术栈、`ui_mode`、系统边界并批准基线冻结 |
| 04 提案拆分、依赖排序与路线图 | `proposal-planning`<br>`prompts/04-proposal-planning.md` | `docs/product/BASELINE-BRIEF.md`、`requirements.md`、`domain-model.csv`、`open-questions.md`<br>`docs/architecture/architecture.md`、`conventions.md`、`baseline-manifest.json`、`code-layout.json` | `docs/product/proposal-roadmap.md（Milestone 级 Change 列表、无环 Dependencies DAG、Target Platforms、可选 UI Mode 覆写）` *（module-packages 策略可选：`capabilities.csv`、`modules.csv`）* | `经批准的 Change 列表、依赖顺序、目标平台与 UI Mode 覆写` | 产品与技术负责人批准路线图及首个 Change |
| 05 提案级需求分析 | `feature-requirements`<br>`prompts/05-feature-requirements.md` | `docs/product/BASELINE-BRIEF.md`、`proposal-roadmap.md`、`requirements.md`、`domain-model.csv`、`open-questions.md`<br>`docs/architecture/architecture.md`、`conventions.md`、`baseline-manifest.json`、`code-layout.json`、`quality-gates.json`<br>`openspec/specs/**（只读）` | `openspec/changes/<change-id>/proposal.md（范围、## Target Platforms、可选 - UI mode:）`<br>`openspec/changes/<change-id>/specs/<capability>/spec.md（权威行为与 Scenario）`<br>`openspec/changes/<change-id>/tasks.md（分批任务）`<br>`openspec/changes/<change-id>/design/user-stories.md（US/AC 索引引用 Scenario + ## Acceptance Walkthrough）`<br>`openspec/changes/<change-id>/design/baseline-impact.md`<br>`openspec/changes/<change-id>/design/baseline-binding.json` *（可选：`capabilities.csv`、`modules.csv`、路线图修订行）* | `已批准提案、delta specs、US/AC 与目标平台、基线绑定（无视觉设计时 05→07 自动跳过阶段 06）` | 产品负责人批准提案需求与验收标准；技术负责人确认范围与基线影响 |
| 06 UI/原型设计与需求一致性评审 | `figma-design-review`<br>`prompts/06-figma-design-review.md` | `proposal.md`、`specs/<capability>/spec.md`、`design/user-stories.md`、`baseline-impact.md`、`baseline-binding.json`<br>`docs/product/BASELINE-BRIEF.md`、`requirements.md`、`domain-model.csv`、`open-questions.md`<br>`docs/architecture/architecture.md`、`conventions.md`、`technology-decisions.md`<br>`设计工具/Skill 产出的 UI/原型文件` | `openspec/changes/<change-id>/design/figma-audit.md（单文件 UI 契约：设计来源、冻结 PAGE-00N 索引、需求覆盖、内联 6 维需求-UI 一致性检查与 UI-DIFF-###、用户评审签收）`<br>`设计工具/Skill 产出的 UI/原型文件` *（可选/旧版：`design/evidence/ui-review.md`、`workflow/evidence/<change-id>/06-figma-ui-review.md`、`design/ui-html/`、`design/figma-code/`、`design/figma-layout.csv`、`design/figma-assets/README.md`）* | `冻结的分端 PAGE-00N 索引与用户批准的需求-UI 一致性评审（no-ui / requirements-direct / 纯直出 mixed 自动跳过）` | 用户评审 UI/原型与 6 维一致性检查并确认 `UI review status: APPROVED` / `APPROVED_WITH_DIFFS` |
| 07 详细设计、接口与测试设计 | `detailed-design`<br>`prompts/07-detailed-design.md` | `proposal.md`、`specs/<capability>/spec.md`、`design/user-stories.md`、`tasks.md`、`design/figma-audit.md`、`baseline-impact.md`、`baseline-binding.json`<br>`docs/product/BASELINE-BRIEF.md`、`requirements.md`、`domain-model.csv`、`open-questions.md`<br>`docs/architecture/architecture.md`、`conventions.md`、`technology-decisions.md`、`code-layout.json`、`quality-gates.json` | `openspec/changes/<change-id>/design.md（统一五节设计 + ### Implementation Slice + DDL/Seed + 别名/派生字段表）`<br>`openspec/changes/<change-id>/api/openapi.yaml（条件适用）`<br>`openspec/changes/<change-id>/design/ui-actions.csv（条件适用：所有前端 UI 模式）`<br>`openspec/changes/<change-id>/design/test-cases.csv`<br>`openspec/changes/<change-id>/design/baseline-impact.md`、`baseline-binding.json` *（可选：`figma-layout.csv`、`api-io-mapping.csv`、`io-catalog.csv`、`interface-catalog.csv`、`static-waivers.json`、`traceability.csv`）* | `详细设计、### Implementation Slice、OpenAPI/UI-actions/test-cases 机读契约` | 技术负责人确认设计范围、接口、切片与测试方案 |
| 08 实现、TDD 与 Builder 自检 | `implementation-orchestrator`<br>`prompts/08-implementation-orchestrator.md` | `tasks.md`、`design.md`、`specs/<capability>/spec.md`、`design/user-stories.md`、`api/openapi.yaml`、`design/test-cases.csv`、`design/ui-actions.csv`、`design/figma-audit.md`、`baseline-impact.md`、`baseline-binding.json`<br>`docs/product/BASELINE-BRIEF.md`、`open-questions.md`<br>`docs/architecture/architecture.md`、`conventions.md`、`technology-decisions.md`、`code-layout.json`、`quality-gates.json` | `实际源代码、迁移、幂等初始化数据、配置与自动化测试`<br>`openspec/changes/<change-id>/tasks.md（更新勾选）`<br>`design/evidence/implementation-base.json`、`implementation-diff.json`、`test-execution-check.json`、`ui-wiring-check.json`、`backend-wiring-check.json`、`field-consistency-check.json`、`smoke-check.json`、`static-analysis.json`、`static-analysis-logs/`<br>`design/context-manifest.json` *（可选：`figma-layout-check.json`、`layout-mock-routes.json`、`footprint-delta.json`、`<module>/MODULE.md`）* | `代码差异、footprint 证据与 Builder 自动化验证 JSON（交由阶段 09 独立审查与验证）` | Builder 自动化自检通过；统一独立代码审查与验证在阶段 09 执行 |
| 09 统一独立代码审查与独立验证 | `independent-verifier`<br>`prompts/09-independent-verification.md` | `已实现代码差异与 implementation-diff.json、implementation-base.json`<br>`proposal.md`、`specs/<capability>/spec.md`、`design.md`、`tasks.md`、`design/user-stories.md`、`api/openapi.yaml`、`design/test-cases.csv`、`design/ui-actions.csv`、`design/figma-audit.md`、`baseline-impact.md`、`baseline-binding.json`<br>`阶段 08 行为与静态验证 JSON`<br>`docs/architecture/code-layout.json`、`quality-gates.json`、`docs/product/open-questions.md` | `openspec/changes/<change-id>/design/evidence/code-review.md（独立 Reviewer/Verifier != Builder）`<br>`independent-verification-report.md`、`independent-verification.json`<br>`independent-test-execution-check.json`<br>`independent-ui-wiring-check.json（条件适用）`<br>`static-analysis-independent.json（条件适用）` *（非阻断视觉参考：`independent-figma-layout-check.json`、`design-tokens-check.json`）* | `独立代码审查结论、独立验证报告与 JSON 证据、验证指纹与非阻断视觉参考` | 统一独立代码审查与验证 PASS（与 Builder 独立会话）；失败退回阶段 08 |
| 10 人工验收、归档与基线回写 | `acceptance-audit`<br>`prompts/10-acceptance-audit.md` | `independent-verification-report.md`、`independent-verification.json`、`code-review.md`、`implementation-diff.json`<br>`specs/<capability>/spec.md`、`design/user-stories.md`、`design.md`、`design/test-cases.csv`、`design/figma-audit.md`、`baseline-impact.md`、`baseline-binding.json`<br>`docs/product/BASELINE-BRIEF.md`、`open-questions.md`、`quality-gates.json`、`static-analysis*.json`<br>`运行中验收环境入口（URL/路由）` | `openspec/changes/<change-id>/design/evidence/acceptance.md（由 gen-acceptance.py 自动渲染）`<br>`OpenSpec archive 结果及更新后的主规格（仅明确批准后）` *（按需懒回写：`lessons.md`、`decisions.md`、`assumptions.md`、`capabilities.csv`、`modules.csv`）* | `已验收并归档的能力规格、验收证据与后续 Change 依赖` | 产品责任人明确批准后才可归档；不得用 `-y` 绕过 |

> 阶段 02 可选调研：当撰写 `docs/product/reference-research.md`（可选）时，阶段 02 运行 `python scripts/check-reference-research.py --strict`，阶段 03–06 可按需读取。

> 静态分析门禁在启用前保持休眠：当 03 决策采用时，阶段 03 新增 `docs/architecture/quality-gates.json`（test_quality 域）；未采用时记录 `N/A + reason`，不把该文件纳入基线，下游静态步骤全部休眠。阶段 07 条件新增 `design/static-waivers.json`，阶段 08 产出 `design/evidence/static-analysis.json` 与 `design/evidence/static-analysis-logs/`，阶段 09 产出 `design/evidence/static-analysis-independent.json`，阶段 10 消费这两份证据文件。只有 `docs/architecture/quality-gates.json` 存在时静态门禁才运行。阶段 08 的权威转换命令为 `python scripts/check-static-analysis.py --change <change-id> --strict`。

> 模块包由策略驱动：`docs/architecture/code-layout.json` 选择 `footprint`（推荐默认）、`module-packages` 或 `none`；缺少布局文件按 `none` 处理，布局格式错误则 fail-closed。`docs/product/capabilities.csv` 与 `docs/product/modules.csv` 仅在 `strategy=module-packages` 时必需，handoff 中标记为 `mutable_by_design`。阶段 07 在 `design.md` 声明 `### Implementation Slice`；`scripts/check-design-sections.py --slice-only` 是 07→08 硬门禁，`scripts/check-change-footprint.py --verify` 是 08→09 硬门禁。`strategy=none` 时两者均以显式标记跳过。

## 阶段 06（UI/原型设计与需求一致性评审，条件触发）

- **无视觉设计自动跳过**：当 `ui_mode` 为 `no-ui`、`requirements-direct` 或纯直出 `mixed` 时，阶段 05→07 执行 `workflow.py transition` 会自动跳过阶段 06 并写入完整审计证据（同时保留手动 `workflow.py skip-stage`）。
- **工具无关的单文件 UI 契约**：视觉/原型设计激活时，设计工具/Skill 自主管理内部设计稿（HTML、Figma、Pencil、MasterGo、Axure、原型链接/文件）。阶段 06 仅需在 `design/figma-audit.md` 落地单文件轻契约：设计来源、覆盖全部已声明平台的冻结 `PAGE-00N` 索引、双向需求覆盖矩阵、内联 6 维需求-UI 一致性检查（默认 `- Review evidence: inline`，也兼容独立 `design/evidence/ui-review.md`）与 `UI-DIFF-###` 处置，以及用户评审确认（`UI review status: APPROVED` 或 `APPROVED_WITH_DIFFS`）。
- **门禁**：`python scripts/check-figma-audit.py --change <change-id> --strict --require-framework` 核验设计来源、`PAGE-###` 平台覆盖、需求覆盖、6 维需求-UI 一致性检查与用户评审确认，不再硬审内部 HTML 标签、token、几何 CSV 或 MCP 读取日志。
- **下游输入**：阶段 07 在所有前端 UI 模式下均须在 `design/ui-actions.csv` 映射全部交互控件与页面数据初始化（`element_type=lifecycle`，由 `check-ui-actions.py --strict` 校验）；阶段 08 落地真实交互并运行硬门禁 `check-ui-wiring.py`；阶段 09 独立执行代码审查与 `check-ui-wiring.py` 复核（有视觉工件时可选运行非阻断视觉参考 `check-figma-layout.py` / `check-design-tokens.py`）；阶段 10 进行实时验收走查并签收 `## UI acceptance`。**全流程不保存截图。**

## 每阶段结束时必须展示的交接报告

使用 `templates/workflow/step-handoff-report.md`。报告必须区分：已生成、已修改、仅建议、待确认、未执行。不能把建议路径说成已生成文件，也不能把工具不可用说成校验通过。

## 状态更新规则

`workflow-state.json` 的 `completed_steps` 只记录门禁通过且所需审批完成的阶段；`last_completed_outputs` 记录真实存在的文件路径；`pending_approvals` 与 `blocked_items` 未清空时，`scripts/next-step.py` 不得建议越过阻断阶段。
