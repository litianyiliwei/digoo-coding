# Stage Input/Output Overview

> Language: English | [简体中文](STAGE-IO-OVERVIEW-zh.md)

> Status: DERIVED (auto-generated from the authoritative contracts; do not edit by hand)
> Change ID: N/A (project-level process overview)
> Source baseline: `process/STEP-ARTIFACT-CONTRACTS.json` (inputs/outputs/approval/gates), `process/WORKFLOW-STAGES.json` (dependency DAG)
> Related requirements/AC: N/A (process document)
> Generation version: `src-sha256:79820e6db053`

> This file summarizes only the stage handoff surface. Field-level artifact templates are in `process/OUTPUT-TEMPLATE-MATRIX.csv`; the process entry point is `prompts/00-next-step.md`.
> To change stage handoffs, first change the two JSON source files, then regenerate with `python scripts/stage-io-report.py --out process/STAGE-IO-OVERVIEW.md`; `scripts/check-package.py` verifies that this file is current.

11 contract stages: 10 DAG stages + 00 next-step orchestration (non-DAG stage).

## Stage Groups

| Group | Stage chain | Description |
|---|---|---|
| Project baseline chain | 00 → 01 → 02 → 03 → 04 | Initialization → requirements business analysis → architecture/baseline freeze → roadmap |
| Proposal delivery chain | 04 → 05 → 06 → 07 → 08 → 09 → 10 | Proposal requirements → UI design/review → detailed design (incl. interfaces/tests) → implementation → independent verification → acceptance |

## Overview

> The overview merges inputs and outputs; per-stage details further split them into "content/material" and "documents/files".
> The "Lean inputs" column is each stage's default read set; the full contract audit set and on-demand inputs are listed in the per-stage details.

