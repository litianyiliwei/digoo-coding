> 托管块 — 由 `scripts/toolkit-sync.py` 安装与更新；不要编辑 `toolkit:begin` / `toolkit:end` 标记内部。项目专属约定写在块外。

## 流程入口

- 当用户说“下一步/继续”时，先运行 `python scripts/next-step.py`（并加载 `workflow-orchestrator` / `prompts/00-next-step.md`）判定唯一安全的下一阶段。
- 开始任何阶段前，必须运行 `python scripts/workflow.py check-entry --step <step-id> [--change-id <id>]`（非 0 立即停步），再运行 `python scripts/agent-context.py --stage <NN> [--change <change-id>] [--extract-ids ID1,ID2]` 获取精简输入、按 ID 切片、指引与门禁（默认禁止整份读取 `STEP-ARTIFACT-CONTRACTS*.md/.json` 或整份基线）。
- 启动 Change 必须走 `python scripts/workflow.py start-change --change-id <id>`（强制校验冻结基线与已验收的路线图依赖）。
- 各阶段具体写作与实现细则（UI、OpenAPI、切片字段、测试、方法 Skill）以对应阶段的 `.claude/skills/<stage>/SKILL.md` 为唯一权威，不在此重复。

## 阶段边界与评审停等（强制）

- **阶段完成 ≠ 可进入下一阶段。** 未获用户明确批准前，禁止读取/执行下一阶段 Prompt/Skill 或创建下一阶段产物。
- **阶段结束顺序不可变：**
  1. 产物落盘到契约路径（不得仅聊天输出），并在 `request-review` 之前通过 `python scripts/check-stage.py --step <NN> [--change-id <id>]` 跑完所有阶段门禁（评审包会锁定产物 SHA-256）；
  2. 生成证据（`python scripts/gen-stage-evidence.py --step <step-id> [--change-id <id>]`，自动豁免 `lite`/`footprint` 可选产物）并运行 `python scripts/workflow.py request-review --step <step-id> [--change-id <id>] --evidence <证据路径> --summary "<摘要>"`；
  3. 运行 `python scripts/render-handoff.py --step <step-id> [--change-id <id>]` 自动生成交接报告（仅补写 `## Reviewer Focus` 决策/风险/待决问题，不手抄表格）后**立即结束回合**。
- 仅在用户明确批准后运行 `workflow.py approve` 与 `workflow.py transition`；不得把沉默或门禁通过视为批准，禁止直接编辑 `workflow-state.json`（仅 `workflow.py` 可写）。
- `approval_policy` 默认为 `standard`；`risk-based` 需通过 `workflow.py set-approval-policy` 主动开启。**所有模式（`lite` 与 `standard`）均将独立代码审查与独立验证合并在阶段 09（`09-independent-verification`）**，**始终**要求独立 Reviewer/Verifier 在独立会话中完成并等待用户审批（Builder 禁止代跑 09）。
- 阶段 06 为条件阶段：无 UI Change 通过 `workflow.py skip-stage --step 06-figma-design-review --change-id <id> --reason "<理由>"` 跳过。
- Claude Code 下 `.claude/settings.json` PreToolUse hook 会拦截越阶段写入、已批准产物修改、待评审期间修改及直接改 `workflow-state.json`；被拦截时立即停止说明，禁止绕过。

## 治理档位与核心行为门禁

- **治理档位（默认 `lite` vs `standard`）**：阶段 01–02 由 `workflow-state.json` 生效，阶段 03 起以 `docs/architecture/baseline-manifest.json` 为准（`code-layout.json` 默认 `strategy: "footprint"`）。
  - `lite` 模式下**阶段 02/03 基线合并瘦身**（`requirements.md` + `domain-model.csv` + `BASELINE-BRIEF.md` + `open-questions.md`；`architecture.md` + `technology-decisions.md` + `conventions.md` + `code-layout.json`），同时**真实行为与 HTML 真源 UI 还原门禁保持强制**（全栈测试、`check-test-execution.py`、覆盖全量交互及页面数据初始化 `lifecycle` 的 12 列精简 `ui-actions.csv`、`check-ui-wiring.py`、`check-backend-wiring.py`、`check-field-consistency.py`、`check-openapi-schema.py`、`static-analysis.json`、`smoke-check.json`、`check-design-tokens.py`、UI Change 自动推导 `[data-node-id]` 的 `figma-layout.csv` / `check-figma-layout.py` / `figma-layout-check.json`、统一阶段 09 独立审查+验证与 footprint/slice 检查）。标记 `[OPTIONAL in lite]` 的仪式产物/门禁降级为可选；09/10 报告通过 `gen-verification-bundle.py` 与 `gen-acceptance.py` 自动生成。
- **HTML 真源 UI 还原边界**：开发与验证还原 UI 仅对照 `design/ui-html/`（转出或用户提供的 HTML + `tokens.css` + `figma-layout.csv`）比对，不做 Figma 与 HTML 的比对（由设计工具厂商 Skill 保证），且永不保存截图作为证据。
- **模块/切片硬门禁**：`07→08` 校验 `### Implementation Slice` 并获取实现租约；`08→09` 校验 footprint（`check-change-footprint.py --verify`；非冻结微调可在阶段 08 登记 `design/footprint-delta.json` 交阶段 09 审批）。`strategy=none` 时显式跳过。

## 产物、OpenSpec 与行为边界

- 正式产物遵循 `process/TEMPLATE-POLICY-zh.md` 与 `process/OUTPUT-TEMPLATE-MATRIX.csv`，坚持**引用式输出**（按 ID/路径引用上游，不整段抄录基线）。送审的严格门禁产物不得残留 `PENDING`/`TODO`/`TBD`（先向用户确认或追加到 `docs/product/open-questions.md`，该文件仅追加且只由 owner/用户关闭）。
- 项目基线放 `docs/product/`、`docs/architecture/`、`docs/adr/`；Change 产物放 `openspec/changes/<change-id>/`（`proposal.md`、`specs/<capability>/spec.md`、`design.md`、`tasks.md` 使用 `- [ ]`/`- [x]`）。禁止用 `-y` 绕过 `openspec archive`。
- 检查脚本（见 `scripts/README-zh.md`）均为 fail-closed，严禁伪造结果。
- 仓库文档以英文为主，项目正式产物与回复跟随用户习惯语言。
- **禁止**自动安装依赖、提交代码、改 CI、归档、发布、未经批准覆盖既有 `AGENTS.md`/配置，或替业务/设计/架构负责人批准未决规则。外部工具（如设计工具 MCP）以实际可访问能力为准。
