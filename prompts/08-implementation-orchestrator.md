# Prompt 08: Implementation, TDD, Verification, and Code Review

- Stage ID: `08-implementation-orchestrator` (Change-scoped)
- Skill: `.claude/skills/implementation-orchestrator/SKILL.md`
- Recommended method skills (advisory): `opensource-reference-research` (`.claude/skills/opensource-reference-research/SKILL.md`), `test-driven-development`, `verification-before-completion`

## User Input
- Change ID: `<change-id>`
- Test directory / command scope (optional when `docs/architecture/quality-gates.json` exists; affected stacks are auto-detected): `<test-dir or N/A>`
- Running UI base URL (when UI is involved): `<url or N/A>`

## Entry Commands (Run First)
1. `python scripts/workflow.py check-entry --step 08-implementation-orchestrator --change-id <change-id>`
2. `python scripts/agent-context.py --stage 08 --change <change-id>`
3. `python scripts/implementation-snapshot.py <change-id>`
4. `python scripts/code-context.py <change-id>` (use `design/context-manifest.json` `read_set` as recommended starting point)

## Execution Rules
Follow `.claude/skills/implementation-orchestrator/SKILL.md` (Entry & Setup → Implement & Test → Verify & Evidence → Freeze Footprint & Submit; `check-change-footprint.py` must run after the last edit) and `.claude/skills/opensource-reference-research/SKILL.md` (consult real GitHub/Gitee open-source implementations/examples for code & test patterns and record them in `code-review.md` `## Open-Source Implementation References` without copying copyleft code or adding unapproved dependencies). Read `tasks.md`, `design.md` structure, and the `context-manifest.json` `read_set` path list first; for multi-platform or multi-capability Changes, you may autonomously split Phase 2 into scoped batches or sub-agents (by platform/stack, and by capability when needed) instead of preloading all stacks into one context, then converge in the main session for Phase 3–4 verification and footprint freeze. Whenever the Change includes database initialization or schema migration scripts, include idempotent required bootstrap/seed data (e.g., built-in roles, default admin account with hashed/configurable credentials, core permissions/menus, baseline dictionaries) rather than DDL-only schemas. Port `design/figma-code/` for visual structure, tokens, and layout only, wiring real state, routes, APIs, and events from `design/ui-actions.csv` without retaining hardcoded static business arrays or stub handlers; explicitly implement **every frontend button, dropdown button/menu item and select/picker (fetching real `options_source` data), menu (`route` + `route_params` + active/permission state), tab, table row/pagination/sort/batch action, search/reset/form submit, status switch (with error rollback), modal/drawer/confirm dialog, upload/export, and page init/empty/retry handler** with real logic (no unbound controls, empty selects, dead links, or placeholder toast stubs); use `design/layout-mock-routes.json` (`--mock-routes`) during layout checks when deterministic API fixtures are needed. Have an independent Reviewer (`Reviewer/tool != Builder identity`, no Builder self-review) write `design/evidence/code-review.md` referencing `ui-wiring-check.json`, `test-execution-check.json`, and `smoke-check.json` when applicable.

## Mandatory Deliverable Handoff
- After all code, tests, `tasks.md`, `MODULE.md` (when new module or external contract changes), independent `code-review.md`, and `baseline-binding.json` are written, run `python scripts/verify-before-completion.py <change-id> [--test-dir <dir>] --static-identity <builder>` (runs affected-stack tests + `check-test-execution.py` → `test-execution-check.json` + `check-ui-wiring.py` → `ui-wiring-check.json` for UI Changes + `smoke` → `smoke-check.json` when configured + static gates), UI checks (`check-figma-layout.py --mock-routes ...`, `check-design-tokens.py` if UI), `python scripts/check-code-review.py --change <change-id> --strict`, `baseline-governance.py check-change --phase implementation`, `check-change-footprint.py <change-id>`, and `check-method-evidence.py`.
- Run `python scripts/workflow.py request-review --step 08-implementation-orchestrator --change-id <change-id> --evidence workflow/evidence/<change-id>/08-implementation-orchestrator.json --summary "<summary>"`, present `templates/workflow/step-handoff-report.md`, and end the turn.
- Under `standard` policy, run `python scripts/workflow.py approve` and `transition` only after the user explicitly approves this stage; under `risk-based` policy (`STATUS=RISK_BASED_FAST_TRACK`), `transition` may run after all gates pass. Never run Stage 09 in the Builder session or edit `workflow-state.json` directly.
