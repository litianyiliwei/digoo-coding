# Prompt 02: Requirements Business Analysis

- Stage: `02-requirements-analysis` | Skill: `.claude/skills/requirements-analysis/SKILL.md`
- Methods: built-in `brainstorming`; opt-in `internet-research`, `competitor-research` | Checklist: `process/QUESTION-COVERAGE-CHECKLIST.md` (`--checklist` on demand)
- User materials & reference products: `<provide materials / NONE + reason>`

## Entry
1. `python scripts/workflow.py check-entry --step 02-requirements-analysis`
2. `python scripts/agent-context.py --stage 02`

Follow `.claude/skills/requirements-analysis/SKILL.md` (same flow across all UI strategies; supports UI and non-UI platforms `api|backend|cli|service|worker|sdk`; consolidated `templates/product/lite/*` recommended, split `templates/product/*` also supported).

## Mandatory Deliverable Handoff
- Run `python scripts/workflow.py finish-stage --step 02-requirements-analysis --summary "<summary>"` (runs `check-stage.py --step 02`, `gen-stage-evidence.py`, `workflow.py request-review`, and `render-handoff.py`), fill `## Reviewer Focus`, and end the turn.
- Run `workflow.py approve --transition` only after the user explicitly approves.