| Stage | Name | Scope | Skill | Dependencies (DAG) | Lean inputs (default reads) | Outputs | On-demand inputs (when triggered) |
|---|---|---|---|---|---|---|---|
| 00 | Next-step orchestration | Applies to project-level and feature-level | `workflow-orchestrator` | N/A (orchestration entry point; not a DAG stage) | workflow-state.json<br>process/PROCESS-MAP.md<br>process/STEP-ARTIFACT-CONTRACTS.json<br>process/WORKFLOW-STAGES.json<br>process/BASELINE-FEATURE-INTERACTION.md<br>process/OUTPUT-TEMPLATE-MATRIX.csv<br>actual artifacts and approval records<br>current OpenSpec CLI state (if initialized) | next-stage determination report (shown in the conversation; persistent storage not mandatory)<br>workflow-state.json (updated only when real state changes) | N/A |
| 01 | Project initialization and toolchain check | project-level | `project-bootstrap` | none (process start) | project goals and repository location provided by the user<br>existing repository directories/configuration/AGENTS.md (if present) | AGENTS.md (project-owned sections only; toolkit-managed block maintained by toolkit-sync.py)<br>workflow-state.json<br>docs/project/toolchain-report.md (real versions/exit codes or N/A + reason) | N/A |
| 02 | Requirements business analysis | project-level | `requirements-analysis` | `01-project-bootstrap` | User-provided interviews, business/legacy materials, project goals, users, roles, constraints, pain points, and success criteria; do not scan unrelated locations.<br>Stage 02 discovery and output rules: prompts/02-requirements-analysis.md; .claude/skills/requirements-analysis/SKILL.md (use agent-context.py --stage 02 instead of reading full contract JSON/CSV).<br>docs/product/BASELINE-BRIEF.md (when present; Stage 02 creates or refreshes it).<br>docs/product/open-questions.md (open questions and only relevant confirmed decisions, when present).<br>Existing requirements, flow, data, rule, role, glossary, and acceptance artifacts: matched IDs or sections only; do not load all of docs/product/* by default.<br>User-selected reference products or official sources matched to each research question (opt-in).<br>docs/product/change-sizing.md and docs/product/id-conventions.md (relevant rules only, when present). | docs/product/BASELINE-BRIEF.md (<=60 lines resident summary for stages 03-05)<br>docs/product/requirements.md (consolidated: Target Platforms, FLOW/NODE, BR, NFR & key decisions)<br>docs/product/domain-model.csv (business data object catalog & access roles)<br>docs/product/open-questions.md (append-only open questions) | 6 items (see details) |
| 03 | Project overall architecture design | project-level | `project-architecture-baseline` | `02-requirements-analysis` | docs/product/BASELINE-BRIEF.md (read first, about one page)<br>docs/product/requirements.md (consolidated) or matched FLOW/NODE/DO/BR rows (read by ID on demand)<br>docs/product/open-questions.md (relevant items only)<br>docs/project/toolchain-report.md (toolchain/test commands)<br>existing system code repository location/third-party interface list (provided by the user) | docs/architecture/architecture.md (consolidated: system context, domain boundaries, containers, data flows, logical ERD)<br>docs/architecture/technology-decisions.md (confirmed tech stack, LEGACY-*/EXT-* or N/A/NONE + reason)<br>docs/architecture/conventions.md (consolidated: API conventions, Frontend conventions [omit if no-ui], Test strategy)<br>docs/architecture/code-layout.json (strategy footprint \| module-packages \| none, roots, integration/frozen paths)<br>docs/architecture/baseline-manifest.json (frozen domain hashes, governance_profile=unified, ui_mode & optional ui_platform_modes)<br>docs/architecture/quality-gates.json (conditional: when static analysis / test stacks are adopted) | 15 items (see details) |
| 04 | Proposal breakdown, dependency ordering, and roadmap | project-level to feature-level | `proposal-planning` | `03-project-architecture-baseline` | docs/product/BASELINE-BRIEF.md<br>docs/architecture/architecture.md (consolidated) or matched FLOW/NODE/DO/BR rows<br>docs/product/open-questions.md (relevant items only) | docs/product/proposal-roadmap.md (milestone-aligned Changes, acyclic Dependencies DAG, Target Platforms, optional UI Mode override) | 10 items (see details) |
| 05 | Proposal-level requirements analysis | single feature Change | `feature-requirements` | `04-proposal-planning` | docs/product/BASELINE-BRIEF.md<br>docs/product/proposal-roadmap.md (current row)<br>auto-extracted FLOW/NODE/DO/BR/ROLE rows (from agent-context.py)<br>openspec/specs/** (relevant capability only)<br>docs/product/open-questions.md (relevant items only) | openspec/changes/<change-id>/proposal.md (scope, ## Target Platforms, optional - UI mode: override)<br>openspec/changes/<change-id>/specs/<capability>/spec.md (single source of normative behavior & Scenarios)<br>openspec/changes/<change-id>/tasks.md (initial batched tasks; 08 updates checkboxes)<br>openspec/changes/<change-id>/design/user-stories.md (US/AC index referencing spec Scenarios + ## Acceptance Walkthrough)<br>openspec/changes/<change-id>/design/baseline-impact.md (compact CHANGE_ONLY + COMPATIBLE card allowed)<br>openspec/changes/<change-id>/design/baseline-binding.json (frozen baseline snapshot; auto-approved when zero active constraints) | 14 items (see details) |
| 06 | UI/prototype design and Requirements-UI consistency review | single feature Change | `figma-design-review` | `05-feature-requirements` | current Change's proposal/specs/design/user-stories (including target platforms)<br>docs/architecture/conventions.md (consolidated Visual Conventions) or frontend-conventions.md + technology-decisions.md<br>docs/product/BASELINE-BRIEF.md<br>auto-extracted FLOW/NODE/DO/BR/ROLE/PAGE rows<br>docs/product/open-questions.md (page-related only)<br>design/prototype artifacts produced by the design tool/Skill (HTML, Figma, Pencil, MasterGo, Axure, prototype URL/file — internal design structure is owned by the design Skill) | openspec/changes/<change-id>/design/figma-audit.md (single-file UI/prototype contract: design source, frozen PAGE-00N platform index, Requirements Coverage, inline 6-dimension Requirements-UI Consistency Check & UI-DIFF-###, user UI review sign-off)<br>UI/prototype artifacts produced by the design tool or design Skill (HTML, Figma, Pencil, MasterGo, Axure, prototype link/file) | 12 items (see details) |
| 07 | Detailed design, interface and test design | single feature Change | `detailed-design` | `06-figma-design-review` | openspec/changes/<change-id>/proposal.md, specs/<capability>/spec.md, design/user-stories.md<br>existing functionality code location/third-party interface list (provided by the user)<br>when visual UI design is active: openspec/changes/<change-id>/design/figma-audit.md (PAGE index & requirements coverage) plus design/prototype artifacts from the design Skill; optional figma-layout.csv if authored; waived for requirements-direct and no-ui<br>docs/architecture/conventions.md + technology-decisions.md (consolidated) or api-conventions.md, frontend-conventions.md, test-strategy.md (by design domain)<br>docs/product/BASELINE-BRIEF.md and auto-extracted FLOW/NODE/DO/BR/ROLE/PAGE rows | openspec/changes/<change-id>/design.md (unified 5-section design + ### Implementation Slice + DDL/seed + alias/derived Field Inventory)<br>openspec/changes/<change-id>/api/openapi.yaml (conditional: typed 2xx response properties, or x-api-scope: none)<br>openspec/changes/<change-id>/design/ui-actions.csv (conditional: required for all frontend UI modes; compact 12-col controls + lifecycle)<br>openspec/changes/<change-id>/design/test-cases.csv (TEST-xxx matrix covering AC/PAGE/operationId + Edit->Reload Round-Trip)<br>openspec/changes/<change-id>/design/baseline-impact.md (07 design recheck conclusion)<br>openspec/changes/<change-id>/design/baseline-binding.json (07 design evidence when active constraints exist) | 17 items (see details) |
| 08 | Implementation, TDD, and Builder verification | single feature Change | `implementation-orchestrator` | `07-detailed-design` | openspec/changes/<change-id>/tasks.md and active section of openspec/changes/<change-id>/design.md (load by stack/slice)<br>openspec/changes/<change-id>/design/context-manifest.json read_set (generated by scripts/code-context.py; use --stack <root> per worker)<br>active stack contracts: api/openapi.yaml, design/test-cases.csv (plus optional api-io-mapping.csv, io-catalog.csv, interface-catalog.csv when present)<br>when frontend UI is involved: design/ui-actions.csv (always), plus design/prototype reference (figma-audit.md and optional ui-html/ / figma-code/) for design-first pages | actual source code, migrations, idempotent DB seed SQL, and configuration<br>automated test code and run results<br>openspec/changes/<change-id>/tasks.md (checkboxes updated by 08; MUTABLE)<br>openspec/changes/<change-id>/design/evidence/implementation-base.json (entry snapshot)<br>openspec/changes/<change-id>/design/evidence/implementation-diff.json (verified diff fingerprint & changed paths)<br>openspec/changes/<change-id>/design/evidence/test-execution-check.json (affected-stack TEST-xxx closure)<br>openspec/changes/<change-id>/design/evidence/ui-wiring-check.json (conditional: all frontend UI modes)<br>openspec/changes/<change-id>/design/evidence/backend-wiring-check.json (conditional: when HTTP APIs exist)<br>openspec/changes/<change-id>/design/evidence/field-consistency-check.json (conditional: when HTTP APIs or DB schemas exist)<br>openspec/changes/<change-id>/design/evidence/smoke-check.json (conditional: when smoke configured)<br>openspec/changes/<change-id>/design/evidence/static-analysis.json (conditional: when quality-gates.json adopted)<br>openspec/changes/<change-id>/design/evidence/static-analysis-logs/ (conditional: when quality-gates.json adopted)<br>openspec/changes/<change-id>/design/context-manifest.json (script-generated retrieval closure when strategy != none) | 16 items (see details) |
| 09 | Unified independent code review and verification | feature-level | `independent-verifier` | `08-implementation-orchestrator` | implemented code diff and openspec/changes/<change-id>/design/evidence/implementation-diff.json<br>current Change's specs, design/user-stories.md (ACs), design/test-cases.csv, design.md<br>when applicable: api/openapi.yaml (plus optional api-io-mapping.csv, io-catalog.csv, interface-catalog.csv when present)<br>when frontend UI is involved: design/ui-actions.csv (always HARD), plus optional design/figma-layout.csv and design/figma-audit.md for non-blocking Stage 09 advisory visual checks<br>unified review checklist: .claude/skills/independent-verifier/references/code-review-checklist.md | openspec/changes/<change-id>/design/evidence/code-review.md (unified independent Reviewer/Verifier != Builder)<br>openspec/changes/<change-id>/design/evidence/independent-verification-report.md (auto-rendered via gen-verification-bundle.py)<br>openspec/changes/<change-id>/design/evidence/independent-verification.json (auto-aggregated via gen-verification-bundle.py)<br>openspec/changes/<change-id>/design/evidence/independent-test-execution-check.json (independent rerun)<br>openspec/changes/<change-id>/design/evidence/independent-ui-wiring-check.json (conditional: frontend UI or reused via diff_sha256)<br>openspec/changes/<change-id>/design/evidence/static-analysis-independent.json (conditional: quality gates or reused via diff_sha256) | 13 items (see details) |
| 10 | Human acceptance, archive, and baseline write-back | single feature Change | `acceptance-audit` | `09-independent-verification` | independent-verification-report.md and independent-verification.json<br>current Change's design/user-stories.md (## Acceptance Walkthrough and ACs) and specs<br>running acceptance environment entry point (URL/route) | openspec/changes/<change-id>/design/evidence/acceptance.md (auto-rendered via gen-acceptance.py)<br>OpenSpec archive results and updated main specs (only after explicit approval) | 19 items (see details) |

## Per-Stage Details

### 00 Next-step orchestration

- Scope: Applies to project-level and feature-level
- Skill: `workflow-orchestrator`
- Prompt: `prompts/00-next-step.md`
- Dependencies (DAG): N/A (orchestration entry point; not a DAG stage)

**Full contract inputs (content/material, audit set)**

- actual artifacts and approval records
- current OpenSpec CLI state (if initialized)

**Full contract inputs (documents/files, audit set)**

- workflow-state.json
- process/PROCESS-MAP.md
- process/STEP-ARTIFACT-CONTRACTS.json
- process/WORKFLOW-STAGES.json
- process/BASELINE-FEATURE-INTERACTION.md
- process/OUTPUT-TEMPLATE-MATRIX.csv

**Outputs (content/material)**

- next-stage determination report (shown in the conversation; persistent storage not mandatory)

**Outputs (documents/files)**

- workflow-state.json (updated only when real state changes)

**Output consumers**

- workflow-state.json → SYSTEM

**Downstream handoff**

- all files in the Input Contract of the selected stage

**Approval and gates**

- Approval: must not bypass pending_approvals, blocked_items, missing inputs, or failed gates
- Gate: verify actual files/approvals/CLI; select exactly one stage

---

### 01 Project initialization and toolchain check

- Scope: project-level
- Skill: `project-bootstrap`
- Prompt: `prompts/01-project-bootstrap.md`
- Dependencies (DAG): none (process start)

**Full contract inputs (content/material, audit set)**

- project goals and repository location provided by the user

**Full contract inputs (documents/files, audit set)**

- existing repository directories/configuration/AGENTS.md (if present)

**Outputs (content/material)**

- N/A

**Outputs (documents/files)**

- AGENTS.md (project-owned sections only; toolkit-managed block maintained by toolkit-sync.py)
- workflow-state.json
- docs/project/toolchain-report.md (real versions/exit codes or N/A + reason)

**Optional / legacy split outputs (opt-in)**

- docs/architecture/baseline-status.md (opt-in DRAFT register)

**Output consumers**

- AGENTS.md → ALL
- workflow-state.json → SYSTEM
- docs/project/toolchain-report.md → 03

**Downstream handoff**

- repository conventions and toolchain report
- workflow-state.json

**Approval and gates**

- Approval: approval required before overwriting/modifying existing AGENTS.md or configuration
- Gate: repository inventory, Skill/CLI availability check, Superpowers hard check (check-toolchain.py --strict), basic file check

---

### 02 Requirements business analysis

- Scope: project-level
- Skill: `requirements-analysis`
- Prompt: `prompts/02-requirements-analysis.md`
- Dependencies (DAG): `01-project-bootstrap`

**Lean inputs (default reads, advisory budget)**

- User-provided interviews, business/legacy materials, project goals, users, roles, constraints, pain points, and success criteria; do not scan unrelated locations.
- Stage 02 discovery and output rules: prompts/02-requirements-analysis.md; .claude/skills/requirements-analysis/SKILL.md (use agent-context.py --stage 02 instead of reading full contract JSON/CSV).
- docs/product/BASELINE-BRIEF.md (when present; Stage 02 creates or refreshes it).
- docs/product/open-questions.md (open questions and only relevant confirmed decisions, when present).
- Existing requirements, flow, data, rule, role, glossary, and acceptance artifacts: matched IDs or sections only; do not load all of docs/product/* by default.
- User-selected reference products or official sources matched to each research question (opt-in).
- docs/product/change-sizing.md and docs/product/id-conventions.md (relevant rules only, when present).

> Budget (advisory): 7/8 items; when exceeded, narrow the scope or record why the extra reads are needed.

**On-demand inputs (read after a trigger; not counted in the default budget)**

- Complete existing docs/product/* only when a conflict or baseline-wide re-evaluation requires it; record the trigger and sections read.
- docs/product/reference-research.md when prior research exists and the current scope needs it refreshed or reconciled.
- Run openspec list --specs; read relevant specs only and read-only. If no specs are found, record N/A instead of searching unrelated Changes.
- docs/project/toolchain-report.md when checking build, test, or research feasibility.
- docs/architecture/* and docs/adr/* only when existing approved architecture or decisions constrain a requirement.
- Legacy, regulatory, and business materials only from locations or sources provided for this project.

**Full contract inputs (content/material, audit set)**

- interviews/business materials/legacy system materials
- project goals, users, roles, constraints
- reference products provided by the user (name/link/screenshot/account; NONE + reason if none)
- internet research tools and real sources (WebSearch/WebFetch or host-equivalent capability; record query, URL, access date)

**Full contract inputs (documents/files, audit set)**

- existing docs/product/* (if present)
- existing OpenSpec specs (read-only)

**Outputs (content/material)**

- N/A

**Outputs (documents/files)**

- docs/product/BASELINE-BRIEF.md (<=60 lines resident summary for stages 03-05)
- docs/product/requirements.md (consolidated: Target Platforms, FLOW/NODE, BR, NFR & key decisions)
- docs/product/domain-model.csv (business data object catalog & access roles)
- docs/product/open-questions.md (append-only open questions)

**Optional / legacy split outputs (opt-in)**

- docs/product/requirements-analysis.md (legacy split equivalent)
- docs/product/workflows.md (legacy split equivalent)
- docs/product/data-objects.csv (legacy split equivalent)
- docs/product/business-rules.md (legacy split equivalent)
- docs/product/rd-matrix.csv (opt-in)
- docs/product/glossary.md (opt-in)
- docs/product/acceptance-policy.md (opt-in)
- docs/product/role-permission-matrix.csv (opt-in)
- docs/product/change-sizing.md (opt-in)
- docs/product/decisions.md (opt-in)
- docs/product/assumptions.md (opt-in)
- docs/product/lessons.md (opt-in; appended by stage 10)
- docs/product/id-conventions.md (opt-in)
- docs/product/BASELINE-INDEX.md (opt-in; generated by scripts/gen-baseline-index.py)
- docs/product/reference-research.md (opt-in; validated strictly when present)

**Output consumers**

- docs/product/BASELINE-BRIEF.md → 03, 04, 05, 06, 07, 08, 10
- docs/product/requirements.md → 03, 04, 05, 06, 07
- docs/product/domain-model.csv → 03, 04, 05, 06, 07
- docs/product/open-questions.md → 03, 04, 05, 06, 07, 08, 09, 10

**Downstream handoff**

- business processes and node-level roles/data objects, business data object catalog, RD matrix, business rules, glossary and acceptance policy, target-platform inventory, open questions
- resident baseline brief, role-permission matrix, Change sizing rules, decision/assumption registers, ID conventions and baseline index

**Approval and gates**

- Approval: business/product owner confirms process completeness, node data objects and roles, and RD matrix coverage
- Gate: scripts/check-requirements.py --strict (FLOW/NODE/DO/RD/BR structure, reference closure, node coverage, and the Target Platforms inventory); scripts/gen-baseline-index.py --check (resident baseline index not stale); python scripts/check-reference-research.py --strict (reference products and internet research: ≥3 research questions, ≥3 sources, ≥2 comparisons, at least one same-category product when reference products exist, ≥2 similar-product deviation rows, impact mapping, and explicit user confirmation for any major deviation; missing confirmation fails and must be presented to the user)

---

### 03 Project overall architecture design

- Scope: project-level
- Skill: `project-architecture-baseline`
- Prompt: `prompts/03-project-architecture-baseline.md`
- Dependencies (DAG): `02-requirements-analysis`

**Lean inputs (default reads, advisory budget)**

- docs/product/BASELINE-BRIEF.md (read first, about one page)
- docs/product/requirements.md (consolidated) or matched FLOW/NODE/DO/BR rows (read by ID on demand)
- docs/product/open-questions.md (relevant items only)
- docs/project/toolchain-report.md (toolchain/test commands)
- existing system code repository location/third-party interface list (provided by the user)

> Budget (advisory): 5/8 items; when exceeded, narrow the scope or record why the extra reads are needed.

**On-demand inputs (read after a trigger; not counted in the default budget)**

- docs/product/reference-research.md
- docs/product/domain-model.csv
- docs/product/requirements-analysis.md
- docs/product/workflows.md
- docs/product/data-objects.csv
- docs/product/rd-matrix.csv
- docs/product/business-rules.md
- docs/product/glossary.md
- docs/product/acceptance-policy.md
- docs/product/role-permission-matrix.csv
- docs/product/change-sizing.md
- docs/product/decisions.md
- docs/product/assumptions.md
- docs/product/id-conventions.md
- docs/adr/*

**Full contract inputs (content/material, audit set)**

- existing repository structure/technical constraints
- existing system code repository location and accessibility (if extending an existing system; including repository/local path/branch/commit)
- third-party interface list confirmed by the user (provider/purpose/protocol/authentication/SLA/sandbox/approval; NONE + reason if none)
- non-functional requirements
- explicit technology selection preferences from the user/technical lead (must be explicitly asked and recorded in this stage; never assume defaults)

**Full contract inputs (documents/files, audit set)**

- docs/product/requirements.md and docs/product/domain-model.csv (consolidated product baseline; legacy split files also supported)
- approved docs/product/requirements-analysis.md, workflows.md, data-objects.csv, rd-matrix.csv, business-rules.md, glossary.md, acceptance-policy.md
- docs/product/BASELINE-BRIEF.md, role-permission-matrix.csv, change-sizing.md, decisions.md, assumptions.md, id-conventions.md, BASELINE-INDEX.md (resident baseline; read the brief first, load details on demand)
- docs/product/reference-research.md (reference product and internet research conclusions; used for technology selection, boundaries, and third-party decisions)
- docs/product/open-questions.md (append-only: new questions may be added; existing questions are closed only by their owner/user; unresolved questions must not be closed unilaterally by the architecture stage)
- docs/project/toolchain-report.md (toolchain, test commands, and environment constraints)
- docs/architecture/baseline-status.md (initial baseline and template status from stage 01; this stage updates it to a freeze candidate)

**Outputs (content/material)**

- N/A

**Outputs (documents/files)**

- docs/architecture/architecture.md (consolidated: system context, domain boundaries, containers, data flows, logical ERD)
- docs/architecture/technology-decisions.md (confirmed tech stack, LEGACY-*/EXT-* or N/A/NONE + reason)
- docs/architecture/conventions.md (consolidated: API conventions, Frontend conventions [omit if no-ui], Test strategy)
- docs/architecture/code-layout.json (strategy footprint | module-packages | none, roots, integration/frozen paths)
- docs/architecture/baseline-manifest.json (frozen domain hashes, governance_profile=unified, ui_mode & optional ui_platform_modes)
- docs/architecture/quality-gates.json (conditional: when static analysis / test stacks are adopted)

