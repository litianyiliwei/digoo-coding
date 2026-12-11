# Prompt 07: Detailed Design, Interface, and Test Design

- Stage ID: `07-detailed-design` (Change-scoped)
- Skill (authoritative guide): `.claude/skills/detailed-design/SKILL.md`
- Required method skills: `brainstorming`, `writing-plans`, `opensource-reference-research`, `existing-code-impact-analysis`
- Question coverage guide: `process/QUESTION-COVERAGE-CHECKLIST.md` (`07-*`)

## User Input
- Change ID: `<change-id>`
- Known open-source reference repositories/libraries (if any): `<GitHub/Gitee URLs or none>`
- Existing code paths (if modifying existing functionality): `<paths or N/A>`
- Third-party interfaces for this Change (if any): `<list or N/A>`

## Entry Commands (Run First)
1. `python scripts/workflow.py check-entry --step 07-detailed-design --change-id <change-id>`
2. `python scripts/agent-context.py --stage 07 --change <change-id>`

## Execution Rules
Follow `.claude/skills/detailed-design/SKILL.md` strictly (using `templates/change-assets/design/design.md` as skeleton, reference-style without duplicating upstream baselines). Produce `design.md` (including `### Implementation Slice`, Field Inventory, ID Vocabulary, and CRUD Completeness), field-level `api/openapi.yaml` response schemas, interface contracts, UI action & `response_fields` bindings (`ui-actions.csv`, `figma-layout.csv` when applicable), `test-cases.csv`, and design-phase baseline evidence. Reuse Stage 03 shared mechanisms (`api-conventions.md`, `frontend-conventions.md`, `logical-erd.md`) instead of redesigning them locally; if Stage 07 uncovers an omitted project-wide cross-cutting concern or global convention (e.g., request token handling, 401 refresh, global state, error envelope, audit/tenant aspects), classify it as `BASELINE_CHANGE_REQUIRED` in `design/baseline-impact.md` and backport it into Stage 03 via baseline amendment before freezing Stage 07. Consult `process/QUESTION-COVERAGE-CHECKLIST.md` (`07-*`) for blind spots.

## Mandatory Deliverable Handoff
- Write all declared outputs to disk and run all applicable Stage 07 gates (`check-design-assets.sh`, `check-design-sections.py`, `check-openapi-schema.py`, `check-ui-actions.py`, `check-test-cases.py`, `check-baseline-impact.py --strict`, `baseline-governance.py check-change --phase design`, `check-change-footprint.py --declaration-only`, plus API/traceability/method checks as applicable to the active governance profile).
- Run `python scripts/workflow.py request-review --step 07-detailed-design --change-id <change-id> --evidence workflow/evidence/<change-id>/07-detailed-design.json --summary "<summary>"`, present `templates/workflow/step-handoff-report.md`, and end the turn.
- Run `workflow.py approve` and `transition` only after the user explicitly approves this stage (07→08 acquires the implementation lease). Never edit `workflow-state.json` directly.
