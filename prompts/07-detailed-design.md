# Prompt 07: Detailed Design, Interface, and Test Design

- Stage ID: `07-detailed-design` (Change-scoped)
- Authoritative Skill: `.claude/skills/detailed-design/SKILL.md`
- Conditional method/reference skills: `opensource-reference-research`, `existing-code-impact-analysis` (when modifying existing code), `detailed-design/references/ui-actions-guide.md` (when UI is involved)

## User Input
- Change ID: `<change-id>`
- Known open-source reference repositories/libraries (if any): `<GitHub/Gitee URLs or none>`
- Existing code paths (if modifying existing functionality): `<paths or N/A>`
- Third-party interfaces for this Change (if any): `<list or N/A>`

## Entry Commands (Run First)
1. `python scripts/workflow.py check-entry --step 07-detailed-design --change-id <change-id>`
2. `python scripts/agent-context.py --stage 07 --change <change-id>`

## Execution Rules
Follow `.claude/skills/detailed-design/SKILL.md` (using `templates/change-assets/design/design.md` as reference-style skeleton) and review the `07-*` checklist printed by `agent-context.py --stage 07 --change <change-id>` (extracted from `process/QUESTION-COVERAGE-CHECKLIST.md`). Reuse Stage 03 shared mechanisms without local redesign (backport omissions to Stage 03 via `BASELINE_CHANGE_REQUIRED`).

## Mandatory Deliverable Handoff
- Run all applicable Stage 07 gates listed in `detailed-design/SKILL.md` (`check-design-assets.sh`, `check-design-sections.py`, `check-openapi-schema.py`, `check-ui-actions.py`, `check-test-cases.py`, `check-baseline-impact.py --strict`, `baseline-governance.py check-change --phase design`, `check-change-footprint.py --declaration-only`, plus profile-specific API/traceability/method checks).
- Run `python scripts/workflow.py request-review --step 07-detailed-design --change-id <change-id> --evidence workflow/evidence/<change-id>/07-detailed-design.json --summary "<summary>"`, present `templates/workflow/step-handoff-report.md`, and end the turn.
- Run `python scripts/workflow.py approve` and `transition` only after the user explicitly approves this stage (07→08 acquires the implementation lease). Never edit `workflow-state.json` directly.