**Optional / legacy split outputs (opt-in)**

- docs/architecture/system-context.md (legacy split equivalent)
- docs/architecture/domain-boundaries.md (legacy split equivalent)
- docs/architecture/containers-and-deployment.md (legacy split equivalent)
- docs/architecture/data-flows.md (legacy split equivalent)
- docs/architecture/logical-erd.md (legacy split equivalent)
- docs/architecture/api-conventions.md (legacy split equivalent)
- docs/architecture/frontend-conventions.md (legacy split equivalent)
- docs/architecture/test-strategy.md (legacy split equivalent)
- docs/architecture/constraint-registry.json (required only when LEGACY-*/EXT-* or custom constraints exist)
- docs/architecture/baseline-status.md (auto-rendered via baseline-governance.py render-status)
- docs/adr/README.md (opt-in)
- docs/project/baseline-audit-report.md (opt-in)

**Output consumers**

- docs/architecture/architecture.md → 04, 05, 06, 07, 08
- docs/architecture/technology-decisions.md → 06, 07, 08
- docs/architecture/conventions.md → 04, 05, 06, 07, 08
- docs/architecture/code-layout.json → 04, 05, 07, 08, 09
- docs/architecture/baseline-manifest.json → 04, 05
- docs/architecture/quality-gates.json → 05, 07, 08, 09, 10

**Downstream handoff**

- frozen project architecture baseline, data flows, logical ERD, shared contracts/test strategy, ACTIVE constraint catalog, audit report, and approval records

**Approval and gates**

- Approval: product/architecture/technical leads jointly confirm system boundaries, data flows, and shared contracts, and approve the baseline freeze
- Gate: scripts/check-required-files.sh --strict; cross-document consistency audit (system boundaries/data flows/ERD/shared contracts/glossary); python scripts/check-quality-gates.py --root . --strict (when quality-gates.json exists: structure/selection, not materialized at 03; when the file is absent it reports QUALITY_GATES_NOT_ADOPTED and passes); python scripts/check-method-evidence.py --step 03-project-architecture-baseline --evidence <evidence> (required method skills, a real evidence path, and a landing section); python scripts/check-architecture-baseline.py --strict (existing system extension constraints/third-party interface dependency list/LEGACY-*/EXT-*); docs/architecture/technology-decisions.md must contain existing system extension constraints and third-party interface dependency list; scripts/baseline-governance.py audit --require-frozen (end-of-stage freeze audit, which is also the approval of the gates file when adopted); docs/architecture/code-layout.json structure, strategy enum and path legality are validated when first consumed at 04/05 by scripts/check-capabilities.py, scripts/check-modules.py and scripts/check-roadmap.py (gate_common.strategy fails closed on a malformed layout)

---

### 04 Proposal breakdown, dependency ordering, and roadmap

- Scope: project-level to feature-level
- Skill: `proposal-planning`
- Prompt: `prompts/04-proposal-planning.md`
- Dependencies (DAG): `03-project-architecture-baseline`

**Lean inputs (default reads, advisory budget)**

- docs/product/BASELINE-BRIEF.md
- docs/architecture/architecture.md (consolidated) or matched FLOW/NODE/DO/BR rows
- docs/product/open-questions.md (relevant items only)

> Budget (advisory): 3/8 items; when exceeded, narrow the scope or record why the extra reads are needed.

**On-demand inputs (read after a trigger; not counted in the default budget)**

