# Superpowers 技能映射

> 语言：简体中文 ｜ [English](SUPERPOWERS-MAPPING.md)

本工具包内置的阶段 Skill 与确定性校验脚本是**自包含**的。外部 Superpowers 插件仅为**可选外挂**，不再要求安装或预先加载 `using-superpowers`。真正高价值的实践——02/03 阶段的结构化澄清与方案取舍（`brainstorming`）以及 08–10 阶段的新鲜命令证据原则（`verification-before-completion`）——已直接内化进对应阶段 Skill 与脚本，避免两套技能叠加消耗 token 或产生指令冲突。

| 阶段 / 活动 | 工具包权威机制 | 可选外部 Superpowers 对应项（非必需） |
|---|---|---|
| 02 需求 / 03 架构 | 阶段 02/03 Skill 内置 `brainstorming` 规则 + 本地 `competitor-research` / `opensource-reference-research` | `brainstorming`（仅当用户明确要求独立设计文档时） |
| 04–06 路线图 / 提案需求 / UI | 先推断标 `ASSUMED: <依据>` + 本地 `baseline-impact-classification`（05 硬门禁）；仅在存在真实歧义或复杂状态机时做方案对比 | — |
| 07 详细设计 | 统一 `design.md` + `### Implementation Slice` + `tasks.md` + `test-cases.csv` + 本地 `existing-code-impact-analysis` / `opensource-reference-research` | —（`writing-plans` 与 07 既有契约重复，已移除） |
| 08 实现与代码审查 | 阶段 08 Skill + 确定性脚本（`verify-before-completion.py`、`check-test-execution.py`、`check-ui-wiring.py`、`check-code-review.py`）+ 鉴权/会话红灯先行规则 | `systematic-debugging`（复杂根因排查时可选） |
| 09 独立验证 / 10 验收 | 内置 `verification-before-completion` 证据原则（真实命令与新鲜退出码）+ 本地 `baseline-impact-classification`（10 硬门禁）+ `check-independent-verification.py` | `systematic-debugging`（只读复现根因） |

不得声称调用了未实际加载的外部 Superpowers 技能；内置阶段方法可直接在 `methods` 中记录为 `mode=stage-scoped` 或 `mode=equivalent`。

## OpenSpec 参与矩阵

OpenSpec 在本项目中既是“规格与校验系统”，也是可用的“探索/修订方法”。但它的 `propose` 会一次性生成 proposal/specs/design/tasks，和本项目 05/06/07 的分阶段门禁冲突，因此必须区分允许与禁止。

| 阶段 | 必须执行（真实命令） | 允许（有边界） | 禁止 |
|---|---|---|---|
| 02 需求业务梳理 | `openspec list --specs` 并读取相关规格 | `openspec-explore` 只读思考（不得创建 Change、不得写代码） | `openspec new change`、`openspec-propose` |
| 03 总体架构 | `openspec list --specs`、`openspec list --changes` | `openspec-explore` 只读比较架构/边界 | `openspec new change`、`openspec-propose` |
| 04 提案拆分 | `openspec list --specs`、`openspec list --changes` | `openspec-explore` 只读；批准后逐个 `openspec new change` | 审批前 `openspec new change`、`openspec-propose` |
| 05 提案需求 | `openspec status --change`、`openspec list --specs`、`openspec instructions <artifact> --change --json`、`openspec validate --strict` | `openspec-explore`（当前 Change 范围内）；`openspec-update-change`（需求修订，需重新评审） | `openspec-propose`；跳过 05 直接创建 Change 产物 |
| 06 Figma | `openspec status --change`、读取已批准 specs | `openspec-explore` 只读澄清交互 | `openspec-propose`、`openspec-update-change`（需求变化须回 05） |
| 07 详细设计 | `openspec status --change`、`openspec instructions design --json`、`openspec validate --strict` | `openspec-explore`（设计歧义时）；`openspec-update-change`（仅设计决策一致性，需重新评审） | `openspec-propose`；用 design 反向覆盖已批准行为 |
| 08 实现 | `openspec instructions apply --json`、`openspec status --change`、`openspec validate --strict` | 读取 tasks/specs/design；不得改规格 | `openspec-propose`、`openspec-update-change`（规格冲突须暂停回 05/07） |
| 09 独立验证 | `openspec status --change`、`openspec validate --strict` | 只读规格/设计/tasks | `openspec-propose`、`openspec-update-change`、`openspec-sync-specs` |
| 10 验收归档 | `openspec validate --strict`；用户批准后 `openspec archive` | `openspec-sync-specs`（如需先同步主规格） | `openspec archive -y`、未批准归档、`openspec-propose` |

## 阶段内方法模式（内置 stage-scoped 澄清）

外部 Superpowers `brainstorming` 要求写独立设计文档并单独获批，会与本项目阶段载体冲突并增加额外上下文开销。因此本工具包已将核心澄清方法**直接内化**到阶段 02、03（以及 05/07 在存在真实歧义时按需触发）：

