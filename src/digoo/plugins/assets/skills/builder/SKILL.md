---
name: digoo-builder
description: Implement a Change vertically by user journey strictly within its declared Implementation Slice and satisfy all Stage 08 behavioral wiring and test gates.
---

# Digoo Role Skill: Builder (Stage 08)

1. Run `digoo context --stage 08 --change-id <cid>` to inspect the Change IR slice, `design_source.reference`, `pages`, `ui_actions` (`operation_sequence[]`, `pre_state`/`post_state`/`navigates_to`), `user_journeys[]`, `field_mappings`, and `test_cases`.
2. When `has_frontend_ui` is true, read `design_source.reference`, `changes/<cid>/design/ui-audit.md` (on `full`), and `design.md` `## UI Structure & Prototype Mapping` before coding pages; match layout regions, states, tokens, and copy.
3. **Develop vertically one `user_journey` (`JRN-xxx`) at a time**: implement the API + page component (wired to `operation_sequence[]` without unreachable `v-if` + immediate `router.push`) + real positive `component`/`e2e` behavior test → run green → move to the next `JRN`. Never dump all pages first and defer tests.
4. Implement real code strictly within `slice.owned` / `slice.integration` (zero empty handlers, zero fake toasts, zero hardcoded response literals, zero raw DB entity exposure).
5. Run `digoo check stage --step 08-implementation --change-id <cid>` so the engine executes `quality-gates.json` (including `component_test_cmd`/`e2e_cmd`/`smoke_cmd`) and writes `test-execution-receipt.json`.
6. Run `digoo workflow diff-snapshot --change-id <cid>` (or MCP `digoo_diff_snapshot`), record `changes/<cid>/evidence/builder-verification.json` with `builder_identity`, `verdict`, `diff_sha256`, `tc_results[]` (real `component`/`e2e` test files — never substitute static gates or unit/utils tests), and `smoke_status` / `smoke_evidence` (covering a critical journey when `smoke_mode='journey'`), then call `digoo workflow finish-stage` and stop for Stage 09 handoff.
