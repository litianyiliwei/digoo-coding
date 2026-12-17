---
name: proposal-planning
description: Slice project requirements into ordered, independently deliverable feature Changes, dependency DAG, and optional capability/module registries.
---

# Stage 04: Proposal Planning and Roadmap

## Role
Break the frozen project baseline into vertical, independently acceptable feature Changes and establish their acyclic dependency DAG and target platforms.

## Execution Flow
1. **Entry**: Run `workflow.py check-entry --step 04-proposal-planning` and `agent-context.py --stage 04`.
2. **Author Roadmap** (from `templates/product/lite/proposal-roadmap.md` [6-col] in `lite`/`footprint`, or `templates/product/proposal-roadmap.md` under `module-packages`; `ASSUMED: <basis>` when slicing is unambiguous):
   - Declare each candidate Change's scope, acyclic `Dependencies`, `Target Platforms`, `Demo Path`, `Value`, `Baseline Domains`, and `## Ordering Rationale` (`- <change> ← <dependency>: <reason>`).
   - Author `docs/product/modules.csv` and `docs/product/capabilities.csv` **only** when `code-layout.json` uses `strategy=module-packages`.
3. **Stage-End Gate**: Run `python scripts/check-stage.py --step 04` (auto-honors `strategy` and `governance_profile`) and fix any reported issues until exit 0.

## Input/Output/Handoff Contract
- **Inputs**: `python scripts/agent-context.py --stage 04` (`BASELINE-BRIEF.md`, `code-layout.json`, frozen baseline manifest/registry, `baseline-audit-report.md`).
- **Outputs**: `docs/product/proposal-roadmap.md` (plus `capabilities.csv` and `modules.csv` under `strategy=module-packages`).
- **Downstream Handoff**: Approved proposal roadmap, dependency DAG, and per-Change target platforms for Stage 05.
- **Review & Boundaries**:
  - Generate evidence (`gen-stage-evidence.py --step 04-proposal-planning`), run `workflow.py request-review`, render handoff (`render-handoff.py`), fill `## Reviewer Focus`, and end the turn. Advance per `approval_policy`. Follow `AGENTS.md`.
