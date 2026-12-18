# Prompt 01: Project Bootstrap and Toolchain Check

- Stage: `01-project-bootstrap` | Skill: `.claude/skills/project-bootstrap/SKILL.md`
- Goal & repo: `<project goal; greenfield or existing path>`

## Entry
1. `python scripts/workflow.py check-entry --step 01-project-bootstrap`
2. `python scripts/agent-context.py --stage 01`

Follow `.claude/skills/project-bootstrap/SKILL.md`.

## Mandatory Deliverable Handoff
- Run `python scripts/workflow.py finish-stage --step 01-project-bootstrap --summary "<summary>"` (runs `check-stage.py --step 01`, `gen-stage-evidence.py`, `workflow.py request-review`, and `render-handoff.py`), fill `## Reviewer Focus`, and end the turn.
- Run `workflow.py approve --transition` only after the user explicitly approves (or under `risk-based` fast-track).
