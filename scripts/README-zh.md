# 脚本

> 语言：简体中文 ｜ [English](README.md)

大多数脚本会根据自身位置解析项目根目录；`validate-openapi.sh` 的文件参数可以是绝对路径，也可以是相对于当前目录/项目根目录的路径。复制后，请把脚本放到项目根目录的 `scripts/` 文件夹下。检查脚本在匹配产物章节名/状态标记时同时接受英文规范名与中文对照名，因此产物可跟随用户语言，而模板保持英文优先。项目状态类命令（`workflow.py`、`next-step.py`、`baseline-governance.py` 与项目检查）在引入本工具包的业务项目仓库中运行；工具包仓库自身不携带任何项目状态。

阶段 Skill 与阶段 Prompt 一一配对。本地方法 Skill（例如 `competitor-research`、`opensource-reference-research`、`existing-code-impact-analysis`、`baseline-impact-classification`）在阶段内调用、不配阶段 Prompt；`check-package.py` 校验每个方法 Skill 都被 `method_policy` 引用，`check-method-evidence.py` 校验其阶段证据。

| 脚本 | 用途 | 通过意味着 | 不意味着 |
|---|---|---|---|
| `check-output-template-matrix.py` | 校验已登记的 L1/L2 模板路径是否存在 | 模板登记引用的是真实文件 | 模板内容完整且正确 |
| `agent-context.py --stage <id> [--change <change-id>] [--full]` | 打印精简的默认读取集（`input_policy.stage_profiles`）、按需清单，以及（带 `--full` 时）完整的审计输入。精简集超出建议值时只报警告并继续 | 精简包与建议预算可见 | Agent 确实读取了每个必需文件 |
| `stage-io-report.py [--check\|--out <path>]` | 生成/校验派生的阶段输入/输出概览，包括精简/按需画像 | 概览与权威契约一致 | 每个阶段的真实上下文都很小 |
| `gen-manifest.py --write\|--check` | 生成/校验 `process/TOOLKIT-MANIFEST.json`（vendored 集合与哈希） | 清单与工具包目录树一致 | 发布已打标签 |
| `check-layout.py --mode toolkit\|project\|auto` | 强制工作树所有权（工具包路径 vs 项目路径、托管块标记须独占一行） | 目录布局符合双仓库模型 | 项目内容正确 |
| `toolkit-sync.py init\|verify\|plan\|apply\|repair` | 在项目仓库内安装/升级 vendored 工具包；校验哈希、托管块与第三方文件 | 项目锁定版本与工具包发布一致，且只改动了工具包路径 | 项目业务工作正确 |
| `check-api-io-mapping.py <openapi> <mapping.csv> <catalog.csv> [--strict]` | 每个 OpenAPI operationId 映射到一个或多个具体 IO ID；DB 写后读闭环（有写 IO 的表须有读 IO，或在 `notes` 中写明 `write-only: <reason>` / `read-in: <source>`）在默认模式与 `--strict` 模式下都会强制校验，使独立 CLI 与 `check-design-assets.sh --strict` 退出码一致；`--strict` 额外要求 catalog 契约/证据字段完整并拒绝未被引用的 catalog 行；有意无 API 的变更必须声明 `x-api-scope: none` | 设计具有正确的业务行为或安全的事务语义 |
| `test-api-io-mapping.sh` / `test-api-io-mapping.py` | 临时正向/负向夹具验证 API→IO 检查器行为，包括显式无 API 范围与 DB 写后读闭环 | 基本检查器回归能被捕获 | 真实项目 API/IO 设计正确 |
| `check-acceptance.py <id>` | 验收结果、证据、评审人和 AC 行；UI Change 还需要逐 PAGE 的真实系统入口 + 设计来源引用（HTML data-node-id 或 Figma node）+ `figma-layout-check.json` PASS | 证据表没有待填字段并包含已接受的 AC 行；UI 验收针对运行中的系统和 UI 设计来源签署（HTML 评审入口或可选 Figma 文件；不含截图） | 业务验收确实合理 |
| `check-package.py` | Skill/Prompt 配对、frontmatter 与语法检查 | 包结构一致 | 内容/逻辑正确 |
| `check-output-consumption.py` | 正向：每个文件输出都有登记的消费者；反向：每个对更早输出的输入引用都已登记 | 输出/消费者映射双向闭合 | 下游语义正确 |
| `check-requirements.py [--strict]` | 声明的 workflow/story/AC/business-rule ID 与重复项 | 必需 ID 存在且声明唯一 | 语义完整性已被证明 |
| `check-roadmap.py [--strict]` | 按 `code-layout.json` 策略校验 `docs/product/proposal-roadmap.md`：`none` 仅校验旧版 ID/重复；`footprint` 校验 `Code Target` 位于布局 roots 下；`module-packages` 校验模块列（Primary Capability/Owner Module/Related Modules/Slice Type/Slice Coverage/Code Target/Demo Path/Slice Budget）并与 `capabilities.csv`/`modules.csv` 对照、校验已批准的 `## Roadmap Amendments` 行以及每个 Change/`active_changes` 引用均已登记 | 路线图结构一致且与注册表关联 | 优先级/业务价值正确 |
| `check-capabilities.py [--completed <change-id>]` | `module-packages` 下校验能力进度注册表 `docs/product/capabilities.csv`：恰好十列、每个能力唯一 owner、合法状态/域、owner 与 related slug 已登记于 `modules.csv`、`partial` 切片有 `remaining_slices`；`--completed` 要求 Change 在 `delivered_slices` 中且不在 `active_changes` | 注册表与模块、域和路线图结构一致 | 业务优先级/完成判断正确 |
| `check-modules.py [--completed <module-slug>]` | `module-packages` 下校验模块归属注册表 `docs/product/modules.csv`：恰好九列、路径唯一且以 `code-layout.json` root 开头、`shared_paths` 位于模块内、能力归属/托管一致、ACTIVE/DELIVERED 模块存在 `<path>/MODULE.md` 模块卡；`--completed` 要求 DELIVERED 且无活跃能力 | 模块注册表与模块卡结构一致 | 模块边界在架构上正确 |
| `check-change-footprint.py <change-id> [--declaration-only\|--verify]` | `--declaration-only`（07）对照 `modules.csv`/`capabilities.csv`/`code-layout.json` 校验 `### Implementation Slice`；差异模式（08）写入 `design/evidence/implementation-diff.json` 并要求每个变更路径位于拥有/集成路径内（执行 shared/frozen 规则）；`--verify`（09）对照 `implementation-base.json` 重算差异并比较路径集合与 `diff_sha256`；`strategy=none` 以显式标记跳过 | 切片声明有效，落地差异与声明 footprint 及存储证据一致 | 实现行为正确性 |
| `implementation-snapshot.py <change-id> [--force --reason <text>]` | 阶段 08 入口快照：`git rev-parse HEAD`、经共享排除规则后的逐文件 SHA-256 与指纹，写入 `design/evidence/implementation-base.json`；仅可通过 `--force` 加非空理由覆盖 | footprint 差异的基线存在且由脚本生成 | 工作区干净或快照已评审 |
| `code-context.py <change-id>` | 阶段 08 检索闭包：读取切片与注册表并写入 `design/context-manifest.json`（`read_set`/`not_needed`/`missing`）；不是门禁；`strategy=none` 时跳过且不写文件 | 必需读取集与缺失输入可见 | 实现者确实读取了每个文件 |
| `check-required-files.sh [--strict]` | 基线文件存在性与占位符警告（豁免 process/ 政策文档与行内代码片段） | 必需基线文件存在；严格模式拒绝正式产物中的占位符 | 需求/架构合理 |
| `new-change-assets.sh <id>` | 在不覆盖文件的前提下为既有 Change 添加补充设计/证据模板 | 自定义资产骨架存在 | OpenSpec 产物已创建/有效 |
| `check-design-assets.sh <id> [--strict] [--lint-api]` | `design.md` 五个章节、追踪矩阵、条件性 OpenAPI/API→IO/catalog，以及 UI 变更的 Figma 审计 + `figma-code/`/`figma-layout.csv`/`ui-actions.csv` | 统一设计资产存在且 API→IO/Figma 几何/UI 动作引用一致 | 设计质量与运行时行为正确 |
| `check-change.sh <id> [--no-openspec]` | Change 结构/tasks/specs 与 OpenSpec 校验 | Change 结构校验通过 | AC/业务完整性已被证明 |
| ~~`check-inventory.py --change <id> [--strict]` or `--change <id> --no-ui --reason "..." --strict`~~ | 已于 2026-11-19 移除：历史 Change 的遗留 page/block/event CSV 检查器不再需要；移至 `_trash/2026-11-19/scripts/` 以留档 | N/A | N/A |
| ~~`check-stage06a.py --change <id>`~~ | 随 Figma-only 阶段 06 重写而移除；移至 `_trash/2026-11-11/scripts/legacy/` 以留档 | N/A | N/A |
| ~~`build-figma-source.py --change <id>`~~ | 随 Figma-only 阶段 06 重写而移除；移至 `_trash/2026-11-11/scripts/legacy/` 以留档 | N/A | N/A |
| ~~`scripts/legacy/build-figma-handoff.py`~~ | 已被 `design/figma-audit.md` + `figma-code/` + `figma-layout.csv` 取代；移至 `_trash/2026-11-19/scripts/legacy/` 以留档 | N/A | N/A |
| `check-design-sections.py --change <id> [--slice-only]` | 完整模式：`design.md` 五个统一章节及必需子章节，包括 `### 响应式与视口规则` / `### 页面几何与保真断言`；UI Change 必须具有填写了 `route`/`dom_selector` 的 `figma-layout.csv` 与 `ui-actions.csv`（`### 事件处理` 未引用 `ui-actions.csv` 中的真实 `element_id` 时输出 WARN）。`--slice-only` 仅校验 `## Design Decisions` 与 `### Implementation Slice`（07→08 硬门禁），跳过其余章节与所有 UI 检查 | 详细设计不只是标题外壳，运行时断言/UI 动作映射可执行，模块切片声明有效 | 字段语义正确 |
| `check-interface-catalog.py --change <id> [--strict] [--require-native]` | 跨边界接口目录：必需字段、HTTP_API ↔ OpenAPI operationId 双射、每接口 TEST 与追踪行；`--require-native` 要求存在 `NATIVE_BRIDGE` 行 | 接口清单结构闭合且测试/追踪已链接 | 契约与运行时行为正确 |
| `check-method-evidence.py --step <id> --evidence <json>` | 根据契约 `method_policy`（每项含 `level: hard | advisory`）校验阶段证据的 `methods` 块：仅 `hard` 技能缺失/无效时阻断，`advisory` 技能只输出 `WARN:`。不强制问题/备选/决策数量，也不做主题关键词匹配 | 阻断级方法证据已记录并引用真实产物 | 问题是否明智或决策是否正确 |
| `check-question-coverage.py --step <id> --evidence <json>` | 校验可选的阶段证据 `question_coverage` 块：每条状态与必需字段、重复 item_id、真实 `landing`/`open_question` 路径。清单只是建议，不要求固定条目列表，允许未知 item_id | 记录的问题已落到真实工件或明确分类 | 答案是否正确；方法证据仍独立 |
| `test-question-coverage.py` | 问题覆盖检查器的正向/负向夹具 | 检查器回归能被捕获 | 真实项目答案正确 |
| `test-interface-catalog.py` | 接口目录检查器的正向/负向夹具 | 检查器回归能被捕获 | 真实项目接口正确 |
| `test-quality-gates.py` / `test-static-analysis.py` / `test-code-review-static.py` | 质量门禁结构、静态分析运行器/检查器与代码审查静态行的正向/负向夹具 | 检查器回归能被捕获 | 真实项目规则与证据正确 |
| `check-reference-research.py --strict` | 阶段 02 参考研究：HARD 门禁要求至少 1 条真实来源 URL、存在参考产品时至少 1 个同类产品、重大偏差须用户确认（确认人+日期）；推荐数量阈值（3 问题 / 3 来源 / 2 对比 / 2 偏差行）降级为非阻断 `WARN:` | 研究记录具备真实来源且重大偏差已有用户确认 | 研究结论正确 |
| `check-ui-actions.py --change <id> [--strict]` | 阶段 07 UI 动作映射：`design/ui-actions.csv`（精简 12 列模式，同时兼容旧版 16–20 列）覆盖所有交互控件以及每页强制的页面数据初始化（`element_type=lifecycle`）；对照 `figma-layout.csv` 与 `design/ui-html/`（或 `figma-code/`）交叉检查漏项；每行映射到 `navigate`、`api`（存在于 `api/openapi.yaml`）、`local-ui` 或用户确认的 `local-only`（`notes` 含 `confirmed:`）；无 UI 时以 N/A 通过 | 所有交互控件与页面初始化生命周期均已登记并映射；缺失页面初始化或未确认 `local-only` 时 `--strict` 失败 | 控件运行时行为正确 |
| `test-ui-actions.py` | UI 动作检查器的正/负向回归用例 | 已覆盖检查器回归 | 真实 UI 动作正确 |
| `test-capabilities.py` / `test-modules.py` / `test-change-footprint.py` / `test-code-context.py` / `test-implementation-snapshot.py` / `test-gate-common.py` / `test-roadmap.py` / `test-design-sections.py` | 能力/模块注册表、切片/footprint、上下文清单、入口快照、共享 `gate_common.py` 解析器与路线图/设计门禁的正向/负向夹具 | 检查器回归能被捕获 | 真实模块边界与实现正确 |
| `check-architecture-baseline.py --strict` | 阶段 03 既有系统与第三方基线：`现有系统二开约束` 记录代码访问，`第三方接口依赖清单` 与 `第三方接口与集成约定` 存在，第三方数据流存在，且 `LEGACY-*`/`EXT-*` 约束已登记 | 既有系统/第三方访谈结果写入架构基线并登记 | 约束本身在技术上正确 |
| `test-architecture-baseline.py` | 架构基线检查器的正向/负向夹具 | 检查器回归能被捕获 | 真实架构内容正确 |
| `check-output-context.py --stage <id> [--change <change-id>]` | 按 `output_policy.summary_budgets` 的建议行/字符预算检查既有 summary/evidence 文件；默认只报警告，`--strict` 才作为失败 | 摘要输出保持简洁并引用上游而非复制 | 输出内容语义正确 |
| `test-output-context.py` | 输出预算检查器的正向/负向夹具 | 检查器回归能被捕获 | 真实阶段输出简洁 |
| `test-agent-context.py` | 精简包建议值的正向/负向夹具 | 检查器回归能被捕获 | 真实阶段上下文符合建议值 |
| `check-api-traceability.py --change <id> [--strict]` | 每个 OpenAPI operationId 在 traceability.csv 中链接到 PAGE/EVT/AC | API 到 UI/AC 的追踪已闭合 | API 行为正确 |
| `check-test-cases.py --change <id> [--strict]` | TEST ID 唯一性、必需字段、AC/page/operationId/IO 覆盖（PAGE 来自 figma-audit.md；BLOCK 可选），以及 traceability.csv 中链接的 TEST ID | 测试用例矩阵结构完整 | 测试断言确实通过 |
| `check-figma-audit.py --change <id> [--strict] [--require-framework]` / `--no-ui\|--requirements-direct --reason "..." --strict` | 轻量阶段 06 UI/原型交接检查：设计来源 APPROVED、`PAGE-###` 平台索引、双向 `## 需求覆盖` 及强制 6 维「需求与 UI 一致性检查」+ 差异清单（`design/evidence/ui-review.md` 或内联）经用户评审签收（`APPROVED`/`APPROVED_WITH_DIFFS`）；设计稿内部结构由设计软件/Skill 保证，`figma-layout.csv` 可选 | 需求覆盖与 6 维一致性核对已完整执行并经用户审阅签收 | 设计稿内部视觉美感或工具格式（由设计软件/Skill 保证） |
| `check-figma-layout.py --change <id> --base-url <url> --viewport 1440x900 [--out <json>] [--storage-state <file>]` | **阶段 09 非硬门禁（Advisory）**视觉几何参考检查：当可选 `design/figma-layout.csv` 存在时，按各 PAGE 视口用 Playwright 测量 DOM 并输出 `independent-figma-layout-check.json` 供阶段 10 人工验收参考 | 客观量测视觉偏差且不阻断阶段 09/10 流程 | 微小像素偏差是否可接受（由阶段 10 人工验收拍板） |
| `check-design-tokens.py --change <id> --tokens <token.css>` | **阶段 09 非硬门禁（Advisory）**静态比对 UI 令牌值（`design/ui-html/tokens.css` 或 `figma-audit.md`）与项目 CSS 自定义属性 | 令牌差异作为参考提示汇总到阶段 09 报告中，不阻断流转 | 布局结构或组件库样式覆盖是否合理 |
| `check-traceability.py --file <csv> [--strict]` | 追踪 CSV 列、重复链接与状态 | 追踪边结构合理 | 所有语义覆盖都存在 |
| `validate-openapi.sh <file>` | Redocly OpenAPI lint | Linter 接受该契约 | 业务语义正确 |
| `test-all.sh <dir>...` | 运行检测到的测试入口（仅测试；lint 与静态分析由 `run-quality-gates.py` 运行） | 所有请求的检测到的测试命令均已通过 | 除非另行执行，否则 lint/build/E2E/静态分析未运行 |
| `verify-before-completion.sh <id> [--openapi <文件>] [--test-dir <目录>]... [--skip-tests] [--skip-smoke] [--skip-static] [--stack <id>]... [--all-stacks] [--smoke-only]` | 运行严格 OpenSpec、diff 及可选 API 检查，并在一个或多个 `--test-dir` 根下运行检测到的测试（未给测试目录且未显式 `--skip-tests` 时退出 2；`STATIC_IDENTITY` 指定记录的静态分析身份）；`docs/architecture/quality-gates.json` 存在时，受影响栈由变更文件推断，若变更文件为空则回退到 Change `Implementation Slice` 的 Owned/Integration 路径（仍无法匹配时按 fail-closed 退出，除非显式 `--stack`/`--all-stacks` 或 `--skip-tests`/`--skip-smoke`），运行配置的测试/冒烟（写出 `design/evidence/smoke-check.json` 与 `smoke-logs/<stack-id>.log`），运行 `check-ui-wiring.py`（UI Change）与 `check-backend-wiring.py`（存在 `api/openapi.yaml` 时），并运行静态门禁运行器与检查器（`--smoke-only` 仅运行冒烟并重新生成冒烟证据；显式 `--skip-static` 不属于完整验证） | 配置的检查已成功运行（适用时包含前后端接线与静态门禁） | 人工验收/发布批准完成 |
| `check-backend-wiring.py --change <id> [--src-root <目录>]... [--independent --identity <验证者> --builder-identity <实现者>]` | 阶段 08/09 后端响应接线门禁：扫描后端源码目录（自动从 `quality-gates.json` `stacks` 或常见后端目录解析），拦截响应/视图构造器对 OpenAPI 业务字段硬编码占位字面量（`Map.put`、`Map.of`/`Map.entry`、DTO/VO setter 与 builder、字典/Map 下标赋值）、使用裸 `Map<String, Object>` 拼装业务响应以及在 Controller `@RequestBody`/`@*Mapping` 中直接暴露数据库实体（`*DO`/`*PO`/`*Entity`），写出 `design/evidence/backend-wiring-check.json`（`--independent` 时写出 `independent-backend-wiring-check.json`）并输出修复指引 | 扫描的后端源码中未发现硬编码 OpenAPI 响应字面量、裸 `Map` 业务响应或直接暴露 DB 实体 | 领域查询语义或持久化迁移完全无缺陷 |
| `check-code-review.py --change <id> [--strict]` | 阶段 09 统一独立代码审查（`design/evidence/code-review.md`）：校验真实头字段（`Reviewer/tool != Builder identity`）、批准结论、findings/status、无 TODO/PENDING；所有前端 UI 模式强制校验 `ui-wiring-check.json` PASS（视觉 `figma-layout-check.json` 仅为非阻断提示）；启用质量门禁时校验 `static-analysis.json` PASS | 阶段 09 统一代码审查证据结构完整且适用接线/静态结果经机器校验 | 审查发现技术上正确 |
| `gen-verification-bundle.py --change <id> --verifier <id> --builder <id> [--base-commit <sha>] [--test-run ...]` | 阶段 09 机械证据聚合器：从 `independent-test-execution-check.json`、`independent-ui-wiring-check.json`、`independent-figma-layout-check.json`、`implementation-diff.json` 与 `user-stories.md` 自动组装 `independent-verification.json` 并渲染 `independent-verification-report.md` | 结构化验证 JSON 与报告与机器证据严格一致，消除手抄 | 独立代码审查深度与业务语义缺陷排查充分 |
| `gen-acceptance.py --change <id> --reviewer <name> [--live-url <url>]` | 阶段 10 验收单机械渲染器：从阶段 09 PASS 证据自动渲染 `design/evidence/acceptance.md` 的 AC/UI/静态分析表 | 验收单准确反映阶段 09 已核验的机器证据 | 业务人工签收本身是否合理 |
| `check-quality-gates.py --root <项目根> [--strict] [--require-materialized]` | 校验 `docs/architecture/quality-gates.json`：schema/policy 完整性、blocking 栈/工具、安全的仓库相对根路径、栈相对配置、离线安全命令；`--strict` 交叉核对 `technology-decisions.md`；`--require-materialized` 要求栈根与配置文件存在且 SHA-256 可读。文件不存在时报告 `QUALITY_GATES_NOT_ADOPTED` 并退出 0；带 `--require-materialized`（已采用模式）则视为缺失错误 | 门禁选型与结构有效；技术选型提及每个栈语言 | 选定规则在技术上正确或已获批准；冻结批准仍属基线治理 |
| `run-quality-gates.py <change-id> --output <证据路径> [--root <项目根>] [--identity <名称>] [--builder-identity <名称>] [--independent] [--stack <id>] [--source-revision <rev>]` | 读取冻结门禁与 Change 级豁免文件，探测每个工具但绝不安装，在栈根目录按超时运行每个 blocking 命令，在 `design/evidence/static-analysis-logs/` 下按工具捕获日志（文件名取自净化后的栈根目录），并原子写入 `design/evidence/static-analysis.json` | 结论为 PASS，每个 blocking 栈/工具一条干净结果且有真实日志；`--independent` 记录不同的 verifier 与 builder 身份 | 项目代码质量在选定规则之外是否正确；工具缺失为 BLOCKED，绝不跳过 |
| `check-static-analysis.py --change <change-id> [--root <项目根>] [--evidence <路径>] [--expect-independent] [--strict]` | 对照当前门禁文件与 Change 级豁免校验静态证据：门禁哈希漂移、每个 blocking 栈/工具一条结果、全部退出码 0、日志在仓库内且存在、栈相对配置哈希、豁免有效（`policy.waiver.allowed`、审批人、过期在 `policy.waiver.max_days` 内）、结论 PASS；`--expect-independent` 要求身份不同 | 静态证据可机器校验，且与冻结门禁和豁免一致 | 内联抑制标记是否合理（由 09 人工审计）或工具规则本身是否正确 |

