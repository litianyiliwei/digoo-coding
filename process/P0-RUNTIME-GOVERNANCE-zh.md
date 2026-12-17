# P0 运行时治理：状态机、阶段守卫、SHA-256 交接与独立验证

> 语言：简体中文 ｜ [English](P0-RUNTIME-GOVERNANCE.md)

本工具包把流程规范从 Prompt 约定提升为可执行门禁。`process/WORKFLOW-STAGES.json` 是阶段 DAG 的唯一权威定义；Skill/Prompt 负责工作方法，脚本负责状态转换和可验证约束。

## 1. 状态机与守卫

查看状态：

```bash
python scripts/workflow.py status
```

检查阶段能否进入（会核验依赖、当前阶段、审批/阻断项及所有上游交接哈希）：

```bash
python scripts/workflow.py check-entry --step 01-project-bootstrap
python scripts/workflow.py check-entry --step 05-feature-requirements --change-id <change-id>
```

阶段完成后，先准备 evidence JSON，再执行唯一允许的状态转换入口：

```bash
python scripts/workflow.py transition --step 01-project-bootstrap --evidence workflow/evidence/01-project-bootstrap.json
```

状态机仅在以下条件同时满足时推进：
- 当前阶段与 `workflow-state.json.current_step` 一致；
- 所有 DAG 前置阶段已完成；
- 无 pending approvals / blockers；
- 所有必需输出真实存在且位于项目根目录内；
- 至少一个门禁检查，所有自动化检查必须提供真实命令、`exit_code=0` 和仓库内日志文件；人工检查必须提供 reviewer 和证据文件；
- 人工评审阶段由 `approve` 在 `approvals_history` 中记录 approver/approved_at/evidence 与评审哈希；evidence 中的 `approval` 块仅作描述；
- 上游交接包存在且哈希未变化。

### UI 一致性门禁

涉及 UI 的 Change 还必须满足以下条件才允许推进：
- 06：HTML-SSOT UI 设计（`design/ui-html/tokens.css` + `<platform>/PAGE-00N.html` + DOM 量测的 `design/figma-layout.csv`；上游 Figma→HTML 转换保真度由 Figma 等厂商 skill 保证，本工具包不做 Figma 与 HTML 的比对）。`design/figma-audit.md`（`lite` 下使用精简 `figma-audit-lite.md`，免手抄 token/字体表，支持内联 6 维度一致性检查）+ `design/ui-html/` + `design/figma-layout.csv`（`standard` 另含 `design/figma-code/`）；`check-figma-audit.py --strict` 退出码 0；不使用截图。无 UI 的 Change 先在 `figma-audit.md` 写 `- Design source status: N/A` 与 `- Reason for no UI: <理由>`，`--no-ui` 才通过。
- 07：`design/ui-actions.csv`（精简 12 列模式，兼容旧版 16–20 列）覆盖 `design/ui-html/`（或 `figma-code/`）与 `figma-layout.csv` 中的**所有交互控件**以及每页强制的**页面数据初始化（`element_type=lifecycle`）**；`figma-layout.csv` 的 `dom_selector` 对 HTML 节点 ID 自动解析为 `[data-node-id="..."]`；每个控件映射到 `navigate`、`api`（存在于 `api/openapi.yaml`）、`local-ui` 或用户明确确认的 `local-only`；`check-ui-actions.py --change <change-id> --strict` 退出码 0。
- 08：纯 Builder 实现，与 `design/ui-html/` 及 `tokens.css` 完全对齐并完成真实接线；运行 `check-figma-layout.py`、`check-design-tokens.py`（直接比对 `design/ui-html/tokens.css`）与 `verify-before-completion.py`；所有模式下的独立代码审查（`code-review.md`）均合并至阶段 09。
- 09：所有模式（`lite` 与 `standard`）均为单一统一独立只读会话，合并完成深度代码审查（`design/evidence/code-review.md` 含数值化 `## UI fidelity`，经 `check-code-review.py --strict` 校验，并审批挂起的 `footprint-delta.json`）与黑盒独立验证（重跑 `check-figma-layout.py --out design/evidence/independent-figma-layout-check.json`、`check-ui-wiring.py --independent`、`check-test-execution.py --independent`，通过 `gen-verification-bundle.py` 自动聚合，经 `check-independent-verification.py` 校验）。
- 10：通过 `gen-acceptance.py` 从阶段 09 PASS 证据生成 `acceptance.md`，逐 PAGE 签收 `## UI acceptance`，`check-acceptance.py` 退出码 0。
- 07/08 默认离线消费 06 导出包；仅在设计来源变化或页面有歧义时按页批量重读（串行、避免限流）。缺失上述任一 UI 证据时，不得 transition 或归档。

