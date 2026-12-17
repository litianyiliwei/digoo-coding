# Prompt 07: Detailed Design, Interface, and Test Design

- Stage: `07-detailed-design` | Skill: `.claude/skills/detailed-design/SKILL.md`
- Conditional methods/refs: `opensource-reference-research`, `existing-code-impact-analysis`, `references/ui-actions-guide.md` | Checklist: `process/QUESTION-COVERAGE-CHECKLIST.md` (`--checklist` on demand)
- Change ID & existing paths / third-party APIs: `<change-id; paths or N/A>`

## Entry
1. `python scripts/workflow.py check-entry --step 07-detailed-design --change-id <change-id>`
2. `python scripts/agent-context.py --stage 07 --change <change-id> [--extract-ids FLOW-xxx,DO-xxx,BR-xxx]`

Follow `.claude/skills/detailed-design/SKILL.md` (substantive `design.md` sections only in `lite`; use `gen-traceability.py` if traceability is needed).

## Mandatory Deliverable Handoff
- Run `check-design-assets.sh <change-id> --strict`, `check-baseline-impact.py <change-id> --strict`, `baseline-governance.py check-change --change-id <change-id> --phase design`, `check-change-footprint.py <change-id> --declaration-only`, generate evidence (`gen-stage-evidence.py`), run `workflow.py request-review`, render handoff via `render-handoff.py`, and end the turn.
- Run `workflow.py approve` and `transition` only after the user explicitly approves.
