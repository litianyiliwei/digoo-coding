---
name: project-architecture-baseline
description: Design and freeze the project-level architecture baseline, shared contracts, code layout, optional static quality gates, and constraint registry.
---

# Stage 03: Project Architecture Baseline

## Role
Conduct the technology and boundary interview with the user/tech lead, author the project architecture baseline, and prepare the frozen baseline manifest and constraint registry.

## Required Methods & Guidance
- **Built-in `brainstorming` (internalized)**: clarify system origin (greenfield / secondary dev / hybrid), target tech stacks per declared platform, and third-party boundaries first (never silently assume tech stacks; compare ≥2 concrete alternatives for major architecture forks in `technology-decisions.md`; log open items in `docs/product/open-questions.md`).
- `opensource-reference-research` (`.claude/skills/opensource-reference-research/SKILL.md`): consult comparable open-source architectures when helpful (real `https://` URLs or `NONE + reason` mandatory only in `standard` profile).
- Review the `03-*` checklist summary from `agent-context.py --stage 03` (pass `--checklist` or open `process/QUESTION-COVERAGE-CHECKLIST.md` only for full interview phrasing).

## Execution Flow
1. Run `workflow.py check-entry --step 03-project-architecture-baseline` and `agent-context.py --stage 03 [--extract-ids FLOW-xxx,DO-xxx,BR-xxx]`.
2. **Mandatory Architecture Interview (never assume defaults)**:
   - Confirm target tech stack per declared platform (`web`/`h5`/`mini-program`/`app`/`desktop`/`pda`) and native/offline capabilities in `technology-decisions.md`.
   - Record `## Existing System Secondary-Development Constraints` (`LEGACY-*`, after reading actual repo/branch/commit, or `N/A + reason`) and `## Third-Party Interface Dependency List` (`EXT-*`, or `NONE + reason`).
   - Confirm `docs/architecture/code-layout.json` strategy (`footprint` default, `module-packages`, or `none`), roots, `integration_paths`, `frozen_paths`, and `dependency_rules`.
   - Confirm `docs/architecture/quality-gates.json` adoption: if adopted, cover **every** active stack in `code-layout.json` `roots` with static `tools`, `test` (`command`, `report_format`, `report_glob`), `ui_wiring` (client stacks), and optional `smoke` (structure/selection only at 03; installation/materialization happens in Stage 08) and set `QUALITY-STATIC-001` `ACTIVE`; otherwise omit the file and mark `QUALITY-STATIC-001` `RETIRED`.
3. **Author Architecture Baseline** (reference-style, never copying `docs/product/*`):
   - `system-context.md`, `domain-boundaries.md`, `containers-and-deployment.md`, `data-flows.md`, `logical-erd.md` (shared schema conventions: IDs, tenant scope, soft-delete, audit, optimistic lock)
   - `technology-decisions.md`, `api-conventions.md` (auth/token filter, unified envelope, pagination/idempotency/file protocols, `TraceId`/audit/masking/rate-limit, transaction/cache aspects), `frontend-conventions.md` (global state & logout cleanup, unified request/401-refresh layer, permission guards, `## Visual Conventions`), `test-strategy.md`, `docs/adr/README.md`
4. **Governance & Freeze Audit**:
   - Populate `baseline-manifest.json` (`governance_profile: "lite"` default) and `constraint-registry.json`, render `baseline-status.md` via `baseline-governance.py render-status`, and write `docs/project/baseline-audit-report.md`.
5. **Stage-End Gates**:
   - `python scripts/check-required-files.py --strict` (automatically skips absent `lite`-optional files)
   - `python scripts/check-architecture-baseline.py --strict`
   - `python scripts/check-quality-gates.py --root . --strict`
   - `python scripts/baseline-governance.py audit --require-frozen` (after owner freeze approval)
   - In `standard` profile: `python scripts/check-method-evidence.py --step 03-project-architecture-baseline --evidence workflow/evidence/project/03-project-architecture-baseline.json`

## Input/Output/Handoff Contract
- **Inputs**: `python scripts/agent-context.py --stage 03` (`BASELINE-BRIEF.md`, `toolchain-report.md`, `open-questions.md`, matched IDs via `--extract-ids`).
- **Outputs**: Declared `docs/architecture/*`, `docs/adr/README.md`, and `docs/project/baseline-audit-report.md`.
- **Downstream Handoff**: Frozen architecture baseline, `baseline-manifest.json`, `constraint-registry.json`, `code-layout.json`, and optional `quality-gates.json` for Stage 04.
- **Review & Boundaries**:
  - Generate evidence (`gen-stage-evidence.py --step 03-project-architecture-baseline`), run `workflow.py request-review`, render handoff via `render-handoff.py --step 03-project-architecture-baseline`, fill `## Reviewer Focus`, and end the turn. Advance only after explicit user approval. Follow `AGENTS.md`.
