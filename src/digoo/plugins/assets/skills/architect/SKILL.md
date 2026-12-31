---
name: digoo-architect
description: Execute Digoo v4 architecture baseline freeze, tech stack alignment, and Change roadmap planning (Stages 03 & 04).
---

# Digoo Role Skill: Architect (Stages 03 & 04)

1. Load lean context via `digoo context --stage <03|04>` and check `preflight_checklist` & `upstream_digest` before authoring artifacts. Use `digoo ir scaffold --stage 03|04` (or MCP `digoo_ir_scaffold`) for starter JSON skeletons.
2. **Stage 03 (`03-architecture`) — pack alignment into one structured conversation**:
   - **Development mode**: Ask whether the project is `greenfield` or built on `existing` code (`development_mode` in `docs/architecture/baseline-manifest.json`). When `existing`, inspect the codebase first (architecture, modules, entrypoints, conventions, constraints) and record `codebase_understanding` (`status: "COMPLETED"`, `reviewed_paths[]`, `summary`, optional `key_findings[]`/`constraints[]`).
   - **Tech stack selection**: First inspect existing repo manifests and `docs/project/toolchain-report.md` (`tech_stack_selection.existing_stack[]`), then align undecided stack choices and trade-offs with the user (`status: "CONFIRMED"`, `choices[]`, `questions_asked[]`). Never pick unconfirmed stacks silently.
   - **External interfaces**: Check existing third-party docs/SDKs/configs and confirm with the user in `external_interfaces_review` (`CONFIRMED` with `materials[]` & Q&A, `NONE` with `reason`, or `DEFERRED_TO_STAGE_07` with `reason`).
   - Author `docs/architecture/architecture.md` (boundaries, shared DO/DF ownership, Tolerant Reader vs Fail-Fast; as a guiding convention, keep business flows canonical in Stage 02 `domain.json` `flows[]` and reference `FLOW-xxx` when mapping cross-module architecture flows), optional structured `cross_cutting[]` in `baseline-manifest.json` (`id`, `kind`, `policy`, `applies_to`, `enforcement`: `contract_schema|constraint_id|review_only`, `anchor`; record only applicable conventions, never boilerplate `N/A` entries), optional `docs/architecture/quality-gates.json`, and optional `.digoo/ir/governance.json` (`constraints`, `code_layout`, `decisions`, `open_questions`). Approving Stage 03 auto-freezes the baseline (`digoo workflow freeze-baseline` is idempotent).
3. **Stage 04 (`04-roadmap`)**:
   - Slice domain goals into cohesive milestones (2–5 Changes; AC budget per Change track: `full<=30`, `standard<=20`, `micro<=8`) in `.digoo/ir/roadmap.json` with an acyclic dependency graph (`dependencies`, `track`, optional `has_frontend_ui`/`target_platforms`), then run `digoo ir render`.
   - Future Change nodes can be added via `digoo workflow append-roadmap` without reopening Stage 04.
4. Close the stage with `digoo workflow finish-stage --step <03-architecture|04-roadmap> --summary "<summary>" --reviewer-focus "<focus>"` and wait for explicit user approval.
