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
4. **需求沟通、竞品调研、自适应轨道与阶段 06 前端页面判断**：
   - 轨道：`full`（完整 10 阶段）、`standard`（5 阶段常规功能）、`micro`（3 阶段微改动/修复），按轨道控制 `ac_budget`、`max_pages`、`max_ui_actions` 与 `max_changed_files`。
   - **需求沟通与同类产品调研（阶段 02 / 阶段 05 强制门禁）**：
     - 进入阶段 02（`.digoo/ir/domain.json`）和阶段 05（`.digoo/ir/changes/<id>.json`）时，必须**先检查仓库或用户已提供的现成需求/业务资料**（PRD、业务文档、会议纪要、工单、旧系统说明等，并记录到 `requirements_discovery.existing_materials[]`），避免重复盘问已有结论；再**针对缺口、歧义、冲突与未决项与用户沟通确认**（目标、范围/非目标、角色与主流程、数据对象与规则、边界异常、目标端与验收标准），记录真实问答到 `requirements_discovery`（`status: "CONFIRMED"`、`summary`、`questions_asked[]`；严禁代答或虚构）。
     - 同时必须**调研同类/竞品产品的需求与设计**，记录已核验来源、优缺点与可借鉴结论到 `competitor_research`（`status: "COMPLETED"`、`summary`、`products[]` 含 `name`/`reference`/`takeaways[]`；仅在纯内部/无同类可比场景时允许 `status: "NOT_APPLICABLE"` 并写明 `reason`）。
   - **全新开发 vs 基于现有代码开发确认（阶段 03 / 阶段 07 强制门禁）**：进入总体设计阶段（阶段 03 `docs/architecture/baseline-manifest.json`）与详细设计阶段（阶段 07 `.digoo/ir/changes/<id>.json`）时，必须**明确询问用户是全新开发（`greenfield`）还是基于现有代码开发（`existing`）**，并将真实问答写入 `development_mode`（`mode`、`status: "CONFIRMED"`、`summary`、`questions_asked[]`）；若选择 `existing`，必须在设计前**先阅读并理解现有代码**（架构/模块/入口/调用链/契约/约束），并补充 `codebase_understanding`（`status: "COMPLETED"`、`reviewed_paths[]`、`summary` 及可选 `key_findings[]`/`constraints[]`）。
   - **技术选型与外部接口资料沟通（阶段 03 / 阶段 07 强制门禁）**：进入阶段 03（`docs/architecture/baseline-manifest.json`）时，先检查仓库现有技术栈、依赖清单与 `toolchain-report.md`（记录到 `tech_stack_selection.existing_stack[]`），再与用户沟通确认未决的技术选型、约束与取舍（严禁私自拍板），写入 `tech_stack_selection`（`status: "CONFIRMED"`、`summary`、`choices[]`、`questions_asked[]`）；同时在阶段 03（或显式 `DEFERRED_TO_STAGE_07` 后于阶段 07）检查现有外部/第三方接口文档、SDK 与配置，并与用户沟通确认接口资料、鉴权、沙箱、错误码与回调，写入 `external_interfaces_review`（`CONFIRMED` 含 `materials[]` 与问答，或 `NONE` 含 `reason`）。
   - **无 UI 模式概念**：需求阶段（阶段 05）必须在 `.digoo/ir/changes/<id>.json` 中明确声明是否涉及前端页面开发（`has_frontend_ui: true|false`、`target_platforms`）以及是否暴露 API（`has_api: true|false`）。
   - 仅在 `full` 轨道的阶段 06（`06-ui-review`）判断：若本 Change 涉及前端页面开发，则执行阶段 06（先问询由用户提供原型 `user-provided` 还是生成原型 `generated`；若选择生成，继续问询使用哪个 MCP `mcp` + `mcp_server` 还是 `html` 生成；必须落盘具体原型 `reference` 路径/URL/画框 ID，通过 `digoo workflow set-design-source --reference <path-or-uri>` 记录并完成 `ui-audit.md`）；**原型完成后必须与阶段 05/02 需求逐项核对**（流程、角色、页面与动作、字段、业务规则、状态/异常、AC）：**若存在任何不一致，必须一条条与用户确认并修改**（`UPDATE_PROTOTYPE` 改原型、`UPDATE_REQUIREMENTS` 改需求 IR 并运行 `digoo ir render` 同步 `proposal.md`，或 `UPDATE_BOTH` 双方同步修改；严禁私自拍板、豁免或拖到阶段 07/08），并在 `.digoo/ir/changes/<id>.json` 记录 `prototype_consistency_review`（`status: "CONSISTENT"`、`checked_against[]`、`summary`、`discrepancies[]` 中每条含 `id`/`requirement_desc`/`prototype_desc`/`question`/`user_answer`/`resolution`/`modified_artifacts[]`/`status: "RESOLVED"`），**确认完全一致后才能结束阶段 06**；否则直接完成/跳过阶段 06 进入阶段 07。**阶段 06 输出的原型 HTML 是阶段 08/09 的 UI 唯一真源**（结构、样式、文案与全部状态含非主状态直接以原型为准；`design.md` 仅承载 API/状态机契约）。
   - 行为、旅程可达与原型保真门禁：
     - `ui-actions`/`journey-reachability`/`ui-wiring` 随 `has_frontend_ui` 启用：后端 API 原子拆分 ≠ 前端交互拆步，单次点击串联多 API 使用 `operation_sequence[]`；禁止静默修改原型交互（确需拆步必须写入已批准的 `ux_deviations[]`）；`pages[].component_path` 锚定组件级绑定与 `v-if` + 立即跳转不可达检测。
     - **严禁纸面 E2E 与静态顶替**：涉及前端页面的 Change 必须声明 `user_journeys[]` 并绑定至少一条正向 `component`/`e2e` 测试用例；`quality-gates.json` 需配置 `component_test_cmd` 或 `e2e_cmd`（引擎自动执行并落盘 `test-execution-receipt.json` / `independent-test-receipt.json`）；禁止用 `ui-wiring`、纯函数单测或手工自报顶替 `component`/`e2e`。
     - `full` 轨道涉及前端页面时，阶段 09 `visual-advisory` 为 **strict 阻断门禁**（必须产出覆盖全部 `PAGE-00N` 且无未解决差异的 `visual-check.json`；启用 `browser_replay_required: true` 时还须产出覆盖全部核心旅程的 `interactive_checks[]` 真实 DOM/网络回放证据）；`openapi-schema`/`backend-wiring`/`field-consistency-*` 随 `has_api` 启用。阶段 07 必须在 OpenAPI 冻结封闭 `enum`（动态字典须注明来源）并给全部 query 数组参数显式声明 `style`/`explode`；阶段 08 保持契约单一真源（优先生成客户端或统一全局 `paramsSerializer`）并对实时内部 API 未知 query 键/非法枚举值返回 400 Fail-Fast；阶段 09 走真实 HTTP 复核参数编码与 400 拒绝行为。
   - 基线与路线图：审批阶段 03 自动冻结基线（也可运行 `digoo workflow freeze-baseline`）；阶段 10 基线回写使用 `digoo workflow amend-baseline --action start|finish`；追加新路线图节点使用 `digoo workflow append-roadmap`。