### 接口边界门禁

- 07 存在 HTTP API、App↔Native（uni-app/Flutter/React Native/原生桥接）、设备、第三方、异步或文件边界时，必须生成 `design/interface-catalog.csv`，并在 `design.md` 的 `### 接口边界清单` 引用它；无跨边界接口时写 `N/A + 理由` 并在 evidence 把该输出标记 `n/a` + `waiver_reason`。
- `python scripts/check-interface-catalog.py --change <change-id> --strict` 校验必填字段、HTTP_API 与 OpenAPI operationId 双向一致、每个接口至少一个 TEST 与 traceability 行；总体选型为 uni-app/Flutter/React Native/原生 App 时加 `--require-native`。
- 08/09/10 逐行消费该目录：08 为每个 interface_id 执行测试/真机/替身并记录证据；09 独立核对契约、测试与追踪，缺失或未执行判 FAIL/BLOCKED；10 逐行签收 owner 与证据后方可归档。

### 模块包门禁（07 → 08 / 08 → 09）

- `docs/architecture/code-layout.json` 选择模块策略：`module-packages`（新项目默认）、`footprint`（仅切片与差异）、`none`。缺少文件按 `none` 处理；文件不可读或格式错误时 fail-closed，绝不静默关闭门禁。
- 07→08 硬门禁：阶段 07 转换时，`workflow.py` 运行 `scripts/check-design-sections.py --change <change-id> --slice-only`。它只校验 `## Design Decisions` 与 `### Implementation Slice`（主能力、归属/关联模块、切片类型/覆盖、代码包、拥有路径、集成路径、模块卡、frozen approvals/out-of-context），跳过其余章节与全部 UI 检查。
- 08→09 硬门禁：阶段 08 转换时，`workflow.py` 运行 `scripts/check-change-footprint.py <change-id> --verify`。它对照 `design/evidence/implementation-base.json` 重算工作区差异，与 `design/evidence/implementation-diff.json` 比较排序后的 changed-path 集合与 `diff_sha256`，并重跑切片分类。差异缺失/不一致，或路径超出声明的 footprint 时阻断转换。
- 失败语义：检查器非 0 退出、布局不可读或证据缺失均阻断转换；不生成 handoff，`current_step` 不前进。`strategy=none`（或缺少布局）时转换打印 `FOOTPRINT_GATE=SKIPPED (strategy none)` 并继续；这是显式跳过，不是通过声明。
- 08 入口与 09 验证：08 在写代码前运行 `scripts/implementation-snapshot.py`，并用 `scripts/code-context.py` 获取检索清单；09 对同一入口快照独立重算差异。注册表检查（`check-capabilities.py`、`check-modules.py`）与 roadmap 检查在 04/05 运行，回写的 `--completed` 检查在 10 运行。

状态文件使用临时文件 + 原子替换和独占锁写入；每次成功转换追加 `transition_history`，保留证据路径、输出、门禁结果和审批摘要。不要直接编辑 `completed_steps` 或 `current_step`；修复状态必须先查明证据并走受控恢复流程。拓扑重构导致旧阶段 ID 失效时，使用 `python scripts/workflow.py migrate-state --reason <原因> --reset-step <需重跑阶段>`：失效阶段保留在 `legacy_completed_steps` 与 `topology_migrations`，当前阶段按新 DAG 重算。

### 阶段评审停等（强制）

