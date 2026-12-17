---
name: requirements-analysis
description: Conduct project-level requirements business analysis, target-platform inventory, and product baseline authoring.
---

# Stage 02: Requirements Business Analysis

## Role
Transform user goals, interviews, and (optional in `lite`) reference research into a closed, verifiable project product baseline (`FLOW`/`NODE`/`DO`/`BR` + target platforms).

## Required Methods & Guidance
- **Built-in `brainstorming` (internalized)**: surface unclear goals, scope, roles, and edge cases first (infer unambiguous facts with `ASSUMED: <basis>`; compare ≥2 alternatives for major product forks in `docs/product/decisions.md`; log open items in `docs/product/open-questions.md`).
- In `standard` profile (optional in `lite`): run `competitor-research` (`.claude/skills/competitor-research/SKILL.md`) and `internet-research` (real URLs + access dates) into `docs/product/reference-research.md`.
- Review the `02-*` checklist summary from `agent-context.py --stage 02` (pass `--checklist` or open `process/QUESTION-COVERAGE-CHECKLIST.md` only for full interview phrasing).

## Execution Flow
1. Run `workflow.py check-entry --step 02-requirements-analysis` and `agent-context.py --stage 02`.
2. **Discovery & Target Platforms**: Interview on goals, non-goals, roles, constraints, and target client forms. Fill `## 10. Target Platforms and Client Forms` in `docs/product/requirements-analysis.md` (`web`/`h5`/`mini-program`/`app`/`android`/`ios`/`harmonyos`/`desktop`/`pda`, explicit `YES`/`NO`, ≥1 `YES`, reason for every `NO`).
3. **Core Business Model** (using `templates/product/*`):
   - Core files: `requirements-analysis.md`, `workflows.md` (node tables with role and input/output `DO`), `data-objects.csv`, `business-rules.md`, `role-permission-matrix.csv`, `glossary.md`, `acceptance-policy.md`, `open-questions.md`, `decisions.md`, `assumptions.md`, `change-sizing.md`, `id-conventions.md`, `lessons.md`.
   - **`standard` profile only (optional in `lite`)**: `docs/product/rd-matrix.csv` and `docs/product/reference-research.md` (with `## 9. Similar Product Deviation Confirmation`).
4. **Standing Entry Point & Index**:
   - Author `docs/product/BASELINE-BRIEF.md` (≤ 60 lines; one-page resident summary for Stages 03–05).
   - Generate `docs/product/BASELINE-INDEX.md` via `python scripts/gen-baseline-index.py --write`.
5. **Stage-End Gates**:
   - `python scripts/check-requirements.py --strict` (automatically skips absent `rd-matrix.csv` in `lite`)
   - `python scripts/gen-baseline-index.py --check`
   - `python scripts/check-output-context.py --stage 02`
   - In `standard` profile: `python scripts/check-reference-research.py --strict` and `python scripts/check-method-evidence.py --step 02-requirements-analysis --evidence workflow/evidence/project/02-requirements-analysis.json`

## Input/Output/Handoff Contract
- **Inputs**: `python scripts/agent-context.py --stage 02` (user materials, open questions, matched IDs via `--extract-ids`).
- **Outputs**: Declared `docs/product/*` artifacts (`rd-matrix.csv` and `reference-research.md` optional in `lite`).
- **Downstream Handoff**: Approved product baseline (`FLOW`/`NODE`/`DO`/`BR`, target platforms, `BASELINE-BRIEF.md`) for Stage 03.
- **Review & Boundaries**:
  - Generate evidence (`gen-stage-evidence.py --step 02-requirements-analysis`), run `workflow.py request-review`, render handoff via `render-handoff.py --step 02-requirements-analysis`, fill `## Reviewer Focus`, and end the turn. Advance only after explicit user approval. Follow `AGENTS.md`.
