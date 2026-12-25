# Digoo v4 工作流规则（v{{version}}）

> 由 `digoo plugin install` 按需生成安装（CLI：`digoo version`，MCP：`digoo mcp`）。
> 若未安装 `digoo`，请立即停止并提示用户安装 `digoo-workflow-v4`（`v{{version}}`）。

## 核心执行协议

1. **始终通过引擎/MCP 推进**：运行 `digoo next-step`（或 MCP `digoo_next_step`）确定唯一安全阶段，运行 `digoo context --stage <NN>`（或 MCP `digoo_context`）加载极简上下文与按 ID 切片的 IR。
2. **结构化 IR 优先**：将领域需求、路线图与 Change 契约写入 `.digoo/ir/*.json`，通过 `digoo ir render`（或 MCP `digoo_ir_render`）确定性渲染 Markdown 视图；禁止自写脚本绕过门禁。
3. **阶段边界与停等评审**：
   - 禁止直接修改 `.digoo/state/**` 与 `.digoo/events/**`。
   - 优先使用 MCP `digoo_write_artifact`（或遵守 `digoo guard` 钩子）确保所有 Agent 具备一致的硬边界拦截。
   - 阶段结束统一执行 `digoo workflow finish-stage --step <id> [--change-id <cid>] --summary "<摘要>"`，仅补齐 `## Reviewer Focus` 后**立即结束本轮等待人工审批**。
   - 仅在用户明确批准后运行 `digoo workflow approve --step <id> --approver "<user>" --transition`。
4. **自适应轨道与阶段 06 前端页面判断**：
   - 轨道：`full`（完整 10 阶段）、`standard`（5 阶段常规功能）、`micro`（3 阶段微改动/修复），按轨道控制 `ac_budget`、`max_pages`、`max_ui_actions` 与 `max_changed_files`。
   - **无 UI 模式概念**：需求阶段（阶段 05）必须在 `.digoo/ir/changes/<id>.json` 中明确声明是否涉及前端页面开发（`has_frontend_ui: true|false`、`target_platforms`）以及是否暴露 API（`has_api: true|false`）。
   - 仅在 `full` 轨道的阶段 06（`06-ui-review`）判断：若本 Change 涉及前端页面开发，则执行阶段 06（先问询由用户提供原型 `user-provided` 还是生成原型 `generated`；若选择生成，继续问询使用哪个 MCP `mcp` + `mcp_server` 还是 `html` 生成；必须落盘具体原型 `reference` 路径/URL/画框 ID，通过 `digoo workflow set-design-source --reference <path-or-uri>` 记录并完成 `ui-audit.md`）；否则直接完成/跳过阶段 06 进入阶段 07。
   - 行为、旅程可达与原型保真门禁：
     - `ui-actions`/`journey-reachability`/`ui-wiring` 随 `has_frontend_ui` 启用：后端 API 原子拆分 ≠ 前端交互拆步，单次点击串联多 API 使用 `operation_sequence[]`；禁止静默修改原型交互（确需拆步必须写入已批准的 `ux_deviations[]`）；`pages[].component_path` 锚定组件级绑定与 `v-if` + 立即跳转不可达检测。
     - **严禁纸面 E2E 与静态顶替**：涉及前端页面的 Change 必须声明 `user_journeys[]` 并绑定至少一条正向 `component`/`e2e` 测试用例；`quality-gates.json` 需配置 `component_test_cmd` 或 `e2e_cmd`（引擎自动执行并落盘 `test-execution-receipt.json` / `independent-test-receipt.json`）；禁止用 `ui-wiring`、纯函数单测或手工自报顶替 `component`/`e2e`。
     - `full` 轨道涉及前端页面时，阶段 09 `visual-advisory` 为 **strict 阻断门禁**（必须产出覆盖全部 `PAGE-00N` 且无未解决差异的 `visual-check.json`；启用 `browser_replay_required: true` 时还须产出覆盖全部核心旅程的 `interactive_checks[]` 真实 DOM/网络回放证据）；`openapi-schema`/`backend-wiring`/`field-consistency-*` 随 `has_api` 启用。
   - 基线与路线图：审批阶段 03 自动冻结基线（也可运行 `digoo workflow freeze-baseline`）；阶段 10 基线回写使用 `digoo workflow amend-baseline --action start|finish`；追加新路线图节点使用 `digoo workflow append-roadmap`。
5. **纵向闭环与独立验证红线**：阶段 08 按 `user_journeys[]` 逐条纵向闭环开发并使用 `digoo workflow diff-snapshot --change-id <cid>` 记录 `diff_sha256`；阶段 09（`09-independent-verify`）必须在独立只读会话中执行（`reviewer_identity != builder_identity`），独立复跑 `quality-tests`、复核 `diff_sha256`、逐条填写 `journey_checks[]` 可达性走查，并在 `full`/`standard` 轨道记录 `test_runs`。
6. **Agent 边界**：不自动装依赖、不提交、不打标签、不发布，不代业务/设计/架构负责人拍板未决规则。
