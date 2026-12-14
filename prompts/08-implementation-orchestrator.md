# Prompt 08: Implementation, TDD, Verification, and Code Review

- Stage ID: `08-implementation-orchestrator` (Change-scoped)
- Skill (authoritative guide): `.claude/skills/implementation-orchestrator/SKILL.md`
- Recommended method skills: `opensource-reference-research` (evidence-first verification and auth/session red-first testing are enforced directly by Stage 08 Skill and scripts; no external Superpowers plugin required)

## User Input
- Change ID: `<change-id>`
- Test directory / scope (optional when `docs/architecture/quality-gates.json` exists): `<test-dir or N/A>`
- Running UI base URL (when UI is involved): `<url or N/A>`

## Entry Commands (Run First)
- Recommended one-command setup (runs `check-entry`, `baseline-governance`, `implementation-snapshot`, `code-context` and prints a compact Work Card):
  `python scripts/stage08-init.py <change-id>`
- Or run individually: `workflow.py check-entry --step 08-implementation-orchestrator --change-id <change-id>`, `agent-context.py --stage 08 --change <change-id>`, `implementation-snapshot.py <change-id>`, `code-context.py <change-id>`.

## Execution Rules
Follow `.claude/skills/implementation-orchestrator/SKILL.md` strictly (Entry & Setup → Implement & Test → Verify & Evidence → Freeze Footprint & Submit). Load `tasks.md`, the relevant `design.md` sections, and stack-specific contracts on demand rather than preloading all stacks at once; for multi-platform/multi-capability Changes, split Phase 2 by stack/platform or page batch and converge in Phase 3–4. For auth/session/permission requirements, write the failing negative test first and never mock the request/API client layer to make `level=e2e`/`journey`/`session` tests pass (must report via `playwright-json` or `junit`). The independent Code Review (`design/evidence/code-review.md`) must include an item-by-item comparison of **frontend referenced fields vs. backend returned fields** (cross-checked with `api/openapi.yaml` and `ui-actions.csv` `response_fields`), verify **zero empty `catch` blocks / no fallback default values masking missing or mismatched fields**, and perform a **Session State & Token Lifecycle walkthrough** whenever protected/auth APIs or journey tests are involved. Run `check-change-footprint.py` after the final edit.

## Mandatory Deliverable Handoff
- Run `python scripts/verify-before-completion.py <change-id> [--test-dir <dir>] --static-identity <builder>` (plus UI checks when applicable), independent `check-code-review.py --change <change-id> --strict`, `baseline-governance.py check-change --phase implementation`, `check-change-footprint.py <change-id>`, and `check-method-evidence.py` (standard profile).
- Generate `workflow/evidence/<change-id>/08-implementation-orchestrator.json`, run `python scripts/workflow.py request-review --step 08-implementation-orchestrator --change-id <change-id> --evidence workflow/evidence/<change-id>/08-implementation-orchestrator.json --summary "<summary>"`, present `templates/workflow/step-handoff-report.md`, and end the turn.
- Under `standard` policy, run `workflow.py approve` and `transition` only after the user explicitly approves this stage; under `risk-based` policy (`STATUS=RISK_BASED_FAST_TRACK`), `transition` may run after all gates pass. Never run Stage 09 in the Builder session or edit `workflow-state.json` directly.
