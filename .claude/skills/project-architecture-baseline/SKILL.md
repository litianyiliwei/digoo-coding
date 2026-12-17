---
name: project-architecture-baseline
description: Design and freeze the project-level architecture baseline, shared contracts, code layout, optional static quality gates, and constraint registry.
---

# Stage 03: Project Architecture Baseline

## Role
Conduct the technology and boundary interview with the user/tech lead, author the project architecture baseline, and prepare the frozen baseline manifest and constraint registry.

## Red Lines & On-Demand References
- **Never silently assume tech stacks or system origin**: confirm greenfield/secondary-dev/hybrid, per-platform tech stacks, `code-layout.json` strategy (`footprint` default, `module-packages`, or `none`), and `quality-gates.json` adoption explicitly via built-in `brainstorming` (compare ≥2 alternatives for major forks in `technology-decisions.md`; log open items in `docs/product/open-questions.md`).
- **Open-source research**: load `opensource-reference-research` (`.claude/skills/opensource-reference-research/SKILL.md`) when helpful (mandatory real URL or `NONE + reason` only in `standard` profile).
- **Optional checklist**: pass `--checklist` to `agent-context.py --stage 03` (or open `process/QUESTION-COVERAGE-CHECKLIST.md`) only when conducting full interview elicitation.

## Execution Flow
1. **Entry**: Run `workflow.py check-entry --step 03-project-architecture-baseline` and `agent-context.py --stage 03 [--extract-ids FLOW-xxx,DO-xxx,BR-xxx]`.
2. **Author Architecture Baseline** (reference-style without copying `docs/product/*`):
   - **`lite` profile (default — 5 consolidated files from `templates/project-baseline/lite/*`)**: author `docs/architecture/architecture.md` (system context, boundaries, containers, data flows, logical ERD), `docs/architecture/technology-decisions.md` (`LEGACY-*`/`EXT-*` or `N/A`/`NONE + reason`), `docs/architecture/conventions.md` (`## API Conventions`, `## Frontend Conventions` with `### Visual Conventions`, `## Test Strategy`), `docs/architecture/code-layout.json`, optional `docs/architecture/quality-gates.json`, and `docs/architecture/baseline-manifest.json` (`constraint-registry.json`, `baseline-status.md`, `baseline-audit-report.md`, and `docs/adr/README.md` are optional unless `LEGACY-*`/`EXT-*` constraints are needed).
   - **`standard` profile (split templates from `templates/project-baseline/*`)**: author all split `docs/architecture/*` docs, `docs/adr/README.md`, `code-layout.json`, optional `quality-gates.json`, `baseline-manifest.json`, `constraint-registry.json`, `baseline-status.md` (`baseline-governance.py render-status`), and `docs/project/baseline-audit-report.md`.
3. **Stage-End Gate**: Run `python scripts/check-stage.py --step 03` (add `--require-frozen` after owner freeze approval) and fix all reported issues until exit 0.

## Input/Output/Handoff Contract
- **Inputs**: `python scripts/agent-context.py --stage 03` (`BASELINE-BRIEF.md`, `toolchain-report.md`, `open-questions.md`, matched IDs via `--extract-ids`).
- **Outputs**: Declared `docs/architecture/*`, `docs/adr/README.md`, and `docs/project/baseline-audit-report.md`.
- **Downstream Handoff**: Frozen architecture baseline, `baseline-manifest.json`, `constraint-registry.json`, `code-layout.json`, and optional `quality-gates.json` for Stage 04.
- **Review & Boundaries**:
  - Generate evidence (`gen-stage-evidence.py --step 03-project-architecture-baseline`), run `workflow.py request-review`, render handoff (`render-handoff.py`), fill `## Reviewer Focus`, and end the turn. Advance only after explicit user approval. Follow `AGENTS.md`.
