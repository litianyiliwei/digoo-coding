# Prompt 05: Proposal-Level Requirements Analysis

- Stage: `05-feature-requirements` | Skill: `.claude/skills/feature-requirements/SKILL.md`
- Method: `baseline-impact-classification` | Checklist: `process/QUESTION-COVERAGE-CHECKLIST.md` (`--checklist` on demand)
- Change ID & scope: `<change-id; optional extra constraints>`

## Entry
1. `python scripts/workflow.py start-change --change-id <change-id>` (if not started)
2. `python scripts/workflow.py check-entry --step 05-feature-requirements --change-id <change-id>`
3. `python scripts/agent-context.py --stage 05 --change <change-id> [--extract-ids FLOW-xxx,DO-xxx,BR-xxx]`

Follow `.claude/skills/feature-requirements/SKILL.md` (do not create `design.md` here; compact `CHANGE_ONLY` `baseline-impact.md` card allowed in `lite`).

## Mandatory Deliverable Handoff
- Run `check-requirements.py --change <change-id> --strict`, `openspec validate <change-id> --strict`, `check-baseline-impact.py <change-id>`, `baseline-governance.py check-change --change-id <change-id> --phase requirement`, generate evidence (`gen-stage-evidence.py`), run `workflow.py request-review`, render handoff via `render-handoff.py`, and end the turn.
- Run `workflow.py approve` and `transition` only after the user explicitly approves.