阶段完成不等于可进入下一阶段。每个阶段产物与检查完成后，必须先把流程冻结为待评审：

```bash
python scripts/workflow.py request-review --step 02-requirements-analysis --evidence workflow/evidence/02-requirements-analysis.json --summary "需求业务梳理送审"
```

- `request-review` 写入 `pending_approvals` 且 **不推进** `current_step`；此后 `next-step.py` 与 `check-entry --step <下一阶段>` 均会阻断。
- Agent 必须按 `templates/workflow/step-handoff-report.md` 展示交接报告并**立即结束回合**，不得在同一会话读取/执行下一阶段 Prompt/Skill 或创建下一阶段产物。
- 只有用户明确批准待评审阶段（任何无歧义的表述都算；沉默或检查通过不算）后，才可记录审批：

```bash
python scripts/workflow.py approve --step 02-requirements-analysis --approver "<用户>" --approved-at 2026-11-13 --evidence workflow/evidence/02-approval.md
```

- `approve` 校验审批证据文件真实存在，把审批记录写入 `approvals_history` 并清除该阶段 `pending_approvals`；随后才能执行 `transition`。
- `transition` 对当前策略要求审批的每个阶段要求存在未 superseded 的 `approvals_history` 记录（`standard` 为全部人工评审阶段；`risk-based` 仅高风险阶段）；只写 evidence 中的审批或使用 `handoff-create` 都不能绕过。
- `reopen` 会清除被回退阶段的审批记录，重跑后必须重新评审。
- Claude Code 下 `.claude/settings.json` 的 PreToolUse hook 会拒绝写入当前阶段之后的阶段产物、已完成阶段中非 volatile 的产物、待评审期间当前阶段的声明产物，以及直接编辑 `workflow-state.json`；机器管理的 volatile 文件除外。其他 Agent 应以 `pending_approvals` 与 `current_step` 为准自行停止。

### 基于风险的审批策略（可选）

- 默认 `approval_policy` 为 `standard`：所有 `human_approval_required` 的阶段都需要记录用户审批。
- 小型项目可由用户选择 `risk-based`：
  `python scripts/workflow.py set-approval-policy --policy risk-based --reason "<原因>" --by "<用户>"`
  存在待评审项时命令会拒绝，并把变更记入 `approval_policy_history`。
- risk-based 模式下，`WORKFLOW-STAGES.json` 中 `risk_level: low` 的阶段（当前为 01 项目初始化、04 提案路线图、06 UI 设计）仍可运行 `request-review` 生成审计包，但不需要记录审批。`request-review` 会输出 `STATUS=RISK_BASED_FAST_TRACK`，门禁通过后可直接 `transition`。
- 高风险阶段（02 需求、03 架构冻结、05 提案需求、07 详细设计、08 实现、09 独立验证、10 验收）保持标准审批要求。
- 该策略是状态级设置，不是阶段产物。不得把 fast-track 理解成整体放弃人工评审：它只豁免特定低风险阶段。

### 审批解除与死锁边界

- 当前阶段的 `pending_approvals` 不会阻塞该阶段自己的 `transition`。审批完成后运行 `approve`（校验评审包中的产物哈希未变化并追加审批记录），再运行 `transition`（再次校验同一批哈希并原子清除该阶段待审批项）。evidence 的 `approval` 块不再要求写 `approved`。
- 当前阶段的 `blocked_items` 可通过 evidence 的 `resolved_blockers` 解除：每项写 `step_id`、`resolution` 和已存在的仓库内证据路径；状态机会在成功转换后原子清除该阶段的阻断项。其他阶段的阻断项仍需先处理。
- 其他阶段、其他 Change 的待审批项仍会阻止后续阶段进入。
- 若当前阶段有待审批项但 evidence 未给出 `status=approved`，`transition` 会拒绝，状态不会推进；不存在“先推进再补审批”的路径。
- `human_approval_required=true` 的阶段没有 `approvals_history` 记录时，`transition` 直接拒绝，必须先 `request-review` 并取得用户明确批准。
- `check-entry` 仍会报告当前阶段的待审批项；它用于阻止在审批前重新执行该阶段，而不是阻止提交已批准证据。

