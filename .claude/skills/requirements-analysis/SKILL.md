---
name: requirements-analysis
description: Conduct project-level requirements business analysis, target-platform inventory, and product baseline authoring.
---

# Stage 02: Requirements Business Analysis

## Role
Transform user goals, interviews, and optional reference research into a closed, verifiable project product baseline (`FLOW`/`NODE`/`DO`/`BR` + target platforms). **Stage 02 is identical across all UI strategies** — do not ask about UI design vs direct-code strategy here (Stage 03 decides `ui_mode`).

## Red Lines & On-Demand References
- **Built-in `brainstorming`**: clarify unclear goals, scope, roles, and edge cases first (`ASSUMED: <basis>` when unambiguous; compare ≥2 alternatives in `docs/product/decisions.md`; log open items in `docs/product/open-questions.md`).
- **Opt-in Research**: use `competitor-research` (`.claude/skills/competitor-research/SKILL.md`) and `internet-research` (real URLs + dates) into `docs/product/reference-research.md` when researching reference products; if the file is created it is validated strictly (never fabricate URLs or self-approve major deviations), and if omitted it is cleanly skipped.
- **Optional checklist**: pass `--checklist` to `agent-context.py --stage 02` (or open `process/QUESTION-COVERAGE-CHECKLIST.md`) only when conducting full interview elicitation.

## Execution Flow
1. **Entry**: Run `workflow.py check-entry --step 02-requirements-analysis` and `agent-context.py --stage 02`.
2. **Author Product Baseline** (unified governance accepts consolidated default OR legacy split files seamlessly):
   - **Recommended consolidated layout (4 files from `templates/product/lite/*`)**: author `docs/product/BASELINE-BRIEF.md` (≤ 60 lines), `docs/product/requirements.md` (in-scope `## Target Platforms` using UI platforms `web|h5|mini-program|app|android|ios|harmonyos|desktop|pda` and/or non-UI platforms `api|backend|cli|service|worker|sdk`, `FLOW`/`NODE`, `BR`, glossary/decisions), `docs/product/domain-model.csv`, and `docs/product/open-questions.md`.
   - **Opt-in audit / split artifacts**: `rd-matrix.csv`, `reference-research.md`, `BASELINE-INDEX.md` (`gen-baseline-index.py --write`), `change-sizing.md`, `id-conventions.md`, `acceptance-policy.md`, `role-permission-matrix.csv`, `decisions.md`, `assumptions.md`, and `lessons.md` are validated whenever present and cleanly skipped when absent.
3. **Stage-End Finalize**: Run `python scripts/workflow.py finish-stage --step 02-requirements-analysis --summary "<summary>"` (runs `check-stage.py --step 02` → `gen-stage-evidence.py` → `request-review` → `render-handoff.py`) and fix every reported issue until exit 0.

## Input/Output/Handoff Contract
- **Inputs**: `python scripts/agent-context.py --stage 02` (user materials, open questions, matched IDs via `--extract-ids`).
- **Outputs**: Core `docs/product/*` artifacts (`requirements.md` + `domain-model.csv` + `BASELINE-BRIEF.md` + `open-questions.md`, or split equivalents; `rd-matrix.csv` and `reference-research.md` opt-in).
- **Downstream Handoff**: Approved product baseline (`FLOW`/`NODE`/`DO`/`BR`, target platforms, `BASELINE-BRIEF.md`) for Stage 03.
- **Review & Boundaries**:
  - Finalize via `workflow.py finish-stage --step 02-requirements-analysis --summary "<summary>"`, fill `## Reviewer Focus`, and end the turn. Advance only after explicit user approval (`workflow.py approve --step 02-requirements-analysis --approver "<user>" --transition`). Follow `AGENTS.md`.
