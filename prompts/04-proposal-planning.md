# Prompt 04: Proposal Planning and Roadmap

- Stage: `04-proposal-planning` | Skill: `.claude/skills/proposal-planning/SKILL.md`
- Priorities / constraints (optional): `<optional>`

## Entry
1. `python scripts/workflow.py check-entry --step 04-proposal-planning`
2. `python scripts/agent-context.py --stage 04`

Follow `.claude/skills/proposal-planning/SKILL.md` (prefer 2–5 cohesive domain milestones with AC ≤ 30 each; optional `UI Mode` column overrides Stage 03 `ui_mode`; under `strategy=footprint`, `Code Target`, `capabilities.csv`, and `modules.csv` are optional).

## Mandatory Deliverable Handoff
- Run `python scripts/workflow.py finish-stage --step 04-proposal-planning --summary "<summary>"` (runs `check-stage.py --step 04`, `gen-stage-evidence.py`, `workflow.py request-review`, and `render-handoff.py`), fill `## Reviewer Focus`, and end the turn.
- Run `workflow.py approve --transition` only after the user explicitly approves (or under `risk-based` fast-track).