### 返工回退

```bash
python scripts/workflow.py reopen --step 07-detailed-design --reason "测试设计缺口"
```

- 按 DAG 依赖闭包移除目标阶段及其全部下游阶段，清理这些阶段的 `pending_approvals` / `blocked_items`，并把 `current_step` 设回目标阶段。
- 追加 `reopen_history`，记录原因、被移除阶段与时间。
- 重跑阶段后必须重新生成 evidence 与交接包；同一路径的旧 handoff manifest 会被新的 `transition` 覆盖。

### 条件阶段跳过

```bash
python scripts/workflow.py skip-stage --step 06-figma-design-review --change-id <id> --evidence workflow/evidence/06-figma-design-review-skip.json
```

- 只有 `"conditional": true` 的阶段可跳过（当前为无 UI Change 的 06）。
- 跳过 evidence 必须设置 `skip: true`、理由，并包含真实的 `check-figma-audit.py --strict --no-ui` 通过检查及仓库内日志；`figma-audit.md` 必须先写 `- Design source status: N/A` 与 `- Reason for no UI: <理由>`，否则 `--no-ui` 不通过。
- 命令把该阶段记入 `completed_steps` 与 `skipped_steps`，推进 current_step，并生成 `skipped: true`、无产物的跳过交接；下游入口接受该交接。
- 有 UI 的 Change 不得使用 skip-stage；其 06 evidence 必须设置 `approval.required=true` 并要求已记录的用户 UI 评审。

### 重置为未初始化

```bash
python scripts/workflow.py reset-state --reason "用户要求全新开始" --note "..."
```

- 将完整旧状态归档到 `workflow/evidence/state-reset-<timestamp>.json`。
- 设置 `completed_steps=[]`、`current_step=01-project-bootstrap`，清空 active_change_id、pending/blocked、审批、transition 与 baseline 索引，并在 `reset_history` 记录归档指针。
- 将所有现有 handoff 标记为 invalidated；旧 evidence 保留供审计。
- 这是管理性重置，不是阶段转换，仅按用户明确指示使用。

### 多 Change 泳道（v2 状态）

```bash
python scripts/workflow.py upgrade-state --reason "adopt v2 lanes"
python scripts/workflow.py start-change --change-id change-b
python scripts/workflow.py list-changes
```

- `upgrade-state` 把 v1 单泳道状态转换为 v2：01–04 进入 `project` 泳道，当前 Change 的 05–10 进入 `changes[<id>]`；先备份旧状态，可重复执行。项目未执行升级前，新的多泳道命令返回 `UPGRADE_REQUIRED`。
- `start-change` 是进入 05 的唯一入口。项目 01–04 未完成或存在项目级 pending/blocker、基线未冻结、Change 不在 roadmap 主表或已批准 amendment、或任一 `Dependencies` / `Depends On` 前置未在 10 阶段验收交付（含传递链）时，命令 fail-closed 拒绝，并输出 `ACTIVE@<阶段>`、`NOT_STARTED`、`ABANDONED` 或 `BROKEN`；豁免必须由用户明确指示并提供理由与证据，记录在泳道中。
- 每个 Change 泳道用 `--change-id` 独立推进 05–10。待审批与阻塞按泳道隔离，只有项目泳道的事项会阻止所有泳道。依赖门禁在 05 入口和 08 入口各复核一次，交付后被 reopen 的前置会再次阻断下游泳道。
- 审批、评审包、证据、跳过证据与 handoff 都按 Change 命名空间隔离（`workflow/evidence/<change-id>/`、`workflow/handoffs/<change-id>/`）；项目证据使用 `workflow/evidence/project/`。A 泳道 reopen 不再作废 B 泳道的同名审批。
- 10 阶段把泳道标记为 `ACCEPTED`、写入 `completed_changes`、从能力注册表 `active_changes` 移除并释放实现租约。`abandon-change` 标记 `ABANDONED`、移除活动登记并释放租约；之后可用 `start-change --retry-abandoned --reason <原因>` 重新启动同一 ID。
- 实现并发由 `implementation_lease` 控制：07→08 的 `transition` 在全部检查通过后获取租约，并在泳道到达 10、被 abandon，或 ACCEPTED 泳道被 reopen 时释放。`strategy=none` 同一时间只允许一个泳道持有租约；`footprint`/`module-packages` 仅当所有参与泳道都声明了有效的 `### Implementation Slice` 且 owned/integration 路径互不重叠时才允许并行实现，否则以 `IMPLEMENTATION_LEASE_HELD` 拒绝。
- `next-change` 保留为兼容别名：上一个泳道 ACCEPTED 时委托给同一启动门禁。所有写状态命令都会追加审计行到 `workflow/state-events.jsonl`（`upgrade_state`、`change_started`、`review_requested`、`approved`、`transition`、`reopen`、`skip`、`abandon_change`、`next_change`、`reset`、`migrate`、`baseline_index_synced`）。JSONL 为二级审计，`workflow-state.json` 仍是运行状态。

