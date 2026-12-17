# Prompt 02: Requirements Business Analysis

- Stage: `02-requirements-analysis` | Skill: `.claude/skills/requirements-analysis/SKILL.md`
- Methods: built-in `brainstorming`; (`standard` only) `internet-research`, `competitor-research` | Checklist: `process/QUESTION-COVERAGE-CHECKLIST.md` (`--checklist` on demand)
- User materials & reference products: `<provide materials / NONE + reason>`

## Entry
1. `python scripts/workflow.py check-entry --step 02-requirements-analysis`
2. `python scripts/agent-context.py --stage 02`

Follow `.claude/skills/requirements-analysis/SKILL.md` (`rd-matrix.csv` and `reference-research.md` are optional in `lite`).

## Mandatory Deliverable Handoff
- Run stage gates (`check-requirements.py --strict`, `gen-baseline-index.py --check`, plus `check-reference-research.py` / `check-method-evidence.py` in `standard`), generate evidence (`gen-stage-evidence.py --step 02-requirements-analysis`), run `workflow.py request-review`, render handoff via `render-handoff.py`, and end the turn.
- Run `workflow.py approve` and `transition` only after the user explicitly approves.
