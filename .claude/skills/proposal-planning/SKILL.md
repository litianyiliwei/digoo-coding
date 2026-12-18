---
name: proposal-planning
description: Slice project requirements into ordered, independently deliverable feature Changes, dependency DAG, and optional capability/module registries.
---

# Stage 04: Proposal Planning and Roadmap

## Role
Break the frozen project baseline into vertical, independently acceptable, **milestone-aligned** Changes (typically 2–5 cohesive domain milestones with AC ≤ 30 each rather than 15–20 tiny page-by-page slices) and establish their acyclic dependency DAG, target platforms, and optional per-Change `UI Mode` overrides.

## Execution Flow
1. **Entry**: Run `workflow.py check-entry --step 04-proposal-planning` and `agent-context.py --stage 04`.
2. **Author Roadmap** (from `templates/product/lite/proposal-roadmap.md` under `footprint`, or `templates/product/proposal-roadmap.md` under `module-packages`; `ASSUMED: <basis>` when slicing is unambiguous):
   - Group tightly coupled CRUD/flows of the same business domain into cohesive milestone Changes (default AC budget ≤ 30 per Change); keep separate milestones when roles/dependencies/acceptance boundaries are distinct.
   - Declare each candidate Change's scope, acyclic `Dependencies`, `Target Platforms` (UI and/or non-UI canonical tokens), optional `UI Mode` (`inherit` or override `design-first | requirements-direct | mixed | no-ui`), `Demo Path`, `Value`, `Baseline Domains`, and `## Ordering Rationale` (`- <change> ← <dependency>: <reason>`). Under `strategy=footprint`, `Code Target` is optional (omit or write `-`; exact paths are declared and hard-gated in Stage 07 `### Implementation Slice`).
   - Author `docs/product/modules.csv` and `docs/product/capabilities.csv` **only** when `code-layout.json` uses `strategy=module-packages`.
3. **Stage-End Finalize**: Run `python scripts/workflow.py finish-stage --step 04-proposal-planning --summary "<summary>"` (runs `check-stage.py --step 04` → `gen-stage-evidence.py` → `request-review` → `render-handoff.py`) and fix any reported issues until exit 0.

## Input/Output/Handoff Contract
- **Inputs**: `python scripts/agent-context.py --stage 04` (`BASELINE-BRIEF.md`, `code-layout.json`, frozen baseline manifest/registry, `baseline-audit-report.md`).
- **Outputs**: `docs/product/proposal-roadmap.md` (plus `capabilities.csv` and `modules.csv` under `strategy=module-packages`).
- **Downstream Handoff**: Approved proposal roadmap, dependency DAG, and per-Change target platforms for Stage 05.
- **Review & Boundaries**:
  - Finalize via `workflow.py finish-stage --step 04-proposal-planning --summary "<summary>"`, fill `## Reviewer Focus`, and end the turn. Advance via `workflow.py approve --step 04-proposal-planning --approver "<user>" --transition` (or per `approval_policy`). Follow `AGENTS.md`.
