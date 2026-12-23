> 托管块 — 由 `scripts/toolkit-sync.py` 安装与更新；不要编辑 `toolkit:begin` / `toolkit:end` 标记内部。项目专属约定写在块外。

## 流程入口

- 当用户说“下一步/继续”时，先运行 `python scripts/next-step.py`（并加载 `workflow-orchestrator` / `prompts/00-next-step.md`）判定唯一安全的下一阶段。
- 开始任何阶段前，必须运行 `python scripts/workflow.py check-entry --step <step-id> [--change-id <id>]`（非 0 立即停步），再运行 `python scripts/agent-context.py --stage <NN> [--change <change-id>] [--extract-ids ID1,ID2]` 获取精简输入、按 ID 切片、指引与门禁（默认禁止整份读取 `STEP-ARTIFACT-CONTRACTS*.md/.json` 或整份基线）。
- 启动 Change 必须走 `python scripts/workflow.py start-change --change-id <id>`（强制校验冻结基线与已验收的路线图依赖）。
- 各阶段具体写作与实现细则（UI、OpenAPI、切片字段、测试、方法 Skill）以对应阶段的 `.claude/skills/<stage>/SKILL.md` 为唯一权威，不在此重复。

## 阶段边界与评审停等（强制）

- **阶段完成 ≠ 可进入下一阶段。** 未获用户明确批准前，禁止读取/执行下一阶段 Prompt/Skill 或创建下一阶段产物。
- **阶段结束顺序不可变：**
  1. 产物落盘到契约路径（不得仅聊天输出），通过单命令 `python scripts/workflow.py finish-stage --step <step-id> [--change-id <id>] --summary "<摘要>"` 一键收尾（原子串行执行 `check-stage.py` → `gen-stage-evidence.py --force` → `workflow.py request-review` → `render-handoff.py`；评审包锁定产物 SHA-256；分步执行等价保留）；
  2. 在交接报告中仅补写 `## Reviewer Focus` 决策/风险/待决问题（不手抄表格）后**立即结束回合**。
- 仅在用户明确批准后运行 `python scripts/workflow.py approve --step <step-id> [--change-id <id>] --approver "<user>" --transition`（阶段 03 除外，须在 `approve` 与 `transition` 之间先运行 `baseline-governance.py freeze --promote-drafts`）；不得把沉默或门禁通过视为批准，禁止直接编辑 `workflow-state.json`（仅 `workflow.py` 可写）。
- `approval_policy` 默认为 `standard`；`risk-based` 需通过 `workflow.py set-approval-policy` 主动开启。独立代码审查与独立验证统一合并在阶段 09（`09-independent-verification`），**始终**要求独立 Reviewer/Verifier 在独立会话中完成并等待用户审批（Builder 禁止代跑 09）。
- 阶段 06 按解析后的 UI 策略条件执行：当 `ui_mode` 为 `no-ui`、`requirements-direct` 或纯直出 `mixed` 时，阶段 05→07 执行 `transition` 会**自动跳过阶段 06** 并生成完整审计证据（手动 `workflow.py skip-stage` 保持兼容）。
- Claude Code 下 `.claude/settings.json` PreToolUse hook 会拦截越阶段写入、已批准产物修改、待评审期间修改及直接改 `workflow-state.json`；被拦截时立即停止说明，禁止绕过。

## 统一治理、原生 5 种 UI 策略与 Milestone 级提案

