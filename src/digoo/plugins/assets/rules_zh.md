# Digoo v4 工作流规则（v{{version}}）

> 由 `digoo plugin install` 按需安装（CLI：`digoo version`，MCP：`digoo mcp`）。未安装 `digoo` 时立即停止并提示用户安装 `digoo-workflow-v4`（`v{{version}}`）。

## 核心执行铁律

1. **引擎驱动与按需聚焦**：始终先跑 `digoo next-step`（或 `digoo_next_step`）确定唯一安全阶段，再跑 `digoo context --stage <NN> [--change-id <cid>]`（或 `digoo_context`）加载本阶段最小契约与切片，仅加载该阶段对应的单一 `role_skill`。实施/验证阶段善用 `--journey-id`、`--page-id`、`--op-id`、`--ac-id`、`--extract-ids` 控制上下文聚焦。
2. **会话边界与独立审查**：遵循 `next-step` / `context` 中的 `session_boundary` 提示；阶段 09（`09-independent-verify`）为 `fresh_required`，必须在独立只读会话中执行（`reviewer_identity != builder_identity`，禁止修改业务源码）。
3. **结构化 IR 真源**：领域需求、路线图、治理约束与 Change 契约一律写入 `.digoo/ir/*.json`，通过 `digoo ir render`（或 `digoo_ir_render`）渲染 Markdown 视图；禁止自写脚本绕过门禁。
4. **阶段边界与停等审批**：
   - 严禁直接修改 `.digoo/state/**`、`.digoo/events/**`、`.digoo/evidence/**`；优先使用 MCP `digoo_write_artifact`（或遵守 `digoo guard` 钩子）。
   - 阶段结束统一执行 `digoo workflow finish-stage --step <id> [--change-id <cid>] --summary "<摘要>" --reviewer-focus "<审批重点>"`（严禁手动编辑 `.digoo/evidence/**`），并在聊天正文输出精简审批卡（结论、关键改动、遗留风险、待拍板点及 `approve` 命令）后**立即结束本轮等待人工审批**；仅在用户明确批准后运行 `digoo workflow approve --step <id> --approver "<user>" --transition`。
5. **真实沟通与防造假红线**：
   - 先检视仓库现成资料、现有代码与测试固件，再就未决需求、技术选型、原型差异、缺失的真实环境配置或脱敏测试数据与用户沟通确认；严禁代答、虚构或私自拍板。
   - 阶段 08/09 严禁以静态门禁、纯函数单测或 stub/mock/fake 顶替 `component`/`e2e` 行为测试与真实环境验证；严禁向证据 JSON 写入明文密钥或敏感生产数据。
6. **Agent 边界**：不自动装依赖、不提交、不打标签、不推送、不发布，不代业务/设计/架构负责人审批未决规则。
