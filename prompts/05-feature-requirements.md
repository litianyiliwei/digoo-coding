# Prompt 05: Proposal-Level Requirements Analysis

- Stage: `05-feature-requirements` | Skill: `.claude/skills/feature-requirements/SKILL.md`
- Method: `baseline-impact-classification` | Checklist: `process/QUESTION-COVERAGE-CHECKLIST.md` (`--checklist` on demand)
- Change ID & scope: `<change-id; optional extra constraints>`

## Entry
1. `python scripts/workflow.py start-change --change-id <change-id>` (if not started)
2. `python scripts/workflow.py check-entry --step 05-feature-requirements --change-id <change-id>`
3. `python scripts/agent-context.py --stage 05 --change <change-id> [--extract-ids FLOW-xxx,DO-xxx,BR-xxx]`

Follow `.claude/skills/feature-requirements/SKILL.md` (do not create `design.md` here; compact AC index table + optional `Slice position` supported; default AC budget ≤ 30; optional `- UI mode:` override; compact `CHANGE_ONLY` `baseline-impact.md` card allowed; zero-constraint `baseline-binding.json` auto-approves).

## Mandatory Deliverable Handoff
- Run `python scripts/workflow.py finish-stage --step 05-feature-requirements --change-id <change-id> --summary "<summary>"` (runs `check-stage.py --step 05`, `gen-stage-evidence.py`, `workflow.py request-review`, and `render-handoff.py`), fill `## Reviewer Focus`, and end the turn.
- Run `workflow.py approve --transition` only after the user explicitly approves (05→07 automatically skips Stage 06 when `ui_mode` requires no visual design).