当脚本无法运行必需检查时，它们会有意地 fail-closed。如果仓库不使用 Bash/WSL/macOS/Linux，请针对 Windows PowerShell 进行适配。

| `workflow.py status` | 展示工作流状态（v2：项目泳道 + 全部 Change 泳道） | 状态 JSON 可读取且泳道阶段 ID 合法 | 业务产物真实完成 |
| `workflow.py check-entry --step <id> [--change-id <id>]` | 泳道进入守卫，核验依赖/审批/阻断/上游 SHA-256 handoff；v2 在 05 与 08 入口再次核对提案依赖 | 泳道满足进入条件 | 当前阶段产物质量正确 |
| `workflow.py check-methods --step <id> --evidence <json>` | 校验 evidence 的 `methods` 块（02–10）；`transition` 也会自动调用 | 方法证据已记录且引用真实产物 | 问题质量与决策正确性 |
| `workflow.py check-coverage --step <id> --evidence <json>` | 校验可选的 evidence `question_coverage` 块；`request-review` 和 `transition` 也会自动调用 | 记录的问题已落点或明确分类 | 答案质量与决策正确性 |
| `workflow.py finish-stage --step <id> [--change-id <id>] [--summary <text>] [--static-identity <id>] [--tokens <css>] [--base-url <url>]` | 单命令阶段收尾：原子串行执行 `check-stage.py` → `gen-stage-evidence.py --force` → `workflow.py request-review` → `render-handoff.py`；任意门禁失败立即阻断且不写入 `pending_approvals` | 全部阶段门禁通过、证据与评审包哈希已锁定、交接报告已就绪 | 仍须等待用户明确批准后执行 `approve --transition` |
| `workflow.py request-review --step <id> [--change-id <id>] --evidence <json> --summary <text>` | 阶段完成后登记待评审（自动豁免 opt-in 审计、非适用 UI 与 `footprint` 可选产物）：汇总检查日志与 advisory 警告到评审包，输出 `HANDOFF_REPORT_CMD`，写入该泳道 pending_approvals 且 `current_step` 不前进 | 送审状态、提示项与产物哈希已记录 | 产物质量正确 |
| `render-handoff.py --step <id> [--change-id <id>] [--evidence <json>] [--out <md>]` | 直接从 stage evidence、评审包、基线 manifest 与基线影响卡自动渲染精简阶段交接报告（自动生成产物/门禁退出码/警告/基线表格，AI 只需填写 `## Reviewer Focus` 决策、风险与待决问题） | 交接表格与真实证据/退出码一致，消除手抄误差 | 决策与风险摘要语义是否充分 |
| `workflow.py approve --step <id> [--change-id <id>] --approver <name> [--approved-at <date>] [--evidence <file>] [--note <text>] [--transition]` | 记录用户明确批准，省略 `--evidence` 时自动生成标准 `*-approval.md`，省略 `--approved-at` 时默认取当天 UTC 日期，写入带 `change_id` 的 approvals_history、清除该泳道待评审，支持 `--transition` 一步推进，并在审批阶段 03 时提示 `freeze --promote-drafts` 前置命令 | 用户审批已登记 | 审批身份由脚本认证 |
| `workflow.py set-project-name --name <name>` | 更新 `workflow-state.json` 中的 `project_name`（拒绝 `PENDING`/`TODO`/`TBD`），无需手工编辑状态文件 | 项目名已写入工作流状态 | 项目名与外部治理一致 |
| `workflow.py set-approval-policy --policy <standard\|risk-based> --reason <text> [--by <name>]` | 设置状态级 `approval_policy`；`risk-based` 让低风险阶段 01/04/08 快车道通过，高风险阶段（含 06/09）仍需审批。任一泳道存在待评审项时拒绝 | 策略变更已记录，待评审项不受影响 | 用户确实授权了策略 |
| `workflow.py set-ui-mode --mode <design-first\|requirements-direct\|mixed\|no-ui> [--platform-mode <p>=<mode>...] --reason <text> [--by <name>]` | 设置项目 `ui_mode`（及 `mixed` 分端 `ui_platform_modes`）并同步写入 `workflow-state.json` 与草稿态 `baseline-manifest.json`（阶段 03 起权威生效）；存在待评审项或基线已 FROZEN 时拒绝 | UI 策略已记录并由 `gate_common.resolve_ui_context()` 在阶段 03–10 统一解析 | 分端配置与项目实际范围一致 |
| `workflow.py set-governance-profile --profile <unified\|lite\|standard> --reason <text> [--by <name>]` | 兼容命令（已弃用）：将 `unified`、`lite`、`standard` 统一归一化到单一 `unified` 治理标准 | 旧调用脚本平滑兼容 | 已不再区分独立治理档位 |
| `workflow.py transition --step <id> [--change-id <id>] --evidence <json>` | 校验契约声明的全部文件型输出、门禁、审批，生成下游 handoff 并原子推进泳道；05→07 在 `no-ui` / `requirements-direct` / 纯直出 `mixed` 下自动跳过阶段 06，07 获取实现租约，10 标记 ACCEPTED 并释放租约 | 阶段证据通过且泳道状态推进成功 | 人工审批身份由脚本认证 |
| `workflow.py reopen --step <id> [--change-id <id>] --reason <text>` | 泳道返工回退：移除目标阶段及其泳道内下游闭包，只作废该泳道审批并失效其 handoff；返回该泳道目标阶段 | 回退完成并记录 reopen_history | 不校验返工后产物质量；存在 ACTIVE 泳道时不得重置项目阶段 |
| `workflow.py skip-stage --step <id> [--change-id <id>] [--mode <no-ui\|requirements-direct>] [--evidence <json>\|--reason <text>]` | 跳过条件阶段 06（适用于 `no-ui`、`requirements-direct` 或仅含直出端的 `mixed` Change，省略 `--mode` 时由 `resolve_ui_context()` 自动推断）；自动覆盖未编辑的 `PENDING` 模板 `figma-audit.md` 并清理未改动的 `figma-layout.csv`（`no-ui` 同时清理 `ui-actions.csv`），运行 `check-figma-audit --strict --no-ui\|--requirements-direct` 并生成 skip handoff | 跳过审计检查通过且跳过记录存在 | 仅条件阶段；`design-first` 端仍须完整阶段 06 评审 |
| `workflow.py reset-state --reason <text>` | 管理性重置到 `01-project-bootstrap`：归档旧状态，清空项目/Change 泳道、审批与基线索引，失效全部 handoff | 重置记录与归档存在 | 仅限用户明确指示；会破坏当前流程位置 |
| `workflow.py upgrade-state --reason <text>` | 单向、幂等的 v1→v2 转换：01–04 进入项目泳道，活动 05–10 进入 Change 泳道，并备份旧状态 | 备份存在且 schema 为 2.0 | 不校验产物质量 |
| `workflow.py start-change --change-id <id> [--retry-abandoned] [--waive-dependency <dep> --reason <text> --by <user> --evidence <path>]` | 进入 05 的唯一入口：校验项目完成、基线冻结、roadmap 登记、重复/已放弃状态与提案依赖门禁（ACCEPTED + 传递闭包）；创建泳道并登记 `active_changes` | 依赖已交付或用户显式豁免且留证据 | 豁免/审批身份由脚本认证；BROKEN 链不可豁免 |
| `workflow.py list-changes` | 只读 JSON：项目/Change 泳道、当前阶段、待审批/阻断、依赖与实现租约 | 状态可读取 | 不判断产物质量 |
| `workflow.py next-change --change-id <id>` | 兼容别名：上一个泳道 ACCEPTED 时委托给 `start-change` 门禁并启动下一个 Change | 上一个 Change 已 ACCEPTED 且新 Change 通过启动门禁 | 按 Change 调度以 `start-change` 为准 |
| `workflow.py abandon-change --change-id <id> --reason <text>` | 未验收放弃泳道：标记 ABANDONED、作废其审批、失效 handoff、移除活动登记、释放租约并记录 `abandoned_changes` | 泳道匹配且无待审批/阻断 | 不删除或归档 Change 目录 |
| `workflow.py sync-baseline-index` | 从 baseline-manifest.json 同步 workflow-state.json 的基线版本/状态索引 | 状态索引与机器权威 Manifest 一致 | 不冻结或修改基线本身 |
| `workflow.py handoff-verify --manifest <json>` | 校验交接包文件 SHA-256 | 交接文件未变化 | 文件语义正确 |
| `update-capabilities.py --change <id> --action add\|remove` | 在主要能力的 `active_changes` 单元中加入/移除 Change；注册表存在时由 start-change、10 验收和 abandon-change 自动调用 | CSV 表头/列保持不变且单元操作幂等 | 不代替能力归属决策 |
| `check-independent-verification.py` | 校验阶段 09 独立验证报告与结构化证据：强制校验 AC/tests/revision/read-only/findings/static_checks 以及全前端 UI 的 `ui_wiring_check`（指纹复用或独立重跑）；`layout_checks` 与 `advisory_ui_checks` 仅作为非阻断视觉参考提示 | AC/测试/接线/修订/只读/问题满足 PASS 规则，同时透出视觉参考偏差 | 无法证明 Verifier Agent 身份确实独立 |
| `workflow.py handoff-create --from-step <id> --to-step <id> --evidence <json>` | 从原阶段已批准 evidence 恢复丢失的交接 manifest；必须提供 `--evidence`，不再接受 `--file` | 重新校验原始输出/门禁/审批并重建哈希 | 不可绕过原阶段失败门禁；09 必须保留独立验证 checker 证据 |

