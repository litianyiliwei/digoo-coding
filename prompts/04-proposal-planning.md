# Prompt 04: Proposal Planning and Roadmap

- Stage: `04-proposal-planning` | Skill: `.claude/skills/proposal-planning/SKILL.md`
- Priorities / constraints (optional): `<optional>`

## Entry
1. `python scripts/workflow.py check-entry --step 04-proposal-planning`
2. `python scripts/agent-context.py --stage 04`

Follow `.claude/skills/proposal-planning/SKILL.md` (`capabilities.csv` and `modules.csv` are skipped under `strategy=footprint`).

## Mandatory Deliverable Handoff
- Run `check-roadmap.py --strict` (plus `check-capabilities.py`/`check-modules.py` under `module-packages`), generate evidence (`gen-stage-evidence.py --step 04-proposal-planning`), run `workflow.py request-review`, render handoff via `render-handoff.py`, and end the turn.
- Run `workflow.py approve` and `transition` only after the user explicitly approves (or under `risk-based` fast-track).