### 声明式输出完整性

- `transition` 会读取 `STEP-ARTIFACT-CONTRACTS.json` 中该阶段声明的文件型 outputs，要求 evidence 为每个输出列一条记录。
- 条件不适用的输出必须写 `status: "n/a"` 与 `waiver_reason`，不能静默省略；缺失会在状态推进前失败。
- 内容型输出（如“实际源代码/迁移/配置”）没有固定路径，仍由该阶段门禁脚本核验。

### 方法证据门禁

- 02–10 的 evidence 必须包含 `methods`；策略以 `process/STEP-ARTIFACT-CONTRACTS.json` 的 `method_policy` 为准，缺失时使用 `scripts/method_evidence.py` 的内置默认策略。
- 02/03/05/07 的 evidence 可选包含 `question_coverage` 块；`scripts/check-question-coverage.py` 做形状校验，`workflow.py request-review`/`transition` 自动复核同一可选块。阶段问题清单是建议提问指引，不是逐项硬门禁；待确认问题必须写入 `docs/product/open-questions.md`，写明 owner 与阻塞条件。
- 每条 method 记录 skill/mode/questions/alternatives/decisions/open_questions/artifact_section/evidence。校验器要求声明的必需方法技能、合法 `mode`、真实仓内证据路径，以及策略设置 `requires_artifact` 时文件与标题都存在的 `artifact_section`；它刻意不校验问题/备选/决策的最少数量，也不做主题关键词匹配——思考是否足够深由阶段评审和下游消费判定，而不是数字符串。
- 03 的访谈必须确定系统来源（新系统/现有系统/混合），并覆盖代码地址与第三方接口；若二开，必须实际读取代码地址并在 `technology-decisions.md` 写“现有系统二开约束”，转换为 `constraint-registry.json` 的 `LEGACY-*`；第三方接口写入“第三方接口依赖清单”、EXTERNAL 数据流与 API 约定。这些是产物层面的实质要求，不是 methods 块的关键词检查。
- 03 结束前运行 `python scripts/check-architecture-baseline.py --strict`；缺少“现有系统二开约束”“第三方接口依赖清单”、代码访问记录、第三方数据流或 `LEGACY-*`/`EXT-*` 约束时不得冻结基线。
- 07 修改现有功能时 `design.md` 的 `### 现有代码变更影响` 必须登记文件/类/函数/接口/表/测试、修改策略、兼容性、迁移/回滚、风险；第三方接口必须进入 `interface-catalog.csv` 的 `THIRD_PARTY_API` 行并有 test/fakes 证据。
- `mode=equivalent` 只在技能确实不可用时使用，必须写 `reason`，并在 `docs/project/toolchain-report.md` 记录缺失；不能把“可用”当作“已使用”。
- 02 的 `internet-research` 结果必须写入 `docs/product/reference-research.md` 并通过 `python scripts/check-reference-research.py --strict`（校验真实来源 URL、访问日期、参考产品状态、存在参考产品时至少一个同类产品、`## 9. 同类产品偏差确认` 与影响映射；重大偏差未取得用户明确确认（确认人+日期）时不通过，须提交用户确认）。无联网能力时标记 BLOCKED，不能用 `equivalent` 绕过。methods 块只记录调研参与，不设问题数量配额。
- 单独校验：`python scripts/check-method-evidence.py --step <step-id> --evidence <path>`；`workflow.py transition` 会自动调用同一逻辑。
- 交接报告第 4 节必须展示关键问题、备选、决策、未决项、产物落点与证据路径。

