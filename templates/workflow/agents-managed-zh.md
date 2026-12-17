> 托管块 — 由 `scripts/toolkit-sync.py` 安装与更新；不要编辑 `toolkit:begin` / `toolkit:end` 标记内部。项目专属约定写在块外。

## 流程入口

- 当用户说“下一步/继续”时，先运行 `python scripts/next-step.py`（并加载 `workflow-orchestrator` / `prompts/00-next-step.md`）判定唯一安全的下一阶段。
- 开始任何阶段前，必须运行 `python scripts/workflow.py check-entry --step <step-id> [--change-id <id>]`（非 0 立即停步），再运行 `python scripts/agent-context.py --stage <NN> [--change <change-id>] [--extract-ids ID1,ID2]` 获取精简输入、按 ID 切片、指引与门禁（默认禁止整份读取 `STEP-ARTIFACT-CONTRACTS*.md/.json` 或整份基线）。
- 启动 Change 必须走 `python scripts/workflow.py start-change --change-id <id>`（强制校验冻结基线与已验收的路线图依赖）。
- 各阶段具体写作与实现细则（UI、OpenAPI、切片字段、测试、方法 Skill）以对应阶段的 `.claude/skills/<stage>/SKILL.md` 为唯一权威，不在此重复。

## 阶段边界与评审停等（强制）

- **阶段完成 ≠ 可进入下一阶段。** 未获用户明确批准前，禁止读取/执行下一阶段 Prompt/Skill 或创建下一阶段产物。
- **阶段结束顺序不可变：**
  1. 产物落盘到契约路径（不得仅聊天输出），并在 `request-review` 之前跑完所有阶段门禁（评审包会锁定产物 SHA-256）；
  2. 生成证据（`python scripts/gen-stage-evidence.py --step <step-id> [--change-id <id>]`，自动豁免 `lite`/`footprint` 可选产物）并运行 `python scripts/workflow.py request-review --step <step-id> [--change-id <id>] --evidence <证据路径> --summary "<摘要>"`；
  3. 运行 `python scripts/render-handoff.py --step <step-id> [--change-id <id>]` 自动生成交接报告（仅补写 `## Reviewer Focus` 决策/风险/待决问题，不手抄表格）后**立即结束回合**。
- 仅在用户明确批准后运行 `workflow.py approve` 与 `workflow.py transition`；不得把沉默或门禁通过视为批准，禁止直接编辑 `workflow-state.json`（仅 `workflow.py` 可写）。
- `approval_policy` 默认为 `standard`；`risk-based` 需通过 `workflow.py set-approval-policy` 主动开启。阶段 09（独立验证）**始终**要求独立 Verifier 在独立会话中完成并等待用户审批（Builder 禁止代跑 09）。
- 阶段 06 为条件阶段：无 UI Change 通过 `workflow.py skip-stage --step 06-figma-design-review --change-id <id> --reason "<理由>"` 跳过。
- Claude Code 下 `.claude/settings.json` PreToolUse hook 会拦截越阶段写入、已批准产物修改、待评审期间修改及直接改 `workflow-state.json`；被拦截时立即停止说明，禁止绕过。

## 治理档位与核心行为门禁

- **治理档位（默认 `lite` vs `standard`）**：配置于 `docs/architecture/baseline-manifest.json`（`code-layout.json` 默认 `strategy: "footprint"`）。
  - `lite` 模式下所有**真实行为门禁保持强制**（全栈测试、`check-test-execution.py`、`check-ui-wiring.py`、`check-backend-wiring.py`、`check-openapi-schema.py`、`quality-gates.json` 存在时的 `static-analysis.json`、`smoke-check.json`、`check-design-tokens.py`、08/09 独立审查与 footprint/slice 检查），而标记 `[OPTIONAL in lite]` 的仪式产物/门禁（含纯指针 `design.md` H3 与 `check-method-evidence.py`）降级为可选；`CHANGE_ONLY` 允许极简基线影响卡；09 可凭 `diff_sha256` 指纹复用未变代码的 08 确定性静态/接线结果。
- **模块/切片硬门禁**：`07→08` 校验 `### Implementation Slice` 并获取实现租约；`08→09` 校验 footprint（`check-change-footprint.py --verify`；独立评审人批准的非冻结微调可登记于 `design/footprint-delta.json`）。`strategy=none` 时显式跳过。
- **不使用截图作为证据**：UI 契约与校验均基于 HTML/目标框架设计代码和机器 JSON 证据，不保存截图。

## 产物、OpenSpec 与行为边界

- 正式产物遵循 `process/TEMPLATE-POLICY-zh.md` 与 `process/OUTPUT-TEMPLATE-MATRIX.csv`，坚持**引用式输出**（按 ID/路径引用上游，不整段抄录基线）。送审的严格门禁产物不得残留 `PENDING`/`TODO`/`TBD`（先向用户确认或追加到 `docs/product/open-questions.md`，该文件仅追加且只由 owner/用户关闭）。
- 项目基线放 `docs/product/`、`docs/architecture/`、`docs/adr/`；Change 产物放 `openspec/changes/<change-id>/`（`proposal.md`、`specs/<capability>/spec.md`、`design.md`、`tasks.md` 使用 `- [ ]`/`- [x]`）。禁止用 `-y` 绕过 `openspec archive`。
- 检查脚本（见 `scripts/README-zh.md`）均为 fail-closed，严禁伪造结果。
- 仓库文档以英文为主，项目正式产物与回复跟随用户习惯语言。
- **禁止**自动安装依赖、提交代码、改 CI、归档、发布、未经批准覆盖既有 `AGENTS.md`/配置，或替业务/设计/架构负责人批准未决规则。外部工具（如 Figma MCP）以实际可访问能力为准。
