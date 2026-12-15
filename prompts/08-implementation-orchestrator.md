# Prompt 08: Implementation, TDD, Verification, and Code Review

- Stage ID: `08-implementation-orchestrator` (Change-scoped)
- Authoritative Skill: `.claude/skills/implementation-orchestrator/SKILL.md`
- Phase 3 Reviewer reference: `.claude/skills/implementation-orchestrator/references/code-review-checklist.md` (optional `opensource-reference-research` only if Stage 07 references do not cover a new idiom)

## User Input
- Change ID: `<change-id>`
- Test directory / scope (optional when `docs/architecture/quality-gates.json` exists): `<test-dir or N/A>`
- Running UI base URL (when UI is involved): `<url or N/A>`

## Entry Commands (Run First)
- Recommended one-command setup: `python scripts/stage08-init.py <change-id>`
- Or run individually: `workflow.py check-entry --step 08-implementation-orchestrator --change-id <change-id>`, `agent-context.py --stage 08 --change <change-id>`, `implementation-snapshot.py <change-id>`, `code-context.py <change-id>`.

## Execution Rules
Follow `.claude/skills/implementation-orchestrator/SKILL.md` strictly (Entry & Setup → Implement & Test → Verify & Independent Review → Freeze Footprint & Submit). Load contracts and code files per active stack/page on demand; dispatch an independent Reviewer in Phase 3 using `references/code-review-checklist.md`. Run `check-change-footprint.py <change-id>` after the final edit.

## Mandatory Deliverable Handoff
- Run `verify-before-completion.py <change-id> [--test-dir <dir>] --static-identity <builder>` (plus UI checks when applicable), independent `check-code-review.py --change <change-id> --strict`, `baseline-governance.py check-change --phase implementation`, `check-change-footprint.py <change-id>`, and `check-method-evidence.py` (`standard` profile).
- Generate `workflow/evidence/<change-id>/08-implementation-orchestrator.json`, run `python scripts/workflow.py request-review --step 08-implementation-orchestrator --change-id <change-id> --evidence workflow/evidence/<change-id>/08-implementation-orchestrator.json --summary "<summary>"`, present `templates/workflow/step-handoff-report.md`, and end the turn.
- Under `standard` policy, run `python scripts/workflow.py approve` and `transition` only after the user explicitly approves this stage; under `risk-based` policy (`STATUS=RISK_BASED_FAST_TRACK`), `transition` may run after gates pass. Never run Stage 09 in the Builder session or edit `workflow-state.json` directly.