### 输入/输出上下文预算

- 契约 `inputs` 是完整审计/溯源集；默认读取以 `input_policy.stage_profiles.lean` 为准（建议值：每阶段约 8 个读取组、约 16000 字符）。`agent-context.py` 默认打印精简/按需清单，`--full` 才打印完整审计输入。超出建议值的读取允许在记录原因后继续，只产生 warning，不判失败。
- 读序：`BASELINE-BRIEF` → 当前 Change 产物 → 按命中的 FLOW/NODE/DO/RD/BR/ROLE/CAP/PAGE/API/IO/INTERFACE 定向读取 → 完整基线/架构/ADR/完整 specs 仅在必要时按需读取并记录原因。
- 输出采用引用式输出，不复制输入全文；摘要/证据文件的行数预算是 `output_policy.summary_budgets` 中的建议值。阶段结束可运行 `python scripts/check-output-context.py --stage <id> [--change <change-id>]`；超预算默认只报警告，`--strict` 才是主动选择强制。
- 完整规则见 `process/INPUT-OUTPUT-POLICY.md`。

### Evidence JSON 示例

可从 `templates/workflow/stage-evidence.example.json` 复制，结构参考 `templates/workflow/stage-evidence.schema.json`。每个阶段需要将示例中的文件路径、命令、退出码和审批信息替换为本次真实证据。

```json
{
  "step_id": "01-project-bootstrap",
  "change_id": null,
  "baseline_version": "",
  "outputs": [
    {"path": "AGENTS.md", "status": "created", "required": true},
    {"path": "docs/architecture/baseline-status.md", "status": "created", "required": true}
  ],
  "checks": [
    {"name": "toolchain-check", "kind": "automated", "status": "passed", "command": "python scripts/check-package.py", "exit_code": 0, "log": "workflow/evidence/logs/toolchain-check.log"}
  ],
  "approval": {"required": false, "status": "not-required"}
}
```

项目级转功能级时，阶段 05 的 evidence 必须包含真实 `change_id`；状态机据此绑定后续功能交接包。

## 2. SHA-256 交接包

`transition` 成功时，会为每个直接下游阶段生成不可静默漂移的交接清单：

```text
workflow/handoffs/
├── project/04-proposal-planning--05-feature-requirements.json
└── <change-id>/07-detailed-design--08-implementation-orchestrator.json
```

每个 manifest 记录源/目标阶段、Change ID、基线版本、审批/门禁摘要，以及每个输出文件的 SHA-256 和大小。SHA-256 计算会先把 CRLF 归一化为 LF，避免 Windows/Linux 检出差异被误报为漂移；内容变化仍会阻断。下游 `check-entry` 自动核验所有前置交接包。文件被修改、删除或路径越界都会阻断进入。

手动检查：

```bash
python scripts/workflow.py handoff-verify --manifest workflow/handoffs/<change-id>/07-detailed-design--08-implementation-orchestrator.json
```

`handoff-create` 仅用于人工确认的恢复/重建；必须提供原阶段的 `--evidence`，不再接受手工 `--file`；不得用它绕过失败门禁或审批。09 独立验证交接必须保留 Verifier 证据和 PASS 证明。

### 声明式可变产物

- 若某产物同时被更晚阶段声明为输出（例如 `baseline-impact.md` 由 05/07、`figma-layout.csv` 由 06/07），交接 manifest 会写入 `mutable_by_design: true`。`design.md` 仅归 07 所有（05 只在 `proposal.md` 记录初始决策）。`baseline-status.md` 归 01 所有、由 03 更新，但属于 volatile，哈希不锁定。`traceability.csv` 由 07 初始化并合并，08–10 只读，不再声明为后续输出。
- 下游核验对这类产物只要求文件仍存在，不比较原始哈希；未被后续阶段声明的产物仍严格比对 SHA-256。
- 该标记由 `transition` 与 `handoff-create` 根据 `STEP-ARTIFACT-CONTRACTS.json` 自动生成，不允许手工声明。