- docs/product/change-sizing.md
- docs/product/reference-research.md
- docs/product/requirements.md
- docs/product/domain-model.csv
- docs/product/requirements-analysis.md
- docs/product/workflows.md
- docs/product/data-objects.csv
- docs/product/rd-matrix.csv
- docs/product/business-rules.md
- docs/adr/*

**Full contract inputs (content/material, audit set)**

- known technical debt and dependencies
- related architecture/data/API/frontend/test baseline versions and approval information

**Full contract inputs (documents/files, audit set)**

- docs/architecture/architecture.md and docs/architecture/conventions.md (consolidated architecture baseline; legacy split files also supported)
- docs/product/requirements.md and docs/product/domain-model.csv (consolidated product baseline; legacy split files also supported)
- approved and frozen project architecture and baseline: docs/architecture/baseline-manifest.json, constraint-registry.json, baseline-status.md, docs/project/baseline-audit-report.md
- docs/product/requirements-analysis.md, workflows.md, data-objects.csv, rd-matrix.csv, business-rules.md, glossary.md, acceptance-policy.md (full requirements business analysis input)
- docs/product/BASELINE-BRIEF.md, role-permission-matrix.csv, change-sizing.md, decisions.md, assumptions.md, lessons.md, id-conventions.md (resident baseline layer and lessons write-back)
- docs/product/reference-research.md (reference product and internet research conclusions; used for Change breakdown and dependency decisions)
- docs/architecture/baseline-status.md
- docs/product/open-questions.md (open questions and blocking conditions)
- docs/architecture/code-layout.json (code layout strategy, roots, module package patterns, and integration/frozen paths for the roadmap module columns and registry paths)
- docs/project/baseline-audit-report.md (gaps, pending approvals, and freeze conclusions from the stage 03 audit)

**Outputs (content/material)**

- N/A

**Outputs (documents/files)**

- docs/product/proposal-roadmap.md (milestone-aligned Changes, acyclic Dependencies DAG, Target Platforms, optional UI Mode override)

**Optional / legacy split outputs (opt-in)**

- docs/product/capabilities.csv (strategy=module-packages only)
- docs/product/modules.csv (strategy=module-packages only)

**Output consumers**

- docs/product/proposal-roadmap.md → 05

**Downstream handoff**

- approved Change list, priorities, dependency order, module-aware roadmap columns, per-Change target platforms, capability progress registry and module ownership registry

**Approval and gates**

- Approval: product and technical leads approve the roadmap and the first Change
- Gate: scripts/check-roadmap.py --strict; python scripts/check-capabilities.py; python scripts/check-modules.py; do not fabricate Change validation in this stage

**Baseline interaction**

- Read-only: docs/architecture/baseline-status.md; related product/architecture/data/shared contract/test baselines; openspec/specs/**
- Produce/review: baseline applicability domains and candidate amendments for each Change in docs/product/proposal-roadmap.md

---

### 05 Proposal-level requirements analysis

- Scope: single feature Change
- Skill: `feature-requirements`
- Prompt: `prompts/05-feature-requirements.md`
- Dependencies (DAG): `04-proposal-planning`

**Lean inputs (default reads, advisory budget)**

- docs/product/BASELINE-BRIEF.md
- docs/product/proposal-roadmap.md (current row)
- auto-extracted FLOW/NODE/DO/BR/ROLE rows (from agent-context.py)
- openspec/specs/** (relevant capability only)
- docs/product/open-questions.md (relevant items only)

> Budget (advisory): 5/8 items; when exceeded, narrow the scope or record why the extra reads are needed.

**On-demand inputs (read after a trigger; not counted in the default budget)**

- docs/product/change-sizing.md
- docs/product/id-conventions.md
- docs/product/reference-research.md
- docs/product/requirements.md
- docs/product/domain-model.csv
- docs/product/requirements-analysis.md
- docs/product/workflows.md
- docs/product/data-objects.csv
- docs/product/rd-matrix.csv
- docs/product/business-rules.md
- docs/product/glossary.md
- docs/product/acceptance-policy.md
- docs/product/role-permission-matrix.csv
- docs/adr/*

**Full contract inputs (content/material, audit set)**

- N/A

**Full contract inputs (documents/files, audit set)**

- docs/architecture/architecture.md and docs/architecture/conventions.md (consolidated architecture baseline; legacy split files also supported)
- docs/product/requirements.md and docs/product/domain-model.csv (consolidated product baseline; legacy split files also supported)
- docs/product/proposal-roadmap.md (the row for the current Change and its dependencies), current Change scope
- docs/product/capabilities.csv and docs/product/modules.csv (current capability progress and module ownership registries; read before adding or updating a capability or module)
- docs/architecture/code-layout.json (module package patterns and integration/frozen paths used to validate module paths)
- docs/product/BASELINE-BRIEF.md (read first, about one page), change-sizing.md (slicing budget and DoD), role-permission-matrix.csv, decisions.md, assumptions.md, lessons.md, id-conventions.md
- docs/product/reference-research.md (reference product and internet research conclusions; used for proposal scope and scenario completeness)
- docs/architecture/baseline-status.md and related architecture/data/shared contract/test baselines
- docs/product/requirements-analysis.md, workflows.md, data-objects.csv, rd-matrix.csv, business-rules.md, glossary.md, acceptance-policy.md (related FLOW/BR/AC and RD matrix; AC aligned with acceptance policy)
- openspec/specs/** (read-only)
- docs/architecture/baseline-manifest.json and docs/architecture/constraint-registry.json (machine-authoritative sources)
- docs/architecture/quality-gates.json (when adopted; applicable static analysis gates referenced from the Change baseline impact list)
- docs/product/open-questions.md (append-only: new questions may be added; existing questions are closed only by their owner/user; proposal requirements must not decide on the user's behalf)

**Outputs (content/material)**

- N/A

**Outputs (documents/files)**

- openspec/changes/<change-id>/proposal.md (scope, ## Target Platforms, optional - UI mode: override)
- openspec/changes/<change-id>/specs/<capability>/spec.md (single source of normative behavior & Scenarios)
- openspec/changes/<change-id>/tasks.md (initial batched tasks; 08 updates checkboxes)
- openspec/changes/<change-id>/design/user-stories.md (US/AC index referencing spec Scenarios + ## Acceptance Walkthrough)
- openspec/changes/<change-id>/design/baseline-impact.md (compact CHANGE_ONLY + COMPATIBLE card allowed)
- openspec/changes/<change-id>/design/baseline-binding.json (frozen baseline snapshot; auto-approved when zero active constraints)

**Optional / legacy split outputs (opt-in)**

- docs/product/capabilities.csv (strategy=module-packages only)
- docs/product/modules.csv (strategy=module-packages only)
- docs/product/proposal-roadmap.md (Roadmap Amendments row when adding an unscheduled Change)

**Output consumers**

- openspec/changes/<change-id>/proposal.md → 06, 07, 09
- openspec/changes/<change-id>/specs/<capability>/spec.md → 06, 07, 08, 09, 10
- openspec/changes/<change-id>/tasks.md → 07, 08, 09
- openspec/changes/<change-id>/design/user-stories.md → 06, 07, 08, 09, 10
- openspec/changes/<change-id>/design/baseline-impact.md → 06, 07, 08, 09, 10
- openspec/changes/<change-id>/design/baseline-binding.json → 06, 07, 08, 09, 10

**Downstream handoff**

- approved proposal-level US/AC, scenarios and business rules, target platforms, scope boundaries, requirement traceability IDs, baseline snapshot, and constraint bindings
- specs are the single source of normative behavior; user-stories retain only scenarios, AC, and traceability IDs

**Approval and gates**

- Approval: product owner approves proposal-level requirements and acceptance criteria; technical lead confirms scope and baseline impact
- Gate: scripts/check-requirements.py --change <change-id> --strict (US/AC structure, reference closure, and the matching Target Platforms declaration in proposal.md/user-stories.md/roadmap); openspec validate <change-id> --strict; scripts/check-baseline-impact.py <change-id>; scripts/baseline-governance.py check-change --change-id <change-id> --phase requirement; python scripts/check-capabilities.py; python scripts/check-modules.py; python scripts/check-roadmap.py --strict (when a Roadmap Amendments row was written)

**Baseline interaction**

- Read-only: docs/architecture/baseline-status.md; related product/architecture/data/API/frontend/test baselines; related openspec/specs/**
- Produce/review: openspec/changes/<change-id>/design/baseline-impact.md
- Gate: if feature design depends on unapproved architecture/data/shared contract/quality baseline changes, block entry into detailed design/implementation

---

### 06 UI/prototype design and Requirements-UI consistency review

- Scope: single feature Change
- Skill: `figma-design-review`
- Prompt: `prompts/06-figma-design-review.md`
- Dependencies (DAG): `05-feature-requirements`

**Lean inputs (default reads, advisory budget)**

- current Change's proposal/specs/design/user-stories (including target platforms)
- docs/architecture/conventions.md (consolidated Visual Conventions) or frontend-conventions.md + technology-decisions.md
- docs/product/BASELINE-BRIEF.md
- auto-extracted FLOW/NODE/DO/BR/ROLE/PAGE rows
- docs/product/open-questions.md (page-related only)
- design/prototype artifacts produced by the design tool/Skill (HTML, Figma, Pencil, MasterGo, Axure, prototype URL/file — internal design structure is owned by the design Skill)

> Budget (advisory): 6/8 items; when exceeded, narrow the scope or record why the extra reads are needed.

**On-demand inputs (read after a trigger; not counted in the default budget)**

- docs/product/id-conventions.md
- docs/product/reference-research.md
- docs/product/workflows.md
- docs/product/data-objects.csv
- docs/product/rd-matrix.csv
- docs/product/business-rules.md
- docs/product/role-permission-matrix.csv
- docs/architecture/system-context.md
- docs/architecture/domain-boundaries.md
- docs/architecture/api-conventions.md
- docs/architecture/test-strategy.md
- docs/adr/*

**Full contract inputs (content/material, audit set)**

- user-provided HTML design files (single .html, exported prototype directory, or .zip archive, auto-normalized by AI into this stage's HTML output directory) when provenance is User-provided HTML; actual HTML design authoring/rendering capability for AI-authored or Design-MCP-to-HTML provenance (create/read self-contained HTML design documents and render/measure them at the per-platform viewport; block if unavailable; never fabricate); actual design-tool MCP accessibility (Figma, Pencil, MasterGo, or other connected design-tool MCP) only for Design-MCP-to-HTML conversion (legacy Figma-to-HTML also accepted) or Design MCP (direct)

**Full contract inputs (documents/files, audit set)**

- docs/product/BASELINE-BRIEF.md (resident one-page baseline summary)
- docs/architecture/architecture.md and docs/architecture/conventions.md (consolidated architecture baseline; legacy split files also supported)
- docs/product/requirements.md and docs/product/domain-model.csv (consolidated product baseline; legacy split files also supported)
- openspec/changes/<change-id>/proposal.md, specs/<capability>/spec.md, design/user-stories.md (approved proposal-level requirements, AC, and the declared target platforms; initial design decisions are in proposal.md)
- docs/product/workflows.md, data-objects.csv, rd-matrix.csv, business-rules.md, role-permission-matrix.csv, id-conventions.md (business processes/data objects/RD matrix/role permissions/ID conventions); docs/architecture/frontend-conventions.md (UI/frontend conventions, visual conventions come from the Visual Conventions section); docs/architecture/technology-decisions.md (overall technology selection, determines the target frontend framework/component library)
- docs/product/open-questions.md (append-only: new questions may be added; existing questions are closed only by their owner/user; do not decide unilaterally during generation)
- docs/product/reference-research.md (reference product and internet research conclusions; used for page and state reference)
- docs/architecture/baseline-status.md (current version)
- openspec/changes/<change-id>/design/baseline-impact.md (approved baseline snapshot)
- openspec/changes/<change-id>/design/baseline-binding.json (constraint bindings approved in stage 05; this stage inherits them read-only)

**Outputs (content/material)**

- UI/prototype artifacts produced by the design tool or design Skill (HTML, Figma, Pencil, MasterGo, Axure, prototype link/file)

**Outputs (documents/files)**

- openspec/changes/<change-id>/design/figma-audit.md (single-file UI/prototype contract: design source, frozen PAGE-00N platform index, Requirements Coverage, inline 6-dimension Requirements-UI Consistency Check & UI-DIFF-###, user UI review sign-off)

**Optional / legacy split outputs (opt-in)**

- openspec/changes/<change-id>/design/evidence/ui-review.md (optional separate consistency review report when not inline in figma-audit.md)
- workflow/evidence/<change-id>/06-figma-ui-review.md (legacy separate UI review report path)
- openspec/changes/<change-id>/design/ui-html/ (opt-in HTML design source directory)
- openspec/changes/<change-id>/design/figma-code/ (opt-in target-framework transcribed code)
- openspec/changes/<change-id>/design/figma-layout.csv (opt-in geometry table for Stage 09 advisory checks)
- openspec/changes/<change-id>/design/figma-assets/README.md (only when real image/SVG assets exist)

**Output consumers**

- openspec/changes/<change-id>/design/figma-audit.md → 07, 08, 09, 10

**Downstream handoff**

- design/figma-audit.md (source/provenance/platform selection, target framework/transcription notes, actual token values, PAGE specs, state decisions), design/ui-html/ (default HTML design documents and review entry), design/figma-code/ (target-framework design code transcribed in 06), and design/figma-layout.csv (runtime assertion table with platform/viewport) are the sole UI inputs for 07/08/09/10; 07/08 consume them offline by default and reread the source in page batches only when it changes or a page is ambiguous (serially, to avoid rate limiting)
- PAGE IDs and the per-platform page set are frozen in 06; 07 initializes PAGE→AC in traceability.csv; 08–10 are read-only and do not add or rename PAGEs
- Visual conventions come from the Visual Conventions section of docs/architecture/frontend-conventions.md and the actual token values in figma-audit.md; the HTML review entry (including Design-MCP-to-HTML and normalized user-provided HTML pages) and figma-code/ are the final reference for visuals/components/variables; do not maintain design-tokens.json or scattered token/contract JSON; screenshots are not gate evidence

**Approval and gates**

- Approval: UI/prototype Changes: the user reviews the UI/prototype artifacts together with the 6-dimension Requirements-UI Consistency Check (surfaced in the Stage 06 handoff report and ui-review.md) and confirms `UI review status: APPROVED` (or `APPROVED_WITH_DIFFS`) and `Coverage review status: APPROVED`; documented discrepancies do not block user approval. No-UI and requirements-direct Changes skip Stage 06 via workflow.py skip-stage.
- Gate: scripts/check-figma-audit.py --change <change-id> --strict --require-framework (lightweight handoff index: design source APPROVED + PAGE-### platform index & coverage + bidirectional Requirements Coverage matrix + mandatory 6-dimension Requirements-UI Consistency Check in evidence/ui-review.md or inline + user review APPROVED/APPROVED_WITH_DIFFS; internal design-file structure such as HTML tags/tokens/CDN/MCP logs/design-code/figma-layout.csv is delegated to the design Skill and NOT hard-audited); workflow.py automatically rechecks baseline-binding.json (requirement phase)

---

### 07 Detailed design, interface and test design

- Scope: single feature Change
- Skill: `detailed-design`
- Prompt: `prompts/07-detailed-design.md`
- Dependencies (DAG): `06-figma-design-review`

**Lean inputs (default reads, advisory budget)**

- openspec/changes/<change-id>/proposal.md, specs/<capability>/spec.md, design/user-stories.md
- existing functionality code location/third-party interface list (provided by the user)
- when visual UI design is active: openspec/changes/<change-id>/design/figma-audit.md (PAGE index & requirements coverage) plus design/prototype artifacts from the design Skill; optional figma-layout.csv if authored; waived for requirements-direct and no-ui
- docs/architecture/conventions.md + technology-decisions.md (consolidated) or api-conventions.md, frontend-conventions.md, test-strategy.md (by design domain)
- docs/product/BASELINE-BRIEF.md and auto-extracted FLOW/NODE/DO/BR/ROLE/PAGE rows

> Budget (advisory): 5/8 items; when exceeded, narrow the scope or record why the extra reads are needed.

**On-demand inputs (read after a trigger; not counted in the default budget)**

- docs/product/id-conventions.md
- openspec/changes/<change-id>/design/figma-code/
- docs/product/workflows.md
- docs/product/data-objects.csv
- docs/product/rd-matrix.csv
- docs/product/business-rules.md
- docs/product/acceptance-policy.md
- docs/product/role-permission-matrix.csv
- docs/product/open-questions.md
- docs/architecture/architecture.md
- docs/architecture/system-context.md
- docs/architecture/domain-boundaries.md
- docs/architecture/containers-and-deployment.md
- docs/architecture/data-flows.md
- docs/architecture/logical-erd.md
- docs/adr/*
- docs/product/reference-research.md

**Full contract inputs (content/material, audit set)**

- existing functionality code location and accessibility (if modifying existing functionality code; including repository/path/branch/commit)
- third-party interface list and sandbox/contract/test-double requirements from the 03 baseline

**Full contract inputs (documents/files, audit set)**

- docs/architecture/architecture.md and docs/architecture/conventions.md (consolidated architecture baseline; legacy split files also supported)
- docs/product/requirements.md and docs/product/domain-model.csv (consolidated product baseline; legacy split files also supported)
- openspec/changes/<change-id>/proposal.md, specs/<capability>/spec.md, design/user-stories.md (proposal requirements, AC, and initial design decisions recorded in proposal.md; 07 is the single writer of design.md)
- openspec/changes/<change-id>/tasks.md (task scope)
- openspec/changes/<change-id>/design/figma-audit.md (design source/platform selection, target framework/transcription notes, actual token values, text styles, block specs for each PAGE, state decisions, and the requirements coverage matrix; consume offline by default and re-read page by page only on source changes/ambiguity), openspec/changes/<change-id>/design/ui-html/ (default HTML design documents and review entry; per-platform PAGE source), design/figma-code/ (target-framework design code transcribed in 06), and design/figma-layout.csv (assertion mapping; 07 fills in route/dom_selector)
- the HTML review entry (or the optional Figma review file) as the authority for visuals/components/variables and the Visual Conventions section of docs/architecture/frontend-conventions.md (visual conventions); do not maintain design-tokens.json; actual token values are in figma-audit.md
- docs/product/workflows.md, data-objects.csv, rd-matrix.csv, business-rules.md, acceptance-policy.md, role-permission-matrix.csv, id-conventions.md, open-questions.md (related FLOW/NODE/DO/BR, acceptance criteria, permissions, and ID conventions; open-questions is read-only)
- docs/product/capabilities.csv, docs/product/modules.csv, docs/architecture/code-layout.json (module ownership, module paths, and integration/frozen paths used to declare and validate the ### Implementation Slice)
- docs/architecture/system-context.md, domain-boundaries.md, containers-and-deployment.md, data-flows.md, logical-erd.md, technology-decisions.md, api-conventions.md, frontend-conventions.md, test-strategy.md, docs/adr/README.md and docs/adr/* (read on demand by design domain); docs/product/BASELINE-BRIEF.md (read first)
- docs/architecture/quality-gates.json (when adopted; frozen static analysis gates and waiver policy to plan against)
- openspec/changes/<change-id>/design/baseline-impact.md
- docs/architecture/baseline-status.md (current version)
- openspec/changes/<change-id>/design/baseline-binding.json (each constraint, design evidence, and exception approval)

**Outputs (content/material)**

- N/A

**Outputs (documents/files)**

- openspec/changes/<change-id>/design.md (unified 5-section design + ### Implementation Slice + DDL/seed + alias/derived Field Inventory)
- openspec/changes/<change-id>/api/openapi.yaml (conditional: typed 2xx response properties, or x-api-scope: none)
- openspec/changes/<change-id>/design/ui-actions.csv (conditional: required for all frontend UI modes; compact 12-col controls + lifecycle)
- openspec/changes/<change-id>/design/test-cases.csv (TEST-xxx matrix covering AC/PAGE/operationId + Edit->Reload Round-Trip)
- openspec/changes/<change-id>/design/baseline-impact.md (07 design recheck conclusion)
- openspec/changes/<change-id>/design/baseline-binding.json (07 design evidence when active constraints exist)

**Optional / legacy split outputs (opt-in)**

- openspec/changes/<change-id>/design/figma-layout.csv (opt-in for Stage 09 advisory visual checks)
- openspec/changes/<change-id>/design/api-io-mapping.csv (opt-in)
- openspec/changes/<change-id>/design/io-catalog.csv (opt-in)
- openspec/changes/<change-id>/design/interface-catalog.csv (opt-in; cross-boundary interfaces)
- openspec/changes/<change-id>/design/static-waivers.json (conditional: only when static waivers are needed)
- openspec/changes/<change-id>/traceability.csv (opt-in; generated via gen-traceability.py)

**Output consumers**

- openspec/changes/<change-id>/design.md → 08, 09, 10
- openspec/changes/<change-id>/api/openapi.yaml → 08, 09
- openspec/changes/<change-id>/design/ui-actions.csv → 08, 09
- openspec/changes/<change-id>/design/test-cases.csv → 08, 09, 10
- openspec/changes/<change-id>/design/baseline-impact.md → 08, 09, 10
- openspec/changes/<change-id>/design/baseline-binding.json → 08, 09, 10

**Downstream handoff**

- unified design decisions, the ### Implementation Slice (primary capability, owner/related modules, slice type/coverage, code packages, owned/integration paths, module card action), interface contracts, frontend/backend implementation constraints, test case matrix, figma-layout.csv assertion mapping, ui-actions.csv control action mapping, and the sole traceability matrix

**Approval and gates**

- Approval: technical lead confirms design scope, interfaces, and test approach
- Gate: scripts/check-change.sh <change-id>; scripts/check-design-assets.sh <change-id> --strict --lint-api (also validates figma-audit and ui-actions when UI is involved); scripts/check-design-sections.py --change <change-id> (including ### existing code change impact, figma-layout.csv route/dom_selector completion, ui-actions.csv presence, and responsive rules); scripts/check-design-sections.py --change <change-id> --slice-only and scripts/check-change-footprint.py <change-id> --declaration-only (07→08 Implementation Slice hard gate; workflow.py transition runs the slice-only check automatically); scripts/check-ui-actions.py --change <change-id> --strict (when UI is involved: every functional button/dropdown/select/icon/link/menu/tab maps to navigate route+params, an OpenAPI operationId, local-ui, or a user-confirmed local-only action; missing mappings fail and must be presented to the user); scripts/check-test-cases.py --change <change-id> --strict; scripts/check-traceability.py --file openspec/changes/<change-id>/traceability.csv --strict; when there is an API: scripts/check-api-traceability.py --change <change-id>; when there are cross-boundary interfaces: scripts/check-interface-catalog.py --change <change-id> --strict; python scripts/check-method-evidence.py --step 07-detailed-design --evidence <evidence> (required method skills, real evidence paths, and landing sections); python scripts/baseline-governance.py check-change --change-id <id> --phase design

**Baseline interaction**

- Read-only: current Change's design/baseline-impact.md; docs/architecture/baseline-status.md; project baselines applicable to this design domain
- Produce/review: update the review conclusion/affected domains/NO_IMPACT or REBASE_REQUIRED in baseline-impact.md
- Gate: conflicts must trigger a baseline amendment proposal; affected designs must not be frozen before approval

---

### 08 Implementation, TDD, and Builder verification

- Scope: single feature Change
- Skill: `implementation-orchestrator`
- Prompt: `prompts/08-implementation-orchestrator.md`
- Dependencies (DAG): `07-detailed-design`

**Lean inputs (default reads, advisory budget)**

- openspec/changes/<change-id>/tasks.md and active section of openspec/changes/<change-id>/design.md (load by stack/slice)
- openspec/changes/<change-id>/design/context-manifest.json read_set (generated by scripts/code-context.py; use --stack <root> per worker)
- active stack contracts: api/openapi.yaml, design/test-cases.csv (plus optional api-io-mapping.csv, io-catalog.csv, interface-catalog.csv when present)
- when frontend UI is involved: design/ui-actions.csv (always), plus design/prototype reference (figma-audit.md and optional ui-html/ / figma-code/) for design-first pages

> Budget (advisory): 4/8 items; when exceeded, narrow the scope or record why the extra reads are needed.

**On-demand inputs (read after a trigger; not counted in the default budget)**

- openspec/changes/<change-id>/specs/
- openspec/changes/<change-id>/design/user-stories.md
- openspec/changes/<change-id>/design/figma-audit.md
- openspec/changes/<change-id>/design/ui-html/
- docs/product/BASELINE-BRIEF.md
- docs/product/open-questions.md
- docs/product/acceptance-policy.md
- docs/architecture/system-context.md
- docs/architecture/domain-boundaries.md
- docs/architecture/logical-erd.md
- docs/architecture/data-flows.md
- docs/architecture/technology-decisions.md
- docs/architecture/api-conventions.md
- docs/architecture/frontend-conventions.md
- docs/architecture/test-strategy.md
- docs/adr/*

**Full contract inputs (content/material, audit set)**

- N/A

**Full contract inputs (documents/files, audit set)**

- docs/product/BASELINE-BRIEF.md (resident one-page baseline summary)
- docs/architecture/architecture.md and docs/architecture/conventions.md (consolidated architecture baseline; legacy split files also supported)
- openspec/changes/<change-id>/tasks.md, design.md (approved; implementation follows its ### Implementation Slice — primary capability, owner/related modules, slice type/coverage, code packages, owned/integration paths and module card action)
- docs/product/capabilities.csv, docs/product/modules.csv, docs/architecture/code-layout.json (module ownership and the slice/integration/frozen path rules for the snapshot, context manifest and footprint checks)
- openspec/changes/<change-id>/specs/<capability>/spec.md, design/user-stories.md (AC)
- openspec/changes/<change-id>/api/openapi.yaml, design/api-io-mapping.csv, design/io-catalog.csv, design/interface-catalog.csv (when applicable)
- openspec/changes/<change-id>/design/test-cases.csv (implement and run tests by TEST ID)
- openspec/changes/<change-id>/design/figma-audit.md (when UI is involved, read the design source/platform selection, target framework/transcription notes, actual token values/PAGE specs/state decisions, requirements coverage matrix; 06 freezes the per-platform PAGE list), openspec/changes/<change-id>/design/ui-html/ (HTML design documents to port), design/figma-code/ (target-framework design code transcribed in 06), design/figma-layout.csv (assertion mapping), and design/ui-actions.csv (button/dropdown/select/icon/link/menu/tab action mapping: navigate route+params, OpenAPI operationId, local-ui, or user-confirmed local-only)
- openspec/changes/<change-id>/traceability.csv
- docs/architecture/quality-gates.json (when adopted; frozen static analysis gates) and openspec/changes/<change-id>/design/static-waivers.json (when present; Change-scoped waivers applied by the runner and checker)
- docs/architecture/system-context.md, domain-boundaries.md, logical-erd.md, data-flows.md, technology-decisions.md, api-conventions.md, frontend-conventions.md, test-strategy.md, docs/adr/README.md (implementation constraints); docs/product/open-questions.md (append-only: new questions may be added; existing questions are closed only by their owner/user; implementation must not close unresolved questions unilaterally)
- openspec/changes/<change-id>/design/baseline-impact.md (approved baseline snapshot)
- docs/architecture/baseline-status.md (current version)
- openspec/changes/<change-id>/design/baseline-binding.json (approved constraint bindings)

**Outputs (content/material)**

- actual source code, migrations, idempotent DB seed SQL, and configuration
- automated test code and run results

**Outputs (documents/files)**

- openspec/changes/<change-id>/tasks.md (checkboxes updated by 08; MUTABLE)
- openspec/changes/<change-id>/design/evidence/implementation-base.json (entry snapshot)
- openspec/changes/<change-id>/design/evidence/implementation-diff.json (verified diff fingerprint & changed paths)
- openspec/changes/<change-id>/design/evidence/test-execution-check.json (affected-stack TEST-xxx closure)
- openspec/changes/<change-id>/design/evidence/ui-wiring-check.json (conditional: all frontend UI modes)
- openspec/changes/<change-id>/design/evidence/backend-wiring-check.json (conditional: when HTTP APIs exist)
- openspec/changes/<change-id>/design/evidence/field-consistency-check.json (conditional: when HTTP APIs or DB schemas exist)
- openspec/changes/<change-id>/design/evidence/smoke-check.json (conditional: when smoke configured)
- openspec/changes/<change-id>/design/evidence/static-analysis.json (conditional: when quality-gates.json adopted)
- openspec/changes/<change-id>/design/evidence/static-analysis-logs/ (conditional: when quality-gates.json adopted)
- openspec/changes/<change-id>/design/context-manifest.json (script-generated retrieval closure when strategy != none)

**Optional / legacy split outputs (opt-in)**

- openspec/changes/<change-id>/design/evidence/figma-layout-check.json (opt-in)
- openspec/changes/<change-id>/design/layout-mock-routes.json (opt-in)
- openspec/changes/<change-id>/design/footprint-delta.json (conditional: non-frozen tweaks for Stage 09 review)
- module cards <module_path>/MODULE.md (when creating or updating modules)
- conditionally applicable: baseline change request/ADR draft

**Output consumers**

- openspec/changes/<change-id>/tasks.md → 09
- openspec/changes/<change-id>/design/evidence/implementation-base.json → 09
- openspec/changes/<change-id>/design/evidence/implementation-diff.json → 09, 10
- openspec/changes/<change-id>/design/evidence/test-execution-check.json → 09
- openspec/changes/<change-id>/design/evidence/ui-wiring-check.json → 09
- openspec/changes/<change-id>/design/evidence/backend-wiring-check.json → 09
- openspec/changes/<change-id>/design/evidence/field-consistency-check.json → 09
- openspec/changes/<change-id>/design/evidence/smoke-check.json → 09
- openspec/changes/<change-id>/design/evidence/static-analysis.json → 09, 10
- openspec/changes/<change-id>/design/evidence/static-analysis-logs/ → evidence-only
- openspec/changes/<change-id>/design/context-manifest.json → evidence-only

**Downstream handoff**

- code diff, the entry snapshot and footprint evidence (design/evidence/implementation-base.json and design/evidence/implementation-diff.json), module cards, test report, test-execution-check.json, review conclusion, unresolved issues, figma-layout-check.json, ui-wiring-check.json, backend-wiring-check.json (when HTTP APIs exist), field-consistency-check.json (when applicable), layout-mock-routes.json (when present), smoke-check.json (when configured), and token check results
- when quality gates are adopted: openspec/changes/<change-id>/design/evidence/static-analysis.json, openspec/changes/<change-id>/design/evidence/static-analysis-logs/, and the ## Static analysis section in design/evidence/code-review.md

**Approval and gates**

- Approval: Builder automated verification PASS (verify-before-completion.py incl. HARD check-ui-wiring.py + footprint frozen); visual layout/token checks are deferred to Stage 09 as non-blocking advisory checks, and unified independent code review & verification runs in Stage 09
- Gate: TDD; scripts/test-all.sh; python scripts/verify-before-completion.py <change-id> (auto-detects affected stacks, runs each stack's tests + scripts/check-test-execution.py + HARD scripts/check-ui-wiring.py for all frontend UI Changes + scripts/check-backend-wiring.py when api/openapi.yaml exists + smoke check when configured + static gates); python scripts/implementation-snapshot.py <change-id> and python scripts/code-context.py <change-id>; python scripts/check-change-footprint.py <change-id> (writes implementation-diff.json; 08→09 hard gate runs --verify automatically at transition); when docs/architecture/quality-gates.json exists: check-quality-gates.py, run-quality-gates.py, check-static-analysis.py; baseline-governance.py check-change --phase implementation (check-figma-layout.py and check-design-tokens.py are NOT Stage 08 hard gates; they run optionally as non-blocking advisory visual checks in Stage 09)

**Baseline interaction**

- Read-only: approved design/baseline-impact.md; current docs/architecture/baseline-status.md version
- Produce/review: records of baseline conflicts found during implementation, and baseline change requests/ADRs when applicable
- Gate: do not modify the frozen baseline directly; pause affected tasks while unapproved; after approval, refresh the Change snapshot and re-verify

---

### 09 Unified independent code review and verification

- Scope: feature-level
- Skill: `independent-verifier`
- Prompt: `prompts/09-independent-verification.md`
- Dependencies (DAG): `08-implementation-orchestrator`

**Lean inputs (default reads, advisory budget)**

- implemented code diff and openspec/changes/<change-id>/design/evidence/implementation-diff.json
- current Change's specs, design/user-stories.md (ACs), design/test-cases.csv, design.md
- when applicable: api/openapi.yaml (plus optional api-io-mapping.csv, io-catalog.csv, interface-catalog.csv when present)
- when frontend UI is involved: design/ui-actions.csv (always HARD), plus optional design/figma-layout.csv and design/figma-audit.md for non-blocking Stage 09 advisory visual checks
- unified review checklist: .claude/skills/independent-verifier/references/code-review-checklist.md

> Budget (advisory): 5/8 items; when exceeded, narrow the scope or record why the extra reads are needed.

**On-demand inputs (read after a trigger; not counted in the default budget)**

- openspec/changes/<change-id>/proposal.md
- openspec/changes/<change-id>/tasks.md
- openspec/changes/<change-id>/design/evidence/static-analysis-logs/
- openspec/changes/<change-id>/design/ui-html/
- openspec/changes/<change-id>/design/figma-code/
- docs/product/BASELINE-BRIEF.md
- docs/product/capabilities.csv
- docs/product/modules.csv
- docs/architecture/code-layout.json
- docs/architecture/*
- docs/adr/*
- docs/product/open-questions.md
- docs/product/acceptance-policy.md

**Full contract inputs (content/material, audit set)**

- implemented code and revision/diff fingerprint

**Full contract inputs (documents/files, audit set)**

- openspec/changes/<change-id>/proposal.md, specs/<capability>/spec.md, design.md, tasks.md, design/user-stories.md (approved requirements, design, and AC)
- openspec/changes/<change-id>/api/openapi.yaml, design/api-io-mapping.csv, design/io-catalog.csv, design/interface-catalog.csv (when applicable)
- openspec/changes/<change-id>/design/figma-audit.md (when UI is involved, compare against the design source/platform selection, target framework/transcription notes, actual token values/PAGE specs/state decisions, requirements coverage matrix), openspec/changes/<change-id>/design/ui-html/ (HTML design documents and review entry), design/figma-code/ (target-framework design code transcribed in 06), design/figma-layout.csv (assertion mapping), and design/ui-actions.csv (button/dropdown/select/icon/link/menu/tab action mapping and user-confirmed local-only actions)
- docs/product/acceptance-policy.md (project-level acceptance criteria)
- openspec/changes/<change-id>/design/test-cases.csv (test cases and execution result verification)
- Builder test and verification evidence; docs/product/open-questions.md (append-only: new questions may be added; existing questions are closed only by their owner/user; verification must not close unresolved questions unilaterally)
- openspec/changes/<change-id>/traceability.csv (traceability matrix)
- docs/architecture/quality-gates.json and openspec/changes/<change-id>/design/static-waivers.json (when adopted; frozen gates and Change-scoped waivers independently re-checked)
- openspec/changes/<change-id>/design/evidence/static-analysis.json (when quality gates are adopted; 08 builder evidence and builder identity; 09 independently re-runs the gates)
- approved baseline snapshot and baseline-impact.md
- openspec/changes/<change-id>/design/baseline-binding.json (approved constraint bindings)
- docs/product/modules.csv and docs/architecture/code-layout.json (module ownership and layout read by the independent footprint recomputation)
- module cards (<module_path>/MODULE.md) created or updated by the slice (read-only verification)
- openspec/changes/<change-id>/design/evidence/static-analysis-logs/ (when quality gates are adopted; independent static rerun log verification)
- docs/architecture/baseline-status.md (current version)
- openspec/changes/<change-id>/design/evidence/figma-layout-check.json (measured in 08; 09 must independently rerun check-figma-layout.py)
- openspec/changes/<change-id>/design/layout-mock-routes.json (when present; deterministic API fixtures used by check-figma-layout.py --mock-routes)
- openspec/changes/<change-id>/design/evidence/ui-wiring-check.json (when UI is involved; 08 builder evidence; 09 independently re-runs check-ui-wiring.py --independent)
- openspec/changes/<change-id>/design/evidence/backend-wiring-check.json (when HTTP APIs exist; 08 builder evidence; 09 independently re-runs check-backend-wiring.py --independent)
- openspec/changes/<change-id>/design/evidence/field-consistency-check.json (when applicable; 08 builder evidence; 09 verifies or re-runs check-field-consistency.py --independent)
- openspec/changes/<change-id>/design/evidence/test-execution-check.json (08 builder test execution closure; 09 independently re-runs check-test-execution.py --independent)
- openspec/changes/<change-id>/design/evidence/smoke-check.json (when smoke command is configured in quality-gates.json)
- openspec/changes/<change-id>/design/evidence/implementation-base.json (entry snapshot used to recompute the diff independently)
- openspec/changes/<change-id>/design/evidence/implementation-diff.json (commit/diff SHA-256 and changed paths at the verified revision)
- docs/adr/README.md and docs/adr/* (read approved architecture decisions on demand)

**Outputs (content/material)**

- N/A

**Outputs (documents/files)**

- openspec/changes/<change-id>/design/evidence/code-review.md (unified independent Reviewer/Verifier != Builder)
- openspec/changes/<change-id>/design/evidence/independent-verification-report.md (auto-rendered via gen-verification-bundle.py)
- openspec/changes/<change-id>/design/evidence/independent-verification.json (auto-aggregated via gen-verification-bundle.py)
- openspec/changes/<change-id>/design/evidence/independent-test-execution-check.json (independent rerun)
- openspec/changes/<change-id>/design/evidence/independent-ui-wiring-check.json (conditional: frontend UI or reused via diff_sha256)
- openspec/changes/<change-id>/design/evidence/static-analysis-independent.json (conditional: quality gates or reused via diff_sha256)

**Optional / legacy split outputs (opt-in)**

- openspec/changes/<change-id>/design/evidence/independent-figma-layout-check.json (Stage 09 advisory visual check)
- openspec/changes/<change-id>/design/evidence/design-tokens-check.json (Stage 09 advisory visual check)

**Output consumers**

- openspec/changes/<change-id>/design/evidence/code-review.md → 10
- openspec/changes/<change-id>/design/evidence/independent-verification-report.md → 10
- openspec/changes/<change-id>/design/evidence/independent-verification.json → 10
- openspec/changes/<change-id>/design/evidence/independent-test-execution-check.json → evidence-only
- openspec/changes/<change-id>/design/evidence/independent-ui-wiring-check.json → evidence-only
- openspec/changes/<change-id>/design/evidence/static-analysis-independent.json → 10

**Downstream handoff**

- independent code review (design/evidence/code-review.md) with zero blocking findings
- independent verification report and JSON evidence (including static_checks when quality gates are adopted, independent-test-execution-check.json, and independent-ui-wiring-check.json for UI Changes)
- static-analysis-independent.json when quality gates are adopted
- per-AC verification results bound to real passed test_ids (or manual rows)
- affected-stack test commands and exit codes (recorded in test_runs with stack_id)
- layout_checks (per-PAGE asserted element count/max deviation/tolerance/missing elements/result/evidence)
- findings and items not executed

**Approval and gates**

- Approval: Unified independent code review & verification PASS; the Reviewer/Verifier must not be the same execution context as the Builder; failures/blockers return to Stage 08
- Gate: scripts/check-code-review.py --change <change-id> --strict (unified independent Reviewer/Verifier != Builder identity; ui-wiring-check.json is HARD for all frontend UI modes; visual figma-layout-check.json is advisory only); scripts/check-independent-verification.py (all applicable AC PASS bound to passed test_ids or manual rows, affected-stack test_runs exit 0, check-test-execution.py --independent, revision stable, read-only, no BLOCKER/CRITICAL, static_checks when quality-gates.json exists, HARD ui_wiring_check via diff_sha256 fingerprint reuse or independent run; visual check-figma-layout.py & check-design-tokens.py are non-blocking ADVISORY checks surfaced in advisory_ui_checks & independent-verification-report.md for Stage 10 human review); scripts/check-change-footprint.py <change-id> --verify; baseline-governance.py check-change --phase implementation

---

### 10 Human acceptance, archive, and baseline write-back

- Scope: single feature Change
- Skill: `acceptance-audit`
- Prompt: `prompts/10-acceptance-audit.md`
- Dependencies (DAG): `09-independent-verification`

**Lean inputs (default reads, advisory budget)**

- independent-verification-report.md and independent-verification.json
- current Change's design/user-stories.md (## Acceptance Walkthrough and ACs) and specs
- running acceptance environment entry point (URL/route)

> Budget (advisory): 3/8 items; when exceeded, narrow the scope or record why the extra reads are needed.

**On-demand inputs (read after a trigger; not counted in the default budget)**

- openspec/changes/<change-id>/design.md
- openspec/changes/<change-id>/traceability.csv
- openspec/changes/<change-id>/design/evidence/code-review.md
- openspec/changes/<change-id>/design/figma-audit.md
- openspec/changes/<change-id>/design/figma-layout.csv
- openspec/changes/<change-id>/design/figma-code/
- openspec/changes/<change-id>/design/test-cases.csv
- openspec/changes/<change-id>/design/interface-catalog.csv
- docs/adr/*
- docs/product/requirements-analysis.md
- docs/product/workflows.md
- docs/product/data-objects.csv
- docs/product/business-rules.md
- docs/product/acceptance-policy.md
- docs/product/BASELINE-BRIEF.md
- docs/product/change-sizing.md
- docs/product/lessons.md
- docs/product/decisions.md
- docs/product/assumptions.md

**Full contract inputs (content/material, audit set)**

- implemented code and test evidence
- running acceptance environment entry point (URL/route; for manual UI acceptance, sign off PAGEs with no deviations from machine evidence and check deviation/UI-DERIVED PAGEs side by side; do not use screenshots)

**Full contract inputs (documents/files, audit set)**

- openspec/changes/<change-id>/design/evidence/independent-verification-report.md and independent-verification.json (must PASS; revision must match the current acceptance code)
- openspec/changes/<change-id>/specs/<capability>/spec.md, design/user-stories.md, traceability.csv (approved AC/specs/traceability)
- openspec/changes/<change-id>/design.md (design basis)
- openspec/changes/<change-id>/design/evidence/code-review.md
- openspec/changes/<change-id>/design/evidence/implementation-diff.json (verified revision fingerprint)
- docs/architecture/quality-gates.json and openspec/changes/<change-id>/design/static-waivers.json (when adopted; gates file and Change-scoped waivers checked for expiry/validity)
- openspec/changes/<change-id>/design/evidence/static-analysis.json and openspec/changes/<change-id>/design/evidence/static-analysis-independent.json (when quality gates are adopted; acceptance reconciles ## Static analysis with these evidence files and rejects a non-PASS verdict, gates drift, or expired/invalid waivers)
- openspec/changes/<change-id>/design/figma-audit.md (when UI is involved, verify the design source/platform selection, target framework/transcription notes, actual token values/PAGE specs/state and requirements coverage matrix consistency with the HTML review entry or Figma file), openspec/changes/<change-id>/design/ui-html/ (HTML design documents and review entry), design/figma-code/ (target-framework design code transcribed in 06), design/figma-layout.csv (assertion mapping), and design/evidence/figma-layout-check.json (must PASS)
- openspec/changes/<change-id>/design/test-cases.csv (acceptance test coverage evidence)
- openspec/changes/<change-id>/design/interface-catalog.csv (cross-boundary interface acceptance evidence)
- openspec/changes/<change-id>/design/baseline-impact.md
- docs/architecture/baseline-status.md (current version)
- openspec/changes/<change-id>/design/baseline-binding.json (all applicable constraints have final verification evidence)
- docs/product/acceptance-policy.md (project-level acceptance criteria)
- docs/product/BASELINE-BRIEF.md, change-sizing.md (DoD), lessons.md, open-questions.md (resident baseline, definition of done, historical lessons, and open questions; open-questions is read-only)
- docs/product/decisions.md, assumptions.md (decision and assumption registers to be updated with acceptance results)
- docs/product/capabilities.csv, docs/product/modules.csv (capability progress and module ownership registries to write back after acceptance)
- docs/product/id-conventions.md (allocation rules for write-back baseline and Change IDs)
- docs/adr/README.md and docs/adr/* (read approved architecture decisions on demand)

**Outputs (content/material)**

- OpenSpec archive results and updated main specs (only after explicit approval)

**Outputs (documents/files)**

- openspec/changes/<change-id>/design/evidence/acceptance.md (auto-rendered via gen-acceptance.py)

**Optional / legacy split outputs (opt-in)**

- docs/product/capabilities.csv (strategy=module-packages write-back)
- docs/product/modules.csv (strategy=module-packages write-back)
- shared mutable write-back: docs/product/lessons.md, decisions.md, assumptions.md (only when reusable cross-feature updates occurred)

**Output consumers**

- openspec/changes/<change-id>/design/evidence/acceptance.md → evidence-only

**Downstream handoff**

- accepted and archived capability specs, acceptance evidence, and dependencies of subsequent Changes

**Approval and gates**

- Approval: archive only after explicit approval by the product owner; do not bypass with -y
- Gate: scripts/check-acceptance.py (ALL frontend UI Changes validate ## UI acceptance per-PAGE live sign-off and HARD ui-wiring-check.json PASS; Stage 09 visual figma-layout-check.json is advisory reference only and does NOT block human sign-off); python scripts/check-capabilities.py --completed <change-id>; python scripts/check-modules.py --completed <module-slug> (when the Change completes a module); when docs/architecture/quality-gates.json exists: verify-before-completion.sh and static-analysis evidence reconciled; actually run openspec validate/archive; stage 09 independent verification must PASS and the revision must be unchanged; baseline-governance.py check-change --phase acceptance

**Baseline interaction**

- Read-only: design/baseline-impact.md; current baseline status; approved ADRs/baseline change requests
- Produce/review: update docs/product/lessons.md, decisions.md, assumptions.md (write back only cross-feature decisions that are approved, implemented, and verified); impact review checklist for in-flight Changes; when the frozen baseline must be updated, submit a baseline amendment request and follow the open-amendment/close-amendment process; do not write baseline files directly
- Gate: write back only approved/implemented/verified cross-feature decisions; feature details stay in the Change

---
