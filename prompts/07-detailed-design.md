# Prompt 07: Detailed Design, Interface, and Test Design

- Stage: `07-detailed-design` | Skill: `.claude/skills/detailed-design/SKILL.md`
- Conditional methods/refs: `opensource-reference-research`, `existing-code-impact-analysis`, `references/ui-actions-guide.md` | Checklist: `process/QUESTION-COVERAGE-CHECKLIST.md` (`--checklist` on demand)
- Change ID & existing paths / third-party APIs: `<change-id; paths or N/A>`

## Entry
1. `python scripts/workflow.py check-entry --step 07-detailed-design --change-id <change-id>`
2. `python scripts/agent-context.py --stage 07 --change <change-id> [--extract-ids FLOW-xxx,DO-xxx,BR-xxx]`

Follow `.claude/skills/detailed-design/SKILL.md` (use `design-lite.md` in `lite`; use compact 12-col `ui-actions.csv` covering all interactions + page data initialization; leave `dom_selector=AUTO` for HTML `data-node-id` elements).

## Mandatory Deliverable Handoff
- Run `python scripts/check-stage.py --step 07 --change-id <change-id>`, generate evidence (`gen-stage-evidence.py`), run `workflow.py request-review`, render handoff via `render-handoff.py`, and end the turn.
- Run `workflow.py approve` and `transition` only after the user explicitly approves.