| `baseline-governance.py audit [--require-frozen]` | 校验机器 Manifest、域状态、文件/注册表 SHA-256、约束 ID/来源/审批；`--require-frozen` 用于功能阶段 | 基线元数据与文件完整性通过 | 不等于企业身份认证；需配合 CI/受保护分支 |
| `baseline-governance.py init-binding --change-id <id>` | 在统一治理下从冻结基线生成 Change 约束绑定（绑定所有非 `critical: false` 的 ACTIVE 约束） | 初始绑定完整生成 | 适用性、设计结论、证据和审批仍需人/Agent填写 |
| `baseline-governance.py check-change --change-id <id> --phase <requirement\|design\|implementation\|acceptance>` | 按阶段检查基线快照、约束覆盖、例外审批、设计和实现证据、rebase 结论 | 当前阶段无基线治理阻断 | 不证明业务判断正确；证据语义仍需独立审查 |
| `baseline-governance.py open-amendment --request-id <id> --domains <csv>` | 冻结前置修订状态，阻断功能门禁 | 修订窗口已打开 | 不负责自动审批或自动升级版本 |
| `baseline-governance.py refresh-hashes` | 在 DRAFT/UNDER_AMENDMENT 状态刷新基线文件与约束目录哈希 | 哈希登记已更新 | FROZEN 状态下拒绝执行 |
| `baseline-governance.py refresh-binding --change-id <id>` | 完成 REBASE_COMPLETED 审核后刷新 Change 快照，重置变更域判定并撤销旧绑定审批 | Change 进入重新评审 | 不会替代人工重新批准 |
