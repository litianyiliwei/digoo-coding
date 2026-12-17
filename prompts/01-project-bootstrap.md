# Prompt 01: Project Bootstrap and Toolchain Check

- Stage: `01-project-bootstrap` | Skill: `.claude/skills/project-bootstrap/SKILL.md`
- Goal & repo: `<project goal; greenfield or existing path>`

## Entry
1. `python scripts/workflow.py check-entry --step 01-project-bootstrap`
2. `python scripts/agent-context.py --stage 01`

Follow `.claude/skills/project-bootstrap/SKILL.md`.

## Mandatory Deliverable Handoff
- Run `check-package.py` and `check-toolchain.py --strict`, generate evidence (`gen-stage-evidence.py --step 01-project-bootstrap`), run `workflow.py request-review`, render handoff via `render-handoff.py`, and end the turn.
- Run `workflow.py approve` and `transition` only after the user explicitly approves (or under `risk-based` fast-track).
