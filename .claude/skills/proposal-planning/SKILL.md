---
name: proposal-planning
description: Slice project requirements into ordered, independently deliverable feature Changes, dependency DAG, and optional capability/module registries.
---

# Stage 04: Proposal Planning and Roadmap

## Role
Break the frozen project baseline into vertical, independently acceptable feature Changes and establish their acyclic dependency DAG and target platforms.

## Guidance
- Derive slicing boundaries and ordering directly from the frozen baselines (`ASSUMED: <basis>` when unambiguous; compare alternatives only for genuine dependency trade-offs).
- Under `strategy=footprint` (default) or `none`, `docs/product/capabilities.csv` and `docs/product/modules.csv` are skipped (only required under `strategy=module-packages`).

## Execution Flow
1. Run `workflow.py check-entry --step 04-proposal-planning` and `agent-context.py --stage 04`.
2. **Optional Registries (`strategy=module-packages` only)**: initialize `docs/product/modules.csv` and `docs/product/capabilities.csv` aligned with `code-layout.json`.
3. **Author `docs/product/proposal-roadmap.md`** (using `templates/product/proposal-roadmap.md`):
   - List each candidate Change with clear scope, `Dependencies` (`none`/`N/A` or semicolon-separated accepted prerequisite Change IDs), `Target Platforms`, `Demo Path`, `Value`, and `Baseline Domains` (plus module columns when `strategy=module-packages`).
   - Explain every dependency edge in `## Ordering Rationale` (`- <change> ← <dependency>: <reason>`).
4. **Stage-End Gates**:
   - `python scripts/check-roadmap.py --strict`
   - Under `strategy=module-packages`: `python scripts/check-capabilities.py` and `python scripts/check-modules.py`
   - In `standard` profile: `python scripts/check-method-evidence.py --step 04-proposal-planning --evidence workflow/evidence/project/04-proposal-planning.json`

## Input/Output/Handoff Contract
- **Inputs**: `python scripts/agent-context.py --stage 04` (`BASELINE-BRIEF.md`, `code-layout.json`, frozen baseline manifest/registry, `baseline-audit-report.md`).
- **Outputs**: `docs/product/proposal-roadmap.md` (plus `capabilities.csv` and `modules.csv` under `strategy=module-packages`).
- **Downstream Handoff**: Approved proposal roadmap, dependency DAG, and per-Change target platforms for Stage 05.
- **Review & Boundaries**:
  - Generate evidence (`gen-stage-evidence.py --step 04-proposal-planning`), run `workflow.py request-review`, render handoff via `render-handoff.py --step 04-proposal-planning`, fill `## Reviewer Focus`, and end the turn. Advance per `approval_policy`. Follow `AGENTS.md`.
