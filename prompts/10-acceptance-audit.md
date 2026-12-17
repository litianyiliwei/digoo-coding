# Prompt 10: Human Acceptance, Archive, and Baseline Write-Back

- Stage: `10-acceptance-audit` | Skill: `.claude/skills/acceptance-audit/SKILL.md`
- Methods: `verification-before-completion`, `baseline-impact-classification`
- Change ID & live acceptance URL: `<change-id; url / route>`

## Entry
1. `python scripts/workflow.py check-entry --step 10-acceptance-audit --change-id <change-id>`
2. `python scripts/agent-context.py --stage 10 --change <change-id>`

Follow `.claude/skills/acceptance-audit/SKILL.md` (no global mutations or `openspec archive` before user approval; lazy write-back after approval).

## Mandatory Deliverable Handoff
- Run pre-approval gates (`check-acceptance.py <change-id>`, `baseline-governance.py check-change --phase acceptance`, `openspec validate <change-id> --strict`), generate evidence (`gen-stage-evidence.py`), run `workflow.py request-review`, render handoff via `render-handoff.py`, and end the turn.
- Run `workflow.py approve`, lazy write-back, `transition`, and `workflow.py archive-change` only after the user explicitly approves.
