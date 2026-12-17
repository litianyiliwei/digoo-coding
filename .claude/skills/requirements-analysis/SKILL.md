---
name: requirements-analysis
description: Conduct project-level requirements business analysis, target-platform inventory, and product baseline authoring.
---

# Stage 02: Requirements Business Analysis

## Role
Transform user goals, interviews, and (optional in `lite`) reference research into a closed, verifiable project product baseline (`FLOW`/`NODE`/`DO`/`BR` + target platforms).

## Red Lines & On-Demand References
- **Built-in `brainstorming`**: clarify unclear goals, scope, roles, and edge cases first (`ASSUMED: <basis>` when unambiguous; compare ≥2 alternatives in `docs/product/decisions.md`; log open items in `docs/product/open-questions.md`).
- **Research (`standard` profile; optional in `lite`)**: use `competitor-research` (`.claude/skills/competitor-research/SKILL.md`) and `internet-research` (real URLs + dates) into `docs/product/reference-research.md`; never fabricate URLs or self-approve major deviations.
- **Optional checklist**: pass `--checklist` to `agent-context.py --stage 02` (or open `process/QUESTION-COVERAGE-CHECKLIST.md`) only when conducting full interview elicitation.

## Execution Flow
1. **Entry**: Run `workflow.py check-entry --step 02-requirements-analysis` and `agent-context.py --stage 02`.
2. **Author Product Baseline**:
   - **`lite` profile (default — 4 consolidated files from `templates/product/lite/*`)**: author `docs/product/BASELINE-BRIEF.md` (≤ 60 lines), `docs/product/requirements.md` (in-scope `## Target Platforms`, `FLOW`/`NODE`, `BR`, glossary/decisions), `docs/product/domain-model.csv`, and `docs/product/open-questions.md`. (`BASELINE-INDEX.md`, `id-conventions.md`, `change-sizing.md`, `acceptance-policy.md`, `rd-matrix.csv`, `reference-research.md`, and `lessons.md` are optional / lazy-created.)
   - **`standard` profile (split templates from `templates/product/*`)**: confirm all 9 canonical platform rows with `YES`/`NO` (+ reason) in `requirements-analysis.md`, author the full split `docs/product/*` files (`workflows.md`, `data-objects.csv`, `rd-matrix.csv`, `business-rules.md`, `role-permission-matrix.csv`, `glossary.md`, `acceptance-policy.md`, `open-questions.md`, `decisions.md`, `assumptions.md`, `change-sizing.md`, `id-conventions.md`, `lessons.md`, `reference-research.md`), write `BASELINE-BRIEF.md`, and run `python scripts/gen-baseline-index.py --write`.
3. **Stage-End Gate**: Run `python scripts/check-stage.py --step 02` (auto-honors `lite` vs `standard`) and fix every reported issue until exit 0.

## Input/Output/Handoff Contract
- **Inputs**: `python scripts/agent-context.py --stage 02` (user materials, open questions, matched IDs via `--extract-ids`).
- **Outputs**: Declared `docs/product/*` artifacts (`rd-matrix.csv` and `reference-research.md` optional in `lite`).
- **Downstream Handoff**: Approved product baseline (`FLOW`/`NODE`/`DO`/`BR`, target platforms, `BASELINE-BRIEF.md`) for Stage 03.
- **Review & Boundaries**:
  - Generate evidence (`gen-stage-evidence.py --step 02-requirements-analysis`), run `workflow.py request-review`, render handoff (`render-handoff.py`), fill `## Reviewer Focus`, and end the turn. Advance only after explicit user approval. Follow `AGENTS.md`.
