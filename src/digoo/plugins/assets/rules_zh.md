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
4. **自适应轨道与 5 种 UI 策略**：
   - 轨道：`full`（完整 10 阶段）、`standard`（5 阶段常规功能）、`micro`（3 阶段微改动/修复）。
   - 阶段 03 必须向用户显式确认 `ui_mode` 并通过 `digoo workflow set-ui-mode` 落盘后再冻结基线。
   - 阶段 06 若为先设计后开发模式（`design-first` 或含 `design-first` 平台的 `mixed`），必须先问询是由用户提供原型（`user-provided`）还是生成原型（`generated`）；若选择生成原型，继续问询使用哪个 MCP（`mcp` + `mcp_server`）还是 HTML 生成（`html`），并通过 `digoo workflow set-design-source` 落盘。
   - 只要存在前端页面，行为门禁（`ui-actions`、`ui-wiring`）保持硬门禁；无视觉设计范围自动跳过阶段 06。
5. **独立验证红线**：阶段 09（`09-independent-verify`）必须在独立只读会话中执行（`reviewer_identity != builder_identity`）。
6. **Agent 边界**：不自动装依赖、不提交、不打标签、不发布，不代业务/设计/架构负责人拍板未决规则。