## 3. 统一独立代码审查与验证（阶段 09 — 全模式适用）

阶段 08 Builder 完成后，所有模式（`lite` 与 `standard`）下均必须执行阶段 `09-independent-verification`，然后才能进入阶段 10 人工验收。单一独立只读 Agent/会话（与 Builder 身份不同）同时完成深度代码审查（`design/evidence/code-review.md`）与黑盒独立验证（`independent-verification.json` + `independent-verification-report.md`，通过 `scripts/gen-verification-bundle.py` 自动聚合）；只允许写审查/验证报告及审批合理的 `footprint-delta.json`，不得修改实现或测试代码。

输出：
- `openspec/changes/<change-id>/design/evidence/code-review.md`
- `openspec/changes/<change-id>/design/evidence/independent-verification-report.md`
- `openspec/changes/<change-id>/design/evidence/independent-verification.json`

检查：

```bash
python scripts/check-independent-verification.py \
  --report openspec/changes/<change-id>/design/evidence/independent-verification-report.md \
  --evidence openspec/changes/<change-id>/design/evidence/independent-verification.json
```

只有 Verdict=PASS、所有 AC 有证据、所有测试真实执行且退出码为 0、revision 稳定、只读约束满足、没有 BLOCKER/CRITICAL 发现时才通过。NOT_RUN / SKIPPED / PENDING 不等于 PASS。

## 4. 边界与限制

- 此版本在单个 `workflow-state.json` 中支持多个活跃 Change 泳道（v2）；每个泳道独立推进 05–10，旧单泳道项目需先执行 `upgrade-state`。从 07→08 transition 起的实现并发受实现租约限制，规则见上。
- 脚本能验证文件、哈希、命令退出码和结构化证据，不能证明人工评审意见本身真实；审批人身份由团队现有权限体系保证。
- Verifier 的独立性需要 Agent 运行环境提供独立会话/不同 Agent；若同一 Agent 自己扮演 Builder 和 Verifier，应明确标记为非独立，不得声称独立验证通过。
- `workflow.py transition` 是本地仓库的受控入口，不是安全沙箱；有仓库写权限的 Agent 仍可能绕过脚本直接改文件。团队应通过 Agent 工具权限/CI 分支保护进一步限制。

## 5. 项目基线治理引擎

状态机还会调用 `scripts/baseline-governance.py`，确保“阶段可以进入”之外，阶段内产物也继承当前有效项目基线。机器权威文件为 `docs/architecture/baseline-manifest.json` 与 `constraint-registry.json`；每个 Change 在 `design/baseline-binding.json` 按 manifest 的 `governance_profile` 绑定约束（`standard` 绑定全部 ACTIVE，`lite` 只绑定 `critical: true`）。

首次冻结顺序、BCR 修订、版本升级、Change 约束适用性/例外、设计/实现/验收独立证据以及在途 Change rebase 详见 `process/BASELINE-FEATURE-INTERACTION-zh.md` 第 9 节。核心命令：

```bash
python scripts/baseline-governance.py audit
python scripts/baseline-governance.py audit --require-frozen
python scripts/baseline-governance.py init-binding --change-id <change-id>
python scripts/baseline-governance.py check-change --change-id <change-id> --phase requirement
python scripts/baseline-governance.py check-change --change-id <change-id> --phase design
python scripts/baseline-governance.py check-change --change-id <change-id> --phase implementation
python scripts/baseline-governance.py check-change --change-id <change-id> --phase acceptance
```

工具包默认 Manifest 和示例约束均为 DRAFT，`audit` 通过只表示结构合法，不表示项目基线已冻结。真实项目必须完成负责人审批后再执行冻结；不得把示例规则或示例审批信息直接当作项目正式规范。
