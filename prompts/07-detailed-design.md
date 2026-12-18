# Prompt 07: Detailed Design, Interface, and Test Design

- Stage: `07-detailed-design` | Skill: `.claude/skills/detailed-design/SKILL.md`
- Conditional methods/refs: `opensource-reference-research`, `existing-code-impact-analysis`, `references/ui-actions-guide.md` | Checklist: `process/QUESTION-COVERAGE-CHECKLIST.md` (`--checklist` on demand)
- Change ID & existing paths / third-party APIs: `<change-id; paths or N/A>`

## Entry
1. `python scripts/workflow.py check-entry --step 07-detailed-design --change-id <change-id>`
2. `python scripts/agent-context.py --stage 07 --change <change-id> [--extract-ids FLOW-xxx,DO-xxx,BR-xxx]`

Follow `.claude/skills/detailed-design/SKILL.md` (compact 12-col `ui-actions.csv` covering all interactions + page data initialization and `PAGE-00N` routes/viewports in `design.md` are HARD for ALL frontend UI modes; inline SQL DDL covers matching `snake_case` OpenAPI fields by convention so Field Inventory only needs aliases/`DERIVED(...)`/`REQUEST_ONLY`; `figma-layout.csv` and CSS token tables are opt-in for Stage 09 advisory visual checks).

## Mandatory Deliverable Handoff
- Run `python scripts/workflow.py finish-stage --step 07-detailed-design --change-id <change-id> --summary "<summary>"` (runs `check-stage.py --step 07`, `gen-stage-evidence.py`, `workflow.py request-review`, and `render-handoff.py`), fill `## Reviewer Focus`, and end the turn.
- Run `workflow.py approve --transition` only after the user explicitly approves.
