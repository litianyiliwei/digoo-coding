# Prompt 10: Human Acceptance, Archive, and Baseline Write-Back

- Stage: `10-acceptance-audit` | Skill: `.claude/skills/acceptance-audit/SKILL.md`
- Methods: `verification-before-completion`, `baseline-impact-classification`
- Change ID & live acceptance URL: `<change-id; url / route>`

## Entry
1. `python scripts/workflow.py check-entry --step 10-acceptance-audit --change-id <change-id>`
2. `python scripts/agent-context.py --stage 10 --change <change-id>`

Follow `.claude/skills/acceptance-audit/SKILL.md` (render `acceptance.md` via `scripts/gen-acceptance.py`; no global mutations or `openspec archive` before user approval; lazy write-back after approval).

## Mandatory Deliverable Handoff
- Run `python scripts/workflow.py finish-stage --step 10-acceptance-audit --change-id <change-id> --summary "<summary>"` (runs `check-stage.py --step 10`, `gen-stage-evidence.py`, `workflow.py request-review`, and `render-handoff.py`), fill `## Reviewer Focus`, and end the turn.
- Only after the user explicitly approves: perform lazy write-back (if needed), run `workflow.py approve --transition`, and run `workflow.py archive-change --change-id <change-id>`.
