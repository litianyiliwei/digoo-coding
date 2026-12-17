# Prompt 02: Requirements Business Analysis

- Stage: `02-requirements-analysis` | Skill: `.claude/skills/requirements-analysis/SKILL.md`
- Methods: built-in `brainstorming`; (`standard` only) `internet-research`, `competitor-research` | Checklist: `process/QUESTION-COVERAGE-CHECKLIST.md` (`--checklist` on demand)
- User materials & reference products: `<provide materials / NONE + reason>`

## Entry
1. `python scripts/workflow.py check-entry --step 02-requirements-analysis`
2. `python scripts/agent-context.py --stage 02`

Follow `.claude/skills/requirements-analysis/SKILL.md` (`lite` default uses 4 consolidated files under `templates/product/lite/*`; `standard` uses split `templates/product/*`).

## Mandatory Deliverable Handoff
- Run `python scripts/check-stage.py --step 02`, generate evidence (`gen-stage-evidence.py --step 02-requirements-analysis`), run `workflow.py request-review`, render handoff via `render-handoff.py`, and end the turn.
- Run `workflow.py approve` and `transition` only after the user explicitly approves.
