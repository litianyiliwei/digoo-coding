# Prompt 00: Next-Step Workflow Orchestration

- Skill: `.claude/skills/workflow-orchestrator/SKILL.md`
- Goal / Change ID (optional): `<none / change-id>`

## Entry
1. `python scripts/next-step.py`
2. `python scripts/workflow.py list-changes`

Follow `.claude/skills/workflow-orchestrator/SKILL.md` to select **one** safe next stage and emit its `check-entry` and `agent-context.py` commands.

## Mandatory Deliverable Handoff
- Run `workflow.py check-entry` before starting the selected stage.
- At stage end, finalize via `workflow.py finish-stage` (runs `check-stage.py`, `gen-stage-evidence.py`, `workflow.py request-review`, and `render-handoff.py`) and end the turn. Run `workflow.py approve --transition` only after the user explicitly approves (never edit `workflow-state.json` directly).