- **统一治理标准（`unified`）**：原 `lite` 与 `standard` 已合并为单一“重行为、低仪式”治理标准（`code-layout.json` 默认 `strategy: "footprint"`）。阶段 02/03 基线原生兼容合并版（`requirements.md` + `domain-model.csv`；`architecture.md` + `technology-decisions.md` + `conventions.md`）与拆分版。**所有拦截真实缺陷的行为门禁保持强制**（全栈测试、`check-test-execution.py`、`check-backend-wiring.py`、`check-field-consistency.py`、`check-openapi-schema.py`、`static-analysis.json`、`smoke-check.json`、统一阶段 09 独立审查+验证与 footprint/slice 检查）。额外审计/仪式文件与手抄表格（`reference-research.md`、`rd-matrix.csv`、`BASELINE-INDEX.md`、`traceability.csv`、`api-io-mapping.csv`、`io-catalog.csv`、`figma-code/`、`check-method-evidence.py`、开源参考正文节）改为 **opt-in（写则严查，不写干净跳过）**。阶段 09/10 报告通过 `gen-verification-bundle.py` 与 `gen-acceptance.py` 自动生成。
- **原生 5 种 UI 策略（`ui_mode`）**：阶段 01/02 对 5 种策略完全一致（阶段 02 支持 UI 平台及非 UI 平台 `api | backend | cli | service | worker | sdk`）。阶段 03 在 `docs/architecture/baseline-manifest.json` 确定项目 `ui_mode`（可用 `workflow.py set-ui-mode`），阶段 04/05 可按 Change 覆写：
  1. `design-first`（先设计再开发）：阶段 06 落地单文件 `design/figma-audit.md`（`PAGE-00N` 索引 + 需求覆盖 + 内联 **6 维需求-UI 一致性核对**，经 `render-handoff.py` 直接呈送用户评审；独立 `design/evidence/ui-review.md` 可选；设计稿内部结构由设计软件/设计 Skill 保证）+ 行为接线硬门禁（`ui-actions.csv`、`check-ui-wiring.py`）+ **阶段 09 非阻断视觉参考检查**（`check-figma-layout.py`、`check-design-tokens.py`）。
  2. `design-prototype-reuse`（先设计再开发，前端直接复用原型代码）：阶段 06 与 `design-first` 一致（在 `design/figma-audit.md` 声明任意原型代码目录/引用，不硬锁目录结构，完成 `PAGE-00N` 索引、需求覆盖与 6 维需求-UI 一致性核对）；阶段 08 直接复用/迁入原型代码并将静态/mock 数据替换为真实 API/路由/状态（禁止另起炉灶重写）；保留全部行为硬门禁（`ui-actions.csv`、`check-ui-wiring.py`、测试、`field-consistency` 与阶段 10 人工 UI 验收），**跳过阶段 09 视觉参考检查**（`figma-layout`、`design-tokens`）。
  3. `requirements-direct`（无 UI 稿按需求直出前端）：05→07 自动跳过阶段 06（`--mode requirements-direct`），但 **`design/ui-actions.csv`、`check-ui-actions.py`、`check-ui-wiring.py`、`test-cases.csv` 页面覆盖与阶段 10 人工 UI 验收保持强制**。
  4. `mixed`（前台设计 + 后台直出）：通过 `ui_platform_modes` 分端配置（默认前台/移动端 `app/mini-program/h5/android/ios/harmonyos` 走 `design-first`，后台 `web/desktop` 走 `requirements-direct`）。阶段 06 一致性核对与阶段 09 视觉参考检查仅覆盖 `design-first` 端/页面（纯直出 Change 自动跳过阶段 06），行为门禁覆盖所有前端 UI。
  5. `no-ui`（纯后端/API/CLI/Worker/SDK）：阶段 03 `frontend` 域可标 `N/A`，05→07 自动跳过阶段 06（`--mode no-ui`），所有 UI 门禁干净跳过。
- **Milestone 级提案粒度**：所有开发仍走提案闭环（`04 → 05 → (06) → 07 → 08 → 09 → 10`），阶段 04 推荐按业务域/里程碑粗粒度划分（典型中型系统 2–5 个 Change，默认 AC 预算 ≤ 30；阶段 08 分批实现）。
- **UI 检查分层（行为硬门禁 / 视觉 09 软报）**：设计稿内部格式交由设计软件/Skill 保证；阶段 06 强制做需求-UI 一致性核对并呈送用户评审；阶段 07 `ui-actions.csv` 与阶段 08/09/10 `check-ui-wiring.py` 对所有前端 UI 常硬；`check-figma-layout.py` 与 `check-design-tokens.py` 统一收口到**阶段 09 作为非硬门禁（Advisory）**按需输出参考报告（`figma-layout.csv` 为可选），最终视觉拍板权归阶段 10 人工验收。全流程不使用截图作为证据。
- **模块/切片硬门禁**：`07→08` 校验 `### Implementation Slice` 并获取实现租约；`08→09` 校验 footprint（`check-change-footprint.py --verify`；非冻结微调可在阶段 08 登记 `design/footprint-delta.json` 交阶段 09 审批）。`strategy=none` 时显式跳过。

## 产物、OpenSpec 与行为边界

- 正式产物遵循 `process/TEMPLATE-POLICY-zh.md` 与 `process/OUTPUT-TEMPLATE-MATRIX.csv`，坚持**引用式输出**（按 ID/路径引用上游，不整段抄录基线）。送审的严格门禁产物不得残留 `PENDING`/`TODO`/`TBD`（先向用户确认或追加到 `docs/product/open-questions.md`，该文件仅追加且只由 owner/用户关闭）。
- 项目基线放 `docs/product/`、`docs/architecture/`、`docs/adr/`；Change 产物放 `openspec/changes/<change-id>/`（`proposal.md`、`specs/<capability>/spec.md`、`design.md`、`tasks.md` 使用 `- [ ]`/`- [x]`）。禁止用 `-y` 绕过 `openspec archive`。
- 检查脚本（见 `scripts/README-zh.md`）均为 fail-closed，严禁伪造结果。
- 仓库文档以英文为主，项目正式产物与回复跟随用户习惯语言。
- **禁止**自动安装依赖、提交代码、改 CI、归档、发布、未经批准覆盖既有 `AGENTS.md`/配置，或替业务/设计/架构负责人批准未决规则。外部工具（如设计工具 MCP）以实际可访问能力为准。