1. 先识别未决盲点（可明确推断的标 `ASSUMED: <依据>` 供评审确认，无法判断才提问），在关键分歧上对比 ≥2 个备选方案并记录取舍。
2. 把澄清问题、备选、决策与未决项直接写入阶段已有产物（`technology-decisions.md`、`decisions.md`、`design.md` 的 `### 关键决策与权衡`、`open-questions.md` 等），不另写 `docs/superpowers/specs/` 设计文档。
3. 阶段 `request-review` + 用户明确批准即为唯一批准，不增加第二套审批。
4. 只有用户明确要求“独立 Superpowers 设计文档”时，才调用外部 `brainstorming` 流程；此时在交接报告中说明编外文档路径，并保持阶段产物为权威。

## 阶段沟通清单（先推断后确认）

> 当仓库或输入材料已能明确判断时，Agent 可直接采用，并在阶段产物与交接报告中标注 `ASSUMED: <依据>`，由阶段评审确认；无法判断时才先向用户提问。代码不可访问时仍为 `BLOCKED`。

### 03 项目总体架构

- 系统来源：新系统、基于现有系统二开、还是混合（仓库/输入可明确判断时直接采用并标 `ASSUMED: <依据>`；否则先问）。
- 若二开：要求代码地址（仓库/本地路径/分支/commit），实际探索代码结构、技术栈、模块边界、API/数据模型、构建/测试/发布命令、既有规范与技术债；写入 `technology-decisions.md` 的“现有系统二开约束”，并转换为 `constraint-registry.json` 的 `LEGACY-*` 约束；代码不可访问时 BLOCKED。
- 第三方接口：列出提供方、用途、协议、鉴权、SLA/配额、沙箱/测试账号、审批、数据共享/隐私、错误/超时、责任人；写入“第三方接口依赖清单”、`data-flows.md` 的 EXTERNAL 数据流、`api-conventions.md` 的“第三方接口与集成约定”；无则 NONE + 理由。

### 07 详细设计

- 变更类型：修改现有功能代码，还是新功能开发（仓库/输入可明确判断时直接采用并标 `ASSUMED: <依据>`；否则先问）。
- 若修改现有功能代码：要求代码地址（仓库/路径/分支/commit），实际探索文件/类/函数/数据结构/测试/迁移；写入 `design.md` 的 `### 现有代码变更影响`（文件/类/函数/接口/表/测试、修改策略、兼容性、迁移/回滚、风险、验证方式）；代码不可访问时 BLOCKED。
- 第三方接口：与 03 清单核对；每个第三方接口在 `interface-catalog.csv` 建 `THIRD_PARTY_API` 行，记录 provider/协议/鉴权/输入输出/错误/超时重试幂等/SLA/配额/沙箱/数据共享隐私/test_ids/owner；测试在 `test-cases.csv` 的 `interface_ids`/`fakes_env` 覆盖沙箱、模拟器或人工验证。

## 方法证据

02–10 的阶段 evidence 记录 `methods` 块（skill/mode/questions/alternatives/decisions/open_questions/artifact_section/evidence）。策略见 `process/STEP-ARTIFACT-CONTRACTS.json` 的 `method_policy`（每项声明 `level: hard | advisory`）；单独校验命令：

```bash
python scripts/check-method-evidence.py --step <step-id> --evidence <evidence.json>
```

`workflow.py transition` 会自动调用同一校验；交接报告第 4 节展示关键问题、备选、决策、未决项与产物落点。仅 `level: hard` 技能（05/10 `baseline-impact-classification`、09/10 `verification-before-completion`）缺失或无效时阻断推进；`level: advisory` 技能缺失只输出非阻断 `WARN:`，并由 `request-review` 汇总进评审包的 `warnings` 字段。问题/备选/决策数量不做强制。



## 必须执行而非只提及

- 每个阶段 Prompt 必须加载对应的本地项目 Skill（外部 Superpowers 插件为可选，不要求安装或加载）。
- 阶段 02、03 直接按内置 `brainstorming` 规则在既有阶段产物中记录澄清、备选与取舍；阶段 04–07 默认“先推断标 `ASSUMED: <依据>`”，仅在存在真实设计分歧时做方案对比。
- 阶段 09、10 强制遵循内置 `verification-before-completion` 证据原则（真实命令与新鲜退出码），阶段 09 独立运行 OpenSpec `status`/`validate` 与各项核验，不得用 08 代码审查替代独立验证。
- `method_policy` 要求的本地方法 Skill 必须实际使用：`competitor-research`（02）、`opensource-reference-research`（03/07/08）、`baseline-impact-classification`（05/10 硬门禁，07 按需）、`existing-code-impact-analysis`（07）。在 `standard` 档位下于阶段证据 `methods` 中记录真实证据路径与产物落点章节。
- OpenSpec 相关阶段必须运行真实 CLI：用 `openspec list/status/instructions/validate` 读取状态和规则；只有用户批准且门禁通过后才 archive。
- 若 Agent 没有仓库/终端/Skill 访问能力，必须请求用户提供文件或说明无法执行，不能模拟工具结果。