5. **纵向闭环与独立真实环境验证红线**：阶段 08 按 `user_journeys[]` 逐条纵向闭环开发并使用 `digoo workflow diff-snapshot --change-id <cid>` 记录 `diff_sha256`；阶段 09（`09-independent-verify`）必须在独立只读会话中执行（`reviewer_identity != builder_identity`），**严禁走 stub/mock/fake/in-memory 验证**：`full`/`standard` 轨道强制硬阻断（不允许 `NOT_APPLICABLE`），必须记录真实环境 `verification_env`（`mode` 为 `real`/`local-live`/`staging`/`sandbox`/`production-canary`、`used_stubs: false`、真实 `target`，以及覆盖全部 `external_interfaces[]` 的 `external_interface_checks[]`）；`micro` 轨道保持轻量但同样禁止任何 stub/mock 顶替标记。**若缺少外部配置或必要测试数据**（先查现有 `fixtures/`/seed 脚本；仍缺少环境地址、沙箱/API 凭据、环境变量、测试账号/角色引用、样本 ID/文件、沙箱参数或写库清理约定等），必须**立即停下并与用户沟通、明确列出缺失项请用户提供脱敏数据/配置**，严禁猜测、伪造数据、回退 stub/mock 或将明文密钥/敏感生产数据写入证据 JSON。阶段 09 需独立复跑 `quality-tests`（配置了 `smoke_cmd` 时交叉核验 `smoke_status`）、复核 `diff_sha256`、逐条填写 `journey_checks[]` 可达性走查，并在 `full`/`standard` 轨道记录 `test_runs`。
6. **Agent 边界**：不自动装依赖、不提交、不打标签、不发布，不代业务/设计/架构负责人拍板未决规则。
